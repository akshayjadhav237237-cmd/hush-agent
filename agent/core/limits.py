"""Rate and usage limit wait management."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from core.killswitch import interruptible_sleep, is_killed, resolve_live_pyautogui

DEFAULT_MAX_MINUTES: int = 360
DEFAULT_CHUNK_SECONDS: int = 1


def wait_for_reset(
    minutes: int,
    *,
    notify: Callable[[str], Any],
    kill: Any,
    sleep: Callable[[float], None] | None = None,
    max_minutes: int = DEFAULT_MAX_MINUTES,
    chunk_seconds: int = DEFAULT_CHUNK_SECONDS,
    clock: Callable[[], float] | None = None,
    pyautogui: Any | None = None,
) -> str:
    """Wait for service usage limit reset with periodic kill and failsafe checks."""
    actual_sleep = sleep if sleep is not None else time.sleep
    chunk_val = max(1, int(chunk_seconds))
    minutes = max(1, min(minutes, max_minutes))
    total_seconds = minutes * 60
    active_pya = resolve_live_pyautogui(
        pyautogui,
        injected=(pyautogui is not None and pyautogui is not False),
        disabled=(pyautogui is False),
    )

    notify(f"Waiting {minutes} minutes for service usage limit reset...")

    _, aborted = interruptible_sleep(
        total_seconds,
        kill=kill,
        sleep=actual_sleep,
        clock=clock,
        chunk_seconds=chunk_val,
        max_chunk_seconds=chunk_val,
        pyautogui=active_pya,
    )

    if aborted or is_killed(kill):
        notify("Usage limit wait aborted by kill switch.")
        return "killed"

    if minutes >= max_minutes:
        notify(f"Wait reached maximum time limit cap ({max_minutes} minutes).")
        return "capped"

    notify(f"Wait complete ({minutes} minutes elapsed). Resuming task.")
    return "resumed"
