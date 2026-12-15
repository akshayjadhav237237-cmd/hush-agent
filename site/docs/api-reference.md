---
title: Control server API
description: The HTTP API the control panel uses. For scripts and integrations on your own machine or server.
section: Reference
order: 3
---

The control panel is a thin client of a small JSON API on the Hush server. You can call it from a script. Every response is JSON
unless noted.

> [!WARNING]
> This API is **not a stable public API yet**. Endpoints can change before 1.0. It can start runs that spend money and write
> files, so keep it on `127.0.0.1`, or put it behind an [access token](/docs/protect-your-server/).

## Signing in

If the server was started with `HUSH_ACCESS_TOKEN`, every endpoint except `/api/auth/*` and `GET /api/version` needs either:

- `Authorization: Bearer <token>` (best for scripts), or
- the `hush_session` cookie returned by `POST /api/auth/login` (what the browser uses).

```bash
curl -H "Authorization: Bearer $HUSH_ACCESS_TOKEN" http://127.0.0.1:8765/api/status
```

Requests with a foreign `Host` or `Origin` header are refused with 403. Mutating requests are rate limited (HTTP 429 with `Retry-After`).

## Endpoints

### Session and version

| Method and path | Purpose |
| --------------- | ------- |
| `GET /api/auth/status` | `{required, authenticated}` |
| `POST /api/auth/login` | Body `{token}`. Sets the session cookie |
| `POST /api/auth/logout` | Ends the session |
| `GET /api/version` | Version, Python version, links |
| `POST /api/version/check` | Asks GitHub for the newest release (only when called) |

### Running

| Method and path | Purpose |
| --------------- | ------- |
| `GET /api/status` | The current run: state, step, phase, pending question, console tail |
| `POST /api/runs` | Start with the saved settings. Body `{idea, resume?}`, where `resume` is a run id such as `20261211-093000` |
| `POST /api/runs/stop` | Stop the active run |
| `POST /api/runs/pause` | Body `{paused: true\|false}` |
| `POST /api/runs/note` | Body `{text}`. A message the agent reads before its next step |
| `POST /api/runs/answer` | Body `{text}`. Answer a pending question |

### History and results

| Method and path | Purpose |
| --------------- | ------- |
| `GET /api/runs` | All runs, newest first |
| `GET /api/runs/{id}/events?after=N` | Audit events after sequence N |
| `GET /api/runs/{id}/report` | `REPORT.md` as Markdown |
| `GET /api/runs/{id}/verify` | Check the hash chain |
| `GET /api/runs/{id}/artifacts` and `.../artifacts/{name}` | Saved prompts and reports |
| `GET /api/runs/{id}/project` | Files the run built |
| `GET /api/runs/{id}/download` | The project as a zip |
| `GET /api/runs/{id}/frame.png` and `frame.json` | Newest screenshot and its metadata |
| `DELETE /api/runs/{id}` | Remove a finished run |
| `GET /api/insights` | Totals across runs |

### Configuration and setup

| Method and path | Purpose |
| --------------- | ------- |
| `GET`, `PUT /api/settings` | Read and save settings (validated) |
| `PUT /api/secrets` | Keep keys in memory. Never written to disk or returned |
| `GET`, `PUT /api/pipeline` | The stage pipeline. `POST /api/pipeline/preview` previews one |
| `GET /api/readiness` | Setup checks. `POST /api/readiness/model` tests the model |
| `POST /api/ideas/refine` | Body `{idea}`. Returns `{brief}`, a clearer build brief. Uses one model call with your key |
| `POST /api/actions/login` | Opens the sign-in window (desktop engine) |
| `POST /api/actions/open-project` | Opens a run's folder on the server's computer |
| `POST /api/doctor` | Runs the environment check |
| `GET /api/diagnostics` | A redacted bundle for bug reports |

Errors use standard status codes with a `detail` message: 400 bad id, 401 sign in, 403 foreign host, 404 not found, 409 not
allowed right now (for example, a run is already going), 413 too large, 422 invalid input, 429 too many requests, 502 the model
could not help right now.
