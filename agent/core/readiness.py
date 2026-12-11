"""Setup readiness: what is ready, what is missing, and how to fix it (for the dashboard Setup tab).

Every check is quick, never opens a window and never prompts, so it is safe to call whenever the
dashboard asks. Network calls (the model test) are separate and run only on request.
"""

from __future__ import annotations

import importlib.util
import json
import os
import time
from dataclasses import asdict, dataclass
from typing import Any

PASS, FAIL, WARN = "pass", "fail", "warn"


@dataclass
class Check:
    id: str
    title: str
    status: str
    detail: str = ""
    fix: str = ""
    action: str = ""  # a dashboard button this check offers, e.g. "login" or "test_model"
    required: bool = True


def login_marker_path(profile_dir: str | None = None) -> str:
    from core.browser_driver import DEFAULT_PROFILE_DIR

    return os.path.join(profile_dir or DEFAULT_PROFILE_DIR, "hush-login.json")


def record_login(profile_dir: str | None = None) -> None:
    """Remember that the user finished the one-time sign-in (written by ``--login``)."""
    path = login_marker_path(profile_dir)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"time": time.time(), "apps": ["claude", "gemini"]}, f)
    except OSError:
        pass


def _login_check(profile_dir: str | None) -> Check:
    path = login_marker_path(profile_dir)
    try:
        with open(path, encoding="utf-8") as f:
            when = float(json.load(f).get("time", 0))
        age_days = max(0, int((time.time() - when) / 86400))
        stamp = time.strftime("%d %b %Y", time.localtime(when))
        note = f"Signed in on {stamp}" + (f" ({age_days} days ago)" if age_days else " (today)")
        if age_days > 30:
            return Check(
                "login",
                "Signed in to Claude and Gemini",
                WARN,
                note + ". Logins can expire.",
                "Sign in again if a run says you are logged out.",
                "login",
            )
        return Check("login", "Signed in to Claude and Gemini", PASS, note, "", "login")
    except (OSError, ValueError, TypeError):
        return Check(
            "login",
            "Signed in to Claude and Gemini",
            FAIL,
            "Not done yet.",
            "Press the button, then sign in to both sites in the window that opens.",
            "login",
        )


def collect(
    secrets: dict[str, str] | None = None, profile_dir: str | None = None, engine: str = "desktop"
) -> list[Check]:
    """Run every quick readiness check."""
    from core.antigravity_driver import find_antigravity_exe
    from core.browser_driver import find_chrome_binary
    from core.desktop_session import get_desktop_session
    from core.graphify_locator import find_graphify

    secrets = secrets or {}
    checks: list[Check] = []

    has_key = bool(secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY"))
    checks.append(
        Check(
            "api_key",
            "Gemini API key",
            PASS if has_key else FAIL,
            "Set." if has_key else "Missing.",
            "" if has_key else "Paste your key in Settings (free at aistudio.google.com).",
            "test_model" if has_key else "",
        )
    )
    have_pw = importlib.util.find_spec("playwright") is not None
    checks.append(
        Check(
            "playwright",
            "Browser automation library (Playwright)",
            PASS if have_pw else FAIL,
            "Installed." if have_pw else "Not installed.",
            "" if have_pw else "Run: pip install -r requirements.txt",
        )
    )
    chrome = find_chrome_binary()
    checks.append(
        Check(
            "chrome",
            "Google Chrome",
            PASS if chrome else FAIL,
            chrome or "Not found.",
            "" if chrome else "Install Google Chrome from google.com/chrome.",
        )
    )
    checks.append(_login_check(profile_dir))
    ag = find_antigravity_exe()
    checks.append(
        Check(
            "antigravity",
            "Antigravity (the coding agent)",
            PASS if ag else FAIL,
            ag or "Not found.",
            "" if ag else "Install Antigravity, or add it to PATH.",
        )
    )
    gr = find_graphify()
    checks.append(
        Check(
            "graphify",
            "Graphify (code map)",
            PASS if gr else WARN,
            gr or "Not found. Hush still works, but cannot check its own progress as well.",
            "" if gr else "Run: uv tool install graphifyy",
            required=False,
        )
    )
    try:
        session = get_desktop_session()
        ok = session.interactive
        detail = session.detail
    except Exception as exc:  # never let a diagnostic break the page
        ok, detail = False, f"Could not tell: {exc}"
    checks.append(
        Check(
            "desktop",
            "Running on your normal desktop",
            PASS if ok else WARN,
            detail,
            "" if ok else "Real runs need the regular logged-in Windows desktop (not a remote or service session).",
            required=False,
        )
    )
    if engine == "api":
        # The API engine needs only a model key. The desktop tools are not used, so they cannot block a run.
        for c in checks:
            if c.id not in ("api_key", "playwright"):
                c.required = False
                if c.status == FAIL:
                    c.status = WARN
                    c.detail = (c.detail + " Not needed in API mode.").strip()
        for c in checks:
            if c.id == "playwright":
                c.required = False
    return checks


def summarize(checks: list[Check]) -> dict[str, Any]:
    """Counts and a one-line verdict for the dashboard header."""
    required = [c for c in checks if c.required]
    ready = sum(c.status == PASS for c in required)
    missing = [c.title for c in required if c.status == FAIL]
    return {
        "ready": not missing,
        "passed": ready,
        "total": len(required),
        "missing": missing,
        "checks": [asdict(c) for c in checks],
    }
