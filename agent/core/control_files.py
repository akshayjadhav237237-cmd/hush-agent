"""Tiny file-based controls that let the dashboard steer a running agent.

The dashboard and the agent are separate processes, so they talk through two files in the run
folder: ``PAUSE`` (exists = paused) and ``NOTES.jsonl`` (messages from the human to deliver at the
next step). Files keep it simple, survive restarts, and need no extra open port.
"""

from __future__ import annotations

import json
import os
import time

PAUSE_FILE = "PAUSE"
NOTES_FILE = "NOTES.jsonl"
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
