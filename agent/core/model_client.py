"""Model client for interacting with Gemini API with backoff retry and audit logging."""
from __future__ import annotations

import os
import random
import re
import time
from typing import Any, Callable, Optional


class ModelUnavailable(Exception):
    """Raised when model generation fails after exhausting backoff retries."""


class ModelQuotaExhausted(ModelUnavailable):
    """Raised when a model hits 429 / RESOURCE_EXHAUSTED quota without recovery."""

    def __init__(
        self,
        message: str,
        *,
        model: str = "",
        retry_after: Optional[float] = None,
    ) -> None:
        super().__init__(message)
        self.model = model
        self.retry_after = retry_after


DEFAULT_MODEL_MIN_INTERVAL_SECONDS: float = 4.0
QUOTA_RETRY_DELAY_CAP_SECONDS: float = 60.0
DEFAULT_RETRY_MAX_ATTEMPTS: int = 3
_STATUS_429_RE = re.compile(r"(?<!\d)429(?!\d)")
_RETRY_DELAY_RE = re.compile(
    r"(?:retry[\s_-]*(?:after|delay|in)\s*[:=]?\s*['\"]?|"
    r"\"retryDelay\"\s*:\s*['\"]|retryDelay['\"]?\s*[:=]\s*['\"]?)"
    r"(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|sec|secs|seconds?)?",
    re.IGNORECASE,
)


def is_quota_error(exc: BaseException) -> bool:
    """Return True if *exc* (or its __cause__) represents HTTP 429 / RESOURCE_EXHAUSTED."""
    cur: Optional[BaseException] = exc
    seen: set[int] = set()
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        for attr in ("status_code", "code"):
            if getattr(cur, attr, None) == 429:
                return True
        msg = str(cur)
        if _STATUS_429_RE.search(msg) or "resource_exhausted" in msg.lower():
            return True
        cur = getattr(cur, "__cause__", None)
    return False


def _parse_delay_seconds(raw_num: str, unit: Optional[str], cap: float) -> float:
    val = float(raw_num)
    if unit and unit.lower().startswith("ms"):
        val /= 1000.0
    return min(cap, max(0.0, val))


def extract_retry_delay_seconds(
    exc: BaseException,
    *,
    cap: float = QUOTA_RETRY_DELAY_CAP_SECONDS,
) -> Optional[float]:
    """Extract an explicit retry delay in seconds from headers, details, or message (capped at *cap*)."""
    cur: Optional[BaseException] = exc
    seen: set[int] = set()
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        resp = getattr(cur, "response", None)
        headers = getattr(resp, "headers", None) if resp is not None else getattr(cur, "headers", None)
        if headers is not None and hasattr(headers, "items"):
            for k, v in headers.items():
                if str(k).lower() == "retry-after":
                    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|secs|seconds?)?\s*$", str(v), re.IGNORECASE)
                    if m:
                        return _parse_delay_seconds(m.group(1), m.group(2), cap)
        details = getattr(cur, "details", None)
        if details is not None:
            m = _RETRY_DELAY_RE.search(str(details))
            if m:
                return _parse_delay_seconds(m.group(1), m.group(2), cap)
        m = _RETRY_DELAY_RE.search(str(cur))
        if m:
            return _parse_delay_seconds(m.group(1), m.group(2), cap)
        cur = getattr(cur, "__cause__", None)
    return None


def resolve_model_min_interval(override: Optional[float] = None) -> float:
    """Resolve minimum seconds between model API calls (default 4.0s; 0 disables)."""
    if override is not None:
        return max(0.0, float(override))
    raw = os.getenv("HUSH_MODEL_MIN_INTERVAL", "").strip()
    if raw:
        try:
            val = float(raw)
            if val >= 0.0:
                return val
        except ValueError:
            pass
    return DEFAULT_MODEL_MIN_INTERVAL_SECONDS


def extract_usage(resp: Any) -> Optional[dict[str, int]]:
    """Safely extract token usage metadata from GenAI response."""
    try:
        if resp is None:
            return None

        usage_meta = resp.get("usage_metadata") if isinstance(resp, dict) else getattr(resp, "usage_metadata", None)
        if usage_meta is None:
            return None

        prompt_val = None
        try:
            if isinstance(usage_meta, dict):
                prompt_val = usage_meta.get("prompt_token_count")
                if prompt_val is None:
                    prompt_val = usage_meta.get("prompt_tokens")
            else:
                prompt_val = getattr(usage_meta, "prompt_token_count", None)
                if prompt_val is None:
                    prompt_val = getattr(usage_meta, "prompt_tokens", None)
        except Exception:
            pass

        completion_val = None
        try:
            if isinstance(usage_meta, dict):
                completion_val = usage_meta.get("candidates_token_count")
                if completion_val is None:
                    completion_val = usage_meta.get("completion_tokens")
            else:
                completion_val = getattr(usage_meta, "candidates_token_count", None)
                if completion_val is None:
                    completion_val = getattr(usage_meta, "completion_tokens", None)
        except Exception:
            pass

        usage: dict[str, int] = {}
        if isinstance(prompt_val, int) and not isinstance(prompt_val, bool):
            usage["prompt_tokens"] = prompt_val
        elif isinstance(prompt_val, str) and prompt_val.isdigit():
            usage["prompt_tokens"] = int(prompt_val)

        if isinstance(completion_val, int) and not isinstance(completion_val, bool):
            usage["completion_tokens"] = completion_val
        elif isinstance(completion_val, str) and completion_val.isdigit():
            usage["completion_tokens"] = int(completion_val)

        return usage if usage else None
    except Exception:
        return None


class ModelClient:
    """Client for managing Gemini model requests with exponential backoff and error handling."""

    def __init__(
        self,
        model_name: str,
        tools: Any,
        *,
        client: Optional[Any] = None,
        fallback_model: Optional[str] = None,
        sleep: Callable[[float], None] = time.sleep,
        rand: Callable[[], float] = random.random,
        audit: Optional[Any] = None,
        clock: Optional[Callable[[], float]] = None,
        min_interval_seconds: Optional[float] = None,
    ) -> None:
        """Initialize ModelClient with model name, tools, client, and retry settings."""
        if not model_name or not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("model_name must be a non-empty string.")
        self.model_name = model_name
        resolved_fallback = (
            fallback_model.strip()
            if isinstance(fallback_model, str)
            else (
                os.getenv("GEMMA_FALLBACK_MODEL", "").strip()
                if fallback_model is None
                else None
            )
        )
        self.fallback_model: Optional[str] = (
            resolved_fallback if (resolved_fallback and resolved_fallback != model_name) else None
        )
        self.active_model: str = model_name
        self._fallback_switched: bool = False
        self.tools = tools
        self.sleep = sleep
        self.rand = rand
        self.audit = audit
        self.clock = clock if clock is not None else time.monotonic
        self.min_interval_seconds = resolve_model_min_interval(min_interval_seconds)
        self._last_call_at: Optional[float] = None
        self.last_usage: Optional[dict[str, int]] = None
        if client is None:
            if not os.getenv("GEMINI_API_KEY"):
                raise ValueError("GEMINI_API_KEY environment variable is not set. Please set it to use ModelClient.")
            from google import genai

            self.client = genai.Client()
        else:
            self.client = client

    def make_config(self, tools: Any = None) -> Any:
        """Create GenerateContentConfig disabling automatic function calling."""
        if tools is None:
            tools = self.tools
        from google.genai import types

        tool_list = [tools] if (tools is not None and not isinstance(tools, list)) else tools
        return types.GenerateContentConfig(
            tools=tool_list,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    def _enforce_min_interval(self) -> None:
        """Sleep only as needed so consecutive model calls stay spaced by min_interval_seconds."""
        gap = self.min_interval_seconds
        if gap > 0.0 and self._last_call_at is not None:
            elapsed = self.clock() - self._last_call_at
            wait_for = gap - elapsed
            if wait_for > 0.0:
                self.sleep(wait_for)
        self._last_call_at = self.clock()

    def generate(self, contents: list[Any]) -> Any:
        """Generate content from Gemini model with backoff retries and audit logging."""
        from core.retry import extract_content, is_retryable_error

        config = self.make_config(self.tools)

        def _call_for_model(m_name: str) -> tuple[Any, Any]:
            attempt = 0
            transient_failures = 0
            quota_retried = False
            while True:
                try:
                    self._enforce_min_interval()
                    resp = self.client.models.generate_content(
                        model=m_name,
                        contents=contents,
                        config=config,
                    )
                    content = extract_content(resp)
                    if content is None:
                        raise RuntimeError("empty response: model returned no candidates or content was blocked")
                    return content, resp
                except Exception as exc:
                    if is_quota_error(exc):
                        retry_delay = extract_retry_delay_seconds(exc, cap=QUOTA_RETRY_DELAY_CAP_SECONDS)
                        if retry_delay is not None and not quota_retried:
                            quota_retried = True
                            if self.audit:
                                self.audit.log(
                                    "retry",
                                    model=m_name,
                                    attempt=attempt + 1,
                                    error=str(exc)[:200],
                                    delay=round(retry_delay, 2),
                                )
                            if retry_delay > 0.0:
                                self.sleep(retry_delay)
                            attempt += 1
                            continue
                        raise ModelQuotaExhausted(
                            f"Quota reached for {m_name}: {exc}",
                            model=m_name,
                            retry_after=retry_delay,
                        ) from exc
                    if not is_retryable_error(exc) or transient_failures >= DEFAULT_RETRY_MAX_ATTEMPTS - 1:
                        raise
                    transient_failures += 1
                    attempt += 1
                    delay = min(60.0, 2.0 ** transient_failures) * (0.8 + 0.4 * self.rand())
                    if self.audit:
                        self.audit.log(
                            "retry",
                            model=m_name,
                            attempt=attempt,
                            error=str(exc)[:200],
                            delay=round(delay, 2),
                        )
                    self.sleep(delay)

        current_model = self.active_model
        try:
            content, resp = _call_for_model(current_model)
            self.last_usage = extract_usage(resp)
            return content
        except Exception as e:
            if (
                self.fallback_model
                and not self._fallback_switched
                and current_model != self.fallback_model
            ):
                self._fallback_switched = True
                self.active_model = self.fallback_model
                if self.audit:
                    self.audit.log(
                        "model_fallback",
                        from_model=current_model,
                        to_model=self.fallback_model,
                        error=str(e)[:200],
                    )
                try:
                    content, resp = _call_for_model(self.fallback_model)
                    self.last_usage = extract_usage(resp)
                    return content
                except ModelQuotaExhausted:
                    raise
                except Exception as fb_err:
                    raise ModelUnavailable(
                        f"Both primary ({current_model}) and fallback ({self.fallback_model}) models failed: {fb_err}"
                    ) from fb_err
            if isinstance(e, ModelQuotaExhausted):
                raise
            raise ModelUnavailable(f"Model generation failed after backoff retries: {e}") from e
