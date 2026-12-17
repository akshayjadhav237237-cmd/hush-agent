# Hush Troubleshooting & Real-Desktop Diagnostics Guide

This document covers operational edge cases, hardware-level diagnostic failures, and resolutions encountered when deploying Hush on physical Windows desktops and headless automation environments.

---

## 🛠️ Diagnostics & Diagnostic Tools First

Before diagnosing manual issues, run Hush's automated health checks:

### 1. Environment & Capability Diagnostics (`--doctor`)
Validates OS prerequisites, credentials, display scaling, hooks, and local tools:
```powershell
python orchestrator.py --doctor
```
This inspects 17 system checkpoints:
- **Python Version**: Confirms Python $\ge$ 3.10.
- **Required Packages**: Verifies 10 core libraries (`google-genai`, `pyautogui`, `pyperclip`, `pygetwindow`, `requests`, `pillow`, `openai`, `playwright`, `pywinauto`, `psutil`).
- **Model Configuration**: Reports the active `provider` and `model` selected for probing.
- **Gemini API Credentials**: Checks `GEMINI_API_KEY` validity and live response from the configured Gemma/Gemini model (default `gemini-3.5-flash-lite`).
- **Push Notifications (ntfy.sh)**: Tests connectivity to configured `NTFY_TOPIC`.
- **Interactive Desktop**: Verifies that Hush is running on an active interactive `Default` desktop (not an isolated `exebox-...` or disconnected session).
- **Display Resolution & DPI Scaling**: Detects active screen resolution and warns if DPI scaling is not 100%.
- **Monitor Configuration**: Identifies multi-monitor setups that may cause coordinate offsets.
- **Screenshot Capture**: Tests live desktop screen capture via `BitBlt` / Pillow.
- **Google Chrome & Profiles**: Locates `chrome.exe` and enumerates user data profiles.
- **Graphify Code Knowledge Graph**: Checks `graphify` CLI availability on PATH or via `uv tool list`.
- **Clipboard Round-Trip**: Performs atomic write, read, and restore verification using `pyperclip`.
- **Emergency Kill Hotkey (Ctrl+Alt+K)**: Validates Win32 `GetAsyncKeyState` 20 Hz background polling.
- **Mouse-Corner Hardware Failsafe**: Verifies `pyautogui.FAILSAFE = True` at coordinate `(0, 0)`.
- **Antigravity IDE**: Checks PATH and Windows Start Menu shortcuts for `Antigravity.lnk`.
- **Available Disk Space**: Checks for at least 2 GB of free drive space.
- **Project Directory Writable**: Verifies write/read/delete file permissions in workspace.

Diagnostic results are printed to the console and serialized to `verification/doctor_<timestamp>.json`.

### 2. Browser Selector Live Diagnostic (`--doctor-ui`)
Audits live DOM selectors for Claude and Gemini over Chrome DevTools Protocol (CDP):
```powershell
python orchestrator.py --doctor-ui
```
Reports every selector from `config/selectors.json` as `VALID` (element visible), `IN_DOM` (rendered but hidden), or `STALE` (not found).

### 3. Screen Coordinate Calibration (`--calibrate`)
Calibrates mouse coordinates for physical Antigravity IDE UI elements:
```powershell
python orchestrator.py --calibrate
```
Interactively guides positioning over the chat prompt input and editor pane, saving exact raw physical pixel screen coordinates (`click_physical()`) to `config/calibration.json`.

### 4. Capability Self-Tests (`--selftest [STAGE]`)
Tests individual real-desktop components step-by-step before running a full workflow (`basic`, `model`, `browser` [alias `chrome`], `claude`, `gemini`, `antigravity`, `killtest [gate]`, `all`):
```powershell
python orchestrator.py --selftest basic
python orchestrator.py --selftest all
```
Writes JSON evidence to `verification/selftest_{stamp}.json` and supports `KillSwitch` (`EXIT_KILL = 3`) and `FailSafeException` (`EXIT_FAILSAFE = 2`) cancellation inside `run_selftest(..., kill=...)`. Note that `--doctor`, `--doctor-ui`, `--calibrate`, `--login`, `--selftest`, `--import-profile`, and `--forget-browser-profile` are mutually exclusive diagnostic flags and cannot be combined with `--demo`, `--resume`, `--plan-only`, or `--account-switch`. Choose a browser via `--browser <chrome|brave|edge|chromium|auto>` or `HUSH_BROWSER` (`HUSH_BROWSER_PATH` for an explicit binary).

---

## 🔍 Specific Desktop Edge Cases & Resolutions

### 1. PyAutoGUI Failsafe Trips at `(0, 0)` in Background / Headless Sessions

#### The Issue
Hush enables hardware failsafes by default (`pyautogui.FAILSAFE = True` in [`agent/core/desktop_tools.py`](../agent/core/desktop_tools.py#L130)). When the mouse cursor reaches the extreme top-left corner `(0, 0)`, PyAutoGUI immediately raises `pyautogui.FailSafeException`, which Hush catches via `is_failsafe()` to abort execution with exit code `2` (`EXIT_FAILSAFE`).

In background automation, remote desktop (RDP) sessions, virtual machines, or right after screen unlocking, Windows frequently parks or initializes the mouse pointer at coordinate `(0, 0)`. When Hush attempts to paste text, click, or switch windows, PyAutoGUI evaluates the cursor coordinate, sees `(0, 0)`, and immediately trips an accidental failsafe abort.

#### Root Cause
Windows virtual displays and uninitialized pointer sessions set `GetCursorPos()` to `(0, 0)` until physical pointer input occurs.

#### Resolution & Best Practices
1. **Interactive Desktops**: Ensure the physical display is unlocked and move the mouse away from the top-left corner (e.g., to screen center) before starting the agent.
2. **Headless / Background Workflows**: If running automated tests or headless sessions, check cursor coordinates before executing mouse-dependent actions. For programmatic operations where cursor parking at `(0, 0)` is detected:
   ```python
   pos = pyautogui.position()
   was_failsafe = pyautogui.FAILSAFE
   if pos == (0, 0):
       # Temporarily bypass failsafe for this specific action to prevent false abort
       pyautogui.FAILSAFE = False
   try:
       desktop.paste_any(payload)
   finally:
       pyautogui.FAILSAFE = was_failsafe
   ```
3. **Emergency Verification**: To verify that the failsafe handler properly intercepts real corner slams and routes to exit code 2, run `pytest agent/tests_real/test_mouse_corner.py -s`.

---

### 2. Windows 11 Notepad Modern App Package (MSIX) Process Lifecycle

#### The Issue
In Windows 11, Notepad is no longer the legacy Win32 binary (`C:\Windows\System32\notepad.exe`). It is packaged as a Modern MSIX / UWP WindowsApp (`Microsoft.WindowsNotepad_8wekyb3d8bbwe`).

This introduces distinct lifecycle quirks:
- **Stub Process Execution**: Spawning `subprocess.Popen(["notepad.exe"])` launches a lightweight app execution alias stub. The stub immediately launches the UWP container process and exits, leaving the original `Popen` handle disconnected from the active application process.
- **Process Termination Failure**: Calling `proc.terminate()` on the initial `Popen` object fails to close the active Notepad window.
- **Session State & Tab Restore**: Windows 11 Notepad defaults to restoring open tabs and unsaved drafts from previous sessions. Automating text entry into a restored tab can corrupt existing user notes or append to prior buffers.

#### Resolution
1. **Process Discovery via `psutil`**: Instead of relying on the spawned `Popen` PID, scan active processes by name to locate the running container instance:
   ```python
   import psutil
   notepad_pids = [
       p.pid for p in psutil.process_iter(["name", "pid"])
       if p.info["name"] and "notepad" in p.info["name"].lower()
   ]
   ```
2. **Window Targeting via Title**: Use PyGetWindow to target and activate the window title rather than relying on process handles:
   ```python
   desktop.focus_window("Notepad")
   ```
3. **Buffer Isolation**: Always clear or select existing text (`ctrl+a`) before writing new verification strings. Clean up instances cleanly by terminating all discovered Notepad PIDs:
   ```python
   for pid in notepad_pids:
       try:
           psutil.Process(pid).terminate()
       except Exception:
           pass
   ```
4. **Disable Automatic Tab Restore**: In Windows 11 Notepad, click the gear icon (Settings) -> **When Notepad starts** -> Select **Open a new window** instead of *Open content from the previous session*.

---

### 3. Dedicated Chrome CDP Connection & Profile Configuration

#### The Issue
Hush automates web interfaces (Claude and Gemini) through Chrome DevTools Protocol (CDP) using Playwright. Running CDP against your main day-to-day Chrome instance causes lock contention on user data files (`SingletonLock`), can corrupt browser profiles, and creates security risks if debugging ports are exposed to external networks.

#### Required Launch Flags
To start Chrome in dedicated CDP automation mode, launch it with the following exact parameters:

```cmd
chrome.exe ^
  --remote-debugging-port=9222 ^
  --remote-debugging-address=127.0.0.1 ^
  --user-data-dir="%LOCALAPPDATA%\Hush\chrome-profile" ^
  --no-first-run ^
  --no-default-browser-check ^
  --hide-crash-restore-bubble ^
  about:blank
```

#### Why Each Flag is Mandatory:
- `--remote-debugging-port=9222`: Opens the CDP WebSocket server on port 9222 for Playwright connection (`chromium.connect_over_cdp("http://127.0.0.1:9222")`).
- `--remote-debugging-address=127.0.0.1`: **Critical security boundary**. Strictly binds the debugging interface to loopback localhost, preventing DNS rebinding attacks and external network access.
- `--user-data-dir=%LOCALAPPDATA%\Hush\chrome-profile`: Creates a dedicated, isolated browser profile directory. Keeps your personal browsing data completely untouched and prevents profile locking conflicts. `ProcessTracker` (`agent/core/process_tracker.py`) tracks and cleans up only Hush-launched Chrome PIDs/process trees and never kills personal browser windows.
- `--no-first-run`, `--no-default-browser-check`, & `--hide-crash-restore-bubble`: Suppresses Chrome setup prompts, account sync dialogs, crash restore bubbles, and default browser banners that block automation.

#### First-Run Authentication Procedure:
1. Run the command above once in Command Prompt or PowerShell.
2. In the opened Chrome window, navigate to [claude.ai](https://claude.ai) and [gemini.google.com](https://gemini.google.com).
3. Log in with your credentials, completing any 2FA or CAPTCHA verification.
4. Close the browser. Your authentication cookies and sessions are safely stored in `%LOCALAPPDATA%\Hush\chrome-profile` for future autonomous runs.

---

### 4. Windows Console Encoding Issues (`UnicodeEncodeError`)

#### The Issue
Default Windows consoles (classic `cmd.exe` or PowerShell using non-UTF-8 code pages like CP437 or CP1252) cannot display Unicode emojis (e.g. 🤫, 🛑, 🧠, 🎯, 📑) or extended international characters. Printing these characters directly causes:
```
UnicodeEncodeError: 'charmap' codec can't encode character '\U0001f92b' in position ...
```
or renders corrupted replacement glyphs (`???` / mojibake).

#### Resolution
1. **Configure Terminal to UTF-8**:
   In PowerShell or Command Prompt, switch the active console code page to UTF-8 before running scripts:
   ```powershell
   chcp 65001
   $env:PYTHONUTF8 = "1"
   $env:PYTHONIOENCODING = "utf-8"
   ```
2. **Use Windows Terminal**:
   Run Hush inside **Windows Terminal** (`wt.exe`) rather than the legacy Windows Console Host (`conhost.exe`). Windows Terminal includes full native support for UTF-8 and modern emojis.
3. **Code Safeguards**:
   In custom scripts or integrations, reconfigure standard streams to replace unencodable characters safely:
   ```python
   import sys
   if sys.platform == "win32":
       sys.stdout.reconfigure(encoding="utf-8", errors="replace")
       sys.stderr.reconfigure(encoding="utf-8", errors="replace")
   ```

---

### 5. What to Do on Login / CAPTCHA Walls (Human Escalation Protocol)

#### The Issue
When interacting with web applications, Cloudflare Turnstile challenges, Google reCAPTCHAs, device verification prompts, or expired session dialogs can appear without warning. Attempting to programmatically bypass, solve, or click through CAPTCHAs violates service agreements and will lead to IP rate limiting or account suspension.

#### The Hush Resolution Pattern: Escalate & Wait
Hush is designed around the principle of **silence until escalation**. When a login wall or bot challenge appears:

```
[Agent Execution Loop]
         │
         ▼
Detect Logged-Out or Bot Challenge Indicator
         │
         ▼
Call ask_human / notify_human Tool
         │
         ▼
Pause Agent Loop & Send Mobile Push (ntfy.sh)
         │
         ▼
Operator Solves Challenge in Browser & Hits Enter
         │
         ▼
Reload Page, Verify Active Session, & Resume Silently
```

1. **Automatic Detection**: [`agent/core/browser_driver.py`](../agent/core/browser_driver.py#L334) (`_is_logged_out()` and `navigate_app()`) continuously monitors `config/selectors.json` for `login_indicators`, cross-origin auth redirects, and `/login` or `/signin` paths.
2. **Execution Halt**: Rather than retrying or guessing coordinates, the driver halts turn progression and calls `ask_human`:
   ```
   "Please log in to Claude in the Hush Chrome browser window, then press Enter to continue..."
   ```
3. **Multi-Channel Alert**: Hush prints the prompt to the active console and sends an immediate push notification to your phone via `ntfy.sh` (if `NTFY_TOPIC` is configured).
4. **Clean Resume**: The operator brings the dedicated Chrome window into focus, completes the login/CAPTCHA manually, and presses Enter in the console. Hush reloads the page (`page.reload()`), redirects back to the app URL if still on an auth origin, verifies that prompt inputs are available, and resumes execution seamlessly (up to `login_timeout_seconds=300.0`).
5. **Missing UI Target Fail-Closed (`_locate_target_with_retry`)**: If a prompt box, send button, or mode control is not found in `browser_driver.py` ([`agent/core/browser_driver.py#L537`](../agent/core/browser_driver.py#L537)), Hush captures a fresh screenshot, retries once, and if still missing logs `browser_target_missing`, alerts the operator via `ask_human`, and raises `RuntimeError` instead of clicking blindly. Similarly, [`agent/core/antigravity_driver.py#L152`](../agent/core/antigravity_driver.py#L152) verifies the focused window title (`_is_target_window_focused`), retries once after a screenshot, and fails closed if Antigravity cannot be focused.

---

## 🖥️ Display Scaling, DPI, and Multi-Monitor Offsets

1. **DPI Awareness & Scaling**:
   - [`agent/core/dpi.py`](../agent/core/dpi.py) calls `make_dpi_aware()` (`SetProcessDpiAwareness(2)` per-monitor DPI awareness, falling back to `SetProcessDPIAware()`) on Windows startup, and `screenshot_to_screen()` converts downscaled `1280px` screenshot coordinates to physical pixels with optional `dpi_scale` and virtual-screen `(offset_x, offset_y)`.
   - Calibrated coordinates saved by `python orchestrator.py --calibrate` are raw physical screen pixels and are clicked via `DesktopTools.click_physical()` without screenshot rescaling.
   - Setting Windows display scaling to **100%** (**Windows Settings** -> **Display** -> **Scale** -> **100%**) is still recommended on initial supervised runs to avoid scaling mismatches across mixed-DPI windows.

2. **Multi-Monitor Setup**:
   - Secondary monitors placed to the left or above the primary monitor introduce negative coordinates (`x < 0` or `y < 0`).
   - PyAutoGUI failsafe checks can trigger unexpectedly if the mouse enters negative coordinate spaces.
   - Always run the target IDE and browser on the **primary display** (`SM_CXSCREEN` / `SM_CYSCREEN`).

---

## 🛑 Emergency Stops & Clean Termination

If the agent needs to be stopped immediately at any point:
- **Global Hotkey (`Ctrl + Alt + K`)**: Press **`Ctrl + Alt + K`**. A 20 Hz background hook (`GetAsyncKeyState`) detects this chord and terminates the orchestrator immediately with exit code 3 (`EXIT_KILL`). Note that Windows UIPI blocks standard-privilege processes from reading keystrokes when an elevated/Administrator window is focused, and UAC Secure Desktop / lock screens suspend hotkey delivery.
- **Mouse Corner Slam (`(0, 0)`)**: Slam the physical mouse pointer to the extreme top-left corner `(0, 0)` of your primary display. This trips PyAutoGUI's hardware failsafe (`pyautogui.FailSafeException`) during desktop actions, `screenshot`, and `interruptible_sleep` wait loops, halting execution with exit code 2 (`EXIT_FAILSAFE`).
- **Console Interrupt (`Ctrl + C`)**: Press **`Ctrl + C`** in the terminal to halt process execution immediately. `ProcessTracker` (`agent/core/process_tracker.py`) cleans up Hush-launched child process trees on exit/exceptions/`atexit`. Note that run state checkpoints (`checkpoint.json`) are written atomically after each completed step in the normal execution loop (checkpoints are not triggered by `Ctrl + C`). You can resume from the last completed step using `python orchestrator.py --resume latest`.

### Process Exit Codes Reference

All orchestrator termination paths map to exit codes defined in [`agent/core/constants.py`](../agent/core/constants.py#L12-L20) (and [`#L69`](../agent/core/constants.py#L69)) and aliases exposed in [`agent/core/cli.py`](../agent/core/cli.py#L25-L31):

| Exit Code | `constants.py` Name | `cli.py` Alias | Description |
|:---:|:---|:---|:---|
| `0` | `EXIT_OK` | `EXIT_SUCCESS` | Normal successful completion (`finish` or `--plan-only`). |
| `1` | `EXIT_ERROR` | `EXIT_ERROR` | Execution error, invalid flags/pipeline, missing configuration, or fatal error. |
| `2` | `EXIT_FAILSAFE` | `EXIT_FAILSAFE` | Top-left mouse corner slam `(0, 0)` failsafe abort. |
| `3` | `EXIT_KILL` | `EXIT_KILL` | Emergency kill switch hotkey (`Ctrl+Alt+K`). |
| `4` | `EXIT_MAX_STEPS` | `EXIT_MAX_STEPS` | Max step budget exceeded (`MAX_STEPS_DEFAULT = 80`). |
| `5` | `EXIT_MODEL_FAILURE` | `EXIT_HUMAN_TIMEOUT` | Unrecoverable model generation failure after retries/escalation, or human gate timeout/EOF. |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | `EXIT_NO_INTERACTIVE_DESKTOP` | Real desktop mode, `--calibrate`, or browser/Antigravity/`killtest` self-test refused outside an interactive `Default` desktop. |
| `7` | `EXIT_KILLTEST_TIMEOUT` | `EXIT_KILLTEST_TIMEOUT` | `--selftest killtest` timed out without observing kill hotkey or corner failsafe. |
| `8` | `EXIT_STUCK` | — | Progress guard halted a run that kept idling, failing, or stalling. |
| `9` | `EXIT_BUDGET` | — | A usage cap you set (`--max-tokens`, `--max-calls`, `HUSH_DAILY_CALL_LIMIT`, `HUSH_DAILY_TOKEN_LIMIT`) was reached. Raise it or wait for tomorrow, then `--resume latest`. |

---

## 🎛️ Control Panel Server & Custom Pipeline Troubleshooting

- **"Can't reach the Hush control server" on localhost:** Start the FastAPI server from `agent/`: `python -m server.app` (binds `127.0.0.1:8765`, overridable with `HUSH_PORT`). In Vite dev mode (`npm run dev`), requests to `/api/*` proxy to `http://127.0.0.1:8765`.
- **Static / Hosted Preview (`[ DEMO ]` banner):** When opening `app.html` on GitHub Pages or with `?demo=1`, `src/app/main.tsx` intentionally activates `src/app/mock.ts` — an in-browser simulated backend with scripted events and fake doctor output. Use `python -m server.app` locally for real runs.
- **HTTP `403 forbidden host` or `forbidden origin`:** `agent/server/app.py` restricts `Host` and `Origin` headers to `127.0.0.1`, `localhost`, `::1`, and any extra names listed in `HUSH_ALLOWED_HOSTS`. Access the dashboard only through a loopback or explicitly allowed host URL.
- **API keys missing after server restart:** Credentials saved in the Control Panel Settings tab (`PUT /api/secrets`) are stored in server memory only and are never written to disk; re-enter them after restarting `server.app` or export `GEMINI_API_KEY` / `OPENAI_API_KEY` / `NTFY_TOPIC` in your terminal environment.
- **Custom `--pipeline` rejected (`PipelineError` / `PipelineValidationError`):** Ensure `stages` is non-empty (`<= 20` stages), at least one stage has `enabled: true`, stage `id` values are unique and contain only letters/digits/`_`/`-` (`<= 64` chars), `agent` is one of `claude`, `gemini`, `antigravity`, `graphify`, `hush`, `instructions` is non-empty (`<= 4000` chars), `max_build_rounds` is an integer from `1` to `10`, and every artifact read by an enabled stage (`paste_artifact`/`load_artifact`/`browser_send_artifact`/`antigravity_send_artifact` or declared `reads`/`inputs`/`requires`) is produced by an earlier enabled stage (e.g., `deep_research` must remain enabled before `build_spec`). Note that `agent/config/pipeline.default.json` is the tracked read-only default and `save_pipeline()` writes user overrides to gitignored `agent/config/pipeline.json`.
- **`--account-switch` rejected in real mode:** `agent/core/cli.py` blocks `--account-switch` on real CDP browser workflows (`EXIT_ERROR = 1`) because `AccountSwitcher` opens personal Chrome profiles rather than the isolated `%LOCALAPPDATA%\Hush\chrome-profile` CDP window. Use `--account-switch` only with `--demo` or `--plan-only`.
- **Settings `max_steps` rejected with HTTP `422`:** `agent/server/runner.py` enforces `MIN_STEPS_LIMIT = 5` and `MAX_STEPS_LIMIT = 200` (exposed via `GET /api/settings` and used dynamically by the Settings UI slider in `src/app/SettingsView.tsx`).

---

## ⚡ Model Busy / Switching Models & Real-Desktop Failure Checklist

### Default Model Busy (HTTP 503 / 429) or Retired Model (HTTP 404)

Model selection precedence in [`agent/core/constants.py`](../agent/core/constants.py#L40-L52) is:
`--model` flag → `GEMMA_MODEL` → `HUSH_MODEL` → default `gemini-3.5-flash-lite` (fallback: `GEMMA_FALLBACK_MODEL` → `gemma-4-26b-a4b-it`).

Each model request has a 90 s timeout (`HUSH_MODEL_TIMEOUT_S` to change it). A timed-out request is retried like a 503 and shows "the model is busy, waiting"; before this limit existed, one stuck request could hang a run with no output.

If the default model is busy (HTTP `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED`), switch per run:

```powershell
python orchestrator.py --model gemini-3.5-flash-lite --engine api "your idea"
```

- Auth/request errors (`401`, `403`, `400`) fail fast without calling the fallback model.
- `404 NOT_FOUND` on the primary model tries the fallback model once.
- Retries honour `Retry-After` (capped at `30 s` per wait, `120 s` total per call) with jitter and print `"the model is busy, waiting"`.

### Windows 11 Desktop Run Failure Modes (`selftest.py` & `antigravity_driver.py`)

| Symptom | Cause | Fix / Status |
| --- | --- | --- |
| `Interactive Desktop` FAIL (`exebox-...`) / exit `6` | Running inside an IDE, agent, or sandbox terminal instead of `Default` desktop | Close terminal and open PowerShell from Start menu / `Win+R` |
| Clicks land off-target at `125%` or `150%` DPI | Mixed-DPI window scaling or stale calibration | Run `python orchestrator.py --calibrate` after changing display scaling, or temporarily set `100%` scaling |
| Multi-monitor coordinate offset / negative coordinates | Secondary display to the left/above primary (`x < 0` or `y < 0`) | Keep Chrome and Antigravity on the **primary display** |
| Antigravity window not found / wrong focus | Changed Antigravity window title/layout or minimized/background UAC window | Keep Antigravity open and visible on the primary screen; check `agent/config/calibration.json` after UI updates *(needs the owner's real run)* |
| Browser profile locked / `SingletonLock` / CDP port `9222` in use | A leftover Hush browser process is holding `%LOCALAPPDATA%\Hush\<browser>-profile` (or a file is locked during `--import-profile`) | Close only the Hush browser window (never your personal Chrome/Brave) and retry `--selftest browser` (`--import-profile` retries locked files with shared-read access and logs skipped locked files without closing your daily browser) |
| **Brave-specific:** welcome tabs on first run | Brave opens `brave://welcome` or promotional onboarding tabs on a clean profile | `--import-profile` disables welcome/first-run popups inside the copied Hush `Preferences` only; close extra welcome tabs once if opening manually |
| **Brave-specific:** Claude or Gemini selectors miss under Shields | Brave Shields aggressive fingerprint/script blocking hides or alters web app elements (`claude.ai` / `gemini.google.com`) | In Hush's isolated Brave window only (`%LOCALAPPDATA%\Hush\brave-profile`), set Shields to **Down** or **Standard** for `claude.ai` and `gemini.google.com`, then re-run `--doctor-ui` |
| **Brave-specific:** imported profile shows logged out | Windows DPAPI / cookie encryption key mismatch or OS profile binding caused copied cookies not to decrypt | Never attempt to decrypt cookies externally; run `python orchestrator.py --browser brave --login` to sign in directly in `%LOCALAPPDATA%\Hush\brave-profile` |
| **Brave-specific:** window title differences | Brave titles end with ` - Brave` instead of ` - Google Chrome`, and Hush does not force Brave window-title matching | Use `--browser brave` / `HUSH_BROWSER=brave` so browser logs and readiness checks reference Brave properly; Hush connects over CDP (`127.0.0.1:9222`) rather than Chrome-only title text |
| Claude / Gemini selector missing (`STALE`) | Live site DOM changed (`agent/config/selectors.json`) | Run `python orchestrator.py --doctor-ui` to report stale selectors *(do not edit selectors blindly — needs the owner's real run)* |
| Usage-limit / quota banner inside Claude or Gemini | Service account hit message/time cap | Pause or let Hush's limit watcher wait (exit `3` with `Ctrl+Alt+K` if stopping early); avoid violating site terms |
| `--doctor` / `--doctor-ui` note | `--doctor` briefly overwrites & restores clipboard (`_check_clipboard`) and probes the live Gemini API; `--doctor-ui` connects to Chrome CDP | Run these when you are not actively copying/pasting; see [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md) |



## Antigravity Hub (2.x) layout

The newer Antigravity app opens on a chat home screen with a project selector and has no code-editor pane. Hush detects it from the window title ("Antigravity", no folder name) or from `HUSH_ANTIGRAVITY_MODE=hub` (`ide` forces the old layout). It adds its project folder through the selector (New Project, then the Windows folder dialog), so each run leaves a project entry in the Hub's list; delete old ones there. The window is maximised first. If a click lands in the wrong place on your screen, set `hub_project_selector`, `hub_new_project` and `agent_input` (`{"x": .., "y": ..}` in pixels) in `agent/config/calibration.json`. If the folder dialog does not open, Hush first looks for the two buttons on a screenshot (`[self-help]` lines, `antigravity_hub_step ..._by_vision` in the audit log) and saves the positions that worked to that file.

## Screenshot self-help and Gemini Deep Research

If Hush cannot find a button in Claude or Gemini it first asks the model to look at a screenshot of the browser page and click its way there (look for `[self-help]` lines in the terminal and `self_heal_*` events in the audit log), and only then asks you. It is on whenever `GEMINI_API_KEY` is set; switch it off with `--no-self-heal` or `HUSH_SELF_HEAL=0`.

Gemini Deep Research is reached through the message box's `+` menu (`More tools` > `Deep Research`). The selectors for each step are `composer_menu_button`, `more_tools_item`, `deep_research_item` and `deep_research_active` in `agent/config/selectors.json`; run `python orchestrator.py --doctor-ui` to see which are stale after a Gemini redesign, and `python orchestrator.py --browser brave --selftest gemini` to check the whole flow.

## Long Deep Research runs and stuck tabs

Deep Research can take 20-40 minutes. `browser_wait_done` handles that on its own: it clicks **Start research** when the plan appears, prints `[waiting]` lines, and reloads the Gemini tab (up to 4 times) if nothing on the page changes for 5 minutes. If Hush repeats itself, it first answers the loop-breaker alert itself (a fresh screenshot plus a nudge, `[auto]` lines in the terminal and `loop_auto_recovery` in the audit log) and only asks you after 4 automatic answers without progress. Links opened by the agent (`open_url`) go to the Hush browser, never to your own browser.

## Preflight check

Run `python orchestrator.py --preflight` from `agent\` before a long run. Each line is `[PASS]`, `[WARN]` (the run can go ahead) or `[FAIL]` (fix it first, the line says how). A real Windows run does the same local checks by itself and stops before touching anything if one fails; add `--skip-preflight` to go ahead anyway.

## Visible cursor and control window

Real runs on Windows show a cute cursor and a small glass window (bottom right). `python orchestrator.py --bar-tour` plays a 30-second demo of both without a run, and `python orchestrator.py --bar` opens the window on its own so you can type what to build.

- **Nothing appears:** it needs Python's `tkinter` (included with the python.org installer) and Windows. Check with `python -c "import tkinter"`. Start with `$env:HUSH_OVERLAY_DEBUG="1"` to see drawing errors. A run never fails because the overlay could not start.
- **Turn it off:** `--no-overlay` or `$env:HUSH_OVERLAY="0"`.
- **It is in the way:** drag the window by its empty glass. It moves aside by itself before the agent clicks where it sits, and the `-` button shrinks it to a small pill.
- **Typing in the text box:** clicking the box gives it keyboard focus; press Enter or Esc to hand focus back to the app Hush is working in. Pausing first is the safest way to type while Hush is working.
- **The agent never sees it:** both windows are excluded from screenshots (Windows 10 2004 or newer). On an older Windows they would show up in screenshots, so use `--no-overlay` there.
- **Watching a run again:** open `agent/runs/<run id>/replay.html` in any browser (it is one file), or run `python orchestrator.py --replay` to rebuild it for the latest run. It is empty if the run never took a screenshot or `HUSH_REPLAY=0`. The pictures are real screenshots of your screen, so delete the run folder (or set `HUSH_REPLAY=0`) before sharing a run.
- **Hiding the rest of your screen from the model:** run with `--privacy-shield` (or `HUSH_PRIVACY_SHIELD=1`). Only the foreground window and windows titled Claude, Gemini, Antigravity or Hush stay sharp (change the list with `HUSH_SHIELD_KEEP=Word1,Word2`). If the agent seems to "not see" something, the window it needs may not be in the foreground or the keep list. It is a best-effort blur, not a guarantee: close private windows before a run.
- **Staying inside a free quota:** set `HUSH_DAILY_CALL_LIMIT` (and/or `--max-calls`, `--max-tokens`) to a bit under your provider's free limit; Hush warns at 80% and stops with exit `9` instead of failing with quota errors mid-build. Hush has no built-in limits or prices because they differ per model and change.
- **Phone Yes/No buttons missing:** they appear only for yes/no questions when `NTFY_TOPIC` is private (16+ characters and not `hush`, `test`, `alerts` and similar well-known names) and `HUSH_PHONE_APPROVE` is not `0`. Generate a topic with `python -c "import secrets; print('hush-'+secrets.token_hex(16))"`. A topic is a shared secret: anyone who knows it can read Hush's prompts.
- **Taking over (Ctrl+Alt+P):** pauses before the agent's next click or keystroke (not just at the end of a step); press it again to resume. Ctrl+Alt+K still stops the run while paused.
- **Controls:** Pause waits for the end of the current step. Stop works like Ctrl+Alt+K. A message you send is read at the agent's next step; an answer goes to the question it is waiting on.

