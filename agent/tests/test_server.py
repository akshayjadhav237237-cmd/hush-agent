"""Control-server API tests (no subprocess is started)."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import core.pipeline as pipeline  # noqa: E402
import server.runner as runner  # noqa: E402
from server.app import app  # noqa: E402
from server.runner import MAX_STEPS_LIMIT, MIN_STEPS_LIMIT  # noqa: E402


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
    # Moving independent stage graph_review earlier and disabling build preserves dependency order.
    by_id = {s["id"]: dict(s) for s in pipe["stages"]}
    reordered = [
        by_id["graph_review"],
        by_id["research_prompt"],
        by_id["deep_research"],
        by_id["build_spec"],
        {**by_id["build"], "enabled": False},
    ]
    valid_pipe = {**pipe, "stages": reordered}
    assert client.put("/api/pipeline", json=valid_pipe).status_code == 200
    saved = client.get("/api/pipeline").json()["pipeline"]
    assert saved["stages"][0]["id"] == "graph_review"
    assert saved["stages"][-1]["id"] == "build" and saved["stages"][-1]["enabled"] is False

    # Reversing all stages places artifact consumers before producers -> 422.
    reversed_pipe = client.get("/api/pipeline").json()["pipeline"]
    reversed_pipe["stages"] = list(reversed(body["pipeline"]["stages"]))
    assert client.put("/api/pipeline", json=reversed_pipe).status_code == 422

    pipe["stages"] = []
    assert client.put("/api/pipeline", json=pipe).status_code == 422


def test_settings_are_whitelisted(client):
    r = client.put("/api/settings", json={"provider": "x", "evil": 1, "demo": False})
    assert r.status_code == 200
    s = r.json()["settings"]
    assert s["max_steps"] == 80 and s["provider"] == "gemma" and "evil" not in s and s["demo"] is False


def test_settings_exposes_max_steps_limit_and_validates_bounds(client):
    res = client.get("/api/settings")
    assert res.status_code == 200
    data = res.json()
    assert data["max_steps_limit"] == MAX_STEPS_LIMIT == 200

    for bad in (MAX_STEPS_LIMIT + 1, 9999, MIN_STEPS_LIMIT - 1, 0, -5, True, "100", 12.5, None):
        r = client.put("/api/settings", json={"max_steps": bad})
        assert r.status_code == 422

    for good in (MIN_STEPS_LIMIT, MAX_STEPS_LIMIT):
        r = client.put("/api/settings", json={"max_steps": good})
        assert r.status_code == 200
        assert r.json()["settings"]["max_steps"] == good
        assert client.get("/api/settings").json()["settings"]["max_steps"] == good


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


def test_runner_settings_limits_and_legacy_fallback(tmp_path, monkeypatch):
    import json

    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(settings_file))

    for bad in (MAX_STEPS_LIMIT + 1, MIN_STEPS_LIMIT - 1, 0, True, "50"):
        with pytest.raises(runner.SettingsError):
            runner.save_settings({"max_steps": bad})

    saved = runner.save_settings({"max_steps": MAX_STEPS_LIMIT, "demo": False, "model": "-badflag"})
    assert saved["max_steps"] == MAX_STEPS_LIMIT
    assert saved["model"] == ""
    assert saved["demo"] is False

    # Legacy settings.json above MAX_STEPS_LIMIT safely resets max_steps while keeping other fields.
    settings_file.write_text(json.dumps({"max_steps": 500, "demo": False}), encoding="utf-8")
    loaded = runner.load_settings()
    assert loaded["max_steps"] == 80
    assert loaded["demo"] is False


def test_runner_console_and_paths_redact_and_guard(tmp_path, monkeypatch):
    import io

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))

    fake_gemini = "AIza" + "SyD0123456789" * 3 + "ab"
    fake_openai = "sk-" + "proj-" + "AbCdEfGhIj1234567890"
    fake_ntfy = "hush-private-ntfy-topic-98765"

    mgr = runner.RunManager()
    mgr.secrets = {
        "GEMINI_API_KEY": fake_gemini,
        "OPENAI_API_KEY": fake_openai,
        "NTFY_TOPIC": fake_ntfy,
    }

    class FakeProc:
        stdout = io.StringIO(
            f"key={fake_gemini}\n"
            f"oa={fake_openai}\n"
            f"push=https://ntfy.sh/{fake_ntfy}\n"
            "auth=Bearer my_secret_token_value_12345\n"
        )
        returncode = 0

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    proc = FakeProc()
    mgr._proc = proc  # type: ignore[assignment]
    mgr._reader(proc)  # type: ignore[arg-type]

    console_text = "\n".join(mgr.status()["console"])
    assert console_text.splitlines() == [
        "key=[REDACTED]",
        "oa=[REDACTED]",
        "push=https://ntfy.sh/[REDACTED]",
        "auth=[REDACTED]",
    ]

    assert runner.read_events("../escape") == []
    assert mgr.verify("../escape")["ok"] is False
