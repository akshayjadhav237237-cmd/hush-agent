"""Offline unit tests for BrowserDriver tab matching, login recheck, Deep Research modes, and wait_done."""

from __future__ import annotations

from typing import Any, Callable, Optional
from unittest.mock import MagicMock

import pytest

from core.browser_driver import BrowserDriver


class FakeClock:
    """Deterministic fake clock advancing only on sleep()."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now: float = initial
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class FakeKill:
    """Controllable kill switch for tests."""

    def __init__(self, triggered: bool = False) -> None:
        self._triggered = triggered

    def is_set(self) -> bool:
        return self._triggered


class FakeElement:
    """Minimal Playwright element stub."""

    def __init__(
        self,
        text: str = "",
        *,
        visible: bool = True,
        enabled: bool = True,
        on_click: Optional[Callable[[], None]] = None,
    ) -> None:
        self.text = text
        self.visible = visible
        self.enabled = enabled
        self.on_click = on_click
        self.clicks = 0
        self.fills: list[str] = []

    def is_visible(self, timeout: int = 0) -> bool:
        return self.visible

    def is_enabled(self, timeout: int = 0) -> bool:
        return self.enabled

    def inner_text(self) -> str:
        return self.text

    def click(self) -> None:
        self.clicks += 1
        if self.on_click is not None:
            self.on_click()

    def fill(self, value: str) -> None:
        self.fills.append(value)


class FakeLocator:
    """Minimal Playwright locator wrapping 0..N FakeElements or dynamic providers."""

    def __init__(self, provider: Callable[[], list[FakeElement]]) -> None:
        self._provider = provider

    def count(self) -> int:
        return len(self._provider())

    @property
    def first(self) -> FakeElement:
        elems = self._provider()
        if not elems:
            return FakeElement(visible=False, enabled=False)
        return elems[0]

    @property
    def last(self) -> FakeElement:
        elems = self._provider()
        if not elems:
            return FakeElement(visible=False, enabled=False)
        return elems[-1]

    def nth(self, idx: int) -> FakeElement:
        return self._provider()[idx]


class FakeKeyboard:
    def __init__(self) -> None:
        self.pressed: list[str] = []

    def press(self, key: str) -> None:
        self.pressed.append(key)


class FakePage:
    """Minimal Playwright Page stub with URL, reload/goto hooks, and dynamic selectors."""

    def __init__(
        self,
        url: str = "about:blank",
        *,
        mapping: Optional[dict[str, list[FakeElement]]] = None,
        on_reload: Optional[Callable[[FakePage], None]] = None,
        on_goto: Optional[Callable[[FakePage, str], None]] = None,
        on_poll: Optional[Callable[[FakePage], None]] = None,
    ) -> None:
        self.url = url
        self.mapping: dict[str, list[FakeElement]] = mapping if mapping is not None else {}
        self.on_reload = on_reload
        self.on_goto = on_goto
        self.on_poll = on_poll
        self.reloads = 0
        self.gotos: list[str] = []
        self.brought_to_front = 0
        self.screenshots = 0
        self.keyboard = FakeKeyboard()

    def bring_to_front(self) -> None:
        self.brought_to_front += 1

    def goto(self, url: str) -> None:
        self.gotos.append(url)
        self.url = url
        if self.on_goto is not None:
            self.on_goto(self, url)

    def reload(self) -> None:
        self.reloads += 1
        if self.on_reload is not None:
            self.on_reload(self)

    def wait_for_load_state(self, state: str, timeout: int = 0) -> None:
        return None

    def screenshot(self) -> bytes:
        self.screenshots += 1
        return b"PNG"

    def locator(self, sel: str) -> FakeLocator:
        def _provide() -> list[FakeElement]:
            if self.on_poll is not None:
                self.on_poll(self)
            return self.mapping.get(sel, [])

        return FakeLocator(_provide)


def _driver_with_pages(
    pages: list[FakePage],
    *,
    ask_human: Optional[Callable[[str], str]] = None,
    clock: Optional[FakeClock] = None,
    kill: Optional[Any] = None,
) -> tuple[BrowserDriver, MagicMock]:
    clk = clock or FakeClock()
    driver = BrowserDriver(
        ask_human=ask_human,
        kill=kill or FakeKill(),
        sleep=clk.sleep,
        clock=clk.time,
        fresh_session=False,
    )
    new_page = FakePage("about:blank")
    context = MagicMock()
    context.pages = pages
    context.new_page.return_value = new_page
    browser = MagicMock()
    browser.contexts = [context]
    driver.ensure_browser = MagicMock(return_value=browser)  # type: ignore[method-assign]
    return driver, context


# --- 1-3: get_or_create_page origin & path matching ---------------------------


def test_get_or_create_page_ignores_redirect_substring_tab() -> None:
    """Redirect URLs carrying ?continue=https://gemini.google.com/... must not match Gemini tab."""
    redirect_tab = FakePage("https://accounts.google.com/v3/signin?continue=https://gemini.google.com/app")
    lookalike_tab = FakePage("https://gemini.google.com.evil.example/app")
    driver, context = _driver_with_pages([redirect_tab, lookalike_tab])

    page = driver.get_or_create_page("https://gemini.google.com")

    assert page is context.new_page.return_value
    assert redirect_tab.brought_to_front == 0
    assert lookalike_tab.brought_to_front == 0
    assert page.gotos == ["https://gemini.google.com"]


def test_get_or_create_page_reuses_exact_origin_tab() -> None:
    """Existing tab on matching scheme+host is brought to front and reused."""
    gemini_tab = FakePage("https://gemini.google.com/app/abc123")
    claude_tab = FakePage("https://claude.ai/chat/xyz")
    driver, context = _driver_with_pages([claude_tab, gemini_tab])

    page = driver.get_or_create_page("https://gemini.google.com")

    assert page is gemini_tab
    assert gemini_tab.brought_to_front == 1
    assert claude_tab.brought_to_front == 0
    context.new_page.assert_not_called()


def test_get_or_create_page_checks_subpath_when_present() -> None:
    """When target URL specifies a path prefix, unrelated paths and prefix-collisions do not match."""
    wrong_prefix = FakePage("https://example.com/apple")
    other_path = FakePage("https://example.com/home")
    matching = FakePage("https://example.com/app/session/1")
    driver, context = _driver_with_pages([wrong_prefix, other_path, matching])

    page = driver.get_or_create_page("https://example.com/app")

    assert page is matching
    assert matching.brought_to_front == 1
    assert wrong_prefix.brought_to_front == 0
    context.new_page.assert_not_called()


# --- 4-6: navigate_app post-login recheck -------------------------------------


def test_navigate_app_rechecks_login_after_human_login() -> None:
    """After ask_human + reload clears login indicator, navigate_app succeeds."""
    login_btn = FakeElement("Sign in", visible=True)

    def _finish_login(p: FakePage) -> None:
        login_btn.visible = False

    page = FakePage(
        "https://gemini.google.com/app",
        mapping={"button:has-text('Sign in')": [login_btn]},
        on_reload=_finish_login,
    )
    ask_human = MagicMock(return_value="")
    driver, _ = _driver_with_pages([page], ask_human=ask_human)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": ["button:has-text('Sign in')"],
        }
    }

    res = driver.navigate_app("gemini", login_timeout_seconds=10.0)

    assert res is page
    ask_human.assert_called_once()
    assert page.reloads == 1


def test_navigate_app_redirects_back_from_auth_origin_after_reload() -> None:
    """An external auth origin (accounts.google.com) counts as logged out even without DOM login selectors."""
    ask_human = MagicMock(return_value="")
    driver, context = _driver_with_pages([], ask_human=ask_human)
    new_page = context.new_page.return_value
    goto_count = 0

    def _redirect_first_goto(p: FakePage, _url: str) -> None:
        nonlocal goto_count
        goto_count += 1
        if goto_count == 1:
            p.url = "https://accounts.google.com/v3/signin?continue=https://gemini.google.com/app"
        else:
            p.url = "https://gemini.google.com/app"

    new_page.on_goto = _redirect_first_goto
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": ["button:has-text('Sign in')"],
        }
    }

    # Initial goto redirects to accounts.google.com; reload stays there, then goto(app_url) lands logged in
    res = driver.navigate_app("gemini", login_timeout_seconds=5.0)

    assert res is new_page
    assert new_page.reloads == 1
    assert new_page.gotos == ["https://gemini.google.com", "https://gemini.google.com"]
    ask_human.assert_called_once()


def test_navigate_app_times_out_if_still_logged_out_after_reload_and_ask_human() -> None:
    """If login_indicators remain visible after ask_human + reload, navigate_app times out cleanly."""
    clock = FakeClock(initial=10.0)
    login_btn = FakeElement("Log In", visible=True)
    page = FakePage(
        "https://claude.ai/login",
        mapping={"button:has-text('Log In')": [login_btn]},
    )
    ask_human = MagicMock(return_value="")
    driver, _ = _driver_with_pages([page], ask_human=ask_human, clock=clock)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai",
            "login_indicators": ["button:has-text('Log In')"],
        }
    }

    with pytest.raises(TimeoutError, match="Timed out waiting for claude login"):
        driver.navigate_app("claude", login_timeout_seconds=3.0)

    ask_human.assert_called_once()
    assert page.reloads == 1
    assert clock.now - 10.0 == pytest.approx(3.0)


# --- 7-10: select_mode two-step dropdown, direct button, fail-closed, confirm -


def test_select_mode_gemini_deep_research_two_step_dropdown() -> None:
    """Opening Model selector dropdown must subsequently click the Deep Research option."""
    option = FakeElement("Deep Research", visible=False, enabled=True)

    def _open_menu() -> None:
        option.visible = True

    model_btn = FakeElement("Model selector", visible=True, enabled=True, on_click=_open_menu)
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={
            "button[aria-label*='Model selector' i]": [model_btn],
            "[role='option']:has-text('Deep Research')": [option],
        },
    )
    driver, _ = _driver_with_pages([page])
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "mode_selector": [
                "button[aria-label*='Model selector' i]",
                "[role='option']:has-text('Deep Research')",
            ],
            "deep_research_confirm": [],
        }
    }

    res = driver.select_mode("gemini", "Deep Research")

    assert res == "Selected Gemini Deep Research mode."
    assert model_btn.clicks == 1
    assert option.clicks == 1
    assert driver._active_mode["gemini"] == "deep_research"


def test_select_mode_gemini_deep_research_direct_button() -> None:
    """A direct Deep Research toggle button clicks once and marks active_mode."""
    direct_btn = FakeElement("Deep Research", visible=True, enabled=True)
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={"button[aria-label*='Deep Research' i]": [direct_btn]},
    )
    driver, _ = _driver_with_pages([page])
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "mode_selector": ["button[aria-label*='Deep Research' i]"],
            "deep_research_confirm": [],
        }
    }

    res = driver.select_mode("gemini", "Deep Research")

    assert res == "Selected Gemini Deep Research mode."
    assert direct_btn.clicks == 1
    assert driver._active_mode["gemini"] == "deep_research"


def test_select_mode_raises_when_option_missing_or_unsupported_mode() -> None:
    """Missing dropdown option fails closed; unsupported app/mode raises ValueError."""
    model_btn = FakeElement("Model selector", visible=True, enabled=True)
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={"button[aria-label*='Model selector' i]": [model_btn]},
    )
    ask_human = MagicMock(return_value="ok")
    driver, _ = _driver_with_pages([page], ask_human=ask_human)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "mode_selector": ["button[aria-label*='Model selector' i]"],
            "deep_research_confirm": [],
        },
        "claude": {"url": "https://claude.ai", "login_indicators": []},
    }

    with pytest.raises(RuntimeError, match="Could not locate Deep Research option"):
        driver.select_mode("gemini", "Deep Research")
    assert page.screenshots == 1
    ask_human.assert_called_once()

    with pytest.raises(ValueError, match="Unsupported mode"):
        driver.select_mode("claude", "Deep Research")

    with pytest.raises(ValueError, match="non-empty"):
        driver.select_mode("gemini", "   ")


def test_select_mode_start_research_confirm_snapshots_baseline() -> None:
    """select_mode('gemini', 'Start research') snapshots the research plan as baseline before clicking."""
    plan_elem = FakeElement("Research Plan: 1. Search docs", visible=True)
    confirm_btn = FakeElement("Start research", visible=True, enabled=True)

    def _on_confirm() -> None:
        confirm_btn.visible = False

    confirm_btn.on_click = _on_confirm
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={
            ".model-response-text": [plan_elem],
            "button:has-text('Start research')": [confirm_btn],
        },
    )
    driver, _ = _driver_with_pages([page])
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "reply_text": [".model-response-text"],
            "deep_research_confirm": ["button:has-text('Start research')"],
        }
    }

    res = driver.select_mode("gemini", "Start research")

    assert res == "Confirmed Gemini Deep Research plan."
    assert confirm_btn.clicks == 1
    assert driver._baseline["gemini"] == "Research Plan: 1. Search docs"
    assert driver._baseline_count["gemini"] == 1
    assert driver._awaiting_reply["gemini"] is True


# --- 11-14: wait_done Deep Research timeout, confirm guard, baseline, duplicate reply


def test_wait_done_deep_research_default_timeout() -> None:
    """When Deep Research mode is active and timeout_seconds is None, default timeout is 2400s (not 600s)."""
    clock = FakeClock(initial=0.0)
    stop_btn = FakeElement("Stop", visible=True)
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={"button[aria-label*='Stop' i]": [stop_btn]},
    )
    driver, _ = _driver_with_pages([page], clock=clock)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "stop_control": ["button[aria-label*='Stop' i]"],
            "reply_text": [".model-response-text"],
            "deep_research_confirm": [],
        }
    }
    driver._active_mode["gemini"] = "deep_research"

    done = driver.wait_done("gemini", timeout_seconds=None, stable_seconds=2)

    assert done is False
    assert clock.now == pytest.approx(2400.0)


def test_wait_done_waits_while_deep_research_confirm_visible() -> None:
    """wait_done must not resolve on the Research Plan while Start research is visible, then waits for report."""
    clock = FakeClock(initial=0.0)
    plan_elem = FakeElement("Research Plan: step 1", visible=True)
    confirm_btn = FakeElement("Start research", visible=True)
    replies = [plan_elem]
    polls = 0

    def _advance_ui(p: FakePage) -> None:
        nonlocal polls
        polls += 1
        # Stay on Research Plan with Start research button visible for several polls,
        # then user clicks Start research (button disappears), then report arrives later.
        if polls == 5:
            confirm_btn.visible = False
        if polls == 12:
            replies.append(FakeElement("Full Deep Research Report", visible=True))

    page = FakePage("https://gemini.google.com/app", on_poll=_advance_ui)
    page.mapping = {
        ".model-response-text": replies,
        "button:has-text('Start research')": [confirm_btn],
    }

    driver, _ = _driver_with_pages([page], clock=clock)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "stop_control": [],
            "reply_text": [".model-response-text"],
            "deep_research_confirm": ["button:has-text('Start research')"],
        }
    }
    driver._active_mode["gemini"] = "deep_research"
    driver._baseline["gemini"] = ""
    driver._awaiting_reply["gemini"] = True

    done = driver.wait_done("gemini", timeout_seconds=60, stable_seconds=2)

    assert done is True
    assert polls >= 12
    assert replies[-1].text == "Full Deep Research Report"


def test_wait_done_resets_baseline_after_prior_completed_wait() -> None:
    """A follow-up wait_done without send_prompt (after external Start research click) snapshots old text."""
    clock = FakeClock(initial=0.0)
    replies = [FakeElement("Research Plan", visible=True)]
    page = FakePage("https://gemini.google.com/app", mapping={".model-response-text": replies})

    driver, _ = _driver_with_pages([page], clock=clock)
    driver.selectors = {
        "gemini": {
            "url": "https://gemini.google.com",
            "login_indicators": [],
            "stop_control": [],
            "reply_text": [".model-response-text"],
            "deep_research_confirm": [],
        }
    }
    driver._active_mode["gemini"] = "deep_research"
    driver._awaiting_reply["gemini"] = True

    # First wait finishes on the Research Plan
    assert driver.wait_done("gemini", timeout_seconds=20, stable_seconds=1) is True

    # Second wait_done without send_prompt: plan is snapshotted as baseline;
    # until a new report replaces it, wait_done must NOT return immediately on the plan.
    polls = 0

    def _add_report(_p: FakePage) -> None:
        nonlocal polls
        polls += 1
        if polls == 5:
            replies.append(FakeElement("Final Report", visible=True))

    page.on_poll = _add_report
    assert driver.wait_done("gemini", timeout_seconds=20, stable_seconds=1) is True
    assert polls >= 5


def test_wait_done_detects_identical_followup_reply_via_count_or_stop() -> None:
    """Identical consecutive replies (e.g. PONG twice) complete via reply count increase or stop cycle."""
    clock = FakeClock(initial=0.0)
    prompt_box = FakeElement(visible=True)
    send_btn = FakeElement(visible=True, enabled=True)
    replies = [FakeElement("PONG", visible=True)]

    page = FakePage(
        "https://claude.ai/chat/1",
        mapping={
            "[role='textbox']": [prompt_box],
            "button[aria-label*='Send']": [send_btn],
            ".font-claude-message": replies,
        },
    )
    driver, _ = _driver_with_pages([page], clock=clock)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai",
            "login_indicators": [],
            "prompt_box": ["[role='textbox']"],
            "send_button": ["button[aria-label*='Send']"],
            "stop_control": ["button[aria-label*='Stop']"],
            "reply_text": [".font-claude-message"],
        }
    }

    # Case A: reply count increases from 1 to 2 with identical text "PONG"
    driver.send_prompt("claude", "Reply PONG")
    assert driver._baseline["claude"] == "PONG"
    assert driver._baseline_count["claude"] == 1
    replies.append(FakeElement("PONG", visible=True))

    assert driver.wait_done("claude", timeout_seconds=10, stable_seconds=1) is True

    # Case B: reply count stays 2 (in-place DOM update), identical text, but stop_control cycled
    stop_btn = FakeElement("Stop", visible=True)
    page.mapping["button[aria-label*='Stop']"] = [stop_btn]
    driver.send_prompt("claude", "Reply PONG again")
    polls = 0

    def _cycle_stop(_p: FakePage) -> None:
        nonlocal polls
        polls += 1
        if polls >= 2:
            stop_btn.visible = False

    page.on_poll = _cycle_stop
    assert driver.wait_done("claude", timeout_seconds=10, stable_seconds=1) is True
    assert polls >= 2
