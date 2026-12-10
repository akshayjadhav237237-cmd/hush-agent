"""Find the Graphify command line tool even when its folder is not on PATH.

``uv tool install graphifyy`` puts the program in uv's own bin folder (often ``~/.local/bin``),
which a freshly opened terminal may not have on PATH. Looking there as well means a working
install is never reported as missing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

NAMES = ("graphify", "graphifyy")
EXTENSIONS = (".exe", ".cmd", ".bat", "") if sys.platform == "win32" else ("",)


def _candidate_dirs() -> list[str]:
    home = os.path.expanduser("~")
    dirs = [
        os.path.join(home, ".local", "bin"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "uv", "bin"),
        os.path.join(os.environ.get("APPDATA", ""), "Python", "Scripts"),
    ]
    uv = shutil.which("uv")
    if uv:
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv
                [uv, "tool", "dir", "--bin"], capture_output=True, text=True, timeout=10, check=False
            ).stdout.strip()
            if out:
                dirs.insert(0, out.splitlines()[0])
        except (OSError, subprocess.SubprocessError):
            pass
    return [d for d in dirs if d]


def find_graphify() -> str | None:
    """Return the full path of the Graphify executable, or None if it is not installed."""
    for name in NAMES:
        found = shutil.which(name)
        if found:
            return found
    for folder in _candidate_dirs():
        for name in NAMES:
            for ext in EXTENSIONS:
                path = os.path.join(folder, name + ext)
                if os.path.isfile(path):
                    return path
    return None
