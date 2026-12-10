"""Find on-screen controls without hard-coded coordinates.

Strategies, tried in this order by :func:`locate_agent_input`:

1. **Windows UI Automation** (``pywinauto``): read the real control tree of the target window.
   Accurate, needs no model, and works at any display scale.
2. **YOLO UI-element detector** (optional, ``ultralytics`` plus a weights file given by
   ``HUSH_YOLO_WEIGHTS``): detect text fields in a screenshot when UI Automation exposes nothing
   (for example Electron apps with a sparse accessibility tree).
3. Nothing found: the caller decides (hotkey only, or ask the human). Coordinates are never guessed.

Every function here is best-effort and returns ``None`` instead of raising, so a missing optional
dependency can never crash a run.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

INPUT_HINTS = ("ask", "agent", "chat", "prompt", "message", "plan", "type")
MIN_INPUT_WIDTH = 200
MIN_INPUT_HEIGHT = 18


@dataclass(frozen=True)
class Box:
    """A rectangle in physical screen pixels."""

    left: int
    top: int
    right: int
    bottom: int
    label: str = ""
    score: float = 1.0

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2


def pick_input_box(boxes: list[Box], screen_w: int, screen_h: int) -> Box | None:
    """Choose the most likely chat input among candidate boxes.

    Chat inputs are wide, short, and sit in the lower half of the window, usually with a hint such
    as "Ask anything" in their label. Hint matches win; otherwise the lowest wide box wins.
    """
    wide = [
        b
        for b in boxes
        if b.width >= MIN_INPUT_WIDTH
        and b.height >= MIN_INPUT_HEIGHT
        and b.left >= 0
        and b.top >= 0
        and b.right <= screen_w
        and b.bottom <= screen_h
    ]
    if not wide:
        return None
    hinted = [b for b in wide if any(h in b.label.lower() for h in INPUT_HINTS)]
    pool = hinted or [b for b in wide if b.center[1] > screen_h * 0.4]
    if not pool:
        return None
    return max(pool, key=lambda b: (b.center[1], b.score))


def uia_candidates(window_title: str) -> list[Box]:
    """List edit-like controls of the window whose title contains ``window_title`` (Windows only)."""
    try:
        from pywinauto import Desktop  # type: ignore[import-not-found,unused-ignore]
    except Exception:
        return []
    boxes: list[Box] = []
    try:
        windows = [
            w for w in Desktop(backend="uia").windows() if window_title.lower() in (w.window_text() or "").lower()
        ]
        if not windows:
            return []
        for ctrl in windows[0].descendants():
            try:
                kind = ctrl.element_info.control_type
                if kind not in ("Edit", "Document", "ComboBox"):
                    continue
                r = ctrl.rectangle()
                label = " ".join(
                    part for part in (ctrl.element_info.name, getattr(ctrl.element_info, "help_text", "")) if part
                )
                boxes.append(Box(r.left, r.top, r.right, r.bottom, label=label))
            except Exception:
                continue
    except Exception:
        return []
    return boxes


def yolo_available(weights: str | None = None) -> bool:
    """True when a YOLO weights file is configured, so a screenshot is worth taking."""
    path = weights or os.getenv("HUSH_YOLO_WEIGHTS", "")
    return os.path.isfile(path) if path else False


def yolo_candidates(png: bytes, weights: str | None = None) -> list[Box]:
    """Detect text-field-like elements in a screenshot with an optional YOLO model.

    Returns an empty list when ``ultralytics`` or the weights are unavailable.
    """
    path = weights or os.getenv("HUSH_YOLO_WEIGHTS", "")
    if not path or not os.path.isfile(path):
        return []
    try:
        import io

        from PIL import Image
        from ultralytics import YOLO  # type: ignore[import-not-found,unused-ignore]

        model = YOLO(path)
        image = Image.open(io.BytesIO(png)).convert("RGB")
        result = model.predict(image, verbose=False, conf=0.3)[0]
        names: dict[int, str] = getattr(result, "names", {}) or {}
        boxes: list[Box] = []
        for xyxy, conf, cls in zip(
            result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist(), strict=False
        ):
            label = names.get(int(cls), "")
            if any(k in label.lower() for k in ("input", "text", "edit", "field", "box")):
                x1, y1, x2, y2 = (int(v) for v in xyxy)
                boxes.append(Box(x1, y1, x2, y2, label=label, score=float(conf)))
        return boxes
    except Exception:
        return []


def locate_agent_input(
    window_title: str,
    screenshot: Any | None = None,
    screen_size: tuple[int, int] | None = None,
) -> tuple[Box, str] | None:
    """Find the agent chat input. Returns ``(box, strategy)`` or ``None``.

    ``screenshot`` is a callable returning PNG bytes; it is only called when UI Automation
    finds nothing, so the common path costs no screen capture.
    """
    if screen_size is None:
        try:
            import pyautogui

            screen_size = tuple(pyautogui.size())  # type: ignore[assignment]
        except Exception:
            screen_size = (1920, 1080)
    w, h = screen_size  # type: ignore[misc]

    box = pick_input_box(uia_candidates(window_title), w, h)
    if box is not None:
        return box, "uia"

    if screenshot is not None and yolo_available():
        try:
            png = screenshot()
        except Exception:
            png = b""
        if png:
            # YOLO runs on the image as captured; scale boxes back to screen pixels.
            try:
                import io

                from PIL import Image

                img_w = Image.open(io.BytesIO(png)).size[0]
                scale = w / img_w if img_w else 1.0
            except Exception:
                scale = 1.0
            scaled = [
                Box(
                    int(b.left * scale),
                    int(b.top * scale),
                    int(b.right * scale),
                    int(b.bottom * scale),
                    b.label,
                    b.score,
                )
                for b in yolo_candidates(png)
            ]
            box = pick_input_box(scaled, w, h)
            if box is not None:
                return box, "yolo"
    return None
