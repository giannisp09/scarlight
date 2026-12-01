"""Read-only evidence selection and versioned, reproducible session debriefs."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
import html
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

MAX_EXCERPT = 3000
MAX_MESSAGES = 32
MAX_SOURCE_CHARS = 32_000
_SOURCE_ID = re.compile(r"m[1-9][0-9]{0,18}\Z")
_MARKER = "[redacted]"

# Scrub values on both sides of the model boundary. For unstructured output
# omit the entire remainder of a credential-bearing line, including spaces.
_SECRET_KEY = (
    r"(?:[\w.-]*(?:api[_-]?key|token|password|passwd|secret|credential|private[_-]?key|"
    r"authorization|cookie|passphrase|access[_-]?key)[\w.-]*|auth|pwd|signature|session[_-]?id)"
)
_SECRET_LINE = re.compile(
    rf"""(?im)(?<![\w.-])["']?{_SECRET_KEY}["']?[ \t]*[:=][ \t]*[^\n]*"""
)
_YAML_SECRET_HEADER = re.compile(
    rf"""(?ix)^(?P<prefix>[ \t]*(?:-[ \t]+)*)
         ["']?{_SECRET_KEY}["']?[ \t]*:[ \t]*
         (?:[|>](?:[1-9][+-]?|[+-][1-9]?)?[ \t]*)?(?:\#.*)?$"""
)
# Treat a quoted, escaped, or concatenated shell word as a single value.
_SHELL_WORD = r"""(?:'[^']*(?:'|\Z)|"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|\\[\s\S]|[^\s'"\\;&|<>])+"""
_SECRET_OPTION = re.compile(
    rf"(?i)(?<![\w-])--{_SECRET_KEY}(?:[ \t]*=[ \t]*|[ \t]+)(?:\\\n[ \t]*)*{_SHELL_WORD}"
)
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [^-\r\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)"
)
_BEARER = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9_.=+/:~-]{4,}")
_KNOWN_TOKEN = re.compile(
    r"(?<!\w)(?:(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|hf_|pypi-|npm_|"
    r"gsk_|sk_live_|sk_test_|rk_live_|AIza|AKIA|ASIA|SG\.)[A-Za-z0-9._=-]{6,}"
    r"|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)"
)
_USERINFO = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^\s/@]+@")
_QUERY = re.compile(r"(?i)(https?://[^\s?#<>]+)\?[^\s<>]+")
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_USER_PATH = re.compile(r"(?i)((?:/Users/|/home/|[A-Z]:\\Users\\))[^/\\\s]+")
_PHONE = re.compile(r"(?<!\w)\+\d[\d ()-]{7,}\d(?!\w)")
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_TEXT_FIELDS = ("text", "output", "stdout", "stderr", "content", "result", "message")


def _redact_yaml_blocks(text: str) -> str:
    """Consume a credential field's indented YAML content, retaining the siblings."""
    lines = []
    parent_indent = None
    for line in text.split("\n"):
        if parent_indent is not None:
            if not line.strip() or len(line) - len(line.lstrip(" \t")) > parent_indent:
                continue
            parent_indent = None
        header = _YAML_SECRET_HEADER.fullmatch(line)
        if header:
            prefix = header["prefix"]
            parent_indent = len(prefix)
            lines.append(prefix + _MARKER)
        else:
            lines.append(line)
    return "\n".join(lines)


def redact_excerpt(text: str) -> str:
    """Mask common credentials and personal identifiers in reviewable text."""
    text = _PRIVATE_KEY.sub(_MARKER, text)
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _redact_yaml_blocks(text)
    text = _SECRET_OPTION.sub(_MARKER, text)
    text = _QUERY.sub(r"\1?[redacted]", text)
    text = _USERINFO.sub(r"\1[redacted]@", text)
    for pattern in (_SECRET_LINE, _BEARER, _KNOWN_TOKEN, _EMAIL, _PHONE, _IP):
        text = pattern.sub(_MARKER, text)
    return _USER_PATH.sub(r"\1[redacted]", text)


class _SessionSources(dict[str, str]):
    """Hashes of full, selected message bodies never leave the local store."""
    def __init__(self) -> None:
        super().__init__()
        self.digests: dict[str, str] = {}


class SessionUnavailable(ValueError):
    """No completed source session is currently available for this ID."""


def _state_db(path: Path) -> sqlite3.Connection:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("Session database was not found.")
    if not path.is_file():
        raise ValueError("Invalid SQLite database path.")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only=ON")
    return connection


def list_sessions(db_path: Path) -> list[dict]:
    """List completed sessions. Private titles, prompts and model config stay local."""
    if not Path(db_path).exists():
        return []
    with closing(_state_db(db_path)) as connection:
        rows = connection.execute(
            "SELECT id, ended_at FROM sessions WHERE ended_at IS NOT NULL "
            "ORDER BY ended_at DESC, id LIMIT 200"
        )
        return [{"id": session_id, "ended_at": ended_at} for session_id, ended_at in rows]


def _text_content(value: Any) -> str:
    # Structured tool messages sometimes include image data, tool arguments,
    # environment snapshots or reasoning. Only their display-text fields apply.
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(
            _text_content(part["text"]) for part in value
            if isinstance(part, dict) and part.get("type") in ("text", "output_text")
            and isinstance(part.get("text"), str)
        )
    if isinstance(value, dict):
        return "\n".join(_text_content(value[key]) for key in _TEXT_FIELDS if key in value)
    return ""


def _excerpt_of(content: str) -> str:
    encoded = content.startswith("\x00json:")
    if encoded:
        content = content[6:]
    if encoded or content.lstrip().startswith(("{", "[")):
        try:
            content = _text_content(json.loads(content))
        except (ValueError, RecursionError):
            if encoded:
                return ""
    return redact_excerpt(content).strip()[:MAX_EXCERPT]


def session_sources(db_path: Path, session_id: str) -> dict[str, str]:
    """Select bounded excerpts from a completed session, without executing tools."""
    sources = _SessionSources()
    with closing(_state_db(db_path)) as connection:
        connection.execute("BEGIN")
        session = connection.execute(
            "SELECT ended_at FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if session is None:
            raise SessionUnavailable("Session was not found.")
        if session[0] is None:
            raise SessionUnavailable("The session must be completed before creating a debrief.")
        rows = connection.execute(
            "SELECT id, content FROM messages WHERE session_id = ? AND role = 'tool' "
            "AND typeof(content) = 'text' AND length(cast(content AS blob)) BETWEEN 1 AND 262144 "
            "ORDER BY timestamp, id", (session_id,)
        )
        remaining = MAX_SOURCE_CHARS
        for message_id, content in rows:
            excerpt = _excerpt_of(content)[:remaining]
            if excerpt:
                source_id = f"m{message_id}"
                sources[source_id] = excerpt
                sources.digests[source_id] = _hash(content)
                remaining -= len(excerpt)
                if len(sources) == MAX_MESSAGES or not remaining:
                    break
    return sources


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _digest(sources: dict[str, str], key: str) -> str | None:
    if key not in sources:
        return None
    if isinstance(sources, _SessionSources):
        return sources.digests[key]
    return _hash(sources[key])


def select_sources(sources: dict[str, str], ids: Iterable[str]) -> dict[str, str]:
    """Filter the approved excerpts while retaining their local source hashes."""
    selection = _SessionSources()
    for key in ids:
        selection[key] = sources[key]
        selection.digests[key] = sources.digests[key] if isinstance(sources, _SessionSources) else _hash(selection[key])
    return selection


def _object(value: Any) -> dict:
    if not isinstance(value, dict):
        raise ValueError("The debrief contains an invalid object.")
    return value


def _text(value: Any, label: str, limit: int = 2000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"The debrief contains an invalid {label}.")
    cleaned = redact_excerpt(value.strip()).strip()
    if not cleaned:
        raise ValueError(f"The debrief contains an empty {label}.")
    return cleaned


def _items(obj: dict, key: str, maximum: int = 32) -> list:
    values = obj.get(key)
    if not isinstance(values, list) or len(values) > maximum:
        raise ValueError(f"The debrief contains an invalid {key} list.")
    return values


def _cite(citation: dict, sources: dict, digests: dict, *, recheck: bool) -> dict:
    key = citation.get("source_id")
    if not isinstance(key, str) or not _SOURCE_ID.fullmatch(key):
        raise ValueError("The debrief contains an invalid source ID.")
    quote = _text(citation.get("quote"), "citation quote", 1000)
    # An unbound citation cannot acquire access to an unselected source later,
    # even when the model guessed an actual message ID from the same session.
    if recheck and digests.get(key) is None:
        return {"source_id": key, "quote": quote, "status": "source missing", "excerpt": ""}
    current = _digest(sources, key)
    if not recheck:
        digests[key] = current
    source = redact_excerpt(sources.get(key, ""))
    offset = source.find(quote)
    if current is None:
        status = "source missing"
    elif digests.get(key) != current:
        status = "source changed"
    elif offset == -1 or not quote.replace(_MARKER, "").strip():
        status = "quote missing"
    else:
        status = "citation matched"
    if offset == -1:
        context = source[:240]
    else:
        context = source[max(0, offset - 100):offset + len(quote) + 100]
    return {"source_id": key, "quote": quote, "status": status, "excerpt": context}


def _report(session_id: str, sources: dict[str, str], draft: dict, *, provider: str,
            model: str, skill_version: str, saved_hashes: dict | None) -> dict:
    _object(draft)
    digests = {} if saved_hashes is None else dict(saved_hashes)
    report: dict[str, Any] = {
        "schema_version": 1, "session_id": _text(session_id, "session ID", 255),
        "provider": _text(provider, "provider", 255), "model": _text(model, "model", 255),
        "skill_version": _text(skill_version, "skill version", 255),
    }
    for key, fields in (("findings", ("title", "observation", "remediation")),
                        ("counterevidence", ("observation",))):
        entries = []
        for raw in _items(draft, key):
            item = _object(raw)
            entry: dict[str, Any] = {field: _text(item.get(field), field) for field in fields}
            entry["citations"] = [
                _cite(_object(cite), sources, digests, recheck=saved_hashes is not None)
                for cite in _items(item, "citations", 16)
            ]
            entries.append(entry)
        report[key] = entries
    report["open_questions"] = [_text(question, "question") for question in _items(draft, "open_questions")]
    report["stale"] = any(digest is not None and _digest(sources, key) != digest for key, digest in digests.items())
    report["_source_hashes"] = digests
    report["_session_key"] = _hash(session_id)
    return report


def build_report(session_id: str, sources: dict[str, str], draft: dict, *,
                 provider: str, model: str, skill_version: str) -> dict:
    """Validate the model's draft and derive citation statuses locally."""
    return _report(session_id, sources, draft, provider=provider, model=model,
                   skill_version=skill_version, saved_hashes=None)


def save_report(report_db_path: Path, report: dict) -> None:
    path = Path(report_db_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # SQLite uses this file's permissions for transient journal files too.
    path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS debriefs (session_id TEXT PRIMARY KEY, record TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO debriefs VALUES (?, ?) ON CONFLICT(session_id) DO UPDATE SET record=excluded.record",
            (report["_session_key"], json.dumps(report, ensure_ascii=False))
        )


def load_report(report_db_path: Path, session_id: str, sources: dict[str, str]) -> dict | None:
    if not Path(report_db_path).exists():
        return None
    with closing(_state_db(report_db_path)) as connection:
        if not connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='debriefs'"
        ).fetchone():
            return None
        row = connection.execute("SELECT record FROM debriefs WHERE session_id=?", (_hash(session_id),)).fetchone()
    if row is None:
        return None
    try:
        record = _object(json.loads(row[0]))
        if record.get("schema_version") != 1 or record.get("_session_key") != _hash(session_id):
            raise ValueError
        return _report(session_id, sources, record, provider=record["provider"], model=record["model"],
                       skill_version=record["skill_version"], saved_hashes=_object(record["_source_hashes"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("The saved debrief is damaged or incompatible.") from exc


def read_saved_report(state_db_path: Path, report_db_path: Path, session_id: str) -> dict | None:
    """Read an existing review even after its source was reopened or pruned."""
    if not Path(report_db_path).exists():
        return None
    try:
        sources = session_sources(state_db_path, session_id)
    except (FileNotFoundError, SessionUnavailable):
        report = load_report(report_db_path, session_id, {})
        if report is not None:
            # Even a record with zero citations is stale when the original
            # completed session can no longer be consulted.
            report["stale"] = True
        return report
    return load_report(report_db_path, session_id, sources)


def render_json(report: dict) -> str:
    fields = ("schema_version", "session_id", "provider", "model", "skill_version", "stale",
              "findings", "counterevidence", "open_questions")
    return json.dumps({key: report[key] for key in fields}, indent=2, ensure_ascii=False) + "\n"


def _prose(value: str) -> str:
    # Disallow HTML, remote images, links and markup from untrusted model prose.
    return re.sub(r"([\\`*{}\[\]<>#!|~])", r"\\\1", html.escape(" ".join(value.splitlines())))


def _citations(citations: list[dict]) -> list[str]:
    if not citations:
        return ["**Evidence:** No citations supplied.", ""]
    lines = []
    for citation in citations:
        lines.extend([f"**{citation['source_id']} · {citation['status']}**", "",
                      "Quoted text:", ""])
        lines.extend("    " + line for line in citation["quote"].splitlines())
        if citation["excerpt"] and citation["excerpt"] != citation["quote"]:
            lines.extend(["", "Source excerpt:", ""])
            lines.extend("    " + line for line in citation["excerpt"].splitlines())
        lines.append("")
    return lines


def render_markdown(report: dict) -> str:
    lines = [
        "# Session debrief", "", f"- **Session:** {_prose(report['session_id'])}",
        f"- **Provider / model:** {_prose(report['provider'])} / {_prose(report['model'])}",
        f"- **Review skill:** {_prose(report['skill_version'])}", ""
    ]
    if report["stale"]:
        lines.extend(["**Stale debrief.** The cited source material has changed since this review.", ""])
    lines.extend(["## Findings", ""])
    for finding in report["findings"]:
        lines.extend(["### " + _prose(finding["title"]), "", _prose(finding["observation"]), "",
                      "**Remediation:** " + _prose(finding["remediation"]), ""])
        lines.extend(_citations(finding["citations"]))
    if not report["findings"]:
        lines.extend(["No findings recorded.", ""])
    lines.extend(["## Counterevidence", ""])
    for item in report["counterevidence"]:
        lines.extend([_prose(item["observation"]), ""])
        lines.extend(_citations(item["citations"]))
    if not report["counterevidence"]:
        lines.extend(["No counterevidence recorded.", ""])
    lines.extend(["## Open questions", ""])
    lines.extend("- " + _prose(question) for question in report["open_questions"])
    if not report["open_questions"]:
        lines.append("No open questions recorded.")
    return "\n".join(lines).rstrip() + "\n"
