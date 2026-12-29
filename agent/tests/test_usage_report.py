"""Tests for core.usage_report and GET /api/usage."""

from __future__ import annotations

import datetime
import importlib
import json
from pathlib import Path

import pytest

from core import usage_report


def _write_ledger(path: Path, data: object) -> str:
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_missing_ledger_returns_zero_filled_window(tmp_path: Path) -> None:
    report = usage_report.build_usage_report(
        ledger_path=str(tmp_path / "missing.json"),
        env={},
        today=datetime.date(2026, 12, 29),
    )
    assert len(report["days"]) == 7
    assert report["days"][0]["date"] == "2026-12-23"
    assert report["days"][-1]["date"] == "2026-12-29"
    assert report["today"]["calls"] == 0
    assert report["today"]["tokens"] == 0
    assert report["today"]["status"] == "ok"
    assert report["today"]["call_pct"] is None
    assert report["today"]["token_pct"] is None
    assert report["estimated_cost_today"] is None
    assert report["totals"] == {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "tokens": 0}


def test_corrupt_ledger_and_bad_rows_fail_safely(tmp_path: Path) -> None:
    bad_file = tmp_path / "corrupt.json"
    bad_file.write_text("{not-json", encoding="utf-8")
    report = usage_report.build_usage_report(
        ledger_path=str(bad_file),
        env={},
        today=datetime.date(2026, 12, 29),
    )
    assert report["totals"]["calls"] == 0

    mixed = _write_ledger(
        tmp_path / "mixed.json",
        {
            "2026-12-29": {"calls": -4, "prompt_tokens": "nan", "completion_tokens": True},
            "2026-12-28": "not-a-dict",
            "2026-12-27": {"calls": 3, "prompt_tokens": 100, "completion_tokens": 50},
        },
    )
    rep2 = usage_report.build_usage_report(
        ledger_path=mixed,
        env={
            "HUSH_DAILY_CALL_LIMIT": "nan",
            "HUSH_DAILY_TOKEN_LIMIT": "-50",
            "HUSH_CALL_LIMIT": "inf",
            "HUSH_TOKEN_LIMIT": "0",
            "HUSH_PRICE_IN_PER_M": "bad",
        },
        today=datetime.date(2026, 12, 29),
    )
    assert rep2["today"]["calls"] == 0
    assert rep2["today"]["tokens"] == 0
    assert rep2["today"]["call_limit"] is None
    assert rep2["today"]["token_limit"] is None
    assert rep2["run_limits"] == {"calls": None, "tokens": None}
    assert rep2["estimated_cost_today"] is None
    assert rep2["totals"] == {"calls": 3, "prompt_tokens": 100, "completion_tokens": 50, "tokens": 150}


def test_status_thresholds_and_optional_cost(tmp_path: Path) -> None:
    ledger = _write_ledger(
        tmp_path / "u.json",
        {"2026-12-29": {"calls": 8, "prompt_tokens": 400_000, "completion_tokens": 100_000}},
    )
    warn = usage_report.build_usage_report(
        ledger_path=ledger,
        env={
            "HUSH_DAILY_CALL_LIMIT": "10",
            "HUSH_DAILY_TOKEN_LIMIT": "1000000",
            "HUSH_PRICE_IN_PER_M": "1.0",
            "HUSH_PRICE_OUT_PER_M": "2.0",
        },
        today=datetime.date(2026, 12, 29),
    )
    assert warn["today"]["status"] == "warn"
    assert warn["today"]["call_pct"] == 80.0
    assert warn["today"]["token_pct"] == 50.0
    assert warn["estimated_cost_today"] == 0.6

    exceeded = usage_report.build_usage_report(
        ledger_path=ledger,
        env={"HUSH_DAILY_CALL_LIMIT": "8", "HUSH_DAILY_TOKEN_LIMIT": "200000"},
        today=datetime.date(2026, 12, 29),
    )
    assert exceeded["today"]["status"] == "exceeded"
    assert exceeded["today"]["token_pct"] == 100.0
    assert exceeded["estimated_cost_today"] is None


def test_api_usage_endpoint_and_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    ledger = _write_ledger(
        tmp_path / "usage_daily.json",
        {datetime.date.today().isoformat(): {"calls": 5, "prompt_tokens": 1200, "completion_tokens": 300}},
    )
    monkeypatch.setattr(usage_report, "default_ledger_path", lambda: ledger)
    fake_key = "AIza" + "fake" * 9
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    monkeypatch.setenv("HUSH_DAILY_CALL_LIMIT", "20")
    monkeypatch.delenv("HUSH_ACCESS_TOKEN", raising=False)

    app_mod = importlib.import_module("server.app")
    app_mod = importlib.reload(app_mod)
    client = TestClient(app_mod.app, base_url="http://127.0.0.1:8765")
    res = client.get("/api/usage")
    assert res.status_code == 200
    body = res.json()
    assert body["today"]["calls"] == 5
    assert body["today"]["tokens"] == 1500
    assert body["today"]["call_limit"] == 20.0
    assert fake_key not in json.dumps(body)

    # Confirm /api/usage requires auth when HUSH_ACCESS_TOKEN is configured.
    fake_tok = "tok_" + "x" * 24
    monkeypatch.setenv("HUSH_ACCESS_TOKEN", fake_tok)
    try:
        app_mod = importlib.reload(app_mod)
        protected = TestClient(app_mod.app, base_url="http://127.0.0.1:8765")
        assert protected.get("/api/usage").status_code == 401
    finally:
        monkeypatch.delenv("HUSH_ACCESS_TOKEN", raising=False)
        importlib.reload(app_mod)
