# Desktop run sheet (one page)

Run **from a normal Start-menu PowerShell window** on your logged-in Windows 11 desktop (`desktop=Default`, **not** an IDE, agent, or remote shell). Use **dedicated test accounts** for Claude and Gemini.

> **Safety first:** Steps 4, 6, 7, 8, and 9 can take over the mouse, keyboard, or open windows. **Hands off the mouse and keyboard** while they run. To stop immediately, press **`Ctrl + Alt + K`** (exit `3`) or move the mouse to the **top-left corner `(0, 0)`** (exit `2`).

## Setup (once per PowerShell window)

```powershell
cd C:\path\to\hush-agent\agent
# The default model is gemini-3.5-flash-lite. To run Gemma 4 as the main model instead:
# $env:GEMMA_MODEL = "gemma-4-26b-a4b-it"
```

Verify `GEMINI_API_KEY` is already set **without printing it**:

```powershell
"GEMINI_API_KEY set: " + [bool]$env:GEMINI_API_KEY
```

---

## Step-by-step checks

| # | Command | What it does | What "good" looks like | If it fails, paste back |
| :-: | --- | --- | --- | --- |
| 0 | `python orchestrator.py --browser brave --import-profile` *(optional; Chrome is default, or set `HUSH_BROWSER=brave`)* | Copies login files (never passwords or cookie values) from your local browser profile to `%LOCALAPPDATA%\Hush\<browser>-profile` so you may already be signed in | Selected source profile folder name + no `logged out` errors | Output (or skip and use step 4 `--login`) |
| 1 | `python orchestrator.py --selftest basic` | Checks interactive desktop, DPI/resolution, clipboard, screenshot, selected browser (`HUSH_BROWSER` / `--browser`), Antigravity, Graphify, key presence | **8/8 PASS**, exit `0` | Console output + newest `verification/selftest_*.json` |
| 2 | `python orchestrator.py --selftest model` | Tests text, tool calls, and vision against the configured model (falls back on 503/404) | **3/3 PASS** (or `WARN` on 503 fallback), exit `0` | Output; retry with `--model gemini-3.5-flash-lite` |
| 3 | `python orchestrator.py --selftest browser` *(alias: `chrome`)* | Launches the isolated browser on `127.0.0.1:9222` (`%LOCALAPPDATA%\Hush\<browser>-profile`) and connects over CDP | All checks PASS, browser closes, exit `0` | Output (check no stale Hush browser locks the profile) |
| 4 | `python orchestrator.py --login` | Opens the visible isolated browser so **you** sign in (incl. 2FA/CAPTCHA) to Claude and Gemini | Both sites signed in; press Enter to close | Any login/profile-lock error |
| 5 | `python orchestrator.py --selftest claude` | Verifies Claude DOM selectors and a round-trip prompt using saved login | PASS, exit `0` | Output + run `python orchestrator.py --doctor-ui` |
| 6 | `python orchestrator.py --selftest gemini` | Verifies Gemini DOM selectors and a round-trip prompt using saved login | PASS, exit `0` | Output + run `python orchestrator.py --doctor-ui` |
| 7 | `python orchestrator.py --calibrate` | Lets you hover over Antigravity's chat box & editor to save `config/calibration.json` | Writes physical pixel coords, exit `0` | Output + display scale (`100%`/`125%`/`150%`) & monitor count |
| 8 | `python orchestrator.py --selftest antigravity` | Opens Antigravity on a scratch folder, sends a harmless prompt, verifies `hello.txt`, closes | `hello.txt` created & window closed, exit `0` | Output + screenshot of Antigravity layout (no secrets) |
| 9 | `python orchestrator.py --selftest killtest` | Waits 60 s for `Ctrl+Alt+K` or mouse to `(0, 0)` (no clicks/browser) | `Ctrl+Alt+K` → exit **`3`**; corner `(0, 0)` → exit **`2`** (`< 1 s` latency) | Outcome + latency from `verification/selftest_*.json` |
| 10 | `python orchestrator.py --selftest killtest gate` | Blocks inside the real approval gate to verify abort paths | `Ctrl+Alt+K` → **`3`**, corner → **`2`**, `n` → `0` denied, `y` → `0` approved | Outcome + exit code |
| 11 | `python orchestrator.py "A single-page to-do app with local storage"` | Supervised full desktop build (watch the screen; test `Ctrl+Alt+K`, `(0,0)`, usage-limit wait) | Exit **`0`**, `runs/<id>/REPORT.md` written, audit verifies | Run `scripts/collect-diagnostics.ps1` and attach zip |
| 12 | `python orchestrator.py --engine api --max-steps 30 "a small CLI todo app in Python with tests"` | Live API-only build (no browser/mouse); verifies fallback & generated pytest tests | Exit **`0`**, `runs/<id>/project/` tests pass | `REPORT.md` + redacted diagnostics zip |

---

## Exit codes

| Code | Meaning |
| :-: | --- |
| `0` | Finished (`EXIT_OK`) |
| `1` | Error / bad flags / missing config (`EXIT_ERROR`) |
| `2` | Mouse-corner failsafe `(0, 0)` (`EXIT_FAILSAFE`) |
| `3` | Kill hotkey `Ctrl+Alt+K` (`EXIT_KILL`) |
| `4` | Max step limit reached (`EXIT_MAX_STEPS`) |
| `5` | Model failure or human-gate timeout/EOF (`EXIT_MODEL_FAILURE` / `EXIT_HUMAN_TIMEOUT`) |
| `6` | Refused outside interactive `Default` desktop (`EXIT_NO_INTERACTIVE_DESKTOP`) |
| `7` | `--selftest killtest` timed out (`EXIT_KILLTEST_TIMEOUT`) |
| `8` | Stuck / progress guard stopped the run (`EXIT_STUCK`) |

## Collect one safe zip to share

```powershell
powershell -ExecutionPolicy Bypass -File ..\scripts\collect-diagnostics.ps1
```

This creates a single redacted `.zip` with OS/tool versions, boolean env-var flags (**never values**), the last run's `REPORT.md` and redacted audit tail, and recent `verification/*.json` files. It never includes `.env*` files.
