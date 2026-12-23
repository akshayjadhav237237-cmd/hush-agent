"""Local control server for the Hush dashboard.

It listens on 127.0.0.1 only, unless HUSH_HOST says otherwise. Any other address requires HUSH_ACCESS_TOKEN.

Run:  python -m server.app   (from the agent/ directory)
"""

from __future__ import annotations

import math
import os
import platform
import shutil
import subprocess
import sys
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core import control_files, diagnostics, idea_refiner, insights, project_view, updates
from core import readiness as readiness_mod
from core.constants import AGENT_DIR
from core.frames import latest_frame
from core.pipeline import (
    PipelineError,
    build_playbook,
    default_pipeline,
    load_pipeline,
    save_pipeline,
)
from core.version import RELEASES_URL, REPO_URL, __version__
from server import runner as runner_mod
from server.compress import SelectiveGZip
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
    read_tail_events,
    save_settings,
)
from server.security import SESSION_COOKIE, SESSION_TTL_SECONDS, Security, bind_error, is_wildcard_host

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DIST_DIR = os.path.join(os.path.dirname(AGENT_DIR), "dist")

manager = RunManager()
try:
    security = Security.from_env(os.environ)
except ValueError as exc:
    if __name__ == "__main__":
        print(exc, file=sys.stderr)
        raise SystemExit(2) from None
    raise

MAX_IDEA = 4000
MAX_ANSWER = 2000
MAX_SECRET = 512
MAX_BODY_BYTES = 512 * 1024


@asynccontextmanager
async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
    """Do not leave an orchestrator process running if the server exits."""
    yield
    try:
        manager.stop()
    except RunnerError:
        pass


app = FastAPI(title="Hush control server", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


class BodySizeLimit:
    """Reject /api/ bodies larger than MAX_BODY_BYTES even when Content-Length is absent (e.g. chunked encoding)."""

    def __init__(self, asgi_app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = asgi_app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not str(scope.get("path", "")).startswith("/api/"):
            await self.app(scope, receive, send)
            return
        headers = {k.lower() for k, _ in scope.get("headers", ())}
        if b"content-length" in headers or str(scope.get("method", "")).upper() not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return
        chunks: list[bytes] = []
        total = 0
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            if msg["type"] != "http.request":
                continue
            chunk = msg.get("body", b"")
            if chunk:
                total += len(chunk)
                if total > self.max_bytes:
                    resp = JSONResponse({"detail": "request too large"}, status_code=413)
                    await resp(scope, receive, send)
                    return
                chunks.append(chunk)
            if not msg.get("more_body", False):
                break
        body = b"".join(chunks)
        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)


# Registered first so it runs inside access_control (after auth & rate limit) and inside security_headers.
app.add_middleware(BodySizeLimit)


@app.middleware("http")
async def access_control(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Limit request size and rate, and require sign-in when an access token is configured."""
    path = request.url.path
    if path.startswith("/api/"):
        try:
            too_big = int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES
        except ValueError:
            too_big = True
        if too_big:
            return JSONResponse({"detail": "request too large"}, status_code=413)
        rule = security.rule_for(request.method, path)
        if rule is not None and security.limiter is not None:
            who = security.client_key(request.client.host if request.client else None, request.headers.get("x-forwarded-for"))
            wait = security.limiter.hit(f"{rule.bucket}:{who}", rule.limit, rule.window)
            if wait > 0:
                return JSONResponse(
                    {"detail": "Too many requests. Wait a moment and try again."},
                    status_code=429,
                    headers={"Retry-After": str(max(1, math.ceil(wait)))},
                )
        if security.requires_login(path) and not security.gate.is_authorized(request.headers, request.cookies):
            return JSONResponse(
                {"detail": "Sign in required."}, status_code=401, headers={"WWW-Authenticate": 'Bearer realm="hush"'}
            )
    return await call_next(request)


@app.middleware("http")
async def local_only(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Reject unknown Host/Origin headers (DNS-rebinding and CSRF defence). Only this machine, plus HUSH_ALLOWED_HOSTS."""
    host = urlparse("//" + (request.headers.get("host") or "")).hostname or ""
    if not security.host_allowed(host):
        return JSONResponse({"detail": "forbidden host"}, status_code=403)
    origin = request.headers.get("origin")
    if origin and not security.host_allowed(urlparse(origin).hostname or ""):
        return JSONResponse({"detail": "forbidden origin"}, status_code=403)
    return await call_next(request)


def cache_policy(path: str) -> str:
    """API answers are never cached; hashed build assets are cached for a year; pages are always re-checked."""
    if path.startswith("/api/"):
        return "no-store"
    if path.startswith("/assets/"):
        return "public, max-age=31536000, immutable"
    return "no-cache"


@app.middleware("http")
async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Add defensive headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", cache_policy(request.url.path))
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    )
    return response


app.add_middleware(SelectiveGZip, minimum_size=1024)


class StartBody(BaseModel):
    idea: str = Field(default="", max_length=MAX_IDEA)
    resume: str | None = Field(default=None, max_length=32)


class AnswerBody(BaseModel):
    text: str = Field(max_length=MAX_ANSWER)


class LoginBody(BaseModel):
    token: str = Field(max_length=512)


def _is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    return security.trust_proxy and request.headers.get("x-forwarded-proto", "").lower() == "https"


@app.get("/api/auth/status")
def auth_status(request: Request) -> dict[str, bool]:
    """Tells the dashboard whether to show the sign-in screen."""
    gate = security.gate
    return {"required": gate.enabled, "authenticated": gate.is_authorized(request.headers, request.cookies)}


@app.post("/api/auth/login")
def auth_login(body: LoginBody, request: Request) -> JSONResponse:
    """Trade the access token for a session cookie (HttpOnly, SameSite=Strict, Secure over HTTPS)."""
    gate = security.gate
    if not gate.enabled:
        return JSONResponse({"required": False, "authenticated": True})
    if not gate.check_token(body.token.strip()):
        raise HTTPException(401, "That access token is not right.")
    response = JSONResponse({"required": True, "authenticated": True})
    response.set_cookie(
        SESSION_COOKIE,
        gate.open_session(),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="strict",
        secure=_is_https(request),
        path="/",
    )
    return response


@app.post("/api/auth/logout")
def auth_logout(request: Request) -> JSONResponse:
    security.gate.close_session(request.cookies.get(SESSION_COOKIE))
    response = JSONResponse({"required": security.gate.enabled, "authenticated": not security.gate.enabled})
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@app.get("/api/version")
def version() -> dict[str, Any]:
    return {"version": __version__, "python": platform.python_version(), "repo": REPO_URL, "releases": RELEASES_URL}


@app.post("/api/version/check")
def version_check() -> dict[str, Any]:
    """Ask GitHub for the newest release. Runs only when the person presses the button."""
    return updates.check_latest()


@app.get("/api/insights")
def run_insights() -> dict[str, Any]:
    """Totals across past runs for the History tab."""
    return insights.summarize(runner_mod.RUNS_DIR)


@app.get("/api/diagnostics")
def diagnostics_bundle() -> dict[str, Any]:
    """A redacted bundle for bug reports: versions, settings, setup checks and the newest run's last events."""
    settings = load_settings()
    summary = readiness_mod.summarize(
        readiness_mod.collect(manager.secrets, engine=str(settings.get("engine", "desktop")))
    )
    past = list_runs(manager.secrets)
    last_run: dict[str, Any] | None = None
    last_events: list[dict[str, Any]] = []
    if past:
        newest = past[0]
        last_run = {k: newest.get(k) for k in ("run_id", "mode", "outcome", "step", "events")}
        last_events = read_tail_events(str(newest["run_id"]))
    return diagnostics.build_bundle(
        settings=settings,
        readiness=summary,
        status=manager.status(),
        keys_present={k: bool(manager.secrets.get(k) or os.getenv(k)) for k in SECRET_KEYS},
        last_run=last_run,
        last_events=last_events,
        redact=manager.redact_text,
    )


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
            if len(value) > MAX_SECRET:
                raise HTTPException(422, f"{key} is too long")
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


@app.get("/api/pipeline/presets")
def pipeline_presets_list() -> list[dict[str, Any]]:
    from core.pipeline_presets import list_presets

    return list_presets()


@app.get("/api/pipeline/presets/{preset_id}")
def pipeline_preset_detail(preset_id: str) -> dict[str, Any]:
    from core.pipeline_presets import get_preset

    try:
        return get_preset(preset_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown pipeline preset.") from exc


@app.get("/api/estimate")
def estimate_next_run(
    engine: str = "desktop",
    max_steps: int = 80,
    enabled_stages: int = 5,
) -> dict[str, Any]:
    from core.cost_estimate import estimate_run

    return estimate_run(engine=engine, max_steps=max_steps, enabled_stages=enabled_stages)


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
    return list_runs(manager.secrets)


def _check_run(run_id: str) -> None:
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(400, "invalid run id")


@app.get("/api/runs/{run_id}/events")
def events(run_id: str, after: int = 0) -> list[dict[str, Any]]:
    _check_run(run_id)
    return manager.redact_value(read_events(run_id, max(after, 0)))


_login_proc: subprocess.Popen[Any] | None = None


@app.get("/api/readiness")
def readiness() -> dict[str, Any]:
    """Quick, non-interactive setup checks for the Setup tab."""
    s = load_settings()
    return readiness_mod.summarize(
        readiness_mod.collect(
            manager.secrets,
            engine=str(s.get("engine", "desktop")),
            browser=str(s.get("browser", "") or "") or None,
            browser_path=str(s.get("browser_path", "") or "") or None,
        )
    )


@app.post("/api/readiness/model")
def readiness_model() -> dict[str, Any]:
    """Make one small request to the configured model to prove the key and model work."""
    key = manager.secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
    if not key:
        raise HTTPException(409, "Add your Gemini API key in Settings first.")
    try:
        from google import genai

        from core.constants import get_configured_model
        from core.gemini_probe import probe_gemini_model

        model = get_configured_model("gemma", load_settings().get("model") or None)
        result = probe_gemini_model(genai.Client(api_key=key), model=model, provider="gemma", api_key=key)
    except Exception as exc:
        return {"ok": False, "detail": manager.redact_text(f"Could not test the model: {exc}"), "hint": ""}
    return {
        "ok": result.status == "PASS",
        "detail": manager.redact_text(result.detail),
        "hint": manager.redact_text(result.hint or ""),
        "model": model,
    }


@app.post("/api/actions/login")
def start_login() -> dict[str, str]:
    """Open the one-time sign-in window (a visible browser plus a small console) for Claude and Gemini."""
    global _login_proc
    if manager.running():
        raise HTTPException(409, "A run is in progress. Stop it before signing in.")
    if _login_proc is not None and _login_proc.poll() is None:
        raise HTTPException(409, "The sign-in window is already open.")
    s = load_settings()
    browser = str(s.get("browser", "chrome") or "chrome")
    browser_path = str(s.get("browser_path", "") or "")
    env = dict(os.environ)
    env["HUSH_BROWSER"] = browser
    if browser_path:
        env["HUSH_BROWSER_PATH"] = browser_path
    kwargs: dict[str, Any] = {"env": env}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    try:
        _login_proc = subprocess.Popen(  # noqa: S603 - fixed argv, no user input
            [sys.executable, "-u", "orchestrator.py", "--browser", browser, "--login"], cwd=AGENT_DIR, **kwargs
        )
    except OSError as exc:
        raise HTTPException(500, f"Could not open the sign-in window: {exc}") from exc
    return {
        "detail": "A sign-in window is opening. Log in to Claude and Gemini there, then press Enter in its console."
    }


@app.post("/api/actions/import-profile")
def import_profile(body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Copy local browser login data for Claude/Gemini into Hush's isolated copy (stays on this machine)."""
    if manager.running():
        raise HTTPException(409, "A run is in progress. Stop it before importing a browser login.")
    from core.browsers import VALID_BROWSER_SETTINGS, BrowserError, import_browser_profile

    saved = load_settings()
    req_browser = (body or {}).get("browser", saved.get("browser", "chrome"))
    b_clean = str(req_browser or "chrome").strip().lower()
    canonical_map = {name: name for name in VALID_BROWSER_SETTINGS}
    browser_choice = canonical_map.get(b_clean)
    if browser_choice is None:
        raise HTTPException(422, f"Unsupported browser '{req_browser}'.")
    try:
        res = import_browser_profile(browser_choice)
    except BrowserError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not res.ok:
        return {
            "ok": False,
            "browser": res.browser,
            "display_name": res.display_name,
            "source_profile": res.source_profile,
            "copied_count": len(res.copied_files),
            "skipped_files": res.skipped_files,
            "detail": res.error or "No matching browser login could be imported.",
        }
    return {
        "ok": True,
        "browser": res.browser,
        "display_name": res.display_name,
        "source_profile": res.source_profile,
        "copied_count": len(res.copied_files),
        "skipped_files": res.skipped_files,
        "detail": (
            f"Copied {res.display_name} profile '{res.source_profile}' into Hush's local profile "
            f"({len(res.copied_files)} files; stays on this computer). Run --selftest claude and --selftest gemini to confirm."
        ),
    }


def _run_dir(run_id: str) -> str:
    _check_run(run_id)
    base = os.path.realpath(runner_mod.RUNS_DIR)
    try:
        entries = os.listdir(base)
    except OSError:
        entries = []
    match = next((name for name in entries if name == run_id), None)
    if match is None:
        raise HTTPException(404, "run not found")
    return os.path.join(base, match)


def _run_mode(run_id: str) -> str | None:
    head = runner_mod.read_events(run_id, 0, 1)
    return head[0].get("mode") if head else None


class PauseBody(BaseModel):
    paused: bool


class NoteBody(BaseModel):
    text: str = Field(min_length=1, max_length=control_files.MAX_NOTE_CHARS)


def _active_run_dir() -> str:
    st = manager.status()
    if st["state"] != "running" or not st["run_id"]:
        raise HTTPException(409, "No run is in progress.")
    return os.path.join(runner_mod.RUNS_DIR, st["run_id"])


@app.post("/api/runs/pause")
def pause_run(body: PauseBody) -> dict[str, Any]:
    """Pause or resume the agent at its next step (it finishes the step it is on)."""
    control_files.set_paused(_active_run_dir(), body.paused)
    return manager.status()


@app.post("/api/runs/note")
def note_run(body: NoteBody) -> dict[str, str]:
    """Send the agent a message; it reads it before its next step."""
    if not control_files.push_note(_active_run_dir(), manager.redact_text(body.text)):
        raise HTTPException(409, "Too many unread notes. Wait for the agent to read them.")
    return {"detail": "Sent. Hush will read it before its next step."}


@app.delete("/api/runs/{run_id}")
def delete_run(run_id: str) -> dict[str, str]:
    """Remove a finished run's folder (log, artifacts, frames). The active run cannot be deleted."""
    folder = _run_dir(run_id)
    if manager.status().get("run_id") == run_id and manager.running():
        raise HTTPException(409, "That run is still going. Stop it first.")
    if not os.path.isdir(folder):
        raise HTTPException(404, "no such run")
    shutil.rmtree(folder, ignore_errors=True)
    runner_mod._OFFSETS.pop(run_id, None)
    return {"detail": "Deleted."}


class RefineBody(BaseModel):
    idea: str = Field(min_length=1, max_length=MAX_IDEA)


@app.post("/api/ideas/refine")
def refine(body: RefineBody) -> dict[str, str]:
    """Rewrite a rough idea as a clear build brief (one model call with your key)."""
    key = manager.secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
    if not key:
        raise HTTPException(409, "Add your Gemini API key in Settings first.")
    try:
        from core.constants import get_configured_model

        model = get_configured_model("gemma", load_settings().get("model") or None)
        brief = idea_refiner.refine_idea(body.idea, key, model)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, manager.redact_text(f"The model could not help right now: {exc}")[:300]) from exc
    return {"brief": manager.redact_text(brief)}


@app.get("/api/runs/compare")
def compare_two_runs(a: str, b: str) -> dict[str, Any]:
    """Compare two past runs side-by-side (metrics, fallback, file diffs, highlights)."""
    from core.run_compare import compare_runs

    return compare_runs(_run_dir(a), _run_dir(b))


@app.get("/api/runs/{run_id}/artifacts")
def run_artifacts(run_id: str) -> list[dict[str, Any]]:
    """The prompts and reports a run saved (research prompt, research report, build prompts, ...)."""
    return project_view.artifact_list(_run_dir(run_id))


@app.get("/api/runs/{run_id}/artifacts/{name}")
def run_artifact(run_id: str, name: str) -> Response:
    text = project_view.artifact_text(_run_dir(run_id), name)
    if text is None:
        raise HTTPException(404, "no such artifact")
    return Response(content=manager.redact_text(text), media_type="text/plain; charset=utf-8")


@app.get("/api/runs/{run_id}/replay")
def run_replay(run_id: str) -> Response:
    """The run's time-lapse replay page (built from its screenshots on first request)."""
    from core.replay import HTML_NAME, build_replay

    run_dir = _run_dir(run_id)
    path = os.path.join(run_dir, HTML_NAME)
    if not os.path.isfile(path) and not build_replay(run_dir):
        raise HTTPException(404, "no replay recorded for this run")
    with open(path, encoding="utf-8") as f:
        page = f.read()
    return Response(
        content=page,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/api/runs/{run_id}/project")
def run_project(run_id: str) -> dict[str, Any]:
    """Files of the project this run built."""
    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    return project_view.project_summary(folder)


@app.get("/api/runs/{run_id}/files")
def run_project_files(run_id: str) -> dict[str, Any]:
    """Safe, filtered file listing for a run's generated project."""
    from core.project_export import list_project_files

    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    try:
        return list_project_files(folder)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/runs/{run_id}/file")
def run_project_file(run_id: str, path: str) -> dict[str, Any]:
    """Read-only, path-confined, redacted preview of one generated project file."""
    from core.project_export import list_project_files, read_project_file

    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    req_norm = path.replace("\\", "/").strip()
    try:
        allowed_files = {item["path"] for item in list_project_files(folder)["files"]}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    matched = next((entry for entry in allowed_files if entry == req_norm), None)
    if matched is None:
        raise HTTPException(400, "Path is invalid, excluded, or not found in project.")
    try:
        data = read_project_file(folder, matched)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    data["content"] = manager.redact_text(data["content"])
    return data


@app.get("/api/runs/{run_id}/export.zip")
def export_project_zip(run_id: str) -> Response:
    """Download a safe, secret-scrubbed ZIP archive of a run's generated project."""
    from core.project_export import build_project_zip

    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    try:
        zip_bytes, _meta = build_project_zip(folder)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="hush-project-{run_id}.zip"'},
    )


class RunMetaBody(BaseModel):
    pinned: bool | None = None
    tags: list[str] | None = None
    note: str | None = Field(default=None, max_length=280)


@app.get("/api/runs/{run_id}/diagnosis")
def run_diagnosis(run_id: str) -> dict[str, Any]:
    from core.failure_classifier import classify_run

    res = classify_run(_run_dir(run_id))
    res["evidence"] = manager.redact_text(str(res.get("evidence", "")))
    return res


@app.get("/api/runs/{run_id}/meta")
def get_run_metadata(run_id: str) -> dict[str, Any]:
    from core.run_tags import get_run_meta

    return get_run_meta(_run_dir(run_id))


@app.put("/api/runs/{run_id}/meta")
def update_run_metadata(run_id: str, body: RunMetaBody) -> dict[str, Any]:
    from core.run_tags import set_run_meta

    try:
        return set_run_meta(_run_dir(run_id), pinned=body.pinned, tags=body.tags, note=body.note)
    except ValueError as exc:
        raise HTTPException(404, "Run not found.") from exc


@app.get("/api/runs/{run_id}/verify-project")
def verify_run_project(run_id: str) -> dict[str, Any]:
    """Run safe offline post-build checks (README, Python syntax, package.json) on a run's project."""
    from core.project_verify import verify_project

    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    try:
        res = verify_project(folder, run_tests=False)
    except Exception as exc:
        raise HTTPException(500, "Could not verify project output.") from exc
    return {
        "status": str(res.get("status", "failed")),
        "passed": int(res.get("passed", 0)),
        "failed": int(res.get("failed", 0)),
        "skipped": int(res.get("skipped", 0)),
        "checks": [
            {
                "name": str(c.get("name", "")),
                "status": str(c.get("status", "")),
                "detail": manager.redact_text(str(c.get("detail", ""))),
                "duration_ms": int(c.get("duration_ms", 0)),
            }
            for c in res.get("checks", [])
        ],
        "summary": manager.redact_text(str(res.get("summary", ""))),
    }


@app.get("/api/runs/{run_id}/report.md")
def run_report_markdown(run_id: str) -> Response:
    """Generate a clean, redacted, copy-paste-ready Markdown run summary."""
    from core.markdown_report import build_markdown_report
    from core.project_verify import verify_project

    run_dir = _run_dir(run_id)
    folder = project_view.project_dir_for(run_dir, _run_mode(run_id))
    try:
        ver = verify_project(folder, run_tests=False) if os.path.isdir(folder) else None
        md = manager.redact_text(build_markdown_report(run_dir, verification=ver))
    except Exception as exc:
        raise HTTPException(500, "Could not generate Markdown report.") from exc
    return Response(content=md, media_type="text/markdown; charset=utf-8")


class OpenBody(BaseModel):
    run_id: str = Field(max_length=32)
    target: str = Field(default="folder", pattern="^(folder|index)$")


@app.get("/api/runs/{run_id}/download")
def download_project(run_id: str) -> Response:
    """The built project as a .zip file."""
    folder = project_view.project_dir_for(_run_dir(run_id), _run_mode(run_id))
    try:
        data = project_view.zip_project(folder)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="hush-project-{run_id}.zip"'},
    )


@app.post("/api/actions/open-project")
def open_project(body: OpenBody) -> dict[str, str]:
    """Open a run's project folder (or its index.html) on this computer."""
    folder = project_view.project_dir_for(_run_dir(body.run_id), _run_mode(body.run_id))
    try:
        return {"detail": project_view.open_in_system(folder, body.target)}
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, f"Could not open it: {exc}") from exc


@app.get("/api/runs/{run_id}/report")
def run_report(run_id: str) -> Response:
    """The plain-language end-of-run report (Markdown)."""
    _check_run(run_id)
    path = os.path.join(runner_mod.RUNS_DIR, run_id, "REPORT.md")
    try:
        with open(path, encoding="utf-8") as f:
            return Response(content=manager.redact_text(f.read()), media_type="text/markdown; charset=utf-8")
    except OSError as exc:
        raise HTTPException(404, "no report yet") from exc


@app.get("/api/runs/{run_id}/frame.png")
def frame_png(run_id: str) -> Response:
    """Newest screenshot of what the agent is looking at (browser page or desktop)."""
    _check_run(run_id)
    found = latest_frame(os.path.join(runner_mod.RUNS_DIR, run_id))
    if found is None:
        raise HTTPException(404, "no frame yet")
    return Response(content=found[0], media_type="image/png")


@app.get("/api/runs/{run_id}/frame.json")
def frame_meta(run_id: str) -> dict[str, Any]:
    _check_run(run_id)
    found = latest_frame(os.path.join(runner_mod.RUNS_DIR, run_id))
    if found is None:
        raise HTTPException(404, "no frame yet")
    return found[1]


@app.get("/api/runs/{run_id}/verify")
def verify(run_id: str) -> dict[str, Any]:
    _check_run(run_id)
    return manager.verify(run_id)


@app.post("/api/doctor")
def doctor() -> dict[str, Any]:
    s = load_settings()
    browser = str(s.get("browser", "chrome") or "chrome")
    browser_path = str(s.get("browser_path", "") or "")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HUSH_BROWSER": browser}
    if browser_path:
        env["HUSH_BROWSER_PATH"] = browser_path
    env.update({k: v for k, v in manager.secrets.items() if k in SECRET_KEYS and v})
    try:
        proc = subprocess.run(
            [sys.executable, "-u", "orchestrator.py", "--doctor", "--browser", browser],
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


NOT_BUILT_PAGE = """<!doctype html><meta charset="utf-8"><title>Hush: dashboard not built yet</title>
<body style="font-family:system-ui;background:#000;color:#f5f0e8;max-width:40rem;margin:4rem auto;padding:0 1rem;line-height:1.6">
<h1>The dashboard has not been built yet</h1>
<p>The Hush server is running, but the web dashboard files are missing. In the project folder run:</p>
<pre style="background:#141414;padding:1rem;border-radius:12px">npm install
npm run build</pre>
<p>Then reload this page. (This needs <a style="color:#dedbc8" href="https://nodejs.org">Node.js</a>.
Double-clicking <code>Start-Hush.bat</code> does this for you.)</p></body>"""


def mount_dashboard(target: FastAPI, dist_dir: str) -> bool:
    """Serve the built dashboard, or a page explaining how to build it. Returns True if it is built."""
    index = os.path.join(dist_dir, "app.html")
    if os.path.isfile(index):

        @target.get("/")
        def root() -> FileResponse:
            return FileResponse(index)

        # html=True lets /docs/ and the other built pages open as folders, and serves 404.html for unknown paths.
        target.mount("/", StaticFiles(directory=dist_dir, html=True), name="static")
        return True

    @target.get("/", response_class=HTMLResponse)
    def not_built() -> str:
        return NOT_BUILT_PAGE

    return False


mount_dashboard(app, DIST_DIR)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import threading
    import webbrowser

    import uvicorn

    parser = argparse.ArgumentParser(
        prog="server.app",
        description="Hush control panel server. Listens on 127.0.0.1 unless HUSH_HOST is set (which needs HUSH_ACCESS_TOKEN).",
    )
    parser.add_argument("--open", action="store_true", help="open the dashboard in your browser once it is up")
    args = parser.parse_args(argv)

    host = (os.getenv("HUSH_HOST") or "127.0.0.1").strip()
    problem = bind_error(host, security.gate.enabled)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    port = int(os.getenv("HUSH_PORT", "8765"))
    shown = "127.0.0.1" if is_wildcard_host(host) else host
    url = f"http://{shown}:{port}/"
    print(f"Hush control server on {url}  (press Ctrl+C to stop)")
    if security.gate.enabled:
        print("Sign-in is on: the dashboard will ask for your access token.")
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=security.trust_proxy)
    return 0


if __name__ == "__main__":
    sys.exit(main())
