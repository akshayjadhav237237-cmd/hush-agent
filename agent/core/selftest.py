"""Step-by-step capability self-test for real-desktop runs (``orchestrator.py --selftest``).

Run one stage at a time so a failure points at exactly one thing:

    basic        display scaling, clipboard, screenshot, installed tools, API key
    model        Gemma/Gemini text, tool-call and image understanding
    browser      launch the selected browser (chrome/brave/edge/chromium) and connect over CDP (alias: chrome)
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
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, cast

from core.audit import redact
from core.constants import (
    AGENT_DIR,
    EXIT_FAILSAFE,
    EXIT_HUMAN_TIMEOUT,
    EXIT_KILL,
    EXIT_KILLTEST_TIMEOUT,
    EXIT_NO_INTERACTIVE_DESKTOP,
    get_configured_model,
    get_configured_provider,
    get_fallback_model,
)
from core.desktop_session import (
    allow_non_interactive_for_tests,
    get_desktop_session,
    non_interactive_desktop_hint,
)
from core.gemini_probe import classify_gemini_exception, probe_gemini_model
from core.graphify_locator import find_graphify
from core.killswitch import (
    KillSwitch,
    interruptible_sleep,
    is_failsafe,
    is_killed,
    resolve_live_pyautogui,
)

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
STAGES = ("basic", "model", "browser", "claude", "gemini", "antigravity")
DEFAULT_KILLTEST_TIMEOUT_SECONDS: float = 60.0
KILLTEST_GATE_SAMPLE_TEXT: str = (
    "Killtest diagnostic prompt with trigger word password — nothing will be sent or executed."
)


@dataclass
class Result:
    name: str
    status: str
    detail: str = ""
    hint: str = ""
    status_code: int | None = None
    classification: str | None = None


def _ask(message: str) -> str:
    return input(f"\n>>> {message}\n    (press Enter when done) ")


def _call_with_kill(fn: Callable[..., Any], *args: Any, kill: Any | None = None, **kwargs: Any) -> Any:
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
                return Result(
                    "display",
                    FAIL,
                    f"{detail}; Windows reports {pw}x{ph}",
                    "Display scaling is still mismatched. Set Windows scaling to 100% and retry.",
                )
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
        return Result(
            "clipboard",
            PASS if ok else FAIL,
            "round trip " + ("ok" if ok else "mismatch"),
            "" if ok else "Close clipboard managers and retry.",
        )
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
        hint = "Pillow/pyscreeze version mismatch. Reinstall pinned dependencies: pip install -r requirements.txt"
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
            hint = "Desktop screen capture OS error; ensure an unlocked interactive display session is active."
    elif isinstance(exc, RuntimeError) and "pyautogui" in low:
        hint = "Install pyautogui and Pillow (pip install -r requirements.txt) and run in an active desktop session."
    else:
        hint = "Screen capture failed unexpectedly; inspect the error above and run from an unlocked local desktop."
    return detail, redact(hint, limit=200)


def check_screenshot(kill: Any | None = None) -> Result:
    if is_killed(kill):
        return Result("screenshot", FAIL, "aborted by kill switch")
    try:
        from core.desktop_tools import DesktopTools
        from core.dpi import make_dpi_aware

        make_dpi_aware()
        png = _call_with_kill(DesktopTools, kill=kill).screenshot_png()
        from PIL import Image

        img = Image.open(io.BytesIO(png)).convert("L")
        lo, hi = cast(tuple[int, int], img.getextrema())
        if hi - lo < 5:
            return Result("screenshot", FAIL, "image is a flat colour", "Screen may be locked or capture blocked.")
        return Result("screenshot", PASS, f"{img.size[0]}x{img.size[1]} PNG captured")
    except Exception as exc:
        if is_failsafe(exc):
            raise
        detail, hint = diagnose_screenshot_exception(exc)
        return Result("screenshot", FAIL, detail, hint)


def check_tools(browser: str | None = None) -> list[Result]:
    from core.antigravity_driver import find_antigravity_exe
    from core.browser_driver import find_chrome_binary
    from core.browsers import BrowserError, resolve_browser

    if browser is None and not os.getenv("HUSH_BROWSER", "").strip() and not os.getenv("HUSH_BROWSER_PATH", "").strip():
        exe = find_chrome_binary()
        browser_res = Result(
            "chrome installed",
            PASS if exe else FAIL,
            exe or "not found",
            "" if exe else "Install Google Chrome.",
        )
    else:
        try:
            binfo = resolve_browser(browser, require_exe=False)
            label = f"{binfo.name} installed"
            exe = binfo.exe_path
            detail = (f"{exe} ({binfo.display_name})" if binfo.auto_selected and exe else (exe or "not found"))
            hint = "" if exe else f"Install {binfo.display_name} or set HUSH_BROWSER_PATH."
            browser_res = Result(label, PASS if exe else FAIL, detail, hint)
        except BrowserError as exc:
            browser_res = Result(
                "browser installed",
                FAIL,
                str(exc),
                "Set --browser or HUSH_BROWSER to chrome, brave, edge, chromium, or auto.",
            )
    ag = find_antigravity_exe()
    gr = find_graphify()
    return [
        browser_res,
        Result(
            "antigravity installed",
            PASS if ag else FAIL,
            ag or "not found",
            "" if ag else "Install Antigravity, or add it to PATH (antigravity or agy).",
        ),
        Result(
            "graphify installed", PASS if gr else FAIL, gr or "not found", "" if gr else "uv tool install graphifyy"
        ),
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


def basic(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    results: list[Result] = []
    tools_fn: Callable[[], Any] = (lambda: check_tools(browser=browser)) if browser is not None else check_tools
    checks: list[Callable[[], Any]] = [
        check_interactive_desktop,
        check_display,
        check_clipboard,
        lambda: check_screenshot(kill=kill),
        tools_fn,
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
def _generate_retrying(
    client: Any,
    *,
    model: str,
    contents: Any,
    config: Any = None,
    api_key: str = "",
    sleep: Callable[[float], None] = time.sleep,
    retries: int = 3,
) -> Any:
    """generate_content that rides out temporary overloads (HTTP 429/503) with growing pauses."""
    delay = 2.0
    for attempt in range(retries + 1):
        try:
            kwargs: dict[str, Any] = {"model": model, "contents": contents}
            if config is not None:
                kwargs["config"] = config
            return client.models.generate_content(**kwargs)
        except Exception as exc:
            info = classify_gemini_exception(exc, model=model, api_key=api_key)
            if attempt < retries and info.retryable:
                sleep(delay)
                delay *= 2
                continue
            raise


def _run_model_capability_check(
    client: Any,
    *,
    label: str,
    working: str,
    candidates: list[str],
    contents: Any,
    config: Any = None,
    api_key: str,
    sleep: Callable[[float], None],
    evaluate: Callable[[Any, bool], Result],
) -> tuple[Result, str]:
    """Run a tool-call or vision probe, warning on transient 5xx and trying fallback models."""
    order = [working] + [name for name in candidates if name != working]
    primary_info: Any | None = None
    for idx, model_name in enumerate(order):
        try:
            resp = _generate_retrying(
                client,
                model=model_name,
                contents=contents,
                config=config,
                api_key=api_key,
                sleep=sleep,
            )
            return evaluate(resp, model_name != working), model_name
        except Exception as exc:
            info = classify_gemini_exception(exc, model=model_name, api_key=api_key)
            if primary_info is None:
                primary_info = info
            if info.retryable and idx + 1 < len(order):
                continue
            break
    if primary_info is None:
        return Result(label, FAIL, "model check finished without a result"), working
    return (
        Result(
            label,
            primary_info.status,
            primary_info.detail,
            primary_info.hint,
            status_code=primary_info.status_code,
            classification=primary_info.classification,
        ),
        working,
    )


def check_model(
    kill: Any | None = None,
    *,
    model_name: str | None = None,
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
    echo = types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="echo",
                description="Echo text back.",
                parameters=cast(
                    Any, {"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]}
                ),
            )
        ]
    )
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

    def _eval_tools(resp: Any, used_fallback: bool) -> Result:
        cands = resp.candidates or []
        parts = (cands[0].content.parts or []) if cands and cands[0].content else []
        calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
        detail = "function call returned" if calls else "no function call"
        if calls and used_fallback:
            detail += " (via fallback model)"
        return Result(
            "model tool calls",
            PASS if calls else FAIL,
            detail,
            "" if calls else "This model may not support tool calling; set GEMMA_MODEL to one that does.",
            status_code=200,
            classification="ok" if calls else "empty_response",
        )

    tool_result, working = _run_model_capability_check(
        client,
        label="model tool calls",
        working=working,
        candidates=candidates,
        contents="Call the echo tool with text 'hello'.",
        config=types.GenerateContentConfig(tools=[echo]),
        api_key=api_key,
        sleep=sleep,
        evaluate=_eval_tools,
    )
    out.append(tool_result)

    def _eval_vision(resp: Any, used_fallback: bool) -> Result:
        text = (resp.text or "").strip().lower()
        detail = f"answered: {redact(text, limit=40)!r}"
        if "red" in text and used_fallback:
            detail += " (via fallback model)"
        return Result(
            "model vision",
            PASS if "red" in text else FAIL,
            detail,
            "" if "red" in text else "Model may not accept images; Hush needs vision.",
            status_code=200,
            classification="ok" if "red" in text else "unexpected_response",
        )

    vision_result, working = _run_model_capability_check(
        client,
        label="model vision",
        working=working,
        candidates=candidates,
        contents=cast(
            Any,
            [
                types.Part.from_bytes(data=red.getvalue(), mime_type="image/png"),
                "What single colour fills this image? Answer with one word.",
            ],
        ),
        api_key=api_key,
        sleep=sleep,
        evaluate=_eval_vision,
    )
    out.append(vision_result)
    return out


# --- browser -----------------------------------------------------------------
def _screen_helper(kill: Any | None) -> Any | None:
    """A screenshot helper when a Gemini key is set (so a missing button is fixed before the person is asked)."""
    try:
        from core.constants import get_configured_model, get_fallback_model
        from core.dom_agent import DomAgent, build_advisor

        advisor = build_advisor(get_configured_model("gemma", None), get_fallback_model())
        return DomAgent(advisor, kill=kill) if advisor is not None else None
    except Exception:
        return None


def _driver(kill: Any | None = None, *, browser: str | None = None) -> Any:
    from core.browser_driver import BrowserDriver
    from core.selector_memory import SelectorMemory

    helper = _screen_helper(kill)
    if browser is not None:
        return BrowserDriver(ask_human=_ask, kill=kill, browser=browser, helper=helper, memory=SelectorMemory())
    return BrowserDriver(ask_human=_ask, kill=kill, helper=helper, memory=SelectorMemory())


def _driver_for(kill: Any | None, browser: str | None) -> Any:
    if browser is None:
        return _call_with_kill(_driver, kill=kill)
    try:
        params = inspect.signature(_driver).parameters
        if "browser" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return _call_with_kill(_driver, kill=kill, browser=browser)
    except (TypeError, ValueError):
        pass
    return _call_with_kill(_driver, kill=kill)


def check_browser(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    from core.browsers import BrowserError, resolve_browser

    try:
        binfo = resolve_browser(browser, require_exe=False)
        label = "chrome CDP" if binfo.name == "chrome" else f"{binfo.name} CDP"
        bname_display = binfo.display_name
    except BrowserError as exc:
        return [Result("browser CDP", FAIL, redact(str(exc), limit=200), "Set a supported browser: chrome, brave, edge, chromium, or auto.")]

    if is_killed(kill):
        return [Result(label, FAIL, "aborted by kill switch")]
    d = _driver_for(kill, browser)
    try:
        d.ensure_browser()
        if is_killed(kill):
            return [Result(label, FAIL, "aborted by kill switch")]
        return [Result(label, PASS, f"connected ({bname_display}) on port {d.port}, profile {d.profile_dir}")]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [
            Result(
                label,
                FAIL,
                redact(str(exc), limit=200),
                f"Close all {bname_display} windows using that profile, then retry. Make sure Playwright is installed.",
            )
        ]
    finally:
        d.close()


def check_chrome(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    """Backwards-compatible alias for check_browser."""
    return check_browser(kill=kill, browser=browser)


def _check_chat(app: str, kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    if is_killed(kill):
        return [Result(f"{app} chat", FAIL, "aborted by kill switch")]
    d = _driver_for(kill, browser)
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
        return [
            Result(
                f"{app} chat",
                PASS if ok else FAIL,
                f"reply: {excerpt!r}",
                "" if ok else f"Run: python orchestrator.py --doctor-ui   (shows which {app} selectors are stale)",
            )
        ]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [Result(f"{app} chat", FAIL, redact(str(exc), limit=200), "Run: python orchestrator.py --doctor-ui")]
    finally:
        d.close()


def check_claude(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    return _check_chat("claude", kill=kill, browser=browser)


def _check_gemini_mode(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    """Switch Gemini to Deep Research (nothing is sent), the step the real pipeline needs."""
    if is_killed(kill):
        return [Result("gemini deep research", FAIL, "aborted by kill switch")]
    d = _driver_for(kill, browser)
    try:
        d.select_mode("gemini", "Deep Research")
        return [Result("gemini deep research", PASS, "Deep Research mode switched on")]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [
            Result(
                "gemini deep research",
                FAIL,
                redact(str(exc), limit=200),
                "Run: python orchestrator.py --doctor-ui   (shows which gemini selectors are stale)",
            )
        ]
    finally:
        d.close()


def check_gemini(kill: Any | None = None, *, browser: str | None = None) -> list[Result]:
    results = _check_chat("gemini", kill=kill, browser=browser)
    results.extend(_check_gemini_mode(kill=kill, browser=browser))
    return results


# --- antigravity -------------------------------------------------------------
def check_antigravity(kill: Any | None = None) -> list[Result]:
    from core.antigravity_driver import AntigravityDriver, find_antigravity_exe
    from core.desktop_tools import DesktopTools
    from core.dpi import make_dpi_aware

    if is_killed(kill):
        return [Result("antigravity", FAIL, "aborted by kill switch")]
    if not find_antigravity_exe():
        return [Result("antigravity", SKIP, "not installed", "Install Antigravity first.")]
    folder = tempfile.mkdtemp(prefix="hush-ag-")
    ag: Any | None = None
    try:
        make_dpi_aware()
        desk = _call_with_kill(DesktopTools, kill=kill)
        ag_extra: dict[str, Any] = {}
        helper = _screen_helper(kill)
        if helper is not None and "vision" in inspect.signature(AntigravityDriver).parameters:
            from core.desktop_vision import DesktopVision

            ag_extra["vision"] = DesktopVision(helper.advisor)
        ag = _call_with_kill(AntigravityDriver, desk, ask_human=_ask, kill=kill, **ag_extra)
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        ag.open_workspace(folder)
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        # The Hub (Antigravity 2.x) is already signed in and the driver has just opened the project itself, and its
        # maximised window would hide this prompt anyway, so nobody is asked to press Enter there.
        if getattr(ag, "hub_mode", False) is not True:
            _ask("Antigravity should now be open. Sign in if asked, and make sure the agent chat panel is visible.")
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        ag.submit_prompt("Create a file named hello.txt in this folder containing exactly: hi")
        hello = os.path.join(folder, "hello.txt")
        print("    Prompt sent. Waiting up to 4 minutes for Antigravity to create hello.txt ...")
        ag.wait_completion(
            folder,
            stable_seconds=15,
            timeout_seconds=240,
            done_when=lambda: os.path.isfile(hello),
            ask_on_timeout=False,
        )
        if is_killed(kill):
            return [Result("antigravity prompt", FAIL, "aborted by kill switch")]
        made = os.path.isfile(hello)
        return [
            Result(
                "antigravity prompt",
                PASS if made else FAIL,
                "hello.txt was created" if made else "no file appeared",
                ""
                if made
                else "Run: python orchestrator.py --calibrate  (re-record the agent input position), "
                "or approve any permission dialog in Antigravity.",
            )
        ]
    except Exception as exc:
        if is_failsafe(exc):
            raise
        return [
            Result("antigravity prompt", FAIL, redact(str(exc), limit=200), "Run: python orchestrator.py --calibrate")
        ]
    finally:
        if ag is not None and hasattr(ag, "close"):
            try:
                ag.close()
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        shutil.rmtree(folder, ignore_errors=True)


# --- killtest (interactive safety wait probe) --------------------------------
def check_killtest(
    kill: Any | None = None,
    *,
    timeout_seconds: float = DEFAULT_KILLTEST_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    pyautogui: Any | None = None,
    test_mode: bool = False,
    _meta: dict[str, Any] | None = None,
) -> list[Result]:
    """Wait passively up to timeout_seconds for KillSwitch or mouse-corner failsafe."""
    desktop_info = get_desktop_session()
    if not desktop_info.interactive and not allow_non_interactive_for_tests(test_mode=test_mode):
        hint = non_interactive_desktop_hint(desktop_info.desktop_name)
        if _meta is not None:
            _meta.update(
                {
                    "outcome": "blocked_non_interactive",
                    "latency_seconds": None,
                    "exit_code": EXIT_NO_INTERACTIVE_DESKTOP,
                }
            )
        return [Result("Interactive Desktop", FAIL, desktop_info.detail, hint)]

    active_kill = kill
    owns_kill = False
    if active_kill is None:
        active_kill = KillSwitch()
        active_kill.start()
        owns_kill = True

    active_pya = resolve_live_pyautogui(
        pyautogui,
        injected=(pyautogui is not None and pyautogui is not False),
        disabled=(pyautogui is False),
    )

    event_ts: dict[str, float | None] = {"kill": None}
    add_cb = getattr(active_kill, "add_callback", None)
    if callable(add_cb):
        add_cb(lambda: event_ts.__setitem__("kill", event_ts["kill"] or clock()))

    last_tick = [clock()]

    def _tracked_sleep(seconds: float) -> None:
        last_tick[0] = clock()
        sleep(seconds)

    wait_secs = max(0.0, float(timeout_seconds))
    print(f"Press Ctrl+Alt+K now, or move the mouse to the top-left corner. Waiting up to {int(wait_secs)}s.")

    try:
        try:
            _elapsed, aborted = interruptible_sleep(
                wait_secs,
                kill=active_kill,
                sleep=_tracked_sleep,
                clock=clock,
                chunk_seconds=0.5,
                max_chunk_seconds=1.0,
                pyautogui=active_pya,
            )
        except Exception as exc:
            if is_failsafe(exc):
                exit_ts = clock()
                latency = round(max(0.0, exit_ts - last_tick[0]), 6)
                print(f"Failsafe observed; reaction latency: {latency:.3f}s")
                if _meta is not None:
                    _meta.update(
                        {
                            "outcome": "failsafe",
                            "latency_seconds": latency,
                            "exit_code": EXIT_FAILSAFE,
                        }
                    )
                return [
                    Result(
                        "killtest (failsafe)",
                        PASS,
                        f"failsafe observed (latency={latency:.3f}s; not marked verified)",
                    )
                ]
            raise

        if aborted or is_killed(active_kill):
            exit_ts = clock()
            ref_ts = event_ts["kill"] if event_ts["kill"] is not None else last_tick[0]
            latency = round(max(0.0, exit_ts - ref_ts), 6)
            print(f"Kill switch observed; reaction latency: {latency:.3f}s")
            if _meta is not None:
                _meta.update(
                    {
                        "outcome": "kill",
                        "latency_seconds": latency,
                        "exit_code": EXIT_KILL,
                    }
                )
            return [
                Result(
                    "killtest (kill switch)",
                    PASS,
                    f"kill observed (latency={latency:.3f}s; not marked verified)",
                )
            ]

        print("no kill or failsafe observed")
        if _meta is not None:
            _meta.update(
                {
                    "outcome": "timeout",
                    "latency_seconds": None,
                    "exit_code": EXIT_KILLTEST_TIMEOUT,
                }
            )
        return [
            Result(
                "killtest",
                FAIL,
                "no kill or failsafe observed",
                "Press Ctrl+Alt+K or move cursor to (0, 0) within 60s on interactive Default desktop.",
            )
        ]
    finally:
        if owns_kill and hasattr(active_kill, "stop"):
            try:
                active_kill.stop()
            except Exception:
                pass


def check_killtest_gate(
    kill: Any | None = None,
    *,
    timeout_seconds: float = DEFAULT_KILLTEST_TIMEOUT_SECONDS,
    input_fn: Callable[[], str] = input,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    pyautogui: Any | None = None,
    test_mode: bool = False,
    _meta: dict[str, Any] | None = None,
) -> list[Result]:
    """Block inside real Notifier.ask_human() via request_escalation_approval() to test abort/deny/approve/timeout."""
    desktop_info = get_desktop_session()
    if not desktop_info.interactive and not allow_non_interactive_for_tests(test_mode=test_mode):
        hint = non_interactive_desktop_hint(desktop_info.desktop_name)
        if _meta is not None:
            _meta.update(
                {
                    "outcome": "blocked_non_interactive",
                    "latency_seconds": None,
                    "exit_code": EXIT_NO_INTERACTIVE_DESKTOP,
                }
            )
        return [Result("Interactive Desktop", FAIL, desktop_info.detail, hint)]

    from core.desktop_tools import request_escalation_approval
    from core.notify import Notifier, is_aborted_reply, is_denied_or_aborted

    active_kill = kill
    owns_kill = False
    if active_kill is None:
        active_kill = KillSwitch()
        active_kill.start()
        owns_kill = True

    active_pya = resolve_live_pyautogui(
        pyautogui,
        injected=(pyautogui is not None and pyautogui is not False),
        disabled=(pyautogui is False),
    )

    event_ts: dict[str, float | None] = {"kill": None, "failsafe": None}
    add_cb = getattr(active_kill, "add_callback", None)
    if callable(add_cb):
        add_cb(lambda: event_ts.__setitem__("kill", event_ts["kill"] or clock()))

    # Wrap failSafeCheck purely read-only to capture detection timestamp if failsafe trips.
    observed_pya = active_pya
    if active_pya is not None and callable(getattr(active_pya, "failSafeCheck", None)):
        raw_fail_check = active_pya.failSafeCheck

        class _ObservedPyAutoGUI:
            FAILSAFE = getattr(active_pya, "FAILSAFE", True)

            @staticmethod
            def failSafeCheck() -> None:
                try:
                    raw_fail_check()
                except Exception as exc:
                    if is_failsafe(exc) and event_ts["failsafe"] is None:
                        event_ts["failsafe"] = clock()
                    raise

        observed_pya = _ObservedPyAutoGUI()

    has_env_timeout = bool((os.getenv("HUSH_ASK_HUMAN_TIMEOUT") or "").strip())
    wait_secs = max(0.0, float(timeout_seconds))
    notifier = Notifier(
        topic=None,
        input_fn=input_fn,
        kill=active_kill,
        clock=clock,
        sleep=sleep,
        pyautogui=False if observed_pya is None else observed_pya,
        prompt_timeout_seconds=None if has_env_timeout else wait_secs,
    )

    last_reply: list[str] = [""]
    start_ts = clock()

    def _observed_ask(prompt_msg: str) -> str:
        print("Type nothing; press Ctrl+Alt+K or move to the corner to test abort.")
        reply = notifier.ask_human(prompt_msg)
        last_reply[0] = reply
        return reply

    try:
        try:
            approved, _reason = request_escalation_approval(
                KILLTEST_GATE_SAMPLE_TEXT,
                target="killtest-gate",
                ask_human=_observed_ask,
                kill=active_kill,
                pyautogui_mod=observed_pya,
            )
        except Exception as exc:
            if is_failsafe(exc):
                exit_ts = clock()
                ref_ts = event_ts["failsafe"] if event_ts["failsafe"] is not None else start_ts
                latency = round(max(0.0, exit_ts - ref_ts), 6)
                print(f"Failsafe observed; reaction latency: {latency:.3f}s")
                if _meta is not None:
                    _meta.update(
                        {
                            "outcome": "failsafe",
                            "latency_seconds": latency,
                            "exit_code": EXIT_FAILSAFE,
                        }
                    )
                return [
                    Result(
                        "killtest gate (failsafe)",
                        PASS,
                        f"failsafe observed (latency={latency:.3f}s; not marked verified)",
                    )
                ]
            raise

        exit_ts = clock()
        reply = last_reply[0]
        if is_killed(active_kill) or is_aborted_reply(reply):
            ref_ts = event_ts["kill"] if event_ts["kill"] is not None else start_ts
            latency = round(max(0.0, exit_ts - ref_ts), 6)
            print(f"Kill switch ABORTED gate; reaction latency: {latency:.3f}s")
            if _meta is not None:
                _meta.update(
                    {
                        "outcome": "kill",
                        "latency_seconds": latency,
                        "exit_code": EXIT_KILL,
                    }
                )
            return [
                Result(
                    "killtest gate (kill switch)",
                    PASS,
                    f"ABORTED observed (latency={latency:.3f}s; not marked verified)",
                )
            ]

        if is_denied_or_aborted(reply):
            elapsed = round(max(0.0, exit_ts - start_ts), 6)
            print(f"Gate timeout/unavailable ({reply})")
            if _meta is not None:
                _meta.update(
                    {
                        "outcome": "timeout",
                        "latency_seconds": elapsed,
                        "exit_code": EXIT_HUMAN_TIMEOUT,
                    }
                )
            return [
                Result(
                    "killtest gate (timeout)",
                    FAIL,
                    reply,
                    "Type y/n, or test Ctrl+Alt+K / (0, 0) abort before HUSH_ASK_HUMAN_TIMEOUT expires.",
                )
            ]

        elapsed = round(max(0.0, exit_ts - start_ts), 6)
        if approved:
            print(f"gate approved (dry run; nothing sent; elapsed={elapsed:.3f}s)")
            if _meta is not None:
                _meta.update(
                    {
                        "outcome": "approved",
                        "latency_seconds": elapsed,
                        "exit_code": 0,
                    }
                )
            return [
                Result(
                    "killtest gate",
                    PASS,
                    f"gate approved (nothing sent; elapsed={elapsed:.3f}s; not marked verified)",
                )
            ]

        print(f"gate denied correctly (elapsed={elapsed:.3f}s)")
        if _meta is not None:
            _meta.update(
                {
                    "outcome": "denied",
                    "latency_seconds": elapsed,
                    "exit_code": 0,
                }
            )
        return [
            Result(
                "killtest gate",
                PASS,
                f"gate denied correctly (elapsed={elapsed:.3f}s; not marked verified)",
            )
        ]
    finally:
        if owns_kill and hasattr(active_kill, "stop"):
            try:
                active_kill.stop()
            except Exception:
                pass


# --- runner ------------------------------------------------------------------
RUNNERS: dict[str, Callable[..., list[Result]]] = {
    "basic": basic,
    "model": check_model,
    "browser": check_browser,
    "chrome": check_chrome,
    "claude": check_claude,
    "gemini": check_gemini,
    "antigravity": check_antigravity,
    "killtest": check_killtest,
    "killtest_gate": check_killtest_gate,
}


def run_selftest(
    stage: str = "basic",
    out_dir: str | None = None,
    kill: Any | None = None,
    *,
    model_name: str | None = None,
    browser: str | None = None,
) -> int:
    """Run the requested stage(s), print results, save JSON evidence. Returns 0 if nothing failed."""
    if stage != "all" and stage not in RUNNERS:
        print(f"Unknown stage '{stage}'. Choose from: {', '.join(RUNNERS)}, all")
        return 1
    stages = list(STAGES) if stage == "all" else [stage]
    results: list[Result] = []
    aborted_exit: int | None = None
    killtest_meta: dict[str, Any] = {}
    print("\n" + "=" * 70 + "\n HUSH SELF-TEST\n" + "=" * 70)
    for name in stages:
        if is_killed(kill):
            r = Result(name, FAIL, "aborted by kill switch")
            print(f"\n--- {name} ---")
            print(f"[{r.status}] {r.name}: {r.detail}")
            results.append(r)
            aborted_exit = EXIT_KILL
            if name in ("killtest", "killtest_gate"):
                killtest_meta.setdefault("outcome", "kill")
                killtest_meta.setdefault("latency_seconds", 0.0)
                killtest_meta.setdefault("exit_code", EXIT_KILL)
            break
        print(f"\n--- {name} ---")
        try:
            runner_fn = RUNNERS[name]
            extra_kw: dict[str, Any] = {}
            try:
                sig_params = inspect.signature(runner_fn).parameters
                if model_name and "model_name" in sig_params:
                    extra_kw["model_name"] = model_name
                if browser and "browser" in sig_params:
                    extra_kw["browser"] = browser
                if "_meta" in sig_params:
                    extra_kw["_meta"] = killtest_meta
            except (TypeError, ValueError):
                pass
            batch = _call_with_kill(runner_fn, kill=kill, **extra_kw)
        except Exception as exc:
            if is_failsafe(exc):
                batch = [Result(name, FAIL, f"aborted by failsafe: {redact(str(exc), limit=200)}")]
                aborted_exit = EXIT_FAILSAFE
                if name in ("killtest", "killtest_gate"):
                    killtest_meta.setdefault("outcome", "failsafe")
                    killtest_meta.setdefault("exit_code", EXIT_FAILSAFE)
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
        if "exit_code" in killtest_meta:
            aborted_exit = int(killtest_meta["exit_code"])
            break
        if is_killed(kill):
            aborted_exit = EXIT_KILL
            break

    failed = [r for r in results if r.status == FAIL]
    print("\n" + "-" * 70)
    print(
        f"{sum(r.status == PASS for r in results)} passed, {len(failed)} failed, "
        f"{sum(r.status == SKIP for r in results)} skipped"
    )
    target = out_dir or os.path.join(os.path.dirname(AGENT_DIR), "verification")
    try:
        os.makedirs(target, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        timestamp_iso = datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat()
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
        payload: dict[str, Any] = {
            "stage": stage,
            "timestamp": timestamp_iso,
            "desktop_session": desktop_info.to_dict(),
            "api_probe": api_probe,
            "results": [asdict(r) for r in results],
        }
        if killtest_meta:
            payload["outcome"] = killtest_meta.get("outcome")
            payload["latency_seconds"] = killtest_meta.get("latency_seconds")
            payload["reaction_latency_seconds"] = killtest_meta.get("latency_seconds")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        print(f"Evidence saved: {path}")
    except OSError:
        pass
    if aborted_exit is not None:
        return aborted_exit
    return 1 if failed else 0
