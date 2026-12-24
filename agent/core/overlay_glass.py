"""The small control window's look: frosted "liquid glass", drawn with Pillow.

``render_bar`` turns a view model (what to say, which buttons, whether a question is open) into one image plus the
clickable regions, so the window code only has to show the picture and forward clicks. Because it is plain image
work it can be tested and previewed anywhere.

The "glass" is the real screen behind the window, blurred and tinted (the overlay captures it, see
core.overlay_win32), with a soft top sheen and a thin bright edge. When no backdrop is available a pastel gradient
stands in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from core.overlay_sprites import LAVENDER, PINK, find_font

BASE_WIDTH = 368
RADIUS = 18
_SS = 3

# Status colours: running, paused, asking, finished, stopped/error
DOT_COLORS = {
    "running": (96, 214, 160),
    "paused": (255, 190, 90),
    "asking": (255, 140, 190),
    "done": (170, 150, 255),
    "stopped": (255, 120, 130),
    "idle": (170, 150, 255),
}


@dataclass
class BarModel:
    mode: str = "running"  # idle | running | paused | asking | done | stopped
    status: str = ""
    detail: str = ""
    elapsed: str = ""
    progress: float | None = None  # 0..1
    question: str = ""
    yes_no: bool = False
    collapsed: bool = False
    hover: str | None = None
    focus_input: bool = False
    placeholder: str = "Tell Hush something..."
    send_label: str = "Send"
    pulse: float = 0.0  # seconds, for the dot's glow


@dataclass
class BarLayout:
    size: tuple[int, int]
    regions: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)
    input_rect: tuple[int, int, int, int] | None = None
    input_bg: tuple[int, int, int] = (255, 255, 255)
    input_fg: tuple[int, int, int] = (30, 30, 40)
    muted: tuple[int, int, int] = (110, 110, 125)

    def hit(self, x: float, y: float) -> str | None:
        for name, (x0, y0, x1, y1) in self.regions.items():
            if x0 <= x < x1 and y0 <= y < y1:
                return name
        return None


def wrap_text(text: str, font: Any, max_width: float, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if font.getlength(trial) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
        if len(lines) >= max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        last = lines[-1]
        while last and font.getlength(last + "...") > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "..."
    return lines


def fallback_backdrop(size: tuple[int, int]) -> Image.Image:
    """A soft pastel stand-in for the screen behind the window."""
    w, h = size
    top, bottom = (222, 214, 250), (250, 214, 232)
    mask = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGB", (w, h), bottom), Image.new("RGB", (w, h), top), mask).convert("RGBA")


def frost(backdrop: Image.Image | None, size: tuple[int, int], scale: float) -> tuple[Image.Image, bool]:
    """Blur and tint the backdrop. Returns (glass image, is_dark_glass)."""
    base = backdrop.convert("RGBA").resize(size) if backdrop is not None else fallback_backdrop(size)
    base = base.filter(ImageFilter.GaussianBlur(14 * scale))
    base = ImageEnhance.Color(base).enhance(1.35)
    lum = _mean_luma(base)
    dark = lum < 128
    tint = (18, 16, 30, 120) if dark else (255, 255, 255, 120)
    glass = Image.alpha_composite(base, Image.new("RGBA", size, tint))
    sheen = Image.new("L", size, 0)
    sheen_draw = ImageDraw.Draw(sheen)
    for y in range(int(size[1] * 0.55)):
        sheen_draw.line([(0, y), (size[0], y)], fill=int(70 * (1 - y / (size[1] * 0.55)) ** 2))
    sheen_layer = Image.new("RGBA", size, (255, 255, 255, 0))
    sheen_layer.putalpha(sheen)
    glass = Image.alpha_composite(glass, sheen_layer)
    return glass, dark


def _mean_luma(img: Image.Image) -> float:
    average = img.convert("L").resize((1, 1), Image.Resampling.BOX)
    return float(average.getpixel((0, 0)))  # type: ignore[arg-type]


def _scaled(box: tuple[int, int, int, int]) -> tuple[float, float, float, float]:
    """A box in window pixels as a box in supersampled drawing pixels."""
    return (box[0] * _SS, box[1] * _SS, box[2] * _SS, box[3] * _SS)


def _pill(draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float], fill: Any, outline: Any = None) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=(y1 - y0) / 2, fill=fill, outline=outline, width=max(1, _SS // 2 + 1))


def _gradient_pill(img: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    grad = Image.linear_gradient("L").rotate(90).resize((w, h))
    colored = Image.composite(Image.new("RGB", (w, h), LAVENDER), Image.new("RGB", (w, h), PINK), grad).convert("RGBA")
    mask = Image.new("L", (w * _SS, h * _SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * _SS - 1, h * _SS - 1], radius=h * _SS / 2, fill=255)
    colored.putalpha(mask.resize((w, h), Image.Resampling.LANCZOS))
    img.alpha_composite(colored, (x0, y0))


def bar_size(model: BarModel, scale: float = 1.0) -> tuple[int, int]:
    """The window's size for this model (it grows with a long question)."""
    img, _layout, _y = _draw(model, scale, None, None)
    return img.size


def render_bar(
    model: BarModel,
    scale: float = 1.0,
    backdrop: Image.Image | None = None,
) -> tuple[Image.Image, BarLayout]:
    """Draw the window. Returns the picture and where its buttons are (in picture pixels)."""
    size = bar_size(model, scale)
    img, layout, _y = _draw(model, scale, backdrop, size[1])
    return img, layout


def _draw(
    model: BarModel,
    scale: float,
    backdrop: Image.Image | None,
    fixed_height: int | None,
) -> tuple[Image.Image, BarLayout, int]:
    s = max(0.75, float(scale))

    def px(v: float) -> int:
        return int(round(v * s))

    if model.collapsed:
        width, height = px(210), px(42)
    else:
        width = px(BASE_WIDTH)
        height = fixed_height if fixed_height is not None else px(360)

    glass, dark = frost(backdrop, (width, height), s)
    fg = (255, 255, 255) if dark else (32, 28, 48)
    muted = (210, 204, 232) if dark else (96, 88, 122)
    layout = BarLayout(size=(width, height), muted=muted, input_fg=fg)

    # Glass body with rounded corners and a thin bright edge, drawn supersampled.
    mask = Image.new("L", (width * _SS, height * _SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, width * _SS - 1, height * _SS - 1], radius=px(RADIUS) * _SS, fill=255)
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)
    shapes = Image.new("RGBA", (width * _SS, height * _SS), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shapes, "RGBA")
    sd.rounded_rectangle(
        [_SS // 2, _SS // 2, width * _SS - 1 - _SS // 2, height * _SS - 1 - _SS // 2],
        radius=px(RADIUS) * _SS,
        outline=(255, 255, 255, 150 if not dark else 95),
        width=_SS,
    )
    sd.rounded_rectangle(
        [_SS * 2, _SS * 2, width * _SS - 1 - _SS * 2, height * _SS - 1 - _SS * 2],
        radius=(px(RADIUS) - 2) * _SS,
        outline=(255, 255, 255, 40),
        width=_SS,
    )
    text_ops: list[tuple[tuple[float, float], str, Any, Any, str]] = []

    pad = px(14)
    dot = DOT_COLORS.get(model.mode, DOT_COLORS["running"])
    cy_header = px(22) if not model.collapsed else height // 2

    # Status dot with a soft glow.
    import math

    glow = 0.5 + 0.5 * math.sin(model.pulse * 3.2) if model.mode in ("running", "asking") else 0.35
    r_dot = px(5)
    cx_dot = pad + r_dot
    for extra, alpha in ((8, 32), (5, 52)):
        rr = (r_dot + px(extra) * (0.6 + 0.4 * glow)) * _SS
        sd.ellipse(
            [cx_dot * _SS - rr, cy_header * _SS - rr, cx_dot * _SS + rr, cy_header * _SS + rr],
            fill=(*dot, int(alpha * (0.6 + 0.4 * glow))),
        )
    rr = r_dot * _SS
    sd.ellipse([cx_dot * _SS - rr, cy_header * _SS - rr, cx_dot * _SS + rr, cy_header * _SS + rr], fill=(*dot, 255))

    title_font = find_font(px(13.5), bold=True)
    body_font = find_font(px(12.5))
    small_font = find_font(px(10.5))

    x_text = cx_dot + r_dot + px(9)
    if model.collapsed:
        status = model.status or "Hush"
        text_ops.append(((x_text, cy_header), status[:24], body_font, fg, "lm"))
        layout.regions["expand"] = (0, 0, width, height)
        out = _finish(glass, shapes, mask, text_ops, layout)
        return out, layout, height

    text_ops.append(((x_text, cy_header), "Hush", title_font, fg, "lm"))
    if model.elapsed:
        text_ops.append(((width - pad - px(32), cy_header), model.elapsed, small_font, muted, "rm"))
    # Collapse button (a small dash) in the top right.
    bx0, by0, bx1, by1 = width - pad - px(22), cy_header - px(9), width - pad, cy_header + px(9)
    hover_hide = model.hover == "collapse"
    _pill(sd, (bx0 * _SS, by0 * _SS, bx1 * _SS, by1 * _SS), (255, 255, 255, 70 if hover_hide else 34))
    sd.line(
        [((bx0 + px(6)) * _SS, cy_header * _SS), ((bx1 - px(6)) * _SS, cy_header * _SS)],
        fill=(*fg, 235),
        width=int(1.6 * s * _SS),
    )
    layout.regions["collapse"] = (bx0, by0, bx1, by1)

    # Subtle header divider for cleaner hierarchy.
    div_y = px(37)
    sd.line(
        [(pad * _SS, div_y * _SS), ((width - pad) * _SS, div_y * _SS)],
        fill=(255, 255, 255, 58 if dark else 90),
        width=_SS,
    )

    y = px(49)
    status = model.status or ("What should I build?" if model.mode == "idle" else "Working")
    text_ops.append(((pad, y), status[:52], body_font, fg, "lm"))
    if model.detail:
        text_ops.append(((pad, y + px(17)), model.detail[:62], small_font, muted, "lm"))
        y += px(29)
    else:
        y += px(15)

    if model.progress is not None and model.mode in ("running", "paused", "asking"):
        track = (pad, y, width - pad, y + px(3))
        _pill(sd, _scaled(track), (255, 255, 255, 60))
        filled = int((width - 2 * pad) * max(0.02, min(1.0, model.progress)))
        shapes_small = (pad, y, pad + filled, y + px(3))
        _pill(sd, _scaled(shapes_small), (*PINK, 255))
        y += px(10)

    # Question card
    if model.mode == "asking" and model.question:
        qf = find_font(px(12))
        lines = wrap_text(model.question, qf, width - 2 * pad, 3)
        for i, line in enumerate(lines):
            text_ops.append(((pad, y + px(2) + i * px(15)), line, qf, fg, "lt"))
        y += px(2) + len(lines) * px(15) + px(6)

    # Buttons
    if model.mode in ("running", "paused", "asking", "done", "stopped"):
        btn_h = px(30)
        by0, by1 = y, y + btn_h
        x = pad
        if model.mode == "asking" and model.yes_no:
            buttons = [("yes", "Yes", "primary"), ("no", "No", "plain")]
        elif model.mode == "paused":
            buttons = [("resume", "Resume", "primary"), ("stop", "Stop", "danger")]
        elif model.mode == "running":
            buttons = [("pause", "Pause", "plain"), ("stop", "Stop", "danger")]
        elif model.mode in ("done", "stopped"):
            buttons = [("close", "Close", "plain")]
        else:
            buttons = [("stop", "Stop", "danger")]
        for name, label, kind in buttons:
            bw = px(20) + int(body_font.getlength(label)) + px(24)
            if name == "close":
                bw = px(18) + int(body_font.getlength(label)) + px(18)
            box = (x, by0, x + bw, by1)
            hover = model.hover == name
            if kind == "primary":
                _gradient_pill_on(shapes, box)
                tcolor = (255, 255, 255)
            elif kind == "danger":
                _pill(sd, _scaled(box), (255, 110, 125, 120 if hover else 80))
                tcolor = fg
            else:
                _pill(sd, _scaled(box), (255, 255, 255, 96 if hover else 56))
                tcolor = fg
            if name == "close":
                text_ops.append((((box[0] + box[2]) / 2, (by0 + by1) / 2), label, body_font, tcolor, "mm"))
            else:
                _icon(sd, name, (x + px(14), (by0 + by1) // 2), s * 0.9, tcolor)
                text_ops.append(((x + px(25), (by0 + by1) / 2), label, body_font, tcolor, "lm"))
            layout.regions[name] = box
            x += bw + px(6)
        y = by1 + px(9)

    # Input row (not once the run is over)
    if model.mode in ("running", "paused", "asking", "idle"):
        ih = px(34)
        ix0, ix1 = pad, width - pad - px(74)
        box = (ix0, y, ix1, y + ih)
        _pill(
            sd,
            _scaled(box),
            (255, 255, 255, 84 if model.focus_input else 54),
            (255, 255, 255, 150) if model.focus_input else None,
        )
        layout.input_rect = (ix0 + px(14), y + px(5), ix1 - px(10), y + ih - px(5))
        send = (ix1 + px(6), y, width - pad, y + ih)
        _gradient_pill_on(shapes, send)
        label = model.send_label
        text_ops.append((((send[0] + send[2]) / 2, (send[1] + send[3]) / 2), label, body_font, (255, 255, 255), "mm"))
        layout.regions["send"] = send
        layout.regions["input"] = box
        y += ih + px(2)
    else:
        y -= px(2)

    y_end = y + pad - px(3)

    out = _finish(glass, shapes, mask, text_ops, layout)
    if layout.input_rect is not None:
        x0, y0, x1, y1 = layout.input_rect
        layout.input_bg = _sample(out, (x0, y0, x1, y1))
    if fixed_height is None:  # measuring pass: report the height the content needs
        out = out.crop((0, 0, width, max(px(60), y_end)))
    return out, layout, y_end


def _gradient_pill_on(shapes: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = (v * _SS for v in box)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    grad = Image.linear_gradient("L").rotate(90).resize((w, h))
    colored = Image.composite(Image.new("RGB", (w, h), LAVENDER), Image.new("RGB", (w, h), PINK), grad).convert("RGBA")
    pill_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pill_mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=h / 2, fill=255)
    colored.putalpha(pill_mask)
    shapes.alpha_composite(colored, (x0, y0))


def _icon(draw: ImageDraw.ImageDraw, name: str, center: tuple[int, int], s: float, color: Any) -> None:
    cx, cy = center[0] * _SS, center[1] * _SS
    u = s * _SS
    col = (*color, 255)
    if name == "pause":
        for dx in (-3.2, 1.2):
            draw.rounded_rectangle([cx + dx * u, cy - 5 * u, cx + (dx + 2.2) * u, cy + 5 * u], radius=u * 0.8, fill=col)
    elif name == "stop":
        draw.rounded_rectangle([cx - 4.6 * u, cy - 4.6 * u, cx + 4.6 * u, cy + 4.6 * u], radius=u * 1.6, fill=col)
    elif name in ("resume", "yes"):
        if name == "resume":
            draw.polygon([(cx - 3.6 * u, cy - 5.4 * u), (cx - 3.6 * u, cy + 5.4 * u), (cx + 5 * u, cy)], fill=col)
        else:
            draw.line(
                [(cx - 5 * u, cy), (cx - 1.5 * u, cy + 3.6 * u), (cx + 5.2 * u, cy - 4 * u)],
                fill=col,
                width=int(2 * u),
                joint="curve",
            )
    elif name == "no":
        w = int(2 * u)
        draw.line([(cx - 4 * u, cy - 4 * u), (cx + 4 * u, cy + 4 * u)], fill=col, width=w)
        draw.line([(cx - 4 * u, cy + 4 * u), (cx + 4 * u, cy - 4 * u)], fill=col, width=w)


def _finish(
    glass: Image.Image,
    shapes: Image.Image,
    mask: Image.Image,
    text_ops: list[tuple[tuple[float, float], str, Any, Any, str]],
    layout: BarLayout,
) -> Image.Image:
    size = glass.size
    over = shapes.resize(size, Image.Resampling.LANCZOS)
    img = Image.alpha_composite(glass, over)
    draw = ImageDraw.Draw(img, "RGBA")
    for pos, text, font, color, anchor in text_ops:
        draw.text(pos, text, font=font, fill=(*color, 255), anchor=anchor)
    alpha = mask
    img.putalpha(alpha)
    return img


def _sample(img: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int]:
    region = img.crop(box).convert("RGB").resize((1, 1), Image.Resampling.BOX)
    r, g, b = region.getpixel((0, 0))  # type: ignore[misc]
    return int(r), int(g), int(b)


def preview_sheet(scale: float = 1.0) -> Image.Image:
    """The window in each state over a busy test backdrop, for a quick visual check."""
    bg = Image.new("RGB", (1400, 760), (40, 60, 110))
    d = ImageDraw.Draw(bg)
    for i in range(0, 1400, 60):
        d.rectangle([i, 0, i + 30, 760], fill=(60 + i % 120, 90, 150))
    d.ellipse([200, 200, 700, 700], fill=(250, 190, 120))
    d.rectangle([800, 80, 1300, 420], fill=(250, 250, 250))
    models = [
        BarModel(
            mode="running",
            status="Typing the prompt (Gemini)",
            detail="Step 14 of 80 · 18.2k tokens",
            elapsed="4:12",
            progress=0.17,
        ),
        BarModel(
            mode="paused", status="Paused. You are in control.", detail="Step 14 of 80", elapsed="4:30", progress=0.17
        ),
        BarModel(
            mode="asking",
            status="Needs you",
            question="Escalation policy triggered before sending to Claude (the build prompt). Approve proceeding? (yes/no)",
            yes_no=True,
            elapsed="5:02",
            progress=0.2,
        ),
        BarModel(mode="idle", status="What should I build?", send_label="Start", placeholder="Describe it..."),
        BarModel(mode="done", status="Finished", detail="80 steps · 41k tokens", elapsed="12:48"),
        BarModel(mode="running", status="Watching Antigravity build", collapsed=True),
    ]
    xs = [(40, 40), (500, 40), (40, 300), (500, 300), (40, 560), (500, 560)]
    sheet = bg.convert("RGBA")
    for (x, y), m in zip(xs, models, strict=False):
        crop = bg.crop((x, y, x + int(BASE_WIDTH * scale), y + int(200 * scale)))
        img, _ = render_bar(m, scale, backdrop=crop)
        sheet.alpha_composite(img, (x, y))
    return sheet
