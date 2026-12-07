"""Unit tests for DPI awareness, canonical coordinate conversion, and selftest safety."""
from __future__ import annotations

import json
import os
from unittest.mock import MagicMock

import pytest

from core.desktop_tools import SHOT_WIDTH, DesktopTools
from core.dpi import make_dpi_aware, screenshot_to_screen


def test_make_dpi_aware_non_windows_skipped() -> None:
    """make_dpi_aware() is a no-op off Windows."""
    assert make_dpi_aware(platform="linux") == "not windows: skipped"
    assert make_dpi_aware(platform="darwin") == "not windows: skipped"


def test_make_dpi_aware_per_monitor_success() -> None:
    """make_dpi_aware() prefers SetProcessDpiAwareness(2) when available."""
    calls: list[int] = []

    class Shcore:
        def SetProcessDpiAwareness(self, value: int) -> None:
            calls.append(value)

    class Windll:
        shcore = Shcore()
        user32 = object()

    class FakeCtypes:
        windll = Windll()

    res = make_dpi_aware(ctypes_module=FakeCtypes(), platform="win32")
    assert res == "per-monitor DPI aware"
    assert calls == [2]


@pytest.mark.parametrize("ret_val,expected", [(1, "system DPI aware"), (True, "system DPI aware")])
def test_make_dpi_aware_fallback_set_process_dpi_aware_true(ret_val: int | bool, expected: str) -> None:
    """Fallback SetProcessDPIAware() returning truthy reports system DPI aware."""
    class Shcore:
        def SetProcessDpiAwareness(self, value: int) -> None:
            raise OSError("unavailable")

    class User32:
        def SetProcessDPIAware(self) -> int | bool:
            return ret_val

    class Windll:
        shcore = Shcore()
        user32 = User32()

    class FakeCtypes:
        windll = Windll()

    assert make_dpi_aware(ctypes_module=FakeCtypes(), platform="win32") == expected


@pytest.mark.parametrize("ret_val", [0, False])
def test_make_dpi_aware_fallback_set_process_dpi_aware_false(ret_val: int | bool) -> None:
    """Fallback SetProcessDPIAware() returning 0/False must not claim system DPI aware."""
    class Shcore:
        def SetProcessDpiAwareness(self, value: int) -> None:
            raise AttributeError("no shcore")

    class User32:
        def SetProcessDPIAware(self) -> int | bool:
            return ret_val

    class Windll:
        shcore = Shcore()
        user32 = User32()

    class FakeCtypes:
        windll = Windll()

    res = make_dpi_aware(ctypes_module=FakeCtypes(), platform="win32")
    assert "system DPI aware" not in res
    assert "unchanged" in res


@pytest.mark.parametrize(
    "dpi_pct,x,y,expected",
    [
        (100, 100, 200, (100, 200)),
        (125, 100, 200, (125, 250)),
        (150, 100, 200, (150, 300)),
    ],
)
def test_screenshot_to_screen_dpi_scaling(dpi_pct: int, x: int, y: int, expected: tuple[int, int]) -> None:
    """screenshot_to_screen() applies 100%, 125%, and 150% DPI scaling accurately."""
    dpi_scale = dpi_pct / 100.0
    assert screenshot_to_screen(x, y, dpi_scale=dpi_scale) == expected


def test_screenshot_to_screen_downscaled_capture() -> None:
    """screenshot_to_screen() maps downscaled 1280px coordinates back to native resolution."""
    # 1280x720 screenshot -> 2560x1440 screen (2x)
    assert screenshot_to_screen(
        640,
        360,
        screenshot_width=1280,
        screenshot_height=720,
        screen_width=2560,
        screen_height=1440,
    ) == (1280, 720)

    # 1280x800 screenshot -> 1920x1200 screen (1.5x) with 125% DPI factor
    assert screenshot_to_screen(
        400,
        200,
        dpi_scale=1.25,
        screenshot_width=1280,
        screenshot_height=800,
        screen_width=1920,
        screen_height=1200,
    ) == (750, 375)


@pytest.mark.parametrize(
    "offset_x,offset_y,expected",
    [
        (0, 0, (200, 400)),
        (1920, 0, (2120, 400)),
        (2560, 1080, (2760, 1480)),
        (-1920, 0, (-1720, 400)),
        (-1920, -1080, (-1720, -680)),
    ],
)
def test_screenshot_to_screen_multimonitor_offsets(
    offset_x: int,
    offset_y: int,
    expected: tuple[int, int],
) -> None:
    """screenshot_to_screen() supports positive and negative multi-monitor offsets."""
    assert screenshot_to_screen(
        100,
        200,
        scale=2.0,
        offset_x=offset_x,
        offset_y=offset_y,
    ) == expected


def test_screenshot_to_screen_rejects_invalid_scales() -> None:
    """Non-positive scale, dpi_scale, or dimensions raise ValueError."""
    with pytest.raises(ValueError):
        screenshot_to_screen(10, 10, scale=0)
    with pytest.raises(ValueError):
        screenshot_to_screen(10, 10, dpi_scale=-1.0)
    with pytest.raises(ValueError):
        screenshot_to_screen(10, 10, screenshot_width=0, screen_width=1920)


def test_desktop_tools_click_delegates_to_canonical_converter(monkeypatch: pytest.MonkeyPatch) -> None:
    """DesktopTools.click() routes through core.dpi.screenshot_to_screen with downscale, DPI, and offsets."""
    from PIL import Image
    import core.desktop_tools as dt_mod

    mock_pyautogui = MagicMock()
    # 2560x1440 screen -> downscaled to SHOT_WIDTH=1280 (2x)
    mock_pyautogui.screenshot.return_value = Image.new("RGB", (2560, 1440), color="white")

    captured_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def spy_converter(*args: object, **kwargs: object) -> tuple[int, int]:
        captured_calls.append((args, kwargs))
        return screenshot_to_screen(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(dt_mod, "screenshot_to_screen", spy_converter)

    dt = DesktopTools(
        pyautogui=mock_pyautogui,
        dpi_scale=1.25,
        offset_x=-1920,
        offset_y=100,
    )
    dt.screenshot_png()
    res = dt.click(100, 200)

    assert res == "Clicked (100,200)"
    assert len(captured_calls) == 1
    args, kwargs = captured_calls[0]
    assert args == (100, 200)
    assert kwargs["screenshot_width"] == SHOT_WIDTH
    assert kwargs["screenshot_height"] == 720
    assert kwargs["screen_width"] == 2560
    assert kwargs["screen_height"] == 1440
    assert kwargs["dpi_scale"] == 1.25
    assert kwargs["offset_x"] == -1920
    assert kwargs["offset_y"] == 100
    # 100 * 2.0 * 1.25 - 1920 = -1670; 200 * 2.0 * 1.25 + 100 = 600
    mock_pyautogui.click.assert_called_once_with(-1670, 600)


def test_selftest_check_antigravity_dpi_and_tempdir_cleanup(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """check_antigravity() calls make_dpi_aware() and removes its temp dir in finally."""
    import core.antigravity_driver as ag_mod
    import core.dpi as dpi_mod
    import core.selftest as st

    ag_dir = tmp_path / "hush-ag-fake"
    ag_dir.mkdir()
    dpi_calls: list[str] = []

    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "fake-agy.exe")
    monkeypatch.setattr(st.tempfile, "mkdtemp", lambda prefix="": str(ag_dir))
    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: dpi_calls.append("called") or "per-monitor DPI aware")
    monkeypatch.setattr(st, "_ask", lambda msg: "")

    class FakeAGDriver:
        def __init__(self, desk, ask_human=None) -> None:
            pass

        def open_workspace(self, folder: str) -> str:
            raise RuntimeError("boom with AIzaSyDummySecretToken123456789012345")

    monkeypatch.setattr(ag_mod, "AntigravityDriver", FakeAGDriver)
    monkeypatch.setattr("core.desktop_tools.DesktopTools", lambda: MagicMock())

    results = st.check_antigravity()
    assert dpi_calls == ["called"]
    assert not os.path.exists(ag_dir)
    assert results[0].status == st.FAIL
    assert "AIzaSy" not in results[0].detail
    assert "[REDACTED]" in results[0].detail


def test_selftest_redacts_chat_excerpt_and_json_output(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """run_selftest() and _check_chat() redact secrets in stdout and selftest JSON."""
    import core.selftest as st

    secret = "AIzaSySecretKeyForTestingOnly1234567890"

    class FakeDriver:
        selectors = {"claude": {"reply_text": ["x"]}}

        def navigate_app(self, app: str) -> object:
            return object()

        def send_prompt(self, app: str, prompt: str) -> None:
            pass

        def wait_done(self, app: str, timeout_seconds: int = 180) -> bool:
            return True

        def _latest_reply_text(self, page: object, sel: object) -> str:
            return f"reply contains {secret} " + ("x" * 250)

        def close(self) -> None:
            pass

    monkeypatch.setattr(st, "_driver", lambda: FakeDriver())
    monkeypatch.setitem(st.RUNNERS, "claude", lambda: st._check_chat("claude"))

    code = st.run_selftest("claude", out_dir=str(tmp_path))
    assert code == 1
    out = capsys.readouterr().out
    assert secret not in out
    assert "[REDACTED]" in out

    files = [f for f in os.listdir(tmp_path) if f.startswith("selftest_")]
    assert len(files) == 1
    payload = json.loads((tmp_path / files[0]).read_text(encoding="utf-8"))
    detail = payload["results"][0]["detail"]
    assert secret not in detail
    assert "[REDACTED]" in detail
    assert len(detail) <= 200
