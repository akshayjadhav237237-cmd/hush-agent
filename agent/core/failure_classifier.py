"""Smart run diagnostics and failure classification for Hush runs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.audit import redact
from core.constants import (
    EXIT_BUDGET,
    EXIT_FAILSAFE,
    EXIT_KILL,
    EXIT_KILLTEST_TIMEOUT,
    EXIT_MAX_STEPS,
    EXIT_MODEL_FAILURE,
    EXIT_NO_INTERACTIVE_DESKTOP,
    EXIT_OK,
    EXIT_STUCK,
)

CATEGORIES: tuple[str, ...] = (
    "success",
    "quota",
    "timeout",
    "selector_stale",
    "login_required",
    "kill_switch",
    "failsafe",
    "max_steps",
    "stuck",
    "non_interactive_desktop",
    "network",
    "syntax_error",
    "unknown",
)

EVIDENCE_LIMIT: int = 240

_CATEGORY_META: dict[str, tuple[str, str, str]] = {
    "success": (
        "ok",
        "Run succeeded",
        "No action needed. Review report.json or generated artifacts if desired.",
    ),
    "quota": (
        "error",
        "Quota or usage limit reached",
        "Wait for the quota window to reset, increase usage limits (--max-tokens/--max-calls), or switch providers/models.",
    ),
    "timeout": (
        "error",
        "Run or request timed out",
        "Retry the run, increase the timeout budget, or check whether the target app or model API is stalled.",
    ),
    "selector_stale": (
        "error",
        "UI selector is stale",
        "Refresh the page or app state and update the target selector/instructions for the current UI.",
    ),
    "login_required": (
        "warn",
        "Login required",
        "Sign in to the target site or application in the active session, then re-run.",
    ),
    "kill_switch": (
        "warn",
        "Stopped by kill switch",
        "The kill switch halted the run. Verify everything is safe and start a new run when ready.",
    ),
    "failsafe": (
        "warn",
        "Stopped by failsafe",
        "The mouse failsafe triggered. Avoid moving the cursor into a screen corner during automation and retry.",
    ),
    "max_steps": (
        "warn",
        "Maximum steps reached",
        "Increase --max-steps, break the task into smaller steps, or make the prompt more specific.",
    ),
    "stuck": (
        "error",
        "Agent got stuck",
        "Inspect the last screenshots and audit events, adjust the prompt or starting state, and retry.",
    ),
    "non_interactive_desktop": (
        "error",
        "No interactive desktop",
        "Run Hush inside an active, unlocked desktop session rather than a locked or headless context.",
    ),
    "network": (
        "error",
        "Network error",
        "Check internet, proxy, and firewall connectivity to the target service and model API, then retry.",
    ),
    "syntax_error": (
        "error",
        "Syntax error detected",
        "Fix the reported SyntaxError in the generated script or code and re-run.",
    ),
    "unknown": (
        "error",
        "Unknown failure",
        "Inspect report.json and audit.jsonl for details and re-run after addressing the root cause.",
    ),
}

_EXIT_CODE_MAP: dict[int, str] = {
    EXIT_OK: "success",
    EXIT_FAILSAFE: "failsafe",
    EXIT_KILL: "kill_switch",
    EXIT_MAX_STEPS: "max_steps",
    EXIT_NO_INTERACTIVE_DESKTOP: "non_interactive_desktop",
    EXIT_STUCK: "stuck",
    EXIT_BUDGET: "quota",
}

_TIMEOUT_EXIT_CODES: frozenset[int] = frozenset({EXIT_MODEL_FAILURE, EXIT_KILLTEST_TIMEOUT})

_EVENT_NAME_MAP: dict[str, str] = {
    "quota_exhausted": "quota",
    "selector_stale": "selector_stale",
    "login_required": "login_required",
    "kill": "kill_switch",
    "failsafe_abort": "failsafe",
    "max_steps": "max_steps",
    "stuck": "stuck",
    "non_interactive_desktop": "non_interactive_desktop",
    "finish": "success",
}

_REPORT_TEXT_KEYS: tuple[str, ...] = (
    "error",
    "error_message",
    "reason",
    "stop_reason",
    "message",
    "details",
    "summary",
    "traceback",
    "exception",
    "outcome",
    "status",
)

_FIELD_PRIORITY_KEYS: tuple[str, ...] = (
    "error",
    "error_message",
    "reason",
    "message",
    "detail",
    "details",
    "exception",
    "traceback",
    "status",
    "summary",
)

_KEYWORD_RULES: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "quota",
        (
            re.compile(r"\bquota_exhausted\b", re.IGNORECASE),
            re.compile(r"\bresource_exhausted\b", re.IGNORECASE),
            re.compile(r"\b429\b"),
            re.compile(r"\brate[_\s-]?limit", re.IGNORECASE),
            re.compile(r"\btoo many requests\b", re.IGNORECASE),
            re.compile(r"\busage cap\b", re.IGNORECASE),
            re.compile(r"\bbudget exceeded\b", re.IGNORECASE),
            re.compile(r"\binsufficient_quota\b", re.IGNORECASE),
            re.compile(r"\bquota exceeded\b", re.IGNORECASE),
        ),
    ),
    (
        "login_required",
        (
            re.compile(r"\blogin_required\b", re.IGNORECASE),
            re.compile(r"\blogin required\b", re.IGNORECASE),
            re.compile(r"\bnot logged in\b", re.IGNORECASE),
            re.compile(r"\bsign[_\s-]?in required\b", re.IGNORECASE),
            re.compile(r"\bauthentication required\b", re.IGNORECASE),
            re.compile(r"\bsession expired\b", re.IGNORECASE),
            re.compile(r"\b401\b"),
            re.compile(r"\bunauthorized\b", re.IGNORECASE),
        ),
    ),
    (
        "selector_stale",
        (
            re.compile(r"\bselector_stale\b", re.IGNORECASE),
            re.compile(r"\bstale element\b", re.IGNORECASE),
            re.compile(r"\bstaleelementreference", re.IGNORECASE),
            re.compile(r"\bselector not found\b", re.IGNORECASE),
            re.compile(r"\belement not found\b", re.IGNORECASE),
            re.compile(r"\bno such element\b", re.IGNORECASE),
        ),
    ),
    (
        "syntax_error",
        (
            re.compile(r"\bsyntaxerror\b", re.IGNORECASE),
            re.compile(r"\bsyntax error\b", re.IGNORECASE),
            re.compile(r"\bindentationerror\b", re.IGNORECASE),
        ),
    ),
    (
        "kill_switch",
        (
            re.compile(r"\bkill_switch\b", re.IGNORECASE),
            re.compile(r"\bkill switch\b", re.IGNORECASE),
        ),
    ),
    (
        "failsafe",
        (
            re.compile(r"\bfailsafe_abort\b", re.IGNORECASE),
            re.compile(r"\bfailsafeexception\b", re.IGNORECASE),
            re.compile(r"\bfailsafe\b", re.IGNORECASE),
        ),
    ),
    (
        "non_interactive_desktop",
        (
            re.compile(r"\bnon_interactive_desktop\b", re.IGNORECASE),
            re.compile(r"\bno interactive desktop\b", re.IGNORECASE),
            re.compile(r"\bdesktop unavailable\b", re.IGNORECASE),
        ),
    ),
    (
        "max_steps",
        (
            re.compile(r"\bmax_steps\b", re.IGNORECASE),
            re.compile(r"\bmaximum steps\b", re.IGNORECASE),
        ),
    ),
    (
        "stuck",
        (
            re.compile(r"\bagent stuck\b", re.IGNORECASE),
            re.compile(r"\bloop detected\b", re.IGNORECASE),
            re.compile(r"\bno progress\b", re.IGNORECASE),
            re.compile(r"\bstuck\b", re.IGNORECASE),
        ),
    ),
    (
        "timeout",
        (
            re.compile(r"\b504\b"),
            re.compile(r"\bdeadline_exceeded\b", re.IGNORECASE),
            re.compile(r"\btimeouterror\b", re.IGNORECASE),
            re.compile(r"\btimed out\b", re.IGNORECASE),
            re.compile(r"\btimeout\b", re.IGNORECASE),
        ),
    ),
    (
        "network",
        (
            re.compile(r"\bconnectionerror\b", re.IGNORECASE),
            re.compile(r"\bconnection refused\b", re.IGNORECASE),
            re.compile(r"\bconnection reset\b", re.IGNORECASE),
            re.compile(r"\bconnection aborted\b", re.IGNORECASE),
            re.compile(r"\bnetwork unreachable\b", re.IGNORECASE),
            re.compile(r"\bgetaddrinfo\b", re.IGNORECASE),
            re.compile(r"\bname or service not known\b", re.IGNORECASE),
            re.compile(r"\beconnrefused\b", re.IGNORECASE),
            re.compile(r"\beconnreset\b", re.IGNORECASE),
            re.compile(r"\bsslerror\b", re.IGNORECASE),
            re.compile(r"\b502\b"),
            re.compile(r"\b503\b"),
            re.compile(r"\bbad gateway\b", re.IGNORECASE),
            re.compile(r"\bservice unavailable\b", re.IGNORECASE),
        ),
    ),
)


def _read_report(run_path: Path) -> dict[str, Any]:
    """Safely read report.json if present and return a dictionary."""
    report_file = run_path / "report.json"
    if not report_file.is_file():
        return {}
    try:
        raw = json.loads(report_file.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return {}
    if isinstance(raw, dict):
        return raw
    return {}


def _read_audit_entries(run_path: Path) -> list[dict[str, Any]]:
    """Safely read audit.jsonl, skipping missing, empty, or corrupt lines."""
    audit_file = run_path / "audit.jsonl"
    if not audit_file.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        with audit_file.open(encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if isinstance(parsed, dict):
                    entries.append(parsed)
    except OSError:
        return []
    return entries


def _extract_exit_code(report: dict[str, Any]) -> int | None:
    """Extract an integer exit code from report.json when available."""
    val = report.get("exit_code")
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.lstrip("-").isdigit():
            try:
                return int(stripped)
            except ValueError:
                return None
    return None


def _collect_strings(obj: Any, priority_keys: tuple[str, ...] = ()) -> list[str]:
    """Collect string snippets from a dict/list/scalar, prioritizing key order."""
    out: list[str] = []
    if isinstance(obj, str):
        text = obj.strip()
        if text:
            out.append(text)
        return out
    if isinstance(obj, dict):
        seen: set[str] = set()
        for key in priority_keys:
            if key in obj:
                seen.add(key)
                out.extend(_collect_strings(obj[key]))
        for key, value in obj.items():
            if key in seen:
                continue
            out.extend(_collect_strings(value))
        return out
    if isinstance(obj, list):
        for item in obj:
            out.extend(_collect_strings(item))
        return out
    return out


def _match_keywords(text: str) -> str | None:
    """Return the first matching failure category for a text snippet."""
    for category, patterns in _KEYWORD_RULES:
        for pattern in patterns:
            if pattern.search(text):
                return category
    return None


def _make_result(category: str, evidence: str, exit_code: int | None) -> dict[str, Any]:
    """Build a normalized diagnostic result dictionary with redacted evidence."""
    resolved = category if category in _CATEGORY_META else "unknown"
    severity, title, hint = _CATEGORY_META[resolved]
    clean_evidence = redact(evidence.strip(), limit=EVIDENCE_LIMIT) if evidence else ""
    return {
        "category": resolved,
        "severity": severity,
        "title": title,
        "hint": hint,
        "evidence": clean_evidence,
        "exit_code": exit_code,
    }


def _scan_report(report: dict[str, Any]) -> tuple[str | None, str]:
    """Scan report.json fields for failure keywords and return (category, evidence)."""
    candidates = _collect_strings(report, _REPORT_TEXT_KEYS)
    for text in candidates:
        matched = _match_keywords(text)
        if matched is not None:
            return matched, text
    return None, ""


def _scan_audit(entries: list[dict[str, Any]]) -> tuple[str | None, str]:
    """Scan audit entries from newest to oldest for failure events or keywords."""
    for entry in reversed(entries):
        event_raw = entry.get("event")
        event_name = event_raw.strip() if isinstance(event_raw, str) else ""
        fields_raw = entry.get("fields")
        fields: dict[str, Any] = fields_raw if isinstance(fields_raw, dict) else {}

        field_texts = _collect_strings(fields, _FIELD_PRIORITY_KEYS)
        best_snippet = field_texts[0] if field_texts else event_name

        if event_name:
            lower_event = event_name.lower()
            mapped = _EVENT_NAME_MAP.get(lower_event)
            if mapped is not None and mapped != "success":
                return mapped, best_snippet
            event_kw = _match_keywords(event_name)
            if event_kw is not None:
                return event_kw, best_snippet

        for text in field_texts:
            matched = _match_keywords(text)
            if matched is not None:
                return matched, text

    return None, ""


def _fallback_evidence(report: dict[str, Any], entries: list[dict[str, Any]]) -> str:
    """Pick the most informative raw evidence string when no keyword matched."""
    for key in _REPORT_TEXT_KEYS:
        val = report.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

    for entry in reversed(entries):
        fields_raw = entry.get("fields")
        if isinstance(fields_raw, dict):
            texts = _collect_strings(fields_raw, _FIELD_PRIORITY_KEYS)
            if texts:
                return texts[0]
        event_raw = entry.get("event")
        if isinstance(event_raw, str) and event_raw.strip():
            return event_raw.strip()

    return ""


def classify_run(run_dir: str | Path) -> dict[str, Any]:
    """Classify a Hush run directory into a diagnostic category with fix hints."""
    run_path = Path(run_dir)
    report = _read_report(run_path)
    entries = _read_audit_entries(run_path)
    exit_code = _extract_exit_code(report)

    if exit_code is not None and exit_code in _EXIT_CODE_MAP:
        mapped_category = _EXIT_CODE_MAP[exit_code]
        evidence = _fallback_evidence(report, entries)
        if not evidence:
            evidence = f"exit_code={exit_code}"
        return _make_result(mapped_category, evidence, exit_code)

    audit_category, audit_evidence = _scan_audit(entries)
    if audit_category is not None:
        return _make_result(audit_category, audit_evidence, exit_code)

    report_category, report_evidence = _scan_report(report)
    if report_category is not None:
        return _make_result(report_category, report_evidence, exit_code)

    if exit_code is not None and exit_code in _TIMEOUT_EXIT_CODES:
        evidence = _fallback_evidence(report, entries) or f"exit_code={exit_code}"
        return _make_result("timeout", evidence, exit_code)

    evidence = _fallback_evidence(report, entries)
    if not evidence and exit_code is not None:
        evidence = f"exit_code={exit_code}"
    return _make_result("unknown", evidence, exit_code)
