"""DOM agent: text-first find/heal, screenshot only as fallback, safety limits."""

from __future__ import annotations

import json
from typing import Any

from core.dom_agent import DomAgent, describe_elements


class _Loc:
    def __init__(self, page: "_Page", ident: int) -> None:
        self.page, self.ident = page, ident

    @property
    def first(self) -> "_Loc":
        return self

    def click(self) -> None:
        self.page.clicked.append(self.ident)
        if self.page.on_click:
            self.page.on_click(self.ident)

    def is_enabled(self, timeout: int = 0) -> bool:
        return True


class _Page:
    def __init__(self, elements: list[dict[str, Any]]) -> None:
        self.elements = elements
        self.clicked: list[int] = []
        self.on_click: Any = None
        self.shots = 0

    def screenshot(self, **_kw: Any) -> bytes:
        self.shots += 1
        return b"PNG"

    def evaluate(self, _js: str, _max: int) -> list[dict[str, Any]]:
        return self.elements

    def locator(self, sel: str) -> _Loc:
        return _Loc(self, int(sel.split('"')[1]))


def _els() -> list[dict[str, Any]]:
    return [
        {
            "id": 0,
            "role": "textbox",
            "name": "Enter a prompt",
            "editable": True,
            "stable": 'div[aria-label="Enter a prompt"]',
        },
        {
            "id": 1,
            "role": "button",
            "name": "Open upload menu",
            "haspopup": "menu",
            "stable": 'button[aria-label="Open upload menu"]',
        },
        {"id": 2, "role": "button", "name": "Submit", "stable": 'button[aria-label="Submit"]'},
        {"id": 3, "role": "menuitem", "name": "Delete chat", "in_menu": True, "stable": None},
        {"id": 4, "role": "button", "name": "Account sam@example.com", "stable": 'button[aria-label="x@y.z"]'},
    ]


def _agent(answers: list[str], calls: list[tuple[bool, str]], **kw: Any) -> DomAgent:
    it = iter(answers)

    def advisor(png: bytes | None, question: str) -> str:
        calls.append((png is not None, question))
        return next(it)

    return DomAgent(advisor, sleep=lambda _s: None, **kw)


def test_find_uses_text_only_and_returns_locator_with_stable_selector() -> None:
    calls: list[tuple[bool, str]] = []
    page = _Page(_els())
    agent = _agent([json.dumps({"action": "pick", "id": 2})], calls)

    found = agent.find(page, "the button that sends the typed message", app="gemini", editable=False)

    assert found is not None and found.ident == 2
    assert agent.last_found_selector == 'button[aria-label="Submit"]'
    assert calls[0][0] is False  # no screenshot sent
    assert "Enter a prompt" not in calls[0][1]  # text boxes excluded when editable=False
    assert "sam@example.com" not in calls[0][1]


def test_find_text_box_only_offers_text_boxes() -> None:
    calls: list[tuple[bool, str]] = []
    agent = _agent([json.dumps({"action": "pick", "id": 0})], calls)
    found = agent.find(_Page(_els()), "the main message box", editable=True)
    assert found is not None and found.ident == 0
    assert "Submit" not in calls[0][1]


def test_find_refuses_dangerous_or_none_and_respects_budget() -> None:
    calls: list[tuple[bool, str]] = []
    agent = _agent([json.dumps({"action": "pick", "id": 3}), json.dumps({"action": "none"})], calls, max_finds=2)
    assert agent.find(_Page(_els()), "x") is None  # "Delete chat" refused
    assert agent.find(_Page(_els()), "x") is None  # model says none
    assert agent.find(_Page(_els()), "x") is None  # budget used up
    assert len(calls) == 2


def test_account_labels_lose_their_selector() -> None:
    agent = DomAgent(lambda _p, _q: "{}")
    els = agent.collect(_Page(_els()))
    acct = next(e for e in els if e["id"] == 4)
    assert acct["name"] == "[account]" and acct["stable"] is None


def test_heal_tries_text_first_and_succeeds_without_screenshot() -> None:
    calls: list[tuple[bool, str]] = []
    page = _Page(_els())
    state = {"on": False}
    page.on_click = lambda i: state.update(on=(i == 1))
    agent = _agent([json.dumps({"action": "click", "id": 1})], calls)

    assert agent.heal(page, "open the menu", lambda: state["on"], app="gemini") is True
    assert page.shots == 0
    assert all(not with_png for with_png, _ in calls)


def test_heal_falls_back_to_screenshot_when_text_is_not_enough() -> None:
    calls: list[tuple[bool, str]] = []
    page = _Page(_els())
    state = {"on": False}
    page.on_click = lambda i: state.update(on=True)
    agent = _agent(
        [json.dumps({"action": "give_up", "reason": "cannot tell"}), json.dumps({"action": "click", "id": 1})],
        calls,
    )

    assert agent.heal(page, "goal", lambda: state["on"]) is True
    assert [with_png for with_png, _ in calls] == [False, True]
    assert page.shots == 1


def test_describe_elements_shows_menu_state() -> None:
    text = describe_elements(
        [{"id": 7, "role": "menuitem", "name": "More tools", "in_menu": True, "haspopup": "menu", "expanded": "false"}]
    )
    assert 'menuitem "More tools"' in text and "in open menu" in text and "menu closed" in text
