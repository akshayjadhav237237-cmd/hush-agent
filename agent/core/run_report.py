"""A plain-language report written at the end of every run (``runs/<id>/REPORT.md``).

It answers "what happened?" without reading the raw audit log: the outcome and why, how far the
workflow got, what was produced, what went wrong, how often the human was asked, and what to do next.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Any

from core.artifacts import list_artifacts
from core.audit import redact
from core.progress_guard import is_failure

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
        "A model-usage cap you set (--max-tokens, --max-calls or a daily limit) was reached. Raise it or wait, then resume with --resume latest.",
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


def build_report(run_dir: str, exit_code: int, idea: str = "") -> str:
    """Return the report as Markdown. Never raises on a damaged or missing log."""
    events = _read_events(run_dir)
    title, advice = OUTCOMES.get(exit_code, (f"Exited with code {exit_code}", "See the problems below."))
    run_id = os.path.basename(os.path.normpath(run_dir))

    tools_used: dict[str, int] = {}
    stages: list[str] = []
    problems: list[str] = []
    gates = 0
    prev_gate_trigger: str | None = None
    tokens_in = tokens_out = 0
    summary = ""
    for e in events:
        fields = e.get("fields", {}) if isinstance(e.get("fields"), dict) else {}
        name = e.get("event")
        if name != "gate":
            prev_gate_trigger = None
        if name == "tool_call":
            tool = str(fields.get("tool", ""))
            tools_used[tool] = tools_used.get(tool, 0) + 1
            for prefix, stage in STAGE_BY_TOOL:
                if tool.startswith(prefix) and stage not in stages:
                    stages.append(stage)
        elif name == "tool_result":
            result = str(fields.get("result", ""))
            if is_failure(result):
                problems.append(f"`{fields.get('tool', '?')}`: {result[:200]}")
        elif name == "model_text":
            for key in ("prompt_tokens", "completion_tokens"):
                value = fields.get(key)
                if isinstance(value, int) and not isinstance(value, bool):
                    if key == "prompt_tokens":
                        tokens_in += value
                    else:
                        tokens_out += value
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
            summary = str(fields.get("summary", ""))
        elif name in ("stuck", "model_failure", "max_steps"):
            problems.append(f"{name}: {fields.get('reason') or fields.get('error') or ''}".strip())

    seconds = ""
    if events:
        try:
            seconds = f"{float(events[-1].get('t', 0)):.0f} s"
        except (TypeError, ValueError):
            seconds = ""
    artifacts = list_artifacts(run_dir)
    lines = [
        f"# Run {run_id}",
        "",
        f"**Outcome:** {title}  ",
        f"**What to do next:** {advice}",
        "",
        f"- Idea: {redact(idea, limit=-1) if idea else '(not recorded)'}",
        f"- Duration: {seconds or 'unknown'}; steps logged: {len(events)}; tool calls: {sum(tools_used.values())}",
        f"- Times Hush asked a human: {gates}",
        f"- Model tokens used: {tokens_in:,} in, {tokens_out:,} out"
        if (tokens_in or tokens_out)
        else "- Model tokens used: not recorded",
        f"- Workflow stages reached: {', '.join(stages) if stages else 'none yet'}",
        f"- Artifacts saved: {', '.join(artifacts) if artifacts else 'none'}",
    ]
    if summary:
        lines += ["", "## Final summary", summary]
    lines += ["", "## Last problems"]
    lines += [f"- {p}" for p in problems[-8:]] or ["- None recorded."]
    if tools_used:
        top = sorted(tools_used.items(), key=lambda kv: -kv[1])[:8]
        lines += ["", "## Most used tools", ", ".join(f"{t} x{n}" for t, n in top)]
    if os.path.isfile(os.path.join(run_dir, "frames", "latest.png")):
        lines += ["", "Last picture of what the agent saw: `frames/latest.png`."]
    lines += ["", f"_Written {datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}_", ""]
    return "\n".join(lines)


def write_report(run_dir: str, exit_code: int, idea: str = "") -> str | None:
    """Write REPORT.md atomically. Returns its path, or None if it could not be written."""
    try:
        text = build_report(run_dir, exit_code, idea)
        path = os.path.join(run_dir, "REPORT.md")
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        return path
    except OSError:
        return None
