"""Subprocess supervisor for a single Hush orchestrator run."""

from __future__ import annotations

import collections
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from core import control_files
from core.audit import redact, verify_chain
from core.browsers import VALID_BROWSER_SETTINGS
from core.checkpoint import load_checkpoint
from core.constants import AGENT_DIR, DATA_DIR, MAX_STEPS_DEFAULT, RUNS_DIR
from core.process_tracker import ProcessTracker, _collect_tree_bottom_up, _extract_pid

RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")
SETTINGS_PATH = os.path.join(DATA_DIR, "config", "settings.json")
SECRET_KEYS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "NTFY_TOPIC")
# Values scrubbed from anything shown to the browser. The access token is not a run secret (it is never passed to a
# run), but it must never come back out through a log line or a report either.
REDACT_ENV_KEYS = (*SECRET_KEYS, "HUSH_ACCESS_TOKEN")
MIN_STEPS_LIMIT = 5
MAX_STEPS_LIMIT = 200
MAX_BROWSER_PATH_CHARS = 260
MAX_CALLS_LIMIT = 100_000

_EXTRA_SECRET_RE = re.compile(r"\b(?:sk-[a-zA-Z0-9_-]{16,}|gho_[a-zA-Z0-9]{20,}|xox[baprs]-[a-zA-Z0-9_-]{16,})\b")

DEFAULT_SETTINGS: dict[str, Any] = {
    "provider": "gemma",
    "model": "",
    "max_steps": MAX_STEPS_DEFAULT,
    "browser": "chrome",
    "browser_path": "",
    "import_profile": False,
    "demo": True,
    "demo_answer": "",
    "demo_limit": False,
    "plan_only": False,
    "log_text": False,
    "use_pipeline": True,
    "background": False,
    "engine": "desktop",
    # Visible cursor and control window during real desktop runs (Windows only).
    "show_overlay": True,
    # Blur screenshots outside the window being worked in before they go to the model.
    "privacy_shield": False,
    # Stop cleanly after this many model calls in one run (0 = no limit).
    "max_calls": 0,
}


class RunnerError(Exception):
    """Operation not allowed in the current state."""


class SettingsError(ValueError):
    """Raised when incoming settings fail validation."""


def redact_text(text: str, secrets_map: dict[str, str] | None = None) -> str:
    """Scrub active secret values and known token patterns from text."""
    if not isinstance(text, str):
        return text
    out = text
    candidates: list[str] = []
    for key in REDACT_ENV_KEYS:
        if secrets_map:
            val = (secrets_map.get(key) or "").strip()
            if len(val) >= 6:
                candidates.append(val)
        env_val = (os.getenv(key) or "").strip()
        if len(env_val) >= 6:
            candidates.append(env_val)
    for val in sorted(set(candidates), key=len, reverse=True):
        if val in out:
            out = out.replace(val, "[REDACTED]")
    out = redact(out, limit=-1)
    out = _EXTRA_SECRET_RE.sub("[REDACTED]", out)
    return out


def redact_value(value: Any, secrets_map: dict[str, str] | None = None) -> Any:
    """``redact_text`` applied to every string inside a JSON-like value (dicts, lists, strings)."""
    if isinstance(value, str):
        return redact_text(value, secrets_map)
    if isinstance(value, dict):
        return {k: redact_value(v, secrets_map) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v, secrets_map) for v in value]
    return value


def _is_valid_steps(steps: Any) -> bool:
    return isinstance(steps, int) and not isinstance(steps, bool) and MIN_STEPS_LIMIT <= steps <= MAX_STEPS_LIMIT


def _is_valid_calls(calls: Any) -> bool:
    return isinstance(calls, int) and not isinstance(calls, bool) and 0 <= calls <= MAX_CALLS_LIMIT


def clean_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Whitelist and type-check settings."""
    out = dict(DEFAULT_SETTINGS)
    if data.get("provider") in ("gemma", "openai"):
        out["provider"] = data["provider"]
    model = str(data.get("model", "") or "").strip()
    if re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9._:/-]{0,79})?", model):
        out["model"] = model
    steps = data.get("max_steps", DEFAULT_SETTINGS["max_steps"])
    if _is_valid_steps(steps):
        out["max_steps"] = steps
    browser_raw = data.get("browser")
    if isinstance(browser_raw, str) and browser_raw.strip().lower() in VALID_BROWSER_SETTINGS:
        out["browser"] = browser_raw.strip().lower()
    raw_bpath = data.get("browser_path")
    if isinstance(raw_bpath, str):
        cleaned_bp = raw_bpath.strip()
        if (
            len(cleaned_bp) <= MAX_BROWSER_PATH_CHARS
            and not any(ch in cleaned_bp for ch in ("\x00", "\n", "\r"))
        ):
            out["browser_path"] = cleaned_bp
    if data.get("engine") in ("desktop", "api"):
        out["engine"] = data["engine"]
    calls = data.get("max_calls", DEFAULT_SETTINGS["max_calls"])
    if _is_valid_calls(calls):
        out["max_calls"] = calls
    for key in (
        "demo",
        "demo_limit",
        "plan_only",
        "log_text",
        "use_pipeline",
        "background",
        "import_profile",
        "show_overlay",
        "privacy_shield",
    ):
        if key in data:
            out[key] = bool(data[key])
    out["demo_answer"] = str(data.get("demo_answer", "") or "")[:500]
    return out


def validate_settings(data: Any) -> dict[str, Any]:
    """Validate incoming settings strictly against bounds and return a whitelisted copy."""
    if not isinstance(data, dict):
        raise SettingsError("Settings must be a JSON object.")
    if "max_steps" in data and not _is_valid_steps(data["max_steps"]):
        raise SettingsError(f"max_steps must be an integer between {MIN_STEPS_LIMIT} and {MAX_STEPS_LIMIT}.")
    if "max_calls" in data and not _is_valid_calls(data["max_calls"]):
        raise SettingsError(f"max_calls must be an integer between 0 and {MAX_CALLS_LIMIT} (0 means no limit).")
    if "browser" in data:
        b = str(data["browser"] or "").strip().lower()
        if b not in VALID_BROWSER_SETTINGS:
            allowed = ", ".join(VALID_BROWSER_SETTINGS)
            raise SettingsError(f"browser must be one of: {allowed}.")
    if "browser_path" in data:
        bp = data["browser_path"]
        if not isinstance(bp, str) or len(bp.strip()) > MAX_BROWSER_PATH_CHARS or any(
            ch in bp for ch in ("\x00", "\n", "\r")
        ):
            raise SettingsError("Invalid browser_path.")
    return clean_settings(data)


def load_settings() -> dict[str, Any]:
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return dict(DEFAULT_SETTINGS)
        return clean_settings(data)
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)


def save_settings(data: dict[str, Any]) -> dict[str, Any]:
    clean = validate_settings(data)
    os.makedirs(os.path.dirname(SETTINGS_PATH), exist_ok=True)
    tmp = SETTINGS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(clean, f, indent=2)
    os.replace(tmp, SETTINGS_PATH)
    return clean


_OFFSETS: dict[str, tuple[int, int]] = {}  # run_id -> (last seq returned, byte offset after it)
_OFFSETS_LOCK = threading.Lock()


def _audit_path(run_id: str) -> str:
    return os.path.join(RUNS_DIR, run_id, "audit.jsonl")


def read_events(run_id: str, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    """Read audit entries with seq > after.

    The log is append-only with one entry per line, so a repeat poll resumes from the byte offset
    where the previous poll stopped instead of re-reading the whole file.
    """
    if not RUN_ID_RE.match(run_id):
        return []
    base = os.path.realpath(RUNS_DIR)
    try:
        entries = os.listdir(base)
    except OSError:
        return []
    match = next((name for name in entries if name == run_id), None)
    if match is None:
        return []
    path = os.path.join(base, match, "audit.jsonl")
    out: list[dict[str, Any]] = []
    with _OFFSETS_LOCK:
        known_seq, offset = _OFFSETS.get(run_id, (0, 0))
    if not (after > 0 and after == known_seq):
        offset = 0  # the cache only helps a client that is up to date
    try:
        if offset > os.path.getsize(path):
            offset = 0
        with open(path, "rb") as f:
            f.seek(offset)
            pos = offset
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # half-written last line: picked up on the next poll
                pos += len(raw)
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("seq", 0) > after:
                    out.append(entry)
                    if len(out) >= limit:
                        break
        if out:
            with _OFFSETS_LOCK:
                _OFFSETS[run_id] = (out[-1]["seq"], pos)
    except OSError:
        pass
    return out


def read_tail_events(run_id: str, window: int = 131072) -> list[dict[str, Any]]:
    """Return the newest complete audit entries (last ``window`` bytes), oldest first."""
    if not RUN_ID_RE.match(run_id):
        return []
    try:
        path = _audit_path(run_id)
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - window))
            chunk = f.read()
    except OSError:
        return []
    entries: list[dict[str, Any]] = []
    for raw in chunk.splitlines():
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def _count_lines(path: str) -> int:
    try:
        with open(path, "rb") as f:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b""))
    except OSError:
        return 0


def list_runs(secrets_map: dict[str, str] | None = None) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    if not os.path.isdir(RUNS_DIR):
        return runs
    for name in os.listdir(RUNS_DIR):
        run_dir = os.path.join(RUNS_DIR, name)
        if not RUN_ID_RE.match(name) or not os.path.isdir(run_dir):
            continue
        state = load_checkpoint(run_dir)
        path = _audit_path(name)
        tail = read_tail_events(name, window=65536)
        last = tail[-1].get("event") if tail else None
        try:
            with open(path, "rb") as fh:
                head = json.loads(fh.readline() or b"{}")
        except (OSError, ValueError):
            head = {}
        mode = head.get("mode") if isinstance(head, dict) else None
        outcome = "finished" if last == "finish" else last
        runs.append(
            {
                "run_id": name,
                "idea": redact_text(state.idea, secrets_map) if state else "",
                "step": state.step if state else 0,
                "phase": state.phase if state else "",
                "mode": mode,
                "events": _count_lines(path),
                "last_event": last,
                "outcome": outcome,
            }
        )
    runs.sort(key=lambda r: r["run_id"], reverse=True)
    return runs


class RunManager:
    """Owns at most one orchestrator subprocess."""

    def __init__(
        self,
        tracker_factory: Callable[[], ProcessTracker] | None = None,
        entry_script: str = "orchestrator.py",
    ) -> None:
        self._lock = threading.Lock()
        self._console_lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._run_id: str | None = None
        self._before: set[str] = set()
        self._console: collections.deque[str] = collections.deque(maxlen=400)
        self._exit_code: int | None = None
        self._started_at: float | None = None
        self._answered_seq = 0
        self._stopped_by_user = False
        self.secrets: dict[str, str] = {}
        self._tracker_factory = tracker_factory
        self._tracker: ProcessTracker | None = None
        self._entry_script = entry_script

    def _new_tracker(self) -> ProcessTracker:
        if self._tracker_factory is not None:
            return self._tracker_factory()
        return ProcessTracker(grace_seconds=0.0, register_atexit=False)

    # -- helpers -----------------------------------------------------------
    def redact_text(self, text: str) -> str:
        """Scrub secret patterns and in-memory secret values from text."""
        return redact_text(text, self.secrets)

    def redact_value(self, value: Any) -> Any:
        """Scrub every string inside a JSON-like value."""
        return redact_value(value, self.secrets)

    def _existing_runs(self) -> set[str]:
        return set(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else set()

    def _reader(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                clean_line = self.redact_text(line.rstrip("\r\n"))
                with self._console_lock:
                    self._console.append(clean_line)
        finally:
            proc.wait()
            if self._tracker is not None:
                self._tracker.untrack(proc)
            if self._proc is proc:
                self._exit_code = proc.returncode

    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _resolve_run_id(self) -> str | None:
        if self._run_id:
            return self._run_id
        new = sorted(self._existing_runs() - self._before)
        new = [n for n in new if RUN_ID_RE.match(n)]
        if new:
            self._run_id = new[-1]
        return self._run_id

    # -- commands ----------------------------------------------------------
    def start(self, idea: str, settings: dict[str, Any], resume: str | None = None) -> None:
        with self._lock:
            if self.running():
                raise RunnerError("A run is already in progress.")
            try:
                s = validate_settings(settings)
            except SettingsError as exc:
                raise RunnerError(str(exc)) from exc
            idea = idea.strip()
            if not idea and not resume and not (s["demo"] and s["engine"] != "api"):
                raise RunnerError("Describe what to build, or enable demo mode.")
            if resume and not RUN_ID_RE.match(resume) and resume != "latest":
                raise RunnerError("Invalid run id.")
            args = [sys.executable, "-u", self._entry_script]
            if resume:
                args += ["--resume", resume]
            api_engine = s["engine"] == "api"
            if api_engine:
                args += ["--engine", "api"]
            if s["demo"] and not api_engine:
                args.append("--demo")
                if s["demo_limit"]:
                    args.append("--demo-limit")
                if s["demo_answer"]:
                    args.append(f"--demo-answer={s['demo_answer']}")
            if s["plan_only"] and not api_engine:
                args.append("--plan-only")
            if s["log_text"]:
                args.append("--log-text")
            if s["background"] and not s["demo"] and not api_engine:
                args.append("--background")
            if s["use_pipeline"] and not api_engine:
                args.append("--pipeline")
            args += ["--provider", s["provider"], "--max-steps", str(s["max_steps"])]
            if not api_engine and s.get("browser"):
                args += ["--browser", s["browser"]]
            if s.get("max_calls"):
                args += ["--max-calls", str(s["max_calls"])]
            if s.get("privacy_shield") and not api_engine:
                args.append("--privacy-shield")
            if not s.get("show_overlay", True) and not api_engine:
                args.append("--no-overlay")
            if s["model"]:
                args += ["--model", s["model"]]
            if not resume and idea:
                args += ["--", idea]

            env = dict(os.environ)
            env.update({k: v for k, v in self.secrets.items() if k in SECRET_KEYS and v})
            env["HUSH_BROWSER"] = str(s.get("browser", "chrome") or "chrome")
            if s.get("browser_path"):
                env["HUSH_BROWSER_PATH"] = str(s["browser_path"])
            if s.get("import_profile"):
                env["HUSH_IMPORT_PROFILE"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"

            self._before = self._existing_runs()
            self._run_id = resume if resume and resume != "latest" else None
            with self._console_lock:
                self._console.clear()
            self._exit_code = None
            self._answered_seq = 0
            self._stopped_by_user = False
            self._started_at = time.time()
            kwargs: dict[str, Any] = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            self._tracker = self._new_tracker()
            self._proc = subprocess.Popen(
                args,
                cwd=AGENT_DIR,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **kwargs,
            )
            self._tracker.track(
                self._proc,
                label="orchestrator",
                own_pgroup=(os.name == "nt"),
            )
            threading.Thread(target=self._reader, args=(self._proc,), daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            if not self.running():
                raise RunnerError("No run is active.")
            if self._proc is None:
                raise RunnerError("No run is active.")
            proc = self._proc
            self._stopped_by_user = True
            tracker = self._tracker if self._tracker is not None else self._new_tracker()
            self._tracker = tracker
            root_pid = _extract_pid(proc)
            tracker.track(proc, label="orchestrator", own_pgroup=(os.name == "nt"))

            # Snapshot strict descendants BEFORE signaling so OS parent-exit reparenting
            # cannot orphan run-owned Chrome or Antigravity children.
            proc_pairs = tracker._safe_list_processes()
            subtree_pids = _collect_tree_bottom_up([root_pid], proc_pairs) if root_pid is not None else []
            descendant_pids = [pid for pid in subtree_pids if pid != root_pid]
            for child_pid in descendant_pids:
                tracker.track(child_pid, label="orchestrator_child")

            # Graceful shutdown signal first so cli.py's finally block runs ctx.browser.close().
            try:
                if os.name == "nt" and hasattr(signal, "CTRL_BREAK_EVENT"):
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    proc.terminate()
            except (ProcessLookupError, OSError, ValueError):
                if proc.poll() is None:
                    try:
                        proc.terminate()
                    except (ProcessLookupError, OSError):
                        pass

            timed_out = False
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                timed_out = True

            if timed_out:
                tracker.cleanup(reason="stop_timeout")
                try:
                    proc.wait(timeout=2)
                except (subprocess.TimeoutExpired, OSError):
                    pass
                return

            surviving = [pid for pid in descendant_pids if tracker._is_pid_alive(pid)]
            tracker.untrack(proc)
            if surviving:
                for child_pid in descendant_pids:
                    if child_pid not in surviving:
                        tracker.untrack(child_pid)
                tracker.cleanup(reason="stop_orphaned_children")
            else:
                for child_pid in descendant_pids:
                    tracker.untrack(child_pid)

    def answer(self, text: str) -> None:
        with self._lock:
            if not self.running() or self._proc is None or self._proc.stdin is None:
                raise RunnerError("No run is waiting for an answer.")
            pending = self._pending_question()
            if not pending:
                raise RunnerError("The agent is not asking anything right now.")
            try:
                self._proc.stdin.write(text.replace("\r", " ").replace("\n", " ") + "\n")
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise RunnerError("The run has ended.") from exc
            self._answered_seq = pending["seq"]

    def _pending_question(self) -> dict[str, Any] | None:
        run_id = self._resolve_run_id()
        if not run_id or not self.running():
            return None
        events = read_tail_events(run_id)
        if not events:
            return None
        for entry in reversed(events):
            seq = entry.get("seq", 0)
            if seq <= self._answered_seq:
                break
            event_name = entry.get("event")
            if event_name in (
                "gate_timeout",
                "gate_aborted_kill",
                "gate_input_unavailable",
            ):
                return None
            if event_name != "gate":
                continue
            f = entry.get("fields", {})
            if f.get("trigger") != "human_notification":
                continue
            with self._console_lock:
                console_snapshot = list(self._console)
            message = self.redact_text(str(f.get("reason", "")))
            for line in reversed(console_snapshot):
                if "ATTENTION NEEDED:" in line:
                    message = self.redact_text(line.split("ATTENTION NEEDED:", 1)[1].strip())
                    break
            return {"seq": seq, "message": message}
        return None

    # -- status ------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._lock:
            run_id = self._resolve_run_id()
            running = self.running()
            state = load_checkpoint(os.path.join(RUNS_DIR, run_id)) if run_id else None
            if running:
                phase = "running"
            elif self._proc is None:
                phase = "idle"
            elif self._stopped_by_user:
                phase = "stopped"
            else:
                phase = {0: "finished", 3: "killed", 2: "failsafe", 4: "max_steps"}.get(
                    self._exit_code if self._exit_code is not None else -1, "error"
                )
            with self._console_lock:
                console_tail = list(self._console)[-120:]
            has_frame = False
            has_report = False
            if run_id:
                run_dir = os.path.join(RUNS_DIR, run_id)
                has_frame = os.path.isfile(os.path.join(run_dir, "frames", "latest.png"))
                has_report = os.path.isfile(os.path.join(run_dir, "REPORT.md"))
            return {
                "state": phase,
                "run_id": run_id,
                "exit_code": self._exit_code,
                "started_at": self._started_at,
                "idea": self.redact_text(state.idea) if state else None,
                "step": state.step if state else 0,
                "pipeline_phase": state.phase if state else None,
                "question": self._pending_question(),
                "paused": bool(run_id and control_files.is_paused(os.path.join(RUNS_DIR, run_id))),
                "has_frame": has_frame,
                "has_report": has_report,
                "console": console_tail,
            }

    def verify(self, run_id: str) -> dict[str, Any]:
        if not RUN_ID_RE.match(run_id):
            return {"ok": False, "events": 0, "error": "invalid run id"}
        ok, n, err = verify_chain(os.path.join(RUNS_DIR, run_id, "audit.jsonl"))
        return {"ok": ok, "events": n, "error": err}
