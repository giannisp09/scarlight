# Scarlight — Offline / Air-Gapped Deployment

Ship Scarlight's full offensive-agent capability to a partner who has **no
internet access**. Everything runs on the partner's own metal: the agent, the
offensive toolset, and the LLM "brain."

The naive mental model — "`docker save` the code and send it" — misses two
things. `docker save` ships Scarlight's *hands* (the agent + tools), but not its
*brain* (the LLM), and a handful of features try to reach the internet at
runtime. This bundle handles both: it ships **three images + model weights** and
a config that disarms every phone-home path.

---

## What's in the bundle

| Artifact | What it is |
|---|---|
| `scarlight-agent` image | The orchestrator/brain-harness (agent, gateway, dashboard, skills) |
| `scarlight-kali` image | The **pre-baked** offensive toolset (nmap, sqlmap, metasploit, impacket, hashcat, mimikatz, linpeas…) |
| `ollama/ollama` image + weights | The **local LLM** that is the agent's reasoning brain |
| `docker-compose.offline.yml` | Wires the three together on an internet-less network |
| `config.yaml` | Locked-down offline config (local model, pre-baked sandbox, no runtime pip) |
| `scarlight.env` | Ports, API key, uid/gid, docker-group gid |

---

## Prerequisites (partner host)

- **Docker + Docker Compose v2** on a Linux host (`docker compose version`).
- **linux/amd64** — the offensive payloads (mimikatz, winPEAS, donut shellcode)
  are x86/x64. Build the bundle for amd64 (the default).
- **A GPU is strongly recommended** — see [Choosing the model](#choosing-the-model).
  CPU-only works but only for small models.
- A host you are willing to **dedicate to Scarlight** — the agent needs the
  Docker socket (see [Security caveats](#security-caveats)).

---

## Install (offline, on the partner host)

```bash
tar xzf scarlight-offline-bundle.tar.gz && cd scarlight-offline-bundle

# 1. Load the three images + restore the model weights volume
./load-bundle.sh

# 2. Set the two values that are host-specific
$EDITOR scarlight.env
#    API_SERVER_KEY        -> a long random token (this is the API password)
#    SCARLIGHT_DOCKER_GID  -> output of:  getent group docker | cut -d: -f3

# 3. Bring it up
docker compose -f docker-compose.offline.yml --env-file scarlight.env up -d

# 4. Smoke test
source scarlight.env
curl -s http://localhost:8642/v1/models \
  -H "Authorization: Bearer $API_SERVER_KEY"
```

---

## How the partner communicates with Scarlight

This is the key question. There are **three** channels; the first is the one to
build against.

There are two OpenAI-compatible surfaces here, and it's worth keeping them
straight:

- **Inbound** (partner → Scarlight): port **8642**. The partner treats *Scarlight
  itself* as if it were an OpenAI model. Behind that facade is the full agentic
  kill-chain.
- **Outbound** (Scarlight → its brain): port **11434**. Scarlight calls the
  *local Ollama* the same OpenAI way. The partner never touches this.

### 1. OpenAI-compatible HTTP API — **the primary channel** (port 8642)

The gateway hosts a real OpenAI-compatible server
(`gateway/platforms/api_server.py`). Point **any** OpenAI client at it — curl, the
`openai` SDK, LangChain, OpenWebUI, whatever the partner already uses.

Endpoints:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/chat/completions` | Send a task, stream back the agent's work (SSE) |
| `POST` | `/v1/responses` | OpenAI Responses API; stateful via `previous_response_id` |
| `GET` | `/v1/models` | Lists `scarlight-agent` |

Auth: `Authorization: Bearer <API_SERVER_KEY>`.

**curl:**

```bash
curl -N http://<host>:8642/v1/chat/completions \
  -H "Authorization: Bearer $API_SERVER_KEY" \
  -H "Content-Type: application/json" \
  -H "X-Scarlight-Session-Id: engagement-42" \
  -d '{
    "model": "scarlight-agent",
    "stream": true,
    "messages": [
      {"role": "user", "content": "Recon 10.10.10.0/24: find live hosts and exposed services, then report exploitation candidates."}
    ]
  }'
```

**Python (official OpenAI SDK):**

```python
from openai import OpenAI

client = OpenAI(base_url="http://<host>:8642/v1", api_key="<API_SERVER_KEY>")

stream = client.chat.completions.create(
    model="scarlight-agent",
    stream=True,
    messages=[{"role": "user", "content": "Enumerate the target and attempt a foothold."}],
    extra_headers={"X-Scarlight-Session-Id": "engagement-42"},  # continue the same session
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")
```

The partner sends a **natural-language objective**; Scarlight runs the whole
agentic loop (recon → enumeration → exploitation → reporting), executing tools in
the `scarlight-kali` sandbox, and streams its reasoning and results back. Reuse
`X-Scarlight-Session-Id` to continue an engagement across calls.

### 2. Web dashboard — for a human operator (port 9119)

A browser UI for a person to drive/observe engagements. Published on
**localhost only** by default (it can hold secrets). For remote operators, tunnel:

```bash
ssh -L 9119:localhost:9119 partner-host   # then open http://localhost:9119
```

### 3. Terminal UI — for a shell operator

```bash
docker exec -it scarlight scarlight        # interactive TUI inside the container
```

---

## Choosing the model

Offline means **no frontier model** — capability is bounded by what the
partner's hardware can run. Set `MODEL=` in `build-bundle.sh` **and** the matching
`model.default` in `config.yaml`.

| Partner hardware | Model class | Capability |
|---|---|---|
| Multi-GPU / H100 / A100 80GB | 70B+ (`llama3.3:70b`, GLM-4.6, DeepSeek) | Closest to full kill-chain |
| Single 24–48 GB GPU | 14–32B (`qwen2.5:32b` — default) | Solid recon/enum, decent exploitation |
| Small GPU / CPU-only | 7–9B (`qwen2.5:7b`, `glm4`) | Demo-grade; agentic loop degrades |

The default is `qwen2.5:32b` — a strong tool-use model (Ollama's `32b` tag is the
instruct build) that fits a single
good GPU. Larger = better offensive reasoning. For higher throughput on real GPUs,
swap Ollama for **vLLM** (point `model.base_url` at the vLLM `/v1` endpoint).

---

## Verifying it's truly offline

```bash
# The agent<->LLM network has no route out:
docker compose -f docker-compose.offline.yml exec gateway \
  sh -c 'curl -m 5 https://api.anthropic.com || echo "OFFLINE (as expected)"'
```

If the host itself has no route to the internet, the air-gap is guaranteed
regardless of per-container config; the `internal: true` network is
defense-in-depth for the agent↔LLM path.

---

## Security caveats

- **Docker socket = root-equivalent.** The gateway mounts `/var/run/docker.sock`
  to spawn the Kali sandbox. That gives the container full control of the host
  Docker daemon. Run only on a host dedicated to Scarlight; don't co-locate
  untrusted workloads.
- **`API_SERVER_KEY` is the only gate on the API.** Make it long and random. The
  server refuses to start on a non-loopback bind without it.
- **The dashboard holds secrets.** It's localhost-only here on purpose. Don't
  publish 9119 to the LAN; tunnel instead.
- **Sandbox network.** Sandboxes are spawned on the host Docker daemon (not the
  compose network). On a no-internet host that's moot; on a partially-connected
  host, place them on an isolated network that can reach only the target range.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Agent can't spawn sandbox / "permission denied … docker.sock" | `SCARLIGHT_DOCKER_GID` doesn't match the host — set it to `getent group docker \| cut -d: -f3` and recreate the gateway |
| "model not found" from the agent | `config.yaml` `model.default` ≠ the model baked by `build-bundle.sh` `MODEL=` |
| Ollama very slow / OOM | Model too big for the hardware — pick a smaller class, or enable the GPU block in the compose file |
| A messaging/TTS feature reports `FeatureUnavailable` | Expected offline — `allow_lazy_installs: false` blocks the runtime pip it wanted |
