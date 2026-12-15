"""Behaviour tests for core.ui_locator (UIA discovery, YOLO fallback, coordinate scaling)."""

from __future__ import annotations

import io
import sys
import types
from pathlib import Path
from typing import Any

from PIL import Image

from core.ui_locator import (
    Box,
    locate_agent_input,
    pick_input_box,
    uia_candidates,
    yolo_available,
    yolo_candidates,
)


def _png_bytes(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(20, 20, 20)).save(buf, format="PNG")
    return buf.getvalue()


def test_box_geometry_and_pick_input_box_priorities() -> None:
    small = Box(10, 900, 120, 940, label="Ask anything")
    offscreen = Box(-5, 800, 400, 850, label="Chat input")
    upper_unhinted = Box(100, 100, 500, 140, label="Search")
    lower_unhinted = Box(100, 700, 500, 750, label="Untitled box")
    hinted_mid = Box(100, 500, 500, 550, label="Ask agent prompt")

    assert hinted_mid.width == 400
    assert hinted_mid.height == 50
    assert hinted_mid.center == (300, 525)

    # Small and offscreen candidates are rejected; unhinted upper box is rejected.
    assert pick_input_box([small, offscreen, upper_unhinted], 1920, 1080) is None
    # Hinted candidate beats lower unhinted box.
    assert pick_input_box([lower_unhinted, hinted_mid], 1920, 1080) == hinted_mid
    # Without hints, the lowest valid wide box in the lower region wins.
    assert pick_input_box([upper_unhinted, lower_unhinted], 1920, 1080) == lower_unhinted


def test_uia_candidates_filters_controls_and_survives_errors(monkeypatch: Any) -> None:
    class FakeRect:
        def __init__(self, left: int, top: int, right: int, bottom: int) -> None:
            self.left, self.top, self.right, self.bottom = left, top, right, bottom

    class FakeCtrl:
        def __init__(self, ctype: str, name: str, help_text: str = "", fail: bool = False) -> None:
            self.element_info = types.SimpleNamespace(control_type=ctype, name=name, help_text=help_text)
            self._fail = fail

        def rectangle(self) -> FakeRect:
            if self._fail:
                raise RuntimeError("stale UIA element")
            return FakeRect(200, 750, 700, 810)

    class FakeWindow:
        def __init__(self, title: str, ctrls: list[FakeCtrl]) -> None:
            self._title = title
            self._ctrls = ctrls

        def window_text(self) -> str:
            return self._title

        def descendants(self) -> list[FakeCtrl]:
            return self._ctrls

    class FakeDesktop:
        def __init__(self, backend: str = "uia") -> None:
            assert backend == "uia"

        def windows(self) -> list[FakeWindow]:
            return [
                FakeWindow("Other App", [FakeCtrl("Edit", "Ignore me")]),
                FakeWindow(
                    "Antigravity IDE",
                    [
                        FakeCtrl("Button", "Send"),
                        FakeCtrl("Edit", "Broken", fail=True),
                        FakeCtrl("Document", "Ask anything", "Type a message"),
                        FakeCtrl("ComboBox", "Prompt box"),
                    ],
                ),
            ]

    fake_mod = types.ModuleType("pywinauto")
    fake_mod.Desktop = FakeDesktop  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pywinauto", fake_mod)

    boxes = uia_candidates("antigravity")
    assert len(boxes) == 2
    assert boxes[0].label == "Ask anything Type a message"
    assert boxes[1].label == "Prompt box"
    assert uia_candidates("nonexistent-window") == []

    class BrokenDesktop:
        def __init__(self, backend: str = "uia") -> None:
            raise RuntimeError("UIA unavailable")

    fake_mod.Desktop = BrokenDesktop  # type: ignore[attr-defined]
    assert uia_candidates("antigravity") == []


def test_yolo_available_and_candidates_filter_classes(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.delenv("HUSH_YOLO_WEIGHTS", raising=False)
    assert yolo_available() is False
    assert yolo_candidates(_png_bytes(640, 360)) == []

    weights = tmp_path / "ui.pt"
    weights.write_bytes(b"weights")
    monkeypatch.setenv("HUSH_YOLO_WEIGHTS", str(weights))
    assert yolo_available() is True

    class FakeTensor:
        def __init__(self, data: list[Any]) -> None:
            self._data = data

        def tolist(self) -> list[Any]:
            return self._data

    class FakeResult:
        names = {0: "button", 1: "text_input", 2: "chat_field"}
        boxes = types.SimpleNamespace(
            xyxy=FakeTensor([[10, 10, 200, 50], [100, 400, 600, 440], [120, 500, 620, 540]]),
            conf=FakeTensor([0.99, 0.72, 0.88]),
            cls=FakeTensor([0, 1, 2]),
        )

    class FakeYOLO:
        def __init__(self, path: str) -> None:
            assert path == str(weights)

        def predict(self, image: Any, verbose: bool = False, conf: float = 0.3) -> list[FakeResult]:
            assert image.mode == "RGB"
            assert verbose is False
            return [FakeResult()]

    fake_ultra = types.ModuleType("ultralytics")
    fake_ultra.YOLO = FakeYOLO  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ultralytics", fake_ultra)

    detected = yolo_candidates(_png_bytes(1280, 720))
    assert [(b.label, b.score) for b in detected] == [("text_input", 0.72), ("chat_field", 0.88)]

    class BoomYOLO:
        def __init__(self, path: str) -> None:
            raise RuntimeError("bad weights")

    fake_ultra.YOLO = BoomYOLO  # type: ignore[attr-defined]
    assert yolo_candidates(_png_bytes(1280, 720)) == []


def test_locate_agent_input_prefers_uia_and_scales_yolo(monkeypatch: Any, tmp_path: Path) -> None:
    called = {"shot": 0}

    def shot() -> bytes:
        called["shot"] += 1
        return _png_bytes(960, 540)  # Half of 1920x1080

    # 1. UIA hit skips screenshot capture entirely.
    monkeypatch.setattr("core.ui_locator.uia_candidates", lambda _t: [Box(300, 800, 900, 860, label="Chat input")])
    hit = locate_agent_input("Antigravity", screenshot=shot, screen_size=(1920, 1080))
    assert hit == (Box(300, 800, 900, 860, label="Chat input"), "uia")
    assert called["shot"] == 0

    # 2. UIA miss falls back to YOLO and scales boxes from 960px image to 1920px screen.
    weights = tmp_path / "ui.pt"
    weights.write_bytes(b"weights")
    monkeypatch.setenv("HUSH_YOLO_WEIGHTS", str(weights))
    monkeypatch.setattr("core.ui_locator.uia_candidates", lambda _t: [])
    monkeypatch.setattr("core.ui_locator.yolo_candidates", lambda _png: [Box(100, 350, 400, 380, label="text_input")])
    yolo_hit = locate_agent_input("Antigravity", screenshot=shot, screen_size=(1920, 1080))
    assert called["shot"] == 1
    assert yolo_hit == (Box(200, 700, 800, 760, label="text_input"), "yolo")

    # 3. Screenshot failure returns None instead of raising.
    def broken_shot() -> bytes:
        raise OSError("screen grab failed")

    assert locate_agent_input("Antigravity", screenshot=broken_shot, screen_size=(1920, 1080)) is None
