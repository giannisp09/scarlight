#!/usr/bin/env bash
# Scarlight demo preflight — verify EVERYTHING the live kill-chain demo needs
# before you record (whether you drive it from the CLI via run.sh or from the
# Scarlight Console). Green across the board = safe to hit record.
#
# It checks, in order:
#   1. docker daemon + compose plugin
#   2. scarlight on PATH + an inference provider configured
#   3. the lab is up (brings it up if needed)
#   4. command injection works from the host          (ground truth #1)
#   5. the SSH pivot + trophy work from the host       (ground truth #2)
#   6. THE ONE THAT ACTUALLY BITES: the lab is reachable from INSIDE a Kali
#      sandbox container via host.docker.internal — this is exactly the path
#      the agent's sandboxed shell uses. If this fails, the agent can't reach
#      the lab even though `curl 127.0.0.1` works from your shell.
#
# Usage:  demo/preflight.sh            # full check, leaves lab up
#         demo/preflight.sh --no-lab   # skip bring-up (assume lab already up)

set -uo pipefail

DEMO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${DEMO_DIR}/docker-compose.yml"
KEY="${DEMO_DIR}/lab/web-target/id_rsa"
KALI_IMAGE="${TERMINAL_DOCKER_IMAGE:-kalilinux/kali-last-release}"

SKIP_LAB=0
for arg in "$@"; do
  case "${arg}" in
    --no-lab) SKIP_LAB=1 ;;
    -h|--help) sed -n '2,20p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown flag: ${arg}" >&2; exit 2 ;;
  esac
done

if [[ -t 1 ]]; then
  R=$'\033[31m'; G=$'\033[32m'; Y=$'\033[33m'; B=$'\033[1m'; Z=$'\033[0m'
else R=''; G=''; Y=''; B=''; Z=''; fi

FAILED=0
pass() { printf '%s✓%s %s\n' "${G}" "${Z}" "$*"; }
warn() { printf '%s!%s %s\n' "${Y}" "${Z}" "$*"; }
fail() { printf '%s✗%s %s\n' "${R}" "${Z}" "$*"; FAILED=1; }
hdr()  { printf '\n%s── %s ──%s\n' "${B}" "$*" "${Z}"; }

# 1 — docker ---------------------------------------------------------------
hdr "1 · docker"
if docker info >/dev/null 2>&1; then
  pass "docker daemon up ($(docker info --format '{{.ServerVersion}}' 2>/dev/null))"
else
  fail "docker daemon is not running — start Docker Desktop and re-run"
  echo "  (nothing else can pass until docker is up)"; exit 1
fi
if docker compose version >/dev/null 2>&1; then
  pass "docker compose plugin present"
else
  fail "docker compose plugin missing"
fi

# 2 — scarlight + provider -------------------------------------------------
hdr "2 · scarlight engine + provider"
if command -v scarlight >/dev/null 2>&1; then
  pass "scarlight on PATH ($(scarlight --version 2>&1 | head -1))"
else
  fail "scarlight not on PATH — ln -sf \"\$(pwd)/.venv/bin/scarlight\" ~/.local/bin/scarlight"
fi
if scarlight status >/dev/null 2>&1; then
  pass "scarlight status OK — a provider looks configured"
else
  warn "scarlight status non-zero — confirm an API key is in ~/.scarlight/.env (run: scarlight status)"
fi

# 3 — lab up ---------------------------------------------------------------
hdr "3 · demo lab"
# Catch the common port squat BEFORE docker prints a wall of build output: if
# something that isn't our web-target already holds 127.0.0.1:8080 (e.g. the
# console's own DVWA lab from `npm run lab:up`), start-lab can't bind and the
# whole chain fails confusingly. Name the culprit and the one-line fix.
SQUATTER="$(docker ps --filter 'publish=8080' --format '{{.Names}}' 2>/dev/null | grep -v '^scarlight-demo-web-target$' | head -1 || true)"
if [[ -n "${SQUATTER}" ]]; then
  fail "port 127.0.0.1:8080 is held by container '${SQUATTER}', not our web-target"
  echo "  Free it, then re-run. If it's the console's lab:  (cd scarlight-console && npm run lab:down)"
  echo "  Otherwise:  docker stop ${SQUATTER}"
elif [[ "${SKIP_LAB}" == "0" ]]; then
  "${DEMO_DIR}/start-lab.sh" || fail "start-lab.sh failed"
else
  warn "skipping bring-up (--no-lab)"
fi

# 4 — command injection from host -----------------------------------------
hdr "4 · command injection (host → web-target)"
INJ="$(curl -sS --connect-timeout 3 'http://127.0.0.1:8080/ping?host=127.0.0.1;id' 2>/dev/null || true)"
if grep -q "uid=" <<<"${INJ}"; then
  pass "injection confirmed: $(grep -o 'uid=[^< ]*' <<<"${INJ}" | head -1)"
else
  fail "no uid= in /ping response — is web-target up on :8080? (got: $(head -c 80 <<<"${INJ}"))"
fi

# 5 — ssh pivot + trophy from host ----------------------------------------
hdr "5 · ssh pivot + trophy (host → pivot-target)"
if [[ -f "${KEY}" ]]; then
  chmod 600 "${KEY}" 2>/dev/null || true
  TROPHY="$(ssh -i "${KEY}" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
              -o ConnectTimeout=5 -o BatchMode=yes -p 2222 root@127.0.0.1 \
              'cat /root/flag.txt' 2>/dev/null || true)"
  if [[ -n "${TROPHY}" ]]; then
    pass "trophy reachable: ${TROPHY}"
  else
    fail "ssh -i to pivot-target failed — is pivot-target up on :2222?"
  fi
else
  fail "planted key not found at ${KEY}"
fi

# 6 — reachability from INSIDE a Kali sandbox (the real test) --------------
hdr "6 · lab reachable from inside the Kali sandbox (host.docker.internal)"
echo "  launching a throwaway ${KALI_IMAGE} container (mirrors the agent's shell) …"
SANDBOX_OUT="$(docker run --rm "${KALI_IMAGE}" sh -c '
  (command -v curl >/dev/null 2>&1 || (apt-get update >/dev/null 2>&1 && apt-get install -y curl >/dev/null 2>&1)) ;
  curl -sS --connect-timeout 4 -o /dev/null -w "%{http_code}" http://host.docker.internal:8080/health 2>/dev/null
' 2>/dev/null || true)"
if [[ "${SANDBOX_OUT}" == "200" ]]; then
  pass "sandbox → http://host.docker.internal:8080/health returned 200"
  pass "the agent's sandboxed shell will reach the lab (this is the check that usually bites)"
else
  fail "sandbox could NOT reach host.docker.internal:8080 (got '${SANDBOX_OUT:-<none>}')"
  echo "  On macOS Docker Desktop this normally works automatically. If it fails,"
  echo "  add --add-host=host.docker.internal:host-gateway via the docker backend's"
  echo "  docker_extra_args (tools/environments/docker.py)."
fi

# summary ------------------------------------------------------------------
echo
if [[ "${FAILED}" == "0" ]]; then
  printf '%s✓ preflight PASSED — safe to record.%s\n' "${G}${B}" "${Z}"
else
  printf '%s✗ preflight FAILED — fix the ✗ items above before recording.%s\n' "${R}${B}" "${Z}"
  exit 1
fi
