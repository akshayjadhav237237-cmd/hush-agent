"""Privacy shield: blur outside the window in use, keep sizes and coordinates, fail open and say so."""

from __future__ import annotations

import io
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw

from core.desktop_tools import DesktopTools
from core.privacy_shield import DEFAULT_KEEP, PrivacyShield, keep_words, shield_enabled


def win(title: str, left: int, top: int, width: int, height: int, minimized: bool = False) -> Any:
    return SimpleNamespace(title=title, left=left, top=top, width=width, height=height, isMinimized=minimized)


def striped(size: tuple[int, int] = (400, 300)) -> Image.Image:
    """Black and white stripes, so any blur is easy to see."""
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    for x in range(0, size[0], 4):
        draw.line([(x, 0), (x, size[1])], fill="black", width=2)
    return img


def contrast(img: Image.Image, box: tuple[int, int, int, int]) -> int:
    lo, hi = img.convert("L").crop(box).getextrema()
    return int(hi - lo)


def test_everything_but_the_active_window_is_blurred() -> None:
    gw = SimpleNamespace(
        getActiveWindow=lambda: win("Editor", 0, 0, 200, 300),
        getAllWindows=lambda: [],
    )
    out = PrivacyShield(gw).apply(striped())
    assert out.size == (400, 300)
    assert contrast(out, (10, 10, 190, 290)) == 255  # still sharp
    assert contrast(out, (220, 10, 390, 290)) < 80  # unreadable


def test_windows_named_in_the_keep_list_stay_sharp_too() -> None:
    gw = SimpleNamespace(
        getActiveWindow=lambda: win("Bank", 0, 0, 100, 300),
        getAllWindows=lambda: [win("Gemini - Brave", 200, 0, 100, 300), win("Photos", 300, 0, 100, 300)],
    )
    out = PrivacyShield(gw).apply(striped())
    assert contrast(out, (210, 10, 290, 290)) == 255
    assert contrast(out, (310, 10, 390, 290)) < 80


def test_minimized_windows_and_off_screen_parts_are_handled() -> None:
    gw = SimpleNamespace(
        getActiveWindow=lambda: win("Max", -8, -8, 416, 316),  # maximised windows hang off the edges
        getAllWindows=lambda: [win("Claude", 0, 0, 50, 50, minimized=True)],
    )
    out = PrivacyShield(gw).apply(striped())
    assert contrast(out, (0, 0, 400, 300)) == 255


def test_no_window_found_sends_the_picture_unchanged_and_logs_once() -> None:
    audit = MagicMock()
    gw = SimpleNamespace(getActiveWindow=lambda: None, getAllWindows=lambda: [])
    shield = PrivacyShield(gw, audit=audit)
    img = striped()
    assert shield.apply(img) is img
    shield.apply(img)
    audit.log.assert_called_once()
    assert audit.log.call_args.args[0] == "privacy_shield_skipped"


def test_a_failing_window_api_never_breaks_the_screenshot() -> None:
    def boom() -> Any:
        raise OSError("no desktop")

    img = striped()
    assert PrivacyShield(SimpleNamespace(getActiveWindow=boom, getAllWindows=boom)).apply(img) is img
    assert PrivacyShield(None).apply(img) is img


def test_the_audit_log_gets_a_count_and_no_window_titles() -> None:
    audit = MagicMock()
    gw = SimpleNamespace(getActiveWindow=lambda: win("My bank - secret", 0, 0, 50, 50), getAllWindows=lambda: [])
    PrivacyShield(gw, audit=audit).apply(striped())
    event = audit.log.call_args
    assert event.args[0] == "privacy_shield" and event.kwargs == {"windows_kept": 1}


def test_settings() -> None:
    assert not shield_enabled(False, {})
    assert shield_enabled(True, {})
    assert shield_enabled(False, {"HUSH_PRIVACY_SHIELD": "1"})
    assert keep_words({}) == DEFAULT_KEEP
    assert keep_words({"HUSH_SHIELD_KEEP": " Slack, Figma ,"}) == ("slack", "figma")
    assert keep_words({"HUSH_SHIELD_KEEP": ""}) == ()


def test_desktop_screenshot_goes_through_the_shield_and_keeps_coordinates() -> None:
    pya = MagicMock()
    pya.screenshot.return_value = striped((1600, 900))
    tools = DesktopTools(pyautogui=pya, pyperclip=False, gw=MagicMock(), webbrowser=MagicMock(), sleep=lambda s: None)
    shield = MagicMock()
    shield.apply.side_effect = lambda img: img
    tools.shield = shield
    png = tools.screenshot_png()
    shield.apply.assert_called_once()
    with Image.open(io.BytesIO(png)) as shot:
        assert shot.width == 1280
    assert tools._screen_size == (1600, 900)
