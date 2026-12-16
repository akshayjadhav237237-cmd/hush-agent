"""Behaviour tests for core.antigravity_driver (T1: errors, cleanup, focus fallbacks, waits, calibration)."""

from __future__ import annotations

import json
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from core import antigravity_driver as ag
from core.constants import EXIT_KILL
from core.notify import HumanGateHalt
from core.ui_locator import Box


class FailSafeException(Exception):
    """Fake pyautogui FailSafeException matching core.killswitch.is_failsafe."""


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, dt: float) -> None:
        self.now += dt


class FakeKill:
    def __init__(self, killed: bool = False, trip_after_sleeps: int | None = None) -> None:
        self._killed = killed
        self._trip_after = trip_after_sleeps
        self.checks = 0

    def is_set(self) -> bool:
        self.checks += 1
        return self._killed

    def is_killed(self) -> bool:
        return self.is_set()


def _make_desktop(focus_results: list[str] | None = None) -> MagicMock:
    d = MagicMock()
    d.focus_window.side_effect = list(focus_results or ["Focused window: Antigravity"])
    d.click = MagicMock()
    d.click_physical = MagicMock()
    d.press_keys = MagicMock()
    d.paste_any = MagicMock(return_value="Pasted")
    d.screenshot_png = MagicMock(return_value=b"png")
    d.gw = None
    return d


def test_open_workspace_kill_before_missing_exe_and_kill_during_wait(monkeypatch: Any, tmp_path: Path) -> None:
    audit = MagicMock()
    clk = FakeClock()
    d = _make_desktop()

    # 1. Pre-killed stops before looking for exe or launching subprocess.
    drv_pre = ag.AntigravityDriver(d, audit=audit, kill=FakeKill(killed=True), clock=clk, sleep=clk.advance)
    out = drv_pre.open_workspace(str(tmp_path / "proj"))
    assert "Aborted" in out
    audit.log.assert_any_call("antigravity_open_aborted_kill", folder=str(tmp_path / "proj"))

    # 2. Missing executable raises FileNotFoundError.
    monkeypatch.setattr(ag, "find_antigravity_exe", lambda: None)
    drv_no_exe = ag.AntigravityDriver(d, audit=audit, kill=FakeKill(killed=False), clock=clk, sleep=clk.advance)
    with pytest.raises(FileNotFoundError):
        drv_no_exe.open_workspace(str(tmp_path / "proj"))

    # 3. Kill triggered during the 3s settle calls close(kill_switch) and cleans up.
    fake_proc = MagicMock(pid=99111)
    fake_proc.poll.return_value = None
    kill = FakeKill(killed=False)
    sleeps = 0

    def advancing_sleep(dt: float) -> None:
        nonlocal sleeps
        sleeps += 1
        clk.advance(dt)
        if sleeps >= 1:
            kill._killed = True

    monkeypatch.setattr(ag, "find_antigravity_exe", lambda: r"C:\Fake\Antigravity.exe")
    monkeypatch.setattr(ag.subprocess, "Popen", lambda *a, **kw: fake_proc)
    drv_mid = ag.AntigravityDriver(d, audit=audit, kill=kill, clock=clk, sleep=advancing_sleep)
    drv_mid._tracker = MagicMock()
    drv_mid._tracker.tracked_pids = {99111}
    msg = drv_mid.open_workspace(str(tmp_path / "proj2"))
    assert "Aborted" in msg
    drv_mid._tracker.close.assert_called_once_with(reason="kill_switch")


def test_context_manager_reasons_and_untracked_proc_kill_fallback() -> None:
    d = _make_desktop()
    clk = FakeClock()
    kill = FakeKill(killed=False)

    # Normal exit
    with ag.AntigravityDriver(d, kill=kill, clock=clk, sleep=clk.advance) as drv:
        drv._tracker = MagicMock()
        drv._tracker.tracked_pids = set()
    drv._tracker.close.assert_called_once_with(reason="normal_exit")

    # Exception maps to "exception", FailSafe maps to "failsafe", and untracked proc falls back to .kill().
    bad_proc = MagicMock(pid=88111)
    bad_proc.terminate.side_effect = OSError("term failed")
    with pytest.raises(RuntimeError):
        with ag.AntigravityDriver(d, kill=kill, clock=clk, sleep=clk.advance) as drv2:
            drv2._tracker = MagicMock()
            drv2._tracker.tracked_pids = set()
            drv2._proc = bad_proc
            raise RuntimeError("boom")
    drv2._tracker.close.assert_called_once_with(reason="exception")
    bad_proc.kill.assert_called_once()

    with pytest.raises(FailSafeException):
        with ag.AntigravityDriver(d, kill=kill, clock=clk, sleep=clk.advance) as drv3:
            drv3._tracker = MagicMock()
            drv3._tracker.tracked_pids = set()
            raise FailSafeException("corner")
    drv3._tracker.close.assert_called_once_with(reason="failsafe")

    # Kill exit
    kill._killed = True
    with ag.AntigravityDriver(d, kill=kill, clock=clk, sleep=clk.advance) as drv4:
        drv4._tracker = MagicMock()
        drv4._tracker.tracked_pids = set()
    drv4._tracker.close.assert_called_once_with(reason="kill_switch")


def test_focus_agent_input_strategies_calibration_hotkey_and_ask_human_halt() -> None:
    clk = FakeClock()
    audit = MagicMock()

    # 1. Locator hit clicks box center via click_physical.
    d1 = _make_desktop(["Focused window: Antigravity"])
    drv1 = ag.AntigravityDriver(
        d1,
        audit=audit,
        kill=FakeKill(),
        clock=clk,
        sleep=clk.advance,
        locator=lambda: (Box(100, 700, 500, 760, label="Chat"), "uia"),
    )
    assert drv1.focus_agent_input() is True
    assert drv1.last_locate_strategy == "uia"
    d1.click_physical.assert_called_once_with(300, 730)

    # 2. Locator misses -> falls back to calibrated coordinates.
    d2 = _make_desktop(["Focused window: Antigravity"])
    drv2 = ag.AntigravityDriver(
        d2,
        kill=FakeKill(),
        clock=clk,
        sleep=clk.advance,
        locator=lambda: None,
    )
    drv2.calibration = {"agent_input": {"x": 640, "y": 820, "calibrated": True, "hotkey": "ctrl+l"}}
    assert drv2.focus_agent_input() is True
    assert drv2.last_locate_strategy == "calibration"
    d2.click_physical.assert_called_once_with(640, 820)

    # 3. Locator misses & uncalibrated -> relies on hotkey only.
    d3 = _make_desktop(["Focused window: Antigravity"])
    drv3 = ag.AntigravityDriver(
        d3,
        audit=audit,
        kill=FakeKill(),
        clock=clk,
        sleep=clk.advance,
        locator=lambda: None,
    )
    drv3.calibration = {"agent_input": {"hotkey": "ctrl+l", "calibrated": False}}
    assert drv3.focus_agent_input() is True
    assert drv3.last_locate_strategy == "hotkey-only"
    d3.click_physical.assert_not_called()

    # 4. Window missing on both attempts: asks human, and "DENIED: ..." raises HumanGateHalt.
    d4 = _make_desktop(["no window"] * 6)
    drv4 = ag.AntigravityDriver(
        d4,
        audit=audit,
        kill=FakeKill(),
        clock=clk,
        sleep=clk.advance,
        ask_human=lambda _m: "DENIED: no stdin",
    )
    with pytest.raises(HumanGateHalt):
        drv4.focus_agent_input()
    assert d4.screenshot_png.call_count == 1

    # 5. Window missing and no ask_human -> RuntimeError.
    d5 = _make_desktop(["no window"] * 6)
    drv5 = ag.AntigravityDriver(d5, kill=FakeKill(), clock=clk, sleep=clk.advance)
    with pytest.raises(RuntimeError, match="Cannot focus Antigravity"):
        drv5.focus_agent_input()


def test_minimize_window_and_submit_prompt_background_and_locator_failsafe() -> None:
    clk = FakeClock()
    win = MagicMock()
    d = _make_desktop(["Focused window: Antigravity"])
    d.gw = types.SimpleNamespace(getWindowsWithTitle=MagicMock(return_value=[win]))

    drv = ag.AntigravityDriver(
        d,
        audit=MagicMock(),
        kill=FakeKill(),
        clock=clk,
        sleep=clk.advance,
        background=True,
        locator=lambda: (Box(100, 700, 500, 760, label="Chat"), "uia"),
    )
    res = drv.submit_prompt("Build index.html")
    assert res == "Pasted"
    win.minimize.assert_called_once()

    # Locator raising FailSafeException propagates cleanly instead of being swallowed as None.
    def boom_locator() -> Any:
        raise FailSafeException("corner")

    drv._locator = boom_locator
    with pytest.raises(FailSafeException):
        drv._locate_input()

    # minimize_window propagates FailSafeException if gw raises it.
    win.minimize.side_effect = FailSafeException("corner")
    with pytest.raises(FailSafeException):
        drv.minimize_window()


def test_wait_completion_stable_timeout_escalation_and_kill(tmp_path: Path) -> None:
    proj = tmp_path / "app"
    proj.mkdir()
    (proj / "main.py").write_text("print(1)\n", encoding="utf-8")

    # 1. Quiet directory reaches stable_seconds and returns True.
    clk1 = FakeClock()
    drv1 = ag.AntigravityDriver(_make_desktop(), kill=FakeKill(), clock=clk1, sleep=clk1.advance)
    assert drv1.wait_completion(str(proj), stable_seconds=2, timeout_seconds=10) is True

    # 2. Mtime updates every sleep until timeout, then ask_human confirms finish ("y" -> True, "n" -> False).
    clk2 = FakeClock()
    d2 = _make_desktop()
    drv2 = ag.AntigravityDriver(
        d2,
        kill=FakeKill(),
        clock=clk2,
        sleep=clk2.advance,
        ask_human=lambda _m: "y",
    )
    mt_vals = [1.0, 2.0, 3.0, 4.0]
    drv2._latest_mtime = lambda _p: mt_vals.pop(0) if mt_vals else 99.0  # type: ignore[method-assign]
    assert drv2.wait_completion(str(proj), stable_seconds=5, timeout_seconds=2) is True

    drv2.ask_human = lambda _m: "n"
    mt_vals2 = [10.0, 11.0, 12.0]
    drv2._latest_mtime = lambda _p: mt_vals2.pop(0) if mt_vals2 else 88.0  # type: ignore[method-assign]
    assert drv2.wait_completion(str(proj), stable_seconds=5, timeout_seconds=1) is False

    # 3. Kill during wait returns False and logs abort.
    clk3 = FakeClock()
    audit3 = MagicMock()
    kill3 = FakeKill(killed=True)
    drv3 = ag.AntigravityDriver(_make_desktop(), audit=audit3, kill=kill3, clock=clk3, sleep=clk3.advance)
    assert drv3.wait_completion(str(proj), stable_seconds=2, timeout_seconds=10) is False
    audit3.log.assert_called_once_with("antigravity_wait_aborted_kill", project_dir=str(proj))


def test_run_calibration_saves_coords_and_aborts_on_kill(monkeypatch: Any, tmp_path: Path) -> None:
    cal_file = tmp_path / "calibration.json"
    monkeypatch.setattr(ag, "CALIBRATION_PATH", str(cal_file))
    monkeypatch.setattr(ag, "make_dpi_aware", lambda: None)

    clk = FakeClock()
    positions = [types.SimpleNamespace(x=123, y=456), types.SimpleNamespace(x=789, y=321)]
    fake_pya = types.SimpleNamespace(
        FAILSAFE=True,
        failSafeCheck=lambda: None,
        position=lambda: positions.pop(0),
    )

    rc = ag.run_calibration(
        kill=FakeKill(killed=False),
        sleep=clk.advance,
        clock=clk,
        pyautogui_module=fake_pya,
        countdown_seconds=1,
    )
    assert rc == 0
    saved = json.loads(cal_file.read_text(encoding="utf-8"))
    assert saved["agent_input"] == {"hotkey": "ctrl+l", "x": 123, "y": 456, "calibrated": True}
    assert saved["editor_area"] == {"x": 789, "y": 321, "calibrated": True}

    # Kill during calibration aborts with EXIT_KILL without overwriting calibration.json.
    rc_kill = ag.run_calibration(
        kill=FakeKill(killed=True),
        sleep=clk.advance,
        clock=clk,
        pyautogui_module=fake_pya,
        countdown_seconds=2,
    )
    assert rc_kill == EXIT_KILL

    # FailSafeException during countdown propagates without swallowing.
    def failsafe_check() -> None:
        raise FailSafeException("corner")

    bad_pya = types.SimpleNamespace(FAILSAFE=True, failSafeCheck=failsafe_check, position=lambda: None)
    with pytest.raises(FailSafeException):
        ag.run_calibration(
            kill=FakeKill(killed=False),
            sleep=clk.advance,
            clock=clk,
            pyautogui_module=bad_pya,
            countdown_seconds=1,
        )


def test_calibration_corrupt_json_find_exe_and_submit_prompt_gates(monkeypatch: Any, tmp_path: Path) -> None:
    bad_cal = tmp_path / "bad_calibration.json"
    bad_cal.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(ag, "CALIBRATION_PATH", str(bad_cal))
    fallback = ag.load_calibration()
    assert fallback["agent_input"]["hotkey"] == "ctrl+l"
    assert fallback["agent_input"]["calibrated"] is False

    fake_exe = tmp_path / "Antigravity.exe"
    fake_exe.write_text("exe", encoding="utf-8")
    monkeypatch.setattr(ag.shutil, "which", lambda name: str(fake_exe) if name == "antigravity" else None)
    assert ag.find_antigravity_exe() == str(fake_exe)

    clk = FakeClock()
    d = _make_desktop(["Focused window: Antigravity"])
    audit = MagicMock()
    drv_killed = ag.AntigravityDriver(d, audit=audit, kill=FakeKill(killed=True), clock=clk, sleep=clk.advance)
    assert "Aborted submitting prompt" in drv_killed.submit_prompt("hello")
    audit.log.assert_any_call("antigravity_submit_aborted_kill")
    d.paste_any.assert_not_called()

    # Escalation trigger (e.g. password/credential) without approval blocks paste.
    drv_esc = ag.AntigravityDriver(
        d,
        audit=audit,
        kill=FakeKill(killed=False),
        clock=clk,
        sleep=clk.advance,
        enforce_escalation=True,
        ask_human=lambda _m: "n",
    )
    blocked = drv_esc.submit_prompt("Please deploy with production password and api_key now")
    assert "BLOCKED" in blocked or "Human" in blocked or "denied" in blocked.lower()
    d.paste_any.assert_not_called()


def test_bare_antigravity_title_is_accepted_but_other_projects_are_not() -> None:
    """Newer Antigravity builds do not put the folder in the window title; other projects must still be refused."""
    from core.antigravity_driver import AntigravityDriver

    d = AntigravityDriver.__new__(AntigravityDriver)
    d._workspace_name = "hush-ag-test123"
    assert d._is_target_window_focused("Focused window: Antigravity") is True
    assert d._is_target_window_focused("Focused window: hush-ag-test123 - Antigravity") is True
    assert d._is_target_window_focused("Focused window: other-project - Antigravity") is False
    assert d._is_target_window_focused("Focused window: Notepad") is False


class FakeWin:
    def __init__(self, title: str, maximizes: bool = True) -> None:
        self.title = title
        self.isMinimized = False
        self.isMaximized = False
        self._maximizes = maximizes
        self.activated = 0

    def activate(self) -> None:
        self.activated += 1

    def restore(self) -> None:
        self.isMinimized = False

    def maximize(self) -> None:
        self.isMaximized = self._maximizes


class FakeGw:
    def __init__(self, wins: list[FakeWin]) -> None:
        self.wins = wins

    def getWindowsWithTitle(self, needle: str) -> list[FakeWin]:  # noqa: N802 - mirrors pygetwindow
        return [w for w in self.wins if needle.lower() in w.title.lower()]


def _hub_driver(monkeypatch: Any, mode: str = "auto", hub_maximizes: bool = True) -> tuple[Any, MagicMock, FakeGw]:
    monkeypatch.setenv("HUSH_ANTIGRAVITY_MODE", mode)
    clk = FakeClock()
    d = _make_desktop()
    hub = FakeWin("Antigravity", maximizes=hub_maximizes)
    gw = FakeGw([hub, FakeWin("Windows PowerShell")])
    d.gw = gw
    d.hub = hub
    pya = MagicMock()
    pya.size.return_value = (1920, 1080)
    pya.position.return_value = types.SimpleNamespace(x=500, y=500)
    pya.FAILSAFE = False
    drv = ag.AntigravityDriver(d, audit=MagicMock(), kill=FakeKill(), clock=clk, sleep=clk.advance, pyautogui=pya)
    drv.calibration = {"agent_input": {"x": 1115, "y": 908, "calibrated": True}}
    return drv, d, gw


def _dialog_opens_on_second_click(d: MagicMock, gw: FakeGw, needs_second_enter: bool = False) -> FakeWin:
    dialog = FakeWin("Open workspace")

    def on_click(x: int, y: int) -> None:
        if d.click_physical.call_count == 2 and dialog not in gw.wins:
            gw.wins.append(dialog)

    def on_paste(text: str, press_enter: bool = False) -> str:
        if dialog in gw.wins and not needs_second_enter:
            gw.wins.remove(dialog)
        return "Pasted"

    def on_keys(keys: str) -> str:
        if keys == "enter" and dialog in gw.wins:
            gw.wins.remove(dialog)
        return "Pressed"

    d.click_physical.side_effect = on_click
    d.paste_any.side_effect = on_paste
    d.press_keys.side_effect = on_keys
    return dialog


def test_hub_detected_from_bare_title_and_not_from_ide_title(monkeypatch: Any) -> None:
    drv, _, _ = _hub_driver(monkeypatch)
    drv._workspace_name = "hush-ag-1"
    drv._last_focus_title = "antigravity"
    assert drv._detect_hub() is True
    drv._last_focus_title = "hush-ag-1 - antigravity"
    assert drv._detect_hub() is False
    monkeypatch.setenv("HUSH_ANTIGRAVITY_MODE", "ide")
    drv._last_focus_title = "antigravity"
    assert drv._detect_hub() is False
    monkeypatch.setenv("HUSH_ANTIGRAVITY_MODE", "hub")
    assert drv._detect_hub() is True


def test_hub_open_project_maximises_clicks_in_order_then_pastes_once_dialog_exists(
    monkeypatch: Any, tmp_path: Path
) -> None:
    drv, d, gw = _hub_driver(monkeypatch)
    _dialog_opens_on_second_click(d, gw)
    assert drv._hub_open_project(str(tmp_path)) is True
    assert d.hub.isMaximized is True
    assert [c.args for c in d.click_physical.call_args_list] == [(904, 856), (912, 763)]
    d.paste_any.assert_called_once_with(str(tmp_path.resolve()), press_enter=True)


def test_hub_sends_a_second_enter_when_the_picker_only_navigated_into_the_folder(
    monkeypatch: Any, tmp_path: Path
) -> None:
    drv, d, gw = _hub_driver(monkeypatch)
    _dialog_opens_on_second_click(d, gw, needs_second_enter=True)
    assert drv._hub_open_project(str(tmp_path)) is True
    d.press_keys.assert_called_once_with("enter")


def test_hub_reports_a_dialog_that_never_closes(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, gw = _hub_driver(monkeypatch)
    dialog = _dialog_opens_on_second_click(d, gw, needs_second_enter=True)
    d.press_keys.side_effect = None
    assert dialog not in gw.wins
    with pytest.raises(RuntimeError, match="still open"):
        drv._hub_open_project(str(tmp_path))


def test_hub_never_pastes_when_the_dialog_does_not_open(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, _ = _hub_driver(monkeypatch)
    with pytest.raises(RuntimeError, match="Open workspace"):
        drv._hub_open_project(str(tmp_path))
    d.paste_any.assert_not_called()


def test_hub_refuses_to_click_when_window_cannot_be_maximised(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, _ = _hub_driver(monkeypatch, hub_maximizes=False)
    with pytest.raises(RuntimeError, match="maximise"):
        drv._hub_open_project(str(tmp_path))
    d.click_physical.assert_not_called()
    d.paste_any.assert_not_called()


def test_hub_missing_window_or_window_control_is_a_clear_error(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, gw = _hub_driver(monkeypatch)
    gw.wins.clear()
    with pytest.raises(RuntimeError, match="not found"):
        drv._hub_open_project(str(tmp_path))
    d.gw = None
    with pytest.raises(RuntimeError, match="pygetwindow"):
        drv._hub_open_project(str(tmp_path))
    d.paste_any.assert_not_called()


def test_hub_calibration_overrides_default_positions(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, gw = _hub_driver(monkeypatch)
    _dialog_opens_on_second_click(d, gw)
    drv.calibration["hub_project_selector"] = {"x": 700, "y": 800}
    drv.calibration["hub_new_project"] = {"x": 710, "y": 700}
    drv._hub_open_project(str(tmp_path))
    assert [c.args for c in d.click_physical.call_args_list] == [(700, 800), (710, 700)]


def test_hub_open_project_stops_when_killed(monkeypatch: Any, tmp_path: Path) -> None:
    drv, d, _ = _hub_driver(monkeypatch)
    drv.kill = FakeKill(killed=True)
    assert drv._hub_open_project(str(tmp_path), kill=drv.kill) is False
    d.click_physical.assert_not_called()
    d.paste_any.assert_not_called()


def test_hub_prompt_clicks_chat_box_and_skips_ide_hotkey(monkeypatch: Any) -> None:
    drv, d, _ = _hub_driver(monkeypatch, mode="hub")
    drv._workspace_name = "hush-ag-1"
    assert drv.focus_agent_input() is True
    d.press_keys.assert_not_called()
    d.click_physical.assert_called_once_with(1115, 908)
    assert drv.last_locate_strategy == "hub-position"


def test_wait_completion_does_not_treat_an_empty_folder_as_finished(tmp_path: Path) -> None:
    """The agent may think for a long time before its first file; an empty folder must not look 'stable'."""
    proj = tmp_path / "empty"
    proj.mkdir()
    clk = FakeClock()
    drv = ag.AntigravityDriver(_make_desktop(), kill=FakeKill(), clock=clk, sleep=clk.advance)
    assert drv.wait_completion(str(proj), stable_seconds=5, timeout_seconds=30, ask_on_timeout=False) is False

    # Once a file appears mid-wait and then stays quiet, the wait finishes normally.
    clk2 = FakeClock()
    drv2 = ag.AntigravityDriver(_make_desktop(), kill=FakeKill(), clock=clk2, sleep=clk2.advance)
    seen = {"n": 0}

    def late_first_file(_p: str) -> float:
        seen["n"] += 1
        return 0.0 if seen["n"] <= 12 else 500.0

    drv2._latest_mtime = late_first_file  # type: ignore[method-assign]
    assert drv2.wait_completion(str(proj), stable_seconds=5, timeout_seconds=60, ask_on_timeout=False) is True
    assert seen["n"] > 12


def test_wait_completion_done_when_ends_early_and_timeout_does_not_ask_when_disabled(tmp_path: Path) -> None:
    proj = tmp_path / "p"
    proj.mkdir()
    clk = FakeClock()
    asked: list[str] = []
    drv = ag.AntigravityDriver(
        _make_desktop(), kill=FakeKill(), clock=clk, sleep=clk.advance, ask_human=lambda m: asked.append(m) or "y"
    )
    flag = {"n": 0}

    def ready() -> bool:
        flag["n"] += 1
        return flag["n"] >= 4

    assert drv.wait_completion(str(proj), stable_seconds=50, timeout_seconds=100, done_when=ready) is True
    assert drv.wait_completion(str(proj), stable_seconds=50, timeout_seconds=3, ask_on_timeout=False) is False
    assert asked == []
    # Default behaviour is unchanged: at the timeout the human is asked.
    assert drv.wait_completion(str(proj), stable_seconds=50, timeout_seconds=3) is True
    assert len(asked) == 1


def test_selftest_antigravity_skips_the_enter_prompt_in_hub_mode(monkeypatch: Any, tmp_path: Path) -> None:
    import core.antigravity_driver as ag_mod
    import core.desktop_tools as dt_mod
    import core.dpi as dpi_mod
    import core.selftest as st

    folder = tmp_path / "hush-ag-x"
    folder.mkdir()
    asked: list[str] = []
    monkeypatch.setattr(ag_mod, "find_antigravity_exe", lambda: "fake.exe")
    monkeypatch.setattr(st.tempfile, "mkdtemp", lambda prefix="": str(folder))
    monkeypatch.setattr(dpi_mod, "make_dpi_aware", lambda: "ok")
    monkeypatch.setattr(st, "_ask", lambda msg: asked.append(msg) or "")

    def make_fake(hub: bool) -> Any:
        class FakeAG:
            hub_mode = hub

            def __init__(self, desk: Any, ask_human: Any = None, kill: Any = None) -> None:
                pass

            def open_workspace(self, folder: str) -> str:
                return "ok"

            def submit_prompt(self, prompt: str) -> str:
                return "ok"

            def wait_completion(self, folder: str, **kwargs: Any) -> bool:
                assert kwargs["ask_on_timeout"] is False
                assert callable(kwargs["done_when"])
                (Path(folder) / "hello.txt").write_text("hi", encoding="utf-8")
                return kwargs["done_when"]()

        return FakeAG

    monkeypatch.setattr(dt_mod, "DesktopTools", lambda kill=None: object())
    monkeypatch.setattr(ag_mod, "AntigravityDriver", make_fake(True))
    assert st.check_antigravity(kill=None)[0].status == st.PASS
    assert asked == []

    folder.mkdir(exist_ok=True)
    monkeypatch.setattr(ag_mod, "AntigravityDriver", make_fake(False))
    assert st.check_antigravity(kill=None)[0].status == st.PASS
    assert len(asked) == 1
