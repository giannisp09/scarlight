"""A finished CLI query should be available to the read-only debrief."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import cli
from scarlight_state import SessionDB


@pytest.mark.parametrize("quiet", [True, False])
def test_query_finishes_its_own_session(monkeypatch, tmp_path, quiet):
    db = SessionDB(tmp_path / "state.db")
    agent = Mock()
    agent.max_iterations = 4

    def init_agent(frontend, **kwargs):
        agent.session_id = frontend.session_id
        frontend.agent = agent
        db.create_session(agent.session_id, "cli")
        frontend._session_db = db
        return True

    agent.run_conversation.return_value = {
        "completed": True, "final_response": "Read the supplied workflow.", "messages": [],
    }
    monkeypatch.setattr(cli.ScarlightCLI, "_init_agent", init_agent)
    monkeypatch.setattr(cli.ScarlightCLI, "_ensure_runtime_credentials", lambda self: True)
    monkeypatch.setattr(cli.ScarlightCLI, "_resolve_turn_agent_config", lambda *a: {
        "signature": None, "model": "recorded", "runtime": {},
    })
    monkeypatch.setattr(cli.ScarlightCLI, "_show_security_advisories", lambda self: None)
    monkeypatch.setattr("agent.title_generator.maybe_auto_title", lambda *a, **k: None)
    monkeypatch.setattr("atexit.register", lambda *a: None)
    monkeypatch.setattr("signal.signal", lambda *a: None)

    try:
        if quiet:
            with pytest.raises(SystemExit) as exit_status:
                cli.main(query="Read the workflow.", quiet=True, toolsets=[])
            assert exit_status.value.code == 0
        else:
            cli.main(query="Read the workflow.", quiet=False, toolsets=[])
        agent.run_conversation.assert_called_once()
        assert db.get_session(agent.session_id)["end_reason"] == "cli_close"
    finally:
        db.close()


@pytest.mark.parametrize("flags", [
    {"completed": False}, {"completed": True, "partial": True},
    {"completed": True, "failed": True}, {"completed": True, "interrupted": True},
])
def test_unsuccessful_query_stays_open(flags):
    frontend = SimpleNamespace(_session_db=Mock(), agent=SimpleNamespace(session_id="new"), _resumed=False)
    cli.ScarlightCLI._finish_single_query(frontend, "new", flags)
    frontend._session_db.end_session.assert_not_called()


def test_resumed_session_is_only_finished_when_this_query_created_a_continuation():
    frontend = SimpleNamespace(_session_db=Mock(), agent=SimpleNamespace(session_id="shared"), _resumed=True)
    cli.ScarlightCLI._finish_single_query(frontend, "shared", {"completed": True})
    frontend._session_db.end_session.assert_not_called()
    frontend.agent.session_id = "continuation"
    cli.ScarlightCLI._finish_single_query(frontend, "shared", {"completed": True})
    frontend._session_db.end_session.assert_called_once_with("continuation", "cli_close")
