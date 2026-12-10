"""The agent loop must terminate when the model idles, keeps failing, or stalls."""

import os
from itertools import count
from typing import Any
from unittest.mock import MagicMock

import pytest
from google.genai import types

from core.checkpoint import RunState
from core.constants import EXIT_OK, EXIT_STUCK
from core.loop import run_loop
from core.types import RunContext


class Desktop:
    def funcs(self) -> dict[str, Any]:
        return {}

    def screenshot_png(self) -> bytes:
        return b""


class Model:
    """Returns the next scripted turn; repeats the last one forever (a stuck model)."""

    def __init__(self, turns: list[types.Content]):
        self.turns, self.calls = turns, 0

    def generate(self, contents: list[Any]) -> types.Content:
        turn = self.turns[min(self.calls, len(self.turns) - 1)]
        self.calls += 1
        return turn


def text_turn() -> types.Content:
    return types.Content(role="model", parts=[types.Part.from_text(text="I am thinking about it.")])


def call_turn(name: str, **args: Any) -> types.Content:
    return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])


@pytest.fixture()
def ctx(tmp_path):
    run_dir, project = tmp_path / "run", tmp_path / "project"
    os.makedirs(run_dir)
    os.makedirs(project)
    kill = MagicMock()
    kill.is_set.return_value = False
    breaker = MagicMock()
    breaker.observe.return_value = None
    notifier = MagicMock()
    notifier.ask_human.return_value = "keep going"
    return RunContext(
        run_id="r",
        run_dir=str(run_dir),
        project_dir=str(project),
        mode="real",
        audit=MagicMock(),
        kill=kill,
        breaker=breaker,
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="r", idea="x"),
        max_steps=200,
    )


def test_model_that_never_acts_is_stopped_long_before_the_step_budget(ctx):
    model = Model([text_turn()])
    code = run_loop(ctx, Desktop(), {}, model, "go")
    assert code == EXIT_STUCK
    assert model.calls < 20, "must stop after a handful of idle turns, not after all 200 steps"
    assert ctx.notifier.ask_human.call_count == 3  # asked for help three times first
    assert any(c.args[0] == "stuck" for c in ctx.audit.log.call_args_list)


def test_a_tool_that_keeps_failing_triggers_help_then_stop(ctx):
    registry = {"click": MagicMock(side_effect=ValueError("no such element"))}
    ticker = count()
    model = Model([call_turn("click", x=next(ticker)) for _ in range(40)])
    code = run_loop(ctx, Desktop(), registry, model, "go")
    assert code == EXIT_STUCK
    assert ctx.notifier.ask_human.called


def test_human_denial_ends_the_run_cleanly(ctx):
    from core.constants import EXIT_HUMAN_TIMEOUT

    ctx.notifier.ask_human.return_value = "DENIED: timed out"
    code = run_loop(ctx, Desktop(), {}, Model([text_turn()]), "go")
    assert code in (EXIT_HUMAN_TIMEOUT, 3)  # clean halt, not an endless loop


def test_normal_progress_is_not_interrupted(ctx):
    registry = {"wait": MagicMock(return_value="Waited 1s")}
    model = Model([call_turn("wait", seconds=1), call_turn("finish", summary="done")])
    assert run_loop(ctx, Desktop(), registry, model, "go") == EXIT_OK
    assert not ctx.notifier.ask_human.called
