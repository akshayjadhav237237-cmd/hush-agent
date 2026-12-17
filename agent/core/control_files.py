"""Tiny file-based controls that let the dashboard steer a running agent.

The dashboard and the agent are separate processes, so they talk through two files in the run
folder: ``PAUSE`` (exists = paused) and ``NOTES.jsonl`` (messages from the human to deliver at the
next step). Files keep it simple, survive restarts, and need no extra open port.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable

PAUSE_FILE = "PAUSE"
NOTES_FILE = "NOTES.jsonl"
STOP_FILE = "STOP"
ANSWER_FILE = "ANSWER.json"
MAX_NOTE_CHARS = 1000
MAX_QUEUED_NOTES = 20


def is_paused(run_dir: str) -> bool:
    return os.path.exists(os.path.join(run_dir, PAUSE_FILE))


def set_paused(run_dir: str, paused: bool) -> None:
    path = os.path.join(run_dir, PAUSE_FILE)
    if paused:
        os.makedirs(run_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def push_note(run_dir: str, text: str) -> bool:
    """Queue a message for the agent. Returns False if the text is empty or the queue is full."""
    text = " ".join(text.split())[:MAX_NOTE_CHARS]
    if not text:
        return False
    path = os.path.join(run_dir, NOTES_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            queued = sum(1 for _ in f)
    except OSError:
        queued = 0
    if queued >= MAX_QUEUED_NOTES:
        return False
    os.makedirs(run_dir, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"time": time.time(), "text": text}) + "\n")
    return True


def pop_notes(run_dir: str) -> list[str]:
    """Take all queued notes (oldest first) and clear the queue."""
    path = os.path.join(run_dir, NOTES_FILE)
    taken = f"{path}.taken"
    try:
        os.replace(path, taken)  # atomic: a note pushed meanwhile goes into a fresh file
    except OSError:
        return []
    notes: list[str] = []
    try:
        with open(taken, encoding="utf-8") as f:
            for line in f:
                try:
                    text = str(json.loads(line).get("text", "")).strip()
                except ValueError:
                    continue
                if text:
                    notes.append(text)
    finally:
        try:
            os.remove(taken)
        except OSError:
            pass
    return notes


def request_stop(run_dir: str) -> None:
    """Ask the running agent to stop (same effect as the Ctrl+Alt+K kill switch)."""
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, STOP_FILE), "w", encoding="utf-8") as f:
        f.write(str(time.time()))


def stop_requested(run_dir: str) -> bool:
    return os.path.exists(os.path.join(run_dir, STOP_FILE))


def clear_stop(run_dir: str) -> None:
    try:
        os.remove(os.path.join(run_dir, STOP_FILE))
    except OSError:
        pass


def watch_for_stop(run_dir: str, on_stop: Callable[[], None], poll_seconds: float = 0.5) -> threading.Event:
    """Call ``on_stop`` once when a STOP file appears. Set the returned event to end the watcher."""
    done = threading.Event()
    clear_stop(run_dir)  # a leftover file from an earlier attempt must not stop a fresh start

    def _watch() -> None:
        while not done.wait(poll_seconds):
            if stop_requested(run_dir):
                try:
                    on_stop()
                except Exception:  # noqa: BLE001 - a failing callback must not leave the watcher running
                    pass
                return

    threading.Thread(target=_watch, name="hush-stop-watch", daemon=True).start()
    return done


def push_answer(run_dir: str, text: str) -> bool:
    """Answer the question the agent is waiting on (from the overlay window)."""
    text = " ".join(text.split())[:MAX_NOTE_CHARS]
    if not text:
        return False
    os.makedirs(run_dir, exist_ok=True)
    path = os.path.join(run_dir, ANSWER_FILE)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"time": time.time(), "text": text}, f)
    os.replace(tmp, path)
    return True


def pop_answer(run_dir: str) -> str | None:
    """Take the pending answer, if any. Returns None when there is none."""
    path = os.path.join(run_dir, ANSWER_FILE)
    taken = f"{path}.taken"
    try:
        os.replace(path, taken)
    except OSError:
        return None
    try:
        with open(taken, encoding="utf-8") as f:
            text = str(json.load(f).get("text", "")).strip()
    except (OSError, ValueError, AttributeError):
        text = ""
    finally:
        try:
            os.remove(taken)
        except OSError:
            pass
    return text or None


def clear_answer(run_dir: str) -> None:
    """Drop an answer left over from before the current question was asked."""
    pop_answer(run_dir)


def wait_while_paused(
    run_dir: str,
    kill: object | None = None,
    *,
    poll_seconds: float = 0.2,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Block while the human has paused the run (before a click or keystroke). Returns True if it waited.

    Ends early when the kill switch fires, so Ctrl+Alt+K always wins over a pause.
    """
    waited = False
    while is_paused(run_dir):
        waited = True
        is_set = getattr(kill, "is_set", None)
        if callable(is_set) and is_set():
            break
        sleep(poll_seconds)
    return waited
