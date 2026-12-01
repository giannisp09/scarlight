# Scarlight

Scarlight is a security agent with a read-only debrief for completed sessions. Open a finding, inspect the excerpt it cites, and hand the report to the engineer responsible for the fix.

![Scarlight showing a finding about disabled access logging alongside the cited configuration snapshot](docs/debrief/dashboard.png)

**[Read the sample report](docs/debrief/sample.md)** · **[How Scarlight works](docs/debrief/architecture.md)** · **[Inspect the recorded skill comparison](scarlight_review/data/README.md)** · **[GitHub releases](https://github.com/giannisp09/scarlight/releases)**

## Try the release

Download the Scarlight Review wheel from the release assets. In that directory, create a dedicated environment with Python 3.11 or newer. The review wheel and the full agent both provide a `scarlight` command, so install them in separate environments.

```sh
python3 -m venv .review-venv
source .review-venv/bin/activate
python -m pip install "./scarlight_review-1.2.0-py3-none-any.whl[web]"
```

On Windows use `py -3.11 -m venv .review-venv` and activate it with `.review-venv\Scripts\Activate.ps1`. To build the wheel from a clone, run `python3 scripts/build_review_wheel.py` with Node.js 22+ and uv installed, then use the wheel in `dist/`.

### Terminal quickstart

```sh
scarlight debrief --demo
```

The sample contains a configuration snapshot showing disabled access logging. Follow the citation to see the line the agent used. The prior state and the duration are open questions. Replaying the sample works offline after installation.

### Browser quickstart

```sh
scarlight dashboard
```

Open **http://127.0.0.1:9119** and select **Open sample session**. Select a citation to inspect the excerpt. **Markdown** and **JSON** download the same report available in the terminal. **Skill comparison** shows both recorded drafts, their scores, and the prompt change.

## Review a completed session

The review reads the existing Scarlight SQLite session store and saves debriefs beside it. Set `SCARLIGHT_HOME` to select an alternate profile directory. In the full agent dashboard, completed sessions have a **Debrief** action.

Configure an OpenAI-compatible chat-completions endpoint in the active profile’s `config.yaml`. For example, this profile selects an Ollama model already installed locally.

```yaml
providers:
  local-review:
    base_url: http://127.0.0.1:11434/v1
    default_model: qwen3:4b-instruct
```

OpenRouter and OpenAI profiles using their standard endpoints can use `OPENROUTER_API_KEY` and `OPENAI_API_KEY` respectively. Custom hosted profiles use an HTTPS endpoint and a `key_env` setting that names the environment variable holding the API credential. The CLI prints the destination before sending. Preview the excerpts first, or select individual sources in the dashboard.

```sh
scarlight debrief --list
scarlight debrief SESSION_ID --provider local-review --preview
scarlight debrief SESSION_ID --provider local-review
scarlight debrief SESSION_ID --output debrief.md
```

Repeat `--source ID` to choose particular excerpts when previewing or generating. A fresh review sends selected, redacted tool output to the chosen provider. Reopening a saved report checks its citations against the current source. Selection uses up to 32 eligible tool messages in chronological order, 3,000 characters per excerpt and 32,000 characters overall. Redaction masks common credential formats. Inspect the preview for context-specific secrets before using a hosted provider. A matched citation establishes that the quoted text occurs in that source. Review the interpretation, counterevidence, and proposed remediation before acting.

## Evaluate a skill change

```sh
scarlight debrief --score
```

This rescores genuine model recordings offline. The comparison includes expected findings recovered, unsupported findings, exact citation matches, and the cases where a skill regressed. Contributors can add a labeled synthetic case or propose a change to the review instructions. [Evaluation and reproduction](scarlight_review/data/README.md)

## Start a live agent session

From the full [source installation](CONTRIBUTING.md#development-setup) with a configured model, run `scarlight chat` for an interactive terminal session. To use the browser on macOS or Linux, install Node.js and npm, then run:

```sh
scarlight dashboard --tui
```

Open **Chat** to give the agent a task. The chat terminal shows the conversation, and the sidebar lists tool calls as they run. Open **Sessions** to inspect saved messages. A completed session can then be debriefed. The standalone Review wheel starts at this last step.

## Agent and project

The source checkout provides the full agent, its existing `scarlight sessions export` command, and the integrated review workflow. For source installation and the test suite, see the [contributor guide](CONTRIBUTING.md) and the [Windows installer](scripts/install.ps1). The standalone release wheel contains the session review CLI and browser application.

In the full agent, an explicit engagement configuration restricts targets. Without an engagement file, a session runs unscoped. Set `SCARLIGHT_ENGAGEMENT` to select a specific file. A missing or invalid file at that path stops the session. See the [security policy](SECURITY.md) and [authorized use policy](CODE_OF_USE.md).

Scarlight is derived from Hermes Agent. The project is distributed under Apache-2.0 with upstream attribution in [NOTICE](NOTICE). The debrief’s evidence links and visible review gaps are inspired by [ARTEX](https://github.com/BaaRai/ARTEX).
