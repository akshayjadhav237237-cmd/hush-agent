"""Tamper-evident audit logging with secret redaction and hash chaining."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from typing import Any

INITIAL_PREV_HASH: str = "0" * 64
GENESIS_HASH: str = INITIAL_PREV_HASH
DEFAULT_REDACT_LIMIT: int = 200
LONG_TEXT_REDACT_LIMIT: int = 8000
LONG_TEXT_FIELDS: dict[str, frozenset[str]] = {
    "model_text": frozenset({"text"}),
    "plan_only_complete": frozenset({"plan"}),
}


def generate_genesis_seed() -> str:
    """Generate a high-entropy per-session genesis seed (I-013)."""
    return secrets.token_hex(32)


def compute_genesis_hash(session_seed: str | None = None) -> str:
    """Return deterministic genesis digest: session-seeded digest if provided, else '0' * 64 (I-013)."""
    if not session_seed:
        return INITIAL_PREV_HASH
    return hashlib.sha256(session_seed.encode("utf-8")).hexdigest()


def _seed_path_for(audit_path: str) -> str:
    """Return the sidecar genesis seed path corresponding to an audit JSONL file."""
    if os.path.basename(audit_path) == "audit.jsonl":
        return os.path.join(os.path.dirname(audit_path), "audit.seed")
    return f"{audit_path}.seed"


SECRET_PATTERNS: list[str] = [
    r"(?<![A-Za-z0-9])Bearer[ \t]+[A-Za-z0-9_.\-~+/=]+",
    r"(?<![A-Za-z0-9])bearer[ \t]+[A-Za-z0-9_.\-~+/=]{20,}",
    r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+=*",
    r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{20,}",
    r"(?<![A-Za-z0-9])AQ\.[A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9])sk[-_](?:proj|ant|svcacct|admin|live|test)[-_][A-Za-z0-9_-]{8,}",
    r"(?<![A-Za-z0-9])sk[-_][A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])[rp]k[-_](?:live|test)[-_][A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9])xox[abeoprs]-[A-Za-z0-9-]{10,}",
    r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])",
    r"(?<![A-Za-z0-9])npm_[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9])vcp_[A-Za-z0-9]{20,}",
]

EVENTS: frozenset[str] = frozenset(
    {
        "run_start",
        "model_text",
        "tool_call",
        "tool_result",
        "screenshot",
        "gate",
        "limit",
        "switch",
        "checkpoint",
        "retry",
        "kill",
        "failsafe_abort",
        "resumed",
        "finish",
        "max_steps",
        "kill_switch_unavailable",
    }
)

SUPPRESSED_TOOLS: frozenset[str] = frozenset(
    {
        "paste_text",
        "read_clipboard",
        "paste_artifact",
        "browser_send_prompt",
        "browser_get_reply",
    }
)

TOOL_IDENTIFIER_KEYS: frozenset[str] = frozenset(
    {
        "tool",
        "tool_name",
        "name",
        "action",
        "function",
    }
)


def redact(text: str, limit: int = DEFAULT_REDACT_LIMIT) -> str:
    """Replace matched secret patterns with [REDACTED] and truncate to limit characters."""
    if not isinstance(text, str):
        return text
    result = text
    for pattern in SECRET_PATTERNS:
        result = re.sub(pattern, "[REDACTED]", result)
    if limit is not None and limit >= 0 and len(result) > limit:
        result = result[:limit]
    return result


def _mask_value(val: Any) -> Any:
    """Mask text content with its length and sha256 prefix (after pattern redaction)."""
    if isinstance(val, str):
        # Redact known secret patterns before computing the short audit fingerprint.
        redacted = redact(val, limit=-1)
        return {
            "len": len(val),
            "sha256": hashlib.sha256(redacted.encode("utf-8")).hexdigest()[:12],
        }
    if isinstance(val, dict):
        return {k: _mask_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_mask_value(v) for v in val]
    if isinstance(val, tuple):
        return tuple(_mask_value(v) for v in val)
    return val


def _redact_value(val: Any, limit: int = DEFAULT_REDACT_LIMIT) -> Any:
    """Recursively redact strings and truncate to limit."""
    if isinstance(val, str):
        return redact(val, limit=limit)
    if isinstance(val, dict):
        return {k: _redact_value(v, limit=limit) for k, v in val.items()}
    if isinstance(val, list):
        return [_redact_value(v, limit=limit) for v in val]
    if isinstance(val, tuple):
        return tuple(_redact_value(v, limit=limit) for v in val)
    return val


def _is_suppressed_tool(name: Any) -> bool:
    """Check if identifier matches one of the text-suppressed tools."""
    return isinstance(name, str) and name in SUPPRESSED_TOOLS


def _sanitize_fields(event: str, fields: dict[str, Any], log_text: bool) -> dict[str, Any]:
    """Sanitize fields according to log_text setting and redaction rules."""
    sanitized: dict[str, Any] = {}

    is_suppressed_context = False
    if not log_text:
        if _is_suppressed_tool(event):
            is_suppressed_context = True
        else:
            for id_key in TOOL_IDENTIFIER_KEYS:
                if _is_suppressed_tool(fields.get(id_key)):
                    is_suppressed_context = True
                    break

    long_keys = LONG_TEXT_FIELDS.get(event, frozenset())
    safe_unmasked_keys = {"status", "call_id", "tool_call_id", "app", "artifact", "chars"}
    if event == "browser_get_reply":
        # browser_driver.get_reply logs a pre-redacted <=200-char preview; keep preview redacted
        # as a string while masking any raw text/payload fields when log_text=False.
        safe_unmasked_keys = safe_unmasked_keys | {"preview"}
    for k, v in fields.items():
        if not log_text:
            if _is_suppressed_tool(k):
                sanitized[k] = _mask_value(v)
                continue
            if is_suppressed_context and k not in TOOL_IDENTIFIER_KEYS and k not in safe_unmasked_keys:
                sanitized[k] = _mask_value(v)
                continue

        field_limit = LONG_TEXT_REDACT_LIMIT if k in long_keys and isinstance(v, str) else DEFAULT_REDACT_LIMIT
        sanitized[k] = _redact_value(v, limit=field_limit)

    return sanitized


class AuditLog:
    """Tamper-evident, hash-chained audit logger."""

    def __init__(
        self,
        run_dir: str,
        run_id: str,
        mode: str,
        log_text: bool = False,
        clock: Callable[[], float] = time.time,
        genesis_seed: str | None = None,
    ) -> None:
        """Initialize or resume an audit log chain with deterministic genesis digest (I-013)."""
        self.run_dir = run_dir
        self.run_id = run_id
        self.mode = mode
        self.log_text = log_text
        self.clock = clock
        self.start_time = clock()
        self.seq = 0
        self.path = os.path.join(run_dir, "audit.jsonl")
        self.seed_path = _seed_path_for(self.path)

        os.makedirs(self.run_dir, exist_ok=True)
        effective_seed = genesis_seed
        if not effective_seed and os.path.exists(self.path) and os.path.isfile(self.seed_path):
            try:
                with open(self.seed_path, encoding="utf-8") as sf:
                    effective_seed = sf.read().strip() or None
            except OSError:
                effective_seed = None

        self.genesis_hash = compute_genesis_hash(effective_seed)
        self.prev_hash = self.genesis_hash

        if genesis_seed and not os.path.exists(self.path) and not os.path.exists(self.seed_path):
            with open(self.seed_path, "w", encoding="utf-8", newline="\n") as sf:
                sf.write(genesis_seed)
                sf.flush()

        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.rstrip("\r\n")
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                        if isinstance(entry, dict) and "seq" in entry:
                            self.seq = int(entry["seq"])
                        else:
                            self.seq += 1
                    except Exception:
                        self.seq += 1
                    self.prev_hash = hashlib.sha256(line.encode("utf-8")).hexdigest()

    def log(self, event: str, **fields: Any) -> dict[str, Any]:
        """Record an audit event, update the hash chain, and flush to disk."""
        self.seq += 1
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        t = round(self.clock() - self.start_time, 3)
        sanitized = _sanitize_fields(event, fields, self.log_text)

        entry: dict[str, Any] = {
            "ts": ts,
            "t": t,
            "run_id": self.run_id,
            "mode": self.mode,
            "seq": self.seq,
            "event": event,
            "fields": sanitized,
            "prev": self.prev_hash,
        }

        line = json.dumps(entry)
        self.prev_hash = hashlib.sha256(line.encode("utf-8")).hexdigest()

        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
            f.flush()

        return entry


def verify_chain(
    path: str,
    genesis_seed: str | None = None,
    initial_prev: str | None = None,
) -> tuple[bool, int, str | None]:
    """Verify sequence ordering, valid JSON, and cryptographic hash chain (I-013)."""
    if not os.path.exists(path):
        return False, 0, f"File not found: {path}"

    expected_seq = 1
    if initial_prev is not None:
        expected_prev = initial_prev
    elif genesis_seed is not None:
        expected_prev = compute_genesis_hash(genesis_seed)
    else:
        seed_file = _seed_path_for(path)
        if os.path.isfile(seed_file):
            try:
                with open(seed_file, encoding="utf-8") as sf:
                    loaded_seed = sf.read().strip()
            except OSError:
                loaded_seed = ""
            expected_prev = compute_genesis_hash(loaded_seed) if loaded_seed else GENESIS_HASH
        else:
            expected_prev = GENESIS_HASH
    count = 0

    with open(path, encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip("\r\n")
            if not line:
                return False, line_num, "Empty line encountered"
            try:
                entry = json.loads(line)
            except Exception as err:
                return False, line_num, f"Invalid JSON: {err}"

            if not isinstance(entry, dict):
                return False, line_num, "Line is not a valid JSON object"

            actual_seq = entry.get("seq")
            if actual_seq != expected_seq:
                return (
                    False,
                    line_num,
                    f"Sequence mismatch: expected {expected_seq}, got {actual_seq}",
                )

            actual_prev = entry.get("prev")
            if actual_prev != expected_prev:
                return (
                    False,
                    line_num,
                    f"Hash mismatch at line {line_num}: expected {expected_prev}, got {actual_prev}",
                )

            expected_prev = hashlib.sha256(line.encode("utf-8")).hexdigest()
            expected_seq += 1
            count += 1

    return True, count, None
