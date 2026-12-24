---
title: Troubleshooting
description: Fixes for the most common problems with setup, the control panel, runs and the desktop engine.
section: Help
order: 1
---

Start with the **Setup** tab. Each check names what is missing and how to fix it. If that does not solve it, find your symptom below.
Still stuck? Press **Help**, then **Copy diagnostics**, and [ask for help](/support/).

## Setup checks

| Check on the Setup tab | If it fails |
| ---------------------- | ----------- |
| Gemini API key | Paste your key in Settings. A free key is available at aistudio.google.com |
| Browser automation library (Playwright) | Run `pip install -r requirements.txt` in the `agent` folder |
| Google Chrome | Install Google Chrome. If it is installed in an unusual place, set `HUSH_CHROME_PATH` to its full path |
| Signed in to Claude and Gemini | Press **Open sign-in window** and sign in to both sites. Logins can expire, and the check warns after 30 days |
| Antigravity (the coding agent) | Install Antigravity, or add it to your `PATH` |
| Graphify (code map) | Optional. Run `uv tool install graphifyy` (two `y`s) |
| Running on your normal desktop | Real runs need the regular logged-in Windows desktop, not a remote or service session |

In **API only** mode only the Gemini key is required. The other checks show as optional.

## The control panel will not open

**"Address already in use" or nothing loads.** Another program is using port 8765. Pick another port, then start again.

In Windows Command Prompt:

```bash
set HUSH_PORT=8766
python -m server.app --open
```

In Windows PowerShell:

```bash
$env:HUSH_PORT = "8766"
python -m server.app --open
```

On macOS or Linux:

```bash
HUSH_PORT=8766 python -m server.app --open
```

**A "Forbidden" page when I use a name or an IP address.** Hush answers only to its own computer by default, to block attacks
from web pages. If you reach it by another name (for example behind a proxy), add that name to `HUSH_ALLOWED_HOSTS`.

**A sign-in screen appears.** The server was started with `HUSH_ACCESS_TOKEN`. Enter that token. Sessions last 12 hours and end when
the server restarts.

**The server stops with a message about an access token.** You set `HUSH_HOST` to something other than your own computer, or the
token is shorter than 16 characters. Set a long random `HUSH_ACCESS_TOKEN`. See [Protect your server](/docs/protect-your-server/).

**"Too many requests".** You hit a rate limit (for example, more than 10 sign-in attempts in 5 minutes). Wait a few minutes and try again.

## A run stopped

Open the run in **History** and read its **Run report**. The report says how it ended and what to do next. The exit code in the
console is explained here:

| Code | What it means | What to do |
| ---- | ------------- | ---------- |
| 0 | Finished | Open the result. Done |
| 1 | An error | Read the report. Fix the cause, then **Resume** |
| 2 | **Failsafe** (mouse in the top-left corner) | You or something moved the mouse there. Run again |
| 3 | **Stopped** with `Ctrl+Alt+K` or Stop | Resume when ready |
| 4 | Used all its steps | Raise the **Step limit** in Settings, then resume |
| 5 | The model failed, or a question was not answered in 10 minutes | Check the key and the model test. Answer questions promptly, or raise `HUSH_ASK_HUMAN_TIMEOUT` |
| 6 | Not an interactive desktop | Start Hush from your normal Windows session, not a service, scheduled task or remote session |
| 7 | Kill test timeout | The kill-switch self-test saw no key press in time |
| 8 | **Stuck**: it repeated itself or kept failing | See below |
| 9 | **Budget limit**: `--max-calls` or `--max-tokens` reached | Raise the cap in Settings or CLI, then resume |

### "Stuck"

Hush stops when it notices it is going in circles, instead of burning your credits. Read the report's last steps to see what it
kept trying. Then do one of these:

1. Send a **note** that says what to do differently, then **Resume**.
2. Make the brief more specific and start a new run.
3. If it keeps failing on the same page or button, see "A selector is stale" below.

### The model says "503" or "unavailable"

That is the model service being busy. Wait a few minutes and press **Test the model** again. If it persists, open Settings and choose
another model. This is common on free keys during busy hours.

### The model says "quota" or "rate limit"

Your key has run out of free quota for now. Wait for the quota to reset, use another model, or use a key on a billing-enabled project.

### A usage limit on Claude or Gemini

If a service says a limit is reached and when it resets, Hush waits for the reset (up to 6 hours) and then continues. Press **Stop** to
end the wait. Hush does not try to get around limits.

## Desktop engine

**A step fails on one page or button.** The website probably changed and its selector is stale. Run this and keep the output:

```bash
python orchestrator.py --doctor-ui
```

It checks the Claude and Gemini pages live and says which selector no longer matches. Open an [issue](/support/) with the output.
It contains no keys.

**Antigravity types into the wrong place.** Run `python orchestrator.py --calibrate` to record where its input box is. Windows
display scaling can also move things: set the screen scale to 100% or 125%, and keep Antigravity on your main monitor.

**Chrome will not start in a container or CI machine.** Chrome cannot use its sandbox as the Linux `root` user, and Hush turns the sandbox off
automatically then. On a locked-down machine, set `HUSH_CHROME_NO_SANDBOX=1`. If Chrome is slow to start, raise
`HUSH_CHROME_START_TIMEOUT` (seconds).

**It says I am logged out.** Press **Open sign-in window** and sign in again. Sign in to both Claude and Gemini.

**Background mode did nothing.** It needs a first sign-in done through **Open sign-in window**. After that, the browser runs hidden and
Antigravity is minimized.

**I cannot stop it.** Press `Ctrl+Alt+K`, or move the mouse to the top-left corner of the screen. Both end the run within moments.

## API engine

**"Add your Gemini API key in Settings first."** Paste the key in Settings, or set `GEMINI_API_KEY` before starting the server.

**It could not install a package.** On purpose. The API engine may run only a short list of commands (such as `git`, `npm`, `node`
and `python`) inside its own folder. It cannot `pip install`, `curl` or `git push`. Ask for a project with no extra downloads, or
install dependencies yourself after downloading the zip.

**The build is incomplete or broken.** The model decides when it is finished, and Hush refuses an empty or broken finish up to
twice. Models still make mistakes. Read the run report's **What it wrote**, write a fuller brief, and run again. See the
[API engine guide](/docs/api-engine/).

**I started a second run and my files were gone.** Each API run starts in a fresh, empty folder. Download the zip first, and write a
fuller brief for the next run.

## Docker

**The container exits at once.** Check `docker compose logs`. Usually `HUSH_ACCESS_TOKEN` is missing or shorter than 16 characters.

**"Permission denied" writing to `/data`.** The container runs as user ID 10001. If you replaced the volume with a folder on your
computer, give that folder to that user: `sudo chown -R 10001:10001 ./hush-data`.

## Reporting a problem

1. Open **Help** and press **Copy diagnostics**. It holds versions, your settings and the result of each setup check. It never holds
   API keys, your idea text or file contents.
2. Open an issue with the link in the footer, and paste the diagnostics in.
3. Say what you did, what you expected and what happened.

Security problems go to [Security](/security/), not a public issue.
