"""Tests for the new headless-suite API endpoints in server.app."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from server import app as srv_app  # noqa: E402
from server import runner as srv_runner  # noqa: E402


def _make_run(runs_dir: Path, run_id: str, idea: str, *, tokens_in: int = 100, files: dict[str, str] | None = None) -> Path:
    rdir = runs_dir / run_id
    pdir = rdir / "project"
    pdir.mkdir(parents=True)
    report = {
        "run_id": run_id,
        "idea": idea,
        "exit_code": 0,
        "status": "finished",
        "model": "gemini-3.5-flash-lite",
        "steps": 6,
        "tokens_in": tokens_in,
        "tokens_out": 40,
        "duration_s": 12.5,
    }
    (rdir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    events = [
        {"seq": 1, "ts": "2026-12-24T00:00:00Z", "t": 0.0, "event": "run_start", "mode": "api", "idea": idea},
        {"seq": 2, "ts": "2026-12-24T00:00:12Z", "t": 12.5, "event": "run_end", "exit_code": 0},
    ]
    (rdir / "audit.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    for rel, content in (files or {"README.md": "# Demo\n" + ("x" * 60), "app.py": "print('ok')\n"}).items():
        fpath = pdir / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_text(content, encoding="utf-8")
    return rdir


def test_headless_suite_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    fake_key = "AQ." + ("AbCdEfGhIjKlMnOpQrStUvWxYz0123456789")
    _make_run(
        runs_dir,
        "20261224-000101",
        f"Build app with {fake_key}",
        tokens_in=200,
        files={
            "README.md": "# Demo\n" + ("details " * 10),
            "app.py": f"KEY = '{fake_key}'\nprint('hi')\n",
            ".env": f"GEMINI_API_KEY={fake_key}\n",
        },
    )
    _make_run(
        runs_dir,
        "20261224-000202",
        "Build app v2",
        tokens_in=120,
        files={
            "README.md": "# Demo v2\n" + ("details " * 10),
            "app.py": "print('v2')\n",
            "utils.py": "def add(a, b): return a + b\n",
        },
    )

    monkeypatch.setenv("HUSH_RATE_LIMIT", "off")
    monkeypatch.setattr(srv_runner, "RUNS_DIR", str(runs_dir))
    monkeypatch.setattr(srv_app, "security", srv_app.Security.from_env(os.environ))
    client = TestClient(srv_app.app, base_url="http://127.0.0.1:8765")

    # 1. File listing skips .env
    r_files = client.get("/api/runs/20261224-000101/files")
    assert r_files.status_code == 200
    paths = [f["path"] for f in r_files.json()["files"]]
    assert "app.py" in paths and "README.md" in paths
    assert ".env" not in paths

    # 2. Single file preview redacts secrets & blocks traversal / .env
    r_file = client.get("/api/runs/20261224-000101/file", params={"path": "app.py"})
    assert r_file.status_code == 200
    assert fake_key not in r_file.json()["content"]
    assert client.get("/api/runs/20261224-000101/file", params={"path": ".env"}).status_code == 400
    assert client.get("/api/runs/20261224-000101/file", params={"path": "../report.json"}).status_code == 400

    # 3. Export ZIP excludes .env
    r_zip = client.get("/api/runs/20261224-000101/export.zip")
    assert r_zip.status_code == 200
    assert r_zip.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        names = zf.namelist()
    assert "app.py" in names and ".env" not in names

    # 4. Offline verify-project endpoint
    r_ver = client.get("/api/runs/20261224-000101/verify-project")
    assert r_ver.status_code == 200
    assert r_ver.json()["status"] in ("verified", "partial")

    # 5. Redacted Markdown report endpoint
    r_md = client.get("/api/runs/20261224-000101/report.md")
    assert r_md.status_code == 200
    assert "# Hush Run Report" in r_md.text
    assert fake_key not in r_md.text

    # 6. Side-by-side run comparison
    r_cmp = client.get("/api/runs/compare", params={"a": "20261224-000101", "b": "20261224-000202"})
    assert r_cmp.status_code == 200
    body = r_cmp.json()
    assert body["a"]["run_id"] == "20261224-000101"
    assert body["b"]["run_id"] == "20261224-000202"
    assert fake_key not in json.dumps(body)
    assert "utils.py" in body["files"]["only_b"]
