"""Regression tests for B1: model error classification, Retry-After, total wait, and CLI model precedence."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest

from core.constants import get_configured_model, get_fallback_model
from core.model_client import ModelClient, ModelUnavailable
from core.retry import (
    extract_retry_after,
    is_model_not_found_error,
    should_try_fallback_model,
    with_backoff,
)


class HttpError(Exception):
    """Minimal exception carrying HTTP status_code and optional headers."""

    def __init__(self, msg: str, status_code: int, headers: dict[str, str] | None = None) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.headers = headers or {}


def _make_text_resp(text: str = "ok") -> MagicMock:
    part = MagicMock(text=text)
    content = MagicMock(parts=[part])
    cand = MagicMock(content=content, finish_reason="STOP")
    resp = MagicMock(candidates=[cand], usage_metadata=None)
    return resp


def test_auth_and_bad_request_do_not_try_fallback() -> None:
    for code, msg in [
        (401, "401 UNAUTHENTICATED: API key not valid"),
        (403, "403 PERMISSION_DENIED: forbidden"),
        (400, "400 INVALID_ARGUMENT: bad request"),
    ]:
        client = MagicMock()
        client.models.generate_content.side_effect = HttpError(msg, code)
        audit = MagicMock()
        mc = ModelClient(
            "gemma-4-26b-a4b-it",
            tools=[],
            client=client,
            fallback_model="gemma-4-31b-it",
            sleep=lambda _s: None,
            audit=audit,
        )
        mc.make_config = lambda _t=None: MagicMock()  # type: ignore[method-assign]
        with pytest.raises(ModelUnavailable, match="not trying fallback"):
            mc.generate([])
        assert client.models.generate_content.call_count == 1
        assert not any(c[0][0] == "model_fallback" for c in audit.log.call_args_list)


def test_404_on_primary_does_try_fallback() -> None:
    client = MagicMock()
    client.models.generate_content.side_effect = [
        HttpError("404 NOT_FOUND: model no longer available", 404),
        _make_text_resp("from fallback"),
    ]
    audit = MagicMock()
    mc = ModelClient(
        "gemma-4-26b-a4b-it",
        tools=[],
        client=client,
        fallback_model="gemma-4-31b-it",
        sleep=lambda _s: None,
        audit=audit,
    )
    mc.make_config = lambda _t=None: MagicMock()  # type: ignore[method-assign]
    out = mc.generate([])
    assert out.parts[0].text == "from fallback"
    assert client.models.generate_content.call_count == 2
    assert any(c[0][0] == "model_fallback" for c in audit.log.call_args_list)


def test_extract_retry_after_header_and_message() -> None:
    assert extract_retry_after(HttpError("429", 429, {"Retry-After": "12"})) == 12.0
    assert extract_retry_after(HttpError("Please retry in 7.5s.", 429)) == 7.5
    assert extract_retry_after(HttpError("{'retryDelay': '9s'}", 429)) == 9.0
    assert extract_retry_after(Exception("plain failure")) is None
    assert is_model_not_found_error(HttpError("404 NOT_FOUND", 404)) is True
    assert should_try_fallback_model(HttpError("401 UNAUTHENTICATED", 401)) is False
    assert should_try_fallback_model(HttpError("404 NOT_FOUND", 404)) is True


def test_with_backoff_honours_retry_after_cap_and_max_total_wait() -> None:
    sleeps: list[float] = []

    def always_429() -> None:
        raise HttpError("429 RESOURCE_EXHAUSTED", 429, {"Retry-After": "15"})

    with pytest.raises(HttpError):
        with_backoff(
            always_429,
            retries=5,
            base=2.0,
            cap=10.0,
            max_total_wait=20.0,
            sleep=sleeps.append,
            rand=lambda: 0.5,
        )
    # Each Retry-After 15s is capped to 10s, and max_total_wait=20s stops after 2 waits.
    assert sleeps == [10.0, 10.0]


def test_model_client_logs_total_wait_and_busy_message(capsys: pytest.CaptureFixture[str]) -> None:
    client = MagicMock()
    client.models.generate_content.side_effect = [
        HttpError("503 UNAVAILABLE", 503, {"Retry-After": "4"}),
        _make_text_resp("recovered"),
    ]
    audit = MagicMock()
    sleeps: list[float] = []
    mc = ModelClient(
        "gemma-4-26b-a4b-it",
        tools=[],
        client=client,
        fallback_model="gemma-4-31b-it",
        sleep=sleeps.append,
        rand=lambda: 0.5,
        audit=audit,
    )
    mc.make_config = lambda _t=None: MagicMock()  # type: ignore[method-assign]
    out = mc.generate([])
    assert out.parts[0].text == "recovered"
    assert sleeps == [4.0]
    retry_calls = [c for c in audit.log.call_args_list if c[0][0] == "retry"]
    assert len(retry_calls) == 1
    assert retry_calls[0][1]["total_wait"] == 4.0
    assert retry_calls[0][1]["retry_after"] == 4.0
    captured = capsys.readouterr().out.lower()
    assert "busy" in captured and "waiting" in captured


def test_model_env_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("HUSH_PROVIDER", "GEMMA_MODEL", "HUSH_MODEL", "GEMMA_FALLBACK_MODEL"):
        monkeypatch.delenv(var, raising=False)
    assert get_configured_model(provider="gemma", explicit="gemini-3.5-flash-lite") == "gemini-3.5-flash-lite"
    monkeypatch.setenv("HUSH_MODEL", "model-from-hush")
    assert get_configured_model(provider="gemma") == "model-from-hush"
    monkeypatch.setenv("GEMMA_MODEL", "model-from-gemma")
    assert get_configured_model(provider="gemma") == "model-from-gemma"
    assert get_configured_model(provider="gemma", explicit="cli-override") == "cli-override"
    monkeypatch.setenv("GEMMA_FALLBACK_MODEL", "fb-override")
    assert get_fallback_model() == "fb-override"
    assert os.getenv("GEMMA_FALLBACK_MODEL") == "fb-override"


def test_timeout_exception_with_empty_message_is_retryable() -> None:
    """httpx-style timeouts carry no message text; the class name must still mark them retryable."""
    from core.retry import is_retryable_error

    class ReadTimeout(Exception):
        pass

    assert is_retryable_error(ReadTimeout()) is True
    wrapped = RuntimeError("request failed")
    wrapped.__cause__ = ReadTimeout()
    assert is_retryable_error(wrapped) is True


def test_real_client_gets_request_timeout(monkeypatch) -> None:
    """The real genai client must be built with a per-request timeout so a stuck call cannot hang a run."""
    from core import model_client

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")
    mc = model_client.ModelClient("gemma-4-26b-a4b-it", None)
    assert mc.client._api_client._http_options.timeout == model_client.REQUEST_TIMEOUT_MS
    assert 0 < model_client.REQUEST_TIMEOUT_MS <= 300_000


def test_504_deadline_exceeded_and_timed_out_are_retryable() -> None:
    """GenAI server deadline timeouts (504 DEADLINE_EXCEEDED) must trigger backoff retries and fallback."""
    from core.retry import is_retryable_error

    err_504 = HttpError("504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.", 504)
    assert is_retryable_error(err_504) is True
    assert is_retryable_error(RuntimeError("upstream request timed out")) is True

    client = MagicMock()
    client.models.generate_content.side_effect = [
        HttpError("504 DEADLINE_EXCEEDED", 504),
        _make_text_resp("ok"),
    ]
    mc = ModelClient("gemma-4-26b-a4b-it", None, client=client, sleep=lambda _s: None, rand=lambda: 0.5)
    res = mc.generate(["hi"])
    assert res is not None
    assert client.models.generate_content.call_count == 2
