"""DOM agent: find and reach browser controls by reading the page structure, with a screenshot only as a fallback.

When a fixed selector for a Claude or Gemini control stops matching (the sites change their markup often), Hush
used to stop and ask the person. The DOM agent fixes most of these cases by itself, for free:

1. It lists the page's visible interactive elements (buttons, menu items, text boxes) with their role, label and
   state (open menu, checked, inside a menu, placeholder) and gives each a number.
2. ``find``: asks the model which numbered element is the control Hush is looking for (for example "the send
   button"), so a stale selector is replaced on the spot. The working selector is then remembered on this machine
   (see ``core.selector_memory``) so the next run needs no model call at all.
3. ``heal``: when the control is hidden (inside a menu or sub-menu), asks the model which element to click next,
   clicks it, and checks whether the goal is reached. This first runs on the element list alone (text, cheap,
   nothing visual leaves the machine) and only then, if needed, with a screenshot of the page.

It runs on Playwright, which Hush already uses, and the Gemini key the person already has. There is no paid
service and no extra dependency.

Safety and privacy:
* It only clicks an element from the list it was shown (by number). It never types, never runs a selector written
  by the model, and never clicks anything whose label looks destructive or financial (delete, pay, sign out, ...).
* It acts on the dedicated Hush browser page only, never on the desktop, and attempts per run are capped.
* Account names and e-mail addresses in labels are masked before anything is sent. A screenshot (only in the
  fallback step) is a picture of the Claude/Gemini page sent to the model API. ``HUSH_SELF_HEAL=0`` or
  ``--no-self-heal`` turns all of this off; every attempt is written to the audit log.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

from core.killswitch import is_failsafe, is_killed

# advisor(png_bytes_or_None, question) -> the model's text answer. None means "text only, no image".
Advisor = Callable[[bytes | None, str], str]

DOM_STEPS = 3
VISION_STEPS = 4
MAX_HEALS_PER_RUN = 6
MAX_FINDS_PER_RUN = 12
MAX_ELEMENTS = 80
_OFF_VALUES = {"0", "false", "off", "no", "disable", "disabled"}

# Never click anything whose label contains one of these, whatever the model says.
_BLOCKED = re.compile(
    r"\b(delete|remove|clear|erase|sign\s*out|log\s*out|logout|pay|purchase|buy|checkout|subscribe|upgrade|"
    r"cancel (plan|subscription)|unsubscribe|deactivate|close account|reset|revoke|block|report|share|publish)\b",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_ACCOUNT = re.compile(r"google account|account of|signed in as|profile", re.IGNORECASE)

# Lists visible interactive elements, menu entries first, tags each with data-hush-id and suggests a stable selector.
COLLECT_JS = """
(max) => {
  const sel = "button, [role=button], [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox], " +
              "[role=option], [role=tab], [role=combobox], [role=switch], [role=checkbox], a[href], " +
              "[mat-menu-item], textarea, input[type=text], input:not([type]), [contenteditable=true], " +
              "[role=textbox]";
  const q = (s) => s.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, '\\\\"');
  for (const old of document.querySelectorAll("[data-hush-id]")) old.removeAttribute("data-hush-id");
  const found = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
    const st = getComputedStyle(el);
    if (st.visibility === "hidden" || st.display === "none" || st.pointerEvents === "none") continue;
    if (Number(st.opacity) === 0) continue;
    const tag = el.tagName.toLowerCase();
    const editable = tag === "textarea" || tag === "input" || el.isContentEditable ||
                     el.getAttribute("role") === "textbox";
    const label = el.getAttribute("aria-label") || "";
    const text = editable ? "" : (el.innerText || "").replace(/\\s+/g, " ").trim();
    const name = (label || text || el.getAttribute("title") || "").replace(/\\s+/g, " ").trim().slice(0, 70);
    const role = el.getAttribute("role") || (editable ? "textbox" : tag);
    const inMenu = !!el.closest("[role=menu], [role=listbox], mat-menu, .mat-mdc-menu-panel, .cdk-overlay-pane");
    const testId = el.getAttribute("data-test-id") || el.getAttribute("data-testid");
    let stable = null;
    if (testId) {
      stable = tag + "[" + (el.hasAttribute("data-test-id") ? "data-test-id" : "data-testid") + '="' + q(testId) + '"]';
    } else if (label) {
      stable = tag + '[aria-label="' + q(label) + '"]';
    } else if (text && text.length <= 40 && el.getAttribute("role")) {
      stable = '[role="' + el.getAttribute("role") + '"]:has-text("' + q(text) + '")';
    }
    found.push({el: el, item: {
      role: role, name: name, in_menu: inMenu,
      expanded: el.getAttribute("aria-expanded"), haspopup: el.getAttribute("aria-haspopup"),
      checked: el.getAttribute("aria-checked"),
      placeholder: el.getAttribute("data-placeholder") || el.getAttribute("placeholder") ||
                   el.getAttribute("aria-placeholder") || "",
      disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
      editable: editable, stable: stable,
      x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2)}});
  }
  // Menu entries and text boxes first, so an open menu is never cut off by a long chat history.
  found.sort((a, b) => (b.item.in_menu - a.item.in_menu) || (b.item.editable - a.item.editable));
  const out = [];
  for (const f of found.slice(0, max)) {
    f.el.setAttribute("data-hush-id", String(out.length));
    out.push(Object.assign({id: out.length}, f.item));
  }
  return out;
}
"""


def self_heal_enabled() -> bool:
    """False when the person turned the feature off with HUSH_SELF_HEAL=0."""
    return os.getenv("HUSH_SELF_HEAL", "").strip().lower() not in _OFF_VALUES


def mask_label(name: str) -> str:
    """Hide e-mail addresses and account names in an element label before it is sent anywhere."""
    if _EMAIL.search(name) or _ACCOUNT.search(name):
        return "[account]"
    return name


def is_safe_label(name: str) -> bool:
    """True if an element with this label may be clicked or used."""
    return not _BLOCKED.search(name)


def parse_answer(text: str, allowed: tuple[str, ...] = ("click", "done", "give_up")) -> dict[str, Any]:
    """Parse the model's JSON answer; anything unreadable becomes ``{"action": "give_up"}``."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return {"action": "give_up", "reason": "unreadable answer"}
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return {"action": "give_up", "reason": "unreadable answer"}
    if not isinstance(data, dict):
        return {"action": "give_up", "reason": "unreadable answer"}
    action = str(data.get("action", "")).strip().lower()
    if action not in allowed:
        return {"action": "give_up", "reason": "unknown action"}
    data["action"] = action
    return data


def describe_elements(elements: list[dict[str, Any]]) -> str:
    """One line per element, with the state that matters for menus and text boxes."""
    lines = []
    for e in elements:
        extra = []
        if e.get("in_menu"):
            extra.append("in open menu")
        if e.get("haspopup") and e.get("haspopup") != "false":
            extra.append("opens a menu")
        if e.get("expanded") in ("true", "false"):
            extra.append("menu open" if e["expanded"] == "true" else "menu closed")
        if e.get("checked") in ("true", "false"):
            extra.append("on" if e["checked"] == "true" else "off")
        if e.get("placeholder"):
            extra.append(f"placeholder '{str(e['placeholder'])[:50]}'")
        if e.get("disabled"):
            extra.append("disabled")
        suffix = f" ({', '.join(extra)})" if extra else ""
        lines.append(f"{e['id']}: {e['role']} \"{e['name']}\"{suffix}")
    return "\n".join(lines)


def _heal_question(goal: str, elements: list[dict[str, Any]], history: list[str], with_screenshot: bool) -> str:
    done_so_far = "\n".join(f"- {h}" for h in history) if history else "- nothing yet"
    seeing = (
        "The screenshot shows the page as it is right now."
        if with_screenshot
        else "You get the page's interactive elements as text (there is no screenshot)."
    )
    return (
        f"You are helping an automation that drives a web page in a browser. {seeing}\n"
        f"GOAL: {goal}\n\n"
        "Notes: the message box can be in the middle of the page (new chat) or docked at the bottom (existing "
        "conversation), and menus can open above or below it, so go by labels and state, not position. "
        "A menu item may be hidden inside a sub-menu such as 'More' or 'More tools'. "
        "An icon-only button such as '+' shows its purpose in its label.\n\n"
        "Visible interactive elements (number: role \"label\" (state)):\n" + describe_elements(elements) + "\n\n"
        f"Already tried:\n{done_so_far}\n\n"
        "Answer with ONE JSON object and nothing else:\n"
        '{"action": "click", "id": <number from the list>, "why": "<short reason>"}  to click one element,\n'
        '{"action": "done"}  if the goal is already reached,\n'
        '{"action": "give_up", "reason": "<short reason>"}  if it cannot be reached from here '
        "(for example you need to sign in, or a CAPTCHA is showing)."
    )


def _find_question(description: str, elements: list[dict[str, Any]]) -> str:
    return (
        "You are helping an automation that drives a web page. Below are the page's visible interactive elements "
        "as text (there is no screenshot).\n"
        f"Which ONE element is {description}?\n\n"
        "Elements (number: role \"label\" (state)):\n" + describe_elements(elements) + "\n\n"
        "Answer with ONE JSON object and nothing else:\n"
        '{"action": "pick", "id": <number>}  if one element clearly is it,\n'
        '{"action": "none"}  if none of them is (for example it is hidden inside a closed menu).'
    )


def build_advisor(model_name: str, fallback_model: str | None = None) -> Advisor | None:
    """Create a model advisor from the Gemini API key, or None if it is unavailable or switched off."""
    if not self_heal_enabled() or not os.getenv("GEMINI_API_KEY"):
        return None
    cache: dict[str, Any] = {}

    def advise(png: bytes | None, question: str) -> str:
        # The client is created on first use, so a run that never needs help pays nothing for this.
        from core.model_client import ModelClient
        from core.vision import png_part

        if "client" not in cache:
            cache["client"] = ModelClient(model_name, None, fallback_model=fallback_model)
        contents: list[Any] = [png_part(png), question] if png else [question]
        content = cache["client"].generate(contents)
        return "".join(getattr(p, "text", "") or "" for p in (getattr(content, "parts", None) or []))

    return advise


class DomAgent:
    """Reaches or identifies browser controls from the page structure, falling back to a screenshot."""

    def __init__(
        self,
        advisor: Advisor,
        *,
        audit: Any | None = None,
        kill: Any | None = None,
        dom_steps: int = DOM_STEPS,
        vision_steps: int = VISION_STEPS,
        max_heals: int = MAX_HEALS_PER_RUN,
        max_finds: int = MAX_FINDS_PER_RUN,
        sleep: Callable[[float], None] | None = None,
        max_steps: int | None = None,
    ) -> None:
        self.advisor = advisor
        self.audit = audit
        self.kill = kill
        self.dom_steps = dom_steps
        # max_steps is the older name for the screenshot step budget.
        self.vision_steps = max_steps if max_steps is not None else vision_steps
        self.max_heals = max_heals
        self.max_finds = max_finds
        self.heals = 0
        self.finds = 0
        self.last_found_selector: str | None = None
        self._sleep = sleep if sleep is not None else time.sleep

    def _log(self, event: str, **fields: Any) -> None:
        if self.audit:
            try:
                self.audit.log(event, **fields)
            except Exception:  # noqa: BLE001 - logging must never break a run
                pass

    def collect(self, page: Any) -> list[dict[str, Any]]:
        """The visible interactive elements of ``page``, numbered and masked."""
        try:
            raw = page.evaluate(COLLECT_JS, MAX_ELEMENTS)
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return []
        elements: list[dict[str, Any]] = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or "id" not in item:
                continue
            name = mask_label(str(item.get("name", "")))
            stable = item.get("stable")
            if name == "[account]" or not isinstance(stable, str) or len(stable) > 200:
                stable = None
            elements.append({**item, "name": name, "stable": stable})
        return elements

    @staticmethod
    def _locator(page: Any, element: dict[str, Any]) -> Any:
        return page.locator(f'[data-hush-id="{int(element["id"])}"]').first

    # -- find ---------------------------------------------------------------------------------------------------
    def find(
        self,
        page: Any,
        description: str,
        *,
        app: str = "",
        kill: Any | None = None,
        editable: bool | None = None,
    ) -> Any | None:
        """Return the element that matches ``description`` (text only, no screenshot), or None.

        ``editable`` restricts the choice to text boxes (True) or to non-text controls (False).
        """
        self.last_found_selector = None
        active_kill = kill if kill is not None else self.kill
        if is_killed(active_kill) or self.finds >= self.max_finds:
            return None
        elements = self.collect(page)
        if editable is not None:
            elements = [e for e in elements if bool(e.get("editable")) is editable]
        if not elements:
            return None
        self.finds += 1
        try:
            answer = parse_answer(self.advisor(None, _find_question(description, elements)), ("pick", "none"))
        except Exception as exc:
            if is_failsafe(exc):
                raise
            self._log("dom_find_failed", app=app, target=description, reason=str(exc)[:120])
            return None
        if answer["action"] != "pick":
            self._log("dom_find_none", app=app, target=description)
            return None
        chosen = next((e for e in elements if str(e["id"]) == str(answer.get("id"))), None)
        if chosen is None or not is_safe_label(chosen["name"]):
            self._log("dom_find_refused", app=app, target=description, element=str((chosen or {}).get("name"))[:60])
            return None
        self.last_found_selector = chosen.get("stable")
        print(f'  [dom-agent] found {description} as {chosen["role"]} "{chosen["name"]}"')
        self._log("dom_find", app=app, target=description, element=chosen["name"], role=chosen["role"])
        return self._locator(page, chosen)

    # -- heal ---------------------------------------------------------------------------------------------------
    def heal(
        self,
        page: Any,
        goal: str,
        check: Callable[[], bool],
        *,
        app: str = "",
        kill: Any | None = None,
    ) -> bool:
        """Click towards ``goal`` (element list first, then screenshot). True once the goal is reached."""
        active_kill = kill if kill is not None else self.kill
        if self.heals >= self.max_heals:
            self._log("self_heal_skipped", app=app, reason="budget used up")
            return False
        self.heals += 1
        history: list[str] = []
        self._log("self_heal_start", app=app, goal=goal)
        stages = [("dom", self.dom_steps, False), ("vision", self.vision_steps, True)]
        for _stage, steps, with_screenshot in stages:
            if steps <= 0:
                continue
            if with_screenshot:
                print(f"  [self-help] Asking the model to look at a screenshot of the {app or 'page'}.")
            else:
                print(f"  [dom-agent] Could not do this directly; reading the {app or 'page'} structure.")
            result = self._run_stage(page, goal, check, history, steps, with_screenshot, app, active_kill)
            if result is not None:
                return result
        ok = bool(check())
        self._log("self_heal_ok" if ok else "self_heal_failed", app=app, reason="" if ok else "steps used up")
        return ok

    def _run_stage(
        self,
        page: Any,
        goal: str,
        check: Callable[[], bool],
        history: list[str],
        steps: int,
        with_screenshot: bool,
        app: str,
        kill: Any | None,
    ) -> bool | None:
        """Run one stage. True/False is final; None means "try the next stage"."""
        tag = "[self-help]" if with_screenshot else "[dom-agent]"
        for step in range(1, steps + 1):
            if is_killed(kill):
                return False
            if check():
                self._log("self_heal_ok", app=app, steps=len(history))
                return True
            png: bytes | None = None
            if with_screenshot:
                try:
                    png = page.screenshot(type="png")
                except Exception as exc:
                    if is_failsafe(exc):
                        raise
                    self._log("self_heal_failed", app=app, reason="no screenshot")
                    return False
            elements = [e for e in self.collect(page) if not e.get("editable")]
            try:
                answer = parse_answer(self.advisor(png, _heal_question(goal, elements, history, with_screenshot)))
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                self._log("self_heal_failed", app=app, reason=f"advisor error: {str(exc)[:120]}")
                return False

            action = answer["action"]
            if action == "done":
                self._log("self_heal_done_by_model", app=app, steps=len(history), stage="vision" if png else "dom")
                return True
            if action == "give_up":
                self._log("self_heal_gave_up", app=app, reason=str(answer.get("reason", ""))[:120])
                # Without a picture the model may simply not see enough: let the screenshot stage try.
                return None if not with_screenshot else False

            chosen = next((e for e in elements if str(e["id"]) == str(answer.get("id"))), None)
            if chosen is None or chosen.get("disabled") or not is_safe_label(chosen["name"]):
                self._log("self_heal_refused", app=app, element=str((chosen or {}).get("name", ""))[:60])
                return False
            try:
                self._locator(page, chosen).click()
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                self._log("self_heal_click_failed", app=app, error=str(exc)[:120])
                return None if not with_screenshot else False
            label = f'clicked {chosen["role"]} "{chosen["name"]}"'
            history.append(label)
            print(f"  {tag} {label}")
            self._log("self_heal_click", app=app, element=chosen["name"], role=chosen["role"], step=step)
            self._sleep(0.8)
        if check():
            self._log("self_heal_ok", app=app, steps=len(history))
            return True
        return None
