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
