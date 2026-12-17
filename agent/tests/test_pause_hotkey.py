"""Ctrl+Alt+P pause hotkey and the gate that holds clicks and keystrokes while the person is in control."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from core import control_files, overlay_launch
from core.desktop_tools import DesktopTools
from core.overlay_state import read_state
from core.pause_hotkey import VK_CONTROL, VK_MENU, VK_P, PauseHotkey


class FakeKeys:
    def __init__(self) -> None:
        self.down: set[int] = set()

    def __call__(self, vk: int) -> int:
        return 0x8000 if vk in self.down else 0

    def press(self) -> None:
        self.down = {VK_CONTROL, VK_MENU, VK_P}

    def release(self) -> None:
        self.down = set()


def test_hotkey_toggles_once_per_press_not_while_held(tmp_path: Path) -> None:
    keys = FakeKeys()
    seen: list[bool] = []
    hk = PauseHotkey(str(tmp_path), get_key_state=keys, on_toggle=seen.append)
    assert hk.poll_once() is False
    keys.press()
    assert hk.poll_once() is True
    assert control_files.is_paused(str(tmp_path))
    assert hk.poll_once() is False  # still held
    keys.release()
    hk.poll_once()
    keys.press()
    assert hk.poll_once() is True
    assert not control_files.is_paused(str(tmp_path))
    assert seen == [True, False]


def test_partial_chord_does_nothing(tmp_path: Path) -> None:
    keys = FakeKeys()
    hk = PauseHotkey(str(tmp_path), get_key_state=keys)
    keys.down = {VK_CONTROL, VK_P}
    assert hk.poll_once() is False
    assert not control_files.is_paused(str(tmp_path))


def test_a_failing_callback_does_not_undo_the_pause(tmp_path: Path) -> None:
    hk = PauseHotkey(str(tmp_path), get_key_state=FakeKeys(), on_toggle=MagicMock(side_effect=RuntimeError("view")))
    assert hk.toggle() is True
    assert control_files.is_paused(str(tmp_path))


def test_start_polls_in_a_thread_and_stop_ends_it(tmp_path: Path) -> None:
    keys = FakeKeys()
    toggled = threading.Event()
    hk = PauseHotkey(str(tmp_path), get_key_state=keys, poll_hz=500, on_toggle=lambda p: toggled.set())
    assert hk.start() is True
    keys.press()
    assert toggled.wait(2.0)
    hk.stop()
    assert hk._thread is not None and not hk._thread.is_alive()


def test_start_is_unavailable_without_key_state_off_windows(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr("core.pause_hotkey.sys.platform", "linux")
    assert PauseHotkey(str(tmp_path)).start() is False


def test_wait_while_paused_returns_when_resumed(tmp_path: Path) -> None:
    run = str(tmp_path)
    assert control_files.wait_while_paused(run) is False
    control_files.set_paused(run, True)
    ticks: list[float] = []

    def sleep(s: float) -> None:
        ticks.append(s)
        if len(ticks) == 3:
            control_files.set_paused(run, False)

    assert control_files.wait_while_paused(run, sleep=sleep) is True
    assert len(ticks) == 3


def test_kill_switch_beats_a_pause(tmp_path: Path) -> None:
    run = str(tmp_path)
    control_files.set_paused(run, True)
    kill = threading.Event()
    kill.set()
    assert control_files.wait_while_paused(run, kill, sleep=lambda s: None) is True
    assert control_files.is_paused(run)


def test_desktop_actions_hold_at_the_gate() -> None:
    pya = MagicMock()
    pya.position.return_value = (0, 0)
    tools = DesktopTools(pyautogui=pya, pyperclip=False, gw=MagicMock(), webbrowser=MagicMock(), sleep=lambda s: None)
    order: list[str] = []
    tools.pause_gate = lambda: order.append("gate")
    pya.click.side_effect = lambda *a, **k: order.append("click")
    pya.hotkey.side_effect = lambda *a, **k: order.append("keys")
    pya.scroll.side_effect = lambda *a, **k: order.append("scroll")
    tools.click_physical(10, 10)
    tools.press_keys("ctrl+l")
    tools.scroll(-3)
    assert order[0] == "gate" and order.index("click") > 0
    assert order.count("gate") >= 3
    assert order.index("keys") > order.index("click")


def test_attach_wires_gates_and_the_hotkey(tmp_path: Path, monkeypatch: Any) -> None:
    started: list[bool] = []
    monkeypatch.setattr(PauseHotkey, "start", lambda self: started.append(True) or True)
    stopped: list[bool] = []
    monkeypatch.setattr(PauseHotkey, "stop", lambda self: stopped.append(True))
    desktop = SimpleNamespace(cursor_hook=None, glide=False, pause_gate=None)
    browser = SimpleNamespace(cursor_hook=None, pause_gate=None)
    ctx = SimpleNamespace(run_dir=str(tmp_path), status=None, browser=browser)
    notifier = SimpleNamespace(answer_sources=[], on_question=None, on_answered=None)
    kill = threading.Event()
    kill.trigger = lambda: kill.set()  # type: ignore[attr-defined]
    handle = overlay_launch.attach(
        ctx, notifier=notifier, desktop=desktop, kill=kill, max_steps=5, idea="x", spawn=False
    )
    assert started and callable(desktop.pause_gate) and callable(browser.pause_gate)
    handle.hotkey.toggle()  # type: ignore[union-attr]
    assert control_files.is_paused(str(tmp_path))
    state = read_state(str(tmp_path))
    assert state and state["paused"] is True and state["kind"] == "paused"
    handle.close(0)
    assert stopped
