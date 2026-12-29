"""Model usage meter: how much of the free quota this run is using, with optional caps that stop the run.

The meter counts model calls and tokens for the run and keeps a per-day total in ``usage_daily.json`` (under the
Hush data folder) so a day's free quota can be watched across runs. Nothing is capped unless you ask:

* ``--max-tokens`` / ``HUSH_TOKEN_LIMIT``: tokens (prompt + answer) for this run
* ``--max-calls`` / ``HUSH_CALL_LIMIT``: model calls for this run
* ``HUSH_DAILY_CALL_LIMIT`` / ``HUSH_DAILY_TOKEN_LIMIT``: totals for today, across runs
* ``HUSH_PRICE_IN_PER_M`` / ``HUSH_PRICE_OUT_PER_M``: your price per million tokens, to show a cost estimate

No prices are built in: a cost is shown only if you give the prices. A warning is printed at 80% of a limit; at
100% the run stops cleanly (exit code 9) and can be resumed once the budget allows.
"""

from __future__ import annotations

import datetime
import json
import os
from collections.abc import Callable, Mapping
from typing import Any

WARN_AT = 0.8
KEEP_DAYS = 7


def _number(raw: str | None) -> float | None:
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def default_ledger_path() -> str:
    from core.browsers import hush_data_root

    return os.path.join(hush_data_root(), "usage_daily.json")


class UsageMeter:
    def __init__(
        self,
        *,
        token_limit: float | None = None,
        call_limit: float | None = None,
        daily_call_limit: float | None = None,
        daily_token_limit: float | None = None,
        price_in_per_m: float | None = None,
        price_out_per_m: float | None = None,
        ledger_path: str | None = None,
        today: Callable[[], str] | None = None,
    ) -> None:
        self.token_limit = token_limit
        self.call_limit = call_limit
        self.daily_call_limit = daily_call_limit
        self.daily_token_limit = daily_token_limit
        self.price_in = price_in_per_m
        self.price_out = price_out_per_m
        self.ledger_path = ledger_path
        self._today = today or (lambda: datetime.date.today().isoformat())
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0
        self._warned: set[str] = set()
        self._day = self._load_day()

    @classmethod
    def from_env(
        cls,
        *,
        max_tokens: int | None = None,
        max_calls: int | None = None,
        env: Mapping[str, str] | None = None,
        ledger_path: str | None = None,
    ) -> UsageMeter:
        values: Mapping[str, str] = os.environ if env is None else env
        return cls(
            token_limit=(
                _number(str(max_tokens))
                if max_tokens is not None and not isinstance(max_tokens, bool) and max_tokens > 0
                else _number(values.get("HUSH_TOKEN_LIMIT"))
            ),
            call_limit=(
                _number(str(max_calls))
                if max_calls is not None and not isinstance(max_calls, bool) and max_calls > 0
                else _number(values.get("HUSH_CALL_LIMIT"))
            ),
            daily_call_limit=_number(values.get("HUSH_DAILY_CALL_LIMIT")),
            daily_token_limit=_number(values.get("HUSH_DAILY_TOKEN_LIMIT")),
            price_in_per_m=_number(values.get("HUSH_PRICE_IN_PER_M")),
            price_out_per_m=_number(values.get("HUSH_PRICE_OUT_PER_M")),
            ledger_path=ledger_path,
        )

    # -- ledger ----------------------------------------------------------------------------------------------

    def _ledger_file(self) -> str:
        return self.ledger_path or default_ledger_path()

    def _load_all(self) -> dict[str, dict[str, int]]:
        try:
            with open(self._ledger_file(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}

    def _load_day(self) -> dict[str, int]:
        day = self._load_all().get(self._today(), {})
        return {k: int(day.get(k, 0) or 0) for k in ("calls", "prompt_tokens", "completion_tokens")}

    def _save_day(self) -> None:
        try:
            data = self._load_all()
            data[self._today()] = self._day
            for old in sorted(data)[:-KEEP_DAYS]:
                del data[old]
            path = self._ledger_file()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except OSError:
            pass  # the meter is a convenience; a read-only disk must not stop the run

    # -- counting --------------------------------------------------------------------------------------------

    def record(self, usage: Mapping[str, Any] | None) -> None:
        """Count one model call and its tokens (when the API reported them)."""
        prompt = completion = 0
        if isinstance(usage, Mapping):
            prompt = max(0, int(usage.get("prompt_tokens") or 0))
            completion = max(0, int(usage.get("completion_tokens") or 0))
        self.calls += 1
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self._day["calls"] += 1
        self._day["prompt_tokens"] += prompt
        self._day["completion_tokens"] += completion
        self._save_day()

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cost(self) -> float | None:
        if self.price_in is None and self.price_out is None:
            return None
        return (self.prompt_tokens * (self.price_in or 0.0) + self.completion_tokens * (self.price_out or 0.0)) / 1e6

    def snapshot(self) -> dict[str, Any]:
        """What the overlay window shows (see ``overlay_logic.usage_summary``)."""
        snap: dict[str, Any] = {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "calls": self.calls,
        }
        if self.token_limit:
            snap["token_limit"] = self.token_limit
        cost = self.cost
        if cost is not None:
            snap["cost"] = round(cost, 4)
        return snap

    def _checks(self) -> list[tuple[str, str, float, float]]:
        """(key, description, used, limit) for every limit that is set."""
        day_tokens = self._day["prompt_tokens"] + self._day["completion_tokens"]
        rows = [
            ("tokens", "token limit for this run", self.tokens, self.token_limit),
            ("calls", "model-call limit for this run", self.calls, self.call_limit),
            ("daily_calls", "daily model-call limit", self._day["calls"], self.daily_call_limit),
            ("daily_tokens", "daily token limit", day_tokens, self.daily_token_limit),
        ]
        return [(k, d, float(u), float(lim)) for k, d, u, lim in rows if lim and lim > 0]

    def exceeded(self) -> str | None:
        """A plain sentence if a limit has been reached, else None."""
        for _key, text, used, limit in self._checks():
            if used >= limit:
                return f"The {text} was reached ({int(used)} of {int(limit)})."
        return None

    def warning(self) -> str | None:
        """A one-time heads-up when a limit passes 80% (None otherwise)."""
        for key, text, used, limit in self._checks():
            if used < limit and used >= WARN_AT * limit and key not in self._warned:
                self._warned.add(key)
                return f"Heads-up: {int(100 * used / limit)}% of the {text} is used ({int(used)} of {int(limit)})."
        return None

    def summary(self) -> str:
        """One line for the end of a run."""
        parts = [f"{self.tokens:,} tokens", f"{self.calls} model calls"]
        cost = self.cost
        if cost is not None:
            parts.append(f"about {cost:.4f} at your prices")
        day_tokens = self._day["prompt_tokens"] + self._day["completion_tokens"]
        parts.append(f"today: {self._day['calls']} calls, {day_tokens:,} tokens")
        return "Model usage: " + ", ".join(parts)
