"""Focused unit and CLI tests for the upgraded --plan-only dry-run planner."""

from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from core.cli import EXIT_SUCCESS, main
from core.command_safety import ALLOWED_COMMANDS
from core.dry_run import (
    build_dry_run_plan,
    format_dry_run_markdown,
    format_dry_run_plan,
    save_dry_run_plan,
)


def test_build_plan_desktop_default_pipeline_and_no_price() -> None:
    plan = build_dry_run_plan(
        idea="build a habit tracker",
        engine="desktop",
        mode="real",
        provider="gemma",
        model="gemma-4-31b-it",
        max_steps=40,
        project_dir="/tmp/proj",
        run_dir="/tmp/run",
        env={},
    )
    assert plan["engine"] == "desktop"
    assert len(plan["steps"]) == 5
    assert [s["id"] for s in plan["steps"]] == [
        "research_prompt",
        "deep_research",
        "build_spec",
        "build",
        "graph_review",
    ]
    assert plan["estimate"]["model_calls"]["low"] >= 1
    assert plan["estimate"]["model_calls"]["high"] <= 40
    assert plan["estimate"]["tokens"]["low"] < plan["estimate"]["tokens"]["high"]
    assert plan["estimate"]["cost"]["configured"] is False
    assert plan["estimate"]["cost"]["note"] == "no price configured"
    assert plan["permissions"]["allowlisted_commands"] == sorted(ALLOWED_COMMANDS)
    assert plan["permissions"]["secrets"]["GEMINI_API_KEY"] is False
    assert plan["permissions"]["required_key_present"] is False
    assert "--plan-only" not in plan["next_command"]
    assert "'build a habit tracker'" in plan["next_command"]


def test_build_plan_api_engine_with_pricing_and_caps() -> None:
    secret_val = "sk-secret-must-never-appear"
    env = {
        "OPENAI_API_KEY": secret_val,
        "HUSH_PRICE_IN_PER_M": "2.0",
        "HUSH_PRICE_OUT_PER_M": "8.0",
    }
    plan = build_dry_run_plan(
        idea="notes cli",
        engine="api",
        mode="api",
        provider="openai",
        model="gpt-5-mini",
        max_steps=30,
        max_calls=10,
        max_tokens=20_000,
        project_dir="/tmp/api/project",
        run_dir="/tmp/api",
        env=env,
    )
    assert plan["engine"] == "api"
    assert len(plan["steps"]) == 5
    assert plan["estimate"]["model_calls"]["high"] <= 10
    assert plan["estimate"]["tokens"]["high"] <= 20_000
    assert plan["estimate"]["cost"]["configured"] is True
    assert plan["estimate"]["cost"]["low"] > 0
    assert plan["estimate"]["cost"]["high"] >= plan["estimate"]["cost"]["low"]
    assert plan["permissions"]["browser_or_screen"] == "none"
    assert plan["permissions"]["secrets"]["OPENAI_API_KEY"] is True
    assert plan["permissions"]["secrets"]["GEMINI_API_KEY"] is False

    text = format_dry_run_plan(plan)
    md = format_dry_run_markdown(plan)
    assert secret_val not in text
    assert secret_val not in md
    assert secret_val not in json.dumps(plan)
    assert "OPENAI_API_KEY: present" in text
    assert "GEMINI_API_KEY: missing" in text
    assert "--engine api" in plan["next_command"]


def test_save_dry_run_plan_json_and_markdown(tmp_path: Any) -> None:
    plan = build_dry_run_plan(idea="demo app", engine="api", mode="api", env={})
    json_path = tmp_path / "out" / "plan.json"
    md_path = tmp_path / "out" / "plan.md"

    saved_json = save_dry_run_plan(plan, str(json_path))
    saved_md = save_dry_run_plan(plan, str(md_path))

    assert os.path.isfile(saved_json)
    assert os.path.isfile(saved_md)
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["idea"] == "demo app"
    assert loaded["steps"] == plan["steps"]
    md_text = md_path.read_text(encoding="utf-8")
    assert "## Planned Steps" in md_text
    assert "## Estimated Usage" in md_text
    assert "## Permissions and Access" in md_text
    assert "## Next Command" in md_text


def test_cli_plan_only_desktop_prints_and_saves_without_side_effects(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_runs = tmp_path / "runs"
    plan_file = tmp_path / "plan.json"
    monkeypatch.setattr("core.cli.RUNS_DIR", str(fake_runs))
    monkeypatch.setattr("core.constants.RUNS_DIR", str(fake_runs))
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-value-123")
    monkeypatch.delenv("HUSH_PRICE_IN_PER_M", raising=False)
    monkeypatch.delenv("HUSH_PRICE_OUT_PER_M", raising=False)

    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.desktop_tools.DesktopTools") as mock_dt,
        patch("core.browser_driver.BrowserDriver") as mock_bd,
        patch("core.shell_tool.make_run_cmd") as mock_shell,
    ):
        rc = main(["Build a timer app", "--plan-only", "--plan-out", str(plan_file)])

    assert rc == EXIT_SUCCESS
    assert not fake_runs.exists()
    mock_dt.assert_not_called()
    mock_bd.assert_not_called()
    mock_shell.assert_not_called()

    out = capsys.readouterr().out
    assert "Planned steps:" in out
    assert "Estimated usage:" in out
    assert "no price configured" in out
    assert "Permissions and access:" in out
    assert "GEMINI_API_KEY: present" in out
    assert "super-secret-value-123" not in out
    assert "Next command:" in out
    assert "--plan-only" not in out.split("Next command:")[1]
    assert plan_file.is_file()


def test_cli_plan_only_api_skips_api_engine(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plan_file = tmp_path / "api_plan.md"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with patch("core.api_engine.run_api_engine") as mock_api:
        rc = main(
            ["--engine", "api", "--provider", "openai", "Build a CLI", "--plan-only", "--plan-out", str(plan_file)]
        )

    assert rc == EXIT_SUCCESS
    mock_api.assert_not_called()
    out = capsys.readouterr().out
    assert "Engine: api" in out
    assert "OPENAI_API_KEY: missing (required)" in out
    assert plan_file.is_file()
    assert "# Dry-Run Plan" in plan_file.read_text(encoding="utf-8")


def test_cli_plan_only_uses_custom_pipeline(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pipe_file = tmp_path / "custom.json"
    pipe_file.write_text(
        json.dumps(
            {
                "version": 1,
                "max_build_rounds": 2,
                "stages": [
                    {
                        "id": "spec",
                        "title": "Write spec",
                        "agent": "claude",
                        "enabled": True,
                        "instructions": "Write the spec.",
                    },
                    {
                        "id": "skip_me",
                        "title": "Skipped step",
                        "agent": "gemini",
                        "enabled": False,
                        "instructions": "Do nothing.",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    fake_runs = tmp_path / "runs"
    monkeypatch.setattr("core.cli.RUNS_DIR", str(fake_runs))
    monkeypatch.setattr("core.constants.RUNS_DIR", str(fake_runs))

    with patch("core.dpi.make_dpi_aware", return_value="ok"):
        rc = main(["Custom app", "--pipeline", str(pipe_file), "--plan-only"])

    assert rc == EXIT_SUCCESS
    out = capsys.readouterr().out
    assert "Write spec [claude, enabled]" in out
    assert "Skipped step [gemini, disabled]" in out
