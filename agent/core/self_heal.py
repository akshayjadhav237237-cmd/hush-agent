"""Screenshot-based self-help: when a browser control cannot be found, ask the model before asking the human.

When Hush cannot find a button or menu in Claude or Gemini (the sites change their layout often), it used to stop
and ask the person to fix it. Instead it now takes a screenshot of the browser page, lists the clickable things that
are visible, and asks the vision model which one to click next. It repeats for a few steps and checks after each
click whether the goal has been reached. Only when that fails does the person get asked.

Safety and privacy:
* It only ever clicks an element from the list it was shown (by number). It never types, never follows a model-made
  selector, and never clicks anything whose name looks destructive or financial (delete, pay, sign out, ...).
* It acts on the browser page only, never on the desktop, and the number of attempts per run is capped.
* Account names and e-mail addresses in element labels are masked before anything is sent. The screenshot itself is
  a picture of the Claude/Gemini page and is sent to the model API; set ``HUSH_SELF_HEAL=0`` (or pass
  ``--no-self-heal``) to turn this off, and every attempt is written to the audit log.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

from core.killswitch import is_failsafe, is_killed

# advisor(png_bytes, question) -> the model's text answer
Advisor = Callable[[bytes, str], str]

MAX_STEPS = 4
MAX_HEALS_PER_RUN = 6
MAX_ELEMENTS = 70
_OFF_VALUES = {"0", "false", "off", "no", "disable", "disabled"}

# Never click anything whose label contains one of these, whatever the model says.
_BLOCKED = re.compile(
    r"\b(delete|remove|clear|erase|sign\s*out|log\s*out|logout|pay|purchase|buy|checkout|subscribe|upgrade|"
    r"cancel (plan|subscription)|unsubscribe|deactivate|close account|reset|revoke|block|report|share|publish)\b",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_ACCOUNT = re.compile(r"google account|account of|signed in as|profile", re.IGNORECASE)

# Collects visible, clickable things and tags each with a number the model can answer with.
_COLLECT_JS = """
(max) => {
  const sel = "button, [role=button], [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox], " +
              "[role=option], [role=tab], [role=combobox], [role=switch], a[href], [mat-menu-item]";
  const out = [];
  let n = 0;
  for (const old of document.querySelectorAll("[data-hush-id]")) old.removeAttribute("data-hush-id");
  for (const el of document.querySelectorAll(sel)) {
    if (out.length >= max) break;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
    const st = getComputedStyle(el);
    if (st.visibility === "hidden" || st.display === "none" || st.pointerEvents === "none") continue;
    const name = (el.getAttribute("aria-label") || el.innerText || el.getAttribute("title") || "")
      .replace(/\\s+/g, " ").trim().slice(0, 70);
    const role = el.getAttribute("role") || el.tagName.toLowerCase();
    el.setAttribute("data-hush-id", String(n));
    out.push({id: n, role: role, name: name, x: Math.round(r.left + r.width / 2),
              y: Math.round(r.top + r.height / 2), disabled: el.disabled === true ||
              el.getAttribute("aria-disabled") === "true"});
    n += 1;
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
    """True if an element with this label may be clicked."""
    return not _BLOCKED.search(name)


def parse_answer(text: str) -> dict[str, Any]:
    """Parse the model's answer into a dict; anything unreadable becomes ``{"action": "give_up"}``."""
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
    if action not in ("click", "done", "give_up"):
        return {"action": "give_up", "reason": "unknown action"}
    data["action"] = action
    return data


def _build_question(goal: str, elements: list[dict[str, Any]], history: list[str]) -> str:
    lines = [f'{e["id"]}: {e["role"]} "{e["name"]}"' + (" (disabled)" if e.get("disabled") else "") for e in elements]
    done_so_far = "\n".join(f"- {h}" for h in history) if history else "- nothing yet"
    return (
        "You are helping an automation that drives a web page in a browser. "
        "The screenshot shows the page as it is right now.\n"
        f"GOAL: {goal}\n\n"
        "Notes: the message box can be in the middle of the page (new chat) or docked at the bottom (existing "
        "conversation), and menus can open above or below it, so go by what you SEE, not by position. "
        "A menu item may be hidden inside a sub-menu such as 'More' or 'More tools'. "
        "An icon-only button such as '+' usually shows its purpose in its label below.\n\n"
        'Visible clickable elements (number: role "label"):\n' + "\n".join(lines) + "\n\n"
        f"Already tried:\n{done_so_far}\n\n"
        "Answer with ONE JSON object and nothing else:\n"
        '{"action": "click", "id": <number from the list>, "why": "<short reason>"}  to click one element,\n'
        '{"action": "done"}  if the screenshot already shows the goal is reached,\n'
        '{"action": "give_up", "reason": "<short reason>"}  if it cannot be reached from here '
        "(for example you need to sign in, or a CAPTCHA is showing)."
    )


def build_advisor(model_name: str, fallback_model: str | None = None) -> Advisor | None:
    """Create a vision advisor from the Gemini API key, or None if it is unavailable or switched off."""
    if not self_heal_enabled() or not os.getenv("GEMINI_API_KEY"):
        return None
    cache: dict[str, Any] = {}

    def advise(png: bytes, question: str) -> str:
        # The client is created on first use, so a run that never needs help pays nothing for this.
        from core.model_client import ModelClient
        from core.vision import png_part

        if "client" not in cache:
            cache["client"] = ModelClient(model_name, None, fallback_model=fallback_model)
        content = cache["client"].generate([png_part(png), question])
        return "".join(getattr(p, "text", "") or "" for p in (getattr(content, "parts", None) or []))

    return advise


class ScreenHelper:
    """Asks a vision model what to click when a control cannot be found."""

    def __init__(
        self,
        advisor: Advisor,
        *,
        audit: Any | None = None,
        kill: Any | None = None,
        max_steps: int = MAX_STEPS,
        max_heals: int = MAX_HEALS_PER_RUN,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.advisor = advisor
        self.audit = audit
        self.kill = kill
        self.max_steps = max_steps
        self.max_heals = max_heals
        self.heals = 0
        self._sleep = sleep if sleep is not None else time.sleep

    def _log(self, event: str, **fields: Any) -> None:
        if self.audit:
            try:
                self.audit.log(event, **fields)
            except Exception:  # noqa: BLE001 - logging must never break a run
                pass

    def _collect(self, page: Any) -> list[dict[str, Any]]:
        try:
            raw = page.evaluate(_COLLECT_JS, MAX_ELEMENTS)
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return []
        elements: list[dict[str, Any]] = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or "id" not in item:
                continue
            name = mask_label(str(item.get("name", "")))
            elements.append({**item, "name": name})
        return elements

    def heal(
        self,
        page: Any,
        goal: str,
        check: Callable[[], bool],
        *,
        app: str = "",
        kill: Any | None = None,
    ) -> bool:
        """Try to reach ``goal`` by clicking what the model suggests. True if the goal is reached."""
        active_kill = kill if kill is not None else self.kill
        if self.heals >= self.max_heals:
            self._log("self_heal_skipped", app=app, reason="budget used up")
            return False
        self.heals += 1
        history: list[str] = []
        self._log("self_heal_start", app=app, goal=goal)
        print(f"  [self-help] Could not do this directly; asking the model to look at the {app or 'page'} screenshot.")

        for step in range(1, self.max_steps + 1):
            if is_killed(active_kill):
                return False
            if check():
                self._log("self_heal_ok", app=app, steps=step - 1)
                return True
            try:
                png = page.screenshot(type="png")
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                self._log("self_heal_failed", app=app, reason="no screenshot")
                return False
            elements = self._collect(page)
            try:
                answer = parse_answer(self.advisor(png, _build_question(goal, elements, history)))
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                self._log("self_heal_failed", app=app, reason=f"advisor error: {str(exc)[:120]}")
                return False

            action = answer["action"]
            if action == "done":
                self._log("self_heal_done_by_model", app=app, steps=step - 1)
                return True
            if action == "give_up":
                self._log("self_heal_gave_up", app=app, reason=str(answer.get("reason", ""))[:120])
                return False

            chosen = next((e for e in elements if str(e["id"]) == str(answer.get("id"))), None)
            if chosen is None or chosen.get("disabled") or not is_safe_label(chosen["name"]):
                self._log("self_heal_refused", app=app, element=str((chosen or {}).get("name", ""))[:60])
                return False
            try:
                page.locator(f'[data-hush-id="{int(chosen["id"])}"]').first.click()
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                self._log("self_heal_click_failed", app=app, error=str(exc)[:120])
                return False
            label = f'clicked {chosen["role"]} "{chosen["name"]}"'
            history.append(label)
            print(f"  [self-help] {label}")
            self._log("self_heal_click", app=app, element=chosen["name"], role=chosen["role"], step=step)
            self._sleep(0.8)

        ok = bool(check())
        self._log("self_heal_ok" if ok else "self_heal_failed", app=app, reason="" if ok else "steps used up")
        return ok
