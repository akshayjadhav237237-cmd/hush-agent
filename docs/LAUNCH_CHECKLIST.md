# Launch checklist

**Written:** 2026-12-11. **Version in the repository:** 0.9.0 (no release has been published).

This is the honest list of what stands between "the code exists" and "a stranger can find Hush, trust it and use it". Two words are used on purpose:

- **Built** means the code or document is in the repository.
- **Verified** means a person ran it and saw it work.

A box is ticked only when something is **verified**. Almost everything below is built and not yet verified, because the verification pass has not been done. That is not a failure: it is the next step, and this page is the list for it.

## 1. Where things stand

| Area | Built | Verified | Notes |
| ---- | :---: | :------: | ----- |
| API engine (`--engine api`): files and a short command list, official Gemini API only | yes | **no** | Unit-tested earlier in the project. Never run against a live key for a full project since the latest changes. |
| Desktop engine (Windows 11): Chrome, Claude, Gemini, Antigravity | yes | **no** | The self-test passed on one laptop (8 of 8 basic checks). No full real run against the live sites has been done. |
| Dashboard (run, watch, pause, History, Insights, Help, queue, tour) | yes | partly | Built and previewed before. The newest parts are untested. |
| Control server: access token, rate limits, version check, diagnostics | yes | **no** | New code. Tests are written but not run in this branch. |
| Docker image and compose file | yes | **no** | Never built. |
| Portable Windows bundle and installer script | yes | **no** | Never built. Not code-signed. |
| Website and docs generator | yes | **no** | Never built in this branch. |
| Landing page, waitlist form and function | yes | **no** | The form needs a webhook (section 4). |
| CI: tests, lint, types, security scans, Lighthouse, release | yes | **no** | Workflows have not run on this branch. One earlier run (PR 37, Agent Tests) **failed and its cause was not looked at**. |
| Legal pages | draft | n/a | Written as drafts. No lawyer has seen them. |
| Business documents | yes | n/a | Hypotheses, not facts. |

## 2. Blockers: do not announce before these

### 2.1 Verify what is built

- [ ] **Python:** `ruff`, `mypy`, `bandit`, `pytest` with the 75% coverage floor. Fix what fails.
- [ ] **Web:** `npm ci`, type-check, `npm run build`, `npm run test:site`.
- [ ] **Site:** build with `SITE_STRICT=1` so a broken internal link fails the build. Open `dist/` and click through the docs.
- [ ] **CI on the branch:** every workflow green, including the one that failed on PR 37 (find out why first).
- [ ] **Docker:** `docker compose up --build`, sign in with the token, run a demo-mode run, check the health check turns "healthy".
- [ ] **Portable bundle and installer:** build both on a clean Windows machine, install, uninstall, start the dashboard.
- [ ] **Lighthouse:** run it (see [PERFORMANCE.md](PERFORMANCE.md)). Write the real scores into this page and the performance doc, then raise the assertions in `lighthouserc.json` from `warn` to `error`.
- [ ] **Accessibility:** keyboard-only pass through the landing page, docs and dashboard. Screen-reader check on the login gate and the run view.

### 2.2 First real runs

- [ ] **API engine, live key:** run a template end to end. Read the report and the audit log. Press **Verify audit**.
- [ ] **Desktop engine, Windows 11, watched by a person:** the whole workflow against live Claude, Gemini and Antigravity. Write down what broke.
- [ ] **Safety nets on the real machine, before anything else:** `Ctrl+Alt+K`, mouse-corner abort, the dashboard Stop button, pause and resume. These are the claims in [SECURITY.md](SECURITY.md) that nobody has verified on hardware.
- [ ] **Usage-limit wait:** confirm that Hush waits for a reset and stops cleanly when the kill switch is pressed during the wait.

### 2.3 Legal and identity

- [ ] Decide **who the business is**: a legal entity, or an individual for now. Fill `[Company name]`, `[jurisdiction]` and `[contact email]` in `site/terms.md`.
- [ ] Get the privacy page and terms **reviewed by a lawyer**. Keep the `draft: true` banner until then.
- [ ] Name the service behind the waitlist webhook on the privacy page (the placeholder says so).
- [ ] **Check the name "Hush"** for trademark conflicts and for a usable domain and handle. This has not been done.
- [ ] Decide whether the project may be described as affiliated with anyone. Today the site says it is **not** affiliated with Google, Anthropic or OpenAI. Keep that sentence.

### 2.4 Contact addresses

- [ ] A mailbox for security reports (GitHub private vulnerability reporting works without one, and is the documented route).
- [ ] A mailbox for code-of-conduct reports, so reports do not depend on one person's GitHub account.
- [ ] A support route you will actually watch. Update `site/support.md`, `SUPPORT.md` and `.github/ISSUE_TEMPLATE/config.yml` to match.
- [ ] If you add a security mailbox, add it as a second `Contact:` line in `tools/build-pages.mjs`, which writes `.well-known/security.txt` (today it points to GitHub's private advisory form). Check the `Expires:` date is renewed at each build.

## 3. Before a public announcement

### 3.1 Repository

- [ ] Merge the branch (one pull request). Squash or rebase as you prefer.
- [ ] Turn on in GitHub: **private vulnerability reporting**, **Dependabot alerts and security updates**, **secret scanning** and **push protection**, **branch protection** on `main` (require the CI checks).
- [ ] Set **Pages source** to GitHub Actions if you deploy there (see section 4).
- [ ] Tag `v0.9.0` and let the release workflow run. Check that it attaches the SBOM, `SHA256SUMS.txt` and the build attestation. Read the generated notes.
- [ ] Pin the newer third-party actions to commit SHAs: Gitleaks, Lighthouse CI, the SBOM action, and any other action referenced by a version tag. The core ones are already pinned. (The earlier sandbox could not look the SHAs up.)
- [ ] Resolve the `[FILL: ...]` fields in `SUBMISSION.md` (demo video, event name, team) or remove the file's hackathon section if it no longer applies.
- [ ] Add repository topics and a short description. Upload `/og.png` as the social preview image.

### 3.2 Website

- [ ] Choose the host. **Vercel** gives you the security headers in `vercel.json` and the `/api/waitlist` function. **GitHub Pages** is fine for static pages but cannot set those headers and has no functions: the form falls back to a GitHub issue there.
- [ ] Set the environment variables below.
- [ ] Buy a domain if you want one. Set `SITE_URL` so the canonical addresses, sitemap and feed use it.
- [ ] If you turn on Plausible, **also** allow `https://plausible.io` in the `script-src` and `connect-src` parts of the CSP in `vercel.json`. Without that the browser blocks it and the privacy page then names a tool that is not working.
- [ ] Submit the sitemap to Google Search Console and Bing Webmaster Tools.
- [ ] Check the link preview in a chat app and on LinkedIn. Redo `og.png` if it looks wrong.

### 3.3 Product

- [ ] A clean-machine install following only [Getting started](../site/docs/getting-started.md). Anything you had to guess is a bug in the docs.
- [ ] Watch **three people who have never seen Hush** install it and run API only mode. Do not help. Write down where they stopped. Fix. Repeat (see [METRICS.md](METRICS.md)).
- [ ] Record the demo video from [DEMO_SCRIPT.md](DEMO_SCRIPT.md). Show Demo mode for the safe path and one real API-engine run for the honest one.
- [ ] Read the [limitations page](../site/docs/limitations.md) aloud. Every sentence must still be true on launch day.

## 4. Settings you must fill in

| Where | Name | What it is for | Required? |
| ----- | ---- | -------------- | --------- |
| Vercel project (or other host) | `WAITLIST_WEBHOOK_URL` | Where early-access emails go (Slack incoming webhook, Zapier, Make, Apps Script). Without it the form says it cannot take requests and links to GitHub. | For the form |
| Build environment | `SITE_URL` | The public address, e.g. `https://example.com`. Vercel's production domain is the fallback. | Recommended |
| Build environment | `PLAUSIBLE_DOMAIN` | Adds cookieless page-view counting to public pages (never to the dashboard). Needs the CSP change in section 3.2. | Optional |
| GitHub secrets | none required | Workflows use the built-in token. Add a Docker registry login only if you decide to publish an image. | n/a |
| Your `.env` (never committed) | `GEMINI_API_KEY`, `HUSH_ACCESS_TOKEN`, optional `NTFY_TOPIC` | Running Hush itself. | To run |

## 5. Placeholders still in the repository

| File | Placeholder | Fill with |
| ---- | ----------- | --------- |
| `site/terms.md` | `[Company name]`, `[jurisdiction]`, `[contact email]` | The real entity, governing law and a mailbox, after legal advice |
| `site/privacy.md` | "Placeholder: to be filled in at launch" in the early-access section | The name of the service that receives waitlist emails |
| `SUBMISSION.md` | `[FILL: VIDEO_SRC]`, `[FILL: HACKATHON_NAME]`, `[FILL: TEAM]` | Hackathon details, or remove |
| `site/pricing.md` | Plans have no prices | Leave empty until real users have been asked. See [GO_TO_MARKET.md](GO_TO_MARKET.md) |
| `lighthouserc.json` | Category assertions are `warn` | Change to `error` after the first green run |

## 6. Launch day

- [ ] Post in this order, one at a time, with a gap, so you can answer each thread: the repository README is the link everywhere. Copy is in [LAUNCH_COPY.md](LAUNCH_COPY.md).
- [ ] Be at the keyboard for six hours. Answer issues and comments fast and honestly. "That is not built yet" is a good answer.
- [ ] Keep a running list of every question. The ones asked twice go into the FAQ the same day.
- [ ] Watch: the security inbox and private advisories, CI, the Pages or Vercel deploy, and the waitlist webhook.
- [ ] Do **not** claim customers, revenue, benchmarks or "production ready". None of those is true yet.

## 7. First 30 days

- [ ] Reply to every issue within two working days, even if only to say you saw it.
- [ ] Ship a patch release for the worst first-run problem. Say so in the changelog.
- [ ] Talk to at least five people who might pay ([GO_TO_MARKET.md](GO_TO_MARKET.md)). Ask about their last month, not about Hush.
- [ ] Fill in the numbers in [METRICS.md](METRICS.md) that you can really measure. Leave the rest blank.
- [ ] Decide to continue, change course or stop, using the thresholds in [METRICS.md](METRICS.md).

## 8. Decisions only the owner can make

1. Whether this is a company, a side project or a portfolio piece, and what you will spend on it.
2. Which model providers to support first, and who pays for model usage in a paid plan (bring your own key is the plan today).
3. Whether the desktop engine stays a power-user mode or is removed from the public pitch because of other sites' terms. The business brief recommends the API engine as the thing to sell.
4. Prices, and when to ask for them.
5. Whether to accept outside contributors' code, and under what agreement (the repository uses Apache 2.0 and the contribution guide).

See also: [ROADMAP.md](ROADMAP.md) · [THREAT_MODEL.md](THREAT_MODEL.md) · [PERFORMANCE.md](PERFORMANCE.md) · [BUSINESS.md](BUSINESS.md)
