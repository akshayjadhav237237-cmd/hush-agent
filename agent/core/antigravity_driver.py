"""Antigravity IDE desktop driver and coordinate calibration."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from typing import Any, Callable, Optional

from core.constants import EXIT_KILL
from core.dpi import make_dpi_aware
from core.killswitch import check_failsafe, interruptible_sleep, is_failsafe, is_killed

CALIBRATION_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "calibration.json"
)

DEFAULT_ANTIGRAVITY_PATH = os.path.expandvars(
    r"%LOCALAPPDATA%\Programs\antigravity\Antigravity.exe"
)


def load_calibration() -> dict[str, Any]:
    """Load UI coordinates and hotkeys from config/calibration.json."""
    if os.path.exists(CALIBRATION_PATH):
        try:
            with open(CALIBRATION_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "agent_input": {"x": 1050, "y": 800, "hotkey": "ctrl+l"},
        "editor_area": {"x": 600, "y": 450},
    }


def find_antigravity_exe() -> Optional[str]:
    """Locate the Antigravity executable."""
    candidates = [
        shutil.which("antigravity"),
        shutil.which("agy"),
        DEFAULT_ANTIGRAVITY_PATH,
    ]
    for cand in candidates:
        if cand and os.path.exists(cand):
            return cand
    return None


class AntigravityDriver:
    """Automates Antigravity IDE code generation in a supervised scratch window."""

    def __init__(
        self,
        desktop_tools: Any,
        ask_human: Optional[Callable[[str], str]] = None,
        audit: Optional[Any] = None,
        kill: Optional[Any] = None,
        sleep: Optional[Callable[[float], None]] = None,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.desktop = desktop_tools
        self.ask_human = ask_human
        self.audit = audit
        self.kill = kill if kill is not None else getattr(desktop_tools, "kill", None)
        self._sleep = sleep
        self._clock = clock
        self.calibration = load_calibration()

    def _sleep_fn(self) -> Callable[[float], None]:
        if self._sleep is not None:
            return self._sleep
        desktop_sleep = getattr(self.desktop, "sleep", None)
        return desktop_sleep if callable(desktop_sleep) else time.sleep

    def _clock_fn(self) -> Callable[[], float]:
        if self._clock is not None:
            return self._clock
        desktop_clock = getattr(self.desktop, "clock", None)
        return desktop_clock if callable(desktop_clock) else time.monotonic

    def _pyautogui(self) -> Optional[Any]:
        if not getattr(self.desktop, "_pyautogui_injected", True):
            return None
        return getattr(self.desktop, "pyautogui", None)

    def _sleep_chunked(
        self,
        seconds: float,
        *,
        kill: Optional[Any] = None,
        chunk_seconds: float = 0.5,
    ) -> tuple[float, bool]:
        active_kill = kill if kill is not None else self.kill
        return interruptible_sleep(
            seconds,
            kill=active_kill,
            sleep=self._sleep_fn(),
            clock=self._clock_fn(),
            chunk_seconds=chunk_seconds,
            pyautogui=self._pyautogui(),
        )

    def open_workspace(
        self,
        folder: str,
        new_window: bool = True,
        kill: Optional[Any] = None,
    ) -> str:
        """Open a directory in Antigravity in a separate window."""
        exe = find_antigravity_exe()
        if not exe:
            raise FileNotFoundError("Antigravity executable not found on system.")

        os.makedirs(folder, exist_ok=True)
        args = [exe]
        if new_window:
            args.append("-n")
        args.append(folder)

        subprocess.Popen(args)
        _, aborted = self._sleep_chunked(3.0, kill=kill)
        if aborted:
            if self.audit:
                self.audit.log("antigravity_open_aborted_kill", folder=folder)
            return f"Aborted opening {folder} in Antigravity (kill switch triggered)."
        self.desktop.focus_window("Antigravity")
        return f"Opened {folder} in Antigravity (new window)."

    def focus_agent_input(self, kill: Optional[Any] = None) -> bool:
        """Focus the Antigravity prompt input via hotkey or calibrated coordinate."""
        active_kill = kill if kill is not None else self.kill
        check_failsafe(self._pyautogui())
        if is_killed(active_kill):
            return False

        self.desktop.focus_window("Antigravity")
        _, aborted = self._sleep_chunked(0.3, kill=active_kill)
        if aborted:
            return False

        cal = self.calibration.get("agent_input", {})
        hotkey = cal.get("hotkey", "ctrl+l")

        # Try hotkey chord
        self.desktop.press_keys(hotkey)
        _, aborted = self._sleep_chunked(0.5, kill=active_kill)
        if aborted:
            return False

        # Fallback to calibrated coordinate click if configured
        x = cal.get("x")
        y = cal.get("y")
        if x and y:
            # Calibrated coordinates are raw screen pixels, so they must not be rescaled.
            click = getattr(self.desktop, "click_physical", self.desktop.click)
            click(x, y)
            _, aborted = self._sleep_chunked(0.3, kill=active_kill)
            if aborted:
                return False
        return True

    def submit_prompt(self, prompt: str, kill: Optional[Any] = None) -> str:
        """Paste prompt into focused input and press Enter."""
        active_kill = kill if kill is not None else self.kill
        if not self.focus_agent_input(kill=active_kill) or is_killed(active_kill):
            if self.audit:
                self.audit.log("antigravity_submit_aborted_kill")
            return "Aborted submitting prompt to Antigravity (kill switch triggered)."
        res = self.desktop.paste_any(prompt, press_enter=True)
        if self.audit:
            self.audit.log("antigravity_prompt_submitted", chars=len(prompt))
        return res

    def wait_completion(
        self,
        project_dir: str,
        stable_seconds: int = 10,
        timeout_seconds: int = 600,
        kill: Optional[Any] = None,
    ) -> bool:
        """Wait until code generation finishes (no filesystem updates for stable_seconds)."""
        active_kill = kill if kill is not None else self.kill
        clock_fn = self._clock_fn()
        sleep_fn = self._sleep_fn()
        pya = self._pyautogui()

        timeout = max(0.0, float(timeout_seconds))
        stable_req = max(0.0, float(stable_seconds))
        start_time = clock_fn()
        deadline = start_time + timeout
        last_mtime = self._latest_mtime(project_dir)
        stable_since = start_time

        while True:
            check_failsafe(pya)
            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("antigravity_wait_aborted_kill", project_dir=project_dir)
                return False

            remaining = deadline - clock_fn()
            if remaining <= 1e-9:
                break

            _, aborted = interruptible_sleep(
                min(1.0, remaining),
                kill=active_kill,
                sleep=sleep_fn,
                clock=clock_fn,
                chunk_seconds=0.5,
                pyautogui=pya,
            )
            if aborted:
                if self.audit:
                    self.audit.log("antigravity_wait_aborted_kill", project_dir=project_dir)
                return False

            current_mtime = self._latest_mtime(project_dir)
            now = clock_fn()
            if current_mtime == last_mtime:
                if now - stable_since >= stable_req:
                    return True
            else:
                last_mtime = current_mtime
                stable_since = now

        if is_killed(active_kill):
            if self.audit:
                self.audit.log("antigravity_wait_aborted_kill", project_dir=project_dir)
            return False

        if self.ask_human:
            reply = self.ask_human(
                "Antigravity build has been running for 10 minutes. "
                "Has it finished generating code? [y/N]: "
            )
            return reply.strip().lower() in ("y", "yes")
        return False

    def _latest_mtime(self, folder: str) -> float:
        """Return newest modification timestamp in folder."""
        latest = 0.0
        try:
            for root, _, files in os.walk(folder):
                for f in files:
                    try:
                        mt = os.path.getmtime(os.path.join(root, f))
                        if mt > latest:
                            latest = mt
                    except OSError:
                        pass
        except Exception as exc:
            if is_failsafe(exc):
                raise
        return latest


def run_calibration(
    *,
    kill: Optional[Any] = None,
    sleep: Optional[Callable[[float], None]] = None,
    clock: Optional[Callable[[], float]] = None,
    pyautogui_module: Optional[Any] = None,
    countdown_seconds: int = 5,
) -> int:
    """Interactive CLI routine to calibrate Antigravity UI coordinates."""
    make_dpi_aware()
    if pyautogui_module is None:
        import pyautogui as _pyautogui

        pyautogui = _pyautogui
    else:
        pyautogui = pyautogui_module

    sleep_fn = sleep if sleep is not None else time.sleep
    clock_fn = clock if clock is not None else time.monotonic

    print("\n" + "=" * 70)
    print(" 🎯 HUSH ANTIGRAVITY COORDINATE CALIBRATOR (--calibrate)")
    print("=" * 70)
    print("This utility records screen coordinates for Antigravity UI elements.")
    print("Ensure Antigravity is open and visible on your primary display.\n")

    targets = [
        ("agent_input", "Hover your mouse over the Antigravity Agent chat input field"),
        ("editor_area", "Hover your mouse over the Central Code Editor pane"),
    ]

    calibration_data: dict[str, Any] = load_calibration()
    total_countdown = max(0, int(countdown_seconds))

    for key, instruction in targets:
        print(f"\nTarget: {key.upper()}")
        print(f"Instruction: {instruction}")
        print(f"Capturing mouse position in {total_countdown} seconds...")
        target_deadline = clock_fn() + float(total_countdown)
        for remaining in range(total_countdown, 0, -1):
            check_failsafe(pyautogui)
            if is_killed(kill):
                print("\nCalibration aborted by kill switch.")
                return EXIT_KILL
            clock_left = target_deadline - clock_fn()
            if clock_left <= 1e-9:
                break
            print(f"  {remaining}...", end="\r", flush=True)
            _, aborted = interruptible_sleep(
                min(1.0, clock_left),
                kill=kill,
                sleep=sleep_fn,
                clock=clock_fn,
                chunk_seconds=0.5,
                pyautogui=pyautogui,
            )
            if aborted:
                print("\nCalibration aborted by kill switch.")
                return EXIT_KILL

        check_failsafe(pyautogui)
        if is_killed(kill):
            print("\nCalibration aborted by kill switch.")
            return EXIT_KILL

        pos = pyautogui.position()
        print(f"  Captured position: (x={pos.x}, y={pos.y})           ")
        if key not in calibration_data:
            calibration_data[key] = {}
        calibration_data[key]["x"] = pos.x
        calibration_data[key]["y"] = pos.y

    os.makedirs(os.path.dirname(CALIBRATION_PATH), exist_ok=True)
    with open(CALIBRATION_PATH, "w", encoding="utf-8") as f:
        json.dump(calibration_data, f, indent=2)

    print("\n" + "-" * 70)
    print(f"Calibration saved successfully to: {CALIBRATION_PATH}")
    print("=" * 70 + "\n")
    return 0
