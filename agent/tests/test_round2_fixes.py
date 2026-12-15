"""Regression tests for round-2 bug fixes (A2)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core import api_engine as ae
from core import cli
from core import loop as loop_module
from core import selftest as st
from core.audit import AuditLog, redact
from core.command_safety import check_command
from core.constants import EXIT_OK
from core.demo.world import RESEARCH_PROMPT, DemoWorld
from core.notify import Notifier
from core.run_report import build_report
from core.shell_tool import ShellTool

# Built at runtime so no secret-shaped literal sits in the source file.
FAKE_API_KEY = "AIza" + "SyRound2TestKey_0123456789abcdef"


def _create_link_or_junction(link_path: Path, target_dir: Path) -> None:
    """Create a directory symlink (POSIX) or NTFS junction (Windows, no admin needed)."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target_dir), str(link_path))
    else:
        os.symlink(str(target_dir), str(link_path))


# ---------------------------------------------------------------------------
# 1. command_safety.py
# ---------------------------------------------------------------------------


def test_single_segment_junction_or_symlink_outside_project_blocked(tmp_path: Path) -> None:
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    (project / "ok.txt").write_text("ok", encoding="utf-8")
    (outside / "secret.txt").write_text("nope", encoding="utf-8")
    link = project / "junc_out"
    _create_link_or_junction(link, outside)

    res_diff = check_command("git diff --no-index ok.txt junc_out", str(project))
    assert res_diff is not None and "escapes project directory" in res_diff

    res_type = check_command("type junc_out", str(project))
    assert res_type is not None and "escapes project directory" in res_type

    # Normal bare words and subcommands stay allowed.
    assert check_command("git status", str(project)) is None
    assert check_command("npm test", str(project)) is None
    assert check_command("echo hello", str(project)) is None
    assert check_command('git commit -m "msg"', str(project)) is None


@pytest.mark.parametrize("cmd", ["node /a", "type /a", "git show /a"])
def test_single_letter_slash_path_not_skipped_outside_dir(cmd: str, tmp_path: Path) -> None:
    res = check_command(cmd, str(tmp_path))
    assert res is not None and "escapes project directory" in res


def test_dir_windows_switches_still_allowed(tmp_path: Path) -> None:
    assert check_command("dir /b", str(tmp_path)) is None
    assert check_command("dir /s /w", str(tmp_path)) is None


def test_git_uppercase_C_allowed_inside_project_and_blocked_outside(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    assert check_command("git -C sub status", str(tmp_path)) is None

    res_abs = check_command(r"git -C C:\Windows status", str(tmp_path))
    assert res_abs is not None and "escapes project directory" in res_abs

    res_parent = check_command("git -C .. status", str(tmp_path))
    assert res_parent is not None and "parent directory traversal" in res_parent

    # Lowercase -c config override must stay blocked.
    res_lower = check_command("git -c core.editor=evil status", str(tmp_path))
    assert res_lower == "BLOCKED: contains disallowed pattern 'git -c'"


# ---------------------------------------------------------------------------
# 2. api_engine.py resolve_in_project()
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_rel",
    [
        "credentials.json",
        "sub/credentials.json",
        "secrets.yaml",
        "my_secrets.txt",
        "id_rsa.pub",
        "ok.txt:stream",
        "sub/ok.txt:$DATA",
        "CON",
        "con.txt",
        "NUL",
        "nul.log",
        "AUX",
        "PRN",
        "COM1",
        "com9.dat",
        "LPT1",
        "sub/lpt9.txt",
    ],
)
def test_resolve_in_project_blocks_sensitive_ads_and_devices(tmp_path: Path, bad_rel: str) -> None:
    assert ae.resolve_in_project(str(tmp_path), bad_rel) is None, bad_rel


def test_resolve_in_project_allows_benign_names(tmp_path: Path) -> None:
    for ok_rel in ("src/app.js", "environment.py", "console.js", "control.py", "null_check.py", "com10.txt"):
        assert ae.resolve_in_project(str(tmp_path), ok_rel) is not None, ok_rel


# ---------------------------------------------------------------------------
# 3. Demo [F2] hitbox mismatch
# ---------------------------------------------------------------------------


def test_demo_f2_button_rendered_hitbox_copies_reply(tmp_path: Path) -> None:
    from core.demo import screens

    boxes = screens.button_hitboxes()
    assert "[F2] Copy reply" in boxes
    x1, y1, x2, y2 = boxes["[F2] Copy reply"]
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

    world = DemoWorld(project_dir=str(tmp_path), sleep=lambda _s: None)
    world.open_app("claude")
    world.paste_text("initial idea")

    res = world.click(cx, cy)
    assert "copied reply to clipboard" in res
    assert world.read_clipboard() == RESEARCH_PROMPT

    # Clicking [F1] Run must not trigger copy.
    fx1, fy1, fx2, fy2 = boxes["[F1] Run"]
    assert "copied reply" not in world.click((fx1 + fx2) // 2, (fy1 + fy2) // 2)


# ---------------------------------------------------------------------------
# 4. --demo-answer must not answer system gates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "system_msg",
    [
        "Loop breaker alert: Screen static across 3 actions. How should I proceed?",
        "The agent seems stuck: repeating failures. How should I proceed?",
        "Model generation failed: 503 UNAVAILABLE. Press Enter to retry or advise.",
        "Non-retryable model error: 400 invalid argument",
    ],
)
def test_demo_answer_skips_system_gates(system_msg: str) -> None:
    asked: list[str] = []

    def fake_input() -> str:
        asked.append("stdin")
        return "stop"

    notifier = Notifier(
        topic=None,
        input_fn=fake_input,
        auto_answer="SQLite",
        pyautogui=False,
    )
    reply = notifier.ask_human(system_msg)
    assert reply == "Human replied: stop"
    assert asked == ["stdin"]


def test_demo_answer_still_answers_scripted_question() -> None:
    notifier = Notifier(
        topic=None,
        input_fn=lambda: (_ for _ in ()).throw(AssertionError("stdin must not be read")),
        auto_answer="SQLite",
        pyautogui=False,
    )
    assert notifier.ask_human("Claude needs a human decision: which storage backend?") == "Human replied: SQLite"


def test_cli_demo_answer_wires_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "RUNS_DIR", str(tmp_path / "runs"))
    captured: list[Notifier] = []
    orig_init = Notifier.__init__

    def spy_init(self: Notifier, *args: Any, **kwargs: Any) -> None:
        orig_init(self, *args, **kwargs)
        captured.append(self)

    monkeypatch.setattr(Notifier, "__init__", spy_init)
    fake_model = MagicMock()
    from google.genai import types

    fake_model.generate.return_value = types.Content(
        role="model",
        parts=[types.Part.from_function_call(name="finish", args={"summary": "ok"})],
    )
    assert cli.main(["--demo", "--demo-answer", "SQLite", "todo"], model_factory=lambda **kw: fake_model) == EXIT_OK
    assert captured
    assert captured[0].auto_answer_filter is not None
    assert captured[0].auto_answer_filter("Loop breaker alert: stuck") is False
    assert captured[0].auto_answer_filter("NEEDS_HUMAN: storage?") is True


# ---------------------------------------------------------------------------
# 5. --selftest model handles 503 on tool calls / vision as WARN + fallback
# ---------------------------------------------------------------------------


def test_selftest_model_503_on_tools_and_vision_warns_and_tries_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.genai import errors as genai_errors

    monkeypatch.setenv("GEMINI_API_KEY", FAKE_API_KEY)
    monkeypatch.setenv("GEMMA_MODEL", "primary-model")
    monkeypatch.setenv("GEMMA_FALLBACK_MODEL", "fallback-model")

    class _Overloaded503Client:
        def __init__(self, api_key: str) -> None:
            self.models = self

        def generate_content(self, *, model: str, contents: Any, config: Any = None) -> Any:
            if config is not None or isinstance(contents, list):
                raise genai_errors.ServerError(
                    503,
                    {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}},
                )
            return types.SimpleNamespace(text="OK")

    monkeypatch.setattr("google.genai.Client", _Overloaded503Client)
    results = st.check_model(sleep=lambda _s: None)
    by_name = {r.name: r for r in results}
    assert by_name["model tool calls"].status == st.WARN
    assert by_name["model tool calls"].status_code == 503
    assert by_name["model vision"].status == st.WARN
    assert by_name["model vision"].status_code == 503


def test_selftest_model_falls_back_on_tool_and_vision_503(monkeypatch: pytest.MonkeyPatch) -> None:
    from google.genai import errors as genai_errors

    monkeypatch.setenv("GEMINI_API_KEY", FAKE_API_KEY)
    monkeypatch.setenv("GEMMA_MODEL", "primary-model")
    monkeypatch.setenv("GEMMA_FALLBACK_MODEL", "fallback-model")

    calls: list[tuple[str, str]] = []

    class _FallbackClient:
        def __init__(self, api_key: str) -> None:
            self.models = self

        def generate_content(self, *, model: str, contents: Any, config: Any = None) -> Any:
            kind = "tools" if config is not None else ("vision" if isinstance(contents, list) else "text")
            calls.append((model, kind))
            if model == "primary-model" and kind in ("tools", "vision"):
                raise genai_errors.ServerError(
                    503,
                    {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}},
                )
            if kind == "tools":
                part = types.SimpleNamespace(function_call=types.SimpleNamespace(name="echo", args={"text": "hello"}))
                cand = types.SimpleNamespace(content=types.SimpleNamespace(parts=[part]))
                return types.SimpleNamespace(candidates=[cand], text="")
            return types.SimpleNamespace(text="red")

    monkeypatch.setattr("google.genai.Client", _FallbackClient)
    results = st.check_model(sleep=lambda _s: None)
    by_name = {r.name: r for r in results}
    assert by_name["model tool calls"].status == st.PASS
    assert by_name["model vision"].status == st.PASS
    assert ("fallback-model", "tools") in calls
    assert ("fallback-model", "vision") in calls


# ---------------------------------------------------------------------------
# 6. Reporting & Audit
# ---------------------------------------------------------------------------


def test_run_report_deduplicates_gate_pairs_and_includes_api_stages(tmp_path: Path) -> None:
    run = tmp_path / "20261214-010101"
    run.mkdir()
    entries = [
        ("tool_call", {"tool": "list_files", "args": {}}),
        ("tool_call", {"tool": "read_file", "args": {"path": "PLAN.md"}}),
        ("tool_call", {"tool": "write_file", "args": {"path": "app.py"}}),
        ("tool_call", {"tool": "run_cmd", "args": {"command": "python -m pytest"}}),
        ("gate", {"trigger": "loop_breaker", "reason": "stuck"}),
        ("gate", {"trigger": "human_notification", "reason": "Loop breaker alert: stuck"}),
        ("gate", {"trigger": "progress_guard", "action": "ask", "reason": "idle"}),
        ("gate", {"trigger": "human_notification", "reason": "The agent seems stuck: idle"}),
        ("gate", {"trigger": "progress_guard", "action": "abort", "reason": "no progress"}),
        ("gate", {"trigger": "human_notification", "reason": "Pick SQLite or Postgres?"}),
        ("finish", {"summary": "Built."}),
    ]
    with open(run / "audit.jsonl", "w", encoding="utf-8") as f:
        for i, (ev, fields) in enumerate(entries, 1):
            f.write(json.dumps({"seq": i, "t": float(i), "event": ev, "fields": fields}) + "\n")

    report = build_report(str(run), 0, idea="api todo")
    assert "Times Hush asked a human: 3" in report
    assert "Workflow stages reached: none yet" not in report
    assert "Build" in report
    assert "Inspect" in report


def test_loop_infer_phase_paste_text_and_sequence_alert_label() -> None:
    assert loop_module._infer_phase("paste_text", {"text": "Bootstrap prompt for research"}) == "research"
    assert loop_module._infer_phase("paste_text", {"text": "Create build prompt 1"}) == "plan"
    assert loop_module._infer_phase("paste_text", {"text": "Build round 1: scaffold app"}) == "build"
    assert loop_module._infer_phase("paste_text", {"text": "SQLite"}) is None

    # Alternating sequence that INCLUDES screenshot must not be labeled "non-screenshot".
    import io

    from google.genai import types
    from PIL import Image

    from core.checkpoint import RunState
    from core.types import RunContext

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="PNG")
    png = buf.getvalue()

    class _Desktop:
        def funcs(self) -> dict[str, Any]:
            return {}

        def screenshot_png(self) -> bytes:
            return png

    class _Model:
        def __init__(self, turns: list[Any]) -> None:
            self.turns = list(turns)

        def generate(self, _contents: Any) -> Any:
            return self.turns.pop(0)

    def tc(name: str) -> types.Content:
        return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args={})])

    audit = MagicMock()
    kill = MagicMock()
    kill.is_set.return_value = False
    breaker = MagicMock()
    breaker.observe.return_value = None
    notifier = MagicMock()
    notifier.ask_human.return_value = "continue"
    ctx = RunContext(
        run_id="r",
        run_dir=".",
        project_dir=".",
        mode="demo",
        audit=audit,
        kill=kill,
        breaker=breaker,
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="r", idea="x"),
        max_steps=10,
    )
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        ctx.run_dir = td
        ctx.project_dir = td
        model = _Model([tc("screenshot"), tc("scroll"), tc("screenshot"), tc("scroll"), tc("finish")])
        # Give finish a summary so it completes cleanly.
        model.turns[-1] = types.Content(
            role="model",
            parts=[types.Part.from_function_call(name="finish", args={"summary": "done"})],
        )
        assert loop_module.run_loop(ctx, _Desktop(), {"scroll": lambda: "ok"}, model, "go") == EXIT_OK
    gate_calls = [c for c in audit.log.call_args_list if c[0][0] == "gate" and c[1].get("trigger") == "loop_breaker"]
    assert gate_calls
    reason = gate_calls[0][1]["reason"]
    assert "non-screenshot" not in reason
    assert "screenshot" in reason


def test_audit_keeps_long_model_text_and_plan_while_redacting(tmp_path: Path) -> None:
    log = AuditLog(str(tmp_path), run_id="r", mode="api")
    pattern_sample = "AI" + "zaSyRound2TestSample_0123456789abcd"
    long_text = "Plan line " * 60 + pattern_sample
    e_model = log.log("model_text", text=long_text)
    assert len(e_model["fields"]["text"]) > 200
    assert pattern_sample not in e_model["fields"]["text"]
    assert "[REDACTED]" in e_model["fields"]["text"]

    e_plan = log.log("plan_only_complete", plan=long_text)
    assert len(e_plan["fields"]["plan"]) > 200
    assert pattern_sample not in e_plan["fields"]["plan"]
    assert "[REDACTED]" in e_plan["fields"]["plan"]

    # General fields stay capped at 200 chars.
    e_other = log.log("tool_result", tool="run_cmd", result="X" * 350)
    assert len(e_other["fields"]["result"]) == 200
    assert len(redact("Y" * 350)) == 200

    # Suppressed values redact known secret patterns before fingerprinting.
    log_hidden = AuditLog(str(tmp_path / "hidden"), run_id="r2", mode="real", log_text=False)
    e_hidden = log_hidden.log("tool_call", tool="paste_text", args={"text": pattern_sample})
    assert e_hidden["fields"]["args"]["text"]["sha256"] == hashlib.sha256(b"[REDACTED]").hexdigest()[:12]


# ---------------------------------------------------------------------------
# 7. export_replay.py --help
# ---------------------------------------------------------------------------


def test_export_replay_help_exits_zero() -> None:
    script = Path(__file__).resolve().parent.parent / "export_replay.py"
    for flag in ("--help", "-h"):
        proc = subprocess.run([sys.executable, str(script), flag], capture_output=True, text=True)
        assert proc.returncode == 0
        assert "usage" in proc.stdout.lower()


# ---------------------------------------------------------------------------
# 8. shell_tool.py resolves python via sys.executable
# ---------------------------------------------------------------------------


def test_shell_tool_resolves_python_to_sys_executable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda _cmd: r"C:\other\python.exe")
    seen: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(argv)
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="ok\n", stderr="")

    tool = ShellTool(str(tmp_path), run=fake_run)
    assert tool.run_cmd("python -m pytest") == "ok\n"
    assert seen and seen[0][0] == sys.executable
    assert seen[0][1:] == ["-m", "pytest"]


# ---------------------------------------------------------------------------
# 9. server /api/status exposes has_frame and has_report
# ---------------------------------------------------------------------------


def test_status_exposes_has_frame_and_has_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    import server.app as app_module
    import server.runner as runner_mod

    runs_dir = tmp_path / "runs"
    rid = "20261214-121212"
    run_dir = runs_dir / rid
    run_dir.mkdir(parents=True)
    monkeypatch.setattr(runner_mod, "RUNS_DIR", str(runs_dir))

    mgr = runner_mod.RunManager()
    mgr._run_id = rid
    monkeypatch.setattr(app_module, "manager", mgr)
    client = TestClient(app_module.app, base_url="http://localhost")

    st0 = client.get("/api/status").json()
    assert st0["has_frame"] is False
    assert st0["has_report"] is False

    (run_dir / "frames").mkdir()
    (run_dir / "frames" / "latest.png").write_bytes(b"\x89PNG")
    (run_dir / "REPORT.md").write_text("# Report\n", encoding="utf-8")

    st1 = client.get("/api/status").json()
    assert st1["has_frame"] is True
    assert st1["has_report"] is True
