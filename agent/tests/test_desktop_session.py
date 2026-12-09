"""Mocked unit tests for core/desktop_session.py (no real Win32 calls)."""
from __future__ import annotations

import ctypes
from types import SimpleNamespace
from typing import Any

import pytest

from core.desktop_session import (
    UOI_NAME,
    allow_non_interactive_for_tests,
    get_desktop_session,
    is_interactive_desktop,
    non_interactive_desktop_hint,
)


def _make_fake_ctypes(
    *,
    desktop_name: str = "Default",
    session_id: int = 1,
    active_console_id: int | None = 1,
    desktop_ok: bool = True,
    desktop_handle: int = 1234,
    raise_on: str | None = None,
) -> Any:
    class FakeKernel32:
        def GetCurrentThreadId(self) -> int:
            if raise_on == "GetCurrentThreadId":
                raise OSError("thread id failed")
            return 42

        def ProcessIdToSessionId(self, _pid: int, out_ptr: Any) -> int:
            if raise_on == "ProcessIdToSessionId":
                raise OSError("session id failed")
            out_ptr._obj.value = session_id
            return 1

    if active_console_id is not None:
        FakeKernel32.WTSGetActiveConsoleSessionId = lambda self: active_console_id  # type: ignore[attr-defined]

    class FakeUser32:
        def GetThreadDesktop(self, _tid: int) -> int:
            if raise_on == "GetThreadDesktop":
                raise OSError("desktop lookup failed")
            return desktop_handle

        def GetUserObjectInformationW(
            self, _hdesk: int, info_idx: int, buf: Any, _size: int, needed_ptr: Any
        ) -> int:
            assert info_idx == UOI_NAME
            if raise_on == "GetUserObjectInformationW":
                raise OSError("uoi failed")
            if not desktop_ok:
                return 0
            buf.value = desktop_name
            needed_ptr._obj.value = len(desktop_name) * 2
            return 1

    return SimpleNamespace(
        __name__="fake_ctypes",
        windll=SimpleNamespace(kernel32=FakeKernel32(), user32=FakeUser32()),
        c_uint32=ctypes.c_uint32,
        byref=ctypes.byref,
        create_unicode_buffer=ctypes.create_unicode_buffer,
        sizeof=ctypes.sizeof,
    )


def test_default_console_and_rdp_desktops_are_interactive() -> None:
    fake_ct = _make_fake_ctypes(desktop_name="Default", session_id=1, active_console_id=1)
    info = get_desktop_session(
        ctypes_module=fake_ct, platform="win32", env={"SESSIONNAME": "Console"}
    )
    assert info.interactive is True
    assert info.desktop_name == "Default"
    assert info.session_id == 1
    assert info.session_name == "Console"
    assert "session=1" in info.detail

    # Case-insensitive "default" and active RDP session also qualify.
    fake_rdp = _make_fake_ctypes(desktop_name="default", session_id=2, active_console_id=1)
    assert (
        is_interactive_desktop(
            ctypes_module=fake_rdp, platform="win32", env={"SESSIONNAME": "RDP-Tcp#0"}
        )
        is True
    )


def test_isolated_sandbox_and_disconnected_sessions_not_interactive() -> None:
    fake_exebox = _make_fake_ctypes(
        desktop_name="exebox-QAEJ1234", session_id=3, active_console_id=3
    )
    info = get_desktop_session(
        ctypes_module=fake_exebox, platform="win32", env={"SESSIONNAME": "Console"}
    )
    assert info.interactive is False
    assert info.desktop_name == "exebox-QAEJ1234"
    assert info.session_id == 3
    hint = non_interactive_desktop_hint(info.desktop_name)
    assert "exebox-QAEJ1234" in hint
    assert "Start menu / Win+R" in hint

    # Services or detached console session must also return False even on Default desktop.
    fake_default = _make_fake_ctypes(desktop_name="Default", session_id=3, active_console_id=1)
    assert (
        is_interactive_desktop(
            ctypes_module=fake_default, platform="win32", env={"SESSIONNAME": "Services"}
        )
        is False
    )
    assert (
        is_interactive_desktop(
            ctypes_module=fake_default, platform="win32", env={"SESSIONNAME": "Console"}
        )
        is False
    )


def test_api_failure_never_raises_and_returns_unknown_not_interactive() -> None:
    for err_point in (
        "GetCurrentThreadId",
        "ProcessIdToSessionId",
        "GetThreadDesktop",
        "GetUserObjectInformationW",
    ):
        fake_ct = _make_fake_ctypes(raise_on=err_point)
        info = get_desktop_session(
            ctypes_module=fake_ct, platform="win32", env={"SESSIONNAME": "Console"}
        )
        assert info.interactive is False
        assert info.desktop_name == "unknown" if err_point != "ProcessIdToSessionId" else info.session_id is None

    fake_fail = _make_fake_ctypes(desktop_ok=False)
    info_fail = get_desktop_session(ctypes_module=fake_fail, platform="win32", env={})
    assert info_fail.interactive is False
    assert info_fail.desktop_name == "unknown"
    assert info_fail.session_name == "unknown"


def test_non_windows_is_neutral_and_does_not_block() -> None:
    info = get_desktop_session(platform="linux", env={})
    assert info.interactive is True
    assert info.desktop_name == "non-windows"
    assert info.session_id is None


def test_allow_non_interactive_for_tests_requires_pytest_and_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HUSH_ALLOW_NON_INTERACTIVE", "1")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_x")
    assert allow_non_interactive_for_tests() is True

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert allow_non_interactive_for_tests() is False
    assert allow_non_interactive_for_tests(test_mode=True) is True
