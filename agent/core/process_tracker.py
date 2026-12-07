"""Tracked subprocess lifecycle management with tree cleanup.

Tracks ONLY PIDs explicitly registered or launched by the agent and ensures
those processes (and their child process trees) are terminated cleanly on:
- normal exit
- unhandled exceptions
- KillSwitch triggers
- pyautogui FailSafeException
- interpreter exit via atexit safety net

Never scans for or terminates untracked processes (e.g. user's personal Chrome).
"""
from __future__ import annotations

import atexit
import ctypes
import errno
import os
import signal
import subprocess
import sys
import threading
import time
import weakref
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional, Sequence, Union

ProcessTableFn = Callable[[], Iterable[tuple[int, int]]]
PidActionFn = Callable[[int], None]
PidAliveFn = Callable[[int], bool]

_STILL_ACTIVE = 259
_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_ERROR_ACCESS_DENIED = 5
_ERROR_INVALID_PARAMETER = 87


def is_failsafe_exception(exc: Optional[BaseException]) -> bool:
    """Return True if *exc* is a pyautogui FailSafeException."""
    if exc is None:
        return False
    try:
        from core.killswitch import is_failsafe

        return bool(is_failsafe(exc))
    except Exception:
        return type(exc).__name__ == "FailSafeException"


def _extract_pid(target: Union[int, Any]) -> Optional[int]:
    """Extract a positive integer PID from an int or Popen-like object."""
    if isinstance(target, bool):
        return None
    if isinstance(target, int):
        return target if target > 0 else None
    pid = getattr(target, "pid", None)
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        return pid
    return None


# ---------------------------------------------------------------------------
# Platform-specific process enumeration, liveness, and termination defaults
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    from ctypes import wintypes

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    def _win32_list_processes() -> list[tuple[int, int]]:
        kernel32 = ctypes.windll.kernel32
        snap = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        invalid_handle = ctypes.c_void_p(-1).value
        if not snap or snap == invalid_handle:
            return []
        pairs: list[tuple[int, int]] = []
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                pairs.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID)))
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
        return pairs

    def _win32_is_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error() or kernel32.GetLastError()
            return err == _ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return int(exit_code.value) == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)

    def _win32_terminate_pid(pid: int) -> None:
        if pid <= 0 or pid == os.getpid():
            return
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_PROCESS_TERMINATE, False, pid)
        if not handle:
            err = ctypes.get_last_error() or kernel32.GetLastError()
            if err == _ERROR_INVALID_PARAMETER:
                return
            return
        try:
            kernel32.TerminateProcess(handle, 1)
        finally:
            kernel32.CloseHandle(handle)


def _posix_list_processes() -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    if os.path.isdir("/proc"):
        try:
            for name in os.listdir("/proc"):
                if not name.isdigit():
                    continue
                try:
                    with open(f"/proc/{name}/stat", "r", encoding="utf-8", errors="replace") as f:
                        stat_line = f.read()
                    rparen = stat_line.rfind(")")
                    if rparen == -1:
                        continue
                    rest = stat_line[rparen + 2 :].split()
                    if len(rest) >= 2:
                        pairs.append((int(name), int(rest[1])))
                except (OSError, ValueError):
                    continue
            return pairs
        except OSError:
            pass

    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid=,ppid="],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2.0,
        )
        for line in out.splitlines():
            parts = line.strip().split()
            if len(parts) == 2:
                try:
                    pairs.append((int(parts[0]), int(parts[1])))
                except ValueError:
                    continue
    except Exception:
        pass
    return pairs


def _posix_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _posix_signal_pid(pid: int, sig: int) -> None:
    if pid <= 0 or pid == os.getpid():
        return
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        return


def _default_list_processes() -> list[tuple[int, int]]:
    try:
        if sys.platform == "win32":
            return _win32_list_processes()
        return _posix_list_processes()
    except Exception:
        return []


def _default_is_alive(pid: int) -> bool:
    if sys.platform == "win32":
        return _win32_is_alive(pid)
    return _posix_is_alive(pid)


def _default_terminate_pid(pid: int) -> None:
    if sys.platform == "win32":
        _win32_terminate_pid(pid)
    else:
        _posix_signal_pid(pid, signal.SIGTERM)


def _default_kill_pid(pid: int) -> None:
    if sys.platform == "win32":
        _win32_terminate_pid(pid)
    else:
        _posix_signal_pid(pid, signal.SIGKILL)


def _collect_tree_bottom_up(
    root_pids: Iterable[int],
    proc_pairs: Iterable[tuple[int, int]],
) -> list[int]:
    """Return tracked root PIDs and their strict descendants in bottom-up order.

    Walks ONLY downward from *root_pids* (parent -> child) and never includes
    parent PIDs, siblings, or unrelated processes. Guards against cycles and
    never returns PID <= 0 or the current process PID.
    """
    self_pid = os.getpid()
    children_by_ppid: dict[int, list[int]] = {}
    for pid, ppid in proc_pairs:
        if pid <= 0 or pid == self_pid or pid == ppid:
            continue
        children_by_ppid.setdefault(ppid, []).append(pid)

    ordered: list[int] = []
    seen: set[int] = set()

    def _visit(node: int) -> None:
        if node <= 0 or node == self_pid or node in seen:
            return
        seen.add(node)
        for child in children_by_ppid.get(node, ()):
            _visit(child)
        ordered.append(node)

    for root in root_pids:
        _visit(root)

    return ordered


@dataclass
class _TrackedEntry:
    pid: int
    proc: Optional[Any] = None
    label: str = ""
    own_pgroup: bool = False


class ProcessTracker:
    """Tracks explicitly registered/launched PIDs and cleans up their process trees.

    Supports one shared cleanup lifecycle across:
    - context manager ``__enter__`` / ``__exit__`` (normal exit, exceptions, FailSafeException)
    - ``KillSwitch`` trigger callback
    - ``atexit`` safety net
    """

    def __init__(
        self,
        *,
        kill: Optional[Any] = None,
        audit: Optional[Any] = None,
        grace_seconds: float = 2.0,
        poll_interval: float = 0.05,
        list_processes: Optional[ProcessTableFn] = None,
        terminate_pid: Optional[PidActionFn] = None,
        kill_pid: Optional[PidActionFn] = None,
        is_alive: Optional[PidAliveFn] = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        popen_fn: Optional[Callable[..., Any]] = None,
        register_atexit: bool = True,
        atexit_register: Optional[Callable[..., Any]] = None,
        atexit_unregister: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._lock = threading.RLock()
        self._tracked: dict[int, _TrackedEntry] = {}
        self.kill = kill
        self.audit = audit
        self.grace_seconds = max(0.0, float(grace_seconds))
        self.poll_interval = max(0.001, float(poll_interval))
        self._sleep = sleep
        self._clock = clock

        self._custom_list = list_processes is not None
        self._custom_terminate = terminate_pid is not None
        self._custom_kill = kill_pid is not None
        self._custom_alive = is_alive is not None

        self._list_processes: ProcessTableFn = (
            list_processes if list_processes is not None else _default_list_processes
        )
        self._terminate_pid: PidActionFn = (
            terminate_pid if terminate_pid is not None else _default_terminate_pid
        )
        if kill_pid is not None:
            self._kill_pid: PidActionFn = kill_pid
        elif terminate_pid is not None:
            # Never fall back to real OS kill when terminate_pid is mocked/injected.
            self._kill_pid = terminate_pid
        else:
            self._kill_pid = _default_kill_pid

        self._is_alive_fn: Optional[PidAliveFn] = is_alive
        self._popen_fn = popen_fn
        self._register_atexit_enabled = register_atexit
        self._atexit_register = atexit_register if atexit_register is not None else atexit.register
        self._atexit_unregister = (
            atexit_unregister if atexit_unregister is not None else atexit.unregister
        )
        self._atexit_cb: Optional[Callable[[], None]] = None
        self._attached_kill_ids: set[int] = set()

        self.last_cleanup_reason: Optional[str] = None
        self.cleanup_history: list[dict[str, Any]] = []

        if kill is not None:
            self.attach_killswitch(kill)

    @property
    def tracked_pids(self) -> frozenset[int]:
        """Return an immutable snapshot of currently tracked root PIDs."""
        with self._lock:
            return frozenset(self._tracked.keys())

    def _ensure_atexit_registered(self) -> None:
        if not self._register_atexit_enabled or self._atexit_cb is not None:
            return
        self_ref = weakref.ref(self)

        def _on_atexit() -> None:
            tracker = self_ref()
            if tracker is not None:
                tracker.cleanup(reason="atexit")

        self._atexit_cb = _on_atexit
        try:
            self._atexit_register(_on_atexit)
        except Exception:
            self._atexit_cb = None

    def _unregister_atexit(self) -> None:
        cb = self._atexit_cb
        if cb is None:
            return
        self._atexit_cb = None
        try:
            self._atexit_unregister(cb)
        except Exception:
            pass

    def _on_kill(self) -> None:
        self.cleanup(reason="kill_switch")

    def attach_killswitch(self, kill: Any) -> None:
        """Bind a KillSwitch so triggering it immediately cleans up tracked PIDs."""
        if kill is None:
            return
        with self._lock:
            self.kill = kill
            kid = id(kill)
            if kid not in self._attached_kill_ids:
                add_cb = getattr(kill, "add_callback", None)
                if callable(add_cb):
                    add_cb(self._on_kill)
                self._attached_kill_ids.add(kid)
        if getattr(kill, "is_set", lambda: False)():
            self.cleanup(reason="kill_switch")

    def track(
        self,
        target: Union[int, Any],
        *,
        label: str = "",
        own_pgroup: bool = False,
    ) -> Optional[int]:
        """Register a PID or Popen-like object for managed lifecycle cleanup."""
        pid = _extract_pid(target)
        if pid is None or pid == os.getpid():
            return None
        proc = None if isinstance(target, int) else target
        with self._lock:
            self._tracked[pid] = _TrackedEntry(
                pid=pid,
                proc=proc,
                label=label,
                own_pgroup=own_pgroup,
            )
            self._ensure_atexit_registered()
        if self.kill is not None and getattr(self.kill, "is_set", lambda: False)():
            self.cleanup(reason="kill_switch")
        return pid

    def untrack(self, target: Union[int, Any]) -> bool:
        """Remove a PID or Popen-like object from tracking. Returns True if present."""
        pid = _extract_pid(target)
        if pid is None:
            return False
        with self._lock:
            return self._tracked.pop(pid, None) is not None

    def launch(
        self,
        cmd: Sequence[str],
        *,
        label: str = "",
        **popen_kwargs: Any,
    ) -> Any:
        """Launch a subprocess with process-group isolation and track its PID."""
        kwargs = dict(popen_kwargs)
        own_pgroup = False
        using_real_popen = self._popen_fn is None
        fn = self._popen_fn if self._popen_fn is not None else subprocess.Popen

        if using_real_popen:
            if sys.platform == "win32":
                new_group_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                if new_group_flag:
                    kwargs["creationflags"] = kwargs.get("creationflags", 0) | new_group_flag
                    own_pgroup = True
            else:
                if "start_new_session" not in kwargs and "preexec_fn" not in kwargs:
                    kwargs["start_new_session"] = True
                    own_pgroup = True

        proc = fn(cmd, **kwargs)
        self.track(proc, label=label, own_pgroup=own_pgroup)
        return proc

    def _safe_list_processes(self) -> list[tuple[int, int]]:
        try:
            return list(self._list_processes())
        except Exception:
            return []

    def _is_pid_alive(
        self,
        pid: int,
        entry: Optional[_TrackedEntry] = None,
        known_live_pids: Optional[set[int]] = None,
    ) -> bool:
        if pid <= 0 or pid == os.getpid():
            return False
        if entry is not None and entry.proc is not None:
            poll_fn = getattr(entry.proc, "poll", None)
            if callable(poll_fn):
                try:
                    if poll_fn() is not None:
                        return False
                except Exception:
                    pass
        if self._is_alive_fn is not None:
            try:
                return bool(self._is_alive_fn(pid))
            except Exception:
                return False
        if self._custom_list:
            if known_live_pids is not None:
                return pid in known_live_pids
            return pid in {p for p, _ in self._safe_list_processes()}
        return _default_is_alive(pid)

    def _signal_one(
        self,
        pid: int,
        entry: Optional[_TrackedEntry],
        *,
        force: bool,
    ) -> None:
        if pid <= 0 or pid == os.getpid():
            return
        use_custom = self._custom_kill if force else self._custom_terminate
        try:
            if not use_custom and entry is not None and entry.proc is not None:
                method = getattr(entry.proc, "kill" if force else "terminate", None)
                if callable(method):
                    method()
                    return
            fn = self._kill_pid if force else self._terminate_pid
            fn(pid)
        except ProcessLookupError:
            return
        except OSError as exc:
            if exc.errno in (errno.ESRCH, errno.EINVAL):
                return
            winerr = getattr(exc, "winerror", None)
            if winerr in (_ERROR_INVALID_PARAMETER,):
                return
        except Exception:
            return

    def _reap_proc(self, entry: Optional[_TrackedEntry]) -> None:
        if entry is None or entry.proc is None:
            return
        wait_fn = getattr(entry.proc, "wait", None)
        if callable(wait_fn):
            try:
                wait_fn(timeout=0)
            except Exception:
                pass

    def _log_audit(self, event: str, **fields: Any) -> None:
        if self.audit is None:
            return
        log_fn = getattr(self.audit, "log", None)
        if callable(log_fn):
            try:
                log_fn(event, **fields)
            except Exception:
                pass

    def cleanup(self, reason: str = "manual") -> dict[str, Any]:
        """Terminate all tracked PIDs and their descendant processes cleanly."""
        with self._lock:
            summary: dict[str, Any] = {
                "reason": reason,
                "roots": [],
                "terminated": [],
                "killed": [],
                "already_exited": [],
            }
            if not self._tracked:
                self.last_cleanup_reason = reason
                return summary

            entries = dict(self._tracked)
            roots = list(entries.keys())
            summary["roots"] = roots

            proc_pairs = self._safe_list_processes()
            known_live = {p for p, _ in proc_pairs}
            targets = _collect_tree_bottom_up(roots, proc_pairs)

            signaled: list[int] = []
            for pid in targets:
                entry = entries.get(pid)
                if not self._is_pid_alive(pid, entry, known_live):
                    summary["already_exited"].append(pid)
                    self._reap_proc(entry)
                    continue
                self._signal_one(pid, entry, force=False)
                signaled.append(pid)
                summary["terminated"].append(pid)

            still_alive = list(signaled)
            if still_alive and self.grace_seconds > 0:
                deadline = self._clock() + self.grace_seconds
                max_polls = max(1, int(self.grace_seconds / self.poll_interval) + 2)
                polls = 0
                while still_alive:
                    next_alive: list[int] = []
                    for pid in still_alive:
                        entry = entries.get(pid)
                        if self._is_pid_alive(pid, entry):
                            next_alive.append(pid)
                        else:
                            self._reap_proc(entry)
                    still_alive = next_alive
                    polls += 1
                    if not still_alive or self._clock() >= deadline or polls >= max_polls:
                        break
                    self._sleep(self.poll_interval)
            elif still_alive:
                still_alive = [
                    pid for pid in still_alive if self._is_pid_alive(pid, entries.get(pid))
                ]

            for pid in still_alive:
                entry = entries.get(pid)
                self._signal_one(pid, entry, force=True)
                summary["killed"].append(pid)
                self._reap_proc(entry)

            for root in roots:
                self._tracked.pop(root, None)

            self.last_cleanup_reason = reason
            self.cleanup_history.append(summary)
            self._log_audit(
                "process_cleanup",
                reason=reason,
                roots=roots,
                terminated=summary["terminated"],
                killed=summary["killed"],
                already_exited=summary["already_exited"],
            )
            return summary

    def close(self, reason: str = "close") -> dict[str, Any]:
        """Clean up tracked processes and unregister atexit handler."""
        summary = self.cleanup(reason=reason)
        self._unregister_atexit()
        return summary

    def __enter__(self) -> ProcessTracker:
        if self.kill is not None:
            self.attach_killswitch(self.kill)
        with self._lock:
            self._ensure_atexit_registered()
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Any,
    ) -> bool:
        if exc_val is not None:
            reason = "failsafe" if is_failsafe_exception(exc_val) else "exception"
        elif self.kill is not None and getattr(self.kill, "is_set", lambda: False)():
            reason = "kill_switch"
        else:
            reason = "normal_exit"

        try:
            self.cleanup(reason=reason)
        finally:
            self._unregister_atexit()
        return False
