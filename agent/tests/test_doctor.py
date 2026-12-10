"""Unit tests for Hush environment doctor."""

from __future__ import annotations

import os
import sys

import pytest

from core.cli import parse_args
from core.desktop_session import DesktopSessionInfo
from core.doctor import (
    _check_disk_space,
    _check_gemini_api,
    _check_interactive_desktop,
    _check_keyboard_hook,
    _check_ntfy,
    _check_packages,
    _check_project_dir_writable,
    _check_pyautogui_failsafe,
    _check_python_version,
    _check_screenshot_capture,
    run_doctor,
)


def test_cli_parse_doctor_arg() -> None:
    args = parse_args(["--doctor"])
    assert args.doctor is True


def test_check_python_version() -> None:
    res = _check_python_version()
    assert res["status"] == "PASS"
    assert "Python" in res["detail"]


def test_check_packages_all_available() -> None:
    res = _check_packages()
    assert res["status"] in ("PASS", "FAIL")
    assert "name" in res


def test_check_gemini_api_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = _check_gemini_api()
    assert res["status"] == "FAIL"
    assert "not set" in res["detail"]


def test_check_ntfy_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    res = _check_ntfy()
    assert res["status"] == "WARN"
    assert "unset" in res["detail"]


def test_check_disk_space_and_writable(tmp_path: pytest.TempPathFactory) -> None:
    p = str(tmp_path)
    res_disk = _check_disk_space(p)
    assert res_disk["status"] in ("PASS", "WARN")

    res_write = _check_project_dir_writable(p)
    assert res_write["status"] == "PASS"


def test_run_doctor_smoke(tmp_path: pytest.TempPathFactory) -> None:
    p = str(tmp_path)
    verification_dir = os.path.join(p, "verification")
    code, payload = run_doctor(project_dir=p, verification_dir=verification_dir)
    assert "checks" in payload
    assert len(payload["checks"]) >= 12
    assert any(c["name"] == "Screenshot Capture" for c in payload["checks"])
    assert os.path.exists(verification_dir)
    assert len(os.listdir(verification_dir)) == 1


def test_check_screenshot_capture_pass_flat_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Doctor _check_screenshot_capture matches selftest on pass, flat screen, and typed errors."""
    import io

    from PIL import Image, ImageDraw

    import core.desktop_tools as dt_mod
    import core.dpi as dpi_mod

    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: "per-monitor DPI aware")

    # 1. Pass case with real image dimensions
    varied = Image.new("RGB", (120, 60), (0, 0, 0))
    ImageDraw.Draw(varied).rectangle([5, 5, 110, 50], fill=(255, 255, 255))
    buf_ok = io.BytesIO()
    varied.save(buf_ok, format="PNG")

    class FakeDeskOk:
        def screenshot_png(self) -> bytes:
            return buf_ok.getvalue()

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskOk)
    res_ok = _check_screenshot_capture()
    assert res_ok["status"] == "PASS"
    assert res_ok["detail"] == "120x60 PNG captured"
    assert res_ok["fix_hint"] is None

    # 2. Flat image failure
    flat = Image.new("RGB", (120, 60), (64, 64, 64))
    buf_flat = io.BytesIO()
    flat.save(buf_flat, format="PNG")

    class FakeDeskFlat:
        def screenshot_png(self) -> bytes:
            return buf_flat.getvalue()

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskFlat)
    res_flat = _check_screenshot_capture()
    assert res_flat["status"] == "FAIL"
    assert "flat colour" in res_flat["detail"]

    # 3. OSError ("screen grab failed") surfaces redacted class/message + interactive desktop hint
    fake_secret = "sk-" + "proj-" + "FakeDoctorSecret1234567890"

    class FakeDeskErr:
        def screenshot_png(self) -> bytes:
            raise OSError(f"screen grab failed ({fake_secret})")

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskErr)
    res_err = _check_screenshot_capture()
    assert res_err["status"] == "FAIL"
    assert res_err["detail"].startswith("OSError: screen grab failed")
    assert fake_secret not in res_err["detail"]
    assert "[REDACTED]" in res_err["detail"]
    assert "interactive desktop" in (res_err["fix_hint"] or "").lower()


def test_doctor_interactive_desktop_pass_and_isolated_downgrade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
) -> None:
    """Doctor fails Interactive Desktop and downgrades kill/failsafe to WARN off Default desktop."""
    import json
    import types

    import core.doctor as doc_mod

    fake_user32 = types.SimpleNamespace(GetAsyncKeyState=lambda vk: 0)
    fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=fake_user32))
    monkeypatch.setattr(doc_mod, "ctypes", fake_ctypes)
    monkeypatch.setattr(doc_mod.sys, "platform", "win32")
    # pyautogui cannot even be imported on a machine with no display (CI); the check only reads FAILSAFE.
    monkeypatch.setitem(sys.modules, "pyautogui", types.SimpleNamespace(FAILSAFE=True))
    # With platform faked to win32, shutil.which would call Windows-only APIs; the checks only need "not found".
    monkeypatch.setattr(doc_mod.shutil, "which", lambda *a, **k: None)

    default_info = DesktopSessionInfo(
        platform="win32",
        session_id=1,
        session_name="Console",
        desktop_name="Default",
        interactive=True,
        detail="session=1, SESSIONNAME=Console, desktop=Default",
    )
    isolated_info = DesktopSessionInfo(
        platform="win32",
        session_id=3,
        session_name="Console",
        desktop_name="exebox-QAEJ1234",
        interactive=False,
        detail="session=3, SESSIONNAME=Console, desktop=exebox-QAEJ1234",
    )

    # 1. Interactive Default desktop -> PASS across desktop, hook, failsafe
    monkeypatch.setattr(doc_mod, "get_desktop_session", lambda: default_info)
    assert _check_interactive_desktop()["status"] == "PASS"
    assert _check_keyboard_hook()["status"] == "PASS"
    assert _check_pyautogui_failsafe()["status"] == "PASS"

    # 2. Isolated desktop -> FAIL Interactive Desktop with exact hint; hook & failsafe -> WARN
    monkeypatch.setattr(doc_mod, "get_desktop_session", lambda: isolated_info)
    desk_res = _check_interactive_desktop()
    hook_res = _check_keyboard_hook()
    fs_res = _check_pyautogui_failsafe()

    assert desk_res["status"] == "FAIL"
    assert "desktop=exebox-QAEJ1234" in desk_res["detail"]
    assert "session=3" in desk_res["detail"]
    assert "SESSIONNAME=Console" in desk_res["detail"]
    expected_hint = (
        "This terminal is running in an isolated desktop (exebox-QAEJ1234). "
        "Close it and run from a terminal started via the Start menu / Win+R on "
        "your local desktop, not from an IDE, agent, or sandbox terminal."
    )
    assert desk_res["fix_hint"] == expected_hint

    assert hook_res["status"] == "WARN"
    assert hook_res["detail"] == "unverified: not running on the interactive desktop"
    assert fs_res["status"] == "WARN"
    assert fs_res["detail"] == "unverified: not running on the interactive desktop"

    # 3. run_doctor records desktop_session in JSON payload
    monkeypatch.setattr(
        doc_mod,
        "_check_screenshot_capture",
        lambda: {
            "name": "Screenshot Capture",
            "status": "FAIL",
            "detail": "OSError: screen grab failed",
            "fix_hint": "local",
        },
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_display_and_dpi",
        lambda: (
            {"name": "Display Scaling & DPI", "status": "PASS", "detail": "ok", "fix_hint": None},
            {"name": "Monitor Count", "status": "PASS", "detail": "1", "fix_hint": None},
        ),
    )
    ver_dir = str(tmp_path / "ver")
    code, payload = run_doctor(project_dir=str(tmp_path), verification_dir=ver_dir)
    assert code == 1
    assert payload["desktop_session"]["desktop_name"] == "exebox-QAEJ1234"
    assert payload["desktop_session"]["session_id"] == 3
    assert payload["desktop_session"]["session_name"] == "Console"
    assert payload["desktop_session"]["interactive"] is False
    saved_files = os.listdir(ver_dir)
    assert len(saved_files) == 1
    saved = json.loads((tmp_path / "ver" / saved_files[0]).read_text(encoding="utf-8"))
    assert saved["desktop_session"] == payload["desktop_session"]
