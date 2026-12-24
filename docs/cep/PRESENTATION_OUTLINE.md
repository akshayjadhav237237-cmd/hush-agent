# Hush Presentation Outline

**Target slot:** 12 minutes talk + 3 minutes Q&A (a 3-minute compressed cut is included at the end).
**Version covered:** `0.9.0` (`agent/core/version.py`).
**Rule:** Every claim matches what exists in the repository today. Unverified items are labeled as unverified.

## Time Budget (12 Minutes)

| Slide | Topic | Duration | Cumulative |
| --- | --- | --- | --- |
| 1 | Title and scope | 0:30 | 0:30 |
| 2 | The problem | 1:00 | 1:30 |
| 3 | Core idea | 0:45 | 2:15 |
| 4 | System architecture | 1:15 | 3:30 |
| 5 | Dual execution engines | 1:00 | 4:30 |
| 6 | Safety gates and exit codes | 1:15 | 5:45 |
| 7 | Audit chain and privacy shield | 0:45 | 6:30 |
| 8 | Honest verification status | 1:00 | 7:30 |
| 9 | Cost, quotas, and limits | 0:45 | 8:15 |
| 10 | Live demo flow | 2:30 | 10:45 |
| 11 | Roadmap | 0:45 | 11:30 |
| 12 | Summary and open questions | 0:30 | 12:00 |

---

## Slide-by-Slide Outline

### Slide 1: Title and Scope (0:30)
- **Visual:** Clean title card. "Hush — Builds quietly. Speaks only when it must." Version `0.9.0`. Apache 2.0 badge. Presenter name (`[OWNER: Full name, department/institution]`). No third-party company logos.
- **Bullets:**
  - Open-source agent that builds a software project from a plain text description.
  - Pre-1.0 software (`0.9.0`), Apache 2.0 license.
  - Built in the open by Akshay Jadhav.
- **Speaker notes:** State what Hush is in one sentence. Mention immediately that it is pre-1.0 software and that this talk will separate what is tested from what is not yet verified on real hardware.

### Slide 2: The Problem (1:00)
- **Visual:** Two-column contrast diagram. Left: "Always asks" (approval fatigue, user clicks yes blindly). Right: "Never asks" (silent loops, wasted quota, unreviewed changes).
- **Bullets:**
  - AI coding agents today interrupt too often or run without guardrails.
  - When something goes wrong, most setups leave no verifiable record of what happened.
  - Non-expert builders on Windows often copy-paste prompts between Claude, Gemini Deep Research, and an editor by hand.
- **Speaker notes:** Give one concrete example of copy-pasting between chat and editor tools or hitting a stuck loop. Frame the missing piece as supervision, not raw model capability.

### Slide 3: Core Idea (0:45)
- **Visual:** Simple three-state flow: `Work quietly` -> `Ask only when required` -> `Leave proof`.
- **Bullets:**
  - Work without chatter during routine steps.
  - Stop and ask only for sign-ins, keys, approvals, unrecoverable errors, or stuck states.
  - Record every step in a SHA-256 hash-chained audit log and end with a plain-language report.
- **Speaker notes:** Emphasize the design principle: interruption should be rare enough that a human actually reads the question when it arrives.

### Slide 4: System Architecture (1:15)
- **Visual:** Simplified version of the system diagram from [ARCHITECTURE_DIAGRAM.md](ARCHITECTURE_DIAGRAM.md).
- **Bullets:**
  - **CLI / Orchestrator** (`agent/orchestrator.py`, `agent/core/cli.py`): parses flags, loads pipeline config, runs the selected engine.
  - **Model client** (`agent/core/model_client.py`): default `gemini-3.5-flash-lite`, fallback `gemma-4-26b-a4b-it`, optional `openai` (`gpt-4o`).
  - **Control server** (`agent/server/app.py`): FastAPI backend with loopback-first security, token gate off-loopback, and per-client rate limiting.
  - **Web dashboard** (`src/`, React 19 + Vite 8): Run, History, Setup, Pipeline, Settings, and Replay views.
  - **Desktop overlay & notifications** (`agent/core/overlay_app.py`, `agent/core/notify.py`): Win32 click-through cursor, corner glass bar excluded from screenshots, and optional `ntfy` mobile alerts.
- **Speaker notes:** Walk top-to-bottom from user input to output artifacts in `agent/runs/`. Note that the control server talks to the dashboard over localhost by default and refuses wildcard binds without `HUSH_ACCESS_TOKEN`.

### Slide 5: Dual Execution Engines (1:00)
- **Visual:** Side-by-side comparison table.
- **Bullets:**
  - **Desktop engine** (`--engine desktop`, default, Windows 11): automates Claude for planning, Gemini Deep Research for research, Antigravity for coding, and Graphify for AST code mapping in a separate browser profile.
  - **API engine** (`--engine api`, cross-platform): uses only the official model API with confined tools (`list_files`, `read_file`, `write_file`, `run_cmd`, `notify_human`, `finish`). No desktop, no browser, no third-party chat scraping.
  - Why both exist: the desktop engine matches how solo builders actually combine chat tools, while the API engine works on any OS and avoids website Terms of Service conflicts.
- **Speaker notes:** Be explicit that scripting third-party chat pages may conflict with their terms of service. Point out that the API engine is the documented-API path and runs in Docker as well.

### Slide 6: Safety Gates and Exit Codes (1:15)
- **Visual:** Compact table of stop mechanisms and exit codes `0–9` from `agent/core/constants.py`.
- **Bullets:**
  - **Human controls:** `Ctrl+Alt+K` kill switch (polls at 20 Hz on Win32), mouse-corner failsafe (`(0, 0)`), `Ctrl+Alt+P` pause hotkey, overlay Stop/Pause buttons, phone replies via `ntfy`.
  - **Loop and stuck detection:** perceptual `dhash` loop breaker (`DEFAULT_MAX_DISTANCE = 4`, `DEFAULT_SAME_THRESHOLD = 3`, `DEFAULT_WAIT_THRESHOLD = 15`) plus alternating 2-step cycle detection and Graphify progress checks.
  - **Command allowlist** (`agent/core/command_safety.py`): permits only `git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, `cd`. Blocks chaining (`&&`, `||`, `|`, `;`), redirects, `pip install`, `git push`, `curl`, `wget`, and sensitive paths (`.env`, `.ssh`, `id_rsa`).
  - **Deterministic exit codes (`0–9`):** `0` OK, `1` error, `2` failsafe, `3` kill hotkey, `4` max steps (80), `5` model failure / human timeout, `6` no interactive desktop, `7` killtest timeout, `8` stuck, `9` budget cap reached.
- **Speaker notes:** State the key security caveat plainly: allowed tools like `python` and `node` execute code with the user's privileges. The command allowlist is an operational guardrail, **not** an OS sandbox.

### Slide 7: Audit Chain and Privacy Shield (0:45)
- **Visual:** Linear hash chain (`seed -> event 1 -> event 2 -> ... -> verify`) beside a blurred-window screenshot schematic.
- **Bullets:**
  - **Hash-chained audit log** (`agent/core/audit.py`): append-only `audit.jsonl` with SHA-256 chain linking and optional high-entropy per-session genesis seed (`audit.seed`).
  - **Secret redaction:** regex patterns strip Bearer tokens, JWTs, `AIza...`, `sk-...`, `ghp_...`, `AKIA...`, and similar values before writing. Clipboard and prompt bodies are suppressed unless `--log-text` is passed.
  - **Privacy shield** (`--privacy-shield`, `agent/core/privacy_shield.py`): blurs everything outside the foreground window and `HUSH_SHIELD_KEEP` titles (default: `claude`, `gemini`, `antigravity`, `hush`) before sending screenshots to the model API.
- **Speaker notes:** Clarify that the log is **tamper-evident**, not tamper-proof. Anyone with disk write access can rewrite the entire file from scratch. Also note the privacy shield works from window rectangles, so non-window notification toasts may not be masked.

### Slide 8: Honest Verification Status (1:00)
- **Visual:** Two-bar status table: Automated vs Physical Human-Verified.
- **Bullets:**
  - **Automated tests (verified):** `91` `test_*.py` modules under `agent/tests/` covering safety rules, audit chain, loop breaker, control server security, usage meter, and API engine.
  - **Desktop verification log** (`verification/real_desktop_results.json`): 8 recorded feature checks, all with `status: "PASS"`, **all with `human_present: false`**.
    - `3` `injected_input` (kill hotkey, mouse-corner abort, Notepad paste)
    - `2` `tool_automated` (clipboard transfer, Graphify stall)
    - `2` `in_memory_unit` (checkpoint resume, screenshot loop breaker)
    - `1` `http_probe` (ntfy HTTP 200 delivery probe)
  - **Physical human-verified desktop runs: `0 of 8`.**
  - **Not yet verified:** full end-to-end Windows build driving live Claude, Gemini Deep Research, and Antigravity; independent external security audit; outside user studies.
- **Speaker notes:** Do not rush this slide. Explicitly reading "0 of 8 physical human-verified desktop runs" demonstrates engineering honesty and gives reviewers an exact checklist of what still needs human testing.

### Slide 9: Cost, Quotas, and Limits (0:45)
- **Visual:** Usage meter flow showing 80% warning and 100% clean stop (exit code `9`).
- **Bullets:**
  - **No built-in pricing:** `UsageMeter` (`agent/core/usage_meter.py`) estimates cost only when the user supplies `HUSH_PRICE_IN_PER_M` and `HUSH_PRICE_OUT_PER_M`.
  - **Optional caps:** `--max-tokens` (`HUSH_TOKEN_LIMIT`), `--max-calls` (`HUSH_CALL_LIMIT`), plus daily cross-run caps in `usage_daily.json` (7-day rolling window).
  - **Clean stop on cap:** prints a warning at 80%; stops cleanly with exit code `9` at 100%. Resume with `--resume latest`.
  - **Rate-limit wait:** `agent/core/limits.py` supports interruptible waits (capped at `360` minutes) with kill/failsafe polling every second.
  - **Known limits:** Gemini Deep Research can take 20+ minutes in desktop mode (`--quick-research` skips it for testing); `api_engine.py` caps files at `300`, reads at `40,000` chars, writes at `200,000` chars.
- **Speaker notes:** Emphasize that free-tier Gemini keys work for testing and nothing is capped unless the user configures a limit.

### Slide 10: Live Demo Flow (2:30)
- **Visual:** Live dashboard or terminal screen (follow [DEMO_SCRIPT.md](DEMO_SCRIPT.md)).
- **Bullets:**
  1. Show mode label explicitly (`Demo mode` or `API only`).
  2. Start a small run and stay quiet for 5 seconds while it progresses.
  3. Pause, leave a mid-run note, resume.
  4. Answer one `Hush needs you` prompt.
  5. Open the finished report and click **Verify audit**.
- **Speaker notes:** Never pretend Demo mode is a live website run. If the network stalls, switch to the fallback browser tab (`app.html?demo=1`) and say out loud that it is simulated.

### Slide 11: Roadmap (0:45)
- **Visual:** Three-phase horizontal flow (Now -> Next -> Later).
- **Bullets:**
  - **Now (pre-1.0 verification):** Run the 8 desktop checks with a human present on physical Windows 11 hardware and record real artifacts and hashes.
  - **Next (hardening and usability):** Execute a full live Windows end-to-end build with dedicated accounts; run usability sessions with outside testers; test Docker API-engine deployments.
  - **Later (team readiness):** External security review, stronger OS-level sandboxing option, and broader evaluation of whether teams need shared pipelines and audit export.
- **Speaker notes:** Tie the roadmap directly back to Slide 8: verification comes before claiming production readiness.

### Slide 12: Summary and Open Questions (0:30)
- **Visual:** Minimal closing slide with repository URL and Apache 2.0 line.
- **Bullets:**
  - Hush (`0.9.0`) is an open-source supervisor for multi-step software builds.
  - Key strengths today: dual engines, layered guardrails, exit codes `0–9`, usage meter, privacy shield, and tamper-evident audit logs.
  - Key gap today: `0 of 8` physical human-verified desktop runs and no full live end-to-end Windows build check yet.
  - Repo: `https://github.com/akshayjadhav237237-cmd/hush-agent`
- **Speaker notes:** Invite specific feedback: which safety boundary would reviewers test first, and what evidence would make them trust an autonomous run?

---

## Q&A Preparation

| Likely Question | Honest Answer |
| --- | --- |
| Does the desktop engine work end to end right now? | Not independently verified yet. The unit tests (`91` files) pass and 8 automated/injected desktop checks exist, but `0 of 8` were run with a human present on physical hardware. |
| Is the command allowlist a real sandbox? | No. Allowed interpreters (`python`, `node`) can run arbitrary code with the user's privileges. It blocks obvious escapes, chaining, and sensitive paths, not malicious scripts. Use Docker or a disposable environment for untrusted work. |
| Why `gemini-3.5-flash-lite` as default instead of Gemma 4? | `gemini-3.5-flash-lite` responded more reliably during testing when Gemma 4 was busy. `gemma-4-26b-a4b-it` remains the automatic fallback and can be selected explicitly with `--model gemma-4-26b-a4b-it`. |
| Does scripting Claude and Gemini violate their Terms of Service? | It may. We document this in the README. Users who want only official API terms should use `--engine api`. |
| Can someone tamper with the audit log? | They can detect it, not stop it. `audit.jsonl` is tamper-evident via SHA-256 chaining. An attacker with full write access to disk could rewrite the whole file. |

---

## 3-Minute Compressed Cut

If the slot is shortened to 3 minutes, keep only 5 slides:
1. **Title + Problem** (0:30) — Slides 1 & 2 combined.
2. **Architecture + Dual Engines** (0:45) — Slides 4 & 5 combined.
3. **Safety Gates & Audit** (0:45) — Slides 6 & 7 combined (mention exit codes `0–9` and "not a sandbox").
4. **Honest Status** (0:30) — Slide 8 (`91` test files, `0 of 8` physical human-verified desktop runs).
5. **Quick Demo / Close** (0:30) — Show `Verify audit` on a finished run or fallback tab, then stop.
