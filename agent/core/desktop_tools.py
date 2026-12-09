"""Desktop automation tools and screen interaction management."""
from __future__ import annotations

import io
import time
from typing import Any, Callable, Optional

from core.constants import SHOT_WIDTH
from core.dpi import screenshot_to_screen
from core.killswitch import (
    check_failsafe,
    interruptible_sleep,
    is_failsafe,
    is_killed,
    resolve_live_pyautogui,
)
from core.types import ToolFunc

MAX_READ_CLIPBOARD_CHARS: int = 4000
MAX_PASTE_TEXT_CHARS: int = 2000
MAX_WAIT_SECONDS: int = 120


def check_safety_policy(text: str) -> Optional[str]:
    """Check text against human escalation guardrail; return rejection if escalation required (I-007)."""
    from core.prompts import requires_human_escalation

    if requires_human_escalation(text):
        return (
            "BLOCKED: Action involves login, credentials, or destructive behavior. "
            "Operator intervention required: call notify_human."
        )
    return None


def request_escalation_approval(
    text: str,
    *,
    target: str,
    ask_human: Optional[Callable[[str], str]] = None,
    kill: Optional[Any] = None,
    audit: Optional[Any] = None,
    pyautogui_mod: Optional[Any] = None,
) -> tuple[bool, Optional[str]]:
    """Enforce human escalation policy before sending text to an interactive target.

    Returns ``(True, None)`` when no trigger matches or when the operator explicitly
    approves via ``ask_human``; otherwise returns ``(False, message)`` on block or
    kill-switch abort. Any ``FailSafeException`` raised by ``check_failsafe`` propagates.
    """
    from core.prompts import requires_human_escalation

    if not requires_human_escalation(text):
        return True, None

    check_failsafe(pyautogui_mod)
    if is_killed(kill):
        if audit:
            audit.log("escalation_aborted_kill", target=target, stage="pre_ask")
        return False, f"Aborted {target} (kill switch triggered)."

    blocked_msg = check_safety_policy(text) or (
        "BLOCKED: Action involves login, credentials, or destructive behavior. "
        "Operator intervention required: call notify_human."
    )
    if ask_human is None:
        if audit:
            audit.log("escalation_blocked", target=target, reason="no_ask_human")
        return False, blocked_msg

    from core.audit import redact

    preview = redact(text.strip().replace("\n", " "), limit=120)
    if audit:
        audit.log("escalation_prompted", target=target, preview=preview)
    reply = ask_human(
        f"Escalation policy triggered before sending to {target} ({preview}). "
        "Approve proceeding? (yes/no)"
    )

    from core.notify import is_aborted_reply

    check_failsafe(pyautogui_mod)
    if is_killed(kill) or is_aborted_reply(reply):
        if audit:
            audit.log("escalation_aborted_kill", target=target, stage="post_ask")
        return False, f"Aborted {target} (kill switch triggered)."

    raw = str(reply or "").strip()
    prefix = "Human replied:"
    if raw.lower().startswith(prefix.lower()):
        raw = raw[len(prefix):].strip()
    if raw.lower() in {"y", "yes", "approve", "approved", "allow", "proceed"}:
        if audit:
            audit.log("escalation_approved", target=target)
        return True, None

    if audit:
        audit.log("escalation_blocked", target=target, reason="declined")
    return False, blocked_msg


class DesktopTools:
    """Desktop interaction implementation using GUI automation tools."""

    def __init__(
        self,
        pyautogui: Optional[Any] = None,
        pyperclip: Optional[Any] = None,
        gw: Optional[Any] = None,
        webbrowser: Optional[Any] = None,
        sleep: Callable[[float], None] = time.sleep,
        kill: Optional[Any] = None,
        enforce_escalation: bool = False,
        dpi_scale: float = 1.0,
        offset_x: int = 0,
        offset_y: int = 0,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        """Initialize desktop tools with optional injected dependencies."""
        self._pyautogui_disabled = pyautogui is False
        self._pyautogui_injected = pyautogui is not None and pyautogui is not False
        if pyautogui is False:
            pyautogui = None
        elif pyautogui is None:
            try:
                import pyautogui as _pyautogui

                _pyautogui.FAILSAFE = True
                _pyautogui.PAUSE = 0.4
                pyautogui = _pyautogui
            except Exception:
                pyautogui = None

        if pyperclip is None:
            try:
                import pyperclip as _pyperclip

                pyperclip = _pyperclip
            except Exception:
                pyperclip = None

        if gw is None:
            try:
                import pygetwindow as _gw

                gw = _gw
            except Exception:
                gw = None

        if webbrowser is None:
            try:
                import webbrowser as _webbrowser

                webbrowser = _webbrowser
            except Exception:
                webbrowser = None

        self.pyautogui = pyautogui
        self.pyperclip = pyperclip
        self.gw = gw
        self.webbrowser = webbrowser
        self.sleep = sleep
        self.clock = clock
        self.kill = kill
        self.enforce_escalation = enforce_escalation
        self._scale: float = 1.0
        self._dpi_scale: float = dpi_scale
        self._offset_x: int = offset_x
        self._offset_y: int = offset_y
        self._screen_size: Optional[tuple[int, int]] = None
        self._shot_size: Optional[tuple[int, int]] = None
        self.last_paste_meta: Optional[dict[str, Any]] = None
        self.last_pasted_text: Optional[str] = None
        self.pending_reply_wait: bool = False

    def clipboard_full(self) -> str:
        """Return complete unfiltered clipboard content."""
        if self.pyperclip is None:
            return ""
        text = self.pyperclip.paste()
        return text if text is not None else ""

    def paste_any(self, text: str, press_enter: bool = False) -> str:
        """Paste any string regardless of size via clipboard and verify clipboard content."""
        self.last_pasted_text = text
        clipboard_len: Optional[int] = None
        verified: Optional[bool] = None
        if self.pyperclip is not None:
            self.pyperclip.copy(text)
            try:
                clip_back = self.pyperclip.paste()
            except Exception:
                clip_back = None
            if isinstance(clip_back, str):
                clipboard_len = len(clip_back)
                verified = clip_back == text
        if self.pyautogui is None:
            self.last_paste_meta = {
                "sent_len": len(text),
                "clipboard_len": clipboard_len,
                "verified": verified,
            }
            return "pyautogui unavailable."
        if verified is False:
            self.last_paste_meta = {
                "sent_len": len(text),
                "clipboard_len": clipboard_len,
                "verified": False,
            }
            return (
                f"WARNING: Paste verification mismatch (sent {len(text)} chars, "
                f"clipboard has {clipboard_len} chars)."
            )
        self.pyautogui.hotkey("ctrl", "v")
        _, aborted = self._sleep_chunked(0.5)
        if aborted:
            self.last_paste_meta = {
                "sent_len": len(text),
                "clipboard_len": clipboard_len,
                "verified": False,
            }
            return f"Aborted pasting {len(text)} characters (kill switch triggered)."
        if press_enter:
            self.pyautogui.press("enter")
            self.pending_reply_wait = True
        self.last_paste_meta = {
            "sent_len": len(text),
            "clipboard_len": clipboard_len if clipboard_len is not None else len(text),
            "verified": True if verified is None else verified,
        }
        return f"Pasted {len(text)} characters" + (" and pressed Enter." if press_enter else ".")

    def screenshot_png(self) -> bytes:
        """Capture display, scale to SHOT_WIDTH, and return PNG bytes."""
        if self.pyautogui is None:
            raise RuntimeError("pyautogui is not available")
        img = self.pyautogui.screenshot()
        w, h = img.size
        self._scale = w / SHOT_WIDTH
        new_h = int(h / self._scale)
        self._screen_size = (w, h)
        self._shot_size = (SHOT_WIDTH, new_h)
        resized = img.resize((SHOT_WIDTH, new_h))
        buf = io.BytesIO()
        resized.save(buf, format="PNG")
        return buf.getvalue()

    def _active_pyautogui(self) -> Optional[Any]:
        """Return active pyautogui for wait-loop corner-slam checks."""
        return resolve_live_pyautogui(
            self.pyautogui,
            injected=self._pyautogui_injected,
            disabled=self._pyautogui_disabled or self.pyautogui is None,
        )

    def _sleep_chunked(
        self,
        seconds: float,
        *,
        kill: Optional[Any] = None,
        chunk_seconds: float = 0.5,
    ) -> tuple[float, bool]:
        """Sleep in <= 1.0s chunks via injected sleep/clock with kill and failsafe checks."""
        active_kill = kill if kill is not None else self.kill
        return interruptible_sleep(
            seconds,
            kill=active_kill,
            sleep=self.sleep,
            clock=self.clock,
            chunk_seconds=chunk_seconds,
            pyautogui=self._active_pyautogui(),
        )

    def open_app(self, name: str) -> str:
        """Open an application via the Windows Start menu."""
        if self.pyautogui is None:
            return "pyautogui unavailable."
        self.pyautogui.press("win")
        _, aborted = self._sleep_chunked(0.8)
        if aborted:
            return f"Aborted opening '{name}' (kill switch triggered)."
        self.pyautogui.write(name, interval=0.03)
        _, aborted = self._sleep_chunked(1.2)
        if aborted:
            return f"Aborted opening '{name}' (kill switch triggered)."
        self.pyautogui.press("enter")
        _, aborted = self._sleep_chunked(5.0)
        if aborted:
            return f"Aborted opening '{name}' (kill switch triggered)."
        return f"Tried to open '{name}' via the Start menu. Take a screenshot to verify."

    def open_url(self, url: str) -> str:
        """Open a URL in the default browser."""
        if self.webbrowser is not None:
            self.webbrowser.open(url)
        _, aborted = self._sleep_chunked(4.0)
        if aborted:
            return f"Aborted opening {url} (kill switch triggered)."
        return f"Opened {url} in the default browser."

    def focus_window(self, title_contains: str) -> str:
        """Focus a window containing the given title substring."""
        if self.gw is None:
            return "pygetwindow unavailable; use alt+tab via press_keys."
        wins = self.gw.getWindowsWithTitle(title_contains)
        if not wins:
            return f"No window containing '{title_contains}'."
        try:
            w = wins[0]
            if getattr(w, "isMinimized", False):
                w.restore()
            w.activate()
            self._sleep_chunked(0.8)
            return f"Focused window: {getattr(w, 'title', title_contains)}"
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return f"Could not focus window: {exc}"

    def paste_text(self, text: str, press_enter: bool = False) -> str:
        """Paste text within limit or reject if too long or requires escalation."""
        if self.enforce_escalation:
            blocked = check_safety_policy(text)
            if blocked:
                return blocked
        if len(text) > MAX_PASTE_TEXT_CHARS:
            return "Too long: use paste_artifact"
        return self.paste_any(text, press_enter=press_enter)

    def press_keys(self, keys: str) -> str:
        """Press keyboard shortcut keys combination."""
        if self.pyautogui is None:
            return "pyautogui unavailable."
        parts = [k.strip() for k in keys.split("+")]
        self.pyautogui.hotkey(*parts)
        return f"Pressed {keys}"

    def _to_screen_coords(self, x: int | float, y: int | float) -> tuple[int, int]:
        """Convert screenshot-space coordinates to physical screen coordinates."""
        if (
            self._screen_size is not None
            and self._shot_size is not None
            and self._scale == self._screen_size[0] / self._shot_size[0]
        ):
            return screenshot_to_screen(
                x,
                y,
                dpi_scale=self._dpi_scale,
                screenshot_width=self._shot_size[0],
                screenshot_height=self._shot_size[1],
                screen_width=self._screen_size[0],
                screen_height=self._screen_size[1],
                offset_x=self._offset_x,
                offset_y=self._offset_y,
            )
        return screenshot_to_screen(
            x,
            y,
            scale=self._scale,
            dpi_scale=self._dpi_scale,
            offset_x=self._offset_x,
            offset_y=self._offset_y,
        )

    def click(self, x: int, y: int) -> str:
        """Click at scaled coordinates."""
        if self.pyautogui is None:
            return "pyautogui unavailable."
        scaled_x, scaled_y = self._to_screen_coords(x, y)
        self.pyautogui.click(scaled_x, scaled_y)
        return f"Clicked ({x},{y})"

    def click_physical(self, x: int, y: int) -> str:
        """Click at raw screen pixels (no screenshot scaling), e.g. calibrated coordinates."""
        if self.pyautogui is None:
            return "pyautogui unavailable."
        self.pyautogui.click(int(x), int(y))
        return f"Clicked physical ({x},{y})"

    def scroll(self, amount: int) -> str:
        """Scroll mouse wheel by specified amount."""
        if self.pyautogui is None:
            return "pyautogui unavailable."
        self.pyautogui.scroll(amount)
        return f"Scrolled {amount}"

    def read_clipboard(self) -> str:
        """Return clipboard content truncated to MAX_READ_CLIPBOARD_CHARS."""
        return self.clipboard_full()[:MAX_READ_CLIPBOARD_CHARS]

    def wait(self, seconds: int, kill: Optional[Any] = None) -> str:
        """Sleep for specified seconds capped at MAX_WAIT_SECONDS in responsive chunks (A-008)."""
        duration = max(0, min(int(seconds), MAX_WAIT_SECONDS))
        elapsed, _ = self._sleep_chunked(duration, kill=kill, chunk_seconds=0.5)
        self.pending_reply_wait = False
        return f"Waited {int(elapsed)}s"

    def funcs(self) -> dict[str, ToolFunc]:
        """Return dictionary of exposed desktop tool functions."""
        return {
            "open_app": self.open_app,
            "open_url": self.open_url,
            "focus_window": self.focus_window,
            "paste_text": self.paste_text,
            "press_keys": self.press_keys,
            "click": self.click,
            "scroll": self.scroll,
            "read_clipboard": self.read_clipboard,
            "wait": self.wait,
        }
