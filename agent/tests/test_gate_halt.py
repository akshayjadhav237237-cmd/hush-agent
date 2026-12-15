"""Mocked unit tests verifying every ask_human() caller halts cleanly on DENIED/ABORTED."""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from google.genai import types

from core.antigravity_driver import AntigravityDriver
from core.artifacts import save_artifact
from core.browser_driver import BrowserDriver
from core.checkpoint import RunState
from core.constants import EXIT_HUMAN_TIMEOUT, EXIT_KILL
from core.desktop_tools import request_escalation_approval
from core.graph_tools import GraphTools
from core.loop import run_loop
from core.loopbreaker import LoopBreaker
from core.model_client import ModelUnavailable
from core.notify import (
    HumanGateHalt,
    is_aborted_reply,
    is_denied_or_aborted,
    is_denied_reply,
    raise_if_denied_or_aborted,
)
from core.tool_registry import build_registry
from core.types import RunContext


def test_shared_denial_and_abort_helpers() -> None:
    """Shared ask_human reply classifiers distinguish DENIED, ABORTED, and normal replies."""
    assert is_denied_reply("DENIED: Human input timed out") is True
    assert is_aborted_reply("DENIED: Human input timed out") is False
    assert is_denied_or_aborted("DENIED: EOF") is True

    assert is_aborted_reply("ABORTED: kill switch triggered") is True
    assert is_denied_reply("ABORTED: kill switch triggered") is False
    assert is_denied_or_aborted("ABORTED: kill switch triggered") is True

    assert is_denied_or_aborted("Human replied: yes") is False
    assert raise_if_denied_or_aborted("Human replied: ok") == "Human replied: ok"

    with pytest.raises(HumanGateHalt) as exc_denied:
        raise_if_denied_or_aborted("DENIED: no stdin")
    assert exc_denied.value.aborted is False

    with pytest.raises(HumanGateHalt) as exc_aborted:
        raise_if_denied_or_aborted("ABORTED: kill switch")
    assert exc_aborted.value.aborted is True


def _make_ctx(tmp_path: Any, name: str, ask_return: str) -> RunContext:
    run_dir = str(tmp_path / name / "run")
    proj_dir = str(tmp_path / name / "proj")
    os.makedirs(run_dir, exist_ok=True)
    os.makedirs(proj_dir, exist_ok=True)
    notifier = MagicMock()
    notifier.ask_human.return_value = ask_return
    return RunContext(
        run_id="20261208-210000",
        run_dir=run_dir,
        project_dir=proj_dir,
        mode="real",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        breaker=LoopBreaker(),
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="20261208-210000", idea="Test halt"),
        max_steps=5,
    )


def _fake_desktop() -> MagicMock:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(0, 0, 0)).save(buf, format="PNG")
    desk = MagicMock()
    desk.kill = None
    desk.pyautogui = False
    desk.screenshot_png.return_value = buf.getvalue()
    return desk


@pytest.mark.parametrize(
    ("ask_reply", "expected_code"),
    [
        ("DENIED: Human input timed out after 600s.", EXIT_HUMAN_TIMEOUT),
        ("ABORTED: Kill switch triggered while waiting for human input.", EXIT_KILL),
    ],
)
def test_pass_through_and_wait_callers_halt_run_without_leaking_to_llm(
    tmp_path: Any,
    ask_reply: str,
    expected_code: int,
) -> None:
    """Every non-approval ask_human caller stops run cleanly with non-zero/EXIT_KILL and hides reply from LLM."""
    second_turn_reached = False

    def _run_tool_in_loop(
        ctx: RunContext, tool_name: str, args: dict[str, Any], extra_reg: dict[str, Any] | None = None
    ) -> tuple[int, list[Any]]:
        nonlocal second_turn_reached
        second_turn_reached = False
        seen_contents: list[Any] = []
        calls = [
            types.Content(role="model", parts=[types.Part.from_function_call(name=tool_name, args=args)]),
            types.Content(
                role="model", parts=[types.Part.from_function_call(name="finish", args={"summary": "should not reach"})]
            ),
        ]

        class _Model:
            def __init__(self) -> None:
                self.idx = 0

            def generate(self, contents: list[Any]) -> Any:
                seen_contents.append(list(contents))
                resp = calls[self.idx]
                self.idx += 1
                return resp

        desk = _fake_desktop()
        desk.funcs.return_value = {
            "open_app": lambda name: "ok",
            "open_url": lambda url: "ok",
            "focus_window": lambda title_contains: "ok",
            "paste_text": lambda text, press_enter=False: "ok",
            "press_keys": lambda keys: "ok",
            "click": lambda x, y: "ok",
            "scroll": lambda amount: "ok",
            "read_clipboard": lambda: "",
            "wait": lambda seconds: "ok",
        }
        reg = build_registry(ctx, desk)
        if extra_reg:
            reg.update(extra_reg)
        code = run_loop(ctx, desk, reg, _Model(), "start")
        return code, seen_contents

    # 1. Pass-through: notify_human
    ctx1 = _make_ctx(tmp_path, f"notify_{expected_code}", ask_reply)
    code1, seen1 = _run_tool_in_loop(ctx1, "notify_human", {"message": "Need help"})
    assert code1 == expected_code
    assert not second_turn_reached
    assert len(seen1) == 1

    # 2. Pass-through: report_limit (mins <= 0)
    ctx2 = _make_ctx(tmp_path, f"limit_{expected_code}", ask_reply)
    code2, _ = _run_tool_in_loop(ctx2, "report_limit", {"app": "claude", "minutes_until_reset": 0})
    assert code2 == expected_code

    # 3. Pass-through: browser_get_reply NEEDS_HUMAN
    ctx3 = _make_ctx(tmp_path, f"needs_human_{expected_code}", ask_reply)
    fake_br = MagicMock()
    fake_br.get_reply.side_effect = lambda app, rdir, name: (
        f"Retrieved '{name}'.",
        save_artifact(rdir, name, "NEEDS_HUMAN: choose backend"),
    )
    ctx3.browser = fake_br
    code3, _ = _run_tool_in_loop(ctx3, "browser_get_reply", {"app": "claude", "artifact_name": "research_prompt"})
    assert code3 == expected_code

    # 4. Pass-through: graph_update 2-round stall
    ctx4 = _make_ctx(tmp_path, f"graph_{expected_code}", ask_reply)
    report_path = os.path.join(ctx4.project_dir, "graphify-out", "GRAPH_REPORT.md")
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("report")
    import hashlib

    h = hashlib.sha256(b"report").hexdigest()
    ctx4.state.graph_last_hash = h
    ctx4.state.graph_stalls = 1
    gt = GraphTools(
        project_dir=ctx4.project_dir,
        run=lambda *a, **kw: MagicMock(returncode=0, stdout="ok", stderr=""),
        notifier=ctx4.notifier,
        audit=ctx4.audit,
        state=ctx4.state,
    )
    code4, _ = _run_tool_in_loop(ctx4, "graph_update", {}, extra_reg={"graph_update": gt.graph_update})
    assert code4 == expected_code

    # 5. Wait/confirm loop: BrowserDriver.wait_done timeout confirm
    ctx5 = _make_ctx(tmp_path, f"br_wait_{expected_code}", ask_reply)
    br = BrowserDriver(ask_human=ctx5.notifier.ask_human, sleep=lambda _dt: None, clock=lambda: 0.0, pyautogui=False)
    br.navigate_app = MagicMock(return_value=MagicMock())  # type: ignore[method-assign]
    br._latest_reply_state = MagicMock(return_value=("", 0))  # type: ignore[method-assign]
    ctx5.browser = br
    code5, _ = _run_tool_in_loop(ctx5, "browser_wait_done", {"app": "claude", "timeout_seconds": 0})
    assert code5 == expected_code

    # 6. Wait/confirm loop: AntigravityDriver.wait_completion timeout confirm
    ctx6 = _make_ctx(tmp_path, f"ag_wait_{expected_code}", ask_reply)
    ag_clock = [0.0]

    def _ag_sleep(dt: float) -> None:
        ag_clock[0] += max(dt, 1.0)

    ag = AntigravityDriver(
        _fake_desktop(),
        ask_human=ctx6.notifier.ask_human,
        kill=MagicMock(is_set=lambda: False),
        sleep=_ag_sleep,
        clock=lambda: ag_clock[0],
        pyautogui=False,
    )
    ctx6.antigravity = ag
    code6, _ = _run_tool_in_loop(ctx6, "antigravity_wait_done", {"timeout_seconds": 1})
    assert code6 == expected_code

    # 7. Pass-through: loop.py ModelUnavailable retry loop stops on 1st ask_human denial
    ctx7 = _make_ctx(tmp_path, f"model_retry_{expected_code}", ask_reply)

    class _DownModel:
        def generate(self, contents: list[Any]) -> Any:
            raise ModelUnavailable("temporary outage")

    code7 = run_loop(ctx7, _fake_desktop(), {}, _DownModel(), "start")
    assert code7 == expected_code
    assert ctx7.notifier.ask_human.call_count == 1

    # 8. Pass-through: loop.py screenshot & tool loop-breaker halts without forwarding DENIED/ABORTED
    ctx8 = _make_ctx(tmp_path, f"breaker_tool_{expected_code}", ask_reply)
    ctx8.breaker.auto_recoveries = 99  # automatic answers used up, so the person is asked
    ctx8.breaker.observe = MagicMock(return_value="stuck")  # type: ignore[method-assign]
    executed = False

    def _never_run(**_kw: Any) -> str:
        nonlocal executed
        executed = True
        return "ok"

    class _ToolModel:
        def generate(self, contents: list[Any]) -> Any:
            return types.Content(role="model", parts=[types.Part.from_function_call(name="wait", args={"seconds": 1})])

    code8 = run_loop(ctx8, _fake_desktop(), {"wait": _never_run}, _ToolModel(), "start")
    assert code8 == expected_code
    assert executed is False

    # Screenshot loop-breaker also halts before another model turn
    ctx9 = _make_ctx(tmp_path, f"breaker_shot_{expected_code}", ask_reply)
    ctx9.breaker.auto_recoveries = 99
    ctx9.breaker.observe = MagicMock(return_value="same screen")  # type: ignore[method-assign]
    gen_calls = 0

    class _ShotModel:
        def generate(self, contents: list[Any]) -> Any:
            nonlocal gen_calls
            gen_calls += 1
            return types.Content(role="model", parts=[types.Part.from_function_call(name="screenshot", args={})])

    code9 = run_loop(ctx9, _fake_desktop(), {}, _ShotModel(), "start")
    assert code9 == expected_code
    assert gen_calls == 1


def test_driver_login_and_focus_gates_halt_without_reloading_or_continuing(tmp_path: Any) -> None:
    """BrowserDriver.navigate_app, _locate_target_with_retry, and AntigravityDriver.focus_agent_input halt cleanly."""
    page = MagicMock()
    page.locator.return_value.first.is_visible.return_value = True
    br = BrowserDriver(
        ask_human=lambda _msg: "DENIED: timeout",
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    br.get_or_create_page = MagicMock(return_value=page)  # type: ignore[method-assign]

    with pytest.raises(HumanGateHalt) as exc_nav:
        br.navigate_app("claude")
    assert exc_nav.value.aborted is False
    page.reload.assert_not_called()

    br._resolve_target = MagicMock(return_value=None)  # type: ignore[method-assign]
    with pytest.raises(HumanGateHalt):
        br._locate_target_with_retry(page, ["button"], target_name="send button", app="claude")

    desk = _fake_desktop()
    desk.focus_window.return_value = "No window"
    ag = AntigravityDriver(
        desk,
        ask_human=lambda _msg: "ABORTED: kill switch",
        kill=MagicMock(is_set=lambda: False),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )
    with pytest.raises(HumanGateHalt) as exc_ag:
        ag.focus_agent_input()
    assert exc_ag.value.aborted is True
    desk.press_keys.assert_not_called()


def test_cli_closes_drivers_and_returns_nonzero_when_ask_human_denies_or_aborts(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cli.main closes browser and antigravity in finally when a non-approval gate halts the run."""
    from core.cli import main

    fake_runs = str(tmp_path / "runs")
    monkeypatch.setattr("core.cli.RUNS_DIR", fake_runs)
    monkeypatch.setattr("core.constants.RUNS_DIR", fake_runs)
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path / "project"))

    for ask_reply, expected_code in (
        ("DENIED: Human input timed out", EXIT_HUMAN_TIMEOUT),
        ("ABORTED: Kill switch triggered", EXIT_KILL),
    ):
        mock_browser = MagicMock()
        mock_ag = MagicMock()

        class _Notifier:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            def push(self, _msg: str) -> bool:
                return True

            def ask_human(self, _msg: str, reply: str = ask_reply) -> str:
                return reply

        class _NotifyModel:
            def generate(self, _contents: list[Any]) -> Any:
                return types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name="notify_human", args={"message": "help"})],
                )

        with (
            patch("core.dpi.make_dpi_aware", return_value="ok"),
            patch("core.notify.Notifier", _Notifier),
            patch("core.browser_driver.BrowserDriver", return_value=mock_browser),
            patch("core.antigravity_driver.AntigravityDriver", return_value=mock_ag),
        ):
            rc = main(
                ["Build app"],
                model_factory=lambda **kw: _NotifyModel(),
                desktop_factory=lambda **kw: _fake_desktop(),
            )

        assert rc == expected_code
        mock_browser.close.assert_called_once()
        mock_ag.close.assert_called_once()


def test_normal_reply_and_approval_gate_behavior_unchanged(tmp_path: Any) -> None:
    """Normal Human replied: text still flows through, and approval gate treats DENIED/ABORTED cleanly."""
    ctx = _make_ctx(tmp_path, "normal", "Human replied: use sqlite")
    reg = build_registry(ctx, _fake_desktop())
    assert reg["notify_human"]("Which DB?") == "Human replied: use sqlite"

    allowed_d, msg_d = request_escalation_approval(
        "Enter password", target="browser:claude", ask_human=lambda _m: "DENIED: timeout"
    )
    assert allowed_d is False
    assert msg_d is not None and "BLOCKED:" in msg_d

    allowed_a, msg_a = request_escalation_approval(
        "Enter password", target="browser:claude", ask_human=lambda _m: "ABORTED: kill switch"
    )
    assert allowed_a is False
    assert msg_a is not None and "kill switch triggered" in msg_a
