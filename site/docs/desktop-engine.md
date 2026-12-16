---
title: The desktop engine
description: Drive Claude, Gemini Deep Research and Antigravity on your Windows desktop. Requirements, one-time setup, first supervised run.
section: Guides
order: 2
---

The **desktop engine** runs the full workflow with the tools many people already use: Claude plans, Gemini Deep Research
investigates, Antigravity builds, Graphify maps the code, and the orchestrator model (Gemini 3.5 Flash-Lite, with Gemma 4 as fallback) runs all of it.

> [!WARNING]
> **Read this first.**
> 1. **Not yet verified end to end.** Each part has tests and self-tests, but the whole workflow against the live sites has not been watched by a person yet. See [Known limitations](/docs/limitations/).
> 2. **Supervise your first run.** Keep your hands off the mouse and keyboard while Hush drives a window.
> 3. **Terms of service.** Scripting consumer chat pages can conflict with the provider's terms and may risk your account. Use accounts you own and may automate, and prefer a test account at first.

## Requirements

- Windows 10 or 11 (an interactive, logged-in desktop session; not a locked screen or a remote session that is closed)
- Python 3.10 or newer
- Google Chrome
- The Antigravity app
- Graphify (`uv tool install graphifyy`)
- A Gemini API key
- Accounts for Claude and Gemini that you are allowed to automate

Display scaling at 100% is recommended for your first run, because it avoids coordinate surprises. Hush is DPI-aware and
scales for other settings, but 100% is the best-tested.

## One-time setup

Open **Setup** in the control panel and work down the list. Every check explains what it found and how to fix it.

1. **Gemini API key.** Save it in Settings, then press **Test the model**.
2. **Playwright.** Installed with Hush's packages. You do not need `playwright install`, because Hush uses your own Chrome.
3. **Google Chrome.** Hush finds it automatically.
4. **Signed in to Claude and Gemini.** Press **Open sign-in window**. A dedicated Chrome window opens (separate from your normal Chrome, with its own profile at `%LOCALAPPDATA%\Hush\chrome-profile`). Sign in to both sites there, including any 2FA, then press <kbd>Enter</kbd> in the small console window.
5. **Antigravity.** Hush looks for the installed app. If it cannot find it, the fix text on that line says what to do.
6. **Graphify.** Optional but recommended. Hush looks in your `PATH` and in the usual install folders.

## Test one piece at a time

From the `agent` folder, each command checks one thing and prints PASS, FAIL or SKIP with a fix hint:

```bash
python orchestrator.py --doctor              # environment and capabilities
python orchestrator.py --selftest basic      # desktop, DPI, clipboard, screenshot, installed apps, key
python orchestrator.py --selftest model      # text, tool calls and vision with your key
python orchestrator.py --selftest chrome     # the dedicated Chrome starts and Hush can connect
python orchestrator.py --selftest claude     # sends a test prompt (you sign in first)
python orchestrator.py --selftest gemini     # same for Gemini
python orchestrator.py --selftest antigravity
python orchestrator.py --doctor-ui           # are the page selectors still valid?
```

If `--doctor-ui` reports a selector as `STALE`, a website changed. See [Troubleshooting](/docs/troubleshooting/).

## Your first supervised run

1. Choose **Real, visible** on the Run tab.
2. Describe a small project: "A single-page to-do app with local storage".
3. Press **Start run** and watch. The Live view shows what the agent sees, with the element it is about to click outlined.
4. Answer any **Hush needs you** card. Logins and CAPTCHAs are always yours to do.

## No hard-coded coordinates

Hush finds buttons and boxes by reading the page's structure and Windows UI Automation first, and falls back to looking at a
screenshot only if that fails. Antigravity can still need a one-time calibration (`--calibrate`) on some setups. If clicks land in the
wrong place, calibrate and check display scaling.

## Stopping

- **Stop** in the control panel.
- <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>K</kbd> anywhere on the desktop. (Windows blocks hotkeys while an elevated window has focus or on the lock screen.)
- Slam the mouse into the **top-left corner** (the PyAutoGUI failsafe).

Hush closes the browser and any app windows it started, and keeps everything it saved so far, so you can resume.

## Running while you work

Want your screen back? See [Background mode](/docs/background-mode/).
