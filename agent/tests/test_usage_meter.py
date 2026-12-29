"""Usage meter: counting, daily ledger, caps that stop a run, and no invented prices."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from google.genai import types

from core.checkpoint import RunState
from core.constants import EXIT_BUDGET, EXIT_OK
from core.loop import run_loop
from core.overlay_logic import usage_summary
from core.types import RunContext
from core.usage_meter import UsageMeter


def meter(tmp_path: Path, **kw: Any) -> UsageMeter:
    return UsageMeter(ledger_path=str(tmp_path / "usage.json"), today=lambda: "2026-12-17", **kw)


def test_counts_calls_and_tokens_even_when_usage_is_missing(tmp_path: Path) -> None:
    m = meter(tmp_path)
    m.record({"prompt_tokens": 1000, "completion_tokens": 200})
    m.record(None)
    assert (m.calls, m.tokens) == (2, 1200)
    snap = m.snapshot()
    assert snap["calls"] == 2 and "cost" not in snap and "token_limit" not in snap


def test_no_cost_unless_you_give_prices(tmp_path: Path) -> None:
    m = meter(tmp_path, price_in_per_m=0.5, price_out_per_m=2.0)
    m.record({"prompt_tokens": 1_000_000, "completion_tokens": 500_000})
    assert m.cost == 1.5 and m.snapshot()["cost"] == 1.5
    assert "about 1.5000" in m.summary()
    assert "about" not in meter(tmp_path / "x").summary()


def test_run_limits_warn_at_80_percent_once_then_stop(tmp_path: Path) -> None:
    m = meter(tmp_path, call_limit=10)
    for _ in range(7):
        m.record(None)
    assert m.warning() is None and m.exceeded() is None
    m.record(None)  # 8 of 10
    assert "80%" in (m.warning() or "")
    assert m.warning() is None  # only once
    m.record(None)
    assert m.exceeded() is None
    m.record(None)
    assert "model-call limit" in (m.exceeded() or "")


def test_token_limit_and_overlay_chip(tmp_path: Path) -> None:
    m = meter(tmp_path, token_limit=1000)
    m.record({"prompt_tokens": 600, "completion_tokens": 100})
    assert "70% of limit" in usage_summary(m.snapshot())
    m.record({"prompt_tokens": 300, "completion_tokens": 0})
    assert m.exceeded() and "token limit" in m.exceeded()  # type: ignore[operator]


def test_daily_total_survives_across_runs_and_old_days_are_dropped(tmp_path: Path) -> None:
    ledger = tmp_path / "usage.json"
    ledger.write_text(json.dumps({f"2026-12-0{d}": {"calls": 1} for d in range(1, 9)} | {"2026-12-17": {"calls": 5}}))
    m = meter(tmp_path, daily_call_limit=6)
    assert m.exceeded() is None
    m.record(None)
    assert "daily model-call limit" in (m.exceeded() or "")
    saved = json.loads(ledger.read_text())
    assert saved["2026-12-17"]["calls"] == 6 and len(saved) == 7
    assert meter(tmp_path)._day["calls"] == 6  # the next run starts from today's total


def test_a_broken_or_read_only_ledger_never_stops_the_run(tmp_path: Path) -> None:
    (tmp_path / "usage.json").write_text("{not json")
    m = meter(tmp_path)
    m.record(None)
    assert m.calls == 1
    blocked = UsageMeter(ledger_path=str(tmp_path / "usage.json" / "no" / "way"))
    blocked.record(None)
    assert blocked.calls == 1


def test_settings_from_flags_and_environment(tmp_path: Path) -> None:
    env = {
        "HUSH_TOKEN_LIMIT": "5000",
        "HUSH_DAILY_CALL_LIMIT": "100",
        "HUSH_PRICE_IN_PER_M": "bad",
        "HUSH_CALL_LIMIT": "0",
    }
    m = UsageMeter.from_env(env=env, ledger_path=str(tmp_path / "u.json"))
    assert (m.token_limit, m.daily_call_limit, m.call_limit, m.price_in) == (5000, 100, None, None)
    flagged = UsageMeter.from_env(max_tokens=77, max_calls=3, env=env, ledger_path=str(tmp_path / "u.json"))
    assert (flagged.token_limit, flagged.call_limit) == (77, 3)
    bad_flags = UsageMeter.from_env(max_tokens=-5, max_calls=0, env=env, ledger_path=str(tmp_path / "u.json"))
    assert (bad_flags.token_limit, bad_flags.call_limit) == (5000, None)
    direct = meter(tmp_path, call_limit=-1, token_limit=-10)
    assert direct.exceeded() is None and direct.warning() is None


class UsageModel:
    """Answers with a harmless tool call each turn (never finishing) and reports usage."""

    def __init__(self) -> None:
        self.last_usage: dict[str, int] | None = None
        self.calls = 0

    def generate(self, contents: Any) -> Any:
        self.calls += 1
        self.last_usage = {"prompt_tokens": 100, "completion_tokens": 10}
        return types.Content(role="model", parts=[types.Part.from_text(text="thinking")])


def make_ctx(tmp_path: Path, usage: UsageMeter | None) -> RunContext:
    (tmp_path / "project").mkdir()
    (tmp_path / "run").mkdir()
    kill = MagicMock()
    kill.is_set.return_value = False
    return RunContext(
        run_id="r",
        run_dir=str(tmp_path / "run"),
        project_dir=str(tmp_path / "project"),
        mode="real",
        audit=MagicMock(),
        kill=kill,
        breaker=MagicMock(observe=MagicMock(return_value=None)),
        notifier=MagicMock(),
        switcher=None,
        state=RunState(run_id="r", idea="x"),
        max_steps=50,
        usage=usage,
    )


def test_the_loop_stops_cleanly_when_the_call_cap_is_reached(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path, meter(tmp_path, call_limit=5))
    model = UsageModel()
    assert run_loop(ctx, MagicMock(funcs=lambda: {}), {}, model, "go") == EXIT_BUDGET
    assert model.calls == 5
    events = [c.args[0] for c in ctx.audit.log.call_args_list]
    assert "budget_exceeded" in events and "budget_warning" in events


def test_the_loop_publishes_usage_to_the_overlay(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path, meter(tmp_path, call_limit=2))
    ctx.status = MagicMock()
    run_loop(ctx, MagicMock(funcs=lambda: {}), {}, UsageModel(), "go")
    assert ctx.status.set_usage.call_args.args[0]["calls"] == 2


def test_without_a_meter_nothing_changes(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path, None)
    ctx.max_steps = 2
    assert run_loop(ctx, MagicMock(funcs=lambda: {}), {}, UsageModel(), "go") != EXIT_BUDGET
    assert EXIT_OK == 0
