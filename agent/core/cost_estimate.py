"""Dry-run time, call, token, and optional cost estimator for Hush runs.

Uses conservative built-in heuristics when no historical succeeded runs are
provided, and blends historical averages when available. No model pricing is
ever hardcoded; USD estimates are returned only when prices are passed in or
supplied via ``HUSH_PRICE_IN_PER_M`` / ``HUSH_PRICE_OUT_PER_M``.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from typing import Any

_MAX_STEPS_LIMIT = 10_000
_MAX_STAGES_LIMIT = 100

_SUCCESS_OUTCOMES = frozenset(
    {
        "finished",
        "plan_ready",
        "succeeded",
        "success",
        "completed",
        "done",
    }
)

# Conservative per-engine baselines when no historical runs are available.
_BASELINES: dict[str, dict[str, float]] = {
    "api": {
        "calls_per_step": 1.0,
        "stage_call_overhead": 0.0,
        "tokens_in_per_call": 1400.0,
        "tokens_out_per_call": 350.0,
        "seconds_per_call": 4.5,
    },
    "desktop": {
        "calls_per_step": 0.75,
        "stage_call_overhead": 2.0,
        "tokens_in_per_call": 3200.0,
        "tokens_out_per_call": 450.0,
        "seconds_per_call": 11.0,
    },
}


def _safe_int(value: Any, default: int, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(minimum, min(parsed, maximum))


def _positive_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


def _nonnegative_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(parsed) or parsed < 0.0:
        return None
    return parsed


def _resolve_price(explicit: float | None, env_key: str) -> float | None:
    if explicit is not None:
        return _nonnegative_float(explicit)
    raw = os.environ.get(env_key)
    if raw is None or not raw.strip():
        return None
    return _nonnegative_float(raw.strip())


def _normalize_engine(engine: Any) -> str:
    if not isinstance(engine, str):
        return "desktop"
    cleaned = engine.strip().lower()
    if cleaned == "api":
        return "api"
    return "desktop"


def _is_succeeded_run(run: Mapping[str, Any]) -> bool:
    if run.get("succeeded") is True:
        return True
    for key in ("outcome", "status"):
        raw = run.get(key)
        if isinstance(raw, str) and raw.strip().lower() in _SUCCESS_OUTCOMES:
            return True
    return False


def _extract_history_metrics(
    history_runs: list[dict[str, Any]] | None,
    *,
    engine: str,
    base_calls_per_step: float,
) -> tuple[int, dict[str, float] | None]:
    if not history_runs or not isinstance(history_runs, list):
        return 0, None

    calls_per_step_samples: list[float] = []
    tokens_in_per_call_samples: list[float] = []
    tokens_out_per_call_samples: list[float] = []
    seconds_per_call_samples: list[float] = []

    for entry in history_runs:
        if not isinstance(entry, dict):
            continue
        if not _is_succeeded_run(entry):
            continue
        raw_engine = entry.get("engine")
        if isinstance(raw_engine, str) and raw_engine.strip():
            if _normalize_engine(raw_engine) != engine:
                continue

        steps = _positive_float(entry.get("steps")) or _positive_float(entry.get("step_count"))
        if steps is None:
            continue

        tokens_in = (
            _nonnegative_float(entry.get("tokens_in"))
            if entry.get("tokens_in") is not None
            else _nonnegative_float(entry.get("prompt_tokens"))
        )
        tokens_out = (
            _nonnegative_float(entry.get("tokens_out"))
            if entry.get("tokens_out") is not None
            else _nonnegative_float(entry.get("completion_tokens"))
        )
        t_in = tokens_in if tokens_in is not None else 0.0
        t_out = tokens_out if tokens_out is not None else 0.0
        if (t_in + t_out) <= 0.0:
            continue

        duration_s = (
            _positive_float(entry.get("seconds"))
            or _positive_float(entry.get("duration_s"))
            or _positive_float(entry.get("duration_seconds"))
            or _positive_float(entry.get("elapsed_s"))
        )
        if duration_s is None:
            continue

        calls = _positive_float(entry.get("calls")) or _positive_float(entry.get("model_calls"))
        if calls is None:
            calls = max(1.0, steps * base_calls_per_step)

        calls_per_step_samples.append(calls / steps)
        tokens_in_per_call_samples.append(t_in / calls)
        tokens_out_per_call_samples.append(t_out / calls)
        seconds_per_call_samples.append(duration_s / calls)

    count = len(calls_per_step_samples)
    if count == 0:
        return 0, None

    return count, {
        "calls_per_step": sum(calls_per_step_samples) / count,
        "tokens_in_per_call": sum(tokens_in_per_call_samples) / count,
        "tokens_out_per_call": sum(tokens_out_per_call_samples) / count,
        "seconds_per_call": sum(seconds_per_call_samples) / count,
    }


def _int_range(center: float, low_factor: float, high_factor: float) -> dict[str, int]:
    low = max(1, int(round(center * low_factor)))
    high = max(low, int(round(center * high_factor)))
    return {"low": low, "high": high}


def _minute_range(seconds: float, low_factor: float, high_factor: float) -> dict[str, float]:
    low = round(max(0.01, (seconds * low_factor) / 60.0), 2)
    high = round(max(low, (seconds * high_factor) / 60.0), 2)
    return {"low": low, "high": high}


def estimate_run(
    *,
    engine: str = "desktop",
    max_steps: int = 80,
    enabled_stages: int = 5,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
    history_runs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Estimate calls, tokens, duration, and optional USD cost for a Hush run."""
    norm_engine = _normalize_engine(engine)
    steps = _safe_int(max_steps, 80, minimum=1, maximum=_MAX_STEPS_LIMIT)
    stages = _safe_int(enabled_stages, 5, minimum=0, maximum=_MAX_STAGES_LIMIT)

    base = _BASELINES[norm_engine]
    sample_count, hist = _extract_history_metrics(
        history_runs,
        engine=norm_engine,
        base_calls_per_step=base["calls_per_step"],
    )

    if hist is not None and sample_count > 0:
        basis = "history"
        weight = sample_count / (sample_count + 2.0)
        calls_per_step = weight * hist["calls_per_step"] + (1.0 - weight) * base["calls_per_step"]
        tokens_in_per_call = weight * hist["tokens_in_per_call"] + (1.0 - weight) * base["tokens_in_per_call"]
        tokens_out_per_call = weight * hist["tokens_out_per_call"] + (1.0 - weight) * base["tokens_out_per_call"]
        seconds_per_call = weight * hist["seconds_per_call"] + (1.0 - weight) * base["seconds_per_call"]
        low_factor = 0.75
        high_factor = 1.30
    else:
        basis = "heuristic"
        sample_count = 0
        calls_per_step = base["calls_per_step"]
        tokens_in_per_call = base["tokens_in_per_call"]
        tokens_out_per_call = base["tokens_out_per_call"]
        seconds_per_call = base["seconds_per_call"]
        low_factor = 0.70
        high_factor = 1.35

    est_calls = max(1.0, steps * calls_per_step + stages * base["stage_call_overhead"])
    est_tokens_in = max(1.0, est_calls * tokens_in_per_call)
    est_tokens_out = max(1.0, est_calls * tokens_out_per_call)
    est_seconds = max(1.0, est_calls * seconds_per_call)

    calls_range = _int_range(est_calls, low_factor, high_factor)
    tokens_in_range = _int_range(est_tokens_in, low_factor, high_factor)
    tokens_out_range = _int_range(est_tokens_out, low_factor, high_factor)
    minutes_range = _minute_range(est_seconds, low_factor, high_factor)

    resolved_in = _resolve_price(price_in_per_m, "HUSH_PRICE_IN_PER_M")
    resolved_out = _resolve_price(price_out_per_m, "HUSH_PRICE_OUT_PER_M")

    estimated_cost_usd: dict[str, float] | None
    if resolved_in is None and resolved_out is None:
        estimated_cost_usd = None
        note = "Cost omitted: set price_in_per_m/price_out_per_m or HUSH_PRICE_IN_PER_M/HUSH_PRICE_OUT_PER_M."
    else:
        p_in = resolved_in if resolved_in is not None else 0.0
        p_out = resolved_out if resolved_out is not None else 0.0
        cost_low = (tokens_in_range["low"] / 1_000_000.0) * p_in + (tokens_out_range["low"] / 1_000_000.0) * p_out
        cost_high = (tokens_in_range["high"] / 1_000_000.0) * p_in + (tokens_out_range["high"] / 1_000_000.0) * p_out
        estimated_cost_usd = {
            "low": round(cost_low, 4),
            "high": round(max(cost_low, cost_high), 4),
        }
        if basis == "history":
            note = f"Blended from {sample_count} succeeded run(s) with {norm_engine} baseline."
        else:
            note = f"Conservative {norm_engine} heuristic estimate (no matching run history)."

    if estimated_cost_usd is None and basis == "history":
        note = (
            f"Blended from {sample_count} succeeded run(s) with {norm_engine} baseline. "
            "Cost omitted: no pricing configured."
        )

    return {
        "engine": norm_engine,
        "basis": basis,
        "sample_count": sample_count,
        "estimated_calls": calls_range,
        "estimated_tokens_in": tokens_in_range,
        "estimated_tokens_out": tokens_out_range,
        "estimated_minutes": minutes_range,
        "estimated_cost_usd": estimated_cost_usd,
        "note": note,
    }
