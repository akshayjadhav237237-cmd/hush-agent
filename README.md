<div align="center">

# Hush

**Builds quietly. Speaks only when it must.**

Version `0.9.0` · [![Agent Tests](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml/badge.svg)](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://python.org)

[Website](https://akshayjadhav237237-cmd.github.io/hush-agent/) ·
[Docs](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/) ·
[Demo dashboard](https://akshayjadhav237237-cmd.github.io/hush-agent/app.html) ·
[Changelog](CHANGELOG.md) ·
[Known limitations](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/limitations/)

</div>

Hush is an open-source coding agent that turns a plain project description into files in a folder. It works silently while steps succeed and pauses to ask you only when it needs a sign-in, a key, a decision, or help with a blocker.

![Hush's cursor clicking and typing, with the frosted control window in the corner](public/v2/media/overlay-preview.webp)

<sub>The cursor and control window drawn by Hush's own code. The window is hidden from the screenshots sent to the model.</sub>

> [!NOTE]
> **Pre-1.0 status (`0.9.0`).** Automated unit and mocked tests pass (1,128 collected tests across 91 files in `agent/tests/`). **0 of 8** desktop checks in `verification/real_desktop_results.json` are physically human-verified end to end. A full live Windows build driving Claude, Gemini, and Antigravity has not been independently confirmed yet.

## Two engines

| Engine | OS | How it builds | Tools / dependencies |
| --- | --- | --- | --- |
| **API engine** (`--engine api`) | Windows, macOS, Linux | Calls the official model API directly inside its own project folder. No browser, no mouse control. | Python 3.10+ and an API key (`GEMINI_API_KEY`, or `OPENAI_API_KEY` with `--provider openai`). Tools: `list_files`, `read_file`, `write_file`, `run_cmd`, `notify_human`, `finish`. |
| **Desktop engine** (default) | Windows | Drives Chrome and Antigravity on your desktop: asks Claude for a plan, sends research to Gemini Deep Research, hands build prompts to Antigravity, and maps the result with Graphify. | Windows desktop, Chrome (dedicated profile under `%LOCALAPPDATA%\Hush\chrome-profile`), Antigravity, Graphify CLI, Python 3.10+, and an API key. |

Use the API engine if you are not on Windows, do not want an agent moving your mouse, or want to avoid browser-UI automation.

## Quick start

You need Python 3.10 or newer and a [Gemini API key](https://aistudio.google.com/apikey) (the free tier is enough to test).

```bash
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent
pip install -r agent/requirements.txt
cd agent
```

Set your key:
- Command Prompt: `set GEMINI_API_KEY=your_key`
- PowerShell: `$env:GEMINI_API_KEY="your_key"`
- macOS / Linux: `export GEMINI_API_KEY=your_key`

Run the cross-platform API engine:

```bash
python orchestrator.py --engine api "a to-do app with due dates"
```

Run the Windows desktop engine:

```bash
python orchestrator.py --preflight
python orchestrator.py "a markdown editor with live preview"
```

On Windows you can also double-click `Start-Hush.bat` to install missing packages, build the dashboard, and open `app.html` on `http://127.0.0.1:8765`. See [Getting started](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/getting-started/) and [Your first run](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/first-run/).

For a local test with synthetic 1280x720 screens and mocked tools (still calls the model API for decisions):

```bash
python orchestrator.py --demo "a simple note app"
```

## Models and cost

| Role | Default | Environment variable / flag |
| --- | --- | --- |
| Primary model (Gemini/Gemma provider) | `gemini-3.5-flash-lite` | `GEMMA_MODEL` or `--model` |
| Automatic fallback model | `gemma-4-26b-a4b-it` | `GEMMA_FALLBACK_MODEL` |
| Optional OpenAI provider | `gpt-4o` | `--provider openai` (`OPENAI_API_KEY`, `OPENAI_MODEL`) |

The fallback model is wired into `agent/core/cli.py` for both the main `ModelClient` and the advisor helper. If the primary model fails with a retryable error after backoff retries, Hush switches to `gemma-4-26b-a4b-it` and keeps using it for the rest of the run.

**Cost:** Hush itself is free and Apache 2.0 licensed. You pay only your model provider's API usage (and any subscriptions you choose to use with the Windows desktop engine). Hush has no built-in dollar prices: `agent/core/usage_meter.py` counts calls and tokens per run and per day in `usage_daily.json`, and prints a cost estimate only if you set `HUSH_PRICE_IN_PER_M` and `HUSH_PRICE_OUT_PER_M`.

Optional caps stop a run cleanly with exit code `9`:

- `--max-tokens N` / `HUSH_TOKEN_LIMIT`
- `--max-calls N` / `HUSH_CALL_LIMIT`
- `HUSH_DAILY_CALL_LIMIT` / `HUSH_DAILY_TOKEN_LIMIT`

A warning prints at 80% of any configured cap. Resume later with `--resume latest`.

## Staying in control

| Control | What it does |
| --- | --- |
| `Ctrl+Alt+K`, or move mouse to top-left `(0, 0)` | Stops the run immediately (exit `3` for hotkey, exit `2` for corner failsafe) |
| `Ctrl+Alt+P` | Pauses before the next click or keystroke; press again to resume |
| Control window / terminal | Pause, Stop, Yes/No answers, and mid-run notes |
| Control panel server | FastAPI server bound to `127.0.0.1:8765` (rejects non-local Host/Origin with `403`; remote binding requires `HUSH_ACCESS_TOKEN`) |
| Phone (`NTFY_TOPIC`) | Sends escalation questions via `ntfy.sh` with Yes/No actions |
| `--max-steps N` | Hard step cap (default `80`, server ceiling `200`, exit `4`) |
| `--privacy-shield` | Blurs everything outside the foreground window and `HUSH_SHIELD_KEEP` windows before sending a screenshot |
| `--replay` | Writes a single self-contained HTML time-lapse of a run with step captions |
| `--resume latest` | Restarts from the last atomic checkpoint |

### Exit codes

| Code | Constant | Meaning |
| --- | --- | --- |
| `0` | `EXIT_OK` / `EXIT_SUCCESS` | Completed cleanly |
| `1` | `EXIT_ERROR` | General error, invalid arguments, or failed check |
| `2` | `EXIT_FAILSAFE` | Mouse moved to top-left `(0, 0)` failsafe |
| `3` | `EXIT_KILL` | Global kill hotkey (`Ctrl+Alt+K`) or abort triggered |
| `4` | `EXIT_MAX_STEPS` | Reached `--max-steps` limit (default `80`) |
| `5` | `EXIT_MODEL_FAILURE` / `EXIT_HUMAN_TIMEOUT` | Model unavailable after retries/fallback, or human wait timed out |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | No interactive desktop available for desktop mode |
| `7` | `EXIT_KILLTEST_TIMEOUT` | Kill-switch self-test timed out |
| `8` | `EXIT_STUCK` | Progress guard stopped a stalled run |
| `9` | `EXIT_BUDGET` | Model usage cap reached (`--max-tokens`, `--max-calls`, or daily limit) |

## Security and privacy

**What leaves your computer:**
- Screenshots (desktop engine, downscaled to `1280px` width; only the 2 most recent kept in history) and short text go to your configured model API.
- In desktop mode, prompts are typed into Claude and Gemini in a dedicated Chrome profile where you are signed in.
- If you set `NTFY_TOPIC`, escalation questions are sent through `ntfy.sh`. Topics on `ntfy.sh` are public by name, so use a long random topic name.
- Hush sends no telemetry to its authors. Logs, checkpoints, reports, and replays stay in `agent/runs/`.

**What Hush enforces:**
- `run_cmd` allows only 10 binaries (`git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, `cd`) inside the project directory, and rejects chaining (`&&`, `||`, `;`, `&`), redirection (`>`, `<`), inline eval (`node -e`, `python -c`), `pip install`, `git push`, `curl`, `wget`, and sensitive paths (`.env`, `.ssh`, `id_rsa`, `credentials`, `secrets`).
- Every action is recorded in `agent/runs/<run>/audit.jsonl` with a SHA-256 hash chain rooted in a per-session seed. `redact()` scrubs common API keys, JWTs, GitHub tokens, and Bearer tokens before writing logs or sending ntfy pushes.
- The local control panel stores API keys in memory only and binds to `127.0.0.1`.

**Honest security limit:** The command allowlist is an operational filter, not an OS sandbox. Allowed binaries like `python` and `node` execute code with your user permissions. Do not run Hush on a machine with sensitive data or production credentials you cannot risk exposing.

## Limitations

- **Physical verification:** 0 of 8 checks in `verification/real_desktop_results.json` have physical human-verified desktop evidence. Existing PASS entries come from unit tests, synthetic input injection, or HTTP probes.
- **Desktop OS scope:** The desktop engine requires Windows. Use `--engine api` on macOS and Linux.
- **Terms of service:** Automating consumer chat pages (Claude and Gemini web UIs) may conflict with provider terms of service. Use your own accounts, read each provider's terms, and consider a test account first. The API engine uses official APIs only.
- **Privacy shield limits:** Blurring uses window rectangles. A kept window that is partly covered still exposes whatever sits inside its rectangle, and some pop-ups/toasts are not detected as windows. If the foreground window cannot be found, the screenshot is sent unblurred and logged once.
- **Visual click grounding:** Model click coordinates are not verified on physical multi-monitor hardware. Desktop flows rely on CDP browser drivers, hotkeys, clipboard transfer, and calibrated targets where possible.
- **Account switching:** Disabled on real CDP browser runs (`cli.py` allows `--account-switch` only in `--demo` or `--plan-only`), capped at 2 switches with a 120s cooldown, and requires explicit risk acknowledgment. Not supported for Antigravity.

## Testing and docs

```bash
cd agent
pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

Useful docs:
- [Documentation site](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/)
- [Technical reference](docs/TECHNICAL_REFERENCE.md)
- [Real desktop run guide](docs/REAL_RUN.md) and [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Security policy](SECURITY.md), [Contributing](CONTRIBUTING.md), [Support](SUPPORT.md)
- [Submission write-up](SUBMISSION.md)

## Author and license

Built by [Akshay Jadhav](https://github.com/akshayjadhav237237-cmd). Issues and pull requests are open on [GitHub](https://github.com/akshayjadhav237237-cmd/hush-agent/issues).

Licensed under the [Apache 2.0 License](LICENSE). Graphify is a separate Apache 2.0 project by [Graphify Labs](https://graphify.com). Claude, Gemini, Antigravity, and OpenAI are trademarks of their owners; Hush is not affiliated with or endorsed by them.
