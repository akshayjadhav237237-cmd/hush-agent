"""Start the visible-cursor overlay next to a run and connect it to the agent.

The overlay is a separate process (``core.overlay_app``) that only reads ``overlay_state.json`` and writes the
same small control files the dashboard uses (PAUSE, NOTES.jsonl, STOP, ANSWER.json). If it cannot start, the run
carries on exactly as before.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import threading
from typing import Any

from core import control_files
from core.overlay_state import StatusPublisher

_OFF = ("0", "false", "off", "no")
AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def overlay_enabled(
    args: Any,
    *,
    real_workflow: bool,
    test_mode: bool,
    desktop_factory: Any | None,
    platform: str | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    """On by default for real runs on Windows; ``--no-overlay`` or ``HUSH_OVERLAY=0`` turns it off."""
    environ = os.environ if env is None else env
    if getattr(args, "no_overlay", False) or environ.get("HUSH_OVERLAY", "").strip().lower() in _OFF:
        return False
    if test_mode or desktop_factory is not None or getattr(args, "demo", False) or not real_workflow:
        return False
    return (platform or sys.platform) == "win32"


def tkinter_available() -> bool:
    try:
        return importlib.util.find_spec("tkinter") is not None
    except (ImportError, ValueError):
        return False


def overlay_command(run_dir: str, python: str | None = None) -> list[str]:
    return [python or sys.executable, "-m", "core.overlay_app", "--run-dir", run_dir]


def spawn_overlay(run_dir: str) -> subprocess.Popen[Any] | None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.Popen(
            overlay_command(run_dir),
            cwd=AGENT_DIR,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        return None


class OverlayHandle:
    """What the CLI keeps while a run is going; ``close`` tells the overlay the run is over."""

    def __init__(self, publisher: StatusPublisher, stop_watch: threading.Event, proc: Any | None) -> None:
        self.publisher = publisher
        self.proc = proc
        self._stop_watch = stop_watch

    def close(self, exit_code: int | None = None) -> None:
        self._stop_watch.set()
        self.publisher.finish(exit_code)
        self.publisher.close()


def attach(
    ctx: Any,
    *,
    notifier: Any,
    desktop: Any,
    kill: Any,
    max_steps: int,
    idea: str,
    spawn: bool = True,
) -> OverlayHandle:
    """Create the status publisher, connect the controls to the run, and (optionally) start the overlay window."""
    run_dir = ctx.run_dir
    publisher = StatusPublisher(run_dir, idea=idea, max_steps=max_steps)
    ctx.status = publisher
    publisher.start()

    stop_watch = control_files.watch_for_stop(run_dir, kill.trigger)

    def _on_question(text: str, yes_no: bool) -> None:
        control_files.clear_answer(run_dir)
        publisher.set_question(text, yes_no=yes_no)

    notifier.answer_sources.append(lambda: control_files.pop_answer(run_dir))
    notifier.on_question = _on_question
    notifier.on_answered = publisher.clear_question

    if hasattr(desktop, "cursor_hook"):
        desktop.cursor_hook = publisher.cursor_to
        desktop.glide = True
    browser = getattr(ctx, "browser", None)
    if browser is not None and hasattr(browser, "cursor_hook"):
        browser.cursor_hook = publisher.cursor_to

    proc = spawn_overlay(run_dir) if spawn else None
    return OverlayHandle(publisher, stop_watch, proc)
