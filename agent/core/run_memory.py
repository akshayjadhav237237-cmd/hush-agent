"""Per-project run memory persisted locally as JSON with secret redaction.

Stores decisions and user answers per project under Hush's data root
(``<DATA_DIR>/memory/<slug>.json``). All writes are atomic and redact known
secret patterns via ``core.audit.redact()`` before touching disk.
Set ``HUSH_RUN_MEMORY=0`` to disable loading and injection.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
from typing import Any

from core.audit import redact

SCHEMA_VERSION = 1
MAX_ENTRIES = 100
MAX_KEY_LEN = 80
MAX_VALUE_LEN = 500
MAX_PROJECT_LEN = 120
MAX_SLUG_LEN = 64
DEFAULT_SUMMARY_CHARS = 1500
DEFAULT_SUMMARY_ENTRIES = 20
VALID_KINDS: frozenset[str] = frozenset({"decision", "answer", "note"})
_OFF_VALUES: frozenset[str] = frozenset({"0", "false", "off", "no"})
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_SENSITIVE_KEY_RE = re.compile(
    r"(?:^|[_\-\s])(password|passwd|secret|token|api[_\-]?key|access[_\-]?key|private[_\-]?key|credential|auth)(?:$|[_\-\s])",
    re.IGNORECASE,
)


def memory_enabled() -> bool:
    """Return False when HUSH_RUN_MEMORY disables run memory."""
    return os.getenv("HUSH_RUN_MEMORY", "").strip().lower() not in _OFF_VALUES


def default_memory_root() -> str:
    """Return the default directory for per-project run memory files."""
    env_home = os.getenv("HUSH_HOME", "").strip()
    if env_home:
        data_dir = os.path.abspath(env_home)
    else:
        from core.constants import DATA_DIR

        data_dir = DATA_DIR
    return os.path.join(data_dir, "memory")


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY_RE.search(key))


def _sanitize_text(text: str, *, limit: int) -> tuple[str, bool]:
    """Redact secret patterns and collapse control characters."""
    cleaned = " ".join(str(text).replace("\r", " ").replace("\n", " ").split())
    redacted_full = redact(cleaned, limit=-1)
    was_redacted = redacted_full != cleaned
    if len(redacted_full) > limit:
        redacted_full = redacted_full[:limit].rstrip()
    return redacted_full, was_redacted


def _sanitize_value(key: str, value: str, *, limit: int = MAX_VALUE_LEN) -> tuple[str, bool]:
    if _is_sensitive_key(key):
        return "[REDACTED]", True
    return _sanitize_text(value, limit=limit)


def project_slug(project_id: str) -> str:
    """Build a safe, deterministic filesystem slug with no path traversal."""
    raw = str(project_id or "").strip()
    if not raw:
        raw = "default"
    normalized = os.path.normpath(raw).replace("\\", "/")
    base = normalized.rstrip("/").rsplit("/", 1)[-1].lower()
    if base in ("", ".", ".."):
        base = "project"
    stem = _SLUG_RE.sub("-", base).strip("-_")
    if not stem:
        stem = "project"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8]
    max_stem = MAX_SLUG_LEN - 9  # reserve "-" + 8 hex chars
    return f"{stem[:max_stem].rstrip('-_') or 'project'}-{digest}"


def _safe_memory_path(root_dir: str, slug: str) -> str:
    """Resolve ``<root_dir>/<slug>.json`` and verify it stays inside ``root_dir``."""
    abs_root = os.path.abspath(root_dir)
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        raise ValueError(f"Invalid memory slug: {slug!r}")
    candidate = os.path.abspath(os.path.join(abs_root, f"{slug}.json"))
    if os.path.commonpath([abs_root, candidate]) != abs_root:
        raise ValueError(f"Memory path escapes root directory: {candidate!r}")
    return candidate


def parse_memory_pair(raw: str) -> tuple[str, str]:
    """Parse a ``key=value`` string into trimmed ``(key, value)``."""
    if not isinstance(raw, str) or "=" not in raw:
        raise ValueError("Expected KEY=VALUE format.")
    key, value = raw.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key:
        raise ValueError("Memory key cannot be empty.")
    if not value:
        raise ValueError("Memory value cannot be empty.")
    return key, value


class RunMemory:
    """Atomic JSON store for per-project decisions and user answers."""

    def __init__(self, project_id: str, *, root_dir: str | None = None) -> None:
        self.project_id = str(project_id or "").strip() or "default"
        self.root_dir = os.path.abspath(root_dir or default_memory_root())
        self.slug = project_slug(self.project_id)
        self.path = _safe_memory_path(self.root_dir, self.slug)
        self.enabled = memory_enabled()
        self._lock = threading.Lock()
        self._entries: list[dict[str, Any]] | None = None

    def _empty_doc(self, entries: list[dict[str, Any]]) -> dict[str, Any]:
        project_label, _ = _sanitize_text(self.project_id, limit=MAX_PROJECT_LEN)
        return {
            "version": SCHEMA_VERSION,
            "project": project_label,
            "slug": self.slug,
            "entries": entries,
        }

    def _load(self) -> list[dict[str, Any]]:
        if self._entries is not None:
            return self._entries
        loaded: list[dict[str, Any]] = []
        try:
            with open(self.path, encoding="utf-8") as fh:
                raw = json.load(fh)
            raw_entries = raw.get("entries", []) if isinstance(raw, dict) else []
            if isinstance(raw_entries, list):
                for item in raw_entries:
                    if not isinstance(item, dict):
                        continue
                    eid = item.get("id")
                    key = item.get("key")
                    value = item.get("value")
                    if not (isinstance(eid, str) and eid and isinstance(key, str) and key and isinstance(value, str)):
                        continue
                    kind = item.get("kind") if item.get("kind") in VALID_KINDS else "decision"
                    source = str(item.get("source") or "cli")
                    safe_key, _ = _sanitize_text(key, limit=MAX_KEY_LEN)
                    safe_val, _ = _sanitize_value(safe_key, value, limit=MAX_VALUE_LEN)
                    created_at = str(item.get("created_at") or _utc_now_iso())
                    updated_at = str(item.get("updated_at") or created_at)
                    loaded.append(
                        {
                            "id": eid,
                            "kind": kind,
                            "key": safe_key,
                            "value": safe_val,
                            "source": redact(source, limit=32),
                            "created_at": created_at,
                            "updated_at": updated_at,
                        }
                    )
        except (OSError, ValueError):
            loaded = []
        self._entries = loaded[:MAX_ENTRIES]
        return self._entries

    def _save(self, entries: list[dict[str, Any]]) -> None:
        folder = os.path.dirname(self.path) or "."
        os.makedirs(folder, exist_ok=True)
        doc = self._empty_doc(entries)
        fd, tmp_path = tempfile.mkstemp(prefix=".mem-", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2, sort_keys=False)
                fh.write("\n")
                fh.flush()
                try:
                    os.fsync(fh.fileno())
                except OSError:
                    pass
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def list_entries(self, *, kind: str | None = None) -> list[dict[str, Any]]:
        """Return shallow copies of stored entries, optionally filtered by kind."""
        with self._lock:
            entries = self._load()
            if kind is not None:
                return [dict(e) for e in entries if e.get("kind") == kind]
            return [dict(e) for e in entries]

    def get(self, entry_id: str) -> dict[str, Any] | None:
        """Return a single entry by ID, or None if missing."""
        target = str(entry_id or "").strip()
        if not target:
            return None
        with self._lock:
            for entry in self._load():
                if entry["id"] == target:
                    return dict(entry)
        return None

    def add(
        self,
        key: str,
        value: str,
        *,
        kind: str = "decision",
        source: str = "cli",
    ) -> dict[str, Any]:
        """Add or update an entry by normalized key, redacting secrets before saving."""
        safe_kind = kind if kind in VALID_KINDS else "decision"
        safe_key, key_redacted = _sanitize_text(key, limit=MAX_KEY_LEN)
        if not safe_key:
            raise ValueError("Memory key cannot be empty.")
        safe_value, val_redacted = _sanitize_value(safe_key, value, limit=MAX_VALUE_LEN)
        if not safe_value:
            raise ValueError("Memory value cannot be empty.")
        safe_source, _ = _sanitize_text(source or "cli", limit=32)
        now = _utc_now_iso()
        norm_key = safe_key.lower()

        with self._lock:
            entries = self._load()
            existing = next((e for e in entries if e["key"].lower() == norm_key), None)
            if existing is not None:
                existing["key"] = safe_key
                existing["value"] = safe_value
                existing["kind"] = safe_kind
                existing["source"] = safe_source
                existing["updated_at"] = now
                if key_redacted or val_redacted:
                    existing["redacted"] = True
                else:
                    existing.pop("redacted", None)
                entry_out = dict(existing)
            else:
                entry: dict[str, Any] = {
                    "id": f"m{uuid.uuid4().hex[:7]}",
                    "kind": safe_kind,
                    "key": safe_key,
                    "value": safe_value,
                    "source": safe_source,
                    "created_at": now,
                    "updated_at": now,
                }
                if key_redacted or val_redacted:
                    entry["redacted"] = True
                entries.append(entry)
                if len(entries) > MAX_ENTRIES:
                    entries.sort(key=lambda e: e.get("updated_at", ""))
                    del entries[: len(entries) - MAX_ENTRIES]
                entry_out = dict(entry)
            self._save(entries)
            return entry_out

    def update(
        self,
        entry_id: str,
        value: str,
        *,
        key: str | None = None,
        kind: str | None = None,
    ) -> dict[str, Any] | None:
        """Update an existing entry by ID, redacting secrets before saving."""
        target = str(entry_id or "").strip()
        if not target:
            return None
        with self._lock:
            entries = self._load()
            entry = next((e for e in entries if e["id"] == target), None)
            if entry is None:
                return None
            new_key = entry["key"]
            key_redacted = False
            if key is not None:
                new_key, key_redacted = _sanitize_text(key, limit=MAX_KEY_LEN)
                if not new_key:
                    raise ValueError("Memory key cannot be empty.")
            safe_value, val_redacted = _sanitize_value(new_key, value, limit=MAX_VALUE_LEN)
            if not safe_value:
                raise ValueError("Memory value cannot be empty.")
            entry["key"] = new_key
            entry["value"] = safe_value
            if kind is not None and kind in VALID_KINDS:
                entry["kind"] = kind
            entry["updated_at"] = _utc_now_iso()
            if key_redacted or val_redacted:
                entry["redacted"] = True
            else:
                entry.pop("redacted", None)
            self._save(entries)
            return dict(entry)

    def delete(self, entry_id: str) -> bool:
        """Delete a single entry by ID. Returns True if an entry was removed."""
        target = str(entry_id or "").strip()
        if not target:
            return False
        with self._lock:
            entries = self._load()
            before = len(entries)
            entries[:] = [e for e in entries if e["id"] != target]
            if len(entries) == before:
                return False
            self._save(entries)
            return True

    def clear(self) -> int:
        """Delete all entries for this project and return the removed count."""
        with self._lock:
            entries = self._load()
            count = len(entries)
            entries.clear()
            self._save(entries)
            return count

    def record_answer(self, question: str, answer: str) -> dict[str, Any] | None:
        """Save a human answer keyed by a short redacted question label."""
        q_clean, _ = _sanitize_text(question, limit=MAX_KEY_LEN)
        a_clean = str(answer or "").strip()
        if not q_clean or not a_clean:
            return None
        return self.add(q_clean, a_clean, kind="answer", source="human")

    def relevant(self, query: str = "", *, max_entries: int = DEFAULT_SUMMARY_ENTRIES) -> list[dict[str, Any]]:
        """Return entries ordered by query token overlap, then most recently updated."""
        if not self.enabled or max_entries <= 0:
            return []
        entries = self.list_entries()
        if not entries:
            return []
        query_tokens = set(_TOKEN_RE.findall(str(query or "").lower()))

        def _score(entry: dict[str, Any]) -> tuple[int, str]:
            if not query_tokens:
                return (0, entry.get("updated_at", ""))
            haystack = set(_TOKEN_RE.findall(f"{entry.get('key', '')} {entry.get('value', '')}".lower()))
            overlap = len(query_tokens & haystack)
            return (overlap, entry.get("updated_at", ""))

        ranked = sorted(entries, key=_score, reverse=True)
        return ranked[:max_entries]

    def format_context(
        self,
        query: str = "",
        *,
        max_chars: int = DEFAULT_SUMMARY_CHARS,
        max_entries: int = DEFAULT_SUMMARY_ENTRIES,
    ) -> str:
        """Render a concise, bounded, redacted summary for injection into a run prompt."""
        if not self.enabled or max_chars <= 0:
            return ""
        selected = self.relevant(query, max_entries=max_entries)
        if not selected:
            return ""
        header = "Project memory (prior decisions and user answers):"
        if len(header) >= max_chars:
            return ""
        lines = [header]
        used = len(header)
        for entry in selected:
            safe_key, _ = _sanitize_text(entry.get("key", ""), limit=MAX_KEY_LEN)
            safe_val, _ = _sanitize_value(safe_key, entry.get("value", ""), limit=MAX_VALUE_LEN)
            line = f"- [{entry.get('kind', 'decision')}] {safe_key}: {safe_val}"
            added = 1 + len(line)  # newline + line
            if used + added > max_chars:
                if len(lines) == 1:
                    remaining = max_chars - used - 1
                    if remaining > 16:
                        lines.append(line[: remaining - 3].rstrip() + "...")
                break
            lines.append(line)
            used += added
        return "\n".join(lines) if len(lines) > 1 else ""


def inject_memory_context(
    message: str,
    project_id: str,
    query: str = "",
    *,
    root_dir: str | None = None,
    max_chars: int = DEFAULT_SUMMARY_CHARS,
    max_entries: int = DEFAULT_SUMMARY_ENTRIES,
) -> str:
    """Append a bounded redacted memory summary to ``message`` when available."""
    if not memory_enabled():
        return message
    summary = RunMemory(project_id, root_dir=root_dir).format_context(
        query,
        max_chars=max_chars,
        max_entries=max_entries,
    )
    if not summary:
        return message
    return f"{message}\n\n{summary}"
