"""Find a control on the desktop from a screenshot, for the Antigravity steps that have no page structure to read.

Used only as a fallback when a fixed position did not work (for example the Hub's project selector moved). The
model returns a bounding box (Gemini's ``box_2d``, normalised to 0-1000); Hush clicks its centre only if it lies
inside the expected window, then checks that the expected result appeared. A position that worked is saved to
config/calibration.json so the next run clicks it directly.
"""

from __future__ import annotations

import json
import re
from typing import Any

from core.dom_agent import Advisor

MAX_CALLS_PER_RUN = 6


def parse_box(text: str) -> tuple[float, float] | None:
    """Centre of the model's box as (x, y) fractions of the screenshot, or None."""
    match = re.search(r"\{.*\}", (text or "").strip(), re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("found") is not True:
        return None
    box = data.get("box_2d")
    if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) for v in box):
        return None
    ymin, xmin, ymax, xmax = (float(v) for v in box)
    if not (0 <= ymin < ymax <= 1000 and 0 <= xmin < xmax <= 1000):
        return None
    if (ymax - ymin) > 400 or (xmax - xmin) > 600:
        return None  # a "box" covering half the screen is not a button
    return (xmin + xmax) / 2000.0, (ymin + ymax) / 2000.0


class DesktopVision:
    """Ask the model where a described control is on a desktop screenshot."""

    def __init__(self, advisor: Advisor, *, audit: Any | None = None, max_calls: int = MAX_CALLS_PER_RUN) -> None:
        self.advisor = advisor
        self.audit = audit
        self.max_calls = max_calls
        self.calls = 0

    def locate(self, png: bytes, description: str, *, app: str = "Antigravity") -> tuple[float, float] | None:
        if self.calls >= self.max_calls:
            return None
        self.calls += 1
        question = (
            f"This is a screenshot of a Windows desktop showing the {app} app. Find {description}.\n"
            "Answer with ONE JSON object and nothing else:\n"
            '{"found": true, "box_2d": [ymin, xmin, ymax, xmax]}  with coordinates normalised to 0-1000, or\n'
            '{"found": false}  if it is not visible.'
        )
        try:
            answer = self.advisor(png, question)
        except Exception as exc:  # noqa: BLE001 - a failed lookup simply means "not found"
            if self.audit:
                self.audit.log("desktop_vision_failed", target=description[:80], reason=str(exc)[:120])
            return None
        point = parse_box(answer)
        if self.audit:
            self.audit.log("desktop_vision", target=description[:80], found=point is not None)
        return point
