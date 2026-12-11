"""Read-only views of what a run produced: its saved artifacts and the project it built."""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

from core.artifacts import is_valid_artifact_name, list_artifacts, load_artifact
from core.constants import WORKSPACE_DIR

SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", "graphify-out", ".venv", "venv", "dist", "build"})
MAX_FILES = 200
MAX_ARTIFACT_CHARS = 60_000


def project_dir_for(run_dir: str, mode: str | None) -> str:
    """Where a run's project lives, without creating anything (demo and api: inside the run folder; real: the shared workspace)."""
    env_dir = os.getenv("PROJECT_DIR")
    if env_dir:
        return os.path.abspath(env_dir)
    if mode in ("demo", "api"):
        return os.path.abspath(os.path.join(run_dir, "project"))
    return os.path.abspath(os.path.join(WORKSPACE_DIR, "project"))


def artifact_list(run_dir: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name in list_artifacts(run_dir):
        text = load_artifact(run_dir, name) or ""
        out.append({"name": name, "chars": len(text)})
    return out


def artifact_text(run_dir: str, name: str) -> str | None:
    """The artifact's text (capped), or None if the name is invalid or the artifact does not exist."""
    if not is_valid_artifact_name(name):
        return None
    text = load_artifact(run_dir, name)
    if text is None:
        return None
    if len(text) > MAX_ARTIFACT_CHARS:
        return text[:MAX_ARTIFACT_CHARS] + "\n\n[... shortened for display ...]"
    return text


def project_summary(folder: str) -> dict[str, Any]:
    """Bounded file listing of a project folder plus whether it has an openable index.html."""
    root = Path(folder)
    files: list[dict[str, Any]] = []
    total = 0
    if root.is_dir():
        for current, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(names):
                total += 1
                if len(files) < MAX_FILES:
                    full = Path(current) / name
                    try:
                        size = full.stat().st_size
                    except OSError:
                        size = 0
                    files.append({"path": full.relative_to(root).as_posix(), "size": size})
    index = root / "index.html"
    return {
        "path": str(root),
        "exists": root.is_dir(),
        "files": files,
        "total_files": total,
        "has_index": index.is_file(),
    }


def open_in_system(folder: str, target: str = "folder") -> str:
    """Open the project folder (or its index.html) with the computer's default app. Returns a short message."""
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError("The project folder does not exist yet.")
    if target == "index":
        index = root / "index.html"
        if not index.is_file():
            raise FileNotFoundError("The project has no index.html yet.")
        webbrowser.open(index.resolve().as_uri())
        return "Opened index.html in your browser."
    if sys.platform == "win32":
        os.startfile(str(root))  # type: ignore[attr-defined]  # noqa: S606 - a folder we resolved ourselves
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(root)])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", str(root)])  # noqa: S603, S607
    return "Opened the project folder."


MAX_ZIP_BYTES = 50 * 1024 * 1024


def zip_project(folder: str, max_bytes: int = MAX_ZIP_BYTES) -> bytes:
    """The project as a .zip in memory (junk folders skipped). Raises ValueError if it is too big or empty."""
    import io
    import zipfile

    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError("The project folder does not exist yet.")
    buf = io.BytesIO()
    total = 0
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for current, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(names):
                full = Path(current) / name
                if full.is_symlink():
                    continue
                size = full.stat().st_size
                total += size
                if total > max_bytes:
                    raise ValueError("The project is too large to download as one file.")
                zf.write(full, full.relative_to(root).as_posix())
                count += 1
    if count == 0:
        raise ValueError("The project has no files yet.")
    return buf.getvalue()
