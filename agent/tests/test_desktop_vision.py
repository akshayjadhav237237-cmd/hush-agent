"""Screenshot fallback for the Antigravity Hub: box parsing, call budget and the guarded retry."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core import antigravity_driver as ag
from core.desktop_vision import DesktopVision, parse_box
from tests.test_t1_antigravity_driver_extra import FakeGw, FakeWin, _hub_driver


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"found": true, "box_2d": [100, 200, 140, 300]}', (0.25, 0.12)),
        ('Sure! ```json\n{"found": true, "box_2d": [0, 0, 10, 10]}\n```', (0.005, 0.005)),
        ('{"found": false}', None),
        ('{"found": true, "box_2d": [100, 200, 90, 300]}', None),  # ymax < ymin
        ('{"found": true, "box_2d": [100, 200, 140, 1200]}', None),  # out of range
        ('{"found": true, "box_2d": [0, 0, 900, 900]}', None),  # half the screen is not a button
        ('{"found": true, "box_2d": [1, 2, 3]}', None),
        ('{"found": true, "box_2d": ["a", 2, 3, 4]}', None),
        ("no idea", None),
        ("{not json}", None),
        ("", None),
    ],
)
def test_parse_box(text: str, expected: tuple[float, float] | None) -> None:
    got = parse_box(text)
    if expected is None:
        assert got is None
    else:
        assert got == pytest.approx(expected)


def test_locate_respects_the_call_budget_and_survives_advisor_errors() -> None:
    audit = MagicMock()
    answers = iter(['{"found": true, "box_2d": [0, 0, 100, 100]}', RuntimeError("quota")])

    def advisor(png: bytes | None, question: str) -> str:
        assert png == b"png"
        assert "New Project" in question
        nxt = next(answers)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    vision = DesktopVision(advisor, audit=audit, max_calls=2)
    assert vision.locate(b"png", "New Project") == pytest.approx((0.05, 0.05))
    assert vision.locate(b"png", "New Project") is None  # advisor error = not found
    assert vision.locate(b"png", "New Project") is None  # budget spent, advisor not called
    assert vision.calls == 2
    audit.log.assert_any_call("desktop_vision_failed", target="New Project", reason="quota")


def _vision_at(*points: tuple[float, float] | None) -> MagicMock:
    vision = MagicMock()
    vision.locate.side_effect = list(points)
    return vision


def _dialog_opens_after_vision(d: MagicMock, gw: FakeGw, on_click_number: int = 4) -> FakeWin:
    """The fixed clicks (1, 2) miss; the dialog opens only after the screenshot-guided clicks."""
    dialog = FakeWin("Open workspace")

    def on_click(x: int, y: int) -> None:
        if d.click_physical.call_count == on_click_number and dialog not in gw.wins:
            gw.wins.append(dialog)

    def on_paste(text: str, press_enter: bool = False) -> str:
        if dialog in gw.wins:
            gw.wins.remove(dialog)
        return "Pasted"

    d.click_physical.side_effect = on_click
    d.paste_any.side_effect = on_paste
    return dialog


def test_hub_vision_retry_opens_the_dialog_and_saves_positions(monkeypatch: Any, tmp_path: Path) -> None:
    saved: list[dict[str, Any]] = []
    monkeypatch.setattr(ag, "save_calibration_entries", saved.append)
    drv, d, gw = _hub_driver(monkeypatch)
    drv.vision = _vision_at((0.5, 0.5), (0.25, 0.75))
    _dialog_opens_after_vision(d, gw)

    assert drv._hub_open_project(str(tmp_path)) is True

    clicks = [c.args for c in d.click_physical.call_args_list]
    assert clicks[2:] == [(960, 540), (480, 810)]
    d.press_keys.assert_any_call("esc")
    d.paste_any.assert_called_once()
    assert saved == [{"hub_project_selector": {"x": 960, "y": 540}, "hub_new_project": {"x": 480, "y": 810}}]
    assert drv.calibration["hub_new_project"] == {"x": 480, "y": 810}


def test_hub_vision_refuses_a_click_outside_the_hub_window(monkeypatch: Any, tmp_path: Path) -> None:
    saved: list[dict[str, Any]] = []
    monkeypatch.setattr(ag, "save_calibration_entries", saved.append)
    drv, d, gw = _hub_driver(monkeypatch)
    hub = gw.wins[0]
    hub.left, hub.top, hub.width, hub.height = 0, 0, 800, 600  # type: ignore[attr-defined]
    drv.vision = _vision_at((0.9, 0.9))  # (1728, 972): outside the window

    with pytest.raises(RuntimeError, match="Open workspace"):
        drv._hub_open_project(str(tmp_path))
    assert d.click_physical.call_count == 2  # only the fixed clicks
    d.paste_any.assert_not_called()
    assert saved == []


def test_hub_vision_not_found_still_raises_and_never_types(monkeypatch: Any, tmp_path: Path) -> None:
    saved: list[dict[str, Any]] = []
    monkeypatch.setattr(ag, "save_calibration_entries", saved.append)
    drv, d, _ = _hub_driver(monkeypatch)
    drv.vision = _vision_at((0.5, 0.5), None)

    with pytest.raises(RuntimeError, match="Open workspace"):
        drv._hub_open_project(str(tmp_path))
    d.paste_any.assert_not_called()
    assert saved == []


def test_hub_vision_clicks_that_do_not_open_the_dialog_save_nothing(monkeypatch: Any, tmp_path: Path) -> None:
    saved: list[dict[str, Any]] = []
    monkeypatch.setattr(ag, "save_calibration_entries", saved.append)
    drv, d, _ = _hub_driver(monkeypatch)
    drv.vision = _vision_at((0.5, 0.5), (0.5, 0.6))

    with pytest.raises(RuntimeError, match="Open workspace"):
        drv._hub_open_project(str(tmp_path))
    assert d.click_physical.call_count == 4
    d.paste_any.assert_not_called()
    assert saved == []


def test_hub_without_vision_behaves_as_before(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, _ = _hub_driver(monkeypatch)
    assert drv.vision is None
    with pytest.raises(RuntimeError, match="Open workspace"):
        drv._hub_open_project(str(tmp_path))
    d.press_keys.assert_not_called()


def test_hub_vision_stops_when_killed(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, _ = _hub_driver(monkeypatch)
    vision = _vision_at((0.5, 0.5), (0.5, 0.6))
    drv.vision = vision
    kill = MagicMock()
    kill.is_set.return_value = True
    assert drv._hub_vision_retry(gw_hub := FakeWin("Antigravity"), d.click_physical, kill) is False
    assert gw_hub.activated == 0
    vision.locate.assert_not_called()
    d.click_physical.assert_not_called()


def test_save_calibration_entries_merges_into_the_file(monkeypatch: Any, tmp_path: Path) -> None:
    path = tmp_path / "config" / "calibration.json"
    monkeypatch.setattr(ag, "CALIBRATION_PATH", str(path))
    ag.save_calibration_entries({"hub_new_project": {"x": 1, "y": 2}})
    ag.save_calibration_entries({"hub_project_selector": {"x": 3, "y": 4}})
    data = ag.load_calibration()
    assert data["hub_new_project"] == {"x": 1, "y": 2}
    assert data["hub_project_selector"] == {"x": 3, "y": 4}
