"""Windows-only window plumbing for the overlay (ctypes, no extra packages).

What it provides:
  * ``LayeredWindow``: a borderless, always-on-top, click-through window that shows an RGBA picture with real
    per-pixel transparency (used for the cursor), moved by ``present``.
  * helpers to keep the overlay out of the agent's own screenshots (``exclude_from_capture``), to keep a window
    from stealing focus, and to round a window's corners.

Everything is imported lazily and wrapped so that a failure here only means "no overlay": it must never reach a
run. On other platforms every helper is a harmless no-op, which is also what lets the tests import this module.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

from PIL import Image

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
ULW_ALPHA = 2
AC_SRC_ALPHA = 1
WDA_EXCLUDEFROMCAPTURE = 0x00000011
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79

IS_WINDOWS = sys.platform == "win32"


def premultiplied_bgra(img: Image.Image) -> bytes:
    """Raw bytes Windows wants for a per-pixel-alpha layered window: premultiplied, blue-green-red-alpha."""
    pm = img.convert("RGBa")
    r, g, b, a = pm.split()
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def _last_error() -> int:
    getter = getattr(ctypes, "get_last_error", None)
    return int(getter()) if getter is not None else 0


def _dll(name: str) -> Any:
    loader = getattr(ctypes, "WinDLL", None)
    if loader is None:
        raise OSError("not Windows")
    return loader(name, use_last_error=True)


class _Api:
    """The few Win32 functions used, with explicit signatures (64-bit handles must not be truncated)."""

    def __init__(self) -> None:
        from ctypes import wintypes as wt

        self.wt = wt
        u = self.user32 = _dll("user32")
        g = self.gdi32 = _dll("gdi32")
        k = self.kernel32 = _dll("kernel32")
        self.POINT = wt.POINT

        class SIZE(ctypes.Structure):
            _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [
                ("BlendOp", ctypes.c_ubyte),
                ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte),
            ]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wt.DWORD),
                ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long),
                ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD),
                ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD),
            ]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 1)]

        lresult = ctypes.c_ssize_t
        wndproc_t = getattr(ctypes, "WINFUNCTYPE")(lresult, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)  # noqa: B009 - Windows only

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wt.UINT),
                ("lpfnWndProc", wndproc_t),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE),
                ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR),
            ]

        self.SIZE, self.BLENDFUNCTION = SIZE, BLENDFUNCTION
        self.BITMAPINFO, self.BITMAPINFOHEADER, self.WNDCLASSW = BITMAPINFO, BITMAPINFOHEADER, WNDCLASSW
        self.wndproc_t = wndproc_t

        u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u.DefWindowProcW.restype = lresult
        u.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        u.RegisterClassW.restype = wt.ATOM
        u.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
        ]  # fmt: skip
        u.CreateWindowExW.restype = wt.HWND
        u.DestroyWindow.argtypes = [wt.HWND]
        u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        u.SetWindowPos.argtypes = [
            wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT,
        ]  # fmt: skip
        u.UpdateLayeredWindow.argtypes = [
            wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(SIZE), wt.HDC,
            ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD,
        ]  # fmt: skip
        u.UpdateLayeredWindow.restype = wt.BOOL
        u.GetDC.argtypes = [wt.HWND]
        u.GetDC.restype = wt.HDC
        u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
        u.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetForegroundWindow.restype = wt.HWND
        u.SetForegroundWindow.argtypes = [wt.HWND]
        u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        u.GetAncestor.restype = wt.HWND
        u.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
        u.SetWindowDisplayAffinity.restype = wt.BOOL
        u.SetWindowRgn.argtypes = [wt.HWND, wt.HRGN, wt.BOOL]
        get_long = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
        set_long = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        get_long.argtypes = [wt.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        self.get_long, self.set_long = get_long, set_long

        g.CreateCompatibleDC.argtypes = [wt.HDC]
        g.CreateCompatibleDC.restype = wt.HDC
        g.CreateDIBSection.argtypes = [
            wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD,
        ]  # fmt: skip
        g.CreateDIBSection.restype = wt.HBITMAP
        g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
        g.SelectObject.restype = wt.HGDIOBJ
        g.DeleteObject.argtypes = [wt.HGDIOBJ]
        g.DeleteDC.argtypes = [wt.HDC]
        g.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
        g.CreateRoundRectRgn.restype = wt.HRGN
        k.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        k.GetModuleHandleW.restype = wt.HMODULE


_api_cache: _Api | None = None


def api() -> _Api:
    global _api_cache
    if _api_cache is None:
        _api_cache = _Api()
    return _api_cache


def cursor_position() -> tuple[int, int] | None:
    try:
        a = api()
        pt = a.POINT()
        if a.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:  # noqa: BLE001
        pass
    return None


def virtual_screen() -> tuple[int, int, int, int]:
    """(left, top, width, height) of all monitors together."""
    try:
        u = api().user32
        return (
            int(u.GetSystemMetrics(SM_XVIRTUALSCREEN)),
            int(u.GetSystemMetrics(SM_YVIRTUALSCREEN)),
            int(u.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
            int(u.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
        )
    except Exception:  # noqa: BLE001
        return 0, 0, 1920, 1080


def dpi_scale() -> float:
    """Display scaling as a factor (1.0 = 100%, 1.25 = 125%)."""
    try:
        getter = getattr(api().user32, "GetDpiForSystem", None)
        if getter is not None:
            return max(1.0, float(getter()) / 96.0)
    except Exception:  # noqa: BLE001
        pass
    return 1.0


def root_hwnd(widget_id: int) -> int:
    """The real top-level window of a Tk widget (Tk's own id is a child of it)."""
    try:
        a = api()
        root = a.user32.GetAncestor(widget_id, 2)  # GA_ROOT
        return int(root or widget_id)
    except Exception:  # noqa: BLE001
        return int(widget_id)


def exclude_from_capture(hwnd: int) -> bool:
    """Hide this window from screenshots and screen recordings (Windows 10 2004 or newer). True if it worked.

    The overlay must not appear in the pictures the agent looks at, or it would see (and could click) its own cursor
    and buttons.
    """
    try:
        return bool(api().user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    except Exception:  # noqa: BLE001
        return False


def set_ex_style(hwnd: int, add: int = 0, remove: int = 0) -> None:
    try:
        a = api()
        cur = a.get_long(hwnd, GWL_EXSTYLE)
        a.set_long(hwnd, GWL_EXSTYLE, (cur | add) & ~remove)
    except Exception:  # noqa: BLE001
        pass


def make_tool_window(hwnd: int) -> None:
    """Keep the window out of the taskbar and Alt+Tab."""
    set_ex_style(hwnd, add=WS_EX_TOOLWINDOW)


def set_no_activate(hwnd: int, on: bool) -> None:
    """With this on, clicking the window does not take focus away from the app the agent is working in."""
    if on:
        set_ex_style(hwnd, add=WS_EX_NOACTIVATE)
    else:
        set_ex_style(hwnd, remove=WS_EX_NOACTIVATE)


def round_corners(hwnd: int, width: int, height: int, radius: int) -> None:
    try:
        a = api()
        rgn = a.gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, radius * 2, radius * 2)
        a.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:  # noqa: BLE001
        pass


def keep_on_top(hwnd: int) -> None:
    try:
        api().user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:  # noqa: BLE001
        pass


def foreground_window() -> int:
    try:
        return int(api().user32.GetForegroundWindow() or 0)
    except Exception:  # noqa: BLE001
        return 0


def restore_foreground(hwnd: int) -> None:
    if not hwnd:
        return
    try:
        api().user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001
        pass


class LayeredWindow:
    """A click-through, always-on-top window showing an RGBA image with real per-pixel transparency."""

    _class_name = "HushOverlayCursor"
    _class_registered = False
    _wndproc: Any = None

    def __init__(self, width: int, height: int) -> None:
        a = api()
        self.a = a
        self.width, self.height = int(width), int(height)
        self.hwnd = 0
        self._memdc = None
        self._bitmap = None
        self._old = None
        self._bits = ctypes.c_void_p()
        self._visible = False
        hinst = a.kernel32.GetModuleHandleW(None)
        if not LayeredWindow._class_registered:
            wc = a.WNDCLASSW()
            LayeredWindow._wndproc = ctypes.cast(a.user32.DefWindowProcW, a.wndproc_t)
            wc.lpfnWndProc = LayeredWindow._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = self._class_name
            if not a.user32.RegisterClassW(ctypes.byref(wc)):
                raise OSError(f"RegisterClassW failed ({_last_error()})")
            LayeredWindow._class_registered = True
        style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = int(
            a.user32.CreateWindowExW(
                style, self._class_name, "Hush cursor", WS_POPUP, 0, 0, self.width, self.height, None, None, hinst, None
            )
            or 0
        )
        if not self.hwnd:
            raise OSError(f"CreateWindowExW failed ({_last_error()})")
        self.excluded = exclude_from_capture(self.hwnd)
        self._make_bitmap()

    def _make_bitmap(self) -> None:
        a = self.a
        screen = a.user32.GetDC(None)
        try:
            self._memdc = a.gdi32.CreateCompatibleDC(screen)
            info = a.BITMAPINFO()
            hdr = info.bmiHeader
            hdr.biSize = ctypes.sizeof(a.BITMAPINFOHEADER)
            hdr.biWidth = self.width
            hdr.biHeight = -self.height  # top-down
            hdr.biPlanes = 1
            hdr.biBitCount = 32
            hdr.biCompression = 0  # BI_RGB
            self._bitmap = a.gdi32.CreateDIBSection(screen, ctypes.byref(info), 0, ctypes.byref(self._bits), None, 0)
            if not self._bitmap or not self._bits.value:
                raise OSError("CreateDIBSection failed")
            self._old = a.gdi32.SelectObject(self._memdc, self._bitmap)
        finally:
            a.user32.ReleaseDC(None, screen)

    def present(self, img: Image.Image, x: int, y: int) -> bool:
        """Show ``img`` (must match the window size) with its top-left at screen (x, y)."""
        if img.size != (self.width, self.height):
            return False
        a = self.a
        data = premultiplied_bgra(img)
        ctypes.memmove(self._bits, data, len(data))
        pt_dst = a.POINT(int(x), int(y))
        size = a.SIZE(self.width, self.height)
        pt_src = a.POINT(0, 0)
        blend = a.BLENDFUNCTION(0, 0, 255, AC_SRC_ALPHA)
        ok = a.user32.UpdateLayeredWindow(
            self.hwnd, None, ctypes.byref(pt_dst), ctypes.byref(size), self._memdc, ctypes.byref(pt_src), 0,
            ctypes.byref(blend), ULW_ALPHA,
        )  # fmt: skip
        if ok and not self._visible:
            a.user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self._visible = True
        return bool(ok)

    def hide(self) -> None:
        if self._visible:
            self.a.user32.ShowWindow(self.hwnd, SW_HIDE)
            self._visible = False

    def keep_on_top(self) -> None:
        keep_on_top(self.hwnd)

    def destroy(self) -> None:
        a = self.a
        try:
            if self.hwnd:
                a.user32.DestroyWindow(self.hwnd)
            if self._memdc and self._old:
                a.gdi32.SelectObject(self._memdc, self._old)
            if self._bitmap:
                a.gdi32.DeleteObject(self._bitmap)
            if self._memdc:
                a.gdi32.DeleteDC(self._memdc)
        except Exception:  # noqa: BLE001
            pass
        self.hwnd = 0
