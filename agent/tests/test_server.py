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
        (1000, 1),     # orchestrator.py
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
        (_ for _ in ()).throw(subprocess.TimeoutExpired("orchestrator.py", 5))
        if timeout == 5
        else 0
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
        while time.monotonic() < deadline and (
            _default_is_alive(child_pid) or _default_is_alive(grandchild_pid)
        ):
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


def test_server_binds_to_loopback_only_and_no_cors_wildcard(client, monkeypatch):
    """Control server enforces 127.0.0.1 bind config and omits CORS wildcard headers."""
    import sys
    import types
    import server.app as app_mod

    monkeypatch.delenv("HUSH_HOST", raising=False)
    monkeypatch.delenv("HUSH_PORT", raising=False)
    assert app_mod.SERVER_HOST == "127.0.0.1"
    assert app_mod.get_bind_config() == ("127.0.0.1", 8765)

    for bad_host in ("0.0.0.0", "::", "example.com"):
        monkeypatch.setenv("HUSH_HOST", bad_host)
        with pytest.raises(ValueError, match="127.0.0.1"):
            app_mod.get_bind_config()

    monkeypatch.delenv("HUSH_HOST", raising=False)
    seen: dict[str, object] = {}
    fake_uvicorn = types.SimpleNamespace(
        run=lambda app_obj, host=None, port=None, log_level=None: seen.update(
            {"host": host, "port": port, "log_level": log_level}
        )
    )
    monkeypatch.setitem(sys.modules, "uvicorn", fake_uvicorn)
    app_mod.main()
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8765

    for route in ("/api/status", "/api/events"):
        res = client.get(route, headers={"origin": "http://127.0.0.1:5173"})
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") != "*"


def test_live_events_endpoint_redacts_secrets_and_reports_stage_and_in_flight_tool(
    client, tmp_path, monkeypatch
):
    """/api/events?after= scrubs runtime secrets server-side and /api/status tracks stage and in-flight tool."""
    import json
    from unittest.mock import MagicMock

    runs = tmp_path / "runs"
    run_id = "20261209-160000"
    run_dir = runs / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))

    fake_aiza = "AIza" + "SyPanelEventSecret_" + "9876543210"
    fake_aq = "AQ." + "Ab8RN6LivePanelSecret_" + "123456"
    audit_path = run_dir / "audit.jsonl"
    raw_entries = [
        {
            "seq": 1,
            "ts": "2026-12-09T16:00:00Z",
            "t": 0.0,
            "event": "run_start",
            "fields": {"idea": f"Test {fake_aiza}", "mode": "real"},
        },
        {
            "seq": 2,
            "ts": "2026-12-09T16:00:02Z",
            "t": 2.0,
            "event": "tool_call",
            "fields": {
                "tool": "browser_wait_done",
                "args": {"app": "gemini", "mode": "deep_research", "token": fake_aq},
            },
        },
    ]
    audit_path.write_text("\n".join(json.dumps(e) for e in raw_entries) + "\n", encoding="utf-8")

    mgr = runner.RunManager()
    mgr.secrets["GEMINI_API_KEY"] = fake_aiza
    mgr._run_id = run_id
    proc = MagicMock()
    proc.poll.return_value = None
    mgr._proc = proc  # type: ignore[assignment]
    monkeypatch.setattr("server.app.manager", mgr)

    ev_res = client.get("/api/events?after=0")
    assert ev_res.status_code == 200
    assert fake_aiza not in ev_res.text
    assert fake_aq not in ev_res.text
    assert "[REDACTED]" in ev_res.text
    ev_list = ev_res.json()
    assert len(ev_list) == 2

    ev_after = client.get("/api/events?after=1").json()
    assert [e["seq"] for e in ev_after] == [2]

    st1 = client.get("/api/status").json()
    assert st1["current_stage"] == "deep_research"
    assert st1["in_flight_tool"]["tool"] == "browser_wait_done"
    assert st1["in_flight_tool"]["seq"] == 2

    # Completing tool_call clears in_flight_tool
    with open(audit_path, "a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "seq": 3,
                    "ts": "2026-12-09T16:00:05Z",
                    "t": 5.0,
                    "event": "tool_result",
                    "fields": {"tool": "browser_wait_done", "result": f"done {fake_aiza}"},
                }
            )
            + "\n"
        )
    ev_after2 = client.get("/api/events?after=2")
    assert len(ev_after2.json()) == 1
    assert fake_aiza not in ev_after2.text

    st2 = client.get("/api/status").json()
    assert st2["in_flight_tool"] is None


def test_run_survives_panel_close_or_crash_without_killing_child(tmp_path, monkeypatch):
    """RunManager uses detached file-backed output and non-atexit tracking so closing panel does not kill the run."""
    import gc
    import subprocess
    from unittest.mock import MagicMock

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))

    tracker_flags: list[bool] = []
    real_tracker_cls = runner.ProcessTracker

    class _SpyTracker(real_tracker_cls):
        def __init__(self, *args, **kwargs):
            tracker_flags.append(bool(kwargs.get("register_atexit", True)))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(runner, "ProcessTracker", _SpyTracker)

    spawned_popen_kwargs: list[dict[str, object]] = []
    proc = MagicMock()
    proc.pid = 424242
    proc.poll.return_value = None
    proc.stdout = None
    proc.wait.return_value = 0

    def _fake_popen(*args, **kwargs):
        spawned_popen_kwargs.append(dict(kwargs))
        return proc

    monkeypatch.setattr(runner.subprocess, "Popen", _fake_popen)
    monkeypatch.setattr(runner.threading, "Thread", lambda **kw: MagicMock())

    mgr = runner.RunManager()
    mgr.start("build app", {"demo": True, "max_steps": 10, "use_pipeline": False})

    # Detached stdout to log file (no broken pipe if panel crashes), register_atexit=False, isolated group.
    assert tracker_flags == [False]
    kw = spawned_popen_kwargs[0]
    assert kw["stdout"] is not subprocess.PIPE
    assert kw["stderr"] is subprocess.STDOUT
    if runner.os.name == "nt":
        assert kw.get("creationflags") == subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert kw.get("start_new_session") is True

    # Dropping/closing the RunManager instance must never terminate or signal the child process.
    del mgr
    gc.collect()
    proc.terminate.assert_not_called()
    proc.kill.assert_not_called()
    proc.send_signal.assert_not_called()


def test_approval_answer_yes_no_disables_repeat_and_stop_exposes_exit_code(
    client, tmp_path, monkeypatch
):
    """Approve ('y') / Deny ('n') clear pending gate and forbid duplicate answers; stop surfaces exit_code."""
    import io
    from unittest.mock import MagicMock

    from core.audit import AuditLog

    runs = tmp_path / "runs"
    run_id = "20261209-160500"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    secret_tok = "sk-" + "proj-" + "PanelGateSecret12345"
    audit = AuditLog(str(runs / run_id), run_id, mode="real", genesis_seed="seed-gate")
    audit.log("run_start", idea="test")
    audit.log("gate", trigger="human_notification", reason=f"Approve deploy ({secret_tok})?")

    mgr = runner.RunManager()
    mgr._run_id = run_id
    proc = MagicMock()
    proc.pid = 777
    proc.poll.return_value = None
    proc.stdin = io.StringIO()
    mgr._proc = proc  # type: ignore[assignment]
    monkeypatch.setattr("server.app.manager", mgr)

    st = client.get("/api/status").json()
    assert st["question"] is not None
    assert secret_tok not in st["question"]["message"]
    assert "[REDACTED]" in st["question"]["message"]

    # Approve sends "y" and prevents duplicate answers (409)
    res_y = client.post("/api/runs/answer", json={"text": "y"})
    assert res_y.status_code == 200
    assert res_y.json()["question"] is None
    assert proc.stdin.getvalue() == "y\n"
    assert client.post("/api/runs/answer", json={"text": "y"}).status_code == 409

    # New gate -> Deny sends "n"
    audit.log("gate", trigger="human_notification", reason="Confirm deletion?")
    res_n = client.post("/api/runs/answer", json={"text": "n"})
    assert res_n.status_code == 200
    assert res_n.json()["question"] is None
    assert proc.stdin.getvalue() == "y\nn\n"

    # Stop triggers RunManager.stop() cleanup and exposes exit_code once exited
    tracker = MagicMock()
    tracker._safe_list_processes.return_value = []
    tracker._is_pid_alive.return_value = False
    mgr._tracker = tracker
    proc.wait.return_value = 3

    def _stop_side_effect(*args, **kwargs):
        proc.poll.return_value = 3
        mgr._exit_code = 3

    proc.send_signal.side_effect = _stop_side_effect
    proc.terminate.side_effect = _stop_side_effect

    stop_res = client.post("/api/runs/stop")
    assert stop_res.status_code == 200
    body = stop_res.json()
    assert body["state"] == "stopped"
    assert body["exit_code"] == 3


def test_screenshot_endpoint_opt_in_only_reads_saved_artifact_never_captures(
    client, tmp_path, monkeypatch
):
    """/api/screenshot is off by default, requires HUSH_PANEL_SCREENSHOTS=1 or toggle, includes privacy notice, and never captures live."""
    import base64
    from unittest.mock import patch

    monkeypatch.delenv("HUSH_PANEL_SCREENSHOTS", raising=False)
    runs = tmp_path / "runs"
    run_id = "20261209-161000"
    shots_dir = runs / run_id / "artifacts"
    shots_dir.mkdir(parents=True, exist_ok=True)
    png_bytes = b"\x89PNG\r\n\x1a\nFAKE_PNG_DATA"
    (shots_dir / "latest_screenshot.png").write_bytes(png_bytes)

    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    mgr = runner.RunManager()
    mgr._run_id = run_id
    monkeypatch.setattr("server.app.manager", mgr)

    with patch("core.desktop_tools.DesktopTools") as mock_dt:
        # 1. Disabled by default -> returns enabled=False and no image data, with private data notice
        res_off = client.get("/api/screenshot")
        assert res_off.status_code == 200
        d_off = res_off.json()
        assert d_off["enabled"] is False
        assert d_off["available"] is False
        assert d_off["data_url"] is None
        assert "may contain private data" in d_off["notice"].lower()

        # 2. HUSH_PANEL_SCREENSHOTS=1 enables returning saved artifact
        monkeypatch.setenv("HUSH_PANEL_SCREENSHOTS", "1")
        res_env = client.get("/api/screenshot")
        assert res_env.status_code == 200
        d_env = res_env.json()
        assert d_env["enabled"] is True
        assert d_env["available"] is True
        assert d_env["filename"] == "latest_screenshot.png"
        assert d_env["data_url"] == "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
        assert "may contain private data" in d_env["notice"].lower()

        # 3. Explicit UI toggle overrides env cleanly
        monkeypatch.delenv("HUSH_PANEL_SCREENSHOTS", raising=False)
        res_on = client.post("/api/screenshot/toggle", json={"enabled": True})
        assert res_on.status_code == 200 and res_on.json()["available"] is True
        res_back_off = client.post("/api/screenshot/toggle", json={"enabled": False})
        assert res_back_off.status_code == 200 and res_back_off.json()["enabled"] is False

    mock_dt.assert_not_called()


def test_health_endpoint_reads_latest_doctor_json_and_redacts(
    client, tmp_path, monkeypatch
):
    """/api/health extracts the 5 key checks from latest doctor_{stamp}.json and redacts secrets."""
    import json

    ver_dir = tmp_path / "verification"
    ver_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(runner, "VERIFICATION_DIR", str(ver_dir))

    # Empty directory -> available=False with 5 UNKNOWN checks
    r_empty = client.get("/api/health")
    assert r_empty.status_code == 200
    d_empty = r_empty.json()
    assert d_empty["available"] is False
    assert [c["status"] for c in d_empty["checks"]] == ["UNKNOWN"] * 5

    secret_val = "AIza" + "SyHealthDoctorSecret_" + "5555555"
    old_doc = {
        "timestamp": "2026-12-09T10:00:00+05:30",
        "overall": "FAIL",
        "checks": [
            {"name": "Interactive Desktop", "status": "FAIL", "detail": "isolated"},
        ],
    }
    new_doc = {
        "timestamp": "2026-12-09T15:30:00+05:30",
        "overall": "WARN",
        "checks": [
            {"name": "Interactive Desktop", "status": "PASS", "detail": "desktop=Default"},
            {"name": "Screenshot Capture", "status": "PASS", "detail": "1920x1080 PNG"},
            {"name": "Emergency Kill Hotkey (Ctrl+Alt+K)", "status": "PASS", "detail": "20 Hz verified"},
            {"name": "Mouse-Corner Hardware Failsafe", "status": "PASS", "detail": "FAILSAFE=True"},
            {"name": "Gemini API Credentials", "status": "WARN", "detail": f"HTTP 503 near {secret_val}"},
        ],
    }
    (ver_dir / "doctor_20261209_100000.json").write_text(json.dumps(old_doc), encoding="utf-8")
    (ver_dir / "doctor_20261209_153000.json").write_text(json.dumps(new_doc), encoding="utf-8")

    r_ok = client.get("/api/health")
    assert r_ok.status_code == 200
    assert secret_val not in r_ok.text
    assert "[REDACTED]" in r_ok.text
    data = r_ok.json()
    assert data["available"] is True
    assert data["file"] == "doctor_20261209_153000.json"
    by_label = {c["label"]: c["status"] for c in data["checks"]}
    assert by_label == {
        "Interactive Desktop": "PASS",
        "Screenshot Capture": "PASS",
        "Kill Hotkey": "PASS",
        "Failsafe": "PASS",
        "Gemini": "WARN",
    }


def test_real_orchestrator_subprocess_receives_panel_answer_in_ask_human(
    client, tmp_path, monkeypatch
):
    """Real subprocess through RunManager.start() -> orchestrator.py receives /api/runs/answer inside Notifier.ask_human()."""
    import os
    import time

    stub_dir = tmp_path / "py_stubs"
    stub_dir.mkdir(parents=True)
    runs_dir = tmp_path / "orch_runs"
    runs_dir.mkdir(parents=True)

    # Stub only external SDKs (google.genai + pyautogui) in child sitecustomize so real
    # orchestrator.py -> cli.main -> run_loop -> Notifier.ask_human runs completely offline.
    site_code = (
        "import os, sys, types\n"
        "from unittest.mock import MagicMock\n"
        "class _FS(Exception): pass\n"
        "sys.modules['pyautogui'] = types.SimpleNamespace(\n"
        "    FAILSAFE=True, PAUSE=0.4, FailSafeException=_FS,\n"
        "    position=lambda: (500, 500), size=lambda: (1920, 1080)\n"
        ")\n"
        "class _Part:\n"
        "    def __init__(self, *, text=None, function_call=None):\n"
        "        self.text, self.function_call = text, function_call\n"
        "    @classmethod\n"
        "    def from_text(cls, text=''): return cls(text=text)\n"
        "    @classmethod\n"
        "    def from_function_response(cls, name='', response=None): return cls(text=str(response))\n"
        "class _Content:\n"
        "    def __init__(self, role='user', parts=None):\n"
        "        self.role, self.parts = role, parts or []\n"
        "_ft = types.SimpleNamespace(\n"
        "    Content=_Content, Part=_Part,\n"
        "    GenerateContentConfig=lambda **kw: kw,\n"
        "    AutomaticFunctionCallingConfig=lambda **kw: kw,\n"
        "    FunctionDeclaration=lambda **kw: kw, Tool=lambda **kw: kw,\n"
        ")\n"
        "_calls = [0]\n"
        "def _gen(model=None, contents=None, config=None):\n"
        "    _calls[0] += 1\n"
        "    fc = MagicMock()\n"
        "    if _calls[0] == 1:\n"
        "        fc.name = 'notify_human'\n"
        "        fc.args = {'message': 'Which storage engine should Hush use?'}\n"
        "    else:\n"
        "        fc.name = 'finish'\n"
        "        fc.args = {'summary': 'Completed with ' + str(contents[-1].parts[0].text)}\n"
        "    c = types.SimpleNamespace(finish_reason='STOP', content=_Content(role='model', parts=[_Part(function_call=fc)]))\n"
        "    return types.SimpleNamespace(candidates=[c], usage_metadata=None)\n"
        "class _Client:\n"
        "    def __init__(self, **kw): self.models = types.SimpleNamespace(generate_content=_gen)\n"
        "_fg = types.SimpleNamespace(Client=_Client, types=_ft)\n"
        "_g = types.ModuleType('google'); _g.genai = _fg\n"
        "sys.modules['google'] = _g; sys.modules['google.genai'] = _fg; sys.modules['google.genai.types'] = _ft\n"
        "import core.constants as _c, core.cli as _cli\n"
        f"_c.RUNS_DIR = {repr(str(runs_dir))}\n"
        f"_cli.RUNS_DIR = {repr(str(runs_dir))}\n"
    )
    (stub_dir / "sitecustomize.py").write_text(site_code, encoding="utf-8")

    monkeypatch.setattr(runner, "RUNS_DIR", str(runs_dir))
    monkeypatch.setenv("PYTHONPATH", f"{stub_dir}{os.pathsep}{runner.AGENT_DIR}")
    monkeypatch.setenv("HUSH_ASK_HUMAN_TIMEOUT", "15")

    mgr = runner.RunManager()  # default entry_script -> real agent/orchestrator.py
    assert os.path.basename(mgr._entry_script) == "orchestrator.py"
    mgr.secrets["GEMINI_API_KEY"] = "fake-orch-" + "panel-key-01"
    monkeypatch.setattr("server.app.manager", mgr)

    try:
        mgr.start(
            "panel real orchestrator gate test",
            {"provider": "gemma", "demo": True, "max_steps": 5, "use_pipeline": False},
        )
        question = None
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            st = client.get("/api/status").json()
            if st.get("question") is not None:
                question = st["question"]
                break
            if st.get("state") != "running":
                pytest.fail(f"orchestrator exited before gate: {st}")
            time.sleep(0.05)

        assert question is not None
        assert "Which storage engine should Hush use?" in question["message"]

        ans = client.post("/api/runs/answer", json={"text": "Use SQLite local DB"})
        assert ans.status_code == 200
        assert ans.json()["question"] is None

        final_st = None
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            final_st = client.get("/api/status").json()
            if final_st.get("state") != "running":
                break
            time.sleep(0.05)

        assert final_st is not None
        assert final_st["state"] == "finished", f"unexpected final status: {final_st}"
        assert final_st["exit_code"] == 0
        run_id = final_st["run_id"]
        assert run_id is not None

        evs = client.get("/api/events", params={"after": 0, "run_id": run_id}).json()
        tool_results = [
            e["fields"]["result"]
            for e in evs
            if e["event"] == "tool_result" and e["fields"].get("tool") == "notify_human"
        ]
        assert tool_results == ["Human replied: Use SQLite local DB"]
        assert not any(e["event"] == "gate_input_unavailable" for e in evs)
    finally:
        if mgr.running():
            mgr.stop()


def test_gate_kind_distinguishes_open_ended_loop_breaker_vs_approval(
    client, tmp_path, monkeypatch
):
    """Open-ended loop_breaker / NEEDS_HUMAN gates report question_kind='text'; yes/no gates report 'approval'."""
    import io
    from unittest.mock import MagicMock

    from core.audit import AuditLog

    runs = tmp_path / "runs"
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs))
    run_id = "20261209-183000"
    audit = AuditLog(str(runs / run_id), run_id, mode="real", genesis_seed="seed-kind")
    audit.log("run_start", idea="kind test")
    audit.log("gate", trigger="loop_breaker", reason="Screen static across 3 interactive actions.")
    audit.log(
        "gate",
        trigger="human_notification",
        reason="Loop breaker alert: Screen static across 3 interactive actions. How should I proceed?",
    )

    mgr = runner.RunManager()
    mgr._run_id = run_id
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stdin = io.StringIO()
    mgr._proc = proc  # type: ignore[assignment]
    monkeypatch.setattr("server.app.manager", mgr)

    st_open = client.get("/api/status").json()
    assert st_open["question"]["message"].endswith("How should I proceed?")
    assert st_open["question_kind"] == "text"
    client.post("/api/runs/answer", json={"text": "Wait 30s and recheck report"})
    assert proc.stdin.getvalue() == "Wait 30s and recheck report\n"

    # Approval escalation gate must classify as "approval"
    audit.log("escalation_prompted", target="browser:claude", preview="Delete old db?")
    audit.log(
        "gate",
        trigger="human_notification",
        reason="Escalation policy triggered before sending to browser:claude (Delete old db?). Approve proceeding? (yes/no)",
    )
    st_app = client.get("/api/status").json()
    assert st_app["question_kind"] == "approval"





