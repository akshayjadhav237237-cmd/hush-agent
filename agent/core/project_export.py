"""Safe, path-confined project file browsing and ZIP export."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from typing import Any

try:
    from core.audit import redact as _audit_redact
except ImportError:
    from agent.core.audit import redact as _audit_redact

SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
    }
)

MAX_FILES: int = 500
MAX_SINGLE_FILE_BYTES: int = 512 * 1024
MAX_ZIP_BYTES: int = 25 * 1024 * 1024
MAX_PREVIEW_CHARS: int = 50_000

_BINARY_SNIFF_BYTES: int = 8192

_WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

_EXT_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".less": "less",
    ".xml": "xml",
    ".svg": "xml",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".sql": "sql",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".txt": "text",
    ".csv": "csv",
    ".tsv": "tsv",
    ".log": "text",
}


def _is_sensitive_name(name: str) -> bool:
    """Return True if a filename or directory name matches a sensitive pattern."""
    lower = name.lower().rstrip(" .")
    if not lower:
        return False
    if lower in {".env", "credentials.json", ".ssh"}:
        return True
    if lower.startswith(".env."):
        return True
    if lower.startswith("secrets."):
        return True
    if lower.startswith("id_rsa"):
        return True
    if lower.endswith((".pem", ".key", ".pfx")):
        return True
    return False


def _is_windows_reserved(name: str) -> bool:
    """Return True if name matches a Windows reserved device name."""
    cleaned = name.rstrip(" .")
    if not cleaned:
        return False
    stem = cleaned.split(".", 1)[0].rstrip(" ").upper()
    return stem in _WINDOWS_RESERVED_NAMES


def _is_within_root(root_real: str, target_real: str) -> bool:
    """Return True if target_real is confined inside root_real."""
    try:
        return os.path.commonpath([root_real, target_real]) == root_real
    except ValueError:
        return False


def _detect_language(path: str) -> str:
    """Map a file extension to a display language name."""
    ext = os.path.splitext(path)[1].lower()
    return _EXT_TO_LANGUAGE.get(ext, "text")


def _normalize_rel_parts(rel_path: str) -> list[str]:
    """Validate and split a relative path string into safe path components."""
    if not isinstance(rel_path, str) or not rel_path or not rel_path.strip():
        raise ValueError("Path must be a non-empty string.")
    if "\x00" in rel_path:
        raise ValueError("Path must not contain null bytes.")
    if ":" in rel_path:
        raise ValueError("Path must not contain drive letters or alternate data streams.")
    if rel_path.startswith(("/", "\\")):
        raise ValueError("Path must be relative and cannot start with a slash.")

    raw_parts = rel_path.replace("\\", "/").split("/")
    parts: list[str] = []
    for part in raw_parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError("Path traversal ('..') is not allowed.")
        if _is_windows_reserved(part):
            raise ValueError(f"Reserved Windows device name is not allowed: {part}")
        if _is_sensitive_name(part):
            raise ValueError(f"Access to sensitive file or directory is blocked: {part}")
        parts.append(part)

    if not parts:
        raise ValueError("Path must reference a file inside the project directory.")
    return parts


def resolve_safe_file(project_dir: str | Path, rel_path: str) -> Path:
    """Resolve rel_path strictly inside project_dir, raising ValueError on violations."""
    parts = _normalize_rel_parts(rel_path)

    root_real = os.path.realpath(str(project_dir))
    if not os.path.isdir(root_real):
        raise ValueError("Project directory does not exist or is not a directory.")

    candidate = os.path.join(root_real, *parts)
    if os.path.islink(candidate):
        target_real = os.path.realpath(candidate)
        if not _is_within_root(root_real, target_real):
            raise ValueError("Symlink escapes project directory.")
        raise ValueError("Symlink access is not allowed.")

    target_real = os.path.realpath(candidate)
    if target_real == root_real or not _is_within_root(root_real, target_real):
        raise ValueError("Resolved path escapes project directory.")

    return Path(target_real)


def _iter_project_files(
    project_dir: str | Path,
) -> tuple[str, list[tuple[str, str, int]], int]:
    """Walk project_dir deterministically, returning (root_real, entries, skipped_sensitive).

    Each entry is (posix_rel_path, abs_real_path, size_bytes).
    """
    root_real = os.path.realpath(str(project_dir))
    if not os.path.isdir(root_real):
        raise ValueError("Project directory does not exist or is not a directory.")

    entries: list[tuple[str, str, int]] = []
    skipped_sensitive = 0

    for current_root, dirnames, filenames in os.walk(root_real, followlinks=False):
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            full_dir = os.path.join(current_root, dname)
            if dname in SKIP_DIRS:
                continue
            if os.path.islink(full_dir):
                continue
            if _is_sensitive_name(dname):
                skipped_sensitive += 1
                continue
            if _is_windows_reserved(dname):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            full_path = os.path.join(current_root, fname)
            if os.path.islink(full_path):
                continue
            if _is_sensitive_name(fname):
                skipped_sensitive += 1
                continue
            if _is_windows_reserved(fname):
                continue

            real_file = os.path.realpath(full_path)
            if not _is_within_root(root_real, real_file):
                continue
            if not os.path.isfile(real_file):
                continue

            try:
                size = os.path.getsize(real_file)
            except OSError:
                continue

            rel = os.path.relpath(full_path, root_real).replace("\\", "/")
            entries.append((rel, real_file, size))

    entries.sort(key=lambda item: item[0])
    return root_real, entries, skipped_sensitive


def list_project_files(
    project_dir: str | Path,
    *,
    max_files: int = MAX_FILES,
) -> dict[str, Any]:
    """List browsable non-sensitive files inside project_dir in deterministic order."""
    if max_files < 0:
        raise ValueError("max_files must be non-negative.")

    _, entries, skipped_sensitive = _iter_project_files(project_dir)

    files: list[dict[str, Any]] = []
    total_bytes = 0
    truncated = len(entries) > max_files

    for posix_rel, _, size in entries[:max_files]:
        ext = os.path.splitext(posix_rel)[1].lower()
        files.append({"path": posix_rel, "size": size, "ext": ext})
        total_bytes += size

    return {
        "files": files,
        "total_bytes": total_bytes,
        "truncated": truncated,
        "skipped_sensitive": skipped_sensitive,
    }


def read_project_file(
    project_dir: str | Path,
    rel_path: str,
    *,
    max_bytes: int = MAX_SINGLE_FILE_BYTES,
) -> dict[str, Any]:
    """Read and redact a single UTF-8 text file strictly inside project_dir."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative.")

    parts = _normalize_rel_parts(rel_path)
    posix_rel = "/".join(parts)
    resolved = resolve_safe_file(project_dir, rel_path)

    if not resolved.exists() or not resolved.is_file():
        raise ValueError(f"Not a regular file: {posix_rel}")

    size = resolved.stat().st_size
    if size > max_bytes:
        raise ValueError(
            f"File exceeds maximum allowed size ({size} > {max_bytes} bytes): {posix_rel}"
        )

    with open(resolved, "rb") as fh:
        raw = fh.read(max_bytes + 1)

    if len(raw) > max_bytes:
        raise ValueError(
            f"File exceeds maximum allowed size ({len(raw)} > {max_bytes} bytes): {posix_rel}"
        )

    if b"\x00" in raw[:_BINARY_SNIFF_BYTES]:
        raise ValueError(f"Binary files cannot be previewed: {posix_rel}")

    text = raw.decode("utf-8", errors="replace")
    content = _audit_redact(text, limit=MAX_PREVIEW_CHARS)
    truncated = False
    if len(text) > MAX_PREVIEW_CHARS:
        probe = _audit_redact(text, limit=MAX_PREVIEW_CHARS + 1)
        truncated = len(probe) > MAX_PREVIEW_CHARS

    return {
        "path": posix_rel,
        "size": len(raw),
        "content": content,
        "truncated": truncated,
        "language": _detect_language(posix_rel),
    }


def build_project_zip(
    project_dir: str | Path,
    *,
    max_bytes: int = MAX_ZIP_BYTES,
    max_files: int = MAX_FILES,
) -> tuple[bytes, dict[str, Any]]:
    """Build an in-memory DEFLATE ZIP archive of safe project files."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative.")
    if max_files < 0:
        raise ValueError("max_files must be non-negative.")

    _, entries, skipped_sensitive = _iter_project_files(project_dir)

    buf = io.BytesIO()
    file_count = 0
    total_bytes = 0
    truncated = False

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for posix_rel, real_file, size in entries:
            if file_count >= max_files:
                truncated = True
                break
            if total_bytes + size > max_bytes:
                truncated = True
                continue
            try:
                with open(real_file, "rb") as fh:
                    data = fh.read(max_bytes - total_bytes + 1)
            except OSError:
                continue
            if total_bytes + len(data) > max_bytes:
                truncated = True
                continue

            zf.writestr(posix_rel, data)
            file_count += 1
            total_bytes += len(data)

    zip_bytes = buf.getvalue()
    meta: dict[str, Any] = {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "skipped_sensitive": skipped_sensitive,
        "truncated": truncated,
    }
    return zip_bytes, meta
