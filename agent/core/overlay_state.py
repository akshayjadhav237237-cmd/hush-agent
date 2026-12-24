"""Live status the overlay (cute cursor and glass window) shows.

The agent writes ``<run_dir>/overlay_state.json`` (atomically, a few times a second at most); the overlay is a
separate process that only reads it. Everything in it is a short, redacted description: no page text, no prompts.
Nothing here ever raises into a run: the overlay is a view, and a broken view must not stop a build.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from typing import Any

from core.audit import redact

STATE_FILE = "overlay_state.json"
HEARTBEAT_SECONDS = 1.0
STALE_AFTER_SECONDS = 15.0
MAX_STATUS_CHARS = 140
MAX_IDEA_CHARS = 160
MAX_QUESTION_CHARS = 300

_TYPING_TOOLS = frozenset(
    {"paste_text", "paste_artifact", "browser_send_prompt", "browser_send_artifact", "antigravity_send_artifact"}
)
_WAITING_TOOLS = frozenset({"wait", "browser_wait_done", "antigravity_wait_done"})
_FRIENDLY: dict[str, str] = {
    "open_app": "Opening an app",
    "open_url": "Opening a page",
    "focus_window": "Switching windows",
    "paste_text": "Typing into the app",
    "paste_artifact": "Pasting the prepared prompt.",
    "press_keys": "Pressing keys",
    "click": "Clicking",
    "scroll": "Scrolling",
    "screenshot": "Checking the screen.",
    "read_clipboard": "Reading the clipboard.",
    "wait": "Waiting a moment.",
    "run_cmd": "Checking the project.",
    "graph_build": "Mapping out the code.",
    "graph_update": "Updating the code map.",
    "graph_report": "Reading the code map.",
    "graph_query": "Looking through the code map.",
    "graph_explain": "Reading the code map.",
    "graph_path": "Tracing the code map.",
    "save_artifact": "Saving a note.",
    "report_limit": "Waiting for the usage limit to reset.",
    "notify_human": "Waiting for your reply.",
    "finish": "Wrapping up.",
    "switch_account": "Switching accounts.",
    "browser_send_prompt": "Typing the prompt",
    "browser_send_artifact": "Typing the prompt",
    "browser_wait_done": "Waiting for the answer",
    "browser_get_reply": "Reading the reply.",
    "browser_select_mode": "Picking a mode.",
    "antigravity_open_workspace": "Opening the project in Antigravity.",
    "antigravity_send_artifact": "Working on the build plan.",
    "antigravity_wait_done": "Watching Antigravity build.",
    "snapshot_project": "Saving a project snapshot.",
}


def describe_action(tool: str, args: dict[str, Any] | None = None) -> str:
    """One short sentence for what a tool call is doing, for the window (never includes typed text)."""
    args = args or {}
    base = _FRIENDLY.get(tool, "Working")
    app = str(args.get("app") or "").strip().lower()
    if app in ("claude", "gemini") and tool.startswith("browser_"):
        return f"{base} ({app.title()})"
    if tool == "focus_window":
        title = str(args.get("title_contains") or "").strip()
        if title:
            return f"Switching to {title[:40]}"
    if tool == "open_app":
        name = str(args.get("name") or "").strip()
        if name:
            return f"Opening {name[:40]}"
    if tool == "press_keys":
        keys = str(args.get("keys") or "").strip()
        if keys:
            return f"Pressing {keys[:30]}"
    return base


def cursor_kind_for(tool: str) -> str:
    """How the cute cursor should act while a tool runs: 'type', 'wait' or 'move'."""
    if tool in _TYPING_TOOLS:
        return "type"
    if tool in _WAITING_TOOLS:
        return "wait"
    return "move"


def state_path(run_dir: str) -> str:
    return os.path.join(run_dir, STATE_FILE)


def read_state(run_dir: str) -> dict[str, Any] | None:
    try:
        with open(state_path(run_dir), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def is_stale(state: dict[str, Any] | None, now: float | None = None) -> bool:
    """True when the agent stopped updating the file without saying it finished (it crashed or was killed)."""
    if not state:
        return True
    if state.get("finished"):
        return False
    beat = state.get("heartbeat")
    if not isinstance(beat, (int, float)):
        return True
    return ((now if now is not None else time.time()) - float(beat)) > STALE_AFTER_SECONDS


class StatusPublisher:
    """Writes the overlay's state file. Safe to call from any thread; never raises."""

    def __init__(
        self,
        run_dir: str,
        *,
        idea: str = "",
        max_steps: int = 0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.run_dir = run_dir
        self._clock = clock
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cursor_seq = 0
        started = clock()
        self._state: dict[str, Any] = {
            "v": 1,
            "pid": os.getpid(),
            "started": started,
            "heartbeat": started,
            "idea": redact(" ".join(idea.split()), limit=MAX_IDEA_CHARS),
            "status": "Starting",
            "tool": "",
            "step": 0,
            "max_steps": int(max_steps),
            "cursor": None,
            "question": None,
            "usage": None,
            "finished": False,
            "exit_code": None,
        }

    # -- updates -------------------------------------------------------------------------------------------
    def update(self, **fields: Any) -> None:
        with self._lock:
            if "idea" in fields:
                fields["idea"] = redact(" ".join(str(fields["idea"]).split()), limit=MAX_IDEA_CHARS)
            if "status" in fields:
                fields["status"] = redact(" ".join(str(fields["status"]).split()), limit=MAX_STATUS_CHARS)
            if "question" in fields and isinstance(fields["question"], dict) and "text" in fields["question"]:
                q = dict(fields["question"])
                q["text"] = redact(" ".join(str(q["text"]).split()), limit=MAX_QUESTION_CHARS)
                fields["question"] = q
            self._state.update(fields)
            self._flush()

    def action(self, tool: str, args: dict[str, Any] | None = None, *, step: int | None = None) -> None:
        fields: dict[str, Any] = {"status": describe_action(tool, args), "tool": tool, "kind": cursor_kind_for(tool)}
        if step is not None:
            fields["step"] = step
        self.update(**fields)

    def cursor_to(self, x: float, y: float, kind: str = "move", duration: float = 0.4) -> None:
        """Tell the overlay where the agent is acting (physical screen pixels) and how long to take getting there."""
        with self._lock:
            self._cursor_seq += 1
            self._state["cursor"] = {
                "x": int(x),
                "y": int(y),
                "kind": kind,
                "duration": round(float(duration), 2),
                "seq": self._cursor_seq,
                "t": self._clock(),
            }
            self._flush()

    def set_question(self, text: str, *, yes_no: bool = False) -> None:
        self.update(
            question={
                "text": redact(" ".join(text.split()), limit=MAX_QUESTION_CHARS),
                "yes_no": bool(yes_no),
                "t": self._clock(),
            }
        )

    def clear_question(self) -> None:
        self.update(question=None)

    def set_usage(self, usage: dict[str, Any] | None) -> None:
        self.update(usage=usage)

    def finish(self, exit_code: int | None = None) -> None:
        self.update(finished=True, exit_code=exit_code, status="Finished" if not exit_code else "Stopped")

    # -- lifecycle -----------------------------------------------------------------------------------------
    def start(self) -> None:
        """Write the first state and keep a heartbeat so the overlay can tell a live run from a dead one."""
        self.update()
        if self._thread is not None and self._thread.is_alive():
            return

        def _beat() -> None:
            while not self._stop.wait(HEARTBEAT_SECONDS):
                with self._lock:
                    self._state["heartbeat"] = self._clock()
                    self._flush()

        self._thread = threading.Thread(target=_beat, name="hush-overlay-heartbeat", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    # -- io ------------------------------------------------------------------------------------------------
    def _flush(self) -> None:
        self._state["heartbeat"] = self._clock()
        path = state_path(self.run_dir)
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            os.makedirs(self.run_dir, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._state, f)
            for attempt in range(4):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:  # the overlay had the file open at that instant (Windows)
                    time.sleep(0.01 * (attempt + 1))
        except (OSError, TypeError, ValueError):
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass
