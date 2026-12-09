"""Step-by-step capability self-test for real-desktop runs (``orchestrator.py --selftest``).

Run one stage at a time so a failure points at exactly one thing:

    basic        display scaling, clipboard, screenshot, installed tools, API key
    model        Gemma/Gemini text, tool-call and image understanding
    chrome       launch the dedicated Chrome and connect over CDP
    claude       log in, send a prompt, read the reply
    gemini       log in, send a prompt, read the reply
    antigravity  open a scratch folder, send a prompt, see a file appear
    all          everything above, in order
"""
from __future__ import annotations

import datetime
import inspect
import io
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

from core.audit import redact
from core.constants import (
    AGENT_DIR,
    DEFAULT_MODEL,
    EXIT_FAILSAFE,
    EXIT_KILL,
    FALLBACK_MODEL,
    get_configured_model,
    get_configured_provider,
    get_fallback_model,
)
from core.desktop_session import get_desktop_session, non_interactive_desktop_hint
from core.gemini_probe import classify_gemini_exception, probe_gemini_model
from core.killswitch import is_failsafe, is_killed

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
STAGES = ("basic", "model", "chrome", "claude", "gemini", "antigravity")


@dataclass
class Result:
    name: str
    status: str
    detail: str = ""
    hint: str = ""
    status_code: Optional[int] = None
    classification: Optional[str] = None


def _ask(message: str) -> str:
    return input(f"\n>>> {message}\n    (press Enter when done) ")


def _call_with_kill(fn: Callable[..., Any], *args: Any, kill: Optional[Any] = None, **kwargs: Any) -> Any:
    """Invoke ``fn`` passing ``kill=kill`` only if its signature accepts ``kill``."""
    try:
        params = inspect.signature(fn).parameters
        if "kill" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return fn(*args, kill=kill, **kwargs)
    except (TypeError, ValueError):
        pass
    return fn(*args, **kwargs)


# --- basic -------------------------------------------------------------------
def check_display() -> Result:
    from core.dpi import make_dpi_aware

    status = make_dpi_aware()
    try:
        import pyautogui

        w, h = pyautogui.size()
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return Result("display", FAIL, f"pyautogui unavailable: {redact(str(exc), limit=200)}", "pip install pyautogui")
    detail = f"{status}; Python sees {w}x{h}"
    if sys.platform == "win32":
        try:
            import ctypes

            pw = ctypes.windll.user32.GetSystemMetrics(0)
            ph = ctypes.windll.user32.GetSystemMetrics(1)
            if (pw, ph) != (w, h):
                return Result("display", FAIL, f"{detail}; Windows reports {pw}x{ph}",
                              "Display scaling is still mismatched. Set Windows scaling to 100% and retry.")
            detail += f" (matches Windows {pw}x{ph})"
        except Exception:
            pass
    return Result("display", PASS, detail)


def check_clipboard() -> Result:
    try:
        import pyperclip

        probe = "hush-selftest-" + os.urandom(4).hex()
        pyperclip.copy(probe)
        ok = pyperclip.paste() == probe
        return Result("clipboard", PASS if ok else FAIL, "round trip " + ("ok" if ok else "mismatch"),
                      "" if ok else "Close clipboard managers and retry.")
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return Result("clipboard", FAIL, redact(str(exc), limit=200), "pip install pyperclip")


def diagnose_screenshot_exception(exc: BaseException) -> tuple[str, str]:
    """Return a redacted exception detail string and exception-specific fix hint."""
    raw = str(exc).strip()
    exc_name = type(exc).__name__
    raw_detail = f"{exc_name}: {raw}" if raw else exc_name
    detail = redact(raw_detail, limit=200)
    low = raw.lower()

    if isinstance(exc, ImportError):
        hint = "Install missing screenshot packages: pip install pyautogui pillow"
    elif isinstance(exc, (AttributeError, TypeError)):
        hint = (
            "Pillow/pyscreeze version mismatch. Reinstall pinned dependencies: "
            "pip install -r requirements.txt"
        )
    elif isinstance(exc, PermissionError):
        hint = (
            "Screen capture permission denied. Allow desktop/screen capture access "
            "and run from an unlocked interactive session."
        )
    elif isinstance(exc, OSError):
        if any(tok in low for tok in ("screen grab failed", "grabscreen", "display", "xcb", "xlib")):
            hint = (
                "No active interactive desktop session (locked screen, UAC prompt, "
                "disconnected RDP, or isolated sandbox session). Run from an unlocked "
                "local Windows desktop."
            )
        else:
            hint = (
                "Desktop screen capture OS error; ensure an unlocked interactive "
                "display session is active."
            )
    elif isinstance(exc, RuntimeError) and "pyautogui" in low:
        hint = (
            "Install pyautogui and Pillow (pip install -r requirements.txt) and "
            "run in an active desktop session."
        )
    else:
        hint = (
            "Screen capture failed unexpectedly; inspect the error above and run "
            "from an unlocked local desktop."
        )
    return detail, redact(hint, limit=200)


def check_screenshot(kill: Optional[Any] = None) -> Result:
    if is_killed(kill):
        return Result("screenshot", FAIL, "aborted by kill switch")
    try:
        from core.desktop_tools import DesktopTools
        from core.dpi import make_dpi_aware

        make_dpi_aware()
        png = _call_with_kill(DesktopTools, kill=kill).screenshot_png()
        from PIL import Image

        img = Image.open(io.BytesIO(png)).convert("L")
        lo, hi = img.getextrema()
        if hi - lo < 5:
            return Result("screenshot", FAIL, "image is a flat colour", "Screen may be locked or capture blocked.")
        return Result("screenshot", PASS, f"{img.size[0]}x{img.size[1]} PNG captured")
    except Exception as exc:
        if is_failsafe(exc):
            raise
        detail, hint = diagnose_screenshot_exception(exc)
        return Result("screenshot", FAIL, detail, hint)


def check_tools() -> list[Result]:
    from core.antigravity_driver import find_antigravity_exe
    from core.browser_driver import find_chrome_binary

    chrome = find_chrome_binary()
    ag = find_antigravity_exe()
    gr = shutil.which("graphify")
    return [
        Result("chrome installed", PASS if chrome else FAIL, chrome or "not found", "" if chrome else "Install Google Chrome."),
        Result("antigravity installed", PASS if ag else FAIL, ag or "not found",
               "" if ag else "Install Antigravity, or add it to PATH (antigravity or agy)."),
        Result("graphify installed", PASS if gr else FAIL, gr or "not found",
               "" if gr else "uv tool install graphifyy"),
    ]


def check_api_key() -> Result:
    ok = bool((os.getenv("GEMINI_API_KEY") or "").strip())
    return Result(
        "GEMINI_API_KEY",
        PASS if ok else FAIL,
        "set" if ok else "missing",
        "" if ok else "set GEMINI_API_KEY=your_key (get one free at aistudio.google.com)",
        status_code=None,
        classification="key_present_unprobed" if ok else "missing_key",
    )


def check_interactive_desktop() -> Result:
    info = get_desktop_session()
    if info.interactive:
        return Result("Interactive Desktop", PASS, info.detail)
    return Result(
        "Interactive Desktop",
        FAIL,
        info.detail,
        non_interactive_desktop_hint(info.desktop_name),
    )


def basic(kill: Optional[Any] = None) -> list[Result]:
    results: list[Result] = []
    checks: list[Callable[[], Any]] = [
        check_interactive_desktop,
        check_display,
        check_clipboard,
        lambda: check_screenshot(kill=kill),
        check_tools,
        check_api_key,
    ]
    for fn in checks:
        if is_killed(kill):
            results.append(Result("basic", FAIL, "aborted by kill switch"))
            break
        res = fn()
        if isinstance(res, list):
            results.extend(res)
        else:
            results.append(res)
    return results


# --- model -------------------------------------------------------------------
def check_model(
    kill: Optional[Any] = None,
    *,
    model_name: Optional[str] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Result]:
    if is_killed(kill):
        return [Result("model", FAIL, "aborted by kill switch")]
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return [
            Result(
                "model",
                SKIP,
                "no GEMINI_API_KEY",
                "Set it first.",
                status_code=None,
                classification="missing_key",
            )
        ]
    from google import genai
    from google.genai import types
    from PIL import Image

    client = genai.Client(api_key=api_key)
    out: list[Result] = []
    echo = types.Tool(function_declarations=[types.FunctionDeclaration(
        name="echo", description="Echo text back.",
        parameters={"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]})])
    red = io.BytesIO()
    Image.new("RGB", (96, 96), (255, 0, 0)).save(red, format="PNG")

    working = None
    active_model = get_configured_model("gemma", model_name)
    fallback_model = get_fallback_model()
    candidates = [active_model]
    if fallback_model and fallback_model != active_model:
        candidates.append(fallback_model)
    for name in candidates:
        probe = probe_gemini_model(
            client,
            model=name,
            provider="gemma",
            contents="Reply with the word OK.",
            api_key=api_key,
            sleep=sleep,
        )
        if probe.status == PASS:
            out.append(
                Result(
                    f"model text ({name})",
                    PASS,
                    probe.detail,
                    status_code=probe.status_code,
                    classification=probe.classification,
                )
            )
            working = name
            break
        out.append(
            Result(
                f"model text ({name})",
                probe.status,
                probe.detail,
                probe.hint or "Check the model name (GEMMA_MODEL env var) and that your key can use it.",
                status_code=probe.status_code,
                classification=probe.classification,
            )
        )
    if not working:
        return out

    try:
        resp = client.models.generate_content(
            model=working, contents="Call the echo tool with text 'hello'.",
            config=types.GenerateContentConfig(tools=[echo]))
        calls = [p.function_call for p in resp.candidates[0].content.parts if getattr(p, "function_call", None)]
        out.append(
            Result(
                "model tool calls",
                PASS if calls else FAIL,
                "function call returned" if calls else "no function call",
                "" if calls else "This model may not support tool calling; set GEMMA_MODEL to one that does.",
                status_code=200,
                classification="ok" if calls else "empty_response",
            )
        )
    except Exception as exc:
        info = classify_gemini_exception(exc, model=working, api_key=api_key)
        out.append(
            Result(
                "model tool calls",
                FAIL,
                info.detail,
                info.hint,
                status_code=info.status_code,
                classification=info.classification,
            )
        )

    try:
        resp = client.models.generate_content(model=working, contents=[
            types.Part.from_bytes(data=red.getvalue(), mime_type="image/png"),
            "What single colour fills this image? Answer with one word."])
        text = (resp.text or "").strip().lower()
        out.append(
            Result(
                "model vision",
                PASS if "red" in text else FAIL,
                f"answered: {redact(text, limit=40)!r}",
                "" if "red" in text else "Model may not accept images; Hush needs vision.",
                status_code=200,
                classification="ok" if "red" in text else "unexpected_response",
            )
        )
    except Exception as exc:
        info = classify_gemini_exception(exc, model=working, api_key=api_key)
        out.append(
            Result(
                "model vision",
                FAIL,
                info.detail,
                info.hint,
                status_code=info.status_code,
                classification=info.classification,
            )
        )
    return out


# --- browser -----------------------------------------------------------------
def _driver(kill: Optional[Any] = None) -> Any:
    from core.browser_driver import BrowserDriver

    return BrowserDriver(ask_human=_ask, kill=kill)


def check_chrome(kill: Optional[Any] = None) -> list[Result]:
    if is_killed(kill):
        return [Result("chrome CDP", FAIL, "aborted by kill switch")]
    d = _call_with_kill(_driver, kill=kill)
    try:
        d.ensure_browser()
        if is_killed(kill):
            return [Result("chrome CDP", FAIL, "aborted by kill switch")]
        return [Result("chrome CDP", PASS, f"connected on port {d.port}, profile {d.profile_dir}")]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [Result("chrome CDP", FAIL, redact(str(exc), limit=200),
                       "Close all Chrome windows using that profile, then retry. Make sure Playwright is installed.")]
    finally:
        d.close()


def _check_chat(app: str, kill: Optional[Any] = None) -> list[Result]:
    if is_killed(kill):
        return [Result(f"{app} chat", FAIL, "aborted by kill switch")]
    d = _call_with_kill(_driver, kill=kill)
    try:
        d.navigate_app(app)
        if is_killed(kill):
            return [Result(f"{app} chat", FAIL, "aborted by kill switch")]
        d.send_prompt(app, "Reply with the single word PONG and nothing else.")
        done = d.wait_done(app, timeout_seconds=180)
        if is_killed(kill):
            return [Result(f"{app} chat", FAIL, "aborted by kill switch")]
        page = d.navigate_app(app)
        text = d._latest_reply_text(page, d.selectors[app])
        ok = done and "pong" in text.lower()
        excerpt = redact(text.strip(), limit=200)
        return [Result(f"{app} chat", PASS if ok else FAIL, f"reply: {excerpt!r}",
                       "" if ok else f"Run: python orchestrator.py --doctor-ui   (shows which {app} selectors are stale)")]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [Result(f"{app} chat", FAIL, redact(str(exc), limit=200), f"Run: python orchestrator.py --doctor-ui")]
    finally:
        d.close()


def check_claude(kill: Optional[Any] = None) -> list[Result]:
    return _check_chat("claude", kill=kill)


def check_gemini(kill: Optional[Any] = None) -> list[Result]:
    return _check_chat("gemini", kill=kill)


# --- antigravity -------------------------------------------------------------
def check_antigravity(kill: Optional[Any] = None) -> list[Result]:
    from core.antigravity_driver import AntigravityDriver, find_antigravity_exe
    from core.desktop_tools import DesktopTools
    from core.dpi import make_dpi_aware

    if is_killed(kill):
        return [Result("antigravity", FAIL, "aborted by kill switch")]
    if not find_antigravity_exe():
        return [Result("antigravity", SKIP, "not installed", "Install Antigravity first.")]
    folder = tempfile.mkdtemp(prefix="hush-ag-")
    ag: Optional[Any] = None
    try:
        make_dpi_aware()
        desk = _call_with_kill(DesktopTools, kill=kill)
        ag = _call_with_kill(AntigravityDriver, desk, ask_human=_ask, kill=kill)
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        ag.open_workspace(folder)
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        _ask("Antigravity should now be open. Sign in if asked, and make sure the agent chat panel is visible.")
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        ag.submit_prompt("Create a file named hello.txt in this folder containing exactly: hi")
        ag.wait_completion(folder, stable_seconds=15, timeout_seconds=240)
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        made = os.path.isfile(os.path.join(folder, "hello.txt"))
        return [Result("antigravity prompt", PASS if made else FAIL,
                       "hello.txt was created" if made else "no file appeared",
                       "" if made else "Run: python orchestrator.py --calibrate  (re-record the agent input position), "
                                       "or approve any permission dialog in Antigravity.")]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [Result("antigravity prompt", FAIL, redact(str(exc), limit=200), "Run: python orchestrator.py --calibrate")]
    finally:
        if ag is not None and hasattr(ag, "close"):
            try:
                ag.close()
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        shutil.rmtree(folder, ignore_errors=True)


# --- runner ------------------------------------------------------------------
RUNNERS: dict[str, Callable[..., list[Result]]] = {
    "basic": basic,
    "model": check_model,
    "chrome": check_chrome,
    "claude": check_claude,
    "gemini": check_gemini,
    "antigravity": check_antigravity,
}


def run_selftest(
    stage: str = "basic",
    out_dir: str | None = None,
    kill: Optional[Any] = None,
    *,
    model_name: Optional[str] = None,
) -> int:
    """Run the requested stage(s), print results, save JSON evidence. Returns 0 if nothing failed."""
    if stage != "all" and stage not in RUNNERS:
        print(f"Unknown stage '{stage}'. Choose from: {', '.join(RUNNERS)}, all")
        return 1
    stages = list(STAGES) if stage == "all" else [stage]
    results: list[Result] = []
    aborted_exit: Optional[int] = None
    print("\n" + "=" * 70 + "\n HUSH SELF-TEST\n" + "=" * 70)
    for name in stages:
        if is_killed(kill):
            r = Result(name, FAIL, "aborted by kill switch")
            print(f"\n--- {name} ---")
            print(f"[{r.status}] {r.name}: {r.detail}")
            results.append(r)
            aborted_exit = EXIT_KILL
            break
        print(f"\n--- {name} ---")
        try:
            runner_fn = RUNNERS[name]
            extra_kw: dict[str, Any] = {}
            if model_name:
                try:
                    if "model_name" in inspect.signature(runner_fn).parameters:
                        extra_kw["model_name"] = model_name
                except (TypeError, ValueError):
                    pass
            batch = _call_with_kill(runner_fn, kill=kill, **extra_kw)
        except Exception as exc:
            if is_failsafe(exc):
                batch = [Result(name, FAIL, f"aborted by failsafe: {redact(str(exc), limit=200)}")]
                aborted_exit = EXIT_FAILSAFE
            else:
                batch = [Result(name, FAIL, f"crashed: {redact(str(exc), limit=200)}")]
        sanitized = [
            Result(
                r.name,
                r.status,
                redact(r.detail, limit=200),
                redact(r.hint or "", limit=500),
                status_code=r.status_code,
                classification=r.classification,
            )
            for r in batch
        ]
        for r in sanitized:
            print(f"[{r.status}] {r.name}: {r.detail}")
            if r.hint and r.status != PASS:
                print(f"       -> {r.hint}")
        results.extend(sanitized)
        if aborted_exit is not None:
            break
        if is_killed(kill):
            aborted_exit = EXIT_KILL
            break

    failed = [r for r in results if r.status == FAIL]
    print("\n" + "-" * 70)
    print(f"{sum(r.status == PASS for r in results)} passed, {len(failed)} failed, "
          f"{sum(r.status == SKIP for r in results)} skipped")
    target = out_dir or os.path.join(os.path.dirname(AGENT_DIR), "verification")
    try:
        os.makedirs(target, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(target, f"selftest_{stamp}.json")
        desktop_info = get_desktop_session()
        probe_entry = next(
            (r for r in results if r.name.startswith("model text (") or r.name == "model"),
            next((r for r in results if r.name == "GEMINI_API_KEY"), None),
        )
        configured_provider = get_configured_provider()
        configured_model = get_configured_model("gemma", model_name)
        api_probe = {
            "provider": configured_provider,
            "model": configured_model,
            "status": probe_entry.status if probe_entry else None,
            "status_code": probe_entry.status_code if probe_entry else None,
            "classification": probe_entry.classification if probe_entry else None,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "stage": stage,
                    "desktop_session": desktop_info.to_dict(),
                    "api_probe": api_probe,
                    "results": [asdict(r) for r in results],
                },
                f,
                indent=2,
            )
        print(f"Evidence saved: {path}")
    except OSError:
        pass
    if aborted_exit is not None:
        return aborted_exit
    return 1 if failed else 0
