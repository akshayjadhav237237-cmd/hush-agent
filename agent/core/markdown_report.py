"""Generate a redacted, copy-paste-ready Markdown run summary for issues, PRs, and notes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from core.audit import redact, verify_chain

_SKIP_DIRS: frozenset[str] = frozenset({".git", "node_modules", ".venv", "__pycache__"})

_OUTCOME_LABELS: dict[int, str] = {
    0: "Finished",
    1: "Stopped with an error",
    2: "Stopped by mouse failsafe",
    3: "Stopped by kill switch",
    4: "Hit step limit",
    5: "Model or human gate failed",
    6: "Not an interactive desktop",
    7: "Kill-switch test timed out",
    8: "Stopped: agent was stuck",
    9: "Stopped: usage limit reached",
}


def _redact_text(value: Any, *, limit: int = -1) -> str:
    """Convert value to text and redact known secret patterns."""
    if value is None:
        return ""
    return redact(str(value), limit=limit)


def _cell(value: Any, *, limit: int = 200) -> str:
    """Format and redact a value safely for a GitHub-Flavored Markdown table cell."""
    text = _redact_text(value, limit=limit)
    return text.replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def _load_json(path: Path) -> dict[str, Any] | None:
    """Read a JSON object from disk, returning None if missing or malformed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_events(audit_path: Path) -> list[dict[str, Any]]:
    """Read valid JSON object lines from an audit.jsonl file."""
    events: list[dict[str, Any]] = []
    try:
        with audit_path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    events.append(entry)
    except OSError:
        return []
    return events


def _check_audit_chain(audit_path: Path) -> str:
    """Return a concise human-readable audit chain integrity status."""
    if not audit_path.is_file():
        return "missing"
    try:
        ok, count, err = verify_chain(str(audit_path))
    except Exception as exc:
        return f"error ({_cell(exc, limit=100)})"
    if ok:
        return f"valid ({count} events)"
    if err:
        return f"invalid (line {count}: {_cell(err, limit=120)})"
    return "invalid"


def _collect_project_files(project_dir: Path) -> list[str]:
    """Return sorted relative POSIX paths under project/, excluding ignored dirs and .env* files."""
    if not project_dir.is_dir():
        return []
    collected: list[str] = []
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        root_path = Path(root)
        for name in sorted(files):
            if name.lower().startswith(".env"):
                continue
            rel = (root_path / name).relative_to(project_dir).as_posix()
            collected.append(rel)
    collected.sort()
    return collected


def _format_duration(raw: Any) -> str:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return f"{raw:.1f}s" if raw < 60 else f"{raw:.0f}s"
    if isinstance(raw, str) and raw.strip():
        return _cell(raw)
    return "unknown"


def _format_bool(raw: Any) -> str:
    if isinstance(raw, bool):
        return "yes" if raw else "no"
    if raw is None:
        return "unknown"
    return _cell(raw)


def _extract_audit_stats(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive summary metrics from parsed audit.jsonl entries."""
    model = ""
    fallback_used = False
    idea = ""
    tokens_in = 0
    tokens_out = 0
    gates = 0
    prev_gate_trigger: str | None = None
    exit_code: int | None = None
    errors: list[str] = []

    for event in events:
        name = event.get("event")
        raw_fields = event.get("fields")
        fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}

        if name != "gate":
            prev_gate_trigger = None

        if name == "run_start":
            if not model and fields.get("model"):
                model = str(fields["model"])
            if not idea and fields.get("idea"):
                idea = str(fields["idea"])
        elif name == "model_text":
            if not model and fields.get("model"):
                model = str(fields["model"])
            prompt_tok = fields.get("prompt_tokens")
            comp_tok = fields.get("completion_tokens")
            if isinstance(prompt_tok, int) and not isinstance(prompt_tok, bool):
                tokens_in += prompt_tok
            if isinstance(comp_tok, int) and not isinstance(comp_tok, bool):
                tokens_out += comp_tok
        elif name == "switch":
            fallback_used = True
        elif name == "gate":
            trigger = str(fields.get("trigger", ""))
            if trigger == "human_notification" and prev_gate_trigger in ("loop_breaker", "progress_guard"):
                prev_gate_trigger = None
            elif trigger == "progress_guard" and fields.get("action") == "abort":
                prev_gate_trigger = None
            else:
                gates += 1
                prev_gate_trigger = trigger
        elif name == "finish":
            code = fields.get("exit_code")
            if isinstance(code, int) and not isinstance(code, bool):
                exit_code = code
        elif name in ("stuck", "model_failure", "max_steps"):
            note = fields.get("reason") or fields.get("error") or ""
            if note:
                errors.append(f"{name}: {note}")

    duration: float | None = None
    if events:
        raw_t = events[-1].get("t")
        if isinstance(raw_t, (int, float)) and not isinstance(raw_t, bool):
            duration = float(raw_t)

    return {
        "model": model,
        "fallback_used": fallback_used,
        "idea": idea,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "human_asks": gates,
        "steps": len(events),
        "duration": duration,
        "exit_code": exit_code,
        "errors": errors,
    }


def _extract_tokens(report: dict[str, Any] | None, audit_stats: dict[str, Any]) -> str:
    """Format token usage from report.json or audit.jsonl fallback."""
    if report:
        tokens_in = report.get("tokens_in", report.get("prompt_tokens"))
        tokens_out = report.get("tokens_out", report.get("completion_tokens"))
        raw_tokens = report.get("tokens")
        if isinstance(raw_tokens, dict):
            tokens_in = raw_tokens.get("in", raw_tokens.get("prompt", tokens_in))
            tokens_out = raw_tokens.get("out", raw_tokens.get("completion", tokens_out))
        if isinstance(tokens_in, int) or isinstance(tokens_out, int):
            tin = tokens_in if isinstance(tokens_in, int) and not isinstance(tokens_in, bool) else 0
            tout = tokens_out if isinstance(tokens_out, int) and not isinstance(tokens_out, bool) else 0
            return f"{tin:,} in / {tout:,} out"
        if isinstance(raw_tokens, int) and not isinstance(raw_tokens, bool):
            return f"{raw_tokens:,}"

    tin = int(audit_stats.get("tokens_in", 0))
    tout = int(audit_stats.get("tokens_out", 0))
    if tin or tout:
        return f"{tin:,} in / {tout:,} out"
    return "not recorded"


def _verification_section(verification: dict[str, Any]) -> list[str]:
    """Render a GFM post-build verification section."""
    raw_status = verification.get("status")
    passed_flag = verification.get("passed", verification.get("ok"))
    if isinstance(raw_status, str) and raw_status.strip():
        status_label = _redact_text(raw_status.strip(), limit=60).upper()
    elif isinstance(passed_flag, bool):
        status_label = "PASSED" if passed_flag else "FAILED"
    else:
        status_label = "UNKNOWN"

    lines = ["## Post-build verification", "", f"**Status:** `{status_label}`"]

    summary = verification.get("summary") or verification.get("error")
    if summary:
        lines.extend(["", _redact_text(summary, limit=400)])

    checks = verification.get("checks")
    rows: list[tuple[str, str, str]] = []
    if isinstance(checks, list):
        for item in checks:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("check") or "unnamed"
            st = item.get("status")
            if st is None and isinstance(item.get("passed"), bool):
                st = "pass" if item["passed"] else "fail"
            elif st is None and isinstance(item.get("ok"), bool):
                st = "pass" if item["ok"] else "fail"
            detail = item.get("detail") or item.get("message") or item.get("error") or ""
            rows.append((_cell(name, limit=80), _cell(st or "unknown", limit=40), _cell(detail, limit=180)))
    elif isinstance(checks, dict):
        for name, val in checks.items():
            if isinstance(val, bool):
                rows.append((_cell(name, limit=80), "pass" if val else "fail", ""))
            elif isinstance(val, dict):
                st = val.get("status")
                if st is None and isinstance(val.get("passed"), bool):
                    st = "pass" if val["passed"] else "fail"
                detail = val.get("detail") or val.get("message") or val.get("error") or ""
                rows.append((_cell(name, limit=80), _cell(st or "unknown", limit=40), _cell(detail, limit=180)))
            else:
                rows.append((_cell(name, limit=80), _cell(val, limit=40), ""))

    if rows:
        lines.extend(
            [
                "",
                "| Check | Status | Details |",
                "| --- | --- | --- |",
            ]
        )
        for name, st, detail in rows:
            lines.append(f"| {name} | {st} | {detail} |")

    return lines


def build_markdown_report(
    run_dir: str | Path,
    *,
    verification: dict[str, Any] | None = None,
    max_files: int = 30,
) -> str:
    """Build a redacted, GitHub-Flavored Markdown summary for a Hush run directory."""
    run_path = Path(run_dir)
    report = _load_json(run_path / "report.json")
    audit_path = run_path / "audit.jsonl"
    events = _read_events(audit_path) if audit_path.is_file() else []
    audit_stats = _extract_audit_stats(events)
    audit_chain_status = _check_audit_chain(audit_path)

    run_id_raw = (report.get("run_id") if report else None) or run_path.name or "unknown"
    run_id = _redact_text(run_id_raw, limit=120)

    exit_code: int | None = None
    if report and isinstance(report.get("exit_code"), int) and not isinstance(report.get("exit_code"), bool):
        exit_code = report["exit_code"]
    elif audit_stats["exit_code"] is not None:
        exit_code = audit_stats["exit_code"]

    if report and report.get("status"):
        status = _cell(report["status"], limit=80)
    elif exit_code is not None:
        status = _OUTCOME_LABELS.get(exit_code, f"Exited with code {exit_code}")
    elif events:
        status = "Unknown (audit only)"
    else:
        status = "Unknown"

    model_raw = (report.get("model") if report else None) or audit_stats["model"] or "unknown"
    model = _cell(model_raw, limit=120)

    if report and "fallback_used" in report:
        fallback_used = _format_bool(report.get("fallback_used"))
    else:
        fallback_used = "yes" if audit_stats["fallback_used"] else "no"

    raw_duration = None
    if report:
        raw_duration = report.get("duration_s", report.get("duration_seconds", report.get("duration")))
    if raw_duration is None:
        raw_duration = audit_stats["duration"]
    duration = _format_duration(raw_duration)

    if report and isinstance(report.get("steps"), int) and not isinstance(report.get("steps"), bool):
        steps = str(report["steps"])
    elif report and isinstance(report.get("steps_logged"), int) and not isinstance(report.get("steps_logged"), bool):
        steps = str(report["steps_logged"])
    else:
        steps = str(audit_stats["steps"]) if events else "unknown"

    tokens = _extract_tokens(report, audit_stats)

    if report and isinstance(report.get("human_asks"), int) and not isinstance(report.get("human_asks"), bool):
        human_asks = str(report["human_asks"])
    elif report and isinstance(report.get("gates"), int) and not isinstance(report.get("gates"), bool):
        human_asks = str(report["gates"])
    else:
        human_asks = str(audit_stats["human_asks"]) if events else "0"

    exit_code_str = str(exit_code) if exit_code is not None else "unknown"

    lines: list[str] = [
        f"# Hush Run Report — {run_id}",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Status | {status} |",
        f"| Exit code | {exit_code_str} |",
        f"| Model | {model} |",
        f"| Fallback used | {fallback_used} |",
        f"| Duration | {duration} |",
        f"| Steps | {steps} |",
        f"| Tokens | {tokens} |",
        f"| Human asks | {human_asks} |",
        f"| Audit chain | {audit_chain_status} |",
    ]

    idea_raw = (report.get("idea") if report else None) or audit_stats["idea"]
    lines.extend(["", "## Idea", ""])
    if idea_raw:
        redacted_idea = _redact_text(idea_raw, limit=-1)
        for idea_line in redacted_idea.splitlines() or [""]:
            lines.append(f"> {idea_line}")
    else:
        lines.append("> (not recorded)")

    error_notes: list[str] = []
    if report:
        raw_error = report.get("error") or report.get("error_note")
        if raw_error:
            error_notes.append(_redact_text(raw_error, limit=300))
        raw_errors = report.get("errors")
        if isinstance(raw_errors, list):
            for entry in raw_errors:
                if entry:
                    error_notes.append(_redact_text(entry, limit=300))
    for note in audit_stats["errors"]:
        error_notes.append(_redact_text(note, limit=300))

    if error_notes:
        lines.extend(["", "## Error notes", ""])
        for note in error_notes:
            lines.append(f"- {note}")

    if verification is not None:
        lines.append("")
        lines.extend(_verification_section(verification))

    files = _collect_project_files(run_path / "project")
    cap = max(0, max_files)
    lines.extend(["", "## Created files", ""])
    if not files:
        lines.append("_No project files recorded._")
    else:
        for rel in files[:cap]:
            safe_rel = _redact_text(rel, limit=-1)
            lines.append(f"- `{safe_rel}`")
        remaining = len(files) - cap
        if remaining > 0:
            lines.append(f"- ...and {remaining} more")

    lines.extend(["", "---", "", "_Generated offline from local run artifacts; secrets redacted._", ""])
    return "\n".join(lines)
