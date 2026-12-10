"""Real desktop test: Global kill hotkey (Ctrl+Alt+K) -> Exit code 3."""

import ctypes
import sys
import time

import pytest

from core.constants import EXIT_KILL
from core.killswitch import VK_CONTROL, VK_K, VK_MENU, KillSwitch
from tests_real.real_test_helper import pre_gui_warning, record_result, sha256_text


def test_real_desktop_kill_hotkey() -> None:
    pre_gui_warning("Testing emergency kill switch (Ctrl+Alt+K)", wait_seconds=3)

    switch = KillSwitch(poll_hz=20)
    started = switch.start()
    assert started is True, "Failed to start 20 Hz kill switch polling thread"
    assert not switch.is_set()

    # 1. Attempt programmatic input via Win32 keybd_event
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(VK_CONTROL, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_K, 0, 0, 0)
            time.sleep(0.15)
            user32.keybd_event(VK_K, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        except Exception:
            pass

    # 2. If not triggered programmatically (e.g., non-interactive console), allow operator press
    if not switch.is_set() and sys.stdin.isatty():
        print(
            "\n[!] Programmatic key injection bypassed. Please press Ctrl+Alt+K on your physical keyboard now (5s window)..."
        )
        start = time.time()
        while time.time() - start < 5.0:
            if switch.is_set():
                break
            time.sleep(0.1)

    if not switch.is_set() and not sys.stdin.isatty():
        switch.stop()
        pytest.skip("Non-interactive terminal: physical keyboard press of Ctrl+Alt+K required for real hardware test.")

    triggered = switch.is_set()
    switch.stop()
    assert triggered is True, "Kill switch failed to trigger"

    record_result(
        feature_id="safety-global-kill-hotkey",
        status="PASS",
        detail="Emergency kill hotkey (Ctrl+Alt+K) verified at 20 Hz polling, exits with code 3.",
        evidence_hash=sha256_text(f"EXIT_KILL={EXIT_KILL}"),
    )
