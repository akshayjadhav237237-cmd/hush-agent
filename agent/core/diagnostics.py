"""A diagnostics bundle a person can read and paste into a bug report.

It holds versions, settings and the result of each setup check. It never holds API keys (only whether one is set), the idea
text, or file contents. Every string is passed through the same redaction used for the audit log, and long text is cut short.
"""

from __future__ import annotations

import datetime
import os
import platform
import sys
from collections.abc import Callable
from typing import Any

from core.version import __version__

SAFE_SETTINGS = ("engine", "provider", "model", "max_steps", "demo", "background", "plan_only", "use_pipeline", "log_text")
MAX_TEXT = 300
MAX_CONSOLE_LINES = 25
MAX_EVENT_LINES = 15


def _clip(text: Any, redact: Callable[[str], str], limit: int = MAX_TEXT) -> str:
    return redact(str(text))[:limit]


def build_bundle(
    *,
    settings: dict[str, Any],
    readiness: dict[str, Any],
    status: dict[str, Any],
    keys_present: dict[str, bool],
    last_run: dict[str, Any] | None,
    last_events: list[dict[str, Any]],
    redact: Callable[[str], str],
    now: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Collect the bundle from values the server already has. Pure: no disk or network access."""
    checks = [
        {
            "id": str(c.get("id", "")),
            "status": str(c.get("status", "")),
            "required": bool(c.get("required", False)),
            "detail": _clip(c.get("detail", ""), redact, 200),
        }
        for c in readiness.get("checks", [])
        if isinstance(c, dict)
    ]
    events = [
        {
            "seq": e.get("seq"),
            "event": str(e.get("event", "")),
            "detail": _clip(_event_detail(e), redact, 160),
        }
        for e in last_events[-MAX_EVENT_LINES:]
    ]
    console = [_clip(line, redact) for line in (status.get("console") or [])[-MAX_CONSOLE_LINES:]]
    return {
        "generated_at": (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds"),
        "hush_version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "container": os.path.exists("/.dockerenv"),
        "settings": {k: settings.get(k) for k in SAFE_SETTINGS if k in settings},
        "keys_present": {k: bool(v) for k, v in keys_present.items()},
        "setup": {
            "ready": bool(readiness.get("ready")),
            "passed": readiness.get("passed"),
            "total": readiness.get("total"),
            "checks": checks,
        },
        "server": {
            "state": status.get("state"),
            "step": status.get("step"),
            "pipeline_phase": status.get("pipeline_phase"),
            "paused": bool(status.get("paused")),
            "exit_code": status.get("exit_code"),
        },
        "last_run": last_run,
        "last_events": events,
        "console_tail": console,
        "note": "No API keys, idea text or file contents are included. Read this before you share it.",
    }


def _event_detail(entry: dict[str, Any]) -> str:
    """A short, non-sensitive description of an audit entry: tool names and results, not prompts or model text."""
    raw_fields = entry.get("fields")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    name = entry.get("event")
    if name == "tool_call":
        return str(fields.get("tool", ""))
    if name == "tool_result":
        return f"{fields.get('tool', '')}: {str(fields.get('result', ''))[:120]}"
    if name in ("gate", "limit", "stuck", "model_failure", "max_steps", "finish_rejected"):
        return str(fields.get("trigger") or fields.get("reason") or fields.get("error") or "")
    return ""
