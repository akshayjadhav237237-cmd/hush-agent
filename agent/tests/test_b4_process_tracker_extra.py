"""Extra behaviour tests for core.process_tracker (POSIX helpers, self-PID guards, error isolation)."""

from __future__ import annotations

import os
import signal
import types
from pathlib import Path
from typing import Any

from core import process_tracker as pt


def test_posix_list_processes_parses_proc_stat_with_parens_and_spaces(monkeypatch: Any, tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    (proc_root / "101").mkdir(parents=True)
    (proc_root / "101" / "stat").write_text("101 (chrome (main)) S 1 101 101\n", encoding="utf-8")
    (proc_root / "202").mkdir(parents=True)
    (proc_root / "202" / "stat").write_text("202 (helper) R 101 101 101\n", encoding="utf-8")
    (proc_root / "bad").mkdir(parents=True)
    (proc_root / "303").mkdir(parents=True)
    (proc_root / "303" / "stat").write_text("corrupt line without rparen", encoding="utf-8")

    real_isdir = os.path.isdir
    real_listdir = os.listdir
    real_open = open

    monkeypatch.setattr(os.path, "isdir", lambda p: True if p == "/proc" else real_isdir(p))
    monkeypatch.setattr(os, "listdir", lambda p: real_listdir(proc_root) if p == "/proc" else real_listdir(p))

    def fake_open(path: Any, *args: Any, **kwargs: Any) -> Any:
        s = str(path)
        if s.startswith("/proc/"):
            return real_open(proc_root / s[len("/proc/") :], *args, **kwargs)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", fake_open)
    pairs = pt._posix_list_processes()
    assert (101, 1) in pairs
    assert (202, 101) in pairs
    assert len(pairs) == 2


def test_posix_list_processes_falls_back_to_ps(monkeypatch: Any) -> None:
    monkeypatch.setattr(os.path, "isdir", lambda _p: False)
    monkeypatch.setattr(
        pt.subprocess,
        "check_output",
        lambda *_a, **_kw: "  400   1\n  401 400\nbad line\n",
    )
    assert pt._posix_list_processes() == [(400, 1), (401, 400)]

    def boom(*_a: Any, **_kw: Any) -> str:
        raise RuntimeError("ps missing")

    monkeypatch.setattr(pt.subprocess, "check_output", boom)
    assert pt._posix_list_processes() == []


def test_posix_is_alive_and_signal_self_pid_guard(monkeypatch: Any) -> None:
    assert pt._posix_is_alive(0) is False
    assert pt._posix_is_alive(-5) is False

    seen: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        seen.append((pid, sig))
        if pid == 9001:
            raise ProcessLookupError()
        if pid == 9002:
            raise PermissionError()
        if pid == 9003:
            raise OSError("einval")

    monkeypatch.setattr(os, "kill", fake_kill)
    assert pt._posix_is_alive(9001) is False
    assert pt._posix_is_alive(9002) is True
    assert pt._posix_is_alive(9003) is False
    assert pt._posix_is_alive(9004) is True

    seen.clear()
    pt._posix_signal_pid(os.getpid(), signal.SIGTERM)
    pt._posix_signal_pid(0, signal.SIGTERM)
    pt._posix_signal_pid(9001, signal.SIGTERM)
    assert seen == [(9001, signal.SIGTERM)]


def test_tracker_error_isolation_and_proc_method_fallback() -> None:
    def failing_list() -> list[tuple[int, int]]:
        raise RuntimeError("table failed")

    def failing_alive(_pid: int) -> bool:
        raise RuntimeError("probe failed")

    tracker = pt.ProcessTracker(
        list_processes=failing_list,
        is_alive=failing_alive,
        register_atexit=False,
    )
    assert tracker._safe_list_processes() == []
    assert tracker._is_pid_alive(os.getpid()) is False
    assert tracker._is_pid_alive(0) is False
    assert tracker._is_pid_alive(44444) is False

    called: list[str] = []
    fake_proc = types.SimpleNamespace(
        pid=55555,
        poll=lambda: None,
        terminate=lambda: called.append("term"),
        kill=lambda: called.append("kill"),
    )
    entry = pt._TrackedEntry(pid=55555, label="test", proc=fake_proc, own_pgroup=False)
    tracker._signal_one(os.getpid(), entry, force=False)
    assert called == []
    tracker._signal_one(55555, entry, force=False)
    tracker._signal_one(55555, entry, force=True)
    assert called == ["term", "kill"]

    exited_proc = types.SimpleNamespace(pid=66666, poll=lambda: 0)
    exited_entry = pt._TrackedEntry(pid=66666, label="done", proc=exited_proc, own_pgroup=False)
    assert tracker._is_pid_alive(66666, entry=exited_entry) is False
