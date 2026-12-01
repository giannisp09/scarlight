# How Scarlight 1.2 produces a review

The source installation runs the security agent. The standalone review wheel can open its completed sessions. Both use the same local Scarlight profile, so an analyst can inspect an existing session without starting the agent again.

```mermaid
flowchart TD
    A["CLI chat or full dashboard Chat"] --> B["Agent loop and configured model"]
    B --> C["Enabled tool dispatcher"]
    C -->|"observed result"| B
    B --> S[("state.db · session and messages")]
    S -->|"completed session"| E["Select tool excerpts and redact"]
    E --> R["Explicit review model · one tool-free request"]
    R --> V["Check each quote against the cited excerpt"]
    E --> V
    V --> D[("debriefs.db · report and source fingerprints")]
    D --> U["CLI, local dashboard, Markdown and JSON"]
    S -->|"check cited sources again on read"| U
```

**During the session.** The harness supplies the model with the available tools, dispatches requested calls and returns their results to the model. A short read-only observation and a multi-turn investigation use the same conversation loop. The session store keeps tool messages alongside the conversation. The configured tools, runtime backend, and engagement settings determine what a particular run can do. [Agent loop](../../run_agent.py) · [Tool dispatch](../../model_tools.py) · [Session persistence](../../scarlight_state.py)

**At the keyboard or in the browser.** The source CLI starts a conversation with `scarlight chat`. The source dashboard starts its interactive Chat tab with `scarlight dashboard --tui`. A browser terminal connects over a local WebSocket to the terminal UI and its Python gateway. Both interfaces reach the same agent loop. The model can state a plan, use the task-list tool, or call another enabled tool directly. The observable record consists of messages, tool arguments, tool results and the final answer. The sidebar subscribes to tool events while a turn is running. [Dashboard terminal](../../web/src/pages/ChatPage.tsx) · [Tool activity sidebar](../../web/src/components/ChatSidebar.tsx) · [Terminal gateway](../../tui_gateway/server.py)

**After the session.** The reviewer opens the source database read-only. Each eligible tool message gets a reference such as `m12`. The user chooses a provider and can preview or narrow the excerpts. Only selected, redacted observations go to that provider. A fresh review asks for findings, remediation, counterevidence, citations, and open questions. Replaying the bundled example uses its recorded response. [Evidence selection](../../scarlight_review/report.py) · [Provider request](../../scarlight_review/provider.py)

**At verification and export.** Scarlight looks up each reference and searches its excerpt for the quoted text. It records a fingerprint of the original selected message locally. On reopening a report it compares that fingerprint against the current source, including text outside the displayed excerpt. It shows when a source changed or disappeared. A literal match can accompany an incorrect interpretation. An engineer must judge whether the evidence supports the finding and its suggested fix. The terminal, browser and downloads use the same report. [Report implementation](../../scarlight_review/report.py) · [Dashboard API](../../scarlight_review/web.py)

**Across sessions.** The full agent can save and retrieve reusable skills in its profile. The release includes a separate evaluation of two versioned review instructions. It compares recorded responses to three labeled cases and checks each citation. The evaluation exposes regressions as well as improvements. Its results describe those particular runs, and neither skill makes every judgment correctly. [Skill management](../../tools/skill_manager_tool.py) · [Evaluation inputs, outputs and rationale](../../scarlight_review/data/README.md)
