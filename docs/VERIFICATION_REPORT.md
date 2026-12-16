# Verification report — PR #38 (`build/launch`)

**Date:** 2026-12-14  
**Host:** Windows 11 (PowerShell 5.1), Python 3.13.7, Node v24.13.1, npm 11.8.0  
**Base commit audited:** `1463b30`  
**Verified HEAD before this report:** `f1aca9e`  
**Rules honored:** Verified on `build/launch` only (no push to `main`, no PR merge/close, no force-push, no history rewrite, no tags/releases). No API keys, tokens, or personal emails were printed or committed. No tests, coverage thresholds, lint rules, or security budgets were weakened or deleted. Docker, Inno Setup, and owner-supervised desktop/login runs are reported honestly as `not run`.

> Note on CI status: GitHub Actions and CodeQL results listed in Section 1 for `1463b30` are the baseline pre-push audit. Final CI results on the pushed HEAD are checked after this report is pushed and summarized in the PR comment / chat handoff.

---

## 1. Summary by area

| Area | Command | Result | Evidence | Fix applied (commit) | Open issue |
| --- | --- | --- | --- | --- | --- |
| Python lint (`ruff`) | `ruff check .` (in `agent/`) | pass | `All checks passed!` (exit `0`) | — | None |
| Python types (`mypy`) | `mypy core server` (in `agent/`) | pass | `Success: no issues found in 56 source files` (exit `0`) on Windows & Linux target (WS1) | `ec5e167` | None |
| Python SAST (`bandit`) | `bandit -q -r core server -ll` (in `agent/`) | pass | exit `0` | — | None |
| Python deps (`pip-audit`) | `pip-audit -r requirements.txt -r requirements-api.txt` | pass | `No known vulnerabilities found` (exit `0`) | — | None |
| Python tests + coverage | `python -m pytest -q --cov=core --cov=server --cov-report=term-missing --cov-fail-under=75` | pass | `817 passed, 3 skipped in 88.90s`; total coverage `86.23%` (floor `75%`, exit `0`) | `1188211`, `feb223d`, `7067062`, `5177d29`, `d9f10a6` | 3 skips on Windows/no-Chrome host (listed in §2.1) |
| Web install | `npm ci --no-audit --no-fund` | pass | `added 89 packages in 18s` (exit `0`) | — | None |
| Web types (`tsc`) | `npx tsc --noEmit` | pass | exit `0` | — | None |
| Site & waitlist tests | `npm run test:site` | pass | `26` tests, `26 pass`, `0 fail` (179.9 ms, exit `0`) | `999289a`, `d7e10da` | None |
| Strict site build | `$env:SITE_STRICT="1"; npm run build` | pass | `30` pages built for `https://akshayjadhav237237-cmd.github.io/hush-agent/` (v`0.9.0`, exit `0`); `dist/` verified (`193` files, `34` HTML, `31` sitemap URLs, `33` canonicals, `0` broken of `1,599` internal refs, `.well-known/security.txt` present) | `999289a` | Default `npm run build` omits `SITE_URL`, breaking CSS/JS on `vite preview` via `<base href="/hush-agent/...">` |
| Web dependency audit | `npm audit --omit=dev` | pass | `found 0 vulnerabilities` (exit `0`) | — | None |
| CodeQL alerts (5 HIGH on `1463b30`) | Source fixes + `npm run test:site` | pass (local); pending CI re-scan | Fixed `site/assets/site.js`, `tools/build-pages.mjs` (x2), `tools/lib/markdown.mjs`, `tools/lib/markdown.test.mjs` | `999289a` | Needs GitHub CodeQL re-run on pushed HEAD |
| Server runtime & auth | Live `python -m server.app` + Playwright Chrome 159 (WS3) | pass | Loopback default; `HUSH_HOST=0.0.0.0` exits `2` without token & with short token; HttpOnly/SameSite=Strict cookie; `Secure` honors `HUSH_TRUST_PROXY`; `429` rate limits; `413` on `> 512 KB` (Content-Length & chunked); `403` bad Host/Origin; `/openapi.json` & `/redoc` `404`; CSP allows `data:` fonts; dashboard demo stub finished (`exit_code: 0`), Insights & Verify audit (`8` events) & Diagnostics (`0` leaked tokens) passed | `bf752d2`, `9aa38e6` | Live unkeyed `app.html` demo spawns `orchestrator.py --demo` which exits `1` without `GEMINI_API_KEY`; `LiveView`/`ReportCard` poll `/frame.json` & `/report` -> `404` console log when absent |
| Docker Compose | `docker compose up --build` | not run | Docker not installed (`docker` missing; `C:\Program Files\Docker\Docker\resources\bin\docker.exe` absent) | — | Needs machine with Docker |
| Lighthouse & media (WS4) | `npx lighthouse <url> --budget-path=budget.json` (3 runs, mobile, LH 13.5.0) + Playwright | fail (budget & threshold misses) | Resource budgets passed (`total <= 2500 KB`, `third-party = 0`). Missed FCP/LCP/TTI on `/` (`Perf 82`, `LCP 3587 ms`, `TTI 4215 ms`), FCP/LCP on `/app.html*`, CLS `0.1047` on `/app.html?demo=1`, A11y `90–92` on unstyled docs under `vite preview` | `8c61f00` (`docs/PERFORMANCE.md`) | See §2.3 & §3.2; `lighthouserc.json` stays `warn` |
| Keyboard accessibility (WS4) | Playwright Tab/ARIA/landmark pass (Chrome 159) | fail (partial) | Focus rings visible, FAQ `Enter` works, mobile drawer traps & restores focus; **no screen reader check run** | — | Duplicate skip link on `/`, `<main id="main">` missing `tabIndex={-1}` on `/app.html` & `/docs/`, `Footer` `h2->h4`, `EventFeed` `<ol><div>` |
| Security & honesty audit (WS5) | Docs-vs-code matrix, boundary probes, repo/diff secret & TLS scan | pass (docs + NFKC fix); open code gaps | 0 real secrets, 0 TLS bypasses, 0 executable `shell=True`. Fixed pre-NFKC chaining bypass (`npm.CMD` + `\uff06\uff06`) | `6950d78`, `d9f10a6` | Open redaction & `command_safety`/`api_engine` gaps in §3.2 |
| Portable bundle & `Start-Hush.bat` (WS6) | `python tools/make_portable.py --out release/hush-portable.zip` + clean unzip smoke test | pass | `7,421,282 B` (`268` files, v`0.9.0`, reproducible pre-fix SHA `4FFC96EA...`); smoke tests for `server.app`, `orchestrator.py`, `compare_runs.py` exit `0`; `GET /`, `/app.html`, `/docs/`, `/api/*` returned `200` | `48301d2` (`Start-Hush.bat`) | Not self-contained (requires host Python >= 3.10 & pip install); `export_replay.py --help` exits `1`; writable dir or `HUSH_HOME` needed |
| Inno Setup installer (WS6) | `ISCC.exe packaging/hush.iss` | not run | Inno Setup (`ISCC.exe`) not installed on this host | — | See static findings in §3.2 |
| Release workflow audit (WS6) | Static audit of `.github/workflows/release.yml` | pass (trigger fixed) | Fixed invalid regex `+` in tag glob (`v[0-9]*.[0-9]*.[0-9]*`) | `1de59e9` | Third-party actions unpinned (SHA pinning needed); SBOM scans `.` after `npm ci` |
| CLI `--demo` (key unset) (WS7) | `orchestrator.py --demo "build a todo app"` (`GEMINI_API_KEY` unset) | fail (expected by code, contradicted `METRICS.md`) | Exit `1`: `GEMINI_API_KEY environment variable is required (even in --demo mode...)` | `f1aca9e` (`docs/METRICS.md`) | Orphaned `runs/<id>/` created before key check (`cli.py:444-486`) |
| CLI `--plan-only` (WS7) | `orchestrator.py --plan-only --model gemma-4-31b-it "build a todo app"` | pass (`31b`); fail (default `26b`) | `31b`: exit `0`, `1,883 / 8` tokens, `REPORT.md` written, chain intact (`5` events). Default `26b`: HTTP 503 x5 -> unhandled `FailSafeException` in `notify.py:234` | — | `FALLBACK_MODEL` not wired; `FailSafeException` uncaught in `loop.py` |
| CLI `--demo` (keyed) (WS7) | `orchestrator.py --demo --demo-answer "SQLite" --model ...` | fail | `gemma-4-31b-it`: harness timeout (~600s, 13x HTTP 503). `gemini-3.5-flash-lite`: exit `8` (`EXIT_STUCK`), `67,130 / 419` tokens, chain intact (`71` events) | — | Demo `[F2]` hitbox mismatch (`screens.py` vs `world.py`); `--demo-answer` answers loop-breaker gates |
| CLI `--engine api` live key (WS7) | `orchestrator.py --engine api --model gemini-3.5-flash-lite --max-steps 30 "a small CLI todo app in Python with tests"` | fail (crash after code gen); generated tests pass | Created 9 files (`50,697 / 5,908` tokens, chain intact `54` events); `run_cmd` blocked `pip install`/`python3`/`pytest` -> `ProgressGuard` -> `FailSafeException` in `notify.py:234`. Running `python -m pytest -v` manually in `project/` passed **`12 passed in 0.34s`** | — | `api_engine.py:317` leaves `pyautogui` failsafe enabled; `API_PLAYBOOK` omits `run_cmd` allowlist; `FALLBACK_MODEL` not wired |
| Selftests `basic`, `model`, `chrome` (WS7) | `orchestrator.py --selftest <stage>` | partial | `basic`: `6` pass, `2` fail (`Interactive Desktop` `exebox-...`, `screenshot` `OSError`). `model`: `26b` `1/3` (503 on tools/vision); `31b` **`3/3`**; `gemini-3.5-flash-lite` **`3/3`**. `chrome`: refused pre-launch with exit `6` (`EXIT_NO_INTERACTIVE_DESKTOP`), `HUSH_CHROME_COUNT=0` | — | Requires owner on local interactive Windows desktop (`desktop=Default`) |
| Desktop engine & safety nets (`claude`, `gemini`, `antigravity`, `killtest`) | Owner-supervised only | not run | Explicitly withheld: requires signed-in test accounts and local unlocked Windows desktop | — | Needs owner (§5) |
| PR #37 failure investigation (WS8) | GitHub Actions run `48790012482` | pass (fixed) | Failed on Ubuntu CI at `tests/test_process_tracker.py:625` (`test_ensure_browser_relaunches_when_stale_or_disconnected`: Linux PID collision with `os.getpid()`) | `1188211` | None |
| Dependency review CI (WS8) | GitHub Actions run `48801850641` | fail (repo setting) | `Dependency review is not supported on this repository. Please ensure that Dependency graph is enabled` | — | Needs owner to enable Dependency graph |
| Vercel commit status (WS8) | Commit status on `1463b30` | fail | `dpl_3ePp3p2XeWMFXTNvKAvcvvGcUN4k` failed on Vercel (`npx vercel inspect ... --logs` requires Vercel auth) | — | Needs owner to inspect Vercel deploy logs |

---

## 2. Real numbers

### 2.1 Python tests and per-module coverage (`build/launch` @ `f1aca9e`)

- **Result:** `817 passed, 3 skipped in 88.90s` (`pytest -q --cov=core --cov=server --cov-report=term-missing --cov-fail-under=75`)
- **Overall coverage:** **`86.23%`** (`7968` statements, `1097` missed; CI floor `75%`)
- **Skipped tests (3):**
  - `tests/test_api_engine.py:42` — `symlinks need privileges on Windows`
  - `tests/test_background_browser.py:69` — `no Chromium/Chrome binary available`
  - `tests/test_e2e_real_browser.py:95` — `no Chromium/Chrome binary available`

| Module | Stmts | Miss | Cover |
| --- | ---: | ---: | ---: |
| `core/__init__.py` | 0 | 0 | 100% |
| `core/accounts.py` | 95 | 3 | 97% |
| `core/antigravity_driver.py` | 374 | 104 | 72% |
| `core/api_engine.py` | 188 | 21 | 89% |
| `core/artifacts.py` | 119 | 16 | 87% |
| `core/audit.py` | 168 | 19 | 89% |
| `core/browser_driver.py` | 680 | 156 | 77% |
| `core/checkpoint.py` | 78 | 11 | 86% |
| `core/cli.py` | 359 | 41 | 89% |
| `core/command_safety.py` | 153 | 8 | 95% |
| `core/constants.py` | 46 | 0 | 100% |
| `core/control_files.py` | 58 | 2 | 97% |
| `core/demo/__init__.py` | 2 | 0 | 100% |
| `core/demo/project_files.py` | 36 | 2 | 94% |
| `core/demo/screens.py` | 70 | 5 | 93% |
| `core/demo/world.py` | 186 | 33 | 82% |
| `core/desktop_session.py` | 112 | 9 | 92% |
| `core/desktop_tools.py` | 216 | 16 | 93% |
| `core/diagnostics.py` | 30 | 0 | 100% |
| `core/doctor.py` | 304 | 62 | 80% |
| `core/dpi.py` | 43 | 4 | 91% |
| `core/frames.py` | 52 | 4 | 92% |
| `core/gemini_probe.py` | 150 | 12 | 92% |
| `core/graph_tools.py` | 67 | 0 | 100% |
| `core/graphify_locator.py` | 31 | 2 | 94% |
| `core/idea_refiner.py` | 18 | 2 | 89% |
| `core/insights.py` | 117 | 4 | 97% |
| `core/killswitch.py` | 139 | 11 | 92% |
| `core/limits.py` | 23 | 0 | 100% |
| `core/loop.py` | 391 | 45 | 88% |
| `core/loopbreaker.py` | 79 | 0 | 100% |
| `core/model_client.py` | 100 | 13 | 87% |
| `core/notify.py` | 185 | 15 | 92% |
| `core/openai_client.py` | 215 | 28 | 87% |
| `core/pipeline.py` | 200 | 16 | 92% |
| `core/process_tracker.py` | 428 | 117 | 73% |
| `core/progress_guard.py` | 84 | 5 | 94% |
| `core/project_view.py` | 94 | 6 | 94% |
| `core/prompts.py` | 43 | 1 | 98% |
| `core/readiness.py` | 82 | 4 | 95% |
| `core/retry.py` | 62 | 6 | 90% |
| `core/run_report.py` | 89 | 3 | 97% |
| `core/selftest.py` | 507 | 78 | 85% |
| `core/shell_tool.py` | 127 | 27 | 79% |
| `core/tool_registry.py` | 118 | 0 | 100% |
| `core/tool_schema.py` | 50 | 4 | 92% |
| `core/types.py` | 27 | 0 | 100% |
| `core/ui_locator.py` | 109 | 55 | 50% |
| `core/updates.py` | 46 | 0 | 100% |
| `core/version.py` | 4 | 0 | 100% |
| `core/vision.py` | 19 | 1 | 95% |
| `server/__init__.py` | 0 | 0 | 100% |
| `server/app.py` | 448 | 79 | 82% |
| `server/compress.py` | 12 | 0 | 100% |
| `server/runner.py` | 385 | 47 | 88% |
| `server/security.py` | 150 | 0 | 100% |
| **TOTAL** | **7968** | **1097** | **86% (86.23%)** |

### 2.2 Lighthouse 3-run medians (mobile, LH 13.5.0, `vite preview --port 4173`, commit `1463b30`)

See [PERFORMANCE.md](PERFORMANCE.md) Section 7 for full notes and budget comparisons.

| Page | Perf | A11y | BP | SEO | FCP (ms) | LCP (ms) | CLS | TBT (ms) | TTI (ms) | Weight |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `/` | 82 | 95 | 100 | 100 | 3157 | 3587 | 0.0001 | 146 | 4215 | 1570.7 KiB (1,608,354 B) |
| `/app.html?demo=1` | 90 | 96 | 100 | 100 | 2576 | 2576 | 0.1047 | 0 | 2577 | 241.4 KiB (247,183 B) |
| `/app.html` | 92 | 96 | 96 | 100 | 2579 | 2770 | 0.0145 | 0 | 2770 | 243.4 KiB (249,218 B) |
| `/docs/` | 100 | 92 | 96 | 100 | 754 | 904 | 0 | 0 | 904 | 11.1 KiB (11,323 B) |
| `/docs/getting-started/` | 100 | 92 | 96 | 100 | 757 | 906 | 0 | 0 | 906 | 11.7 KiB (11,944 B) |
| `/security/` | 100 | 91 | 96 | 92 | 756 | 906 | 0 | 0 | 906 | 11.7 KiB (11,949 B) |
| `/terms/` | 100 | 91 | 96 | 100 | 756 | 906 | 0 | 0 | 906 | 10.8 KiB (11,043 B) |
| `/pricing/` | 100 | 90 | 96 | 100 | 756 | 906 | 0 | 0 | 906 | 10.6 KiB (10,871 B) |

Diagnostic single-run check with `SITE_URL=http://localhost:4173`: `/docs/` scored **100/100/100/100** (`LCP 1516 ms`, `94.3 KiB`), `/security/` scored **100/100/100/100** (`LCP 1515 ms`, `94.9 KiB`).

### 2.3 Bundle and media sizes (`dist/` and `public/v2/media/`, built on `1463b30` / WS4)

- **Total `dist/`:** `193` files, `8,523,256 B` (HTML `436,483 B` / `34` files; JS `931,919 B` / `31` files; CSS `329,484 B` / `4` files; `.woff2` `933,940 B` / `61` files; `.woff` `693,860 B` / `39` files; `.mp4` `3,030,279 B` / `2` files; `.webm` `1,547,460 B` / `2` files; `.webp` `325,198 B` / `5` files; `.json` `152,449 B` / `3` files; `.png` `127,894 B` / `1` file).
- **Entry HTML & key assets (raw / gzip):**
  - `dist/index.html`: `6.04 kB` / `2.01 kB`; `dist/app.html`: `3.16 kB` / `1.19 kB`; `dist/v1.html`: `3.61 kB` / `1.34 kB`
  - `dist/assets/main-BtY0bgLv.css`: `98.41 kB` / `18.81 kB`; `dist/assets/app-BBTZxk1s.css`: `114.29 kB` / `20.12 kB`; `dist/assets/v1-4h-RchjD.css`: `104.89 kB` / `16.95 kB`; `dist/site-assets/site.30e5fb4890.css`: `11,883 B`
  - Largest JS chunks: `v1-igQzi50h.js` `373.48 kB` / `87.74 kB`; `createLucideIcon-PzttxWGW.js` `214.40 kB` / `67.38 kB`; `react-BvodiodS.js` `133.07 kB` / `43.87 kB`; `app-B4UOxqWV.js` `59.71 kB` / `20.22 kB`; `main-DipEnTz2.js` `32.03 kB` / `11.72 kB`; `dist-C33Ze920.js` `25.59 kB` / `8.62 kB`
- **Media (`public/v2/media/`):**
  - `hero.webm`: `943,046 B` (VP9 Profile 0, `1920x1080`, `24 fps`, `10.042 s`, `751 kbps`) — loaded first on `/` (`currentSrc` confirmed `hero.webm`)
  - `hero.mp4`: `2,497,427 B` (H.264 High, `1920x1080`, `24 fps`, `10.042 s`, `1,990 kbps`)
  - `hero-poster.webp`: `20,000 B` (`1924x1076`)
  - `bento.webm`: `604,414 B` (VP9 Profile 0, `1280x720`, `24 fps`, `10.042 s`, `482 kbps`) — **~71.6 KB larger than `bento.mp4`**; mounted only after scroll into view (confirmed)
  - `bento.mp4`: `532,852 B` (H.264 High, `1280x720`, `24 fps`, `10.042 s`, `425 kbps`)
  - `bento-poster.webp`: `28,072 B` (`1244x1664` portrait vs `1280x720` video)
  - `bento-01.webp`: `144,592 B`, `bento-02.webp`: `88,508 B`, `bento-03.webp`: `44,026 B` (all `1280x1280`, rendered at ~`38–48 px`)
- **Hero video sharpness check:** Extracted 2 s frames from both `hero.webm` and `hero.mp4` (`1920x1080`). Both look sharp and clean at normal viewing distance with no severe macroblocking. Close inspection shows `hero.webm` (`751 kbps`) is slightly softer in fine grass/rock detail with minor dark-gradient banding in the upper-left sky versus `hero.mp4` (`1,990 kbps`), mostly masked by the grain overlay and vignette. `hero-poster.webp` (`20 KB`) shows visible compression softening in dark areas before video playback begins. `prefers-reduced-motion: reduce` skips both `<video>` elements and renders posters only.
- **Portable zip (`release/hush-portable.zip`):** `7,421,282 B` (`7.08 MB`, `268` files).

---

## 3. Bugs found

### 3.1 Fixed on `build/launch`

1. **`mypy` failures blocking Agent Tests CI** (`ec5e167`): fixed `union-attr`/`operator` typing in `agent/core/diagnostics.py`, `agent/core/insights.py`, and `agent/core/browser_driver.py` (0 errors in 56 files on Windows and Linux target).
2. **PR #37 Ubuntu CI failure** (`1188211`): isolated `os.getpid()` in `agent/tests/test_process_tracker.py` so Linux PID reuse cannot break `test_ensure_browser_relaunches_when_stale_or_disconnected`.
3. **5 CodeQL HIGH alerts** (`999289a`): safe URL validation in `site/assets/site.js`, `hasPlausibleScript` URL parsing & `try/catch ENOENT` in `tools/build-pages.mjs`, fixed-point tag stripping in `tools/lib/markdown.mjs`, `/gi` script-tag regexes in `tools/lib/markdown.test.mjs`.
4. **Waitlist API validation + tests** (`d7e10da`): HTTP `413`/`400` + missing `Host` check in `api/waitlist.js`; added 7 `node:test` cases in `api/waitlist.test.mjs` and 2 DOM tests in `tools/lib/site.test.mjs`.
5. **Cross-platform pytest failures** (`feb223d`, `7067062`, `5177d29`): disabled FastAPI default docs routes in `test_server_access.py`, used regular file path for unwritable `run_dir` in `test_frames_and_locator.py`, made `test_graph_tools.py` & `test_shell_tool.py` deterministic across resolved host binary paths.
6. **Control server hardening** (`bf752d2`): short `HUSH_ACCESS_TOKEN` now exits `2` cleanly in `__main__` instead of crashing with `ValueError` (exit `1`); Uvicorn `proxy_headers` now honors `HUSH_TRUST_PROXY` (closing `X-Forwarded-For` rate-limit bypass and bogus `Secure` cookies over plain HTTP); added `BodySizeLimit` middleware to enforce 512 KB on chunked `/api/` requests; allowed `font-src 'self' data:;` in server CSP for Vite-inlined woff2.
7. **Vercel CSP font-src** (`9aa38e6`): added `data:` to `font-src` in `vercel.json` to match server CSP.
8. **Windows `npm.CMD` + fullwidth Unicode chaining bypass** (`d9f10a6`): `check_command()` now runs `normalize_text()` (`NFKC`) before `BLOCKED_SUBSTRINGS` and scans both raw and normalized strings, blocking `\uff06\uff06`, `\uff5c\uff5c`, `\uff1b`, `\uff5c`, `\uff1e`, `\uff1c`, `\uff05PATH\uff05`; added regression test in `agent/tests/test_command_bypass.py`.
9. **`Start-Hush.bat` WindowsApps stub & unchecked npm errors** (`48301d2`): checks Python `>= 3.10` directly instead of `where python` (which matched the 0-byte Windows Store stub), and checks `errorlevel 1` after `npm install`, `npm run build`, and `cd agent`.
10. **`.github/workflows/release.yml` trigger glob** (`1de59e9`): changed invalid regex `'v[0-9]+.[0-9]+.[0-9]+*'` to valid glob `'v[0-9]*.[0-9]*.[0-9]*'`.
11. **Documentation honesty & accuracy** (`6950d78`, `8c61f00`, `f1aca9e`): aligned line links, exit codes (`8` `EXIT_STUCK`), `17` doctor checks, `killtest`/`--login`/`--background`/`--engine`, 4 verification SHA-256 hashes, `npm audit --omit=dev`, pip `==` pins wording across `SECURITY.md`, `THREAT_MODEL.md`, `SECURITY_QUESTIONNAIRE.md`, and `README.md`; recorded Lighthouse medians in `PERFORMANCE.md`; corrected `METRICS.md:22` (`--demo` requires a key).

### 3.2 Found and NOT fixed (open)

**Security / redaction / confinement (from WS5):**
- `agent/core/command_safety.py`: single-segment bare names skip `looks_like_path` (`git diff --no-index ok.txt junc_out`); single-letter `/x` flags skip the path loop (`node /a`); `git --exec-path=` / `--upload-pack=` not blocked; `git -C` false-hits lowercase `"git -c"`.
- `agent/core/api_engine.py:111-126`: `resolve_in_project()` uses exact-segment check (lets `credentials.json`/`secrets.yaml`/`id_rsa.pub` through to FS), lacks ADS `:` check after index 1 (`WinError 87`), lacks Windows reserved device name check (`CON`).
- Redaction gaps: `run_report.py:112` & `GET /api/runs/{id}/report` (`app.py:536-545`) leak `idea` unredacted; `list_runs()` (`runner.py:231`) omits `manager.secrets`; `/api/runs/{id}/events` (`app.py:343-346`) skips `runner.redact_text()`; `HUSH_ACCESS_TOKEN` missing from `SECRET_KEYS` (`runner.py:25`); `xoxb-` redacted only in `runner.py` not `audit.redact()`; `AKIA`/`npm_`/`vcp_` unredacted.

**Runtime / engine / reporting (from WS7):**
- `agent/core/api_engine.py:317` leaves `pyautogui` failsafe enabled (should pass `pyautogui=False`), and `loop.py:184,276,441,497` do not catch `FailSafeException` — crashes `--engine api` and `--plan-only` with exit `1` instead of `2` and skips `REPORT.md`.
- `FALLBACK_MODEL` (`gemma-4-31b-it`) is not passed in `cli.py:588` or `api_engine.py:303`. (Also `gemini-2.5-flash` / `gemini-2.5-flash-lite` returned `404` on this key; `gemma-4-31b-it` and `gemini-3.5-flash-lite` worked.)
- `API_PLAYBOOK` (`api_engine.py:33-52`) omits the `run_cmd` allowlist (`python -m pytest` works; `pip install`, `python3`, `pytest` are blocked); `shell_tool.py:127-130` resolves `python` via `shutil.which` instead of `sys.executable`.
- Demo `[F2]` hitbox mismatch (`demo/screens.py:125-144` vs `demo/world.py:240`).
- `--demo-answer` blindly answers loop-breaker gates (`cli.py:521-527`, `notify.py:230-231`).
- Orphaned `runs/<id>/` directory created before API key check (`cli.py:444-486`).
- `--selftest model` marks HTTP 503 on tool-calls/vision as `FAIL` instead of `WARN` and skips fallback.
- `run_report.py:92-93` double-counts human asks; `run_report.py:35-40` omits API-engine tools; `loop.py:111` labels `paste_text` unconditionally as `"build"`; `loop.py:488` mislabels sequence alerts containing `'screenshot'`; `audit.py` cuts `model_text` and `plan_only_complete.fields.plan` at 200 chars.

**Web / performance / accessibility / packaging (from WS3, WS4, WS6):**
- Default `npm run build` omits `SITE_URL`, emitting `<base href="/hush-agent/...">` which breaks docs CSS/JS/manifest on `vite preview` (fix by passing `SITE_URL=http://localhost:4173` in Lighthouse workflow or relative assets).
- Landing `/` LCP/FCP/TTI & Perf `82` (`main.css` render-blocking, `hero-poster.webp` unpreloaded, `bento-01/02/03.webp` oversized `1280x1280` for `38–48 px` thumbnails).
- `/app.html?demo=1` CLS `0.1047` on font swap; `LiveView`/`ReportCard` poll missing `/frame.json` & `/report` -> `404` console noise.
- `bento.webm` (`604 KB`) > `bento.mp4` (`533 KB`); `bento-poster.webp` portrait (`1244x1664`) vs landscape `1280x720`; `hero-poster.webp` `1924x1076` vs `1920x1080`.
- A11y: duplicate `Skip to content` on `/`, missing `tabIndex={-1}` on `<main id="main">` in `ControlApp.tsx` & `tools/lib/layout.mjs`, `LineReveal` initial `opacity: 0.14`, `Footer.tsx` `<h2>-><h4>`, `EventFeed.tsx` `<div>` inside `<ol>`.
- `packaging/hush.iss`: hardcoded `"0.9.0"`, accepts Python `< 3.10`, missing `shellexec`, incomplete `[UninstallDelete]`.
- `export_replay.py --help` treats `--help` as a run ID (exit `1`).
- Unpinned third-party GitHub Actions (`anchore/sbom-action@v0`, `attest-build-provenance@v2`, `upload/download-artifact@v4`, `gitleaks-action@v2`, `lighthouse-ci-action@v12`, `docker/*`, `codeql-action/*`, `dependency-review-action@v4`).
- `release.yml` SBOM scans `.` after `npm ci` (includes `node_modules/` devDeps & `release/*.zip`).

---

## 4. `docs/LAUNCH_CHECKLIST.md` updates

Only boxes **personally verified end-to-end** were ticked in Section 2.1:
- `[x]` **Python** (`ruff`, `mypy`, `bandit`, `pip-audit`, `pytest` `817 passed, 3 skipped`, `86.23%` coverage)
- `[x]` **Web** (`npm ci`, `tsc --noEmit`, `SITE_STRICT=1 npm run build`, `26/26` `test:site`, `npm audit --omit=dev`)

All other items in Sections 2.1 and 2.2 remain `[ ]` unticked (Docker, Inno Setup, screen reader, Lighthouse thresholds/`warn`->`error`, live API end-to-end completion without crash, desktop engine, hardware safety nets, usage-limit wait).

---

## 5. Needs the owner

1. **GitHub Dependency graph setting:** Enable *Settings -> Security -> Advanced Security -> Dependency graph* so `Dependency review` CI can run.
2. **Vercel preview failure:** Run `npx vercel inspect dpl_3ePp3p2XeWMFXTNvKAvcvvGcUN4k --logs` (requires owner Vercel login) to diagnose the failed Vercel deploy on PR #38.
3. **Owner placeholders untouched:**
   - `site/terms.md`: `[Company name]`, `[jurisdiction]`, `[contact email]`
   - `site/privacy.md`: waitlist webhook service name (`"Placeholder: to be filled in at launch"`)
   - `SUBMISSION.md`: `[FILL: VIDEO_SRC]`, `[FILL: HACKATHON_NAME]`, `[FILL: TEAM]`
   - `site/pricing.md`: plan prices (kept empty)
   - `lighthouserc.json`: category assertions kept at `warn` until scores pass
4. **Interactive desktop / real-run steps (from Start-menu PowerShell on `desktop=Default`, with test accounts):**
   - `--selftest basic`, `--selftest model`, `--selftest chrome`, `--login` (manual sign-in/2FA), `--selftest claude`, `--selftest gemini`, `--calibrate`, `--selftest antigravity`
   - `--selftest killtest` (physical `Ctrl+Alt+K` -> exit `3` & `(0,0)` failsafe -> exit `2`) and `--selftest killtest gate`
   - Supervised desktop engine end-to-end run + usage-limit wait test
5. **Host/tooling gaps not available here:** Test `docker compose up --build` on a Docker host and compile/install/uninstall `packaging/hush.iss` with Inno Setup on Windows.
6. **Decisions & repo settings:**
   - Pin remaining third-party GitHub Actions to commit SHAs.
   - Decide whether to fix the unfixed WS5/WS7 bugs above (`api_engine.py` `pyautogui=False` + `FailSafeException`, `FALLBACK_MODEL` wiring, redaction of `REPORT.md`/`events`/`list_runs`, `API_PLAYBOOK` allowlist) before merging PR #38.
   - Decide `SITE_URL` / hosting (Vercel vs GitHub Pages) and update `docs/LAUNCH_CHECKLIST.md` §8 business decisions.

---

## 6. Follow-up fixes after this report (2026-12-14)

These were made after the verification run above, on the same branch. Each one is covered by a test where a test makes sense (`agent/tests/test_verification_fixes.py`).

| Item from section 3.2 or 5 | What changed | How it was checked |
| --- | --- | --- |
| Vercel preview deploy failing | `.vercelignore` excluded the whole `agent/` folder, but the site build reads the version from `agent/core/version.py` (`tools/build-pages.mjs`). The ignore file now keeps that one file. **Cause reproduced, not confirmed from the Vercel logs:** a copy of the repository with the ignored folders removed fails the build with `Could not read __version__ from agent/core/version.py`; the same copy with the fix builds. Check the next preview deployment. | Local build with and without the ignored folders; the new rules were tested with git's ignore matcher |
| `--engine api` crash on a mouse in the screen corner (`api_engine.py:317`, `loop.py`) | The API engine's notifier no longer uses `pyautogui` at all (it has no desktop). `run_loop` now turns a fail-safe from any place into exit code 2 with a `failsafe_abort` audit event, instead of crashing with exit 1 and no `REPORT.md`. | `test_run_loop_turns_a_failsafe_from_anywhere_into_exit_2`, existing `test_flow_failsafe.py` |
| `FALLBACK_MODEL` not wired | `core/cli.py` and `core/api_engine.py` pass the fallback to `ModelClient`. After the fallback has answered once it is tried first for the rest of the run, so a model that is down does not cost every step a full round of retries. | `test_the_fallback_model_answers_and_is_then_tried_first` |
| `API_PLAYBOOK` omitted the `run_cmd` rules | The playbook now lists the allowed programs and says: `python` not `python3`, no `pip install`, one command per call, prefer the standard library. | `test_the_api_playbook_names_every_allowed_command_and_the_traps` |
| Redaction gaps | `HUSH_ACCESS_TOKEN` is scrubbed from text shown in the browser (kept out of `SECRET_KEYS` on purpose, because that list is passed to runs and editable in Settings). Slack, AWS access key, npm and Vercel token shapes are scrubbed everywhere `audit.redact` is used. `/api/runs/{id}/events`, `/api/runs/{id}/report` and `/api/runs` are scrubbed with the secrets the server holds; the report's idea line is redacted when it is written. | `test_events_do_not_carry_a_secret_the_server_holds` and the other redaction tests in that file |
| Orphaned `runs/<id>/` when the API key is missing | The key is checked before the run folder is created. The error text is unchanged. | `test_a_missing_key_leaves_no_empty_run_folder_behind`, existing `test_cli.py` |
| `git --exec-path=` / `--upload-pack=` not blocked | Blocked in `check_command`. | `test_git_options_that_run_a_program_are_blocked` |
| Accessibility on `/`, `/app.html`, `/docs/` | Removed the duplicate skip link on `/`; `<main>` is now focusable (`tabindex="-1"`) so the skip link lands; footer headings are `h3`; `EventFeed` no longer puts a `div` inside its `ol`. Lighthouse A11y on `/`: 95 to 97 (median of 3). | Lighthouse, `tsc`, `npm run test:site`, strict site build |
| Hero video softness | `hero.webm` (the file most browsers play) was visibly blotchy in dark areas. Re-encoded from the 16 MB original: 0.9 MB to 1.2 MB, 32.4 dB to 40.4 dB PSNR on the same frame. `hero.mp4` is unchanged. | Frame comparison against the original, see `docs/MEDIA_CREDITS.md` |
| Bento thumbnails | 1280x1280 images shown at 40 to 48 px are now 144x144 (about 277 KB to 10 KB). | Side-by-side comparison, no visible difference |

Test runs for this section: `ruff`, `mypy` (56 files) and `bandit` clean; `pytest` 837 passed, 2 failed, with coverage 85.8 percent. The 2 failures (`tests/test_gemini_probe.py`, `doctor` returns 1 in this Linux container) fail the same way with these changes removed, so they are about the container and not about these fixes; CI on Ubuntu passed the same file on the previous commit. Web: `tsc`, `npm run test:site` (26 of 26) and `SITE_STRICT=1 npm run build` pass.

### Still open after these fixes

- Landing page first paint: pre-rendered since this report (LCP 5.6 s to 2.1 s with applied throttling). The default simulated Lighthouse score is unchanged (82 to 81), and Total Blocking Time rose from 145 to 306 ms. See `docs/PERFORMANCE.md`.
- The hero wordmark overlaps the paragraph beside it between about 1024 and 1440 px wide (measured: they overlap at 1024, 1280 and 1440, not at 1920). This was already there before pre-rendering.
- `/app.html?demo=1` CLS 0.1047 (font swap) and the `/frame.json` and `/report` 404 console noise.
- `command_safety.py` and `api_engine.py` path gaps listed in section 3.2 (bare names, single-letter flags, `credentials.json`-style names, ADS and reserved device names), the `[F2]` demo hitbox, `--demo-answer` answering loop-breaker gates, `--selftest model` treating HTTP 503 as FAIL, the report double-count and mislabelling items, `export_replay.py --help`, `packaging/hush.iss` findings and unpinned third-party Actions.
- Everything that needs you: the Dependency graph setting, placeholders, real runs on the desktop engine, Docker and Inno Setup on a machine that has them (section 5).

---

## 7. Second round (2026-12-14)

**Base commit:** `2cc006e` (head of `build/launch` at round-2 start; baseline CI green except `Dependency review`, CodeQL `0` open alerts, Vercel deployment complete).  
**Environment:** Windows 11 (PowerShell 5.1), Python 3.13.7, Node v24.13.1, npm 11.8.0, Chrome `159.0.8154.59`. No push to `main`, no PR merge/close, no force-push, no tags/releases. Docker and Inno Setup are not installed on this host.

### 7.1 Summary by area

| Area | Command | Result | Evidence | Fix (commit) | Open issue |
| --- | --- | --- | --- | --- | --- |
| A1: Baseline CI & CodeQL | GitHub API check-runs + `code-scanning/alerts` on `2cc006e` | pass | `Agent Tests`, `Web Checks`, `Site Build`, `Secret scan`, `Docker`, `CodeQL` (`0` open alerts), `Lighthouse`, `Vercel` green; `Graphify` neutral | — | `Dependency review` red (GitHub Dependency graph disabled — owner setting) |
| A1: CodeQL alert `#9` (introduced by A2 test var) | GitHub `code-scanning/alerts` on `30f1740` | pass (fixed; pending CI re-scan) | `py/weak-sensitive-data-hashing` (`high`): `FAKE_API_KEY` at `test_round2_fixes.py:29` traced to `audit.py:120` `hashlib.sha256`. Redacted known secret patterns before hashing in `_mask_value()` and separated `pattern_sample` in redaction test; `test_audit.py` + `test_round2_fixes.py` **`49 passed in 2.43s`** | `3e12dfd` | Verify `0` open alerts after CI completes on pushed HEAD |
| A2: `command_safety.py` & `api_engine.py` | `pytest tests/test_round2_fixes.py` + full suite | pass | Bare single-segment junctions/symlinks, single-letter `/x` outside `dir`, `git -C` case sensitivity, `resolve_in_project()` sensitive substring match, ADS `:`, and Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`) all covered; failed pre-fix | `ccbc97a` (`30f1740`) | None |
| A2: Demo `[F2]` hitbox, `--demo-answer` filter, `--selftest model` 503 | `pytest tests/test_round2_fixes.py` + full suite | pass | Shared `_layout_buttons()`/`button_hitboxes()`; `auto_answer_filter` skips system/loop-breaker/error gates; tool-call/vision 503 returns `WARN` and retries fallback model; failed pre-fix | `ab0c557`, `692c3b6` (`30f1740`) | None |
| A2: Reporting, audit, `export_replay.py --help`, `sys.executable` | `pytest tests/test_round2_fixes.py` + full suite | pass | Deduped `loop_breaker`/`progress_guard` + `human_notification` pairs, added API tools to `STAGE_BY_TOOL`, smarter `_infer_phase()` for `paste_text`, accurate sequence-alert wording, `LONG_TEXT_REDACT_LIMIT = 8000` for `model_text`/`plan` (redacted, other fields still 200), `argparse` `--help` exit `0`, `python` → `sys.executable`; failed pre-fix | `5db3f8b` (`30f1740`) | None |
| A2: Dashboard 404 polling & `/app.html?demo=1` CLS | `npx tsc --noEmit`, `npm run test:site`, `SITE_STRICT=1 npm run build`, Playwright `4176` | pass | `has_frame`/`has_report` on `/api/status` guard polling (`0` HTTP ≥400 / console errors). Root cause of CLS was `RunView.tsx` mounting `<fieldset>` after `api.settings()` (`0.10539`, font swap only `0.00056`); always rendering slot dropped **mobile CLS `0.10595 → 0.00140`**, **desktop CLS `0.02788 → 0.00000`** | `2e1c655` (`30f1740`) | None |
| A2: Full Python & web gates (`verify/a2-bugs` @ `692c3b6`) | `ruff`, `mypy core server`, `bandit -q -r core server -ll`, `pip-audit`, `pytest --cov --cov-fail-under=75` | pass | All exit `0`. Pre-fix `test_round2_fixes.py`: `36 failed, 3 passed` → `39/39` passing. Full suite: **`875 passed, 3 skipped in 113.01s`**, coverage **`86.07%`** (`8118` stmts, `1131` miss; floor `75%`). Web: `tsc` `0`, `test:site` **`33/33`**, `SITE_STRICT=1 build` `0` | `30f1740` | 3 skips: Windows symlink privilege (`test_api_engine.py:42`) & no Chrome binary (`test_background_browser.py:69`, `test_e2e_real_browser.py:95`) |
| A3: Workflow action SHA pinning | Python `urllib` GitHub API check + `yaml.safe_load` + CI on `fcce1a2` | pass | All **11** remaining unpinned `uses:` lines (30/30 total across 10 workflows) pinned to verified 40-char peeled commit SHAs with tag comments; **all workflows on `fcce1a2` passed on GitHub CI** (except `Dependency review`) | `72ac614`, `fc9fcf8` (`fcce1a2`) | None |
| A3: `release.yml` SBOM scoping | `yaml.safe_load` + static inspection | pass | Scopes `anchore/sbom-action` to `--stage "$RUNNER_TEMP/sbom-stage"` + `package.json`/`package-lock.json` with `SYFT_JAVASCRIPT_INCLUDE_DEV_DEPENDENCIES: "false"` (excludes `node_modules/`, `requirements-dev.txt`, `.git/`, `release/*.zip`) | `68907da` (`fcce1a2`) | Only executed on release tag / `workflow_dispatch` |
| A3: `packaging/hush.iss` | Static review + `cmd.exe /C` Python version check | pass (edits); **not run** (compile) | Dynamic `__version__` read via ISPP, `PythonInstalled()` enforces `>= (3, 10)`, `[Run]` adds `WorkingDir` + `shellexec`, `[UninstallDelete]` cleans `.deps-installed`/`__pycache__` and prompts before removing user data | `4dd1e59` (`fcce1a2`) | `not run: Inno Setup (ISCC.exe) not installed` |
| A3: Docker Compose | `Get-Command docker` | not run | Docker is not installed on this host | — | `not run: Docker not installed` |
| A4: Landing page TBT reduction | Lighthouse 13.5.0 (3 runs, mobile, port `4174`, default & `--throttling-method=devtools`), `tsc`, `test:site`, `SITE_STRICT=1 build`, Playwright | pass (TBT/A11y/LCP devtools); partial (`budget.json` FCP & simulated LCP) | `Reserve` mounts sections via `IntersectionObserver`/hash instead of all 9 on hydration; `WordReveal`/`LineReveal` drop `motion/react` for `IntersectionObserver` + `rAF` scroll; hero `<video>` mounts on `requestIdleCallback`. **0** hydration warnings, **0** console errors, hero unchanged. See §7.2 | `fb7da44`, `83d6c2d` (`6197d3a`) | `budget.json` FCP `2579 ms` sim / `2191 ms` devtools (`>1800 ms`); simulated LCP `2729 ms` (`>2500 ms`) |
| A5: 15-width cross-device audit + UX fixes | `node qa/cross_device_check.mjs --base-url http://localhost:4177` (5 pages × 15 widths: `320–2560 px`) | pass | Pre-fix caught dashboard nav overflow (`320/360/390`, `scrollW=394`), `EventFeed` `scrollIntoView` window scroll hijack (`390/600/1024/1366`), `.copy` button covering `git clone` (`7` widths), docs `<details>` menu missing Escape/focus trap (`38px` trigger), and `/` mobile trigger `28×28px`. Post-fix: **`0/15` overflow, `0/15` real-box overlap, `0/15` clipped, `0/15` multi-row nav, `0` console/HTTP errors**, all mobile menu triggers **`44×44px`** with Escape + focus trap passing. See §7.3 | `e262edc` (`6197d3a`), `61034cb` | Minor phone `<44px` footer/prose/secondary links remain (§7.3); invisible `h1` font em-box touches CTA rect at `1280/1366/1440` (zero visual overlap) |
| Phase B: Local interactive desktop & live API re-run | Requires owner at local Start-menu PowerShell (`desktop=Default`) with test accounts | not run | Cannot execute safely/honestly unattended inside isolated desktop session | — | Needs owner (Phase B steps 1–7) |

### 7.2 Lighthouse 3-run medians — Round 2 (`2cc006e` → `fb7da44`, mobile, port `4174`, Lighthouse 13.5.0)

Full rows appended to [PERFORMANCE.md](PERFORMANCE.md) Section 7.

| Mode | Stage | Perf | A11y | BP | SEO | FCP (ms) | LCP (ms) | TBT (ms) | TTI (ms) | CLS | Script (B) | Total (B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Default simulated | Before (`2cc006e`) | 84 | 97 | 100 | 100 | 3108 | 3565 | 75 | 3739 | 0.0001 | 162,570 | 1,607,056 |
| Default simulated | After (`fb7da44`) | **92** | **100** | 100 | 100 | **2579** | **2729** | **1** | **2751** | 0.0001 | **82,289** | **1,487,126** |
| `--throttling-method=devtools` | Before (`2cc006e`) | 79 | 97 | 100 | 100 | 2345 | 2495 | 546 | 5182 | 0 | 162,570 | 1,607,056 |
| `--throttling-method=devtools` | After (`fb7da44`) | **96** | **100** | 100 | 100 | **2191** | **2241** | **0** | **2195** | 0 | **82,289** | **1,487,126** |

### 7.3 Cross-device QA results — Post-fix (`61034cb`, `qa/cross_device_results.json`)

5 pages × 15 widths (`320, 360, 390, 430, 600, 768, 820, 1024, 1180, 1280, 1366, 1440, 1536, 1920, 2560 px`), `SITE_URL=http://localhost:4177`, Chrome `159.0.8154.59`:

| Page | Overflow | Multi-row nav | Real-box overlap | Clipped | Phone `<44px` controls (inline prose) | Mobile menu @ `390px` | Reduced motion (`390` & `1280`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/` | `0/15` | `0/15` | `0/15` *(font em-box only @ 1280/1366/1440)* | `0/15` | `17` (`2`) | PASS (`44×44`, trap, Escape, focus restore) | PASS (`0` `<video>`, `0` video reqs) |
| `/docs/` | `0/15` | `0/15` | `0/15` | `0/15` | `20` (`3–4`) | PASS (`44×44`, trap, Escape, focus restore) | PASS (`0` `<video>`, `scroll-behavior: auto`) |
| `/docs/getting-started/` | `0/15` | `0/15` | `0/15` | `0/15` | `21` (`8–9`) | PASS (`44×44`, trap, Escape, focus restore) | *(not in RM set)* |
| `/security/` | `0/15` | `0/15` | `0/15` | `0/15` | `21–22` (`5–6`) | PASS (`44×44`, trap, Escape, focus restore) | *(not in RM set)* |
| `/app.html?demo=1` | `0/15` | `0/15` | `0/15` | `0/15` | `19` (`0`) | Inline scrollable nav (fits `320px`) | PASS (`0` `<video>`, `0` errors) |

Console errors: `0` · `pageerror`: `0` · HTTP ≥400: `0` · Failed requests: `0`.

### 7.4 `docs/LAUNCH_CHECKLIST.md` status (unchanged)

Sections 2.1 and 2.2 keep only **Python** and **Web** ticked `[x]`. `Site` (default build needs `SITE_URL` under `vite preview`; owner click-through pending), `CI on the branch` (`Dependency review` still red), `Docker`, `Portable bundle and installer` (Inno Setup not run), `Lighthouse` (simulated FCP/LCP still miss `budget.json`; `lighthouserc.json` stays `warn`), `Accessibility` (no screen-reader pass run), and all §2.2 real-run items remain `[ ]` unticked.

---

## 8. Overnight round (2026-12-14 to 2026-12-15)

**Base commit:** `faf6542` (branch `build/launch`, PR #38).  
**Environment:** Windows 11 (PowerShell 5.1), Python 3.13.7, Node v24.13.1, npm 11.8.0. Stopped live model runs after repeated HTTP `429`/`503` quota errors; N3/N5/N6 subagents also hit model `RESOURCE_EXHAUSTED` (429) overnight — N3's clean 11-file doc edits were salvaged, validated, and merged; N5's incomplete failing test drafts were discarded cleanly; N6 made no edits. **Hard limits honored:** no mouse/keyboard/login commands, no push to `main`, no merge/close of PR #38, no tags/releases, no secrets written to repo files/logs/commits/PRs.

### 8.1 Summary by area

| Area | Command | Result | Evidence | Fix (commit) | Open issue |
| --- | --- | --- | --- | --- | --- |
| N1: CI, CodeQL & Vercel watch | GitHub REST API on `faf6542` (and `61034cb`) | pass | `Vercel` green (`Deployment has completed`) on both `61034cb` and `faf6542`; `Site Build`, `Web Checks`, `Secret scan`, `Docker`, `CodeQL` (`0` open alerts), `Agent Tests`, `Lighthouse` all green | — | `Dependency review` red (GitHub Dependency graph disabled — owner setting) |
| N2: Live API-engine runs | `orchestrator.py --engine api --max-steps 40 "<idea>"` (2/10 cap; 360 s timeout) | partial (stopped on 429) | **2 runs, not a benchmark** (full table in [REAL_RUN.md](REAL_RUN.md)): CLI todo (`20261214-180736`) fell back to `31b`, `29,970/2,134` tokens, `5`×429 / `13`×503, timed out at `360 s`, yet generated `todo.py`, `todo_test.py`, `README.md` (**`7 passed in 0.03s`**); portfolio (`20261214-181337`) fell back to `31b`, `26,201/3,399` tokens, `11`×429 / `13`×503, timed out at `360 s`, generated `PLAN.md`, `README.md`, `index.html`, `style.css`. `0` blocked commands in either run | Docs recorded in `REAL_RUN.md` | Remaining 6 ideas + keyed `--demo` skipped after repeated 429s; `401` still attempts fallback model before exit `5` |
| N3: Docs match reality (salvaged) | `git diff` review + `npm run test:site` + `SITE_STRICT=1 npm run build` | pass | Aligned 11 files (`README.md`, `agent/README.md`, `docs/ARCHITECTURE_MAP.md`, `LANDING_SWAP.md`, `QA_REPORT.md`, `QA_V2.md`, `SECURITY_QUESTIONNAIRE.md`, `TROUBLESHOOTING.md`, `V2_ARCHITECTURE.md`, `site/docs/api-engine.md`, `api-reference.md`); `test:site` **`33/33`**, strict build **`30` pages, exit `0`** | Merged `verify/n3-docs` (`ad36e14`) | Subagent stopped on 429 before full command-by-command report matrix |
| N4: Full-history secret scan & security audit | Python scan of `222` commits / `1,563` blobs; `pip-audit`, `bandit`, `npm audit --omit=dev`; offline bypass probes | pass (audit + docs); minor hardening gaps open | **`0` real secrets**, **`0` non-example `.env*` files** in history; `pip-audit` `0` vulns, `bandit` `0` medium+ findings, `npm audit --omit=dev` `0` vulns, `0` executable `shell=True`/TLS bypasses, **0 project-folder escapes** across junctions/traversal/ADS/NT-device/Unicode/`git -C`. Updated `SECURITY.md` & `THREAT_MODEL.md` | `959062f` (`0ac8786`) | Open minor gaps: `npm_` regex `{30,}` misses 20-char suffix; explicit `\x00` & quoted `"CON .txt"`; local `npm install`/`--script-shell`/`npm config set`/`pip download`/`wheel`/`git diff --ext-diff` allowed; `api_engine.resolve_in_project()` lacks NFKC; raw `event="browser_get_reply"` unmasked when `log_text=False`; OS symlinks untested on Windows (no privilege) |
| N5: Test depth (`ui_locator`, `process_tracker`, `antigravity_driver`, `browser_driver`) | Draft check via `ruff` + `pytest` | not run / discarded | Subagent hit HTTP `429` mid-draft leaving 1 ruff error (`unused import json`) and multiple failing draft assertions; drafts discarded to keep `build/launch` green. Latest full verified coverage remains **`86.07%`** (`875 passed, 3 skipped` in round 2, §7) | — | Re-run when quota resets |
| N6: Phone `<44px` links, `h1` em-box & font CSS experiment | — | not run | Subagent hit HTTP `429` before editing any files (`git status` empty). Latest verified cross-device & Lighthouse results remain §7.2 and §7.3 | — | Re-run when quota resets |
| N7: PR #38 description | GitHub REST API `PATCH /repos/.../pulls/38` | pass | Rewritten to reflect actual verified results, remaining gaps, and owner checklist (see PR #38) | Remote PR update | Do not merge/close |
| N8: Morning handover | `docs/MORNING_CHECKLIST.md` + `docs/VERIFICATION_REPORT.md` §8 | pass | Pushed to `build/launch`; `docs/LAUNCH_CHECKLIST.md` unchanged (only `Python` and `Web` `[x]` in §2.1) | This commit | Owner morning actions in [MORNING_CHECKLIST.md](MORNING_CHECKLIST.md) |

---

## 9. Background round (2026-12-15)

**Base commit:** `674f508` (branch `build/launch`, PR #38).  
**Environment:** Windows 11 (PowerShell 5.1), Python 3.13.7, Node v24.13.1, npm 11.8.0. Background session while owner was using this computer: **no** mouse/keyboard/focus/login/headed-browser commands were run, and heavy jobs ran sequentially at `BelowNormal` priority.

### 9.1 Summary by area

| Area | Command | Result | Evidence | Fix (commit) | Open issue |
| --- | --- | --- | --- | --- | --- |
| B1: Model error / retry handling | `pytest tests/test_b1_model_errors.py tests/test_retry.py` + CI | pass | `400`/`401`/`403` fail fast (`not trying fallback`); `404` on primary tries fallback; `Retry-After` header/message parsed & capped (`30 s` / `120 s` total); logs `total_wait` and prints/renders `"the model is busy, waiting"`; model env precedence tested & documented in `TROUBLESHOOTING.md` | `7d6cdd7` | None |
| B2: Live API-engine runs (follow-up) | `orchestrator.py --engine api --max-steps 40` (`BelowNormal`) | partial (stopped on 429) | **2 attempts + 1 halted** (`REAL_RUN.md`): markdown converter (`20261215-072518`, `23,886/2,911` tok, `1`×429 / `5`×503) passed **`7 passed in 0.15s`**; unit converter (`20261215-073020`, `17,526/2,669` tok, `1`×429 / `7`×503) had **`1 failed, 4 passed`** and hit `BLOCKED: python -m module 'unittest' is disallowed`; run 5 halted on `503` under 429 stop rule | Recorded in `REAL_RUN.md` | Ideas 6–8 not run; consider allowlisting `python -m unittest` or updating `API_PLAYBOOK` |
| B3: Security hardening gaps | Failing-first `test_b3_security_hardening.py` (`6 failed in 0.98s`) → post-fix + CI | pass | Fixed `npm_` `{20,}` regex, explicit `\x00`, quoted `"CON .txt"`, `npm --script-shell`/`npm config set`, `pip download`/`wheel`, `git diff --ext-diff`, `api_engine.resolve_in_project()` NFKC, and raw `browser_get_reply` `text` masking while keeping `preview` redacted as `<=200`-char string (fixed CI failure on `b4c4782`). Targeted suite: `106 passed, 1 skipped` + `35 passed` | `3db0a15`, `ed7feed` | None |
| B4: Test depth (`ui_locator`, `process_tracker`) | `pytest tests/test_b4_ui_locator.py` (`4 passed`), `test_b4_process_tracker_extra.py` + `test_process_tracker.py` (`22 passed`) | pass (partial) | Added real behaviour tests for `ui_locator` (UIA filtering, YOLO fallback/scaling, error isolation) and `process_tracker` (POSIX `/proc` & `ps` fallback, self-PID guard, error isolation). Coverage updated on CI (`Agent Tests` on `ed7feed` / `b4c4782` pre-B4 was `86.05%`, `889/890`) | `9ce10f9`, `8f2af8b` | `antigravity_driver.py` and `browser_driver.py` extra tests deferred to keep background CPU light |
| B5: Desktop run sheet & diagnostics | `scripts/collect-diagnostics.ps1` redaction test on fake run + `.env` | pass | Added one-page [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md), [collect-diagnostics.ps1](../scripts/collect-diagnostics.ps1) (`DIAG_TEST_PASS=True`, `0` `.env*` files, `0` leaked fake secrets, boolean env flags only), and Windows 11 failure-mode checklist in `TROUBLESHOOTING.md`. **`--doctor` / `--doctor-ui` left for owner** (`_check_clipboard` briefly mutates clipboard & `_check_gemini_api` hits live API; `--doctor-ui` connects to Chrome CDP) | `59f8ea5`, `b4c4782` | Live selectors in `config/selectors.json` need the owner's real run |
| B6: Small a11y leftovers | `tsc`, `test:site` (`33/33`), `SITE_STRICT=1 build` (`30` pages), headless `qa/cross_device_check.mjs` (`4179`) | pass | Added `pointer-events-none` on hero wordmark wrapper (hero layout untouched), `44px` phone footer links (`Footer.tsx`), and `44px` mobile `.copy`/footer links (`site.css`). Phone `<44px` standalone controls dropped: `/` **`17 → 5`**, `/docs/` **`20 → 7`**, `/docs/getting-started/` **`21 → 7`**, `/security/` **`21–22 → 8–9`** (`dashboard` `19`). **`0/15` overflow, `0/15` real-box overlap, `0/15` clipped, `0` console/HTTP errors.** Lighthouse not re-run to avoid competing with live runs/owner's desktop work | `8f54536` | Remaining minor inline/secondary links `<44px`; Lighthouse stays at round-2 numbers (§7.2) |
| B7: PR #38 & handover | GitHub REST PATCH on PR #38 + push | pass | Updated PR #38 description, added §9 to `VERIFICATION_REPORT.md`, left `LAUNCH_CHECKLIST.md` strictly with only `Python` and `Web` ticked `[x]` | This commit | Owner actions in [MORNING_CHECKLIST.md](MORNING_CHECKLIST.md) and [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md) |

---

## 10. Remaining tests (2026-12-15)

**Base commit:** `a071559` (branch `build/launch`, PR #38).  
**Environment:** Windows 11 (PowerShell 5.1), Python 3.13.7, Node v24.13.1, npm 11.8.0, Chromium `1248`. Background session while owner was using this computer: **no** mouse/keyboard/focus/login/headed-browser commands were run, and all heavy runs executed sequentially at `BelowNormal` priority.

### 10.1 Summary by area

| Area | Command | Result | Evidence | Fix (commit) | Open issue |
| --- | --- | --- | --- | --- | --- |
| T1: `antigravity_driver.py` & `browser_driver.py` behaviour tests | `pytest tests/test_t1_antigravity_driver_extra.py tests/test_real_workflow.py -q` (`24 passed`) + `tests/test_t1_browser_driver_extra.py tests/test_browser_driver.py tests/test_real_workflow.py -q` (`28 passed`) + CI `152470379359` | pass | Fake-clock/fake-Playwright/fake-kill tests covering subprocess tracking, kill & failsafe propagation, window-missing ask-human halt, CDP timeout/premature-exit errors, `navigate_app` login timeout & background refusal, `wait_done` deep-research confirm guard, `select_mode`, `run_doctor_ui`, `run_login`, `run_calibration`. CI coverage: **`antigravity_driver.py` `72% → 91%`** (`106 → 34` miss), **`browser_driver.py` `78% → 90%`** (`148 → 69` miss); **`912 passed`**, total **`89%`** | `be23517`, `a71d1ac` | None |
| T2: Next 3 lowest-coverage security/kill/diagnostic modules | `pytest tests/test_t1_*_extra.py tests/test_t2_security_paths_extra.py -q` (`19 passed`) + CI `152495776368` (`85da488`) | pass | Fake-ctypes/fake-Popen/fake-probe tests for `shell_tool` (cleanup kill, syntax/path blocks, timeout/not-found/OSError), `desktop_session` (Console/RDP/isolated `exebox` + missing DLL + error isolation), and `doctor` (ntfy HTTP codes, 125% DPI, 2 monitors, `uv tool list`, clipboard mismatch, low/critical disk, non-writable dir). CI coverage (`85da488`): **`shell_tool.py` `77% → 92%`**, **`doctor.py` `76% → 88%`**, **`desktop_session.py` `78% → 80%`**; full suite **`917 passed in 102.45s`**, TOTAL **`90%`** (`8,213` stmts, `852` miss); `ruff`, `mypy` (`56` files), `bandit`, `pip-audit` all clean | `5718950`, `85da488` | Windows-only real `ctypes.WinDLL` lines (`desktop_session.py:75-95`) only execute directly on Windows host |
| T3: Live API-engine runs (6 runs) | `orchestrator.py --engine api --max-steps 40` (`BelowNormal`, key from env) | pass (`5/5` flash-lite); fail (`1/1` default Gemma timeout) | **6 runs (`11` total measured across rounds, small sample, not a benchmark)** in [REAL_RUN.md](REAL_RUN.md): on `--model gemini-3.5-flash-lite`, all 5 ideas exited `0` (unit converter `12/12` pytest `98.9 s`, text-adventure HTML/JS `52.0 s`, CSV summariser `3/3` pytest `46.2 s`, stdlib HTTP server `6/6` pytest `214.2 s`, plain HTML/JS to-do `85.5 s`, all READMEs accurate; `python -m unit_converter.cli` blocked as designed and agent recovered via `run.py`). Default `gemma-4-26b-a4b-it` timed out at `180.0 s` before first response (`1` `run_start` event) | `d94d1d4` | Default `gemma-4-26b-a4b-it` still stalls/times out under API demand; use `--model gemini-3.5-flash-lite` as workaround |
| T4: Phone `<44px` tap targets, cross-device check & post-B6 Lighthouse | `tsc`, `test:site` (`33/33`), `SITE_STRICT=1 SITE_URL=http://localhost:4179 npm run build` (`30` pages), `qa/cross_device_check.mjs`, Lighthouse 13.5.0 (3-run medians × 6 sets, `BelowNormal`) | pass (`cross_device_check`, `/docs/` LH); partial (`budget.json` FCP/LCP & `/app.html` CLS) | Raised phone tap targets across landing/docs/dashboard (`Nav.tsx`, `Pricing.tsx`, `Footer.tsx`, `site.css`, `ControlApp.tsx`, `RunView.tsx`, `ui.tsx`): 390 px standalone controls `<44px` dropped to `0` on `/`, `0` on `/docs/`, `0` on `/docs/getting-started/`, `2` on `/security/`, `4` on `/app.html?demo=1`; **`CROSS_EXIT=0`**, `0/15` overflow/real-overlap/clipped, `0` errors. Lighthouse 3-run medians added to [PERFORMANCE.md](PERFORMANCE.md): `/` Perf `92` sim / `97` devtools (`A11y 100`, `TBT 0 ms`, `LCP 2721/2081 ms`, `FCP 2571/2031 ms`); `/app.html` Perf `89/80` (`A11y 100`, `BP 96`, `CLS 0.1018/0.1015`); `/docs/` (`SITE_URL` set) Perf `100/99` (`A11y 100`, `BP 100`, `SEO 100`, `FCP 1509/1605 ms`, `CLS 0.0098/0.0118`) | `23fd66c`, `2ed666d` | `/` misses FCP (`>1800 ms`) & simulated LCP (`>2500 ms`); `/app.html` offline fallback misses CLS (`0.1018`) & `BP 96` (`/api/*` 502) |
| T5: Verification wrap-up, PR #38 & CI | GitHub REST check-runs + CodeQL alerts + `PATCH /repos/.../pulls/38` | pass | Added §10 to `VERIFICATION_REPORT.md`, kept `LAUNCH_CHECKLIST.md` strictly with only `Python` and `Web` `[x]`, `0` open CodeQL alerts, updated PR #38 description | This commit | Owner still must run desktop/safety checks on local Desktop + enable GitHub Dependency graph (`review`) |
| Desktop engine & hardware safety nets | `--doctor`, `--doctor-ui`, `--selftest`, `--calibrate`, `--login`, real Chrome/Claude/Gemini/Antigravity, `Docker`, `ISCC.exe` | **not run** | Forbidden in unattended background session (`desktop` mouse/keyboard/window control) and `docker`/`ISCC.exe` not installed on host | — | Needs owner on Start-menu PowerShell (`desktop=Default`) per [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md) |

### 10.2 Timeout verification follow-up (2026-12-15, `57817ef` → `1bf6e87`)

- **CI on `57817ef`:** All workflows green (`CodeQL`, `analyze`, `test-agent` **`919 passed in 98.70s`**, `90%` coverage, `typecheck-build-audit`, `build-site`, `build image`, `lighthouse`, `gitleaks`, `Vercel Preview Comments`), `0` open CodeQL alerts; only `review` (`Dependency review`) failed on the disabled GitHub Dependency graph setting.
- **Default-timeout live run (`20261215-132321`, `HUSH_MODEL_TIMEOUT_S=90`, `600 s` harness cap):** Completed with **exit `0`** in `562.7 s` (`gemma-4-26b-a4b-it` → fallback `gemma-4-31b-it`; 11 `[busy]` `503` retries; `README.md` accurate; **`8 passed in 0.05s`** on `pytest -q`).
- **20 s forced-timeout run & bug fix (`20261215-133256` → `1bf6e87` → `20261215-133933`):** `20261215-133256` showed that Google GenAI converts a short HTTP deadline into `504 DEADLINE_EXCEEDED`, which missed `core/retry.py`'s retry list and escalated immediately. Commit `1bf6e87` added `504`, `DEADLINE_EXCEEDED`, and `timed out` to `RETRYABLE_PATTERNS` + `is_retryable_error()` with a failing-first regression test (`tests/test_b1_model_errors.py`, `19 passed`). Re-running `HUSH_MODEL_TIMEOUT_S=20` (`20261215-133933`) retried 6 separate `504` timeouts cleanly with `[busy] The model is busy; waiting...` and exited **`0`** in `320.4 s` (**`8 passed in 0.05s`**, `README.md` accurate). Part B interactive desktop checks await the owner's `"GO DESKTOP"` signal.

---

## 11. Browser choice & local profile import (2026-12-15)

**Goal:** Remove Chrome-only hard-coding and let operators select `chrome` (default), `brave`, `edge`, `chromium`, or `auto` (`--browser` / `HUSH_BROWSER` / `HUSH_BROWSER_PATH`), keep isolated profiles at `%LOCALAPPDATA%\Hush\<browser>-profile`, optionally import a local browser session (`--import-profile` / `HUSH_IMPORT_PROFILE=1` reading only cookie `host_key` domains read-only, never cookie values or `Login Data`), and manage these preferences from the dashboard.

### 11.1 Implementation summary

- **`agent/core/browsers.py`:** Single source of truth for supported Chromium browsers (`chrome`, `brave`, `edge`, `chromium`, `auto` preference order `brave -> chrome -> edge -> chromium`), binary resolution (`--browser` flag > `HUSH_BROWSER` env > `chrome`; `HUSH_BROWSER_PATH` + legacy `HUSH_CHROME_PATH`/`CHROME_PATH`), strict validation failing fast on unknown names or missing paths, read-only SQLite `host_key` scan to select the most recently used profile covering `claude.ai` + Google/Gemini, Win32 shared-read copy fallback skipping caches and password stores, copied-only first-run/welcome suppression, and path-confined `--forget-browser-profile`.
- **Backend wiring:** Updated `core/browser_driver.py`, `core/accounts.py`, `core/readiness.py`, `core/doctor.py`, `core/selftest.py` (`browser` main stage + `chrome` alias), `core/cli.py` (`--browser`, `--import-profile`, `--forget-browser-profile`), `core/pipeline.py`, `core/prompts.py`, `server/runner.py`, and `server/app.py` (`POST /api/actions/import-profile`, browser allowlist validation, non-secret env forwarding).
- **Dashboard & hygiene:** Updated `src/app/SettingsView.tsx`, `src/app/api.ts`, `src/app/mock.ts`, `.env.example`, `.gitignore` (`*-profile/`), `scripts/collect-diagnostics.ps1` (strips `*[-_]profile`, `Cookies`, `Local State`, `Login Data`, `Preferences`), and documentation (`CHANGELOG.md`, `README.md`, `docs/SECURITY.md`, `docs/TROUBLESHOOTING.md`, `docs/DESKTOP_RUN_SHEET.md`, `docs/MORNING_CHECKLIST.md`).

### 11.2 Headless verification (Part 1)

All Part 1 checks ran headless without touching mouse, keyboard, real Chrome/Brave windows, or network profiles. Live `--doctor`, `--selftest`, and `--import-profile` against the owner's machine were **not run** in Part 1 and are deferred to Part 2.

- **Syntax, CLI & resolver:** `python -m py_compile` clean across all modified `core/*.py`, `server/*.py`, and `tests/test_browsers.py`; `python orchestrator.py --help` lists `--browser`, `--import-profile`, `--forget-browser-profile`, and `browser` / `chrome` selftest stages; `resolve_browser(..., require_exe=False)` resolved `chrome`, `brave` (`AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe`), `edge`, `chromium` (`None`), and `auto -> brave`.
- **Targeted Python tests (`187 passed in 66.33s`):** `tests/test_browsers.py` (pre-fix `5 failed` on `ImportError`, now passing), `test_accounts.py`, `test_browser_driver.py`, `test_t1_browser_driver_extra.py`, `test_t2_security_paths_extra.py`, `test_dpi.py`, `test_cli.py`, `test_server.py`, `test_server_access.py`, `test_doctor.py`, and `test_gemini_probe.py` (including server `422` rejection on unknown browsers, `POST /api/actions/import-profile`, MRU `host_key`-only selection, read-share lock fallback + skipped-file logging, `--forget-browser-profile` containment, and `scripts/collect-diagnostics.ps1` zip exclusion).
- **Web checks (`node` / `tsc`):** `npx tsc --noEmit` exit `0`; `npm run test:site` **`33 passed, 0 failed`**; `SITE_STRICT=1 npm run build` built **`30` pages**, exit `0`.
- **CI on `build/launch` (`b8d3de5`):** `test-agent` **`927 passed, 1 skipped in 104.40s`** (`88.47%` total coverage; `core/browsers.py` `78%`; `ruff`, `mypy`, `bandit`, `pip-audit` clean), `CodeQL` **`completed | success`** (`0` open alerts), `analyze (python)`, `analyze (javascript-typescript)`, `typecheck-build-audit`, `build-site`, `lighthouse`, `build image`, `gitleaks`, and `Vercel Preview Comments` all **`completed | success`** (`review` failed solely on owner-level GitHub Dependency graph setting).

---

## 12. Desktop run (Brave) (2026-12-15)

**Status:** **not run** (stopped cleanly at pre-flight interactive-desktop check per safety guard).

1. **Pre-run notice dispatched:** Printed the 60-second start notice in chat and dispatched a Windows desktop toast notification (`"Hush desktop run starting in 60 seconds. It will take the mouse and keyboard. Press Ctrl+Alt+K or move the mouse to the top-left corner to stop it."`), then waited 60 seconds.
2. **Interactive desktop guard check:** `python -c "from core.desktop_session import get_desktop_session; print(get_desktop_session())"` reported `DesktopSessionInfo(platform='win32', session_id=6, session_name='Console', desktop_name='exebox-2VWBVMM7JCFPSEWD7CJNSNHGZZ', interactive=False, detail='session=6, SESSIONNAME=Console, desktop=exebox-2VWBVMM7JCFPSEWD7CJNSNHGZZ')` (`LogonUI.exe` absent, `OpenInputDesktop` handle `True`).
3. **Outcome:** Because the automation shell executes inside an isolated Win32 desktop (`exebox-2VWBVMM7JCFPSEWD7CJNSNHGZZ`) rather than the interactive `Default` desktop, `--import-profile`, `--selftest basic|model|browser|claude|gemini|antigravity|killtest`, `--calibrate`, and the supervised Brave desktop build were **not run** and no bypass (`HUSH_ALLOW_NON_INTERACTIVE`) was used.
4. **Owner action required to run Part 2 on physical desktop:** Open a normal Start-menu PowerShell window (`desktop=Default`), change to `agent/`, set `$env:HUSH_BROWSER = "brave"` and `$env:GEMINI_API_KEY` for that session, and follow [DESKTOP_RUN_SHEET.md](DESKTOP_RUN_SHEET.md) starting with `python orchestrator.py --browser brave --import-profile` and `python orchestrator.py --selftest basic`.
