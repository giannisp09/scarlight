"""Paths shared by the standalone review CLI and the dashboard."""

import os
import re
from pathlib import Path


def review_home() -> Path:
    override = os.environ.get("SCARLIGHT_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    root = Path.home() / ".scarlight"
    try:
        active = (root / "active_profile").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return root
    if active and active != "default" and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", active):
        return root / "profiles" / active
    return root


def state_db(home: Path) -> Path:
    return home / "state.db"


def report_db(home: Path) -> Path:
    return home / "debriefs.db"
