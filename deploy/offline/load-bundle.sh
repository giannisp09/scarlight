#!/usr/bin/env bash
# =============================================================================
# Load the Scarlight offline bundle on the (air-gapped) partner host.
# Run from inside the unpacked bundle directory. No internet required.
# =============================================================================
set -euo pipefail

echo "==> [1/3] Loading container images (scarlight-agent, scarlight-kali, ollama) ..."
gunzip -c images.tar.gz | docker load

echo "==> [2/3] Restoring model weights volume ..."
docker volume create scarlight-ollama-models >/dev/null
docker run --rm -v scarlight-ollama-models:/to -v "$PWD":/from \
  alpine sh -c "tar xzf /from/ollama-models.tar.gz -C /to"

echo "==> [3/3] Loaded."
echo
echo "Next steps:"
echo "  1. Edit scarlight.env:"
echo "       API_SERVER_KEY       -> a long random token (partner's API password)"
echo "       SCARLIGHT_DOCKER_GID -> \$(getent group docker | cut -d: -f3) on THIS host"
echo "  2. docker compose -f docker-compose.offline.yml --env-file scarlight.env up -d"
echo "  3. Smoke test:"
echo "       source scarlight.env"
echo "       curl -s http://localhost:8642/v1/models \\"
echo "         -H \"Authorization: Bearer \$API_SERVER_KEY\" | head"
