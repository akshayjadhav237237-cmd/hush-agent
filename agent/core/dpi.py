"""Windows display-scaling (DPI) awareness.

Without this, a laptop at 125% or 150% scaling reports a smaller virtual screen to Python
than the physical one, so screenshots and clicks land in the wrong place.
"""
from __future__ import annotations

import sys
from typing import Any


def make_dpi_aware(ctypes_module: Any | None = None, platform: str | None = None) -> str:
    """Opt this process into per-monitor DPI awareness. Returns a short status string.

    Safe to call more than once and on non-Windows systems (no-op).
    """
    if (platform or sys.platform) != "win32":
        return "not windows: skipped"
    try:
        ctypes: Any = ctypes_module
        if ctypes is None:
            import ctypes as _ctypes

            ctypes = _ctypes
        try:
            # 2 = PROCESS_PER_MONITOR_DPI_AWARE
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return "per-monitor DPI aware"
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
            return "system DPI aware"
    except Exception as exc:  # already set, or unavailable
        return f"unchanged ({exc})"
