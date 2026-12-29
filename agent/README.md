# Hush Desktop Agent

Modular autonomous desktop orchestration agent built with Google Gemma 4.

## Overview

Hush orchestrates multi-agent desktop workflows by using Google Gemma 4 (via native function calling and visual screenshot inspection) to drive Claude (architect & prompt-writer), Gemini Deep Research (researcher), and Antigravity (IDE coding agent). Hush progresses autonomously and silently whenever possible, escalating to the operator only when progress cannot continue without human intervention (login, captcha, payment, ambiguous requirement, destructive action approval, or repeated failure).

Hush features a modular core architecture with cryptographically chained audit logging (`genesis_seed` I-013), atomic checkpointing and resume, simulated demo mode, an asynchronous global kill switch, an image-hashing loop breaker, tracked child process tree cleanup, per-monitor DPI awareness, automatic backoff and limit waiting, optional multi-profile account switching (demo/plan-only), a stage-by-stage capability self-test, a local FastAPI control panel, and side-by-side run comparison.

## Module Map

### Orchestrator & CLI Tools (`agent/`)

- `orchestrator.py`: Main entry point for launching, resuming, diagnosing, or running simulated demo orchestration workflows.
- `compare_runs.py`: Tamper-evident side-by-side run comparison tool verifying audit chains and analyzing steps, retries, gates, kills, tokens, wall time, and costs.
- `export_replay.py`: Audit replay exporter converting completed or interrupted runs into redacted JSON replay logs.

### Configuration (`agent/config/`)

- `config/pipeline.default.json`: Tracked read-only default 5-stage pipeline (cannot be overwritten by `save_pipeline()`).
- `config/pipeline.json`: Gitignored user-edited pipeline overrides (created when saving via the Control Panel).
- `config/selectors.json`: DOM selectors for Claude and Gemini web interfaces.
- `config/calibration.json`: Calibrated raw physical pixel coordinates for Antigravity UI targets.

### Control Panel Server (`agent/server/`)

- `server/app.py`: Loopback-only FastAPI server (`127.0.0.1:8765`, configurable via `HUSH_PORT`) with `local_only` Host/Origin CSRF defense.
- `server/compress.py`: Selective gzip compression for text responses (JSON, HTML, JS, CSS), skipping already-compressed media and zips.
- `server/runner.py`: Single-run subprocess supervisor (`RunManager`), settings validation (`MIN_STEPS_LIMIT = 5`, `MAX_STEPS_LIMIT = 200`), and `redact_text()` output scrubbing.
- `server/security.py`: Access control (`HUSH_ACCESS_TOKEN`, session cookies), request-size limits, security headers, and route-group rate limits.

### Core Architecture (`agent/core/`)

- `core/accounts.py`: Chrome profile account switching with cooldowns, confirmation gates, and usage limits (`--demo` / `--plan-only` only; blocked in real CDP mode).
- `core/antigravity_driver.py`: Antigravity IDE desktop driver with verified window focus, raw calibrated click support, file-mtime completion polling, and `--calibrate`.
- `core/api_engine.py`: API-only engine (`--engine api`) that builds a project using only the official model API (no browser or desktop).
- `core/artifacts.py`: Local run artifact storage, bounded workspace `snapshot_text()`, and resume prompt generation.
- `core/audit.py`: Cryptographically chained JSONL audit log with SHA-256 integrity, per-session `genesis_seed` (`audit.seed`, I-013), and secret redaction.
- `core/browser_driver.py`: Dedicated Chromium CDP + Playwright driver for Claude/Gemini (`_url_matches_target`, login/auth redirect detection, unique visible selector resolution, Deep Research mode selection) and `--doctor-ui`.
- `core/browsers.py`: Single source of truth for supported Chromium browsers (`chrome`, `brave`, `edge`, `chromium`), discovery, isolated profiles, and read-only login import.
- `core/checkpoint.py`: Atomic run state serialization, checkpointing, and run discovery.
- `core/cli.py`: Command-line argument parsing, conflict validation, and end-to-end execution bootstrap.
- `core/command_safety.py`: Binary allowlist, operator blocks, and filesystem confinement guardrails for shell execution.
- `core/constants.py`: Standard paths, model defaults, screen resolutions, and process exit codes (`0`-`9`).
- `core/control_files.py`: File-based controls (pause/resume/note) letting the dashboard steer a running agent.
- `core/demo/project_files.py`: Deterministic file and code generator for mock demo workflows.
- `core/demo/screens.py`: Synthetic 1280x720 PNG screen renderer for mock applications.
- `core/demo/world.py`: In-memory state machine implementing the `Desktop` protocol for demo evaluation.
- `core/desktop_session.py`: Windows desktop session and interactive desktop detection helpers (`Default` vs isolated desktops).
- `core/desktop_tools.py`: Real Windows desktop automation driver using PyAutoGUI, PyGetWindow, Pyperclip, and raw-pixel `click_physical()`.
- `core/desktop_vision.py`: Screenshot-based UI target finder for Antigravity steps without DOM structure.
- `core/diagnostics.py`: Redacted, human-readable diagnostics bundle generator for bug reports.
- `core/doctor.py`: 17-point Windows environment diagnostic runner (`--doctor`).
- `core/dom_agent.py`: DOM-first browser control finder with screenshot fallback.
- `core/dpi.py`: Windows per-monitor DPI awareness (`make_dpi_aware()`) and `screenshot_to_screen()` coordinate scaling.
- `core/frames.py`: Live view frame writer storing the latest screenshot for the dashboard.
- `core/gemini_probe.py`: Shared Gemini API diagnostic probe, retry logic, and error classification.
- `core/graph_tools.py`: Knowledge graph extraction, update, inspection, and stall detection via Graphify.
- `core/graphify_locator.py`: Locates the Graphify CLI even when its directory is not on `PATH`.
- `core/idea_refiner.py`: Single-call brief refiner turning a rough idea into a buildable prompt.
- `core/insights.py`: Run analytics for the History tab (run counts, finish rates, duration, token usage).
- `core/killswitch.py`: Global hotkey kill switch (`Ctrl+Alt+K`) polled at 20 Hz, `check_failsafe()`, and chunked `interruptible_sleep()`.
- `core/limits.py`: Usage limit pause and countdown manager with periodic kill switch checks.
- `core/loop.py`: Main model-tool execution loop, failure escalations, and safety gate dispatching.
- `core/loopbreaker.py`: Perceptual difference hashing (`dhash`) to break repetitive action or wait loops.
- `core/model_client.py`: Google GenAI Client wrapper with exponential backoff, sticky fallback, usage tracking, and error classification.
- `core/notify.py`: Human escalation handler supporting console prompts and optional ntfy.sh push alerts.
- `core/openai_client.py`: OpenAI ChatCompletion client wrapper supporting tool translation, backoff retries, usage tracking, and GenAI format compatibility.
- `core/overlay_app.py`: Visible cursor and floating control window application.
- `core/overlay_glass.py`: Frosted control window renderer drawn with Pillow.
- `core/overlay_launch.py`: Launches the overlay alongside a run and wires it to the agent.
- `core/overlay_logic.py`: UI-free overlay state and button action logic for headless unit testing.
- `core/overlay_sprites.py`: Anti-aliased cursor sprites rendered with Pillow.
- `core/overlay_state.py`: Live status snapshot displayed by the overlay cursor and control window.
- `core/overlay_win32.py`: Windows-only ctypes window plumbing for the overlay.
- `core/pause_hotkey.py`: `Ctrl+Alt+P` hotkey toggling pause/resume so the operator can reclaim mouse and keyboard.
- `core/pipeline.py`: Editable stage pipeline validator, dependency checker, and playbook compiler.
- `core/preflight.py`: Fast startup readiness check run before a real workflow takes over mouse and keyboard.
- `core/privacy_shield.py`: Blurs screenshots everywhere outside the active window before sending them to the model.
- `core/process_tracker.py`: Explicit PID & bottom-up child process tree cleanup across normal exit, exceptions, `KillSwitch`, `FailSafeException`, and `atexit`.
- `core/progress_guard.py`: Stops runs that keep idling, failing, or stalling (`EXIT_STUCK = 8`).
- `core/project_view.py`: Read-only views over a run's saved artifacts and generated project files.
- `core/prompts.py`: System prompt, `CLAUDE_BOOTSTRAP`, playbook, and escalation trigger checks.
- `core/readiness.py`: Setup readiness reporter used by the dashboard Setup tab.
- `core/replay.py`: Single-file HTML time-lapse replay builder (`replay.html`).
- `core/retry.py`: Exponential backoff with jitter and GenAI response candidate extraction.
- `core/run_report.py`: Plain-language end-of-run report writer (`runs/<id>/REPORT.md`).
- `core/selector_memory.py`: Remembers working selectors per machine so previously located controls resolve directly.
- `core/self_heal.py`: Compatibility shim forwarding screenshot self-help to `core.dom_agent`.
- `core/selftest.py`: Opt-in stage-by-stage real-desktop capability self-tests (`--selftest`).
- `core/shell_tool.py`: Subprocess command runner bounded by timeout, output truncation, and safety checks.
- `core/tool_registry.py`: Factory aggregating desktop, shell, graph, artifact, limit, browser, and Antigravity tools into a unified registry.
- `core/tool_schema.py`: GenAI tool definitions, `get_tool_counts()`, and function declaration schemas (`32` total declared tools across modes).
- `core/types.py`: Protocol definitions (`Desktop`), callback signatures, and execution `RunContext`.
- `core/ui_locator.py`: On-screen control locator avoiding hard-coded coordinates.
- `core/updates.py`: Opt-in update checker.
- `core/usage_meter.py`: Per-run and per-day model call/token meter with optional caps (`EXIT_BUDGET = 9`).
- `core/version.py`: Single-source Hush version string.
- `core/vision.py`: Screenshot image part encoding and historical image pruning to manage model context.

## CLI Flags

Usage: `python orchestrator.py [OPTIONS] [idea ...]`

| Flag | Syntax | Default | Behavior |
|:---|:---|:---|:---|
| `idea` | `[idea ...]` | required (or `--resume`) | Description of the project or application to build autonomously. |
| `--provider` | `--provider {gemma,openai}` | `gemma` | Model provider (`gemma` via `GEMINI_API_KEY`, or `openai` via `OPENAI_API_KEY`). |
| `--model` | `--model MODEL_NAME` | provider default | Override model name (defaults to `GEMMA_MODEL` or `OPENAI_MODEL`). |
| `--pipeline` | `--pipeline [PATH]` | `default` (real runs) | Use a custom stage pipeline JSON (no value = `config/pipeline.json` or `config/pipeline.default.json`; auto-enabled on real runs). |
| `--plan-only` | `--plan-only` | `false` | Generate a dry-run execution plan without executing desktop or browser actions. |
| `--selftest` | `--selftest [STAGE]` | `basic` | Run opt-in capability self-tests: `basic`, `model`, `browser`, `chrome`, `claude`, `gemini`, `antigravity`, `killtest [gate]`, or `all`. |
| `--doctor` | `--doctor` | `false` | Run 17-point environment and capability diagnostics for real desktop automation. |
| `--doctor-ui` | `--doctor-ui` | `false` | Test Claude and Gemini web selectors live in the selected browser over CDP (`127.0.0.1:9222`). |
| `--calibrate` | `--calibrate` | `false` | Interactively calibrate raw physical pixel coordinates for Antigravity (`config/calibration.json`). |
| `--preflight` | `--preflight` | `false` | Run the fast startup readiness check (key, model, browser, login, Antigravity, disk). |
| `--skip-preflight` | `--skip-preflight` | `false` | Skip the automatic readiness check at the start of a real run. |
| `--privacy-shield` | `--privacy-shield` | `false` | Blur screenshots everywhere except the active window before sending to the model (also `HUSH_PRIVACY_SHIELD=1`). |
| `--no-overlay` | `--no-overlay` | `false` | Hide the visible cursor and small control window during a real run. |
| `--replay` | `--replay [RUN_ID]` | `latest` | Build the single-file HTML time-lapse replay (`replay.html`) for a run. |
| `--bar` | `--bar` | `false` | Open the small control window on its own. |
| `--bar-tour` | `--bar-tour` | `false` | Show a 30-second demo of the visible cursor and control window (no run needed). |
| `--quick-research` | `--quick-research` | `false` | Test mode skipping Gemini Deep Research. |
| `--no-self-heal` | `--no-self-heal` | `false` | Disable model-assisted DOM/screenshot recovery in `core.dom_agent`. |
| `--browser` | `--browser NAME` | `chrome` | Select Chromium browser (`chrome`, `brave`, `edge`, `chromium`, or `auto`; env: `HUSH_BROWSER`). |
| `--import-profile` | `--import-profile` | `false` | Copy Claude and Gemini login cookies/storage from your local browser into Hush's isolated profile copy. |
| `--forget-browser-profile` | `--forget-browser-profile` | `false` | Delete Hush's local profile copy for the selected browser (never touches your everyday browser profile). |
| `--demo` | `--demo` | `false` | Run in simulated demo mode against mock applications without moving real mouse/keyboard (still requires API key). |
| `--demo-limit` | `--demo-limit` | `false` | Trigger a simulated service usage limit scenario during demo mode. |
| `--demo-answer` | `--demo-answer TEXT` | `None` | Pre-configured answer to supply automatically when `notify_human` / `NEEDS_HUMAN` triggers in demo mode. |
| `--resume` | `--resume [RUN_ID]` | `latest` | Resume an interrupted run (defaults to most recent run if no `RUN_ID` is given). |
| `--max-steps` | `--max-steps N` | `80` | Positive integer cap on maximum orchestrator loop turns (`MAX_STEPS_DEFAULT = 80`). |
| `--max-tokens` | `--max-tokens N` | `None` | Stop cleanly (`EXIT_BUDGET = 9`) after about `N` model tokens (prompt + answer; also `HUSH_TOKEN_LIMIT`). |
| `--max-calls` | `--max-calls N` | `None` | Stop cleanly (`EXIT_BUDGET = 9`) after `N` model calls in this run (also `HUSH_CALL_LIMIT`). |
| `--account-switch` | `--account-switch` | `false` | Enable Chrome profile switching upon limits (`--demo` or `--plan-only` only; blocked in real CDP runs). |
| `--i-accept-account-switch-terms` | `--i-accept-account-switch-terms` | `false` | Acknowledge caution terms and risks for automated Chrome account switching non-interactively. |
| `--log-text` | `--log-text` | `false` | Record raw clipboard/paste/browser prompt payloads in audit logs instead of hashes and lengths. |
| `--background` | `--background` | `false` | Run Claude and Gemini in a hidden (headless) browser and minimize Antigravity so you can keep working. |
| `--login` | `--login` | `false` | Open a visible Chrome window to log in to Claude and Gemini once (needed before `--background`). |
| `--engine` | `--engine {desktop,api}` | `desktop` | `desktop` drives Claude, Gemini and Antigravity; `api` builds with the official model API only (no desktop or browser). |
| `-h`, `--help` | `-h`, `--help` | — | Show CLI options and exit cleanly (`0`) without requiring API keys. |

*Note:* Diagnostic flags (`--doctor`, `--doctor-ui`, `--calibrate`, `--login`, `--selftest`) cannot be combined with each other or with `--demo`, `--resume`, `--plan-only`, or `--account-switch` (`core/cli.py`).

## Registered Tools (`core/tool_schema.py` & `core/tool_registry.py`)

`core/tool_schema.py` declares **`32` tools total** (`total_declared = 32`: `22` base + `1` `switch_account` + `9` `BROWSER_TOOL_NAMES`). Two tools (`screenshot`, `finish`) are handled directly in `core/loop.py` (`loop_handled = 2`), while all other active tools are registered in `core/tool_registry.py`:

| Mode (`core.tool_schema.get_tool_counts()`) | `active_schema` | `active_registry` | `loop_handled` |
|:---|:---:|:---:|:---:|
| `default` (`--demo` or `--plan-only`) | **22** | 20 | 2 |
| `account_switch` (`--account-switch` in `--demo` / `--plan-only`) | **23** | 21 | 2 |
| `browser` (real workflow, `not --plan-only`) | **31** | 29 | 2 |
| `browser_account_switch` (schema max; blocked at runtime by `cli.py`) | **32** | 30 | 2 |

### Base Tools (22)

1. `open_app(name: string)`: Open a desktop application via the Windows Start menu.
2. `open_url(url: string)`: Open a URL in the default browser.
3. `focus_window(title_contains: string)`: Bring a window matching title substring to the foreground.
4. `paste_text(text: string, press_enter: boolean)`: Paste text into the focused element via clipboard.
5. `press_keys(keys: string)`: Send hotkey chords or key sequences (e.g., `ctrl+l`, `f2`).
6. `click(x: integer, y: integer)`: Click at screenshot coordinate space (scaled via `core/dpi.py`).
7. `scroll(amount: integer)`: Scroll mouse wheel vertically.
8. `screenshot()`: Capture a full-screen screenshot and attach it to model context (handled in `core/loop.py`).
9. `read_clipboard()`: Read current system clipboard text (truncated to 4,000 characters).
10. `wait(seconds: integer)`: Pause execution (maximum 120 seconds, chunked with kill/failsafe checks).
11. `run_cmd(command: string)`: Execute an allowlisted shell command confined to the project directory.
12. `graph_build()`: Extract and generate initial Graphify knowledge graph and report.
13. `graph_update()`: Refresh Graphify graph after code changes and inspect for stalled build progress.
14. `graph_report()`: Read the latest `GRAPH_REPORT.md` summary (up to 6,000 characters).
15. `graph_query(question: string)`: Query the Graphify knowledge graph.
16. `graph_explain(symbol: string)`: Explain a symbol using the Graphify graph.
17. `graph_path(source: string, target: string)`: Trace connection paths between symbols in the code graph.
18. `save_artifact(name: string)`: Save full clipboard content as a persistent artifact file.
19. `paste_artifact(name: string, press_enter: boolean)`: Load artifact file and paste directly into focused window without size limits.
20. `report_limit(app: string, minutes_until_reset: integer)`: Report service limit; pauses execution or routes to account switching.
21. `notify_human(message: string)`: Escalate question to the operator and wait for response.
22. `finish(summary: string)`: Conclude orchestrator execution with a completion summary (handled in `core/loop.py`).

### Optional Account Switch Tool (1)

23. `switch_account(app: string)`: Switch Chrome profile for Claude or Gemini (active only in `--demo` / `--plan-only` with `--account-switch`).

### Real-Workflow Browser & IDE Tools (`BROWSER_TOOL_NAMES`, 9)

24. `browser_send_prompt(app: string, prompt: string)`: Send a prompt to Claude or Gemini via dedicated Chrome CDP.
25. `browser_send_artifact(app: string, artifact_name: string, preface?: string)`: Send a saved artifact (with optional preface) via `BrowserDriver`.
26. `browser_wait_done(app: string, timeout_seconds?: integer)`: Wait until Claude or Gemini stops generating and output stabilizes (`2400s` default in Deep Research, `600s` otherwise).
27. `browser_get_reply(app: string, artifact_name: string)`: Extract newest visible reply into an artifact; auto-escalates replies starting with `NEEDS_HUMAN` via `notify_human`.
28. `browser_select_mode(app: string, mode: string)`: Select a mode (such as Gemini `'Deep Research'`) or confirm a Deep Research plan.
29. `antigravity_open_workspace()`: Open the workspace folder in a dedicated Antigravity window (`-n`).
30. `antigravity_send_artifact(artifact_name: string)`: Focus the verified Antigravity window, trigger agent input (`hotkey` + calibrated `click_physical` if enabled), and paste the artifact.
31. `antigravity_wait_done(timeout_seconds?: integer)`: Poll workspace file modification times until Antigravity stops modifying files.
32. `snapshot_project(round: integer)`: Save bounded workspace file tree + Graphify report as artifact `build_report_N`.

## Constants Quoted from Code

- **Default Model**: `os.getenv("GEMMA_MODEL", "gemini-3.5-flash-lite")`
- **Fallback Model (`FALLBACK_MODEL`)**: `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-26b-a4b-it")` (resolved by `get_fallback_model()` in `core/constants.py:50-52`). Passed into `ModelClient(..., fallback_model=get_fallback_model())` in both `core/cli.py:824` and `core/api_engine.py:322`; after the fallback answers once, it is tried first for the rest of the run (`core/model_client.py:191`).
- **OpenAI Model**: `os.getenv("OPENAI_MODEL", "gpt-4o")`
- **Supported Providers**: `PROVIDERS = ("gemma", "openai")`
- **Default Max Steps**: `MAX_STEPS_DEFAULT = 80`
- **Screenshot Width**: `SHOT_WIDTH = 1280`
- **Context Screenshot Retention**: `KEEP_SCREENSHOTS = 2`
- **Loop Breaker Defaults (`core/loopbreaker.py`)**: `DEFAULT_SAME_THRESHOLD = 3`, `DEFAULT_WAIT_THRESHOLD = 15`, `DEFAULT_MAX_DISTANCE = 4`
- **Service Limit Wait Defaults (`core/limits.py`)**: `DEFAULT_MAX_MINUTES = 360`, `DEFAULT_CHUNK_SECONDS = 1`
- **Exit Codes (`core/constants.py` & `core/cli.py` aliases)**:
  - `EXIT_OK = 0` (aliased as `EXIT_SUCCESS = 0` in `core/cli.py`): Run finished successfully via `finish` tool or `--plan-only`.
  - `EXIT_ERROR = 1` (`core/constants.py`, `core/cli.py`): Invalid arguments/flags, invalid pipeline, missing files/API keys, `--account-switch` with real CDP browser mode, or runtime initialization failure.
  - `EXIT_FAILSAFE = 2` (`core/constants.py`, `core/cli.py`): Hardware mouse-corner abort triggered (`pyautogui.FailSafeException`).
  - `EXIT_KILL = 3` (`core/constants.py`, `core/cli.py`): Emergency abort via kill switch (`Ctrl+Alt+K`).
  - `EXIT_MAX_STEPS = 4` (`core/constants.py`, `core/cli.py`): Step limit reached without task completion.
  - `EXIT_MODEL_FAILURE = 5` (aliased as `EXIT_HUMAN_TIMEOUT = 5` in `core/cli.py`): Unrecoverable model generation failure after retries/escalation or non-interactive human gate timeout/EOF.
  - `EXIT_NO_INTERACTIVE_DESKTOP = 6` (`core/constants.py`, `core/cli.py`): Real desktop mode, `--calibrate`, or browser/Antigravity/`killtest` `--selftest` refused outside an interactive `Default` desktop.
  - `EXIT_KILLTEST_TIMEOUT = 7` (`core/constants.py`, `core/cli.py`): `--selftest killtest` timed out without observing kill hotkey or corner failsafe.
  - `EXIT_STUCK = 8` (`core/constants.py`): Progress guard halted a run that kept idling, failing, or stalling.
  - `EXIT_BUDGET = 9` (`core/constants.py`): A model-usage cap (`--max-tokens`, `--max-calls`, or daily limits) was reached.
- **Emergency Abort Hotkey**: `HOTKEY_DESCRIPTION = "Ctrl+Alt+K (polled at 20 Hz globally)"` (subject to Windows UIPI, UAC Secure Desktop, and lock screen boundaries)
- **Command Allowlist**: `ALLOWED_COMMANDS = {"git", "npm", "node", "python", "pip", "dir", "type", "echo", "mkdir", "cd"}`
- **Blocked Substrings**: `("rm -rf", "rmdir /s", "del /s", "format ", "shutdown", "reg delete", "diskpart", "powershell -enc", "curl ", "wget ", "invoke-webrequest", "&&", "||", "|", ">", "<", ";", "&", "%", "^", "`", "$(", "\n", "\r", "git push", "git remote", "git config", "git credential", "git -c", "pip install")` (scanned on both raw and `NFKC`-normalized text; `git -c` is matched case-sensitively so `git -C <dir>` can be path-checked, and `--exec-path`, `--upload-pack`, `--receive-pack`, and `--config-env` are blocked at token level)
- **Blocked Sensitive File Names**: `BLOCKED_PATH_NAMES = {".env", ".ssh", "id_rsa", "credentials", "secrets"}`
- **Account Switcher Constraints**: `MAX_SWITCHES = 2`, `COOLDOWN_SECONDS = 120.0`

## Safety Features and Verification Status

- **Hardware Corner Failsafe**: Moving mouse to top-left corner raises `pyautogui.FailSafeException`. Checked during desktop actions, `screenshot`, and `interruptible_sleep` wait loops; intercepted cleanly, logged as `failsafe_abort`, and exits with code 2 without showing exception text to model (`core/api_engine.py` passes `pyautogui=False` to its `Notifier`, and `run_loop` turns any `FailSafeException` into exit code `2`). *(Implemented, tested via synthetic injection; physical hardware verification pending)*
- **Emergency Kill Switch**: Asynchronous thread polling `Ctrl+Alt+K` at 20 Hz via Windows `GetAsyncKeyState` (subject to UIPI/UAC/lock screen). Intercepts loop before and during tool calls, triggers `ProcessTracker` cleanup, and exits with code 3. *(Implemented, tested via synthetic injection; physical hardware verification pending)*
- **Tracked Process Tree Cleanup (`core/process_tracker.py`)**: `ProcessTracker` records only PIDs launched or registered by Hush and performs bottom-up child tree cleanup on exit, exceptions, kill switch, failsafe, or `atexit` — never killing untracked processes. *(Implemented and unit-tested)*
- **Filesystem Path Confinement**: `run_cmd` resolves all path arguments against `project_dir` using `os.path.realpath` and `os.path.commonpath`. Blocks `..` traversal, drive escapes, ADS colons, 8.3 short names, DOS device names, and UNC network paths (`\\`). *(Implemented and unit-tested; not yet verified on a real desktop)*
- **Command Operator Deny-List**: Rejects command separators (`&&`, `||`, `;`, `&`), redirection (`>`, `<`), string interpolation (`$()`, backticks, `%`), and dangerous administrative tools (`powershell -enc`, `curl`, `wget`). *(Implemented and unit-tested; not yet verified on a real desktop)*
- **Loop Breaker**: Difference hash (`dhash`, `DEFAULT_MAX_DISTANCE = 4`) compares consecutive screen captures (plus a `deque(maxlen=6)` buffer for 2-step alternating screen cycles). Trips alert if screen remains within `max_distance` across 3 consecutive interactive actions (`act`) or 15 wait intervals (`wait`), and `core/loop.py` also detects repeating/alternating non-screenshot tool call sequences (periods 1, 2, 3). *(Implemented and unit-tested; not yet verified on a real desktop)*
- **Graph Stall Detection**: SHA-256 digest of `graphify-out/GRAPH_REPORT.md` trips `notify_human` when unchanged across 2 consecutive `graph_update` rounds (`core/graph_tools.py`). *(Implemented, unit-tested, not verified on real runs)*
- **Service Limit Cooldown**: `wait_for_reset()` counts down rate-limit wait intervals while polling the kill switch every 1 second (`DEFAULT_CHUNK_SECONDS = 1`). *(Implemented and unit-tested)*
- **Cryptographic Audit Trail**: Each event in `audit.jsonl` is linked to the previous line via SHA-256 hash chaining (`prev` field), initialized with a cryptographic per-session `genesis_seed` stored in `audit.seed` (`core/audit.py` I-013, `core/cli.py:682-705`). Validated with `verify_chain()`. *(Implemented and unit-tested)*
- **Secret Redaction**: `core/audit.py` `redact()` redacts `AIza...`, `AQ.<20+ chars>`, `sk-proj-` / `sk[-_]...`, `[rp]k[-_](live|test)...`, JWTs (`eyJ...`), `gh[pousr]_...` / `github_pat_...`, `xox[abeoprs]-...`, `AKIA...`, `npm_...`, `vcp_...`, and `Bearer`/`bearer` tokens from audit logs (200-char default; 8,000-char limit for `model_text.text` and `plan_only_complete.plan`), `browser_get_reply` previews, `selftest` output, `REPORT.md`, and `ntfy.sh` push payloads (`Notifier.push()`). In control-server mode, `server/runner.py` `redact_text()` / `redact_value()` scrub active secrets (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`, kept out of `SECRET_KEYS`) and token patterns from console output, status/`idea`, pending questions, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, `/api/diagnostics`, and `/api/doctor` HTTP outputs; note that `checkpoint.json` keeps raw `idea` on disk, `/api/runs/{run_id}/download` zips raw project files, and direct stdout `print()` in `core/notify.py:415` emits raw text when run outside `runner.py`. *(Implemented and unit-tested)*
- **Artifact Pipeline**: Tools `save_artifact`, `paste_artifact`, `browser_send_artifact`, and `antigravity_send_artifact` transfer long text directly via disk artifacts, avoiding model token truncation. *(Implemented and unit-tested)*
- **Token Usage Auditing**: Records `prompt_tokens` and `completion_tokens` directly within `model_text` audit records for each interaction step. *(Implemented and unit-tested)*

## Account Switching

Automated Chrome account switching allows alternating profiles when Claude or Gemini hit rate limits in `--demo` or `--plan-only` mode. *(Implemented and unit-tested; blocked by `cli.py:413-415` in real CDP browser mode due to isolated Chrome profile vs Chrome AccountSwitcher mismatch)*

### Caution Notice

> "Switching between accounts to work around usage limits may violate the terms of the services involved and could get those accounts restricted. Use only your own accounts. Hush never stores or types passwords."

### Setup (Demo / Plan-Only)

1. Configure profiles in environment:
   ```cmd
   set HUSH_CHROME_PROFILES="Profile 1, Profile 2"
   ```
2. Enable with explicit consent (`--demo` or `--plan-only`):
   ```bash
   python orchestrator.py --demo --account-switch --i-accept-account-switch-terms "my project idea"
   ```
   Or run with interactive terminal prompt (must enter `I UNDERSTAND` to proceed).

## Model Providers

Hush supports two model execution providers:
- **Gemini/Gemma (Default)**: Driven via Google GenAI SDK (`DEFAULT_MODEL = os.getenv("GEMMA_MODEL", "gemini-3.5-flash-lite")`). Requires `GEMINI_API_KEY`. Captures token usage metadata from API responses. `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-26b-a4b-it")` is resolved via `get_fallback_model()` and wired into `ModelClient(..., fallback_model=...)` in both `core/cli.py:824` and `core/api_engine.py:322`; after the fallback answers once, it is tried first for the rest of the run (`core/model_client.py:191`). *(Implemented and unit-tested; not yet verified on a real desktop)*
- **OpenAI**: Driven via OpenAI Chat Completions API (`OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")`). Requires `OPENAI_API_KEY`. Automatically translates Google GenAI tool declarations and message history into OpenAI function calling format, with deterministic tool call ID pairing and 90-second request timeouts. Captures token usage metadata from API responses. *(Implemented and unit-tested; not yet verified on a real desktop)*

## Token Usage Tracking

Both model clients capture token consumption metrics on every generation call:

- **Client Tracking (`last_usage`)**:
  - `ModelClient` (Gemma): Extracts usage metadata (`prompt_token_count` and `candidates_token_count`) from Google GenAI SDK responses via `extract_usage()`, populating `model.last_usage = {"prompt_tokens": int, "completion_tokens": int}`.
  - `OpenAIModelClient` (OpenAI): Extracts usage metrics (`prompt_tokens` and `completion_tokens`) directly from `ChatCompletion.usage` after successful generation, setting `model.last_usage`.
- **Audit Logging**:
  - In `core/loop.py`, `model_text` events recorded in `audit.jsonl` include `prompt_tokens` and `completion_tokens` from `model.last_usage` for each turn.
  - When the model returns function calls without text content, a `model_text` record with empty text is still logged to ensure token counts are never dropped from the tamper-evident audit trail.
- **Verification Status**: *(Implemented and unit-tested)*

## Demo Mode

Run a complete simulated build workflow using mock applications and pre-scripted state transitions: *(Implemented and unit-tested)*

```bash
# Using Gemma (default)
set GEMINI_API_KEY=your-api-key
python orchestrator.py --demo --demo-answer "SQLite" "a todo app"

# Using OpenAI provider
set OPENAI_API_KEY=your-api-key
python orchestrator.py --demo --provider openai --demo-answer "SQLite" "a todo app"
```

Demo mode renders synthetic 1280x720 PNG screens in-memory, writes real Python code into the run folder (`project/`), exercises human escalation, and requires zero mouse movements or real window focus.

## Exporting Replays

Convert any completed or interrupted run into a redacted, shareable JSON replay: *(Implemented and unit-tested)*

```bash
python export_replay.py latest
# Or specify run ID (supports --help, exit 0):
python export_replay.py 20261022-120000
```

Validates the audit chain integrity and outputs `replay.json` containing step summaries, timings, and tool calls with all clipboard text redacted.

## Comparing Runs

Hush includes a comparison utility (`compare_runs.py`) to analyze and contrast performance, safety, and cost metrics across multiple agent executions using their audit logs: *(Implemented and unit-tested)*

### Usage

```bash
python compare_runs.py <run_id_a> <run_id_b> [--price-in X --price-out Y]
```

- `<run_id_a>`: First run ID (located in `runs/`) or direct path to an `audit.jsonl` file.
- `<run_id_b>`: Second run ID (located in `runs/`) or direct path to an `audit.jsonl` file.
- `--price-in X`: Optional token pricing for input tokens in USD per 1M tokens (e.g. `2.50`).
- `--price-out Y`: Optional token pricing for output tokens in USD per 1M tokens (e.g. `10.00`).

### Features

- **Cryptographic Verification**: Calls `verify_chain()` on both run audit logs prior to analysis. If either log has been altered, corrupted, or has broken SHA-256 parent links, comparison refuses to proceed and reports a validation failure.
- **Side-by-Side Metric Comparison**: Parses sanitized audit events and generates an aligned tabular view comparing:
  - `provider`: Model provider (`gemma` vs `openai`).
  - `model`: Specific model checkpoint or identifier.
  - `steps`: Total orchestrator loop steps executed.
  - `retries`: Number of backoff retries triggered during model requests.
  - `gate count`: Number of safety or human intervention gates encountered (e.g., loop breaker, human questions).
  - `kill count`: Emergency kill switch triggers detected.
  - `prompt_tokens`: Cumulative prompt tokens consumed.
  - `completion_tokens`: Cumulative completion tokens generated.
  - `wall_time`: Total run duration in seconds (computed from first to last audit timestamp).
  - `cost`: Total estimated run cost (calculated when `--price-in` and `--price-out` are provided).

## Continuous Integration (CI)

Hush includes automated CI testing configured in `.github/workflows/agent-tests.yml`: *(Implemented and unit-tested)*

- **Triggers**: Executes on `push` and `pull_request` targeting the `main` branch when changes are made to files in `agent/**` or `.github/workflows/agent-tests.yml`.
- **Environment**: Matrix job running on `ubuntu-latest` with Python 3.12 (`actions/setup-python@v5`).
- **Hermetic & Offline**: Installs dependencies from `agent/requirements.txt` and `agent/requirements-dev.txt` and runs `ruff check .`, `mypy core server`, `bandit -q -r core server -ll`, `pip-audit -r requirements.txt -r requirements-api.txt`, and `python -m pytest -q --cov=core --cov=server --cov-report=term-missing --cov-fail-under=75` from the `agent` working directory (`1,128` pytest tests collected across `91` `test_*.py` files per `src/data/testcount.ts`; historical Round 2 baseline in `docs/VERIFICATION_REPORT.md`: `875 passed, 3 skipped`, `86.07%` coverage; `tests_real/` has `8` checks requiring Windows GUI packages and must be run via `agent\.venv\Scripts\python.exe` on Windows).
- **No Secrets Required**: The unit test suite runs entirely offline against mock desktops, simulated world states, and synthetic API responses without requiring external network connectivity or API credentials (`GEMINI_API_KEY`, `OPENAI_API_KEY`).

## Custom Pipeline (`--pipeline` & `core/pipeline.py`)

Hush supports an editable stage pipeline in `core/pipeline.py`: *(Implemented and unit-tested)*

- **Tracked Default vs User Override**:
  - `agent/config/pipeline.default.json` is the tracked, read-only default 5-stage pipeline (`save_pipeline()` refuses to overwrite it).
  - `agent/config/pipeline.json` is gitignored and stores user customizations saved via the Control Panel.
  - `load_pipeline()` resolves explicit path → `pipeline.json` → `pipeline.default.json` → `DEFAULT_PIPELINE`.
- **CLI Usage**:
  - Real workflow runs (`mode == "real" and not plan_only`) automatically select `--pipeline default` unless an explicit `--pipeline PATH` is provided (`core/cli.py:628-633`).
  - `python orchestrator.py --pipeline "a todo app"` loads `config/pipeline.json` (falling back to `config/pipeline.default.json` / `DEFAULT_PIPELINE`).
  - `python orchestrator.py --pipeline path/to/custom.json "a todo app"` validates and compiles a custom pipeline JSON file (`--pipeline` also applies when combined with `--resume`).
- **Real vs Demo Stage Instructions**: Each stage carries `instructions` (for the real browser/Antigravity workflow) and optional `demo_instructions` (selected when `build_playbook(pipe, mode="demo")` runs in `--demo` or `--plan-only`).
- **Schema & Constraints (`validate_pipeline`)**:
  - `stages`: 1 to `MAX_STAGES` (`20`), at least one `enabled: true`, unique alphanumeric/`_`/`-` `id` (`<= 64` chars), `title` (`<= 120` chars), `instructions` (`<= 4000` chars), and `agent` in `("claude", "gemini", "antigravity", "graphify", "hush")`.
  - `max_build_rounds`: integer from `1` to `MAX_ROUNDS_CAP` (`10`, default `3`).
  - **Dependency Ordering (`PipelineValidationError`)**: In `DEFAULT_PIPELINE` and `config/pipeline.default.json`, `deep_research` runs before `build_spec`. `validate_pipeline()` rejects any configuration where an enabled stage reads an artifact (via `paste_artifact`/`load_artifact`/`browser_send_artifact`/`antigravity_send_artifact` or declared `reads`/`inputs`/`requires`) not produced by an earlier enabled stage (`claude_bootstrap` is seeded at run start).
- **Immutable Safety Tail (`build_playbook`)**: Enabled stages compile in order into a numbered playbook, and `_SAFETY_TAIL` (human escalation rules, `report_limit`, `finish`) is always appended verbatim so custom stage text cannot remove safety constraints.

## Control Panel Server (`agent/server`)

`agent/server/` provides a local FastAPI control panel (`server/app.py`) and subprocess supervisor (`server/runner.py`) for the browser dashboard (`app.html`, `src/app/`): *(Implemented and unit-tested)*

```bash
cd agent
python -m server.app   # binds strictly to 127.0.0.1:8765 (configurable via HUSH_PORT)
```

- **Localhost Isolation**: `local_only` middleware blocks non-loopback `Host` and `Origin` headers (beyond `127.0.0.1`, `localhost`, `::1`, and any extra names in `HUSH_ALLOWED_HOSTS`) with HTTP `403`. Setting `HUSH_HOST` to a non-loopback address requires `HUSH_ACCESS_TOKEN` (16+ chars) or the server refuses to start.
- **Settings Bounds & Redaction**: `server/runner.py` enforces `MIN_STEPS_LIMIT = 5` and `MAX_STEPS_LIMIT = 200` (exposed as `max_steps_limit` in `GET /api/settings`, validated in `PUT /api/settings`, and read dynamically by `src/app/SettingsView.tsx`). `runner.redact_text()` / `redact_value()` scrub active secrets (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`) and token patterns from console output, status/`idea`, pending questions, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, `/api/diagnostics`, and `/api/doctor` HTTP responses (`checkpoint.json` stores raw `idea`, `/api/runs/{run_id}/download` zips raw project files, and direct `print()` in `core/notify.py:415` emits raw text when run outside `runner.py`).
- **Endpoints**: `/api/auth/status`, `/api/auth/login`, `/api/auth/logout`, `/api/version`, `/api/version/check`, `/api/insights`, `/api/diagnostics`, `/api/status`, `/api/settings` (`agent/config/settings.json`), `/api/secrets` (held in server memory only, never written to disk or returned in plaintext), `/api/pipeline`, `/api/pipeline/preview`, `/api/readiness`, `/api/readiness/model`, `/api/ideas/refine`, `/api/actions/login`, `/api/actions/import-profile`, `/api/actions/open-project`, `/api/runs`, `/api/runs/stop`, `/api/runs/pause`, `/api/runs/note`, `/api/runs/answer`, `DELETE /api/runs/{run_id}`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/artifacts`, `/api/runs/{run_id}/artifacts/{name}`, `/api/runs/{run_id}/replay`, `/api/runs/{run_id}/project`, `/api/runs/{run_id}/download`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/frame.png`, `/api/runs/{run_id}/frame.json`, `/api/runs/{run_id}/verify`, and `/api/doctor`. When `../dist/` exists (`dist/app.html`), `server.app` serves `dist/app.html` at `/` and static pages via `StaticFiles(..., html=True)` (FastAPI built-in `/docs`, `/redoc`, and `/openapi.json` are disabled).
- **Simulated Hosted / In-Browser Demo (`src/app/mock.ts`)**: When `app.html` is hosted statically (e.g., GitHub Pages) or opened with `?demo=1` without a live local server, `src/app/main.tsx` installs `src/app/mock.ts`. That in-browser/hosted demo backend is **entirely simulated** (scripted timeline, simulated doctor output, no real agent execution).

## Known Limitations

- **No Human-Run Real Workflow Verification Yet**: The browser-driven real workflow (`BrowserDriver`, `AntigravityDriver`, `--selftest`) is verified via unit tests and mocked e2e runs only; end-to-end physical desktop execution has not yet been verified by a human operator.
- **Guardrail Scope**: The command allowlist is an operational guardrail, not an OS sandbox. Binaries like `python` and `npm` execute arbitrary code within the project directory.
- **Gemma Click Grounding**: Visual coordinate accuracy for desktop clicks is experimental and unverified on physical hardware.
- **Antigravity Account Switching**: Unsupported. Account switching applies only to browser-based Claude and Gemini in `--demo` / `--plan-only` mode (blocked by `cli.py` on real CDP browser workflows).
- **Limit Detection**: Usage limit banners and cooldown times are recognized visually by the model from screenshots; the orchestrator handles countdown pauses and resume execution in code.
- **Push Notification Privacy**: `ntfy.sh` topics are public by design; choose obscure, high-entropy topic names (`generate_random_topic()`) if using mobile push alerts.

## License & Attribution

Hush is released under the [Apache 2.0 License](../LICENSE). Gemma 4 is released by Google under the Apache 2.0 license.

Graphify is a separate open-source project by [Graphify Labs](https://graphify.com), used under its Apache 2.0 license ([GitHub](https://github.com/Graphify-Labs/graphify)).
