# Hush Architecture Map

This document provides a comprehensive map of the Hush orchestrator codebase: modules, tools exposed to Google Gemma 4, and where each safety gate is implemented.

---

## 1. Module Inventory

```
agent/
├── orchestrator.py           # Top-level CLI entry point
├── compare_runs.py           # Evaluates token spend, run times, and tool statistics across runs
├── export_replay.py          # Validates SHA-256 audit logs and exports replay.json
├── config/
│   ├── calibration.json      # Saved raw physical pixel coordinates for Antigravity UI
│   ├── pipeline.default.json # Tracked read-only default 5-stage pipeline
│   └── selectors.json        # DOM selectors for Claude & Gemini web UIs
├── server/
│   ├── app.py                # Loopback-only FastAPI control panel server (127.0.0.1:8765)
│   ├── compress.py           # Selective gzip compression for text responses
│   ├── runner.py             # Single-run subprocess supervisor, settings bounds & secret redaction
│   └── security.py           # Access token, session cookies, body limits, headers & rate limits
└── core/
    ├── __init__.py           # Core package exports
    ├── accounts.py           # Multi-profile Chrome browser switcher (bounded to 2 switches; demo/plan-only)
    ├── antigravity_driver.py # Antigravity desktop driver, verified focus, & --calibrate routine
    ├── api_engine.py         # API-only engine (--engine api): builds with official model API only
    ├── artifacts.py          # Disk-based clipboard artifact storage & workspace project snapshot
    ├── audit.py              # SHA-256 hash-chained JSONL audit logger, genesis_seed (I-013), & secret scrubber
    ├── browser_driver.py     # Dedicated Chromium CDP + Playwright driver for Claude/Gemini & --doctor-ui
    ├── browsers.py           # Chromium browser discovery, isolated profiles & read-only login import
    ├── checkpoint.py         # Atomic run state persistence and recovery (--resume)
    ├── cli.py                # Command-line argument parser, conflict checks, & execution bootstrap
    ├── command_safety.py     # Command parsing, binary allowlisting, filesystem path validation
    ├── constants.py          # Constants, exit codes (0-9), model defaults, screenshot & step configurations
    ├── control_files.py      # File-based pause/resume/note controls for steering a running agent
    ├── desktop_session.py    # Windows desktop session & interactive desktop detection helpers
    ├── desktop_tools.py      # Real desktop implementation (PyAutoGUI, PyGetWindow, pyperclip, click_physical)
    ├── desktop_vision.py     # Screenshot-based control finder for Antigravity steps without DOM
    ├── diagnostics.py        # Redacted diagnostics bundle generator for bug reports
    ├── doctor.py             # 17-point Windows environment diagnostic runner (--doctor)
    ├── dom_agent.py          # DOM-first browser control finder with screenshot fallback
    ├── dpi.py                # Windows per-monitor DPI awareness & screenshot-to-screen coordinate math
    ├── frames.py             # Live view frame writer storing newest screenshot for the dashboard
    ├── gemini_probe.py       # Shared Gemini API diagnostic probe, retry logic & error classification
    ├── graph_tools.py        # Graphify CLI wrappers (AST building, query, and stall detection)
    ├── graphify_locator.py   # Locates Graphify CLI even when not on PATH
    ├── idea_refiner.py       # Single-call idea-to-brief refiner
    ├── insights.py           # Run analytics for the History tab (rates, duration, tokens)
    ├── killswitch.py         # Windows GetAsyncKeyState 20 Hz Ctrl+Alt+K hook, failsafe & interruptible_sleep
    ├── limits.py             # Interruptible countdown loop for API rate limits and quotas
    ├── loop.py               # Main model-tool execution loop, vision ingestion, tool & sequence loop guards
    ├── loopbreaker.py        # Perceptual difference hashing (dhash) screen loop detection
    ├── model_client.py       # Google GenAI Gemma 4 API client with retry backoff, sticky fallback & token tracking
    ├── notify.py             # Human escalation gate via interactive console and ntfy.sh push
    ├── openai_client.py      # OpenAI ChatCompletions provider client (--provider openai) with tool translation
    ├── overlay_app.py        # Visible cursor and floating control window app
    ├── overlay_glass.py      # Frosted control window renderer (Pillow)
    ├── overlay_launch.py     # Launches overlay beside a run and connects it to the agent
    ├── overlay_logic.py      # UI-free overlay display and button logic (unit-testable)
    ├── overlay_sprites.py    # Smooth cursor sprites rendered with Pillow
    ├── overlay_state.py      # Live status snapshot shown by cursor and control window
    ├── overlay_win32.py      # Windows ctypes window plumbing for the overlay
    ├── pause_hotkey.py       # Ctrl+Alt+P pause/resume hotkey
    ├── pipeline.py           # Editable stage pipeline, dependency validator, & playbook compiler
    ├── preflight.py          # Fast startup readiness check before real runs
    ├── privacy_shield.py     # Blurs screenshots outside the active window before model calls
    ├── process_tracker.py    # Tracked PID & bottom-up child tree cleanup across exit/kill/failsafe/atexit
    ├── progress_guard.py     # Halts runs stuck idling, failing, or stalling (EXIT_STUCK = 8)
    ├── project_view.py       # Read-only views of run artifacts and generated project files
    ├── prompts.py            # System prompts for Gemma 4 (CLAUDE_BOOTSTRAP, SYSTEM_PLAYBOOK, escalation checks)
    ├── readiness.py          # Setup readiness checks for the dashboard Setup tab
    ├── replay.py             # Single-file HTML time-lapse replay builder (replay.html)
    ├── retry.py              # Exponential backoff with jitter and non-retryable error detection
    ├── run_report.py         # Plain-language end-of-run report writer (REPORT.md)
    ├── selector_memory.py    # Remembers working selectors per machine
    ├── self_heal.py          # Compatibility shim forwarding to core.dom_agent
    ├── selftest.py           # Opt-in stage-by-stage capability self-tests (--selftest)
    ├── shell_tool.py         # Subprocess runner confined to project_dir with allowlist checks
    ├── tool_registry.py      # Dispatches model function calls to Python implementations
    ├── tool_schema.py        # GenAI Tool declarations & get_tool_counts() (32 declared tools across modes)
    ├── types.py              # Data classes, RunState, RunContext, Protocol interfaces
    ├── ui_locator.py         # On-screen control locator without hard-coded coordinates
    ├── updates.py            # Opt-in update checker
    ├── usage_meter.py        # Per-run/daily model call & token meter with optional caps (EXIT_BUDGET = 9)
    ├── version.py            # Single-source Hush version string
    ├── vision.py             # Screenshot resizing (1280px width) and PNG base64 encoding
    └── demo/                 # Deterministic offline desktop simulation (--demo)
        ├── world.py          # Simulated desktop environment implementing Desktop protocol
        ├── screens.py        # Synthetic 1280x720 PNG screen renderer
        └── project_files.py  # Mock project directory and file mutations
```

---

## 2. Tools Exposed to Gemma 4 (`core/tool_schema.py` & `core/tool_registry.py`)

`core/tool_schema.py` declares **`total_declared = 32`** tools (`22` `BASE_TOOL_NAMES` + `1` `SWITCH_TOOL_NAME` + `9` `BROWSER_TOOL_NAMES`). Two tools (`screenshot`, `finish`) are handled directly inside `core/loop.py` (`LOOP_HANDLED_TOOL_NAMES`), while the remaining active tools are dispatched via `core/tool_registry.py:build_registry()`.

### Active Tool Counts by Mode (`core.tool_schema.get_tool_counts()`)

| Mode | `active_schema` | `active_registry` | `loop_handled` | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **`default`** (`--demo` or `--plan-only`) | **22** | 20 | 2 | Base desktop, shell, Graphify, artifact, and gate tools. |
| **`account_switch`** (`--account-switch` in `--demo` / `--plan-only`) | **23** | 21 | 2 | Base tools + `switch_account`. |
| **`browser`** (real workflow, `not --plan-only`) | **31** | 29 | 2 | Base tools + 9 `BROWSER_TOOL_NAMES` (`browser_*`, `antigravity_*`, `snapshot_project`). |
| **`browser_account_switch`** (schema capacity) | **32** | 30 | 2 | Maximum declared schema; `cli.py:413-415` blocks `--account-switch` with real CDP browser runs (`EXIT_ERROR`). |

### Base Tools (22)

| Tool Name | Parameters | Purpose | Handled By |
| :--- | :--- | :--- | :--- |
| **`open_app`** | `name: string` | Open desktop app via Start menu search | `core/desktop_tools.py:open_app` |
| **`open_url`** | `url: string` | Open URL in default browser | `core/desktop_tools.py:open_url` |
| **`focus_window`**| `title_contains: string` | Bring window to front by title substring | `core/desktop_tools.py:focus_window` |
| **`paste_text`** | `text: string, press_enter: bool` | Paste text into focused window via clipboard | `core/desktop_tools.py:paste_text` |
| **`press_keys`** | `keys: string` | Press hotkey chord or key combination | `core/desktop_tools.py:press_keys` |
| **`click`** | `x: int, y: int` | Click desktop coordinates (scaled via `dpi.py`) | `core/desktop_tools.py:click` |
| **`scroll`** | `amount: int` | Scroll mouse wheel (negative = down) | `core/desktop_tools.py:scroll` |
| **`screenshot`** | *(none)* | Explicitly capture display state | Handled directly by `core/loop.py` |
| **`read_clipboard`**| *(none)* | Read text from system clipboard | `core/desktop_tools.py:read_clipboard` |
| **`wait`** | `seconds: int` | Pause execution for N seconds (chunked kill/failsafe checks) | `core/desktop_tools.py:wait` |
| **`run_cmd`** | `command: string` | Execute allowlisted shell command in `project_dir` | `core/shell_tool.py:make_run_cmd` |
| **`graph_build`** | *(none)* | Extract AST and build Graphify knowledge graph | `core/graph_tools.py:graph_build` |
| **`graph_update`**| *(none)* | Refresh graph and check for code stalls | `core/graph_tools.py:graph_update` |
| **`graph_report`**| *(none)* | Read `GRAPH_REPORT.md` (up to 6,000 chars) | `core/graph_tools.py:graph_report` |
| **`graph_query`** | `question: string` | Query graph topology in natural language | `core/graph_tools.py:graph_query` |
| **`graph_explain`**| `symbol: string` | Explain symbol structure and dependencies | `core/graph_tools.py:graph_explain` |
| **`graph_path`** | `source: string, target: string` | Find shortest dependency path between symbols | `core/graph_tools.py:graph_path` |
| **`save_artifact`**| `name: string` | Save clipboard content to disk artifact | `core/artifacts.py:save_artifact` |
| **`paste_artifact`**| `name: string, press_enter: bool` | Load artifact from disk and paste to window | `core/artifacts.py:load_artifact` |
| **`report_limit`**| `app: string, minutes_until_reset: int` | Report provider quota exhaustion or cooldown | `core/tool_registry.py:_report_limit` |
| **`notify_human`**| `message: string` | Halt loop and request operator guidance | `core/notify.py:ask_human` |
| **`finish`** | `summary: string` | Complete execution with summary report | Handled directly by `core/loop.py` |

### Optional Account Switching Tool (1)

| Tool Name | Parameters | Purpose | Handled By |
| :--- | :--- | :--- | :--- |
| **`switch_account`**| `app: string` | Rotate Chrome profile (`--demo` or `--plan-only` only; blocked in real CDP mode) | `core/accounts.py:switch` |

### Real-Workflow Browser & IDE Tools (`BROWSER_TOOL_NAMES`, 9)

| Tool Name | Parameters | Purpose | Handled By |
| :--- | :--- | :--- | :--- |
| **`browser_send_prompt`** | `app: string, prompt: string` | Send prompt to Claude/Gemini via dedicated Chrome CDP | `core/browser_driver.py:send_prompt` |
| **`browser_send_artifact`** | `app: string, artifact_name: string, preface?: string` | Load artifact and send via browser driver without retyping | `core/tool_registry.py:_browser_send_artifact` |
| **`browser_wait_done`** | `app: string, timeout_seconds?: int` | Wait for stop control disappearance, count/text stability, & confirmation hold | `core/browser_driver.py:wait_done` |
| **`browser_get_reply`** | `app: string, artifact_name: string` | Extract newest visible reply into artifact; auto-escalates `NEEDS_HUMAN` | `core/browser_driver.py:get_reply` & `core/tool_registry.py:_browser_get_reply` |
| **`browser_select_mode`** | `app: string, mode: string` | Select Gemini Deep Research mode (direct or 2-step dropdown) or confirm plan | `core/browser_driver.py:select_mode` |
| **`antigravity_open_workspace`** | *(none)* | Launch Antigravity IDE (`-n`) on `project_dir` and focus window | `core/antigravity_driver.py:open_workspace` |
| **`antigravity_send_artifact`** | `artifact_name: string` | Verify Antigravity window focus, activate input (`hotkey` / calibrated `click_physical`), & paste | `core/antigravity_driver.py:submit_prompt` |
| **`antigravity_wait_done`** | `timeout_seconds?: int` | Poll workspace file mtimes with kill/failsafe checks until stable | `core/antigravity_driver.py:wait_completion` |
| **`snapshot_project`** | `round: int` | Save bounded file tree + Graphify report as `build_report_N` | `core/artifacts.py:snapshot_text` & `core/tool_registry.py:_snapshot_project` |

---

## 3. Safety Gate Architecture (13 Gates)

Every safety boundary is implemented at specific code locations with deterministic enforcement:

| Gate # | Safety Gate | Enforcing File & Location | Enforcement Mechanism |
| :---: | :--- | :--- | :--- |
| **1** | **Command Allowlist** | [`agent/core/command_safety.py:36-80, 180-277`](../agent/core/command_safety.py#L36-L80) | `ALLOWED_COMMANDS = {"git", "npm", "node", "python", "pip", "dir", "type", "echo", "mkdir", "cd"}`. Strict denial of operators (`&&`, `;`, `\|`, `>`, `<`) on both raw and `NFKC`-normalized text, plus unsafe subcommands/flags (incl. `git --exec-path`, `--upload-pack`, `--receive-pack`, `--config-env`). |
| **2** | **Filesystem Confinement** | [`agent/core/command_safety.py:82-88, 279-380`](../agent/core/command_safety.py#L279-L380) | Resolves paths via `os.path.realpath` (including existing bare single-segment names and non-`dir` single-letter `/x` flags) and checks against `os.path.commonpath([resolved, project_real])`. Traversal (`..`), drive escapes, ADS colons, 8.3 names, DOS device names, and UNC shares (`\\`) blocked. |
| **3** | **Hard Step Ceiling** | [`agent/core/constants.py:27`](../agent/core/constants.py#L27), [`agent/core/loop.py:350, 763-764`](../agent/core/loop.py#L763-L764) | `MAX_STEPS_DEFAULT = 80` (`--max-steps` must be a positive integer). When loop steps exhaust `ctx.max_steps`, execution logs `max_steps` to audit and exits with code 4 (`EXIT_MAX_STEPS`). |
| **4** | **Global Kill Hotkey** | [`agent/core/killswitch.py:161-253`](../agent/core/killswitch.py#L161-L253), [`agent/core/process_tracker.py:272-634`](../agent/core/process_tracker.py#L272-L634) | Daemon thread polls Windows `GetAsyncKeyState` for `Ctrl + Alt + K` at 20 Hz (subject to UIPI/UAC/lock screen boundaries). Triggers `ProcessTracker` cleanup callbacks and exits loop with code 3 (`EXIT_KILL`). |
| **5** | **Mouse-Corner Failsafe** | [`agent/core/desktop_tools.py:130`](../agent/core/desktop_tools.py#L130), [`agent/core/loop.py:218, 327, 545, 699`](../agent/core/loop.py#L218), [`agent/core/killswitch.py:96`](../agent/core/killswitch.py#L96) | `pyautogui.FAILSAFE = True`. Moving pointer to `(0, 0)` raises `FailSafeException` during desktop actions, screenshots, and `interruptible_sleep` wait loops. Intercepted by `is_failsafe()`, logs `failsafe_abort`, exits with code 2 (`EXIT_FAILSAFE`). |
| **6** | **Perceptual Loop Breaker** | [`agent/core/loopbreaker.py:8-10, 57-130`](../agent/core/loopbreaker.py#L57-L130) | Computes 64-bit difference hash (`dhash`) on screenshots. Trips if Hamming distance `<= 4` (`DEFAULT_MAX_DISTANCE = 4`) across 3 consecutive interactive actions or 15 wait actions, or detects 2-step alternating cycles via `deque(maxlen=6)` (plus repeating non-screenshot tool sequences in [`agent/core/loop.py`](../agent/core/loop.py)). |
| **7** | **Cryptographic Audit Log** | [`agent/core/audit.py:25-35, 186-266`](../agent/core/audit.py#L186-L266), [`L270-329`](../agent/core/audit.py#L270-L329) | Appends JSONL events with SHA-256 hash pointer (`prev`) and per-session `genesis_seed` (`I-013`, persisted to `audit.seed`, `cli.py:682-705`). Verified via `verify_chain()`. |
| **8** | **Automated Secret Redaction** | [`agent/core/audit.py:44-59, 103-112`](../agent/core/audit.py#L44-L112), [`agent/core/notify.py:334`](../agent/core/notify.py#L334), [`agent/core/tool_registry.py:137-141`](../agent/core/tool_registry.py#L137-L141), [`agent/server/runner.py:69-91`](../agent/server/runner.py#L69-L91) | `redact()` strips `AIza...`, `AQ.<20+ chars>`, `sk-proj-` / `sk[-_]...`, `[rp]k[-_](live\|test)...`, JWTs (`eyJ...`), `gh[pousr]_...` / `github_pat_...`, `xox[abeoprs]-...`, `AKIA...`, `npm_...`, `vcp_...`, and `Bearer`/`bearer` tokens from audit logs, `browser_get_reply` previews, `selftest` output, `REPORT.md`, and `ntfy.sh` pushes; `runner.redact_text()` / `redact_value()` scrub console, status/`idea`, question, `/api/runs`, `/api/runs/{id}/events`, `/api/runs/{id}/report`, `/api/runs/{id}/artifacts/{name}`, `/api/diagnostics`, and `/api/doctor` HTTP outputs including `HUSH_ACCESS_TOKEN` (`REDACT_ENV_KEYS`); `checkpoint.json` keeps raw `idea`, `/api/runs/{id}/download` is raw, and `notify.py:415` stdout prints raw outside `runner.py`. |
| **9** | **Atomic Checkpoints & Resume** | [`agent/core/checkpoint.py:53-75`](../agent/core/checkpoint.py#L53-L75) | Writes checkpoint state atomically to `.tmp` file before replacing `checkpoint.json`. Resumes state with `python orchestrator.py --resume [ID|latest]`. |
| **10** | **Simulated Demo World** | [`agent/core/demo/world.py`](../agent/core/demo/world.py) | Offline mock desktop engine producing synthetic 1280x720 screenshots and deterministic tool responses without physical mouse/keyboard input (requires `GEMINI_API_KEY` or `OPENAI_API_KEY` for model inference). |
| **11** | **Graph Stall Detection** | [`agent/core/graph_tools.py:68-91`](../agent/core/graph_tools.py#L68-L91) | Checks SHA-256 digest of `GRAPH_REPORT.md` across consecutive build cycles. If identical across 2 rounds, invokes `notify_human` to break code generation loop. *(Implemented, unit-tested, not verified on real runs)* |
| **12** | **Service Limit Cooldown** | [`agent/core/limits.py:11-58`](../agent/core/limits.py#L11-L58) | Halts model turn and counts down specified minutes, polling the kill switch every 1 second (`DEFAULT_CHUNK_SECONDS = 1`) to allow responsive operator abortion. |
| **13** | **Multi-Profile Account Switch** | [`agent/core/accounts.py:15-145`](../agent/core/accounts.py#L15-L145), [`agent/core/cli.py:413-415`](../agent/core/cli.py#L413-L415) | Enforces max 2 switches per run (`MAX_SWITCHES = 2`), 120s cooldown (`COOLDOWN_SECONDS = 120.0`), mandatory consent token, clipboard clearing on switch, and strict prohibition on Antigravity; blocked by `cli.py` on real CDP browser workflows (`--demo` or `--plan-only` only). |

---

## 4. Editable Pipeline, Drivers, Process Tracking, Control Panel & Exit Codes

### Custom Stage Pipeline (`--pipeline` & `agent/core/pipeline.py`)
- [`agent/config/pipeline.default.json`](../agent/config/pipeline.default.json) is the tracked, read-only default 5-stage pipeline (`research_prompt`, `deep_research`, `build_spec`, `build`, `graph_review`; `save_pipeline()` refuses to overwrite it). User edits from the Control Panel persist to the gitignored `agent/config/pipeline.json` (`PIPELINE_PATH`).
- `load_pipeline()` checks explicit path → `pipeline.json` → `pipeline.default.json` → in-memory `DEFAULT_PIPELINE`.
- Each stage supports `instructions` (real browser/Antigravity workflow using `browser_*`, `antigravity_*`, `snapshot_project`) and `demo_instructions` (for `--demo` / `--plan-only`, selected via `build_playbook(pipe, mode=mode)`).
- `validate_pipeline()` enforces `1 <= len(stages) <= 20` (`MAX_STAGES`), `1 <= max_build_rounds <= 10` (`MAX_ROUNDS_CAP`, default `3`), allowed `agent` values (`"claude"`, `"gemini"`, `"antigravity"`, `"graphify"`, `"hush"`), instruction length `<= 4000` (`MAX_TEXT`), unique stage IDs, at least one enabled stage, and artifact producer/consumer order via `_validate_stage_dependencies()` (checking `save_artifact`, `paste_artifact`, `load_artifact`, `browser_get_reply`, `browser_send_artifact`, `antigravity_send_artifact`, plus explicit `reads`/`writes` declarations; `claude_bootstrap` is seeded at startup).
- `build_playbook()` compiles enabled stages in order and **always appends `_SAFETY_TAIL` verbatim** (human escalation, `report_limit`, `finish`).
- Real runs (`real_workflow = mode == "real" and not plan_only`) automatically select `--pipeline default` unless an explicit `--pipeline` path is supplied (`agent/core/cli.py:628-633`).

### Real-Workflow Drivers, Process Lifecycle & DPI (`agent/core/`)
- **Browser Driver ([`agent/core/browser_driver.py`](../agent/core/browser_driver.py))**: Launches dedicated Chrome on `127.0.0.1:9222` (`%LOCALAPPDATA%\Hush\chrome-profile`, `--hide-crash-restore-bubble`), reuses tabs by origin/path (`_url_matches_target`), checks login indicators and cross-origin auth redirects (`_is_logged_out`), resolves unique visible selectors (`_resolve_target`) with single-screenshot retry before failing closed (`_locate_target_with_retry`), supports Gemini Deep Research mode selection (direct or two-step dropdown) and confirmation hold, and tracks generation stability via `wait_done` (`2400s` default timeout in Deep Research, `600s` otherwise). `tool_registry.py:137-141` enforces code-level `notify_human` escalation when Claude replies start with `NEEDS_HUMAN`.
- **Antigravity Driver ([`agent/core/antigravity_driver.py`](../agent/core/antigravity_driver.py))**: Opens `project_dir` (`-n`), verifies focused window title (`_is_target_window_focused`) with single-screenshot retry before failing closed, sends hotkey (`ctrl+l` default) and clicks raw calibrated pixels (`click_physical`) only when `calibrated: true`, and polls file mtimes in `wait_completion()` with `check_failsafe()` and `interruptible_sleep()`.
- **Tracked Process Cleanup ([`agent/core/process_tracker.py`](../agent/core/process_tracker.py))**: `ProcessTracker` tracks only PIDs explicitly launched/registered by Hush and performs bottom-up child tree cleanup (`SIGTERM`/Win32 `TerminateProcess` -> grace wait -> `SIGKILL`/forced terminate) on normal exit, exceptions, `FailSafeException`, `KillSwitch` trigger, and `atexit` — never scanning or killing untracked processes such as a user's personal Chrome.
- **DPI Awareness ([`agent/core/dpi.py`](../agent/core/dpi.py))**: `make_dpi_aware()` enables Windows per-monitor DPI awareness (`SetProcessDpiAwareness(2)` fallback `SetProcessDPIAware()`); `screenshot_to_screen()` maps downscaled `1280px` screenshot coordinates to physical display pixels.
- **Self-Test ([`agent/core/selftest.py`](../agent/core/selftest.py))**: Opt-in `--selftest [basic|model|browser|chrome|claude|gemini|antigravity|killtest [gate]|all]` checks each subsystem, supports `KillSwitch` (`EXIT_KILL = 3`) and `FailSafeException` (`EXIT_FAILSAFE = 2`) cancellation inside `run_selftest(..., kill=...)`, and writes `verification/selftest_{stamp}.json`. Diagnostic flags (`--doctor`, `--doctor-ui`, `--calibrate`, `--login`, `--selftest`) are mutually exclusive and cannot combine with `--demo`, `--resume`, `--plan-only`, or `--account-switch`.

### Local Control Panel Server (`agent/server/`) & Static Demo Mode (`src/app/`)
- [`agent/server/app.py`](../agent/server/app.py): FastAPI application bound to `127.0.0.1` by default (port `8765`, configurable via `HUSH_PORT`; setting `HUSH_HOST` to a non-loopback address requires `HUSH_ACCESS_TOKEN` of at least 16 characters, enforced via [`agent/server/security.py`](../agent/server/security.py)).
  - `local_only` HTTP middleware rejects non-local `Host` and `Origin` headers (beyond `127.0.0.1`, `localhost`, `::1`, and `HUSH_ALLOWED_HOSTS`) with HTTP `403` to block DNS rebinding and CSRF.
  - Exposes `/api/auth/*`, `/api/version`, `/api/version/check`, `/api/insights`, `/api/diagnostics`, `/api/status`, `/api/settings` (includes `max_steps_limit: MAX_STEPS_LIMIT` = `200`, validated on `PUT /api/settings` and read dynamically by [`src/app/SettingsView.tsx`](../src/app/SettingsView.tsx)), `/api/secrets` (kept in server memory only, never persisted to disk or returned in plaintext), `/api/pipeline`, `/api/pipeline/preview`, `/api/readiness`, `/api/readiness/model`, `/api/ideas/refine`, `/api/actions/login`, `/api/actions/import-profile`, `/api/actions/open-project`, `/api/runs`, `/api/runs/stop`, `/api/runs/pause`, `/api/runs/note`, `/api/runs/answer`, `DELETE /api/runs/{run_id}`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/artifacts*`, `/api/runs/{run_id}/replay`, `/api/runs/{run_id}/project`, `/api/runs/{run_id}/download`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/frame.*`, `/api/runs/{run_id}/verify`, and `/api/doctor`. When `dist/` is built, serves `dist/app.html` at `/`.
- [`agent/server/runner.py`](../agent/server/runner.py): `RunManager` supervises at most one `orchestrator.py` subprocess, enforces `MIN_STEPS_LIMIT = 5` and `MAX_STEPS_LIMIT = 200` via `validate_settings()`, whitelists settings via `clean_settings()`, validates `run_id` against `^[0-9]{8}-[0-9]{6}$`, scrubs active secrets (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`) and token patterns from console output, status/`idea`, pending question, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, `/api/diagnostics`, and `/api/doctor` HTTP outputs via `redact_text()` / `redact_value()` (`checkpoint.json` keeps raw `idea`, `/api/runs/{run_id}/download` zips raw project files, and direct `print()` in `core/notify.py:415` emits raw text when run outside `runner.py`), detects `notify_human` gate events to relay answers to subprocess `stdin`, and maps exit codes to status phases.
- **Simulated Hosted/In-Browser Backend (`src/app/mock.ts`)**: When `app.html` is hosted statically (e.g. GitHub Pages) or opened with `?demo=1` without the local FastAPI server, [`src/app/main.tsx`](../src/app/main.tsx) installs [`src/app/mock.ts`](../src/app/mock.ts). That in-browser/hosted demo backend is **entirely simulated** (scripted timeline, simulated doctor output, no real subprocess or desktop execution).

### Fallback Model Configuration (`FALLBACK_MODEL`)
- [`agent/core/constants.py:24`](../agent/core/constants.py#L24) defines `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-26b-a4b-it")` (resolved by `get_fallback_model()` at [`#L50-L52`](../agent/core/constants.py#L50-L52)).
- [`agent/core/model_client.py:79, 173-195`](../agent/core/model_client.py#L173-L195) implements `ModelClient(..., fallback_model=...)` to fall back if the primary model exhausts backoff retries and then prefer the fallback model for the rest of the run (`_on_fallback`, line 191).
- **Wired in CLI and API engine:** [`agent/core/cli.py:824`](../agent/core/cli.py#L824) and [`agent/core/api_engine.py:322`](../agent/core/api_engine.py#L322) pass `fallback_model=get_fallback_model()` into `ModelClient(...)`.

### Exit Codes (`agent/core/constants.py` & `agent/core/cli.py`)
| Code | `core/constants.py` | `core/cli.py` Alias | Meaning |
| :---: | :--- | :--- | :--- |
| `0` | `EXIT_OK` | `EXIT_SUCCESS` | Clean completion (`finish` or `--plan-only`). |
| `1` | `EXIT_ERROR` | `EXIT_ERROR` | Invalid arguments/flags, invalid pipeline, missing config/API key, or fatal error. |
| `2` | `EXIT_FAILSAFE` | `EXIT_FAILSAFE` | Mouse-corner failsafe `(0, 0)` triggered. |
| `3` | `EXIT_KILL` | `EXIT_KILL` | Emergency kill hotkey (`Ctrl+Alt+K`). |
| `4` | `EXIT_MAX_STEPS` | `EXIT_MAX_STEPS` | Step cap (`--max-steps`, default `80`) exceeded. |
| `5` | `EXIT_MODEL_FAILURE` | `EXIT_HUMAN_TIMEOUT` | Unrecoverable model failure after retries/escalation, or human gate timeout/EOF. |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | `EXIT_NO_INTERACTIVE_DESKTOP` | Real desktop mode, `--calibrate`, or browser/Antigravity/`killtest` self-test refused outside an interactive `Default` desktop. |
| `7` | `EXIT_KILLTEST_TIMEOUT` | `EXIT_KILLTEST_TIMEOUT` | `--selftest killtest` timed out without observing kill hotkey or corner failsafe. |
| `8` | `EXIT_STUCK` | — | Progress guard halted a run that kept idling, failing, or stalling. |
| `9` | `EXIT_BUDGET` | — | A model-usage cap (`--max-tokens`, `--max-calls`, or daily limits) was reached. |
