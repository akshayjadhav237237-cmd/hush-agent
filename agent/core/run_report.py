"""Plain-language end-of-run reports written to ``runs/<id>/REPORT.md`` and ``runs/<id>/REPORT.html``.

Each report answers what happened without opening the raw audit log:
- what was built (idea, outcome, exit code, summary, stages reached)
- what was asked of the user (questions, decisions, escalations)
- model calls, tokens, and optional user-configured cost estimate
- wall-clock time, plus active vs wait time when timestamps allow
- artifacts and project files with safe relative paths and sizes
- recent problems and most used tools
"""

from __future__ import annotations

import datetime
import html
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from core.artifacts import SNAPSHOT_SKIP_DIRS, list_artifacts
from core.audit import redact
from core.progress_guard import is_failure

MAX_LISTED_FILES = 100
MAX_LISTED_QUESTIONS = 25
MAX_PROBLEMS = 8
MAX_TOOLS = 8

OUTCOMES: dict[int, tuple[str, str]] = {
    0: ("Finished", "The agent reported the task complete."),
    1: ("Stopped with an error", "Read the last problems below, fix the cause and resume with --resume latest."),
    2: ("Stopped by the mouse failsafe", "The mouse reached the top-left corner. Resume with --resume latest."),
    3: (
        "Stopped by the kill switch",
        "Ctrl+Alt+K (or Stop in the dashboard) ended the run. Resume with --resume latest.",
    ),
    4: ("Hit the step limit", "The agent used all its steps. Raise --max-steps or resume with --resume latest."),
    5: (
        "Model or human gate failed",
        "The model was unavailable or a question went unanswered. Retry with --resume latest.",
    ),
    6: ("Not an interactive desktop", "Run Hush from your normal logged-in Windows desktop session."),
    7: ("Kill-switch test timed out", "The kill-switch test did not see the key press in time."),
    8: ("Stopped: the agent was stuck", "It repeated itself or kept failing. See the last problems below, then retry."),
    9: (
        "Stopped: usage limit reached",
        "A model-usage cap you set (--max-tokens, --max-calls or a daily limit) was reached. "
        "Raise it or wait, then resume with --resume latest.",
    ),
}

STAGE_BY_TOOL = (
    ("antigravity_", "Build in Antigravity"),
    ("snapshot_project", "Review and next round"),
    ("graph_", "Review and next round"),
    ("browser_", "Chat with Claude / Gemini"),
    ("list_files", "Inspect project"),
    ("read_file", "Inspect project"),
    ("write_file", "Build project"),
    ("run_cmd", "Run commands"),
)

_SKIP_DIRS = SNAPSHOT_SKIP_DIRS | {".pytest_cache", ".mypy_cache", ".ruff_cache"}

_USER_END_WAIT_EVENTS = frozenset(
    {
        "gate_halt",
        "gate_aborted_kill",
        "gate_answered_elsewhere",
        "gate_timeout",
        "gate_input_unavailable",
        "escalation_approved",
        "escalation_blocked",
        "escalation_aborted_kill",
    }
)


@dataclass
class FileEntry:
    path: str
    size_bytes: int | None = None
    kind: str = "file"


@dataclass
class UserInteraction:
    kind: str  # "gate", "escalation", "decision", "note"
    label: str
    detail: str = ""
    outcome: str = ""


@dataclass
class ReportData:
    run_id: str
    exit_code: int
    outcome_title: str
    outcome_advice: str
    outcome_tone: str  # "ok", "warn", "error"
    idea: str
    summary: str
    event_count: int
    tool_call_count: int
    model_calls: int
    tokens_in: int
    tokens_out: int
    price_in_per_m: float | None
    price_out_per_m: float | None
    estimated_cost: float | None
    budget_notes: list[str] = field(default_factory=list)
    wall_seconds: float | None = None
    active_seconds: float | None = None
    wait_seconds: float | None = None
    has_wait_breakdown: bool = False
    gates_count: int = 0
    escalations_count: int = 0
    interactions: list[UserInteraction] = field(default_factory=list)
    stages: list[str] = field(default_factory=list)
    artifacts: list[FileEntry] = field(default_factory=list)
    project_files: list[FileEntry] = field(default_factory=list)
    project_files_total: int = 0
    written_paths_from_log: list[str] = field(default_factory=list)
    latest_frame: FileEntry | None = None
    problems: list[str] = field(default_factory=list)
    tools_used: dict[str, int] = field(default_factory=dict)
    written_at: str = ""


def _parse_positive_number(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _parse_timestamp(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num >= 0 else None


def _clean_text(value: Any, limit: int = 400) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", "").strip()
    return redact(text, limit=limit)


def _format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    total = int(round(max(0.0, seconds)))
    if total < 60:
        return f"{total} s"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s"
    hours, mins = divmod(minutes, 60)
    return f"{hours}h {mins}m {secs}s"


def _format_bytes(size: int | None) -> str:
    if size is None:
        return "size unknown"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _safe_rel_path(base_dir: str, target_path: str) -> str | None:
    """Return a forward-slash relative path if target_path stays inside base_dir, else None."""
    try:
        real_base = os.path.realpath(base_dir)
        real_target = os.path.realpath(target_path)
        if os.path.commonpath([real_base, real_target]) != real_base:
            return None
        rel = os.path.relpath(real_target, real_base).replace("\\", "/")
    except (OSError, ValueError):
        return None
    if not rel or rel == "." or rel.startswith("../") or rel == ".." or "\x00" in rel:
        return None
    return rel


def _sanitize_logged_path(raw_path: Any) -> str | None:
    """Normalize a path reported in tool_call args so it cannot escape or look absolute."""
    if not isinstance(raw_path, str):
        return None
    cleaned = raw_path.replace("\\", "/").replace("\x00", "").strip()
    if not cleaned or cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        return None
    parts: list[str] = []
    for part in cleaned.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None
        parts.append(part)
    if not parts:
        return None
    return "/".join(parts)


def _outcome_tone(exit_code: int) -> str:
    if exit_code == 0:
        return "ok"
    if exit_code in (3, 4, 9):
        return "warn"
    return "error"


def _read_events(run_dir: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    try:
        with open(os.path.join(run_dir, "audit.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    events.append(entry)
    except OSError:
        pass
    return events


def _collect_artifacts(run_dir: str) -> list[FileEntry]:
    entries: list[FileEntry] = []
    for name in list_artifacts(run_dir):
        full = os.path.join(run_dir, "artifacts", f"{name}.txt")
        rel = _safe_rel_path(run_dir, full)
        if not rel:
            continue
        try:
            size = os.path.getsize(full)
        except OSError:
            size = None
        entries.append(FileEntry(path=rel, size_bytes=size, kind="artifact"))
    return entries


def _collect_project_files(run_dir: str) -> tuple[list[FileEntry], int]:
    project_dir = os.path.join(run_dir, "project")
    if not os.path.isdir(project_dir) or os.path.islink(project_dir):
        return [], 0
    files: list[FileEntry] = []
    total = 0
    try:
        for root, dirs, names in os.walk(project_dir, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not os.path.islink(os.path.join(root, d)))
            for fname in sorted(names):
                full = os.path.join(root, fname)
                if os.path.islink(full):
                    continue
                rel = _safe_rel_path(run_dir, full)
                if not rel:
                    continue
                total += 1
                if len(files) < MAX_LISTED_FILES:
                    try:
                        size = os.path.getsize(full)
                    except OSError:
                        size = None
                    files.append(FileEntry(path=rel, size_bytes=size, kind="project"))
    except OSError:
        pass
    return files, total


def _collect_latest_frame(run_dir: str) -> FileEntry | None:
    frame_path = os.path.join(run_dir, "frames", "latest.png")
    if not os.path.isfile(frame_path) or os.path.islink(frame_path):
        return None
    rel = _safe_rel_path(run_dir, frame_path)
    if not rel:
        return None
    try:
        size = os.path.getsize(frame_path)
    except OSError:
        size = None
    return FileEntry(path=rel, size_bytes=size, kind="frame")


def collect_report_data(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> ReportData:
    """Gather and sanitize all fields needed for both Markdown and HTML reports."""
    events = _read_events(run_dir)
    title, advice = OUTCOMES.get(exit_code, (f"Exited with code {exit_code}", "See the problems below."))
    run_id = os.path.basename(os.path.normpath(run_dir)) or "unknown"

    env_map: Mapping[str, str] = os.environ if env is None else env
    resolved_price_in = (
        _parse_positive_number(price_in_per_m)
        if price_in_per_m is not None
        else _parse_positive_number(env_map.get("HUSH_PRICE_IN_PER_M"))
    )
    resolved_price_out = (
        _parse_positive_number(price_out_per_m)
        if price_out_per_m is not None
        else _parse_positive_number(env_map.get("HUSH_PRICE_OUT_PER_M"))
    )

    tools_used: dict[str, int] = {}
    stages: list[str] = []
    problems: list[str] = []
    interactions: list[UserInteraction] = []
    budget_notes: list[str] = []
    written_logged: list[str] = []
    seen_written_logged: set[str] = set()

    gates = 0
    escalations = 0
    prev_gate_trigger: str | None = None
    model_calls = 0
    tokens_in = 0
    tokens_out = 0
    summary = ""

    max_t: float | None = None
    wait_seconds = 0.0
    wait_start: float | None = None
    pause_start: float | None = None
    has_wait_signal = False

    def _close_wait(end_t: float | None) -> None:
        nonlocal wait_start, wait_seconds
        if wait_start is not None and end_t is not None:
            wait_seconds += max(0.0, end_t - wait_start)
            wait_start = None

    for e in events:
        fields = e.get("fields", {}) if isinstance(e.get("fields"), dict) else {}
        name = str(e.get("event") or "")
        t = _parse_timestamp(e.get("t"))
        if t is not None:
            max_t = t if max_t is None else max(max_t, t)

        if name != "gate":
            prev_gate_trigger = None

        if name == "paused":
            has_wait_signal = True
            if pause_start is None and t is not None:
                pause_start = t
            continue
        if name == "resumed_from_pause":
            has_wait_signal = True
            if pause_start is not None and t is not None:
                wait_seconds += max(0.0, t - pause_start)
                pause_start = None
            continue

        if name in _USER_END_WAIT_EVENTS:
            has_wait_signal = True
            _close_wait(t)
        elif wait_start is not None and name in ("tool_call", "model_text", "finish"):
            _close_wait(t)

        if name == "tool_call":
            tool = _clean_text(fields.get("tool", ""), limit=80)
            tools_used[tool] = tools_used.get(tool, 0) + 1
            for prefix, stage in STAGE_BY_TOOL:
                if tool.startswith(prefix) and stage not in stages:
                    stages.append(stage)
            if tool == "write_file":
                args = fields.get("args") if isinstance(fields.get("args"), dict) else {}
                rel_p = _sanitize_logged_path(args.get("path"))
                if rel_p and rel_p not in seen_written_logged:
                    seen_written_logged.add(rel_p)
                    written_logged.append(rel_p)
        elif name == "tool_result":
            result = _clean_text(fields.get("result", ""), limit=200)
            if is_failure(result):
                tool_name = _clean_text(fields.get("tool", "?"), limit=80)
                problems.append(f"`{tool_name}`: {result}")
        elif name == "model_text":
            model_calls += 1
            for key in ("prompt_tokens", "completion_tokens"):
                value = fields.get(key)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    if key == "prompt_tokens":
                        tokens_in += value
                    else:
                        tokens_out += value
        elif name == "gate":
            trigger = _clean_text(fields.get("trigger", ""), limit=60)
            reason = _clean_text(fields.get("reason", ""), limit=240)
            if trigger == "human_notification" and prev_gate_trigger in ("loop_breaker", "progress_guard"):
                prev_gate_trigger = None
            elif trigger == "progress_guard" and fields.get("action") == "abort":
                prev_gate_trigger = None
            else:
                gates += 1
                has_wait_signal = True
                if wait_start is None and t is not None:
                    wait_start = t
                prev_gate_trigger = trigger
                label = trigger.replace("_", " ").capitalize() if trigger else "Human gate"
                interactions.append(UserInteraction(kind="gate", label=label, detail=reason))
        elif name == "gate_halt":
            reason = _clean_text(fields.get("reason", ""), limit=240)
            aborted = bool(fields.get("aborted"))
            outcome = "aborted" if aborted else "stopped at gate"
            interactions.append(UserInteraction(kind="decision", label="Gate decision", detail=reason, outcome=outcome))
        elif name == "gate_timeout":
            timeout_s = fields.get("timeout_seconds")
            detail = f"No reply within {timeout_s} s." if timeout_s else "No reply before timeout."
            interactions.append(UserInteraction(kind="decision", label="Gate timed out", detail=detail, outcome="timeout"))
        elif name == "gate_aborted_kill":
            interactions.append(
                UserInteraction(kind="decision", label="Gate stopped", detail="Kill switch ended the wait.", outcome="killed")
            )
        elif name == "gate_answered_elsewhere":
            interactions.append(
                UserInteraction(kind="decision", label="Gate answered", detail="Answered from another control surface.", outcome="answered")
            )
        elif name == "gate_input_unavailable":
            reason = _clean_text(fields.get("reason", ""), limit=120)
            interactions.append(
                UserInteraction(kind="decision", label="Gate input unavailable", detail=reason or "Input stream closed.", outcome="unavailable")
            )
        elif name == "escalation_prompted":
            escalations += 1
            has_wait_signal = True
            if wait_start is None and t is not None:
                wait_start = t
            target = _clean_text(fields.get("target", ""), limit=80)
            preview = _clean_text(fields.get("preview", ""), limit=200)
            label = f"Escalation: {target}" if target else "Escalation"
            interactions.append(UserInteraction(kind="escalation", label=label, detail=preview))
        elif name == "escalation_approved":
            target = _clean_text(fields.get("target", ""), limit=80)
            interactions.append(
                UserInteraction(kind="decision", label=f"Approved: {target}" if target else "Escalation approved", outcome="approved")
            )
        elif name == "escalation_blocked":
            target = _clean_text(fields.get("target", ""), limit=80)
            reason = _clean_text(fields.get("reason", ""), limit=120)
            interactions.append(
                UserInteraction(
                    kind="decision",
                    label=f"Blocked: {target}" if target else "Escalation blocked",
                    detail=reason,
                    outcome="blocked",
                )
            )
        elif name == "escalation_aborted_kill":
            target = _clean_text(fields.get("target", ""), limit=80)
            interactions.append(
                UserInteraction(
                    kind="decision",
                    label=f"Escalation stopped: {target}" if target else "Escalation stopped",
                    detail="Kill switch ended the request.",
                    outcome="killed",
                )
            )
        elif name == "human_note":
            note = _clean_text(fields.get("text", ""), limit=240)
            if note:
                interactions.append(UserInteraction(kind="note", label="Note from user", detail=note))
        elif name == "budget_warning":
            msg = _clean_text(fields.get("message", ""), limit=240)
            if msg:
                budget_notes.append(msg)
        elif name == "budget_exceeded":
            reason = _clean_text(fields.get("reason", ""), limit=240)
            if reason:
                budget_notes.append(reason)
        elif name == "finish":
            summary = _clean_text(fields.get("summary", ""), limit=2000)
        elif name in ("stuck", "model_failure", "max_steps"):
            detail = _clean_text(fields.get("reason") or fields.get("error") or "", limit=240)
            problems.append(f"{name}: {detail}".strip().rstrip(":"))

    if max_t is not None:
        if pause_start is not None:
            wait_seconds += max(0.0, max_t - pause_start)
        if wait_start is not None:
            wait_seconds += max(0.0, max_t - wait_start)

    wall_seconds = max_t
    active_seconds: float | None = None
    capped_wait: float | None = None
    if wall_seconds is not None and has_wait_signal:
        capped_wait = min(wall_seconds, max(0.0, wait_seconds))
        active_seconds = max(0.0, wall_seconds - capped_wait)

    estimated_cost: float | None = None
    if (resolved_price_in is not None or resolved_price_out is not None) and (tokens_in > 0 or tokens_out > 0):
        estimated_cost = (
            tokens_in * (resolved_price_in or 0.0) + tokens_out * (resolved_price_out or 0.0)
        ) / 1_000_000

    artifacts = _collect_artifacts(run_dir)
    project_files, project_files_total = _collect_project_files(run_dir)
    latest_frame = _collect_latest_frame(run_dir)

    return ReportData(
        run_id=run_id,
        exit_code=exit_code,
        outcome_title=title,
        outcome_advice=advice,
        outcome_tone=_outcome_tone(exit_code),
        idea=redact(idea, limit=-1) if idea else "",
        summary=summary,
        event_count=len(events),
        tool_call_count=sum(tools_used.values()),
        model_calls=model_calls,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        price_in_per_m=resolved_price_in,
        price_out_per_m=resolved_price_out,
        estimated_cost=estimated_cost,
        budget_notes=budget_notes,
        wall_seconds=wall_seconds,
        active_seconds=active_seconds,
        wait_seconds=capped_wait,
        has_wait_breakdown=bool(wall_seconds is not None and has_wait_signal),
        gates_count=gates,
        escalations_count=escalations,
        interactions=interactions[:MAX_LISTED_QUESTIONS],
        stages=stages,
        artifacts=artifacts,
        project_files=project_files,
        project_files_total=project_files_total,
        written_paths_from_log=written_logged[:MAX_LISTED_FILES],
        latest_frame=latest_frame,
        problems=problems[-MAX_PROBLEMS:],
        tools_used=tools_used,
        written_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    )


def _render_markdown(data: ReportData) -> str:
    artifact_names = [
        entry.path.removeprefix("artifacts/").removesuffix(".txt")
        for entry in data.artifacts
    ]
    total_tokens = data.tokens_in + data.tokens_out
    if data.tokens_in or data.tokens_out:
        usage_line = f"- Model tokens used: {data.tokens_in:,} in, {data.tokens_out:,} out ({total_tokens:,} total)"
    else:
        usage_line = "- Model tokens used: not recorded"

    if data.estimated_cost is not None:
        cost_line = f"- Estimated cost: ${data.estimated_cost:.4f} (at your configured prices)"
    elif data.price_in_per_m is not None or data.price_out_per_m is not None:
        cost_line = "- Estimated cost: not available (no token counts recorded)"
    else:
        cost_line = (
            "- Estimated cost: not configured (set HUSH_PRICE_IN_PER_M and HUSH_PRICE_OUT_PER_M to estimate cost)"
        )

    wall_label = _format_duration(data.wall_seconds)
    lines = [
        f"# Run {data.run_id}",
        "",
        f"**Outcome:** {data.outcome_title} (exit {data.exit_code})  ",
        f"**What to do next:** {data.outcome_advice}",
        "",
        f"- Idea: {data.idea if data.idea else '(not recorded)'}",
        f"- Duration: {wall_label}; steps logged: {data.event_count}; tool calls: {data.tool_call_count}",
        f"- Times Hush asked a human: {data.gates_count}",
        usage_line,
        f"- Model calls: {data.model_calls}",
        cost_line,
        f"- Workflow stages reached: {', '.join(data.stages) if data.stages else 'none yet'}",
        f"- Artifacts saved: {', '.join(artifact_names) if artifact_names else 'none'}",
    ]

    if data.summary:
        lines += ["", "## Final summary", data.summary]

    lines += ["", "## What was asked of the user"]
    if data.interactions:
        for item in data.interactions:
            parts = [item.label]
            if item.outcome:
                parts.append(f"[{item.outcome}]")
            line = f"- {' '.join(parts)}"
            if item.detail:
                line += f": {item.detail}"
            lines.append(line)
    else:
        lines.append("- Hush did not ask any questions or request approvals during this run.")

    lines += ["", "## Time"]
    lines.append(f"- Wall clock: {wall_label}")
    if data.has_wait_breakdown:
        lines.append(f"- Active time: {_format_duration(data.active_seconds)}")
        lines.append(f"- Wait / paused time: {_format_duration(data.wait_seconds)}")
    else:
        lines.append("- Active vs wait split: not recorded (no pause, gate, or escalation waits logged).")

    if data.budget_notes:
        lines += ["", "## Budget alerts"]
        lines += [f"- {note}" for note in data.budget_notes]

    lines += ["", "## Files and artifacts"]
    if data.artifacts:
        lines += [f"- `{a.path}` ({_format_bytes(a.size_bytes)})" for a in data.artifacts]
    if data.project_files:
        lines += [f"- `{p.path}` ({_format_bytes(p.size_bytes)})" for p in data.project_files]
        if data.project_files_total > len(data.project_files):
            remaining = data.project_files_total - len(data.project_files)
            lines.append(f"- ... and {remaining} more file(s) in `project/`")
    elif data.written_paths_from_log:
        lines += [f"- `project/{p}` (logged by write_file; size not recorded)" for p in data.written_paths_from_log]
    if not data.artifacts and not data.project_files and not data.written_paths_from_log:
        lines.append("- No files or artifacts were saved for this run.")

    lines += ["", "## Last problems"]
    lines += [f"- {p}" for p in data.problems] or ["- None recorded."]

    if data.tools_used:
        top = sorted(data.tools_used.items(), key=lambda kv: -kv[1])[:MAX_TOOLS]
        lines += ["", "## Most used tools", ", ".join(f"{t} x{n}" for t, n in top)]

    if data.latest_frame is not None:
        lines += [
            "",
            f"Last picture of what the agent saw: `{data.latest_frame.path}` ({_format_bytes(data.latest_frame.size_bytes)}).",
        ]

    lines += ["", f"_Written {data.written_at}_", ""]
    return "\n".join(lines)


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _render_html(data: ReportData) -> str:
    total_tokens = data.tokens_in + data.tokens_out
    wall_label = _format_duration(data.wall_seconds)
    tone_class = f"badge-{data.outcome_tone}"

    if data.tokens_in or data.tokens_out:
        usage_metric = f"{total_tokens:,}"
        usage_sub = f"{data.tokens_in:,} in / {data.tokens_out:,} out"
    else:
        usage_metric = "Not recorded"
        usage_sub = f"{data.model_calls} model call(s)"

    if data.estimated_cost is not None:
        cost_text = f"${data.estimated_cost:.4f} (at your configured prices)"
    elif data.price_in_per_m is not None or data.price_out_per_m is not None:
        cost_text = "Not available (no token counts were logged)."
    else:
        cost_text = "Pricing is not configured. Set HUSH_PRICE_IN_PER_M and HUSH_PRICE_OUT_PER_M to estimate cost."

    stages_html = (
        "".join(f'<span class="tag">{_esc(s)}</span>' for s in data.stages)
        if data.stages
        else '<span class="muted">No workflow stages recorded yet.</span>'
    )

    summary_html = (
        f'<div class="summary-block"><h3>Final summary</h3><p>{_esc(data.summary)}</p></div>'
        if data.summary
        else ""
    )

    if data.interactions:
        items = []
        for item in data.interactions:
            pill = f' <span class="tag">{_esc(item.outcome)}</span>' if item.outcome else ""
            detail = f'<p class="item-detail">{_esc(item.detail)}</p>' if item.detail else ""
            items.append(
                f'<li><div class="item-head"><strong>{_esc(item.label)}</strong>{pill}</div>{detail}</li>'
            )
        interactions_html = f'<ul class="clean-list">{"".join(items)}</ul>'
    else:
        interactions_html = (
            '<p class="empty">Hush did not ask any questions or request approvals during this run.</p>'
        )

    budget_html = ""
    if data.budget_notes:
        notes = "".join(f"<li>{_esc(n)}</li>" for n in data.budget_notes)
        budget_html = f'<div class="callout"><strong>Budget alerts</strong><ul>{notes}</ul></div>'

    if data.has_wait_breakdown:
        time_rows = (
            f'<tr><td>Wall clock</td><td class="num">{_esc(wall_label)}</td></tr>'
            f'<tr><td>Active time</td><td class="num">{_esc(_format_duration(data.active_seconds))}</td></tr>'
            f'<tr><td>Wait / paused time</td><td class="num">{_esc(_format_duration(data.wait_seconds))}</td></tr>'
        )
    else:
        time_rows = (
            f'<tr><td>Wall clock</td><td class="num">{_esc(wall_label)}</td></tr>'
            '<tr><td>Active vs wait split</td><td class="muted">Not recorded (no pause, gate, or escalation waits logged)</td></tr>'
        )

    file_rows: list[str] = []
    for a in data.artifacts:
        file_rows.append(
            f'<tr><td><code>{_esc(a.path)}</code></td><td>Artifact</td><td class="num">{_esc(_format_bytes(a.size_bytes))}</td></tr>'
        )
    if data.project_files:
        for p in data.project_files:
            file_rows.append(
                f'<tr><td><code>{_esc(p.path)}</code></td><td>Project file</td><td class="num">{_esc(_format_bytes(p.size_bytes))}</td></tr>'
            )
    elif data.written_paths_from_log:
        for p in data.written_paths_from_log:
            file_rows.append(
                f'<tr><td><code>project/{_esc(p)}</code></td><td>Logged write</td><td class="num">unknown</td></tr>'
            )
    if data.latest_frame is not None:
        file_rows.append(
            f'<tr><td><code>{_esc(data.latest_frame.path)}</code></td><td>Last screen</td>'
            f'<td class="num">{_esc(_format_bytes(data.latest_frame.size_bytes))}</td></tr>'
        )

    if file_rows:
        more_note = ""
        if data.project_files and data.project_files_total > len(data.project_files):
            remaining = data.project_files_total - len(data.project_files)
            more_note = f'<p class="muted note">Showing {len(data.project_files)} of {data.project_files_total} project files ({remaining} more in project/).</p>'
        files_html = (
            '<table><thead><tr><th>Path</th><th>Type</th><th class="num">Size</th></tr></thead>'
            f'<tbody>{"".join(file_rows)}</tbody></table>{more_note}'
        )
    else:
        files_html = '<p class="empty">No files or artifacts were saved for this run.</p>'

    if data.problems:
        prob_items = "".join(f"<li><code>{_esc(p)}</code></li>" for p in data.problems)
        problems_html = f'<ul class="clean-list problems">{prob_items}</ul>'
    else:
        problems_html = '<p class="empty">No problems logged during this run.</p>'

    if data.tools_used:
        top = sorted(data.tools_used.items(), key=lambda kv: -kv[1])[:MAX_TOOLS]
        tool_rows = "".join(
            f'<tr><td><code>{_esc(t)}</code></td><td class="num">{n}</td></tr>' for t, n in top
        )
        tools_html = (
            '<table><thead><tr><th>Tool</th><th class="num">Calls</th></tr></thead>'
            f'<tbody>{tool_rows}</tbody></table>'
        )
    else:
        tools_html = '<p class="empty">No tool calls were logged.</p>'

    idea_text = _esc(data.idea) if data.idea else '<span class="muted">Not recorded.</span>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none';">
<title>Run report: {_esc(data.run_id)}</title>
<style>
:root {{
  --bg: #f6f5f2;
  --surface: #ffffff;
  --ink: #18181b;
  --muted: #52525b;
  --border: #e4e2dc;
  --accent: #0f766e;
  --ok-bg: #e7f6f2;
  --ok-ink: #0f5f53;
  --warn-bg: #fef3c7;
  --warn-ink: #92400e;
  --err-bg: #fee2e2;
  --err-ink: #991b1b;
  --code-bg: #f1f0ec;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #121417;
    --surface: #1a1d21;
    --ink: #e8eaed;
    --muted: #a1a8b3;
    --border: #2b3038;
    --accent: #5eead4;
    --ok-bg: #12332d;
    --ok-ink: #6ee7b7;
    --warn-bg: #3b2a10;
    --warn-ink: #fcd34d;
    --err-bg: #3b1717;
    --err-ink: #fca5a5;
    --code-bg: #23272e;
  }}
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  padding: 24px 16px 48px;
  background: var(--bg);
  color: var(--ink);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  line-height: 1.5;
  font-size: 15px;
}}
main {{ max-width: 820px; margin: 0 auto; }}
header {{
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border);
}}
.eyebrow {{
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--muted);
  margin: 0 0 6px;
}}
h1 {{
  margin: 0 0 10px;
  font-size: 24px;
  line-height: 1.25;
  word-break: break-word;
}}
h2 {{
  margin: 0 0 12px;
  font-size: 16px;
  letter-spacing: -0.01em;
}}
h3 {{
  margin: 14px 0 6px;
  font-size: 13px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--muted);
}}
p {{ margin: 0 0 10px; }}
p:last-child {{ margin-bottom: 0; }}
.status-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }}
.badge {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
}}
.badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
.badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); }}
.badge-error {{ background: var(--err-bg); color: var(--err-ink); }}
.advice {{ color: var(--muted); font-size: 14px; }}
.metrics {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}}
.metric {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
}}
.metric-label {{ font-size: 12px; color: var(--muted); margin-bottom: 4px; }}
.metric-value {{ font-size: 18px; font-weight: 600; line-height: 1.2; }}
.metric-sub {{ font-size: 12px; color: var(--muted); margin-top: 3px; }}
section {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 16px 18px;
  margin-bottom: 14px;
}}
.tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
.tag {{
  display: inline-block;
  padding: 2px 8px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--code-bg);
  font-size: 12px;
  color: var(--ink);
}}
.muted {{ color: var(--muted); }}
.empty {{ color: var(--muted); font-size: 14px; }}
.note {{ font-size: 12px; margin-top: 8px; }}
code {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  background: var(--code-bg);
  padding: 1px 5px;
  border-radius: 4px;
  word-break: break-word;
}}
table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
th, td {{ text-align: left; padding: 7px 6px; border-bottom: 1px solid var(--border); vertical-align: top; }}
tr:last-child td {{ border-bottom: 0; }}
th {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
.num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
.clean-list {{ list-style: none; padding: 0; margin: 0; }}
.clean-list li {{ padding: 8px 0; border-bottom: 1px solid var(--border); }}
.clean-list li:last-child {{ border-bottom: 0; padding-bottom: 0; }}
.clean-list li:first-child {{ padding-top: 0; }}
.item-head {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
.item-detail {{ margin-top: 4px; font-size: 14px; color: var(--muted); }}
.problems code {{ background: transparent; padding: 0; font-size: 13px; }}
.callout {{
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 6px;
  border: 1px solid var(--warn-ink);
  background: var(--warn-bg);
  color: var(--warn-ink);
  font-size: 14px;
}}
.callout ul {{ margin: 6px 0 0; padding-left: 18px; }}
.summary-block {{ margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }}
footer {{ margin-top: 18px; font-size: 12px; color: var(--muted); text-align: right; }}
@media (max-width: 640px) {{
  .metrics {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media print {{
  body {{ background: #fff; color: #000; padding: 0; }}
  section, .metric {{ break-inside: avoid; }}
}}
</style>
</head>
<body>
<main>
  <header>
    <p class="eyebrow">Hush end-of-run report</p>
    <h1>Run {_esc(data.run_id)}</h1>
    <div class="status-row">
      <span class="badge {tone_class}">{_esc(data.outcome_title)}</span>
      <span class="muted">Exit code {data.exit_code}</span>
    </div>
    <p class="advice">{_esc(data.outcome_advice)}</p>
  </header>

  <div class="metrics">
    <div class="metric">
      <div class="metric-label">Duration</div>
      <div class="metric-value">{_esc(wall_label)}</div>
      <div class="metric-sub">{data.event_count} events logged</div>
    </div>
    <div class="metric">
      <div class="metric-label">Tool calls</div>
      <div class="metric-value">{data.tool_call_count}</div>
      <div class="metric-sub">{data.model_calls} model call(s)</div>
    </div>
    <div class="metric">
      <div class="metric-label">Tokens</div>
      <div class="metric-value">{_esc(usage_metric)}</div>
      <div class="metric-sub">{_esc(usage_sub)}</div>
    </div>
    <div class="metric">
      <div class="metric-label">Asked user</div>
      <div class="metric-value">{data.gates_count}</div>
      <div class="metric-sub">{data.escalations_count} escalation(s)</div>
    </div>
  </div>

  <section>
    <h2>What was built</h2>
    <p><strong>Idea:</strong> {idea_text}</p>
    {summary_html}
    <h3>Workflow stages reached</h3>
    <div class="tags">{stages_html}</div>
  </section>

  <section>
    <h2>What was asked of the user</h2>
    {interactions_html}
  </section>

  <section>
    <h2>Cost and usage</h2>
    <table>
      <tbody>
        <tr><td>Model calls</td><td class="num">{data.model_calls}</td></tr>
        <tr><td>Input tokens</td><td class="num">{data.tokens_in:,}</td></tr>
        <tr><td>Output tokens</td><td class="num">{data.tokens_out:,}</td></tr>
        <tr><td>Total tokens</td><td class="num">{total_tokens:,}</td></tr>
        <tr><td>Estimated cost</td><td class="num">{_esc(cost_text)}</td></tr>
      </tbody>
    </table>
    {budget_html}
  </section>

  <section>
    <h2>Time</h2>
    <table><tbody>{time_rows}</tbody></table>
  </section>

  <section>
    <h2>Files and artifacts</h2>
    {files_html}
  </section>

  <section>
    <h2>Last problems</h2>
    {problems_html}
  </section>

  <section>
    <h2>Most used tools</h2>
    {tools_html}
  </section>

  <footer>Written {_esc(data.written_at)}</footer>
</main>
</body>
</html>
"""


def _write_atomic(path: str, text: str) -> str | None:
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        return path
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return None


def build_report(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Return the report as Markdown. Never raises on a damaged or missing log."""
    data = collect_report_data(
        run_dir,
        exit_code,
        idea,
        price_in_per_m=price_in_per_m,
        price_out_per_m=price_out_per_m,
        env=env,
    )
    return _render_markdown(data)


def build_report_html(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Return the self-contained HTML report. Never raises on a damaged or missing log."""
    data = collect_report_data(
        run_dir,
        exit_code,
        idea,
        price_in_per_m=price_in_per_m,
        price_out_per_m=price_out_per_m,
        env=env,
    )
    return _render_html(data)


def write_report_html(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Write REPORT.html atomically. Returns its path, or None if it could not be written."""
    text = build_report_html(
        run_dir,
        exit_code,
        idea,
        price_in_per_m=price_in_per_m,
        price_out_per_m=price_out_per_m,
        env=env,
    )
    return _write_atomic(os.path.join(run_dir, "REPORT.html"), text)


def write_reports(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str | None]:
    """Write both REPORT.md and REPORT.html atomically from a single log pass."""
    data = collect_report_data(
        run_dir,
        exit_code,
        idea,
        price_in_per_m=price_in_per_m,
        price_out_per_m=price_out_per_m,
        env=env,
    )
    md_path = _write_atomic(os.path.join(run_dir, "REPORT.md"), _render_markdown(data))
    html_path = _write_atomic(os.path.join(run_dir, "REPORT.html"), _render_html(data))
    return {"markdown": md_path, "html": html_path}


def write_report(
    run_dir: str,
    exit_code: int,
    idea: str = "",
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Write REPORT.md and REPORT.html atomically. Returns the REPORT.md path, or None on error."""
    written = write_reports(
        run_dir,
        exit_code,
        idea,
        price_in_per_m=price_in_per_m,
        price_out_per_m=price_out_per_m,
        env=env,
    )
    return written["markdown"]
