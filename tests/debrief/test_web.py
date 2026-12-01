"""Debrief dashboard integration, including pre-send consent and export parity."""

import json
import re
import sqlite3

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from scarlight_review import evaluation, provider, report, web


@pytest.fixture
def local_ui(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "index.html").write_text(
        '<meta name="scarlight-token" content="__SCARLIGHT_REVIEW_TOKEN__" />',
        encoding="utf-8",
    )
    client = TestClient(web.create_app(tmp_path, assets), base_url="http://127.0.0.1")
    root = client.get("/")
    token = re.search('content="([^"]+)"', root.text)[1]
    client.headers["X-Scarlight-Session-Token"] = token
    return tmp_path, client


def test_local_dashboard_limits_access(local_ui):
    _, client = local_ui
    assert client.get("/", headers={"host": "foreign.example"}).status_code == 400
    assert client.get("/api/debrief/sessions").json() == []
    assert client.get("/api/config").status_code == 404
    assert (
        client.get(
            "/api/debrief/sessions", headers={"X-Scarlight-Session-Token": ""}
        ).status_code
        == 401
    )


def test_web_preview_generate_and_export(local_ui, monkeypatch):
    home, client = local_ui
    path = home / "state.db"
    with sqlite3.connect(path) as con:
        con.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY, ended_at INTEGER);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, timestamp INTEGER, content TEXT);
            INSERT INTO sessions VALUES ('completed', 10), ('active', NULL);
        """)
        source = json.dumps([
            {
                "type": "text",
                "text": "Access logging is disabled. Bearer sk-01234567890123456789012345",
            },
            {"type": "image_url", "image_url": {"url": "private-image"}},
        ])
        con.executemany(
            "INSERT INTO messages VALUES (?,?,?,?,?)",
            [
                (1, "completed", "tool", 1, "\x00json:" + source),
                (2, "completed", "tool", 2, "Unselected annotations"),
                (3, "completed", "assistant", 3, "private-assistant"),
            ],
        )
    local = provider.Profile("profile", "sample-model", "http://127.0.0.1:8080/v1")
    monkeypatch.setattr(provider, "profiles", lambda _: [local])
    sent = []

    def make_draft(profile, sources, skill_version):
        sent.append((profile, sources, skill_version))
        return {
            "findings": [
                {
                    "title": "Access logs",
                    "observation": "Disabled at capture.",
                    "remediation": "Turn on access logs.",
                    "citations": [
                        {"source_id": "m1", "quote": "Access logging is disabled."}
                    ],
                }
            ],
            "counterevidence": [
                {
                    "observation": "Untested",
                    "citations": [
                        {"source_id": "m2", "quote": "Unselected annotations"}
                    ],
                }
            ],
            "open_questions": ["When did the change occur?"],
        }

    monkeypatch.setattr(provider, "generate", make_draft)
    url = "/api/debrief/sessions/completed"
    selected = {"source_ids": ["m1"], "provider": "profile"}
    assert client.get("/api/debrief/sessions/active").status_code == 404
    data = client.get(url).json()
    assert data["report"] is None
    assert data["profiles"][0]["model"] == "sample-model"
    # Viewing and previewing are local and exclude raw metadata.
    preview = client.post(url + "/preview", json=selected).json()
    for private in [
        "private-image",
        "private-assistant",
        "sk-01234567890123456789012345",
        "Unselected annotations",
    ]:
        assert private not in json.dumps(preview)
    assert not sent
    assert (
        client.post(
            url + "/generate", json={**selected, "fingerprint": "0" * 64}
        ).status_code
        == 409
    )
    assert not sent
    response = client.post(
        url + "/generate", json={**selected, "fingerprint": preview["fingerprint"]}
    )
    assert response.status_code == 200
    assert list(sent[0][1]) == ["m1"]
    view = response.json()
    assert not view["stale"]
    assert view["findings"][0]["citations"][0]["status"] == "citation matched"
    unbound = view["counterevidence"][0]["citations"][0]
    assert unbound["status"] == "source missing" and not unbound["excerpt"]
    assert client.get(url + "/export/json").json() == view
    sources = report.session_sources(path, "completed")
    saved = report.load_report(home / "debriefs.db", "completed", sources)
    assert client.get(url + "/export/markdown").text == report.render_markdown(saved)
    with sqlite3.connect(path) as con:
        con.execute(
            "UPDATE messages SET content='Access logging is enabled.' WHERE id=1"
        )
    assert client.get(url).json()["report"]["stale"]
    assert (
        client.post(
            url + "/generate", json={**selected, "fingerprint": preview["fingerprint"]}
        ).status_code
        == 409
    )
    assert len(sent) == 1
    # Previously reviewed sessions remain available even after source removal
    # or reopening. Preview and generation continue requiring completion.
    for change in (
        "UPDATE sessions SET ended_at=NULL WHERE id='completed'",
        "DELETE FROM sessions WHERE id='completed'",
    ):
        with sqlite3.connect(path) as con:
            con.execute(change)
        response = client.get(url)
        assert response.status_code == 200
        assert response.json()["sources"] == {}
        assert response.json()["report"]["stale"]
        assert client.get(url + "/export/json").json()["stale"]
        assert client.post(url + "/preview", json=selected).status_code == 404
        assert (
            client.post(
                url + "/generate",
                json={**selected, "fingerprint": preview["fingerprint"]},
            ).status_code
            == 404
        )
    assert len(sent) == 1


def test_session_lookup_beyond_first_page(local_ui):
    home, client = local_ui
    with sqlite3.connect(home / "state.db") as con:
        con.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY, ended_at INTEGER);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, timestamp INTEGER, content TEXT);
        """)
        con.executemany(
            "INSERT INTO sessions VALUES (?,?)", [(f"s-{i}", i) for i in range(201)]
        )
    listing = client.get("/api/debrief/sessions").json()
    assert len(listing) == 200 and not any(s["id"] == "s-0" for s in listing)
    assert client.get("/api/debrief/sessions/s-0").status_code == 200


def test_recorded_views_match_shared_export_and_scores(local_ui):
    _, client = local_ui
    record = evaluation.demo_report()
    assert client.get("/api/debrief/demo").json() == json.loads(
        report.render_json(record)
    )
    assert client.get(
        "/api/debrief/demo/export/markdown"
    ).text == report.render_markdown(record)
    assert client.get("/api/debrief/demo/export/json").text == report.render_json(
        record
    )
    assert client.get("/api/debrief/scores").json() == evaluation.score_recordings()
