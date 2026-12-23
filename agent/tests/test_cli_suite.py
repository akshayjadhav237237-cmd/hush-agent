"""Tests for CLI scheduling (--start-at, --quiet-hours) and webhook helpers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from core import cli
from core.constants import EXIT_ERROR, EXIT_KILL


def test_wait_for_schedule_noop_when_unset() -> None:
    args = SimpleNamespace(start_at=None, quiet_hours=None)
    assert cli._wait_for_schedule(args, kill=None) is None


def test_wait_for_schedule_invalid_input_returns_exit_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HUSH_START_AT", raising=False)
    monkeypatch.delenv("HUSH_QUIET_HOURS", raising=False)
    args = SimpleNamespace(start_at="not-a-time", quiet_hours=None)
    assert cli._wait_for_schedule(args, kill=None) == EXIT_ERROR


def test_wait_for_schedule_kill_returns_exit_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    from core import scheduler

    monkeypatch.setattr(
        scheduler,
        "wait_until_allowed",
        lambda **_kw: {"ok": False, "reason": "killed", "waited_s": 0.0},
    )
    args = SimpleNamespace(start_at="23:59", quiet_hours=None)
    assert cli._wait_for_schedule(args, kill=SimpleNamespace(is_killed=lambda: True)) == EXIT_KILL


def test_emit_run_webhook_calls_sender_and_never_raises(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from core import webhooks

    calls: list[dict[str, Any]] = []

    def fake_send(url: str, event: str, title: str, detail: str = "", **kw: Any) -> dict[str, Any]:
        calls.append({"url": url, "event": event, "title": title, "detail": detail, **kw})
        return {"ok": True, "status": 204, "error": None}

    monkeypatch.setattr(webhooks, "send_webhook", fake_send)
    monkeypatch.setenv("HUSH_WEBHOOK_SECRET", "s3cr3t-" + "runtime")
    args = SimpleNamespace(webhook_url="https://example.com/hook", webhook_format="discord")
    cli._emit_run_webhook(args, "run_start", "Started", "demo", meta={"mode": "demo"})
    assert len(calls) == 1
    assert calls[0]["fmt"] == "discord"
    assert calls[0]["signing_secret"] == "s3cr3t-runtime"

    # Failure prints warning, never leaks secret, never raises
    monkeypatch.setattr(webhooks, "send_webhook", lambda *_a, **_kw: {"ok": False, "status": None, "error": "timeout"})
    cli._emit_run_webhook(args, "run_finish", "Done", "demo")
    out = capsys.readouterr().out
    assert "Webhook notification failed" in out
    assert "s3cr3t-runtime" not in out
