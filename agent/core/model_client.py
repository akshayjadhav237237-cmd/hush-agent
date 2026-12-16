"""Model client for interacting with Gemini API with backoff retry and audit logging."""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable
from typing import Any

REQUEST_TIMEOUT_MS: int = int(os.getenv("HUSH_MODEL_TIMEOUT_S", "90") or "90") * 1000


class ModelUnavailable(Exception):
    """Raised when model generation fails after exhausting backoff retries."""


def extract_usage(resp: Any) -> dict[str, int] | None:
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
        client: Any | None = None,
        fallback_model: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rand: Callable[[], float] = random.random,
        audit: Any | None = None,
    ) -> None:
        """Initialize ModelClient with model name, tools, client, and retry settings."""
        if not model_name or not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("model_name must be a non-empty string.")
        self.model_name = model_name
        self.fallback_model = fallback_model
        self.tools = tools
        self.sleep = sleep
        self.rand = rand
        self.audit = audit
        self.last_usage: dict[str, int] | None = None
        self._on_fallback = False
        if client is None:
            if not os.getenv("GEMINI_API_KEY"):
                raise ValueError("GEMINI_API_KEY environment variable is not set. Please set it to use ModelClient.")
            from google import genai
            from google.genai import types as genai_types

            # Without a per-request timeout one stuck request hangs the whole run with no output.
            # A timeout is retried like a 503 (see core.retry), so a slow model degrades into a visible wait.
            self.client = genai.Client(http_options=genai_types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))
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

    def generate(self, contents: list[Any]) -> Any:
        """Generate content from Gemini model with backoff retries and audit logging."""
        from core.retry import extract_content, extract_retry_after, should_try_fallback_model, with_backoff

        config = self.make_config(self.tools)

        def _call_for_model(m_name: str) -> tuple[Any, Any]:
            total_wait = 0.0

            def _call() -> tuple[Any, Any]:
                resp = self.client.models.generate_content(
                    model=m_name,
                    contents=contents,
                    config=config,
                )
                content = extract_content(resp)
                if content is None:
                    raise RuntimeError("empty response: model returned no candidates or content was blocked")
                return content, resp

            def _on_retry(attempt: int, exc: Exception, delay: float) -> None:
                nonlocal total_wait
                total_wait += delay
                retry_after = extract_retry_after(exc)
                print(
                    f"  [busy] The model is busy; waiting {delay:.1f}s "
                    f"(total wait {total_wait:.1f}s) before retrying {m_name} (attempt {attempt})."
                )
                if self.audit:
                    fields: dict[str, Any] = {
                        "model": m_name,
                        "attempt": attempt,
                        "error": str(exc)[:200],
                        "delay": round(delay, 2),
                        "total_wait": round(total_wait, 2),
                        "message": "the model is busy, waiting",
                    }
                    if retry_after is not None:
                        fields["retry_after"] = round(retry_after, 2)
                    self.audit.log("retry", **fields)

            return with_backoff(
                _call,
                retries=5,
                base=2.0,
                cap=30.0,
                max_total_wait=120.0,
                sleep=self.sleep,
                rand=self.rand,
                on_retry=_on_retry,
            )

        # Once the fallback has answered, keep using it first: a model that is down would otherwise cost every
        # later step a full round of retries before the fallback gets its turn.
        first, second = self.model_name, self.fallback_model
        if self._on_fallback and second:
            first, second = second, first
        try:
            content, resp = _call_for_model(first)
            self.last_usage = extract_usage(resp)
            return content
        except Exception as e:
            if not should_try_fallback_model(e):
                raise ModelUnavailable(
                    f"Model authentication or request error (not trying fallback): {e}"
                ) from e
            if second and second != first:
                if self.audit:
                    self.audit.log("model_fallback", from_model=first, to_model=second, error=str(e)[:200])
                try:
                    content, resp = _call_for_model(second)
                    self.last_usage = extract_usage(resp)
                    self._on_fallback = second == self.fallback_model
                    return content
                except Exception as fb_err:
                    raise ModelUnavailable(
                        f"Both primary ({self.model_name}) and fallback ({self.fallback_model}) models failed: {fb_err}"
                    ) from fb_err
            raise ModelUnavailable(f"Model generation failed after backoff retries: {e}") from e
