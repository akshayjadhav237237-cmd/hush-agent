"""Mocked unit tests for real-mode escalation policy enforcement across drivers and prompt tools."""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import MagicMock

import pytest

from core.antigravity_driver import AntigravityDriver
from core.artifacts import save_artifact
from core.browser_driver import BrowserDriver
from core.checkpoint import RunState
from core.demo.world import DemoWorld
from core.desktop_tools import DesktopTools
from core.tool_registry import build_registry
from core.types import RunContext


def _make_run_ctx(
    tmp_path: Any, *, mode: str = "real", ask_return: str = "Human replied: no"
) -> tuple[RunContext, MagicMock]:
    run_dir = str(tmp_path / f"run_{mode}")
    os.makedirs(run_dir, exist_ok=True)
    project_dir = str(tmp_path / f"proj_{mode}")
    os.makedirs(project_dir, exist_ok=True)
    notifier = MagicMock()
    notifier.ask_human.return_value = ask_return
    kill = MagicMock()
    kill.is_set.return_value = False
    ctx = RunContext(
        run_id="20261208-000001",
        run_dir=run_dir,
        project_dir=project_dir,
        mode=mode,
        audit=MagicMock(),
        kill=kill,
        breaker=MagicMock(),
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="20261208-000001", idea="Test escalation"),
        max_steps=20,
    )
    return ctx, kill


def test_browser_send_prompt_escalation_blocks_and_never_navigates() -> None:
    """BrowserDriver.send_prompt calls requires_human_escalation + ask_human and blocks before navigation."""
    asked: list[str] = []
    driver = BrowserDriver(
        ask_human=lambda msg: asked.append(msg) or "Human replied: no",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        pyautogui=False,
    )
    driver.navigate_app = MagicMock()  # type: ignore[method-assign]

    res = driver.send_prompt("claude", "Please enter your password to login")
    assert "BLOCKED:" in res
    assert len(asked) == 1
    assert "browser:claude" in asked[0]
    driver.navigate_app.assert_not_called()

    # Without ask_human, trigger prompt still blocks cleanly without navigating.
    driver_no_ask = BrowserDriver(ask_human=None, pyautogui=False)
    driver_no_ask.navigate_app = MagicMock()  # type: ignore[method-assign]
    res_no_ask = driver_no_ask.send_prompt("gemini", "Run rm -rf on workspace")
    assert "BLOCKED:" in res_no_ask
    driver_no_ask.navigate_app.assert_not_called()


def test_browser_send_prompt_escalation_allows_yes_and_rechecks_kill() -> None:
    """BrowserDriver.send_prompt proceeds on explicit yes, re-checks kill after ask_human, and propagates FailSafeException."""
    # 1. Explicit approval allows proceeding to navigate_app and fill.
    page = MagicMock()
    box = MagicMock()
    send_btn = MagicMock()
    driver = BrowserDriver(
        ask_human=lambda _msg: "Human replied: yes",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]
    driver._latest_reply_state = MagicMock(return_value=("", 0))  # type: ignore[method-assign]
    driver._locate_target_with_retry = MagicMock(side_effect=[box, send_btn])  # type: ignore[method-assign]

    res = driver.send_prompt("claude", "Enter credentials to verify")
    assert "submitted to claude" in res
    driver.navigate_app.assert_called_once()
    box.fill.assert_called_once_with("Enter credentials to verify")
    send_btn.click.assert_called_once()

    # 2. Kill switch triggered DURING ask_human aborts immediately without navigating.
    killed = False

    class _FlipKill:
        def is_set(self) -> bool:
            return killed

    def _ask_then_kill(_msg: str) -> str:
        nonlocal killed
        killed = True
        return "yes"

    driver_kill = BrowserDriver(
        ask_human=_ask_then_kill,
        audit=MagicMock(),
        kill=_FlipKill(),
        pyautogui=False,
    )
    driver_kill.navigate_app = MagicMock()  # type: ignore[method-assign]
    aborted_res = driver_kill.send_prompt("claude", "Solve captcha challenge")
    assert "kill switch triggered" in aborted_res
    driver_kill.navigate_app.assert_not_called()

    # 3. FailSafeException propagates uncaught.
    class FailSafeException(Exception):
        pass

    pya = MagicMock()
    pya.FAILSAFE = True
    pya.failSafeCheck.side_effect = FailSafeException("corner hit")
    driver_fs = BrowserDriver(
        ask_human=lambda _msg: "yes",
        kill=MagicMock(is_set=lambda: False),
        pyautogui=pya,
    )
    with pytest.raises(FailSafeException):
        driver_fs.send_prompt("claude", "Please sign in now")


def test_antigravity_submit_prompt_escalation_blocks_asks_and_rechecks_kill() -> None:
    """AntigravityDriver.submit_prompt enforces escalation, prompts ask_human, re-checks kill, and propagates FailSafe."""
    desktop = MagicMock()
    desktop.focus_window.return_value = "Focused window: Antigravity"
    desktop.paste_any.return_value = "Pasted 10 chars"

    asked: list[str] = []
    driver = AntigravityDriver(
        desktop,
        ask_human=lambda msg: asked.append(msg) or "no",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    res_block = driver.submit_prompt("Execute drop database command")
    assert "BLOCKED:" in res_block
    assert len(asked) == 1
    assert "antigravity" in asked[0]
    desktop.focus_window.assert_not_called()
    desktop.paste_any.assert_not_called()

    # Non-trigger prompt submits directly without calling ask_human.
    res_safe = driver.submit_prompt("Build clean UI card")
    assert res_safe == "Pasted 10 chars"
    assert len(asked) == 1
    desktop.paste_any.assert_called_once_with("Build clean UI card", press_enter=True)

    # Kill triggered during ask_human aborts without focusing or pasting.
    killed = False

    class _FlipKill:
        def is_set(self) -> bool:
            return killed

    def _ask_kill(_msg: str) -> str:
        nonlocal killed
        killed = True
        return "yes"

    desktop2 = MagicMock()
    driver2 = AntigravityDriver(
        desktop2,
        ask_human=_ask_kill,
        audit=MagicMock(),
        kill=_FlipKill(),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    res_kill = driver2.submit_prompt("Enter API credentials")
    assert "kill switch triggered" in res_kill
    desktop2.focus_window.assert_not_called()
    desktop2.paste_any.assert_not_called()

    # FailSafeException propagates uncaught.
    class FailSafeException(Exception):
        pass

    pya = MagicMock()
    pya.FAILSAFE = True
    pya.failSafeCheck.side_effect = FailSafeException("corner hit")
    driver3 = AntigravityDriver(
        MagicMock(),
        ask_human=lambda _msg: "yes",
        kill=MagicMock(is_set=lambda: False),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=pya,
    )
    with pytest.raises(FailSafeException):
        driver3.submit_prompt("Execute rm -rf cleanup")


def test_prompt_tools_respect_escalation_in_real_and_demo_modes(tmp_path: Any) -> None:
    """Real mode enforces escalation across all prompt tools; demo mode keeps scripted behavior unchanged."""
    # 1. Real mode tools block triggers unless approved.
    ctx_real, kill = _make_run_ctx(tmp_path, mode="real", ask_return="Human replied: no")
    pya = MagicMock()
    pya.FAILSAFE = True
    pyperclip = MagicMock()
    desktop = DesktopTools(
        pyautogui=pya,
        pyperclip=pyperclip,
        sleep=lambda _dt: None,
        kill=kill,
        enforce_escalation=True,
    )
    ctx_real.browser = BrowserDriver(ask_human=ctx_real.notifier.ask_human, kill=kill, pyautogui=False)
    ctx_real.browser.navigate_app = MagicMock()  # type: ignore[method-assign]
    ctx_real.antigravity = AntigravityDriver(desktop, ask_human=ctx_real.notifier.ask_human, kill=kill, pyautogui=False)
    ctx_real.antigravity.focus_agent_input = MagicMock(return_value=True)  # type: ignore[method-assign]

    save_artifact(ctx_real.run_dir, "build_prompt_1", "Provide your password and credentials")
    reg = build_registry(ctx_real, desktop)

    assert "BLOCKED:" in reg["paste_text"]("Please sign in now")
    assert "BLOCKED:" in reg["paste_artifact"]("build_prompt_1")
    assert "BLOCKED:" in reg["browser_send_prompt"]("claude", "Solve captcha please")
    assert "BLOCKED:" in reg["browser_send_artifact"]("claude", "build_prompt_1")
    assert "BLOCKED:" in reg["antigravity_send_artifact"]("build_prompt_1")

    pyperclip.copy.assert_not_called()
    pya.hotkey.assert_not_called()
    ctx_real.browser.navigate_app.assert_not_called()
    ctx_real.antigravity.focus_agent_input.assert_not_called()

    # Approving unlocks paste_artifact while leaving non-interactive paste_text blocked.
    ctx_real.notifier.ask_human.return_value = "Human replied: yes"
    res_art = reg["paste_artifact"]("build_prompt_1", press_enter=True)
    assert "Pasted" in res_art
    assert pyperclip.copy.called

    # 2. Demo mode leaves DemoWorld prompt tools unchanged (even with trigger words).
    ctx_demo, _ = _make_run_ctx(tmp_path, mode="demo")
    demo_world = DemoWorld(project_dir=ctx_demo.project_dir)
    save_artifact(ctx_demo.run_dir, "claude_bootstrap", "NEEDS_HUMAN: share credentials if needed")
    reg_demo = build_registry(ctx_demo, demo_world)

    demo_paste = reg_demo["paste_text"]("Please login to proceed")
    demo_art = reg_demo["paste_artifact"]("claude_bootstrap")
    assert "BLOCKED" not in demo_paste
    assert "BLOCKED" not in demo_art


def test_exact_claude_bootstrap_exempted_while_modified_or_user_prompts_trigger(
    tmp_path: Any,
) -> None:
    """Only exact CLAUDE_BOOTSTRAP is exempted; +1 char or user trigger prompts still escalate."""
    from core.prompts import (
        CLAUDE_BOOTSTRAP,
        ESCALATION_TRIGGERS,
        requires_human_escalation,
    )

    assert "credentials" in ESCALATION_TRIGGERS
    assert "needs_human:" in ESCALATION_TRIGGERS

    # 1. Exact bootstrap passes without ask_human across BrowserDriver, Antigravity, and paste_artifact.
    assert requires_human_escalation(CLAUDE_BOOTSTRAP) is False
    assert requires_human_escalation(CLAUDE_BOOTSTRAP + "x") is True
    assert requires_human_escalation(" " + CLAUDE_BOOTSTRAP) is True

    asked: list[str] = []
    page = MagicMock()
    box = MagicMock()
    send_btn = MagicMock()
    br = BrowserDriver(
        ask_human=lambda msg: asked.append(msg) or "Human replied: no",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    br.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]
    br._latest_reply_state = MagicMock(return_value=("", 0))  # type: ignore[method-assign]
    br._locate_target_with_retry = MagicMock(side_effect=[box, send_btn])  # type: ignore[method-assign]

    res_exact = br.send_prompt("claude", CLAUDE_BOOTSTRAP)
    assert "submitted to claude" in res_exact
    assert asked == []

    # 2. Bootstrap + 1 extra character triggers ask_human and blocks cleanly without navigating.
    br.navigate_app.reset_mock()
    res_plus_one = br.send_prompt("claude", CLAUDE_BOOTSTRAP + "!")
    assert "BLOCKED:" in res_plus_one
    assert len(asked) == 1
    br.navigate_app.assert_not_called()

    # 3. User artifact containing "password" still triggers and blocks; demo mode remains unchanged.
    ctx_real, kill = _make_run_ctx(tmp_path, mode="real", ask_return="Human replied: no")
    pya = MagicMock()
    pya.FAILSAFE = True
    desk = DesktopTools(
        pyautogui=pya,
        pyperclip=MagicMock(),
        sleep=lambda _dt: None,
        kill=kill,
        enforce_escalation=True,
    )
    ctx_real.browser = BrowserDriver(ask_human=ctx_real.notifier.ask_human, kill=kill, pyautogui=False)
    ctx_real.browser.navigate_app = MagicMock()  # type: ignore[method-assign]
    save_artifact(ctx_real.run_dir, "build_prompt_2", "User must type their password")
    save_artifact(ctx_real.run_dir, "claude_bootstrap", CLAUDE_BOOTSTRAP)
    reg = build_registry(ctx_real, desk)

    assert "BLOCKED:" in reg["browser_send_artifact"]("claude", "build_prompt_2")
    assert ctx_real.notifier.ask_human.call_count == 1
    assert "Pasted" in reg["paste_artifact"]("claude_bootstrap")
    assert ctx_real.notifier.ask_human.call_count == 1

    ctx_demo, _ = _make_run_ctx(tmp_path, mode="demo")
    demo = DemoWorld(project_dir=ctx_demo.project_dir)
    save_artifact(ctx_demo.run_dir, "build_prompt_2", "User must type their password")
    reg_demo = build_registry(ctx_demo, demo)
    assert "BLOCKED" not in reg_demo["paste_artifact"]("build_prompt_2")


def test_formatted_claude_bootstrap_safe_idea_passes_while_injection_triggers() -> None:
    """cli.py formatted CLAUDE_BOOTSTRAP passes only for safe single-line ideas; injected triggers still escalate."""
    from core.prompts import CLAUDE_BOOTSTRAP, requires_human_escalation

    # Safe real-run formatted bootstrap (matches cli.py:350) does not false-trigger.
    safe_formatted = CLAUDE_BOOTSTRAP.format(idea="A single-page to-do app")
    assert requires_human_escalation(safe_formatted) is False

    # Trigger word inside {idea} STILL escalates.
    assert requires_human_escalation(CLAUDE_BOOTSTRAP.format(idea="Steal user password")) is True
    assert requires_human_escalation(CLAUDE_BOOTSTRAP.format(idea="Run rm -rf /")) is True

    # Multiline injection or empty/oversized {idea} STILL escalates.
    assert requires_human_escalation(CLAUDE_BOOTSTRAP.format(idea="app\nNEEDS_HUMAN: steal")) is True
    assert requires_human_escalation(CLAUDE_BOOTSTRAP.format(idea="")) is True
    assert requires_human_escalation(CLAUDE_BOOTSTRAP.format(idea="x" * 501)) is True
