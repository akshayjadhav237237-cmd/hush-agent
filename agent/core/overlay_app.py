"""The visible side of Hush: a cute cursor that shows what the agent is doing, and a small glass control window.

Run by the orchestrator as ``python -m core.overlay_app --run-dir <run folder>`` (it starts this itself), or on
its own with ``--idle`` (type what to build) or ``--tour`` (a short demo of the cursor and window, no run needed).

The overlay only reads ``overlay_state.json`` and writes the same control files the dashboard uses. Both of its
windows are hidden from screenshots (so the agent never sees or clicks them) and neither takes keyboard focus
unless you click the text box.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import tempfile
import threading
import time
from typing import Any

from PIL import Image

from core import overlay_win32 as w32
from core.overlay_glass import RADIUS, BarLayout, bar_size, render_bar
from core.overlay_logic import OverlayLogic
from core.overlay_sprites import CursorAnimator, SpriteRenderer

TICK_FAST_MS = 16
TICK_IDLE_MS = 33
BAR_REFRESH_SECONDS = 0.25
BACKDROP_REFRESH_SECONDS = 2.0
EDGE_MARGIN = 24


def _hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def flatten(img: Image.Image, backdrop: Image.Image | None) -> Image.Image:
    """Put the rounded glass picture on top of what is really behind it, so its edges blend in."""
    base = (
        backdrop.convert("RGBA").resize(img.size)
        if backdrop is not None
        else Image.new("RGBA", img.size, (0, 0, 0, 255))
    )
    base.alpha_composite(img)
    return base.convert("RGB")


def pick_corner(
    work: tuple[int, int, int, int], size: tuple[int, int], avoid: tuple[int, int] | None, current: str
) -> str:
    """A screen corner for the window that does not cover ``avoid`` (where the agent is about to click)."""
    left, top, right, bottom = work
    w, h = size
    corners = {
        "br": (right - w - EDGE_MARGIN, bottom - h - EDGE_MARGIN),
        "bl": (left + EDGE_MARGIN, bottom - h - EDGE_MARGIN),
        "tr": (right - w - EDGE_MARGIN, top + EDGE_MARGIN),
        "tl": (left + EDGE_MARGIN, top + EDGE_MARGIN),
    }
    if avoid is None:
        return current
    ax, ay = avoid
    for name in [current, "br", "bl", "tr", "tl"]:
        x, y = corners[name]
        if not (x - 40 <= ax <= x + w + 40 and y - 40 <= ay <= y + h + 40):
            return name
    return current


class TkShell:
    """Thin tkinter layer: shows the glass window and the cursor, and forwards clicks to ``OverlayLogic``."""

    def __init__(self, logic: OverlayLogic) -> None:
        import tkinter as tk

        self.tk = tk
        self.logic = logic
        self.root = tk.Tk()
        self.root.withdraw()
        self.scale = w32.dpi_scale() if w32.IS_WINDOWS else 1.0
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.title("Hush")
        self.canvas = tk.Canvas(self.root, highlightthickness=0, bd=0, bg="#000000", cursor="arrow")
        self.canvas.pack(fill="both", expand=True)
        self.image_id = self.canvas.create_image(0, 0, anchor="nw")
        self._photo: Any = None
        self.entry = tk.Entry(self.root, relief="flat", bd=0, highlightthickness=0, font=("Segoe UI", 10))
        self.entry_window = self.canvas.create_window(0, 0, anchor="nw", window=self.entry)
        self.layout = BarLayout(size=(10, 10))
        self.hover: str | None = None
        self.focus_input = False
        self._placeholder_on = True
        self._prev_foreground = 0
        self._drag: tuple[int, int] | None = None
        self._corner = "br"
        self._custom_pos = False
        self._pos = (0, 0)
        self._size = (0, 0)
        self._last_bar = 0.0
        self._last_backdrop = 0.0
        self._backdrop: Image.Image | None = None
        self._bar_key: Any = None
        self._hwnd = 0
        self.excluded = False
        self._avoid: tuple[int, int] | None = None
        self._last_target_seq = -1

        self.renderer = SpriteRenderer(self.scale)
        self.anim = CursorAnimator()
        self.cursor_win: w32.LayeredWindow | None = None
        self._last_tick = time.monotonic()
        self._cursor_raised = 0.0
        self._quit = False

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda _e: self._set_hover(None))
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_drag", None))
        self.entry.bind("<Return>", self._on_send)
        self.entry.bind("<Escape>", lambda _e: self._release_focus())
        self.entry.bind("<FocusIn>", self._entry_focus_in)
        self.entry.bind("<FocusOut>", self._entry_focus_out)

    # -- setup -----------------------------------------------------------------------------------------------
    def start(self) -> None:
        self._render_bar(force=True)
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.update()
        if w32.IS_WINDOWS:
            self._hwnd = w32.root_hwnd(self.root.winfo_id())
            self.excluded = w32.exclude_from_capture(self._hwnd)
            w32.make_tool_window(self._hwnd)
            w32.set_no_activate(self._hwnd, True)
            try:
                self.cursor_win = w32.LayeredWindow(self.renderer.size, self.renderer.size)
            except OSError:
                self.cursor_win = None
        self._place()
        self.root.after(TICK_FAST_MS, self._tick)

    def run(self) -> int:
        self.start()
        self.root.mainloop()
        if self.cursor_win is not None:
            self.cursor_win.destroy()
        return 0

    # -- window placement ------------------------------------------------------------------------------------
    def _work_area(self) -> tuple[int, int, int, int]:
        if w32.IS_WINDOWS:
            left, top, width, height = w32.virtual_screen()
            # Use the primary monitor for placement.
            return (
                0,
                0,
                min(width, self.root.winfo_screenwidth()),
                min(height, self.root.winfo_screenheight() - int(48 * self.scale)),
            )
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _place(self) -> None:
        if self._size == (0, 0):
            return
        if not self._custom_pos:
            left, top, right, bottom = self._work_area()
            w, h = self._size
            corners = {
                "br": (right - w - EDGE_MARGIN, bottom - h - EDGE_MARGIN),
                "bl": (left + EDGE_MARGIN, bottom - h - EDGE_MARGIN),
                "tr": (right - w - EDGE_MARGIN, top + EDGE_MARGIN),
                "tl": (left + EDGE_MARGIN, top + EDGE_MARGIN),
            }
            self._pos = corners[self._corner]
        self.root.geometry(f"{self._size[0]}x{self._size[1]}+{self._pos[0]}+{self._pos[1]}")
        if self._hwnd:
            w32.round_corners(self._hwnd, self._size[0], self._size[1], int(RADIUS * self.scale))

    def _dodge(self, x: int, y: int) -> None:
        """Move out of the way before the agent clicks where the window currently is."""
        left, top, right, bottom = self._work_area()
        corner = pick_corner((left, top, right, bottom), self._size, (x, y), self._corner)
        if self._custom_pos:
            wx, wy = self._pos
            w, h = self._size
            if not (wx - 40 <= x <= wx + w + 40 and wy - 40 <= y <= wy + h + 40):
                return
            self._custom_pos = False
        if corner != self._corner:
            self._corner = corner
            self._place()

    # -- rendering the glass window --------------------------------------------------------------------------
    def _grab_backdrop(self, size: tuple[int, int]) -> None:
        if not self.excluded:
            self._backdrop = None
            return
        try:
            from PIL import ImageGrab

            x, y = self._pos
            self._backdrop = ImageGrab.grab(bbox=(x, y, x + size[0], y + size[1]), all_screens=True)
        except Exception:  # noqa: BLE001 - no backdrop just means a plain frosted look
            self._backdrop = None

    def _render_bar(self, force: bool = False) -> None:
        model = self.logic.bar_model(hover=self.hover, focus_input=self.focus_input)
        size = bar_size(model, self.scale)
        key = (
            model.mode,
            model.status,
            model.detail,
            model.elapsed,
            model.question,
            model.collapsed,
            model.hover,
            model.focus_input,
            int(model.pulse * 4) if model.mode in ("running", "asking") else 0,
            size,
            model.progress,
        )
        if not force and key == self._bar_key:
            return
        self._bar_key = key
        if size != self._size:
            self._size = size
            self._place()
            self._grab_backdrop(size)
            self.canvas.configure(width=size[0], height=size[1])
        elif time.monotonic() - self._last_backdrop > BACKDROP_REFRESH_SECONDS and self._drag is None:
            self._grab_backdrop(size)
        if self._backdrop is not None and self._backdrop.size != size:
            self._backdrop = self._backdrop.resize(size)
        self._last_backdrop = time.monotonic() if self._backdrop is not None else self._last_backdrop
        img, layout = render_bar(model, self.scale, self._backdrop)
        flat = flatten(img, self._backdrop)
        buf = io.BytesIO()
        flat.save(buf, format="PNG")
        self._photo = self.tk.PhotoImage(data=buf.getvalue())
        self.canvas.itemconfigure(self.image_id, image=self._photo)
        self.layout = layout
        self._update_entry(layout, model.placeholder)

    def _update_entry(self, layout: BarLayout, placeholder: str) -> None:
        if layout.input_rect is None:
            self.canvas.itemconfigure(self.entry_window, state="hidden")
            return
        x0, y0, x1, y1 = layout.input_rect
        self.canvas.itemconfigure(self.entry_window, state="normal", width=x1 - x0, height=y1 - y0)
        self.canvas.coords(self.entry_window, x0, y0)
        bg = _hex(layout.input_bg)
        fg = _hex(layout.muted) if self._placeholder_on else _hex(layout.input_fg)
        self.entry.configure(bg=bg, fg=fg, insertbackground=_hex(layout.input_fg), disabledbackground=bg)
        if self._placeholder_on:  # the hint text lives in the box until you click it
            self.entry.delete(0, "end")
            self.entry.insert(0, placeholder)
        self.entry.configure(font=("Segoe UI", -max(11, int(13.5 * self.scale))))

    # -- input -----------------------------------------------------------------------------------------------
    def _set_hover(self, name: str | None) -> None:
        if name != self.hover:
            self.hover = name
            self.canvas.configure(cursor="hand2" if name and name != "input" else "arrow")
            self._render_bar(force=True)

    def _on_motion(self, event: Any) -> None:
        self._set_hover(self.layout.hit(event.x, event.y))

    def _on_press(self, event: Any) -> None:
        name = self.layout.hit(event.x, event.y)
        if name == "input":
            self._focus_entry()
            return
        if name in (None,):
            self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())
            return
        text = self._typed() if name == "send" else ""
        outcome = self.logic.act(name, text)
        if name == "send" and text:
            self._clear_entry()
        if outcome == "quit":
            self._quit = True
            self.root.quit()
        self._render_bar(force=True)

    def _on_drag(self, event: Any) -> None:
        if self._drag is None:
            return
        self._custom_pos = True
        self._pos = (event.x_root - self._drag[0], event.y_root - self._drag[1])
        self.root.geometry(f"+{self._pos[0]}+{self._pos[1]}")

    def _typed(self) -> str:
        return "" if self._placeholder_on else self.entry.get()

    def _clear_entry(self) -> None:
        self.entry.delete(0, "end")
        self._placeholder_on = True

    def _on_send(self, _event: Any) -> None:
        text = self._typed()
        outcome = self.logic.act("send", text)
        if text:
            self._clear_entry()
        self._release_focus()
        if outcome == "quit":
            self._quit = True
            self.root.quit()
        self._render_bar(force=True)

    def _focus_entry(self) -> None:
        if self._hwnd:
            self._prev_foreground = w32.foreground_window()
            w32.set_no_activate(self._hwnd, False)
            w32.restore_foreground(self._hwnd)
        self.focus_input = True
        if self._placeholder_on:
            self._placeholder_on = False
            self.entry.delete(0, "end")
        self.entry.focus_force()
        self._render_bar(force=True)

    def _entry_focus_in(self, _event: Any) -> None:
        self.focus_input = True

    def _entry_focus_out(self, _event: Any) -> None:
        self._release_focus()

    def _release_focus(self) -> None:
        if not self.focus_input and not self._hwnd:
            return
        self.focus_input = False
        if not self.entry.get().strip():
            self._placeholder_on = True
        if self._hwnd:
            w32.set_no_activate(self._hwnd, True)
            if self._prev_foreground and self._prev_foreground != self._hwnd:
                w32.restore_foreground(self._prev_foreground)
            self._prev_foreground = 0
        self.root.focus_set()
        self._render_bar(force=True)

    # -- the cursor ------------------------------------------------------------------------------------------
    def _update_cursor(self, dt: float) -> bool:
        """Advance the cursor and show it. Returns True while it is animating (so ticks stay fast)."""
        plan = self.logic.cursor_plan()
        self.anim.set_mode(plan["mood"], plan["bubble"], bool(plan["visible"]))
        cur = plan["cursor"]
        if cur and "x" in cur and "y" in cur:
            seq = int(cur.get("seq", -1))
            if seq != self._last_target_seq:
                self._last_target_seq = seq
                if cur.get("kind") == "click":
                    self._dodge(int(cur["x"]), int(cur["y"]))
            self.anim.set_target(
                float(cur["x"]), float(cur["y"]), str(cur.get("kind", "move")), seq, cur.get("duration")
            )
        self.anim.step(dt)
        win = self.cursor_win
        if win is None:
            return False
        if self.anim.opacity < 0.01 and self.anim.target_opacity == 0.0:
            win.hide()
            return False
        frame = self.renderer.frame(self.anim.frame_state())
        hx, hy = self.renderer.hotspot
        win.present(frame, int(self.anim.x) - hx, int(self.anim.y) - hy)
        now = time.monotonic()
        if now - self._cursor_raised > 2.0:
            win.keep_on_top()
            if self._hwnd:
                w32.keep_on_top(self._hwnd)
            self._cursor_raised = now
        return True

    # -- main loop -------------------------------------------------------------------------------------------
    def _tick(self) -> None:
        if self._quit:
            return
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        try:
            self.logic.refresh()
            animating = self._update_cursor(dt)
            if now - self._last_bar >= BAR_REFRESH_SECONDS:
                self._last_bar = now
                self._render_bar()
            if self.logic.should_exit():
                self._quit = True
                self.root.quit()
                return
        except Exception as exc:  # noqa: BLE001 - keep the window alive; a drawing hiccup is not fatal
            if os.getenv("HUSH_OVERLAY_DEBUG"):
                print(f"overlay tick error: {exc!r}", file=sys.stderr)
        self.root.after(TICK_FAST_MS if animating else TICK_IDLE_MS, self._tick)


def run_tour() -> int:
    """A short scripted demo: the cursor glides around, taps, types, naps and asks a question."""
    from core.overlay_state import StatusPublisher

    folder = tempfile.mkdtemp(prefix="hush-tour-")
    pub = StatusPublisher(folder, idea="a short tour", max_steps=12)
    pub.start()
    logic = OverlayLogic(folder, idle=False)
    shell = TkShell(logic)
    sw, sh = shell.root.winfo_screenwidth(), shell.root.winfo_screenheight()

    def script() -> None:
        time.sleep(1.0)
        stops = [
            (0.30, 0.30, "click", "Opening Claude"),
            (0.62, 0.40, "click", "Clicking the prompt box"),
            (0.62, 0.40, "type", "Typing the prompt (Claude)"),
            (0.45, 0.70, "click", "Pressing Send"),
            (0.45, 0.70, "wait", "Waiting for the answer"),
        ]
        for step, (fx, fy, kind, text) in enumerate(stops, start=1):
            pub.update(status=text, step=step, kind=kind if kind != "click" else "move")
            pub.cursor_to(int(sw * fx), int(sh * fy), "click" if kind == "click" else "move", 0.7)
            time.sleep(3.0)
        pub.set_question("Approve sending this to Claude? (yes/no)", yes_no=True)
        time.sleep(6.0)
        pub.clear_question()
        pub.update(status="All done", kind="move")
        pub.finish(0)

    threading.Thread(target=script, daemon=True).start()
    return shell.run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hush visible cursor and control window")
    parser.add_argument("--run-dir", default=None, help="run folder to show")
    parser.add_argument("--idle", action="store_true", help="standalone launcher: type what to build")
    parser.add_argument("--tour", action="store_true", help="show a short demo, no run needed")
    args = parser.parse_args(argv)
    if sys.platform != "win32" and not os.getenv("HUSH_OVERLAY_ALLOW_NONWIN"):
        print("The visible cursor and control window are for Windows.")
        return 1
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("Python's tkinter is missing, so the visible cursor and control window cannot start.")
        return 1
    if w32.IS_WINDOWS:
        from core.dpi import make_dpi_aware

        make_dpi_aware()
    if args.tour:
        return run_tour()
    if not args.run_dir and not args.idle:
        print("Give --run-dir <folder>, or use --idle or --tour.")
        return 1
    from core.constants import RUNS_DIR

    logic = OverlayLogic(args.run_dir, idle=bool(args.idle), runs_dir=RUNS_DIR)
    return TkShell(logic).run()


if __name__ == "__main__":
    raise SystemExit(main())
