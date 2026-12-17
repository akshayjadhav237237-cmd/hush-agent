"""Live view frames: the newest screenshot of what the agent is looking at, for the dashboard.

Frames are written atomically to ``<run_dir>/frames/latest.png`` with a small JSON sidecar
(``latest.json``) describing where the frame came from. A short rolling history is kept so the
dashboard can show recent steps without the folder growing without bound.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

FRAMES_DIR = "frames"
HISTORY_KEEP = 12
MAX_FRAME_BYTES = 4_000_000


def _atomic_write(path: str, data: bytes) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def save_frame(run_dir: str, png: bytes, *, label: str = "", source: str = "desktop", step: int | None = None) -> bool:
    """Persist ``png`` as the latest frame. Never raises: the live view must not break a run."""
    if not png or len(png) > MAX_FRAME_BYTES:
        return False
    try:
        folder = os.path.join(run_dir, FRAMES_DIR)
        os.makedirs(folder, exist_ok=True)
        stamp = time.time()
        meta: dict[str, Any] = {"label": label[:200], "source": source, "step": step, "time": stamp}
        _atomic_write(os.path.join(folder, "latest.png"), png)
        _atomic_write(os.path.join(folder, "latest.json"), json.dumps(meta).encode("utf-8"))
        name = f"frame-{int(stamp * 1000)}.png"
        _atomic_write(os.path.join(folder, name), png)
        _prune(folder)
        from core.replay import record_frame

        record_frame(run_dir, png, label=label, source=source, step=step, now=stamp)
        return True
    except OSError:
        return False


def _prune(folder: str) -> None:
    history = sorted(f for f in os.listdir(folder) if f.startswith("frame-") and f.endswith(".png"))
    for old in history[:-HISTORY_KEEP]:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass


def latest_frame(run_dir: str) -> tuple[bytes, dict[str, Any]] | None:
    """Return ``(png bytes, metadata)`` for the newest frame, or ``None`` if there is none."""
    folder = os.path.join(run_dir, FRAMES_DIR)
    try:
        with open(os.path.join(folder, "latest.png"), "rb") as f:
            png = f.read()
    except OSError:
        return None
    meta: dict[str, Any] = {}
    try:
        with open(os.path.join(folder, "latest.json"), encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            meta = loaded
    except (OSError, ValueError):
        pass
    return png, meta
