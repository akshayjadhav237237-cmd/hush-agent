"""Privacy shield: blur everything on the screen except the window the agent is working in.

Screenshots of the desktop are sent to the model API. With the shield on (``--privacy-shield`` or
``HUSH_PRIVACY_SHIELD=1``), the picture is blurred everywhere except

* the window in the foreground, and
* any visible window whose title contains one of the ``HUSH_SHIELD_KEEP`` words
  (default: Claude, Gemini, Antigravity, Hush).

The picture keeps its size, so click coordinates stay correct; the blur is strong enough that text cannot be read.

Honest limits: it works from window rectangles, so a kept window that is partly covered shows whatever covers it
inside that rectangle, and pop-ups that are not real windows (some notification toasts) are not detected. If the
foreground window cannot be found the picture is sent as it is, and that is logged once.
"""

from __future__ import annotations

import os
from typing import Any

DEFAULT_KEEP = ("claude", "gemini", "antigravity", "hush")
DOWNSCALE = 4
BLUR_RADIUS = 4


def shield_enabled(flag: bool = False, env: dict[str, str] | None = None) -> bool:
    values = os.environ if env is None else env
    return flag or values.get("HUSH_PRIVACY_SHIELD", "").strip().lower() in {"1", "true", "yes", "on"}


def keep_words(env: dict[str, str] | None = None) -> tuple[str, ...]:
    values = os.environ if env is None else env
    raw = values.get("HUSH_SHIELD_KEEP")
    if raw is None:
        return DEFAULT_KEEP
    words = tuple(w.strip().lower() for w in raw.split(",") if w.strip())
    return words


def _rect(window: Any, size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """The window's rectangle clipped to the screen, or None if it has no visible area."""
    try:
        if getattr(window, "isMinimized", False):
            return None
        left, top = int(window.left), int(window.top)
        right, bottom = left + int(window.width), top + int(window.height)
    except (TypeError, ValueError, AttributeError):
        return None
    left, top = max(0, left), max(0, top)
    right, bottom = min(size[0], right), min(size[1], bottom)
    if right - left < 2 or bottom - top < 2:
        return None
    return left, top, right, bottom


class PrivacyShield:
    def __init__(self, gw: Any, keep: tuple[str, ...] | None = None, audit: Any | None = None) -> None:
        self.gw = gw
        self.keep = DEFAULT_KEEP if keep is None else keep
        self.audit = audit
        self._logged: set[str] = set()

    def _log_once(self, event: str, **fields: Any) -> None:
        if self.audit is None or event in self._logged:
            return
        self._logged.add(event)
        try:
            self.audit.log(event, **fields)
        except Exception:  # noqa: BLE001
            pass

    def _visible_rects(self, size: tuple[int, int]) -> list[tuple[int, int, int, int]]:
        rects: list[tuple[int, int, int, int]] = []
        gw = self.gw
        if gw is None:
            return rects
        try:
            active = gw.getActiveWindow()
        except Exception:  # noqa: BLE001 - pygetwindow raises on odd OS states
            active = None
        if active is not None:
            rect = _rect(active, size)
            if rect:
                rects.append(rect)
        if self.keep:
            try:
                windows = list(gw.getAllWindows())
            except Exception:  # noqa: BLE001
                windows = []
            for window in windows:
                title = str(getattr(window, "title", "") or "").lower()
                if title and any(word in title for word in self.keep):
                    rect = _rect(window, size)
                    if rect and rect not in rects:
                        rects.append(rect)
        return rects

    def apply(self, img: Any) -> Any:
        """Return ``img`` blurred outside the allowed windows (same size). Never raises: on a problem, returns ``img``."""
        try:
            from PIL import Image, ImageFilter

            rects = self._visible_rects(img.size)
            if not rects:
                self._log_once("privacy_shield_skipped", reason="no window found; screenshot sent unblurred")
                return img
            width, height = img.size
            small = img.convert("RGB").resize(
                (max(1, width // DOWNSCALE), max(1, height // DOWNSCALE)), Image.Resampling.BOX
            )
            blurred = small.filter(ImageFilter.GaussianBlur(BLUR_RADIUS)).resize(
                (width, height), Image.Resampling.BILINEAR
            )
            sharp = img.convert("RGB")
            for rect in rects:
                blurred.paste(sharp.crop(rect), rect[:2])
            self._log_once("privacy_shield", windows_kept=len(rects))
            return blurred
        except Exception as exc:  # noqa: BLE001
            self._log_once("privacy_shield_skipped", reason=f"error: {type(exc).__name__}")
            return img
