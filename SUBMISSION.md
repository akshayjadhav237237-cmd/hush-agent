# Hush

> Builds quietly. Speaks only when it must.

**Version:** `0.9.0`  
**License:** Apache 2.0

## Problem

Autonomous coding agents usually fail in one of two ways: they ask for confirmation on every minor action until the operator tunes out, or they run unchecked until they break files or spend quota in a loop.

Hush is built to stay silent while steps succeed and pause only when it hits a blocker it cannot resolve alone: a login screen, a CAPTCHA, a missing API key, a real ambiguity, a budget cap, or a stalled loop.

## What it does

Hush provides two engines under the same CLI (`agent/orchestrator.py`), sharing the same safety rules, checkpoints, audit log, and exit codes.

### API engine (`--engine api`, cross-platform)

Runs on Windows, macOS, and Linux without controlling the mouse or browser. It calls the official model API directly and works inside an isolated project folder using six tools: `list_files`, `read_file`, `write_file`, `run_cmd`, `notify_human`, and `finish`.

### Desktop engine (default, Windows only)

Coordinates desktop tools on Windows using a dedicated Chrome profile (`%LOCALAPPDATA%\Hush\chrome-profile`), hotkeys, CDP browser automation, clipboard transfers, and downscaled screenshots (`1280px` wide, last 2 kept in context):

- **Plan:** Sends the user's idea to Claude in Chrome and collects a research prompt and build prompts.
- **Research:** Sends research prompts to Gemini Deep Research in Chrome and waits for the report.
- **Build:** Focuses Antigravity and passes build prompts to generate and edit project files.
- **Map:** Runs Graphify locally to generate an AST code graph (`graphify-out/GRAPH_REPORT.md`) and detect stalled build rounds.
- **Escalate:** Pauses and notifies the operator (terminal, control window, or optional `ntfy.sh` push) when blocked.

## Models and fallback

Configured in `agent/core/constants.py` and wired in `agent/core/cli.py`:

- **Default model (`gemma` provider):** `gemini-3.5-flash-lite` (override with `GEMMA_MODEL` or `--model`).
- **Automatic fallback model:** `gemma-4-26b-a4b-it` (override with `GEMMA_FALLBACK_MODEL`).
- **Optional OpenAI provider:** `gpt-4o` (select with `--provider openai`, `OPENAI_API_KEY`, override with `OPENAI_MODEL`).

In `agent/core/cli.py`, `get_fallback_model()` is passed to both `ModelClient` and `build_advisor`. When the primary model fails with a retryable error after backoff retries, `ModelClient` logs a `model_fallback` event, switches to `gemma-4-26b-a4b-it`, and keeps using the fallback first for the remainder of the run. Non-retryable authentication or request errors fail immediately without trying the fallback.

## How it is built

- **Orchestrator & loop (`agent/core/cli.py`, `agent/core/loop.py`):** Manages CLI flags, engine selection, turn execution, checkpoints, and exit codes.
- **API engine (`agent/core/api_engine.py`):** Cross-platform file and allowlisted shell execution against the model API with a `NullDesktop` adapter.
- **Desktop drivers (`agent/core/browser_driver.py`, `agent/core/antigravity_driver.py`, `agent/core/desktop_tools.py`):** Window targeting, CDP browser control, PyAutoGUI input, clipboard-backed large payload transfers (`save_artifact` / `paste_artifact`), and DPI scaling.
- **Code graph analysis (`agent/core/graph_tools.py`):** Runs Graphify CLI after build rounds and hashes `graphify-out/GRAPH_REPORT.md` to catch unchanged consecutive rounds.
- **Overlay and replay (`agent/core/overlay_*.py`, `agent/core/replay.py`, `agent/core/run_report.py`):** Draws a cursor and control window hidden from model screenshots, writes plain-language run reports, and builds single-file HTML replays (`--replay`).
- **Control panel & pipeline (`agent/server/app.py`, `agent/server/runner.py`, `agent/core/pipeline.py`):** FastAPI server bound to `127.0.0.1:8765` (rejects non-local Host/Origin with `403`, requires `HUSH_ACCESS_TOKEN` if bound remotely, `MAX_STEPS_LIMIT = 200`, in-memory secret storage). `validate_pipeline()` rejects stage configurations where a stage reads an artifact not produced by an earlier enabled stage.
- **Web frontend (`src/`, `app.html`, `index.html`):** React 19, TypeScript, Vite, and Tailwind CSS v4. On static hosting (e.g., GitHub Pages) or `?demo=1`, `app.html` runs against a simulated in-browser backend (`src/app/mock.ts`).

## Safety controls

1. **Command allowlist (`agent/core/command_safety.py`):** `run_cmd` permits 10 binaries only: `git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, and `cd`. It blocks chaining (`&&`, `||`, `;`, `&`), redirection (`>`, `<`), inline evaluation (`python -c`, `node -e`), `curl`, `wget`, `pip install`, `git push`, `powershell -enc`, and sensitive filenames (`.env`, `.ssh`, `id_rsa`, `credentials`, `secrets`).
2. **Workspace path containment (`agent/core/command_safety.py`):** Paths are normalized with `os.path.realpath` and checked against the project directory via `os.path.commonpath` to block traversal (`..`), drive escapes, and UNC paths.
3. **Step cap (`agent/core/constants.py`, `agent/core/loop.py`):** Default `MAX_STEPS_DEFAULT = 80` (configurable via `--max-steps`; control panel server ceiling `200`). Reaching the cap exits with code `4`.
4. **Mouse-corner failsafe (`agent/core/killswitch.py`, `agent/core/desktop_tools.py`):** `pyautogui.FAILSAFE = True` stops the run with exit code `2` when the cursor hits `(0, 0)`.
5. **Global kill hotkey and pause (`agent/core/killswitch.py`, `agent/core/pause_hotkey.py`):** Daemon thread polls `Ctrl+Alt+K` at 20 Hz via Windows `GetAsyncKeyState` to stop immediately with exit code `3`. `Ctrl+Alt+P` pauses before the next click or keystroke.
6. **Human-notify gate (`agent/core/notify.py`):** Pauses execution on logins, CAPTCHAs, missing credentials, ambiguity, or repeated failures. Prompts in the console, control window, or optional `ntfy.sh` push.
7. **Perceptual loop breaker (`agent/core/loopbreaker.py`):** Computes 64-bit `dhash` across screenshots and escalates if consecutive screen states stay visually identical past action/wait thresholds.
8. **Progress guard (`agent/core/progress_guard.py`, `agent/core/loop.py`):** Tracks tool progress and stops stalled runs with exit code `8`.
9. **Usage meter and budget caps (`agent/core/usage_meter.py`):** Counts per-run and per-day calls/tokens in `usage_daily.json`, warns at 80%, and stops cleanly with exit code `9` at 100% of any configured cap.
10. **Service limit wait (`agent/core/limits.py`):** Handles provider rate-limit cooldowns in an active wait loop that continues polling the kill switch.
11. **Hash-chained audit log and redaction (`agent/core/audit.py`):** Writes actions to append-only `audit.jsonl` chained with SHA-256 hashes from a per-session `genesis_seed` (`audit.seed`). `redact()` scrubs common API keys, JWTs, GitHub tokens, and Bearer tokens before writing logs or sending ntfy pushes. `runner.redact_text()` scrubs control-server HTTP/console outputs.
12. **Atomic checkpoints (`agent/core/checkpoint.py`):** Serializes run state atomically each iteration so runs can resume with `--resume [RUN_ID|latest]`.
13. **Simulated demo mode (`agent/core/demo/`):** `--demo`, `--demo-limit`, and `--demo-answer` run against in-memory synthetic 1280x720 PNGs and mocked tools without touching the physical desktop (still calls the model API).
14. **Privacy shield (`agent/core/privacy_shield.py`):** Opt-in (`--privacy-shield` or `HUSH_PRIVACY_SHIELD=1`) blurring outside the foreground window and `HUSH_SHIELD_KEEP` titles (default: `claude`, `gemini`, `antigravity`, `hush`).
15. **Graph stall check (`agent/core/graph_tools.py`):** Hashes `graphify-out/GRAPH_REPORT.md` after each build round and triggers `notify_human` after two consecutive unchanged rounds.
16. **Account switching (`agent/core/accounts.py`):** Restricted to `--demo` or `--plan-only` (`cli.py` blocks it on real CDP browser runs). Max 2 switches (`MAX_SWITCHES = 2`), 120s cooldown (`COOLDOWN_SECONDS = 120.0`), requires typing `I UNDERSTAND` or passing `--i-accept-account-switch-terms`. Not supported for Antigravity.

Verbatim notice from `agent/core/accounts.py`:

> "Switching between accounts to work around usage limits may violate the terms of the services involved and could get those accounts restricted. Use only your own accounts. Hush never stores or types passwords."

## Exit codes

Defined in `agent/core/constants.py` (with aliases `EXIT_SUCCESS = 0` and `EXIT_HUMAN_TIMEOUT = 5` in `agent/core/cli.py`):

| Code | Constant | Meaning |
| --- | --- | --- |
| `0` | `EXIT_OK` / `EXIT_SUCCESS` | Completed cleanly |
| `1` | `EXIT_ERROR` | General error, invalid arguments, or failed check |
| `2` | `EXIT_FAILSAFE` | Mouse-corner failsafe `(0, 0)` triggered |
| `3` | `EXIT_KILL` | Global kill hotkey (`Ctrl+Alt+K`) or abort triggered |
| `4` | `EXIT_MAX_STEPS` | Hit `--max-steps` limit (default `80`) |
| `5` | `EXIT_MODEL_FAILURE` / `EXIT_HUMAN_TIMEOUT` | Model unavailable after retries/fallback, or human response timed out |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | No interactive desktop available |
| `7` | `EXIT_KILLTEST_TIMEOUT` | Kill-switch self-test timed out |
| `8` | `EXIT_STUCK` | Progress guard halted a stalled run |
| `9` | `EXIT_BUDGET` | Model usage cap reached (`--max-tokens`, `--max-calls`, or daily limits) |

## Cost

Hush itself is free under Apache 2.0. Running it incurs only your own provider costs:

- **API usage:** `gemini-3.5-flash-lite` (default) and `gemma-4-26b-a4b-it` (fallback) work on a Google AI Studio key (including free-tier quotas). Optional OpenAI mode (`gpt-4o`) bills your `OPENAI_API_KEY`.
- **Desktop subscriptions:** Only relevant if you choose the Windows desktop engine with your own Claude/Gemini/Antigravity accounts.
- **Built-in pricing:** None. `agent/core/usage_meter.py` displays a dollar estimate only when you supply `HUSH_PRICE_IN_PER_M` and `HUSH_PRICE_OUT_PER_M`.

## Security and known limitations

- **Not an OS sandbox:** `command_safety.py` is an application-level guardrail. Allowed interpreters (`python`, `node`, `npm`) can execute arbitrary code with the current user's permissions.
- **Physical verification status:** **0 of 8** checks in `verification/real_desktop_results.json` have physical human-verified desktop evidence. Automated unit tests, synthetic input injection, and HTTP probes pass, but real end-to-end Windows runs have not been independently signed off.
- **Desktop OS requirement:** The desktop engine is Windows-only. macOS and Linux users must use `--engine api`.
- **Terms of service:** Automating consumer chat web UIs (Claude, Gemini) may violate provider terms. Use your own accounts and consider a test account for initial runs. `--engine api` uses official APIs only.
- **Privacy shield limits:** Works on window rectangles. Partially covered kept windows reveal whatever covers them in that rectangle, and some pop-ups/toasts are not detected. If no foreground window is found, the unblurred screenshot is sent and logged once.
- **Visual click grounding:** Coordinate accuracy on physical multi-monitor hardware is unverified.
- **Limit detection:** Service limit banners are judged visually by the model from screenshots; cooldown waits are enforced in code.
- **Notification privacy:** `ntfy.sh` topics are public by name. Use a high-entropy topic string if enabled.

## Verification status

Automated unit and mocked suite: **1,128 collected tests across 91 files** in `agent/tests/` (plus **8** harness files in `agent/tests_real/`).

Physical human-verified desktop checks (`verification/real_desktop_results.json`): **0 of 8** human-verified (`human_present: false` on all 8 entries).

| Check ID | Automated result | Evidence kind | Human verified |
| --- | --- | --- | --- |
| `desktop-clipboard-transfer` | PASS | `tool_automated` (pyperclip round-trip, 5,000 chars) | No |
| `safety-graph-stall` | PASS | `tool_automated` (isolated temp dir AST check) | No |
| `safety-checkpoint-resume` | PASS | `in_memory_unit` (DummyDesktop & ResumedModel) | No |
| `safety-screenshot-loop-breaker` | PASS | `in_memory_unit` (synthetic Pillow frames) | No |
| `safety-global-kill-hotkey` | PASS | `injected_input` (synthetic `keybd_event`, exit `3`) | No |
| `safety-mouse-corner-abort` | PASS | `injected_input` (programmatic `moveTo(0, 0)`, exit `2`) | No |
| `safety-human-notify-gate` | PASS | `http_probe` (HTTP 200 to `ntfy.sh`) | No |
| `desktop-notepad-paste-verify` | PASS | `injected_input` (synthetic Win32/PyAutoGUI events) | No |

## Challenges solved

- **Swallowed `FailSafeException`:** Early generic `try/except Exception` blocks caught PyAutoGUI's corner failsafe and returned it to the model as a tool error. Explicit `is_failsafe` checks now abort immediately with exit code `2` and log `failsafe_abort`.
- **Oversized tool arguments:** Passing multi-thousand-character research outputs directly in tool arguments broke JSON schemas and wasted tokens. `save_artifact` and `paste_artifact` route large payloads through disk files and the OS clipboard.
- **Rate limits and model fallback:** Transient API failures use exponential backoff with jitter. When the primary model (`gemini-3.5-flash-lite`) fails with a retryable error, `ModelClient` falls back to `gemma-4-26b-a4b-it` (wired in `agent/core/cli.py`). Platform walls use `report_limit` to wait while polling the kill switch.
- **Path confinement:** Naive string prefix checks failed on traversal, alternate drives, and UNC paths. Paths are normalized with `os.path.realpath` and validated with `os.path.commonpath`.

## Built with

Python 3.10+, Google GenAI SDK, Gemini 3.5 Flash-Lite, Gemma 4 (`gemma-4-26b-a4b-it`), OpenAI SDK (optional `gpt-4o`), FastAPI, PyAutoGUI, PyGetWindow, Pyperclip, Pillow, Requests, Pytest, Graphify, React 19, TypeScript, Vite, Tailwind CSS v4, Motion, Radix UI, Lucide React.

## Links

- **Repository:** [https://github.com/akshayjadhav237237-cmd/hush-agent](https://github.com/akshayjadhav237237-cmd/hush-agent)
- **Website (GitHub Pages):** [https://akshayjadhav237237-cmd.github.io/hush-agent/](https://akshayjadhav237237-cmd.github.io/hush-agent/)
- **Preview mirrors (Vercel):** [https://hush-agent-alpha.vercel.app](https://hush-agent-alpha.vercel.app) · [v1](https://hush-agent-alpha.vercel.app/v1.html) · [app](https://hush-agent-alpha.vercel.app/app.html)
- **Demo Video:** [FILL: VIDEO_SRC]
- **Hackathon Submission:** [FILL: HACKATHON_NAME]
- **Team:** [FILL: TEAM]
