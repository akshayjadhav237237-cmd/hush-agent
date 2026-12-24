"""Focused tests for first-run readiness checks."""

from __future__ import annotations

import json
import time

from core import readiness


def test_python_check_passes_on_supported_and_fails_on_old():
    ok = readiness._python_check((3, 12, 3))
    assert ok.id == "python"
    assert ok.status == readiness.PASS
    assert "3.12.3" in ok.detail

    old = readiness._python_check((3, 9, 18))
    assert old.status == readiness.FAIL
    assert "3.9.18" in old.detail
    assert old.why
    assert old.fix
    assert old.command


def test_api_keys_present_returns_booleans_only(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    empty = readiness.api_keys_present({})
    assert empty == {"GEMINI_API_KEY": False, "OPENAI_API_KEY": False}
    assert all(type(v) is bool for v in empty.values())

    secret_val = "sk-super-secret-value-12345"
    present = readiness.api_keys_present({"GEMINI_API_KEY": secret_val})
    assert present == {"GEMINI_API_KEY": True, "OPENAI_API_KEY": False}
    assert all(type(v) is bool for v in present.values())
    assert secret_val not in repr(present)

    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-secret-999")
    both = readiness.api_keys_present({"GEMINI_API_KEY": secret_val})
    assert both == {"GEMINI_API_KEY": True, "OPENAI_API_KEY": True}
    assert "sk-env-secret-999" not in repr(both)


def test_collect_failing_checks_explain_what_why_and_fix(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    checks = readiness.collect({}, profile_dir=str(tmp_path), engine="desktop")
    by_id = {c.id: c for c in checks}
    assert {"python", "api_key", "playwright", "chrome", "login", "antigravity", "graphify", "desktop"} <= set(by_id)

    for cid in ("api_key", "login"):
        c = by_id[cid]
        assert c.status == readiness.FAIL
        assert c.detail
        assert c.why
        assert c.fix

    assert "Settings" in by_id["api_key"].fix
    assert by_id["api_key"].command


def test_collect_never_leaks_api_key_values(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    gem = "AIza" + "X" * 32
    oai = "sk-" + "Y" * 32

    checks = readiness.collect(
        {"GEMINI_API_KEY": gem, "OPENAI_API_KEY": oai},
        profile_dir=str(tmp_path),
        engine="desktop",
    )
    summary = readiness.summarize(checks, api_keys=readiness.api_keys_present({"GEMINI_API_KEY": gem, "OPENAI_API_KEY": oai}))
    serialized = json.dumps(summary)
    assert gem not in serialized
    assert oai not in serialized
    assert summary["api_keys"] == {"GEMINI_API_KEY": True, "OPENAI_API_KEY": True}


def test_api_engine_requires_only_gemini_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    missing = readiness.summarize(readiness.collect({}, profile_dir=str(tmp_path), engine="api"))
    assert missing["ready"] is False
    assert missing["total"] == 1
    assert missing["missing"] == ["Gemini API key"]

    ready = readiness.summarize(readiness.collect({"GEMINI_API_KEY": "k"}, profile_dir=str(tmp_path), engine="api"))
    assert ready["ready"] is True
    assert ready["passed"] == 1
    assert ready["total"] == 1


def test_login_check_states(tmp_path):
    missing = readiness._login_check(str(tmp_path))
    assert missing.status == readiness.FAIL
    assert missing.why and missing.fix

    readiness.record_login(str(tmp_path), source="manual")
    fresh = readiness._login_check(str(tmp_path))
    assert fresh.status == readiness.PASS

    marker = tmp_path / "hush-login.json"
    marker.write_text(json.dumps({"time": time.time() - 45 * 86400, "source": "manual"}), encoding="utf-8")
    stale = readiness._login_check(str(tmp_path))
    assert stale.status == readiness.WARN
    assert stale.why and stale.fix

    readiness.record_login(str(tmp_path), source="import", source_profile="Default")
    imported = readiness._login_check(str(tmp_path))
    assert imported.status == readiness.PASS
    assert "Default" in imported.detail
