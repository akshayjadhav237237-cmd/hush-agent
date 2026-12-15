"""Behaviour tests for T2 lowest-coverage modules: shell_tool, desktop_session, and doctor."""

from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core import desktop_session, doctor
from core.shell_tool import ShellTool


# ---------------------------------------------------------------------------
# 1. core.shell_tool
# ---------------------------------------------------------------------------


def test_shell_tool_cleanup_kills_hung_processes(tmp_path: Path) -> None:
    tool = ShellTool(str(tmp_path))
    proc_hung = MagicMock()
    proc_hung.wait.side_effect = subprocess.TimeoutExpired(cmd="python", timeout=2)
    proc_ok = MagicMock()
    tool.active_processes = [proc_hung, proc_ok]

    tool.cleanup()

    proc_hung.terminate.assert_called_once()
    proc_hung.kill.assert_called_once()
    proc_ok.terminate.assert_called_once()
    proc_ok.kill.assert_not_called()
    assert tool.active_processes == []


def test_shell_tool_builtins_error_branches_and_bad_syntax(tmp_path: Path) -> None:
    tool = ShellTool(str(tmp_path))

    assert "outside the project folder" in tool._builtin("dir", ["../outside"])
    assert tool._builtin("dir", ["missing_dir"]) == "Not a folder: missing_dir"
    assert tool._builtin("type", []) == "type needs a file name"
    assert tool._builtin("type", ["nope.txt"]) == "File not found: nope.txt"
    assert tool._builtin("mkdir", []) == "mkdir needs a folder name"
    assert tool._builtin("unknown_cmd", []) == "Unsupported built-in: unknown_cmd"

    # Unclosed quote -> ValueError from shlex.split -> blocked cleanly
    assert tool.run_cmd('echo "unclosed quote') == "BLOCKED: invalid command syntax"


def test_shell_tool_popen_timeout_not_found_and_os_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tool = ShellTool(str(tmp_path), timeout=3)
    if sys.platform == "win32":
        monkeypatch.setattr("core.shell_tool.shutil.which", lambda name: f"C:/bin/{name}.cmd")

    # 1. FileNotFoundError
    monkeypatch.setattr(subprocess, "Popen", MagicMock(side_effect=FileNotFoundError("no npm")))
    assert "Command not found:" in tool.run_cmd("npm --version")

    # 2. TimeoutExpired terminates process and removes it from active_processes
    hung = MagicMock()
    hung.communicate.side_effect = subprocess.TimeoutExpired(cmd="npm", timeout=3)
    monkeypatch.setattr(subprocess, "Popen", MagicMock(return_value=hung))
    res_to = tool.run_cmd("npm --version")
    assert res_to == "Command timed out after 3s."
    hung.terminate.assert_called_once()
    assert tool.active_processes == []

    # 3. Generic OSError terminates process if already started
    broken = MagicMock()
    broken.communicate.side_effect = OSError("pipe broken")
    monkeypatch.setattr(subprocess, "Popen", MagicMock(return_value=broken))
    res_err = tool.run_cmd("npm --version")
    assert "Execution error: pipe broken" in res_err
    broken.terminate.assert_called_once()
    assert tool.active_processes == []


# ---------------------------------------------------------------------------
# 2. core.desktop_session
# ---------------------------------------------------------------------------


def _make_fake_ctypes(
    *,
    desktop_name: str = "Default",
    session_id: int = 1,
    active_console_id: int | None = 1,
    pid_ok: bool = True,
    uoi_ok: bool = True,
    wts_raises: bool = False,
) -> Any:
    class Buf:
        def __init__(self, n: int) -> None:
            self.value = desktop_name
            self._n = n

    class UInt:
        def __init__(self) -> None:
            self.value = 0

    def process_id_to_session_id(_pid: int, out_ref: Any) -> int:
        out_ref[0].value = session_id
        return 1 if pid_ok else 0

    def get_user_obj_info(_h: Any, _idx: int, buf: Any, _sz: int, _needed: Any) -> int:
        return 1 if uoi_ok else 0

    k32 = types.SimpleNamespace(
        ProcessIdToSessionId=process_id_to_session_id,
        GetCurrentThreadId=lambda: 777,
    )
    if wts_raises:
        k32.WTSGetActiveConsoleSessionId = MagicMock(side_effect=OSError("wts down"))
    elif active_console_id is not None:
        k32.WTSGetActiveConsoleSessionId = lambda: active_console_id

    u32 = types.SimpleNamespace(
        GetThreadDesktop=lambda _tid: 12345,
        GetUserObjectInformationW=get_user_obj_info,
    )

    return types.SimpleNamespace(
        __name__="fake_ctypes",
        windll=types.SimpleNamespace(kernel32=k32, user32=u32),
        c_uint32=UInt,
        byref=lambda obj: [obj],
        create_unicode_buffer=Buf,
        sizeof=lambda obj: obj._n,
    )


def test_desktop_session_windows_fake_ctypes_missing_dll_rdp_and_errors() -> None:
    # Missing user32 -> ("unknown", non-interactive)
    bad_mod = types.SimpleNamespace(__name__="fake", windll=types.SimpleNamespace(kernel32=None, user32=None))
    info_bad = desktop_session.get_desktop_session(
        ctypes_module=bad_mod, platform="win32", env={"SESSIONNAME": "Console"}, pid=100
    )
    assert info_bad.interactive is False
    assert info_bad.desktop_name == "unknown"

    # RDP session on Default desktop with active session mismatch fallback handled
    fake_rdp = _make_fake_ctypes(desktop_name="Default", session_id=2, active_console_id=1, wts_raises=True)
    info_rdp = desktop_session.get_desktop_session(
        ctypes_module=fake_rdp, platform="win32", env={"SESSIONNAME": "RDP-Tcp#0"}, pid=100
    )
    assert info_rdp.interactive is True
    assert info_rdp.desktop_name == "Default"

    # Isolated desktop ("exebox-123") -> non-interactive even on Console
    fake_iso = _make_fake_ctypes(desktop_name="exebox-123", session_id=1, active_console_id=1)
    info_iso = desktop_session.get_desktop_session(
        ctypes_module=fake_iso, platform="win32", env={"SESSIONNAME": "Console"}, pid=100
    )
    assert info_iso.interactive is False

    # Exception raised inside query never escapes
    boom_mod = types.SimpleNamespace(__name__="fake", windll=MagicMock())
    boom_mod.windll.kernel32.ProcessIdToSessionId.side_effect = RuntimeError("access denied")
    info_err = desktop_session.get_desktop_session(
        ctypes_module=boom_mod, platform="win32", env={"SESSIONNAME": "Console"}, pid=100
    )
    assert info_err.interactive is False
    assert info_err.desktop_name == "unknown"


# ---------------------------------------------------------------------------
# 3. core.doctor (mocked only: no real network, Win32, or OS clipboard)
# ---------------------------------------------------------------------------


def test_doctor_ntfy_display_dpi_graphify_clipboard_and_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 1. _check_ntfy: 200 -> PASS, 500 -> WARN, exception -> WARN
    monkeypatch.setenv("NTFY_TOPIC", "hush-test-topic")
    mock_requests = types.SimpleNamespace(post=MagicMock(return_value=types.SimpleNamespace(status_code=200)))
    monkeypatch.setitem(sys.modules, "requests", mock_requests)
    assert doctor._check_ntfy()["status"] == "PASS"

    mock_requests.post.return_value = types.SimpleNamespace(status_code=503)
    assert doctor._check_ntfy()["status"] == "WARN"

    mock_requests.post.side_effect = RuntimeError("timeout")
    assert doctor._check_ntfy()["status"] == "WARN"
    monkeypatch.delenv("NTFY_TOPIC", raising=False)

    # 2. _check_display_and_dpi: fake 125% DPI and 2 monitors on win32 -> both WARN
    fake_pya = types.SimpleNamespace(size=lambda: types.SimpleNamespace(width=1920, height=1080))
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pya)
    monkeypatch.setattr(doctor.sys, "platform", "win32")
    fake_u32 = types.SimpleNamespace(
        GetDpiForSystem=lambda: 120,
        GetSystemMetrics=lambda _idx: 2,
    )
    monkeypatch.setattr(doctor.ctypes, "windll", types.SimpleNamespace(user32=fake_u32), raising=False)
    dpi_res, mon_res = doctor._check_display_and_dpi()
    assert dpi_res["status"] == "WARN"
    assert "125% DPI scaling" in dpi_res["detail"]
    assert mon_res["status"] == "WARN"
    assert "2 monitors detected" in mon_res["detail"]

    # 3. _check_graphify finds graphify via uv tool list
    monkeypatch.setattr(doctor, "find_graphify", lambda: None)
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: types.SimpleNamespace(stdout="graphifyy v0.3.0\n", returncode=0),
    )
    g_res = doctor._check_graphify()
    assert g_res["status"] == "PASS"
    assert "uv tool list" in g_res["detail"]

    # 4. _check_clipboard with mocked pyperclip (pass and mismatch)
    store: dict[str, str] = {"val": "orig"}

    def fake_copy(s: str) -> None:
        store["val"] = s

    fake_clip = types.SimpleNamespace(copy=fake_copy, paste=lambda: store["val"])
    monkeypatch.setitem(sys.modules, "pyperclip", fake_clip)
    assert doctor._check_clipboard()["status"] == "PASS"
    assert store["val"] == "orig"

    bad_clip = types.SimpleNamespace(copy=lambda _s: None, paste=lambda: "wrong")
    monkeypatch.setitem(sys.modules, "pyperclip", bad_clip)
    assert doctor._check_clipboard()["status"] == "FAIL"

    # 5. _check_disk_space (WARN / FAIL / exception) and _check_project_dir_writable (missing)
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=int(1.0 * 1024**3)))
    assert doctor._check_disk_space(str(tmp_path))["status"] == "WARN"

    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=int(0.1 * 1024**3)))
    assert doctor._check_disk_space(str(tmp_path))["status"] == "FAIL"

    monkeypatch.setattr(doctor.shutil, "disk_usage", MagicMock(side_effect=OSError("no device")))
    assert doctor._check_disk_space(str(tmp_path))["status"] == "WARN"

    missing_dir = tmp_path / "does_not_exist"
    assert doctor._check_project_dir_writable(str(missing_dir))["status"] == "FAIL"
