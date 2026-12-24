"""Unit tests for Hush CLI UX helpers and grouped CLI output."""

from __future__ import annotations

import io
from typing import Any

import pytest

from core.cli import EXIT_ERROR, main
from core.cli_ux import (
    BOLD,
    CYAN,
    GREEN,
    RED,
    RESET,
    YELLOW,
    Progress,
    color_enabled,
    dim,
    err,
    format_error,
    format_kv,
    format_note,
    format_status,
    heading,
    is_safe_run_id,
    ok,
    print_error,
    style,
    warn,
)

BANNED_WORDS = (
    "seamless",
    "leverage",
    "unlock",
    "empower",
    "supercharge",
    "elevate",
    "revolutionize",
    "cutting-edge",
    "game-changer",
    "effortless",
    "robust",
    "delve",
)


class _FakeStream(io.StringIO):
    def __init__(self, tty: bool) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def test_color_enabled_respects_no_color_force_color_and_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    assert color_enabled(_FakeStream(tty=True)) is True
    assert color_enabled(_FakeStream(tty=False)) is False

    # NO_COLOR disables even on TTY and overrides FORCE_COLOR.
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert color_enabled(_FakeStream(tty=True)) is False

    # FORCE_COLOR enables on non-TTY when NO_COLOR is unset.
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert color_enabled(_FakeStream(tty=False)) is True

    # FORCE_COLOR=0 does not force color on.
    monkeypatch.setenv("FORCE_COLOR", "0")
    assert color_enabled(_FakeStream(tty=False)) is False


def test_style_helpers_plain_when_disabled_and_ansi_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    plain = _FakeStream(tty=False)
    assert style("hi", BOLD, stream=plain) == "hi"
    assert heading("Run", stream=plain) == "Run"
    assert dim("meta", stream=plain) == "meta"
    assert ok("ok", stream=plain) == "ok"
    assert warn("warn", stream=plain) == "warn"
    assert err("err", stream=plain) == "err"

    tty = _FakeStream(tty=True)
    assert style("hi", BOLD, stream=tty) == f"{BOLD}hi{RESET}"
    assert heading("Run", stream=tty) == f"{BOLD}{CYAN}Run{RESET}"
    assert ok("ok", stream=tty) == f"{GREEN}ok{RESET}"
    assert warn("warn", stream=tty) == f"{YELLOW}warn{RESET}"
    assert err("err", stream=tty) == f"{RED}{BOLD}err{RESET}"


def test_format_error_and_print_error_include_next_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    text = format_error("Config missing.", "Create config/pipeline.json.", stream=_FakeStream(tty=True))
    assert text == "Error: Config missing.\n  Next: Create config/pipeline.json."

    buf = _FakeStream(tty=False)
    print_error("Disk full.", "Free 1 GB and retry.", stream=buf)
    assert buf.getvalue() == "Error: Disk full.\n  Next: Free 1 GB and retry.\n"


def test_status_kv_note_and_progress_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    buf = _FakeStream(tty=False)

    assert format_status("OK:", "ready", tone="ok", stream=buf) == "OK: ready"
    assert format_kv("PROVIDER", "gemma / model", stream=buf) == "PROVIDER: gemma / model"
    assert format_note("skipping optional step", stream=buf) == "Note: skipping optional step"

    progress = Progress(total=3, stream=buf)
    progress.step("Checking key")
    progress.step("Checking browser")
    progress.step("Finalizing", index=3)
    progress.skip("Optional check")
    progress.done("All checks passed")

    lines = buf.getvalue().splitlines()
    assert lines == [
        "[1/3] Checking key",
        "[2/3] Checking browser",
        "[3/3] Finalizing",
        "Skipped: Optional check",
        "Done: All checks passed",
    ]


@pytest.mark.parametrize(
    ("run_id", "expected"),
    [
        ("20261022-120000", True),
        ("run_abc-123", True),
        ("", False),
        (None, False),
        (".", False),
        ("..", False),
        ("../secret", False),
        ("..\\secret", False),
        ("sub/run", False),
        ("sub\\run", False),
        ("/etc/passwd", False),
        ("run\x00id", False),
    ],
)
def test_is_safe_run_id(run_id: str | None, expected: bool) -> None:
    assert is_safe_run_id(run_id) is expected


def test_help_groups_and_anti_slop(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out

    for group_name in ("Run:", "Modes:", "Safety & Limits:", "Browser:", "Diagnostics:", "Replay & Tools:"):
        assert group_name in out

    lower = out.lower()
    for word in BANNED_WORDS:
        assert word not in lower, f"Banned word '{word}' found in --help output"


@pytest.mark.parametrize("bad_id", ["../outside", "..\\outside", "nested/run", "..", "."])
def test_resume_rejects_path_traversal_run_id(
    bad_id: str,
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    code = main(["--resume", bad_id])
    assert code == EXIT_ERROR
    out = capsys.readouterr().out
    assert "Invalid run ID" in out
    assert "Next:" in out


@pytest.mark.parametrize("bad_id", ["../outside", "..\\outside", "nested/run", "..", "."])
def test_replay_rejects_path_traversal_run_id(
    bad_id: str,
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)

    code = main(["--replay", bad_id])
    assert code == EXIT_ERROR
    out = capsys.readouterr().out
    assert "No valid run ID found to replay." in out
    assert "Next:" in out


def test_user_errors_include_next_guidance(capsys: pytest.CaptureFixture[str]) -> None:
    code = main([])
    assert code == EXIT_ERROR
    out = capsys.readouterr().out
    assert "Error: Please provide a project idea" in out
    assert "Next:" in out

    code = main(["--doctor", "--demo"])
    assert code == EXIT_ERROR
    out = capsys.readouterr().out
    assert "--doctor cannot be combined with --demo." in out
    assert "Next:" in out
