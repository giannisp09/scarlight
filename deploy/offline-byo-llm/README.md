# Scarlight — Offline Deployment (Bring-Your-Own-LLM)

Run Scarlight's full offensive-agent capability against **the partner's own
on-prem LLM**. You ship only the two Scarlight images; the "brain" is an
LLM server the partner already runs. Nothing here needs the internet.

> If the partner has **no** LLM of their own, use the self-contained bundle in
> `../offline/` instead — it carries the model with it.

Scarlight is a *harness*, not the AI: every decision it makes is an HTTP call to
an LLM. In this mode that LLM is **theirs**. You provide the body and hands
(agent + offensive toolset); they provide the brain.

---

## What's in the bundle

| Artifact | What it is |
|---|---|
| `scarlight-agent` image | The orchestrator/brain-harness (agent, gateway, dashboard, skills) |
| `scarlight-kali` image | The **pre-baked** offensive toolset (nmap, sqlmap, metasploit, impacket, hashcat, mimikatz, linpeas…) |
| `docker-compose.yml` | Runs the agent; points it at the partner's LLM |
| `config.yaml` | Offline config — **you set `model.base_url` to their LLM** |
| `scarlight.env` | Ports, API key, uid/gid, docker-group gid |

No model weights, no Ollama → the bundle is a few GB, not tens.

---

## Prerequisites (partner host)

- **Docker + Docker Compose v2** on a Linux host, **linux/amd64** (the offensive
  payloads are x86/x64).
- **Network reachability from this host to the partner's LLM server** (an
  OpenAI-compatible endpoint: vLLM, TGI, llama.cpp, LM Studio, an internal
  gateway, or their own Ollama).
- A host you can **dedicate to Scarlight** (it needs the Docker socket — see
  [Security](#security-caveats)).

---

## Install (offline, on the partner host)

```bash
tar xzf scarlight-byollm-bundle.tar.gz && cd scarlight-byollm-bundle
./load-bundle.sh

# 1. Point Scarlight at the partner's LLM
$EDITOR config.yaml
#    model.base_url -> http://<their-llm-host>:<port>/v1   (include /v1 !)
#    model.default  -> the model name their server serves
#    model.api_key  -> their token, if the server requires one
#    provider: keep "custom" for vLLM/TGI/generic; use "ollama" if theirs is Ollama

# 2. Set the two host-specific values
$EDITOR scarlight.env
#    API_SERVER_KEY        -> a long random token (the API password)
#    SCARLIGHT_DOCKER_GID  -> getent group docker | cut -d: -f3

# 3. CRITICAL precheck — can this host reach the LLM?
curl -s http://<their-llm-host>:<port>/v1/models

# 4. Bring it up
docker compose --env-file scarlight.env up -d

# 5. Smoke test
source scarlight.env
curl -s http://localhost:8642/v1/models -H "Authorization: Bearer $API_SERVER_KEY"
```

If step 3 fails, nothing else will work — fix routing/DNS/firewall first. If the
LLM is addressed by hostname, uncomment `extra_hosts:` in `docker-compose.yml`.

---

## How the partner communicates with Scarlight

Identical to the self-contained deployment — the LLM swap doesn't change the
operator-facing surface. There are **two OpenAI-compatible surfaces**:

- **Inbound (partner → Scarlight), port 8642** — the partner treats *Scarlight
  itself* as an OpenAI model; behind it runs the full kill-chain.
- **Outbound (Scarlight → brain)** — Scarlight calls the *partner's* LLM the same
  OpenAI way. The operator never touches this.

### Primary channel — OpenAI-compatible HTTP API (port 8642)

```bash
curl -N http://<host>:8642/v1/chat/completions \
  -H "Authorization: Bearer $API_SERVER_KEY" \
  -H "Content-Type: application/json" \
  -H "X-Scarlight-Session-Id: engagement-42" \
  -d '{
    "model": "scarlight-agent",
    "stream": true,
    "messages": [
      {"role": "user", "content": "Recon 10.10.10.0/24, then report exploitation candidates."}
    ]
  }'
```

Endpoints: `POST /v1/chat/completions`, `POST /v1/responses` (stateful via
`previous_response_id`), `GET /v1/models`. Auth: `Authorization: Bearer
<API_SERVER_KEY>`. Point any OpenAI client (curl, `openai` SDK, OpenWebUI) at
`http://<host>:8642/v1`. Reuse `X-Scarlight-Session-Id` to continue an engagement.

### Secondary channels

- **Web dashboard** — `http://localhost:9119` (localhost-only; `ssh -L
  9119:localhost:9119 <host>` for remote operators).
- **Terminal UI** — `docker exec -it scarlight scarlight`.

---

## Which provider value?

`model.provider` selects request quirks, not the endpoint (that's `base_url`):

| Partner's server | `provider:` |
|---|---|
| vLLM, TGI, llama.cpp, LM Studio, generic OpenAI-compatible gateway | `custom` |
| Their own Ollama | `ollama` |

Both are the same OpenAI-compatible transport; `ollama` just adds `num_ctx` /
`think=false` handling.

---

## Security caveats

- **Docker socket = root-equivalent.** The gateway mounts `/var/run/docker.sock`
  to spawn the Kali sandbox. Run only on a dedicated host.
- **`API_SERVER_KEY` is the only gate on the API.** Make it long and random.
- **Offline is the partner's network, not Docker.** This compose has normal
  egress so the agent can reach the LLM. Air-gap must be enforced by the
  partner's network having no internet route.
- **The dashboard holds secrets** — localhost-only here; tunnel, don't publish 9119.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Agent errors calling the model | `config.yaml` `model.base_url` wrong, missing `/v1`, or host can't route to the LLM — re-run the step-3 precheck |
| "model not found" | `model.default` ≠ a model the partner's server actually serves (`GET /v1/models` on their endpoint to list) |
| 401 from the model | Their server needs a token — set `model.api_key` |
| Can't spawn sandbox / docker.sock permission denied | `SCARLIGHT_DOCKER_GID` ≠ host docker gid — set to `getent group docker \| cut -d: -f3` |
| A messaging/TTS feature reports `FeatureUnavailable` | Expected offline — `allow_lazy_installs: false` |
