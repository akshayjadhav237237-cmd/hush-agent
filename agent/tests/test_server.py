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
        [sys.executable, "-c", script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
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


def test_runner_stop_graceful_timeout_tree_kill_and_already_exited():
    """Verify RunManager.stop() tries graceful signal first, falls back to tree kill on timeout, and skips unrelated PIDs."""
    import os
    import signal
    import subprocess
    from unittest.mock import MagicMock

    from core.process_tracker import ProcessTracker

    unrelated_chrome_pid = 9999
    terminated: list[int] = []
    killed: list[int] = []
    proc_table = [
        (1000, 1),  # orchestrator.py
        (2001, 1000),  # launched Chrome root
        (2002, 2001),  # Chrome renderer child
        (unrelated_chrome_pid, 1),  # user's personal Chrome
    ]

    # 1. Graceful exit path: CTRL_BREAK/SIGTERM succeeds and children exit on their own.
    alive_graceful = {1000: True, 2001: True, 2002: True, unrelated_chrome_pid: True}
    tracker_graceful = ProcessTracker(
        list_processes=lambda: proc_table,
        is_alive=lambda pid: alive_graceful.get(pid, False),
        terminate_pid=lambda pid: terminated.append(pid),
        kill_pid=lambda pid: killed.append(pid),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        grace_seconds=0.0,
        register_atexit=False,
    )
    proc_graceful = MagicMock()
    proc_graceful.pid = 1000
    proc_graceful.poll.return_value = None

    def _graceful_signal(_sig):
        alive_graceful[1000] = False
        alive_graceful[2001] = False
        alive_graceful[2002] = False

    proc_graceful.send_signal.side_effect = _graceful_signal
    proc_graceful.terminate.side_effect = lambda: _graceful_signal(signal.SIGTERM)
    proc_graceful.wait.return_value = 0

    mgr = runner.RunManager(tracker_factory=lambda: tracker_graceful)
    mgr._proc = proc_graceful  # type: ignore[assignment]
    mgr.stop()

    if os.name == "nt" and hasattr(signal, "CTRL_BREAK_EVENT"):
        proc_graceful.send_signal.assert_called_once_with(signal.CTRL_BREAK_EVENT)
    else:
        proc_graceful.terminate.assert_called_once()
    assert terminated == []
    assert killed == []
    assert tracker_graceful.tracked_pids == frozenset()
    assert unrelated_chrome_pid not in terminated + killed

    # 2. Timeout-then-tree-kill path: orchestrator ignores graceful signal -> strictly kills run subtree bottom-up.
    terminated.clear()
    killed.clear()
    alive_stuck = {1000: True, 2001: True, 2002: True, unrelated_chrome_pid: True}
    tracker_timeout = ProcessTracker(
        list_processes=lambda: proc_table,
        is_alive=lambda pid: alive_stuck.get(pid, False),
        terminate_pid=lambda pid: terminated.append(pid),
        kill_pid=lambda pid: (killed.append(pid), alive_stuck.__setitem__(pid, False))[0],
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        grace_seconds=0.0,
        register_atexit=False,
    )
    proc_stuck = MagicMock()
    proc_stuck.pid = 1000
    proc_stuck.poll.return_value = None
    proc_stuck.wait.side_effect = lambda timeout=None: (
        (_ for _ in ()).throw(subprocess.TimeoutExpired("orchestrator.py", 5)) if timeout == 5 else 0
    )

    mgr_stuck = runner.RunManager(tracker_factory=lambda: tracker_timeout)
    mgr_stuck._proc = proc_stuck  # type: ignore[assignment]
    mgr_stuck.stop()

    # Children are killed bottom-up before orchestrator; unrelated Chrome PID 9999 is untouched.
    assert terminated == [2002, 2001, 1000]
    assert killed == [2002, 2001, 1000]
    assert unrelated_chrome_pid not in terminated + killed
    assert tracker_timeout.last_cleanup_reason == "stop_timeout"

    # 3. Already-exited before stop() raises RunnerError; mid-stop exit avoids any kills.
    terminated.clear()
    killed.clear()
    proc_done = MagicMock()
    proc_done.pid = 1000
    proc_done.poll.return_value = 0
    mgr_done = runner.RunManager(tracker_factory=lambda: tracker_timeout)
    mgr_done._proc = proc_done  # type: ignore[assignment]
    with pytest.raises(runner.RunnerError):
        mgr_done.stop()
    proc_done.send_signal.assert_not_called()
    proc_done.terminate.assert_not_called()
    assert terminated == [] and killed == []

    # Mid-stop race: poll() was None, then process exits right before send_signal().
    alive_race = {1000: False, 2001: False, 2002: False, unrelated_chrome_pid: True}
    tracker_race = ProcessTracker(
        list_processes=lambda: proc_table,
        is_alive=lambda pid: alive_race.get(pid, False),
        terminate_pid=lambda pid: terminated.append(pid),
        kill_pid=lambda pid: killed.append(pid),
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        grace_seconds=0.0,
        register_atexit=False,
    )
    proc_race = MagicMock()
    proc_race.pid = 1000
    proc_race.poll.side_effect = [None, 0]
    proc_race.send_signal.side_effect = ProcessLookupError("already gone")
    proc_race.terminate.side_effect = ProcessLookupError("already gone")
    proc_race.wait.return_value = 0

    mgr_race = runner.RunManager(tracker_factory=lambda: tracker_race)
    mgr_race._proc = proc_race  # type: ignore[assignment]
    mgr_race.stop()
    assert terminated == [] and killed == []
    assert tracker_race.tracked_pids == frozenset()
    assert unrelated_chrome_pid not in terminated + killed


def test_api_runs_stop_triggers_manager_stop(client, monkeypatch):
    """Verify POST /api/runs/stop invokes RunManager.stop() cleanly and returns 409 when idle."""
    from unittest.mock import MagicMock

    fake_mgr = MagicMock()
    fake_mgr.status.return_value = {"state": "stopped"}
    monkeypatch.setattr("server.app.manager", fake_mgr)
    res = client.post("/api/runs/stop")
    assert res.status_code == 200
    assert res.json() == {"state": "stopped"}
    fake_mgr.stop.assert_called_once()

    fake_mgr.stop.side_effect = runner.RunnerError("No run is active.")
    assert client.post("/api/runs/stop").status_code == 409


def test_pending_question_survives_later_events_and_tracks_answered_seq(tmp_path, monkeypatch):
    """_pending_question() scans backward past later events, clears on answer, and surfaces new gates."""
    import io
    from unittest.mock import MagicMock

    from core.audit import AuditLog

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    run_id = "20261208-120000"
    audit = AuditLog(str(runs / run_id), run_id, mode="real", genesis_seed="seed-q")
    audit.log("run_start", idea="test")
    gate1 = audit.log("gate", trigger="human_notification", reason="Approve deploy?")
    # Later audit events after the open gate must not hide it.
    audit.log("checkpoint", step=1)
    audit.log("escalation_prompted", target="browser:claude", preview="...")

    mgr = runner.RunManager()
    mgr._run_id = run_id
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = io.StringIO()
    mgr._proc = proc  # type: ignore[assignment]

    q1 = mgr.status()["question"]
    assert q1 == {"seq": gate1["seq"], "message": "Approve deploy?"}

    # Answering marks gate1's seq answered and is not re-surfaced even with later events.
    mgr.answer("yes")
    assert proc.stdin.getvalue() == "yes\n"
    assert mgr.status()["question"] is None
    audit.log("checkpoint", step=2)
    assert mgr.status()["question"] is None

    # A new gate after an answer is surfaced cleanly (even if followed by another event).
    gate2 = audit.log("gate", trigger="human_notification", reason="Confirm database backup?")
    audit.log("checkpoint", step=3)
    q2 = mgr.status()["question"]
    assert q2 == {"seq": gate2["seq"], "message": "Confirm database backup?"}


def test_api_runs_answer_marks_gate_answered_after_later_events(client, tmp_path, monkeypatch):
    """POST /api/runs/answer resolves a gate even when later audit events exist and returns 409 afterward."""
    import io
    from unittest.mock import MagicMock

    from core.audit import AuditLog

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    run_id = "20261208-130000"
    audit = AuditLog(str(runs / run_id), run_id, mode="real", genesis_seed="seed-api-q")
    audit.log("run_start", idea="test")
    gate = audit.log("gate", trigger="human_notification", reason="Approve production push?")
    audit.log("checkpoint", step=1)

    mgr = runner.RunManager()
    mgr._run_id = run_id
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = io.StringIO()
    mgr._proc = proc  # type: ignore[assignment]
    monkeypatch.setattr("server.app.manager", mgr)

    res_status = client.get("/api/status")
    assert res_status.status_code == 200
    assert res_status.json()["question"] == {
        "seq": gate["seq"],
        "message": "Approve production push?",
    }

    res_answer = client.post("/api/runs/answer", json={"text": "yes"})
    assert res_answer.status_code == 200
    assert res_answer.json()["question"] is None
    assert proc.stdin.getvalue() == "yes\n"

    # Second answer attempt when no open gate remains returns 409.
    assert client.post("/api/runs/answer", json={"text": "yes"}).status_code == 409


def test_real_subprocess_panel_gate_answer_and_stop_tree(client, tmp_path, monkeypatch):
    """Real subprocess + real pipes: gate surfaces via _pending_question, /api/runs/answer unblocks, and stop() kills child+grandchild only."""
    import os
    import subprocess
    import sys
    import time

    from core.process_tracker import _default_is_alive, _default_list_processes

    try:
        if len(_default_list_processes()) == 0:
            pytest.skip("OS process enumeration unavailable on this platform")
    except Exception as exc:
        pytest.skip(f"OS process enumeration unsupported: {exc}")

    fixture_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "fixtures",
        "panel_gate_child.py",
    )
    assert os.path.isfile(fixture_path)

    runs = tmp_path / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_id = "20261208-210000"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    monkeypatch.setenv("HUSH_TEST_RUNS_DIR", str(runs))
    monkeypatch.setenv("HUSH_TEST_RUN_ID", run_id)

    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    child_pid: int | None = None
    grandchild_pid: int | None = None

    try:
        mgr = runner.RunManager(entry_script=fixture_path)
        monkeypatch.setattr("server.app.manager", mgr)
        mgr.start("panel subprocess test", {"demo": True, "max_steps": 20, "use_pipeline": False})
        assert mgr._proc is not None
        child_pid = mgr._proc.pid

        # 1. Wait up to 8s for real Notifier.ask_human() gate to appear via /api/status.
        deadline = time.monotonic() + 8.0
        question = None
        while time.monotonic() < deadline:
            status_res = client.get("/api/status")
            assert status_res.status_code == 200
            question = status_res.json().get("question")
            if question is not None:
                break
            time.sleep(0.05)

        assert question is not None
        assert "Fixture approval required?" in question["message"]

        # 2. Answer via real FastAPI route -> unblocks child stdin -> child spawns grandchild.
        ans_res = client.post("/api/runs/answer", json={"text": "yes"})
        assert ans_res.status_code == 200
        assert ans_res.json()["question"] is None

        pid_file = runs / run_id / "grandchild.pid"
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if pid_file.is_file():
                raw_pid = pid_file.read_text(encoding="utf-8").strip()
                if raw_pid.isdigit():
                    grandchild_pid = int(raw_pid)
                    break
            time.sleep(0.05)

        assert grandchild_pid is not None
        assert _default_is_alive(child_pid)
        assert _default_is_alive(grandchild_pid)
        assert _default_is_alive(unrelated.pid)
        assert any("UNBLOCKED:Human replied: yes" in line for line in mgr.status()["console"])

        # 3. stop() must terminate BOTH child and grandchild while sparing unrelated process.
        mgr.stop()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and (_default_is_alive(child_pid) or _default_is_alive(grandchild_pid)):
            time.sleep(0.05)

        assert not _default_is_alive(child_pid)
        assert not _default_is_alive(grandchild_pid)
        assert _default_is_alive(unrelated.pid)
    finally:
        # Hard failsafe cleanup so CI processes can never leak even if assertions fail.
        for leftover_pid in (grandchild_pid, child_pid):
            if leftover_pid and _default_is_alive(leftover_pid):
                try:
                    from core.process_tracker import _default_kill_pid

                    _default_kill_pid(leftover_pid)
                except Exception:
                    pass
        if unrelated.poll() is None:
            unrelated.terminate()
            try:
                unrelated.wait(timeout=3)
            except subprocess.TimeoutExpired:
                unrelated.kill()
                unrelated.wait(timeout=2)


def test_frame_endpoints_serve_latest_frame(client, tmp_path):
    import io

    from PIL import Image

    from core.frames import save_frame

    rid = "20261210-010101"
    assert client.get(f"/api/runs/{rid}/frame.png").status_code == 404
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="PNG")
    save_frame(str(tmp_path / "runs" / rid), buf.getvalue(), label="prompt sent to claude", source="browser", step=2)
    r = client.get(f"/api/runs/{rid}/frame.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
    meta = client.get(f"/api/runs/{rid}/frame.json").json()
    assert meta["label"] == "prompt sent to claude" and meta["source"] == "browser"
    assert client.get("/api/runs/..%2f..%2fetc/frame.png").status_code in (400, 404)
    assert client.get("/api/runs/abc/frame.png").status_code == 400


def test_background_setting_is_whitelisted(client):
    saved = client.put("/api/settings", json={"background": True, "demo": False}).json()["settings"]
    assert saved["background"] is True and saved["demo"] is False
    assert client.put("/api/settings", json={"background": "yes-please"}).json()["settings"]["background"] is True


def test_report_endpoint(client, tmp_path):
    from core.run_report import write_report

    rid = "20261211-050505"
    assert client.get(f"/api/runs/{rid}/report").status_code == 404
    run = tmp_path / "runs" / rid
    run.mkdir(parents=True)
    write_report(str(run), 4, idea="demo")
    r = client.get(f"/api/runs/{rid}/report")
    assert r.status_code == 200 and "Hit the step limit" in r.text
    assert client.get("/api/runs/abc/report").status_code == 400


def test_readiness_lists_checks_and_reflects_the_key(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import server.app as app_mod

    app_mod.manager.secrets.pop("GEMINI_API_KEY", None)
    data = client.get("/api/readiness").json()
    ids = {c["id"]: c for c in data["checks"]}
    assert {"api_key", "chrome", "login", "antigravity", "graphify", "playwright", "desktop"} <= set(ids)
    assert ids["api_key"]["status"] == "fail" and "Settings" in ids["api_key"]["fix"]
    assert data["ready"] is False and "Gemini API key" in data["missing"]
    client.put("/api/secrets", json={"GEMINI_API_KEY": "k-test"})
    assert {c["id"]: c for c in client.get("/api/readiness").json()["checks"]}["api_key"]["status"] == "pass"
    app_mod.manager.secrets.pop("GEMINI_API_KEY", None)


def test_model_test_needs_a_key_and_never_leaks_it(client, monkeypatch):
    import server.app as app_mod

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app_mod.manager.secrets.pop("GEMINI_API_KEY", None)
    assert client.post("/api/readiness/model").status_code == 409
    app_mod.manager.secrets["GEMINI_API_KEY"] = "AIza" + "B" * 35
    try:
        body = client.post("/api/readiness/model").json()  # no network in tests: must fail politely
        assert body["ok"] is False and "AIza" + "B" * 35 not in str(body)
    finally:
        app_mod.manager.secrets.pop("GEMINI_API_KEY", None)


def test_login_action_launches_fixed_command_once(client, monkeypatch):
    import server.app as app_mod

    launched = []

    class P:
        def poll(self):
            return None

    monkeypatch.setattr(app_mod.subprocess, "Popen", lambda args, **kw: launched.append((args, kw)) or P())
    monkeypatch.setattr(app_mod, "_login_proc", None)
    assert client.post("/api/actions/login").status_code == 200
    args, kw = launched[0]
    assert args[-1] == "--login" and kw.get("shell") is not True
    assert client.post("/api/actions/login").status_code == 409  # window already open


def test_friendly_page_when_dashboard_is_not_built(tmp_path):
    """Without dist/, the root URL explains what to do instead of a bare 404."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from server.app import mount_dashboard

    fresh = FastAPI()
    assert mount_dashboard(fresh, str(tmp_path / "missing")) is False
    page = TestClient(fresh).get("/")
    assert page.status_code == 200 and "npm run build" in page.text and "Start-Hush.bat" in page.text

    built = tmp_path / "dist"
    built.mkdir()
    (built / "app.html").write_text("<h1>dashboard</h1>")
    served = FastAPI()
    assert mount_dashboard(served, str(built)) is True
    assert "dashboard" in TestClient(served).get("/").text


def test_server_main_accepts_open_flag(monkeypatch):
    import server.app as app_mod

    started = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: started.update(kw))

    class T:
        def __init__(self, delay, fn):
            started["opens_browser"] = True

        def start(self):
            pass

    monkeypatch.setattr("threading.Timer", T)
    app_mod.main(["--open"])
    assert started["host"] == "127.0.0.1" and started.get("opens_browser") is True
    started.clear()
    app_mod.main([])
    assert "opens_browser" not in started


def test_delete_run_removes_only_that_finished_run(client, tmp_path, monkeypatch):
    import server.app as app_mod

    keep, drop = "20261212-000001", "20261212-000002"
    for rid in (keep, drop):
        (tmp_path / "runs" / rid).mkdir(parents=True)
        (tmp_path / "runs" / rid / "audit.jsonl").write_text("{}\n")
    assert client.delete("/api/runs/abc").status_code == 400
    assert client.delete("/api/runs/20261212-999999").status_code == 404
    monkeypatch.setattr(app_mod.manager, "status", lambda: {"run_id": drop, "state": "running"})
    monkeypatch.setattr(app_mod.manager, "running", lambda: True)
    assert client.delete(f"/api/runs/{drop}").status_code == 409  # still going
    monkeypatch.setattr(app_mod.manager, "running", lambda: False)
    assert client.delete(f"/api/runs/{drop}").status_code == 200
    assert not (tmp_path / "runs" / drop).exists() and (tmp_path / "runs" / keep).exists()


def _argv_of_started_run(tmp_path, monkeypatch, settings, idea="an app"):
    """Start a run against a stub entry script that records the command line it was given."""
    import json as _json

    script = tmp_path / "stub_entry.py"
    out = tmp_path / "argv.json"
    script.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(out)!r}, 'w'))\n")
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    mgr = runner.RunManager(entry_script=str(script))
    mgr.start(idea, settings)
    assert mgr._proc is not None
    mgr._proc.wait(timeout=20)
    return _json.loads(out.read_text())


def test_api_engine_run_passes_engine_and_drops_desktop_only_flags(tmp_path, monkeypatch):
    argv = _argv_of_started_run(
        tmp_path,
        monkeypatch,
        {"engine": "api", "demo": True, "background": True, "use_pipeline": True, "plan_only": True},
    )
    assert argv[:2] == ["--engine", "api"] and argv[-2:] == ["--", "an app"]
    for flag in ("--demo", "--background", "--pipeline", "--plan-only"):
        assert flag not in argv


def test_desktop_engine_run_keeps_its_flags(tmp_path, monkeypatch):
    argv = _argv_of_started_run(
        tmp_path, monkeypatch, {"engine": "desktop", "demo": False, "background": True, "use_pipeline": True}
    )
    assert "--engine" not in argv and "--background" in argv and "--pipeline" in argv


def test_run_controls_reach_the_desktop_run(tmp_path, monkeypatch):
    argv = _argv_of_started_run(
        tmp_path,
        monkeypatch,
        {"engine": "desktop", "demo": False, "max_calls": 50, "privacy_shield": True, "show_overlay": False},
    )
    assert argv[argv.index("--max-calls") + 1] == "50"
    assert "--privacy-shield" in argv and "--no-overlay" in argv


def test_api_engine_keeps_the_call_limit_but_skips_screen_flags(tmp_path, monkeypatch):
    argv = _argv_of_started_run(
        tmp_path,
        monkeypatch,
        {"engine": "api", "max_calls": 7, "privacy_shield": True, "show_overlay": False},
    )
    assert argv[argv.index("--max-calls") + 1] == "7"
    assert "--privacy-shield" not in argv and "--no-overlay" not in argv


def test_default_run_controls_add_no_flags(tmp_path, monkeypatch):
    argv = _argv_of_started_run(tmp_path, monkeypatch, {"engine": "desktop", "demo": False})
    for flag in ("--max-calls", "--privacy-shield", "--no-overlay"):
        assert flag not in argv


@pytest.mark.parametrize("bad", [-1, runner.MAX_CALLS_LIMIT + 1, "ten", 1.5, True])
def test_invalid_call_limit_is_rejected(bad):
    with pytest.raises(runner.SettingsError):
        runner.validate_settings({"max_calls": bad})


def test_run_controls_survive_cleaning():
    out = runner.clean_settings({"max_calls": 120, "privacy_shield": True, "show_overlay": False})
    assert out["max_calls"] == 120 and out["privacy_shield"] is True and out["show_overlay"] is False
    assert runner.clean_settings({"max_calls": -5})["max_calls"] == 0


def test_api_engine_needs_an_idea_even_though_demo_is_on(tmp_path, monkeypatch):
    import pytest as _pytest

    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    with _pytest.raises(runner.RunnerError):
        runner.RunManager().start("", {"engine": "api", "demo": True})


def test_engine_setting_is_whitelisted_and_changes_readiness(client, monkeypatch):
    assert client.put("/api/settings", json={"engine": "api"}).json()["settings"]["engine"] == "api"
    assert client.put("/api/settings", json={"engine": "evil"}).json()["settings"]["engine"] == "desktop"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import server.app as app_mod

    app_mod.manager.secrets["GEMINI_API_KEY"] = "k"
    try:
        client.put("/api/settings", json={"engine": "api"})
        api_view = client.get("/api/readiness").json()
        assert api_view["ready"] is True  # only a model key is required in API mode
        assert all(not c["required"] for c in api_view["checks"] if c["id"] not in ("api_key",))
        client.put("/api/settings", json={"engine": "desktop"})
        desktop_view = client.get("/api/readiness").json()
        assert {c["id"] for c in desktop_view["checks"] if c["required"]} >= {
            "api_key",
            "chrome",
            "login",
            "antigravity",
        }
    finally:
        app_mod.manager.secrets.pop("GEMINI_API_KEY", None)
        client.put("/api/settings", json={"engine": "desktop"})


def test_safety_endpoint_exposes_allowlist_without_secrets(client):
    import server.app as app_mod
    from core.command_safety import ALLOWED_COMMANDS

    app_mod.manager.secrets["GEMINI_API_KEY"] = "super-secret-value-123"
    try:
        res = client.get("/api/safety")
        assert res.status_code == 200
        assert "super-secret-value-123" not in res.text
        data = res.json()
        assert data["allowlist"] == sorted(ALLOWED_COMMANDS)
        assert len(data["allowlist"]) == 10
        assert "guardrail, not an os sandbox" in data["allowlist_note"].lower()
        assert data["privacy_shield"]["enabled"] is False
        assert data["privacy_shield"]["keep_env"] == "HUSH_SHIELD_KEEP"

        client.put("/api/settings", json={"privacy_shield": True, "log_text": True})
        updated = client.get("/api/safety").json()
        assert updated["privacy_shield"]["enabled"] is True
        assert updated["privacy_shield"]["setting"] is True
        assert updated["log_text"] is True
    finally:
        app_mod.manager.secrets.pop("GEMINI_API_KEY", None)


def test_safety_endpoint_reflects_privacy_shield_env(client, monkeypatch):
    monkeypatch.setenv("HUSH_PRIVACY_SHIELD", "1")
    monkeypatch.setenv("HUSH_SHIELD_KEEP", "Editor, Docs")
    data = client.get("/api/safety").json()
    shield = data["privacy_shield"]
    assert shield["enabled"] is True
    assert shield["setting"] is False
    assert shield["env_enabled"] is True
    assert shield["keep_words"] == ["editor", "docs"]
    assert shield["keep_env"] == "HUSH_SHIELD_KEEP"

