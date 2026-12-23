"""Tests for side-by-side run comparison (core.run_compare)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.run_compare import compare_runs, summarize_run_for_compare


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_audit(path: Path, lines: list[str | dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = [line if isinstance(line, str) else json.dumps(line) for line in lines]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def _touch(path: Path, text: str = "ok") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_compare_two_full_mock_runs(tmp_path: Path) -> None:
    run_a = tmp_path / "run_a"
    run_b = tmp_path / "run_b"

    _write_json(
        run_a / "report.json",
        {
            "run_id": "20260101-100000",
            "idea": "Build a timer app",
            "exit_code": 0,
            "status": "finished",
            "model": "gpt-test",
            "fallback_used": False,
            "steps": 10,
            "tokens_in": 600,
            "tokens_out": 400,
            "tokens_total": 1000,
            "duration_s": 50.0,
            "retries": 2,
            "human_asks": 1,
        },
    )
    _write_audit(
        run_a / "audit.jsonl",
        [
            {"t": 10.0, "event": "model_text", "fields": {"prompt_tokens": 600, "completion_tokens": 400}},
            {"t": 20.0, "event": "model_fallback", "fields": {"from_model": "gpt-test", "to_model": "gpt-fb"}},
            {"t": 50.0, "event": "finish", "fields": {}},
        ],
    )
    _touch(run_a / "project" / "app.py")
    _touch(run_a / "project" / "old.py")
    # Ignored directories
    _touch(run_a / "project" / ".git" / "config")
    _touch(run_a / "project" / "node_modules" / "pkg" / "index.js")
    _touch(run_a / "project" / ".venv" / "pyvenv.cfg")
    _touch(run_a / "project" / "__pycache__" / "app.cpython-312.pyc")

    _write_json(
        run_b / "report.json",
        {
            "run_id": "20260101-110000",
            "idea": "Build a timer app",
            "exit_code": 0,
            "status": "finished",
            "model": "gpt-test",
            "fallback_used": False,
            "steps": 7,
            "tokens_in": 400,
            "tokens_out": 260,
            "tokens_total": 660,
            "duration_s": 32.5,
            "retries": 0,
            "human_asks": 0,
        },
    )
    _write_audit(
        run_b / "audit.jsonl",
        [
            {"t": 32.5, "event": "finish", "fields": {}},
        ],
    )
    _touch(run_b / "project" / "app.py")
    _touch(run_b / "project" / "sub" / "new.py")
    _touch(run_b / "project" / "README.md")

    result = compare_runs(run_a, run_b)

    # fallback_used is detected from audit.jsonl even when report.json says False
    assert result["a"]["fallback_used"] is True
    assert result["b"]["fallback_used"] is False

    # Ignored dirs are skipped
    assert result["a"]["file_count"] == 2
    assert result["b"]["file_count"] == 3
    assert result["files"] == {
        "only_a": ["old.py"],
        "only_b": ["README.md", "sub/new.py"],
        "both": ["app.py"],
    }

    assert result["deltas"] == {
        "steps": -3,
        "tokens_total": -340,
        "duration_s": -17.5,
        "retries": -2,
        "human_asks": -1,
        "file_count": 1,
    }

    highlights = result["highlights"]
    assert any("34% fewer tokens" in h for h in highlights)
    assert any("17.5s faster" in h for h in highlights)
    assert any("Only A used a fallback model" in h for h in highlights)


def test_missing_report_json_audit_only_run(tmp_path: Path) -> None:
    run_a = tmp_path / "audit_only_a"
    run_b = tmp_path / "audit_only_b"

    _write_audit(
        run_a / "audit.jsonl",
        [
            {"t": 0.5, "event": "run_start", "fields": {"idea": "Todo CLI", "model": "model-1"}},
            {"t": 3.0, "event": "model_text", "fields": {"prompt_tokens": 100, "completion_tokens": 50}},
            {"t": 4.0, "event": "retry", "fields": {}},
            {"t": 6.0, "event": "gate", "fields": {"trigger": "confirm"}},
            {"t": 12.0, "event": "finish", "fields": {}},
        ],
    )
    _touch(run_a / "project" / "main.py")

    _write_audit(
        run_b / "audit.jsonl",
        [
            {"t": 1.0, "event": "run_start", "fields": {"idea": "Todo CLI", "model": "model-1"}},
            {"t": 2.0, "event": "model_text", "fields": {"prompt_tokens": 80, "completion_tokens": 20}},
            {"t": 8.0, "event": "finish", "fields": {}},
        ],
    )

    result = compare_runs(run_a, run_b)
    assert result["a"]["run_id"] == "audit_only_a"
    assert result["a"]["status"] == "finished"
    assert result["a"]["tokens_in"] == 100
    assert result["a"]["tokens_out"] == 50
    assert result["a"]["tokens_total"] == 150
    assert result["a"]["duration_s"] == 12.0
    assert result["a"]["retries"] == 1
    assert result["a"]["human_asks"] == 1
    assert result["a"]["steps"] == 5

    assert result["deltas"]["tokens_total"] == -50
    assert result["deltas"]["duration_s"] == -4.0
    assert result["deltas"]["retries"] == -1
    assert result["deltas"]["human_asks"] == -1
    assert result["deltas"]["file_count"] == -1


def test_empty_and_corrupt_audit_lines_do_not_crash(tmp_path: Path) -> None:
    run = tmp_path / "corrupt_run"
    _write_audit(
        run / "audit.jsonl",
        [
            "",
            "   ",
            "{not valid json",
            "[1, 2, 3]",
            "null",
            '{"t": "bad", "event": "retry", "fields": "oops"}',
            {"t": 5.5, "event": "model_text", "fields": {"prompt_tokens": True, "completion_tokens": 12}},
        ],
    )

    summary = summarize_run_for_compare(run)
    assert summary["run_id"] == "corrupt_run"
    assert summary["retries"] == 1
    assert summary["tokens_out"] == 12
    assert summary["duration_s"] == 5.5
    assert summary["files"] == []
    assert summary["file_count"] == 0


def test_redacts_fake_secret_in_idea(tmp_path: Path) -> None:
    run = tmp_path / "secret_run"
    fake_secret = "sk-" + "proj-" + ("a1B2c3D4" * 3)
    _write_json(
        run / "report.json",
        {
            "run_id": "secret_run",
            "idea": f"Connect API using {fake_secret}",
            "model": f"proxy-{fake_secret}",
        },
    )

    summary = summarize_run_for_compare(run)
    assert fake_secret not in summary["idea"]
    assert fake_secret not in summary["model"]
    assert summary["idea"]
    assert summary["model"]
