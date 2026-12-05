"""Local control server for the Hush dashboard. Binds to loopback only.

Run:  python -m server.app   (from the agent/ directory)
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.constants import AGENT_DIR
from core.pipeline import (
    PipelineError,
    build_playbook,
    default_pipeline,
    load_pipeline,
    save_pipeline,
)
from server.runner import (
    MAX_STEPS_LIMIT,
    RUN_ID_RE,
    SECRET_KEYS,
    RunManager,
    RunnerError,
    SettingsError,
    list_runs,
    load_settings,
    read_events,
    save_settings,
)

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DIST_DIR = os.path.join(os.path.dirname(AGENT_DIR), "dist")

app = FastAPI(title="Hush control server", docs_url=None, redoc_url=None)
manager = RunManager()


@app.middleware("http")
async def local_only(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Reject non-local Host/Origin headers (DNS-rebinding and CSRF defence)."""
    host = urlparse("//" + (request.headers.get("host") or "")).hostname or ""
    if host not in LOCAL_HOSTS:
        return JSONResponse({"detail": "forbidden host"}, status_code=403)
    origin = request.headers.get("origin")
    if origin and (urlparse(origin).hostname or "") not in {"127.0.0.1", "localhost", "::1"}:
        return JSONResponse({"detail": "forbidden origin"}, status_code=403)
    return await call_next(request)


class StartBody(BaseModel):
    idea: str = ""
    resume: str | None = None


class AnswerBody(BaseModel):
    text: str


@app.get("/api/status")
def status() -> dict[str, Any]:
    return manager.status()


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return {
        "settings": load_settings(),
        "secrets": {k: bool(manager.secrets.get(k) or os.getenv(k)) for k in SECRET_KEYS},
        "max_steps_limit": MAX_STEPS_LIMIT,
    }


@app.put("/api/settings")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return {"settings": save_settings(body)}
    except SettingsError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.put("/api/secrets")
def put_secrets(body: dict[str, str]) -> dict[str, bool]:
    """Keep keys in server memory only; they are never written to disk."""
    for key, value in body.items():
        if key in SECRET_KEYS:
            if value.strip():
                manager.secrets[key] = value.strip()
            else:
                manager.secrets.pop(key, None)
    return {k: bool(manager.secrets.get(k) or os.getenv(k)) for k in SECRET_KEYS}


@app.get("/api/pipeline")
def get_pipeline() -> dict[str, Any]:
    pipe = load_pipeline()
    return {"pipeline": pipe, "default": default_pipeline(), "preview": build_playbook(pipe)}


@app.put("/api/pipeline")
def put_pipeline(body: dict[str, Any]) -> dict[str, Any]:
    try:
        pipe = save_pipeline(body)
    except PipelineError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"pipeline": pipe, "preview": build_playbook(pipe)}


@app.post("/api/pipeline/preview")
def preview_pipeline(body: dict[str, Any]) -> dict[str, str]:
    try:
        return {"preview": build_playbook(body)}
    except PipelineError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/runs")
def start_run(body: StartBody) -> dict[str, Any]:
    try:
        manager.start(body.idea, load_settings(), body.resume)
    except RunnerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return manager.status()


@app.post("/api/runs/stop")
def stop_run() -> dict[str, Any]:
    try:
        manager.stop()
    except RunnerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return manager.status()


@app.post("/api/runs/answer")
def answer(body: AnswerBody) -> dict[str, Any]:
    try:
        manager.answer(body.text)
    except RunnerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return manager.status()


@app.get("/api/runs")
def runs() -> list[dict[str, Any]]:
    return list_runs()


def _check_run(run_id: str) -> None:
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(400, "invalid run id")


@app.get("/api/runs/{run_id}/events")
def events(run_id: str, after: int = 0) -> list[dict[str, Any]]:
    _check_run(run_id)
    return read_events(run_id, max(after, 0))


@app.get("/api/runs/{run_id}/verify")
def verify(run_id: str) -> dict[str, Any]:
    _check_run(run_id)
    return manager.verify(run_id)


@app.post("/api/doctor")
def doctor() -> dict[str, Any]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.update({k: v for k, v in manager.secrets.items() if k in SECRET_KEYS and v})
    try:
        proc = subprocess.run(
            [sys.executable, "-u", "orchestrator.py", "--doctor"],
            cwd=AGENT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Doctor check timed out.") from exc
    output = manager.redact_text(proc.stdout + proc.stderr)[-8000:]
    return {"exit_code": proc.returncode, "output": output}


if os.path.isdir(DIST_DIR):
    @app.get("/")
    def root() -> FileResponse:
        return FileResponse(os.path.join(DIST_DIR, "app.html"))

    app.mount("/", StaticFiles(directory=DIST_DIR), name="static")


def main() -> None:
    import uvicorn

    port = int(os.getenv("HUSH_PORT", "8765"))
    print(f"Hush control server on http://127.0.0.1:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
