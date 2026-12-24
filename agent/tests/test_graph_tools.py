"""Unit tests for GraphTools and Graphify integrations."""

from __future__ import annotations

import hashlib
import os
import subprocess
from typing import Any

import pytest

from core.checkpoint import RunState
from core.graph_tools import (
    GRAPHIFY_INSTALL_HELP,
    MAX_REPORT_CHARS,
    GraphTools,
    format_graph_context,
)


@pytest.fixture(autouse=True)
def _isolate_find_graphify(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep GraphTools unit tests independent of host graphify installations."""
    monkeypatch.setattr("core.graph_tools.find_graphify", lambda: None)


def test_funcs_returns_all_six_tools(tmp_path: Any) -> None:
    """Verify funcs() returns a dictionary with all 6 callable tool functions."""
    tools = GraphTools(project_dir=str(tmp_path))
    funcs = tools.funcs()
    expected_keys = {
        "graph_build",
        "graph_update",
        "graph_report",
        "graph_query",
        "graph_explain",
        "graph_path",
    }
    assert set(funcs.keys()) == expected_keys
    for func in funcs.values():
        assert callable(func)


def test_file_not_found_returns_install_help() -> None:
    """Verify FileNotFoundError returns exact install message with two y's."""

    def mock_run(*args: Any, **kwargs: Any) -> Any:
        raise FileNotFoundError("graphify binary not found")

    tools = GraphTools(project_dir="/fake/project", run=mock_run)
    result = tools._graphify("status")
    assert result == "graphify is not installed. Install with: uv tool install graphifyy"
    assert result == GRAPHIFY_INSTALL_HELP
    assert result.endswith("graphifyy")


def test_graph_build_runs_commands_sequentially(tmp_path: Any) -> None:
    """Verify graph_build runs extract, cluster-only, export html in order."""
    calls: list[list[str]] = []

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=f"ok {cmd[1]}",
            stderr="",
        )

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run)
    res = tools.graph_build()

    assert calls == [
        ["graphify", "extract", ".", "--code-only"],
        ["graphify", "cluster-only", ".", "--no-label"],
        ["graphify", "export", "html"],
    ]
    assert "ok extract" in res
    assert "ok cluster-only" in res
    assert "ok export" in res
    expected_html = os.path.join(str(tmp_path), "graphify-out", "graph.html")
    assert f"Graph HTML: {expected_html}" in res


def test_graph_update_detects_stall_twice_and_calls_notifier(tmp_path: Any) -> None:
    """Verify graph_update increments stalls and alerts human when hash repeats twice."""
    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_file = out_dir / "GRAPH_REPORT.md"
    report_file.write_text("# Graph Report Content", encoding="utf-8")

    class MockNotifier:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def ask_human(self, message: str) -> str:
            self.calls.append(message)
            return "Human acknowledges build issue"

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="done", stderr="")

    notifier = MockNotifier()
    state = RunState(run_id="run-1", idea="test")
    tools = GraphTools(
        project_dir=str(tmp_path),
        run=mock_run,
        notifier=notifier,
        state=state,
    )

    # First update: establishes baseline hash
    res1 = tools.graph_update()
    assert state.graph_stalls == 0
    assert state.graph_last_hash is not None
    assert len(notifier.calls) == 0
    assert "[!] ATTENTION:" not in res1

    # Second update (stall 1): identical hash
    res2 = tools.graph_update()
    assert state.graph_stalls == 1
    assert len(notifier.calls) == 0
    assert "[!] ATTENTION:" not in res2

    # Third update (stall 2): identical hash again -> alerts human
    res3 = tools.graph_update()
    assert state.graph_stalls == 2
    assert len(notifier.calls) == 1
    alert_msg = "The code graph has not changed for 2 rounds in a row. The build may be stuck."
    assert notifier.calls[0] == alert_msg
    assert f"[!] ATTENTION: {alert_msg}" in res3
    assert "Human acknowledges build issue" in res3


def test_graph_update_resets_stalls_on_different_hash(tmp_path: Any) -> None:
    """Verify different GRAPH_REPORT.md hash resets state.graph_stalls to 0."""
    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_file = out_dir / "GRAPH_REPORT.md"
    report_file.write_text("Report Content Version 2", encoding="utf-8")

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="updated", stderr="")

    state = RunState(
        run_id="run-1",
        idea="test",
        graph_stalls=2,
        graph_last_hash="previous_stalled_hash",
    )
    tools = GraphTools(project_dir=str(tmp_path), run=mock_run, state=state)

    res = tools.graph_update()
    assert state.graph_stalls == 0
    expected_hash = hashlib.sha256(b"Report Content Version 2").hexdigest()
    assert state.graph_last_hash == expected_hash
    assert "[!] ATTENTION:" not in res


def test_graph_report_reads_and_truncates(tmp_path: Any) -> None:
    """Verify graph_report reads report file and truncates to MAX_REPORT_CHARS."""
    missing_tools = GraphTools(project_dir=str(tmp_path / "nonexistent"))
    assert missing_tools.graph_report() == "No report yet. Call graph_build first."

    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_file = out_dir / "GRAPH_REPORT.md"

    long_text = "A" * 7500
    report_file.write_text(long_text, encoding="utf-8")

    tools = GraphTools(project_dir=str(tmp_path))
    content = tools.graph_report()
    assert len(content) == MAX_REPORT_CHARS
    assert len(content) == 6000
    assert content == "A" * 6000


def test_graph_query_explain_path_pass_arguments(tmp_path: Any) -> None:
    """Verify graph_query, graph_explain, and graph_path forward arguments."""
    calls: list[list[str]] = []

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=f"ans-{cmd[1]}",
            stderr="",
        )

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run)

    q_res = tools.graph_query("where is auth handled?")
    assert calls[-1] == ["graphify", "query", "where is auth handled?"]
    assert q_res == "ans-query"

    e_res = tools.graph_explain("AuthToken")
    assert calls[-1] == ["graphify", "explain", "AuthToken"]
    assert e_res == "ans-explain"

    p_res = tools.graph_path("Frontend", "Backend")
    assert calls[-1] == ["graphify", "path", "Frontend", "Backend"]
    assert p_res == "ans-path"


def test_timeout_expired_returns_timed_out(tmp_path: Any) -> None:
    """Verify subprocess.TimeoutExpired returns timeout message."""

    def mock_run(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=["graphify", "query"], timeout=300)

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run)
    assert tools._graphify("query", "test") == "graphify timed out."


def test_graph_update_missing_report_file(tmp_path: Any) -> None:
    """Verify graph_update returns note when GRAPH_REPORT.md is absent."""

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="done", stderr="")

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run)
    res = tools.graph_update()
    assert "(no GRAPH_REPORT.md found; run graph_build first)" in res


def test_graph_update_stall_without_notifier(tmp_path: Any) -> None:
    """Verify graph_update alerts correctly when notifier is None."""
    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_file = out_dir / "GRAPH_REPORT.md"
    report_file.write_text("static-content", encoding="utf-8")

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="done", stderr="")

    content_hash = hashlib.sha256(b"static-content").hexdigest()
    state = RunState(
        run_id="run-1",
        idea="test",
        graph_stalls=1,
        graph_last_hash=content_hash,
    )
    tools = GraphTools(project_dir=str(tmp_path), run=mock_run, notifier=None, state=state)
    res = tools.graph_update()
    assert state.graph_stalls == 2
    alert_msg = "The code graph has not changed for 2 rounds in a row. The build may be stuck."
    assert f"\n[!] ATTENTION: {alert_msg}" in res


def test_graph_tools_uses_resolved_graphify_binary(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Verify GraphTools passes the executable resolved by find_graphify()."""
    calls: list[list[str]] = []
    monkeypatch.setattr("core.graph_tools.find_graphify", lambda: "/custom/uv/bin/graphify")

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="ok", stderr="")

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run)
    assert tools.graph_query("hello") == "ok"
    assert calls == [["/custom/uv/bin/graphify", "query", "hello"]]


def test_format_graph_context_distills_nodes_and_edges() -> None:
    """Verify format_graph_context summarizes entries, changed files, core modules, and edges."""
    data = {
        "nodes": [
            {"id": "n_main", "label": "main", "source_file": "src/main.py"},
            {"id": "n_srv", "label": "Server", "source_file": "src/server.py"},
            {"id": "n_auth", "label": "verify_token", "source_file": "src/auth.py"},
            {"id": "n_db", "label": "Database", "source_file": "src/db.py"},
        ],
        "links": [
            {"source": "n_main", "target": "n_srv", "relation": "calls"},
            {"source": "n_srv", "target": "n_auth", "relation": "calls"},
            {"source": "n_srv", "target": "n_db", "relation": "uses"},
            {"source": "n_auth", "target": "n_db", "relation": "queries"},
            {"source": "n_srv", "target": "n_auth", "relation": "calls"},  # duplicate
        ],
    }

    out = format_graph_context(data, changed_files=["./src/auth.py"], max_chars=1200)
    assert "GRAPH CONTEXT: 4 nodes, 4 edges" in out
    assert "Changed: verify_token" in out
    assert "Entry points: main" in out
    assert "Core modules: src/server.py (3)" in out
    assert "- Server -[calls]-> verify_token" in out
    assert "- verify_token -[queries]-> Database" in out
    assert len(out) <= 1200


def test_format_graph_context_supports_edges_key_and_budget() -> None:
    """Verify edges alias and strict max_chars budgeting."""
    data = {
        "nodes": [{"id": f"n{i}", "label": f"Module{i}", "file": f"pkg/mod_{i}.py"} for i in range(20)],
        "edges": [{"source": f"n{i}", "target": f"n{i + 1}", "type": "imports"} for i in range(19)],
    }

    assert format_graph_context(data, max_chars=0) == ""
    tiny = format_graph_context(data, max_chars=25)
    assert len(tiny) <= 25
    assert tiny.startswith("GRAPH")

    capped = format_graph_context(data, max_chars=180)
    assert len(capped) <= 180
    assert capped.endswith("... (truncated)")


def test_format_graph_context_strips_report_boilerplate() -> None:
    """Verify markdown boilerplate is removed when formatting GRAPH_REPORT.md text."""
    report = (
        "<!-- auto generated -->\n"
        "# Graph Report\n"
        "Generated by Graphify 1.0\n"
        "---\n"
        "How to read this report: follow edges.\n"
        "Legend: -> means calls\n"
        "\n"
        "## Core Nodes\n"
        "- auth.py: 8 connections\n"
        "- server.py: 6 connections\n"
    )
    out = format_graph_context(report_text=report, max_chars=500)
    assert "auto generated" not in out
    assert "Generated by" not in out
    assert "How to read" not in out
    assert "Legend:" not in out
    assert "---" not in out
    assert "Core Nodes:" in out
    assert "- auth.py: 8 connections" in out


def test_load_graph_json_and_context_handle_missing_and_malformed(tmp_path: Any) -> None:
    """Verify plain-language errors for missing, empty, invalid, and wrong-shape graph JSON."""
    tools = GraphTools(project_dir=str(tmp_path))

    data, err = tools.load_graph_json()
    assert data is None
    assert err is not None and "graph_build" in err
    assert "graph_build" in tools.graph_context()

    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir()
    json_file = out_dir / "graph.json"

    json_file.write_text("   \n", encoding="utf-8")
    _, err = tools.load_graph_json()
    assert err is not None and "empty" in err and "graph_build" in err

    json_file.write_text("{not valid json", encoding="utf-8")
    _, err = tools.load_graph_json()
    assert err is not None and "malformed" in err and "line 1" in err
    assert "malformed" in tools.graph_context()

    json_file.write_text("[]", encoding="utf-8")
    _, err = tools.load_graph_json()
    assert err is not None and "JSON object" in err

    json_file.write_text('{"nodes": "oops", "links": []}', encoding="utf-8")
    _, err = tools.load_graph_json()
    assert err is not None and "'nodes'" in err and "list" in err

    json_file.write_text('{"nodes": [], "links": {}}', encoding="utf-8")
    _, err = tools.load_graph_json()
    assert err is not None and "'links'" in err and "list" in err

    # Valid JSON produces compact context
    json_file.write_text(
        '{"nodes": [{"id": "a", "label": "app", "source_file": "app.py"}], "links": []}',
        encoding="utf-8",
    )
    ctx = tools.graph_context(max_chars=200)
    assert "GRAPH CONTEXT: 1 nodes, 0 edges" in ctx


def test_graph_context_falls_back_to_report_when_json_missing(tmp_path: Any) -> None:
    """Verify graph_context falls back to GRAPH_REPORT.md when graph.json does not exist."""
    out_dir = tmp_path / "graphify-out"
    out_dir.mkdir()
    (out_dir / "GRAPH_REPORT.md").write_text("# Summary\nGenerated by Graphify\n- main.py\n", encoding="utf-8")

    tools = GraphTools(project_dir=str(tmp_path))
    ctx = tools.graph_context(max_chars=200)
    assert "Summary:" in ctx
    assert "- main.py" in ctx
    assert "Generated by" not in ctx


def test_cancel_stops_before_launch_and_between_steps(tmp_path: Any) -> None:
    """Verify kill switch prevents launching and stops graph_build/graph_update mid-sequence."""

    class FakeKill:
        def __init__(self, flag: bool = False) -> None:
            self.flag = flag

        def is_set(self) -> bool:
            return self.flag

    calls: list[list[str]] = []
    kill = FakeKill(flag=True)

    def mock_run(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="ok", stderr="")

    tools = GraphTools(project_dir=str(tmp_path), run=mock_run, kill=kill)
    assert tools._graphify("query", "x") == "graphify cancelled."
    assert calls == []

    # Trigger kill during the first step of graph_build
    kill.flag = False

    def cancel_on_first(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd)
        kill.flag = True
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="step1", stderr="")

    tools_mid = GraphTools(project_dir=str(tmp_path), run=cancel_on_first, kill=kill)
    res = tools_mid.graph_build()
    assert len(calls) == 1
    assert "graphify cancelled." in res

    # Trigger kill during graph_update first step
    calls.clear()
    kill.flag = False
    res_up = tools_mid.graph_update()
    assert len(calls) == 1
    assert "step1" in res_up


def test_process_tracker_launch_untrack_and_cancel_mid_run(tmp_path: Any) -> None:
    """Verify _run_interruptible registers/untracks with ProcessTracker and terminates on cancel."""

    class FakeKill:
        def __init__(self) -> None:
            self.flag = False

        def is_set(self) -> bool:
            return self.flag

    class FakeProc:
        def __init__(self, pid: int, outcomes: list[Any]) -> None:
            self.pid = pid
            self._outcomes = list(outcomes)
            self.terminated = False
            self.killed = False

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            if self._outcomes:
                nxt = self._outcomes.pop(0)
                if isinstance(nxt, BaseException):
                    raise nxt
                return nxt
            return ("", "")

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            self.killed = True

    class FakeTracker:
        def __init__(self, proc: FakeProc) -> None:
            self.proc = proc
            self.launched: list[tuple[list[str], str]] = []
            self.untracked: list[Any] = []

        def launch(self, cmd: list[str], *, label: str = "", **kwargs: Any) -> FakeProc:
            self.launched.append((cmd, label))
            return self.proc

        def untrack(self, proc: Any) -> bool:
            self.untracked.append(proc)
            return True

    # Normal completion tracks and untracks
    proc_ok = FakeProc(pid=101, outcomes=[("done output", "")])
    tracker_ok = FakeTracker(proc_ok)
    tools_ok = GraphTools(project_dir=str(tmp_path), process_tracker=tracker_ok, poll_interval=0.01)
    assert tools_ok.graph_query("hi") == "done output"
    assert tracker_ok.launched == [(["graphify", "query", "hi"], "graphify")]
    assert tracker_ok.untracked == [proc_ok]

    # Cancel mid-run terminates process and still untracks
    kill = FakeKill()

    class CancelProc(FakeProc):
        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            if not self.terminated:
                kill.flag = True
                raise subprocess.TimeoutExpired(cmd=["graphify"], timeout=timeout or 0.01)
            return ("", "")

    proc_cancel = CancelProc(pid=102, outcomes=[])
    tracker_cancel = FakeTracker(proc_cancel)
    tools_cancel = GraphTools(
        project_dir=str(tmp_path),
        kill=kill,
        process_tracker=tracker_cancel,
        poll_interval=0.01,
    )
    assert tools_cancel.graph_query("slow") == "graphify cancelled."
    assert proc_cancel.terminated is True
    assert tracker_cancel.untracked == [proc_cancel]


def test_interruptible_timeout_terminates_and_untracks(tmp_path: Any) -> None:
    """Verify timeout in _run_interruptible stops the process and returns timeout message."""

    class HangProc:
        def __init__(self) -> None:
            self.pid = 202
            self.terminated = False

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            if not self.terminated:
                raise subprocess.TimeoutExpired(cmd=["graphify"], timeout=timeout or 0.01)
            return ("", "")

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            pass

    class FakeTracker:
        def __init__(self, proc: HangProc) -> None:
            self.proc = proc
            self.untracked: list[Any] = []

        def launch(self, cmd: list[str], *, label: str = "", **kwargs: Any) -> HangProc:
            return self.proc

        def untrack(self, proc: Any) -> bool:
            self.untracked.append(proc)
            return True

    proc = HangProc()
    tracker = FakeTracker(proc)
    tools = GraphTools(project_dir=str(tmp_path), process_tracker=tracker, poll_interval=0.01)
    assert tools._graphify("query", "hang", timeout=0) == "graphify timed out."
    assert proc.terminated is True
    assert tracker.untracked == [proc]

