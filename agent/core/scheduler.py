"""Pure, testable run scheduling and quiet-hours helpers."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

HHMM = tuple[int, int]
QuietWindow = tuple[HHMM, HHMM]

_HHMM_RE = re.compile(r"^(\d{2}):(\d{2})$")


def parse_hhmm(raw: str) -> HHMM:
    """Strictly parse a 24-hour ``HH:MM`` string (00:00..23:59)."""
    if not isinstance(raw, str):
        raise ValueError(f"Expected string for HH:MM time, got {type(raw).__name__}")
    s = raw.strip()
    m = _HHMM_RE.fullmatch(s)
    if not m:
        raise ValueError(f"Invalid HH:MM time: {raw!r}")
    hour, minute = int(m.group(1)), int(m.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range (00:00..23:59): {raw!r}")
    return hour, minute


def parse_quiet_window(raw: str) -> QuietWindow | None:
    """Parse a quiet-hours window like ``"22:00-07:00"`` or ``"09:00-17:00"``.

    Returns ``None`` for empty/whitespace-only strings.
    Raises ``ValueError`` if malformed or if start equals end.
    """
    if not isinstance(raw, str):
        raise ValueError(f"Expected string for quiet window, got {type(raw).__name__}")
    s = raw.strip()
    if not s:
        return None
    parts = s.split("-")
    if len(parts) != 2:
        raise ValueError(f"Invalid quiet window (expected HH:MM-HH:MM): {raw!r}")
    start = parse_hhmm(parts[0])
    end = parse_hhmm(parts[1])
    if start == end:
        raise ValueError(f"Quiet window start and end cannot be equal: {raw!r}")
    return start, end


def parse_start_at(raw: str, *, now: datetime | None = None) -> datetime | None:
    """Parse a scheduled start time.

    - Empty/whitespace string -> ``None``.
    - ``"HH:MM"`` -> today at ``HH:MM``, or tomorrow if that time has already
      passed (<= ``now``).
    - ISO 8601 datetime string -> parsed ``datetime``.
    """
    if not isinstance(raw, str):
        raise ValueError(f"Expected string for start_at, got {type(raw).__name__}")
    s = raw.strip()
    if not s:
        return None
    if _HHMM_RE.fullmatch(s):
        hour, minute = parse_hhmm(s)
        ref = now if now is not None else datetime.now()
        candidate = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= ref:
            candidate += timedelta(days=1)
        return candidate

    iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    try:
        return datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ValueError(f"Invalid start_at value: {raw!r}") from exc


def is_in_quiet_hours(dt: datetime, window: QuietWindow | None) -> bool:
    """Return True if ``dt`` falls inside ``window`` (start inclusive, end exclusive).

    Handles both same-day windows (e.g. ``09:00-17:00``) and overnight windows
    (e.g. ``22:00-07:00``).
    """
    if window is None:
        return False
    (sh, sm), (eh, em) = window
    start = sh * 60 + sm
    end = eh * 60 + em
    if start == end:
        return False
    current = dt.hour * 60 + dt.minute
    if start < end:
        return start <= current < end
    return current >= start or current < end


def next_allowed_time(
    now: datetime,
    *,
    start_at: datetime | None = None,
    quiet_window: QuietWindow | None = None,
) -> datetime:
    """Return the earliest datetime >= ``now`` that is >= ``start_at`` and outside ``quiet_window``."""
    candidate = start_at if (start_at is not None and start_at > now) else now
    if quiet_window is None or not is_in_quiet_hours(candidate, quiet_window):
        return candidate
    _, (eh, em) = quiet_window
    end_dt = candidate.replace(hour=eh, minute=em, second=0, microsecond=0)
    if end_dt <= candidate:
        end_dt += timedelta(days=1)
    return end_dt


def wait_until_allowed(
    *,
    start_at: datetime | None = None,
    quiet_window: QuietWindow | None = None,
    kill: Any = None,
    now_fn: Callable[[], datetime] = datetime.now,
    sleep_fn: Callable[[float], None] = time.sleep,
    chunk_s: float = 1.0,
    on_tick: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Wait in short chunks until both ``start_at`` and ``quiet_window`` allow execution.

    Checks ``kill.is_killed()`` on every iteration and returns immediately with
    ``{"ok": False, "reason": "killed", "waited_s": ...}`` if triggered.
    """
    step_cap = min(max(float(chunk_s), 0.001), 1.0)
    waited_s = 0.0

    while True:
        if kill is not None and kill.is_killed():
            return {"ok": False, "reason": "killed", "waited_s": waited_s}

        now = now_fn()
        target = next_allowed_time(now, start_at=start_at, quiet_window=quiet_window)
        remaining = (target - now).total_seconds()
        if remaining <= 0:
            return {"ok": True, "reason": "ready", "waited_s": waited_s}

        nap = min(remaining, step_cap)
        sleep_fn(nap)
        waited_s += nap
        if on_tick is not None:
            on_tick(waited_s)
