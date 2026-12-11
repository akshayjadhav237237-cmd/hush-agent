"""Pause/resume and 'tell Hush something' controls."""

import json
import os
import threading
import time
from typing import Any
from unittest.mock import MagicMock

import pytest
from google.genai import types

from core import control_files as cf
from core.checkpoint import RunState
from core.constants import EXIT_KILL, EXIT_OK
from core.loop import run_loop
from core.types import RunContext


def test_pause_flag_roundtrip(tmp_path):
    assert cf.is_paused(str(tmp_path)) is False
    cf.set_paused(str(tmp_path), True)
    assert cf.is_paused(str(tmp_path)) is True
    cf.set_paused(str(tmp_path), False)
    cf.set_paused(str(tmp_path), False)  # resuming twice is harmless
    assert cf.is_paused(str(tmp_path)) is False


def test_notes_queue_in_order_clear_on_read_and_are_bounded(tmp_path):
    d = str(tmp_path)
    assert cf.pop_notes(d) == []
    assert cf.push_note(d, "  use   blue\n buttons ") and cf.push_note(d, "second")
    assert cf.push_note(d, "   ") is False and cf.push_note(d, "") is False
    assert cf.pop_notes(d) == ["use blue buttons", "second"]
    assert cf.pop_notes(d) == []
    assert cf.push_note(d, "x" * 5000)
    assert len(cf.pop_notes(d)[0]) == cf.MAX_NOTE_CHARS
    for i in range(cf.MAX_QUEUED_NOTES):
        assert cf.push_note(d, f"n{i}")
    assert cf.push_note(d, "one too many") is False
    (tmp_path / cf.NOTES_FILE).write_text("not json\n" + json.dumps({"text": "ok"}) + "\n")
    assert cf.pop_notes(d) == ["ok"]


class Model:
    def __init__(self, turns):
        self.turns, self.seen = list(turns), []

    def generate(self, contents):
        self.seen.append(list(contents))
        return self.turns.pop(0)


def finish_turn():
    return types.Content(role="model", parts=[types.Part.from_function_call(name="finish", args={"summary": "done"})])


@pytest.fixture()
def ctx(tmp_path):
    run_dir = tmp_path / "run"
    (tmp_path / "project").mkdir()
    run_dir.mkdir()
    kill = MagicMock()
    kill.is_set.return_value = False
    return RunContext(
        run_id="r",
        run_dir=str(run_dir),
        project_dir=str(tmp_path / "project"),
        mode="real",
        audit=MagicMock(),
        kill=kill,
        breaker=MagicMock(observe=MagicMock(return_value=None)),
        notifier=MagicMock(),
        switcher=None,
        state=RunState(run_id="r", idea="x"),
        max_steps=10,
    )


class Desktop:
    def funcs(self) -> dict[str, Any]:
        return {}


def events(ctx):
    return [c.args[0] for c in ctx.audit.log.call_args_list]


def test_agent_reads_a_note_before_its_next_step(ctx):
    cf.push_note(ctx.run_dir, "Use blue buttons")
    model = Model([finish_turn()])
    assert run_loop(ctx, Desktop(), {}, model, "go") == EXIT_OK
    texts = [p.text for c in model.seen[0] for p in c.parts if getattr(p, "text", None)]
    assert any("Human note" in t and "Use blue buttons" in t for t in texts)
    assert "human_note" in events(ctx) and cf.pop_notes(ctx.run_dir) == []  # delivered once


def test_agent_waits_while_paused_and_continues_after_resume(ctx, monkeypatch):
    cf.set_paused(ctx.run_dir, True)
    threading.Timer(0.6, cf.set_paused, args=(ctx.run_dir, False)).start()
    started = time.time()
    assert run_loop(ctx, Desktop(), {}, Model([finish_turn()]), "go") == EXIT_OK
    assert time.time() - started >= 0.5  # it really waited
    assert "paused" in events(ctx) and "resumed_from_pause" in events(ctx)


def test_kill_switch_ends_a_paused_run(ctx):
    cf.set_paused(ctx.run_dir, True)
    flag = {"n": 0}

    def is_set():
        flag["n"] += 1
        return flag["n"] > 2  # not killed at step start, killed while waiting

    ctx.kill.is_set.side_effect = is_set
    assert run_loop(ctx, Desktop(), {}, Model([finish_turn()]), "go") == EXIT_KILL
    assert os.path.exists(os.path.join(ctx.run_dir, cf.PAUSE_FILE))


def test_pause_and_note_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import server.app as app_mod
    import server.runner as runner

    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    client = TestClient(app_mod.app, base_url="http://localhost")
    assert client.post("/api/runs/pause", json={"paused": True}).status_code == 409
    assert client.post("/api/runs/note", json={"text": "hi"}).status_code == 409

    rid = "20261212-020202"
    (tmp_path / "runs" / rid).mkdir(parents=True)
    monkeypatch.setattr(app_mod.manager, "status", lambda: {"state": "running", "run_id": rid})
    assert client.post("/api/runs/pause", json={"paused": True}).status_code == 200
    assert cf.is_paused(str(tmp_path / "runs" / rid))
    client.post("/api/runs/pause", json={"paused": False})
    assert not cf.is_paused(str(tmp_path / "runs" / rid))
    key = "AIza" + "D" * 35
    assert client.post("/api/runs/note", json={"text": f"use key {key}"}).status_code == 200
    delivered = cf.pop_notes(str(tmp_path / "runs" / rid))
    assert delivered and key not in delivered[0]  # secrets are scrubbed before reaching the agent
    assert client.post("/api/runs/note", json={"text": ""}).status_code == 422
    assert client.post("/api/runs/note", json={"text": "x" * 2000}).status_code == 422
