"""Preflight: quick readiness check before a run takes over the desktop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from core import preflight
from core.readiness import FAIL, PASS, WARN, Check


def _collect(*checks: Check) -> Any:
    return lambda **_kw: list(checks)


def test_ok_when_only_optional_checks_warn(tmp_path: Path) -> None:
    res = preflight.run_preflight(
        project_dir=str(tmp_path),
        collect_fn=_collect(Check("api_key", "Key", PASS), Check("graphify", "Graphify", WARN, required=False)),
    )
    assert res.ok
    assert any(c.id == "disk" for c in res.checks)


def test_blocking_failures_are_listed_with_fixes() -> None:
    res = preflight.run_preflight(
        collect_fn=_collect(Check("api_key", "Gemini API key", FAIL, "Missing.", "Paste your key"))
    )
    lines: list[str] = []
    preflight.print_preflight(res, out=lines.append)
    text = "\n".join(lines)
    assert not res.ok
    assert "[FAIL] Gemini API key: Missing." in text and "fix: Paste your key" in text
    assert "Not ready: Gemini API key." in text


def test_disk_check_fails_when_almost_full(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Usage:
        free = 100 * 1024**2

    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _p: Usage())
    assert preflight._disk_check(str(tmp_path / "not" / "yet")).status == FAIL


def test_model_check_reports_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert preflight._model_check("m", None).status == FAIL


def test_model_check_uses_fallback_and_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    calls: list[str] = []

    class Models:
        def generate_content(self, model: str, contents: str) -> str:
            calls.append(model)
            if model == "main":
                raise RuntimeError("503 overloaded")
            return "OK"

    class Client:
        def __init__(self, **_kw: Any) -> None:
            self.models = Models()

    import google.genai as genai

    monkeypatch.setattr(genai, "Client", Client)
    check = preflight._model_check("main", "backup")
    assert calls == ["main", "backup"]
    assert check.status == WARN and "backup answered" in check.detail


def test_cli_preflight_flag(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from core.cli import main

    monkeypatch.setattr(
        preflight, "collect", lambda **_kw: [Check("api_key", "Gemini API key", FAIL, "Missing.", "Paste")]
    )
    monkeypatch.setattr(preflight, "_model_check", lambda *_a, **_k: Check("model", "Model", PASS, "ok"))
    monkeypatch.setattr(
        preflight,
        "run_preflight",
        lambda **kw: preflight.PreflightResult([Check("api_key", "Gemini API key", FAIL, "Missing.", "Paste")]),
    )
    assert main(["--preflight"]) == 1
    assert "HUSH PREFLIGHT" in capsys.readouterr().out


def test_missing_login_record_only_warns() -> None:
    from core.preflight import run_preflight
    from core.readiness import FAIL, WARN, Check

    def fake_collect(**_: object) -> list[Check]:
        return [Check("login", "Signed in to Claude and Gemini", FAIL, "Not done yet.", "Press the button.", "login")]

    result = run_preflight(collect_fn=fake_collect)
    assert result.ok
    assert result.checks[0].status == WARN


def test_readiness_collect_checks_openai_key_for_openai_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.readiness import collect

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-" + "test" * 8)
    checks = collect(provider="openai")
    key_check = next(c for c in checks if c.id == "api_key")
    assert key_check.title == "OpenAI API key"
    assert key_check.status == PASS

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    missing = next(c for c in collect(provider="openai") if c.id == "api_key")
    assert missing.title == "OpenAI API key"
    assert missing.status == FAIL


def test_run_preflight_and_cli_forward_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.cli import main

    seen: list[str | None] = []

    def fake_collect(**kw: Any) -> list[Check]:
        seen.append(kw.get("provider"))
        return [Check("api_key", "OpenAI API key", PASS)]

    assert preflight.run_preflight(provider="openai", collect_fn=fake_collect).ok
    assert seen == ["openai"]

    fwd: list[str | None] = []

    def fake_preflight(**kw: Any) -> preflight.PreflightResult:
        fwd.append(kw.get("provider"))
        return preflight.PreflightResult([Check("api_key", "OpenAI API key", PASS)])

    monkeypatch.setattr(preflight, "run_preflight", fake_preflight)
    assert main(["--preflight", "--provider", "openai"]) == 0
    assert fwd == ["openai"]
