"""Command line access to the same review records served by the dashboard."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .paths import report_db, review_home, state_db


def add_debrief_parser(subparsers):
    parser = subparsers.add_parser("debrief", help="Review evidence from a completed session")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Inspect the bundled offline recording")
    source.add_argument("--score", action="store_true", help="Rescore the recorded skill comparison offline")
    source.add_argument("--list", action="store_true", help="List completed session IDs")
    source.add_argument("session_id", nargs="?", help="Completed session ID")
    parser.add_argument("--provider", metavar="PROFILE", help="Generate a fresh debrief using this model profile")
    parser.add_argument("--preview", action="store_true", help="Show the selected excerpts and destination without sending")
    parser.add_argument("--source", action="append", metavar="ID", help="Include this source ID (repeatable)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", type=Path, help="Write the report to this file (default: stdout)")
    parser.set_defaults(func=cmd_debrief)
    return parser


def _debrief_text(args):
    from . import evaluation, provider, report

    if not args.session_id and (args.provider or args.preview):
        raise ValueError("--provider and --preview require a completed session ID")
    if args.source and not args.provider:
        raise ValueError("--source requires a session ID and an explicit provider.")
    if args.score:
        scores = evaluation.score_recordings()
        if args.format == "json":
            return json.dumps(scores, ensure_ascii=False, indent=2)
        return evaluation.render_scores(scores)
    if args.demo:
        record = evaluation.demo_report()
    else:
        home = review_home()
        if args.list:
            sessions = report.list_sessions(state_db(home))
            if args.format == "json":
                return json.dumps(sessions, ensure_ascii=False, indent=2)
            return "\n".join(s["id"] for s in sessions) or "No completed sessions."
        if args.preview and not args.provider:
            raise ValueError("Choose the intended destination with --provider PROFILE --preview.")
        if args.provider:
            sources = report.session_sources(state_db(home), args.session_id)
            profile = provider.get_profile(home, args.provider)
            if args.source:
                try:
                    sources = report.select_sources(sources, args.source)
                except KeyError:
                    raise ValueError("An indicated source is unavailable. Use --preview to see eligible IDs.") from None
            print(f"Review destination: {profile.name} / {profile.model} at {profile.base_url} "
                  f"({len(sources)} selected excerpts)", file=sys.stderr, flush=True)
            if args.preview:
                return json.dumps(sources, ensure_ascii=False, indent=2)
            if not sources:
                raise ValueError("This session has no shareable tool observations.")
            draft = provider.generate(profile, sources)
            record = report.build_report(args.session_id, sources, draft, provider=profile.name,
                                         model=profile.model, skill_version="v2")
            report.save_report(report_db(home), record)
        record = report.read_saved_report(state_db(home), report_db(home), args.session_id)
        if record is None:
            raise ValueError("No saved debrief. Generate one with --provider PROFILE.")
    return report.render_json(record) if args.format == "json" else report.render_markdown(record)


def cmd_debrief(args):
    try:
        result = _debrief_text(args).rstrip("\n") + "\n"
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print(f"Scarlight debrief: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


def main():
    parser = argparse.ArgumentParser(prog="scarlight", description=__doc__)
    parser.add_argument("--version", "-V", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    add_debrief_parser(commands)
    dashboard = commands.add_parser("dashboard", help="Open the local session review dashboard")
    dashboard.add_argument("--port", type=int, default=9119)
    args = parser.parse_args()
    if args.command == "dashboard":
        try:
            from .web import serve
        except ModuleNotFoundError as exc:
            if exc.name not in {"fastapi", "uvicorn", "starlette"}:
                raise
            parser.exit(1, "The dashboard requires the web extra. Install the review wheel with [web].\n")
        serve(port=args.port)
    else:
        args.func(args)


if __name__ == "__main__":
    main()
