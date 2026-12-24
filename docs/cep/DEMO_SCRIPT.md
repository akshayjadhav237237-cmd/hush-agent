# Hush Live Demo Script (CEP)

**Primary slot:** 5 minutes (reproducible, live API engine or labeled Demo mode).
**Compressed slot:** 3 minutes (included at the bottom).
**Version covered:** `0.9.0` (`agent/core/version.py`).

## Ground Rules

1. **Always announce the active mode.** Say out loud whether you are running **API only** (real Gemini API build), **Demo mode** (simulated desktop), or **Fallback browser mode** (`app.html?demo=1`). Never imply one is another.
2. **Keep secrets off screen.** Do not open Credentials in Settings, print `.env`, or display `GEMINI_API_KEY` in a terminal.
3. **Do not run the live desktop engine on stage** until the `0 of 8` physical human-verified desktop checks in `verification/real_desktop_results.json` have been completed with a human present.
4. **Show one honest limitation.** Stating what Hush cannot guarantee builds more trust than pretending a pre-1.0 build has no gaps.

## Pre-Flight Checklist (Run 1 Hour Before)

- [ ] Clean data folder (`HUSH_HOME`) prepared, or one previously finished run present so **History** and **Verify audit** have data.
- [ ] Verify automated tests pass (optional terminal check before going live):
  ```bash
  cd agent && python -m pytest tests/ -q
  ```
- [ ] If running **API engine** live: `GEMINI_API_KEY` is set in the environment and `python orchestrator.py --preflight` reports a green model check.
- [ ] Open a **fallback tab** in advance: `app.html?demo=1` (works in the browser with no server and no API key).
- [ ] Browser zoom at `125%`, notifications off, bookmarks bar hidden, screen resolution `1920x1080`.
- [ ] Confirm exit-code cheat sheet is ready if asked (`0` OK, `2` failsafe, `3` kill hotkey, `4` max steps, `5` model/timeout, `8` stuck, `9` budget cap).

---

## Reproducible 5-Minute Script

### 0:00 – 0:45 | Context and Mode Check
- **Action:** Show the **Run** tab in the dashboard (or terminal ready in `agent/`).
- **Say:**
  > "This is Hush `0.9.0`. It is pre-1.0, Apache 2.0 software. Today I am running in **API only** mode *(or Demo mode — match what is on screen)*. It uses the official Gemini API inside an isolated project folder, with `gemini-3.5-flash-lite` as default and `gemma-4-26b-a4b-it` as fallback."
- **Point out:** The prompt input box and optional budget controls (`--max-calls`, `--max-tokens` in CLI or Settings).

### 0:45 – 2:15 | Start a Run and Show Quiet Execution
- **Action:** Enter a small, fast idea (for example: `"a single-file HTML countdown timer with start, pause, and reset"`). Press **Start run** — or run via CLI:
  ```bash
  python orchestrator.py --engine api --max-calls 15 "a single-file HTML countdown timer with start, pause, and reset"
  ```
- **Action:** Wait **5 full seconds** without clicking or talking.
- **Say:**
  > "That quiet is intentional. Most agents either interrupt every step or run without limits. Hush works quietly until it needs a decision, hits a safety gate, or finishes."
- **Point out:** Live **Status**, **Activity** feed, and usage meter counting calls/tokens toward the cap (`exit 9` if reached).

### 2:15 – 3:00 | Mid-Run Control (Pause, Note, Resume)
- **Action:** Press **Pause**. Type a short note in **Tell Hush something** (e.g., `"add a 1-minute preset button"`). Press **Resume**.
- **Say:**
  > "I can pause, redirect, or stop at any time. In desktop mode on Windows, `Ctrl+Alt+P` pauses and `Ctrl+Alt+K` kills immediately with exit code 3."
- **If `Hush needs you` appears:** Read the question aloud and answer it. Explain that timeouts fail closed with exit code `5`.

### 3:00 – 4:15 | Completion, Report, and Audit Verification
- **Action:** When the run finishes (exit code `0`), open the **Run report** and **What it built**.
- **Action:** Switch to **History**, select the run, and click **Verify audit**. Wait for the green hash-chain verification badge.
- **Say:**
  > "Every action is appended to `audit.jsonl` with a SHA-256 chain link and secret redaction. Clicking Verify audit recomputes the chain from the genesis hash."
- **Honest caveat (say clearly):**
  > "This log is tamper-evident, not tamper-proof. Anyone with write access to the disk can rewrite the whole file. And the command allowlist is a guardrail, not an OS sandbox."

### 4:15 – 5:00 | Verification Status and Close
- **Action:** Show `verification/real_desktop_results.json` or the status slide.
- **Say:**
  > "Hush has 91 unit test files that check the safety gates, audit log, server auth, and API engine. On the desktop side, all 8 checks in `verification/real_desktop_results.json` ran without a human present — so physical human-verified desktop runs are `0 of 8`. Finishing those runs on real Windows hardware is our next step."
- **Close:** Invite questions.

---

## Compressed 3-Minute Cut

| Window | Action | Key Line |
| --- | --- | --- |
| 0:00–0:30 | Open **Run** tab, name mode explicitly. | "Hush `0.9.0`, Apache 2.0, pre-1.0. Running in [mode]." |
| 0:30–1:30 | Start run (or play pre-recorded API run). Stay silent 5 seconds. Pause, leave note, resume. | "Routine steps stay quiet; you stay in control." |
| 1:30–2:30 | Open finished **Run report**, go to **History**, click **Verify audit**. | "Tamper-evident SHA-256 chain, not tamper-proof. Allowlist is not a sandbox." |
| 2:30–3:00 | State verification count and close. | "91 test files; `0 of 8` physical human-verified desktop runs so far." |

---

## Fallback Plan (If Network, Quota, or UI Stalls)

| Failure | Immediate Action | What to Say |
| --- | --- | --- |
| Model API returns 429 / quota error / timeout | Stop waiting after 15 seconds. Switch to the **fallback tab** (`app.html?demo=1`). | "The live API call stalled, so I am switching to the browser-only simulated mode (`app.html?demo=1`). It needs no server or key." |
| Model hits `--max-calls` cap (exit code `9`) | Show the exit message on screen. Do not hide it. | "That is the usage meter doing its job: exit code 9 stops cleanly at the budget cap, and `--resume latest` continues later." |
| Local server crashes or port fails | Reload the fallback tab (`app.html?demo=1`). Keep the terminal output visible only if no secrets are printed. | "The local control server stopped; switching to the static simulated dashboard." |
| Accidental sensitive data appears on screen | Stop screen sharing immediately. After the session, rotate any exposed key per `SECURITY.md`. | "A private value appeared on screen; pausing sharing to clear it." |
| Presenter asks to show the live Windows desktop engine | Decline to run it live unless verified beforehand. Show `verification/real_desktop_results.json` instead. | "The live desktop engine has `0 of 8` physical human-verified runs, so I will not fake a live demo of it today." |

## Post-Demo Reset

- Stop the control server if started for the presentation.
- If a temporary `HUSH_HOME` was created, archive or delete it after saving any run you want to keep.
- If any key was shown on screen, rotate it immediately.
