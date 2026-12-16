"""Tab handling, automatic "Start research", and reloading a stuck tab."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from core.browser_driver import BrowserDriver
from tests.test_browser_modes_tabs import FakeClock, FakeElement, FakePage, _driver_with_pages

GEMINI = "https://gemini.google.com"


class ClosablePage(FakePage):
    def __init__(self, url: str) -> None:
        super().__init__(url)
        self.closed = False
        self.gotos_seen: list[str] = []

    def close(self) -> None:
        self.closed = True

    def is_closed(self) -> bool:
        return self.closed


def test_empty_tab_is_reused_instead_of_opening_a_second_one() -> None:
    blank = ClosablePage("about:blank")
    driver, context = _driver_with_pages([blank])

    page = driver.get_or_create_page(GEMINI)

    assert page is blank
    assert blank.gotos == [GEMINI]
    context.new_page.assert_not_called()


def test_remembered_tab_wins_and_stray_empty_tabs_are_closed() -> None:
    first = ClosablePage("https://gemini.google.com/app/abc")
    stray = ClosablePage("chrome://newtab/")
    driver, context = _driver_with_pages([first, stray])
    context.pages = [first, stray]

    assert driver.get_or_create_page(GEMINI) is first
    assert stray.closed is True
    assert first.closed is False
    # A later empty tab appearing does not make the agent lose the original one.
    stray2 = ClosablePage("about:blank")
    context.pages = [stray2, first]
    assert driver.get_or_create_page(GEMINI) is first
    assert stray2.closed is True


def test_tabs_nothing_is_using_are_closed_but_app_tabs_and_sign_in_popups_stay() -> None:
    claude = ClosablePage("https://claude.ai/chat/1")
    other = ClosablePage("https://example.com/")
    popup = ClosablePage("https://accounts.google.com/o/oauth2/auth")
    driver, context = _driver_with_pages([claude, other, popup])
    context.pages = [claude, other, popup]

    assert driver.get_or_create_page("https://claude.ai") is claude

    assert claude.closed is False  # the tab in use
    assert other.closed is True  # nothing uses it
    assert popup.closed is False  # a sign-in window may be in use


def test_app_tabs_used_in_this_run_are_kept() -> None:
    claude = ClosablePage("https://claude.ai/chat/1")
    gemini = ClosablePage("https://gemini.google.com/app")
    driver, context = _driver_with_pages([claude, gemini])
    context.pages = [claude, gemini]

    driver._app_pages["https://claude.ai"] = claude  # claude was used earlier in this run
    driver.get_or_create_page(GEMINI)

    assert not claude.closed and not gemini.closed


def test_new_session_opens_a_fresh_window_and_closes_old_tabs() -> None:
    old1 = ClosablePage("https://gemini.google.com/app/old")
    old2 = ClosablePage("https://claude.ai/chat/old")
    fresh = ClosablePage("about:blank")
    clock = FakeClock()
    driver = BrowserDriver(sleep=clock.sleep, clock=clock.time, fresh_session=True)
    context = MagicMock()
    context.pages = [old1, old2]
    cdp = MagicMock()
    context.new_cdp_session.return_value = cdp
    cdp.send.side_effect = lambda *a, **k: context.pages.append(fresh)
    browser = MagicMock()
    browser.contexts = [context]
    driver.ensure_browser = MagicMock(return_value=browser)  # type: ignore[method-assign]

    page = driver.get_or_create_page(GEMINI)

    cdp.send.assert_called_once_with("Target.createTarget", {"url": "about:blank", "newWindow": True})
    assert old1.closed and old2.closed
    assert page is fresh and fresh.gotos == [GEMINI]
    # Only once per run: a second call does not open another window.
    driver.get_or_create_page(GEMINI)
    cdp.send.assert_called_once()


def test_if_no_fresh_window_can_be_opened_nothing_is_closed() -> None:
    old = ClosablePage("https://gemini.google.com/app/old")
    clock = FakeClock()
    driver = BrowserDriver(sleep=clock.sleep, clock=clock.time, fresh_session=True)
    context = MagicMock()
    context.pages = [old]
    context.new_cdp_session.side_effect = RuntimeError("no cdp")
    browser = MagicMock()
    browser.contexts = [context]
    driver.ensure_browser = MagicMock(return_value=browser)  # type: ignore[method-assign]

    assert driver.get_or_create_page(GEMINI) is old
    assert old.closed is False


def _gemini_driver(page: FakePage, clock: FakeClock, **cfg: Any) -> BrowserDriver:
    driver, _ = _driver_with_pages([page], clock=clock)
    config = {
        "url": GEMINI,
        "login_indicators": [],
        "stop_control": [],
        "reply_text": [".model-response-text"],
        "deep_research_confirm": ["button:has-text('Start research')"],
    }
    config.update(cfg)
    driver.selectors = {"gemini": config}
    driver._active_mode["gemini"] = "deep_research"
    driver._baseline["gemini"] = ""
    driver._awaiting_reply["gemini"] = True
    return driver


def test_start_research_is_clicked_by_itself_while_waiting() -> None:
    clock = FakeClock(initial=0.0)
    report = FakeElement("Full report", visible=False)
    confirm = FakeElement("Start research", visible=True)

    def _started() -> None:
        confirm.visible = False
        report.visible = True

    confirm.on_click = _started
    replies = [report]
    page = FakePage(
        GEMINI + "/app",
        mapping={".model-response-text": replies, "button:has-text('Start research')": [confirm]},
    )
    driver = _gemini_driver(page, clock)

    assert driver.wait_done("gemini", timeout_seconds=120, stable_seconds=2) is True

    assert confirm.clicks == 1


def test_deep_research_waits_at_least_forty_minutes_even_if_asked_for_less() -> None:
    clock = FakeClock(initial=0.0)
    page = FakePage(GEMINI + "/app")
    driver = _gemini_driver(page, clock)

    assert driver.wait_done("gemini", timeout_seconds=300, stable_seconds=2) is False

    assert clock.now >= 2399.0


def test_stuck_tab_is_reloaded_and_the_waiting_plan_is_then_started() -> None:
    clock = FakeClock(initial=0.0)
    confirm = FakeElement("Start research", visible=False)
    report = FakeElement("Full report", visible=False)
    confirm.on_click = lambda: (setattr(confirm, "visible", False), setattr(report, "visible", True))
    page = FakePage(
        GEMINI + "/app",
        mapping={".model-response-text": [report], "button:has-text('Start research')": [confirm]},
    )
    # The plan only shows up after the tab is reloaded, as happened on the real page.
    page.on_reload = lambda _p: setattr(confirm, "visible", True)
    driver = _gemini_driver(page, clock)

    assert driver.wait_done("gemini", timeout_seconds=1200, stable_seconds=2) is True

    assert page.reloads == 1
    assert confirm.clicks == 1
    assert clock.now >= 300.0


def test_reloads_are_limited() -> None:
    clock = FakeClock(initial=0.0)
    page = FakePage(GEMINI + "/app")
    driver = _gemini_driver(page, clock)
    driver.ask_human = MagicMock(return_value="n")

    driver.wait_done("gemini", timeout_seconds=3000, stable_seconds=2)

    assert page.reloads == 4


def test_open_url_for_claude_or_gemini_reuses_the_app_tab() -> None:
    gemini = ClosablePage("https://gemini.google.com/app/abc")
    driver, context = _driver_with_pages([gemini])
    driver.selectors = {"gemini": {"url": GEMINI, "login_indicators": []}}

    msg = driver.open_url("https://gemini.google.com/app")

    assert "Gemini" in msg
    context.new_page.assert_not_called()
    assert gemini.gotos == []


def test_open_url_for_other_sites_stays_in_the_hush_browser() -> None:
    driver, context = _driver_with_pages([])
    driver.selectors = {}

    msg = driver.open_url("https://example.com/")

    assert "Hush browser" in msg
    context.new_page.assert_called_once()


def test_quick_research_mode_skips_deep_research_without_clicking_anything() -> None:
    page = FakePage(GEMINI + "/app")
    driver, _ = _driver_with_pages([page])
    driver.quick_research = True
    driver.selectors = {"gemini": {"url": GEMINI, "login_indicators": []}}
    driver._active_mode["gemini"] = "deep_research"

    msg = driver.select_mode("gemini", "Deep Research")

    assert "skipped" in msg.lower()
    assert "gemini" not in driver._active_mode
    assert "Start research" not in msg or "nothing to confirm" in msg


def test_signed_in_account_link_is_not_a_login_prompt() -> None:
    import json
    from pathlib import Path

    cfg = json.loads((Path(__file__).resolve().parent.parent / "config" / "selectors.json").read_text())
    assert "a[href*='accounts.google.com']" not in cfg["gemini"]["login_indicators"]


def test_deep_research_that_never_finishes_switches_to_normal_chat(monkeypatch: Any) -> None:
    monkeypatch.setenv("HUSH_DEEP_RESEARCH_MAX_MINUTES", "2")
    clock = FakeClock(initial=0.0)
    page = FakePage(GEMINI + "/app")
    driver = _gemini_driver(page, clock)
    ask = MagicMock(return_value="y")
    driver.ask_human = ask

    assert driver.wait_done("gemini", timeout_seconds=60, stable_seconds=2) is False

    ask.assert_not_called()
    assert driver.quick_research is True
    assert "gemini" not in driver._active_mode
    assert page.gotos == [GEMINI]  # a fresh chat, which also turns Deep Research off
    assert driver.last_wait_note and "normal" in driver.last_wait_note


def test_finished_deep_research_report_in_side_panel_is_detected_and_read(tmp_path: Any) -> None:
    clock = FakeClock(initial=0.0)
    note = FakeElement("I've completed your research.", visible=True)
    report = FakeElement("# Report\n" + "details " * 50, visible=True)
    export = FakeElement("Export to Docs", visible=True)
    page = FakePage(
        GEMINI + "/app",
        mapping={".model-response-text": [note], "immersive-panel .markdown": [report], "button.export": [export]},
    )
    driver = _gemini_driver(
        page, clock, deep_research_report=["immersive-panel .markdown"], deep_research_done=["button.export"]
    )

    assert driver.wait_done("gemini", timeout_seconds=600, stable_seconds=30) is True
    assert clock.now < 10  # finished as soon as the export button showed, no long stability wait

    from core.artifacts import load_artifact

    driver.get_reply("gemini", str(tmp_path), "research_report")
    assert "details" in (load_artifact(str(tmp_path), "research_report") or "")
