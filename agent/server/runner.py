"""Subprocess supervisor for a single Hush orchestrator run."""
from __future__ import annotations

import base64
import collections
import datetime
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Optional

from core.audit import redact, verify_chain
from core.checkpoint import load_checkpoint
from core.constants import AGENT_DIR, MAX_STEPS_DEFAULT, RUNS_DIR
from core.process_tracker import ProcessTracker, _collect_tree_bottom_up, _extract_pid

RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")
SETTINGS_PATH = os.path.join(AGENT_DIR, "config", "settings.json")
SECRET_KEYS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "NTFY_TOPIC")
MIN_STEPS_LIMIT = 5
MAX_STEPS_LIMIT = 200
SCREENSHOT_PRIVACY_NOTICE = "Last saved run screenshot only (may contain private data)."
VERIFICATION_DIR = os.path.join(os.path.dirname(AGENT_DIR), "verification")
_DOCTOR_FILE_RE = re.compile(r"^doctor_[0-9]{8}_[0-9]{6}\.json$")
_HEALTH_CHECK_SPECS: tuple[tuple[str, str], ...] = (
    ("Interactive Desktop", "Interactive Desktop"),
    ("Screenshot Capture", "Screenshot Capture"),
    ("Kill Hotkey", "Emergency Kill Hotkey"),
    ("Failsafe", "Mouse-Corner Hardware Failsafe"),
    ("Gemini", "Gemini API Credentials"),
)

_EXTRA_SECRET_RE = re.compile(
    r"\b(?:sk-[a-zA-Z0-9_-]{16,}|gho_[a-zA-Z0-9]{20,}|xox[baprs]-[a-zA-Z0-9_-]{16,})\b"
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "provider": "gemma",
    "model": "",
    "max_steps": MAX_STEPS_DEFAULT,
    "demo": True,
    "demo_answer": "",
    "demo_limit": False,
    "plan_only": False,
    "log_text": False,
    "use_pipeline": True,
}


class RunnerError(Exception):
    """Operation not allowed in the current state."""


class SettingsError(ValueError):
    """Raised when incoming settings fail validation."""


def redact_text(text: str, secrets_map: Optional[dict[str, str]] = None) -> str:
    """Scrub active secret values and known token patterns from text."""
    if not isinstance(text, str):
        return text
    out = text
    candidates: list[str] = []
    for key in SECRET_KEYS:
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


def redact_value(val: Any, secrets_map: Optional[dict[str, str]] = None) -> Any:
    """Recursively scrub secrets across dicts, lists, and strings in API responses."""
    if isinstance(val, str):
        return redact_text(val, secrets_map)
    if isinstance(val, dict):
        return {k: redact_value(v, secrets_map) for k, v in val.items()}
    if isinstance(val, list):
        return [redact_value(v, secrets_map) for v in val]
    if isinstance(val, tuple):
        return [redact_value(v, secrets_map) for v in val]
    return val


_APPROVAL_PROMPT_RE = re.compile(
    r"(?:\(\s*yes\s*/\s*no\s*\)|\[\s*y\s*/\s*n\s*\]|\(\s*y\s*/\s*n\s*\)|"
    r"approve proceeding\?|has it completed\?|^approve\b|^confirm\b)",
    re.IGNORECASE,
)
_OPEN_ENDED_PROMPT_RE = re.compile(
    r"(?:how should i proceed|needs_human|which\b|how long\b|what should\b)",
    re.IGNORECASE,
)


def _classify_gate_kind(
    message: str,
    events: list[dict[str, Any]],
    gate_seq: int,
) -> str:
    """Classify a pending gate as yes/no 'approval' vs open-ended 'text' reply."""
    for entry in reversed(events):
        seq = entry.get("seq", 0)
        if seq >= gate_seq:
            continue
        if gate_seq - seq > 3:
            break
        ev_name = entry.get("event")
        if ev_name == "escalation_prompted":
            return "approval"
        if ev_name == "gate" and entry.get("fields", {}).get("trigger") == "loop_breaker":
            return "text"
    if _OPEN_ENDED_PROMPT_RE.search(message):
        return "text"
    if _APPROVAL_PROMPT_RE.search(message):
        return "approval"
    return "text"


def _is_valid_steps(steps: Any) -> bool:
    return (
        isinstance(steps, int)
        and not isinstance(steps, bool)
        and MIN_STEPS_LIMIT <= steps <= MAX_STEPS_LIMIT
    )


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
    for key in ("demo", "demo_limit", "plan_only", "log_text", "use_pipeline"):
        if key in data:
            out[key] = bool(data[key])
    out["demo_answer"] = str(data.get("demo_answer", "") or "")[:500]
    return out


def validate_settings(data: Any) -> dict[str, Any]:
    """Validate incoming settings strictly against bounds and return a whitelisted copy."""
    if not isinstance(data, dict):
        raise SettingsError("Settings must be a JSON object.")
    if "max_steps" in data and not _is_valid_steps(data["max_steps"]):
        raise SettingsError(
            f"max_steps must be an integer between {MIN_STEPS_LIMIT} and {MAX_STEPS_LIMIT}."
        )
    return clean_settings(data)


def load_settings() -> dict[str, Any]:
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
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


def read_events(
    run_id: str,
    after: int = 0,
    limit: int = 500,
    secrets_map: Optional[dict[str, str]] = None,
) -> list[dict[str, Any]]:
    """Read audit entries with seq > after and scrub secrets server-side."""
    if not RUN_ID_RE.match(run_id):
        return []
    path = os.path.join(RUNS_DIR, run_id, "audit.jsonl")
    out: list[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("seq", 0) > after:
                    out.append(redact_value(entry, secrets_map))
                    if len(out) >= limit:
                        break
    except OSError:
        pass
    return out


def _infer_stage_from_event(entry: dict[str, Any]) -> Optional[str]:
    """Infer pipeline stage label from an audit event without modifying log format."""
    ev_name = entry.get("event")
    f = entry.get("fields", {})
    if not isinstance(f, dict):
        f = {}
    explicit = f.get("stage") or f.get("pipeline_stage") or f.get("phase")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    tool = str(f.get("tool", "") or "")
    args = f.get("args", {})
    args_str = json.dumps(args) if isinstance(args, (dict, list)) else str(args or "")
    low = args_str.lower()
    if ev_name == "finish":
        return "done"
    if tool in ("antigravity_open_workspace", "antigravity_send_artifact", "antigravity_wait_done", "snapshot_project"):
        return "build"
    if tool.startswith("graph_"):
        return "graph_review"
    if "deep_research" in low or "deep research" in low or (tool == "browser_select_mode" and "deep" in low):
        return "deep_research"
    if "research_prompt" in low or "claude_bootstrap" in low:
        return "research_prompt"
    if "research_report" in low or "build_prompt_1" in low:
        return "build_spec" if ("build_prompt_1" in low or tool == "browser_send_artifact") else "deep_research"
    if "build_prompt" in low or "build_report" in low:
        return "graph_review"
    return None


def _summarize_live_activity(
    events: list[dict[str, Any]],
    running: bool,
    fallback_phase: Optional[str],
    secrets_map: Optional[dict[str, str]] = None,
) -> tuple[Optional[str], Optional[dict[str, Any]]]:
    """Derive current pipeline stage and any open in-flight tool call from audit events."""
    stage = fallback_phase
    pending_tool: Optional[dict[str, Any]] = None
    for entry in events:
        inferred = _infer_stage_from_event(entry)
        if inferred:
            stage = inferred
        ev_name = entry.get("event")
        fields = entry.get("fields", {})
        if not isinstance(fields, dict):
            fields = {}
        if ev_name == "tool_call":
            pending_tool = {
                "seq": entry.get("seq"),
                "tool": redact_text(str(fields.get("tool", "") or "unknown"), secrets_map),
                "stage": stage,
                "ts": entry.get("ts"),
            }
        elif ev_name in ("tool_result", "finish", "kill", "failsafe_abort", "gate_halt", "max_steps", "model_failure"):
            pending_tool = None
    if not running:
        pending_tool = None
    return stage, pending_tool


def list_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    if not os.path.isdir(RUNS_DIR):
        return runs
    for name in os.listdir(RUNS_DIR):
        run_dir = os.path.join(RUNS_DIR, name)
        if not RUN_ID_RE.match(name) or not os.path.isdir(run_dir):
            continue
        state = load_checkpoint(run_dir)
        events = read_events(name, 0, 100000)
        last = events[-1]["event"] if events else None
        mode = events[0].get("mode") if events else None
        outcome = "finished" if last == "finish" else last
        runs.append(
            {
                "run_id": name,
                "idea": redact_text(state.idea) if state else "",
                "step": state.step if state else 0,
                "phase": state.phase if state else "",
                "mode": mode,
                "events": len(events),
                "last_event": last,
                "outcome": outcome,
            }
        )
    runs.sort(key=lambda r: r["run_id"], reverse=True)
    return runs


def read_latest_screenshot_artifact(run_id: str) -> Optional[dict[str, Any]]:
    """Read only the latest saved PNG artifact from disk without ever capturing a frame."""
    if not RUN_ID_RE.match(run_id):
        return None
    run_dir = os.path.realpath(os.path.join(RUNS_DIR, run_id))
    if not os.path.isdir(run_dir):
        return None

    candidates: list[str] = []
    preferred = os.path.realpath(os.path.join(run_dir, "artifacts", "latest_screenshot.png"))
    if os.path.isfile(preferred):
        candidates.append(preferred)
    for sub in ("artifacts", "screenshots", "shots"):
        folder = os.path.realpath(os.path.join(run_dir, sub))
        if not os.path.isdir(folder):
            continue
        try:
            if os.path.commonpath([run_dir, folder]) != run_dir:
                continue
            for name in os.listdir(folder):
                if name.lower().endswith(".png"):
                    full = os.path.realpath(os.path.join(folder, name))
                    if os.path.isfile(full) and os.path.commonpath([run_dir, full]) == run_dir:
                        candidates.append(full)
        except OSError:
            continue

    if not candidates:
        return None

    target = preferred if os.path.isfile(preferred) else max(candidates, key=lambda p: os.path.getmtime(p))
    try:
        with open(target, "rb") as f:
            raw = f.read()
        if not raw:
            return None
        mtime = datetime.datetime.fromtimestamp(
            os.path.getmtime(target), tz=datetime.timezone.utc
        ).astimezone().isoformat()
        encoded = base64.b64encode(raw).decode("ascii")
        return {
            "filename": os.path.basename(target),
            "updated_at": mtime,
            "data_url": f"data:image/png;base64,{encoded}",
        }
    except OSError:
        return None


def read_latest_doctor_health(
    verification_dir: Optional[str] = None,
    secrets_map: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Read latest doctor_{stamp}.json summary and scrub details cleanly."""
    vdir = verification_dir or VERIFICATION_DIR
    chosen: Optional[str] = None
    if os.path.isdir(vdir):
        matches = sorted(
            name for name in os.listdir(vdir) if _DOCTOR_FILE_RE.match(name)
        )
        if matches:
            chosen = os.path.join(vdir, matches[-1])

    if not chosen:
        return {
            "available": False,
            "timestamp": None,
            "overall": "UNKNOWN",
            "file": None,
            "checks": [
                {"label": label, "name": prefix, "status": "UNKNOWN", "detail": "No doctor report yet."}
                for label, prefix in _HEALTH_CHECK_SPECS
            ],
        }

    try:
        with open(chosen, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        return {
            "available": False,
            "timestamp": None,
            "overall": "UNKNOWN",
            "file": os.path.basename(chosen),
            "checks": [
                {"label": label, "name": prefix, "status": "UNKNOWN", "detail": "Could not read doctor report."}
                for label, prefix in _HEALTH_CHECK_SPECS
            ],
        }

    raw_checks = payload.get("checks", []) if isinstance(payload, dict) else []
    summary_checks: list[dict[str, Any]] = []
    for label, prefix in _HEALTH_CHECK_SPECS:
        matched = next(
            (
                c
                for c in raw_checks
                if isinstance(c, dict) and str(c.get("name", "")).startswith(prefix)
            ),
            None,
        )
        status = str(matched.get("status", "UNKNOWN")) if matched else "UNKNOWN"
        if status not in ("PASS", "WARN", "FAIL"):
            status = "UNKNOWN"
        detail = redact_text(str(matched.get("detail", "") or ""), secrets_map) if matched else "Not checked"
        summary_checks.append(
            {
                "label": label,
                "name": str(matched.get("name", prefix)) if matched else prefix,
                "status": status,
                "detail": detail,
            }
        )

    return {
        "available": True,
        "timestamp": payload.get("timestamp") if isinstance(payload, dict) else None,
        "overall": payload.get("overall", "UNKNOWN") if isinstance(payload, dict) else "UNKNOWN",
        "file": os.path.basename(chosen),
        "checks": summary_checks,
    }


class RunManager:
    """Owns at most one orchestrator subprocess."""

    def __init__(
        self,
        tracker_factory: Optional[Callable[[], ProcessTracker]] = None,
        entry_script: str = "orchestrator.py",
    ) -> None:
        self._lock = threading.Lock()
        self._console_lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._run_id: Optional[str] = None
        self._before: set[str] = set()
        self._console: collections.deque[str] = collections.deque(maxlen=400)
        self._exit_code: Optional[int] = None
        self._started_at: Optional[float] = None
        self._answered_seq = 0
        self._stopped_by_user = False
        self.secrets: dict[str, str] = {}
        self._tracker_factory = tracker_factory
        self._tracker: Optional[ProcessTracker] = None
        self._entry_script = entry_script
        self._log_path: Optional[str] = None
        self._log_offset: int = 0
        self._log_partial: str = ""
        self.screenshots_enabled: Optional[bool] = None

    def is_screenshots_enabled(self) -> bool:
        """Screenshots default OFF; opt-in via HUSH_PANEL_SCREENSHOTS=1 or UI toggle."""
        if self.screenshots_enabled is not None:
            return bool(self.screenshots_enabled)
        return os.getenv("HUSH_PANEL_SCREENSHOTS", "").strip() == "1"

    def set_screenshots_enabled(self, enabled: bool) -> bool:
        self.screenshots_enabled = bool(enabled)
        return self.screenshots_enabled

    def screenshot_payload(self, run_id: Optional[str] = None) -> dict[str, Any]:
        """Return opt-in screenshot state and saved image payload (never captures new frames)."""
        enabled = self.is_screenshots_enabled()
        target_id = run_id if run_id is not None else self.active_or_latest_run_id()
        if not enabled:
            return {
                "enabled": False,
                "available": False,
                "run_id": target_id,
                "filename": None,
                "updated_at": None,
                "data_url": None,
                "notice": SCREENSHOT_PRIVACY_NOTICE,
            }
        art = read_latest_screenshot_artifact(target_id) if target_id else None
        return {
            "enabled": True,
            "available": art is not None,
            "run_id": target_id,
            "filename": art["filename"] if art else None,
            "updated_at": art["updated_at"] if art else None,
            "data_url": art["data_url"] if art else None,
            "notice": SCREENSHOT_PRIVACY_NOTICE,
        }

    def _new_tracker(self) -> ProcessTracker:
        if self._tracker_factory is not None:
            return self._tracker_factory()
        return ProcessTracker(grace_seconds=0.0, register_atexit=False)

    def active_or_latest_run_id(self) -> Optional[str]:
        """Return active run ID, or latest recorded run ID if idle."""
        with self._lock:
            run_id = self._resolve_run_id()
        if run_id:
            return run_id
        runs = list_runs()
        return runs[0]["run_id"] if runs else None

    # -- helpers -----------------------------------------------------------
    def redact_text(self, text: str) -> str:
        """Scrub secret patterns and in-memory secret values from text."""
        return redact_text(text, self.secrets)

    def _existing_runs(self) -> set[str]:
        return set(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else set()

    def _drain_console_log(self, *, flush_partial: bool = False) -> None:
        """Read any newly written console log lines synchronously into _console."""
        with self._console_lock:
            log_path = self._log_path
            if not log_path:
                return
            try:
                with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(self._log_offset)
                    chunk = f.read()
                    self._log_offset = f.tell()
            except OSError:
                chunk = ""
            if chunk:
                self._log_partial += chunk
                while "\n" in self._log_partial:
                    line, self._log_partial = self._log_partial.split("\n", 1)
                    self._console.append(self.redact_text(line.rstrip("\r")))
            if flush_partial and self._log_partial.strip():
                self._console.append(self.redact_text(self._log_partial.rstrip("\r\n")))
                self._log_partial = ""

    def _reader(self, proc: subprocess.Popen[str], log_path: Optional[str] = None) -> None:
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    clean_line = self.redact_text(line.rstrip("\r\n"))
                    with self._console_lock:
                        self._console.append(clean_line)
            elif log_path:
                while True:
                    exited = proc.poll() is not None
                    self._drain_console_log(flush_partial=exited)
                    if exited:
                        break
                    time.sleep(0.05)
        finally:
            proc.wait()
            if proc.stdout is None:
                self._drain_console_log(flush_partial=True)
            if self._tracker is not None:
                self._tracker.untrack(proc)
            if self._proc is proc:
                self._exit_code = proc.returncode

    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _resolve_run_id(self) -> Optional[str]:
        if self._run_id:
            return self._run_id
        new = sorted(self._existing_runs() - self._before)
        new = [n for n in new if RUN_ID_RE.match(n)]
        if new:
            self._run_id = new[-1]
        return self._run_id

    # -- commands ----------------------------------------------------------
    def start(self, idea: str, settings: dict[str, Any], resume: Optional[str] = None) -> None:
        with self._lock:
            if self.running():
                raise RunnerError("A run is already in progress.")
            try:
                s = validate_settings(settings)
            except SettingsError as exc:
                raise RunnerError(str(exc)) from exc
            idea = idea.strip()
            if not idea and not resume and not s["demo"]:
                raise RunnerError("Describe what to build, or enable demo mode.")
            if resume and not RUN_ID_RE.match(resume) and resume != "latest":
                raise RunnerError("Invalid run id.")
            args = [sys.executable, "-u", self._entry_script]
            if resume:
                args += ["--resume", resume]
            if s["demo"]:
                args.append("--demo")
                if s["demo_limit"]:
                    args.append("--demo-limit")
                if s["demo_answer"]:
                    args.append(f"--demo-answer={s['demo_answer']}")
            if s["plan_only"]:
                args.append("--plan-only")
            if s["log_text"]:
                args.append("--log-text")
            if s["use_pipeline"]:
                args.append("--pipeline")
            args += ["--provider", s["provider"], "--max-steps", str(s["max_steps"])]
            if s["model"]:
                args += ["--model", s["model"]]
            if not resume and idea:
                args += ["--", idea]

            env = dict(os.environ)
            env.update({k: v for k, v in self.secrets.items() if k in SECRET_KEYS and v})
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
            kwargs: dict[str, Any] = {"close_fds": True}
            if os.name == "nt":
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                kwargs["start_new_session"] = True
            self._tracker = self._new_tracker()
            log_dir = RUNS_DIR
            try:
                os.makedirs(log_dir, exist_ok=True)
            except OSError:
                log_dir = tempfile.gettempdir()
            log_path = os.path.join(log_dir, f".panel_{os.getpid()}_{time.time_ns()}.log")
            with self._console_lock:
                self._log_path = log_path
                self._log_offset = 0
                self._log_partial = ""
            log_fh = open(log_path, "w", encoding="utf-8", errors="replace")
            try:
                self._proc = subprocess.Popen(
                    args,
                    cwd=AGENT_DIR,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    **kwargs,
                )
            finally:
                try:
                    log_fh.close()
                except OSError:
                    pass
            self._tracker.track(
                self._proc,
                label="orchestrator",
                own_pgroup=(os.name == "nt"),
            )
            threading.Thread(
                target=self._reader,
                args=(self._proc, log_path),
                daemon=True,
            ).start()

    def stop(self) -> None:
        with self._lock:
            if not self.running():
                raise RunnerError("No run is active.")
            assert self._proc is not None
            proc = self._proc
            self._stopped_by_user = True
            tracker = self._tracker if self._tracker is not None else self._new_tracker()
            self._tracker = tracker
            root_pid = _extract_pid(proc)
            tracker.track(proc, label="orchestrator", own_pgroup=(os.name == "nt"))

            # Snapshot strict descendants BEFORE signaling so OS parent-exit reparenting
            # cannot orphan run-owned Chrome or Antigravity children.
            proc_pairs = tracker._safe_list_processes()
            subtree_pids = (
                _collect_tree_bottom_up([root_pid], proc_pairs)
                if root_pid is not None
                else []
            )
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

            surviving = [
                pid for pid in descendant_pids if tracker._is_pid_alive(pid)
            ]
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

    def _pending_question(self) -> Optional[dict[str, Any]]:
        run_id = self._resolve_run_id()
        if not run_id or not self.running():
            return None
        events = read_events(run_id, 0, 100000)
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
            kind = _classify_gate_kind(message, events, seq)
            return {"seq": seq, "message": message, "_kind": kind}
        return None

    # -- status ------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._lock:
            run_id = self._resolve_run_id()
            running = self.running()
            if not running and self._proc is not None and self._exit_code is None:
                rc = self._proc.poll()
                if rc is not None:
                    self._exit_code = rc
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
            self._drain_console_log(flush_partial=not running)
            with self._console_lock:
                console_tail = list(self._console)[-120:]
            events = read_events(run_id, 0, 100000, secrets_map=self.secrets) if run_id else []
            current_stage, in_flight_tool = _summarize_live_activity(
                events,
                running,
                state.phase if state else None,
                secrets_map=self.secrets,
            )
            pending = self._pending_question()
            question_kind: Optional[str] = None
            public_question: Optional[dict[str, Any]] = None
            if pending is not None:
                question_kind = str(pending.get("_kind") or "text")
                public_question = {"seq": pending["seq"], "message": pending["message"]}
            return {
                "state": phase,
                "run_id": run_id,
                "exit_code": self._exit_code,
                "started_at": self._started_at,
                "idea": self.redact_text(state.idea) if state else None,
                "step": state.step if state else 0,
                "pipeline_phase": state.phase if state else None,
                "current_stage": current_stage,
                "in_flight_tool": in_flight_tool,
                "question": public_question,
                "question_kind": question_kind,
                "console": console_tail,
            }

    def verify(self, run_id: str) -> dict[str, Any]:
        if not RUN_ID_RE.match(run_id):
            return {"ok": False, "events": 0, "error": "invalid run id"}
        ok, n, err = verify_chain(os.path.join(RUNS_DIR, run_id, "audit.jsonl"))
        return {"ok": ok, "events": n, "error": err}
