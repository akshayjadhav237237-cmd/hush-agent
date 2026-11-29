"""Control-server API tests (no subprocess is started)."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import core.pipeline as pipeline  # noqa: E402
import server.runner as runner  # noqa: E402
from server.app import app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "PIPELINE_PATH", str(tmp_path / "pipeline.json"))
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    return TestClient(app, base_url="http://localhost")


def test_foreign_host_and_origin_rejected(client):
    assert client.get("/api/status", headers={"host": "evil.com"}).status_code == 403
    assert client.get("/api/status", headers={"origin": "https://evil.com"}).status_code == 403
    assert client.get("/api/status").status_code == 200


def test_pipeline_put_get_and_validation(client):
    body = client.get("/api/pipeline").json()
    pipe = body["pipeline"]
    pipe["stages"].reverse()
    assert client.put("/api/pipeline", json=pipe).status_code == 200
    assert client.get("/api/pipeline").json()["pipeline"]["stages"][0]["id"] == pipe["stages"][0]["id"]
    pipe["stages"] = []
    assert client.put("/api/pipeline", json=pipe).status_code == 422


def test_settings_are_whitelisted(client):
    r = client.put("/api/settings", json={"max_steps": 9999, "provider": "x", "evil": 1, "demo": False})
    s = r.json()["settings"]
    assert s["max_steps"] == 80 and s["provider"] == "gemma" and "evil" not in s and s["demo"] is False


def test_secrets_never_returned(client):
    r = client.put("/api/secrets", json={"GEMINI_API_KEY": "AIza-secret", "OTHER": "x"})
    assert r.json()["GEMINI_API_KEY"] is True
    assert "AIza-secret" not in client.get("/api/settings").text
    client.put("/api/secrets", json={"GEMINI_API_KEY": ""})


def test_bad_run_id_and_idle_actions(client):
    assert client.get("/api/runs/..%2f..%2fetc/events").status_code in (400, 404)
    assert client.get("/api/runs/abc/events").status_code == 400
    assert client.post("/api/runs/stop").status_code == 409
    assert client.post("/api/runs/answer", json={"text": "x"}).status_code == 409


def test_human_answer_roundtrip(tmp_path, monkeypatch):
    """A fake agent logs a human gate, blocks on stdin; the manager relays the reply."""
    import subprocess
    import sys
    import textwrap
    import time

    from core.audit import AuditLog

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    run_id = "20261129-000000"
    audit = AuditLog(str(runs / run_id), run_id, mode="demo")
    audit.log("run_start", idea="x")
    script = textwrap.dedent(
        """
        import sys, json
        print("\\n[!] ATTENTION NEEDED: pick a database\\n", flush=True)
        print("GOT:" + sys.stdin.readline().strip(), flush=True)
        """
    )
    mgr = runner.RunManager()
    mgr._run_id = run_id
    mgr._proc = subprocess.Popen(
        [sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True,
    )
    import threading
    threading.Thread(target=mgr._reader, args=(mgr._proc,), daemon=True).start()
    time.sleep(0.5)
    assert mgr.status()["question"] is None  # no gate logged yet
    audit.log("gate", trigger="human_notification", reason="pick a database")
    q = mgr.status()["question"]
    assert q and q["message"] == "pick a database"
    mgr.answer("SQLite")
    time.sleep(0.5)
    assert any("GOT:SQLite" in line for line in mgr.status()["console"])
    assert mgr.status()["question"] is None
    with pytest.raises(runner.RunnerError):
        mgr.answer("again")


def _write_events(run_dir, n, start=1, partial=False):
    import json

    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "audit.jsonl", "ab") as f:
        for i in range(start, start + n):
            f.write((json.dumps({"seq": i, "event": "tool_call", "mode": "demo", "fields": {}}) + "\n").encode())
        if partial:
            f.write(b'{"seq": 99, "ev')


def test_read_events_is_incremental_and_ignores_half_written_line(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    runner._OFFSETS.clear()
    rid = "20261129-010101"
    d = tmp_path / "runs" / rid
    _write_events(d, 3, partial=True)
    first = runner.read_events(rid, 0)
    assert [e["seq"] for e in first] == [1, 2, 3]
    assert runner.read_events(rid, 3) == []  # nothing new, half line skipped
    with open(d / "audit.jsonl", "ab") as f:
        f.write(b'ent": "x"}\n')  # the broken line is now complete (seq 99)
    _write_events(d, 2, start=4)
    later = runner.read_events(rid, 3)
    assert [e["seq"] for e in later][-2:] == [4, 5]
    assert [e["seq"] for e in runner.read_events(rid, 0)][:3] == [1, 2, 3]  # a fresh client still gets everything


def test_list_runs_does_not_need_to_load_every_event(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    rid = "20261129-020202"
    _write_events(tmp_path / "runs" / rid, 2000)
    rows = runner.list_runs()
    assert rows[0]["events"] == 2000 and rows[0]["last_event"] == "tool_call" and rows[0]["mode"] == "demo"


def test_security_headers_and_input_limits(client):
    r = client.get("/api/status")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert client.post("/api/runs", json={"idea": "x" * 5000}).status_code == 422
    assert client.post("/api/runs/answer", json={"text": "x" * 3000}).status_code == 422
    assert client.put("/api/secrets", json={"GEMINI_API_KEY": "k" * 600}).status_code == 422
