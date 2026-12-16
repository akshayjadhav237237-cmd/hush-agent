# Real run on Windows: step by step

> [!WARNING]
> **Read Before Running:**
> 1. **No human-run evidence yet:** The real browser-driven workflow is verified only via unit tests, synthetic inputs, and offline mocks. End-to-end physical execution on a live Windows desktop has **not** been human-verified yet.
> 2. **First run must be supervised:** Stay at the keyboard, keep your hands off the mouse and keyboard while Hush is driving the browser or IDE, and monitor escalations (`notify_human`).
> 3. **Use a test account:** Sign in to Claude and Gemini in the dedicated Chrome profile using dedicated test accounts rather than primary accounts.
> 4. **Terms of Service risk:** Automating consumer web interfaces (Claude, Gemini) can break their terms of service and risk account restrictions or bans. Use at your own risk.

Hush drives Claude and Gemini through a dedicated Chrome window (Playwright over CDP, `agent/core/browser_driver.py`) and Antigravity through the desktop (`agent/core/antigravity_driver.py`). Test one piece at a time with `--selftest`, then run a supervised build.

---

## 0. One-time setup

1. **Prerequisites:** Windows 10/11, Python 3.10+, Google Chrome, Antigravity IDE, and Node.js (only needed if you build/run the web UI).
2. **Install Python dependencies:**
   ```powershell
   cd agent
   pip install -r requirements.txt
   ```
   `python -m playwright install chromium` is **not** required — Hush connects to your installed Google Chrome via CDP on `127.0.0.1:9222` using an isolated profile (`%LOCALAPPDATA%\Hush\chrome-profile`).
3. **Install Graphify (code memory):**
   ```powershell
   uv tool install graphifyy
   ```
4. **Set API key (and optional model/provider overrides):** Get a Gemini API key at `https://aistudio.google.com` and set it (or set `OPENAI_API_KEY` if using `--provider openai`):
   ```powershell
   set GEMINI_API_KEY=your_key
   ```
   Defaults are now **`gemma` / `gemini-3.5-flash-lite`** (`FALLBACK_MODEL`: `gemma-4-26b-a4b-it`; the runs recorded below used the earlier Gemma default unless noted; OpenAI default: `gpt-4o`). You can override provider/model at runtime without editing code using CLI flags (`--provider gemma|openai`, `--model MODEL_NAME`, including `python orchestrator.py --doctor --model <name>`) or environment variables:
   - `GEMMA_MODEL` (active Gemma/Gemini model override; e.g., `set GEMMA_MODEL=gemini-3.5-flash-lite`)
   - `GEMMA_FALLBACK_MODEL` (fallback model checked in `--selftest model`)
   - `OPENAI_MODEL` (active OpenAI model when `--provider openai` is selected)
   - `HUSH_PROVIDER` (`gemma` or `openai`; overridden by `--provider`)
   - `HUSH_MODEL` (generic provider-agnostic model fallback when provider-specific env var is unset)
5. **Display scaling (recommended 100%):** Hush enables per-monitor DPI awareness (`core/dpi.py:make_dpi_aware()`) and scales screenshot-space coordinates (`screenshot_to_screen()`), while `--calibrate` records raw screen pixels (`click_physical()`). Setting Windows display scaling to **100%** (Settings → System → Display) is still recommended on your first supervised run to minimize coordinate surprises.

---

## 1. Self-test, one stage at a time

Run these opt-in checks in order from the `agent/` folder. Each prints `PASS` / `FAIL` / `SKIP` with a fix hint; CLI `--calibrate` and `--selftest` activate `KillSwitch` before dispatch, pass `kill` through to `run_calibration()` / `run_selftest()`, stop `KillSwitch` in `finally`, exit cleanly without tracebacks on `KillSwitch` (`EXIT_KILL = 3`) or `FailSafeException` (`EXIT_FAILSAFE = 2`), and `--selftest` writes JSON output to `verification/selftest_{stamp}.json` (note: diagnostic flags `--selftest`, `--doctor`, `--doctor-ui`, and `--calibrate` cannot be combined with each other or with `--demo`, `--resume`, `--plan-only`, or `--account-switch`).

| Command | Checks |
|---|---|
| `python orchestrator.py --selftest basic` | Interactive desktop (`Default` + attached session), per-monitor DPI awareness & screen size check, clipboard round-trip, screenshot capture, Chrome / Antigravity / Graphify installation, `GEMINI_API_KEY` present |
| `python orchestrator.py --selftest model` | Model text reply (`DEFAULT_MODEL` / `FALLBACK_MODEL`), function calling, and image vision understanding |
| `python orchestrator.py --selftest chrome` | Dedicated Chrome launches on `127.0.0.1:9222` with `%LOCALAPPDATA%\Hush\chrome-profile` and Playwright connects over CDP |
| `python orchestrator.py --selftest claude` | Prompts you to sign in (test account), sends `PONG` prompt, and reads the reply via `selectors.json` |
| `python orchestrator.py --selftest gemini` | Same live selector & reply check for Gemini |
| `python orchestrator.py --calibrate` | Records raw physical pixel coordinates for Antigravity's `agent_input` and `editor_area` into `agent/config/calibration.json` |
| `python orchestrator.py --selftest antigravity` | Opens a temporary scratch folder in Antigravity (registered in `ProcessTracker`), submits a prompt, checks that `hello.txt` is created, and closes the tracked Antigravity window in `finally` |
| `python orchestrator.py --selftest killtest` | Passive interactive safety wait probe (requires local `Default` desktop): starts `KillSwitch`, waits up to 60s using `interruptible_sleep`/`is_killed`/`check_failsafe` with no Chrome, Antigravity, click, typing, or network calls (`EXIT_KILL=3`, `EXIT_FAILSAFE=2`, or `EXIT_KILLTEST_TIMEOUT=7`) |
| `python orchestrator.py --selftest killtest gate` | Blocks inside real `Notifier.ask_human()` via `request_escalation_approval()` on a harmless sample prompt (no Chrome/paste): verifies `Ctrl+Alt+K` (`EXIT_KILL=3`), `(0,0)` failsafe (`EXIT_FAILSAFE=2`), typed `"n"` (`0` `"gate denied correctly"`), typed `"y"` (`0` `"gate approved"`), and `HUSH_ASK_HUMAN_TIMEOUT` (`EXIT_HUMAN_TIMEOUT=5`) |
| `python orchestrator.py --selftest all` | Runs all six automated stages above in sequence (`basic` → `model` → `chrome` → `claude` → `gemini` → `antigravity`; `killtest` is manual/opt-in) |

- **First-time Chrome login (`claude` / `gemini`):** A dedicated Chrome window opens. Complete login (including any 2FA or CAPTCHA) manually using a **test account**. Cookies persist in `%LOCALAPPDATA%\Hush\chrome-profile`.
- **Stale web selectors:** If Claude or Gemini UI markup changes, run `python orchestrator.py --doctor-ui` to check every selector in `agent/config/selectors.json` as `VALID`, `IN_DOM`, or `STALE`.

---

## 2. Supervised full run

```powershell
cd agent
python orchestrator.py --doctor
python orchestrator.py "A single-page to-do app with local storage"
```

- Or start from the local Control Panel (`python -m server.app`) with **Demo mode** switched **off**.
- **Pipeline files:** Real browser runs automatically use the stage pipeline (`--pipeline default` unless you pass a custom path). The tracked default lives at `agent/config/pipeline.default.json` (read-only); user customizations from the Control Panel save to the gitignored `agent/config/pipeline.json`.
- **Account switching restriction:** `--account-switch` cannot be combined with a real CDP browser run (`cli.py` exits with code `1`). Use `--demo` or `--plan-only`, or manage the dedicated Hush Chrome profile directly.
- **Stay supervised:** Keep your hands off the mouse and keyboard while Hush is running.
- **Emergency stops (diagnostics & runs):**
  - Press **`Ctrl + Alt + K`** (global 20 Hz Win32 hotkey, active during full runs as well as `--calibrate` / `--selftest`, exit code `3` / `EXIT_KILL`; note that Windows UIPI blocks standard-privilege hotkeys when an elevated/Admin window has focus, and UAC Secure Desktop / lock screen suspend hotkey delivery).
  - Move the mouse pointer to the top-left corner **`(0, 0)`** (`pyautogui.FAILSAFE`, checked during desktop actions, diagnostics, `screenshot`, and `interruptible_sleep` wait loops, exit code `2` / `EXIT_FAILSAFE`).

### What happens during a real run (31 active schema tools)
- **Escalation gating (`enforce_escalation=True` & fail-closed human prompts):** Real workflow mode enables `enforce_escalation=True` on `DesktopTools` (`cli.py:461`) while keeping `--demo` and `--plan-only` unchanged. `BrowserDriver.send_prompt()`, `AntigravityDriver.submit_prompt()`, `paste_text`, and `paste_artifact` check `requires_human_escalation()` before acting (exempting exact `CLAUDE_BOOTSTRAP` and exact `CLAUDE_BOOTSTRAP.format(idea=...)` instantiations whose single-line `idea` itself contains no `ESCALATION_TRIGGERS`, while keeping `ESCALATION_TRIGGERS` intact); other trigger keywords prompt `Notifier.ask_human()` (`notify.py:215`), which polls `KillSwitch` (`cli.py:425`) and `check_failsafe()` in `<= 1.0s` chunks, enforces a timeout (`DEFAULT_ASK_HUMAN_TIMEOUT_SECONDS = 600.0` / `HUSH_ASK_HUMAN_TIMEOUT`), drains stale timed-out replies before the next read, and fails closed (`DENIED:`/`ABORTED:`) on timeout, `EOFError`/`OSError`/`RuntimeError`, or missing/closed `stdin`. Every non-approval `ask_human()` caller routes `DENIED:`/`ABORTED:` through `raise_if_denied_or_aborted()`/`is_denied_or_aborted()` (`notify.py:29-48`) to halt cleanly (`EXIT_KILL = 3` or `EXIT_HUMAN_TIMEOUT = 5`, closing browser and Antigravity drivers in `finally`) without exposing `DENIED:`/`ABORTED:` to the LLM; `RunManager._pending_question()` (`runner.py:394`) scans backward past later audit events so Control Panel `/api/runs/answer` resolves open gates reliably (verified via mocked tests plus one real subprocess/pipe panel test with no browser/desktop; no human-run evidence yet).
1. **Claude (`research_prompt`)**: `cli.py` seeds `claude_bootstrap`; Gemma sends it via `browser_send_artifact`, waits via `browser_wait_done`, and saves `research_prompt` via `browser_get_reply`. Replies starting with `NEEDS_HUMAN` automatically escalate to `notify_human` in `tool_registry.py`.
2. **Gemini (`deep_research`)**: `browser_select_mode(app="gemini", mode="Deep Research")` selects Deep Research (handling both direct buttons and two-step model/mode dropdowns, plus optional confirmation buttons), sends `research_prompt`, waits (`wait_done` defaults to 2400s in Deep Research mode and holds while the confirmation button remains visible), and saves `research_report` via `browser_get_reply`.
3. **Claude (`build_spec`)**: Sends `research_report` and saves `build_prompt_1`.
4. **Antigravity (`build`)**: `antigravity_open_workspace` opens `agent/workspace/project`, `antigravity_send_artifact` verifies the target Antigravity window title before focusing/pasting (`hotkey` plus `click_physical` only if `calibrated: true`), and `antigravity_wait_done` polls workspace file modification times. Take a screenshot afterwards to review any pending approval dialog — approve project-scoped edits only, and escalate anything else via `notify_human`.
5. **Graphify & next rounds (`graph_review`)**: `graph_build` / `graph_update` + `snapshot_project` saves `build_report_N` and asks Claude for `DONE` or `build_prompt_N+1` (up to `max_build_rounds`, default `3`).
6. **Clean process cleanup:** `ProcessTracker` (`core/process_tracker.py`) tracks only PIDs explicitly launched by Hush (dedicated Chrome via `BrowserDriver`, scratch Antigravity windows via `AntigravityDriver.open_workspace()`, and the `orchestrator.py` subtree in `RunManager.stop()`) and terminates them bottom-up on normal exit, Control Panel Stop (`CTRL_BREAK_EVENT` / `SIGTERM` first, then tracked subtree fallback after timeout), unhandled exceptions, kill switch, failsafe, or `atexit` without touching your personal browser or editor windows.

---

## 3. If something goes wrong

- **Inspect run artifacts & audit trail:** Check `agent/runs/<run_id>/` for `audit.jsonl`, `audit.seed` (session genesis seed), `checkpoint.json`, and `artifacts/`.
- **Resume from last checkpoint:** `python orchestrator.py --resume latest` (or pass a specific `<run_id>`).
- **Antigravity approval prompts:** Approve edits strictly inside `agent/workspace/project`; for installs outside the project, deletions, or sign-in prompts, Hush should escalate to you via `notify_human`.
- **Deep Research side-panel text:** `browser_get_reply` extracts the newest visible block matching `reply_text` selectors in `agent/config/selectors.json` and raises an error if none is visible (there is no automatic copy-button/clipboard fallback in `browser_driver.py`). If selectors fail on a Deep Research side panel, update `agent/config/selectors.json` after checking `--doctor-ui`, or copy/save manually as instructed in the stage prompt.
- **Process exit codes:** `0` (`EXIT_OK` / `EXIT_SUCCESS`), `1` (`EXIT_ERROR`), `2` (`EXIT_FAILSAFE`), `3` (`EXIT_KILL`), `4` (`EXIT_MAX_STEPS`), `5` (`EXIT_MODEL_FAILURE` / `EXIT_HUMAN_TIMEOUT`), `6` (`EXIT_NO_INTERACTIVE_DESKTOP` — real mode, `--calibrate`, and browser/Antigravity/`killtest` `--selftest` stages refuse to start outside an interactive `Default` desktop), `7` (`EXIT_KILLTEST_TIMEOUT` — `--selftest killtest` timed out with `"no kill or failsafe observed"`).
- **Troubleshooting `--selftest basic` / `--doctor` `screen grab failed` + isolated desktop (`exebox-...`):**
  - *Symptom:* All Python packages import cleanly in `--doctor`, but `Screenshot Capture` (`--doctor`) or `[FAIL] screenshot` (`--selftest basic`) reports `OSError: screen grab failed`, `Interactive Desktop` reports an isolated desktop name (`desktop name "exebox-..."` instead of `Default`), `Emergency Kill Hotkey (Ctrl+Alt+K)` and `Mouse-Corner Hardware Failsafe` are downgraded to `WARN` (`"unverified: not running on the interactive desktop"`), and real mode / `--calibrate` / `--selftest chrome` exit cleanly with code `6` (`EXIT_NO_INTERACTIVE_DESKTOP`).
  - *Cause:* The terminal is running inside an isolated non-interactive Win32 desktop (such as an IDE, agent, or sandboxed `exebox-...` terminal, or a locked / disconnected RDP / service session) where Win32 `BitBlt` against `CreateDCW('DISPLAY')` fails (`winerr=6`) and hotkey/failsafe safety guards cannot observe the real desktop.
  - *Fix:*
    1. Close the isolated terminal completely and open **PowerShell** directly from the **Windows Start menu** (or **`Win+R` -> `powershell`**) on your local unlocked desktop (never from an IDE, agent, or sandbox terminal).
    2. Run `cd agent; python orchestrator.py --doctor` (or `--selftest basic`) and verify **`Interactive Desktop`** prints **`desktop=Default`** (Console or active RDP attached).
    3. Set your API key persistently with `setx GEMINI_API_KEY "your_key"` (or via Windows **System Properties → Environment Variables**), then open a **NEW** Start-menu PowerShell window before running Hush so the environment variable is loaded. *(If `--doctor` reports `ImportError` or `AttributeError` instead of `OSError`, reinstall pinned packages with `pip install -r agent/requirements.txt`.)*
- **Interpreting `--doctor` / `--selftest model` Gemini API probe errors (`doctor_{stamp}.json`, `selftest_{stamp}.json`):**
  - `--doctor` prints `Probe Model: <provider> / <model>`, adds a `Model Configuration` check row, and records `status_code` + `classification` inside `api_probe` and check/result entries without ever logging raw keys.
  - **`401` / `403` / `"API key not valid"` (`FAIL`, `auth_invalid_key`):** Verify `GEMINI_API_KEY` at `aistudio.google.com`, update via `setx`, and open a new terminal.
  - **`404 NOT_FOUND` (`FAIL`, `model_not_found`):** The configured model is unavailable to this account — list available models (`client.models.list()`) and switch via `set GEMMA_MODEL=<model>` or `--model <model>`.
  - **`429 RESOURCE_EXHAUSTED` (`WARN`, `rate_limited`):** Quota or rate limit hit; wait for reset, switch model via `GEMMA_MODEL`, or use `--provider openai`.
  - **`503 UNAVAILABLE` / `5xx` (`WARN`, `transient_server_error`):** Automatically retried up to 3 times (total sleep capped <= 15s); if all attempts fail transiently, `--doctor` warns `"key reached the API; the model is overloaded. Retry later or switch model."` rather than failing the key check.
  - **Network / TLS failure (`FAIL`, `network_error`):** Check internet access, firewall/proxy settings, system clock, and CA certificates.

## Background mode (keep working while Hush runs)

```
python orchestrator.py --login          # once: a visible Chrome opens, log in to Claude and Gemini
python orchestrator.py --background "A single-page to-do app"
```

- Claude and Gemini run in a **headless Chrome** (Playwright over CDP) that reuses the saved login, so no window appears.
- Antigravity is a desktop app and cannot be hidden, so Hush **minimizes** it after sending each prompt.
- If a site logs you out, Hush asks you to run `--login` again instead of guessing.
- In the control panel, switch on **Background mode** in Settings (real runs only).

## Live view and no hard-coded coordinates

- The dashboard's **Live view** shows the stage, a plain-English line for what the agent is doing, and the newest picture of what it is looking at (the hidden browser page or the desktop).
- Antigravity's chat box is found from the real UI: Windows UI Automation first, then an optional YOLO UI-element model
  (`pip install ultralytics`, then set `HUSH_YOLO_WEIGHTS` to a weights file that detects text fields).
  Coordinates you record with `--calibrate` are only a last resort.

## When the agent gets stuck

Besides the screen-loop and repeating-action detectors, a progress guard watches for a model that keeps answering
without acting, a tool that keeps failing, and long stretches with no new artifact or file change. It asks you for
help a few times, then stops the run with **exit code 8 (stuck)** instead of burning every step.

## Measured runs (2026-12-14)

**2 live runs attempted, not a benchmark.** Both ran unattended from `agent/` with `--engine api --max-steps 40` and a `360 s` per-run harness timeout (`GEMINI_API_KEY` read from the environment only). Both triggered sticky fallback from `gemma-4-26b-a4b-it` to `gemma-4-31b-it` and hit repeated HTTP `429` / `503` quota and high-demand responses, so the remaining 6 planned API-engine ideas and the keyed `--demo` run were stopped immediately under the 429 stop rule.

| # | Idea | Run ID | Models (fallback?) | Exit / Status | Events / Tool calls | Tokens (in / out) | HTTP 429 / 503 retries | Generated files & README | Own tests (run manually) | Failure class / notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `a small CLI todo app in Python with tests` | `20261214-180736` | `gemma-4-26b-a4b-it` → `gemma-4-31b-it` (yes) | Timed out (`360 s`) | `61` events / `10` calls | `29,970` / `2,134` | `5` / `13` (18 retries total) | `PLAN.md`, `README.md`, `tasks.json`, `todo.py`, `todo_test.py` (`README.md` matches features) | **`7 passed in 0.03s`** (`pytest -q`) | Rate limit / 503 demand; `0` blocked commands |
| 2 | `a static portfolio page in HTML and CSS` | `20261214-181337` | `gemma-4-26b-a4b-it` → `gemma-4-31b-it` (yes) | Timed out (`360 s`) | `54` events / `7` calls | `26,201` / `3,399` | `11` / `13` (24 retries total) | `PLAN.md`, `README.md`, `index.html`, `style.css` (`README.md` matches features) | n/a (no tests requested) | Rate limit / 503 demand; `0` blocked commands |
| 3–8, demo | Remaining 6 ideas + `--demo` | — | — | Not run | — | — | — | — | — | Stopped cleanly after 2 consecutive runs hit repeated HTTP `429` errors |

Additional minor engine finding observed during an accidental invalid-key probe (HTTP `401 UNAUTHENTICATED`, aborted cleanly with exit `5`): `ModelClient` still tried the fallback model (`gemma-4-26b-a4b-it` → `gemma-4-31b-it`) on a key-level `401` error before giving up. *(Fixed in `7d6cdd7`.)*

### Background round follow-up (2026-12-15)

**2 completed attempts + 1 halted partial attempt, not a benchmark** (total `4` timed-out attempts + `1` halted across overnight & background rounds; stopped after repeated HTTP `429`/`503` responses).

| # | Idea | Run ID | Models (fallback?) | Exit / Status | Events / Tool calls | Tokens (in / out) | HTTP 429 / 503 retries | Generated files & README | Own tests (run manually) | Failure class / notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | `a markdown-to-HTML converter script in Python with tests` | `20261215-072518` | `gemma-4-26b-a4b-it` (no) | Timed out (`300 s`) | `31` / `6` | `23,886` / `2,911` | `1` / `5` | `PLAN.md`, `converter.py`, `test_converter.py` (no `README.md`) | **`7 passed in 0.15s`** (`pytest -q`) | Rate limit / 503 demand; `0` blocked commands |
| 4 | `a unit converter CLI in Python with tests` | `20261215-073020` | `gemma-4-26b-a4b-it` (no) | Timed out (`300 s`) | `33` / `6` | `17,526` / `2,669` | `1` / `7` | `PLAN.md`, `converter.py`, `tests/test_converter.py` (no `README.md`) | **`1 failed, 4 passed in 1.28s`** (`pytest -q`) | Rate limit / 503 + model quality (`1` failing test) + tool-rule mismatch (`python -m unittest` blocked by `command_safety.py`) |
| 5 | `a text-adventure game in Python with tests` | `20261215-073552` | `gemma-4-26b-a4b-it` (no) | Halted cleanly | `2` / `0` | `0` / `0` | `0` / `1` | None | n/a | Stopped immediately under the 429/quota stop rule |
| 6–8 | Remaining 3 ideas | — | — | Not run | — | — | — | — | — | Stopped under the 429/quota stop rule |

### Remaining runs (2026-12-15, T3)

**6 runs in this round (5 on `--model gemini-3.5-flash-lite`, 1 on default `gemma-4-26b-a4b-it`; 11 measured runs across all rounds — small sample, not a benchmark).** Executed unattended from `agent/` with `--engine api --max-steps 40` and `GEMINI_API_KEY` from the environment only. All 5 `gemini-3.5-flash-lite` runs finished with exit `0`; `a CLI tip calculator in Python with tests` on default `gemma-4-26b-a4b-it` timed out at the `180 s` harness cap while awaiting its first model response/retry.

| # | Idea | Run ID | Model (fallback?) | Exit / Wall time | Events / Tool calls | Tokens (in / out) | HTTP 429 / 503 retries | Generated files & README | Own tests (run manually) | Failure class / notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 6 | `a unit converter CLI in Python with tests` | `20261215-105816` | `gemini-3.5-flash-lite` (no) | Exit `0` / `98.9 s` | `86` / `20` | `117,236` / `6,711` | `2` / `4` | `PLAN.md`, `README.md`, `run.py`, `unit_converter/*`, `tests/*` (`README.md` matches files) | **`12 passed in 0.03s`** (`pytest -q`) | Expected security blocks on `python -m unit_converter.cli` and bare `python`; agent adapted via `run.py` + `unittest` |
| 7 | `a text-adventure game` | `20261215-110010` | `gemini-3.5-flash-lite` (no) | Exit `0` / `52.0 s` | `38` / `9` | `70,329` / `13,748` | `0` / `2` | `PLAN.md`, `README.md`, `index.html`, `style.css`, `game.js` (`README.md` matches files) | n/a (HTML/JS; no tests requested) | None (`0` blocked commands) |
| 8 | `a CSV summariser with tests` | `20261215-110110` | `gemini-3.5-flash-lite` (no) | Exit `0` / `46.2 s` | `53` / `13` | `97,877` / `13,546` | `0` / `1` | `PLAN.md`, `README.md`, `csv_summariser.py`, `test_csv_summariser.py`, `index.html`, `app.js`, `style.css` (`README.md` matches files) | **`3 passed in 0.02s`** (`pytest -q`) | None (`0` blocked commands) |
| 9 | `a stdlib-only HTTP server with tests` | `20261215-110204` | `gemini-3.5-flash-lite` (no) | Exit `0` / `214.2 s` | `144` / `34` | `745,329` / `18,260` | `6` / `2` | `PLAN.md`, `README.md`, `server.py`, `app.py`, `test_server.py`, `public/index.html` (`README.md` matches files) | **`6 passed in 0.89s`** (`pytest -q`) | None (`0` blocked commands; 8 retries handled cleanly) |
| 10 | `a plain HTML/JS to-do page` | `20261215-110548` | `gemini-3.5-flash-lite` (no) | Exit `0` / `85.5 s` | `38` / `8` | `45,786` / `10,767` | `0` / `6` | `PLAN.md`, `README.md`, `index.html`, `app.js`, `script.css` (`README.md` matches files) | n/a (HTML/JS; no tests requested) | None (`0` blocked commands; 6 retries handled cleanly) |
| 11 | `a CLI tip calculator in Python with tests` | `20261215-110721` | `gemma-4-26b-a4b-it` (no — stalled on primary) | Timed out (`180.0 s` harness cap) | `1` / `0` | `0` / `0` | `0` / `0` (before kill) | None | n/a | Rate limit / 503 stall: default Gemma hung on initial model request/retry loop until 180 s timeout |

### Timeout fix & 504 retry verification (2026-12-15, `57817ef` → `1bf6e87`)

**3 live runs on default Gemma (`14` measured runs across all rounds — small sample, not a benchmark).** Verified `HUSH_MODEL_TIMEOUT_S` (default `90 s`, then forced `20 s`) on `a CLI tip calculator in Python with tests` with `--engine api --max-steps 40` and `GEMINI_API_KEY` from the environment only. Run 13 (`HUSH_MODEL_TIMEOUT_S=20`) exposed an engine gap: Google GenAI enforces `HttpOptions.timeout` server-side and returns `504 DEADLINE_EXCEEDED`, which was not yet in `core/retry.py`; `1bf6e87` added `504`, `DEADLINE_EXCEEDED`, and `timed out` to retryable conditions (`19/19` passing in `test_b1_model_errors.py` + `test_retry.py`), and Run 14 then retried 6 separate `504` timeouts cleanly and finished with exit `0`.

| # | Idea | Run ID | Timeout (`HUSH_MODEL_TIMEOUT_S`) | Models (fallback?) | Exit / Wall time | Events / Tool calls | Tokens (in / out) | Retries (`429`/`503`/`504`) | Generated files & README | Own tests (run manually) | Failure class / notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 12 | `a CLI tip calculator in Python with tests` | `20261215-132321` | `90 s` (default, `57817ef`) | `gemma-4-26b-a4b-it` → `gemma-4-31b-it` (yes) | Exit `0` / `562.7 s` | `64` / `13` | `33,752` / `2,070` | `0` / `11` / `0` (fell back on 1st `504`) | `PLAN.md`, `README.md`, `cli.py`, `tip_calculator.py`, `tests/test_tip_calculator.py` (`README.md` matches files) | **`8 passed in 0.05s`** (`pytest -q`) | Handled 11x `503` `[busy]` retries and `504` fallback cleanly; `0` blocked commands |
| 13 | `a CLI tip calculator in Python with tests` | `20261215-133256` | `20 s` (pre-fix, `57817ef`) | `gemma-4-26b-a4b-it` → `gemma-4-31b-it` (yes) | Escalated `gate` at `144.7 s`; harness kill `300.1 s` | `16` / `0` | `0` / `0` | `0` / `9` / `0` | None | n/a | Engine bug found: `504 DEADLINE_EXCEEDED` on fallback was treated as non-retryable and escalated immediately (`[!] ATTENTION NEEDED ... Press Enter to retry or advise`); fixed in `1bf6e87` |
| 14 | `a CLI tip calculator in Python with tests` | `20261215-133933` | `20 s` (post-fix, `1bf6e87`) | `gemma-4-26b-a4b-it` (no fallback) | Exit `0` / `320.4 s` | `44` / `8` | `19,632` / `1,693` | `1` / `5` / `6` | `PLAN.md`, `README.md`, `tip_calculator.py`, `test_tip_calculator.py` (`README.md` matches files) | **`8 passed in 0.05s`** (`pytest -q`) | Fixed: `6` separate `504 DEADLINE_EXCEEDED` timeouts triggered `[busy] The model is busy; waiting...` retries cleanly and finished exit `0` |

### Desktop run (Brave) status (2026-12-15)

- **Status:** **not run** — after dispatching the 60 s notice/toast on commit `b8d3de5`, `core.desktop_session.get_desktop_session()` reported `interactive=False` (`session=6, SESSIONNAME=Console, desktop=exebox-2VWBVMM7JCFPSEWD7CJNSNHGZZ`). Per the non-interactive desktop guard, `--import-profile`, `--selftest`, `--calibrate`, and the live Brave desktop build were not attempted from this isolated session. Owner must run them from a Start-menu PowerShell (`desktop=Default`) per [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md).
