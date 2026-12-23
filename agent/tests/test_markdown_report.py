"""Tests for core.markdown_report."""

from __future__ import annotations

import json
from pathlib import Path

from core.audit import AuditLog
from core.markdown_report import build_markdown_report


def _build_fake_secret() -> str:
    """Build a realistic-looking fake API key at runtime (never hardcoded verbatim)."""
    return "".join(["sk", "-", "proj", "-", "A1b2C3d4E5f6G7h8I9j0K1l2"])


def test_full_mock_run_report(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-2026-12-23"
    run_dir.mkdir()

    audit = AuditLog(str(run_dir), run_id="run-2026-12-23", mode="auto")
    audit.log("run_start", model="gemini-2.5-pro", idea="Build a clean CLI tool")
    audit.log("model_text", text="Working", prompt_tokens=120, completion_tokens=45)
    audit.log("gate", trigger="user_confirm")
    audit.log("finish", exit_code=0, summary="Done")

    report_data = {
        "run_id": "run-2026-12-23",
        "status": "Finished",
        "exit_code": 0,
        "model": "gemini-2.5-pro",
        "fallback_used": True,
        "duration_s": 42.3,
        "steps": 4,
        "tokens_in": 120,
        "tokens_out": 45,
        "human_asks": 1,
        "idea": "Build a clean CLI tool",
    }
    (run_dir / "report.json").write_text(json.dumps(report_data), encoding="utf-8")

    project = run_dir / "project"
    (project / "src").mkdir(parents=True)
    (project / "README.md").write_text("# Hello\n", encoding="utf-8")
    (project / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (project / "__pycache__").mkdir()
    (project / "__pycache__" / "main.cpython-312.pyc").write_bytes(b"")

    verification = {
        "passed": True,
        "checks": [
            {"name": "syntax", "passed": True, "detail": "py_compile ok"},
            {"name": "tests", "passed": True, "detail": "12 passed"},
        ],
    }

    md = build_markdown_report(run_dir, verification=verification)

    assert "# Hush Run Report — run-2026-12-23" in md
    assert "| Status | Finished |" in md
    assert "| Exit code | 0 |" in md
    assert "| Model | gemini-2.5-pro |" in md
    assert "| Fallback used | yes |" in md
    assert "| Duration | 42.3s |" in md
    assert "| Steps | 4 |" in md
    assert "| Tokens | 120 in / 45 out |" in md
    assert "| Human asks | 1 |" in md
    assert "| Audit chain | valid (4 events) |" in md
    assert "> Build a clean CLI tool" in md
    assert "## Post-build verification" in md
    assert "`PASSED`" in md
    assert "| syntax | pass | py_compile ok |" in md
    assert "- `README.md`" in md
    assert "- `src/main.py`" in md
    assert "__pycache__" not in md
    assert "Generated offline from local run artifacts; secrets redacted." in md


def test_audit_only_run_without_report_json(tmp_path: Path) -> None:
    run_dir = tmp_path / "audit-only-run"
    run_dir.mkdir()

    audit = AuditLog(str(run_dir), run_id="audit-only-run", mode="auto")
    audit.log("run_start", model="claude-sonnet", idea="Audit only test")
    audit.log("model_text", text="Step 1", prompt_tokens=50, completion_tokens=20)
    audit.log("finish", exit_code=0, summary="OK")

    md = build_markdown_report(run_dir)

    assert "# Hush Run Report — audit-only-run" in md
    assert "| Audit chain | valid (3 events) |" in md
    assert "| Model | claude-sonnet |" in md
    assert "| Tokens | 50 in / 20 out |" in md
    assert "> Audit only test" in md
    assert "Generated offline from local run artifacts; secrets redacted." in md


def test_secret_in_idea_is_redacted(tmp_path: Path) -> None:
    run_dir = tmp_path / "secret-run"
    run_dir.mkdir()

    fake_secret = _build_fake_secret()
    report_data = {
        "run_id": "secret-run",
        "exit_code": 1,
        "model": f"model-{fake_secret}",
        "error": f"Auth failed with {fake_secret}",
        "idea": f"Connect to service using key {fake_secret}",
    }
    (run_dir / "report.json").write_text(json.dumps(report_data), encoding="utf-8")

    md = build_markdown_report(run_dir)

    assert fake_secret not in md
    assert "[REDACTED]" in md
    assert "> Connect to service using key [REDACTED]" in md


def test_file_list_caps_at_max_files(tmp_path: Path) -> None:
    run_dir = tmp_path / "many-files"
    project = run_dir / "project"
    project.mkdir(parents=True)
    for i in range(10):
        (project / f"file_{i:02d}.txt").write_text("x", encoding="utf-8")

    md = build_markdown_report(run_dir, max_files=4)

    assert "- `file_00.txt`" in md
    assert "- `file_03.txt`" in md
    assert "- `file_04.txt`" not in md
    assert "- ...and 6 more" in md


def test_env_files_excluded_from_file_list(tmp_path: Path) -> None:
    run_dir = tmp_path / "env-run"
    project = run_dir / "project"
    project.mkdir(parents=True)
    (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (project / ".env.local").write_text("SECRET=2\n", encoding="utf-8")
    (project / "app.py").write_text("pass\n", encoding="utf-8")

    md = build_markdown_report(run_dir)

    assert "`app.py`" in md
    assert ".env" not in md
