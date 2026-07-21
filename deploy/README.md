# Scarlight — Offline / Partner Deployments

Ship Scarlight's offensive-agent capability to a partner with **no internet
access**. Scarlight is a *harness*, not the AI — every decision it makes is an
HTTP call to an LLM. So a fully offline deployment always needs a "brain" on the
partner's premises. The only question is **whose**:

| Directory | Option | Who supplies the LLM | Ship size | Use when |
|---|---|---|---|---|
| [`offline/`](offline/) | **A — self-contained** | You bundle it (Ollama + weights) | Tens of GB | Partner has a GPU but **no** AI setup |
| [`offline-byo-llm/`](offline-byo-llm/) | **B — bring-your-own-LLM** | The partner's own on-prem LLM | A few GB | Partner **already runs** a local/air-gapped LLM |

Both harden the same offline landmines (local brain, pre-baked Kali sandbox, no
runtime pip, telemetry off) and expose the same operator surface: an
OpenAI-compatible API on port **8642** plus a dashboard on **9119**.

Key difference: Option A's network is `internal: true` (fully air-gapped by
Docker, since the LLM rides inside). Option B needs normal egress so the agent
can reach the partner's LLM — there, the air-gap is enforced by the partner's
network, not Docker.

Each directory has its own `README.md` with the full runbook.
