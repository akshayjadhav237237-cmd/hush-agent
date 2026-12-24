"""The agent's cute cursor, drawn with Pillow (smooth edges, soft shadow, per-pixel transparency).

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

PINK = (255, 150, 200)
LAVENDER = (168, 140, 255)
INK = (58, 40, 92)

MOODS = ("happy", "click", "think", "sleep")
BUBBLES = (None, "type", "wait", "ask", "done")

# The pointer: a chubby arrow with its tip at (0, 0). Roughly 35 x 52 logical pixels.
_ARROW = [(0, 0), (0, 46), (11, 36), (19, 52), (28, 48), (20, 33), (35, 33)]


def find_font(size: int, bold: bool = False) -> Any:
    """A readable UI font: Segoe UI on Windows, DejaVu elsewhere, Pillow's built-in as the last resort."""
    names = (
        ["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "seguisl.ttf", "arial.ttf"]
    ) + (["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"])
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
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    mask = Image.linear_gradient("L").resize(size)
    return Image.composite(
        Image.new("RGB", size, bottom),
        Image.new("RGB", size, top),
        mask,
    )


def _soft_mask(polygon: list[tuple[float, float]], size: tuple[int, int], blur: float) -> Image.Image:
    """The polygon as a mask with rounded corners (blur, then threshold)."""
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon(polygon, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(blur))
    return mask.point(lambda v: 255 if v > 128 else 0)


@dataclass
class _Body:
    image: Image.Image  # RGBA, full CANVAS-sized frame (before scaling to the window), pointer tip at HOTSPOT


def _eyes(draw: ImageDraw.ImageDraw, s: float, mood: str, blink: bool, ox: float, oy: float) -> None:
    def p(x: float, y: float) -> tuple[float, float]:
        return ((ox + x) * s, (oy + y) * s)

    lw = max(2, int(1.9 * s))
    if mood == "click":  # squeezed eyes: > <
        for cx, direction in ((8.0, 1), (17.5, -1)):
            x0, y0 = p(cx - 2.2 * direction, 21.2)
            x1, y1 = p(cx + 2.0 * direction, 24.0)
            x2, y2 = p(cx - 2.2 * direction, 26.8)
            draw.line([(x0, y0), (x1, y1), (x2, y2)], fill=INK, width=lw, joint="curve")
        return
    if mood == "sleep" or blink:  # closed: a little arc
        for cx in (8.0, 17.5):
            box = [*p(cx - 2.6, 22.0), *p(cx + 2.6, 27.0)]
            draw.arc(box, 200, 340, fill=INK, width=lw)
        return
    for cx in (8.0, 17.5):  # open eyes with a sparkle
        draw.ellipse([*p(cx - 2.5, 20.6), *p(cx + 2.5, 27.4)], fill=INK)
        look = (0.7, -0.9) if mood == "think" else (0.0, 0.0)
        hx, hy = cx - 0.7 + look[0], 22.4 + look[1]
        draw.ellipse([*p(hx - 1.0, hy - 1.0), *p(hx + 1.0, hy + 1.0)], fill=(255, 255, 255))


def _face(img: Image.Image, s: float, mood: str, blink: bool, ox: float, oy: float) -> None:
    draw = ImageDraw.Draw(img, "RGBA")

    def p(x: float, y: float) -> tuple[float, float]:
        return ((ox + x) * s, (oy + y) * s)

    for cx in (4.4, 21.2):  # blush
        draw.ellipse([*p(cx - 2.8, 28.0), *p(cx + 2.8, 31.4)], fill=(255, 110, 150, 120))
    _eyes(draw, s, mood, blink, ox, oy)
    lw = max(2, int(1.5 * s))
    if mood == "click":
        draw.ellipse([*p(11.2, 28.0), *p(14.4, 31.2)], fill=INK)
    elif mood == "think":
        draw.line([p(11.0, 29.8), p(14.6, 29.8)], fill=INK, width=lw)
    else:
        draw.arc([*p(10.2, 27.0), *p(15.4, 31.8)], 20, 160, fill=INK, width=lw)


def render_body(scale: float, mood: str = "happy", blink: bool = False) -> Image.Image:
    """The pointer on a CANVAS-sized transparent frame (tip at HOTSPOT), scaled by ``scale``."""
    s = _SS * scale
    margin = 14  # logical px around the arrow for the outline and shadow
    w, h = int((36 + 2 * margin) * s), int((53 + 2 * margin) * s)
    poly = [((x + margin) * s, (y + margin) * s) for x, y in _ARROW]

    fill_mask = _soft_mask(poly, (w, h), blur=2.4 * s)
    outline_mask = fill_mask.filter(ImageFilter.GaussianBlur(2.6 * s)).point(lambda v: 255 if v > 40 else 0)
    shadow_mask = outline_mask.filter(ImageFilter.GaussianBlur(3.0 * s))

    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (40, 20, 70, 0))
    shadow.putalpha(shadow_mask.point(lambda v: int(v * 0.30)))
    art.alpha_composite(shadow, (int(1.5 * s), int(3.0 * s)))

    white = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    white.putalpha(outline_mask)
    art.alpha_composite(white)

    body = _gradient((w, h), PINK, LAVENDER).convert("RGBA")
    body.putalpha(fill_mask)
    art.alpha_composite(body)

    gloss = Image.new("L", (w, h), 0)  # a soft highlight on the upper left
    ImageDraw.Draw(gloss).ellipse(
        [(margin + 1.5) * s, (margin + 3) * s, (margin + 15) * s, (margin + 19) * s], fill=105
    )
    gloss = gloss.filter(ImageFilter.GaussianBlur(3.2 * s))
    gloss_layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    gloss_layer.putalpha(Image.composite(gloss, Image.new("L", (w, h), 0), fill_mask))
    art.alpha_composite(gloss_layer)

    _face(art, s, mood, blink, margin, margin)

    out_scale = scale
    art = art.resize((max(1, int(w / _SS)), max(1, int(h / _SS))), Image.Resampling.LANCZOS)
    frame = Image.new("RGBA", (int(CANVAS * out_scale), int(CANVAS * out_scale)), (0, 0, 0, 0))
    frame.alpha_composite(art, (int((HOTSPOT[0] - margin) * out_scale), int((HOTSPOT[1] - margin) * out_scale)))
    return frame


def _rounded(draw: ImageDraw.ImageDraw, box: list[float], radius: float, fill: Any, outline: Any = None) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=max(1, int(_SS / 2)))


def render_bubble(scale: float, kind: str, phase: float) -> Image.Image:
    """A speech/thought bubble next to the pointer. ``phase`` is seconds, for the little animation inside."""
    s = _SS * scale
    w, h = int(84 * s), int(46 * s)
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shadow)
    _rounded(sd, [8 * s, 8 * s, 66 * s, 34 * s], 13 * s, 255)
    shadow = shadow.filter(ImageFilter.GaussianBlur(3 * s))
    sh = Image.new("RGBA", (w, h), (40, 20, 70, 0))
    sh.putalpha(shadow.point(lambda v: int(v * 0.25)))
    art.alpha_composite(sh, (0, int(1.5 * s)))

    draw = ImageDraw.Draw(art, "RGBA")
    _rounded(draw, [6 * s, 5 * s, 64 * s, 31 * s], 13 * s, (255, 255, 255, 238), (235, 225, 255, 255))
    draw.polygon([(11 * s, 29 * s), (7 * s, 40 * s), (21 * s, 30 * s)], fill=(255, 255, 255, 238))
    cy = 18 * s
    if kind == "type":
        for i in range(3):
            bounce = math.sin(phase * 7.0 - i * 0.9)
            r = (2.9 + 0.7 * max(0.0, bounce)) * s
            x = (22 + i * 13) * s
            y = cy - 2.4 * s * max(0.0, bounce)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=(*LAVENDER, 255))
    elif kind == "wait":
        for i, size_mul in enumerate((1.0, 0.8, 0.6)):
            drift = (phase * 0.9 + i * 0.33) % 1.0
            f = find_font(int(14 * s * size_mul), bold=True)
            draw.text(
                (20 * s + i * 13 * s, cy - 8 * s - drift * 3 * s),
                "z",
                font=f,
                fill=(*LAVENDER, int(255 * (1 - 0.5 * drift))),
            )
    elif kind == "ask":
        font = find_font(int(17 * s), bold=True)
        draw.text((35 * s, cy), "?", font=font, fill=(*PINK, 255), anchor="mm")
    elif kind == "done":
        r = 4.6 * s
        for cx in (31 * s, 39 * s):
            draw.ellipse([cx - r, cy - 3 * s - r, cx + r, cy - 3 * s + r], fill=(*PINK, 255))
        draw.polygon([(26 * s, cy - 1 * s), (44 * s, cy - 1 * s), (35 * s, cy + 9 * s)], fill=(*PINK, 255))
    return art.resize((max(1, int(w / _SS)), max(1, int(h / _SS))), Image.Resampling.LANCZOS)


def render_ring(scale: float, progress: float) -> Image.Image | None:
    """The tap ripple: a ring that grows and fades. ``progress`` runs 0..1; None when it is over."""
    if progress >= 1.0:
        return None
    s = _SS * scale
    radius = (7 + 38 * (1 - (1 - progress) ** 2)) * s
    size = int(2 * (radius + 6 * s))
    art = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art, "RGBA")
    mid = size / 2
    alpha = int(235 * (1 - progress) ** 1.4)
    draw.ellipse([mid - radius, mid - radius, mid + radius, mid + radius], outline=(*PINK, alpha), width=int(3.2 * s))
    inner = radius * 0.62
    draw.ellipse(
        [mid - inner, mid - inner, mid + inner, mid + inner], outline=(*LAVENDER, int(alpha * 0.7)), width=int(2 * s)
    )
    out = art.resize((max(1, int(size / _SS)), max(1, int(size / _SS))), Image.Resampling.LANCZOS)
    return out


def render_spark(scale: float, alpha: float, size: float) -> Image.Image:
    """A tiny four-point star for the trail."""
    s = _SS * scale
    px = max(8, int(size * s))
    art = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art, "RGBA")
    c = px / 2
    a = int(255 * max(0.0, min(1.0, alpha)))
    draw.polygon(
        [
            (c, 0),
            (c + c * 0.28, c - c * 0.28),
            (px, c),
            (c + c * 0.28, c + c * 0.28),
            (c, px),
            (c - c * 0.28, c + c * 0.28),
            (0, c),
            (c - c * 0.28, c - c * 0.28),
        ],
        fill=(*PINK, a),
    )
    return art.resize((max(2, int(px / _SS)), max(2, int(px / _SS))), Image.Resampling.LANCZOS)


@dataclass
class CursorFrameState:
    """Everything the renderer needs for one frame."""

    mood: str = "happy"
    blink: bool = False
    bubble: str | None = None
    phase: float = 0.0  # seconds, drives bubble animation
    ring: float | None = None  # 0..1 while a tap ripple is playing
    opacity: float = 1.0
    bob: float = 0.0  # vertical idle bob in logical px
    trail: list[tuple[float, float, float]] = field(default_factory=list)  # (dx, dy, strength) from the pointer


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
            spark = render_spark(sc, 0.55 * strength, 9 + 5 * strength)
            canvas.alpha_composite(
                spark, (max(0, int(hx + dx * sc - spark.width / 2)), max(0, int(hy + dy * sc - spark.height / 2)))
            )
        if st.ring is not None:
            ring = render_ring(sc, st.ring)
            if ring is not None:
                canvas.alpha_composite(ring, (int(hx - ring.width / 2), int(hy - ring.height / 2)))
        body = self._body(st.mood, st.blink)
        canvas.alpha_composite(body, (0, int(st.bob * sc)))
        if st.bubble:
            bubble = render_bubble(sc, st.bubble, st.phase)
            canvas.alpha_composite(bubble, (int(hx + 30 * sc), int(hy - 18 * sc + st.bob * sc)))
        if st.opacity < 0.999:
            alpha = canvas.getchannel("A").point(lambda v: int(v * max(0.0, st.opacity)))
            canvas.putalpha(alpha)
        return canvas


def ease_out_cubic(t: float) -> float:
    """Smooth deceleration curve: fast launch, gentle settle. Input clamped to 0..1."""
    clamped = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - clamped) ** 3


def adaptive_duration(distance: float) -> float:
    """Pick a natural glide duration in seconds based on travel distance in pixels."""
    return max(0.18, min(0.65, 0.14 + max(0.0, float(distance)) / 2200.0))


class CursorAnimator:
    """Smooth motion for the pointer: ease-out cubic glide toward the target, plus blink, ripple and trail.

    Pure maths with an injected clock, so it is easy to test. Positions are physical screen pixels.
    """

    ARRIVE_PIXELS = 10.0

    def __init__(self, x: float = 0.0, y: float = 0.0, *, stiffness: float = 140.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.tx = float(x)
        self.ty = float(y)
        self._start_x = float(x)
        self._start_y = float(y)
        self._move_started = 0.0
        self._move_duration = 0.0
        self.k = stiffness
        self.kind = "move"
        self.mood = "happy"
        self.bubble: str | None = None
        self.ring_started: float | None = None
        self._pending_click = False
        self._seq = -1
        self._blink_until = 0.0
        self._next_blink = 2.5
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
        first = self.tx == self.x == 0.0 and self.ty == self.y == 0.0 and self.opacity == 0.0
        self.tx, self.ty = float(x), float(y)
        if first:  # the very first target: appear there instead of flying in from the corner
            self.x, self.y = self.tx, self.ty
            self._start_x, self._start_y = self.tx, self.ty
            self._move_duration = 0.0
        else:
            self._start_x, self._start_y = self.x, self.y
            self._move_started = self.now
            dist = math.hypot(self.tx - self.x, self.ty - self.y)
            if duration is not None:  # settle in about this long, so the pointer lands when the real click does
                self._move_duration = max(0.12, min(2.0, float(duration)))
            else:
                self._move_duration = adaptive_duration(dist) if dist > 0.5 else 0.0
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
        if self._move_duration > 0.0:
            prev_x, prev_y = self.x, self.y
            elapsed = self.now - self._move_started
            progress = min(1.0, max(0.0, elapsed / self._move_duration))
            eased = ease_out_cubic(progress)
            self.x = self._start_x + (self.tx - self._start_x) * eased
            self.y = self._start_y + (self.ty - self._start_y) * eased
            if dt > 0.0:
                self.vx = (self.x - prev_x) / dt
                self.vy = (self.y - prev_y) / dt
            if progress >= 1.0:
                self.x, self.y = self.tx, self.ty
                self.vx, self.vy = 0.0, 0.0
                self._move_duration = 0.0
        else:
            self.vx, self.vy = 0.0, 0.0
        speed = math.hypot(self.vx, self.vy)
        if speed > 260:
            self.trail.appendleft((self.x, self.y, min(1.0, speed / 1400.0)))
        elif self.trail:
            self.trail.pop()
        if self._pending_click and self.distance() < self.ARRIVE_PIXELS and speed < 160:
            self._pending_click = False
            self.ring_started = self.now
        fade = 7.0 * dt
        self.opacity += max(-fade, min(fade, self.target_opacity - self.opacity))
        if self.now >= self._next_blink:
            self._blink_until = self.now + 0.13
            self._next_blink = self.now + 2.6 + (hash(round(self.now, 1)) % 20) / 10.0

    def frame_state(self) -> CursorFrameState:
        ring = None
        if self.ring_started is not None:
            progress = (self.now - self.ring_started) / 0.55
            ring = progress if progress < 1.0 else None
            if ring is None:
                self.ring_started = None
        mood = self.mood
        if ring is not None and mood == "happy":
            mood = "click"
        bob = math.sin(self.now * 2.4) * 2.0 if self.distance() < 3 else 0.0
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
    """Which face and bubble to show for what the agent is doing."""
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
    """A contact sheet of the moods and bubbles, for a quick visual check."""
    renderer = SpriteRenderer(scale)
    cells = [
        CursorFrameState(mood="happy"),
        CursorFrameState(mood="happy", blink=True),
        CursorFrameState(mood="click", ring=0.3),
        CursorFrameState(mood="think", bubble="ask"),
        CursorFrameState(mood="happy", bubble="type", phase=0.2),
        CursorFrameState(mood="sleep", bubble="wait", phase=0.4),
        CursorFrameState(mood="happy", bubble="done"),
        CursorFrameState(mood="happy", trail=[(-30 - 22 * i, -14 - 10 * i, 1 - i / 8) for i in range(6)]),
    ]
    size = renderer.size
    sheet = Image.new("RGBA", (size * 4, size * 2), (236, 230, 250, 255))
    for i, st in enumerate(cells):
        sheet.alpha_composite(renderer.frame(st), ((i % 4) * size, (i // 4) * size))
    return sheet
