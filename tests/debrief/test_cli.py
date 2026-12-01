"""The installed entry point and the agent's subcommand share this parser."""

import argparse
import json

import pytest

from scarlight_review.cli import add_debrief_parser


def run_cli(*arguments):
    parser = argparse.ArgumentParser()
    add_debrief_parser(parser.add_subparsers(required=True))
    args = parser.parse_args(["debrief", *arguments])
    args.func(args)


def test_empty_home_and_demo_do_not_create_session_store(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "empty-profile"
    monkeypatch.setenv("SCARLIGHT_HOME", str(empty))
    run_cli("--list", "--format", "json")
    assert json.loads(capsys.readouterr().out) == []
    run_cli("--demo", "--format", "json")
    sample = json.loads(capsys.readouterr().out)
    assert sample["findings"]
    assert sample["open_questions"]
    assert not empty.exists()


def test_demo_cannot_send_to_a_provider(capsys):
    with pytest.raises(SystemExit) as exc:
        run_cli("--demo", "--provider", "hosted")
    assert exc.value.code == 1
    assert "require a completed session" in capsys.readouterr().err


def test_output_file_matches_stdout(tmp_path, capsys):
    path = tmp_path / "report.md"
    run_cli("--demo")
    stdout = capsys.readouterr().out
    run_cli("--demo", "--output", str(path))
    assert path.read_text(encoding="utf-8") == stdout


def test_rescore_is_offline(capsys):
    run_cli("--score", "--format", "json")
    assert json.loads(capsys.readouterr().out)["cases"]
