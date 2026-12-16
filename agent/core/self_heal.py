"""Screenshot self-help, kept for compatibility: the logic now lives in ``core.dom_agent``.

``ScreenHelper`` is the DOM agent with the text-only stage switched off, so it goes straight to the screenshot.
New code should use ``core.dom_agent.DomAgent``, which reads the page structure first and only then looks at a
screenshot.
"""

from __future__ import annotations

from typing import Any

from core.dom_agent import (
    MAX_ELEMENTS,
    MAX_HEALS_PER_RUN,
    Advisor,
    DomAgent,
    build_advisor,
    is_safe_label,
    mask_label,
    parse_answer,
    self_heal_enabled,
)

MAX_STEPS = 4

__all__ = [
    "MAX_ELEMENTS",
    "MAX_HEALS_PER_RUN",
    "MAX_STEPS",
    "Advisor",
    "DomAgent",
    "ScreenHelper",
    "build_advisor",
    "is_safe_label",
    "mask_label",
    "parse_answer",
    "self_heal_enabled",
]


class ScreenHelper(DomAgent):
    """Screenshot-only helper (no text-only stage)."""

    def __init__(self, advisor: Advisor, **kwargs: Any) -> None:
        kwargs.setdefault("dom_steps", 0)
        if "max_steps" not in kwargs:
            kwargs.setdefault("vision_steps", MAX_STEPS)
        super().__init__(advisor, **kwargs)
