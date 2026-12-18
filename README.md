<div align="center">

# Hush

**Builds quietly. Speaks only when it must.**

[![Agent Tests](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml/badge.svg)](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://python.org)

[Website](https://akshayjadhav237237-cmd.github.io/hush-agent/) ·
[Docs](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/) ·
[Demo dashboard](https://akshayjadhav237237-cmd.github.io/hush-agent/app.html) ·
[Changelog](CHANGELOG.md) ·
[Known limitations](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/limitations/)

</div>

Hush is an open-source agent that builds a software project from a plain description. On a Windows desktop it does the
copy-paste between AI tools for you: it asks Claude for a plan, has Gemini Deep Research look into it, gets Antigravity
to write the code, maps the result with Graphify, and goes round again. It works quietly and stops to ask you only when it
needs a sign-in, a key or a decision.

If you don't use Windows, or don't want an agent driving your mouse, the **API engine** builds with the Gemini API alone,
in its own folder, on any computer.

![Hush's pink cursor clicking and typing, with the frosted control window in the corner](public/v2/media/overlay-preview.webp)

<sub>The cursor and control window, drawn by Hush's own code. The window is hidden from the screenshots the model sees.</sub>

> [!NOTE]
> **Hush is early, pre-1.0 software.** The safety rules, the control server and the dashboard have automated tests that run
> on every change. A complete build on Windows, driving the real Claude, Gemini and Antigravity from start to finish, has
> not been independently checked yet. Read the [known limitations](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/limitations/)
> before relying on it.

## What it does

1. **Plan.** Hush opens claude.ai in its own browser window (never your personal one), pastes your idea and collects a
   research prompt.
2. **Research.** The prompt goes to Gemini Deep Research. Hush waits for the report, which can take 20 minutes or more,
   and hands it back to Claude, which writes build prompts from it.
3. **Build, map, repeat.** Antigravity builds a round, Graphify maps the code, and Claude writes the next prompt from
   that map. It stops when the work is done, when it hits the step limit, or when it needs you.

While it works you can watch a small cursor glide to every button before it clicks, and a frosted window in the corner
says what is happening. You can pause, stop or answer from that window, from the terminal, or from your phone.

## Try it

You need Python 3.10 or newer and a [Gemini API key](https://aistudio.google.com/apikey) (a free one is enough to try).

```bash
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent
pip install -r agent/requirements.txt
cd agent
```

Set your key (`set GEMINI_API_KEY=...` in Command Prompt, `$env:GEMINI_API_KEY="..."` in PowerShell,
`export GEMINI_API_KEY=...` elsewhere), then:

```bash
python orchestrator.py --engine api "a to-do app with due dates"
```

That builds with the API engine, which needs nothing else. For the full desktop workflow on Windows, check your setup
first and then start a run:

```bash
python orchestrator.py --preflight
python orchestrator.py "a markdown editor with live preview"
```

On Windows you can also double-click `Start-Hush.bat`, which installs what is missing, builds the dashboard and opens it in
your browser. [Getting started](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/getting-started/) walks through
both engines, and [Your first run](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/first-run/) covers signing in
to Claude and Gemini.

## Staying in control

| Control | What it does |
| --- | --- |
| `Ctrl+Alt+K`, or the mouse in the top-left corner | Stops the run straight away |
| `Ctrl+Alt+P` | Pauses before the next click or keystroke so you can take over; press again to hand back |
| Control window | Pause, Stop, Yes/No, and a box to tell Hush something mid-run |
| Phone (`NTFY_TOPIC`) | Questions arrive as notifications, with Yes and No buttons on a private topic |
| `--max-calls N`, `--max-tokens N` | Stops cleanly when your budget is reached (exit code 9); `--resume latest` carries on |
| `--privacy-shield` | Blurs everything except the window being worked in before a screenshot leaves your computer |
| `--replay` | Builds a scrubbable time-lapse of a run, with one caption per step, as one HTML file |

Shell commands are limited to a short allowlist (`git`, `npm`, `node`, `python`, `pip` and a few file commands) inside the
project folder. Every action is written to a hash-chained audit log, and every run ends with a plain-language report.
None of this makes Hush a sandbox: allowed tools like `python` can still run any code, so don't run it on a machine
where a mistake would be costly.

## What leaves your computer

- Screenshots and short text go to the model API (Gemini by default) so it can see the screen.
- Your prompts go to Claude and Gemini in a browser where you are signed in, as if you had typed them.
- If you set an ntfy topic, questions go to your phone through ntfy.
- Hush itself sends nothing to its makers. Logs, reports and replays stay in `agent/runs/`.

Scripting the Claude and Gemini chat pages may conflict with their terms of service. Use accounts you own, read each
provider's terms, and consider a separate account for your first runs. The API engine uses Google's documented API only.

## Models

The model that clicks, reads and checks in between runs through the Gemini API. The default is `gemini-3.5-flash-lite`,
which answered reliably in testing while Gemma was often busy, with Gemma 4 (`gemma-4-26b-a4b-it`) as the automatic
fallback. Set `GEMMA_MODEL=gemma-4-26b-a4b-it` or pass `--model gemma-4-26b-a4b-it` to make Gemma 4 the main model.

## Docs and reference

- [Documentation site](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/): guides, tutorials, configuration and the CLI
- [Technical reference](docs/TECHNICAL_REFERENCE.md): architecture, every safety boundary with links to the code, the
  verification matrix and the tool registry
- [Troubleshooting](docs/TROUBLESHOOTING.md) and [running it on a real desktop](docs/REAL_RUN.md)
- [Agent package](agent/README.md), [security policy](SECURITY.md), [contributing](CONTRIBUTING.md), [support](SUPPORT.md)

To run the tests:

```bash
cd agent
pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

## Who makes it

Hush is built by [Akshay Jadhav](https://github.com/akshayjadhav237237-cmd), in the open. It started as a hackathon project.
Bug reports, ideas and fixes are welcome in [issues](https://github.com/akshayjadhav237237-cmd/hush-agent/issues).

## License

Hush is released under the [Apache 2.0 License](LICENSE). Graphify is a separate open-source project by
[Graphify Labs](https://graphify.com), also under Apache 2.0. Claude, Gemini, Antigravity and other names belong to their
owners; Hush is not affiliated with or endorsed by them.
