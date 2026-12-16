"""Chrome profile account switcher with safety constraints and rate limits."""

import os
import subprocess
import time
from collections.abc import Callable
from typing import Any

CAUTION_NOTICE: str = (
    "Switching between accounts to work around usage limits may violate the terms of "
    "the services involved and could get those accounts restricted. Use only your own "
    "accounts. Hush never stores or types passwords."
)
CONFIRM_PHRASE: str = "I UNDERSTAND"
MAX_SWITCHES: int = 2
COOLDOWN_SECONDS: float = 120.0


def parse_profiles(env_value: str | None = None) -> list[str]:
    """Parse comma-separated profile names, ignoring empty values."""
    if env_value is None:
        env_value = os.getenv("HUSH_CHROME_PROFILES")
    if not env_value:
        return []
    return [p.strip() for p in env_value.split(",") if p.strip()]


def find_chrome(chrome_path: str | None = None, browser: str | None = None) -> str | None:
    """Locate the configured browser executable via core.browsers."""
    from core.browsers import BrowserError, resolve_browser

    if chrome_path and os.path.exists(chrome_path):
        return chrome_path
    try:
        return resolve_browser(browser, require_exe=False).exe_path
    except BrowserError:
        return None


class AccountSwitcher:
    """Manages switching between Chromium browser profiles with rate limits and terms confirmation."""

    def __init__(
        self,
        profiles: list[str],
        chrome_path: str | None = None,
        popen: Callable[..., Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
        audit: Any | None = None,
        clear_clipboard: Callable[[], None] | None = None,
        browser: str | None = None,
    ) -> None:
        self.profiles: list[str] = list(profiles)
        self.chrome_path: str | None = chrome_path
        self.browser: str | None = browser
        self.popen: Callable[..., Any] = popen or subprocess.Popen
        self.clock: Callable[[], float] = clock
        self.audit: Any | None = audit
        self.clear_clipboard: Callable[[], None] | None = clear_clipboard
        self.current_idx: int = 0
        self.switch_count: int = 0
        self.last_switch_time: float = 0.0
        self.confirmed: bool = False

    def confirm(
        self,
        input_fn: Callable[[], str] | None = None,
        accepted_flag: bool = False,
    ) -> bool:
        """Confirm user understanding of account switching terms."""
        print(CAUTION_NOTICE)
        if accepted_flag:
            self.confirmed = True
            if self.audit:
                self.audit.log("switch_terms_accepted", accepted_by="flag")
            return True
        actual_input = input_fn if input_fn is not None else input
        print(f"Type '{CONFIRM_PHRASE}' to enable account switching: ")
        ans = actual_input().strip()
        if ans == CONFIRM_PHRASE:
            self.confirmed = True
            if self.audit:
                self.audit.log("switch_terms_accepted", accepted_by="input")
            return True
        return False

    def can_switch(self) -> tuple[bool, str]:
        """Check whether switching profiles is currently allowed."""
        if not self.confirmed:
            return False, "Terms not confirmed. Must type 'I UNDERSTAND' to proceed."
        if len(self.profiles) < 2:
            return False, "Account switching requires at least 2 Chrome profiles."
        if self.switch_count >= MAX_SWITCHES:
            return False, f"Maximum profile switches reached ({MAX_SWITCHES}). Notify the human."
        elapsed = self.clock() - self.last_switch_time
        if elapsed < COOLDOWN_SECONDS and self.switch_count > 0:
            rem = int(COOLDOWN_SECONDS - elapsed)
            return False, f"Cooldown active: wait {rem} seconds before switching again."
        return True, "Ready"

    def switch(self, app: str) -> str:
        """Switch to the next Chrome profile for the given application."""
        app_low = app.lower()
        if "antigravity" in app_low:
            return "Account switching is not supported for Antigravity; notify the human."
        if app_low not in ("claude", "gemini"):
            return f"Account switching unsupported for '{app}'. Supported: claude, gemini."
        ok, reason = self.can_switch()
        if not ok:
            return f"Cannot switch profile: {reason}"
        next_idx = (self.current_idx + 1) % len(self.profiles)
        next_profile = self.profiles[next_idx]
        url = "https://claude.ai/new" if app_low == "claude" else "https://gemini.google.com/app"
        exe = find_chrome(self.chrome_path) if self.browser is None else find_chrome(self.chrome_path, browser=self.browser)
        if not exe:
            from core.browsers import BROWSER_DISPLAY_NAMES, BrowserError, resolve_browser

            try:
                bname = resolve_browser(self.browser, require_exe=False).name
            except BrowserError:
                bname = "chrome"
            if bname == "chrome":
                return "Chrome executable not found. Configure CHROME_PATH."
            return f"{BROWSER_DISPLAY_NAMES.get(bname, bname)} executable not found. Configure HUSH_BROWSER_PATH."
        # Clear clipboard to prevent credential carryover across profiles (I-010)
        if self.clear_clipboard is not None:
            self.clear_clipboard()
        else:
            try:
                import pyperclip

                pyperclip.copy("")
            except Exception:
                pass
        self.popen([exe, f"--profile-directory={next_profile}", url])
        self.current_idx = next_idx
        self.switch_count += 1
        self.last_switch_time = self.clock()
        if self.audit:
            self.audit.log(
                "account_switched",
                app=app_low,
                profile=next_profile,
                switch_number=self.switch_count,
            )
        return (
            f"Switched {app} to profile '{next_profile}'. "
            "Take a screenshot to verify. If a login page or error shows, call notify_human."
        )
