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


def login_marker_path(profile_dir: str | None = None, browser: str | None = None) -> str:
    if profile_dir:
        base_dir = profile_dir
    else:
        from core.browsers import BrowserError, resolve_browser

        try:
            base_dir = resolve_browser(browser, require_exe=False).profile_dir
        except BrowserError:
            from core.browser_driver import DEFAULT_PROFILE_DIR

            base_dir = DEFAULT_PROFILE_DIR
    return os.path.join(base_dir, "hush-login.json")


def record_login(
    profile_dir: str | None = None,
    *,
    source: str = "manual",
    browser: str | None = None,
    source_profile: str | None = None,
) -> None:
    """Remember that the user finished sign-in or profile import locally."""
    path = login_marker_path(profile_dir, browser=browser)
    payload: dict[str, Any] = {"time": time.time(), "apps": ["claude", "gemini"], "source": source}
    if browser:
        payload["browser"] = browser
    if source_profile:
        payload["source_profile"] = source_profile
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except OSError:
        pass


def _login_check(profile_dir: str | None) -> Check:
    path = login_marker_path(profile_dir)
    try:
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        when = float(meta.get("time", 0))
        source = str(meta.get("source", "manual") or "manual")
        src_folder = str(meta.get("source_profile", "") or "")
        age_days = max(0, int((time.time() - when) / 86400))
        stamp = time.strftime("%d %b %Y", time.localtime(when))
        if source == "import":
            folder_note = f" from '{src_folder}'" if src_folder else ""
            note = f"Imported{folder_note} on {stamp} (stays on this computer). Run --selftest claude / gemini to confirm."
            return Check("login", "Signed in to Claude and Gemini", PASS, note, "", "login")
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
            "Press the button, then sign in to both sites (or import an existing browser login in Settings).",
            "login",
        )


def collect(
    secrets: dict[str, str] | None = None,
    profile_dir: str | None = None,
    engine: str = "desktop",
    *,
    browser: str | None = None,
    browser_path: str | None = None,
    provider: str = "gemma",
) -> list[Check]:
    """Run every quick readiness check."""
    from core.antigravity_driver import find_antigravity_exe
    from core.browsers import BrowserError, resolve_browser
    from core.desktop_session import get_desktop_session
    from core.graphify_locator import find_graphify

    secrets = secrets or {}
    checks: list[Check] = []

    if provider.strip().lower() == "openai":
        has_key = bool(secrets.get("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY"))
        checks.append(
            Check(
                "api_key",
                "OpenAI API key",
                PASS if has_key else FAIL,
                "Set." if has_key else "Missing.",
                "" if has_key else "Set OPENAI_API_KEY in your environment (or switch back to --provider gemma).",
            )
        )
    else:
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
    resolved_profile = profile_dir
    try:
        binfo = resolve_browser(browser, exe_path=browser_path, require_exe=False)
        browser_title = binfo.display_name
        browser_exe = binfo.exe_path
        if resolved_profile is None:
            resolved_profile = binfo.profile_dir
        auto_note = f"auto -> {binfo.display_name}" if binfo.auto_selected else binfo.name
        browser_detail = f"{browser_exe} ({auto_note}; profile: {resolved_profile})" if browser_exe else "Not found."
        browser_fix = "" if browser_exe else f"Install {browser_title} or set its executable path in Settings."
    except BrowserError as exc:
        browser_title = "Browser"
        browser_exe = None
        browser_detail = str(exc)
        browser_fix = "Choose chrome, brave, edge, chromium, or auto."
    checks.append(
        Check(
            "chrome",
            browser_title,
            PASS if browser_exe else FAIL,
            browser_detail,
            browser_fix,
        )
    )
    checks.append(_login_check(resolved_profile))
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
