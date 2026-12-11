# Contributing to Hush

Thank you for helping. Hush is a small project, so a clear issue or a focused pull request goes a long way.

By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md). By contributing code you agree that your
contribution is licensed under the [Apache License 2.0](LICENSE), the same as the project.

## Ways to help

- **Try it and tell us what broke.** The most useful bug reports include your Windows version, which engine you used
  (desktop or API), and the text from **Help → Copy diagnostics** in the dashboard (it contains no secrets).
- **Fix a site change.** Claude, Gemini and Antigravity change their pages often. Selector fixes live in
  `agent/core/browser_driver.py`, `agent/core/antigravity_driver.py` and `agent/core/ui_locator.py`.
- **Write a template.** Starter ideas live in `src/app/templates.ts`.
- **Improve the docs.** Tutorials live in `site/docs/`; they are plain Markdown.
- **Report a security problem** privately, as described in [SECURITY.md](SECURITY.md).

## Project layout

| Path | What lives there |
| ---- | ---------------- |
| `agent/core/` | The agent: loop, engines, drivers, safety checks, audit log, reports |
| `agent/server/` | The local control server (FastAPI) the dashboard talks to |
| `agent/tests/` | Unit and integration tests (pytest) |
| `src/app/` | The dashboard (React, TypeScript, Tailwind) |
| `src/v2/` | The landing page |
| `site/` | Docs, tutorials and legal pages as Markdown, built into static pages by `tools/build-pages.mjs` |
| `docs/` | Engineering and business documents |
| `.github/` | CI, security scanning and release workflows |

## Set up a development environment

You need Python 3.10 or newer and Node.js 22.

```bash
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent

# Backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r agent/requirements.txt -r agent/requirements-dev.txt

# Frontend
npm ci
```

Run the control server and the dashboard with hot reload in two terminals:

```bash
cd agent && python -m server.app          # http://127.0.0.1:8765
```

```bash
npm run dev                               # http://localhost:5173/app.html (proxies /api to the server)
```

You can also open the dashboard with simulated data and no server at all: `npm run dev`, then
`http://localhost:5173/app.html?demo=1`.

The `desktop` engine needs Windows, Chrome and the third-party apps. The `api` engine runs anywhere with a Gemini API key.
You do not need either to work on most of the code: the test suite stubs the model and the browser.

## Before you open a pull request

Run what CI runs:

```bash
cd agent
ruff check .
ruff format --check .
mypy .
bandit -q -r core server -ll
pytest --cov=core --cov=server --cov-fail-under=75
```

```bash
npx tsc --noEmit
npm run build
```

Pre-commit hooks can run the fast checks for you: `pip install pre-commit && pre-commit install`.

## Pull request guidelines

- Keep a pull request to **one idea**. Small and reviewable beats large and complete.
- Add or update tests for behaviour changes. Bug fixes should come with a test that failed before the fix.
- Update the docs and `CHANGELOG.md` (under **Unreleased**) when users would notice the change.
- Write commit messages that say **why**, not only what. Present tense, imperative mood: "Stop the run when the agent repeats itself".
- Fill in the pull request template honestly, including what you did **not** test.

## Rules that protect users

These are not negotiable, because the whole product depends on them:

1. **No secrets in code, logs, tests or screenshots.** API keys live in memory or environment variables only.
   `.env*` files are git-ignored; `.env.example` holds names, never values.
2. **No shell strings.** Commands are argument lists that pass the allowlist in `command_safety.py`. Do not add `shell=True`.
3. **Never turn off TLS verification** or Chrome's sandbox by default.
4. **Escalate, do not guess.** When the agent hits a login, a CAPTCHA, a payment or an unclear requirement, it must stop and ask.
   Do not "fix" that by clicking through.
5. **Stay honest in the docs.** Do not claim a feature works on a site or platform that nobody has verified.
   Mark plans as plans.
6. **Respect other people's terms.** Do not add features whose main purpose is to evade a provider's rate limits,
   account rules or abuse detection.

## Reporting bugs

Use the **Bug report** issue template. Include the version (shown at the bottom of the dashboard), the steps, what you expected,
and what happened. Attach `runs/<id>/REPORT.md` if you have one; check it for private information first.

## Questions

Open a **Question** via the issue chooser, or read [SUPPORT.md](SUPPORT.md).
