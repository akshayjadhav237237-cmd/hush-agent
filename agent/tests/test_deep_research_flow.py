"""Gemini Deep Research is switched on through the real menu (+ -> More tools -> Deep Research), wherever the box is."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from core.browser_driver import BrowserDriver
from tests.test_browser_modes_tabs import FakeClock, FakeElement, FakeKill, FakePage

PLUS_NEW_CHAT = "button[aria-label*='Open upload file menu' i]"
PLUS_DOCKED = "button[aria-label='Add' i]"
MORE = "[role='menuitem']:has-text('More tools')"
ITEM = "[role='menuitem']:has-text('Deep Research')"
ACTIVE = "[data-placeholder*='research' i]"


def _cfg(**extra: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "url": "https://gemini.google.com",
        "composer_menu_button": [PLUS_NEW_CHAT, PLUS_DOCKED],
        "more_tools_item": [MORE],
        "deep_research_item": [ITEM],
        "deep_research_active": [ACTIVE],
        "deep_research_confirm": [],
        "mode_selector": [],
    }
    cfg.update(extra)
    return cfg


def _make(
    plus_selector: str, *, direct_item: bool = False, chip_on_click: bool = True, helper: Any = None
) -> tuple[BrowserDriver, dict[str, FakeElement], MagicMock]:
    chip = FakeElement("", visible=False)
    item = FakeElement(
        "Deep Research", visible=False, on_click=(lambda: setattr(chip, "visible", True)) if chip_on_click else None
    )
    more = FakeElement("More tools", visible=False)
    plus = FakeElement("+")

    def _open_menu() -> None:
        if direct_item:
            item.visible = True
        else:
            more.visible = True

    plus.on_click = _open_menu
    more.on_click = lambda: setattr(item, "visible", True)
    page = FakePage(
        "https://gemini.google.com/app",
        mapping={plus_selector: [plus], MORE: [more], ITEM: [item], ACTIVE: [chip]},
    )
    clock = FakeClock()
    ask_human = MagicMock(return_value="ok")
    driver = BrowserDriver(ask_human=ask_human, kill=FakeKill(), sleep=clock.sleep, clock=clock.time, helper=helper)
    driver.selectors = {"gemini": _cfg()}
    driver.navigate_app = MagicMock(return_value=page)  # type: ignore[method-assign]
    return driver, {"plus": plus, "more": more, "item": item, "chip": chip}, ask_human


@pytest.mark.parametrize("plus_selector", [PLUS_NEW_CHAT, PLUS_DOCKED], ids=["centred-box", "bottom-docked-box"])
def test_plus_more_tools_deep_research(plus_selector: str) -> None:
    driver, el, ask = _make(plus_selector)

    assert driver.select_mode("gemini", "Deep Research") == "Selected Gemini Deep Research mode."

    assert el["plus"].clicks == 1
    assert el["more"].clicks == 1
    assert el["item"].clicks == 1
    assert driver._active_mode["gemini"] == "deep_research"
    ask.assert_not_called()


def test_item_listed_directly_skips_more_tools() -> None:
    driver, el, _ = _make(PLUS_DOCKED, direct_item=True)

    driver.select_mode("gemini", "Deep Research")

    assert el["more"].clicks == 0
    assert el["item"].clicks == 1


def test_already_active_clicks_nothing() -> None:
    driver, el, _ = _make(PLUS_NEW_CHAT)
    el["chip"].visible = True

    assert driver.select_mode("gemini", "Deep Research") == "Selected Gemini Deep Research mode."

    assert el["plus"].clicks == 0
    assert el["item"].clicks == 0


def test_no_chip_after_click_asks_the_person_when_no_helper() -> None:
    driver, el, ask = _make(PLUS_NEW_CHAT, chip_on_click=False)

    with pytest.raises(RuntimeError, match="did not switch it on"):
        driver.select_mode("gemini", "Deep Research")

    ask.assert_called_once()


def test_missing_menu_is_fixed_by_screenshot_helper_instead_of_asking() -> None:
    helper = MagicMock()
    helper.find.return_value = None  # the DOM agent finds nothing directly here
    driver, el, ask = _make("button[aria-label='nothing']")

    def _heal(page: Any, goal: str, check: Any, **kw: Any) -> bool:
        el["chip"].visible = True  # the helper clicked its way to the chip
        return bool(check())

    helper.heal.side_effect = _heal

    driver.helper = helper
    assert driver.select_mode("gemini", "Deep Research") == "Selected Gemini Deep Research mode."

    helper.heal.assert_called_once()
    assert "Deep Research" in helper.heal.call_args.args[1]
    ask.assert_not_called()


def test_helper_cannot_help_falls_back_to_asking_the_person() -> None:
    helper = MagicMock()
    helper.find.return_value = None  # the DOM agent finds nothing directly here
    helper.heal.return_value = False
    driver, _, ask = _make("button[aria-label='nothing']", helper=helper)

    with pytest.raises(RuntimeError, match="Could not locate Deep Research option"):
        driver.select_mode("gemini", "Deep Research")

    assert helper.heal.call_count == 1  # not asked twice for the same problem
    ask.assert_called_once()


def test_locate_failure_goes_to_helper_before_the_person() -> None:
    page = FakePage("https://gemini.google.com/app", mapping={})
    helper = MagicMock()
    helper.find.return_value = None  # the DOM agent finds nothing directly here
    ask = MagicMock(return_value="ok")
    clock = FakeClock()
    driver = BrowserDriver(ask_human=ask, kill=FakeKill(), sleep=clock.sleep, clock=clock.time, helper=helper)
    late = FakeElement("Send")

    def _heal(pg: Any, goal: str, check: Any, **kw: Any) -> bool:
        page.mapping["button.send"] = [late]
        return bool(check())

    helper.heal.side_effect = _heal

    target = driver._locate_target_with_retry(page, ["button.send"], target_name="send button", app="gemini")

    assert target is late
    ask.assert_not_called()


def test_menu_that_animates_open_slowly_is_waited_for() -> None:
    driver, el, ask = _make(PLUS_NEW_CHAT)
    page = driver.navigate_app("gemini")
    polls = {"n": 0}

    def _late(_p: Any) -> None:
        # "More tools" only becomes visible a few lookups after the + menu was clicked.
        if el["plus"].clicks:
            polls["n"] += 1
            el["more"].visible = polls["n"] > 6

    page.on_poll = _late
    el["plus"].on_click = None

    driver.select_mode("gemini", "Deep Research")

    assert el["more"].clicks == 1
    assert el["item"].clicks == 1
    ask.assert_not_called()


def test_more_tools_submenu_that_opens_on_hover_is_not_closed_by_a_click() -> None:
    driver, el, _ = _make(PLUS_NEW_CHAT)
    more = el["more"]
    item = el["item"]
    more.on_click = lambda: setattr(item, "visible", not item.visible)  # a click toggles the sub-menu
    more.hover = lambda: setattr(item, "visible", True)  # type: ignore[attr-defined]

    driver.select_mode("gemini", "Deep Research")

    assert more.clicks == 0
    assert item.clicks == 1


def test_more_tools_click_that_closed_the_submenu_is_repeated() -> None:
    driver, el, _ = _make(PLUS_NEW_CHAT)
    item = el["item"]
    state = {"clicks": 0}

    def _toggle() -> None:
        state["clicks"] += 1
        item.visible = state["clicks"] % 2 == 0  # first click does nothing useful, second opens it

    el["more"].on_click = _toggle

    driver.select_mode("gemini", "Deep Research")

    assert el["more"].clicks == 2
    assert item.clicks == 1
