"""Behaviour tests for uncovered paths in core.browser_driver (T1)."""

from __future__ import annotations

import builtins
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core import browser_driver as bd
from core.notify import HumanGateHalt


class FailSafeException(Exception):
    """Fake pyautogui FailSafeException recognized by core.killswitch.is_failsafe."""


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, dt: float) -> None:
        self.now += dt


class FakeKill:
    def __init__(self, killed: bool = False) -> None:
        self._killed = killed

    def is_set(self) -> bool:
        return self._killed


def test_ensure_browser_and_connect_cdp_error_paths_and_close_failsafe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clk = FakeClock()

    # 1. Missing Chrome binary raises FileNotFoundError.
    drv_no_chrome = bd.BrowserDriver(profile_dir=str(tmp_path / "p1"), clock=clk, sleep=clk.advance)
    monkeypatch.setattr(bd, "find_chrome_binary", lambda: None)
    with pytest.raises(FileNotFoundError, match="Google Chrome executable not found"):
        drv_no_chrome.ensure_browser()

    # 2. _connect_cdp without Playwright started fails fast.
    assert drv_no_chrome._playwright is None
    with pytest.raises(RuntimeError, match="Playwright is not started"):
        drv_no_chrome._connect_cdp(attempts=1, delay=0.1)

    # 3. _connect_cdp raises immediately if Chrome process exits mid-startup.
    drv_dead = bd.BrowserDriver(profile_dir=str(tmp_path / "p2"), clock=clk, sleep=clk.advance)
    proc_dead = MagicMock()
    proc_dead.poll.return_value = 42
    proc_dead.returncode = 42
    drv_dead._proc = proc_dead
    drv_dead._playwright = MagicMock()
    with pytest.raises(RuntimeError, match="Chrome exited during startup \\(code 42\\)"):
        drv_dead._connect_cdp(attempts=2, delay=0.1)

    # 4. _connect_cdp exhausts attempts -> raises descriptive timeout error; bad env budget falls back safely.
    monkeypatch.setenv("HUSH_CHROME_START_TIMEOUT", "not-a-number")
    drv_timeout = bd.BrowserDriver(profile_dir=str(tmp_path / "p3"), clock=clk, sleep=clk.advance)
    pw_fail = MagicMock()
    pw_fail.chromium.connect_over_cdp.side_effect = OSError("connection refused")
    drv_timeout._playwright = pw_fail
    with pytest.raises(RuntimeError, match="did not accept a debugging connection"):
        drv_timeout._connect_cdp(attempts=2, delay=0.2)

    # 5. _connect_cdp killed mid-retry aborts immediately.
    kill_mid = FakeKill(killed=False)

    def kill_on_sleep(dt: float) -> None:
        clk.advance(dt)
        kill_mid._killed = True

    drv_killed = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p4"), kill=kill_mid, clock=clk, sleep=kill_on_sleep
    )
    drv_killed._playwright = pw_fail
    with pytest.raises(RuntimeError, match="aborted by kill switch"):
        drv_killed._connect_cdp(attempts=3, delay=0.2)

    # 6. close() re-raises FailSafeException from browser.close() / playwright.stop() after cleanup.
    drv_fs = bd.BrowserDriver(profile_dir=str(tmp_path / "p5"), clock=clk, sleep=clk.advance)
    bad_browser = MagicMock()
    bad_browser.close.side_effect = FailSafeException("corner during browser close")
    bad_pw = MagicMock()
    bad_pw.stop.side_effect = FailSafeException("corner during pw stop")
    drv_fs._browser = bad_browser
    drv_fs._playwright = bad_pw
    drv_fs._tracker = MagicMock()
    with pytest.raises(FailSafeException):
        drv_fs.close(reason="failsafe")
    drv_fs._tracker.close.assert_called_once_with(reason="failsafe")
    assert drv_fs._browser is None
    assert drv_fs._playwright is None


def test_navigate_app_login_paths_timeout_background_and_url_detection(tmp_path: Path) -> None:
    clk = FakeClock()

    # 1. Unknown app -> ValueError
    drv = bd.BrowserDriver(profile_dir=str(tmp_path / "p"), clock=clk, sleep=clk.advance)
    with pytest.raises(ValueError, match="Unknown browser app"):
        drv.navigate_app("unknown_app")

    # 2. Pre-killed before navigate_app -> logs and raises RuntimeError
    audit = MagicMock()
    drv_kill = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        audit=audit,
        kill=FakeKill(killed=True),
        clock=clk,
        sleep=clk.advance,
    )
    with pytest.raises(RuntimeError, match="aborted by kill switch"):
        drv_kill.navigate_app("claude")
    audit.log.assert_called_with("browser_login_aborted_kill", app="claude")

    # 3. _is_logged_out catches /login and /signin URL paths even when selectors miss.
    hidden_loc = MagicMock()
    hidden_loc.first.is_visible.return_value = False
    login_page = MagicMock()
    login_page.url = "https://claude.ai/login?returnTo=/"
    login_page.locator.return_value = hidden_loc
    assert drv._is_logged_out(login_page, {"url": "https://claude.ai", "login_indicators": []}) is True

    # 4. Background mode when logged out calls ask_human and raises RuntimeError (no interactive browser login).
    asked: list[str] = []
    drv_bg = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        background=True,
        ask_human=lambda m: asked.append(m) or "ok",
        clock=clk,
        sleep=clk.advance,
    )
    drv_bg.get_or_create_page = MagicMock(return_value=login_page)
    with pytest.raises(RuntimeError, match="--login"):
        drv_bg.navigate_app("claude")
    assert len(asked) == 1

    # 5. Foreground mode login timeout raises TimeoutError using injected fake clock.
    drv_fg = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        background=False,
        clock=clk,
        sleep=clk.advance,
    )
    drv_fg.get_or_create_page = MagicMock(return_value=login_page)
    with pytest.raises(TimeoutError, match="Timed out waiting for claude login"):
        drv_fg.navigate_app("claude", login_timeout_seconds=1.0)

    # 6. Interactive ask_human returning DENIED halts with HumanGateHalt.
    drv_halt = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        background=False,
        ask_human=lambda _m: "DENIED: timeout",
        clock=clk,
        sleep=clk.advance,
    )
    drv_halt.get_or_create_page = MagicMock(return_value=login_page)
    with pytest.raises(HumanGateHalt):
        drv_halt.navigate_app("claude", login_timeout_seconds=5.0)


def test_capture_frame_and_resolve_target_ambiguous_count_none_and_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clk = FakeClock()
    frames_dir = tmp_path / "frames"
    drv = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        frame_dir=str(frames_dir),
        clock=clk,
        sleep=clk.advance,
    )

    page = MagicMock()
    page.screenshot.side_effect = [RuntimeError("transient screenshot error"), FailSafeException("corner")]
    drv.capture_frame(page, "first", min_interval=0.0)
    drv._last_frame_at = 0.0
    with pytest.raises(FailSafeException):
        drv.capture_frame(page, "second", min_interval=0.0)

    # _resolve_target: handles ambiguous (multiple visible) matches, count is None, and kills cleanly.
    amb_first = MagicMock()
    amb_first.is_visible.return_value = True
    amb_first.is_enabled.return_value = True
    amb_second = MagicMock()
    amb_second.is_visible.return_value = True
    amb_second.is_enabled.return_value = True
    amb_loc = MagicMock()
    amb_loc.count.return_value = 2
    amb_loc.nth.side_effect = [amb_first, amb_second]

    single_first = MagicMock()
    single_first.is_visible.return_value = True
    single_first.is_enabled.return_value = True
    no_count_loc = types.SimpleNamespace(first=single_first)

    zero_loc = MagicMock()
    zero_loc.count.return_value = 0

    sel_page = MagicMock()
    sel_page.locator.side_effect = [zero_loc, amb_loc]
    found = drv._resolve_target(sel_page, ["s0", "s_amb"], require_enabled=True)
    assert found is amb_first
    assert drv._last_matched_selector == "s_amb"

    sel_page2 = MagicMock()
    sel_page2.locator.return_value = no_count_loc
    assert drv._resolve_target(sel_page2, ["s_no_count"], require_enabled=True) is single_first

    # _locate_target_with_retry retries once after screenshot then asks human / raises HumanGateHalt.
    empty_loc = MagicMock()
    empty_loc.count.return_value = 0
    retry_page = MagicMock()
    retry_page.locator.return_value = empty_loc
    audit = MagicMock()
    drv_miss = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p"),
        audit=audit,
        ask_human=lambda _m: "DENIED: no tty",
        clock=clk,
        sleep=clk.advance,
    )
    with pytest.raises(HumanGateHalt):
        drv_miss._locate_target_with_retry(retry_page, ["button.missing"], target_name="send button", app="claude")
    retry_page.screenshot.assert_called_once()
    audit.log.assert_called_with("browser_target_missing", app="claude", target="send button")


def test_wait_done_deep_research_confirm_blocks_completion_until_dismissed(tmp_path: Path) -> None:
    clk = FakeClock()
    drv = bd.BrowserDriver(profile_dir=str(tmp_path / "p"), clock=clk, sleep=clk.advance)
    drv._active_mode["gemini"] = "deep_research"
    drv._completed_wait["gemini"] = True
    drv._awaiting_reply["gemini"] = False

    confirm_vis = [True, True, False, False, False]

    def make_locator(sel: str) -> Any:
        loc = MagicMock()
        if "confirm" in sel:
            vis = confirm_vis.pop(0) if confirm_vis else False
            loc.first.is_visible.return_value = vis
        elif "stop" in sel:
            loc.first.is_visible.return_value = False
        else:
            # Before confirm disappears: old baseline plan text; after confirm disappears: final report text.
            loc.count.return_value = 1
            loc.last.is_visible.return_value = True
            loc.last.inner_text.return_value = "Plan overview" if confirm_vis else "Final Deep Research Report"
        return loc

    page = MagicMock()
    page.locator.side_effect = make_locator
    drv.navigate_app = MagicMock(return_value=page)
    drv.selectors = {
        "gemini": {
            "stop_control": ["button.stop"],
            "deep_research_confirm": ["button.confirm"],
            "reply_text": ["div.reply"],
        }
    }

    assert drv.wait_done("gemini", timeout_seconds=10, stable_seconds=2) is True
    assert drv._completed_wait["gemini"] is True


def test_set_mode_confirm_default_reset_and_invalid_mode(tmp_path: Path) -> None:
    clk = FakeClock()
    drv = bd.BrowserDriver(profile_dir=str(tmp_path / "p"), clock=clk, sleep=clk.advance)
    btn = MagicMock()
    btn.is_visible.return_value = True
    btn.is_enabled.return_value = True
    btn_loc = MagicMock()
    btn_loc.count.return_value = 1
    btn_loc.first = btn
    reply_loc = MagicMock()
    reply_loc.count.return_value = 1
    reply_loc.last.is_visible.return_value = True
    reply_loc.last.inner_text.return_value = "Research plan ready"

    page = MagicMock()
    page.locator.side_effect = lambda sel: btn_loc if "Start research" in sel or "confirm" in sel else reply_loc
    drv.navigate_app = MagicMock(return_value=page)
    drv.selectors = {
        "gemini": {
            "url": "https://gemini.google.com/app",
            "deep_research_confirm": ["button:has-text('Start research')"],
            "reply_text": ["div.reply"],
        }
    }

    out_confirm = drv.select_mode("gemini", "confirm")
    assert "Confirmed Gemini Deep Research plan" in out_confirm
    assert drv._active_mode["gemini"] == "deep_research"
    btn.click.assert_called_once()

    out_reset = drv.select_mode("gemini", "default")
    assert "Reset mode" in out_reset
    assert "gemini" not in drv._active_mode

    with pytest.raises(ValueError, match="Unsupported mode"):
        drv.select_mode("gemini", "telepathy")


def test_run_doctor_ui_and_run_login_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. run_doctor_ui returns 1 when ensure_browser fails.
    drv_fail = MagicMock()
    drv_fail.ensure_browser.side_effect = RuntimeError("cdp down")
    monkeypatch.setattr(bd, "BrowserDriver", lambda **_kw: drv_fail)
    monkeypatch.setattr(bd, "load_selectors", lambda: {"claude": {"url": "https://claude.ai", "prompt_box": ["div"]}})
    assert bd.run_doctor_ui() == 1
    drv_fail.close.assert_called_once()

    # 2. run_doctor_ui audits visible/stale/error selectors cleanly and closes driver.
    page = MagicMock()
    vis_loc = MagicMock()
    vis_loc.count.return_value = 1
    vis_loc.first.is_visible.return_value = True
    stale_loc = MagicMock()
    stale_loc.count.return_value = 0

    def locator_for(sel: str) -> Any:
        if sel == "bad":
            raise RuntimeError("boom")
        return vis_loc if sel == "good" else stale_loc

    page.locator.side_effect = locator_for
    drv_ok = MagicMock()
    drv_ok.port = 9222
    drv_ok.profile_dir = "C:/fake/profile"
    drv_ok.get_or_create_page.return_value = page
    monkeypatch.setattr(bd, "BrowserDriver", lambda **_kw: drv_ok)
    monkeypatch.setattr(
        bd,
        "load_selectors",
        lambda: {"claude": {"url": "https://claude.ai", "prompt_box": ["good", "stale", "bad"]}},
    )
    assert bd.run_doctor_ui() == 0
    drv_ok.close.assert_called_once()

    # 3. run_login success records login and closes; failure returns 1 and still closes.
    recorded: list[str] = []
    monkeypatch.setattr("core.readiness.record_login", lambda p: recorded.append(p))
    monkeypatch.setattr(builtins, "input", lambda _p="": "")
    assert bd.run_login() == 0
    assert recorded == ["C:/fake/profile"]
    drv_ok.close.assert_called_with(reason="login_done")

    drv_ok.navigate_app.side_effect = RuntimeError("login aborted")
    assert bd.run_login() == 1


def test_send_prompt_enter_fallback_escalation_block_and_deep_research_menu(tmp_path: Path) -> None:
    clk = FakeClock()

    # 1. send_prompt with empty send_button falls back to page.keyboard.press("Enter")
    prompt_box = MagicMock()
    prompt_box.is_visible.return_value = True
    prompt_box.is_enabled.return_value = True
    pb_loc = MagicMock()
    pb_loc.count.return_value = 1
    pb_loc.first = prompt_box

    reply_loc = MagicMock()
    reply_loc.count.return_value = 1
    reply_loc.last.is_visible.return_value = True
    reply_loc.last.inner_text.return_value = "prev"

    page = MagicMock()
    page.locator.side_effect = lambda sel: pb_loc if "prompt" in sel else reply_loc
    drv = bd.BrowserDriver(profile_dir=str(tmp_path / "p"), enforce_escalation=True, clock=clk, sleep=clk.advance)
    drv.navigate_app = MagicMock(return_value=page)
    drv.selectors = {"claude": {"prompt_box": ["div.prompt"], "send_button": [], "reply_text": ["div.reply"]}}

    res = drv.send_prompt("claude", "Write unit tests for calculator")
    assert "submitted to claude" in res
    page.keyboard.press.assert_called_once_with("Enter")

    # 2. Escalation trigger blocks before navigate_app when ask_human denies
    drv.ask_human = lambda _m: "n"
    drv.navigate_app = MagicMock(side_effect=AssertionError("should not navigate"))
    blocked = drv.send_prompt("claude", "Use production api_key and password")
    assert "BLOCKED" in blocked or "Human" in blocked or "denied" in blocked.lower()

    # 3. select_mode("gemini", "deep_research") clicks mode selector, option, and optional confirm button.
    mode_btn = MagicMock()
    mode_btn.is_visible.return_value = True
    mode_btn.is_enabled.return_value = True
    option_btn = MagicMock()
    # The menu entry only exists once the menu button has been clicked, as on the real page.
    menu_open = {"yes": False}
    option_btn.is_visible.side_effect = lambda *a, **k: menu_open["yes"]
    mode_btn.click.side_effect = lambda: menu_open.update(yes=True)
    option_btn.is_enabled.return_value = True
    confirm_btn = MagicMock()
    confirm_btn.is_visible.return_value = True
    confirm_btn.is_enabled.return_value = True

    def _loc(sel: str) -> Any:
        loc = MagicMock()
        loc.count.return_value = 1
        if "mode-btn" in sel:
            loc.first = mode_btn
        elif "option" in sel:
            loc.first = option_btn
        elif "confirm" in sel:
            loc.first = confirm_btn
        else:
            loc.last.is_visible.return_value = True
            loc.last.inner_text.return_value = "old"
        return loc

    dr_page = MagicMock()
    dr_page.locator.side_effect = _loc
    drv_dr = bd.BrowserDriver(profile_dir=str(tmp_path / "p2"), clock=clk, sleep=clk.advance)
    drv_dr.navigate_app = MagicMock(return_value=dr_page)
    drv_dr.selectors = {
        "gemini": {
            "mode_selector": ["button.mode-btn"],
            "mode_option": ["div.option"],
            "deep_research_confirm": ["button.confirm"],
            "reply_text": ["div.reply"],
        }
    }
    assert drv_dr.select_mode("gemini", "deep_research") == "Selected Gemini Deep Research mode."
    assert drv_dr._active_mode["gemini"] == "deep_research"
    mode_btn.click.assert_called_once()
    option_btn.click.assert_called_once()
    confirm_btn.click.assert_called_once()

    # 4. wait_done pre-killed and FailSafeException during stop_control check
    audit = MagicMock()
    drv_k = bd.BrowserDriver(
        profile_dir=str(tmp_path / "p3"), audit=audit, kill=FakeKill(killed=True), clock=clk, sleep=clk.advance
    )
    assert drv_k.wait_done("claude", timeout_seconds=5) is False
    audit.log.assert_called_with("browser_wait_aborted_kill", app="claude")

    fs_loc = MagicMock()
    fs_loc.first.is_visible.side_effect = FailSafeException("corner")
    fs_page = MagicMock()
    fs_page.locator.return_value = fs_loc
    drv_fs = bd.BrowserDriver(profile_dir=str(tmp_path / "p4"), clock=clk, sleep=clk.advance)
    drv_fs.navigate_app = MagicMock(return_value=fs_page)
    drv_fs.selectors = {"claude": {"stop_control": ["button.stop"], "reply_text": ["div.reply"]}}
    with pytest.raises(FailSafeException):
        drv_fs.wait_done("claude", timeout_seconds=5)
