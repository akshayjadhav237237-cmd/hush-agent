"""Subprocess supervisor for a single Hush orchestrator run."""
from __future__ import annotations

import collections
import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Any, Optional

from core.audit import verify_chain
from core.checkpoint import load_checkpoint
from core.constants import AGENT_DIR, RUNS_DIR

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
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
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


def read_events(run_id: str, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    """Read audit entries with seq > after."""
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
                    out.append(entry)
                    if len(out) >= limit:
                        break
    except OSError:
        pass
    return out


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
                "idea": state.idea if state else "",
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


class RunManager:
    """Owns at most one orchestrator subprocess."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._run_id: Optional[str] = None
        self._before: set[str] = set()
        self._console: collections.deque[str] = collections.deque(maxlen=400)
        self._exit_code: Optional[int] = None
        self._started_at: Optional[float] = None
        self._answered_seq = 0
        self._stopped_by_user = False
        self.secrets: dict[str, str] = {}

    # -- helpers -----------------------------------------------------------
    def _existing_runs(self) -> set[str]:
        return set(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else set()

    def _reader(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            self._console.append(line.rstrip("\n"))
        proc.wait()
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
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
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
            threading.Thread(target=self._reader, args=(self._proc,), daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            if not self.running():
                raise RunnerError("No run is active.")
            assert self._proc is not None
            self._stopped_by_user = True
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

    def _pending_question(self) -> Optional[dict[str, Any]]:
        run_id = self._resolve_run_id()
        if not run_id or not self.running():
            return None
        events = read_events(run_id, 0, 100000)
        if not events:
            return None
        last = events[-1]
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
