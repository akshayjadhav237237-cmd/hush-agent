# AUDIT FIX STATUS REPORT: HUSH PROJECT

**Target Repositories & Branches:**
- `jolly-hawking` on branch `audit-fix` (Fix Commit: `4bf5f31`)
- `hush-landing-v2` on branch `audit-fix-site` (Fix Commits: `4c2b2db`, `a0abe23`)
- `hush-sync` on branch `sync-after-report` (Post-Control-Panel Audit Sync `S1`–`S9`)
- `hush-real` on branch `fix-ask-human-notty` (branched from `fix-cleanup-prompttools` at `27de727`, adding fail-closed `Notifier.ask_human()` reader and `RunManager._pending_question()` backward gate scan)
**Date:** December 8, 2026 (initial audit remediation: November 17, 2026; `sync-after-report`: December 5, 2026; `fix-real-workflow`: December 7, 2026)  
**Status:** Post-Report Audit Sync & Hardening Closures Complete (Fail-Closed `ask_human()`, `_pending_question()` Backward Scan, & Prior Closures **FIXED** with mocked tests; 0 Human-Run Evidence; `TOTAL_VERIFIED_COUNT = 0`)

---

## 1. Executive Summary of Audit Remediation

Following the comprehensive independent audit detailed in `docs/audit/AUDIT_REPORT.md`, all 43 CRITICAL (10) and HIGH (33) findings were formally assigned to dedicated subsystem engineering owners (F1–F8), subjected to independent QA verification (Q1–Q3), reconciled on `hush-sync` (`sync-after-report`) across tracks `S1`–`S5` and `S9` following the Control Panel merges (`#9`, `#10`), and completed on `fix-real-workflow` following PR #11 (`feat/real-workflow`) across `R1`–`R9`.

- **Total Assessed Critical + High Findings:** 43 findings (10 Critical, 33 High)
- **FIXED:** **39 findings** (90.7% — 8 Critical, 31 High; `I-013` is now **FIXED** on `fix-real-workflow` via `generate_genesis_seed()` wired in `agent/core/cli.py:331-338` -> `AuditLog(..., genesis_seed=...)` and `audit.seed`, while preserving legacy unseeded `verify_chain()` backward compatibility; DPAPI/TPM/remote-syslog signing remains out-of-scope)
- **PARTIAL (Deferred):** **0 findings** (0%)
- **DISPUTED (Documented Platform / OS Boundary):** **2 findings** (4.7%) — `I-001` (Win32 UIPI/UAC Secure Desktop OS limitation) and `I-009` (Allowlist operational filter boundary vs OS virtualization container).
- **OPEN (Preserved Git History):** **2 findings** (4.7%) — `F-001` and `C-002`. Both items exist strictly within historical git commits on `origin/main` / `real-desktop`. In accordance with Hard Rules (*"Do not rewrite git history. Do not delete branches"*), historical commits were intentionally not rewritten. Zero secrets, tokens, or competition acronyms exist in the working trees.
- **Medium / Low Follow-Ups & `S1`–`S5` / `S9` / `fix-real-workflow` Items:**
  - `S1`–`S5` delivered expanded secret redaction (`audit.py`), pipeline artifact-dependency validation (`pipeline.py`, `pipeline.json`), control-server step bounds & secret scrubbing (`runner.py`, `app.py`, `SettingsView.tsx`, `ControlApp.tsx`), exact server dependency pins & `site-build.yml` CI workflow (`requirements.txt`), and strict `physical_human` verification provenance (`generate_verification_data.py`, `real_desktop_results.json`, `verification.ts`, `QA_REPORT.md`).
  - `S9` fixed `C-006` (untracked `qa/secret_scan_results.json` from git index while preserving it on disk), fixed `H-008` (HTTP security response headers in `vercel.json`), and synced `.env*` (`.gitignore`) and `"license": "Apache-2.0"` (`package-lock.json`) from `jolly-hawking`.
  - `C-005` (Medium) is **FIXED** (all `file:///c:/Users/...` hyperlinks converted to repository-relative links across `README.md`, `docs/ARCHITECTURE_MAP.md`, `docs/TROUBLESHOOTING.md`, and `docs/QA_REPORT.md`; `0` `file:///` links remain); `A-012` (Medium) is now **FIXED** on `fix-real-workflow` (`AntigravityDriver` accepts `kill` from `cli.py:488-497`, and `wait_completion()` uses `interruptible_sleep` + live corner `check_failsafe()` + `is_killed()` re-check before `ask_human()`).
- **Unit Test Suite:** Expanded from 285 (`audit-report`) to 348 (`4bf5f31`, 39 files), **391** (`sync-after-report`, 41 files), **531** (`fix-real-workflow`, 47 files), **537** (`fix-kill-escalation`, 48 files), **542** (`fix-cleanup-prompttools`, 48 files), and **548 tests collected across 48 files** in `agent/tests/` on `fix-ask-human-notty` (mocked / synthetic unit coverage; `8` checks in `agent/tests_real/` still have no human-run evidence yet).
- **Command Safety (`4bf5f31` baseline):** 76 out of 76 adversarial command injection and bypass attacks blocked.
- **Live Interruption (`4bf5f31` baseline):** Live `KeyboardInterrupt` test confirms immediate termination in **0.0012s** with 0 retries and 0 sleep calls.
- **Licensing:** Harmonized to Apache 2.0 across root `LICENSE`, `package.json`, `package-lock.json`, `README.md`, and all frontend component copy in both repositories.

---

## 2. Status Counts by Severity

### Critical & High Audit Baseline (43 Findings)

| Severity Level | Total Assigned | FIXED | PARTIAL (Deferred) | DISPUTED (By-Design/OS) | OPEN (History Preserved) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **CRITICAL** | **10** | **8** | **0** | **1** (`I-009`) | **1** (`F-001`) |
| **HIGH** | **33** | **31** | **0** | **1** (`I-001`) | **1** (`C-002`) |
| **TOTAL** | **43** | **39** | **0** | **2** | **2** |

### Tracked Medium/Low Follow-Ups & `sync-after-report` Streams (`S1`–`S5`, `S9`)

| Category | Tracked Items | FIXED | PARTIAL | DEFERRED |
| :--- | :---: | :---: | :---: | :---: |
| **Audit Report Medium / Low (`A-012`, `C-005`, `C-006`, `H-008`)** | **4** | **4** (`A-012`, `C-005`, `C-006`, `H-008`) | **0** | **0** |
| **New `sync-after-report` Streams (`S1`–`S5`, `S9` Hygiene)** | **6** | **6** (`S1`–`S5`, `S9`) | **0** | **0** |

---

## 3. Detailed Finding Resolution Matrix

### 🔴 Critical Findings (10)

| ID | Title & Location | Owner | Status | Regression Test / Evidence | Commit |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **A-001** | Tool retry loop swallows `KeyboardInterrupt` / `SystemExit`<br>`agent/core/loop.py:269-270` | F1 | **FIXED** | `test_loop_keyboard_interrupt_raises_immediately`<br>`test_loop_system_exit_raises_immediately`<br>Live test: bubbles up in 0.0012s, 0 retries, 0 sleep | `4bf5f31` |
| **B-001** | `git -c` command execution allowlist bypass<br>`agent/core/command_safety.py:215-243` | F2 | **FIXED** | `test_b001_git_config_flag_bypass`<br>`test_b001_git_subcommand_allowlist`<br>`test_git_token_level_restrictions` | `4bf5f31` |
| **B-002** | Mid-token quote fragmentation sensitive path bypass (`type ."env"`)<br>`agent/core/command_safety.py:136-139, 291-295` | F2 | **FIXED** | `test_b002_quote_fragmented_sensitive_files`<br>`test_quote_normalized_sensitive_files` | `4bf5f31` |
| **C-001** | Active `VERCEL_OIDC_TOKEN` JWT stored in `.env.local`<br>`hush-landing-v2/.env.local:2` | F3 | **FIXED** | File permanently deleted from disk (`Test-Path` returns False). Both `.gitignore` and `.vercelignore` ignore `.env*` | `4bf5f31`<br>`4c2b2db` |
| **D-001** | Hardcoded `D:\anaconda3` path in `pyvenv.cfg`<br>`agent/.venv/pyvenv.cfg:1-5` | F5 | **FIXED** | `pyvenv.cfg` sanitized to local Python environment; `.venv/` added to root `.gitignore`; 348 unit tests pass | `4bf5f31` |
| **F-001** | Competition acronym "ECSoC" in git commit `7d2e637`<br>`.git/logs/HEAD:commit 7d2e637` | F7 | **OPEN** | Preserved per hard rule (*Do not rewrite git history*). `git grep -i ecsoc` returns 0 matches in working tree code | Stored in history |
| **I-002** | Kill switch is cooperative rather than preemptively checked<br>`agent/core/killswitch.py:57-75`, `loop.py:63` | F1 | **FIXED** | `test_killswitch_callbacks_invoked_on_trigger`<br>`test_loop_kill_switch_tripped_after_tool_call`<br>`test_loop_cooperative_cancel_check_passed_to_tool` | `4bf5f31` |
| **I-007** | Advisory prompt instruction vs programmatic human escalation<br>`agent/core/prompts.py:108-115`, `desktop_tools.py:14-25` | F5 | **FIXED** | `test_mandatory_escalation_rules_and_safety_guardrails`<br>`test_desktop_tools_safety_policy_escalation` | `4bf5f31` |
| **I-009** | Command allowlist is operational filter, cannot close code execution by design<br>`agent/core/command_safety.py:19-33` | F2 | **DISPUTED** | By-design boundary documented in `README_LIMITATIONS`, `README.md:430`, `docs/SECURITY.md:105-114`. Verified via `test_i009_commands_allowed_by_design` | `4bf5f31` |
| **J-001** | Advertised offline demo `--demo` crashes without `GEMINI_API_KEY`<br>`agent/core/cli.py:223-241`, `README.md:298` | F4 | **FIXED** | `test_main_demo_missing_gemini_api_key_exits_error`<br>`test_demo_help_text_states_gemini_api_key_required` (exits 1 cleanly) | `4bf5f31` |

---

### 🟠 High Severity Findings (33)

| ID | Title & Location | Owner | Status | Regression Test / Evidence | Commit |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **A-002** | `screenshot` tool executes outside error handling block<br>`agent/core/loop.py:265-277` | F1 | **FIXED** | `test_loop_screenshot_failsafe_aborts_immediately`<br>`test_loop_screenshot_generic_error_handled` | `4bf5f31` |
| **A-004** | `NON_RETRYABLE_PATTERNS` misses 401, 403, and `invalid_api_key`<br>`agent/core/retry.py:19-35` | F5 | **FIXED** | `test_auth_and_forbidden_errors_are_non_retryable`<br>`NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404}` | `4bf5f31` |
| **A-005** | Deterministic local exceptions retried with backoff sleep<br>`agent/core/loop.py:409-415` | F1 | **FIXED** | `test_loop_deterministic_errors_not_retried`<br>`is_deterministic_tool_error(exc)` guards local exceptions | `4bf5f31` |
| **A-007** | `KillSwitch._run_poll` crashes silently on ctypes/OS error<br>`agent/core/killswitch.py:130-140` | F1 | **FIXED** | `test_polling_thread_survives_get_key_state_exceptions`<br>Thread tracks `error_count` without dying | `4bf5f31` |
| **A-008** | Long sleep intervals in `wait()` block kill switch responsiveness<br>`agent/core/desktop_tools.py:192-207`, `limits.py` | F5 | **FIXED** | `test_wait_aborts_early_on_killswitch`<br>`test_default_chunk_seconds_is_one_second` | `4bf5f31` |
| **A-009** | `save_artifact()` non-atomic direct write risks truncation<br>`agent/core/artifacts.py:33-36` | F5 | **FIXED** | `test_save_artifact_uses_atomic_replace` (writes to `.tmp` and replaces via `os.replace`) | `4bf5f31` |
| **A-011** | `BrowserDriver.wait_done` 40-minute poll blocks without kill check<br>`agent/core/browser_driver.py:216-288` | F5 | **FIXED** | `test_wait_done_respects_killswitch` (polls `kill.is_set()` in 0.2s sleep intervals) | `4bf5f31` |
| **A-014** | `ensure_browser()` leaks orphaned Chrome process on CDP failure<br>`agent/core/browser_driver.py:85-97` | F5 | **FIXED** | `test_ensure_browser_terminates_proc_on_playwright_failure` (invokes `self.close()` on init error) | `4bf5f31` |
| **A-018** | Missing standard exit code constants (`EXIT_SUCCESS`, `EXIT_HUMAN_TIMEOUT`)<br>`agent/core/cli.py:19-27` | F4 | **FIXED** | `test_exit_code_constants`<br>`test_main_maps_exit_codes_consistently` | `4bf5f31` |
| **B-003** | Drive-relative path escapes (`type C:windows\win.ini`, `cd C:`)<br>`agent/core/command_safety.py:346-353` | F2 | **FIXED** | `test_b003_drive_relative_paths`<br>`test_drive_relative_and_device_names` | `4bf5f31` |
| **B-004** | Git subcommands (`push`, `config`, `remote`, `credential`) whitespace/quote evasion<br>`agent/core/command_safety.py:220-243` | F2 | **FIXED** | `test_b004_git_subcommands_whitespace_and_quoting`<br>`test_git_token_level_restrictions` | `4bf5f31` |
| **B-005** | Pip install/uninstall whitespace, quoting, and flag evasions<br>`agent/core/command_safety.py:244-249` | F2 | **FIXED** | `test_b005_pip_install_whitespace_and_quoting`<br>`test_b005_pip_safe_read_only_commands` | `4bf5f31` |
| **B-006** | Node inline execution flags (`-p`, `--print`, `-e`, `--eval`)<br>`agent/core/command_safety.py:259-266` | F2 | **FIXED** | `test_b006_node_inline_code_execution`<br>`test_node_inline_eval_restrictions` | `4bf5f31` |
| **C-002** | Binary screenshots in git history on branch `real-desktop`<br>Commit `d61dffb91b` | F3 | **OPEN** | Preserved per hard rule (*Do not rewrite git history*). `.gitignore` now ignores all `verification/shots/` and `docs/audit/shots/` | Stored in history |
| **C-003** | `.gitignore` omits `verification/shots/` and `docs/audit/shots/`<br>`.gitignore:23-25` in both repos | F3 | **FIXED** | Verified in working trees; `git check-ignore -v` returns active ignore rules in both repos | `4bf5f31`<br>`a0abe23` |
| **D-002** | `test_kill_hotkey.py` uses software `switch.trigger()` fallback<br>`agent/tests_real/test_kill_hotkey.py:45-47` | F5 | **FIXED** | Software fallback removed; skips non-interactively without operator keyboard press | `4bf5f31` |
| **D-003** | `test_mouse_corner.py` self-raises `FailSafeException` on failure<br>`agent/tests_real/test_mouse_corner.py:32-40` | F5 | **FIXED** | Synthetic exception injection deleted; requires genuine coordinate trigger | `4bf5f31` |
| **D-004** | `test_notepad.py` tautological clipboard check<br>`agent/tests_real/test_notepad.py:65-72` | F5 | **FIXED** | Clipboard flushed prior to copy; window text read and verified via Win32 API | `4bf5f31` |
| **D-006** | `test_ntfy.py` auto-passes notification gate without human confirmation<br>`agent/tests_real/test_ntfy.py:28-46` | F5 | **FIXED** | Mock fallback removed; requires interactive operator confirmation (`[Y/n]`) | `4bf5f31` |
| **D-008** | `test_retry.py` does not verify 400 errors containing "timeout" are blocked<br>`agent/tests/test_retry.py:318-338` | F5 | **FIXED** | `test_retryable_substring_with_non_retryable_status_is_blocked` | `4bf5f31` |
| **E-001** | `docs/QA_REPORT.md` overclaims physical desktop hardware completion<br>`docs/QA_REPORT.md:7, 71-85, 173, 247` | F6 / S5 | **FIXED** | Explicitly stated that 0 of 8 checks have physical verification (`TOTAL_VERIFIED_COUNT = 0`); on `sync-after-report` (`S5`), `scripts/generate_verification_data.py` enforces strict `physical_human` + `human_present` + SHA-256 artifact proof and `docs/QA_REPORT.md` / `src/data/verification.ts` label all 8 checks `"Tests pass; not verified on a real desktop"` | `4bf5f31`<br>`sync-after-report` (`S5`) |
| **F-002** | `src/data/safety.ts` hardcodes `desktopVerified: true` for 6 controls<br>`src/data/safety.ts:11-99` in both repos | F7 | **FIXED** | `desktopVerified: false` set across all 8 controls in both `jolly-hawking` and `hush-landing-v2` | `4bf5f31`<br>`4c2b2db` |
| **F-003** | `EmergencyGuardrailsCard.tsx` displays "Active in Real Desktop Runs"<br>`EmergencyGuardrailsCard.tsx:25` in both repos | F7 | **FIXED** | Header pill updated to `Configured for Desktop Runs (Hardware Verification Pending)` in both repos | `4bf5f31`<br>`4c2b2db` |
| **I-001** | `GetAsyncKeyState` UIPI elevation / UAC Secure Desktop bypass<br>`agent/core/killswitch.py:1-35` | F1 | **DISPUTED** | Documented as Windows platform security architecture limitation in `killswitch.py` and `docs/SECURITY.md:121-124`. Tested by `test_killswitch_docstring_explains_uipi_and_uac_limitations` | `4bf5f31` |
| **I-003** | `shell_tool.py` child process orphanage<br>`agent/core/shell_tool.py:11-97` | F5 | **FIXED** | `ShellTool` tracks `active_processes` and implements `cleanup()`. Tested by `test_shell_tool_tracks_active_processes_and_cleans_up` | `4bf5f31` |
| **I-004** | `LoopBreaker` 2-step alternating cycles bypass single-hash memory<br>`agent/core/loopbreaker.py:65-100` | F5 | **FIXED** | `deque(maxlen=6)` history buffer detects 2-step alternating cycles ($H_1 \leftrightarrow H_2$). Tested by `test_loopbreaker_alternating_cycle_detected` | `4bf5f31` |
| **I-006** | Loop breaker only triggered on screenshot, ignoring non-screenshot cycles<br>`agent/core/loop.py:320-353` | F1 | **FIXED** | Non-screenshot tool call signatures hashed and tracked for cycles (periods 1, 2, 3). Tested by `test_loopbreaker_detects_alternating_non_screenshot_loop` | `4bf5f31` |
| **I-008** | `finish` tool exits with code 0 without validation<br>`agent/core/loop.py:241-262` | F1 | **FIXED** | `validate_finish()` rejects empty summary or invalid status. Tested by `test_loop_finish_empty_summary_rejected`, `test_loop_finish_invalid_status_rejected` | `4bf5f31` |
| **I-010** | `AccountSwitcher.switch()` clipboard credential carryover across profiles<br>`agent/core/accounts.py:118-127` | F5 | **FIXED** | `AccountSwitcher.switch()` automatically flushes clipboard (`pyperclip.copy("")`). Tested by `test_switch_clears_clipboard_on_profile_switch` | `4bf5f31` |
| **I-012** | `Notifier.push()` sends alerts to public unauthenticated ntfy.sh topics<br>`agent/core/notify.py:8-85` | F5 | **FIXED** | `auth_token` header support, `generate_random_topic()` cryptographic entropy, and public topic warnings. Tested by `test_warns_on_default_public_topic` | `4bf5f31` |
| **I-013** | `AuditLog` unkeyed SHA-256 hash chain vulnerable to local suffix tampering<br>`agent/core/audit.py:18-34, 165-248`; `agent/core/cli.py:331-338` | F5 / R8 | **FIXED** | `cli.py` calls `generate_genesis_seed()` and passes `genesis_seed` into `AuditLog(...)` (persisted to `audit.seed`), while `verify_chain()` retains legacy unseeded backward compatibility (`test_deterministic_session_seeded_genesis_digest`). DPAPI/TPM/remote-syslog signing remains out-of-scope. | `4bf5f31`<br>`524158c` |
| **J-002** | `requirements.txt` omits pytest, breaking clean-clone test execution<br>`README.md:290-297`, `agent/requirements-dev.txt` | F6 | **FIXED** | Documented `pip install -r requirements-dev.txt` in root README quickstart; `pytest==9.1.1` pinned | `4bf5f31` |
| **J-003** | Licensing ambiguity between MIT and Apache 2.0<br>Root `LICENSE`, `package.json`, `README.md` | F6 | **FIXED** | Canonical Apache 2.0 license restored; `"license": "Apache-2.0"` in `package.json`; all frontend copy harmonized in both repos | `4bf5f31`<br>`a0abe23` |

---

## 4. Medium/Low Follow-Ups & `sync-after-report` Remediations (`S1`–`S5`, `S9`)

### 4.1 Audit Report Medium & Low Follow-Ups (plus `I-013` Closure)

| ID | Severity | Title & Location | Owner | Status | Resolution / Remaining Gap |
| :--- | :---: | :--- | :---: | :---: | :--- |
| **I-013** | **HIGH** | `AuditLog` genesis seed wired in CLI<br>`agent/core/audit.py:18-34, 165-248`, `agent/core/cli.py:331-338` | F5 / R8 | **FIXED** | `cli.py` calls `generate_genesis_seed()` and passes `genesis_seed` to `AuditLog` (`audit.seed` sidecar); `verify_chain()` maintains legacy unseeded compatibility (`test_deterministic_session_seeded_genesis_digest`). DPAPI/TPM/remote-syslog signing remains out-of-scope. |
| **A-012** | **MEDIUM** | `AntigravityDriver.wait_completion` 600s poll ignores `KillSwitch`<br>`agent/core/antigravity_driver.py:267-331`, `agent/core/cli.py:488-497` | R3 | **FIXED** | `AntigravityDriver` accepts `kill` from `cli.py`; `wait_completion()` uses `interruptible_sleep()`, performs live corner `check_failsafe(pya)`, and re-checks `is_killed(active_kill)` before `ask_human()` (`test_antigravity_wait_completion_kill_aborts_immediately`, `test_antigravity_wait_completion_failsafe_propagates_uncaught`). |
| **C-005** | **MEDIUM** | Personal Windows `file:///c:/Users/...` hyperlinks in docs<br>`README.md`, `docs/ARCHITECTURE_MAP.md`, `docs/TROUBLESHOOTING.md`, `docs/QA_REPORT.md` | S5 / Docs Sync | **FIXED** | All `file:///c:/Users/...` markdown hyperlinks converted to repository-relative links across `README.md`, `docs/ARCHITECTURE_MAP.md`, `docs/TROUBLESHOOTING.md`, and `docs/QA_REPORT.md` (`0` `file:///` links remain across all four files; `0` `c:/Users`/`jolly-hawking`/`aksha` matches in `docs/ARCHITECTURE_MAP.md`, `docs/TROUBLESHOOTING.md`, and `docs/QA_REPORT.md`) |
| **H-008** | **MEDIUM** | Missing HTTP security response headers in Vercel config<br>`vercel.json:1-28` | S9 | **FIXED** | Added `headers` rule for `"source": "/(.*)"` setting `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, and `Permissions-Policy: camera=(), microphone=(), geolocation=()` (no `Content-Security-Policy` in this round); valid JSON verified |
| **C-006** | **LOW** | Tracked secret scan JSON artifact triggers external scanners<br>`qa/secret_scan_results.json`, `.gitignore:9` | S9 | **FIXED** | Added `qa/secret_scan_results.json` to `.gitignore` and removed from git index via `git rm --cached -- qa/secret_scan_results.json`; file remains on disk (`Test-Path` = `True`), `git ls-files` empty, and `git check-ignore -v` verified |

### 4.2 New Items Fixed on `sync-after-report` (`S1`–`S5`, `S9`)

| Stream | Title & Modified Files | Status | Summary & Verification Evidence |
| :--- | :--- | :---: | :--- |
| **S1** | Expanded secret redaction & notification/runner audit<br>`agent/core/audit.py`, `agent/core/notify.py`, `agent/server/runner.py`, `agent/tests/test_audit.py` | **FIXED** | Expanded `SECRET_PATTERNS` / `redact()` in `agent/core/audit.py` to scrub `sk-proj-` / `sk[-_]...`, `[rp]k[-_](?:live\|test)[-_]...`, `AQ.<20+ chars>`, JWTs (`eyJ...`), `gh[pousr]_...`, `github_pat_...`, `AIza...`, and `Bearer` / lowercase `bearer` headers while preserving `DEFAULT_REDACT_LIMIT = 200`; audited `notify.py` and `runner.py`. Verified by `test_audit.py` (**10 passed**). |
| **S2** | Default pipeline stage ordering & artifact-dependency validation<br>`agent/config/pipeline.json`, `agent/core/pipeline.py`, `agent/tests/test_pipeline.py` | **FIXED** | Placed `deep_research` before `build_spec` in `agent/config/pipeline.json` so `research_report` is produced before `build_spec` consumes it; added `PipelineValidationError` and dependency checks (`_coerce_artifact_names`, `_extract_stage_artifacts`, `_validate_stage_dependencies`) in `agent/core/pipeline.py`. Verified by `test_pipeline.py` (**16 passed**). |
| **S3** | Control-server step bounds, secret scrubbing & UI alignment<br>`agent/server/runner.py`, `agent/server/app.py`, `src/app/SettingsView.tsx`, `src/app/ControlApp.tsx`, `agent/tests/test_server.py` | **FIXED** | Unified `MIN_STEPS_LIMIT = 5` / `MAX_STEPS_LIMIT = 200` with `SettingsError` / `validate_settings()` in `runner.py` and `/api/settings` validation (`HTTP 422`) in `app.py`; wired `SettingsView.tsx` slider `max` to `/api/settings` `max_steps_limit`; updated `ControlApp.tsx` `Back to site` link to `CANONICAL_URL`; applied `redact_text()` across console output, `idea`, `_pending_question()`, and `/api/doctor`; added `pytest.importorskip` guards and updated `test_pipeline_put_get_and_validation` + bounds/redaction tests in `test_server.py` (**9 passed**). |
| **S4** | Control-server dependency pinning & site build CI workflow<br>`agent/requirements.txt`, `.github/workflows/site-build.yml` | **FIXED** | Pinned `fastapi==0.165.2`, `starlette==1.10.0`, `uvicorn==0.55.0`, and `httpx==0.28.1` in `agent/requirements.txt`; added `.github/workflows/site-build.yml` (`permissions: contents: read`, SHA-pinned `actions/checkout` & `actions/setup-node`, `npm ci`, `npx tsc --noEmit`, `npm run build`). Full suite verified in fresh clean temp venv (**391 passed**). |
| **S5** | Strict physical desktop provenance gate & honest verification data<br>`verification/real_desktop_results.json`, `scripts/generate_verification_data.py`, `src/data/verification.ts`, `docs/QA_REPORT.md`, `agent/tests/test_verification_data.py` | **FIXED** | Added `evidence_kind`, `human_present`, `artifact_path`, and `artifact_sha256` across all 8 entries in `verification/real_desktop_results.json` and restored honest notes (`tool_automated`: 2, `in_memory_unit`: 2, `injected_input`: 3, `http_probe`: 1; `physical_human`: 0); enforced strict `is_physically_verified()` gate in `scripts/generate_verification_data.py`; regenerated `src/data/verification.ts` (`TOTAL_VERIFIED_COUNT = 0`, `IS_REAL_DESKTOP_VERIFIED = false`, all 8 labeled `"Tests pass; not verified on a real desktop"`); updated `docs/QA_REPORT.md`; added `test_verification_data.py` (**16 passed**). |
| **S9** | Repository hygiene sync from `jolly-hawking` dirty worktree<br>`.gitignore`, `package-lock.json` | **FIXED** | Reproduced `.env*` in `.gitignore` (`git check-ignore -v` verified across `.env`, `.env.production`, `.env.local`) and `"license": "Apache-2.0"` in `package-lock.json` root `packages[""]` entry (valid JSON verified). |

### 4.3 PR #11 (`feat/real-workflow`) Merge & `fix-real-workflow` Review Closures (`R1`–`R9`, `531` Tests)

Following the merge of PR #11 (`feat/real-workflow`) into `fix-real-workflow`, tracks `R1`–`R9` closed all review findings (`F1`–`F8`) and Q2/Q3 follow-ups (`524158c`, `531` collected unit tests across `47` files in `agent/tests/`):

- **Tracked Process Cleanup (`ProcessTracker`, `agent/core/process_tracker.py`):** Explicit PID-only bottom-up child tree cleanup across normal exit, exceptions, `KillSwitch`, `FailSafeException`, and `atexit`; never scans or kills personal Chrome windows.
- **Browser & Antigravity Driver Hardening (`browser_driver.py`, `antigravity_driver.py`, `tool_registry.py`):** Origin/subpath tab matching (`_url_matches_target`), login reload & auth redirect guards (`_is_logged_out`), unique visible selector resolution (`_resolve_target`) with single-screenshot retry fail-closed behavior (`_locate_target_with_retry`), Gemini Deep Research 2-step dropdown/confirm mode handling & reply count/stop detection, verified Antigravity window focus (`_is_target_window_focused`), `A-012` `wait_completion()` `KillSwitch`/failsafe polling, and redacted `NEEDS_HUMAN` escalation.
- **DPI & Self-Test Safety (`dpi.py`, `desktop_tools.py`, `selftest.py`, `cli.py`):** Per-monitor DPI awareness (`make_dpi_aware()`), `screenshot_to_screen()` scaling vs raw calibrated `click_physical()`, `run_selftest(..., kill=...)` supporting `KillSwitch`/`FailSafeException` and `verification/selftest_{stamp}.json`, mutually exclusive diagnostic flags, `--max-steps > 0` check, and blocking `--account-switch` in real CDP browser runs (`EXIT_ERROR`).
- **Pipeline, Audit & Tool Schema Sync (`pipeline.py`, `pipeline.default.json`, `audit.py`, `tool_schema.py`):** Tracked read-only `agent/config/pipeline.default.json` vs gitignored `agent/config/pipeline.json`, `I-013` `genesis_seed` (`audit.seed`) wired in `cli.py`, and `get_tool_counts()` reporting `32` declared tools (`22`/`23` default/switching, `31` active in real browser workflow).

### 4.4 `fix-kill-escalation` Closure Items (`537` Mocked Tests; `no human-run evidence yet`)

| Item | Location | Status | Regression Tests & Scope | Commit |
| :--- | :--- | :---: | :--- | :---: |
| **KillSwitch active during `--calibrate` & `--selftest`** | `agent/core/cli.py:33-53, 264-280` | **FIXED** *(mocked)* | `_run_diagnostic_with_kill()` starts `KillSwitch()` before dispatch, passes `kill=k` into `run_calibration()` and `run_selftest()`, stops it in `finally`, and exits cleanly (`EXIT_FAILSAFE=2` / `EXIT_KILL=3`) without tracebacks.<br>Tests: `test_selftest_is_opt_in_and_never_runs_on_normal_invocation`, `test_diagnostic_modes_call_make_dpi_aware`, `test_diagnostics_abort_cleanly_on_kill_and_failsafe` (`agent/tests/test_cli.py`). | `623d147` |
| **Escalation policy enforcement in real mode** | `agent/core/cli.py:443`<br>`agent/core/desktop_tools.py:36-107`<br>`agent/core/browser_driver.py:535-550`<br>`agent/core/antigravity_driver.py:251-271`<br>`agent/core/tool_registry.py:54-79` | **FIXED** *(mocked)* | `cli.py` sets `DesktopTools(kill=kill, enforce_escalation=real_workflow)` (`True` in real mode; `--demo` / `--plan-only` unchanged). `BrowserDriver.send_prompt()`, `AntigravityDriver.submit_prompt()`, and `_paste_artifact()` invoke `request_escalation_approval()` -> `requires_human_escalation()` before sending, call `ask_human()` when triggered with pre/post `check_failsafe()` and `is_killed()` re-checks, and block unless explicitly approved.<br>Tests: `test_real_mode_enables_enforce_escalation_while_plan_only_and_demo_do_not` (`agent/tests/test_cli.py`); `test_browser_send_prompt_escalation_blocks_and_never_navigates`, `test_browser_send_prompt_escalation_allows_yes_and_rechecks_kill`, `test_antigravity_submit_prompt_escalation_blocks_asks_and_rechecks_kill`, `test_prompt_tools_respect_escalation_in_real_and_demo_modes` (`agent/tests/test_escalation.py`). | `25d9347` |

### 4.5 `fix-cleanup-prompttools` Closure Items (`542` Mocked Tests; `no human-run evidence yet`)

| Item | Location | Status | Regression Tests & Scope | Commit |
| :--- | :--- | :---: | :--- | :---: |
| **`RunManager.stop()` child tree cleanup** | `agent/server/runner.py:314-379`<br>`agent/core/cli.py:397-410, 560-564` | **FIXED** *(mocked)* | Snapshots `[proc.pid]` and strict descendants via `ProcessTracker` before signaling, sends graceful `CTRL_BREAK_EVENT` (Windows, caught by `cli.py` `SIGBREAK` -> `kill.trigger()` so `finally:` closes tracked browsers/windows) or `SIGTERM` (POSIX) with `5s` wait, and falls back to bottom-up `ProcessTracker.cleanup()` only on run-owned PIDs on timeout or surviving children; never touches unrelated Chrome windows.<br>Tests: `test_runner_stop_graceful_timeout_tree_kill_and_already_exited`, `test_api_runs_stop_triggers_manager_stop` (`agent/tests/test_server.py:205, 336`). | `3185f9b` |
| **`AntigravityDriver.open_workspace()` tracking & close** | `agent/core/antigravity_driver.py:64-97, 181-257`<br>`agent/core/selftest.py:289-325`<br>`agent/core/cli.py:567-571` | **FIXED** *(mocked)* | Tracks spawned Antigravity `Popen` PIDs in `ProcessTracker` with process-group isolation, adds downward-only `close()` (and context manager) matching `BrowserDriver`, and invokes `close()` in `finally` from `selftest.check_antigravity()` and `cli.main()`.<br>Tests: `test_antigravity_open_workspace_tracks_and_close_cleans_only_tracked_subtree`, `test_selftest_check_antigravity_calls_close_on_midway_failure` (`agent/tests/test_process_tracker.py:713, 758`). | `7315d64` |
| **Dynamic `PROMPT_TOOLS` derivation** | `agent/core/prompts.py:61-71` | **FIXED** *(mocked)* | Replaces stale 17-tool hand-maintained set by deriving `PROMPT_TOOLS = frozenset(ALL_TOOL_NAMES)` and `prompt_tools_for_mode()` directly from `core.tool_schema`.<br>Tests: `test_referenced_tool_names_match_tool_schema`, `test_prompt_tools_and_mode_schemas_never_diverge` (`agent/tests/test_prompts.py:103, 189`) across modes `22` / `23` / `31`. | `0a55741` |

### 4.6 `fix-ask-human-notty` Closure Items (`548` Mocked Tests; `no human-run evidence yet`)

| Item | Location | Status | Regression Tests & Scope | Commit |
| :--- | :--- | :---: | :--- | :---: |
| **Fail-closed `Notifier.ask_human()` reader** | `agent/core/notify.py:15-16, 40-183, 184-262`<br>`agent/core/cli.py:421-426` | **FIXED** *(mocked)* | Replaces bare `input()` with a single persistent daemon reader worker feeding a queue, polling in `<= 1.0s` chunks checking `is_killed()` and `check_failsafe()`, enforcing `DEFAULT_ASK_HUMAN_TIMEOUT_SECONDS = 600.0` (`HUSH_ASK_HUMAN_TIMEOUT` / constructor override), draining stale post-timeout replies so delayed threads cannot swallow the next answer, and failing closed (`DENIED:`/`ABORTED:`) on timeout, `EOFError`/`OSError`/`RuntimeError`, or `sys.stdin is None`/closed; backward compatible with `request_escalation_approval()`.<br>Tests: `test_ask_human_fail_closed_on_timeout_and_env_override`, `test_ask_human_fail_closed_on_eof_oserror_runtime_and_stdin_none`, `test_ask_human_kill_and_failsafe_abort_during_wait`, `test_ask_human_timeout_reader_cannot_swallow_next_answer` (`agent/tests/test_notify.py:191, 256, 291, 374`). | `15adad6` |
| **`RunManager._pending_question()` backward scan** | `agent/server/runner.py:378-423` | **FIXED** *(mocked)* | Scans `reversed(events)` for the latest unanswered `gate` (`human_notification`) with `seq > self._answered_seq` instead of only `events[-1]`, stops on resolved timeout/kill/input-error events, and `POST /api/runs/answer` marks that exact `seq` answered.<br>Tests: `test_pending_question_survives_later_events_and_tracks_answered_seq`, `test_api_runs_answer_marks_gate_answered_after_later_events` (`agent/tests/test_server.py:352, 393`). | `a781a64` |

---

## 5. Verification Evidence & Artifact References

1. **Pytest Full Suite (`fix-ask-human-notty`)**: **548 collected** across `48` test files in `agent/tests/` (mocked unit suite verified 3x in a fresh temporary venv; live Windows desktop execution has no human-run evidence yet, and `TOTAL_VERIFIED_COUNT = 0` remains unchanged). *(Historical baselines: 285 -> 348 on `4bf5f31` -> 391 on `sync-after-report` -> 517 -> 531 on `fix-real-workflow` -> 537 on `fix-kill-escalation` -> 542 on `fix-cleanup-prompttools` -> 548 on `fix-ask-human-notty`.)*
2. **Command Safety Verification (`4bf5f31` baseline)**: 76 / 76 attack vectors blocked by `check_command` in adversarial regression suite (`test_command_bypass.py`).
3. **Live Interrupt Verification (`4bf5f31` baseline)**: Live throwaway test confirmed `KeyboardInterrupt` bubbles up in 0.0012s with zero retries.
4. **Hygiene & Config Verification (`sync-after-report`, S9)**: `qa/secret_scan_results.json` removed from git index (`git ls-files` empty) while preserved on disk (`Test-Path` = `True`), `.gitignore` rules verified via `git check-ignore -v`, and `vercel.json` + `package-lock.json` validated as valid JSON.
5. **Physical Verification Provenance (`sync-after-report`, S5 & `fix-real-workflow`)**: `scripts/generate_verification_data.py` + `src/data/verification.ts` enforce `TOTAL_VERIFIED_COUNT = 0` and `IS_REAL_DESKTOP_VERIFIED = false` across all 8 non-physical checks (`"Tests pass; not verified on a real desktop"`), and the real browser-driven workflow has no human-run evidence yet.
6. **Remaining Scope Notes**: Historical commits `F-001` / `C-002` remain preserved in git history without rewriting, `I-001` / `I-009` remain documented OS/platform boundaries, and `I-013` DPAPI/TPM/remote-syslog signing remains out-of-scope (`I-013` CLI genesis seeding and `A-012` `AntigravityDriver` kill/failsafe polling are both **FIXED**).
