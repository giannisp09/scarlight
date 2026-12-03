#!/usr/bin/env bash
# =============================================================================
# Load the BYO-LLM Scarlight bundle on the partner host. No internet required.
# Run from inside the unpacked bundle directory.
# =============================================================================
set -euo pipefail

echo "==> Loading images (scarlight-agent, scarlight-kali) ..."
gunzip -c images.tar.gz | docker load

echo "==> Loaded."
echo
echo "Next steps:"
echo "  1. Point Scarlight at the partner's LLM — edit config.yaml:"
echo "       model.base_url  -> http://<their-llm-host>:<port>/v1"
echo "       model.default   -> the model name their server serves"
echo "       model.api_key   -> their token (if the server needs one)"
echo "  2. Edit scarlight.env:"
echo "       API_SERVER_KEY       -> a long random token (the API password)"
echo "       SCARLIGHT_DOCKER_GID -> \$(getent group docker | cut -d: -f3) on THIS host"
echo "  3. Confirm this host can reach the LLM (critical for BYO mode):"
echo "       curl -s http://<their-llm-host>:<port>/v1/models"
echo "  4. docker compose --env-file scarlight.env up -d"
echo "  5. Smoke test the agent:"
echo "       source scarlight.env"
echo "       curl -s http://localhost:8642/v1/models \\"
echo "         -H \"Authorization: Bearer \$API_SERVER_KEY\""
