# Hush Architecture Map

This document provides a comprehensive map of the Hush orchestrator codebase: modules, tools exposed to Google Gemma 4, and where each safety gate is implemented.

---

## 1. Module Inventory

```
agent/
├── orchestrator.py           # Top-level CLI entry point
├── compare_runs.py           # Evaluates token spend, run times, and tool statistics across runs
├── export_replay.py          # Validates SHA-256 audit logs and exports replay.json
├── core/
│   ├── __init__.py           # Core package exports
│   ├── constants.py          # Constants, exit codes, binary allowlist, model configurations
│   ├── types.py              # Data classes, RunState, RunContext, Protocol interfaces
│   ├── cli.py                # Command-line argument parser and run environment bootstrap
│   ├── loop.py               # Main orchestrator loop, vision ingestion, tool invocation
│   ├── model_client.py       # Google GenAI Gemma 4 API client with retry backoff & token tracking
│   ├── openai_client.py      # OpenAI ChatCompletions provider client (--provider openai) with tool translation & validation
│   ├── retry.py              # Exponential backoff with jitter and non-retryable error detection
│   ├── prompts.py            # System prompts for Gemma 4 (rules, capabilities, tool instructions)
│   ├── tool_schema.py        # GenAI Tool and FunctionDeclaration schemas (22/23 tools)
│   ├── tool_registry.py      # Dispatches model function calls to python implementations
│   ├── desktop_tools.py      # Real desktop implementation (PyAutoGUI, PyGetWindow, pyperclip)
│   ├── shell_tool.py         # Subprocess runner confined to project_dir with allowlist checks
│   ├── command_safety.py     # Command parsing, binary allowlisting, filesystem path validation
│   ├── killswitch.py         # Windows GetAsyncKeyState 20 Hz Ctrl+Alt+K hook & mouse failsafe
│   ├── loopbreaker.py        # Perceptual difference hashing (dhash) screen loop detection
│   ├── notify.py             # Human escalation gate via interactive console and ntfy.sh push
│   ├── audit.py              # SHA-256 hash-chained JSONL audit logger and secret scrubber
│   ├── checkpoint.py         # Atomic run state persistence and recovery (--resume)
│   ├── limits.py             # Interruptible countdown loop for API rate limits and quotas
│   ├── accounts.py           # Multi-profile Chrome browser switcher (bounded to 2 switches)
│   ├── artifacts.py          # Disk-based clipboard artifact storage preventing token truncation
│   ├── graph_tools.py        # Graphify CLI wrappers (AST building, query, and stall detection)
│   ├── vision.py             # Screenshot resizing (1280px width) and PNG base64 encoding
│   └── demo/                 # Deterministic offline execution mode
│       ├── world.py          # Simulated desktop environment implementing Desktop protocol
│       ├── screens.py        # Synthetic 1280x720 PNG screen renderer
│       └── project_files.py  # Mock project directory and file mutations
```

---

## 2. Tools Exposed to Gemma 4

Gemma 4 (`gemma-4-26b-a4b-it`) interacts strictly through function calling. The orchestrator declares 22 base tools (23 when Chrome account switching is enabled).

| Tool Name | Parameters | Purpose | Handled By |
| :--- | :--- | :--- | :--- |
| **`open_app`** | `name: string` | Open desktop app via Start menu search | `core/desktop_tools.py:open_app` |
| **`open_url`** | `url: string` | Open URL in default browser | `core/desktop_tools.py:open_url` |
| **`focus_window`**| `title_contains: string` | Bring window to front by title substring | `core/desktop_tools.py:focus_window` |
| **`paste_text`** | `text: string, press_enter: bool` | Paste text into focused window via clipboard | `core/desktop_tools.py:paste_text` |
| **`press_keys`** | `keys: string` | Press hotkey chord or key combination | `core/desktop_tools.py:press_keys` |
| **`click`** | `x: int, y: int` | Click desktop coordinates (scaled from 1280px) | `core/desktop_tools.py:click` |
| **`scroll`** | `amount: int` | Scroll mouse wheel (negative = down) | `core/desktop_tools.py:scroll` |
| **`screenshot`** | *(none)* | Explicitly capture display state | Handled directly by `core/loop.py` |
| **`read_clipboard`**| *(none)* | Read text from system clipboard | `core/desktop_tools.py:read_clipboard` |
| **`wait`** | `seconds: int` | Pause execution for N seconds | `core/desktop_tools.py:wait` |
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
| **`switch_account`**| `app: string` | Rotate Chrome profile (optional opt-in tool) | `core/accounts.py:switch` |

---

## 3. Safety Gate Architecture (13 Gates)

Every safety boundary is implemented at specific code locations with deterministic enforcement:

| Gate # | Safety Gate | Enforcing File & Location | Enforcement Mechanism |
| :---: | :--- | :--- | :--- |
| **1** | **Command Allowlist** | [`agent/core/command_safety.py:35-79, 182-272`](../agent/core/command_safety.py#L35-L79) | `ALLOWED_COMMANDS = {"git", "npm", "node", "python", "pip", "dir", "type", "echo", "mkdir", "cd"}`. Strict denial of operators (`&&`, `;`, `\|`, `>`, `<`) and unsafe subcommands/flags. |
| **2** | **Filesystem Confinement** | [`agent/core/command_safety.py:81-87, 273-372`](../agent/core/command_safety.py#L273-L372) | Resolves paths via `os.path.realpath` and checks against `os.path.commonpath([resolved, project_real])`. Traversal (`..`), drive escapes, ADS colons, and UNC shares (`\\`) blocked. |
| **3** | **Hard Step Ceiling** | [`agent/core/constants.py:19`](../agent/core/constants.py#L19), [`agent/core/loop.py:111, 449-451`](../agent/core/loop.py#L111) | `MAX_STEPS_DEFAULT = 80`. When loop steps exhaust `ctx.max_steps`, execution logs `max_steps` to audit and exits with code 4 (`EXIT_MAX_STEPS`). |
| **4** | **Global Kill Hotkey** | [`agent/core/killswitch.py:49-141`](../agent/core/killswitch.py#L49-L141) | Daemon thread polls Windows `GetAsyncKeyState` for `Ctrl + Alt + K` at 20 Hz. Sets `kill.is_set()` and terminates loop with exit code 3 (`EXIT_KILL`). |
| **5** | **Mouse-Corner Failsafe** | [`agent/core/desktop_tools.py:47`](../agent/core/desktop_tools.py#L47), [`agent/core/loop.py:271-277, 402-408`](../agent/core/loop.py#L271-L277) | `pyautogui.FAILSAFE = True`. Moving physical pointer to `(0, 0)` raises `FailSafeException`. Intercepted by `is_failsafe()`, logs `failsafe_abort`, exits with code 2 (`EXIT_FAILSAFE`). |
| **6** | **Perceptual Loop Breaker** | [`agent/core/loopbreaker.py:8-10, 54-125`](../agent/core/loopbreaker.py#L54-L125) | Computes 64-bit difference hash (`dhash`) on screenshots. Trips if Hamming distance `<= 4` (`DEFAULT_MAX_DISTANCE = 4`) across 3 consecutive interactive actions or 15 wait actions, or detects 2-step alternating cycles via `deque(maxlen=6)` (plus repeating non-screenshot tool sequences in [`agent/core/loop.py:320-367`](../agent/core/loop.py#L320-L367)). |
| **7** | **Cryptographic Audit Log** | [`agent/core/audit.py:149-217`](../agent/core/audit.py#L149-L217), [`L220-266`](../agent/core/audit.py#L220-L266) | Appends JSONL events with SHA-256 hash pointer linking to the previous entry (`prev`) and optional session-seeded genesis (`compute_genesis_hash`). Verified via `verify_chain()`. |
| **8** | **Automated Secret Redaction** | [`agent/core/audit.py:22-33, 69-78`](../agent/core/audit.py#L22-L78), [`agent/core/notify.py:65-67`](../agent/core/notify.py#L65-L67), [`agent/server/runner.py:49-68`](../agent/server/runner.py#L49-L68) | `redact()` strips `AIza...`, `AQ.<20+ chars>`, `sk-proj-` / `sk[-_]...`, `[rp]k[-_](live\|test)...`, JWTs (`eyJ...`), `gh[pousr]_...` / `github_pat_...`, and `Bearer`/`bearer` tokens (200-char limit, without false positives on `"task"`) from audit logs and `ntfy.sh` push alerts; `runner.redact_text()` scrubs console, status/`idea`, question, and `/api/doctor` HTTP outputs (direct `print()` in [`notify.py:95`](../agent/core/notify.py#L95) emits raw text outside `runner.py`). |
| **9** | **Atomic Checkpoints & Resume** | [`agent/core/checkpoint.py:52-95`](../agent/core/checkpoint.py#L52-L95) | Writes checkpoint state atomically to `.tmp` file before replacing `checkpoint.json`. Resumes state with `python orchestrator.py --resume [ID|latest]`. |
| **10** | **Simulated Demo World** | [`agent/core/demo/world.py`](../agent/core/demo/world.py) | Offline mock desktop engine producing synthetic 1280x720 screenshots and deterministic tool responses without physical mouse/keyboard input (requires `GEMINI_API_KEY` or `OPENAI_API_KEY` for model inference). |
| **11** | **Graph Stall Detection** | [`agent/core/graph_tools.py:68-93`](../agent/core/graph_tools.py#L68-L93) | Checks SHA-256 digest of `GRAPH_REPORT.md` across consecutive build cycles. If identical across 2 rounds, invokes `notify_human` to break code generation loop. *(Implemented, unit-tested, not verified on real runs)* |
| **12** | **Service Limit Cooldown** | [`agent/core/limits.py:8-46`](../agent/core/limits.py#L8-L46) | Halts model turn and counts down specified minutes, polling the kill switch every 1 second (`DEFAULT_CHUNK_SECONDS = 1`) to allow responsive operator abortion. |
| **13** | **Multi-Profile Account Switch** | [`agent/core/accounts.py:13-142`](../agent/core/accounts.py#L13-L142) | Enforces hard constraints on browser profile rotation: max 2 switches per run (`MAX_SWITCHES = 2`), 120-second cooldown timer (`COOLDOWN_SECONDS = 120.0`), mandatory consent token, clipboard clearing on switch, and strict prohibition on Antigravity. |

---

## 4. Editable Pipeline, Control Panel Server, Fallback Model & Exit Codes

### Custom Stage Pipeline (`--pipeline` & `agent/core/pipeline.py`)
- [`agent/core/pipeline.py`](../agent/core/pipeline.py) manages an editable JSON workflow persisted at `agent/config/pipeline.json` (`PIPELINE_PATH`).
- `DEFAULT_PIPELINE` and [`agent/config/pipeline.json`](../agent/config/pipeline.json) mirror `SYSTEM_PLAYBOOK` with 5 stages (`research_prompt`, `deep_research`, `build_spec`, `build`, `graph_review`) where `deep_research` runs before `build_spec`, and `max_build_rounds = 3`.
- `validate_pipeline()` enforces `1 <= len(stages) <= 20` (`MAX_STAGES`), `1 <= max_build_rounds <= 10` (`MAX_ROUNDS_CAP`), allowed `agent` values (`"claude"`, `"gemini"`, `"antigravity"`, `"graphify"`, `"hush"`), instruction length `<= 4000` (`MAX_TEXT`), unique stage IDs, at least one enabled stage, and artifact producer/consumer order via `_validate_stage_dependencies()` (raising `PipelineValidationError` if an enabled stage reads an artifact not produced by an earlier enabled stage).
- `build_playbook()` compiles enabled stages in order into a numbered prompt and **always appends `_SAFETY_TAIL` verbatim** so human-escalation and safety rules cannot be disabled or overwritten by user edits.
- CLI usage (`--pipeline [PATH]`): passes the saved `agent/config/pipeline.json` (when omitted value defaults to `"default"`) or a custom JSON file path into `build_first_message(..., playbook=playbook)` and `--resume` prompts (`agent/core/cli.py:177-193, 213-216, 240`).

### Local Control Panel Server (`agent/server/`) & Static Demo Mode (`src/app/`)
- [`agent/server/app.py`](../agent/server/app.py): FastAPI application bound strictly to `127.0.0.1` (default port `8765`, configurable via `HUSH_PORT`).
  - `local_only` HTTP middleware rejects non-local `Host` and `Origin` headers (`127.0.0.1`, `localhost`, `::1`) with HTTP `403` to block DNS rebinding and CSRF.
  - Exposes `/api/status`, `/api/settings` (includes `max_steps_limit: MAX_STEPS_LIMIT` = `200`, validated on `PUT /api/settings` and read dynamically by [`src/app/SettingsView.tsx`](../src/app/SettingsView.tsx)), `/api/secrets` (kept in server memory only, never persisted to disk or returned in plaintext), `/api/pipeline`, `/api/pipeline/preview`, `/api/runs`, `/api/runs/stop`, `/api/runs/answer`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/verify`, and `/api/doctor`. When `dist/` is built, serves `dist/app.html` at `/`.
- [`agent/server/runner.py`](../agent/server/runner.py): `RunManager` supervises at most one `orchestrator.py` subprocess, enforces `MIN_STEPS_LIMIT = 5` and `MAX_STEPS_LIMIT = 200` via `validate_settings()`, whitelists settings via `clean_settings()`, validates `run_id` against `^[0-9]{8}-[0-9]{6}$`, scrubs active secrets and token patterns from console output, status/`idea`, pending question, and `/api/doctor` HTTP outputs via `redact_text()` (while direct `print()` in `core/notify.py:95` emits raw text when run outside `runner.py`), detects `notify_human` gate events to relay answers to subprocess `stdin`, and maps exit codes to status phases.
- **Simulated Hosted/In-Browser Backend (`src/app/mock.ts`)**: When `app.html` is hosted statically (e.g. GitHub Pages) or opened with `?demo=1` without the local FastAPI server, [`src/app/main.tsx`](../src/app/main.tsx) installs [`src/app/mock.ts`](../src/app/mock.ts). That in-browser/hosted demo backend is **entirely simulated** (scripted timeline, simulated doctor output, no real subprocess or desktop execution).

### Fallback Model Configuration (`FALLBACK_MODEL`)
- [`agent/core/constants.py:16`](../agent/core/constants.py#L16) defines `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-31b-it")`.
- [`agent/core/model_client.py:75, 148-156`](../agent/core/model_client.py#L148-L156) implements `ModelClient(..., fallback_model=...)` to fall back if the primary model exhausts backoff retries (unit-tested in [`agent/tests/test_reliability.py`](../agent/tests/test_reliability.py)).
- **Not wired in CLI:** [`agent/core/cli.py:352`](../agent/core/cli.py#L352) instantiates `ModelClient(model_name, tools, audit=audit)` without passing `fallback_model=FALLBACK_MODEL`, so CLI runs do not automatically switch to `GEMMA_FALLBACK_MODEL`.

### Exit Codes (`agent/core/constants.py` & `agent/core/cli.py`)
| Code | `core/constants.py` | `core/cli.py` Alias | Meaning |
| :---: | :--- | :--- | :--- |
| `0` | `EXIT_OK` | `EXIT_SUCCESS` | Clean completion (`finish` or `--plan-only`). |
| `1` | `EXIT_ERROR` | `EXIT_ERROR` | Invalid arguments, missing config/API key, or fatal error. |
| `2` | `EXIT_FAILSAFE` | `EXIT_FAILSAFE` | Mouse-corner failsafe `(0, 0)` triggered. |
| `3` | `EXIT_KILL` | `EXIT_KILL` | Emergency kill hotkey (`Ctrl+Alt+K`). |
| `4` | `EXIT_MAX_STEPS` | `EXIT_MAX_STEPS` | Step cap (`--max-steps`, default `80`) exceeded. |
| `5` | `EXIT_MODEL_FAILURE` | `EXIT_HUMAN_TIMEOUT` | Unrecoverable model failure after retries/escalation. |
