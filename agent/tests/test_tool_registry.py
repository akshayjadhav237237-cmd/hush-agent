"""Unit tests for tool registry construction and dispatching."""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from core.checkpoint import RunState
from core.tool_registry import (
    LIMIT_NOTED_MSG,
    NO_ARTIFACT_MSG,
    WAIT_OVER_MSG,
    build_registry,
)
from core.types import RunContext


class FakeDesktop:
    """Mock desktop implementing the Desktop protocol."""

    def __init__(self, clipboard: str = "initial clipboard content") -> None:
        self.clipboard = clipboard
        self.pasted: list[tuple[str, bool]] = []

    def funcs(self) -> dict[str, Any]:
        return {
            "open_app": lambda name: f"opened {name}",
            "open_url": lambda url: f"opened {url}",
            "focus_window": lambda title_contains: f"focused {title_contains}",
            "paste_text": lambda text, press_enter=False: f"pasted {text}",
            "press_keys": lambda keys: f"pressed {keys}",
            "click": lambda x, y: f"clicked {x},{y}",
            "scroll": lambda amount: f"scrolled {amount}",
            "read_clipboard": lambda: self.clipboard[:4000],
            "wait": lambda seconds: f"waited {seconds}",
            "screenshot": lambda: "should not be in registry",
            "finish": lambda summary: "should not be in registry",
        }

    def paste_any(self, text: str, press_enter: bool = False) -> str:
        self.pasted.append((text, press_enter))
        return f"pasted {len(text)} chars"

    def clipboard_full(self) -> str:
        return self.clipboard

    def screenshot_png(self) -> bytes:
        return b"\x89PNG\r\n\x1a\nfake"


@pytest.fixture
def run_context(tmp_path: Any) -> RunContext:
    run_dir = str(tmp_path / "run_01")
    os.makedirs(run_dir, exist_ok=True)
    project_dir = str(tmp_path / "project_01")
    os.makedirs(project_dir, exist_ok=True)

    state = RunState(run_id="20261022-120000", idea="Test app")
    audit = MagicMock()
    kill = MagicMock()
    kill.is_set.return_value = False
    breaker = MagicMock()
    notifier = MagicMock()
    notifier.ask_human.side_effect = lambda msg: f"Human says: ok to {msg}"

    return RunContext(
        run_id="20261022-120000",
        run_dir=run_dir,
        project_dir=project_dir,
        mode="real",
        audit=audit,
        kill=kill,
        breaker=breaker,
        notifier=notifier,
        switcher=None,
        state=state,
        max_steps=80,
    )


def test_registry_tool_counts_and_exclusions_no_switcher(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    reg = build_registry(run_context, desktop)

    assert "screenshot" not in reg
    assert "finish" not in reg
    assert "switch_account" not in reg
    # Expected tools:
    # 9 desktop + 1 run_cmd + 6 graph + 1 notify_human + 2 artifact + 1 report_limit = 20
    assert len(reg) == 20
    assert "run_cmd" in reg
    assert "graph_build" in reg
    assert "report_limit" in reg


def test_registry_with_switcher(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    switcher = MagicMock()
    run_context.switcher = switcher

    reg = build_registry(run_context, desktop)
    assert "switch_account" in reg
    assert len(reg) == 21


def test_save_artifact_pulls_full_clipboard(run_context: RunContext) -> None:
    desktop = FakeDesktop(clipboard="Report content that is long...")
    reg = build_registry(run_context, desktop)

    res = reg["save_artifact"](name="research_report")
    assert "Saved research_report" in res

    art_file = os.path.join(run_context.run_dir, "artifacts", "research_report.txt")
    assert os.path.exists(art_file)
    with open(art_file, "r", encoding="utf-8") as f:
        assert f.read() == "Report content that is long..."


def test_paste_artifact_success_and_missing(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    reg = build_registry(run_context, desktop)

    # Missing artifact
    assert reg["paste_artifact"](name="build_prompt_1") == NO_ARTIFACT_MSG

    # Save artifact first
    desktop.clipboard = "Antigravity build prompt"
    reg["save_artifact"](name="build_prompt_1")

    # Now paste it
    res = reg["paste_artifact"](name="build_prompt_1", press_enter=True)
    assert res == f"pasted {len('Antigravity build prompt')} chars"
    assert desktop.pasted[-1] == ("Antigravity build prompt", True)


def test_notify_human_delegates(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    reg = build_registry(run_context, desktop)

    out = reg["notify_human"](message="Please confirm delete")
    assert out == "Human says: ok to Please confirm delete"
    run_context.notifier.ask_human.assert_called_once_with("Please confirm delete")


def test_report_limit_with_switcher_ready(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    switcher = MagicMock()
    switcher.can_switch.return_value = (True, "Ready")
    run_context.switcher = switcher

    reg = build_registry(run_context, desktop)
    res = reg["report_limit"](app="claude", minutes_until_reset=15)
    assert res == LIMIT_NOTED_MSG
    run_context.audit.log.assert_called_with("limit", app="claude", minutes=15)


def test_report_limit_without_switcher_runs_wait(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    reg = build_registry(run_context, desktop)

    with patch("core.limits.wait_for_reset") as mock_wait:
        res = reg["report_limit"](app="claude", minutes_until_reset=10)
        assert res == WAIT_OVER_MSG
        mock_wait.assert_called_once()
        assert run_context.state.limit_waits == 1
        run_context.notifier.push.assert_called()


def test_report_limit_invalid_minutes_calls_ask_human(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    reg = build_registry(run_context, desktop)

    res = reg["report_limit"](app="gemini", minutes_until_reset=0)
    assert "Human says: ok to" in res
    run_context.notifier.ask_human.assert_called()


def test_switch_account_delegates_and_audits(run_context: RunContext) -> None:
    desktop = FakeDesktop()
    switcher = MagicMock()
    switcher.switch.return_value = "Switched to profile 2"
    run_context.switcher = switcher

    reg = build_registry(run_context, desktop)
    res = reg["switch_account"](app="claude")
    assert res == "Switched to profile 2"
    run_context.audit.log.assert_called_with("switch", app="claude")
    assert run_context.state.switches_used == 1


def test_registry_counts_match_tool_counts_all_four_modes(run_context: RunContext) -> None:
    """Verify callable registry counts match get_tool_counts across all 4 modes."""
    from core.tool_schema import LOOP_HANDLED_TOOL_NAMES, get_tool_counts

    desktop = FakeDesktop()
    fake_browser = MagicMock()
    fake_ag = MagicMock()
    fake_switcher = MagicMock()

    for sw, br in ((False, False), (True, False), (False, True), (True, True)):
        run_context.switcher = fake_switcher if sw else None
        run_context.browser = fake_browser if br else None
        run_context.antigravity = fake_ag if br else None
        reg = build_registry(run_context, desktop)
        counts = get_tool_counts(account_switch=sw, browser_enabled=br)
        assert len(reg) == counts["active_registry"]
        for excluded in LOOP_HANDLED_TOOL_NAMES:
            assert excluded not in reg


def test_browser_suppressed_tools_mask_sensitive_text_when_log_text_false(tmp_path: Any) -> None:
    """Verify browser_send_prompt and browser_get_reply mask previews when log_text=False (F7)."""
    import hashlib

    from core.audit import SUPPRESSED_TOOLS, AuditLog, verify_chain

    assert "browser_send_prompt" in SUPPRESSED_TOOLS
    assert "browser_get_reply" in SUPPRESSED_TOOLS

    run_dir = str(tmp_path / "suppressed_browser")
    audit = AuditLog(run_dir, run_id="r-sup", mode="real", log_text=False, genesis_seed="seed-f7")

    secret_prompt = "Confidential architectural prompt for private app"
    secret_preview = "Private reply preview content from Claude"

    e_call = audit.log("tool_call", tool="browser_send_prompt", args={"app": "claude", "prompt": secret_prompt})
    e_res = audit.log(
        "tool_result", tool="browser_get_reply", result=f"Retrieved 42 chars. Starts with: {secret_preview}"
    )

    assert e_call["fields"]["args"]["prompt"] == {
        "len": len(secret_prompt),
        "sha256": hashlib.sha256(secret_prompt.encode("utf-8")).hexdigest()[:12],
    }
    assert e_res["fields"]["result"] == {
        "len": len(f"Retrieved 42 chars. Starts with: {secret_preview}"),
        "sha256": hashlib.sha256(f"Retrieved 42 chars. Starts with: {secret_preview}".encode("utf-8")).hexdigest()[:12],
    }

    with open(audit.path, "r", encoding="utf-8") as f:
        raw = f.read()
    assert secret_prompt not in raw
    assert secret_preview not in raw

    ok, count, err = verify_chain(audit.path)
    assert ok is True and count == 2 and err is None


def test_browser_get_reply_redacts_secrets_in_preview_and_escalation(run_context: RunContext) -> None:
    """Verify _browser_get_reply scrubs secret tokens from both preview and NEEDS_HUMAN escalation."""
    from core.artifacts import save_artifact

    fake_secret = "sk" + "-proj-" + "FakeSecretToken_1234567890"
    fake_browser = MagicMock()
    fake_browser.get_reply.side_effect = lambda app, rdir, name: (
        f"Retrieved reply into '{name}'.",
        save_artifact(rdir, name, f"Here is key {fake_secret} for testing"),
    )
    run_context.browser = fake_browser
    reg = build_registry(run_context, FakeDesktop())

    out = reg["browser_get_reply"](app="claude", artifact_name="research_prompt")
    assert fake_secret not in out
    assert "[REDACTED]" in out

    # Also test NEEDS_HUMAN escalation path
    fake_browser.get_reply.side_effect = lambda app, rdir, name: (
        f"Retrieved reply into '{name}'.",
        save_artifact(rdir, name, f"NEEDS_HUMAN: provide token (not {fake_secret})"),
    )
    out_esc = reg["browser_get_reply"](app="claude", artifact_name="research_prompt")
    assert fake_secret not in out_esc
    asked_msg = run_context.notifier.ask_human.call_args[0][0]
    assert fake_secret not in asked_msg
    assert "[REDACTED]" in asked_msg


def test_verify_chain_supports_seeded_and_legacy_unseeded_logs(tmp_path: Any) -> None:
    """Verify verify_chain validates both new seeded runs and legacy unseeded runs."""
    import json

    from core.audit import GENESIS_HASH, INITIAL_PREV_HASH, AuditLog, verify_chain

    # 1. Seeded log verified without passing genesis_seed (via audit.seed sidecar)
    seeded_dir = str(tmp_path / "seeded")
    seeded = AuditLog(seeded_dir, run_id="r-seed", mode="real", genesis_seed="session-seed-xyz")
    e1 = seeded.log("run_start", idea="test")
    seeded.log("finish", summary="ok")
    assert e1["prev"] != INITIAL_PREV_HASH
    assert verify_chain(seeded.path) == (True, 2, None)
    assert verify_chain(seeded.path, genesis_seed="session-seed-xyz") == (True, 2, None)
    ok_bad, line_bad, _ = verify_chain(seeded.path, genesis_seed="wrong-seed")
    assert ok_bad is False and line_bad == 1

    # 2. Legacy unseeded log (no audit.seed, prev == GENESIS_HASH)
    legacy_dir = str(tmp_path / "legacy")
    legacy = AuditLog(legacy_dir, run_id="r-legacy", mode="demo")
    l1 = legacy.log("run_start", idea="legacy")
    legacy.log("finish", summary="ok")
    assert l1["prev"] == GENESIS_HASH
    assert not os.path.exists(os.path.join(legacy_dir, "audit.seed"))
    assert verify_chain(legacy.path) == (True, 2, None)

    # 3. Missing seed file on a seeded log fails verification
    os.remove(os.path.join(seeded_dir, "audit.seed"))
    ok_missing, line_missing, err_missing = verify_chain(seeded.path)
    assert ok_missing is False and line_missing == 1 and "Hash mismatch" in (err_missing or "")

    # 4. Tampered prev on legacy log fails verification
    with open(legacy.path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    row0 = json.loads(lines[0])
    row0["prev"] = "a" * 64
    lines[0] = json.dumps(row0) + "\n"
    with open(legacy.path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    ok_t, line_t, err_t = verify_chain(legacy.path)
    assert ok_t is False and line_t == 1 and "Hash mismatch" in (err_t or "")


def test_build_resume_message_supports_bootstrap_and_build_reports() -> None:
    """Verify build_resume_message handles claude_bootstrap, build_report_1..9, and browser flag."""
    from core.artifacts import build_resume_message

    msg_boot = build_resume_message("my app", ["claude_bootstrap"], state=None, browser=True)
    assert "claude_bootstrap" in msg_boot
    assert "research prompt" in msg_boot
    assert "browser_send_artifact" in msg_boot
    assert "antigravity_send_artifact" in msg_boot
    assert "paste_artifact" not in msg_boot

    msg_rep = build_resume_message(
        "my app",
        ["claude_bootstrap", "research_prompt", "research_report", "build_prompt_1", "build_report_1"],
        state=RunState(run_id="r1", idea="my app", step=10, phase="build"),
        browser=True,
    )
    assert "build_report_1" in msg_rep
    assert "build prompt 2 for Antigravity" in msg_rep
    assert "Current phase: build" in msg_rep
    assert "paste_artifact" not in msg_rep

    msg_non_browser = build_resume_message("my app", ["research_prompt"], state=None, browser=False)
    assert "Use paste_artifact instead of re-typing long text." in msg_non_browser
    assert "browser_send_artifact" not in msg_non_browser


def test_loop_phase_tracking_across_browser_antigravity_snapshot_tools(tmp_path: Any) -> None:
    """Verify loop.py updates RunState.phase accurately across real-workflow tools (F6)."""
    from google.genai import types

    from core.constants import EXIT_OK
    from core.loop import run_loop
    from core.loopbreaker import LoopBreaker

    phases_seen: list[str] = []

    def _record_and_return(label: str):
        def _fn(**kwargs: Any) -> str:
            return label

        return _fn

    turns = [
        types.Content(
            role="model",
            parts=[
                types.Part.from_function_call(
                    name="browser_send_artifact", args={"app": "claude", "artifact_name": "claude_bootstrap"}
                )
            ],
        ),
        types.Content(
            role="model",
            parts=[
                types.Part.from_function_call(
                    name="browser_select_mode", args={"app": "gemini", "mode": "Deep Research"}
                )
            ],
        ),
        types.Content(
            role="model",
            parts=[
                types.Part.from_function_call(
                    name="browser_send_artifact", args={"app": "claude", "artifact_name": "research_report"}
                )
            ],
        ),
        types.Content(role="model", parts=[types.Part.from_function_call(name="antigravity_open_workspace", args={})]),
        types.Content(role="model", parts=[types.Part.from_function_call(name="snapshot_project", args={"round": 1})]),
        types.Content(role="model", parts=[types.Part.from_function_call(name="finish", args={"summary": "All done"})]),
    ]

    state = RunState(run_id="phase-r", idea="test phases")

    class _Model:
        def __init__(self) -> None:
            self._turns = list(turns)

        def generate(self, contents: list[Any]) -> Any:
            phases_seen.append(state.phase)
            return self._turns.pop(0)

    run_dir = str(tmp_path / "phase_run")
    os.makedirs(run_dir, exist_ok=True)
    ctx = RunContext(
        run_id="phase-r",
        run_dir=run_dir,
        project_dir=str(tmp_path),
        mode="real",
        audit=MagicMock(),
        kill=MagicMock(is_set=lambda: False),
        breaker=LoopBreaker(),
        notifier=MagicMock(),
        switcher=None,
        state=state,
        max_steps=10,
    )
    registry = {
        "browser_send_artifact": _record_and_return("sent"),
        "browser_select_mode": _record_and_return("mode ok"),
        "antigravity_open_workspace": _record_and_return("opened"),
        "snapshot_project": _record_and_return("Saved build_report_1"),
    }

    code = run_loop(ctx, FakeDesktop(), registry, _Model(), "start")
    assert code == EXIT_OK
    assert state.phase == "done"
    # Before turn 0: research; after browser_send_artifact(claude_bootstrap): research;
    # after browser_select_mode(Deep Research): research;
    # after browser_send_artifact(research_report): plan;
    # after antigravity_open_workspace: build;
    # after snapshot_project: build.
    assert phases_seen == ["research", "research", "research", "plan", "build", "build"]
