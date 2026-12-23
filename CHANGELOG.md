# Changelog

All notable changes to Hush are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/) once it reaches 1.0. Until then, minor versions may change behaviour.

## [Unreleased]

### Changed

- **Landing page, README and site pages rewritten in plain language.** The sections after "How it works" now say what each step does, show the real on-screen cursor and control window, and list where the project stands (test count, what has been checked on a real Windows desktop) instead of marketing numbers. The README is short; the deep reference moved to `docs/TECHNICAL_REFERENCE.md`. Privacy and terms no longer contain placeholders. The demo dashboard is marked `noindex`.
- **Dashboard Settings has a "While it runs" card:** show or hide the cursor and control window, turn on the privacy shield, and set a model-call limit. The settings are validated on save and passed to the run (`--no-overlay`, `--privacy-shield`, `--max-calls`). The API engine now also counts usage and honours the call and token limits.
- **Default model is now `gemini-3.5-flash-lite`**, which answered reliably in testing while the Gemma models were often busy (HTTP 503). Gemma 4 (`gemma-4-26b-a4b-it`) is the automatic fallback. Set `GEMMA_MODEL=gemma-4-26b-a4b-it` or pass `--model gemma-4-26b-a4b-it` to run Gemma as the main model.

### Added

- **Headless power-user suite (`core/project_export.py`, `core/project_verify.py`, `core/run_compare.py`, `core/webhooks.py`, `core/scheduler.py`, `core/markdown_report.py`):**
  - Safe path-confined generated project file browser and ZIP export (`/api/runs/{id}/files`, `/file`, `/export.zip`, skipping `.env*`, `node_modules`, `.venv`, symlinks, and reserved Windows device names).
  - Offline post-build verification gate (`README.md`, Python syntax via `py_compile`, optional `pytest`, and offline `package.json` validation) exposed at `/api/runs/{id}/verify-project` and in `ReportCard`.
  - Side-by-side run comparison (`/api/runs/compare?a=<id>&b=<id>`) with metric deltas, file diffs, highlights, and a compare picker in `HistoryView`.
  - SSRF-safe Slack, Discord, and HMAC-signed generic JSON webhook alerts (`core/webhooks.py`).
  - Quiet-hours and scheduled-start helpers (`core/scheduler.py`) with kill-switch-aware chunked waiting.
  - Redacted copy-paste-ready Markdown run summary generator (`/api/runs/{id}/report.md` and **Copy Markdown** button in `ReportCard`).
- **Developer experience suite (`core/failure_classifier.py`, `core/cost_estimate.py`, `core/pipeline_presets.py`, `core/run_tags.py`):**
  - Smart run failure classifier returning plain-English fix hints for exit codes and audit errors (`/api/runs/{id}/diagnosis` + banner in `ReportCard`).
  - Dry-run time, call, token, and optional cost estimator (`/api/estimate`, no hardcoded prices; reads optional `HUSH_PRICE_IN_PER_M`/`HUSH_PRICE_OUT_PER_M`).
  - Built-in validated pipeline presets (`full-research`, `quick-prototype`, `test-driven`, `docs-first`) via `/api/pipeline/presets` and a preset dropdown in `PipelineView`.
  - Local run pinning, tags, and redacted notes (`/api/runs/{id}/meta`) plus search filter and pin/tags controls in `HistoryView`.
  - CLI scheduling flags (`--start-at`, `--quiet-hours`, `HUSH_START_AT`, `HUSH_QUIET_HOURS`) and webhook notification flags (`--webhook-url`, `--webhook-format`, `HUSH_WEBHOOK_URL`, `HUSH_WEBHOOK_FORMAT`, `HUSH_WEBHOOK_SECRET`).
- **Visible cursor and glass control window (`core/overlay_*.py`):** during a real run on Windows, a cute pointer shows what the agent is doing: it glides to each button it is about to click (browser clicks too, which never move the real mouse), taps with a ripple, types with a speech bubble, naps while paused and asks with a "?". A small frosted-glass window shows what Hush is doing, the step count and elapsed time, and has Pause/Resume, Stop, Yes/No for approval questions, and a text box to tell Hush something or answer its question. It dodges out of the way before the agent clicks where it sits, never takes keyboard focus unless you click the text box, and is hidden from the agent's own screenshots. `python orchestrator.py --bar-tour` shows a 30-second demo, `--bar` opens the window on its own (type what to build), `--no-overlay` or `HUSH_OVERLAY=0` turns it off. The window only reads a small status file and writes the same control files the dashboard uses (pause, notes, a new stop file, answers).
- **Pause and take over (Ctrl+Alt+P):** press it during a run to freeze the agent before its next click or keystroke so you can use the mouse and keyboard yourself, press it again to hand control back. When resumed, Hush is told you may have changed things and looks at a fresh screenshot before acting. Ctrl+Alt+K still stops the run even while paused. The glass window's Pause button does the same.
- **Approve from your phone:** when Hush asks a yes/no question and `NTFY_TOPIC` is a private topic (16+ characters, not a well-known name like `hush`), the phone notification has **Yes** and **No** buttons. The buttons post to a one-run random reply topic that Hush then reads; only the exact words yes/no are accepted, and only answers sent after the question opened. Typing in the terminal or the glass window still works and the first answer wins. Turn it off with `HUSH_PHONE_APPROVE=0`. Anyone who learns the topic can read the prompts, so use a long random topic (or a self-hosted ntfy with an access token).
- **Run replay (`core/replay.py`):** every run keeps a small time-lapse of what the agent saw: screenshots (shrunk to 720 px JPEGs, about 150 per run and 24 MB at most, older ones thinned out) are saved in `runs/<id>/replay/`, and at the end of the run Hush writes `replay.html`, a single file you can open to play, scrub and step through the run with a caption for each step (for example "Clicking a button"). Captions never contain typed text or prompts. `python orchestrator.py --replay [RUN_ID]` rebuilds it, the dashboard server serves it at `/api/runs/<id>/replay`, and `HUSH_REPLAY=0` turns recording off. The pictures stay on your computer in the run folder.
- **Privacy shield (`--privacy-shield`, `HUSH_PRIVACY_SHIELD=1`, off by default):** blurs the desktop screenshots that go to the model everywhere except the window in the foreground and any window whose title contains a word from `HUSH_SHIELD_KEEP` (default `Claude, Gemini, Antigravity, Hush`). The picture keeps its size, so clicks still land correctly. Limits: it works from window rectangles (a kept window that is partly covered shows what covers it), some notification pop-ups are not detected, and if the foreground window cannot be found the screenshot is sent as it is and `privacy_shield_skipped` is logged. The audit log records only how many windows were kept, never their titles.
- **Usage meter and optional caps (`core/usage_meter.py`):** the glass window shows tokens and model calls for the run, and Hush prints a usage line at the end. Set a cap and Hush warns at 80% and stops cleanly at 100% (exit code `9`, resume later with `--resume latest`): `--max-tokens N` / `HUSH_TOKEN_LIMIT`, `--max-calls N` / `HUSH_CALL_LIMIT`, and for your daily free quota across runs `HUSH_DAILY_CALL_LIMIT` / `HUSH_DAILY_TOKEN_LIMIT` (the day's total is kept in `%LOCALAPPDATA%\Hush\usage_daily.json`). Nothing is capped unless you set it. No prices are built in: set `HUSH_PRICE_IN_PER_M` / `HUSH_PRICE_OUT_PER_M` (your price per million tokens) to see a cost estimate.
- **Preflight check (`--preflight`):** one command checks everything a desktop run needs before it starts (interactive desktop, browser and profile, Antigravity, API key, the model answering, free disk space, learned selectors) and prints `[PASS]/[WARN]/[FAIL]` lines with a fix for each problem. A real Windows run now does the local part of this check automatically and stops early with the fixes instead of failing half-way; `--skip-preflight` skips it.
- **Screenshot fallback for the Antigravity Hub (`core/desktop_vision.py`):** if the folder dialog does not open after clicking the saved Hub positions, Hush takes a screenshot, asks the model where the project selector and New Project are, and clicks them, but only inside the Hub window and without typing. Positions that open the dialog are saved to `config/calibration.json`, so later runs click them directly. Limited to 6 model calls per run; off with `--no-self-heal`.
- **DOM agent (`core/dom_agent.py`):** when a configured selector for a Claude/Gemini control stops matching, Hush lists the page's visible interactive elements (role, label, menu state, placeholder) and asks the model which one is the control, using text only. If the control is hidden in a menu, it clicks its way there from the element list, and only then falls back to a screenshot. Same safety rules as before (numbered elements only, no typing, no delete/pay/sign-out, account labels masked, capped, audited, off with `--no-self-heal`). It uses Playwright and your existing Gemini key: no paid service, no new dependency.
- **Selector memory (`core/selector_memory.py`):** a selector the DOM agent finds is saved in `%LOCALAPPDATA%\Hush\learned_selectors.json` and tried first next time, so a repaired control needs no model call on later runs. Only selectors are stored (no page text, nothing personal); `HUSH_SELECTOR_MEMORY=0` turns it off.
- **Deep Research that cannot hang a run:** the report is read from Gemini's side panel, the export buttons count as "finished", and if research has not finished after `HUSH_DEEP_RESEARCH_MAX_MINUTES` (default 40) Hush opens a new normal chat and tells the agent to send the prompt there, instead of asking you whether it finished.
- **Offline replica tests (`tests/test_replica_e2e.py`):** a local copy of the Gemini page (both composer layouts, the `+` menu and its hover sub-menu, Deep Research chip, Start research plan, report panel, stale labels) driven by the real browser code in a real Chromium. Skipped where no Chromium is available.
- **Quick test mode (`--quick-research`, `HUSH_QUICK_RESEARCH=1`):** skips Gemini Deep Research, which can take 20+ minutes, and sends the same research prompt in the normal Gemini chat so the later steps (Claude build prompt, Antigravity build, graph review) can be tried quickly. `scripts/run-remaining-tests.py --quick-research` passes it on.
- **Screenshot self-help:** when Hush cannot find a button or menu in Claude or Gemini, it now takes a screenshot of the browser page, lists the clickable elements it can see, and asks the model which one to click next (up to 4 clicks, 6 times per run) before it asks you. It only clicks elements from that list, never types, refuses delete/pay/sign-out style controls, masks account names and e-mail addresses in labels, and logs every attempt to the audit log. Turn it off with `--no-self-heal` or `HUSH_SELF_HEAL=0`; the screenshot is a picture of the Claude/Gemini page and is sent to the model API when it is used.
- **Multi-browser choice (`chrome`, `brave`, `edge`, `chromium`, `auto`) and local profile import:** Choose a Chromium-based browser via `--browser <name>` or `HUSH_BROWSER` (`flag > env > chrome`), or point to a binary with `HUSH_BROWSER_PATH`. Dedicated isolated Hush profiles stay under `%LOCALAPPDATA%\Hush\<browser>-profile`. Added `--import-profile` (and `HUSH_IMPORT_PROFILE=1`), which inspects only cookie `host_key` domains read-only to find the profile used for `claude.ai` and Google/Gemini and copies local login state (never passwords, cookies values, or caches) into the Hush profile without closing your browser, plus `--forget-browser-profile` and Control Panel Settings controls (`browser`, `browser_path`, `import_profile`, and `Import my browser login`).

### Fixed

- **Fresh window per run never appeared:** Playwright only noticed the new window while one of its own calls was running, so the old tabs were (safely) never closed. Verified now over a CDP connection like the real run.
- **False "please log in to Gemini" after a reload:** the logged-in avatar link also points at accounts.google.com, so the sign-in check now only matches real sign-in links.
- **One fresh window per run, no unused tabs:** every run now opens a new window in the dedicated Hush browser and closes the tabs left over from earlier runs (if the new window cannot be opened, nothing is closed). While running, any tab nothing is using (not the Claude/Gemini tab, not a sign-in popup) is closed. Only the Hush browser is touched, never your own. Turn the fresh window off with `HUSH_FRESH_WINDOW=0`.
- **Extra browser tabs and lost tab:** `open_url` now opens links in the dedicated Hush browser (it used to open them in your default browser), the tab used for Claude/Gemini is remembered and reused, an empty tab is reused instead of adding a second one, and stray empty tabs are closed (tabs with content are never closed).
- **Deep Research "Start research":** `browser_wait_done` now clicks the Start research button itself, waits at least 40 minutes for Deep Research, prints a progress line every 2 minutes, and reloads a tab that shows nothing new for 5 minutes (up to 4 times).
- **Loop breaker no longer asks first:** the first alerts are answered automatically with a fresh screenshot and a nudge (use `browser_wait_done` for long tasks, click visible buttons, try something else); you are asked only after 4 automatic answers without progress. Alternating `screenshot`/`wait` polling is no longer treated as a loop by itself (an unchanging screen still is).
- **Gemini Deep Research could not be found:** Gemini no longer has a Deep Research button on the page; it is under the message box's `+` menu, in `More tools`. Hush now follows that menu by its labels (so it works with the box centred on a new chat or docked at the bottom of a conversation), checks that the Deep Research chip really appeared, and `--selftest gemini` now includes a `gemini deep research` check.
- Waiting for Antigravity to finish no longer treats an empty project folder as finished. Before, a build whose agent took more than the quiet period to write its first file was declared done with nothing built.
- Antigravity 2.x ("Hub") support in the desktop driver. The Hub ignores a folder argument, so Hush now adds its project folder through the Hub's project selector and sends the prompt to the chat box. It is detected from the window title, or forced with `HUSH_ANTIGRAVITY_MODE=hub`; click positions can be overridden in `config/calibration.json`. Not yet verified on a real Hub run.
- A single stuck model request could hang a run forever with no output. Requests now time out after 90 s (`HUSH_MODEL_TIMEOUT_S`) and are retried as "model busy". `python -m unittest` is allowed in the API engine, as its playbook already told the model.

### Changed

- The landing page's first screens are now in the HTML itself (pre-rendered at build time), so the page shows before its scripts have run. With real network throttling in a lab run, the largest element paints at 2.1 s instead of 5.6 s. Total blocking time went up, from 145 to 306 ms; see [docs/PERFORMANCE.md](docs/PERFORMANCE.md).
- The hero video's WebM version was re-encoded for a sharper picture (0.9 MB to 1.2 MB).

### Fixed

- The Vercel preview build failed because `.vercelignore` excluded the file the site build reads the version from.
- A mouse-corner fail-safe during an API-engine run ended the run with a crash instead of exit code 2.
- The fallback model was never used in real runs. It is now, and it stays in use once the main model has failed.
- Access tokens and more key formats are removed from the events, report and run list the dashboard shows.
- The landing page's hero text no longer overlaps the "HUSH" wordmark on phones, tablets and laptops (below 1536 px wide the text sits above the wordmark), and the top menu stays on one line on tablets. Checked at 15 sizes from 320 to 2560 px wide: no overlap and no sideways scrolling.
- Accessibility: one skip link on the landing page, headings in order, a valid event list.

## [0.9.0] - Launch preparation

This is the first version that is organised as a product rather than a demo. Several parts below have been written but have
not yet been verified end to end against the live sites; see [Known limitations](/docs/limitations/)
and [docs/LAUNCH_CHECKLIST.md](docs/LAUNCH_CHECKLIST.md) for the honest status.

### Added

- **Insights** at the top of the History tab: runs, success rate, time, tokens and an optional cost estimate you control.
- **Help tab**, first-visit welcome tour, keyboard shortcuts, and **Report a problem** with a copyable diagnostics bundle
  that contains no secrets.
- **Run queue**: line up several ideas and let Hush work through them one after another.
- **Version and update check** in the dashboard footer (`/api/version`). The check only reads the public GitHub releases page,
  and only when you press the button.
- **Optional access token** for the control server (`HUSH_ACCESS_TOKEN`), a login gate in the dashboard, and rate limits on
  actions that change state. Required whenever the server listens on anything other than your own computer.
- **Docker image and compose file** for running the API engine on a server or a spare machine.
- **Static docs and legal pages**: getting started, tutorials, security, privacy, terms (drafts), pricing, roadmap, changelog,
  support, press kit and brand assets, generated at build time with no extra dependencies.
- **Waitlist form** on the landing page (stores nothing in the browser; sends to a webhook you configure; falls back to a GitHub issue).
- Structured data (JSON-LD), sitemap, robots, web manifest, `security.txt` and an RSS feed of the changelog.
- Lighthouse CI configuration and performance budgets, CodeQL, secret scanning and a release workflow with SBOM and build provenance.
- Community files: security policy, code of conduct, contributing guide, support guide, issue and pull request templates,
  code owners, Dependabot and pre-commit configuration, editor config, dev container.
- Packaging: a reproducible portable Windows bundle (`tools/make_portable.py`) and an Inno Setup installer script (experimental,
  not code-signed).
- Business and operations documents in `docs/`: go-to-market, roadmap, metrics, pitch outline, launch checklist and launch copy,
  demo script, brand guide, hosted-architecture design, performance plan, threat model and a security questionnaire.

### Changed

- The landing page and metadata now describe both engines (desktop and API) and link to docs, pricing, security and legal pages.
- Dashboard tabs load on demand, so the first screen is smaller.
- Static dashboard responses are compressed, and hashed assets are cached for a year.
- Stronger response headers for the hosted site (content security policy, HSTS, cross-origin isolation headers).

### Security

- The server refuses to start on a non-local address unless an access token is set.
- Rate limiting on starting runs, saving keys, refining ideas and model tests.

## [0.8.0] - Control panel and API engine

### Added

- **API engine** (`--engine api`): builds with the official Gemini API and confined file tools. No browser, no screen control.
- **Background mode**: runs the browser in a separate window you do not have to watch.
- **Live view**: the newest screenshot of what the agent is looking at, with the element it is about to click.
- **Pause, resume and "Tell Hush something"** while a run is going.
- **Stuck detection**: the run stops with a clear reason when the agent repeats itself or keeps failing.
- **Run reports**: a plain-language `REPORT.md` for every run, including token use.
- **Results cards**: prompts and reports the run saved, the project it built, download as a zip, open folder.
- **Template gallery**, **My templates**, **Improve my idea**, **pipeline export and import**.
- **Setup tab** with one-click checks, model test and a guided sign-in window.
- **Finish check**: refuses an empty or broken "finished" report, up to twice.
- Browser and tab alerts when Hush needs you.
- `Start-Hush.bat` for one-click start on Windows.

### Fixed

- A test that could hang the suite and CI.
- Chrome start-up on CI runners, and Linux-only test assumptions.
- Graphify is now found even when it is not on `PATH`.

## [0.1.0] - Prototype

### Added

- The Hush orchestrator: Gemma 4 drives Claude (plan), Gemini Deep Research (research) and Antigravity (build), with Graphify as
  code memory.
- Safety gates: escalation to a human for logins, CAPTCHAs, missing secrets and unclear requirements; allowlisted shell-free
  commands; loop breaking by perceptual hash; kill switch; mouse failsafe.
- Hash-chained, secret-redacted audit log and checkpoints with resume.
- Local control server and dashboard with pipeline editor.
- Landing page and interactive simulator.

[Unreleased]: https://github.com/akshayjadhav237237-cmd/hush-agent/compare/main...HEAD
