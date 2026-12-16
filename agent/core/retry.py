"""Retry utilities with exponential backoff and GenAI content extraction."""

import random
import re
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any, TypeVar

T = TypeVar("T")

RETRYABLE_PATTERNS: tuple[str, ...] = (
    "429",
    "RESOURCE_EXHAUSTED",
    "500",
    "503",
    "504",
    "UNAVAILABLE",
    "DEADLINE_EXCEEDED",
    "timeout",
    "timed out",
    "empty response",
)


AUTH_OR_REQUEST_ERROR_CODES: frozenset[int] = frozenset({400, 401, 403})
MODEL_NOT_FOUND_CODES: frozenset[int] = frozenset({404})
NON_RETRYABLE_STATUS_CODES: frozenset[int] = AUTH_OR_REQUEST_ERROR_CODES | MODEL_NOT_FOUND_CODES

AUTH_OR_REQUEST_PATTERNS: tuple[str, ...] = (
    "400",
    "401",
    "403",
    "invalid_request_error",
    "invalid_request",
    "bad_request",
    "unauthorized",
    "forbidden",
    "authentication",
    "invalid_api_key",
    "api key not valid",
    "permission_denied",
)

NON_RETRYABLE_PATTERNS: tuple[str, ...] = AUTH_OR_REQUEST_PATTERNS + ("404",)

_RETRY_IN_RE = re.compile(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)
_RETRY_DELAY_RE = re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)


def _iter_exc_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = [exc]
    cause = getattr(exc, "__cause__", None)
    if cause is not None and cause is not exc:
        chain.append(cause)
    return chain


def extract_retry_after(exc: BaseException) -> float | None:
    """Return Retry-After wait seconds from HTTP headers or provider error text, if present."""
    for item in _iter_exc_chain(exc):
        headers = getattr(item, "headers", None)
        if not headers:
            resp = getattr(item, "response", None)
            headers = getattr(resp, "headers", None) if resp is not None else None
        if isinstance(headers, dict):
            raw = next((v for k, v in headers.items() if str(k).lower() == "retry-after"), None)
            if raw is not None:
                s = str(raw).strip()
                try:
                    val = float(s)
                    if val >= 0:
                        return val
                except ValueError:
                    try:
                        dt = parsedate_to_datetime(s)
                        return max(0.0, dt.timestamp() - time.time())
                    except Exception:
                        pass
        msg = str(item)
        for rx in (_RETRY_IN_RE, _RETRY_DELAY_RE):
            m = rx.search(msg)
            if m:
                try:
                    return max(0.0, float(m.group(1)))
                except ValueError:
                    pass
    return None


def is_model_not_found_error(exc: BaseException) -> bool:
    """Return True when the error indicates a missing/retired model (HTTP 404)."""
    for item in _iter_exc_chain(exc):
        if getattr(item, "status_code", None) in MODEL_NOT_FOUND_CODES:
            return True
        msg = str(item).lower()
        if "404" in msg or "not_found" in msg or "not found" in msg or "no longer available" in msg:
            return True
    return False


def is_auth_or_request_error(exc: BaseException) -> bool:
    """Return True for key/auth or bad-request errors (400/401/403) where fallback will not help."""
    for item in _iter_exc_chain(exc):
        if getattr(item, "status_code", None) in AUTH_OR_REQUEST_ERROR_CODES:
            return True
        msg = str(item).lower()
        if any(p in msg for p in AUTH_OR_REQUEST_PATTERNS):
            return True
    return False


def should_try_fallback_model(exc: BaseException) -> bool:
    """Return True if switching to the fallback model can reasonably recover from exc."""
    if is_model_not_found_error(exc):
        return True
    if is_auth_or_request_error(exc):
        return False
    return True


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
    if status in (429, 500, 503, 504):
        return True
    # httpx/requests timeouts often have an empty message; the class name is the only signal.
    if any("timeout" in type(item).__name__.lower() for item in _iter_exc_chain(exc)):
        return True
    msg = str(exc).lower()
    return any(pattern.lower() in msg for pattern in RETRYABLE_PATTERNS)


def with_backoff(
    fn: Callable[[], T],
    *,
    retries: int = 5,
    base: float = 2.0,
    cap: float = 60.0,
    max_total_wait: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    rand: Callable[[], float] = random.random,
    on_retry: Callable[[int, Exception, float], None] | None = None,
) -> T:
    """Execute fn with exponential backoff, jitter, Retry-After support, and total-wait cap."""
    attempt = 0
    total_wait = 0.0
    while True:
        try:
            return fn()
        except Exception as exc:
            if not is_retryable_error(exc):
                raise
            if attempt >= retries:
                raise
            retry_after = extract_retry_after(exc)
            if retry_after is not None:
                delay = min(cap, retry_after)
            else:
                delay = min(cap, base ** (attempt + 1)) * (0.8 + 0.4 * rand())
            if max_total_wait is not None and total_wait + delay > max_total_wait:
                raise
            if on_retry is not None:
                on_retry(attempt + 1, exc, delay)
            sleep(delay)
            total_wait += delay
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
