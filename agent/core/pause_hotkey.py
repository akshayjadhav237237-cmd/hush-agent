"""Ctrl+Alt+P: pause the agent so you can use the mouse and keyboard, press again to let it carry on.

Like the Ctrl+Alt+K kill switch this polls the key state globally (Windows only). It toggles the same ``PAUSE``
file the dashboard and the overlay use. While paused, the agent stops before its next click or keystroke (see
``control_files.wait_while_paused``) and, when you resume, it is told to look at the screen again because you may
have changed things.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable

from core import control_files

HOTKEY_DESCRIPTION = "Ctrl+Alt+P (pause or resume)"
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_P = 0x50


class PauseHotkey:
    """Toggle the PAUSE file when Ctrl+Alt+P is pressed (once per press, not while held)."""

    def __init__(
        self,
        run_dir: str,
        *,
        get_key_state: Callable[[int], int] | None = None,
        poll_hz: float = 20.0,
        sleep: Callable[[float], None] = time.sleep,
        on_toggle: Callable[[bool], None] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.get_key_state = get_key_state
        self.poll_hz = poll_hz
        self.sleep = sleep
        self.on_toggle = on_toggle
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._down = False
        self.last_error: Exception | None = None

    def start(self) -> bool:
        """Begin watching. Returns False where the key state cannot be read (not Windows)."""
        if self._thread is not None and self._thread.is_alive():
            return True
        if self.get_key_state is None:
            if sys.platform != "win32":
                return False
            try:
                import ctypes

                self.get_key_state = ctypes.windll.user32.GetAsyncKeyState  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001
                self.last_error = exc
                return False
        self._thread = threading.Thread(target=self._run, name="hush-pause-hotkey", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def poll_once(self) -> bool:
        """Check the keys once. Returns True if this call toggled the pause."""
        if self.get_key_state is None:
            return False
        pressed = all(bool(self.get_key_state(vk) & 0x8000) for vk in (VK_CONTROL, VK_MENU, VK_P))
        toggled = False
        if pressed and not self._down:
            toggled = True
            self.toggle()
        self._down = pressed
        return toggled

    def toggle(self) -> bool:
        """Flip the pause on or off. Returns the new state (True = paused)."""
        paused = not control_files.is_paused(self.run_dir)
        control_files.set_paused(self.run_dir, paused)
        if self.on_toggle is not None:
            try:
                self.on_toggle(paused)
            except Exception:  # noqa: BLE001 - the view must not undo a pause
                pass
        return paused

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception as exc:  # noqa: BLE001 - keep watching through transient OS errors
                self.last_error = exc
            self.sleep(1.0 / self.poll_hz)
