"""Remember selectors that worked on this machine, so a control found once is found directly next time.

When the DOM agent identifies a control whose configured selectors went stale, the selector it found is stored in
``%LOCALAPPDATA%\\Hush\\learned_selectors.json`` (``~/.hush`` elsewhere) and tried first on later runs, with no
model call. A remembered selector that stops matching is simply skipped. The file only holds selectors (no page
text, no account data) and never leaves the machine. ``HUSH_SELECTOR_MEMORY=0`` turns this off.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from typing import Any

MAX_PER_TARGET = 5
MAX_SELECTOR_LEN = 200
_OFF_VALUES = {"0", "false", "off", "no"}
# A selector is only stored if it looks like a plain CSS / Playwright text selector.
_SAFE_SELECTOR = re.compile(r"^[\w\-\[\]=\"'*:().,# >~^$|@ ]+$")


def memory_enabled() -> bool:
    return os.getenv("HUSH_SELECTOR_MEMORY", "").strip().lower() not in _OFF_VALUES


def default_path() -> str:
    try:
        from core.browsers import hush_data_root

        root = hush_data_root()
    except Exception:
        root = os.path.join(os.path.expanduser("~"), ".hush")
    return os.path.join(root, "learned_selectors.json")


def is_storable(selector: Any) -> bool:
    return (
        isinstance(selector, str)
        and 0 < len(selector) <= MAX_SELECTOR_LEN
        and "@" not in selector
        and bool(_SAFE_SELECTOR.fullmatch(selector))
    )


class SelectorMemory:
    """Small JSON store: {app: {target: [selector, ...]}} with the most recent first."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_path()
        self.enabled = memory_enabled()
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, list[str]]] | None = None

    def _load(self) -> dict[str, dict[str, list[str]]]:
        if self._data is not None:
            return self._data
        data: dict[str, dict[str, list[str]]] = {}
        try:
            with open(self.path, encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                for app, targets in raw.items():
                    if isinstance(app, str) and isinstance(targets, dict):
                        data[app] = {
                            t: [s for s in sels if is_storable(s)][:MAX_PER_TARGET]
                            for t, sels in targets.items()
                            if isinstance(t, str) and isinstance(sels, list)
                        }
        except (OSError, ValueError):
            data = {}
        self._data = data
        return data

    def _save(self) -> None:
        data = self._data or {}
        folder = os.path.dirname(self.path) or "."
        try:
            os.makedirs(folder, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".learned-", dir=folder)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            pass  # memory is a speed-up, never a reason to fail a run

    def get(self, app: str, target: str) -> list[str]:
        if not self.enabled:
            return []
        with self._lock:
            return list(self._load().get(app.lower(), {}).get(target.lower(), []))

    def remember(self, app: str, target: str, selector: str | None) -> bool:
        """Store ``selector`` for this app/target (most recent first). False if it was not storable."""
        if not self.enabled or not isinstance(selector, str) or not is_storable(selector):
            return False
        with self._lock:
            data = self._load()
            sels = data.setdefault(app.lower(), {}).setdefault(target.lower(), [])
            if selector in sels:
                sels.remove(selector)
            sels.insert(0, selector)
            del sels[MAX_PER_TARGET:]
            self._save()
        return True

    def forget(self, app: str, target: str, selector: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            sels = self._load().get(app.lower(), {}).get(target.lower(), [])
            if selector in sels:
                sels.remove(selector)
                self._save()
