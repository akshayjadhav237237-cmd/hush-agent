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
import io
import json
import os
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass
from typing import Any, Callable

from core.audit import redact
from core.constants import AGENT_DIR, DEFAULT_MODEL, FALLBACK_MODEL

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
STAGES = ("basic", "model", "chrome", "claude", "gemini", "antigravity")


@dataclass
class Result:
    name: str
    status: str
    detail: str = ""
    hint: str = ""


def _ask(message: str) -> str:
    return input(f"\n>>> {message}\n    (press Enter when done) ")


# --- basic -------------------------------------------------------------------
def check_display() -> Result:
    from core.dpi import make_dpi_aware

    status = make_dpi_aware()
    try:
        import pyautogui

        w, h = pyautogui.size()
    except Exception as exc:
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
        return Result("clipboard", FAIL, redact(str(exc), limit=200), "pip install pyperclip")


def check_screenshot() -> Result:
    try:
        from core.desktop_tools import DesktopTools
        from core.dpi import make_dpi_aware

        make_dpi_aware()
        png = DesktopTools().screenshot_png()
        from PIL import Image

        img = Image.open(io.BytesIO(png)).convert("L")
        lo, hi = img.getextrema()
        if hi - lo < 5:
            return Result("screenshot", FAIL, "image is a flat colour", "Screen may be locked or capture blocked.")
        return Result("screenshot", PASS, f"{img.size[0]}x{img.size[1]} PNG captured")
    except Exception as exc:
        return Result("screenshot", FAIL, redact(str(exc), limit=200), "Check pyautogui and Pillow are installed.")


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
    ok = bool(os.getenv("GEMINI_API_KEY"))
    return Result("GEMINI_API_KEY", PASS if ok else FAIL, "set" if ok else "missing",
                  "" if ok else "set GEMINI_API_KEY=your_key (get one free at aistudio.google.com)")


def basic() -> list[Result]:
    return [check_display(), check_clipboard(), check_screenshot(), *check_tools(), check_api_key()]


# --- model -------------------------------------------------------------------
def check_model() -> list[Result]:
    if not os.getenv("GEMINI_API_KEY"):
        return [Result("model", SKIP, "no GEMINI_API_KEY", "Set it first.")]
    from google import genai
    from google.genai import types
    from PIL import Image

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    out: list[Result] = []
    echo = types.Tool(function_declarations=[types.FunctionDeclaration(
        name="echo", description="Echo text back.",
        parameters={"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]})])
    red = io.BytesIO()
    Image.new("RGB", (96, 96), (255, 0, 0)).save(red, format="PNG")

    working = None
    for name in (DEFAULT_MODEL, FALLBACK_MODEL):
        try:
            client.models.generate_content(model=name, contents="Reply with the word OK.")
            out.append(Result(f"model text ({name})", PASS, "responds"))
            working = name
            break
        except Exception as exc:
            out.append(Result(f"model text ({name})", FAIL, redact(str(exc), limit=200),
                              "Check the model name (GEMMA_MODEL env var) and that your key can use it."))
    if not working:
        return out

    try:
        resp = client.models.generate_content(
            model=working, contents="Call the echo tool with text 'hello'.",
            config=types.GenerateContentConfig(tools=[echo]))
        calls = [p.function_call for p in resp.candidates[0].content.parts if getattr(p, "function_call", None)]
        out.append(Result("model tool calls", PASS if calls else FAIL, "function call returned" if calls else "no function call",
                          "" if calls else "This model may not support tool calling; set GEMMA_MODEL to one that does."))
    except Exception as exc:
        out.append(Result("model tool calls", FAIL, redact(str(exc), limit=200)))

    try:
        resp = client.models.generate_content(model=working, contents=[
            types.Part.from_bytes(data=red.getvalue(), mime_type="image/png"),
            "What single colour fills this image? Answer with one word."])
        text = (resp.text or "").strip().lower()
        out.append(Result("model vision", PASS if "red" in text else FAIL, f"answered: {redact(text, limit=40)!r}",
                          "" if "red" in text else "Model may not accept images; Hush needs vision."))
    except Exception as exc:
        out.append(Result("model vision", FAIL, redact(str(exc), limit=200)))
    return out


# --- browser -----------------------------------------------------------------
def _driver() -> Any:
    from core.browser_driver import BrowserDriver

    return BrowserDriver(ask_human=_ask)


def check_chrome() -> list[Result]:
    d = _driver()
    try:
        d.ensure_browser()
        return [Result("chrome CDP", PASS, f"connected on port {d.port}, profile {d.profile_dir}")]
    except Exception as exc:
        return [Result("chrome CDP", FAIL, redact(str(exc), limit=200),
                       "Close all Chrome windows using that profile, then retry. Make sure Playwright is installed.")]
    finally:
        d.close()


def _check_chat(app: str) -> list[Result]:
    d = _driver()
    try:
        d.navigate_app(app)
        d.send_prompt(app, "Reply with the single word PONG and nothing else.")
        done = d.wait_done(app, timeout_seconds=180)
        page = d.navigate_app(app)
        text = d._latest_reply_text(page, d.selectors[app])
        ok = done and "pong" in text.lower()
        excerpt = redact(text.strip(), limit=200)
        return [Result(f"{app} chat", PASS if ok else FAIL, f"reply: {excerpt!r}",
                       "" if ok else f"Run: python orchestrator.py --doctor-ui   (shows which {app} selectors are stale)")]
    except Exception as exc:
        return [Result(f"{app} chat", FAIL, redact(str(exc), limit=200), f"Run: python orchestrator.py --doctor-ui")]
    finally:
        d.close()


# --- antigravity -------------------------------------------------------------
def check_antigravity() -> list[Result]:
    from core.antigravity_driver import AntigravityDriver, find_antigravity_exe
    from core.desktop_tools import DesktopTools
    from core.dpi import make_dpi_aware

    if not find_antigravity_exe():
        return [Result("antigravity", SKIP, "not installed", "Install Antigravity first.")]
    folder = tempfile.mkdtemp(prefix="hush-ag-")
    try:
        make_dpi_aware()
        desk = DesktopTools()
        ag = AntigravityDriver(desk, ask_human=_ask)
        ag.open_workspace(folder)
        _ask("Antigravity should now be open. Sign in if asked, and make sure the agent chat panel is visible.")
        ag.submit_prompt("Create a file named hello.txt in this folder containing exactly: hi")
        ag.wait_completion(folder, stable_seconds=15, timeout_seconds=240)
        made = os.path.isfile(os.path.join(folder, "hello.txt"))
        return [Result("antigravity prompt", PASS if made else FAIL,
                       "hello.txt was created" if made else "no file appeared",
                       "" if made else "Run: python orchestrator.py --calibrate  (re-record the agent input position), "
                                       "or approve any permission dialog in Antigravity.")]
    except Exception as exc:
        return [Result("antigravity prompt", FAIL, redact(str(exc), limit=200), "Run: python orchestrator.py --calibrate")]
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# --- runner ------------------------------------------------------------------
RUNNERS: dict[str, Callable[[], list[Result]]] = {
    "basic": basic,
    "model": check_model,
    "chrome": check_chrome,
    "claude": lambda: _check_chat("claude"),
    "gemini": lambda: _check_chat("gemini"),
    "antigravity": check_antigravity,
}


def run_selftest(stage: str = "basic", out_dir: str | None = None) -> int:
    """Run the requested stage(s), print results, save JSON evidence. Returns 0 if nothing failed."""
    if stage != "all" and stage not in RUNNERS:
        print(f"Unknown stage '{stage}'. Choose from: {', '.join(RUNNERS)}, all")
        return 1
    stages = list(STAGES) if stage == "all" else [stage]
    results: list[Result] = []
    print("\n" + "=" * 70 + "\n HUSH SELF-TEST\n" + "=" * 70)
    for name in stages:
        print(f"\n--- {name} ---")
        try:
            batch = RUNNERS[name]()
        except Exception as exc:
            batch = [Result(name, FAIL, f"crashed: {redact(str(exc), limit=200)}")]
        sanitized = [
            Result(r.name, r.status, redact(r.detail, limit=200), redact(r.hint, limit=200))
            for r in batch
        ]
        for r in sanitized:
            print(f"[{r.status}] {r.name}: {r.detail}")
            if r.hint and r.status != PASS:
                print(f"       -> {r.hint}")
        results.extend(sanitized)

    failed = [r for r in results if r.status == FAIL]
    print("\n" + "-" * 70)
    print(f"{sum(r.status == PASS for r in results)} passed, {len(failed)} failed, "
          f"{sum(r.status == SKIP for r in results)} skipped")
    target = out_dir or os.path.join(os.path.dirname(AGENT_DIR), "verification")
    try:
        os.makedirs(target, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(target, f"selftest_{stamp}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"stage": stage, "results": [asdict(r) for r in results]}, f, indent=2)
        print(f"Evidence saved: {path}")
    except OSError:
        pass
    return 1 if failed else 0
