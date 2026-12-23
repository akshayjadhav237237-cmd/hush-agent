"""Side-by-side comparison of two Hush run directories."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from core.audit import redact

SKIP_DIRS: frozenset[str] = frozenset({".git", "node_modules", ".venv", "__pycache__"})
MAX_AUDIT_BYTES: int = 32 * 1024 * 1024

TERMINAL_EVENTS: dict[str, str] = {
    "finish": "finished",
    "plan_only_complete": "plan_ready",
    "kill": "killed",
    "failsafe_abort": "failsafe",
    "max_steps": "max_steps",
    "stuck": "stuck",
    "model_failure": "model_failure",
}


def _safe_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _safe_float(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _safe_str(value: Any) -> str:
    if isinstance(value, str):
        return value
    return ""


def _read_report_json(run_path: Path) -> dict[str, Any]:
    report_file = run_path / "report.json"
    try:
        raw = report_file.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _list_project_files(run_path: Path) -> list[str]:
    project_dir = run_path / "project"
    if not project_dir.is_dir():
        return []
    files: list[str] = []
    try:
        for root, dirs, filenames in os.walk(project_dir):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for fname in sorted(filenames):
                full = Path(root) / fname
                try:
                    rel = full.relative_to(project_dir).as_posix()
                    files.append(rel)
                except ValueError:
                    continue
    except OSError:
        return []
    files.sort()
    return files


def _scan_audit(run_path: Path) -> dict[str, Any]:
    audit_file = run_path / "audit.jsonl"
    result: dict[str, Any] = {
        "has_audit": False,
        "idea": "",
        "model": "",
        "fallback_used": False,
        "events": 0,
        "tool_calls": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "has_tokens": False,
        "duration_s": None,
        "retries": 0,
        "human_asks": 0,
        "status": None,
        "exit_code": None,
    }
    try:
        if not audit_file.is_file() or audit_file.stat().st_size > MAX_AUDIT_BYTES:
            return result
        with audit_file.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    entry = json.loads(stripped)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                result["has_audit"] = True
                result["events"] += 1

                t_val = _safe_float(entry.get("t"))
                if t_val is not None:
                    prev_dur = result["duration_s"]
                    result["duration_s"] = t_val if prev_dur is None else max(prev_dur, t_val)

                name = entry.get("event")
                raw_fields = entry.get("fields")
                fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}

                if name == "run_start":
                    if not result["idea"] and fields.get("idea"):
                        result["idea"] = _safe_str(fields.get("idea"))
                    if not result["model"] and fields.get("model"):
                        result["model"] = _safe_str(fields.get("model"))
                elif name == "model_text":
                    pt = _safe_int(fields.get("prompt_tokens"))
                    ct = _safe_int(fields.get("completion_tokens"))
                    if pt is not None and pt >= 0:
                        result["tokens_in"] += pt
                        result["has_tokens"] = True
                    if ct is not None and ct >= 0:
                        result["tokens_out"] += ct
                        result["has_tokens"] = True
                    if not result["model"] and fields.get("model"):
                        result["model"] = _safe_str(fields.get("model"))
                elif name == "model_fallback":
                    result["fallback_used"] = True
                    if not result["model"] and fields.get("from_model"):
                        result["model"] = _safe_str(fields.get("from_model"))
                elif name == "switch":
                    # Some runs record model switches with to_model/from_model.
                    if fields.get("reason") == "fallback" or fields.get("fallback"):
                        result["fallback_used"] = True
                elif name == "tool_call":
                    result["tool_calls"] += 1
                elif name == "retry":
                    result["retries"] += 1
                elif name == "gate":
                    result["human_asks"] += 1
                elif name in TERMINAL_EVENTS:
                    result["status"] = TERMINAL_EVENTS[name]
                    ec = _safe_int(fields.get("exit_code"))
                    if ec is not None:
                        result["exit_code"] = ec
                elif name == "resumed" and result["status"] is not None:
                    result["status"] = "incomplete"
    except OSError:
        return result
    return result


def summarize_run_for_compare(run_dir: str | Path) -> dict[str, Any]:
    """Summarize a single run directory safely for side-by-side comparison.

    Never raises on missing or corrupt files/lines. Redacts ``idea`` and ``model``
    strings with :func:`core.audit.redact`.
    """
    run_path = Path(run_dir)
    report = _read_report_json(run_path)
    audit = _scan_audit(run_path)
    files = _list_project_files(run_path)

    run_id = _safe_str(report.get("run_id")) or run_path.name
    raw_idea = _safe_str(report.get("idea")) or audit["idea"]
    raw_model = _safe_str(report.get("model")) or audit["model"]

    idea = redact(raw_idea, limit=-1) if raw_idea else ""
    model = redact(raw_model, limit=-1) if raw_model else ""

    exit_code = _safe_int(report.get("exit_code"))
    if exit_code is None:
        exit_code = audit["exit_code"]

    status = _safe_str(report.get("status")) or audit["status"]
    if not status:
        status = "unknown" if not audit["has_audit"] and not report else "incomplete"

    fallback_used = bool(report.get("fallback_used")) or bool(audit["fallback_used"])

    steps = _safe_int(report.get("steps"))
    if steps is None and audit["has_audit"]:
        steps = audit["events"]

    tokens_in = _safe_int(report.get("tokens_in"))
    if tokens_in is None and audit["has_tokens"]:
        tokens_in = audit["tokens_in"]

    tokens_out = _safe_int(report.get("tokens_out"))
    if tokens_out is None and audit["has_tokens"]:
        tokens_out = audit["tokens_out"]

    tokens_total = _safe_int(report.get("tokens_total"))
    if tokens_total is None:
        if tokens_in is not None or tokens_out is not None:
            tokens_total = (tokens_in or 0) + (tokens_out or 0)

    duration_s = _safe_float(report.get("duration_s"))
    if duration_s is None:
        duration_s = _safe_float(report.get("seconds"))
    if duration_s is None:
        duration_s = audit["duration_s"]
    if duration_s is not None:
        duration_s = round(duration_s, 3)

    retries = _safe_int(report.get("retries"))
    if retries is None and audit["has_audit"]:
        retries = audit["retries"]

    human_asks = _safe_int(report.get("human_asks"))
    if human_asks is None and audit["has_audit"]:
        human_asks = audit["human_asks"]

    return {
        "run_id": run_id,
        "idea": idea,
        "exit_code": exit_code,
        "status": status,
        "model": model,
        "fallback_used": fallback_used,
        "steps": steps,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "tokens_total": tokens_total,
        "duration_s": duration_s,
        "retries": retries,
        "human_asks": human_asks,
        "file_count": len(files),
        "files": files,
    }


def _int_delta(a: int | None, b: int | None) -> int | None:
    if a is None or b is None:
        return None
    return b - a


def _float_delta(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return round(b - a, 3)


def _build_highlights(a: dict[str, Any], b: dict[str, Any], file_diff: dict[str, list[str]]) -> list[str]:
    highlights: list[str] = []

    if a["status"] != b["status"]:
        highlights.append(f"Status changed from {a['status']} (A) to {b['status']} (B)")

    tok_a, tok_b = a["tokens_total"], b["tokens_total"]
    if tok_a is not None and tok_b is not None and tok_a != tok_b:
        if tok_a > 0:
            pct = round(abs(tok_b - tok_a) / tok_a * 100)
            direction = "fewer" if tok_b < tok_a else "more"
            highlights.append(f"B used {pct}% {direction} tokens than A")
        else:
            diff = tok_b - tok_a
            highlights.append(f"B used {abs(diff):,} {'more' if diff > 0 else 'fewer'} tokens than A")

    dur_a, dur_b = a["duration_s"], b["duration_s"]
    if dur_a is not None and dur_b is not None and dur_a != dur_b:
        diff = round(abs(dur_b - dur_a), 1)
        direction = "faster" if dur_b < dur_a else "slower"
        highlights.append(f"B was {diff:g}s {direction} than A")

    steps_a, steps_b = a["steps"], b["steps"]
    if steps_a is not None and steps_b is not None and steps_a != steps_b:
        diff = abs(steps_b - steps_a)
        direction = "fewer" if steps_b < steps_a else "more"
        highlights.append(f"B took {diff} {direction} steps than A")

    ret_a, ret_b = a["retries"], b["retries"]
    if ret_a is not None and ret_b is not None and ret_a != ret_b:
        diff = abs(ret_b - ret_a)
        direction = "fewer" if ret_b < ret_a else "more"
        highlights.append(f"B had {diff} {direction} retries than A")

    ask_a, ask_b = a["human_asks"], b["human_asks"]
    if ask_a is not None and ask_b is not None and ask_a != ask_b:
        diff = abs(ask_b - ask_a)
        direction = "fewer" if ask_b < ask_a else "more"
        highlights.append(f"B asked the human {diff} {direction} times than A")

    if a["fallback_used"] != b["fallback_used"]:
        which = "B" if b["fallback_used"] else "A"
        highlights.append(f"Only {which} used a fallback model")

    only_a = len(file_diff["only_a"])
    only_b = len(file_diff["only_b"])
    if only_a or only_b:
        highlights.append(f"Files: {only_a} only in A, {only_b} only in B")

    return highlights


def compare_runs(run_a_dir: str | Path, run_b_dir: str | Path) -> dict[str, Any]:
    """Compare two Hush run directories side by side."""
    summary_a = summarize_run_for_compare(run_a_dir)
    summary_b = summarize_run_for_compare(run_b_dir)

    set_a = set(summary_a["files"])
    set_b = set(summary_b["files"])
    file_diff = {
        "only_a": sorted(set_a - set_b),
        "only_b": sorted(set_b - set_a),
        "both": sorted(set_a & set_b),
    }

    deltas: dict[str, Any] = {
        "steps": _int_delta(summary_a["steps"], summary_b["steps"]),
        "tokens_total": _int_delta(summary_a["tokens_total"], summary_b["tokens_total"]),
        "duration_s": _float_delta(summary_a["duration_s"], summary_b["duration_s"]),
        "retries": _int_delta(summary_a["retries"], summary_b["retries"]),
        "human_asks": _int_delta(summary_a["human_asks"], summary_b["human_asks"]),
        "file_count": summary_b["file_count"] - summary_a["file_count"],
    }

    return {
        "a": summary_a,
        "b": summary_b,
        "deltas": deltas,
        "files": file_diff,
        "highlights": _build_highlights(summary_a, summary_b, file_diff),
    }
