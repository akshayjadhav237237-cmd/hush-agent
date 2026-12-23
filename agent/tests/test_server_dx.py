"""Tests for Wave 2 DX API endpoints in server.app."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from server import app as srv_app  # noqa: E402
from server import runner as srv_runner  # noqa: E402


def test_wave2_dx_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs_dir = tmp_path / "runs"
    rdir = runs_dir / "20261224-020001"
    rdir.mkdir(parents=True)
    (rdir / "report.json").write_text(
        json.dumps({"run_id": "20261224-020001", "idea": "test", "exit_code": 9}),
        encoding="utf-8",
    )
    (rdir / "audit.jsonl").write_text(
        json.dumps({"seq": 1, "event": "quota_exhausted", "fields": {"error": "429 RESOURCE_EXHAUSTED"}}) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("HUSH_RATE_LIMIT", "off")
    monkeypatch.setattr(srv_runner, "RUNS_DIR", str(runs_dir))
    monkeypatch.setattr(srv_app, "security", srv_app.Security.from_env(os.environ))
    client = TestClient(srv_app.app, base_url="http://127.0.0.1:8765")

    # 1. Pipeline presets
    r_presets = client.get("/api/pipeline/presets")
    assert r_presets.status_code == 200
    assert len(r_presets.json()) >= 4
    assert client.get("/api/pipeline/presets/quick-prototype").status_code == 200
    assert client.get("/api/pipeline/presets/does-not-exist").status_code == 404

    # 2. Dry-run estimate
    r_est = client.get("/api/estimate", params={"engine": "api", "max_steps": 40, "enabled_stages": 4})
    assert r_est.status_code == 200
    assert r_est.json()["engine"] == "api"
    assert r_est.json()["estimated_calls"]["low"] <= r_est.json()["estimated_calls"]["high"]

    # 3. Run failure diagnosis
    r_diag = client.get("/api/runs/20261224-020001/diagnosis")
    assert r_diag.status_code == 200
    assert r_diag.json()["category"] == "quota"

    # 4. Run meta (pin/tags/note)
    r_meta0 = client.get("/api/runs/20261224-020001/meta")
    assert r_meta0.status_code == 200
    assert r_meta0.json()["pinned"] is False

    fake_key = "AQ." + ("AbCdEfGhIjKlMnOpQrStUvWxYz0123456789")
    r_meta1 = client.put(
        "/api/runs/20261224-020001/meta",
        json={"pinned": True, "tags": ["Demo", "fav!"], "note": f"key={fake_key}"},
    )
    assert r_meta1.status_code == 200
    data = r_meta1.json()
    assert data["pinned"] is True
    assert "demo" in data["tags"]
    assert fake_key not in data["note"]
