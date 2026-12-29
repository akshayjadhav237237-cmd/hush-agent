"""Read-only summary of the daily model-usage ledger for the control panel.

Reads ``usage_daily.json`` written by ``core.usage_meter.UsageMeter`` and returns today's calls/tokens,
optional daily and per-run caps, an optional cost estimate (only when the operator set prices via
``HUSH_PRICE_IN_PER_M`` / ``HUSH_PRICE_OUT_PER_M``), and a zero-filled 7-day history.
"""

from __future__ import annotations

import datetime
import json
import math
import os
from collections.abc import Mapping
from typing import Any

from core.usage_meter import KEEP_DAYS, WARN_AT, default_ledger_path


def _positive_number(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _nonneg_int(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    if isinstance(raw, float):
        if not math.isfinite(raw):
            return 0
        return max(0, int(raw))
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(value):
        return 0
    return max(0, int(value))


def _load_ledger(path: str) -> dict[str, dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def _pct(used: int, limit: float | None) -> float | None:
    if limit is None:
        return None
    return round(min(100.0, (used / limit) * 100.0), 1)


def _status_for(used: int, limit: float | None) -> str:
    if limit is None:
        return "ok"
    if used >= limit:
        return "exceeded"
    if used >= WARN_AT * limit:
        return "warn"
    return "ok"


def _combine_status(*statuses: str) -> str:
    if "exceeded" in statuses:
        return "exceeded"
    if "warn" in statuses:
        return "warn"
    return "ok"


def build_usage_report(
    *,
    ledger_path: str | None = None,
    env: Mapping[str, str] | None = None,
    days: int = KEEP_DAYS,
    today: datetime.date | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable summary of daily model usage and configured limits."""
    values: Mapping[str, str] = os.environ if env is None else env
    path = ledger_path or default_ledger_path()
    ledger = _load_ledger(path)

    window = max(1, min(31, days))
    ref_day = today or datetime.date.today()

    daily_call_limit = _positive_number(values.get("HUSH_DAILY_CALL_LIMIT"))
    daily_token_limit = _positive_number(values.get("HUSH_DAILY_TOKEN_LIMIT"))
    run_call_limit = _positive_number(values.get("HUSH_CALL_LIMIT"))
    run_token_limit = _positive_number(values.get("HUSH_TOKEN_LIMIT"))
    price_in = _positive_number(values.get("HUSH_PRICE_IN_PER_M"))
    price_out = _positive_number(values.get("HUSH_PRICE_OUT_PER_M"))

    history: list[dict[str, Any]] = []
    total_calls = total_in = total_out = 0
    for offset in range(window - 1, -1, -1):
        day_str = (ref_day - datetime.timedelta(days=offset)).isoformat()
        row = ledger.get(day_str) or {}
        calls = _nonneg_int(row.get("calls"))
        prompt_tokens = _nonneg_int(row.get("prompt_tokens"))
        completion_tokens = _nonneg_int(row.get("completion_tokens"))
        total_calls += calls
        total_in += prompt_tokens
        total_out += completion_tokens
        history.append(
            {
                "date": day_str,
                "calls": calls,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "tokens": prompt_tokens + completion_tokens,
            }
        )

    today_row = history[-1]
    call_status = _status_for(today_row["calls"], daily_call_limit)
    token_status = _status_for(today_row["tokens"], daily_token_limit)

    estimated_cost_today: float | None = None
    if price_in is not None or price_out is not None:
        raw_cost = (
            today_row["prompt_tokens"] * (price_in or 0.0)
            + today_row["completion_tokens"] * (price_out or 0.0)
        ) / 1e6
        estimated_cost_today = round(raw_cost, 4)

    return {
        "today": {
            **today_row,
            "call_limit": daily_call_limit,
            "token_limit": daily_token_limit,
            "call_pct": _pct(today_row["calls"], daily_call_limit),
            "token_pct": _pct(today_row["tokens"], daily_token_limit),
            "status": _combine_status(call_status, token_status),
        },
        "run_limits": {
            "calls": run_call_limit,
            "tokens": run_token_limit,
        },
        "prices": {
            "in_per_m": price_in,
            "out_per_m": price_out,
        },
        "estimated_cost_today": estimated_cost_today,
        "days": history,
        "totals": {
            "calls": total_calls,
            "prompt_tokens": total_in,
            "completion_tokens": total_out,
            "tokens": total_in + total_out,
        },
    }
