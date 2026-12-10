"""Shared Gemini API diagnostic probe, retry logic, and error classification."""

from __future__ import annotations

import ssl
import time
import urllib.error
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from core.audit import redact
from core.constants import DEFAULT_MODEL

MAX_TRANSIENT_RETRIES: int = 3
TRANSIENT_RETRY_DELAYS: tuple[float, ...] = (2.0, 4.0, 8.0)
MAX_TOTAL_RETRY_WAIT_SECONDS: float = 15.0

OVERLOADED_5XX_HINT = "key reached the API; the model is overloaded. Retry later or switch model."

_NETWORK_MESSAGE_TOKENS = (
    "ssl",
    "tls",
    "certificate",
    "handshake",
    "connection aborted",
    "connection refused",
    "connection reset",
    "name resolution",
    "getaddrinfo",
    "temporary failure in name resolution",
    "network is unreachable",
    "timed out",
    "timeout",
    "proxyerror",
    "connecterror",
    "remoteprotocolerror",
)


@dataclass(frozen=True)
class GeminiErrorInfo:
    """Structured error classification for Gemini API diagnostic probes."""

    exc_type: str
    status_code: int | None
    api_status: str | None
    status: str  # "FAIL" or "WARN"
    classification: str
    detail: str
    hint: str
    retryable: bool


@dataclass(frozen=True)
class GeminiProbeResult:
    """Outcome of probing a Gemini model (including retries and JSON metadata)."""

    provider: str
    model: str
    status: str  # "PASS", "WARN", or "FAIL"
    status_code: int | None
    classification: str
    detail: str
    hint: str | None
    attempts: int
    response: Any | None = None

    def to_metadata(self) -> dict[str, Any]:
        """Serialize probe status metadata for doctor/selftest JSON evidence."""
        return {
            "provider": self.provider,
            "model": self.model,
            "status": self.status,
            "status_code": self.status_code,
            "classification": self.classification,
            "attempts": self.attempts,
        }

    def as_dict(self) -> dict[str, Any]:
        """Return JSON-safe summary dictionary excluding raw SDK response objects."""
        data = asdict(self)
        data.pop("response", None)
        return data


def _load_genai_error_classes() -> tuple[Any, Any, Any]:
    """Import google.genai ClientError/ServerError/APIError without failing when mocked."""
    try:
        from google.genai import errors as genai_errors  # type: ignore[import-not-found]
    except Exception:
        return None, None, None
    return (
        getattr(genai_errors, "ClientError", None),
        getattr(genai_errors, "ServerError", None),
        getattr(genai_errors, "APIError", None),
    )


def _scrub_message(raw_text: str, api_key: str = "", limit: int = 200) -> str:
    """Strip literal api_key (if non-trivial) and run through redact(..., limit=limit)."""
    cleaned = raw_text.strip()
    if api_key and len(api_key) >= 8:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return redact(cleaned, limit=limit) if cleaned else ""


def _extract_error_fields(exc: BaseException) -> tuple[int | None, str | None, str]:
    """Extract numeric HTTP code, status string, and message from an exception."""
    code: int | None = None
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            code = val
            break
    if code is None:
        resp = getattr(exc, "response", None)
        resp_code = getattr(resp, "status_code", None)
        if isinstance(resp_code, int) and not isinstance(resp_code, bool):
            code = resp_code

    raw_status = getattr(exc, "status", None)
    api_status = str(raw_status).strip() if isinstance(raw_status, str) and raw_status.strip() else None

    raw_msg = getattr(exc, "message", None)
    if not isinstance(raw_msg, str) or not raw_msg.strip():
        raw_msg = str(exc)

    return code, api_status, raw_msg


def _is_network_or_tls_error(exc: BaseException, raw_msg: str) -> bool:
    """Return True when exc represents a network, socket, DNS, timeout, or TLS error."""
    network_types: list[type[BaseException]] = [
        OSError,
        TimeoutError,
        ConnectionError,
        ssl.SSLError,
        urllib.error.URLError,
    ]
    for mod_name, attr_name in (
        ("httpx", "HTTPError"),
        ("requests", "RequestException"),
    ):
        try:
            mod = __import__(mod_name)
            cls = getattr(mod, attr_name, None)
            if isinstance(cls, type) and issubclass(cls, BaseException):
                network_types.append(cls)
        except Exception:
            pass

    if isinstance(exc, tuple(network_types)):
        return True

    low = raw_msg.lower()
    cls_low = type(exc).__name__.lower()
    return any(tok in low or tok in cls_low for tok in _NETWORK_MESSAGE_TOKENS)


def classify_gemini_exception(
    exc: BaseException,
    *,
    model: str = DEFAULT_MODEL,
    api_key: str = "",
) -> GeminiErrorInfo:
    """Classify ClientError, ServerError, network/TLS, and other probe errors."""
    client_err_cls, server_err_cls, _api_err_cls = _load_genai_error_classes()
    exc_type = type(exc).__name__
    code, api_status, raw_msg = _extract_error_fields(exc)
    redacted_msg = _scrub_message(raw_msg, api_key=api_key, limit=200)
    low = raw_msg.lower()
    status_upper = (api_status or "").upper()

    is_server_err = (
        (isinstance(server_err_cls, type) and isinstance(exc, server_err_cls))
        or exc_type == "ServerError"
        or (code is not None and 500 <= code < 600)
        or status_upper in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED")
        or "503" in low
    )
    is_client_err = (isinstance(client_err_cls, type) and isinstance(exc, client_err_cls)) or exc_type == "ClientError"

    # Build consistent informative detail with type, code, status, and redacted msg.
    header_parts = [exc_type]
    if code is not None or api_status:
        http_bits = []
        if code is not None:
            http_bits.append(f"HTTP {code}")
        if api_status:
            http_bits.append(api_status)
        header_parts.append(f"({' '.join(http_bits)})")
    header = " ".join(header_parts)
    detail = f"{header} on {model}: {redacted_msg}" if redacted_msg else f"{header} on {model}"
    detail = _scrub_message(detail, api_key=api_key, limit=260)

    # 1. Invalid / unauthorized API key
    if (
        code in (401, 403)
        or status_upper in ("UNAUTHENTICATED", "PERMISSION_DENIED")
        or "api key not valid" in low
        or "api_key_invalid" in low
        or "invalid api key" in low
        or "permission denied" in low
    ):
        return GeminiErrorInfo(
            exc_type=exc_type,
            status_code=code,
            api_status=api_status,
            status="FAIL",
            classification="auth_invalid_key",
            detail=detail,
            hint=(
                "Gemini API key rejected (invalid or lacks permission). Verify GEMINI_API_KEY "
                "at aistudio.google.com, set it with setx GEMINI_API_KEY, and open a new terminal."
            ),
            retryable=False,
        )

    # 2. 404 Model not found / deprecated / unavailable to account
    if (
        code == 404
        or status_upper == "NOT_FOUND"
        or "not_found" in low
        or "no longer available" in low
        or "not found for api version" in low
    ):
        return GeminiErrorInfo(
            exc_type=exc_type,
            status_code=code if code is not None else 404,
            api_status=api_status or "NOT_FOUND",
            status="FAIL",
            classification="model_not_found",
            detail=detail,
            hint=(
                f"Model '{model}' is unavailable to this account. List available models "
                "(client.models.list()) and switch with set GEMMA_MODEL=<model> or --model <model>."
            ),
            retryable=False,
        )

    # 3. 429 Quota / rate limit
    if (
        code == 429
        or status_upper == "RESOURCE_EXHAUSTED"
        or "resourceexhausted" in low
        or "resource_exhausted" in low
        or "quota" in low
        or "rate limit" in low
    ):
        return GeminiErrorInfo(
            exc_type=exc_type,
            status_code=code if code is not None else 429,
            api_status=api_status or "RESOURCE_EXHAUSTED",
            status="WARN",
            classification="rate_limited",
            detail=detail,
            hint=(
                "Gemini API quota or rate limit reached. Wait for quota reset, switch model "
                "(GEMMA_MODEL), or run with --provider openai."
            ),
            retryable=False,
        )

    # 4. 5xx transient overload / unavailable (retryable -> WARN)
    if is_server_err:
        resolved_code = code if code is not None else (503 if ("503" in low or status_upper == "UNAVAILABLE") else 500)
        return GeminiErrorInfo(
            exc_type=exc_type,
            status_code=resolved_code,
            api_status=api_status or ("UNAVAILABLE" if resolved_code == 503 else "SERVER_ERROR"),
            status="WARN",
            classification="transient_server_error",
            detail=detail,
            hint=OVERLOADED_5XX_HINT,
            retryable=True,
        )

    # 5. Network / TLS connectivity error
    if not is_client_err and _is_network_or_tls_error(exc, raw_msg):
        return GeminiErrorInfo(
            exc_type=exc_type,
            status_code=None,
            api_status=api_status,
            status="FAIL",
            classification="network_error",
            detail=detail,
            hint=(
                "Network or TLS connection to the Gemini API failed. Check internet connectivity, "
                "proxy/firewall rules, system clock, and TLS CA certificates."
            ),
            retryable=False,
        )

    # 6. Other ClientError or unexpected API exception
    return GeminiErrorInfo(
        exc_type=exc_type,
        status_code=code,
        api_status=api_status,
        status="FAIL",
        classification="client_error" if is_client_err else "unexpected_error",
        detail=detail,
        hint=(
            "Gemini API request failed; inspect the status/message above, verify GEMINI_API_KEY, "
            "or try another model with GEMMA_MODEL / --model."
        ),
        retryable=False,
    )


def probe_gemini_model(
    client: Any,
    model: str = DEFAULT_MODEL,
    *,
    provider: str = "gemma",
    contents: Any = "Hello! Reply with OK.",
    config: Any = None,
    api_key: str = "",
    require_text: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    max_retries: int = MAX_TRANSIENT_RETRIES,
    retry_delays: tuple[float, ...] = TRANSIENT_RETRY_DELAYS,
    max_total_wait: float = MAX_TOTAL_RETRY_WAIT_SECONDS,
) -> GeminiProbeResult:
    """Probe Gemini generate_content with capped retries on transient 5xx responses."""
    attempts = 0
    slept_total = 0.0
    last_info: GeminiErrorInfo | None = None

    while True:
        attempts += 1
        try:
            kwargs: dict[str, Any] = {"model": model, "contents": contents}
            if config is not None:
                kwargs["config"] = config
            response = client.models.generate_content(**kwargs)
            if not require_text or (response is not None and getattr(response, "text", None)):
                extra = f" (after {attempts} attempts)" if attempts > 1 else ""
                return GeminiProbeResult(
                    provider=provider,
                    model=model,
                    status="PASS",
                    status_code=200,
                    classification="ok",
                    detail=f"Key present and verified with {provider} / {model}{extra}",
                    hint=None,
                    attempts=attempts,
                    response=response,
                )
            return GeminiProbeResult(
                provider=provider,
                model=model,
                status="WARN",
                status_code=200,
                classification="empty_response",
                detail=f"Key present, but received empty response from {provider} / {model}",
                hint="Check model availability or try another model via GEMMA_MODEL / --model.",
                attempts=attempts,
                response=response,
            )
        except Exception as exc:
            info = classify_gemini_exception(exc, model=model, api_key=api_key)
            last_info = info
            retry_idx = attempts - 1
            if not info.retryable or retry_idx >= max_retries:
                break
            delay = float(retry_delays[min(retry_idx, len(retry_delays) - 1)])
            remaining_budget = max(0.0, max_total_wait - slept_total)
            sleep_for = min(delay, remaining_budget)
            if sleep_for > 0:
                sleep(sleep_for)
                slept_total += sleep_for

    if last_info is None:
        raise RuntimeError("probe finished without a result")
    detail = last_info.detail
    if last_info.retryable and attempts > 1:
        detail = _scrub_message(
            f"{last_info.detail} (retried {attempts - 1}x)",
            api_key=api_key,
            limit=260,
        )
    return GeminiProbeResult(
        provider=provider,
        model=model,
        status=last_info.status,
        status_code=last_info.status_code,
        classification=last_info.classification,
        detail=detail,
        hint=last_info.hint,
        attempts=attempts,
        response=None,
    )
