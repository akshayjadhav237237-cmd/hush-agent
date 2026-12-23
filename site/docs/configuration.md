---
title: Configuration reference
description: Every environment variable and setting Hush reads, with defaults.
section: Reference
order: 1
---

## Environment variables

Set these in your shell, in Docker's `environment:`, or in a `.env` file next to `docker-compose.yml`. A starting template is
[`.env.example`](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/.env.example).

### Model access

| Variable | Default | What it does |
| -------- | ------- | ------------ |
| `GEMINI_API_KEY` | none | Your Gemini API key. Needed for the orchestrator, the API engine, Improve my idea and the model test. You can also paste it in Settings (memory only) |
| `OPENAI_API_KEY` | none | Only if you choose the OpenAI provider |
| `NTFY_TOPIC` | none | A private topic name for phone alerts through ntfy.sh. Treat it like a password |
| `HUSH_PROVIDER` | `gemma` | `gemma` or `openai` |
| `GEMMA_MODEL` | `gemini-3.5-flash-lite` | The active Gemini/Gemma model |
| `GEMMA_FALLBACK_MODEL` | `gemma-4-26b-a4b-it` | Used by the model self-test |
| `OPENAI_MODEL` | `gpt-4o` | The active OpenAI model |
| `HUSH_MODEL` | none | A provider-neutral model override |

### Control server

| Variable | Default | What it does |
| -------- | ------- | ------------ |
| `HUSH_PORT` | `8765` | The port the control panel listens on |
| `HUSH_HOST` | `127.0.0.1` | The address to listen on. Anything other than your own computer **requires** `HUSH_ACCESS_TOKEN` or the server refuses to start |
| `HUSH_ACCESS_TOKEN` | none | At least 16 characters. Turns on sign-in for the control panel and its API. See [Protect your server](/docs/protect-your-server/) |
| `HUSH_ALLOWED_HOSTS` | none | Extra host names the server answers to, comma separated, for example `hush.example.com`. Without it, any other `Host` header is refused (a defence against DNS rebinding) |
| `HUSH_TRUST_PROXY` | off | Set to `1` only behind a reverse proxy you control. Then `X-Forwarded-For` and `X-Forwarded-Proto` are believed |
| `HUSH_RATE_LIMIT` | on | Set to `off` to turn rate limiting off (for example in tests) |
| `HUSH_HOME` | the `agent/` folder | Where runs, settings, the pipeline and the workspace are kept. Docker uses `/data` |

### Desktop engine

| Variable | Default | What it does |
| -------- | ------- | ------------ |
| `HUSH_CHROME_PATH` | auto-detected | Full path to the Chrome program to use, if Hush cannot find it |
| `HUSH_CHROME_NO_SANDBOX` | off | `1` starts Chrome without its sandbox. On Windows the sandbox stays on. Chrome cannot run its sandbox as the Linux `root` user, so Hush turns it off by itself in that case (for example in a container) |
| `HUSH_CHROME_START_TIMEOUT` | `30` | Seconds to wait for Chrome to accept a connection |
| `HUSH_CHROME_PROFILES` | none | Chrome profile names, comma separated, for the experimental `--account-switch` option |
| `HUSH_ASK_HUMAN_TIMEOUT` | `600` | Seconds Hush waits for your answer before failing closed |
| `HUSH_YOLO_WEIGHTS` | none | Path to a YOLO weights file for the optional visual fallback that finds text boxes on screen. Needs the `ultralytics` package. Without it, Hush uses the page structure only |
| `PROJECT_DIR` | the workspace | Build into this folder instead |

## Settings

These are saved by the control panel in `config/settings.json` (inside `HUSH_HOME`). They are validated on every save.

| Setting | Values | Default | Meaning |
| ------- | ------ | ------- | ------- |
| `engine` | `desktop`, `api` | `desktop` | Which engine builds |
| `provider` | `gemma`, `openai` | `gemma` | Which model orchestrates |
| `model` | text, up to 80 characters | empty | Model override. Empty uses the provider default |
| `max_steps` | 5 to 200 | 80 | Hard ceiling on loop steps |
| `demo` | on/off | on | Simulated desktop. Ignored by the API engine |
| `demo_limit` | on/off | off | Simulate a usage limit (demo only) |
| `demo_answer` | text, up to 500 characters | empty | Auto-answer for demo questions |
| `plan_only` | on/off | off | Make the plan without touching the desktop |
| `background` | on/off | off | Hidden browser and minimized Antigravity |
| `use_pipeline` | on/off | on | Use your pipeline (or the default one) instead of the built-in order |
| `log_text` | on/off | off | Write raw pasted text to the audit log (off keeps only a length and a hash) |
| `show_overlay` | on/off | on | Show the on-screen cursor and the glass control window (desktop engine) |
| `privacy_shield` | on/off | off | Blur other windows in screenshots sent to the model (desktop engine) |
| `max_calls` | 0 to 100000 | 0 | Stop cleanly after this many model calls. 0 means no limit |

## Scheduling and webhook environment variables

| Variable | Example | What it does |
| -------- | ------- | ------------ |
| `HUSH_START_AT` | `01:30` or `2026-12-25T01:30:00` | Delay starting a run until the given local time or ISO timestamp |
| `HUSH_QUIET_HOURS` | `09:00-17:00` or `22:00-07:00` | Do not start runs inside this quiet window (`Ctrl+Alt+K` cancels waiting) |
| `HUSH_WEBHOOK_URL` | `https://example.com/hook` | Optional HTTPS webhook for redacted start/finish alerts (blocks private/loopback IPs) |
| `HUSH_WEBHOOK_FORMAT` | `generic`, `slack`, `discord` | Payload format sent to `HUSH_WEBHOOK_URL` |
| `HUSH_WEBHOOK_SECRET` | random secret string | Optional HMAC-SHA256 signing key (`X-Hush-Signature` header, never logged) |
| `HUSH_PRICE_IN_PER_M` / `HUSH_PRICE_OUT_PER_M` | `0.10` / `0.40` | Optional user-supplied USD per million tokens for `/api/estimate` cost ranges |

Anything outside these fields is dropped, and a `max_steps` outside 5 to 200 or a `max_calls` outside 0 to 100000 is rejected with an error.

## Files and folders

| Path (inside `HUSH_HOME`) | What it is |
| ------------------------- | ---------- |
| `runs/<id>/audit.jsonl` | The tamper-evident log of a run |
| `runs/<id>/REPORT.md` | The plain-language report |
| `runs/<id>/frames/` | Newest screenshots for the Live view |
| `runs/<id>/project/` | What the API engine and demo built |
| `workspace/project/` | What the real desktop engine builds in |
| `config/settings.json`, `config/pipeline.json` | Your settings and custom pipeline (git-ignored) |

Back up `HUSH_HOME` to keep your history. Delete a run's folder (or use **Delete** in History) to remove it.
