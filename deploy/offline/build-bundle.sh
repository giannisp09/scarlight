#!/usr/bin/env bash
# =============================================================================
# Build the fully-offline Scarlight bundle on an INTERNET-CONNECTED machine.
# Produces one directory you tar and ship to the (air-gapped) partner.
# =============================================================================
set -euo pipefail

# ---- Config (override via env) ----------------------------------------------
MODEL="${MODEL:-qwen2.5:32b}"                   # MUST match config.yaml model.default
PLATFORM="${PLATFORM:-linux/amd64}"             # the PARTNER's runtime arch
OLLAMA_IMAGE="${OLLAMA_IMAGE:-ollama/ollama:latest}"
OUT="${OUT:-scarlight-offline-bundle}"          # output directory
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"

echo "==> Scarlight offline bundle"
echo "    model    = $MODEL   (keep config.yaml model.default in sync)"
echo "    platform = $PLATFORM"
echo "    output   = $OUT/"
echo "    NOTE: build on an amd64 host for speed — emulating amd64 on Apple"
echo "          Silicon works but the metasploit-heavy kali image is slow."
mkdir -p "$OUT"

# ---- 1. Build the agent image (the brain-harness) ---------------------------
echo "==> [1/5] Building scarlight-agent ($PLATFORM) ..."
docker buildx build --platform "$PLATFORM" --load \
  -t scarlight-agent:latest -f "$REPO_ROOT/Dockerfile" "$REPO_ROOT"

# ---- 2. Build the pre-baked offensive sandbox -------------------------------
echo "==> [2/5] Building scarlight-kali (pre-baked toolset) ..."
"$REPO_ROOT/docker/kali/build.sh"

# ---- 3. Pull the LLM image + bake the model weights into a volume -----------
echo "==> [3/5] Pulling $OLLAMA_IMAGE and model '$MODEL' ..."
docker pull "$OLLAMA_IMAGE"
docker volume create scarlight-ollama-models >/dev/null
docker rm -f scarlight-ollama-build >/dev/null 2>&1 || true
docker run -d --name scarlight-ollama-build \
  -v scarlight-ollama-models:/root/.ollama "$OLLAMA_IMAGE" >/dev/null
echo "    waiting for ollama to be ready ..."
for _ in $(seq 1 60); do
  docker exec scarlight-ollama-build ollama list >/dev/null 2>&1 && break
  sleep 2
done
docker exec scarlight-ollama-build ollama pull "$MODEL"
docker stop scarlight-ollama-build >/dev/null && docker rm scarlight-ollama-build >/dev/null

# ---- 4. Export images + model weights ---------------------------------------
echo "==> [4/5] Saving images (this is several GB) ..."
docker save scarlight-agent:latest scarlight-kali:latest "$OLLAMA_IMAGE" \
  | gzip > "$OUT/images.tar.gz"
echo "    exporting model weights volume (can be tens of GB) ..."
docker run --rm -v scarlight-ollama-models:/from -v "$(cd "$OUT" && pwd)":/to \
  alpine sh -c "tar czf /to/ollama-models.tar.gz -C /from ."

# ---- 5. Copy the deploy artifacts -------------------------------------------
echo "==> [5/5] Copying deploy artifacts ..."
cp "$HERE/docker-compose.offline.yml" "$OUT/"
cp "$HERE/config.yaml"                "$OUT/"
cp "$HERE/scarlight.env"              "$OUT/"
cp "$HERE/load-bundle.sh"             "$OUT/"
cp "$HERE/README.md"                  "$OUT/"

echo
echo "==> Done. Ship the whole '$OUT/' directory:"
echo "      tar czf $OUT.tar.gz $OUT"
echo "    Partner then runs, offline:"
echo "      tar xzf $OUT.tar.gz && cd $OUT"
echo "      ./load-bundle.sh"
echo "      \$EDITOR scarlight.env   # set API_SERVER_KEY + SCARLIGHT_DOCKER_GID"
echo "      docker compose -f docker-compose.offline.yml --env-file scarlight.env up -d"
