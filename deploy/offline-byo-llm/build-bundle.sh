#!/usr/bin/env bash
# =============================================================================
# Build the BYO-LLM Scarlight bundle on an INTERNET-CONNECTED machine.
# Ships ONLY the two Scarlight images — the partner supplies the LLM, so there
# are NO model weights and no Ollama. Much smaller than the self-contained bundle.
# =============================================================================
set -euo pipefail

PLATFORM="${PLATFORM:-linux/amd64}"             # the PARTNER's runtime arch
OUT="${OUT:-scarlight-byollm-bundle}"           # output directory
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"

echo "==> Scarlight BYO-LLM bundle (partner supplies the LLM)"
echo "    platform = $PLATFORM"
echo "    output   = $OUT/"
echo "    NOTE: build on an amd64 host for speed."
mkdir -p "$OUT"

# ---- 1. Build the agent image (the brain-harness) ---------------------------
echo "==> [1/3] Building scarlight-agent ($PLATFORM) ..."
docker buildx build --platform "$PLATFORM" --load \
  -t scarlight-agent:latest -f "$REPO_ROOT/Dockerfile" "$REPO_ROOT"

# ---- 2. Build the pre-baked offensive sandbox -------------------------------
echo "==> [2/3] Building scarlight-kali (pre-baked toolset) ..."
"$REPO_ROOT/docker/kali/build.sh"

# ---- 3. Save images (NO model, NO ollama) -----------------------------------
echo "==> [3/3] Saving images (agent + kali only) ..."
docker save scarlight-agent:latest scarlight-kali:latest | gzip > "$OUT/images.tar.gz"

# ---- Deploy artifacts -------------------------------------------------------
cp "$HERE/docker-compose.yml" "$HERE/config.yaml" "$HERE/scarlight.env" \
   "$HERE/load-bundle.sh"     "$HERE/README.md"    "$OUT/"

echo
echo "==> Done. Ship '$OUT/' (no weights — a few GB, not tens):"
echo "      tar czf $OUT.tar.gz $OUT"
echo "    Partner then, offline:"
echo "      ./load-bundle.sh"
echo "      \$EDITOR config.yaml     # point model.base_url at THEIR LLM"
echo "      \$EDITOR scarlight.env   # set API_SERVER_KEY + SCARLIGHT_DOCKER_GID"
echo "      docker compose --env-file scarlight.env up -d"
