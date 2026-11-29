"""Subprocess supervisor for a single Hush orchestrator run."""
from __future__ import annotations

import collections
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from typing import Any

from core.audit import verify_chain
from core.checkpoint import load_checkpoint
from core.constants import AGENT_DIR, RUNS_DIR

log = logging.getLogger("hush.runner")
RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")
SETTINGS_PATH = os.path.join(AGENT_DIR, "config", "settings.json")
SECRET_KEYS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "NTFY_TOPIC")

DEFAULT_SETTINGS: dict[str, Any] = {
    "provider": "gemma",
    "model": "",
    "max_steps": 80,
    "demo": True,
    "demo_answer": "",
    "demo_limit": False,
    "plan_only": False,
    "log_text": False,
    "use_pipeline": True,
}


class RunnerError(Exception):
    """Operation not allowed in the current state."""


def clean_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Whitelist and type-check settings."""
    out = dict(DEFAULT_SETTINGS)
    if data.get("provider") in ("gemma", "openai"):
        out["provider"] = data["provider"]
    model = str(data.get("model", "") or "").strip()
    if re.fullmatch(r"[A-Za-z0-9._:/-]{0,80}", model):
        out["model"] = model
    steps = data.get("max_steps", 80)
    if isinstance(steps, int) and not isinstance(steps, bool) and 1 <= steps <= 500:
        out["max_steps"] = steps
    for key in ("demo", "demo_limit", "plan_only", "log_text", "use_pipeline"):
        if key in data:
            out[key] = bool(data[key])
    out["demo_answer"] = str(data.get("demo_answer", "") or "")[:500]
    return out


def load_settings() -> dict[str, Any]:
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            return clean_settings(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)


def save_settings(data: dict[str, Any]) -> dict[str, Any]:
    clean = clean_settings(data)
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

    The log is append-only and one entry per line, so a repeat poll resumes from the byte offset
    where the previous poll stopped instead of re-reading the whole file.
    """
    path = _audit_path(run_id)
    out: list[dict[str, Any]] = []
    with _OFFSETS_LOCK:
        known_seq, offset = _OFFSETS.get(run_id, (0, 0))
    if not (after > 0 and after == known_seq):
        offset = 0  # cache only helps a client that is up to date
    try:
        size = os.path.getsize(path)
        if offset > size:
            offset = 0
        with open(path, "rb") as f:
            f.seek(offset)
            pos = offset
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # half-written last line: pick it up on the next poll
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


def _tail_line(path: str, window: int = 65536) -> dict[str, Any] | None:
    """Return the last complete JSON entry of a log without reading the whole file."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - window))
            chunk = f.read()
    except OSError:
        return None
    for raw in reversed(chunk.splitlines()):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            return entry
    return None


def _head_line(path: str) -> dict[str, Any] | None:
    try:
        with open(path, "rb") as f:
            entry = json.loads(f.readline())
        return entry if isinstance(entry, dict) else None
    except (OSError, ValueError):
        return None


def _count_lines(path: str) -> int:
    try:
        with open(path, "rb") as f:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b""))
    except OSError:
        return 0


def list_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    if not os.path.isdir(RUNS_DIR):
        return runs
    for name in os.listdir(RUNS_DIR):
        run_dir = os.path.join(RUNS_DIR, name)
        if not RUN_ID_RE.match(name) or not os.path.isdir(run_dir):
            continue
        state = load_checkpoint(run_dir)
        path = _audit_path(name)
        head, tail = _head_line(path), _tail_line(path)
        last = tail.get("event") if tail else None
        mode = head.get("mode") if head else None
        outcome = "finished" if last == "finish" else last
        runs.append(
            {
                "run_id": name,
                "idea": state.idea if state else "",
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

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._run_id: str | None = None
        self._before: set[str] = set()
        self._console: collections.deque[str] = collections.deque(maxlen=400)
        self._exit_code: int | None = None
        self._started_at: float | None = None
        self._answered_seq = 0
        self._stopped_by_user = False
        self.secrets: dict[str, str] = {}

    # -- helpers -----------------------------------------------------------
    def _existing_runs(self) -> set[str]:
        return set(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else set()

    def _reader(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            self._console.append(line.rstrip("\n"))
        proc.wait()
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
            s = clean_settings(settings)
            idea = idea.strip()
            if not idea and not resume and not s["demo"]:
                raise RunnerError("Describe what to build, or enable demo mode.")
            if resume and not RUN_ID_RE.match(resume) and resume != "latest":
                raise RunnerError("Invalid run id.")
            args = [sys.executable, "-u", "orchestrator.py"]
            if resume:
                args += ["--resume", resume]
            if s["demo"]:
                args.append("--demo")
                if s["demo_limit"]:
                    args.append("--demo-limit")
                if s["demo_answer"]:
                    args += ["--demo-answer", s["demo_answer"]]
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
            env.update({k: v for k, v in self.secrets.items() if v})
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"

            self._before = self._existing_runs()
            self._run_id = resume if resume and resume != "latest" else None
            self._console.clear()
            self._exit_code = None
            self._answered_seq = 0
            self._stopped_by_user = False
            self._started_at = time.time()
            kwargs: dict[str, Any] = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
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
            log.info("started orchestrator pid=%s resume=%s demo=%s", self._proc.pid, resume or "-", s["demo"])
            threading.Thread(target=self._reader, args=(self._proc,), daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            if not self.running():
                raise RunnerError("No run is active.")
            if self._proc is None:
                raise RunnerError("No run is active.")
            self._stopped_by_user = True
            log.info("stopping orchestrator pid=%s", self._proc.pid)
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def answer(self, text: str) -> None:
        with self._lock:
            if not self.running() or self._proc is None or self._proc.stdin is None:
                raise RunnerError("No run is waiting for an answer.")
            pending = self._pending_question()
            if not pending:
                raise RunnerError("The agent is not asking anything right now.")
            self._proc.stdin.write(text.replace("\r", " ").replace("\n", " ") + "\n")
            self._proc.stdin.flush()
            self._answered_seq = pending["seq"]

    def _pending_question(self) -> dict[str, Any] | None:
        run_id = self._resolve_run_id()
        if not run_id or not self.running():
            return None
        last = _tail_line(_audit_path(run_id))
        if not last:
            return None
        f = last.get("fields", {})
        if (
            last.get("event") == "gate"
            and f.get("trigger") == "human_notification"
            and last["seq"] > self._answered_seq
        ):
            message = f.get("reason", "")
            for line in reversed(self._console):
                if "ATTENTION NEEDED:" in line:
                    message = line.split("ATTENTION NEEDED:", 1)[1].strip()
                    break
            return {"seq": last["seq"], "message": message}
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
            return {
                "state": phase,
                "run_id": run_id,
                "exit_code": self._exit_code,
                "started_at": self._started_at,
                "idea": state.idea if state else None,
                "step": state.step if state else 0,
                "pipeline_phase": state.phase if state else None,
                "question": self._pending_question(),
                "console": list(self._console)[-120:],
            }

    def verify(self, run_id: str) -> dict[str, Any]:
        ok, n, err = verify_chain(os.path.join(RUNS_DIR, run_id, "audit.jsonl"))
        return {"ok": ok, "events": n, "error": err}
