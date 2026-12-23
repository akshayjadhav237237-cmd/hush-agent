"""Safe local run pinning, tagging, and short notes metadata."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from core.audit import redact

MAX_TAGS = 10
MAX_TAG_LEN = 32
MAX_NOTE_LEN = 280
META_FILENAME = "meta.json"

_INVALID_TAG_CHARS_RE = re.compile(r"[^a-z0-9_-]+")


def _default_meta() -> dict[str, Any]:
    """Return a fresh default metadata dictionary."""
    return {"pinned": False, "tags": [], "note": ""}


def _normalize_tags(tags: list[str] | None) -> list[str]:
    """Redact, strip, lowercase, sanitize to [a-z0-9_-], deduplicate, and cap tags."""
    if tags is None:
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        if not isinstance(raw, str):
            continue
        redacted = redact(raw, limit=-1)
        cleaned = _INVALID_TAG_CHARS_RE.sub("", redacted.strip().lower())
        cleaned = cleaned[:MAX_TAG_LEN]
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
        if len(normalized) >= MAX_TAGS:
            break
    return normalized


def _normalize_note(note: Any) -> str:
    """Redact secrets from note text and clamp to MAX_NOTE_LEN characters."""
    if not isinstance(note, str):
        return ""
    return redact(note.strip(), limit=MAX_NOTE_LEN)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON payload to path using a temp file and os.replace."""
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=".meta.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(payload, tmp_file, indent=2, sort_keys=True)
            tmp_file.write("\n")
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def get_run_meta(run_dir: str | Path) -> dict[str, Any]:
    """Load run metadata from run_dir/meta.json, returning defaults if missing or corrupt."""
    meta_path = Path(run_dir) / META_FILENAME
    if not meta_path.is_file():
        return _default_meta()

    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return _default_meta()

    if not isinstance(raw, dict):
        return _default_meta()

    raw_tags = raw.get("tags")
    tags = _normalize_tags(raw_tags if isinstance(raw_tags, list) else None)
    return {
        "pinned": bool(raw.get("pinned", False)),
        "tags": tags,
        "note": _normalize_note(raw.get("note", "")),
    }


def set_run_meta(
    run_dir: str | Path,
    *,
    pinned: bool | None = None,
    tags: list[str] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Update run metadata in run_dir/meta.json, merging with existing values."""
    target_dir = Path(run_dir)
    if not target_dir.exists() or not target_dir.is_dir():
        raise ValueError(f"Run directory does not exist: {target_dir}")

    meta = get_run_meta(target_dir)
    if pinned is not None:
        meta["pinned"] = bool(pinned)
    if tags is not None:
        meta["tags"] = _normalize_tags(tags)
    if note is not None:
        meta["note"] = _normalize_note(note)

    _atomic_write_json(target_dir / META_FILENAME, meta)
    return meta


def filter_runs(
    runs: list[dict[str, Any]],
    *,
    query: str = "",
    tag: str = "",
    pinned_only: bool = False,
) -> list[dict[str, Any]]:
    """Filter runs by query, exact tag, and pinned state; sort pinned runs first."""
    q = query.strip().casefold()
    wanted_tag = tag.strip().lower()

    matched: list[dict[str, Any]] = []
    for run in runs:
        is_pinned = bool(run.get("pinned", False))
        if pinned_only and not is_pinned:
            continue

        if wanted_tag:
            raw_tags = run.get("tags")
            run_tags = {
                item.strip().lower()
                for item in (raw_tags if isinstance(raw_tags, list) else [])
                if isinstance(item, str)
            }
            if wanted_tag not in run_tags:
                continue

        if q:
            haystack = " ".join(
                str(run.get(field, "") or "")
                for field in ("idea", "run_id", "note")
            ).casefold()
            if q not in haystack:
                continue

        matched.append(run)

    return sorted(matched, key=lambda item: not bool(item.get("pinned", False)))
