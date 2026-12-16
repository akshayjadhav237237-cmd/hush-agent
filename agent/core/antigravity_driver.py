"""Antigravity IDE desktop driver and coordinate calibration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any, Literal

from core.constants import EXIT_KILL
from core.dpi import make_dpi_aware
from core.killswitch import (
    check_failsafe,
    interruptible_sleep,
    is_failsafe,
    is_killed,
    resolve_live_pyautogui,
)
from core.notify import raise_if_denied_or_aborted
from core.process_tracker import ProcessTracker

CALIBRATION_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "calibration.json"
)

# Antigravity Hub (v2.x) layout: positions as fractions of the screen for a maximised window, measured on a
# 1920x1080 display. Override per machine with "hub_project_selector" / "hub_new_project" ({"x":..,"y":..}) in
# config/calibration.json.
HUB_PROJECT_SELECTOR_FRACTION: tuple[float, float] = (0.471, 0.793)
HUB_NEW_PROJECT_FRACTION: tuple[float, float] = (0.475, 0.707)
HUB_AGENT_INPUT_FRACTION: tuple[float, float] = (0.581, 0.841)
ANTIGRAVITY_MODES: tuple[str, ...] = ("auto", "hub", "ide")

DEFAULT_ANTIGRAVITY_PATH = os.path.expandvars(r"%LOCALAPPDATA%\Programs\antigravity\Antigravity.exe")


def save_calibration_entries(entries: dict[str, Any]) -> None:
    """Merge entries into config/calibration.json (never raises: positions are a speed-up)."""
    try:
        data = load_calibration()
        data.update(entries)
        os.makedirs(os.path.dirname(CALIBRATION_PATH), exist_ok=True)
        with open(CALIBRATION_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except (OSError, TypeError, ValueError):
        pass


def load_calibration() -> dict[str, Any]:
    """Load UI coordinates and hotkeys from config/calibration.json."""
    if os.path.exists(CALIBRATION_PATH):
        try:
            with open(CALIBRATION_PATH, encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {
        "agent_input": {"hotkey": "ctrl+l", "calibrated": False},
        "editor_area": {"calibrated": False},
    }


def antigravity_mode() -> str:
    """HUSH_ANTIGRAVITY_MODE: auto (detect from the window title), hub (Antigravity 2.x Hub app) or ide."""
    mode = os.getenv("HUSH_ANTIGRAVITY_MODE", "auto").strip().lower()
    return mode if mode in ANTIGRAVITY_MODES else "auto"


def find_antigravity_exe() -> str | None:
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
        ask_human: Callable[[str], str] | None = None,
        audit: Any | None = None,
        kill: Any | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
        process_tracker: ProcessTracker | None = None,
        pyautogui: Any | None = None,
        enforce_escalation: bool = True,
        background: bool = False,
        locator: Callable[..., Any] | None = None,
        vision: Any | None = None,
    ) -> None:
        # Screenshot fallback (core.desktop_vision.DesktopVision) for Hub buttons that are not where expected.
        self.vision = vision
        self.background = background
        self._locator = locator
        self.last_locate_strategy: str | None = None
        self.desktop = desktop_tools
        self.ask_human = ask_human
        self.audit = audit
        self.kill = kill if kill is not None else getattr(desktop_tools, "kill", None)
        self.enforce_escalation = enforce_escalation
        self._sleep = sleep
        self._clock = clock
        self._pyautogui_disabled = pyautogui is False
        self._pyautogui_injected = pyautogui is not None and pyautogui is not False
        self._pyautogui_override = None if pyautogui is False else pyautogui
        self.calibration = load_calibration()
        self._proc: subprocess.Popen[Any] | None = None
        self._workspace_dir: str | None = None
        self._workspace_name: str | None = None
        self._last_focus_title: str | None = None
        self.hub_mode: bool = antigravity_mode() == "hub"
        if process_tracker is not None:
            self._tracker = process_tracker
            if self.kill is not None:
                self._tracker.attach_killswitch(self.kill)
        else:
            self._tracker = ProcessTracker(
                kill=self.kill,
                audit=self.audit,
                sleep=lambda dt: self._sleep_fn()(dt),
                clock=lambda: self._clock_fn()(),
            )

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

    def _pyautogui(self) -> Any | None:
        if self._pyautogui_disabled:
            return None
        if self._pyautogui_injected:
            return self._pyautogui_override
        active_fn = getattr(self.desktop, "_active_pyautogui", None)
        if callable(active_fn) and isinstance(getattr(self.desktop, "_pyautogui_injected", None), bool):
            return active_fn()
        desk_pya = getattr(self.desktop, "pyautogui", None)
        return resolve_live_pyautogui(
            desk_pya,
            injected=(desk_pya is not None),
            disabled=bool(getattr(self.desktop, "_pyautogui_disabled", False) is True),
        )

    def _sleep_chunked(
        self,
        seconds: float,
        *,
        kill: Any | None = None,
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

    def _is_target_window_focused(self, focus_result: Any) -> bool:
        """Verify focus_window() returned a Focused window title matching the target Antigravity window."""
        if not isinstance(focus_result, str) or not focus_result.startswith("Focused window:"):
            return False
        title = focus_result[len("Focused window:") :].strip().lower()
        self._last_focus_title = title
        if "antigravity" not in title:
            return False
        if self._workspace_name and self._workspace_name.lower() not in title:
            # Newer Antigravity builds title the window just "Antigravity" (no folder name). Accept that bare
            # title, but never a window that names another project ("other-project - Antigravity").
            return title == "antigravity"
        return True

    def _try_focus_target_window(self) -> bool:
        """Attempt to focus the target Antigravity window and verify the focused title."""
        queries = (
            [f"{self._workspace_name} - Antigravity", self._workspace_name, "Antigravity"]
            if self._workspace_name
            else ["Antigravity"]
        )
        for query in queries:
            res = self.desktop.focus_window(query)
            if self._is_target_window_focused(res):
                return True
        return False

    def _capture_fresh_screenshot(self) -> None:
        """Capture a fresh screenshot before a single retry, propagating failsafe exceptions."""
        shot_fn = getattr(self.desktop, "screenshot_png", None)
        if not callable(shot_fn):
            return
        try:
            shot_fn()
        except Exception as exc:
            if is_failsafe(exc):
                raise

    def open_workspace(
        self,
        folder: str,
        new_window: bool = True,
        kill: Any | None = None,
    ) -> str:
        """Open a directory in Antigravity in a separate window."""
        active_kill = kill if kill is not None else self.kill
        if is_killed(active_kill):
            if self.audit:
                self.audit.log("antigravity_open_aborted_kill", folder=folder)
            return f"Aborted opening {folder} in Antigravity (kill switch triggered)."

        exe = find_antigravity_exe()
        if not exe:
            raise FileNotFoundError("Antigravity executable not found on system.")

        folder_norm = os.path.normpath(folder)
        self._workspace_dir = os.path.abspath(folder_norm)
        self._workspace_name = os.path.basename(folder_norm) or None

        os.makedirs(folder, exist_ok=True)
        args = [exe]
        if new_window:
            args.append("-n")
        args.append(folder)

        popen_kwargs: dict[str, Any] = {}
        own_pgroup = False
        if sys.platform == "win32":
            new_group_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if new_group_flag:
                popen_kwargs["creationflags"] = new_group_flag
                own_pgroup = True
        else:
            popen_kwargs["start_new_session"] = True
            own_pgroup = True

        self._proc = subprocess.Popen(args, **popen_kwargs)
        self._tracker.track(self._proc, label="antigravity", own_pgroup=own_pgroup)
        _, aborted = self._sleep_chunked(3.0, kill=active_kill)
        if aborted:
            self.close(reason="kill_switch")
            if self.audit:
                self.audit.log("antigravity_open_aborted_kill", folder=folder)
            return f"Aborted opening {folder} in Antigravity (kill switch triggered)."
        self._try_focus_target_window()
        if self._detect_hub():
            self.hub_mode = True
            if self.audit:
                self.audit.log("antigravity_hub_mode", folder=folder)
            if not self._hub_open_project(self._workspace_dir or folder, kill=active_kill):
                return f"Aborted opening {folder} in Antigravity (kill switch triggered)."
            return f"Opened {folder} as an Antigravity Hub project."
        return f"Opened {folder} in Antigravity (new window)."

    def _detect_hub(self) -> bool:
        """True for the Antigravity Hub app, which ignores a folder argument and titles its window just 'Antigravity'."""
        mode = antigravity_mode()
        if mode == "ide":
            return False
        if mode == "hub":
            return True
        title = self._last_focus_title
        return bool(title) and title == "antigravity" and bool(self._workspace_name)

    def _screen_point(self, key: str, fraction: tuple[float, float]) -> tuple[int, int]:
        """Calibrated pixel position for a Hub control, else the default fraction of the screen size."""
        entry = self.calibration.get(key, {})
        x, y = entry.get("x"), entry.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x > 0 and y > 0:
            return int(x), int(y)
        width, height = 1920, 1080
        pya = self._pyautogui()
        size_fn = getattr(pya, "size", None)
        if callable(size_fn):
            try:
                size = size_fn()
                width, height = int(size[0]), int(size[1])
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        return int(width * fraction[0]), int(height * fraction[1])

    def _find_windows(self, needle: str, *, exact: bool = False) -> list[Any]:
        """Windows whose title contains (or, with exact, equals) needle; needs pygetwindow."""
        gw = getattr(self.desktop, "gw", None)
        if gw is None:
            raise RuntimeError(
                "Cannot control windows (pygetwindow unavailable), so Hush will not drive the Antigravity Hub blindly."
            )
        wins = list(gw.getWindowsWithTitle(needle))
        if exact:
            wins = [w for w in wins if str(getattr(w, "title", "")).strip().lower() == needle.lower()]
        return wins

    def _wait_for_window(self, needle: str, *, present: bool, timeout: float, kill: Any | None) -> bool:
        """Poll until a window with needle in its title exists (present) or is gone; False on timeout or kill."""
        waited = 0.0
        while True:
            if bool(self._find_windows(needle)) == present:
                return True
            if waited >= timeout:
                return False
            slept, aborted = self._sleep_chunked(0.5, kill=kill)
            if aborted:
                return False
            waited += max(slept, 0.5)

    def _hub_open_project(self, folder: str, kill: Any | None = None) -> bool:
        """Add folder as a project in the Antigravity Hub: project selector > New Project > folder dialog.

        The Hub has no command line for this, so the clicks are the only way. Every step is checked: the window
        is restored and maximised first, and the folder path is only pasted once the 'Open workspace' dialog
        exists, so keystrokes can never land in another window. Returns False if the kill switch fired and raises
        RuntimeError with a plain message if the Hub does not behave as expected.
        """
        active_kill = kill if kill is not None else self.kill
        click = getattr(self.desktop, "click_physical", self.desktop.click)

        def checkpoint() -> bool:
            check_failsafe(self._pyautogui())
            return not is_killed(active_kill)

        def pause(seconds: float) -> bool:
            _, aborted = self._sleep_chunked(seconds, kill=active_kill)
            return not aborted

        if not checkpoint():
            return False
        hubs = self._find_windows("Antigravity", exact=True)
        if not hubs:
            raise RuntimeError("The Antigravity Hub window was not found. Open Antigravity and retry.")
        hub = hubs[0]
        if getattr(hub, "isMinimized", False):
            hub.restore()
        hub.activate()
        if not pause(0.6):
            return False
        hub.maximize()
        if not pause(1.0):
            return False
        hub.activate()
        if not pause(0.4):
            return False
        if not getattr(hub, "isMaximized", False):
            raise RuntimeError(
                "Could not maximise the Antigravity window, so its buttons are not where Hush expects. "
                "Maximise it by hand and retry."
            )
        if self.audit:
            self.audit.log("antigravity_hub_step", step="maximised")

        for name, key, fraction in (
            ("project_selector", "hub_project_selector", HUB_PROJECT_SELECTOR_FRACTION),
            ("new_project", "hub_new_project", HUB_NEW_PROJECT_FRACTION),
        ):
            if not checkpoint():
                return False
            click(*self._screen_point(key, fraction))
            if self.audit:
                self.audit.log("antigravity_hub_step", step=name)
            if not pause(1.0 if name == "project_selector" else 0.5):
                return False

        if not checkpoint():
            return False
        if not self._wait_for_window("Open workspace", present=True, timeout=8.0, kill=active_kill):
            if is_killed(active_kill):
                return False
            if self._hub_vision_retry(hub, click, active_kill):
                pass
            elif is_killed(active_kill):
                return False
            else:
                raise RuntimeError(
                    "Antigravity's 'Open workspace' folder dialog did not appear after clicking New Project. "
                    "Nothing was typed. Set hub_project_selector and hub_new_project in config/calibration.json."
                )
        dialogs = self._find_windows("Open workspace")
        dialogs[0].activate()
        if not pause(0.8):
            return False
        if not checkpoint():
            return False
        self.desktop.paste_any(os.path.abspath(folder), press_enter=True)
        if self.audit:
            self.audit.log("antigravity_hub_step", step="folder_dialog")
        # In a Windows folder picker the first Enter after a typed path usually navigates INTO that folder. A second
        # Enter with the box now empty selects the current folder. Only send it if the dialog is still open.
        if not self._wait_for_window("Open workspace", present=False, timeout=3.0, kill=active_kill):
            if is_killed(active_kill):
                return False
            for dialog in self._find_windows("Open workspace"):
                dialog.activate()
            if not pause(0.5) or not checkpoint():
                return False
            self.desktop.press_keys("enter")
            if self.audit:
                self.audit.log("antigravity_hub_step", step="folder_dialog_confirm")
            if not self._wait_for_window("Open workspace", present=False, timeout=10.0, kill=active_kill):
                if is_killed(active_kill):
                    return False
                raise RuntimeError(
                    "The 'Open workspace' dialog is still open after entering the folder. Select the folder by hand."
                )
        if not pause(2.0):
            return False
        hub.activate()
        return pause(0.5)

    def _hub_vision_retry(self, hub: Any, click: Callable[[int, int], Any], kill: Any | None) -> bool:
        """The fixed positions missed: find the project selector and New Project on a screenshot instead.

        Each click must land inside the Hub window, nothing is typed, and the found positions are saved to
        config/calibration.json only once the folder dialog really opened.
        """
        if self.vision is None:
            return False
        print("  [self-help] The Hub buttons were not where expected; looking for them on a screenshot.")
        try:
            self.desktop.press_keys("esc")  # close a half-open dropdown first
        except Exception as exc:
            if is_failsafe(exc):
                raise
        _, aborted = self._sleep_chunked(0.6, kill=kill)
        if aborted:
            return False
        steps = (
            (
                "hub_project_selector",
                "the project selector near the chat box (it shows the current project name or 'No Project' and "
                "opens a list of projects)",
            ),
            ("hub_new_project", "the 'New Project' entry in the open project list"),
        )
        found: dict[str, tuple[int, int]] = {}
        for key, description in steps:
            check_failsafe(self._pyautogui())
            if is_killed(kill):
                return False
            try:
                png = self.desktop.screenshot_png()
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                return False
            point = self.vision.locate(png, description)
            if point is None:
                return False
            width, height = self._screen_size()
            x, y = int(point[0] * width), int(point[1] * height)
            if not self._inside_window(hub, x, y):
                if self.audit:
                    self.audit.log("antigravity_vision_refused", step=key, x=x, y=y)
                return False
            click(x, y)
            found[key] = (x, y)
            if self.audit:
                self.audit.log("antigravity_hub_step", step=f"{key}_by_vision", x=x, y=y)
            _, aborted = self._sleep_chunked(1.0, kill=kill)
            if aborted:
                return False
        if not self._wait_for_window("Open workspace", present=True, timeout=8.0, kill=kill):
            return False
        for key, (x, y) in found.items():
            self.calibration[key] = {"x": x, "y": y}
        save_calibration_entries({key: {"x": x, "y": y} for key, (x, y) in found.items()})
        print("  [self-help] Found them; saved the positions so the next run clicks them directly.")
        return True

    def _screen_size(self) -> tuple[int, int]:
        size = getattr(self.desktop, "_screen_size", None)
        if isinstance(size, tuple) and len(size) == 2 and all(isinstance(v, int) and v > 0 for v in size):
            return size
        pya = self._pyautogui()
        size_fn = getattr(pya, "size", None)
        if callable(size_fn):
            try:
                got = size_fn()
                return int(got[0]), int(got[1])
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        return 1920, 1080

    @staticmethod
    def _inside_window(win: Any, x: int, y: int) -> bool:
        try:
            left, top = int(win.left), int(win.top)
            right, bottom = left + int(win.width), top + int(win.height)
        except (AttributeError, TypeError, ValueError):
            return True  # no geometry known: the click is still limited to the found control
        return left <= x < right and top <= y < bottom

    def close(self, reason: str = "close") -> None:
        """Terminate ONLY tracked Antigravity processes spawned by this driver."""
        proc = self._proc
        self._proc = None
        tracked_pids = self._tracker.tracked_pids
        proc_pid = getattr(proc, "pid", None) if proc is not None else None
        proc_was_tracked = isinstance(proc_pid, int) and not isinstance(proc_pid, bool) and proc_pid in tracked_pids
        self._tracker.close(reason=reason)
        if proc is not None and not proc_was_tracked:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def __enter__(self) -> AntigravityDriver:
        self._tracker.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> Literal[False]:
        if exc_val is not None:
            reason = "failsafe" if is_failsafe(exc_val) else "exception"
        elif is_killed(self.kill):
            reason = "kill_switch"
        else:
            reason = "normal_exit"
        self.close(reason=reason)
        return False

    def focus_agent_input(self, kill: Any | None = None) -> bool:
        """Focus the verified Antigravity window and activate agent input via hotkey."""
        active_kill = kill if kill is not None else self.kill
        check_failsafe(self._pyautogui())
        if is_killed(active_kill):
            return False

        focused = self._try_focus_target_window()
        _, aborted = self._sleep_chunked(0.3, kill=active_kill)
        if aborted:
            return False

        if not focused:
            # Missing target: take a fresh screenshot and retry focus ONCE, then fail closed.
            self._capture_fresh_screenshot()
            check_failsafe(self._pyautogui())
            if is_killed(active_kill):
                return False
            focused = self._try_focus_target_window()
            _, aborted = self._sleep_chunked(0.3, kill=active_kill)
            if aborted:
                return False

        if not focused:
            target_label = self._workspace_name or "Antigravity"
            if self.audit:
                self.audit.log("antigravity_focus_failed", target=target_label)
            msg = f"Cannot focus Antigravity window ({target_label}). Focus it manually and retry."
            if self.ask_human is not None:
                raise_if_denied_or_aborted(self.ask_human(msg))
                return False
            raise RuntimeError(msg)

        cal = self.calibration.get("agent_input", {})
        hotkey = cal.get("hotkey", "ctrl+l")

        # Use keyboard shortcut on the verified Antigravity window. The Hub has no such shortcut: it is a
        # click on the chat box.
        if not self.hub_mode:
            self.desktop.press_keys(hotkey)
            _, aborted = self._sleep_chunked(0.5, kill=active_kill)
            if aborted:
                return False

        # Find the chat input from the real UI (UI Automation, then YOLO); never from fixed coordinates.
        click = getattr(self.desktop, "click_physical", self.desktop.click)
        if self.hub_mode:
            # The Hub's chat box is at a fixed place on its home screen; UI Automation sees a web page there.
            self.last_locate_strategy = "hub-position"
            click(*self._screen_point("agent_input", HUB_AGENT_INPUT_FRACTION))
            _, aborted = self._sleep_chunked(0.3, kill=active_kill)
            return not aborted
        found = self._locate_input()
        if found is not None:
            box, strategy = found
            self.last_locate_strategy = strategy
            if self.audit:
                self.audit.log("antigravity_input_located", strategy=strategy, x=box.center[0], y=box.center[1])
            click(*box.center)
            _, aborted = self._sleep_chunked(0.3, kill=active_kill)
            if aborted:
                return False
        else:
            # Last resort: coordinates the user recorded themselves with --calibrate.
            x = cal.get("x")
            y = cal.get("y")
            is_calibrated = bool(cal.get("calibrated"))
            if is_calibrated and isinstance(x, (int, float)) and isinstance(y, (int, float)) and x > 0 and y > 0:
                self.last_locate_strategy = "calibration"
                click(int(x), int(y))
                _, aborted = self._sleep_chunked(0.3, kill=active_kill)
                if aborted:
                    return False
            else:
                self.last_locate_strategy = "hotkey-only"
                if self.audit:
                    self.audit.log("antigravity_input_not_located", note="relying on the focus hotkey")
        return True

    def _locate_input(self) -> tuple[Any, str] | None:
        """Find the agent chat input with the injected locator or the default strategies."""
        try:
            if self._locator is not None:
                return self._locator()
            from core.ui_locator import locate_agent_input

            return locate_agent_input("Antigravity", screenshot=getattr(self.desktop, "screenshot_png", None))
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return None

    def minimize_window(self) -> None:
        """Send the Antigravity window to the taskbar so it stays out of the way (background mode)."""
        gw = getattr(self.desktop, "gw", None)
        if gw is None:
            return
        try:
            for win in gw.getWindowsWithTitle("Antigravity"):
                win.minimize()
        except Exception as exc:
            if is_failsafe(exc):
                raise

    def submit_prompt(self, prompt: str, kill: Any | None = None) -> str:
        """Paste prompt into focused input and press Enter."""
        active_kill = kill if kill is not None else self.kill
        if is_killed(active_kill):
            if self.audit:
                self.audit.log("antigravity_submit_aborted_kill")
            return "Aborted submitting prompt to Antigravity (kill switch triggered)."
        if self.enforce_escalation:
            from core.desktop_tools import request_escalation_approval

            allowed, gate_msg = request_escalation_approval(
                prompt,
                target="antigravity",
                ask_human=self.ask_human,
                kill=active_kill,
                audit=self.audit,
                pyautogui_mod=self._pyautogui(),
            )
            if not allowed:
                return gate_msg or "BLOCKED: Action requires human escalation."
        if not self.focus_agent_input(kill=active_kill) or is_killed(active_kill):
            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("antigravity_submit_aborted_kill")
                return "Aborted submitting prompt to Antigravity (kill switch triggered)."
            return "Aborted submitting prompt to Antigravity: target window not focused."
        res = self.desktop.paste_any(prompt, press_enter=True)
        if self.audit:
            self.audit.log("antigravity_prompt_submitted", chars=len(prompt))
        if self.background:
            self.minimize_window()
        return res

    def wait_completion(
        self,
        project_dir: str,
        stable_seconds: int = 10,
        timeout_seconds: int = 600,
        kill: Any | None = None,
        *,
        done_when: Callable[[], bool] | None = None,
        ask_on_timeout: bool = True,
    ) -> bool:
        """Wait until code generation finishes (no filesystem updates for stable_seconds).

        An empty folder never counts as finished: the agent is still thinking until its first file appears.
        done_when ends the wait as soon as it returns True; ask_on_timeout=False returns False at the timeout
        instead of asking the human whether the build finished.
        """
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

            if done_when is not None and done_when():
                return True
            current_mtime = self._latest_mtime(project_dir)
            now = clock_fn()
            if current_mtime <= 0.0:
                last_mtime = current_mtime
                stable_since = now
            elif current_mtime == last_mtime:
                if now - stable_since >= stable_req:
                    return True
            else:
                last_mtime = current_mtime
                stable_since = now

        if is_killed(active_kill):
            if self.audit:
                self.audit.log("antigravity_wait_aborted_kill", project_dir=project_dir)
            return False

        if self.ask_human and ask_on_timeout:
            reply = raise_if_denied_or_aborted(
                self.ask_human(
                    "Antigravity build has been running for 10 minutes. Has it finished generating code? [y/N]: "
                )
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
    kill: Any | None = None,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    pyautogui_module: Any | None = None,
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
        if key not in calibration_data or not isinstance(calibration_data[key], dict):
            calibration_data[key] = {}
        calibration_data[key]["x"] = pos.x
        calibration_data[key]["y"] = pos.y
        calibration_data[key]["calibrated"] = True

    os.makedirs(os.path.dirname(CALIBRATION_PATH), exist_ok=True)
    with open(CALIBRATION_PATH, "w", encoding="utf-8") as f:
        json.dump(calibration_data, f, indent=2)

    print("\n" + "-" * 70)
    print(f"Calibration saved successfully to: {CALIBRATION_PATH}")
    print("=" * 70 + "\n")
    return 0
