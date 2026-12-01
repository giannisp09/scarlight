"""
Scarlight CLI - Unified command-line interface for Scarlight Agent.

Provides subcommands for:
- scarlight chat          - Interactive chat (same as ./scarlight)
- scarlight gateway       - Run gateway in foreground
- scarlight gateway start - Start gateway service
- scarlight gateway stop  - Stop gateway service
- scarlight setup         - Interactive setup wizard
- scarlight status        - Show status of all components
- scarlight cron          - Manage cron jobs
"""

import os
import sys

from scarlight_review import __version__ as __version__

__release_date__ = "2026.12.1"


def _ensure_utf8():
    """Force UTF-8 stdout/stderr on Windows to prevent UnicodeEncodeError.

    Windows services and terminals default to cp1252, which cannot encode
    box-drawing characters used in CLI output. This causes unhandled
    UnicodeEncodeError crashes on gateway startup.
    """
    if sys.platform != "win32":
        return
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        try:
            if getattr(stream, "encoding", "").lower().replace("-", "") != "utf8":
                new_stream = open(
                    stream.fileno(), "w", encoding="utf-8",
                    buffering=1, closefd=False,
                )
                setattr(sys, stream_name, new_stream)
        except (AttributeError, OSError):
            pass


_ensure_utf8()
