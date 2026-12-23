"""Mochi — Hush's cozy matte-cream droplet companion cursor, drawn with Pillow.

Everything here is plain image work with no window code, so it can be tested and previewed anywhere. The overlay
window (core.overlay_win32) only shows the frames this module returns.

Coordinates are "logical" pixels at 96 dpi; ``scale`` multiplies them for sharper output on larger displays.
"""

from __future__ import annotations

import math
import os
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CANVAS = 340  # logical size of the frame the cursor window shows
HOTSPOT = (120, 120)  # where the pointer's tip sits inside that frame
_SS = 4  # supersampling for smooth edges

# Cozy warm ceramic + matte dusk palette
CREAM_HI = (255, 251, 244)
CREAM_MID = (244, 234, 220)
CREAM_SH = (212, 196, 182)
ESPRESSO = (56, 46, 44)
SAGE = (166, 222, 192)
PEACH = (242, 194, 155)
MIST = (186, 182, 198)
DUSK = (30, 26, 34)
BONE = (250, 244, 236)

# Exported for compatibility with any caller importing palette names.
PINK = PEACH
LAVENDER = MIST
INK = ESPRESSO

MOODS = ("happy", "click", "think", "sleep")
BUBBLES = (None, "type", "wait", "ask", "done")


def find_font(size: int, bold: bool = False, mono: bool = False) -> Any:
    """A soft, readable UI font: Segoe UI on Windows, DejaVu elsewhere, Pillow's default as fallback."""
    if mono:
        names = (
            ["CascadiaMono.ttf", "consolab.ttf", "DejaVuSansMono-Bold.ttf"]
            if bold
            else ["CascadiaMono.ttf", "consola.ttf", "DejaVuSansMono.ttf"]
        )
    else:
        names = (
            ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
            if bold
            else ["segoeui.ttf", "seguisl.ttf", "arial.ttf", "DejaVuSans.ttf"]
        )
    folders = [
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/dejavu",
    ]
    for name in names:
        for folder in [""] + folders:
            try:
                return ImageFont.truetype(os.path.join(folder, name) if folder else name, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _radial_gradient(
    size: tuple[int, int],
    center: tuple[float, float],
    radius: float,
    stops: list[tuple[float, tuple[int, int, int, int]]],
) -> Image.Image:
    w, h = size
    gw, gh = max(16, w // 4), max(16, h // 4)
    img = Image.new("RGBA", (gw, gh))
    px = img.load()
    if px is None:
        return img.resize((w, h), Image.Resampling.BICUBIC)
    cx = center[0] / max(1, w) * gw
    cy = center[1] / max(1, h) * gh
    rad = max(1.0, radius / max(1, w) * gw)
    for y in range(gh):
        dy = y - cy
        for x in range(gw):
            t = min(1.0, math.hypot(x - cx, dy) / rad)
            c = stops[-1][1]
            for i in range(len(stops) - 1):
                t0, c0 = stops[i]
                t1, c1 = stops[i + 1]
                if t0 <= t <= t1:
                    f = (t - t0) / max(1e-6, t1 - t0)
                    c = (
                        int(c0[0] + (c1[0] - c0[0]) * f),
                        int(c0[1] + (c1[1] - c0[1]) * f),
                        int(c0[2] + (c1[2] - c0[2]) * f),
                        int(c0[3] + (c1[3] - c0[3]) * f),
                    )
                    break
            px[x, y] = c
    return img.resize((w, h), Image.Resampling.BICUBIC)


def render_body(scale: float, mood: str = "happy", blink: bool = False) -> Image.Image:
    """Soft matte cream mochi-droplet with its pointer tip anchored precisely at HOTSPOT."""
    s = _SS * scale
    w, h = int(92 * s), int(92 * s)
    tip_x, tip_y = 20.0, 20.0
    if mood == "click":
        cx, cy = 39.5, 42.0
        rx, ry = 20.5, 16.0
    elif mood == "sleep":
        cx, cy = 38.5, 40.5
        rx, ry = 17.5, 15.8
    else:
        cx, cy = 39.0, 40.5
        rx, ry = 18.2, 17.0

    raw_mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(raw_mask)
    md.polygon(
        [
            ((tip_x + 1.0) * s, (tip_y + 1.0) * s),
            ((cx - 3.5) * s, (cy - ry + 2.0) * s),
            ((cx - rx + 2.0) * s, (cy - 3.5) * s),
        ],
        fill=255,
    )
    md.ellipse([(cx - rx) * s, (cy - ry) * s, (cx + rx) * s, (cy + ry) * s], fill=255)
    mask = raw_mask.filter(ImageFilter.GaussianBlur(3.2 * s)).point(lambda v: 255 if v > 118 else 0)

    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    sh_mask = mask.filter(ImageFilter.GaussianBlur(4.2 * s))
    sh = Image.new("RGBA", (w, h), (22, 16, 20, 0))
    sh.putalpha(sh_mask.point(lambda v: int(v * (0.34 if mood != "sleep" else 0.24))))
    art.alpha_composite(sh, (int(0.8 * s), int(3.8 * s)))

    rim_mask = mask.filter(ImageFilter.MaxFilter(max(3, int(1.6 * s) | 1)))
    rim_col = (158, 140, 126, 95) if mood != "sleep" else (142, 140, 156, 80)
    rim = Image.new("RGBA", (w, h), rim_col)
    rim.putalpha(Image.composite(rim.getchannel("A"), Image.new("L", (w, h), 0), rim_mask))
    art.alpha_composite(rim)

    if mood == "think":
        glow_m = mask.filter(ImageFilter.GaussianBlur(5.0 * s))
        gl = Image.new("RGBA", (w, h), (*PEACH, 0))
        gl.putalpha(glow_m.point(lambda v: int(v * 0.26)))
        art.alpha_composite(gl)

    if mood == "sleep":
        stops = [
            (0.0, (242, 240, 246, 255)),
            (0.58, (224, 220, 232, 255)),
            (1.0, (190, 186, 204, 255)),
        ]
    else:
        stops = [
            (0.0, (*CREAM_HI, 255)),
            (0.58, (*CREAM_MID, 255)),
            (1.0, (*CREAM_SH, 255)),
        ]
    body = _radial_gradient((w, h), ((cx - 7) * s, (cy - 8) * s), 30 * s, stops)
    body.putalpha(mask)
    art.alpha_composite(body)

    spec = Image.new("L", (w, h), 0)
    ImageDraw.Draw(spec).ellipse([(cx - 12.5) * s, (cy - 13) * s, (cx + 11) * s, (cy + 3) * s], fill=62)
    spec = Image.composite(spec.filter(ImageFilter.GaussianBlur(2.8 * s)), Image.new("L", (w, h), 0), mask)
    sl = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    sl.putalpha(spec)
    art.alpha_composite(sl)

    d = ImageDraw.Draw(art, "RGBA")
    eye_col = (*ESPRESSO, 238) if mood != "sleep" else (82, 78, 92, 210)
    lw = max(2, int(1.65 * s))
    eye_y = (cy - 1.2) * s

    if mood == "sleep" or blink:
        for ex in ((cx - 5.6) * s, (cx + 5.6) * s):
            d.arc([ex - 3.0 * s, eye_y - 1.2 * s, ex + 3.0 * s, eye_y + 3.4 * s], 20, 160, fill=eye_col, width=lw)
    elif mood == "click":
        for ex in ((cx - 5.8) * s, (cx + 5.8) * s):
            d.ellipse([ex - 2.3 * s, eye_y - 1.15 * s, ex + 2.3 * s, eye_y + 1.15 * s], fill=eye_col)
    elif mood == "think":
        for ex in ((cx - 5.0) * s, (cx + 6.0) * s):
            ey = eye_y - 1.6 * s
            d.ellipse([ex - 2.0 * s, ey - 2.4 * s, ex + 2.0 * s, ey + 2.4 * s], fill=eye_col)
            d.ellipse([ex - 0.5 * s, ey - 1.4 * s, ex + 0.9 * s, ey], fill=(255, 255, 255, 220))
    else:
        for ex in ((cx - 5.4) * s, (cx + 5.4) * s):
            d.ellipse([ex - 2.05 * s, eye_y - 2.5 * s, ex + 2.05 * s, eye_y + 2.5 * s], fill=eye_col)
            d.ellipse([ex - 0.9 * s, eye_y - 1.5 * s, ex + 0.3 * s, eye_y - 0.3 * s], fill=(255, 255, 255, 195))

    art = art.resize((max(1, int(w / _SS)), max(1, int(h / _SS))), Image.Resampling.LANCZOS)
    frame = Image.new("RGBA", (int(CANVAS * scale), int(CANVAS * scale)), (0, 0, 0, 0))
    frame.alpha_composite(art, (int((HOTSPOT[0] - tip_x) * scale), int((HOTSPOT[1] - tip_y) * scale)))
    return frame


def render_bubble(scale: float, kind: str, phase: float) -> Image.Image:
    """Minimal frosted-dusk status pill floating softly beside Mochi."""
    s = _SS * scale
    widths = {"type": 46, "wait": 46, "ask": 34, "done": 34}
    pw = widths.get(kind, 42)
    w, h = int((pw + 16) * s), int(34 * s)
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    bx0, by0, bx1, by1 = 6 * s, 6 * s, (pw + 6) * s, 26 * s
    rad = (by1 - by0) / 2

    sh_m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sh_m).rounded_rectangle([bx0, by0, bx1, by1], radius=rad, fill=255)
    sh_m = sh_m.filter(ImageFilter.GaussianBlur(2.6 * s))
    sh = Image.new("RGBA", (w, h), (18, 14, 22, 0))
    sh.putalpha(sh_m.point(lambda v: int(v * 0.34)))
    art.alpha_composite(sh, (0, int(2.0 * s)))

    d = ImageDraw.Draw(art, "RGBA")
    d.rounded_rectangle(
        [bx0, by0, bx1, by1],
        radius=rad,
        fill=(*DUSK, 226),
        outline=(*BONE, 58),
        width=max(1, int(0.85 * s)),
    )
    cy = (by0 + by1) / 2
    cx = (bx0 + bx1) / 2

    if kind == "type":
        for i in range(3):
            wave = 0.5 + 0.5 * math.sin(phase * 5.8 - i * 0.9)
            r = (2.1 + 0.55 * wave) * s
            dx = cx + (i - 1) * 9.5 * s
            dy = cy - 1.3 * s * wave
            d.ellipse([dx - r, dy - r, dx + r, dy + r], fill=(*CREAM_MID, int(130 + 125 * wave)))
    elif kind == "wait":
        for i, sz_m in enumerate((1.0, 0.78)):
            drift = (phase * 0.75 + i * 0.45) % 1.0
            f = find_font(int(11 * s * sz_m), bold=True)
            tx = cx + (-6 + i * 11) * s
            ty = cy + 0.5 * s - drift * 2.2 * s
            d.text((tx, ty), "z", font=f, fill=(*MIST, int(245 * (1 - 0.42 * drift))), anchor="mm")
    elif kind == "ask":
        f = find_font(int(13 * s), bold=True)
        d.text((cx, cy + 0.5 * s), "?", font=f, fill=(*PEACH, 255), anchor="mm")
    elif kind == "done":
        u = s
        d.line(
            [(cx - 4.4 * u, cy), (cx - 1.2 * u, cy + 3.2 * u), (cx + 4.8 * u, cy - 3.6 * u)],
            fill=(*SAGE, 255),
            width=max(2, int(1.9 * u)),
            joint="curve",
        )

    return art.resize((max(1, int(w / _SS)), max(1, int(h / _SS))), Image.Resampling.LANCZOS)


def render_ring(scale: float, progress: float) -> Image.Image | None:
    """Soft warm tap ripple expanding calmly from Mochi's body."""
    if progress >= 1.0:
        return None
    s = _SS * scale
    eased = 1 - (1 - progress) ** 2.4
    radius = (18 + 26 * eased) * s
    size = int(2 * (radius + 10 * s))
    art = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art, "RGBA")
    mid = size / 2
    alpha = int(175 * (1 - progress) ** 1.4)
    draw.ellipse([mid - radius, mid - radius, mid + radius, mid + radius], outline=(*CREAM_MID, alpha), width=max(2, int(1.8 * s)))
    inner = radius * 0.72
    draw.ellipse([mid - inner, mid - inner, mid + inner, mid + inner], outline=(*PEACH, int(alpha * 0.55)), width=max(1, int(1.1 * s)))
    return art.resize((max(1, int(size / _SS)), max(1, int(size / _SS))), Image.Resampling.LANCZOS)


def render_spark(scale: float, alpha: float, size: float) -> Image.Image:
    """Soft warm cream mist puff left gently behind Mochi while gliding."""
    s = _SS * scale
    px = max(8, int(size * 0.9 * s))
    art = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art, "RGBA")
    pad = px * 0.22
    a = int(160 * max(0.0, min(1.0, alpha)))
    draw.ellipse([pad, pad, px - pad, px - pad], fill=(*CREAM_HI, a))
    art = art.filter(ImageFilter.GaussianBlur(1.2 * s))
    return art.resize((max(2, int(px / _SS)), max(2, int(px / _SS))), Image.Resampling.LANCZOS)


@dataclass
class CursorFrameState:
    """Everything the renderer needs for one frame."""

    mood: str = "happy"
    blink: bool = False
    bubble: str | None = None
    phase: float = 0.0
    ring: float | None = None
    opacity: float = 1.0
    bob: float = 0.0
    trail: list[tuple[float, float, float]] = field(default_factory=list)


class SpriteRenderer:
    """Builds frames; body images are cached per (mood, blink)."""

    def __init__(self, scale: float = 1.0) -> None:
        self.scale = max(0.75, float(scale))
        self._bodies: dict[tuple[str, bool], Image.Image] = {}

    @property
    def size(self) -> int:
        return int(CANVAS * self.scale)

    @property
    def hotspot(self) -> tuple[int, int]:
        return int(HOTSPOT[0] * self.scale), int(HOTSPOT[1] * self.scale)

    def _body(self, mood: str, blink: bool) -> Image.Image:
        key = (mood if mood in MOODS else "happy", bool(blink))
        if key not in self._bodies:
            self._bodies[key] = render_body(self.scale, key[0], key[1])
        return self._bodies[key]

    def frame(self, st: CursorFrameState) -> Image.Image:
        sc = self.scale
        canvas = Image.new("RGBA", (self.size, self.size), (0, 0, 0, 0))
        hx, hy = self.hotspot
        for dx, dy, strength in st.trail:
            puff = render_spark(sc, 0.55 * strength, 9 + 6 * strength)
            canvas.alpha_composite(
                puff, (max(0, int(hx + (dx + 16) * sc - puff.width / 2)), max(0, int(hy + (dy + 16) * sc - puff.height / 2)))
            )
        if st.ring is not None:
            ring = render_ring(sc, st.ring)
            if ring is not None:
                canvas.alpha_composite(ring, (int(hx + 18 * sc - ring.width / 2), int(hy + 19 * sc - ring.height / 2)))
        body = self._body(st.mood, st.blink)
        canvas.alpha_composite(body, (0, int(st.bob * sc)))
        if st.bubble:
            bubble = render_bubble(sc, st.bubble, st.phase)
            canvas.alpha_composite(bubble, (int(hx + 34 * sc), int(hy - 12 * sc + st.bob * sc)))
        if st.opacity < 0.999:
            alpha = canvas.getchannel("A").point(lambda v: int(v * max(0.0, st.opacity)))
            canvas.putalpha(alpha)
        return canvas


class CursorAnimator:
    """Smooth spring motion for Mochi, with calm idle breathing, blink, ripple and mist trail."""

    ARRIVE_PIXELS = 10.0

    def __init__(self, x: float = 0.0, y: float = 0.0, *, stiffness: float = 125.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.tx = float(x)
        self.ty = float(y)
        self.k = stiffness
        self.kind = "move"
        self.mood = "happy"
        self.bubble: str | None = None
        self.ring_started: float | None = None
        self._pending_click = False
        self._seq = -1
        self._blink_until = 0.0
        self._next_blink = 2.8
        self.trail: deque[tuple[float, float, float]] = deque(maxlen=14)
        self.now = 0.0
        self.opacity = 0.0
        self.target_opacity = 0.0

    def set_target(
        self, x: float, y: float, kind: str = "move", seq: int | None = None, duration: float | None = None
    ) -> None:
        if seq is not None:
            if seq == self._seq:
                return
            self._seq = seq
        if duration is not None:
            self.k = (4.2 / max(0.15, min(2.0, float(duration)))) ** 2
        first = self.tx == self.x == 0.0 and self.ty == self.y == 0.0 and self.opacity == 0.0
        self.tx, self.ty = float(x), float(y)
        if first:
            self.x, self.y = self.tx, self.ty
        self.kind = kind
        self._pending_click = kind == "click"

    def distance(self) -> float:
        return math.hypot(self.tx - self.x, self.ty - self.y)

    def set_mode(self, mood: str, bubble: str | None, visible: bool) -> None:
        self.mood = mood
        self.bubble = bubble
        self.target_opacity = 1.0 if visible else 0.0

    def step(self, dt: float) -> None:
        dt = max(0.0, min(dt, 0.05))
        self.now += dt
        omega = math.sqrt(self.k)
        for axis in ("x", "y"):
            pos, vel, target = (self.x, self.vx, self.tx) if axis == "x" else (self.y, self.vy, self.ty)
            accel = omega * omega * (target - pos) - 2.0 * omega * vel
            vel += accel * dt
            pos += vel * dt
            if axis == "x":
                self.x, self.vx = pos, vel
            else:
                self.y, self.vy = pos, vel
        speed = math.hypot(self.vx, self.vy)
        if speed > 240:
            self.trail.appendleft((self.x, self.y, min(1.0, speed / 1300.0)))
        elif self.trail:
            self.trail.pop()
        if self._pending_click and self.distance() < self.ARRIVE_PIXELS and speed < 160:
            self._pending_click = False
            self.ring_started = self.now
        fade = 6.5 * dt
        self.opacity += max(-fade, min(fade, self.target_opacity - self.opacity))
        if self.now >= self._next_blink:
            self._blink_until = self.now + 0.14
            self._next_blink = self.now + 2.8 + (hash(round(self.now, 1)) % 20) / 10.0

    def frame_state(self) -> CursorFrameState:
        ring = None
        if self.ring_started is not None:
            progress = (self.now - self.ring_started) / 0.52
            ring = progress if progress < 1.0 else None
            if ring is None:
                self.ring_started = None
        mood = self.mood
        if ring is not None and mood == "happy":
            mood = "click"
        bob = math.sin(self.now * 2.0) * 2.2 if self.distance() < 3 else 0.0
        trail = [(px - self.x, py - self.y, st * (1 - i / 14)) for i, (px, py, st) in enumerate(self.trail)]
        return CursorFrameState(
            mood=mood,
            blink=self.now < self._blink_until,
            bubble=self.bubble,
            phase=self.now,
            ring=ring,
            opacity=max(0.0, min(1.0, self.opacity)),
            bob=bob,
            trail=trail[::2],
        )


def mood_and_bubble(kind: str, *, paused: bool, asking: bool, finished: bool) -> tuple[str, str | None]:
    """Which Mochi expression and calm pill badge to show."""
    if finished:
        return "happy", "done"
    if asking:
        return "think", "ask"
    if paused:
        return "sleep", "wait"
    if kind == "type":
        return "happy", "type"
    if kind == "wait":
        return "sleep", "wait"
    if kind == "think":
        return "think", None
    return "happy", None


def preview_sheet(scale: float = 1.0) -> Image.Image:
    """A cozy dusk contact sheet of all 8 Mochi states."""
    renderer = SpriteRenderer(scale)
    cells = [
        ("idle", CursorFrameState(mood="happy")),
        ("blink", CursorFrameState(mood="happy", blink=True)),
        ("tap + ripple", CursorFrameState(mood="click", ring=0.30)),
        ("needs you", CursorFrameState(mood="think", bubble="ask")),
        ("typing", CursorFrameState(mood="happy", bubble="type", phase=0.25)),
        ("paused", CursorFrameState(mood="sleep", bubble="wait", phase=0.3)),
        ("done", CursorFrameState(mood="happy", bubble="done")),
        ("glide mist", CursorFrameState(mood="happy", trail=[(-18 - 15 * i, -11 - 9 * i, 1 - i / 7) for i in range(6)])),
    ]
    size = renderer.size
    sheet = Image.new("RGBA", (size * 4, size * 2), (34, 30, 42, 255))
    draw = ImageDraw.Draw(sheet, "RGBA")
    lbl_font = find_font(int(13 * scale), bold=False)
    for i, (label, st) in enumerate(cells):
        ox = (i % 4) * size
        oy = (i // 4) * size
        draw.rectangle([ox, oy, ox + size - 1, oy + size - 1], outline=(250, 244, 236, 18), width=1)
        sheet.alpha_composite(renderer.frame(st), (ox, oy))
        draw.text((ox + size // 2, oy + size - int(28 * scale)), label, font=lbl_font, fill=(214, 206, 202, 225), anchor="mm")
    return sheet
