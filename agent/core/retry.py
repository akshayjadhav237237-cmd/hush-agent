"""Retry utilities with exponential backoff and GenAI content extraction."""

import random
import time
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")

RETRYABLE_PATTERNS: tuple[str, ...] = (
    "429",
    "RESOURCE_EXHAUSTED",
    "500",
    "503",
    "UNAVAILABLE",
    "timeout",
    "empty response",
)


NON_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({400, 401, 403, 404})

NON_RETRYABLE_PATTERNS: tuple[str, ...] = (
    "400",
    "401",
    "403",
    "404",
    "invalid_request_error",
    "invalid_request",
    "bad_request",
    "unauthorized",
    "forbidden",
    "authentication",
    "invalid_api_key",
    "permission_denied",
)


def is_non_retryable_error(exc: BaseException) -> bool:
    """Return True if exception matches non-retryable pattern (e.g. 401, 403, invalid_api_key)."""
    status = getattr(exc, "status_code", None)
    if status in NON_RETRYABLE_STATUS_CODES:
        return True
    msg = str(exc).lower()
    if any(p.lower() in msg for p in NON_RETRYABLE_PATTERNS):
        return True
    cause = getattr(exc, "__cause__", None)
    if cause is not None:
        if getattr(cause, "status_code", None) in NON_RETRYABLE_STATUS_CODES:
            return True
        cause_msg = str(cause).lower()
        if any(p.lower() in cause_msg for p in NON_RETRYABLE_PATTERNS):
            return True
    return False


def is_retryable_error(exc: BaseException) -> bool:
    """Return True if exception matches retryable status code or pattern (case-insensitive)."""
    if is_non_retryable_error(exc):
        return False
    status = getattr(exc, "status_code", None)
    if status in (429, 500, 503):
        return True
    msg = str(exc).lower()
    return any(pattern.lower() in msg for pattern in RETRYABLE_PATTERNS)


def with_backoff(
    fn: Callable[[], T],
    *,
    retries: int = 5,
    base: float = 2.0,
    cap: float = 60.0,
    sleep: Callable[[float], None] = time.sleep,
    rand: Callable[[], float] = random.random,
    on_retry: Callable[[int, Exception, float], None] | None = None,
) -> T:
    """Execute fn with exponential backoff and jitter upon retryable errors."""
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as exc:
            if not is_retryable_error(exc):
                raise
            if attempt >= retries:
                raise
            delay = min(cap, base ** (attempt + 1)) * (0.8 + 0.4 * rand())
            if on_retry is not None:
                on_retry(attempt + 1, exc, delay)
            sleep(delay)
            attempt += 1


def extract_content(resp: Any) -> Any | None:
    """Safely extract candidate content from a Google GenAI response."""
    if resp is None:
        return None
    if not hasattr(resp, "candidates") or not resp.candidates:
        return None
    candidate = resp.candidates[0]
    if hasattr(candidate, "finish_reason"):
        reason = candidate.finish_reason
        reason_name = getattr(reason, "name", reason)
        if reason in ("SAFETY", "RECITATION", "BLOCKLIST") or reason_name in (
            "SAFETY",
            "RECITATION",
            "BLOCKLIST",
        ):
            return None
    if not hasattr(candidate, "content") or not candidate.content:
        return None
    if not hasattr(candidate.content, "parts") or not candidate.content.parts:
        return None
    return candidate.content
