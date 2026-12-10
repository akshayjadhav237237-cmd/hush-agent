"""Tests for R3 wait loops, kill-switch responsiveness, FailSafe propagation, and bounded clocks."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any
from unittest.mock import MagicMock

import pytest

import core.antigravity_driver as ag_mod
from core.antigravity_driver import AntigravityDriver, run_calibration
from core.browser_driver import BrowserDriver
from core.constants import EXIT_KILL
from core.desktop_tools import MAX_WAIT_SECONDS, DesktopTools
from core.killswitch import interruptible_sleep
from core.limits import wait_for_reset


class FailSafeException(Exception):
    """Fake PyAutoGUI FailSafeException for unit testing."""


class FakeClock:
    """Deterministic fake clock advancing only when fake sleep is invoked."""

    def __init__(self, initial: float = 1000.0) -> None:
        self.now: float = initial
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class FakeKill:
    """Controllable kill switch tracking is_set() check counts."""

    def __init__(self, trigger_after: int | None = None, triggered: bool = False) -> None:
        self._triggered = triggered
        self.trigger_after = trigger_after
        self.checks = 0

    def trigger(self) -> None:
        self._triggered = True

    def is_set(self) -> bool:
        self.checks += 1
        if self.trigger_after is not None and self.checks >= self.trigger_after:
            self._triggered = True
        return self._triggered


def _make_fake_pyautogui(*, corner_after: int | None = None) -> MagicMock:
    pya = MagicMock()
    pya.FAILSAFE = True
    calls = 0

    def _failsafe_check() -> None:
        nonlocal calls
        calls += 1
        if corner_after is not None and calls >= corner_after:
            raise FailSafeException("Corner slam detected at (0, 0)")

    pya.failSafeCheck.side_effect = _failsafe_check
    return pya


# --- Shared helper: interruptible_sleep ---------------------------------------


def test_interruptible_sleep_chunks_and_honors_clock() -> None:
    clock = FakeClock(initial=10.0)
    kill = FakeKill()
    elapsed, aborted = interruptible_sleep(
        3.5,
        kill=kill,
        sleep=clock.sleep,
        clock=clock.time,
        chunk_seconds=0.5,
    )
    assert aborted is False
    assert elapsed == pytest.approx(3.5)
    assert clock.now == pytest.approx(13.5)
    assert all(0 < s <= 1.0 for s in clock.slept)


def test_interruptible_sleep_aborts_on_kill_and_propagates_failsafe() -> None:
    clock = FakeClock()
    kill = FakeKill(trigger_after=3)
    elapsed, aborted = interruptible_sleep(
        10.0,
        kill=kill,
        sleep=clock.sleep,
        clock=clock.time,
        chunk_seconds=0.5,
    )
    assert aborted is True
    assert elapsed < 10.0
    assert len(clock.slept) == 2

    pya = _make_fake_pyautogui(corner_after=2)
    with pytest.raises(FailSafeException):
        interruptible_sleep(
            5.0,
            kill=FakeKill(),
            sleep=FakeClock().sleep,
            clock=FakeClock().time,
            chunk_seconds=0.5,
            pyautogui=pya,
        )


# --- AntigravityDriver wait loops ---------------------------------------------


def test_antigravity_wait_completion_kill_aborts_immediately(tmp_path: Any) -> None:
    clock = FakeClock(initial=0.0)
    kill = FakeKill(trigger_after=3)
    audit = MagicMock()
    ask_human = MagicMock(return_value="y")
    desktop = DesktopTools(pyautogui=_make_fake_pyautogui(), sleep=clock.sleep, kill=kill, clock=clock.time)
    ag = AntigravityDriver(desktop, ask_human=ask_human, audit=audit)

    done = ag.wait_completion(str(tmp_path), stable_seconds=10, timeout_seconds=600)
    assert done is False
    assert clock.now < 5.0
    assert all(s <= 1.0 for s in clock.slept)
    audit.log.assert_any_call("antigravity_wait_aborted_kill", project_dir=str(tmp_path))
    ask_human.assert_not_called()


def test_antigravity_wait_completion_failsafe_propagates_uncaught(tmp_path: Any) -> None:
    clock = FakeClock()
    pya = _make_fake_pyautogui(corner_after=2)
    desktop = DesktopTools(pyautogui=pya, sleep=clock.sleep, kill=FakeKill(), clock=clock.time)
    ag = AntigravityDriver(desktop)

    with pytest.raises(FailSafeException):
        ag.wait_completion(str(tmp_path), stable_seconds=10, timeout_seconds=600)


def test_antigravity_wait_completion_timeout_honors_fake_clock(tmp_path: Any) -> None:
    clock = FakeClock(initial=50.0)
    desktop = DesktopTools(pyautogui=_make_fake_pyautogui(), sleep=clock.sleep, kill=FakeKill(), clock=clock.time)
    ag = AntigravityDriver(desktop)
    # Keep changing mtime on every poll so stability is never reached
    ticks = iter([float(i) for i in range(1, 100)])
    ag._latest_mtime = lambda _folder: next(ticks)  # type: ignore[method-assign]

    done = ag.wait_completion(str(tmp_path), stable_seconds=5, timeout_seconds=12)
    assert done is False
    assert clock.now - 50.0 == pytest.approx(12.0)
    assert all(0 < s <= 1.0 for s in clock.slept)


def test_antigravity_open_workspace_and_focus_input_kill_and_failsafe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    clock = FakeClock(initial=0.0)
    kill = FakeKill()
    audit = MagicMock()
    desktop = MagicMock()
    desktop.pyautogui = _make_fake_pyautogui()

    def sleep_and_trip(sec: float) -> None:
        clock.sleep(sec)
        if len(clock.slept) >= 2:
            kill.trigger()

    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "mock_ag.exe")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: MagicMock())

    ag = AntigravityDriver(desktop, audit=audit, kill=kill, sleep=sleep_and_trip, clock=clock.time)
    res = ag.open_workspace(str(tmp_path))
    assert "Aborted" in res
    assert "kill switch" in res.lower()
    assert clock.now < 3.0
    assert all(s <= 1.0 for s in clock.slept)
    desktop.focus_window.assert_not_called()
    audit.log.assert_any_call("antigravity_open_aborted_kill", folder=str(tmp_path))

    # FailSafeException during focus_agent_input sleep propagates uncaught
    def failsafe_sleep(_sec: float) -> None:
        raise FailSafeException("Corner slam during focus")

    ag_fs = AntigravityDriver(desktop, kill=FakeKill(), sleep=failsafe_sleep, clock=FakeClock().time)
    with pytest.raises(FailSafeException):
        ag_fs.focus_agent_input()


def test_run_calibration_calls_dpi_and_respects_kill_and_failsafe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    dpi_calls: list[str] = []
    monkeypatch.setattr(ag_mod, "make_dpi_aware", lambda: dpi_calls.append("called") or "per-monitor")
    cal_file = tmp_path / "calibration.json"
    monkeypatch.setattr(ag_mod, "CALIBRATION_PATH", str(cal_file))

    clock = FakeClock()
    kill = FakeKill(trigger_after=3)
    pya = _make_fake_pyautogui()

    code = run_calibration(
        kill=kill,
        sleep=clock.sleep,
        clock=clock.time,
        pyautogui_module=pya,
        countdown_seconds=5,
    )
    assert code == EXIT_KILL
    assert dpi_calls == ["called"]
    assert all(s <= 1.0 for s in clock.slept)
    assert not os.path.exists(cal_file)

    # FailSafeException propagates uncaught
    pya_fs = _make_fake_pyautogui(corner_after=2)
    with pytest.raises(FailSafeException):
        run_calibration(
            kill=FakeKill(),
            sleep=FakeClock().sleep,
            clock=FakeClock().time,
            pyautogui_module=pya_fs,
            countdown_seconds=3,
        )


# --- BrowserDriver wait loops -------------------------------------------------


def test_browser_wait_done_kill_aborts_immediately() -> None:
    clock = FakeClock(initial=0.0)
    kill = FakeKill()
    audit = MagicMock()
    ask_human = MagicMock(return_value="y")

    def sleep_and_trip(sec: float) -> None:
        clock.sleep(sec)
        if len(clock.slept) >= 2:
            kill.trigger()

    driver = BrowserDriver(ask_human=ask_human, audit=audit, kill=kill, sleep=sleep_and_trip, clock=clock.time)
    driver.selectors = {"claude": {"stop_control": [], "reply_text": []}}
    driver.navigate_app = MagicMock(return_value=MagicMock())  # type: ignore[method-assign]

    done = driver.wait_done("claude", timeout_seconds=120)
    assert done is False
    assert clock.now < 2.0
    assert all(s <= 1.0 for s in clock.slept)
    audit.log.assert_any_call("browser_wait_aborted_kill", app="claude")
    ask_human.assert_not_called()


def test_browser_wait_done_failsafe_propagates_uncaught() -> None:
    clock = FakeClock()
    driver = BrowserDriver(kill=FakeKill(), sleep=clock.sleep, clock=clock.time)
    driver.selectors = {"claude": {"stop_control": ["STOP"], "reply_text": ["REPLY"]}}

    mock_page = MagicMock()
    mock_loc = MagicMock()
    mock_loc.first.is_visible.side_effect = FailSafeException("Corner slam in browser wait")
    mock_page.locator.return_value = mock_loc
    driver.navigate_app = MagicMock(return_value=mock_page)  # type: ignore[method-assign]

    with pytest.raises(FailSafeException):
        driver.wait_done("claude", timeout_seconds=30)


def test_browser_wait_done_timeout_honors_fake_clock() -> None:
    clock = FakeClock(initial=200.0)
    driver = BrowserDriver(kill=FakeKill(), sleep=clock.sleep, clock=clock.time)
    driver.selectors = {"claude": {"stop_control": ["STOP"], "reply_text": ["REPLY"]}}

    mock_page = MagicMock()
    # Stop button remains visible so it waits until exact timeout
    mock_page.locator.return_value.first.is_visible.return_value = True
    mock_page.locator.return_value.last.is_visible.return_value = False
    driver.navigate_app = MagicMock(return_value=mock_page)  # type: ignore[method-assign]

    done = driver.wait_done("claude", timeout_seconds=5)
    assert done is False
    assert clock.now - 200.0 == pytest.approx(5.0)
    assert all(0 < s <= 1.0 for s in clock.slept)


def test_browser_navigate_app_login_loop_kill_failsafe_and_timeout() -> None:
    clock = FakeClock(initial=0.0)
    kill = FakeKill()
    audit = MagicMock()

    def sleep_and_trip(sec: float) -> None:
        clock.sleep(sec)
        if len(clock.slept) >= 2:
            kill.trigger()

    driver = BrowserDriver(audit=audit, kill=kill, sleep=sleep_and_trip, clock=clock.time)
    driver.selectors = {"claude": {"url": "https://claude.ai", "login_indicators": ["LOGIN"]}}
    mock_page = MagicMock()
    mock_page.locator.return_value.first.is_visible.return_value = True
    driver.get_or_create_page = MagicMock(return_value=mock_page)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="aborted by kill switch"):
        driver.navigate_app("claude", login_timeout_seconds=30)
    assert clock.now < 5.0
    assert all(s <= 1.0 for s in clock.slept)
    audit.log.assert_any_call("browser_login_aborted_kill", app="claude")

    # Timeout case honors fake clock and emits clear timeout message
    clock_to = FakeClock(initial=10.0)
    driver_to = BrowserDriver(kill=FakeKill(), sleep=clock_to.sleep, clock=clock_to.time)
    driver_to.selectors = {"claude": {"url": "https://claude.ai", "login_indicators": ["LOGIN"]}}
    driver_to.get_or_create_page = MagicMock(return_value=mock_page)  # type: ignore[method-assign]

    with pytest.raises(TimeoutError, match="Timed out waiting for claude login"):
        driver_to.navigate_app("claude", login_timeout_seconds=4.0)
    assert clock_to.now - 10.0 == pytest.approx(4.0)
    assert all(0 < s <= 1.0 for s in clock_to.slept)

    # FailSafeException inside login_indicators propagates uncaught
    mock_page_fs = MagicMock()
    mock_page_fs.locator.return_value.first.is_visible.side_effect = FailSafeException("Corner slam in login")
    driver_fs = BrowserDriver(kill=FakeKill(), sleep=FakeClock().sleep, clock=FakeClock().time)
    driver_fs.selectors = {"claude": {"url": "https://claude.ai", "login_indicators": ["LOGIN"]}}
    driver_fs.get_or_create_page = MagicMock(return_value=mock_page_fs)  # type: ignore[method-assign]

    with pytest.raises(FailSafeException):
        driver_fs.navigate_app("claude", login_timeout_seconds=10.0)


# --- DesktopTools wait loops --------------------------------------------------


def test_desktop_tools_wait_kill_failsafe_and_max_cap() -> None:
    # 1. Kill aborts early
    clock = FakeClock()
    kill = FakeKill(trigger_after=3)
    dt = DesktopTools(pyautogui=_make_fake_pyautogui(), sleep=clock.sleep, kill=kill, clock=clock.time)
    res = dt.wait(30)
    assert res == "Waited 1s"
    assert len(clock.slept) == 2
    assert all(s <= 1.0 for s in clock.slept)

    # 2. FailSafe propagates uncaught
    dt_fs = DesktopTools(
        pyautogui=_make_fake_pyautogui(corner_after=2),
        sleep=FakeClock().sleep,
        kill=FakeKill(),
        clock=FakeClock().time,
    )
    with pytest.raises(FailSafeException):
        dt_fs.wait(10)

    # 3. Max wait capped via fake clock
    clock_cap = FakeClock(initial=0.0)
    dt_cap = DesktopTools(
        pyautogui=_make_fake_pyautogui(), sleep=clock_cap.sleep, kill=FakeKill(), clock=clock_cap.time
    )
    res_cap = dt_cap.wait(MAX_WAIT_SECONDS + 500)
    assert res_cap == f"Waited {MAX_WAIT_SECONDS}s"
    assert clock_cap.now == pytest.approx(float(MAX_WAIT_SECONDS))
    assert all(0 < s <= 1.0 for s in clock_cap.slept)


def test_desktop_tools_open_app_and_open_url_chunked_kill_and_failsafe() -> None:
    clock = FakeClock(initial=0.0)
    kill = FakeKill()

    def sleep_and_trip(sec: float) -> None:
        clock.sleep(sec)
        if len(clock.slept) >= 3:
            kill.trigger()

    dt = DesktopTools(
        pyautogui=_make_fake_pyautogui(),
        webbrowser=MagicMock(),
        sleep=sleep_and_trip,
        kill=kill,
        clock=clock.time,
    )
    res_app = dt.open_app("notepad")
    assert "Aborted" in res_app
    assert "kill switch" in res_app.lower()
    assert clock.now < 7.0
    assert all(s <= 1.0 for s in clock.slept)

    clock_url = FakeClock(initial=0.0)
    kill_url = FakeKill(trigger_after=2)
    dt_url = DesktopTools(
        pyautogui=_make_fake_pyautogui(),
        webbrowser=MagicMock(),
        sleep=clock_url.sleep,
        kill=kill_url,
        clock=clock_url.time,
    )
    res_url = dt_url.open_url("https://example.com")
    assert "Aborted" in res_url
    assert "kill switch" in res_url.lower()
    assert clock_url.now < 4.0

    dt_fs = DesktopTools(
        pyautogui=_make_fake_pyautogui(corner_after=2),
        webbrowser=MagicMock(),
        sleep=FakeClock().sleep,
        kill=FakeKill(),
        clock=FakeClock().time,
    )
    with pytest.raises(FailSafeException):
        dt_fs.open_url("https://example.com")


# --- Live-mode corner-slam FailSafe checks (outside PYTEST_CURRENT_TEST) -----


def test_live_mode_desktop_tools_wait_and_paste_any_trigger_failsafe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In live mode (PYTEST_CURRENT_TEST unset), DesktopTools(kill=...) resolves sys.modules['pyautogui']."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    fake_pya = _make_fake_pyautogui(corner_after=2)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya)

    clock = FakeClock()
    dt = DesktopTools(
        pyperclip=MagicMock(),
        gw=MagicMock(),
        webbrowser=MagicMock(),
        sleep=clock.sleep,
        kill=FakeKill(),
        clock=clock.time,
    )
    with pytest.raises(FailSafeException):
        dt.wait(10)

    fake_pya_paste = _make_fake_pyautogui(corner_after=1)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya_paste)
    dt_paste = DesktopTools(
        pyperclip=MagicMock(),
        gw=MagicMock(),
        webbrowser=MagicMock(),
        sleep=FakeClock().sleep,
        kill=FakeKill(),
        clock=FakeClock().time,
    )
    with pytest.raises(FailSafeException):
        dt_paste.paste_any("hello", press_enter=True)


def test_live_mode_antigravity_wait_completion_triggers_failsafe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """In live mode, AntigravityDriver(DesktopTools(kill=...)) checks pyautogui corner failsafe."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    fake_pya = _make_fake_pyautogui(corner_after=2)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya)

    clock = FakeClock()
    desktop = DesktopTools(
        pyperclip=MagicMock(),
        gw=MagicMock(),
        webbrowser=MagicMock(),
        sleep=clock.sleep,
        kill=FakeKill(),
        clock=clock.time,
    )
    ag = AntigravityDriver(desktop)
    with pytest.raises(FailSafeException):
        ag.wait_completion(str(tmp_path), stable_seconds=10, timeout_seconds=60)


def test_live_mode_browser_wait_done_and_get_reply_trigger_failsafe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """In live mode, BrowserDriver.wait_done() and get_reply() propagate FailSafeException."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    fake_pya = _make_fake_pyautogui(corner_after=2)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya)

    clock = FakeClock()
    driver = BrowserDriver(kill=FakeKill(), sleep=clock.sleep, clock=clock.time)
    driver.selectors = {"claude": {"stop_control": [], "reply_text": ["REPLY"]}}
    mock_page = MagicMock()
    mock_page.locator.return_value.last.is_visible.return_value = False
    driver.navigate_app = MagicMock(return_value=mock_page)  # type: ignore[method-assign]

    with pytest.raises(FailSafeException):
        driver.wait_done("claude", timeout_seconds=30)

    # get_reply() triggers live check_failsafe too
    fake_pya_reply = _make_fake_pyautogui(corner_after=1)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya_reply)
    driver_reply = BrowserDriver(kill=FakeKill(), sleep=clock.sleep, clock=clock.time)
    driver_reply.selectors = {"claude": {"reply_text": ["REPLY"]}}
    driver_reply.navigate_app = MagicMock(return_value=mock_page)  # type: ignore[method-assign]
    with pytest.raises(FailSafeException):
        driver_reply.get_reply("claude", str(tmp_path), "build_prompt_1")

    # get_reply() never swallows FailSafeException raised inside locator lookup
    driver_loc_fs = BrowserDriver(kill=FakeKill(), sleep=clock.sleep, clock=clock.time, pyautogui=False)
    driver_loc_fs.selectors = {"claude": {"reply_text": ["REPLY"]}}
    mock_page_fs = MagicMock()
    mock_page_fs.locator.return_value.last.is_visible.side_effect = FailSafeException("Corner slam in get_reply")
    driver_loc_fs.navigate_app = MagicMock(return_value=mock_page_fs)  # type: ignore[method-assign]
    with pytest.raises(FailSafeException):
        driver_loc_fs.get_reply("claude", str(tmp_path), "build_prompt_1")


def test_live_mode_limits_wait_for_reset_triggers_failsafe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In live mode, limits.wait_for_reset() resolves live pyautogui and propagates FailSafeException."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    fake_pya = _make_fake_pyautogui(corner_after=2)
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya)

    clock = FakeClock()
    with pytest.raises(FailSafeException):
        wait_for_reset(
            1,
            notify=lambda _msg: None,
            kill=FakeKill(),
            sleep=clock.sleep,
            clock=clock.time,
            chunk_seconds=1,
        )
