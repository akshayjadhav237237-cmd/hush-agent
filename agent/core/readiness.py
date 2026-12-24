"""Setup readiness: what is ready, what is missing, and how to fix it (for the dashboard Setup tab).

Every check is quick, never opens a window and never prompts, so it is safe to call whenever the
dashboard asks. Network calls (the model test) are separate and run only on request.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any

PASS, FAIL, WARN = "pass", "fail", "warn"
MIN_PYTHON = (3, 10)


@dataclass
class Check:
    id: str
    title: str
    status: str
    detail: str = ""
    fix: str = ""
    action: str = ""  # a dashboard button this check offers, e.g. "login" or "test_model"
    required: bool = True
    why: str = ""  # why this check matters
    command: str = ""  # exact copyable command to fix it, when applicable


def api_keys_present(secrets: dict[str, str] | None = None) -> dict[str, bool]:
    """Return boolean presence flags for supported API keys (never key values)."""
    src = secrets or {}
    return {
        "GEMINI_API_KEY": bool(src.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")),
        "OPENAI_API_KEY": bool(src.get("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")),
    }


def _python_check(version_info: tuple[int, ...] | None = None) -> Check:
    vi = version_info if version_info is not None else tuple(sys.version_info[:3])
    version_str = ".".join(str(p) for p in vi[:3])
    in_venv = sys.prefix != sys.base_prefix or bool(os.getenv("VIRTUAL_ENV"))
    env_label = "virtual environment" if in_venv else "system Python"
    if tuple(vi[:2]) >= MIN_PYTHON:
        return Check(
            "python",
            "Python environment",
            PASS,
            f"Python {version_str} ({env_label}).",
        )
    return Check(
        "python",
        "Python environment",
        FAIL,
        f"Python {version_str} ({env_label}) is older than 3.10.",
        "Install Python 3.10 or newer, recreate the virtual environment, and restart the server.",
        why="Hush requires Python 3.10+ syntax and packages.",
        command="python3 -m venv .venv",
    )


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
                why="An expired browser session stops Claude or Gemini mid-run.",
            )
        return Check("login", "Signed in to Claude and Gemini", PASS, note, "", "login")
    except (OSError, ValueError, TypeError):
        return Check(
            "login",
            "Signed in to Claude and Gemini",
            FAIL,
            "Not signed in to Claude and Gemini yet.",
            "Press Open sign-in window and sign in to both sites, or import an existing browser login in Settings.",
            "login",
            why="Desktop runs send prompts through your logged-in Claude and Gemini browser tabs.",
        )


def collect(
    secrets: dict[str, str] | None = None,
    profile_dir: str | None = None,
    engine: str = "desktop",
    *,
    browser: str | None = None,
    browser_path: str | None = None,
) -> list[Check]:
    """Run every quick readiness check."""
    from core.antigravity_driver import find_antigravity_exe
    from core.browsers import BrowserError, resolve_browser
    from core.desktop_session import get_desktop_session
    from core.graphify_locator import find_graphify

    keys = api_keys_present(secrets)
    has_key = keys["GEMINI_API_KEY"]
    has_openai = keys["OPENAI_API_KEY"]
    checks: list[Check] = [_python_check()]

    if has_key:
        key_detail = "GEMINI_API_KEY is set." + (" OPENAI_API_KEY is also set." if has_openai else "")
    else:
        key_detail = "GEMINI_API_KEY is missing." + (" (OPENAI_API_KEY is set.)" if has_openai else "")
    checks.append(
        Check(
            "api_key",
            "Gemini API key",
            PASS if has_key else FAIL,
            key_detail,
            "" if has_key else "Paste your key in Settings (free at aistudio.google.com) and save.",
            "test_model" if has_key else "",
            why="" if has_key else "Hush needs a Gemini API key to plan steps, inspect screenshots, and run API mode.",
            command="" if has_key else "export GEMINI_API_KEY=<your-key>",
        )
    )
    have_pw = importlib.util.find_spec("playwright") is not None
    checks.append(
        Check(
            "playwright",
            "Browser automation library (Playwright)",
            PASS if have_pw else FAIL,
            "Installed." if have_pw else "Playwright is not installed.",
            "" if have_pw else "Install the Python dependencies, then restart the server.",
            why="" if have_pw else "Desktop runs use Playwright to drive Claude and Gemini in your browser.",
            command="" if have_pw else "pip install -r agent/requirements.txt",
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
        browser_detail = (
            f"{browser_exe} ({auto_note}; profile: {resolved_profile})"
            if browser_exe
            else f"{browser_title} executable was not found."
        )
        browser_fix = "" if browser_exe else f"Install {browser_title} or set its executable path in Settings."
        browser_why = "" if browser_exe else "Desktop runs need a Chromium-based browser for Claude and Gemini."
    except BrowserError as exc:
        browser_title = "Browser"
        browser_exe = None
        browser_detail = str(exc)
        browser_fix = "Choose chrome, brave, edge, chromium, or auto in Settings."
        browser_why = "Desktop runs need a valid browser selection to open Claude and Gemini."
    checks.append(
        Check(
            "chrome",
            browser_title,
            PASS if browser_exe else FAIL,
            browser_detail,
            browser_fix,
            why=browser_why,
        )
    )
    checks.append(_login_check(resolved_profile))
    ag = find_antigravity_exe()
    checks.append(
        Check(
            "antigravity",
            "Antigravity (the coding agent)",
            PASS if ag else FAIL,
            ag or "Antigravity executable was not found.",
            "" if ag else "Install Antigravity or add it to PATH, then check again.",
            why="" if ag else "Desktop runs hand plans to Antigravity to write and edit project files.",
        )
    )
    gr = find_graphify()
    checks.append(
        Check(
            "graphify",
            "Graphify (code map)",
            PASS if gr else WARN,
            gr or "Graphify is not installed.",
            "" if gr else "Install Graphify with uv, then check again.",
            required=False,
            why="" if gr else "Optional code map that helps Hush track project structure during a run.",
            command="" if gr else "uv tool install graphifyy",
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
            "" if ok else "Run Hush from your regular logged-in desktop session, not a remote or service session.",
            required=False,
            why="" if ok else "Desktop runs control real windows and need an interactive display.",
        )
    )
    if engine == "api":
        # The API engine needs only a model key. The other checks are not used, so they cannot block a run.
        for c in checks:
            if c.id != "api_key":
                c.required = False
                if c.status == FAIL:
                    c.status = WARN
                    c.detail = (c.detail + " Not needed in API mode.").strip()
    return checks


def summarize(checks: list[Check], *, api_keys: dict[str, bool] | None = None) -> dict[str, Any]:
    """Counts and a one-line verdict for the dashboard header."""
    required = [c for c in checks if c.required]
    ready = sum(c.status == PASS for c in required)
    missing = [c.title for c in required if c.status == FAIL]
    payload: dict[str, Any] = {
        "ready": not missing,
        "passed": ready,
        "total": len(required),
        "missing": missing,
        "checks": [asdict(c) for c in checks],
    }
    if api_keys is not None:
        payload["api_keys"] = {str(k): bool(v) for k, v in api_keys.items()}
    return payload

