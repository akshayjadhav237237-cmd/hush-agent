"""What the overlay window shows and what its buttons do, with no window code in it (so it can be tested).

The overlay is only a view: it reads ``overlay_state.json`` that the agent writes, and its buttons write the same
small control files the dashboard uses (PAUSE, NOTES.jsonl, STOP, ANSWER.json).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from core import control_files
from core.overlay_glass import BarModel
from core.overlay_sprites import mood_and_bubble
from core.overlay_state import is_stale, read_state

FINISHED_LINGER_SECONDS = 12.0
IDLE_PLACEHOLDER = "Describe what to build..."
RUN_PLACEHOLDER = "Tell Hush something..."
ANSWER_PLACEHOLDER = "Type your answer..."


def format_elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_tokens(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1000:
        return f"{count / 1000:.1f}k"
    return str(count)


def usage_summary(usage: dict[str, Any] | None) -> str:
    """A short usage chip like '18.2k tokens · 14 calls', or '' when nothing is known."""
    if not isinstance(usage, dict):
        return ""
    total = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
    calls = int(usage.get("calls") or 0)
    parts: list[str] = []
    if total:
        parts.append(f"{format_tokens(total)} tokens")
    if calls:
        parts.append(f"{calls} calls")
    cost = usage.get("cost")
    if isinstance(cost, (int, float)) and cost > 0:
        parts.append(f"~${cost:.2f}")
    limit = usage.get("token_limit")
    if isinstance(limit, (int, float)) and limit > 0 and total:
        parts.append(f"{min(100, int(100 * total / limit))}% of limit")
    return " · ".join(parts)


class OverlayLogic:
    """State to window model, and window actions to control files."""

    def __init__(
        self,
        run_dir: str | None = None,
        *,
        idle: bool = False,
        clock: Callable[[], float] = time.time,
        spawner: Callable[[str], Any] | None = None,
        runs_dir: str | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.idle = idle
        self._clock = clock
        self._spawner = spawner
        self.runs_dir = runs_dir
        self.state: dict[str, Any] | None = None
        self._mtime = 0.0
        self.child: Any | None = None
        self._child_started = 0.0
        self._finished_at: float | None = None
        self.collapsed = False
        self.message = ""  # a short note from the window itself, e.g. "Sent"
        self._message_until = 0.0

    # -- reading ---------------------------------------------------------------------------------------------
    def refresh(self) -> dict[str, Any] | None:
        if self.run_dir is None:
            self._find_child_run()
        if self.run_dir is None:
            self.state = None
            return None
        path = os.path.join(self.run_dir, "overlay_state.json")
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return self.state
        if mtime != self._mtime or self.state is None:
            state = read_state(self.run_dir)
            if state is not None:
                self.state = state
                self._mtime = mtime
        if self.state and self.state.get("finished") and self._finished_at is None:
            self._finished_at = self._clock()
        return self.state

    def _find_child_run(self) -> None:
        """After starting a run from the window, find the folder it created."""
        if self.child is None or not self.runs_dir or not os.path.isdir(self.runs_dir):
            return
        pid = getattr(self.child, "pid", None)
        try:
            names = sorted(os.listdir(self.runs_dir), reverse=True)[:6]
        except OSError:
            return
        for name in names:
            folder = os.path.join(self.runs_dir, name)
            state = read_state(folder)
            if state and state.get("pid") == pid:
                self.run_dir = folder
                return

    # -- model -----------------------------------------------------------------------------------------------
    def paused(self) -> bool:
        return bool(self.run_dir) and control_files.is_paused(self.run_dir or "")

    def mode(self) -> str:
        state = self.state
        if self.run_dir is None or state is None:
            if self.child is not None and self.child.poll() is None:
                return "running"  # starting up
            return "idle"
        if state.get("finished"):
            code = state.get("exit_code")
            return "done" if not code else "stopped"
        if is_stale(state, self._clock()):
            return "stopped"
        if state.get("question"):
            return "asking"
        if self.paused() or state.get("paused"):
            return "paused"
        return "running"

    def bar_model(self, hover: str | None = None, focus_input: bool = False) -> BarModel:
        state = self.state or {}
        mode = self.mode()
        now = self._clock()
        status = str(state.get("status") or "")
        detail_parts: list[str] = []
        step, max_steps = int(state.get("step") or 0), int(state.get("max_steps") or 0)
        progress = None
        if max_steps > 0 and mode in ("running", "paused", "asking"):
            detail_parts.append(f"Step {step} of {max_steps}")
            progress = min(1.0, step / max_steps)
        chip = usage_summary(state.get("usage"))
        if chip:
            detail_parts.append(chip)
        question = state.get("question") or {}
        if mode == "running" and self.run_dir is None:
            status = "Starting..."
        elif mode == "paused" and not state.get("paused"):
            status = "Pausing after this step..."
        elif mode == "asking":
            status = "Needs you"
        elif mode == "stopped" and is_stale(self.state, now) and not state.get("finished"):
            status = "Lost contact with Hush"
        elif mode == "done":
            status = "Finished"
        elif mode == "stopped":
            status = "Stopped"
        elif mode == "idle":
            status = "What should I build?"
        if self._message_until > now and self.message:
            detail_parts = [self.message]
        started = state.get("started")
        elapsed = ""
        if isinstance(started, (int, float)) and mode != "idle":
            end = self._finished_at if self._finished_at is not None and mode in ("done", "stopped") else now
            elapsed = format_elapsed(end - float(started))
        if mode == "asking":
            placeholder = ANSWER_PLACEHOLDER
        elif mode == "idle":
            placeholder = IDLE_PLACEHOLDER
        else:
            placeholder = RUN_PLACEHOLDER
        return BarModel(
            mode=mode,
            status=status,
            detail=" · ".join(detail_parts),
            elapsed=elapsed,
            progress=progress,
            question=str(question.get("text") or ""),
            yes_no=bool(question.get("yes_no")),
            collapsed=self.collapsed,
            hover=hover,
            focus_input=focus_input,
            placeholder=placeholder,
            send_label="Start" if mode == "idle" else "Send",
            pulse=now,
        )

    def cursor_plan(self) -> dict[str, Any]:
        """What the cute cursor should do: whether it shows, its face and bubble, and where it is heading."""
        state = self.state or {}
        mode = self.mode()
        visible = mode in ("running", "paused", "asking", "done") and not self.collapsed_cursor_hidden()
        kind = str(state.get("kind") or "move")
        mood, bubble = mood_and_bubble(
            kind,
            paused=mode == "paused",
            asking=mode == "asking",
            finished=mode == "done",
        )
        cursor = state.get("cursor") if isinstance(state.get("cursor"), dict) else None
        return {"visible": visible, "mood": mood, "bubble": bubble, "cursor": cursor}

    def collapsed_cursor_hidden(self) -> bool:
        # The cursor stays visible when the window is collapsed; only a finished or lost run hides it.
        return self.state is None and self.run_dir is None

    # -- actions ---------------------------------------------------------------------------------------------
    def say(self, text: str, seconds: float = 3.0) -> None:
        self.message = text
        self._message_until = self._clock() + seconds

    def act(self, name: str, text: str = "") -> str | None:
        """Run a button or the send box. Returns 'quit' when the window should close."""
        run_dir = self.run_dir
        if name == "collapse":
            self.collapsed = not self.collapsed
            return None
        if name == "expand":
            self.collapsed = False
            return None
        if name == "close":
            if self.idle:
                self.reset()
                return None
            return "quit"
        if name == "send":
            return self._send(text)
        if run_dir is None:
            return None
        if name == "pause":
            control_files.set_paused(run_dir, True)
            self.say("Pausing after this step...")
        elif name == "resume":
            control_files.set_paused(run_dir, False)
        elif name == "stop":
            control_files.request_stop(run_dir)
            self.say("Stopping...")
        elif name in ("yes", "no"):
            control_files.push_answer(run_dir, name)
            self.say("Answered " + name)
        return None

    def _send(self, text: str) -> str | None:
        text = " ".join(text.split())
        if not text:
            return None
        mode = self.mode()
        if mode == "idle":
            self.start_run(text)
            return None
        if self.run_dir is None:
            return None
        if mode == "asking":
            control_files.push_answer(self.run_dir, text)
            self.say("Answer sent")
        elif mode in ("running", "paused"):
            if control_files.push_note(self.run_dir, text):
                self.say("Sent. Hush reads it at its next step.")
            else:
                self.say("Too many messages waiting")
        return None

    def start_run(self, idea: str) -> None:
        spawn = self._spawner or default_spawner
        try:
            self.child = spawn(idea)
        except OSError:
            self.say("Could not start Hush")
            return
        self._child_started = self._clock()
        self.state = None
        self.run_dir = None
        self._mtime = 0.0
        self._finished_at = None

    def reset(self) -> None:
        self.run_dir = None
        self.state = None
        self.child = None
        self._finished_at = None
        self._mtime = 0.0

    def should_exit(self) -> bool:
        """The window closes by itself shortly after its run finished (not when it is the standalone launcher)."""
        if self.idle:
            return False
        if self._finished_at is not None and self._clock() - self._finished_at > FINISHED_LINGER_SECONDS:
            return True
        return self.state is not None and is_stale(self.state, self._clock()) and not self.state.get("finished")


def default_spawner(idea: str) -> subprocess.Popen[Any]:
    """Start a real Hush run as a child of the window (it publishes its state, and shows no second window)."""
    from core.constants import RUNS_DIR
    from core.overlay_launch import AGENT_DIR

    os.makedirs(RUNS_DIR, exist_ok=True)
    env = dict(os.environ)
    env["HUSH_OVERLAY"] = "external"
    log_path = os.path.join(AGENT_DIR, "runs", "overlay-run.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log = open(log_path, "ab")  # noqa: SIM115 - handed to the child process, which owns it for its lifetime
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(
        [sys.executable, os.path.join(AGENT_DIR, "orchestrator.py"), idea],
        cwd=AGENT_DIR,
        env=env,
        stdin=subprocess.PIPE,  # held open and silent: answers come from the window instead of a terminal
        stdout=log,
        stderr=log,
        creationflags=flags,
    )
