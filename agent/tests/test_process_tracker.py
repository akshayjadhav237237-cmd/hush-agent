"""Unit tests for ProcessTracker using a completely fake process table."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import pytest

from core.killswitch import KillSwitch
from core.process_tracker import ProcessTracker


@pytest.fixture(autouse=True)
def _isolate_self_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep os.getpid() away from hardcoded fake PIDs (100..9600) so Linux CI PIDs never collide."""
    monkeypatch.setattr(os, "getpid", lambda: 888888)


class FailSafeException(Exception):
    """Fake pyautogui FailSafeException matching type(exc).__name__."""


@dataclass
class FakeProcRecord:
    pid: int
    ppid: int
    name: str = "chrome.exe"
    alive: bool = True
    ignore_terminate: bool = False


class FakeProcessTable:
    """In-memory fake OS process table; never touches real OS processes."""

    def __init__(self, initial: list[FakeProcRecord] | None = None) -> None:
        self.procs: dict[int, FakeProcRecord] = {}
        self.terminated_calls: list[int] = []
        self.killed_calls: list[int] = []
        self.raise_lookup_on: set[int] = set()
        for rec in initial or []:
            self.procs[rec.pid] = rec

    def add(
        self,
        pid: int,
        ppid: int,
        name: str = "chrome.exe",
        *,
        alive: bool = True,
        ignore_terminate: bool = False,
    ) -> None:
        self.procs[pid] = FakeProcRecord(
            pid=pid,
            ppid=ppid,
            name=name,
            alive=alive,
            ignore_terminate=ignore_terminate,
        )

    def list_processes(self) -> list[tuple[int, int]]:
        return [(p.pid, p.ppid) for p in self.procs.values() if p.alive]

    def is_alive(self, pid: int) -> bool:
        rec = self.procs.get(pid)
        return bool(rec and rec.alive)

    def terminate_pid(self, pid: int) -> None:
        self.terminated_calls.append(pid)
        if pid in self.raise_lookup_on:
            raise ProcessLookupError(f"PID {pid} already exited")
        rec = self.procs.get(pid)
        if rec and not rec.ignore_terminate:
            rec.alive = False

    def kill_pid(self, pid: int) -> None:
        self.killed_calls.append(pid)
        if pid in self.raise_lookup_on:
            raise ProcessLookupError(f"PID {pid} already exited")
        rec = self.procs.get(pid)
        if rec:
            rec.alive = False


class FakePopen:
    """Fake Popen handle without spawning any real subprocess."""

    def __init__(self, pid: int, table: FakeProcessTable) -> None:
        self.pid = pid
        self._table = table
        self.returncode: int | None = None
        self.waited = False

    def poll(self) -> int | None:
        if not self._table.is_alive(self.pid):
            self.returncode = 0
            return 0
        return None

    def wait(self, timeout: float | None = None) -> int:
        self.waited = True
        return 0 if self.returncode is None else self.returncode


def _make_tracker(
    table: FakeProcessTable,
    *,
    kill: KillSwitch | None = None,
    grace_seconds: float = 0.2,
    atexit_hooks: list[Any] | None = None,
) -> ProcessTracker:
    registered = atexit_hooks if atexit_hooks is not None else []
    clock_state = {"t": 0.0}

    def fake_sleep(dt: float) -> None:
        clock_state["t"] += dt

    def fake_clock() -> float:
        return clock_state["t"]

    def fake_register(cb: Any) -> Any:
        registered.append(cb)
        return cb

    def fake_unregister(cb: Any) -> None:
        while cb in registered:
            registered.remove(cb)

    return ProcessTracker(
        kill=kill,
        grace_seconds=grace_seconds,
        poll_interval=0.05,
        list_processes=table.list_processes,
        terminate_pid=table.terminate_pid,
        kill_pid=table.kill_pid,
        is_alive=table.is_alive,
        sleep=fake_sleep,
        clock=fake_clock,
        atexit_register=fake_register,
        atexit_unregister=fake_unregister,
    )


def test_normal_exit_terminates_tracked_tree_and_spares_untracked_chrome() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=100, ppid=1, name="chrome.exe"),  # tracked Hush Chrome
            FakeProcRecord(pid=101, ppid=100, name="chrome.exe"),  # child renderer
            FakeProcRecord(pid=102, ppid=101, name="chrome.exe"),  # grandchild GPU/utility
            FakeProcRecord(pid=200, ppid=1, name="chrome.exe"),  # user's personal Chrome!
            FakeProcRecord(pid=201, ppid=200, name="chrome.exe"),  # personal Chrome child
        ]
    )
    atexit_cbs: list[Any] = []
    tracker = _make_tracker(table, atexit_hooks=atexit_cbs)

    with tracker:
        tracker.track(100, label="hush-chrome")
        assert len(atexit_cbs) == 1
        assert tracker.tracked_pids == frozenset({100})

    # Tracked tree terminated bottom-up (grandchild -> child -> root)
    assert table.terminated_calls == [102, 101, 100]
    assert not table.is_alive(100)
    assert not table.is_alive(101)
    assert not table.is_alive(102)

    # Untracked personal Chrome processes untouched
    assert table.is_alive(200)
    assert table.is_alive(201)
    assert 200 not in table.terminated_calls
    assert 201 not in table.terminated_calls
    assert tracker.last_cleanup_reason == "normal_exit"
    assert tracker.tracked_pids == frozenset()
    assert atexit_cbs == []


def test_exception_terminates_tracked_tree_and_propagates() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=300, ppid=1),
            FakeProcRecord(pid=301, ppid=300),
            FakeProcRecord(pid=999, ppid=1),  # untracked Chrome
        ]
    )
    tracker = _make_tracker(table)

    with pytest.raises(RuntimeError, match="boom"):
        with tracker:
            tracker.track(300)
            raise RuntimeError("boom")

    assert table.terminated_calls == [301, 300]
    assert not table.is_alive(300)
    assert not table.is_alive(301)
    assert table.is_alive(999)
    assert tracker.last_cleanup_reason == "exception"


def test_failsafe_exception_terminates_tracked_tree_and_propagates() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=400, ppid=1),
            FakeProcRecord(pid=401, ppid=400),
            FakeProcRecord(pid=450, ppid=1),  # untracked Chrome
        ]
    )
    tracker = _make_tracker(table)

    with pytest.raises(FailSafeException):
        with tracker:
            tracker.track(400)
            raise FailSafeException("mouse moved to corner")

    assert table.terminated_calls == [401, 400]
    assert not table.is_alive(400)
    assert not table.is_alive(401)
    assert table.is_alive(450)
    assert tracker.last_cleanup_reason == "failsafe"


def test_kill_switch_trigger_terminates_tracked_tree_immediately() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=500, ppid=1),
            FakeProcRecord(pid=501, ppid=500),
            FakeProcRecord(pid=502, ppid=500),
            FakeProcRecord(pid=600, ppid=1),  # untracked Chrome
        ]
    )
    kill = KillSwitch()
    tracker = _make_tracker(table, kill=kill)

    with tracker:
        tracker.track(500)
        assert table.is_alive(500)
        kill.trigger()

        # Terminated immediately upon kill switch trigger before exiting `with`
        assert not table.is_alive(500)
        assert not table.is_alive(501)
        assert not table.is_alive(502)
        assert tracker.last_cleanup_reason == "kill_switch"

    assert set(table.terminated_calls) == {500, 501, 502}
    assert table.is_alive(600)


def test_atexit_safety_net_terminates_tracked_tree_without_context_manager() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=700, ppid=1),
            FakeProcRecord(pid=701, ppid=700),
            FakeProcRecord(pid=800, ppid=1),  # untracked Chrome
        ]
    )
    atexit_cbs: list[Any] = []
    tracker = _make_tracker(table, atexit_hooks=atexit_cbs)

    tracker.track(700)
    assert len(atexit_cbs) == 1
    assert table.is_alive(700)

    # Simulate Python interpreter shutdown invoking the registered atexit callback
    atexit_cbs[0]()

    assert table.terminated_calls == [701, 700]
    assert not table.is_alive(700)
    assert not table.is_alive(701)
    assert table.is_alive(800)
    assert tracker.last_cleanup_reason == "atexit"

    # Calling atexit again is an idempotent no-op
    atexit_cbs[0]()
    assert table.terminated_calls == [701, 700]


def test_already_exited_pids_and_lookup_race_do_not_raise() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=900, ppid=1, alive=False),
            FakeProcRecord(pid=901, ppid=1, alive=True),
        ]
    )
    table.raise_lookup_on.add(901)
    tracker = _make_tracker(table)

    with tracker:
        tracker.track(900)
        tracker.track(901)
        tracker.track(99999)  # non-existent PID

    assert 900 not in table.terminated_calls
    assert 99999 not in table.terminated_calls
    assert table.terminated_calls == [901]
    assert tracker.tracked_pids == frozenset()


def test_force_kill_fallback_when_process_ignores_terminate() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=1100, ppid=1, ignore_terminate=True),
            FakeProcRecord(pid=1101, ppid=1100, ignore_terminate=False),
            FakeProcRecord(pid=1200, ppid=1),  # untracked Chrome
        ]
    )
    tracker = _make_tracker(table, grace_seconds=0.15)

    with tracker:
        tracker.track(1100)

    assert table.terminated_calls == [1101, 1100]
    # Only the stubborn root 1100 required force-kill
    assert table.killed_calls == [1100]
    assert not table.is_alive(1100)
    assert not table.is_alive(1101)
    assert table.is_alive(1200)


def test_launch_tracks_popen_and_ignores_invalid_or_self_pids() -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=1300, ppid=1),
            FakeProcRecord(pid=1301, ppid=1300),
            FakeProcRecord(pid=1400, ppid=1),
        ]
    )
    fake_proc = FakePopen(1300, table)

    tracker = ProcessTracker(
        grace_seconds=0.1,
        poll_interval=0.05,
        list_processes=table.list_processes,
        terminate_pid=table.terminate_pid,
        kill_pid=table.kill_pid,
        is_alive=table.is_alive,
        sleep=lambda _: None,
        popen_fn=lambda cmd, **kw: fake_proc,
        register_atexit=False,
    )

    with tracker:
        assert tracker.track(0) is None
        assert tracker.track(-5) is None
        assert tracker.track(True) is None
        assert tracker.track(os.getpid()) is None
        proc = tracker.launch(["mock-chrome", "--headless"], label="chrome")
        assert proc is fake_proc
        assert tracker.tracked_pids == frozenset({1300})

    assert table.terminated_calls == [1301, 1300]
    assert fake_proc.waited is True
    assert table.is_alive(1400)


def test_cycle_in_process_table_does_not_hang() -> None:
    # Defensive check against cyclic ppid data in process tables
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=1500, ppid=1501),
            FakeProcRecord(pid=1501, ppid=1500),
        ]
    )
    tracker = _make_tracker(table)
    with tracker:
        tracker.track(1500)

    assert set(table.terminated_calls) == {1500, 1501}
    assert not table.is_alive(1500)
    assert not table.is_alive(1501)


# ---------------------------------------------------------------------------
# BrowserDriver + ProcessTracker integration tests (pure fake process table)
# ---------------------------------------------------------------------------


def _patch_fake_chrome_and_playwright(
    monkeypatch: pytest.MonkeyPatch,
    table: FakeProcessTable,
    pids_to_spawn: list[int],
    *,
    connect_side_effect: Any = None,
    connected_flag: list[bool] | None = None,
) -> dict[str, Any]:
    """Patch chrome discovery, subprocess.Popen, and playwright.sync_api without real Chrome."""
    import subprocess
    import sys
    from types import ModuleType

    spawned_cmds: list[list[str]] = []
    spawned_procs: list[FakePopen] = []
    browsers: list[Any] = []
    playwrights: list[Any] = []
    queue = list(pids_to_spawn)

    def fake_popen(cmd: list[str], **kwargs: Any) -> FakePopen:
        spawned_cmds.append(list(cmd))
        pid = queue.pop(0)
        table.add(pid, ppid=1, name="chrome.exe")
        table.add(pid + 1, ppid=pid, name="chrome.exe")
        proc = FakePopen(pid, table)
        spawned_procs.append(proc)
        return proc

    class FakeBrowser:
        def __init__(self) -> None:
            self.closed = False
            self.contexts: list[Any] = []

        def is_connected(self) -> bool:
            if connected_flag is not None:
                return connected_flag[0]
            return not self.closed

        def close(self) -> None:
            self.closed = True

    class FakeChromium:
        def connect_over_cdp(self, url: str) -> FakeBrowser:
            if connect_side_effect is not None:
                if callable(connect_side_effect):
                    res = connect_side_effect()
                    if isinstance(res, BaseException):
                        raise res
                elif isinstance(connect_side_effect, BaseException):
                    raise connect_side_effect
            b = FakeBrowser()
            browsers.append(b)
            return b

    class FakePlaywrightInstance:
        def __init__(self) -> None:
            self.chromium = FakeChromium()
            self.stopped = False

        def stop(self) -> None:
            self.stopped = True

    class FakeSyncPlaywrightCM:
        def start(self) -> FakePlaywrightInstance:
            pw = FakePlaywrightInstance()
            playwrights.append(pw)
            return pw

    fake_sync_api = ModuleType("playwright.sync_api")
    fake_sync_api.sync_playwright = lambda: FakeSyncPlaywrightCM()  # type: ignore[attr-defined]
    fake_pw_pkg = ModuleType("playwright")
    fake_pw_pkg.sync_api = fake_sync_api  # type: ignore[attr-defined]

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr("core.browser_driver.find_chrome_binary", lambda: "mock_chrome.exe")
    monkeypatch.setitem(sys.modules, "playwright", fake_pw_pkg)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake_sync_api)

    return {
        "cmds": spawned_cmds,
        "procs": spawned_procs,
        "browsers": browsers,
        "playwrights": playwrights,
    }


def _make_driver(
    table: FakeProcessTable,
    tmp_path: Any,
    *,
    kill: KillSwitch | None = None,
    atexit_hooks: list[Any] | None = None,
) -> Any:
    from core.browser_driver import BrowserDriver

    tracker = _make_tracker(table, kill=kill, atexit_hooks=atexit_hooks)
    clock_state = {"t": 0.0}

    def fake_sleep(dt: float) -> None:
        clock_state["t"] += dt

    return BrowserDriver(
        profile_dir=str(tmp_path / "chrome-profile"),
        port=9222,
        kill=kill,
        sleep=fake_sleep,
        clock=lambda: clock_state["t"],
        process_tracker=tracker,
    )


def test_browser_driver_context_manager_normal_exit_spares_unrelated_chrome(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    table = FakeProcessTable(
        [
            FakeProcRecord(pid=9000, ppid=1, name="chrome.exe"),  # user's unrelated Chrome
            FakeProcRecord(pid=9001, ppid=9000, name="chrome.exe"),
        ]
    )
    atexit_cbs: list[Any] = []
    state = _patch_fake_chrome_and_playwright(monkeypatch, table, [2000])
    driver = _make_driver(table, tmp_path, atexit_hooks=atexit_cbs)

    with driver:
        browser = driver.ensure_browser()
        assert browser is state["browsers"][0]
        assert "--hide-crash-restore-bubble" in state["cmds"][0]
        assert table.is_alive(2000)
        assert table.is_alive(2001)

    assert state["browsers"][0].closed is True
    assert state["playwrights"][0].stopped is True
    assert not table.is_alive(2000)
    assert not table.is_alive(2001)
    assert table.terminated_calls == [2001, 2000]
    assert table.is_alive(9000)
    assert table.is_alive(9001)
    assert atexit_cbs == []


def test_browser_driver_context_manager_exception_and_failsafe_cleanup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    table = FakeProcessTable([FakeProcRecord(pid=9100, ppid=1)])
    _patch_fake_chrome_and_playwright(monkeypatch, table, [2100, 2200])

    # 1. Standard exception
    driver1 = _make_driver(table, tmp_path)
    with pytest.raises(RuntimeError, match="step failed"):
        with driver1:
            driver1.ensure_browser()
            raise RuntimeError("step failed")

    assert not table.is_alive(2100)
    assert not table.is_alive(2101)
    assert driver1._tracker.last_cleanup_reason == "exception"

    # 2. FailSafeException inside context block
    driver2 = _make_driver(table, tmp_path)
    with pytest.raises(FailSafeException):
        with driver2:
            driver2.ensure_browser()
            raise FailSafeException("corner slam")

    assert not table.is_alive(2200)
    assert not table.is_alive(2201)
    assert driver2._tracker.last_cleanup_reason == "failsafe"
    assert table.is_alive(9100)


def test_browser_driver_close_never_swallows_failsafe_from_playwright(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    table = FakeProcessTable([FakeProcRecord(pid=9200, ppid=1)])
    state = _patch_fake_chrome_and_playwright(monkeypatch, table, [2300])
    driver = _make_driver(table, tmp_path)

    with pytest.raises(FailSafeException):
        with driver:
            browser = driver.ensure_browser()

            def boom_close() -> None:
                raise FailSafeException("failsafe during browser close")

            browser.close = boom_close  # type: ignore[method-assign]

    # Chrome and playwright were STILL cleaned up before FailSafeException propagated
    assert state["playwrights"][0].stopped is True
    assert not table.is_alive(2300)
    assert not table.is_alive(2301)
    assert table.is_alive(9200)


def test_browser_driver_killswitch_and_atexit_cleanup(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    table = FakeProcessTable([FakeProcRecord(pid=9300, ppid=1)])
    _patch_fake_chrome_and_playwright(monkeypatch, table, [2400, 2500])

    # 1. KillSwitch triggers cleanup immediately inside `with`
    kill = KillSwitch()
    driver1 = _make_driver(table, tmp_path, kill=kill)
    with driver1:
        driver1.ensure_browser()
        assert table.is_alive(2400)
        kill.trigger()
        assert not table.is_alive(2400)
        assert not table.is_alive(2401)
        assert driver1._tracker.last_cleanup_reason == "kill_switch"

    # 2. Without `with`, atexit safety net cleans up launched Chrome
    atexit_cbs: list[Any] = []
    driver2 = _make_driver(table, tmp_path, atexit_hooks=atexit_cbs)
    driver2.ensure_browser()
    assert len(atexit_cbs) == 1
    assert table.is_alive(2500)
    atexit_cbs[0]()
    assert not table.is_alive(2500)
    assert not table.is_alive(2501)
    assert table.is_alive(9300)


def test_ensure_browser_relaunches_when_stale_or_disconnected(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    table = FakeProcessTable([FakeProcRecord(pid=9400, ppid=1)])
    connected = [True]
    state = _patch_fake_chrome_and_playwright(monkeypatch, table, [2600, 2700, 2800], connected_flag=connected)
    driver = _make_driver(table, tmp_path)

    with driver:
        b1 = driver.ensure_browser()
        # Still healthy -> returns existing browser without launching again
        assert driver.ensure_browser() is b1
        assert len(state["procs"]) == 1

        # Case A: Playwright reports disconnected -> closes old and relaunches
        connected[0] = False
        b2 = driver.ensure_browser()
        assert b2 is not b1
        assert b1.closed is True
        assert not table.is_alive(2600)
        assert not table.is_alive(2601)
        assert table.is_alive(2700)

        # Case B: Process exited (poll() != None) -> closes stale and relaunches
        connected[0] = True
        table.procs[2700].alive = False
        b3 = driver.ensure_browser()
        assert b3 is not b2
        assert b2.closed is True
        assert not table.is_alive(2701)
        assert table.is_alive(2800)

    assert not table.is_alive(2800)
    assert not table.is_alive(2801)
    assert table.is_alive(9400)


def test_ensure_browser_cleans_up_on_keyboard_interrupt_and_cdp_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    table = FakeProcessTable([FakeProcRecord(pid=9500, ppid=1)])

    # 1. KeyboardInterrupt during CDP connect
    state1 = _patch_fake_chrome_and_playwright(
        monkeypatch,
        table,
        [2900],
        connect_side_effect=KeyboardInterrupt("ctrl-c"),
    )
    driver1 = _make_driver(table, tmp_path)
    with pytest.raises(KeyboardInterrupt):
        driver1.ensure_browser()

    assert state1["playwrights"][0].stopped is True
    assert not table.is_alive(2900)
    assert not table.is_alive(2901)
    assert driver1._proc is None
    assert driver1._browser is None

    # 2. RuntimeError during CDP connect
    state2 = _patch_fake_chrome_and_playwright(
        monkeypatch,
        table,
        [3000],
        connect_side_effect=RuntimeError("cdp refused"),
    )
    driver2 = _make_driver(table, tmp_path)
    with pytest.raises(RuntimeError, match="cdp refused"):
        driver2.ensure_browser()

    assert state2["playwrights"][0].stopped is True
    assert not table.is_alive(3000)
    assert not table.is_alive(3001)
    assert table.is_alive(9500)


def test_run_doctor_ui_calls_close_when_ensure_browser_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core import browser_driver

    events: list[str] = []

    class FakeDoctorDriver:
        def __init__(self) -> None:
            self.port = 9222
            self.profile_dir = "mock-profile"

        def ensure_browser(self) -> Any:
            events.append("ensure_browser")
            raise RuntimeError("cdp failed")

        def close(self) -> None:
            events.append("close")

    monkeypatch.setattr(browser_driver, "BrowserDriver", FakeDoctorDriver)
    monkeypatch.setattr(browser_driver, "load_selectors", lambda: {})

    rc = browser_driver.run_doctor_ui()
    assert rc == 1
    assert events == ["ensure_browser", "close"]

    # Also verify close runs when ensure_browser raises KeyboardInterrupt
    events.clear()

    class FakeDoctorInterruptDriver(FakeDoctorDriver):
        def ensure_browser(self) -> Any:
            events.append("ensure_browser")
            raise KeyboardInterrupt()

    monkeypatch.setattr(browser_driver, "BrowserDriver", FakeDoctorInterruptDriver)
    with pytest.raises(KeyboardInterrupt):
        browser_driver.run_doctor_ui()
    assert events == ["ensure_browser", "close"]


def test_antigravity_open_workspace_tracks_and_close_cleans_only_tracked_subtree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """AntigravityDriver.open_workspace tracks spawned PIDs; close() cleans only that subtree."""
    import subprocess
    from unittest.mock import MagicMock

    from core import antigravity_driver as ag_mod

    unrelated_pid = 9600
    table = FakeProcessTable([FakeProcRecord(pid=unrelated_pid, ppid=1, name="Antigravity.exe")])
    tracker = _make_tracker(table)

    def _fake_popen(cmd: list[str], **kwargs: Any) -> FakePopen:
        table.add(4000, ppid=1, name="Antigravity.exe")
        table.add(4001, ppid=4000, name="Antigravity.exe")
        return FakePopen(4000, table)

    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "mock_ag.exe")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    desk = MagicMock()
    desk.kill = None
    desk.focus_window.return_value = "Focused window: proj - Antigravity"
    ag = ag_mod.AntigravityDriver(
        desk,
        process_tracker=tracker,
        sleep=lambda _dt: None,
        clock=lambda: 0.0,
        pyautogui=False,
    )

    proj = tmp_path / "proj"
    res = ag.open_workspace(str(proj))
    assert "Opened" in res
    assert tracker.tracked_pids == frozenset({4000})

    ag.close()
    assert ag._proc is None
    assert tracker.tracked_pids == frozenset()
    assert not table.is_alive(4000)
    assert not table.is_alive(4001)
    assert table.terminated_calls == [4001, 4000]
    assert table.is_alive(unrelated_pid)


def test_selftest_check_antigravity_calls_close_on_midway_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """selftest.check_antigravity() calls ag.close() in finally even when submit_prompt fails midway."""
    from unittest.mock import MagicMock

    from core import antigravity_driver as ag_mod
    from core import selftest

    events: list[str] = []

    class FakeAg:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def open_workspace(self, folder: str) -> str:
            events.append("open_workspace")
            return "Opened"

        def submit_prompt(self, prompt: str) -> str:
            events.append("submit_prompt")
            raise RuntimeError("midway failure")

        def close(self) -> None:
            events.append("close")

    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "mock_ag.exe")
    monkeypatch.setattr(ag_mod, "AntigravityDriver", FakeAg)
    monkeypatch.setattr(selftest, "_ask", lambda _msg: "ok")
    monkeypatch.setattr("core.dpi.make_dpi_aware", lambda: "dpi-ok")
    monkeypatch.setattr("core.desktop_tools.DesktopTools", lambda **kw: MagicMock())

    results = selftest.check_antigravity()
    assert len(results) == 1
    assert results[0].status == selftest.FAIL
    assert events == ["open_workspace", "submit_prompt", "close"]
