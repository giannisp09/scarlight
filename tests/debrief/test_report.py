import json
import sqlite3

import pytest

from scarlight_review.report import (
    build_report, list_sessions, load_report, read_saved_report, redact_excerpt, render_json, render_markdown,
    save_report, select_sources, session_sources,
)


@pytest.fixture()
def database(tmp_path):
    path = tmp_path / "state.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE sessions (id TEXT PRIMARY KEY, ended_at REAL, system_prompt TEXT);
            CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,
                                   content TEXT, timestamp REAL, reasoning TEXT);
            INSERT INTO sessions VALUES ('completed', 12, 'system_canary'), ('running', NULL, NULL);
            INSERT INTO messages VALUES (1,'completed','user','user_canary',1,NULL);
            INSERT INTO messages VALUES (2,'completed','tool',
                'Access logging is disabled.
DATABASE_PASSWORD=secret_canary
Contact security@example.org',2,'reasoning_canary');
            INSERT INTO messages VALUES (3,'completed','tool','No retained history.',3,NULL);
            INSERT INTO messages VALUES (4,'completed','assistant','assistant_canary',4,NULL);
        """)
        db.execute(
            "INSERT INTO messages VALUES (5,'completed','tool',?,5,NULL)",
            ("\x00json:" + json.dumps([
                {"type": "text", "text": "Allowed text."},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,private_canary"}},
            ]),),
        )
        db.execute(
            "INSERT INTO messages VALUES (6,'completed','tool',?,6,NULL)",
            (json.dumps({"stdout": "Build complete.", "environment": "unselected_canary"}),),
        )
    return path


def draft():
    return {
        "findings": [{
            "title": "Access logging",
            "observation": "The captured configuration disables access logs.",
            "remediation": "Enable access logs.",
            "citations": [{"source_id": "m2", "quote": "Access logging is disabled."}],
        }],
        "counterevidence": [{
            "observation": "Historical coverage is unavailable.",
            "citations": [{"source_id": "m3", "quote": "No retained history."}],
        }],
        "open_questions": ["How long was logging disabled?"],
    }


def build(sources, value=None):
    return build_report("completed", sources, draft() if value is None else value,
                        provider="test", model="recorded", skill_version="2")


def require_report(path, session_id, sources):
    report = load_report(path, session_id, sources)
    assert report is not None
    return report


def test_only_completed_tool_excerpts_are_read_without_modifying_database(database):
    original = database.read_bytes()
    assert list_sessions(database) == [{"id": "completed", "ended_at": 12}]
    sources = session_sources(database, "completed")
    assert set(sources) == {"m2", "m3", "m5", "m6"}
    assert sources["m5"] == "Allowed text."
    assert sources["m6"] == "Build complete."
    assert "canary" not in repr(sources)
    assert "example.org" not in repr(sources)
    with pytest.raises(ValueError, match="completed"):
        session_sources(database, "running")
    with pytest.raises(ValueError, match="not found"):
        session_sources(database, "missing")
    assert database.read_bytes() == original


@pytest.mark.parametrize("secret", [
    "Bearer mYsEcReT1234567", "Cookie: cred=mYsEcReT",
    "postgres://admin:mYsEcReT@host", "PERSONAL_ACCESS_TOKEN='mYsEcReT'",
    '{"password": "space separated mYsEcReT"}', "https://local/a?code=mYsEcReT",
    "-----BEGIN RSA PRIVATE KEY-----\nmYsEcReT\n-----END RSA PRIVATE KEY-----",
    "-----BEGIN PRIVATE KEY-----\nmYsEcReT",
    "/Users/mYsEcReT/Documents", "ghp_mYsEcReT1234567", "mYsEcReT@example.com",
])
def test_redacts_sensitive_text_and_is_idempotent(secret):
    redacted = redact_excerpt(secret)
    assert "mYsEcReT" not in redacted
    assert redact_excerpt(redacted) == redacted


@pytest.mark.parametrize("header", [
    "password: |", "'access_token': >-", "client_secret: |+2 # key material",
    '"api-key": >2-', "credentials:",
])
def test_indented_secret_blocks_preserve_following_yaml_sibling(header):
    text = "services:\n  - " + header + "\n      first-canary\n\n      second-canary\n    audit: enabled\n  - healthy"
    expected = "services:\n  - [redacted]\n    audit: enabled\n  - healthy"
    assert redact_excerpt(text) == expected


@pytest.mark.parametrize("option", [
    "--password fake-canary", "--TOKEN=fake-canary", '--api-key "fake canary"',
    "--client-secret='fake canary'", r'--password "fake \"canary\""', r"--password fake\ canary",
    "--token " + "\\" + "\n  fake-canary",
])
def test_cli_secret_options_preserve_neighbouring_evidence(option):
    assert redact_excerpt("client " + option + " --status okay\nlogging enabled") == (
        "client [redacted] --status okay\nlogging enabled"
    )


def test_no_credentials_in_saved_report_exports(database, tmp_path):
    text = "snapshot: valid\napi_token: |\n  first-canary\n  second-canary\nrun --password 'third-canary'\naudit: enabled"
    with sqlite3.connect(database) as db:
        db.execute("UPDATE messages SET content=? WHERE id=2", (text,))
    sources = session_sources(database, "completed")
    response = draft()
    response["findings"][0]["observation"] = text
    response["findings"][0]["citations"][0]["quote"] = "audit: enabled"
    saved = tmp_path / "debriefs.sqlite"
    save_report(saved, build(sources, response))
    review = require_report(saved, "completed", sources)
    for shared in (sources["m2"], render_json(review), render_markdown(review)):
        assert "canary" not in shared and "audit: enabled" in shared
    assert review["findings"][0]["citations"][0]["status"] == "citation matched"


def test_reports_are_projected_and_provider_status_is_not_trusted(database, tmp_path):
    sources = session_sources(database, "completed")
    value = draft()
    value["raw_history"] = "unselected_canary"
    value["findings"][0]["citations"][0]["status"] = "arbitrary"
    value["findings"][0]["citations"].append({"source_id": "m3", "quote": "48 hours"})
    value["counterevidence"][0]["citations"].append({"source_id": "m99", "quote": "missing"})
    out = build(sources, value)
    assert [c["status"] for c in out["findings"][0]["citations"]] == ["citation matched", "quote missing"]
    assert out["counterevidence"][0]["citations"][1]["status"] == "source missing"
    assert out["stale"] is False
    report_path = tmp_path / "subdir" / "reports.sqlite"
    save_report(report_path, out)
    assert render_json(require_report(report_path, "completed", sources)) == render_json(out)
    assert load_report(report_path, "other", sources) is None
    assert report_path.stat().st_mode & 0o077 == 0
    for exported in (render_markdown(out), render_json(out)):
        assert "citation matched" in exported and "quote missing" in exported and "source missing" in exported
        assert "How long was logging disabled?" in exported
        assert "canary" not in exported
        assert "_source_hashes" not in exported


def test_stale_on_changes_to_full_source_or_deletion(database, tmp_path):
    with sqlite3.connect(database) as db:
        db.execute("UPDATE messages SET content=content || ? WHERE id=2", ("x" * 8000,))
    report_path = tmp_path / "debriefs.sqlite"
    save_report(report_path, build(session_sources(database, "completed")))
    with sqlite3.connect(database) as db:
        db.execute("UPDATE messages SET content=content || '!' WHERE id=2")
        db.execute("DELETE FROM messages WHERE id=3")
    result = require_report(report_path, "completed", session_sources(database, "completed"))
    assert result["stale"]
    assert result["findings"][0]["citations"][0]["status"] == "source changed"
    assert result["counterevidence"][0]["citations"][0]["status"] == "source missing"
    assert result["counterevidence"][0]["citations"][0]["excerpt"] == ""
    assert "Stale debrief" in render_markdown(result)


def test_unbound_citation_stays_missing_even_if_source_becomes_available(database, tmp_path):
    value = draft()
    value["findings"][0]["citations"][0] = {"source_id": "m99", "quote": "server good"}
    path = tmp_path / "debriefs.sqlite"
    save_report(path, build(session_sources(database, "completed"), value))
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO messages VALUES (99,'completed','tool','server good',9,NULL)")
    report = require_report(path, "completed", session_sources(database, "completed"))
    assert not report["stale"]
    assert report["findings"][0]["citations"][0]["status"] == "source missing"
    assert report["findings"][0]["citations"][0]["excerpt"] == ""


def test_invalid_responses_are_rejected_without_overwriting_prior_report(database, tmp_path):
    path = tmp_path / "reviews.sqlite"
    sources = session_sources(database, "completed")
    good = build(sources)
    save_report(path, good)
    bad = draft()
    bad["findings"][0]["citations"] = {"quote": "malformed"}
    with pytest.raises(ValueError, match="citations"):
        save_report(path, build(sources, bad))
    assert render_json(require_report(path, "completed", sources)) == render_json(good)


def test_unsupported_claims_remain_visible_and_markdown_does_not_execute_markup(database):
    value = draft()
    value["findings"][0].update(title='<script>bad()</script>', citations=[])
    output = render_markdown(build(session_sources(database, "completed"), value))
    assert "<script>" not in output
    assert "No citations supplied." in output


def test_unavailable_state_is_not_created_and_empty_coverage_is_valid(tmp_path):
    missing = tmp_path / "missing.sqlite"
    assert list_sessions(missing) == []
    with pytest.raises(FileNotFoundError):
        session_sources(missing, "completed")
    assert not missing.exists()
    result = build({}, {"findings": [], "counterevidence": [], "open_questions": []})
    assert "No findings recorded." in render_markdown(result)


def test_subset_preserves_hash_and_blocks_access_to_unselected_source(database, tmp_path):
    path = tmp_path / "debriefs.sqlite"
    sources = session_sources(database, "completed")
    # m2 contains redacted material, so its original fingerprint differs from
    # a hash of the redacted excerpt. m3 is guessed in the counterevidence.
    selected = select_sources(sources, ["m2"])
    save_report(path, build(selected))
    loaded = require_report(path, "completed", sources)
    assert not loaded["stale"]
    assert loaded["findings"][0]["citations"][0]["status"] == "citation matched"
    unbound = loaded["counterevidence"][0]["citations"][0]
    assert unbound["status"] == "source missing"
    assert unbound["excerpt"] == ""


def test_colliding_redacted_session_ids_do_not_share_reports(tmp_path):
    path = tmp_path / "reviews.sqlite"
    for session, version in (("first@example.org", "v1"), ("second@example.org", "v2")):
        record = build_report(session, {}, draft(), provider="test", model="recorded", skill_version=version)
        assert "@example.org" not in render_json(record)
        save_report(path, record)
    assert require_report(path, "first@example.org", {})["skill_version"] == "v1"
    assert require_report(path, "second@example.org", {})["skill_version"] == "v2"


@pytest.mark.parametrize("event", ["reopen", "delete", "remove database"])
@pytest.mark.parametrize("had_evidence", [True, False])
def test_read_saved_report_after_source_disappears(tmp_path, database, event, had_evidence):
    path = tmp_path / "reviews.sqlite"
    assert read_saved_report(database, path, "completed") is None
    value = draft() if had_evidence else {"findings": [], "counterevidence": [], "open_questions": []}
    save_report(path, build(session_sources(database, "completed"), value))
    if event == "remove database":
        database.unlink()
    else:
        with sqlite3.connect(database) as db:
            if event == "reopen":
                db.execute("UPDATE sessions SET ended_at=NULL WHERE id='completed'")
            else:
                db.execute("DELETE FROM sessions WHERE id='completed'")
    saved = read_saved_report(database, path, "completed")
    assert saved is not None and saved["stale"]
    if had_evidence:
        citation = saved["findings"][0]["citations"][0]
        assert citation["status"] == "source missing" and not citation["excerpt"]
    assert read_saved_report(database, path, "unknown") is None
    with pytest.raises((FileNotFoundError, ValueError)):
        session_sources(database, "completed")


def test_corrupt_database_errors_are_distinct_from_unavailable_session(tmp_path, database):
    path = tmp_path / "reviews.sqlite"
    save_report(path, build(session_sources(database, "completed")))
    database.write_bytes(b"not sqlite")
    with pytest.raises(sqlite3.DatabaseError):
        read_saved_report(database, path, "completed")
    with pytest.raises(ValueError, match="Invalid SQLite database path"):
        read_saved_report(tmp_path, path, "completed")
