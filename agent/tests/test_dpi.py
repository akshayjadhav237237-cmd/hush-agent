"""Unit tests for DPI awareness, canonical coordinate conversion, and selftest safety."""

from __future__ import annotations

import json
import os
from typing import Any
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
    assert (
        screenshot_to_screen(
            100,
            200,
            scale=2.0,
            offset_x=offset_x,
            offset_y=offset_y,
        )
        == expected
    )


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


def test_desktop_tools_click_physical_ignores_scaling_and_offsets() -> None:
    """DesktopTools.click_physical(x, y) clicks raw physical coordinates without scaling or offsets."""
    from PIL import Image

    mock_pyautogui = MagicMock()
    mock_pyautogui.screenshot.return_value = Image.new("RGB", (2560, 1440), color="blue")

    dt = DesktopTools(
        pyautogui=mock_pyautogui,
        dpi_scale=1.5,
        offset_x=-1920,
        offset_y=200,
    )
    dt.screenshot_png()
    assert dt._scale == 2.0

    res = dt.click_physical(1050, 800)
    assert res == "Clicked physical (1050,800)"
    mock_pyautogui.click.assert_called_once_with(1050, 800)

    dt_no_gui = DesktopTools(pyautogui=None)
    dt_no_gui.pyautogui = None
    assert dt_no_gui.click_physical(10, 20) == "pyautogui unavailable."


def test_selftest_check_display_pass_and_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_display() passes when pyautogui matches Windows metrics and fails on mismatch."""
    import sys
    import types

    import core.dpi as dpi_mod
    import core.selftest as st

    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: "per-monitor DPI aware")

    fake_pyautogui = types.SimpleNamespace(size=lambda: (1920, 1080))
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pyautogui)

    fake_user32 = types.SimpleNamespace(GetSystemMetrics=lambda idx: 1920 if idx == 0 else 1080)
    fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=fake_user32))
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)
    monkeypatch.setattr(st.sys, "platform", "win32")

    res_ok = st.check_display()
    assert res_ok.status == st.PASS
    assert "1920x1080" in res_ok.detail

    # Mismatch with Windows metrics -> FAIL
    fake_user32_mismatch = types.SimpleNamespace(GetSystemMetrics=lambda idx: 2560 if idx == 0 else 1440)
    monkeypatch.setitem(
        sys.modules,
        "ctypes",
        types.SimpleNamespace(windll=types.SimpleNamespace(user32=fake_user32_mismatch)),
    )
    res_fail = st.check_display()
    assert res_fail.status == st.FAIL
    assert "2560x1440" in res_fail.detail


def test_selftest_check_clipboard_pass_and_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_clipboard() verifies round-trip copy/paste using fake pyperclip."""
    import sys
    import types

    import core.selftest as st

    store = {"val": ""}
    fake_pyperclip = types.SimpleNamespace(
        copy=lambda text: store.__setitem__("val", text),
        paste=lambda: store["val"],
    )
    monkeypatch.setitem(sys.modules, "pyperclip", fake_pyperclip)
    assert st.check_clipboard().status == st.PASS

    fake_pyperclip_bad = types.SimpleNamespace(copy=lambda text: None, paste=lambda: "wrong")
    monkeypatch.setitem(sys.modules, "pyperclip", fake_pyperclip_bad)
    assert st.check_clipboard().status == st.FAIL


def test_selftest_check_screenshot_pass_and_flat(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_screenshot() calls make_dpi_aware() and detects non-flat vs flat images."""
    import io

    from PIL import Image, ImageDraw

    import core.desktop_tools as dt_mod
    import core.dpi as dpi_mod
    import core.selftest as st

    dpi_calls: list[str] = []
    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: dpi_calls.append("dpi") or "ok")

    varied = Image.new("RGB", (100, 50), (0, 0, 0))
    ImageDraw.Draw(varied).rectangle([10, 10, 80, 40], fill=(255, 255, 255))
    buf_ok = io.BytesIO()
    varied.save(buf_ok, format="PNG")

    class FakeDeskOk:
        def __init__(self, kill=None) -> None:
            self.kill = kill

        def screenshot_png(self) -> bytes:
            return buf_ok.getvalue()

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskOk)
    res_ok = st.check_screenshot()
    assert res_ok.status == st.PASS
    assert dpi_calls == ["dpi"]

    flat = Image.new("RGB", (100, 50), (128, 128, 128))
    buf_flat = io.BytesIO()
    flat.save(buf_flat, format="PNG")

    class FakeDeskFlat:
        def __init__(self, kill=None) -> None:
            pass

        def screenshot_png(self) -> bytes:
            return buf_flat.getvalue()

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskFlat)
    res_flat = st.check_screenshot()
    assert res_flat.status == st.FAIL
    assert "flat colour" in res_flat.detail


def test_selftest_check_screenshot_surfaces_redacted_exception_and_targeted_hints(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """check_screenshot() surfaces exception class/message, redacts secrets, saves JSON, and varies hint by type."""
    import json

    import core.desktop_tools as dt_mod
    import core.dpi as dpi_mod
    import core.selftest as st

    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: "per-monitor DPI aware")
    fake_secret = "AIza" + "SyFakeSecretToken_0123456789012345"

    def _run_with_exc(exc: BaseException) -> st.Result:
        class FakeDeskErr:
            def __init__(self, kill=None) -> None:
                pass

            def screenshot_png(self) -> bytes:
                raise exc

        monkeypatch.setattr(dt_mod, "DesktopTools", FakeDeskErr)
        return st.check_screenshot()

    # 1. OSError ("screen grab failed") with accidental secret -> redacted + inactive-desktop hint
    res_os = _run_with_exc(OSError(f"screen grab failed near {fake_secret}"))
    assert res_os.status == st.FAIL
    assert res_os.detail.startswith("OSError: screen grab failed")
    assert fake_secret not in res_os.detail
    assert "[REDACTED]" in res_os.detail
    assert "interactive desktop" in res_os.hint.lower()

    # Verify selftest_{stamp}.json captures the same redacted detail and hint.
    monkeypatch.setattr(st, "check_display", lambda: st.Result("display", st.PASS, "ok"))
    monkeypatch.setattr(st, "check_clipboard", lambda: st.Result("clipboard", st.PASS, "ok"))
    monkeypatch.setattr(st, "check_tools", lambda: [st.Result("chrome installed", st.PASS, "ok")])
    monkeypatch.setattr(st, "check_api_key", lambda: st.Result("GEMINI_API_KEY", st.PASS, "ok"))
    code = st.run_selftest("basic", out_dir=str(tmp_path))
    assert code == 1
    files = [f for f in os.listdir(tmp_path) if f.startswith("selftest_") and f.endswith(".json")]
    assert len(files) == 1
    saved = json.loads((tmp_path / files[0]).read_text(encoding="utf-8"))
    shot_entry = next(r for r in saved["results"] if r["name"] == "screenshot")
    assert shot_entry["status"] == "FAIL"
    assert shot_entry["detail"].startswith("OSError: screen grab failed")
    assert fake_secret not in json.dumps(saved)

    # 2. ImportError -> missing package hint
    res_imp = _run_with_exc(ImportError("No module named 'pyscreeze'"))
    assert res_imp.status == st.FAIL
    assert "ImportError: No module named 'pyscreeze'" in res_imp.detail
    assert "pip install pyautogui pillow" in res_imp.hint

    # 3. AttributeError / TypeError -> Pillow/pyscreeze version mismatch hint
    res_attr = _run_with_exc(AttributeError("module 'PIL.ImageGrab' has no attribute 'grab'"))
    assert res_attr.status == st.FAIL
    assert "AttributeError:" in res_attr.detail
    assert "version mismatch" in res_attr.hint.lower()

    # 4. RuntimeError("pyautogui unavailable") -> install/session hint
    res_rt = _run_with_exc(RuntimeError("pyautogui is not available"))
    assert res_rt.status == st.FAIL
    assert "RuntimeError: pyautogui is not available" in res_rt.detail
    assert "pip install -r requirements.txt" in res_rt.hint


def test_selftest_check_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_tools() reports PASS/FAIL for chrome, antigravity, and graphify."""
    import core.antigravity_driver as ag_mod
    import core.browser_driver as bd_mod
    import core.selftest as st

    monkeypatch.setattr(bd_mod, "find_chrome_binary", lambda: r"C:\Fake\chrome.exe")
    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: None)
    monkeypatch.setattr(st.shutil, "which", lambda name: r"C:\Fake\graphify.exe" if name == "graphify" else None)

    results = {r.name: r for r in st.check_tools()}
    assert results["chrome installed"].status == st.PASS
    assert results["antigravity installed"].status == st.FAIL
    assert results["graphify installed"].status == st.PASS


def test_selftest_check_model_skip_and_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_model() skips without GEMINI_API_KEY and passes text/tool/vision with fake genai."""
    import sys
    import types

    import core.selftest as st

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    skipped = st.check_model()
    assert len(skipped) == 1 and skipped[0].status == st.SKIP

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

    class FakeModels:
        def generate_content(self, model: str, contents: object, config: object = None) -> object:
            if config is not None:
                part = types.SimpleNamespace(function_call=types.SimpleNamespace(name="echo"))
                cand = types.SimpleNamespace(content=types.SimpleNamespace(parts=[part]))
                return types.SimpleNamespace(candidates=[cand])
            if isinstance(contents, list):
                return types.SimpleNamespace(text="red")
            return types.SimpleNamespace(text="OK")

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = FakeModels()

    fake_types = types.SimpleNamespace(
        Tool=lambda **kw: kw,
        FunctionDeclaration=lambda **kw: kw,
        GenerateContentConfig=lambda **kw: kw,
        Part=types.SimpleNamespace(from_bytes=lambda **kw: kw),
    )
    fake_genai = types.SimpleNamespace(Client=FakeClient, types=fake_types)
    fake_google = types.SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    results = st.check_model()
    assert len(results) == 3
    assert all(r.status == st.PASS for r in results)


def test_selftest_check_chrome_and_kill_propagation(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_chrome() passes kill=kill to BrowserDriver, closes driver, and handles errors."""
    import core.selftest as st

    seen: dict[str, object] = {"closed": False, "kill": None}

    class FakeBrowser:
        port = 9222
        profile_dir = "fake-profile"

        def ensure_browser(self) -> None:
            pass

        def close(self) -> None:
            seen["closed"] = True

    def fake_driver(kill=None) -> FakeBrowser:
        seen["kill"] = kill
        return FakeBrowser()

    sentinel_kill = object()
    monkeypatch.setattr(st, "_driver", fake_driver)
    res = st.check_chrome(kill=sentinel_kill)
    assert res[0].status == st.PASS
    assert seen["kill"] is sentinel_kill
    assert seen["closed"] is True


def test_selftest_aborts_cleanly_on_kill_switch_and_failsafe(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """run_selftest() stops remaining stages and returns EXIT_KILL / EXIT_FAILSAFE on abort."""
    import core.selftest as st
    from core.constants import EXIT_FAILSAFE, EXIT_KILL

    class FakeKill:
        def __init__(self, initial: bool = False) -> None:
            self.flag = initial

        def is_set(self) -> bool:
            return self.flag

    class FailSafeException(Exception):
        pass

    # 1) Kill switch triggered mid-run after stage 1 -> stage 2 must not execute
    kill = FakeKill(initial=False)
    visited: list[str] = []

    def stage_basic(kill=None):
        visited.append("basic")
        kill.flag = True
        return [st.Result("basic", st.PASS, "ok")]

    def stage_model(kill=None):
        visited.append("model")
        return [st.Result("model", st.PASS, "ok")]

    monkeypatch.setitem(st.RUNNERS, "basic", stage_basic)
    monkeypatch.setitem(st.RUNNERS, "model", stage_model)
    code_kill = st.run_selftest("all", out_dir=str(tmp_path), kill=kill)
    assert code_kill == EXIT_KILL
    assert visited == ["basic"]

    # 2) FailSafeException raised inside check_chrome propagates out of check_chrome
    #    and aborts run_selftest("all") cleanly with EXIT_FAILSAFE
    class FailingBrowser:
        def ensure_browser(self) -> None:
            raise FailSafeException("corner slam")

        def close(self) -> None:
            pass

    monkeypatch.setattr(st, "_driver", lambda kill=None: FailingBrowser())
    with pytest.raises(FailSafeException):
        st.check_chrome()

    visited_fs: list[str] = []
    monkeypatch.setitem(
        st.RUNNERS, "basic", lambda kill=None: visited_fs.append("basic") or [st.Result("basic", st.PASS, "ok")]
    )
    monkeypatch.setitem(
        st.RUNNERS, "model", lambda kill=None: visited_fs.append("model") or [st.Result("model", st.PASS, "ok")]
    )
    monkeypatch.setitem(st.RUNNERS, "chrome", st.check_chrome)
    monkeypatch.setitem(
        st.RUNNERS, "claude", lambda kill=None: visited_fs.append("claude") or [st.Result("claude", st.PASS, "ok")]
    )

    code_fs = st.run_selftest("all", out_dir=str(tmp_path))
    assert code_fs == EXIT_FAILSAFE
    assert visited_fs == ["basic", "model"]


def test_selftest_check_antigravity_passes_kill_to_drivers(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """check_antigravity() passes kill=kill into DesktopTools and AntigravityDriver."""
    import core.antigravity_driver as ag_mod
    import core.desktop_tools as dt_mod
    import core.dpi as dpi_mod
    import core.selftest as st

    ag_dir = tmp_path / "hush-ag-kill"
    ag_dir.mkdir()
    seen: dict[str, object] = {}

    class FakeKill:
        def is_set(self) -> bool:
            return False

    fake_kill = FakeKill()
    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "fake-agy.exe")
    monkeypatch.setattr(st.tempfile, "mkdtemp", lambda prefix="": str(ag_dir))
    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: "ok")
    monkeypatch.setattr(st, "_ask", lambda msg: "")

    class FakeDesktop:
        def __init__(self, kill=None) -> None:
            seen["desktop_kill"] = kill

    class FakeAG:
        def __init__(self, desk, ask_human=None, kill=None) -> None:
            seen["ag_kill"] = kill

        def open_workspace(self, folder: str) -> str:
            return "ok"

        def submit_prompt(self, prompt: str) -> str:
            return "ok"

        def wait_completion(
            self, folder: str, stable_seconds: int = 15, timeout_seconds: int = 240, **_kwargs: object
        ) -> bool:
            with open(os.path.join(folder, "hello.txt"), "w", encoding="utf-8") as f:
                f.write("hi")
            return True

    monkeypatch.setattr(dt_mod, "DesktopTools", FakeDesktop)
    monkeypatch.setattr(ag_mod, "AntigravityDriver", FakeAG)

    res = st.check_antigravity(kill=fake_kill)
    assert res[0].status == st.PASS
    assert seen["desktop_kill"] is fake_kill
    assert seen["ag_kill"] is fake_kill
    assert not os.path.exists(ag_dir)


def test_selftest_basic_interactive_desktop_check_and_json_evidence(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """selftest basic checks Interactive Desktop, keeps full hint, and writes desktop_session JSON."""
    import core.selftest as st
    from core.desktop_session import DesktopSessionInfo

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
        desktop_name="exebox-TEST99",
        interactive=False,
        detail="session=3, SESSIONNAME=Console, desktop=exebox-TEST99",
    )

    monkeypatch.setattr(st, "get_desktop_session", lambda: default_info)
    ok_res = st.check_interactive_desktop()
    assert ok_res.status == st.PASS
    assert "desktop=Default" in ok_res.detail

    monkeypatch.setattr(st, "get_desktop_session", lambda: isolated_info)
    monkeypatch.setattr(st, "check_display", lambda: st.Result("display", st.PASS, "ok"))
    monkeypatch.setattr(st, "check_clipboard", lambda: st.Result("clipboard", st.PASS, "ok"))
    monkeypatch.setattr(st, "check_screenshot", lambda kill=None: st.Result("screenshot", st.PASS, "ok"))
    monkeypatch.setattr(st, "check_tools", lambda: [st.Result("chrome installed", st.PASS, "ok")])
    monkeypatch.setattr(st, "check_api_key", lambda: st.Result("GEMINI_API_KEY", st.PASS, "ok"))

    code = st.run_selftest("basic", out_dir=str(tmp_path))
    assert code == 1
    files = [f for f in os.listdir(tmp_path) if f.startswith("selftest_") and f.endswith(".json")]
    assert len(files) == 1
    saved = json.loads((tmp_path / files[0]).read_text(encoding="utf-8"))
    assert saved["desktop_session"]["desktop_name"] == "exebox-TEST99"
    assert saved["desktop_session"]["session_id"] == 3
    assert saved["desktop_session"]["session_name"] == "Console"
    assert saved["desktop_session"]["interactive"] is False

    desk_row = next(r for r in saved["results"] if r["name"] == "Interactive Desktop")
    assert desk_row["status"] == st.FAIL
    assert desk_row["hint"] == (
        "This terminal is running in an isolated desktop (exebox-TEST99). "
        "Close it and run from a terminal started via the Start menu / Win+R on "
        "your local desktop, not from an IDE, agent, or sandbox terminal."
    )
