"""Regression tests for real-run findings on branch fix-real-run-findings (all mocked or fixture subprocess)."""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest


def test_paste_text_logs_sent_len_and_verification_without_leaking_text(tmp_path) -> None:
    """paste_text/paste_any record sent_len, clipboard_len, and verified in audit.jsonl without leaking text."""
    from core.audit import AuditLog
    from core.checkpoint import RunState
    from core.constants import EXIT_OK
    from core.desktop_tools import DesktopTools
    from core.loop import run_loop
    from core.loopbreaker import LoopBreaker
    from core.types import RunContext

    secret_body = "Prompt payload " + ("X" * 840) + " AIza" + "SyFakeUnitSecret1"
    assert len(secret_body) == 877

    clipboard_store = {"text": ""}

    class FakeClip:
        def copy(self, s: str) -> None:
            clipboard_store["text"] = s

        def paste(self) -> str:
            return clipboard_store["text"]

    fake_pya = MagicMock()
    dt = DesktopTools(pyautogui=fake_pya, pyperclip=FakeClip(), sleep=lambda _s: None)

    run_dir = tmp_path / "runs" / "20261209-180000"
    run_dir.mkdir(parents=True)
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir(parents=True)
    audit = AuditLog(str(run_dir), "20261209-180000", mode="real", log_text=False, genesis_seed="t1-seed")

    fc1 = MagicMock()
    fc1.name = "paste_text"
    fc1.args = {"text": secret_body, "press_enter": True}
    p1 = MagicMock(text=None, function_call=fc1)
    c1 = MagicMock(parts=[p1])
    resp1 = MagicMock(candidates=[MagicMock(finish_reason="STOP", content=c1)], usage_metadata=None)

    fc2 = MagicMock()
    fc2.name = "finish"
    fc2.args = {"summary": "done"}
    p2 = MagicMock(text=None, function_call=fc2)
    c2 = MagicMock(parts=[p2])
    resp2 = MagicMock(candidates=[MagicMock(finish_reason="STOP", content=c2)], usage_metadata=None)

    model = MagicMock()
    model.generate.side_effect = [resp1.candidates[0].content, resp2.candidates[0].content]
    kill = MagicMock()
    kill.is_set.return_value = False

    ctx = RunContext(
        run_id="20261209-180000",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="real",
        audit=audit,
        kill=kill,
        breaker=LoopBreaker(),
        notifier=MagicMock(),
        switcher=None,
        state=RunState(run_id="20261209-180000", idea="paste verify", step=0),
        max_steps=5,
        log_text=False,
    )
    registry = {
        "paste_text": dt.paste_text,
        "finish": lambda summary="": f"FINISHED: {summary}",
    }
    assert run_loop(ctx, dt, registry, model, "paste verify") == EXIT_OK

    raw_audit = (run_dir / "audit.jsonl").read_text(encoding="utf-8")
    assert "Prompt payload" not in raw_audit
    assert "FakeUnitSecret" not in raw_audit

    events = [json.loads(line) for line in raw_audit.splitlines() if line.strip()]
    tr = next(e for e in events if e["event"] == "tool_result" and e["fields"].get("tool") == "paste_text")
    assert tr["fields"]["sent_len"] == 877
    assert tr["fields"]["clipboard_len"] == 877
    assert tr["fields"]["verified"] is True

    # Verify truncated clipboard mismatch is flagged loudly
    class TruncClip:
        def copy(self, s: str) -> None:
            pass

        def paste(self) -> str:
            return "truncated"

    dt_bad = DesktopTools(pyautogui=MagicMock(), pyperclip=TruncClip(), sleep=lambda _s: None)
    bad_res = dt_bad.paste_text(secret_body)
    assert "Paste verification mismatch" in bad_res
    assert dt_bad.last_paste_meta == {
        "sent_len": 877,
        "clipboard_len": 9,
        "verified": False,
    }


def test_browser_send_prompt_verifies_landed_text_and_rejects_truncation(tmp_path) -> None:
    """BrowserDriver.send_prompt verifies landed prompt prefix/suffix/len and logs input_verified."""
    from core.audit import AuditLog
    from core.browser_driver import BrowserDriver

    payload = "START:" + ("Z" * 865) + ":END!!"
    assert len(payload) == 877

    run_dir = str(tmp_path / "run_bd")
    audit = AuditLog(run_dir, "bd-verify", mode="real", log_text=False)
    driver = BrowserDriver(audit=audit, enforce_escalation=False, sleep=lambda _s: None)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai/new",
            "prompt_box": ["div.prompt"],
            "send_button": ["button.send"],
            "reply_text": [],
            "login_indicators": [],
        }
    }

    filled: dict[str, str] = {"val": ""}
    send_clicks: list[int] = []

    class Box:
        def count(self) -> int:
            return 1

        @property
        def first(self) -> "Box":
            return self

        def is_visible(self, timeout: int = 0) -> bool:
            return True

        def is_enabled(self, timeout: int = 0) -> bool:
            return True

        def click(self) -> None:
            pass

        def fill(self, val: str) -> None:
            filled["val"] = val

        def input_value(self) -> str:
            return filled["val"]

    class SendBtn:
        def count(self) -> int:
            return 1

        @property
        def first(self) -> "SendBtn":
            return self

        def is_visible(self, timeout: int = 0) -> bool:
            return True

        def is_enabled(self, timeout: int = 0) -> bool:
            return True

        def click(self) -> None:
            send_clicks.append(1)

    page = MagicMock()
    page.locator.side_effect = lambda sel: Box() if sel == "div.prompt" else SendBtn()
    driver.navigate_app = MagicMock(return_value=page)

    msg = driver.send_prompt("claude", payload)
    assert "877 chars" in msg
    assert len(send_clicks) == 1

    # Now simulate truncation inside prompt_box before Send is clicked
    class TruncBox(Box):
        def input_value(self) -> str:
            return payload[:100]

    page_trunc = MagicMock()
    page_trunc.locator.side_effect = lambda sel: TruncBox() if sel == "div.prompt" else SendBtn()
    driver.navigate_app = MagicMock(return_value=page_trunc)

    with pytest.raises(RuntimeError, match="Prompt text verification failed"):
        driver.send_prompt("claude", payload)
    assert len(send_clicks) == 1  # Send must NOT be clicked on truncated prompt


def test_save_artifact_requires_wait_done_and_rejects_short_or_prompt_echo(tmp_path) -> None:
    """save_artifact & BrowserDriver.get_reply reject saving before wait_done, <120 chars, or prompt echoes."""
    from core.artifacts import load_artifact, save_artifact
    from core.audit import AuditLog
    from core.browser_driver import BrowserDriver
    from core.checkpoint import RunState
    from core.desktop_tools import DesktopTools
    from core.loopbreaker import LoopBreaker
    from core.tool_registry import build_registry
    from core.types import RunContext

    run_dir = tmp_path / "runs" / "20261209-181000"
    run_dir.mkdir(parents=True)
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir(parents=True)
    bootstrap_prompt = (
        "Please analyze the architecture requirements for our offline desktop kanban board application "
        "including persistence, offline-first sync, keyboard shortcuts, and unit tests. Respond in detail."
    )
    save_artifact(str(run_dir), "claude_bootstrap", bootstrap_prompt)

    clipboard_state = {"val": ""}

    class FakeClip:
        def copy(self, s: str) -> None:
            clipboard_state["val"] = s

        def paste(self) -> str:
            return clipboard_state["val"]

    dt = DesktopTools(pyautogui=MagicMock(), pyperclip=FakeClip(), sleep=lambda _s: None)
    audit = AuditLog(str(run_dir), "20261209-181000", mode="real", log_text=False)
    kill = MagicMock()
    kill.is_set.return_value = False
    ctx = RunContext(
        run_id="20261209-181000",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="real",
        audit=audit,
        kill=kill,
        breaker=LoopBreaker(),
        notifier=MagicMock(),
        switcher=None,
        state=RunState(run_id="20261209-181000", idea="test", step=0),
        max_steps=5,
    )
    reg = build_registry(ctx, dt)

    # 1. Paste prompt with Enter, then try to save 90 chars before calling wait -> rejected
    dt.paste_text("Generate a comprehensive deep research brief on offline kanban boards.", press_enter=True)
    clipboard_state["val"] = "X" * 90
    res_before_wait = reg["save_artifact"](name="research_prompt")
    assert res_before_wait.startswith("ERROR:")
    assert "wait" in res_before_wait.lower()
    assert load_artifact(str(run_dir), "research_prompt") is None

    # 2. After waiting, 90 chars is STILL rejected as too short (< 120 min)
    dt.wait(1)
    res_short = reg["save_artifact"](name="research_prompt")
    assert res_short.startswith("ERROR:")
    assert "90 chars" in res_short
    assert load_artifact(str(run_dir), "research_prompt") is None

    # 3. Saving the sent prompt echo (>= 120 chars!) is STILL rejected
    clipboard_state["val"] = bootstrap_prompt
    res_echo = reg["save_artifact"](name="research_prompt")
    assert res_echo.startswith("ERROR:")
    assert "echo" in res_echo.lower()
    assert load_artifact(str(run_dir), "research_prompt") is None

    # 4. Valid finished reply >= 120 chars and not an echo saves cleanly
    good_reply = "Research Goal: Design a local-first SQLite kanban board with deterministic state recovery. " * 2
    clipboard_state["val"] = good_reply
    res_ok = reg["save_artifact"](name="research_prompt")
    assert res_ok.startswith("Saved research_prompt")
    assert load_artifact(str(run_dir), "research_prompt") == good_reply

    # 5. BrowserDriver.get_reply enforces wait_done after send_prompt and rejects 90-char partial replies
    driver = BrowserDriver(audit=audit, enforce_escalation=False, sleep=lambda _s: None)
    driver.selectors = {
        "claude": {
            "url": "https://claude.ai/new",
            "prompt_box": ["div.prompt"],
            "send_button": [],
            "reply_text": ["div.reply"],
            "login_indicators": [],
            "stop_control": [],
        }
    }
    prompt_el = MagicMock()
    prompt_el.count.return_value = 1
    prompt_el.first = prompt_el
    prompt_el.is_visible.return_value = True
    prompt_el.is_enabled.return_value = True
    prompt_el.input_value.return_value = bootstrap_prompt

    reply_el = MagicMock()
    reply_el.count.return_value = 1
    reply_el.last = reply_el
    reply_el.is_visible.return_value = True
    reply_el.inner_text.return_value = "Partial 90 chars " + ("a" * 73)

    page = MagicMock()
    page.locator.side_effect = lambda sel: prompt_el if sel == "div.prompt" else reply_el
    driver.navigate_app = MagicMock(return_value=page)

    driver.send_prompt("claude", bootstrap_prompt)
    with pytest.raises(RuntimeError, match="browser_wait_done"):
        driver.get_reply("claude", str(run_dir), "research_report")

    driver._completed_wait["claude"] = True
    driver._awaiting_reply["claude"] = False
    with pytest.raises(RuntimeError, match="too short"):
        driver.get_reply("claude", str(run_dir), "research_report")


def test_loop_breaker_exempts_alternating_screenshot_wait_during_deep_research(tmp_path) -> None:
    """Alternating ['screenshot','wait'] polling during Deep Research must not trip loop_breaker at 4 steps."""
    from core.audit import AuditLog
    from core.checkpoint import RunState
    from core.constants import EXIT_OK
    from core.loop import run_loop
    from core.types import RunContext

    run_dir = tmp_path / "runs" / "20261209-182000"
    run_dir.mkdir(parents=True)
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir(parents=True)
    audit = AuditLog(str(run_dir), "20261209-182000", mode="real")

    def _call(name: str, args: dict[str, Any]) -> Any:
        fc = MagicMock()
        fc.name = name
        fc.args = args
        p = MagicMock(text=None, function_call=fc)
        return MagicMock(parts=[p])

    # 6 alternating screenshot <-> wait pairs (12 steps!) during Deep Research, then finish
    turns: list[Any] = []
    for _ in range(6):
        turns.append(_call("screenshot", {}))
        turns.append(_call("wait", {"seconds": 10}))
    turns.append(_call("finish", {"summary": "Deep Research completed smoothly"}))

    model = MagicMock()
    model.generate.side_effect = turns
    kill = MagicMock()
    kill.is_set.return_value = False
    notifier = MagicMock()
    notifier.ask_human = MagicMock()

    import io
    from PIL import Image
    from core.loopbreaker import LoopBreaker

    img = Image.new("RGB", (16, 16), color=(120, 120, 120))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    desktop = MagicMock()
    desktop.screenshot_png.return_value = buf.getvalue()
    breaker = LoopBreaker()

    browser = MagicMock()
    browser._active_mode = {"gemini": "deep research"}
    browser._awaiting_reply = {"gemini": True}

    ctx = RunContext(
        run_id="20261209-182000",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="real",
        audit=audit,
        kill=kill,
        breaker=breaker,
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="20261209-182000", idea="deep wait", phase="research", step=0),
        max_steps=20,
        browser=browser,
    )
    registry = {
        "wait": lambda seconds=10: f"Waited {seconds}s",
        "finish": lambda summary="": f"FINISHED: {summary}",
    }
    assert run_loop(ctx, desktop, registry, model, "Start deep research") == EXIT_OK
    notifier.ask_human.assert_not_called()

    # Outside long-wait stages, alternating action tools STILL trip loop_breaker at 4 steps
    ctx2 = RunContext(
        run_id="20261209-182001",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="demo",
        audit=audit,
        kill=kill,
        breaker=breaker,
        notifier=MagicMock(ask_human=MagicMock(return_value="Human replied: stop clicking")),
        switcher=None,
        state=RunState(run_id="20261209-182001", idea="stuck click", phase="done", step=0),
        max_steps=10,
    )
    model2 = MagicMock()
    model2.generate.side_effect = [
        _call("click", {"x": 10, "y": 10}),
        _call("paste_text", {"text": "abc"}),
        _call("click", {"x": 10, "y": 10}),
        _call("paste_text", {"text": "abc"}),
        _call("finish", {"summary": "done"}),
    ]
    reg2 = {
        "click": lambda x=0, y=0: "clicked",
        "paste_text": lambda text="": "pasted",
        "finish": lambda summary="": f"FINISHED: {summary}",
    }
    assert run_loop(ctx2, desktop, reg2, model2, "Stuck loop") == EXIT_OK
    ctx2.notifier.ask_human.assert_called_once()


def test_child_subprocesses_isolate_stdin_with_devnull(monkeypatch, tmp_path) -> None:
    """BrowserDriver, AntigravityDriver, and ShellTool spawn children with stdin=DEVNULL so panel stdin is never shared."""
    import subprocess
    from unittest.mock import patch

    from core.antigravity_driver import AntigravityDriver
    from core.browser_driver import BrowserDriver
    from core.shell_tool import ShellTool

    seen_stdin: list[tuple[str, Any]] = []

    def fake_popen(cmd: Any, **kwargs: Any) -> Any:
        seen_stdin.append((str(cmd[0] if isinstance(cmd, list) else cmd), kwargs.get("stdin")))
        proc = MagicMock()
        proc.pid = 9991
        proc.poll.return_value = 0
        proc.communicate.return_value = ("ok\n", "")
        return proc

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    # 1. ShellTool
    st = ShellTool(project_dir=str(tmp_path))
    assert st.run_cmd("git status").strip() == "ok"

    # 2. AntigravityDriver.open_workspace
    no_kill = MagicMock()
    no_kill.is_set.return_value = False
    ag = AntigravityDriver(
        MagicMock(kill=no_kill, clock=None),
        kill=no_kill,
        pyautogui=False,
        sleep=lambda _s: None,
        clock=None,
    )
    monkeypatch.setattr("core.antigravity_driver.find_antigravity_exe", lambda: "antigravity.exe")
    monkeypatch.setattr(ag, "_try_focus_target_window", lambda: False)
    ag.open_workspace(str(tmp_path))

    # 3. BrowserDriver.ensure_browser (mock playwright after Popen)
    bd = BrowserDriver(profile_dir=str(tmp_path / "chrome_prof"), sleep=lambda _s: None)
    monkeypatch.setattr("core.browser_driver.find_chrome_binary", lambda: "chrome.exe")
    fake_pw = MagicMock()
    with patch.dict("sys.modules", {"playwright": fake_pw, "playwright.sync_api": fake_pw}):
        bd.ensure_browser()

    assert seen_stdin == [
        ("git status", subprocess.DEVNULL),
        ("antigravity.exe", subprocess.DEVNULL),
        ("chrome.exe", subprocess.DEVNULL),
    ]
