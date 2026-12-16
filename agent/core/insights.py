"""Run analytics for the History tab: how many runs, how often they finish, how long they take, how many tokens they use.

Everything is computed from the audit logs already on disk. Nothing leaves the computer.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading
from typing import Any, TypedDict

RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")
MAX_RUNS = 500
MAX_AUDIT_BYTES = 32 * 1024 * 1024
ACTIVITY_DAYS = 14

SUCCESS = frozenset({"finished", "plan_ready"})


class _DayActivity(TypedDict):
    day: str
    runs: int
    succeeded: int


TERMINAL_EVENTS = {
    "finish": "finished",
    "plan_only_complete": "plan_ready",
    "kill": "killed",
    "failsafe_abort": "failsafe",
    "max_steps": "max_steps",
    "stuck": "stuck",
    "model_failure": "model_failure",
}

_CACHE: dict[str, tuple[float, int, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def scan_audit(path: str) -> dict[str, Any]:
    """Read one audit log: mode, outcome, seconds, tokens and how often a human was asked."""
    stats: dict[str, Any] = {
        "mode": None,
        "outcome": "incomplete",
        "seconds": 0.0,
        "tokens_in": 0,
        "tokens_out": 0,
        "human_asks": 0,
        "events": 0,
    }
    try:
        if os.path.getsize(path) > MAX_AUDIT_BYTES:
            stats["outcome"] = "too_large"
            return stats
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                stats["events"] += 1
                if stats["mode"] is None and entry.get("mode"):
                    stats["mode"] = str(entry["mode"])
                t = entry.get("t")
                if isinstance(t, (int, float)) and not isinstance(t, bool):
                    stats["seconds"] = max(stats["seconds"], float(t))
                name = entry.get("event")
                raw_fields = entry.get("fields")
                fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
                if name == "model_text":
                    stats["tokens_in"] += _int(fields.get("prompt_tokens"))
                    stats["tokens_out"] += _int(fields.get("completion_tokens"))
                elif name == "gate":
                    stats["human_asks"] += 1
                elif name in TERMINAL_EVENTS:
                    stats["outcome"] = TERMINAL_EVENTS[name]
                elif name in ("resumed", "run_start") and stats["outcome"] != "incomplete":
                    stats["outcome"] = "incomplete"  # resumed after an earlier stop
    except OSError:
        pass
    return stats


def run_stats(run_dir: str) -> dict[str, Any]:
    """Stats for one run, cached until its log changes."""
    path = os.path.join(run_dir, "audit.jsonl")
    try:
        st = os.stat(path)
    except OSError:
        return scan_audit(path)
    with _CACHE_LOCK:
        hit = _CACHE.get(path)
        if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
            return dict(hit[2])
    stats = scan_audit(path)
    with _CACHE_LOCK:
        if len(_CACHE) > MAX_RUNS * 2:
            _CACHE.clear()
        _CACHE[path] = (st.st_mtime, st.st_size, stats)
    return dict(stats)


def _run_day(run_id: str) -> datetime.date | None:
    try:
        return datetime.datetime.strptime(run_id[:8], "%Y%m%d").date()
    except ValueError:
        return None


def summarize(runs_dir: str, now: datetime.datetime | None = None, days: int = ACTIVITY_DAYS) -> dict[str, Any]:
    """Totals across the newest runs, split so that demo runs never inflate the real success rate."""
    today = (now or datetime.datetime.now()).date()
    window = [today - datetime.timedelta(days=i) for i in range(days - 1, -1, -1)]
    activity: dict[datetime.date, _DayActivity] = {
        d: {"day": d.isoformat(), "runs": 0, "succeeded": 0} for d in window
    }

    names: list[str] = []
    if os.path.isdir(runs_dir):
        names = sorted((n for n in os.listdir(runs_dir) if RUN_ID_RE.match(n)), reverse=True)[:MAX_RUNS]

    by_outcome: dict[str, int] = {}
    by_mode: dict[str, int] = {}
    real_total = real_success = real_seconds_ok = real_ok = 0
    total_seconds = 0.0
    tokens_in = tokens_out = human_asks = 0
    demo_runs = 0
    for name in names:
        run_dir = os.path.join(runs_dir, name)
        if not os.path.isdir(run_dir):
            continue
        s = run_stats(run_dir)
        mode = s["mode"] or "unknown"
        by_mode[mode] = by_mode.get(mode, 0) + 1
        by_outcome[s["outcome"]] = by_outcome.get(s["outcome"], 0) + 1
        total_seconds += s["seconds"]
        tokens_in += s["tokens_in"]
        tokens_out += s["tokens_out"]
        human_asks += s["human_asks"]
        ok = s["outcome"] in SUCCESS
        day = _run_day(name)
        if day is not None and day in activity:
            activity[day]["runs"] += 1
            activity[day]["succeeded"] += 1 if ok else 0
        if mode == "demo":
            demo_runs += 1
            continue
        if s["outcome"] not in ("incomplete", "too_large"):
            real_total += 1
            real_success += 1 if ok else 0
        if ok:
            real_ok += 1
            real_seconds_ok += s["seconds"]

    return {
        "runs": len(names),
        "demo_runs": demo_runs,
        "finished_runs": real_total,
        "succeeded_runs": real_success,
        "success_rate": round(real_success / real_total, 3) if real_total else None,
        "total_seconds": round(total_seconds),
        "avg_seconds_succeeded": round(real_seconds_ok / real_ok) if real_ok else None,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "human_asks": human_asks,
        "by_outcome": by_outcome,
        "by_mode": by_mode,
        "activity": list(activity.values()),
        "truncated": len(names) >= MAX_RUNS,
    }
