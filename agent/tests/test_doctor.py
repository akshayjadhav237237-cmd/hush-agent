"""Unit tests for Hush environment doctor."""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch
import pytest

from core.cli import parse_args, main
from core.doctor import (
    TOS_WARNING,
    _check_python_version,
    _check_packages,
    _check_gemini_api,
    _check_ntfy,
    _check_display_and_dpi,
    _check_screenshot_capture,
    _check_chrome,
    _check_graphify,
    _check_clipboard,
    _check_keyboard_hook,
    _check_pyautogui_failsafe,
    _check_antigravity,
    _check_disk_space,
    _check_project_dir_writable,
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
