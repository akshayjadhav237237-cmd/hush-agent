"""Drive the real BrowserDriver against an offline replica of the Gemini page in a real Chromium.

These run without any network or account: the replica (tests/fixtures/web/gemini_replica.html) copies the parts of
Gemini that Hush relies on (both composer layouts, the "+" menu with its hover sub-menu, the Deep Research chip, the
"Start research" plan, the report side panel). They are skipped when no Chromium is available (for example in CI).
"""

from __future__ import annotations

import glob
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core.browser_driver import BrowserDriver, load_selectors
from core.dom_agent import COLLECT_JS, DomAgent
from core.selector_memory import SelectorMemory

_LAUNCH: dict[str, Any] = {}  # how the fixture started Chromium, reused for the persistent-context test
REPLICA = (Path(__file__).parent / "fixtures" / "web" / "gemini_replica.html").resolve().as_uri()


@pytest.fixture(scope="module")
def chromium() -> Iterator[Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright is not installed")
    pw = sync_playwright().start()
    browser = None
    try:
        try:
            browser = pw.chromium.launch()
        except Exception:
            for exe in sorted(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome")):
                try:
                    browser = pw.chromium.launch(executable_path=exe)
                    _LAUNCH["executable_path"] = exe
                    break
                except Exception:
                    continue
        if browser is None:
            pytest.skip("no Chromium available for the replica tests")
        yield browser
    finally:
        if browser is not None:
            browser.close()
        pw.stop()


@pytest.fixture()
def page(chromium: Any) -> Iterator[Any]:
    ctx = chromium.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    yield pg
    ctx.close()


def _open(page: Any, **query: Any) -> Any:
    qs = "&".join(f"{k}={v}" for k, v in query.items())
    page.goto(f"{REPLICA}?{qs}" if qs else REPLICA)
    return page


def _driver(page: Any, **kw: Any) -> BrowserDriver:
    d = BrowserDriver(enforce_escalation=False, fresh_session=False, **kw)
    d.selectors = load_selectors()
    d.navigate_app = lambda app, **_k: page  # type: ignore[method-assign]
    return d


def _deep_on(page: Any) -> bool:
    return bool(page.locator("#chip").is_visible()) and "research" in (
        page.locator(".ql-editor").get_attribute("data-placeholder") or ""
    )


@pytest.mark.parametrize("layout", ["center", "bottom"])
def test_deep_research_is_switched_on_through_the_menu_in_both_layouts(page: Any, layout: str) -> None:
    driver = _driver(_open(page, layout=layout))

    assert driver.select_mode("gemini", "Deep Research") == "Selected Gemini Deep Research mode."

    assert _deep_on(page)
    # Selecting again must not switch it back off.
    driver.select_mode("gemini", "Deep Research")
    assert _deep_on(page)


def test_normal_chat_send_wait_and_read(page: Any, tmp_path: Path) -> None:
    from core.artifacts import load_artifact

    driver = _driver(_open(page, layout="bottom"))

    driver.send_prompt("gemini", "Reply with PONG")
    assert driver.wait_done("gemini", timeout_seconds=30, stable_seconds=1) is True
    driver.get_reply("gemini", str(tmp_path), "research_report")

    assert (load_artifact(str(tmp_path), "research_report") or "").strip() == "PONG"


def test_full_deep_research_starts_itself_and_reads_the_side_panel_report(page: Any, tmp_path: Path) -> None:
    from core.artifacts import load_artifact

    driver = _driver(_open(page, research_ms=1500))
    driver.select_mode("gemini", "Deep Research")
    driver.send_prompt("gemini", "Research to-do apps with local storage")

    assert driver.wait_done("gemini", timeout_seconds=60, stable_seconds=30) is True

    assert page.locator("#start").count() == 0  # Start research was clicked by Hush
    driver.get_reply("gemini", str(tmp_path), "research_report")
    report = load_artifact(str(tmp_path), "research_report") or ""
    assert report.startswith("Deep Research report.") and len(report) > 500


def test_quick_mode_uses_the_normal_chat(page: Any) -> None:
    driver = _driver(_open(page), quick_research=True)

    msg = driver.select_mode("gemini", "Deep Research")

    assert "skipped" in msg.lower()
    assert not _deep_on(page)


def test_collect_js_reads_menus_states_and_stable_selectors(page: Any) -> None:
    _open(page, layout="bottom")
    page.click("#plus")
    page.hover("#more")
    items = page.evaluate(COLLECT_JS, 80)

    names = [i["name"] for i in items]
    first_non_menu = next(n for n, i in enumerate(items) if not i["in_menu"])
    assert all(i["in_menu"] for i in items[:first_non_menu])  # open menu entries come first
    dr = next(i for i in items if i["name"] == "Deep Research")
    assert dr["role"] == "menuitemcheckbox" and dr["checked"] == "false"
    assert dr["stable"] == '[role="menuitemcheckbox"]:has-text("Deep Research")'
    box = next(i for i in items if i["editable"])
    assert box["placeholder"] == "Ask Gemini"
    plus = next(i for i in items if i["name"] == "Open upload and tools menu")
    assert plus["expanded"] == "true" and plus["stable"] == 'button[aria-label="Open upload and tools menu"]'
    assert page.locator(f'[data-hush-id="{dr["id"]}"]').inner_text() == "Deep Research"
    assert "Canvas" in names


class RuleAdvisor:
    """Stands in for the model: picks the element whose label fits the description. Counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, png: bytes | None, question: str) -> str:
        self.calls += 1
        lines = re.findall(r'^(\d+): (\S+) "([^"]*)"', question, re.MULTILINE)
        wanted = (
            ("go", "submit")
            if "sends the typed message" in question
            else ("insert", "upload")
            if "'+'" in question
            else ("more tools",)
            if "'More tools'" in question
            else ("deep research",)
            if "'Deep Research'" in question
            else ()
        )
        for ident, _role, name in lines:
            if any(w in name.lower() for w in wanted):
                return json.dumps({"action": "pick", "id": int(ident)})
        return json.dumps({"action": "none"})


def test_stale_selectors_are_fixed_by_the_dom_agent_and_remembered(page: Any, tmp_path: Path) -> None:
    memory = SelectorMemory(str(tmp_path / "learned.json"))
    advisor = RuleAdvisor()
    driver = _driver(_open(page, stale=1), helper=DomAgent(advisor), memory=memory)

    driver.send_prompt("gemini", "Reply with PONG")
    assert driver.wait_done("gemini", timeout_seconds=30, stable_seconds=1) is True
    assert memory.get("gemini", "send button") == ['button[aria-label="Submit"]']

    # The deep research menu: the "+" button has a new label too.
    driver.select_mode("gemini", "Deep Research")
    assert _deep_on(page)
    assert memory.get("gemini", "composer menu button") == ['button[aria-label="Insert"]']

    # Next run on this machine: no model call needed.
    calls_before = advisor.calls
    page2 = page.context.new_page()
    driver2 = _driver(_open(page2, stale=1), helper=DomAgent(advisor), memory=SelectorMemory(memory.path))
    driver2.send_prompt("gemini", "Reply with PONG")
    driver2.select_mode("gemini", "Deep Research")
    assert _deep_on(page2)
    assert advisor.calls == calls_before


def test_fresh_window_for_a_new_run_closes_old_tabs(chromium: Any, tmp_path: Path) -> None:
    # Hush attaches to its own browser over CDP and works in the browser's default context; a persistent
    # context is the same kind of context, so the new window lands where the old tabs are.
    bt = chromium.browser_type
    try:
        ctx = bt.launch_persistent_context(str(tmp_path / "profile"), **_LAUNCH)
    except Exception:
        pytest.skip("cannot start a persistent Chromium context here")
    try:
        old1 = ctx.pages[0] if ctx.pages else ctx.new_page()
        old2 = ctx.new_page()
        _open(old1)
        driver = BrowserDriver(fresh_session=True)

        driver._start_fresh_session(ctx)

        open_pages = [p for p in ctx.pages if not p.is_closed()]
        assert old1.is_closed() and old2.is_closed()
        assert len(open_pages) == 1
    finally:
        ctx.close()
