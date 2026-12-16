"""Selectors found by the DOM agent are remembered locally and reused."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core.selector_memory import MAX_PER_TARGET, SelectorMemory, is_storable
from tests.test_browser_modes_tabs import FakeClock, FakeElement, FakePage


def test_remember_get_order_limit_and_persist(tmp_path: Path) -> None:
    path = str(tmp_path / "learned.json")
    mem = SelectorMemory(path)
    for i in range(MAX_PER_TARGET + 2):
        assert mem.remember("Gemini", "Send Button", f'button[aria-label="S{i}"]')
    mem.remember("gemini", "send button", 'button[aria-label="S2"]')
    got = SelectorMemory(path).get("gemini", "send button")
    assert got[0] == 'button[aria-label="S2"]'
    assert len(got) == MAX_PER_TARGET
    mem.forget("gemini", "send button", 'button[aria-label="S2"]')
    assert 'button[aria-label="S2"]' not in SelectorMemory(path).get("gemini", "send button")


def test_unsafe_or_personal_selectors_are_not_stored(tmp_path: Path) -> None:
    mem = SelectorMemory(str(tmp_path / "m.json"))
    assert not is_storable('button[aria-label="sam@example.com"]')
    assert not is_storable("x" * 300)
    assert not is_storable("javascript:alert(1)\n")
    assert not mem.remember("gemini", "x", None)


def test_corrupt_file_is_ignored(tmp_path: Path) -> None:
    p = tmp_path / "m.json"
    p.write_text("{not json", encoding="utf-8")
    assert SelectorMemory(str(p)).get("gemini", "send button") == []
    p.write_text(json.dumps({"gemini": {"send button": ["ok-sel", 5, "bad\n"]}}), encoding="utf-8")
    assert SelectorMemory(str(p)).get("gemini", "send button") == ["ok-sel"]


def test_switch_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUSH_SELECTOR_MEMORY", "0")
    mem = SelectorMemory(str(tmp_path / "m.json"))
    assert mem.remember("gemini", "x", "button") is False
    assert mem.get("gemini", "x") == []


def _driver(page: FakePage, helper: Any, memory: Any) -> Any:
    from core.browser_driver import BrowserDriver

    clock = FakeClock()
    d = BrowserDriver(
        ask_human=MagicMock(return_value="ok"), sleep=clock.sleep, clock=clock.time, helper=helper, memory=memory
    )
    return d


def test_driver_uses_remembered_selector_without_asking_the_model(tmp_path: Path) -> None:
    send = FakeElement("Send")
    page = FakePage("https://gemini.google.com/app", mapping={"button.learned": [send]})
    mem = SelectorMemory(str(tmp_path / "m.json"))
    mem.remember("gemini", "send button", "button.learned")
    helper = MagicMock()
    d = _driver(page, helper, mem)

    got = d._locate_target_with_retry(page, ["button.stale"], target_name="send button", app="gemini")

    assert got is send
    helper.find.assert_not_called()
    helper.heal.assert_not_called()


def test_driver_remembers_what_the_dom_agent_found(tmp_path: Path) -> None:
    page = FakePage("https://gemini.google.com/app", mapping={})
    mem = SelectorMemory(str(tmp_path / "m.json"))
    found = FakeElement("Submit")
    helper = MagicMock()
    helper.find.return_value = found
    helper.last_found_selector = 'button[aria-label="Submit"]'
    d = _driver(page, helper, mem)

    got = d._locate_target_with_retry(page, ["button.stale"], target_name="send button", app="gemini")

    assert got is found
    assert mem.get("gemini", "send button") == ['button[aria-label="Submit"]']
    assert helper.find.call_args.kwargs["editable"] is False
    helper.heal.assert_not_called()
