"""Unit tests for BrowserDriver lifecycle, wait_done polling, and get_reply."""

import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from core.artifacts import load_artifact
from core.audit import AuditLog
from core.browser_driver import BrowserDriver


def _mock_driver_with_reply(reply_text: str, audit: Any = None) -> BrowserDriver:
    """Create a BrowserDriver whose mocked page returns reply_text."""
    driver = BrowserDriver(audit=audit)
    mock_loc = MagicMock()
    mock_loc.is_visible.return_value = True
    mock_loc.inner_text.return_value = reply_text
    mock_locator = MagicMock()
    mock_locator.last = mock_loc
    mock_page = MagicMock()
    mock_page.locator.return_value = mock_locator
    driver.navigate_app = MagicMock(return_value=mock_page)
    driver.selectors = {"claude": {"reply_text": ["div.reply"]}}
    return driver


def test_ensure_browser_terminates_proc_on_playwright_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Chrome process is terminated if playwright initialization fails (A-014)."""
    driver = BrowserDriver()
    mock_proc = MagicMock()
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: mock_proc)
    monkeypatch.setattr("core.browser_driver.find_chrome_binary", lambda: "mock_chrome.exe")
    monkeypatch.setattr("time.sleep", lambda _: None)

    with patch.dict("sys.modules", {"playwright.sync_api": None}):
        with pytest.raises(Exception):
            driver.ensure_browser()

    mock_proc.terminate.assert_called_once()
    assert driver._proc is None


def test_wait_done_respects_killswitch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify wait_done polling checks kill event and aborts promptly (A-011)."""

    class MockKill:
        def __init__(self) -> None:
            self.checks = 0

        def is_set(self) -> bool:
            self.checks += 1
            return self.checks >= 2

    kill = MockKill()
    driver = BrowserDriver(kill=kill)
    mock_page = MagicMock()
    driver.navigate_app = MagicMock(return_value=mock_page)
    driver.selectors = {"claude": {"stop_control": [], "reply_text": []}}
    monkeypatch.setattr("time.sleep", lambda _: None)

    res = driver.wait_done("claude", timeout_seconds=100)
    assert res is False
    assert kill.checks >= 2


def test_get_reply_returns_full_20000_chars_and_truncates_audit_log(tmp_path: Path) -> None:
    """Verify a 20,000-char reply is stored whole while audit log stores <= 200-char preview."""
    run_dir = str(tmp_path / "run_20k")
    audit = AuditLog(run_dir, run_id="run-20k", mode="real")
    recorded: list[tuple[str, dict[str, Any]]] = []
    orig_log = audit.log

    def spy_log(event: str, **fields: Any) -> dict[str, Any]:
        recorded.append((event, fields))
        return orig_log(event, **fields)

    audit.log = spy_log  # type: ignore[method-assign]

    long_reply = ("A" * 19950) + ("Z" * 50)
    assert len(long_reply) == 20000

    driver = _mock_driver_with_reply(long_reply, audit=audit)
    summary, save_result = driver.get_reply("claude", run_dir, "research_report")

    stored = load_artifact(run_dir, "research_report")
    assert stored == long_reply
    assert len(stored) == 20000
    assert "20000 characters" in summary
    assert "20000 chars" in save_result

    assert len(recorded) == 1
    event, fields = recorded[0]
    assert event == "browser_get_reply"
    assert fields["app"] == "claude"
    assert fields["artifact"] == "research_report"
    assert fields["chars"] == 20000
    assert len(fields["preview"]) <= 200
    assert fields["preview"] == "A" * 200


def test_get_reply_redacts_secret_only_in_audit_log(tmp_path: Path) -> None:
    """Verify fake secret in reply is redacted in audit log only, not in saved reply."""
    run_dir = str(tmp_path / "run_secret")
    audit = AuditLog(run_dir, run_id="run-secret", mode="real")
    entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    orig_log = audit.log

    def spy_log(event: str, **fields: Any) -> dict[str, Any]:
        entry = orig_log(event, **fields)
        entries.append((fields, entry))
        return entry

    audit.log = spy_log  # type: ignore[method-assign]

    fake_secret = "sk" + "-proj-" + "fakeTestToken_1234567890"
    reply_text = f"Token={fake_secret} " + ("B" * 300)

    driver = _mock_driver_with_reply(reply_text, audit=audit)
    summary, _ = driver.get_reply("claude", run_dir, "build_prompt_1")

    stored = load_artifact(run_dir, "build_prompt_1")
    assert stored == reply_text
    assert len(stored) == len(reply_text)
    assert fake_secret in stored
    assert "[REDACTED]" not in stored
    assert f"{len(reply_text)} characters" in summary

    assert len(entries) == 1
    raw_fields, entry = entries[0]
    assert len(raw_fields["preview"]) <= 200
    assert fake_secret not in raw_fields["preview"]
    assert "[REDACTED]" in raw_fields["preview"]

    audit_preview = entry["fields"]["preview"]
    assert len(audit_preview) <= 200
    assert fake_secret not in audit_preview
    assert "[REDACTED]" in audit_preview
