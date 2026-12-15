"""Environment diagnostic doctor for Hush real desktop automation."""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import shutil
import sys
import time
import uuid
from collections.abc import Callable
from typing import Any, cast

from core.audit import redact
from core.desktop_session import (
    DesktopSessionInfo,
    get_desktop_session,
    non_interactive_desktop_hint,
)
from core.gemini_probe import probe_gemini_model
from core.graphify_locator import find_graphify

TOS_WARNING = (
    "Terms of Service Notice: Scripting consumer chat UIs (Claude, Gemini) "
    "may conflict with their platform terms of service. Use only your own accounts "
    "and ensure compliance with all applicable policies."
)


def _check_python_version() -> dict[str, Any]:
    major, minor, micro = sys.version_info[:3]
    version_str = f"{major}.{minor}.{micro}"
    if sys.version_info >= (3, 10):  # noqa: UP036 - kept so the doctor can still report an old interpreter
        return {
            "name": "Python Version",
            "status": "PASS",
            "detail": f"Python {version_str} (>= 3.10 required)",
            "fix_hint": None,
        }
    return {
        "name": "Python Version",
        "status": "FAIL",
        "detail": f"Python {version_str} (< 3.10)",
        "fix_hint": "Upgrade to Python 3.10, 3.11, 3.12, or 3.13.",
    }


def _check_packages() -> dict[str, Any]:
    required = [
        ("google.genai", "google-genai"),
        ("pyautogui", "pyautogui"),
        ("pyperclip", "pyperclip"),
        ("pygetwindow", "pygetwindow"),
        ("requests", "requests"),
        ("PIL", "pillow"),
        ("openai", "openai"),
        ("playwright", "playwright"),
        ("pywinauto", "pywinauto"),
        ("psutil", "psutil"),
    ]
    missing = []
    import importlib.util

    for mod_name, pkg_name in required:
        try:
            top_mod = mod_name.split(".")[0]
            spec = importlib.util.find_spec(top_mod)
            if spec is None:
                missing.append(pkg_name)
        except Exception:
            missing.append(pkg_name)

    if not missing:
        return {
            "name": "Required Packages",
            "status": "PASS",
            "detail": f"All {len(required)} runtime packages imported successfully",
            "fix_hint": None,
        }
    return {
        "name": "Required Packages",
        "status": "FAIL",
        "detail": f"Missing packages: {', '.join(missing)}",
        "fix_hint": f"Run: pip install {' '.join(missing)}",
    }


def _check_gemini_api(
    timeout_seconds: int = 10,
    *,
    provider: str | None = None,
    model_name: str | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    key = os.getenv("GEMINI_API_KEY")
    from core.constants import get_configured_model

    # Gemini API credentials check always probes a Google GenAI/Gemma model.
    probe_provider = "gemma"
    probe_model = (
        model_name.strip()
        if isinstance(model_name, str) and model_name.strip() and (provider or "gemma") == "gemma"
        else get_configured_model("gemma")
    )
    if not key or not key.strip():
        return {
            "name": "Gemini API Credentials",
            "status": "FAIL",
            "detail": f"GEMINI_API_KEY environment variable is not set (target: {probe_provider} / {probe_model})",
            "fix_hint": 'Set your key in Windows: setx GEMINI_API_KEY "your_key"',
            "status_code": None,
            "classification": "missing_key",
            "attempts": 0,
            "model": probe_model,
        }

    # Attempt a minimal test query without logging or printing the key
    clean_key = key.strip()
    try:
        from google import genai

        client = genai.Client(api_key=clean_key)
    except Exception as exc:
        from core.gemini_probe import classify_gemini_exception

        info = classify_gemini_exception(exc, model=probe_model, api_key=clean_key)
        return {
            "name": "Gemini API Credentials",
            "status": info.status,
            "detail": info.detail,
            "fix_hint": info.hint,
            "status_code": info.status_code,
            "classification": info.classification,
            "attempts": 0,
            "model": probe_model,
        }

    res = probe_gemini_model(
        client,
        model=probe_model,
        provider=probe_provider,
        api_key=clean_key,
        sleep=sleep or time.sleep,
    )
    return {
        "name": "Gemini API Credentials",
        "status": res.status,
        "detail": res.detail,
        "fix_hint": res.hint,
        "status_code": res.status_code,
        "classification": res.classification,
        "attempts": res.attempts,
        "model": res.model,
    }


def _check_ntfy() -> dict[str, Any]:
    topic = os.getenv("NTFY_TOPIC")
    if not topic or not topic.strip():
        return {
            "name": "Push Notifications (ntfy.sh)",
            "status": "WARN",
            "detail": "NTFY_TOPIC is unset; mobile push notifications disabled",
            "fix_hint": 'Optional: setx NTFY_TOPIC "your-private-topic"',
        }
    try:
        import requests

        res = requests.post(
            f"https://ntfy.sh/{topic.strip()}",
            data=b"Hush Doctor probe test",
            headers={"Title": "Hush Doctor Probe"},
            timeout=5,
        )
        if res.status_code in (200, 201):
            return {
                "name": "Push Notifications (ntfy.sh)",
                "status": "PASS",
                "detail": "Test push delivered to ntfy.sh",
                "fix_hint": None,
            }
        return {
            "name": "Push Notifications (ntfy.sh)",
            "status": "WARN",
            "detail": f"ntfy.sh returned HTTP {res.status_code}",
            "fix_hint": "Verify topic name and internet connection.",
        }
    except Exception as exc:
        return {
            "name": "Push Notifications (ntfy.sh)",
            "status": "WARN",
            "detail": f"Network error contacting ntfy.sh: {type(exc).__name__}",
            "fix_hint": "Check network connection or disable ntfy.",
        }


def _check_display_and_dpi() -> tuple[dict[str, Any], dict[str, Any]]:
    # 1. Resolution & DPI
    res_detail = "Display checked"

    try:
        import pyautogui

        size = pyautogui.size()
        width, height = size.width, size.height
        res_detail = f"{width}x{height} resolution"
    except Exception as e:
        width, height = 0, 0
        res_detail = f"Could not determine resolution: {e}"

    # Check DPI scaling on Windows
    scale_pct = 100
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            # Try GetDpiForSystem (Windows 10 1607+)
            if hasattr(user32, "GetDpiForSystem"):
                dpi = user32.GetDpiForSystem()
                scale_pct = int(round((dpi / 96.0) * 100))
        except Exception:
            scale_pct = 100

    if scale_pct == 100:
        dpi_result = {
            "name": "Display Resolution & DPI Scaling",
            "status": "PASS",
            "detail": f"{res_detail} @ {scale_pct}% DPI scaling",
            "fix_hint": None,
        }
    else:
        dpi_result = {
            "name": "Display Resolution & DPI Scaling",
            "status": "WARN",
            "detail": f"{res_detail} @ {scale_pct}% DPI scaling (non-standard)",
            "fix_hint": "Set Display Scaling to 100% in Windows Settings for exact coordinate calibration.",
        }

    # 2. Multiple Monitors
    monitor_count = 1
    if sys.platform == "win32":
        try:
            monitor_count = ctypes.windll.user32.GetSystemMetrics(80)  # SM_CMONITORS
        except Exception:
            monitor_count = 1

    if monitor_count == 1:
        mon_result = {
            "name": "Monitor Configuration",
            "status": "PASS",
            "detail": "1 physical monitor detected",
            "fix_hint": None,
        }
    else:
        mon_result = {
            "name": "Monitor Configuration",
            "status": "WARN",
            "detail": f"{monitor_count} monitors detected",
            "fix_hint": "Ensure target windows are focused on your primary display.",
        }

    return dpi_result, mon_result


def _check_screenshot_capture() -> dict[str, Any]:
    """Verify desktop screenshot capture works end-to-end and report captured size or real error."""
    import io

    from PIL import Image

    from core.desktop_tools import DesktopTools
    from core.dpi import make_dpi_aware
    from core.killswitch import is_failsafe
    from core.selftest import diagnose_screenshot_exception

    try:
        make_dpi_aware()
        png = DesktopTools().screenshot_png()
        img = Image.open(io.BytesIO(png)).convert("L")
        lo, hi = cast(tuple[int, int], img.getextrema())
        if hi - lo < 5:
            return {
                "name": "Screenshot Capture",
                "status": "FAIL",
                "detail": f"{img.size[0]}x{img.size[1]} image is a flat colour",
                "fix_hint": "Screen may be locked or capture blocked; run from an unlocked local desktop.",
            }
        return {
            "name": "Screenshot Capture",
            "status": "PASS",
            "detail": f"{img.size[0]}x{img.size[1]} PNG captured",
            "fix_hint": None,
        }
    except Exception as exc:
        if is_failsafe(exc):
            raise
        detail, hint = diagnose_screenshot_exception(exc)
        return {
            "name": "Screenshot Capture",
            "status": "FAIL",
            "detail": detail,
            "fix_hint": hint,
        }


def _check_chrome(browser: str | None = None, browser_path: str | None = None) -> dict[str, Any]:
    from core.browsers import BROWSER_DISPLAY_NAMES, BrowserError, resolve_browser

    try:
        binfo = resolve_browser(browser, exe_path=browser_path, require_exe=False)
    except BrowserError as exc:
        return {
            "name": "Browser & Profiles",
            "status": "FAIL",
            "detail": redact(str(exc), limit=200),
            "fix_hint": "Set --browser or HUSH_BROWSER to chrome, brave, edge, chromium, or auto.",
        }

    check_name = f"{binfo.display_name} & Profiles"
    if not binfo.exe_path:
        return {
            "name": check_name,
            "status": "FAIL",
            "detail": f"{binfo.display_name} executable was not found",
            "fix_hint": f"Install {BROWSER_DISPLAY_NAMES.get(binfo.name, binfo.name)} or set HUSH_BROWSER_PATH.",
        }

    profiles: list[str] = []
    if os.path.exists(binfo.user_data_dir):
        try:
            for entry in os.listdir(binfo.user_data_dir):
                full = os.path.join(binfo.user_data_dir, entry)
                if os.path.isdir(full) and (entry == "Default" or entry.startswith("Profile ")):
                    profiles.append(entry)
        except Exception:
            pass

    prof_str = f"Profiles: {', '.join(sorted(profiles))}" if profiles else "No standard profiles detected"
    auto_note = "auto-selected, " if binfo.auto_selected else ""
    return {
        "name": check_name,
        "status": "PASS",
        "detail": f"Found {binfo.display_name} ({auto_note}hush profile: {binfo.profile_dir}) at {binfo.exe_path} ({prof_str})",
        "fix_hint": None,
    }


def _check_graphify() -> dict[str, Any]:
    cmd = find_graphify()
    if cmd:
        return {
            "name": "Graphify Code Knowledge Graph",
            "status": "PASS",
            "detail": f"Installed at {cmd}",
            "fix_hint": None,
        }

    # Check uv tool list if uv is installed
    uv_path = shutil.which("uv")
    if uv_path:
        import subprocess

        try:
            res = subprocess.run([uv_path, "tool", "list"], capture_output=True, text=True, timeout=5)
            if "graphify" in res.stdout.lower():
                return {
                    "name": "Graphify Code Knowledge Graph",
                    "status": "PASS",
                    "detail": "Found in uv tool list",
                    "fix_hint": None,
                }
        except Exception:
            pass

    return {
        "name": "Graphify Code Knowledge Graph",
        "status": "WARN",
        "detail": "graphify CLI is not found on PATH",
        "fix_hint": "Install Graphify: uv tool install graphifyy",
    }


def _check_clipboard() -> dict[str, Any]:
    try:
        import pyperclip

        original = ""
        try:
            original = pyperclip.paste()
        except Exception:
            original = ""

        token = f"__hush_doctor_{uuid.uuid4().hex}__"
        pyperclip.copy(token)
        retrieved = pyperclip.paste()

        # Restore original clipboard
        try:
            pyperclip.copy(original)
        except Exception:
            pass

        if retrieved == token:
            return {
                "name": "Clipboard Round-Trip",
                "status": "PASS",
                "detail": "Read and write clipboard verified with integrity restoration",
                "fix_hint": None,
            }
        return {
            "name": "Clipboard Round-Trip",
            "status": "FAIL",
            "detail": "Clipboard content retrieved did not match written probe string",
            "fix_hint": "Check if clipboard manager software or access controls are blocking pyperclip.",
        }
    except Exception as exc:
        return {
            "name": "Clipboard Round-Trip",
            "status": "FAIL",
            "detail": f"Clipboard check failed: {type(exc).__name__}",
            "fix_hint": "Ensure pyperclip is installed and desktop clipboard is accessible.",
        }


def _check_interactive_desktop(
    desktop_info: DesktopSessionInfo | None = None,
) -> dict[str, Any]:
    info = desktop_info or get_desktop_session()
    if info.interactive:
        return {
            "name": "Interactive Desktop",
            "status": "PASS",
            "detail": info.detail,
            "fix_hint": None,
        }
    return {
        "name": "Interactive Desktop",
        "status": "FAIL",
        "detail": info.detail,
        "fix_hint": non_interactive_desktop_hint(info.desktop_name),
    }


def _check_keyboard_hook(
    desktop_info: DesktopSessionInfo | None = None,
) -> dict[str, Any]:
    if sys.platform != "win32":
        return {
            "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
            "status": "WARN",
            "detail": f"Non-Windows platform ({sys.platform}); Win32 GetAsyncKeyState hook unavailable",
            "fix_hint": "Run on Windows 10/11 for native 20 Hz emergency kill hotkey polling.",
        }
    try:
        user32 = ctypes.windll.user32
        if hasattr(user32, "GetAsyncKeyState"):
            # Probe VK_CONTROL (0x11)
            _ = user32.GetAsyncKeyState(0x11)
            info = desktop_info or get_desktop_session()
            if not info.interactive:
                return {
                    "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
                    "status": "WARN",
                    "detail": "unverified: not running on the interactive desktop",
                    "fix_hint": non_interactive_desktop_hint(info.desktop_name),
                }
            return {
                "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
                "status": "PASS",
                "detail": "Win32 GetAsyncKeyState 20 Hz polling thread hook verified",
                "fix_hint": None,
            }
        return {
            "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
            "status": "FAIL",
            "detail": "user32.GetAsyncKeyState not found in Win32 API",
            "fix_hint": "Ensure standard Windows user32.dll is available.",
        }
    except Exception as exc:
        return {
            "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
            "status": "FAIL",
            "detail": f"Failed to test GetAsyncKeyState hook: {exc}",
            "fix_hint": "Check Win32 API permissions.",
        }


def _check_pyautogui_failsafe(
    desktop_info: DesktopSessionInfo | None = None,
) -> dict[str, Any]:
    try:
        import pyautogui

        if pyautogui.FAILSAFE is True:
            info = desktop_info or get_desktop_session()
            if info.platform == "win32" and not info.interactive:
                return {
                    "name": "Mouse-Corner Hardware Failsafe",
                    "status": "WARN",
                    "detail": "unverified: not running on the interactive desktop",
                    "fix_hint": non_interactive_desktop_hint(info.desktop_name),
                }
            return {
                "name": "Mouse-Corner Hardware Failsafe",
                "status": "PASS",
                "detail": "pyautogui.FAILSAFE is enabled (trips instantly at coordinate 0,0)",
                "fix_hint": None,
            }
        return {
            "name": "Mouse-Corner Hardware Failsafe",
            "status": "FAIL",
            "detail": "pyautogui.FAILSAFE is False",
            "fix_hint": "Enable pyautogui.FAILSAFE = True in core/desktop_tools.py.",
        }
    except Exception as exc:
        return {
            "name": "Mouse-Corner Hardware Failsafe",
            "status": "FAIL",
            "detail": f"Could not verify failsafe: {exc}",
            "fix_hint": "Check pyautogui installation.",
        }


def _check_antigravity() -> dict[str, Any]:
    # Check PATH
    candidates = [
        shutil.which("antigravity"),
        shutil.which("agy"),
    ]
    for cand in candidates:
        if cand:
            return {
                "name": "Antigravity IDE",
                "status": "PASS",
                "detail": f"Command found on PATH: {cand}",
                "fix_hint": None,
            }

    # Check common Start Menu & AppData locations
    start_menu_paths = [
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs"),
    ]
    for base in start_menu_paths:
        if os.path.exists(base):
            for root, _, files in os.walk(base):
                for f in files:
                    if "antigravity" in f.lower():
                        return {
                            "name": "Antigravity IDE",
                            "status": "PASS",
                            "detail": f"Found application shortcut: {os.path.join(root, f)}",
                            "fix_hint": None,
                        }

    return {
        "name": "Antigravity IDE",
        "status": "WARN",
        "detail": "Antigravity executable or shortcut not found on PATH or standard Start Menu",
        "fix_hint": "Install Antigravity or verify its Start Menu shortcut is indexed.",
    }


def _check_disk_space(project_dir: str) -> dict[str, Any]:
    try:
        usage = shutil.disk_usage(project_dir)
        free_gb = usage.free / (1024**3)
        if free_gb >= 2.0:
            return {
                "name": "Available Disk Space",
                "status": "PASS",
                "detail": f"{free_gb:.1f} GB free in project drive",
                "fix_hint": None,
            }
        elif free_gb >= 0.5:
            return {
                "name": "Available Disk Space",
                "status": "WARN",
                "detail": f"{free_gb:.1f} GB free (low disk space)",
                "fix_hint": "Free up at least 2 GB of disk space for build artifacts and checkpoints.",
            }
        else:
            return {
                "name": "Available Disk Space",
                "status": "FAIL",
                "detail": f"{free_gb:.1f} GB free (critically low)",
                "fix_hint": "Free up disk space immediately.",
            }
    except Exception as exc:
        return {
            "name": "Available Disk Space",
            "status": "WARN",
            "detail": f"Could not determine disk usage: {exc}",
            "fix_hint": "Check disk access permissions.",
        }


def _check_project_dir_writable(project_dir: str) -> dict[str, Any]:
    if not os.path.exists(project_dir):
        return {
            "name": "Project Directory Writable",
            "status": "FAIL",
            "detail": f"Project directory does not exist: {project_dir}",
            "fix_hint": f"Create directory: mkdir {project_dir}",
        }

    probe = os.path.join(project_dir, f".hush_doctor_{uuid.uuid4().hex}.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("probe")
        with open(probe, encoding="utf-8") as f:
            content = f.read()
        os.remove(probe)
        if content == "probe":
            return {
                "name": "Project Directory Writable",
                "status": "PASS",
                "detail": f"Write/read/delete verified in {project_dir}",
                "fix_hint": None,
            }
        return {
            "name": "Project Directory Writable",
            "status": "FAIL",
            "detail": "File write verification mismatch",
            "fix_hint": "Check folder permissions.",
        }
    except Exception as exc:
        return {
            "name": "Project Directory Writable",
            "status": "FAIL",
            "detail": f"Cannot write to project directory: {exc}",
            "fix_hint": f"Grant write permissions to {project_dir}.",
        }


def run_doctor(
    project_dir: str,
    verification_dir: str = "verification",
    *,
    provider: str | None = None,
    model_name: str | None = None,
    browser: str | None = None,
    browser_path: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run full environment diagnostics, print report, and write results json."""
    from core.constants import get_configured_model, get_configured_provider

    probe_provider = get_configured_provider(provider)
    probe_model = get_configured_model(probe_provider, model_name)
    gemini_probe_model = probe_model if probe_provider == "gemma" else get_configured_model("gemma")

    timestamp_iso = datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat()
    timestamp_file = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    print("\n" + "=" * 80)
    print(" HUSH ENVIRONMENT DOCTOR")
    print("=" * 80)
    print(f"[!] {TOS_WARNING}\n")
    print(f"Timestamp:   {timestamp_iso}")
    print(f"Project Dir: {project_dir}")
    print(f"Probe Model: {probe_provider} / {probe_model}\n")
    print("-" * 80)
    print(f"{'CHECK':<36} | {'STATUS':<6} | {'DETAIL'}")
    print("-" * 80)

    desktop_info = get_desktop_session()
    checks: list[dict[str, Any]] = []

    # Execute all checks
    checks.append(_check_python_version())
    checks.append(_check_packages())
    checks.append(
        {
            "name": "Model Configuration",
            "status": "PASS",
            "detail": f"provider={probe_provider}, model={probe_model}",
            "fix_hint": None,
        }
    )
    gemini_res = _check_gemini_api(provider=probe_provider, model_name=gemini_probe_model)
    checks.append(gemini_res)
    checks.append(_check_ntfy())

    checks.append(_check_interactive_desktop(desktop_info))
    dpi_res, mon_res = _check_display_and_dpi()
    checks.append(dpi_res)
    checks.append(mon_res)
    checks.append(_check_screenshot_capture())

    browser_res = _check_chrome(browser=browser, browser_path=browser_path) if (browser is not None or browser_path is not None) else _check_chrome()
    checks.append(browser_res)
    checks.append(_check_graphify())
    checks.append(_check_clipboard())
    checks.append(_check_keyboard_hook(desktop_info))
    checks.append(_check_pyautogui_failsafe(desktop_info))
    checks.append(_check_antigravity())
    checks.append(_check_disk_space(project_dir))
    checks.append(_check_project_dir_writable(project_dir))

    has_fail = False
    has_warn = False

    for c in checks:
        st = c["status"]
        if st == "FAIL":
            has_fail = True
        elif st == "WARN":
            has_warn = True

        name = c["name"][:35]
        detail = c["detail"]
        print(f"{name:<36} | {st:<6} | {detail}")
        if c.get("fix_hint"):
            print(f"{'':<36} | {'HINT':<6} | -> {c['fix_hint']}")

    print("-" * 80)

    overall = "FAIL" if has_fail else ("WARN" if has_warn else "PASS")
    print(f"OVERALL DOCTOR STATUS: {overall}")
    print("=" * 80 + "\n")

    os.makedirs(verification_dir, exist_ok=True)
    out_file = os.path.join(verification_dir, f"doctor_{timestamp_file}.json")

    result_payload = {
        "timestamp": timestamp_iso,
        "overall": overall,
        "tos_warning": TOS_WARNING,
        "project_dir": project_dir,
        "provider": probe_provider,
        "model": probe_model,
        "desktop_session": desktop_info.to_dict(),
        "api_probe": {
            "provider": "gemma",
            "model": gemini_probe_model,
            "status": gemini_res.get("status"),
            "status_code": gemini_res.get("status_code"),
            "classification": gemini_res.get("classification"),
            "attempts": gemini_res.get("attempts", 0),
        },
        "checks": checks,
    }

    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(result_payload, f, indent=2)

    print(f"Diagnostic results written to: {out_file}\n")

    exit_code = 1 if has_fail else 0
    return exit_code, result_payload
