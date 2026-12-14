"""Synthetic screen generation for demo mode."""

from __future__ import annotations

import io
from typing import Any

WIDTH: int = 1280
HEIGHT: int = 720
SUPPORTED_APPS: set[str] = {"desktop", "claude", "gemini", "antigravity"}
DEFAULT_BUTTONS: tuple[str, ...] = ("[F1] Run", "[F2] Copy reply", "[Enter] Submit")
BUTTON_START_X: int = 40
BUTTON_Y1: int = 615
BUTTON_Y2: int = 655
BUTTON_GAP: int = 16
BUTTON_MIN_WIDTH: int = 110
BUTTON_PAD_X: int = 28

_PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "antigravity": {
        "bg": (15, 23, 42),
        "header_bg": (30, 41, 59),
        "header_border": (51, 65, 85),
        "header_text": (56, 189, 248),
        "text": (226, 232, 240),
        "subtext": (148, 163, 184),
        "button_bg": (30, 41, 59),
        "button_border": (14, 165, 233),
        "button_text": (240, 249, 255),
        "footer_bg": (15, 23, 42),
        "footer_border": (30, 41, 59),
        "footer_text": (100, 116, 139),
    },
    "claude": {
        "bg": (250, 246, 238),
        "header_bg": (237, 230, 219),
        "header_border": (218, 208, 192),
        "header_text": (197, 86, 52),
        "text": (45, 39, 36),
        "subtext": (120, 110, 102),
        "button_bg": (235, 226, 213),
        "button_border": (197, 86, 52),
        "button_text": (45, 39, 36),
        "footer_bg": (245, 240, 230),
        "footer_border": (218, 208, 192),
        "footer_text": (140, 130, 122),
    },
    "gemini": {
        "bg": (19, 27, 46),
        "header_bg": (27, 42, 71),
        "header_border": (41, 60, 97),
        "header_text": (138, 180, 248),
        "text": (225, 231, 245),
        "subtext": (154, 172, 204),
        "button_bg": (30, 48, 86),
        "button_border": (66, 133, 244),
        "button_text": (235, 242, 255),
        "footer_bg": (19, 27, 46),
        "footer_border": (27, 42, 71),
        "footer_text": (102, 124, 161),
    },
    "desktop": {
        "bg": (24, 24, 27),
        "header_bg": (39, 39, 42),
        "header_border": (63, 63, 70),
        "header_text": (244, 244, 245),
        "text": (228, 228, 231),
        "subtext": (161, 161, 170),
        "button_bg": (63, 63, 70),
        "button_border": (113, 113, 122),
        "button_text": (250, 250, 250),
        "footer_bg": (24, 24, 27),
        "footer_border": (39, 39, 42),
        "footer_text": (113, 113, 122),
    },
}


def _layout_buttons(
    buttons: list[str] | tuple[str, ...],
    draw: Any | None = None,
    font: Any | None = None,
) -> list[tuple[str, tuple[int, int, int, int], float]]:
    """Compute (label, (x1, y1, x2, y2), text_width) for rendered buttons."""
    btn_x = BUTTON_START_X
    layout: list[tuple[str, tuple[int, int, int, int], float]] = []
    for btn_label in buttons:
        btn_str = str(btn_label)
        if draw is not None and font is not None:
            text_w = float(draw.textlength(btn_str, font=font))
        else:
            text_w = float(len(btn_str) * 6)
        btn_w = max(BUTTON_MIN_WIDTH, int(text_w) + BUTTON_PAD_X)
        if btn_x + btn_w > WIDTH - BUTTON_START_X:
            break
        layout.append((btn_str, (btn_x, BUTTON_Y1, btn_x + btn_w, BUTTON_Y2), text_w))
        btn_x += btn_w + BUTTON_GAP
    return layout


def button_hitboxes(
    buttons: list[str] | tuple[str, ...] | None = None,
) -> dict[str, tuple[int, int, int, int]]:
    """Return rendered button label -> (x1, y1, x2, y2) hitboxes matching render_screen()."""
    labels = list(DEFAULT_BUTTONS) if buttons is None else [str(b) for b in buttons]
    draw = None
    font = None
    try:
        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGB", (1, 1))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
    except ImportError:
        pass
    return {label: rect for label, rect, _tw in _layout_buttons(labels, draw=draw, font=font)}


def render_screen(app: str, state: dict[str, Any] | None = None) -> bytes:
    """Render synthetic PNG display bytes (1280x720) for the specified app."""
    from PIL import Image, ImageDraw, ImageFont

    if state is None:
        state = {}

    app_key = app.strip().lower() if app else "desktop"
    palette = _PALETTES.get(app_key, _PALETTES["desktop"])

    img = Image.new("RGB", (WIDTH, HEIGHT), color=palette["bg"])
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # 1. Header with app title: e.g. [HUSH DEMO] App: {app.upper()}
    header_height = 50
    draw.rectangle((0, 0, WIDTH, header_height), fill=palette["header_bg"])
    draw.line((0, header_height, WIDTH, header_height), fill=palette["header_border"], width=1)

    app_title = app.upper() if app else "DESKTOP"
    header_text = f"[HUSH DEMO] App: {app_title}"
    draw.text((25, 18), header_text, fill=palette["header_text"], font=font)

    status_label = "SIMULATED DESKTOP"
    status_len = draw.textlength(status_label, font=font)
    draw.text((WIDTH - int(status_len) - 25, 18), status_label, fill=palette["subtext"], font=font)

    # 2. Draw text lines from state.get("lines", [])
    raw_lines = state.get("lines", [])
    if isinstance(raw_lines, (list, tuple)):
        lines = [str(line) for line in raw_lines]
    else:
        lines = [str(raw_lines)]

    line_y = 80
    line_spacing = 22
    max_line_y = 590
    for line in lines:
        for subline in line.splitlines():
            if line_y > max_line_y:
                break
            draw.text((40, line_y), subline, fill=palette["text"], font=font)
            line_y += line_spacing

    # 3. Draw interactive buttons labeled with their keyboard shortcuts
    raw_buttons = state.get("buttons")
    if raw_buttons is None:
        buttons = list(DEFAULT_BUTTONS)
    elif isinstance(raw_buttons, (list, tuple)):
        buttons = [str(btn) for btn in raw_buttons]
    else:
        buttons = [str(raw_buttons)]

    for btn_str, (x1, y1, x2, y2), text_w in _layout_buttons(buttons, draw=draw, font=font):
        btn_w = x2 - x1
        draw.rounded_rectangle(
            (x1, y1, x2, y2),
            radius=6,
            fill=palette["button_bg"],
            outline=palette["button_border"],
            width=1,
        )
        tx = x1 + (btn_w - text_w) / 2
        ty = y1 + (y2 - y1 - 11) / 2
        draw.text((tx, ty), btn_str, fill=palette["button_text"], font=font)

    # 4. Draw "DEMO MODE" footer at the bottom
    footer_y1 = 680
    footer_y2 = HEIGHT
    draw.rectangle((0, footer_y1, WIDTH, footer_y2), fill=palette["footer_bg"])
    draw.line((0, footer_y1, WIDTH, footer_y1), fill=palette["footer_border"], width=1)

    footer_text = "DEMO MODE - Simulated desktop for testing and evaluation"
    foot_w = draw.textlength(footer_text, font=font)
    foot_x = (WIDTH - foot_w) / 2
    foot_y = footer_y1 + (footer_y2 - footer_y1 - 11) / 2
    draw.text((foot_x, foot_y), footer_text, fill=palette["footer_text"], font=font)

    # 5. Encodes to PNG in io.BytesIO() and returns raw PNG bytes
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
