"""Tests for R5 click targeting, role/label selectors, focus verification, and fail-closed retries."""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any
from unittest.mock import MagicMock

import pytest

import core.antigravity_driver as ag_mod
from core.antigravity_driver import AntigravityDriver, load_calibration
from core.browser_driver import BrowserDriver, load_selectors


class FailSafeException(Exception):
    """Fake PyAutoGUI FailSafeException for unit tests."""


class FakeElement:
    """Fake Playwright element handle supporting visibility, enabled, click, and fill."""

    def __init__(
        self,
        name: str,
        *,
        visible: bool = True,
        enabled: bool = True,
        appear_after_shot: bool = False,
        page: FakePage | None = None,
    ) -> None:
        self.name = name
        self._visible = visible
        self._enabled = enabled
        self._appear_after_shot = appear_after_shot
        self._page = page
        self.clicks = 0
        self.fills: list[str] = []

    def is_visible(self, timeout: int = 0) -> bool:
        if self._appear_after_shot and self._page is not None:
            return self._page.screenshots > 0 and self._visible
        return self._visible

    def is_enabled(self, timeout: int = 0) -> bool:
        return self._enabled

    def click(self) -> None:
        self.clicks += 1

    def fill(self, text: str) -> None:
        self.fills.append(text)


class FakeLocator:
    """Fake Playwright Locator wrapping 0..N FakeElement instances."""

    def __init__(self, elements: list[FakeElement]) -> None:
        self._elements = elements

    def count(self) -> int:
        return len(self._elements)

    @property
    def first(self) -> FakeElement:
        if not self._elements:
            raise IndexError("No elements matched")
        return self._elements[0]

    def nth(self, idx: int) -> FakeElement:
        return self._elements[idx]


class FakeKeyboard:
    """Fake Playwright keyboard tracking key presses."""

    def __init__(self) -> None:
        self.pressed: list[str] = []

    def press(self, key: str) -> None:
        self.pressed.append(key)


class FakePage:
    """Fake Playwright page with selector registry, screenshot counter, and keyboard."""

    def __init__(self, mapping: dict[str, list[FakeElement]]) -> None:
        self.mapping = mapping
        self.screenshots = 0
        self.keyboard = FakeKeyboard()

    def locator(self, sel: str) -> FakeLocator:
        return FakeLocator(self.mapping.get(sel, []))

    def screenshot(self) -> bytes:
        self.screenshots += 1
        return b"PNG"


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        self.now += sec


# --- Calibration & AntigravityDriver tests -----------------------------------


def test_calibration_has_no_blind_1050_800_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """load_calibration() and config/calibration.json must not carry blind (1050, 800) coordinates."""
    cal_on_disk = load_calibration()
    ag_in = cal_on_disk.get("agent_input", {})
    assert ag_in.get("x") != 1050
    assert ag_in.get("y") != 800
    assert ag_in.get("calibrated") is False

    missing = tmp_path / "missing_cal.json"
    monkeypatch.setattr(ag_mod, "CALIBRATION_PATH", str(missing))
    fallback = load_calibration()
    assert fallback["agent_input"].get("x") is None
    assert fallback["agent_input"].get("y") is None
    assert fallback["agent_input"].get("calibrated") is False


def test_antigravity_never_clicks_1050_800_when_uncalibrated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Even if legacy coordinates exist without calibrated=True, AntigravityDriver never clicks blindly."""
    cal_file = tmp_path / "legacy_cal.json"
    cal_file.write_text(
        json.dumps({"agent_input": {"x": 1050, "y": 800, "hotkey": "ctrl+l"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(ag_mod, "CALIBRATION_PATH", str(cal_file))
    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "mock_ag.exe")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: MagicMock())

    clock = FakeClock()
    desktop = MagicMock()
    desktop.kill = None
    desktop.pyautogui = None
    proj = tmp_path / "wedding-site"
    desktop.focus_window.return_value = "Focused window: wedding-site - Antigravity"

    ag = AntigravityDriver(desktop, sleep=clock.sleep, clock=clock.time)
    ag.open_workspace(str(proj))
    res = ag.submit_prompt("Build index.html")

    assert res == desktop.paste_any.return_value
    desktop.press_keys.assert_called_once_with("ctrl+l")
    desktop.click.assert_not_called()
    desktop.click_physical.assert_not_called()
    desktop.paste_any.assert_called_once_with("Build index.html", press_enter=True)


def test_antigravity_missing_or_wrong_window_retries_once_then_asks_human_never_clicks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Wrong/missing window triggers 1 screenshot retry, calls ask_human, and never clicks or sends keys."""
    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "mock_ag.exe")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: MagicMock())

    clock = FakeClock()
    desktop = MagicMock()
    desktop.kill = None
    desktop.pyautogui = None
    # Simulate focusing wrong windows (other project or File Explorer)
    desktop.focus_window.side_effect = [
        "Focused window: wedding-site - File Explorer",
        "Focused window: wedding-site - File Explorer",
        "Focused window: other-project - Antigravity",
        # Attempt 1 in focus_agent_input
        "Focused window: wedding-site - File Explorer",
        "Focused window: wedding-site - File Explorer",
        "Focused window: other-project - Antigravity",
        # Attempt 2 after fresh screenshot
        "No window containing 'wedding-site'.",
        "No window containing 'wedding-site'.",
        "No window containing 'Antigravity'.",
    ]
    ask_human = MagicMock(return_value="ok")
    audit = MagicMock()

    ag = AntigravityDriver(desktop, ask_human=ask_human, audit=audit, sleep=clock.sleep, clock=clock.time)
    ag.open_workspace(str(tmp_path / "wedding-site"))
    out = ag.submit_prompt("Build app")

    assert "not focused" in out.lower()
    desktop.screenshot_png.assert_called_once()
    ask_human.assert_called_once()
    assert "wedding-site" in ask_human.call_args[0][0]
    desktop.press_keys.assert_not_called()
    desktop.click.assert_not_called()
    desktop.click_physical.assert_not_called()
    desktop.paste_any.assert_not_called()
    audit.log.assert_any_call("antigravity_focus_failed", target="wedding-site")


def test_antigravity_missing_window_raises_when_ask_human_is_none(tmp_path: Any) -> None:
    """When ask_human is None and focus fails after 1 screenshot retry, fail closed by raising."""
    clock = FakeClock()
    desktop = MagicMock()
    desktop.kill = None
    desktop.pyautogui = None
    desktop.focus_window.return_value = "No window containing 'Antigravity'."

    ag = AntigravityDriver(desktop, ask_human=None, sleep=clock.sleep, clock=clock.time)
    with pytest.raises(RuntimeError, match="Cannot focus Antigravity window"):
        ag.submit_prompt("Build app")

    desktop.screenshot_png.assert_called_once()
    assert desktop.focus_window.call_count == 2
    desktop.press_keys.assert_not_called()
    desktop.click.assert_not_called()
    desktop.click_physical.assert_not_called()
    desktop.paste_any.assert_not_called()


def test_antigravity_focus_recovers_on_single_retry_after_screenshot(tmp_path: Any) -> None:
    """If focus succeeds on the single post-screenshot retry, hotkey and paste proceed cleanly."""
    clock = FakeClock()
    desktop = MagicMock()
    desktop.kill = None
    desktop.pyautogui = None
    desktop.focus_window.side_effect = [
        "No window containing 'Antigravity'.",
        "Focused window: Antigravity",
    ]
    ask_human = MagicMock()

    ag = AntigravityDriver(desktop, ask_human=ask_human, sleep=clock.sleep, clock=clock.time)
    ag.calibration = {"agent_input": {"hotkey": "ctrl+l", "calibrated": False}}
    ag.submit_prompt("hello")

    desktop.screenshot_png.assert_called_once()
    assert desktop.focus_window.call_count == 2
    ask_human.assert_not_called()
    desktop.press_keys.assert_called_once_with("ctrl+l")
    desktop.click.assert_not_called()
    desktop.click_physical.assert_not_called()
    desktop.paste_any.assert_called_once_with("hello", press_enter=True)


def test_antigravity_screenshot_failsafe_propagates(tmp_path: Any) -> None:
    """FailSafeException during fresh screenshot retry propagates uncaught."""
    clock = FakeClock()
    desktop = MagicMock()
    desktop.kill = None
    desktop.pyautogui = None
    desktop.focus_window.return_value = "No window containing 'Antigravity'."
    desktop.screenshot_png.side_effect = FailSafeException("Corner slam during screenshot")

    ag = AntigravityDriver(desktop, ask_human=MagicMock(), sleep=clock.sleep, clock=clock.time)
    with pytest.raises(FailSafeException):
        ag.focus_agent_input()


# --- BrowserDriver & selectors.json tests ------------------------------------


def test_selectors_json_prefers_role_and_label_selectors() -> None:
    """selectors.json should lead with ARIA role/label selectors and drop brittle tag/class fallbacks."""
    cfg = load_selectors()
    for app in ("claude", "gemini"):
        prompt_sels = cfg[app]["prompt_box"]
        send_sels = cfg[app]["send_button"]
        assert any("role=" in s or "aria-label" in s for s in prompt_sels[:2])
        assert any("aria-label" in s for s in send_sels[:2])
    assert "rich-textarea p" not in cfg["gemini"]["prompt_box"]
    assert "button.send-button" not in cfg["gemini"]["send_button"]
    assert "mat-select" not in cfg["gemini"]["mode_selector"]


def test_browser_unique_selector_clicks_once() -> None:
    """Unique role/label selector is preferred over ambiguous selector and clicked exactly once."""
    ambig_a = FakeElement("ambig_a", visible=True)
    ambig_b = FakeElement("ambig_b", visible=True)
    unique_box = FakeElement("unique_box", visible=True)
    unique_send = FakeElement("unique_send", visible=True, enabled=True)

    page = FakePage(
        {
            "[role='textbox'][contenteditable='true']": [ambig_a, ambig_b],
            "[role='textbox'][aria-label*='prompt' i]": [unique_box],
            "button[aria-label*='Send' i]": [unique_send],
        }
    )

    clock = FakeClock()
    ask_human = MagicMock()
    driver = BrowserDriver(ask_human=ask_human, sleep=clock.sleep, clock=clock.time)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai",
            "prompt_box": [
                "[role='textbox'][contenteditable='true']",
                "[role='textbox'][aria-label*='prompt' i]",
            ],
            "send_button": ["button[aria-label*='Send' i]"],
            "reply_text": [],
        }
    }
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]

    res = driver.send_prompt("claude", "Write tests")
    assert "submitted to claude" in res
    assert unique_box.clicks == 1
    assert unique_box.fills == ["Write tests"]
    assert ambig_a.clicks == 0
    assert ambig_b.clicks == 0
    assert unique_send.clicks == 1
    assert page.screenshots == 0
    assert page.keyboard.pressed == []
    ask_human.assert_not_called()


def test_browser_missing_target_retries_once_after_screenshot_then_asks_human_never_clicks() -> None:
    """Missing prompt_box captures 1 fresh screenshot, retries once, calls ask_human, and never clicks."""
    decoy_hidden = FakeElement("hidden_box", visible=False)
    send_btn = FakeElement("send_btn", visible=True, enabled=True)
    page = FakePage(
        {
            "[role='textbox'][aria-label*='prompt' i]": [decoy_hidden],
            "button[aria-label*='Send' i]": [send_btn],
        }
    )

    clock = FakeClock()
    ask_human = MagicMock(return_value="checked")
    audit = MagicMock()
    driver = BrowserDriver(ask_human=ask_human, audit=audit, sleep=clock.sleep, clock=clock.time)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai",
            "prompt_box": ["[role='textbox'][aria-label*='prompt' i]"],
            "send_button": ["button[aria-label*='Send' i]"],
            "reply_text": [],
        }
    }
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="Could not locate prompt input"):
        driver.send_prompt("claude", "Hello")

    assert page.screenshots == 1
    ask_human.assert_called_once()
    assert "prompt input" in ask_human.call_args[0][0]
    assert decoy_hidden.clicks == 0
    assert decoy_hidden.fills == []
    assert send_btn.clicks == 0
    assert page.keyboard.pressed == []
    audit.log.assert_any_call("browser_target_missing", app="claude", target="prompt input")


def test_browser_missing_send_button_never_presses_enter_blindly() -> None:
    """If send_button is configured but missing, retry once after screenshot, ask_human, never press Enter."""
    prompt_box = FakeElement("prompt_box", visible=True)
    disabled_send = FakeElement("disabled_send", visible=True, enabled=False)
    page = FakePage(
        {
            "[role='textbox'][aria-label*='prompt' i]": [prompt_box],
            "button[aria-label*='Send' i]": [disabled_send],
        }
    )

    clock = FakeClock()
    ask_human = MagicMock(return_value="ok")
    driver = BrowserDriver(ask_human=ask_human, sleep=clock.sleep, clock=clock.time)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "prompt_box": ["[role='textbox'][aria-label*='prompt' i]"],
            "send_button": ["button[aria-label*='Send' i]"],
            "reply_text": [],
        }
    }
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="Could not locate send button"):
        driver.send_prompt("gemini", "Hello Gemini")

    assert prompt_box.clicks == 1
    assert page.screenshots == 1
    assert disabled_send.clicks == 0
    assert page.keyboard.pressed == []
    ask_human.assert_called_once()


def test_browser_select_mode_missing_target_fails_closed_after_screenshot_retry() -> None:
    """select_mode must not silently claim success when mode_selector is missing."""
    page = FakePage({})
    clock = FakeClock()
    ask_human = MagicMock(return_value="ok")
    driver = BrowserDriver(ask_human=ask_human, sleep=clock.sleep, clock=clock.time)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "mode_selector": ["button[aria-label*='Deep Research' i]"],
            "deep_research_confirm": [],
        }
    }
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="Could not locate mode selector"):
        driver.select_mode("gemini", "Deep Research")

    assert page.screenshots == 1
    ask_human.assert_called_once()


def test_browser_recovers_when_target_appears_after_fresh_screenshot() -> None:
    """Target invisible on first pass that becomes visible after screenshot succeeds on single retry."""
    delayed_btn = FakeElement("delayed_mode_btn", visible=True, enabled=True, appear_after_shot=True)
    page = FakePage({"button[aria-label*='Deep Research' i]": [delayed_btn]})
    delayed_btn._page = page

    clock = FakeClock()
    ask_human = MagicMock()
    driver = BrowserDriver(ask_human=ask_human, sleep=clock.sleep, clock=clock.time)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "mode_selector": ["button[aria-label*='Deep Research' i]"],
            "deep_research_confirm": [],
        }
    }
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]

    res = driver.select_mode("gemini", "Deep Research")
    assert res == "Selected Gemini Deep Research mode."
    assert page.screenshots == 1
    assert delayed_btn.clicks == 1
    ask_human.assert_not_called()


def test_browser_target_lookup_propagates_failsafe_and_honors_kill() -> None:
    """FailSafeException propagates uncaught and kill switch aborts without clicking or ask_human."""
    page_fs = MagicMock()
    page_fs.locator.return_value.count.side_effect = FailSafeException("Corner slam")
    driver_fs = BrowserDriver(ask_human=MagicMock())
    driver_fs.selectors = {"claude": {"url": "https://claude.ai", "prompt_box": ["[role='textbox']"]}}
    driver_fs.navigate_app = MagicMock(return_value=page_fs)  # type: ignore[method-assign]

    with pytest.raises(FailSafeException):
        driver_fs.send_prompt("claude", "hi")

    class KillSet:
        def is_set(self) -> bool:
            return True

    ask_human = MagicMock()
    page_kill = FakePage({})
    driver_kill = BrowserDriver(ask_human=ask_human, kill=KillSet())
    driver_kill.selectors = {"claude": {"url": "https://claude.ai", "prompt_box": ["[role='textbox']"]}}
    driver_kill.navigate_app = MagicMock(return_value=page_kill)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="aborted by kill switch"):
        driver_kill.send_prompt("claude", "hi")
    assert page_kill.screenshots == 0
    ask_human.assert_not_called()
