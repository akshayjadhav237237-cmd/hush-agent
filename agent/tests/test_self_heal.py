"""Screenshot helper: asks the model what to click, with safety limits."""

from __future__ import annotations

import json
from typing import Any

import pytest

from core import self_heal
from core.self_heal import ScreenHelper, is_safe_label, mask_label, parse_answer


class _El:
    def __init__(self, page: "_Page", ident: int) -> None:
        self.page = page
        self.ident = ident

    @property
    def first(self) -> "_El":
        return self

    def click(self) -> None:
        self.page.clicked.append(self.ident)
        if self.page.on_click:
            self.page.on_click(self.ident)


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

    def locator(self, sel: str) -> _El:
        return _El(self, int(sel.split('"')[1]))


def _els() -> list[dict[str, Any]]:
    return [
        {"id": 0, "role": "button", "name": "Add", "x": 1, "y": 1},
        {"id": 1, "role": "menuitem", "name": "Delete all chats", "x": 1, "y": 2},
        {"id": 2, "role": "button", "name": "Google Account: Sam (sam@example.com)", "x": 1, "y": 3},
    ]


def _helper(answers: list[str], seen: list[str] | None = None, **kw: Any) -> ScreenHelper:
    it = iter(answers)

    def advisor(png: bytes, question: str) -> str:
        assert png == b"PNG"
        if seen is not None:
            seen.append(question)
        return next(it)

    return ScreenHelper(advisor, sleep=lambda _s: None, **kw)


def test_parse_answer_variants() -> None:
    assert parse_answer('```json\n{"action": "click", "id": 3}\n```')["id"] == 3
    assert parse_answer('Sure! {"action": "done"}')["action"] == "done"
    assert parse_answer("no idea")["action"] == "give_up"
    assert parse_answer('{"action": "type", "text": "hi"}')["action"] == "give_up"


def test_labels_masked_and_blocked() -> None:
    assert mask_label("Google Account: Sam (sam@example.com)") == "[account]"
    assert mask_label("jo@x.org") == "[account]"
    assert mask_label("More tools") == "More tools"
    assert not is_safe_label("Sign out")
    assert not is_safe_label("Delete all chats")
    assert is_safe_label("Deep Research")


def test_clicks_until_goal_reached_and_masks_account_in_question() -> None:
    page = _Page(_els())
    state = {"on": False}
    page.on_click = lambda _i: state.update(on=True)
    seen: list[str] = []
    h = _helper([json.dumps({"action": "click", "id": 0})], seen)

    assert h.heal(page, "turn it on", lambda: state["on"], app="gemini") is True

    assert page.clicked == [0]
    assert "sam@example.com" not in seen[0]
    assert "[account]" in seen[0]


def test_refuses_dangerous_element_even_if_model_picks_it() -> None:
    page = _Page(_els())
    h = _helper([json.dumps({"action": "click", "id": 1})])

    assert h.heal(page, "goal", lambda: False) is False
    assert page.clicked == []


def test_model_says_done_and_give_up() -> None:
    assert _helper(['{"action": "done"}']).heal(_Page(_els()), "g", lambda: False) is True
    assert _helper(['{"action": "give_up", "reason": "login"}']).heal(_Page(_els()), "g", lambda: False) is False


def test_already_done_asks_nothing() -> None:
    def boom(_p: bytes, _q: str) -> str:
        raise AssertionError("must not be called")

    assert ScreenHelper(boom).heal(_Page(_els()), "g", lambda: True) is True


def test_advisor_error_returns_false() -> None:
    def broken(_p: bytes, _q: str) -> str:
        raise RuntimeError("api down")

    assert ScreenHelper(broken).heal(_Page(_els()), "g", lambda: False) is False


def test_step_and_run_budgets() -> None:
    page = _Page(_els())
    h = _helper(['{"action": "click", "id": 0}'] * 10, max_steps=2, max_heals=1)
    assert h.heal(page, "g", lambda: False) is False
    assert len(page.clicked) == 2
    assert h.heal(page, "g", lambda: False) is False  # budget used up
    assert len(page.clicked) == 2


def test_kill_switch_stops_it() -> None:
    class Killed:
        def is_set(self) -> bool:
            return True

    page = _Page(_els())
    assert _helper(['{"action": "click", "id": 0}']).heal(page, "g", lambda: False, kill=Killed()) is False
    assert page.clicked == []


def test_env_switch_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("HUSH_SELF_HEAL", "0")
    assert self_heal.build_advisor("m") is None
    monkeypatch.delenv("HUSH_SELF_HEAL")
    assert self_heal.build_advisor("m") is not None
    monkeypatch.delenv("GEMINI_API_KEY")
    assert self_heal.build_advisor("m") is None
