"""Mocked unit tests for model pacing, 429 quota exit/delay, fallback switch, and 503 backoff."""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest


def _make_resp(text: str = "ok") -> Any:
    part = MagicMock()
    part.text = text
    part.function_call = None
    content = MagicMock()
    content.parts = [part]
    cand = MagicMock()
    cand.finish_reason = "STOP"
    cand.content = content
    resp = MagicMock()
    resp.candidates = [cand]
    resp.usage_metadata = None
    return resp


def test_min_interval_default_and_env_override_applies_to_calls_and_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ModelClient enforces 4s default gap (HUSH_MODEL_MIN_INTERVAL override, 0 disables) across calls and retries."""
    from core.model_client import DEFAULT_MODEL_MIN_INTERVAL_SECONDS, ModelClient

    assert DEFAULT_MODEL_MIN_INTERVAL_SECONDS == 4.0

    # 1. Default 4s gap enforced across consecutive generate() calls and within retries
    monkeypatch.delenv("HUSH_MODEL_MIN_INTERVAL", raising=False)
    now = [100.0]
    sleeps: list[float] = []

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        now[0] += sec

    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [
        _make_resp("r1"),
        RuntimeError("503 Service Unavailable"),
        _make_resp("r2"),
    ]
    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=fake_sleep,
        rand=lambda: 0.5,  # 503 backoff = 2.0s * 1.0 = 2.0s; remaining gap to 4s = 2.0s
        clock=lambda: now[0],
    )
    mc.generate(["turn 1"])
    assert sleeps == []  # First call has no prior gap

    now[0] += 1.0  # 1.0s elapsed -> needs 3.0s before 2nd generate() call
    mc.generate(["turn 2"])
    # 3.0s pacer wait before call 2, 2.0s backoff on 503, then 2.0s more pacer wait to reach 4.0s gap before retry!
    assert sleeps == pytest.approx([3.0, 2.0, 2.0])

    # 2. HUSH_MODEL_MIN_INTERVAL=1.5 overrides default
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "1.5")
    now2 = [10.0]
    sleeps2: list[float] = []

    def fake_sleep2(sec: float) -> None:
        sleeps2.append(sec)
        now2[0] += sec

    fake_client2 = MagicMock()
    fake_client2.models.generate_content.side_effect = [_make_resp("a"), _make_resp("b")]
    mc2 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client2,
        sleep=fake_sleep2,
        clock=lambda: now2[0],
    )
    mc2.generate(["1"])
    now2[0] += 0.5
    mc2.generate(["2"])
    assert sleeps2 == pytest.approx([1.0])

    # 3. HUSH_MODEL_MIN_INTERVAL=0 disables pacing
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "0")
    sleeps3: list[float] = []
    fake_client3 = MagicMock()
    fake_client3.models.generate_content.side_effect = [_make_resp("a"), _make_resp("b")]
    mc3 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client3,
        sleep=sleeps3.append,
        clock=lambda: 0.0,
    )
    mc3.generate(["1"])
    mc3.generate(["2"])
    assert sleeps3 == []
