"""Tests for core.cost_estimate."""

from __future__ import annotations

import math

import pytest

from core.cost_estimate import estimate_run


def _assert_positive_range(rng: dict[str, int] | dict[str, float]) -> None:
    assert rng["low"] > 0
    assert rng["high"] >= rng["low"]


def test_heuristic_estimates_api_and_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HUSH_PRICE_IN_PER_M", raising=False)
    monkeypatch.delenv("HUSH_PRICE_OUT_PER_M", raising=False)

    api = estimate_run(engine="api", max_steps=40, enabled_stages=3)
    desktop = estimate_run(engine="desktop", max_steps=40, enabled_stages=3)

    assert api["engine"] == "api"
    assert api["basis"] == "heuristic"
    assert api["sample_count"] == 0
    assert api["estimated_cost_usd"] is None
    _assert_positive_range(api["estimated_calls"])
    _assert_positive_range(api["estimated_tokens_in"])
    _assert_positive_range(api["estimated_tokens_out"])
    _assert_positive_range(api["estimated_minutes"])

    assert desktop["engine"] == "desktop"
    assert desktop["basis"] == "heuristic"
    assert desktop["sample_count"] == 0
    assert desktop["estimated_cost_usd"] is None
    _assert_positive_range(desktop["estimated_calls"])
    _assert_positive_range(desktop["estimated_tokens_in"])
    _assert_positive_range(desktop["estimated_tokens_out"])
    _assert_positive_range(desktop["estimated_minutes"])

    assert desktop["estimated_tokens_in"]["high"] > api["estimated_tokens_in"]["high"]
    assert desktop["estimated_minutes"]["high"] > api["estimated_minutes"]["high"]
    assert isinstance(api["note"], str) and api["note"]


def test_history_blends_succeeded_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HUSH_PRICE_IN_PER_M", raising=False)
    monkeypatch.delenv("HUSH_PRICE_OUT_PER_M", raising=False)

    baseline = estimate_run(engine="api", max_steps=50, enabled_stages=0)
    history = [
        {
            "outcome": "finished",
            "engine": "api",
            "steps": 20,
            "calls": 20,
            "tokens_in": 100_000,
            "tokens_out": 20_000,
            "seconds": 300.0,
        },
        {
            "status": "completed",
            "engine": "api",
            "steps": 10,
            "calls": 10,
            "tokens_in": 50_000,
            "tokens_out": 10_000,
            "duration_s": 150.0,
        },
        # Ignored: failed run
        {
            "outcome": "killed",
            "engine": "api",
            "steps": 5,
            "tokens_in": 999_999,
            "tokens_out": 999_999,
            "seconds": 999.0,
        },
        # Ignored: zero duration
        {
            "outcome": "finished",
            "engine": "api",
            "steps": 5,
            "tokens_in": 5_000,
            "tokens_out": 500,
            "seconds": 0.0,
        },
        # Ignored: mismatched engine
        {
            "outcome": "finished",
            "engine": "desktop",
            "steps": 10,
            "tokens_in": 80_000,
            "tokens_out": 8_000,
            "seconds": 400.0,
        },
    ]

    blended = estimate_run(engine="api", max_steps=50, enabled_stages=0, history_runs=history)
    assert blended["basis"] == "history"
    assert blended["sample_count"] == 2
    assert blended["estimated_tokens_in"]["high"] > baseline["estimated_tokens_in"]["high"]
    assert blended["estimated_minutes"]["high"] > baseline["estimated_minutes"]["high"]
    _assert_positive_range(blended["estimated_calls"])
    _assert_positive_range(blended["estimated_tokens_in"])
    _assert_positive_range(blended["estimated_tokens_out"])
    _assert_positive_range(blended["estimated_minutes"])


def test_pricing_none_explicit_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HUSH_PRICE_IN_PER_M", raising=False)
    monkeypatch.delenv("HUSH_PRICE_OUT_PER_M", raising=False)

    no_price = estimate_run(engine="api", max_steps=20, enabled_stages=1)
    assert no_price["estimated_cost_usd"] is None

    explicit = estimate_run(
        engine="api",
        max_steps=20,
        enabled_stages=1,
        price_in_per_m=2.0,
        price_out_per_m=8.0,
    )
    assert explicit["estimated_cost_usd"] is not None
    _assert_positive_range(explicit["estimated_cost_usd"])

    monkeypatch.setenv("HUSH_PRICE_IN_PER_M", "1.5")
    monkeypatch.setenv("HUSH_PRICE_OUT_PER_M", "6.0")
    from_env = estimate_run(engine="api", max_steps=20, enabled_stages=1)
    assert from_env["estimated_cost_usd"] is not None
    _assert_positive_range(from_env["estimated_cost_usd"])
    assert from_env["estimated_cost_usd"]["high"] < explicit["estimated_cost_usd"]["high"]

    # Explicit args override env vars.
    override = estimate_run(
        engine="api",
        max_steps=20,
        enabled_stages=1,
        price_in_per_m=0.0,
        price_out_per_m=0.0,
    )
    assert override["estimated_cost_usd"] == {"low": 0.0, "high": 0.0}

    # Invalid env vars ignored cleanly.
    monkeypatch.setenv("HUSH_PRICE_IN_PER_M", "not-a-number")
    monkeypatch.setenv("HUSH_PRICE_OUT_PER_M", "-5")
    bad_env = estimate_run(engine="api", max_steps=20, enabled_stages=1)
    assert bad_env["estimated_cost_usd"] is None


def test_invalid_and_negative_inputs_clamped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HUSH_PRICE_IN_PER_M", raising=False)
    monkeypatch.delenv("HUSH_PRICE_OUT_PER_M", raising=False)

    res = estimate_run(
        engine="unknown_engine",
        max_steps=-10,
        enabled_stages=-3,
        price_in_per_m=-2.0,
        price_out_per_m=math.nan,
        history_runs=[{"outcome": "finished", "steps": -1, "tokens_in": "bad", "seconds": -5}],
    )
    assert res["engine"] == "desktop"
    assert res["basis"] == "heuristic"
    assert res["sample_count"] == 0
    assert res["estimated_cost_usd"] is None
    _assert_positive_range(res["estimated_calls"])
    _assert_positive_range(res["estimated_tokens_in"])
    _assert_positive_range(res["estimated_tokens_out"])
    _assert_positive_range(res["estimated_minutes"])
