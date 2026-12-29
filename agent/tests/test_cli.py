"""Unit tests for Hush CLI parser and entrypoint."""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from core.checkpoint import RunState, save_checkpoint
from core.cli import (
    EXIT_ERROR,
    EXIT_FAILSAFE,
    EXIT_HUMAN_TIMEOUT,
    EXIT_KILL,
    EXIT_MAX_STEPS,
    EXIT_SUCCESS,
    main,
    parse_args,
)
from core.constants import EXIT_OK


@pytest.fixture(autouse=True)
def mock_build_tools_for_cli_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mock build_tools to isolate CLI logic from schema definitions."""
    monkeypatch.setattr("core.tool_schema.build_tools", lambda **kw: MagicMock(name="mock_tools"))


class FakeModel:
    """Mock model client."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def generate(self, contents: list[Any]) -> Any:
        return MagicMock()


class FakeDesktop:
    """Mock desktop."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def funcs(self) -> dict[str, Any]:
        return {}

    def paste_any(self, text: str, press_enter: bool = False) -> str:
        return "pasted"

    def clipboard_full(self) -> str:
        return ""

    def screenshot_png(self) -> bytes:
        return b"fake"


def test_parse_args_positional_idea() -> None:
    args = parse_args(["build", "a", "weather", "app"])
    assert args.idea == ["build", "a", "weather", "app"]
    assert args.resume is None
    assert not args.demo
    assert args.max_steps == 80


def test_parse_args_resume_flag() -> None:
    # No arg to resume -> "latest"
    args_default = parse_args(["--resume"])
    assert args_default.resume == "latest"

    # Specific run ID
    args_explicit = parse_args(["--resume", "20261022-120000"])
    assert args_explicit.resume == "20261022-120000"


def test_parse_args_all_flags() -> None:
    args = parse_args(
        [
            "portfolio",
            "--demo",
            "--demo-limit",
            "--demo-answer",
            "PostgreSQL",
            "--account-switch",
            "--i-accept-account-switch-terms",
            "--log-text",
            "--max-steps",
            "42",
        ]
    )
    assert args.idea == ["portfolio"]
    assert args.demo is True
    assert args.demo_limit is True
    assert args.demo_answer == "PostgreSQL"
    assert args.account_switch is True
    assert args.i_accept_account_switch_terms is True
    assert args.log_text is True
    assert args.max_steps == 42


def test_main_help_exits_zero_without_api_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "Hush" in captured.out
    assert "--resume" in captured.out
    assert "--provider" in captured.out


def test_demo_help_text_states_gemini_api_key_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    normalized_out = " ".join(captured.out.split())
    assert "Simulate desktop environment; still requires GEMINI_API_KEY for model inference" in normalized_out


def test_main_empty_idea_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    code = main([])
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert "Error: Please provide a project idea" in captured.out


def test_main_fresh_run_with_factories(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    with patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop:
        code = main(
            ["a", "todo", "app"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_loop.assert_called_once()
        ctx = mock_loop.call_args[0][0]
        assert ctx.state.idea == "a todo app"
        assert os.path.exists(os.path.join(ctx.run_dir, "checkpoint.json"))


def test_main_resume_no_saved_runs_fails(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    code = main(["--resume"])
    assert code == EXIT_ERROR


def test_main_resume_existing_run(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    run_dir = os.path.join(fake_runs, "20261022-100000")
    save_checkpoint(run_dir, RunState(run_id="20261022-100000", idea="Original idea", step=3))

    with patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop:
        code = main(
            ["--resume", "20261022-100000"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_loop.assert_called_once()
        first_msg = mock_loop.call_args[0][4]
        assert "Original idea" in first_msg


def test_main_account_switch_declined(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUSH_CHROME_PROFILES", "Profile 1, Profile 2")
    # Not passing --i-accept-account-switch-terms and mocking confirm input as 'no'
    with patch("builtins.input", return_value="no"):
        code = main(["an", "idea", "--account-switch"])
        assert code == EXIT_ERROR


def test_parse_args_provider() -> None:
    # Default is gemma
    args_default = parse_args(["some", "idea"])
    assert args_default.provider == "gemma"

    # Explicit openai
    args_openai = parse_args(["some", "idea", "--provider", "openai"])
    assert args_openai.provider == "openai"

    # Invalid choice exits
    with pytest.raises(SystemExit):
        parse_args(["some", "idea", "--provider", "unsupported"])


def test_main_provider_routing_default_gemma(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("GEMINI_API_KEY", "mock-gemini-key")

    with (
        patch("core.model_client.ModelClient", return_value=FakeModel()) as mock_client_cls,
        patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop,
    ):
        code = main(
            ["test", "gemma", "flow"],
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_client_cls.assert_called_once()
        assert mock_client_cls.call_args[0][0] == "gemini-3.5-flash-lite"
        mock_loop.assert_called_once()
        ctx = mock_loop.call_args[0][0]
        # Inspect audit.jsonl for run_start event
        audit_file = os.path.join(ctx.run_dir, "audit.jsonl")
        assert os.path.exists(audit_file)
        with open(audit_file, "r", encoding="utf-8") as f:
            first_event = f.readline()
            assert '"event": "run_start"' in first_event
            assert '"provider": "gemma"' in first_event
            assert '"model": "gemini-3.5-flash-lite"' in first_event

    captured = capsys.readouterr()
    assert "PROVIDER: gemma / gemini-3.5-flash-lite" in captured.out


def test_main_provider_routing_openai(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("OPENAI_API_KEY", "mock-openai-key")

    with (
        patch("core.openai_client.OpenAIModelClient", return_value=FakeModel()) as mock_openai_cls,
        patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop,
    ):
        code = main(
            ["test", "openai", "flow", "--provider", "openai"],
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_openai_cls.assert_called_once()
        assert mock_openai_cls.call_args[0][0] == "gpt-4o"
        mock_loop.assert_called_once()
        ctx = mock_loop.call_args[0][0]
        audit_file = os.path.join(ctx.run_dir, "audit.jsonl")
        assert os.path.exists(audit_file)
        with open(audit_file, "r", encoding="utf-8") as f:
            first_event = f.readline()
            assert '"event": "run_start"' in first_event
            assert '"provider": "openai"' in first_event
            assert '"model": "gpt-4o"' in first_event

    captured = capsys.readouterr()
    assert "PROVIDER: openai / gpt-4o" in captured.out


def test_main_demo_mode_prints_provider(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("GEMINI_API_KEY", "mock-gemini-key")
    monkeypatch.setenv("OPENAI_API_KEY", "mock-openai-key")

    with (
        patch("core.model_client.ModelClient", return_value=FakeModel()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code = main(["test", "demo", "--demo", "--demo-answer", "sqlite"])
        assert code == EXIT_OK
    captured = capsys.readouterr()
    assert "DEMO MODE: simulated desktop, real gemma calls" in captured.out

    with (
        patch("core.openai_client.OpenAIModelClient", return_value=FakeModel()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code = main(["test", "demo", "--demo", "--provider", "openai", "--demo-answer", "sqlite"])
        assert code == EXIT_OK
    captured = capsys.readouterr()
    assert "DEMO MODE: simulated desktop, real openai calls" in captured.out


# --- J-001 Regression Tests ---


def test_main_demo_missing_gemini_api_key_exits_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code = main(["--demo", "--demo-answer", "SQLite", "a modern task board application"])
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert (
        "Error: GEMINI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set GEMINI_API_KEY and retry."
    ) in captured.out


def test_main_demo_bare_missing_gemini_api_key_exits_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code = main(["--demo"])
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert (
        "Error: GEMINI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set GEMINI_API_KEY and retry."
    ) in captured.out


def test_main_real_missing_gemini_api_key_exits_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code = main(["build", "something"])
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert (
        "Error: GEMINI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set GEMINI_API_KEY and retry."
    ) in captured.out


def test_main_openai_missing_api_key_exits_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    code = main(["build", "something", "--provider", "openai"])
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert (
        "Error: OPENAI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set OPENAI_API_KEY and retry."
    ) in captured.out


# --- A-018 Regression Tests ---


def test_exit_code_constants() -> None:
    import core.constants as constants

    assert EXIT_SUCCESS == 0
    assert EXIT_ERROR == 1
    assert EXIT_FAILSAFE == 2
    assert EXIT_KILL == 3
    assert EXIT_MAX_STEPS == 4
    assert EXIT_HUMAN_TIMEOUT == 5

    assert getattr(constants, "EXIT_SUCCESS") == 0
    assert getattr(constants, "EXIT_HUMAN_TIMEOUT") == 5


def test_main_maps_exit_codes_consistently(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    for exit_code in (EXIT_SUCCESS, EXIT_FAILSAFE, EXIT_KILL, EXIT_MAX_STEPS, EXIT_HUMAN_TIMEOUT):
        with patch("core.loop.run_loop", return_value=exit_code):
            code = main(
                ["test", "idea"],
                model_factory=lambda **kw: FakeModel(),
                desktop_factory=lambda **kw: FakeDesktop(),
            )
            assert code == exit_code


# --- Provider and Model Validation Tests ---


def test_main_unknown_provider_cli_exits_error() -> None:
    code = main(["some", "idea", "--provider", "unsupported"])
    assert code == EXIT_ERROR


def test_main_unknown_provider_bypassing_parse_args(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    fake_args = MagicMock(
        demo=False,
        provider="invalid_provider",
        model=None,
        doctor=False,
        doctor_ui=False,
        calibrate=False,
        resume=None,
        idea=["test"],
        log_text=False,
    )
    with patch("core.cli.parse_args", return_value=fake_args):
        code = main(["test"])
        assert code == EXIT_ERROR
        captured = capsys.readouterr()
        assert "Error: Unknown provider 'invalid_provider'" in captured.out


# --- PR #11 / R8 CLI Validation, Genesis Seed, DPI, Plan-Only, and Kill Wiring Tests ---


def test_help_includes_selftest_and_pr11_flags(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify --help documents --selftest stages and all PR #11 flags clearly."""
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    for flag in ("--doctor", "--doctor-ui", "--calibrate", "--plan-only", "--pipeline", "--selftest"):
        assert flag in out
    for stage in ("basic", "model", "chrome", "claude", "gemini", "antigravity", "all"):
        assert stage in out
    assert "pipeline.default.json" in out
    assert "pipeline.json" in out


@pytest.mark.parametrize(
    "argv",
    [
        ["--unknown-flag"],
        ["--selftest", "invalid-stage"],
        ["--selftest", "--demo"],
        ["--selftest", "--resume"],
        ["--selftest", "--doctor"],
        ["--calibrate", "--demo"],
        ["--doctor", "--demo"],
        ["--doctor-ui", "--resume"],
        ["an", "idea", "--account-switch"],
        ["an", "idea", "--max-steps", "0"],
    ],
)
def test_invalid_and_conflicting_cli_flags_fail_nonzero(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """Verify unknown flags, invalid selftest stage, and conflicting flags fail with EXIT_ERROR."""
    code = main(argv)
    assert code == EXIT_ERROR
    captured = capsys.readouterr()
    assert (captured.out + captured.err).strip() != ""


def test_selftest_invalid_stage_bypassing_parse_args(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify invalid --selftest stage fails early even if parse_args is bypassed."""
    fake_args = MagicMock(
        demo=False,
        provider="gemma",
        model=None,
        doctor=False,
        doctor_ui=False,
        calibrate=False,
        selftest="bogus",
        resume=None,
        plan_only=False,
        account_switch=False,
        max_steps=10,
        idea=["test"],
        log_text=False,
    )
    with patch("core.cli.parse_args", return_value=fake_args):
        code = main(["--selftest", "bogus"])
        assert code == EXIT_ERROR
        assert "Unknown --selftest stage 'bogus'" in capsys.readouterr().out


def test_selftest_is_opt_in_and_never_runs_on_normal_invocation(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify run_selftest is never invoked during normal CLI runs and runs only when --selftest is given."""
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    with patch("core.selftest.run_selftest") as mock_selftest, patch("core.loop.run_loop", return_value=EXIT_OK):
        code = main(
            ["build", "app", "--demo"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_selftest.assert_not_called()

    with (
        patch("core.dpi.make_dpi_aware", return_value="dpi-ok") as mock_dpi,
        patch("core.selftest.run_selftest", return_value=0) as mock_selftest,
        patch("core.killswitch.KillSwitch") as mock_ks_cls,
    ):
        diag_kill = MagicMock()
        diag_kill.is_set.return_value = False
        mock_ks_cls.return_value = diag_kill
        code = main(["--selftest", "model"])
        assert code == EXIT_SUCCESS
        mock_dpi.assert_called_once()
        mock_ks_cls.assert_called_once_with()
        diag_kill.start.assert_called_once()
        diag_kill.stop.assert_called_once()
        mock_selftest.assert_called_once_with("model", kill=diag_kill)


def test_diagnostic_modes_call_make_dpi_aware(tmp_path: Any) -> None:
    """Verify --calibrate, --doctor, and --doctor-ui call make_dpi_aware before executing."""
    with (
        patch("core.dpi.make_dpi_aware", return_value="dpi-ok") as mock_dpi,
        patch("core.antigravity_driver.run_calibration", return_value=0) as mock_cal,
        patch("core.killswitch.KillSwitch") as mock_ks_cls,
    ):
        diag_kill = MagicMock()
        diag_kill.is_set.return_value = False
        mock_ks_cls.return_value = diag_kill
        assert main(["--calibrate"]) == 0
        mock_dpi.assert_called_once()
        mock_ks_cls.assert_called_once_with()
        diag_kill.start.assert_called_once()
        diag_kill.stop.assert_called_once()
        mock_cal.assert_called_once_with(kill=diag_kill)

    with (
        patch("core.dpi.make_dpi_aware", return_value="dpi-ok") as mock_dpi,
        patch("core.doctor.run_doctor", return_value=(0, [])) as mock_doc,
    ):
        assert main(["--doctor"]) == 0
        mock_dpi.assert_called_once()
        mock_doc.assert_called_once()

    with (
        patch("core.dpi.make_dpi_aware", return_value="dpi-ok") as mock_dpi,
        patch("core.browser_driver.run_doctor_ui", return_value=0) as mock_doc_ui,
    ):
        assert main(["--doctor-ui"]) == 0
        mock_dpi.assert_called_once()
        mock_doc_ui.assert_called_once()


def test_diagnostics_abort_cleanly_on_kill_and_failsafe(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --calibrate and --selftest wire KillSwitch, stop in finally, and handle kill/failsafe without tracebacks."""
    from core.cli import EXIT_FAILSAFE, EXIT_KILL

    class FailSafeException(Exception):
        pass

    # 1. --calibrate aborted via triggered KillSwitch
    with patch("core.dpi.make_dpi_aware", return_value="dpi-ok"), patch("core.killswitch.KillSwitch") as mock_ks_cls:
        diag_kill = MagicMock()
        diag_kill.is_set.side_effect = [True]

        def _cal_with_kill(*, kill: Any = None) -> int:
            assert kill is diag_kill
            return 0

        mock_ks_cls.return_value = diag_kill
        with patch("core.antigravity_driver.run_calibration", side_effect=_cal_with_kill):
            code = main(["--calibrate"])
        assert code == EXIT_KILL
        diag_kill.start.assert_called_once()
        diag_kill.stop.assert_called_once()
        out = capsys.readouterr().out
        assert "Aborting calibration: kill switch triggered." in out
        assert "Traceback" not in out

    # 2. --selftest aborted via triggered KillSwitch (and cleans up KillSwitch)
    with patch("core.dpi.make_dpi_aware", return_value="dpi-ok"), patch("core.killswitch.KillSwitch") as mock_ks_cls:
        diag_kill = MagicMock()
        diag_kill.is_set.return_value = True
        mock_ks_cls.return_value = diag_kill

        def _st_with_kill(stage: str, *, kill: Any = None) -> int:
            assert stage == "chrome"
            assert kill is diag_kill
            return EXIT_KILL

        with patch("core.selftest.run_selftest", side_effect=_st_with_kill):
            code = main(["--selftest", "chrome"])
        assert code == EXIT_KILL
        diag_kill.start.assert_called_once()
        diag_kill.stop.assert_called_once()
        out = capsys.readouterr().out
        assert "Aborting self-test: kill switch triggered." in out
        assert "Traceback" not in out

    # 3. FailSafeException exits cleanly without traceback and stops KillSwitch
    for flag, patch_target in (
        (["--calibrate"], "core.antigravity_driver.run_calibration"),
        (["--selftest", "basic"], "core.selftest.run_selftest"),
    ):
        with (
            patch("core.dpi.make_dpi_aware", return_value="dpi-ok"),
            patch("core.killswitch.KillSwitch") as mock_ks_cls,
        ):
            diag_kill = MagicMock()
            diag_kill.is_set.return_value = False
            mock_ks_cls.return_value = diag_kill
            with patch(patch_target, side_effect=FailSafeException("corner hit")):
                code = main(flag)
            assert code == EXIT_FAILSAFE
            diag_kill.stop.assert_called_once()
            out = capsys.readouterr().out
            assert "mouse-corner failsafe triggered." in out
            assert "Traceback" not in out


def test_plan_only_aligns_schema_and_playbook(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify --plan-only disables browser tools and omits browser_send_artifact instructions (F6)."""
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    with (
        patch("core.tool_schema.build_tools", return_value=MagicMock()) as mock_build_tools,
        patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop,
    ):
        code = main(
            ["a", "notes", "app", "--plan-only"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        mock_build_tools.assert_called_once_with(switch_enabled=False, browser_enabled=False)
        ctx = mock_loop.call_args[0][0]
        first_msg = mock_loop.call_args[0][4]
        assert ctx.plan_only is True
        assert ctx.browser is None
        assert ctx.antigravity is None
        assert "browser_send_artifact" not in first_msg
        assert "BOOTSTRAP prompt to paste into Claude" in first_msg


def test_cli_pipeline_flag_loads_custom_and_rejects_invalid(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify --pipeline loads custom pipeline via load_pipeline and fails cleanly on invalid files."""
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    custom_pipe = tmp_path / "custom_pipeline.json"
    custom_pipe.write_text(
        '{"version": 1, "max_build_rounds": 2, "stages": [{"id": "s1", "title": "Stage 1", "agent": "hush", "enabled": true, "instructions": "Do work"}]}',
        encoding="utf-8",
    )
    with patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop:
        code = main(
            ["custom", "app", "--demo", "--pipeline", str(custom_pipe)],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        assert "Stage 1" in mock_loop.call_args[0][4]

    missing_pipe = tmp_path / "missing_pipeline.json"
    code_err = main(
        ["custom", "app", "--demo", "--pipeline", str(missing_pipe)],
        model_factory=lambda **kw: FakeModel(),
        desktop_factory=lambda **kw: FakeDesktop(),
    )
    assert code_err == EXIT_ERROR
    assert "Error: invalid pipeline:" in capsys.readouterr().out


def test_cli_wires_genesis_seed_on_new_runs_and_preserves_on_resume(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify all new runs pass genesis_seed into AuditLog and verify_chain passes across new & resume runs (I-013)."""
    from core.killswitch import KillSwitch

    # Off Windows the hotkey hook is unavailable and would log an extra audit event.
    monkeypatch.setattr(KillSwitch, "start", lambda self: True)
    import json

    from core.audit import INITIAL_PREV_HASH, verify_chain

    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    with patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop:
        code = main(
            ["seeded", "demo", "app", "--demo"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        ctx = mock_loop.call_args[0][0]
        audit_file = os.path.join(ctx.run_dir, "audit.jsonl")
        seed_file = os.path.join(ctx.run_dir, "audit.seed")
        assert os.path.isfile(audit_file)
        assert os.path.isfile(seed_file)

        with open(audit_file, "r", encoding="utf-8") as f:
            first = json.loads(f.readline())
        assert first["prev"] != INITIAL_PREV_HASH

        assert verify_chain(audit_file) == (True, 1, None)
        ok_wrong, _, _ = verify_chain(audit_file, genesis_seed="wrong-seed")
        assert ok_wrong is False

        # Resume the same run and confirm chain stays valid across both sessions
        code_res = main(
            ["--resume", ctx.run_id, "--demo"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code_res == EXIT_OK
        assert verify_chain(audit_file) == (True, 2, None)


def test_cli_passes_kill_to_antigravity_driver_when_supported(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify cli passes kill=kill into AntigravityDriver when accepted (F3b)."""
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    captured_kwargs: dict[str, Any] = {}

    class _FakeAGWithKill:
        def __init__(self, desktop_tools: Any, ask_human: Any = None, audit: Any = None, kill: Any = None) -> None:
            captured_kwargs["kill"] = kill

    with (
        patch("core.antigravity_driver.AntigravityDriver", _FakeAGWithKill),
        patch("core.browser_driver.BrowserDriver", return_value=MagicMock()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code = main(
            ["real", "app"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )
        assert code == EXIT_OK
        assert captured_kwargs.get("kill") is not None


def test_main_demo_account_switch_declined(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify --demo --account-switch exits with error when terms are declined."""
    monkeypatch.setenv("HUSH_CHROME_PROFILES", "Profile 1, Profile 2")
    with patch("builtins.input", return_value="no"):
        code = main(["an", "idea", "--demo", "--account-switch"])
        assert code == EXIT_ERROR


def test_main_default_real_mode_wires_dpi_bootstrap_pipeline_and_genesis_seed(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify default real mode calls make_dpi_aware, saves claude_bootstrap, uses default load_pipeline, and seeds AuditLog."""
    from core.killswitch import KillSwitch

    # Off Windows the hotkey hook is unavailable and would log an extra audit event.
    monkeypatch.setattr(KillSwitch, "start", lambda self: True)
    import json

    from core.artifacts import load_artifact
    from core.audit import INITIAL_PREV_HASH, verify_chain
    from core.pipeline import default_pipeline

    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path / "project"))

    sentinel_pipe = default_pipeline()
    sentinel_pipe["stages"][0]["instructions"] = (
        'DEFAULT_PIPELINE_SENTINEL: call browser_send_artifact(app="claude", artifact_name="claude_bootstrap")'
    )
    mock_browser = MagicMock()
    mock_ag = MagicMock()

    with (
        patch("core.dpi.make_dpi_aware", return_value="per-monitor DPI aware") as mock_dpi,
        patch("core.pipeline.load_pipeline", return_value=sentinel_pipe) as mock_load_pipe,
        patch("core.browser_driver.BrowserDriver", return_value=mock_browser) as mock_browser_cls,
        patch("core.antigravity_driver.AntigravityDriver", return_value=mock_ag) as mock_ag_cls,
        patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop,
    ):
        code = main(
            ["Build an app"],
            model_factory=lambda **kw: FakeModel(),
            desktop_factory=lambda **kw: FakeDesktop(),
        )

    assert code == EXIT_OK
    mock_dpi.assert_called_once()
    mock_load_pipe.assert_called_once_with()
    mock_browser_cls.assert_called_once()
    mock_ag_cls.assert_called_once()
    mock_browser.close.assert_called_once()

    ctx = mock_loop.call_args[0][0]
    first_msg = mock_loop.call_args[0][4]
    assert ctx.mode == "real"
    assert ctx.browser is mock_browser
    assert ctx.antigravity is mock_ag
    assert "DEFAULT_PIPELINE_SENTINEL" in first_msg
    assert "claude_bootstrap" in first_msg

    bootstrap_text = load_artifact(ctx.run_dir, "claude_bootstrap")
    assert bootstrap_text is not None and "Build an app" in bootstrap_text

    audit_file = os.path.join(ctx.run_dir, "audit.jsonl")
    seed_file = os.path.join(ctx.run_dir, "audit.seed")
    assert os.path.isfile(audit_file)
    assert os.path.isfile(seed_file)
    with open(audit_file, "r", encoding="utf-8") as f:
        first_entry = json.loads(f.readline())
    assert first_entry["prev"] != INITIAL_PREV_HASH
    assert verify_chain(audit_file) == (True, 1, None)


def test_real_mode_enables_enforce_escalation_while_plan_only_and_demo_do_not(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify real mode sets enforce_escalation=True on DesktopTools while --plan-only and --demo stay unchanged."""
    from core.demo.world import DemoWorld
    from core.desktop_tools import DesktopTools

    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path / "project"))

    captured_desktop_kwargs: list[dict[str, Any]] = []

    def _fake_dt(*args: Any, **kwargs: Any) -> Any:
        captured_desktop_kwargs.append(dict(kwargs))
        return DesktopTools(
            pyautogui=False,
            pyperclip=MagicMock(),
            gw=MagicMock(),
            webbrowser=MagicMock(),
            sleep=lambda _: None,
            **kwargs,
        )

    # 1. Real mode (default) -> enforce_escalation=True
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.desktop_tools.DesktopTools", side_effect=_fake_dt),
        patch("core.browser_driver.BrowserDriver", return_value=MagicMock()),
        patch("core.antigravity_driver.AntigravityDriver", return_value=MagicMock()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code = main(["Build a task tracker"], model_factory=lambda **kw: FakeModel())
    assert code == EXIT_OK
    assert captured_desktop_kwargs[-1]["enforce_escalation"] is True

    # 2. --plan-only -> enforce_escalation=False
    captured_desktop_kwargs.clear()
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.desktop_tools.DesktopTools", side_effect=_fake_dt),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code = main(["Build a task tracker", "--plan-only"], model_factory=lambda **kw: FakeModel())
    assert code == EXIT_OK
    assert captured_desktop_kwargs[-1]["enforce_escalation"] is False

    # 3. --demo -> constructs DemoWorld (no enforce_escalation attribute/block)
    with patch("core.loop.run_loop", return_value=EXIT_OK) as mock_loop:
        code = main(["Build a task tracker", "--demo"], model_factory=lambda **kw: FakeModel())
    assert code == EXIT_OK
    desktop_used = mock_loop.call_args[0][1]
    assert isinstance(desktop_used, DemoWorld)
    assert getattr(desktop_used, "enforce_escalation", False) is False


def test_cli_blocks_non_interactive_desktop_in_real_calibrate_and_selftest_chrome(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI refuses real mode, --calibrate, and --selftest chrome/antigravity/all off Default desktop."""
    from core.cli import EXIT_NO_INTERACTIVE_DESKTOP
    from core.desktop_session import DesktopSessionInfo

    monkeypatch.delenv("HUSH_ALLOW_NON_INTERACTIVE", raising=False)
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    isolated = DesktopSessionInfo(
        platform="win32",
        session_id=3,
        session_name="Console",
        desktop_name="exebox-QAEJ1234",
        interactive=False,
        detail="session=3, SESSIONNAME=Console, desktop=exebox-QAEJ1234",
    )
    monkeypatch.setattr("core.desktop_session.get_desktop_session", lambda: isolated)

    model_called = False

    def _fail_model(**kw: Any) -> Any:
        nonlocal model_called
        model_called = True
        return FakeModel()

    # 1. Real mode refused before DPI/Chrome/mouse/model API
    with (
        patch("core.dpi.make_dpi_aware") as mock_dpi,
        patch("core.browser_driver.BrowserDriver") as mock_bd,
        patch("core.antigravity_driver.AntigravityDriver") as mock_ag,
        patch("core.loop.run_loop") as mock_loop,
    ):
        code_real = main(["Build an app"], model_factory=_fail_model)
    assert code_real == EXIT_NO_INTERACTIVE_DESKTOP
    assert model_called is False
    mock_dpi.assert_not_called()
    mock_bd.assert_not_called()
    mock_ag.assert_not_called()
    mock_loop.assert_not_called()
    out_real = capsys.readouterr().out
    assert "isolated desktop (exebox-QAEJ1234)" in out_real

    # 2. --calibrate refused
    with patch("core.antigravity_driver.run_calibration") as mock_cal:
        code_cal = main(["--calibrate"])
    assert code_cal == EXIT_NO_INTERACTIVE_DESKTOP
    mock_cal.assert_not_called()
    assert "isolated desktop (exebox-QAEJ1234)" in capsys.readouterr().out

    # 3. --selftest chrome / antigravity / all refused
    for stage in ("chrome", "antigravity", "all"):
        with patch("core.selftest.run_selftest") as mock_st:
            code_st = main(["--selftest", stage])
        assert code_st == EXIT_NO_INTERACTIVE_DESKTOP
        mock_st.assert_not_called()
        assert "isolated desktop (exebox-QAEJ1234)" in capsys.readouterr().out

    # 4. Opt-out env var HUSH_ALLOW_NON_INTERACTIVE=1 is ignored when PYTEST_CURRENT_TEST is unset
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("HUSH_ALLOW_NON_INTERACTIVE", "1")
    with patch("core.loop.run_loop") as mock_loop_bypass:
        code_bypass = main(["Build an app"], model_factory=_fail_model)
    assert code_bypass == EXIT_NO_INTERACTIVE_DESKTOP
    assert model_called is False
    mock_loop_bypass.assert_not_called()
    capsys.readouterr()

    # Explicit test_mode=True + HUSH_ALLOW_NON_INTERACTIVE=1 allows bypass in test harnesses
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.desktop_tools.DesktopTools", return_value=FakeDesktop()),
        patch("core.browser_driver.BrowserDriver", return_value=MagicMock()),
        patch("core.antigravity_driver.AntigravityDriver", return_value=MagicMock()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        code_test_mode = main(["Build an app"], model_factory=lambda **kw: FakeModel(), test_mode=True)
    assert code_test_mode == EXIT_OK
    monkeypatch.delenv("HUSH_ALLOW_NON_INTERACTIVE", raising=False)

    # 5. --demo and --plan-only and --selftest basic remain unaffected
    with patch("core.loop.run_loop", return_value=EXIT_OK):
        assert main(["Build an app", "--demo"], model_factory=lambda **kw: FakeModel()) == EXIT_OK
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.desktop_tools.DesktopTools", return_value=FakeDesktop()),
        patch("core.loop.run_loop", return_value=EXIT_OK),
    ):
        assert main(["Build an app", "--plan-only"], model_factory=lambda **kw: FakeModel()) == EXIT_OK
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.selftest.run_selftest", return_value=1) as mock_st_basic,
    ):
        assert main(["--selftest", "basic"]) == 1
        mock_st_basic.assert_called_once()


@pytest.mark.parametrize(
    "flag,value",
    [("--max-tokens", "0"), ("--max-tokens", "-10"), ("--max-calls", "0"), ("--max-calls", "-3")],
)
def test_main_rejects_non_positive_budget_flags(
    flag: str, value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["Build an app", "--demo", flag, value])
    assert code == EXIT_ERROR
    assert f"{flag} must be a positive integer." in capsys.readouterr().out
