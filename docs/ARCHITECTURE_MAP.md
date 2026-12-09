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
│   └── runner.py             # Single-run subprocess supervisor, settings bounds & secret redaction
└── core/
    ├── __init__.py           # Core package exports
    ├── accounts.py           # Multi-profile Chrome browser switcher (bounded to 2 switches; demo/plan-only)
    ├── antigravity_driver.py # Antigravity desktop driver, verified focus, & --calibrate routine
    ├── artifacts.py          # Disk-based clipboard artifact storage & workspace project snapshot
    ├── audit.py              # SHA-256 hash-chained JSONL audit logger, genesis_seed (I-013), & secret scrubber
    ├── browser_driver.py     # Dedicated Chrome CDP + Playwright driver for Claude/Gemini & --doctor-ui
    ├── checkpoint.py         # Atomic run state persistence and recovery (--resume)
    ├── cli.py                # Command-line argument parser, conflict checks, & execution bootstrap
    ├── command_safety.py     # Command parsing, binary allowlisting, filesystem path validation
    ├── constants.py          # Constants, exit codes, model defaults, screenshot & step configurations
    ├── desktop_tools.py      # Real desktop implementation (PyAutoGUI, PyGetWindow, pyperclip, click_physical)
    ├── doctor.py             # 14-point Windows environment diagnostic runner (--doctor)
    ├── dpi.py                # Windows per-monitor DPI awareness & screenshot-to-screen coordinate math
    ├── graph_tools.py        # Graphify CLI wrappers (AST building, query, and stall detection)
    ├── killswitch.py         # Windows GetAsyncKeyState 20 Hz Ctrl+Alt+K hook, failsafe & interruptible_sleep
    ├── limits.py             # Interruptible countdown loop for API rate limits and quotas
    ├── loop.py               # Main model-tool execution loop, vision ingestion, tool & sequence loop guards
    ├── loopbreaker.py        # Perceptual difference hashing (dhash) screen loop detection
    ├── model_client.py       # Google GenAI Gemma 4 API client with retry backoff & token tracking
    ├── notify.py             # Human escalation gate via interactive console and ntfy.sh push
    ├── openai_client.py      # OpenAI ChatCompletions provider client (--provider openai) with tool translation
    ├── pipeline.py           # Editable stage pipeline, dependency validator, & playbook compiler
    ├── process_tracker.py    # Tracked PID & bottom-up child tree cleanup across exit/kill/failsafe/atexit
    ├── prompts.py            # System prompts for Gemma 4 (CLAUDE_BOOTSTRAP, SYSTEM_PLAYBOOK, escalation checks)
    ├── retry.py              # Exponential backoff with jitter and non-retryable error detection
    ├── selftest.py           # Opt-in stage-by-stage capability self-tests (--selftest)
    ├── shell_tool.py         # Subprocess runner confined to project_dir with allowlist checks
    ├── tool_registry.py      # Dispatches model function calls to Python implementations
    ├── tool_schema.py        # GenAI Tool declarations & get_tool_counts() (32 declared tools across modes)
    ├── types.py              # Data classes, RunState, RunContext, Protocol interfaces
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
| **`browser_account_switch`** (schema capacity) | **32** | 30 | 2 | Maximum declared schema; `cli.py:213-218` blocks `--account-switch` with real CDP browser runs (`EXIT_ERROR`). |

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
| **1** | **Command Allowlist** | [`agent/core/command_safety.py:35-79, 182-272`](../agent/core/command_safety.py#L35-L79) | `ALLOWED_COMMANDS = {"git", "npm", "node", "python", "pip", "dir", "type", "echo", "mkdir", "cd"}`. Strict denial of operators (`&&`, `;`, `\|`, `>`, `<`) and unsafe subcommands/flags. |
| **2** | **Filesystem Confinement** | [`agent/core/command_safety.py:81-87, 273-372`](../agent/core/command_safety.py#L273-L372) | Resolves paths via `os.path.realpath` and checks against `os.path.commonpath([resolved, project_real])`. Traversal (`..`), drive escapes, ADS colons, 8.3 names, DOS device names, and UNC shares (`\\`) blocked. |
| **3** | **Hard Step Ceiling** | [`agent/core/constants.py:19`](../agent/core/constants.py#L19), [`agent/core/loop.py:182, 509-512`](../agent/core/loop.py#L182) | `MAX_STEPS_DEFAULT = 80` (`--max-steps` must be a positive integer). When loop steps exhaust `ctx.max_steps`, execution logs `max_steps` to audit and exits with code 4 (`EXIT_MAX_STEPS`). |
| **4** | **Global Kill Hotkey** | [`agent/core/killswitch.py:124-216`](../agent/core/killswitch.py#L124-L216), [`agent/core/process_tracker.py:373-389`](../agent/core/process_tracker.py#L373-L389) | Daemon thread polls Windows `GetAsyncKeyState` for `Ctrl + Alt + K` at 20 Hz (subject to UIPI/UAC/lock screen boundaries). Triggers `ProcessTracker` cleanup callbacks and exits loop with code 3 (`EXIT_KILL`). |
| **5** | **Mouse-Corner Failsafe** | [`agent/core/desktop_tools.py:53`](../agent/core/desktop_tools.py#L53), [`agent/core/loop.py:332-338, 463-469`](../agent/core/loop.py#L332-L338), [`agent/core/killswitch.py:64-121`](../agent/core/killswitch.py#L64-L121) | `pyautogui.FAILSAFE = True`. Moving pointer to `(0, 0)` raises `FailSafeException` during desktop actions, screenshots, and `interruptible_sleep` wait loops. Intercepted by `is_failsafe()`, logs `failsafe_abort`, exits with code 2 (`EXIT_FAILSAFE`). |
| **6** | **Perceptual Loop Breaker** | [`agent/core/loopbreaker.py:8-10, 54-125`](../agent/core/loopbreaker.py#L54-L125) | Computes 64-bit difference hash (`dhash`) on screenshots. Trips if Hamming distance `<= 4` (`DEFAULT_MAX_DISTANCE = 4`) across 3 consecutive interactive actions or 15 wait actions, or detects 2-step alternating cycles via `deque(maxlen=6)` (plus repeating non-screenshot tool sequences in [`agent/core/loop.py:400-428`](../agent/core/loop.py#L400-L428)). |
| **7** | **Cryptographic Audit Log** | [`agent/core/audit.py:18-34, 165-248`](../agent/core/audit.py#L165-L248), [`L251-311`](../agent/core/audit.py#L251-L311) | Appends JSONL events with SHA-256 hash pointer (`prev`) and per-session `genesis_seed` (`I-013`, persisted to `audit.seed`, `cli.py:331-338`). Verified via `verify_chain()`. |
| **8** | **Automated Secret Redaction** | [`agent/core/audit.py:36-47, 85-94`](../agent/core/audit.py#L36-L94), [`agent/core/notify.py:65-67`](../agent/core/notify.py#L65-L67), [`agent/core/tool_registry.py:118-121`](../agent/core/tool_registry.py#L118-L121), [`agent/server/runner.py:49-68`](../agent/server/runner.py#L49-L68) | `redact()` strips `AIza...`, `AQ.<20+ chars>`, `sk-proj-` / `sk[-_]...`, `[rp]k[-_](live\|test)...`, JWTs (`eyJ...`), `gh[pousr]_...` / `github_pat_...`, and `Bearer`/`bearer` tokens from audit logs, `browser_get_reply` previews, `selftest` output, and `ntfy.sh` pushes; `runner.redact_text()` scrubs console, status/`idea`, question, and `/api/doctor` HTTP outputs (`notify.py:95` stdout prints raw when outside `runner.py`). |
| **9** | **Atomic Checkpoints & Resume** | [`agent/core/checkpoint.py:52-95`](../agent/core/checkpoint.py#L52-L95) | Writes checkpoint state atomically to `.tmp` file before replacing `checkpoint.json`. Resumes state with `python orchestrator.py --resume [ID|latest]`. |
| **10** | **Simulated Demo World** | [`agent/core/demo/world.py`](../agent/core/demo/world.py) | Offline mock desktop engine producing synthetic 1280x720 screenshots and deterministic tool responses without physical mouse/keyboard input (requires `GEMINI_API_KEY` or `OPENAI_API_KEY` for model inference). |
| **11** | **Graph Stall Detection** | [`agent/core/graph_tools.py:68-93`](../agent/core/graph_tools.py#L68-L93) | Checks SHA-256 digest of `GRAPH_REPORT.md` across consecutive build cycles. If identical across 2 rounds, invokes `notify_human` to break code generation loop. *(Implemented, unit-tested, not verified on real runs)* |
| **12** | **Service Limit Cooldown** | [`agent/core/limits.py:7-46`](../agent/core/limits.py#L7-L46) | Halts model turn and counts down specified minutes, polling the kill switch every 1 second (`DEFAULT_CHUNK_SECONDS = 1`) to allow responsive operator abortion. |
| **13** | **Multi-Profile Account Switch** | [`agent/core/accounts.py:13-142`](../agent/core/accounts.py#L13-L142), [`agent/core/cli.py:213-218`](../agent/core/cli.py#L213-L218) | Enforces max 2 switches per run (`MAX_SWITCHES = 2`), 120s cooldown (`COOLDOWN_SECONDS = 120.0`), mandatory consent token, clipboard clearing on switch, and strict prohibition on Antigravity; blocked by `cli.py` on real CDP browser workflows (`--demo` or `--plan-only` only). |

---

## 4. Editable Pipeline, Drivers, Process Tracking, Control Panel & Exit Codes

### Custom Stage Pipeline (`--pipeline` & `agent/core/pipeline.py`)
- [`agent/config/pipeline.default.json`](../agent/config/pipeline.default.json) is the tracked, read-only default 5-stage pipeline (`research_prompt`, `deep_research`, `build_spec`, `build`, `graph_review`; `save_pipeline()` refuses to overwrite it). User edits from the Control Panel persist to the gitignored `agent/config/pipeline.json` (`PIPELINE_PATH`).
- `load_pipeline()` checks explicit path → `pipeline.json` → `pipeline.default.json` → in-memory `DEFAULT_PIPELINE`.
- Each stage supports `instructions` (real browser/Antigravity workflow using `browser_*`, `antigravity_*`, `snapshot_project`) and `demo_instructions` (for `--demo` / `--plan-only`, selected via `build_playbook(pipe, mode=mode)`).
- `validate_pipeline()` enforces `1 <= len(stages) <= 20` (`MAX_STAGES`), `1 <= max_build_rounds <= 10` (`MAX_ROUNDS_CAP`, default `3`), allowed `agent` values (`"claude"`, `"gemini"`, `"antigravity"`, `"graphify"`, `"hush"`), instruction length `<= 4000` (`MAX_TEXT`), unique stage IDs, at least one enabled stage, and artifact producer/consumer order via `_validate_stage_dependencies()` (checking `save_artifact`, `paste_artifact`, `load_artifact`, `browser_get_reply`, `browser_send_artifact`, `antigravity_send_artifact`, plus explicit `reads`/`writes` declarations; `claude_bootstrap` is seeded at startup).
- `build_playbook()` compiles enabled stages in order and **always appends `_SAFETY_TAIL` verbatim** (human escalation, `report_limit`, `finish`).
- Real runs (`real_workflow = mode == "real" and not plan_only`) automatically select `--pipeline default` unless an explicit `--pipeline` path is supplied (`agent/core/cli.py:263-274`).

### Real-Workflow Drivers, Process Lifecycle & DPI (`agent/core/`)
- **Browser Driver ([`agent/core/browser_driver.py`](../agent/core/browser_driver.py))**: Launches dedicated Chrome on `127.0.0.1:9222` (`%LOCALAPPDATA%\Hush\chrome-profile`, `--hide-crash-restore-bubble`), reuses tabs by origin/path (`_url_matches_target`), checks login indicators and cross-origin auth redirects (`_is_logged_out`), resolves unique visible selectors (`_resolve_target`) with single-screenshot retry before failing closed (`_locate_target_with_retry`), supports Gemini Deep Research mode selection (direct or two-step dropdown) and confirmation hold, and tracks generation stability via `wait_done` (`2400s` default timeout in Deep Research, `600s` otherwise). `tool_registry.py:115-122` enforces code-level `notify_human` escalation when Claude replies start with `NEEDS_HUMAN`.
- **Antigravity Driver ([`agent/core/antigravity_driver.py`](../agent/core/antigravity_driver.py))**: Opens `project_dir` (`-n`), verifies focused window title (`_is_target_window_focused`) with single-screenshot retry before failing closed, sends hotkey (`ctrl+l` default) and clicks raw calibrated pixels (`click_physical`) only when `calibrated: true`, and polls file mtimes in `wait_completion()` with `check_failsafe()` and `interruptible_sleep()`.
- **Tracked Process Cleanup ([`agent/core/process_tracker.py`](../agent/core/process_tracker.py))**: `ProcessTracker` tracks only PIDs explicitly launched/registered by Hush and performs bottom-up child tree cleanup (`SIGTERM`/Win32 `TerminateProcess` -> grace wait -> `SIGKILL`/forced terminate) on normal exit, exceptions, `FailSafeException`, `KillSwitch` trigger, and `atexit` — never scanning or killing untracked processes such as a user's personal Chrome.
- **DPI Awareness ([`agent/core/dpi.py`](../agent/core/dpi.py))**: `make_dpi_aware()` enables Windows per-monitor DPI awareness (`SetProcessDpiAwareness(2)` fallback `SetProcessDPIAware()`); `screenshot_to_screen()` maps downscaled `1280px` screenshot coordinates to physical display pixels.
- **Self-Test ([`agent/core/selftest.py`](../agent/core/selftest.py))**: Opt-in `--selftest [basic|model|chrome|claude|gemini|antigravity|all]` checks each subsystem, supports `KillSwitch` (`EXIT_KILL = 3`) and `FailSafeException` (`EXIT_FAILSAFE = 2`) cancellation inside `run_selftest(..., kill=...)`, and writes `verification/selftest_{stamp}.json`. Diagnostic flags (`--doctor`, `--doctor-ui`, `--calibrate`, `--selftest`) are mutually exclusive and cannot combine with `--demo`, `--resume`, `--plan-only`, or `--account-switch` (`cli.py:176-203`).

### Local Control Panel Server (`agent/server/`) & Static Demo Mode (`src/app/`)
- [`agent/server/app.py`](../agent/server/app.py): FastAPI application bound strictly to `127.0.0.1` (default port `8765`, configurable via `HUSH_PORT`).
  - `local_only` HTTP middleware rejects non-local `Host` and `Origin` headers (`127.0.0.1`, `localhost`, `::1`) with HTTP `403` to block DNS rebinding and CSRF.
  - Exposes `/api/status`, `/api/settings` (includes `max_steps_limit: MAX_STEPS_LIMIT` = `200`, validated on `PUT /api/settings` and read dynamically by [`src/app/SettingsView.tsx`](../src/app/SettingsView.tsx)), `/api/secrets` (kept in server memory only, never persisted to disk or returned in plaintext), `/api/pipeline`, `/api/pipeline/preview`, `/api/runs`, `/api/runs/stop`, `/api/runs/answer`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/verify`, and `/api/doctor`. When `dist/` is built, serves `dist/app.html` at `/`.
- [`agent/server/runner.py`](../agent/server/runner.py): `RunManager` supervises at most one `orchestrator.py` subprocess, enforces `MIN_STEPS_LIMIT = 5` and `MAX_STEPS_LIMIT = 200` via `validate_settings()`, whitelists settings via `clean_settings()`, validates `run_id` against `^[0-9]{8}-[0-9]{6}$`, scrubs active secrets and token patterns from console output, status/`idea`, pending question, and `/api/doctor` HTTP outputs via `redact_text()` (while direct `print()` in `core/notify.py:95` emits raw text when run outside `runner.py`), detects `notify_human` gate events to relay answers to subprocess `stdin`, and maps exit codes to status phases.
- **Simulated Hosted/In-Browser Backend (`src/app/mock.ts`)**: When `app.html` is hosted statically (e.g. GitHub Pages) or opened with `?demo=1` without the local FastAPI server, [`src/app/main.tsx`](../src/app/main.tsx) installs [`src/app/mock.ts`](../src/app/mock.ts). That in-browser/hosted demo backend is **entirely simulated** (scripted timeline, simulated doctor output, no real subprocess or desktop execution).

### Fallback Model Configuration (`GEMMA_FALLBACK_MODEL`) & Quota Pacing
- [`agent/core/constants.py:22`](../agent/core/constants.py#L22) defines `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-31b-it")`.
- [`agent/core/cli.py:565-575`](../agent/core/cli.py#L565-L575) forwards explicit `GEMMA_FALLBACK_MODEL` (when set and distinct from primary) into `ModelClient(..., fallback_model=...)`, which switches **once** on primary quota/failure (`model_fallback`), paces all model calls via `HUSH_MODEL_MIN_INTERVAL` (default `4.0s`), caps `503` retries at `3` attempts, waits at most once (`<= 60s`) on explicit `429` retry delays, and raises `ModelQuotaExhausted` -> `EXIT_QUOTA = 8` when quota is exhausted.

### Exit Codes (`agent/core/constants.py` & `agent/core/cli.py`)
| Code | `core/constants.py` | `core/cli.py` Alias | Meaning |
| :---: | :--- | :--- | :--- |
| `0` | `EXIT_OK` | `EXIT_SUCCESS` | Clean completion (`finish` or `--plan-only`). |
| `1` | `EXIT_ERROR` | `EXIT_ERROR` | Invalid arguments/flags, invalid pipeline, missing config/API key, or fatal error. |
| `2` | `EXIT_FAILSAFE` | `EXIT_FAILSAFE` | Mouse-corner failsafe `(0, 0)` triggered. |
| `3` | `EXIT_KILL` | `EXIT_KILL` | Emergency kill hotkey (`Ctrl+Alt+K`). |
| `4` | `EXIT_MAX_STEPS` | `EXIT_MAX_STEPS` | Step cap (`--max-steps`, default `80`) exceeded. |
| `5` | `EXIT_MODEL_FAILURE` | `EXIT_HUMAN_TIMEOUT` | Unrecoverable model failure after retries/escalation. |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | `EXIT_NO_INTERACTIVE_DESKTOP` | Non-interactive desktop guard blocked real/diagnostic execution. |
| `7` | `EXIT_KILLTEST_TIMEOUT` | `EXIT_KILLTEST_TIMEOUT` | `--selftest killtest` timed out without kill or failsafe. |
| `8` | `EXIT_QUOTA` | `EXIT_QUOTA` | Clean stop after `429 RESOURCE_EXHAUSTED` quota exhaustion. |
