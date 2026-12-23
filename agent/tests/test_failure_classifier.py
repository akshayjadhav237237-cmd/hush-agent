"""Unit tests for core.failure_classifier."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from core.constants import (
    EXIT_BUDGET,
    EXIT_ERROR,
    EXIT_FAILSAFE,
    EXIT_KILL,
    EXIT_KILLTEST_TIMEOUT,
    EXIT_MAX_STEPS,
    EXIT_MODEL_FAILURE,
    EXIT_NO_INTERACTIVE_DESKTOP,
    EXIT_OK,
    EXIT_STUCK,
)
from core.failure_classifier import CATEGORIES, EVIDENCE_LIMIT, classify_run


def _write_report(run_dir: Path, payload: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.json").write_text(json.dumps(payload), encoding="utf-8")


def _write_audit(run_dir: Path, entries: list[dict[str, Any] | str]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for entry in entries:
        lines.append(entry if isinstance(entry, str) else json.dumps(entry))
    (run_dir / "audit.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _assert_shape(result: dict[str, Any], expected_category: str, expected_severity: str) -> None:
    assert result["category"] == expected_category
    assert result["category"] in CATEGORIES
    assert result["severity"] == expected_severity
    assert isinstance(result["title"], str) and result["title"]
    assert isinstance(result["hint"], str) and result["hint"]
    assert isinstance(result["evidence"], str)
    assert len(result["evidence"]) <= EVIDENCE_LIMIT


@pytest.mark.parametrize(
    ("exit_code", "expected_category", "expected_severity"),
    [
        (EXIT_OK, "success", "ok"),
        (EXIT_FAILSAFE, "failsafe", "warn"),
        (EXIT_KILL, "kill_switch", "warn"),
        (EXIT_MAX_STEPS, "max_steps", "warn"),
        (EXIT_MODEL_FAILURE, "timeout", "error"),
        (EXIT_KILLTEST_TIMEOUT, "timeout", "error"),
        (EXIT_NO_INTERACTIVE_DESKTOP, "non_interactive_desktop", "error"),
        (EXIT_STUCK, "stuck", "error"),
        (EXIT_BUDGET, "quota", "error"),
    ],
)
def test_classify_by_exit_code(
    tmp_path: Path,
    exit_code: int,
    expected_category: str,
    expected_severity: str,
) -> None:
    _write_report(tmp_path, {"exit_code": exit_code, "reason": f"ended with {exit_code}"})
    result = classify_run(tmp_path)
    _assert_shape(result, expected_category, expected_severity)
    assert result["exit_code"] == exit_code


@pytest.mark.parametrize(
    ("event", "fields", "expected_category", "expected_severity"),
    [
        ("quota_exhausted", {"error": "RESOURCE_EXHAUSTED: 429 quota exceeded"}, "quota", "error"),
        ("tool_result", {"error": "HTTP 429 Too Many Requests"}, "quota", "error"),
        ("model_error", {"error": "504 DEADLINE_EXCEEDED waiting for response"}, "timeout", "error"),
        ("tool_result", {"error": "TimeoutError: navigation timed out"}, "timeout", "error"),
        ("selector_stale", {"reason": "selector_stale for submit button"}, "selector_stale", "error"),
        ("tool_result", {"error": "StaleElementReferenceException on button"}, "selector_stale", "error"),
        ("login_required", {"message": "login_required to continue"}, "login_required", "warn"),
        ("tool_result", {"error": "401 Unauthorized session expired"}, "login_required", "warn"),
        ("kill", {"reason": "hotkey pressed"}, "kill_switch", "warn"),
        ("failsafe_abort", {"reason": "cursor moved to corner"}, "failsafe", "warn"),
        ("max_steps", {"reason": "limit hit"}, "max_steps", "warn"),
        ("stuck", {"reason": "repeated screen hash"}, "stuck", "error"),
        (
            "non_interactive_desktop",
            {"reason": "session is locked"},
            "non_interactive_desktop",
            "error",
        ),
        ("tool_result", {"error": "ConnectionError: connection refused by host"}, "network", "error"),
        ("tool_result", {"error": "SyntaxError: invalid syntax at line 12"}, "syntax_error", "error"),
    ],
)
def test_classify_by_audit_keywords(
    tmp_path: Path,
    event: str,
    fields: dict[str, Any],
    expected_category: str,
    expected_severity: str,
) -> None:
    _write_report(tmp_path, {"exit_code": EXIT_ERROR})
    _write_audit(tmp_path, [{"seq": 1, "event": event, "fields": fields}])
    result = classify_run(str(tmp_path))
    _assert_shape(result, expected_category, expected_severity)
    assert result["exit_code"] == EXIT_ERROR


def test_classify_unknown_when_empty(tmp_path: Path) -> None:
    result = classify_run(tmp_path)
    _assert_shape(result, "unknown", "error")
    assert result["exit_code"] is None


def test_missing_and_corrupt_audit_lines_tolerated(tmp_path: Path) -> None:
    _write_report(tmp_path, {"exit_code": EXIT_ERROR, "error": "unrecognized odd failure"})
    _write_audit(
        tmp_path,
        [
            "{not valid json",
            "",
            json.dumps(["a", "list", "not", "dict"]),
            json.dumps({"seq": 4, "event": "tool_result", "fields": {"message": "ConnectionError: reset"}}),
            "{truncated",
        ],
    )
    result = classify_run(tmp_path)
    _assert_shape(result, "network", "error")


def test_corrupt_report_json_tolerated(tmp_path: Path) -> None:
    (tmp_path / "report.json").write_text("{bad json", encoding="utf-8")
    _write_audit(tmp_path, [{"seq": 1, "event": "tool_result", "fields": {"error": "SyntaxError: oops"}}])
    result = classify_run(tmp_path)
    _assert_shape(result, "syntax_error", "error")


def test_exit_code_5_prefers_specific_audit_category(tmp_path: Path) -> None:
    _write_report(tmp_path, {"exit_code": EXIT_MODEL_FAILURE})
    _write_audit(tmp_path, [{"seq": 1, "event": "model_error", "fields": {"error": "429 RESOURCE_EXHAUSTED"}}])
    result = classify_run(tmp_path)
    _assert_shape(result, "quota", "error")
    assert result["exit_code"] == EXIT_MODEL_FAILURE


def test_evidence_redacts_runtime_secret_and_truncates(tmp_path: Path) -> None:
    fake_secret = "sk" + "-" + "proj" + "-" + "TestFakeSecretValue1234567890"
    long_error = f"ConnectionError while using key {fake_secret} " + ("x" * 300)
    _write_report(tmp_path, {"exit_code": EXIT_ERROR})
    _write_audit(tmp_path, [{"seq": 1, "event": "tool_result", "fields": {"error": long_error}}])

    result = classify_run(tmp_path)
    _assert_shape(result, "network", "error")
    assert fake_secret not in result["evidence"]
    assert "[REDACTED]" in result["evidence"]
    assert len(result["evidence"]) <= EVIDENCE_LIMIT
