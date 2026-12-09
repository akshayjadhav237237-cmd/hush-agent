"""Windows display-scaling (DPI) awareness.

Without this, a laptop at 125% or 150% scaling reports a smaller virtual screen to Python
than the physical one, so screenshots and clicks land in the wrong place.
"""
from __future__ import annotations

import sys
from typing import Any, Optional


def make_dpi_aware(ctypes_module: Optional[Any] = None, platform: Optional[str] = None) -> str:
    """Opt this process into per-monitor DPI awareness. Returns a short status string.

    Safe to call more than once and on non-Windows systems (no-op).
    """
    if (platform or sys.platform) != "win32":
        return "not windows: skipped"
    try:
        ctypes = ctypes_module
        if ctypes is None:
            import ctypes  # type: ignore[no-redef]
        try:
            # 2 = PROCESS_PER_MONITOR_DPI_AWARE
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return "per-monitor DPI aware"
        except (AttributeError, OSError):
            ok = ctypes.windll.user32.SetProcessDPIAware()
            if ok:
                return "system DPI aware"
            return "unchanged (SetProcessDPIAware returned 0)"
    except Exception as exc:  # already set, or unavailable
        return f"unchanged ({exc})"


def screenshot_to_screen(
    x: int | float,
    y: int | float,
    *,
    scale: Optional[float] = None,
    dpi_scale: float = 1.0,
    screenshot_width: Optional[int] = None,
    screenshot_height: Optional[int] = None,
    screen_width: Optional[int] = None,
    screen_height: Optional[int] = None,
    offset_x: int = 0,
    offset_y: int = 0,
) -> tuple[int, int]:
    """Convert screenshot-space coordinates ``(x, y)`` to physical screen coordinates.

    Handles downscaled screenshot dimensions (or explicit ``scale``), DPI scale
    factor (e.g. ``1.0``, ``1.25``, ``1.5``), and multi-monitor virtual-screen
    offsets ``(offset_x, offset_y)``.
    """
    if dpi_scale <= 0:
        raise ValueError(f"dpi_scale must be positive, got {dpi_scale}")

    if scale is not None:
        if scale <= 0:
            raise ValueError(f"scale must be positive, got {scale}")
        scale_x = float(scale)
        scale_y = float(scale)
    elif screen_width is not None and screenshot_width is not None:
        if screenshot_width <= 0 or screen_width <= 0:
            raise ValueError("screenshot_width and screen_width must be positive")
        scale_x = float(screen_width) / float(screenshot_width)
        if screen_height is not None and screenshot_height is not None:
            if screenshot_height <= 0 or screen_height <= 0:
                raise ValueError("screenshot_height and screen_height must be positive")
            scale_y = float(screen_height) / float(screenshot_height)
        else:
            scale_y = scale_x
    else:
        scale_x = 1.0
        scale_y = 1.0

    phys_x = int(round(float(x) * scale_x * float(dpi_scale))) + int(offset_x)
    phys_y = int(round(float(y) * scale_y * float(dpi_scale))) + int(offset_y)
    return phys_x, phys_y
