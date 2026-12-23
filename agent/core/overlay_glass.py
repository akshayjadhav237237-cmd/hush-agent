"""The small control window: a quiet, native-feeling floating toolbar drawn with Pillow.

No glowing orbs, no candy gradients, no bloated dashboard cards — just one compact matte surface with crisp
hairline borders, restrained typography, and icon-first controls that stay out of the way.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from core.overlay_sprites import find_font

BASE_WIDTH = 396
RADIUS = 12
_SS = 3

# Restrained, non-neon desktop palette (warm matte charcoal + off-white ink / warm paper + espresso ink)
SURFACE = (24, 23, 27)  # matte charcoal base (dark mode)
SURFACE_LIGHT = (248, 246, 242)  # matte warm paper base (light mode)
TEXT = (242, 238, 232)  # warm alabaster text
TEXT_LIGHT = (34, 31, 36)  # warm charcoal ink for light mode
MUTED = (144, 139, 136)  # quiet secondary text (dark)
MUTED_LIGHT = (118, 112, 108)  # quiet secondary text (light)
LINE = (242, 238, 232)  # used at low alpha for crisp hairlines (dark)
LINE_LIGHT = (34, 31, 36)  # used at low alpha for crisp hairlines (light)
STOP_INK = (229, 115, 115)  # calm red text/icon for Stop (dark)
STOP_INK_LIGHT = (196, 68, 68)  # calm red text/icon for Stop (light)
ACCENT = (242, 238, 232)  # single primary accent: clean warm white

DOT_COLORS = {
    "running": (242, 238, 232),
    "paused": (214, 178, 128),
    "asking": (232, 162, 114),
    "done": (148, 202, 168),
    "stopped": STOP_INK,
    "idle": MUTED,
}


@dataclass
class BarModel:
    mode: str = "running"  # idle | running | paused | asking | done | stopped
    status: str = ""
    detail: str = ""
    elapsed: str = ""
    progress: float | None = None
    question: str = ""
    yes_no: bool = False
    collapsed: bool = False
    hover: str | None = None
    focus_input: bool = False
    placeholder: str = "Reply or instruct..."
    send_label: str = "Send"
    pulse: float = 0.0


@dataclass
class BarLayout:
    size: tuple[int, int]
    regions: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)
    input_rect: tuple[int, int, int, int] | None = None
    input_bg: tuple[int, int, int] = (17, 16, 19)
    input_fg: tuple[int, int, int] = TEXT
    muted: tuple[int, int, int] = MUTED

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
    return Image.new("RGBA", size, (*SURFACE, 255))


def _mean_luma(img: Image.Image) -> float:
    avg = img.convert("L").resize((1, 1), Image.Resampling.BOX)
    return float(avg.getpixel((0, 0)))  # type: ignore[arg-type]


def frost(backdrop: Image.Image | None, size: tuple[int, int], scale: float) -> tuple[Image.Image, bool]:
    """Adaptive matte backing: warm charcoal on dark screens, clean warm paper on bright screens."""
    if backdrop is None:
        return Image.new("RGBA", size, (*SURFACE, 248)), True
    base = backdrop.convert("RGBA").resize(size)
    base = base.filter(ImageFilter.GaussianBlur(12 * scale))
    base = ImageEnhance.Color(base).enhance(0.20)
    dark = _mean_luma(base) < 138
    if dark:
        base = ImageEnhance.Brightness(base).enhance(0.45)
        return Image.alpha_composite(base, Image.new("RGBA", size, (*SURFACE, 224))), True
    base = ImageEnhance.Brightness(base).enhance(1.06)
    return Image.alpha_composite(base, Image.new("RGBA", size, (*SURFACE_LIGHT, 228))), False


def _scaled(box: tuple[int, int, int, int]) -> tuple[float, float, float, float]:
    return (box[0] * _SS, box[1] * _SS, box[2] * _SS, box[3] * _SS)


def _rrect(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    radius: float,
    fill: Any,
    outline: Any = None,
    width: int = 1,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def bar_size(model: BarModel, scale: float = 1.0) -> tuple[int, int]:
    img, _layout, _y = _draw(model, scale, None, None)
    return img.size


def render_bar(
    model: BarModel,
    scale: float = 1.0,
    backdrop: Image.Image | None = None,
) -> tuple[Image.Image, BarLayout]:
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
        width, height = px(228), px(38)
    else:
        width = px(BASE_WIDTH)
        height = fixed_height if fixed_height is not None else px(360)

    glass, dark = frost(backdrop, (width, height), s)
    fg = TEXT if dark else TEXT_LIGHT
    muted = MUTED if dark else MUTED_LIGHT
    line = LINE if dark else LINE_LIGHT
    stop_col = STOP_INK if dark else STOP_INK_LIGHT
    pri_bg = TEXT if dark else TEXT_LIGHT
    pri_fg = SURFACE if dark else SURFACE_LIGHT
    layout = BarLayout(size=(width, height), muted=muted, input_fg=fg)

    rad = px(RADIUS if not model.collapsed else 10)
    mask = Image.new("L", (width * _SS, height * _SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, width * _SS - 1, height * _SS - 1], radius=rad * _SS, fill=255)
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)

    shapes = Image.new("RGBA", (width * _SS, height * _SS), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shapes, "RGBA")

    # One clean hairline border — no double glow rings.
    sd.rounded_rectangle(
        [_SS // 2, _SS // 2, width * _SS - 1 - _SS // 2, height * _SS - 1 - _SS // 2],
        radius=rad * _SS,
        outline=(*line, 36 if dark else 34),
        width=max(1, _SS),
    )

    text_ops: list[tuple[tuple[float, float], str, Any, Any, str]] = []
    pad = px(14)
    dot = fg if model.mode == "running" else DOT_COLORS.get(model.mode, fg)

    status_f = find_font(px(13), bold=True)
    body_f = find_font(px(12.5))
    small_f = find_font(px(11), mono=True)
    btn_f = find_font(px(12), bold=True)

    # Collapsed: tiny clean floating status strip (like a native OS pill).
    if model.collapsed:
        cy = height // 2
        rd = px(3)
        cx = pad + rd
        sd.ellipse([(cx - rd) * _SS, (cy - rd) * _SS, (cx + rd) * _SS, (cy + rd) * _SS], fill=(*dot, 255))
        text_ops.append(((cx + rd + px(9), cy), (model.status or "Hush")[:26], body_f, fg, "lm"))
        if model.progress is not None:
            py = height - px(2)
            fill_w = int(width * max(0.04, min(1.0, model.progress)))
            sd.rectangle([0, py * _SS, fill_w * _SS, height * _SS], fill=(*dot, 210))
        layout.regions["expand"] = (0, 0, width, height)
        return _finish(glass, shapes, mask, text_ops), layout, height

    # Top row: status dot + concise action text + right-aligned compact icon buttons + collapse
    row_h = px(44)
    cy = row_h // 2
    rd = px(3)
    cx_dot = pad + rd
    sd.ellipse([(cx_dot - rd) * _SS, (cy - rd) * _SS, (cx_dot + rd) * _SS, (cy + rd) * _SS], fill=(*dot, 255))

    # Right-side inline controls in top row (keeps the bar ultra-compact!)
    rx = width - pad
    col_box = (rx - px(24), cy - px(12), rx, cy + px(12))
    if model.hover == "collapse":
        _rrect(sd, _scaled(col_box), radius=px(6) * _SS, fill=(*line, 22))
    sd.line(
        [((col_box[0] + px(7)) * _SS, cy * _SS), ((col_box[2] - px(7)) * _SS, cy * _SS)],
        fill=(*muted, 230),
        width=max(2, int(1.3 * s * _SS)),
    )
    layout.regions["collapse"] = col_box
    rx = col_box[0] - px(6)

    if model.mode == "running":
        stop_box = (rx - px(26), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(stop_box), radius=px(6) * _SS, fill=(229, 115, 115, 36 if model.hover == "stop" else 0))
        _icon(sd, "stop", ((stop_box[0] + stop_box[2]) // 2, cy), s, stop_col)
        layout.regions["stop"] = stop_box
        rx = stop_box[0] - px(4)

        pause_box = (rx - px(26), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(pause_box), radius=px(6) * _SS, fill=(*line, 24 if model.hover == "pause" else 0))
        _icon(sd, "pause", ((pause_box[0] + pause_box[2]) // 2, cy), s, fg)
        layout.regions["pause"] = pause_box
        rx = pause_box[0] - px(8)
    elif model.mode == "paused":
        stop_box = (rx - px(26), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(stop_box), radius=px(6) * _SS, fill=(229, 115, 115, 36 if model.hover == "stop" else 0))
        _icon(sd, "stop", ((stop_box[0] + stop_box[2]) // 2, cy), s, stop_col)
        layout.regions["stop"] = stop_box
        rx = stop_box[0] - px(4)

        res_box = (rx - px(66), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(res_box), radius=px(6) * _SS, fill=(*pri_bg, 255 if model.hover != "resume" else 230))
        _icon(sd, "resume", (res_box[0] + px(12), cy), s * 0.85, pri_fg)
        text_ops.append(((res_box[0] + px(22), cy), "Resume", find_font(px(11), bold=True), pri_fg, "lm"))
        layout.regions["resume"] = res_box
        rx = res_box[0] - px(8)
    elif model.mode in ("done", "stopped"):
        cls_box = (rx - px(52), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(cls_box), radius=px(6) * _SS, fill=(*line, 28 if model.hover == "close" else 16))
        text_ops.append((((cls_box[0] + cls_box[2]) / 2, cy), "Close", find_font(px(11), bold=True), fg, "mm"))
        layout.regions["close"] = cls_box
        rx = cls_box[0] - px(8)
    elif model.mode == "asking":
        stop_box = (rx - px(26), cy - px(12), rx, cy + px(12))
        _rrect(sd, _scaled(stop_box), radius=px(6) * _SS, fill=(229, 115, 115, 36 if model.hover == "stop" else 0))
        _icon(sd, "stop", ((stop_box[0] + stop_box[2]) // 2, cy), s, stop_col)
        layout.regions["stop"] = stop_box
        rx = stop_box[0] - px(8)

    status_text = model.status or ("What should I build?" if model.mode == "idle" else "Working")
    max_txt_w = max(px(80), rx - (cx_dot + rd + px(10)))
    if model.detail or model.elapsed:
        meta_parts = [p for p in (model.detail, model.elapsed) if p]
        meta_str = " · ".join(meta_parts)
        text_ops.append(((cx_dot + rd + px(10), cy - px(7)), wrap_text(status_text, status_f, max_txt_w, 1)[0], status_f, fg, "lm"))
        text_ops.append(((cx_dot + rd + px(10), cy + px(8)), wrap_text(meta_str, small_f, max_txt_w, 1)[0], small_f, muted, "lm"))
    else:
        text_ops.append(((cx_dot + rd + px(10), cy), wrap_text(status_text, status_f, max_txt_w, 1)[0], status_f, fg, "lm"))

    y = row_h

    if model.mode == "asking" and model.question:
        sd.line([(pad * _SS, y * _SS), ((width - pad) * _SS, y * _SS)], fill=(*line, 20), width=max(1, int(0.8 * _SS)))
        y += px(10)
        qf = find_font(px(12.5))
        lines = wrap_text(model.question, qf, width - 2 * pad, 3)
        for i, line_txt in enumerate(lines):
            text_ops.append(((pad, y + i * px(17)), line_txt, qf, fg, "lt"))
        y += len(lines) * px(17) + px(10)
        if model.yes_no:
            bh = px(28)
            yes_box = (pad, y, pad + px(68), y + bh)
            _rrect(sd, _scaled(yes_box), radius=px(7) * _SS, fill=(*pri_bg, 255 if model.hover != "yes" else 230))
            text_ops.append((((yes_box[0] + yes_box[2]) / 2, y + bh / 2), "Approve", btn_f, pri_fg, "mm"))
            layout.regions["yes"] = yes_box

            no_box = (yes_box[2] + px(6), y, yes_box[2] + px(62), y + bh)
            _rrect(sd, _scaled(no_box), radius=px(7) * _SS, fill=(*line, 26 if model.hover == "no" else 14))
            text_ops.append((((no_box[0] + no_box[2]) / 2, y + bh / 2), "Deny", btn_f, fg, "mm"))
            layout.regions["no"] = no_box
            y += bh + px(10)

    if model.mode in ("running", "paused", "asking", "idle"):
        sd.line([(0, y * _SS), (width * _SS, y * _SS)], fill=(*line, 18), width=max(1, int(0.8 * _SS)))
        ih = px(38)
        send_w = px(58)
        ix0, ix1 = pad, width - pad - send_w - px(6)
        box = (ix0, y + px(4), ix1, y + ih - px(4))
        if model.focus_input:
            inp_fill = (0, 0, 0, 65) if dark else (0, 0, 0, 14)
            _rrect(sd, _scaled(box), radius=px(6) * _SS, fill=inp_fill, outline=(*line, 56), width=max(1, int(0.8 * _SS)))
        elif model.placeholder:
            text_ops.append(((ix0 + px(2), y + ih / 2), model.placeholder, find_font(px(12)), muted, "lm"))
        layout.input_rect = (ix0 + px(4), y + px(7), ix1 - px(4), y + ih - px(7))

        send_box = (ix1 + px(6), y + px(7), width - pad, y + ih - px(7))
        _rrect(sd, _scaled(send_box), radius=px(6) * _SS, fill=(*line, 30 if model.hover == "send" else 16))
        text_ops.append((((send_box[0] + send_box[2]) / 2, y + ih / 2), model.send_label, find_font(px(11.5), bold=True), fg, "mm"))
        layout.regions["send"] = send_box
        layout.regions["input"] = box
        y += ih

    # Ultra-clean 2px progress line hugging the bottom edge (zero floating pill tracks).
    y_end = y
    if model.progress is not None and model.mode in ("running", "paused", "asking"):
        ph = max(2, px(2))
        fill_w = int(width * max(0.02, min(1.0, model.progress)))
        sd.rectangle([0, (y_end - ph) * _SS, fill_w * _SS, y_end * _SS], fill=(*dot, 220))

    out = _finish(glass, shapes, mask, text_ops)
    if layout.input_rect is not None:
        x0, y0, x1, y1 = layout.input_rect
        r, g, b = out.crop((x0, y0, x1, y1)).convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))  # type: ignore[misc]
        layout.input_bg = (int(r), int(g), int(b))
    if fixed_height is None:
        out = out.crop((0, 0, width, max(px(38), y_end)))
    return out, layout, y_end


def _icon(draw: ImageDraw.ImageDraw, name: str, center: tuple[int, int], s: float, color: Any) -> None:
    cx, cy = center[0] * _SS, center[1] * _SS
    u = s * _SS
    col = (*color, 255)
    if name == "pause":
        for dx in (-2.8, 1.0):
            draw.rounded_rectangle([cx + dx * u, cy - 4.4 * u, cx + (dx + 1.8) * u, cy + 4.4 * u], radius=u * 0.4, fill=col)
    elif name == "stop":
        draw.rounded_rectangle([cx - 3.6 * u, cy - 3.6 * u, cx + 3.6 * u, cy + 3.6 * u], radius=u * 0.9, fill=col)
    elif name == "resume":
        draw.polygon([(cx - 3.0 * u, cy - 4.4 * u), (cx - 3.0 * u, cy + 4.4 * u), (cx + 4.2 * u, cy)], fill=col)


def _finish(
    glass: Image.Image,
    shapes: Image.Image,
    mask: Image.Image,
    text_ops: list[tuple[tuple[float, float], str, Any, Any, str]],
) -> Image.Image:
    size = glass.size
    img = Image.alpha_composite(glass, shapes.resize(size, Image.Resampling.LANCZOS))
    draw = ImageDraw.Draw(img, "RGBA")
    for pos, text, font, color, anchor in text_ops:
        draw.text(pos, text, font=font, fill=(*color, 255), anchor=anchor)
    img.putalpha(mask)
    return img


def preview_sheet(scale: float = 1.0) -> Image.Image:
    """Clean preview of every toolbar state over a dark editor and light browser split."""
    bg = Image.new("RGB", (1320, 620), (30, 29, 34))
    d = ImageDraw.Draw(bg)
    d.rectangle([0, 0, 660, 620], fill=(28, 27, 32))
    for y in range(28, 600, 26):
        w = 120 + (y * 37) % 340
        d.rounded_rectangle([32, y, 32 + w, y + 9], radius=4, fill=(48, 46, 54))
    d.rectangle([660, 0, 1320, 620], fill=(244, 242, 238))
    d.rounded_rectangle([710, 48, 1270, 380], radius=12, fill=(255, 255, 255))

    models = [
        BarModel(mode="running", status="Typing prompt in Gemini", detail="14/80 · 18.2k", elapsed="4:12", progress=0.38),
        BarModel(mode="paused", status="Paused", detail="14/80", elapsed="4:30", progress=0.38),
        BarModel(
            mode="asking",
            status="Needs approval",
            question="Send the build prompt to Claude?",
            yes_no=True,
            elapsed="5:02",
            progress=0.42,
        ),
        BarModel(mode="idle", status="Hush", send_label="Run", placeholder="What should I build?"),
        BarModel(mode="done", status="Finished", detail="80 steps · 41k", elapsed="12:48"),
        BarModel(mode="running", status="Watching build...", collapsed=True, progress=0.64),
    ]
    xs = [(44, 40), (700, 40), (44, 178), (700, 178), (44, 380), (700, 380)]
    sheet = bg.convert("RGBA")
    for (x, y), m in zip(xs, models, strict=False):
        h = 38 if m.collapsed else 180
        crop = bg.crop((x, y, x + int(BASE_WIDTH * scale), y + int(h * scale)))
        img, _ = render_bar(m, scale, backdrop=crop)
        sheet.alpha_composite(img, (x, y))
    return sheet
