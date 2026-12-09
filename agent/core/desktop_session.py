"""Windows desktop session and interactive desktop detection helpers."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any, Mapping, Optional

UOI_NAME: int = 2
_INVALID_SESSION_ID: int = 0xFFFFFFFF


@dataclass(frozen=True)
class DesktopSessionInfo:
    """Snapshot of the active Windows session and thread desktop."""

    platform: str
    session_id: Optional[int]
    session_name: str
    desktop_name: str
    interactive: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize session and desktop metadata for doctor/selftest JSON reports."""
        return {
            "platform": self.platform,
            "session_id": self.session_id,
            "session_name": self.session_name,
            "desktop_name": self.desktop_name,
            "interactive": self.interactive,
        }


def non_interactive_desktop_hint(desktop_name: str) -> str:
    """Return actionable guidance when Hush runs outside the interactive Default desktop."""
    name = (desktop_name or "unknown").strip() or "unknown"
    return (
        f"This terminal is running in an isolated desktop ({name}). "
        "Close it and run from a terminal started via the Start menu / Win+R on "
        "your local desktop, not from an IDE, agent, or sandbox terminal."
    )


def allow_non_interactive_for_tests(test_mode: bool = False) -> bool:
    """Allow non-interactive bypass ONLY under pytest/test_mode with HUSH_ALLOW_NON_INTERACTIVE=1."""
    in_test = bool(os.environ.get("PYTEST_CURRENT_TEST")) or bool(test_mode)
    if not in_test:
        return False
    return os.environ.get("HUSH_ALLOW_NON_INTERACTIVE", "").strip() == "1"


def _query_windows_desktop_and_session(
    ctypes_mod: Any,
    pid: int,
) -> tuple[Optional[int], str, Optional[int]]:
    """Query Win32 session id, thread desktop name, and active console session id safely."""
    kernel32 = getattr(ctypes_mod, "windll", None) and getattr(ctypes_mod.windll, "kernel32", None)
    user32 = getattr(ctypes_mod, "windll", None) and getattr(ctypes_mod.windll, "user32", None)

    if kernel32 is None or user32 is None:
        return None, "unknown", None

    # Use explicit WinDLL argtypes/restypes on real ctypes so 64-bit HDESK handles are preserved.
    win_dll_cls = getattr(ctypes_mod, "WinDLL", None)
    wintypes_mod = getattr(ctypes_mod, "wintypes", None)
    if win_dll_cls is not None and wintypes_mod is not None and isinstance(ctypes_mod.__name__, str) and ctypes_mod.__name__ == "ctypes":
        try:
            k32 = win_dll_cls("kernel32", use_last_error=True)
            u32 = win_dll_cls("user32", use_last_error=True)
            k32.GetCurrentThreadId.argtypes = []
            k32.GetCurrentThreadId.restype = wintypes_mod.DWORD
            k32.ProcessIdToSessionId.argtypes = [wintypes_mod.DWORD, ctypes_mod.POINTER(wintypes_mod.DWORD)]
            k32.ProcessIdToSessionId.restype = wintypes_mod.BOOL
            u32.GetThreadDesktop.argtypes = [wintypes_mod.DWORD]
            u32.GetThreadDesktop.restype = wintypes_mod.HANDLE
            u32.GetUserObjectInformationW.argtypes = [
                wintypes_mod.HANDLE,
                ctypes_mod.c_int,
                ctypes_mod.c_void_p,
                wintypes_mod.DWORD,
                ctypes_mod.POINTER(wintypes_mod.DWORD),
            ]
            u32.GetUserObjectInformationW.restype = wintypes_mod.BOOL
            kernel32 = k32
            user32 = u32
        except Exception:
            pass

    session_id: Optional[int] = None
    try:
        sess_buf = ctypes_mod.c_uint32()
        if kernel32.ProcessIdToSessionId(pid, ctypes_mod.byref(sess_buf)):
            session_id = int(sess_buf.value)
    except Exception:
        session_id = None

    active_console_id: Optional[int] = None
    try:
        wts_fn = getattr(kernel32, "WTSGetActiveConsoleSessionId", None)
        if callable(wts_fn):
            val = int(wts_fn())
            active_console_id = val
    except Exception:
        active_console_id = None

    desktop_name = "unknown"
    try:
        tid = kernel32.GetCurrentThreadId()
        hdesk = user32.GetThreadDesktop(tid)
        if hdesk:
            buf = ctypes_mod.create_unicode_buffer(256)
            needed = ctypes_mod.c_uint32()
            ok = user32.GetUserObjectInformationW(
                hdesk,
                UOI_NAME,
                buf,
                ctypes_mod.sizeof(buf),
                ctypes_mod.byref(needed),
            )
            if ok and getattr(buf, "value", ""):
                desktop_name = str(buf.value).strip() or "unknown"
    except Exception:
        desktop_name = "unknown"

    return session_id, desktop_name, active_console_id


def get_desktop_session(
    *,
    ctypes_module: Optional[Any] = None,
    platform: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    pid: Optional[int] = None,
) -> DesktopSessionInfo:
    """Inspect current OS session/desktop without ever raising."""
    plat = platform if platform is not None else sys.platform
    environ = os.environ if env is None else env
    raw_sess = str(environ.get("SESSIONNAME", "") or "").strip()

    if plat != "win32":
        sess_name = raw_sess or "non-windows"
        return DesktopSessionInfo(
            platform=plat,
            session_id=None,
            session_name=sess_name,
            desktop_name="non-windows",
            interactive=True,
            detail=f"Non-Windows platform ({plat}): desktop session check neutral",
        )

    session_name = raw_sess or "unknown"
    session_id: Optional[int] = None
    desktop_name = "unknown"
    active_console_id: Optional[int] = None

    try:
        mod = ctypes_module
        if mod is None:
            import ctypes  # type: ignore[no-redef]
            from ctypes import wintypes  # noqa: F401

            mod = ctypes
        target_pid = os.getpid() if pid is None else int(pid)
        session_id, desktop_name, active_console_id = _query_windows_desktop_and_session(
            mod, target_pid
        )
    except Exception:
        session_id = None
        desktop_name = "unknown"
        active_console_id = None

    desktop_is_default = (
        isinstance(desktop_name, str) and desktop_name.strip().lower() == "default"
    )
    sess_low = session_name.strip().lower()
    is_console = sess_low == "console"
    is_rdp = sess_low.startswith("rdp-") and len(sess_low) > 4
    session_verified = session_id is not None
    console_attached = session_verified and (
        active_console_id is None
        or (
            active_console_id != _INVALID_SESSION_ID
            and int(active_console_id) == int(session_id)  # type: ignore[arg-type]
        )
    )

    interactive = bool(
        desktop_is_default
        and session_verified
        and ((is_console and console_attached) or is_rdp)
    )
    sess_disp = str(session_id) if session_id is not None else "unknown"
    detail = f"session={sess_disp}, SESSIONNAME={session_name}, desktop={desktop_name}"
    return DesktopSessionInfo(
        platform=plat,
        session_id=session_id,
        session_name=session_name,
        desktop_name=desktop_name,
        interactive=interactive,
        detail=detail,
    )


def is_interactive_desktop(
    *,
    ctypes_module: Optional[Any] = None,
    platform: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    pid: Optional[int] = None,
) -> bool:
    """Return True only when running on an interactive attached desktop (neutral on non-Windows)."""
    return get_desktop_session(
        ctypes_module=ctypes_module,
        platform=platform,
        env=env,
        pid=pid,
    ).interactive
