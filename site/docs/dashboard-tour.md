---
title: Control panel tour
description: What each tab of the control panel does, plus keyboard shortcuts and alerts.
section: Guides
order: 5
---

The control panel runs on your computer at <http://127.0.0.1:8765/> and talks only to the Hush server on that same computer.

## Setup

A checklist of everything Hush needs, with a status, an explanation and a fix for each line. A red dot on the tab means something
required is missing. Buttons do the common fixes for you: **Test the model**, **Open sign-in window**, **Check again**.

## Run

Where you start and watch work. From the top:

- **New run**: idea box, **Improve my idea**, templates, the four ways to run, and the buttons **Start run**, **Add to queue**, **Resume last**, **Pause** and **Stop**.
- **Queue**: ideas waiting their turn. See [Queue and insights](/docs/queue-and-insights/).
- **Hush needs you**: appears when the agent has a question.
- **Tell Hush something**: a note the agent reads before its next step.
- **Live view**: the newest screenshot of what the agent sees, with the target outlined.
- **Run report**, **What it built**, **What it wrote**: appear when the run ends.
- **Activity**: a plain-language feed of what happened.
- **Status** and **Console** in the right column.

## Pipeline

Reorder, switch off or rewrite stages, preview what the orchestrator will be told, and export or import a pipeline. See
[Templates and pipelines](/docs/templates-and-pipelines/).

## History

- **Insights** at the top: how many runs, how often they finish well, time, tokens.
- **Past runs**: pick one to read its report, project, prompts and activity.
- **Verify audit** checks the tamper-evident chain. **Resume** continues a stopped run. **Delete** removes a finished run's folder (it asks twice).

## Settings

- **Mode**: demo, background, plan only, use my custom pipeline, log raw text.
- **Model**: provider, model override, step limit.
- **While it runs**: show the cursor and control window, privacy shield, and a model-call limit (0 means none).
- **Credentials**: Gemini key, OpenAI key (optional), ntfy topic for phone alerts. Held in memory only.
- **Environment check**: runs `--doctor` and shows the result.

## Help

A quick start, shortcuts, your version, an update check you press yourself, and **Copy diagnostics** for bug reports.

## Keyboard shortcuts

| Keys | Action |
| ---- | ------ |
| <kbd>Ctrl</kbd> + <kbd>Enter</kbd> | Start the run while typing an idea |
| <kbd>1</kbd> to <kbd>6</kbd> | Switch tab: Setup, Run, Pipeline, History, Settings, Help |
| <kbd>?</kbd> | Open Help |
| <kbd>Esc</kbd> | Close the tour |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>K</kbd> | Emergency stop (desktop engine) |

Number and `?` shortcuts do nothing while you are typing in a box.

## Alerts

Press **Alert me when Hush needs me** once to allow browser notifications. The tab title changes to "(!) Hush needs you" whenever
a question is waiting, even if the notification is blocked. For alerts on your phone, set an `NTFY_TOPIC` in Settings and subscribe
to the same topic in the ntfy app. Treat the topic like a password: anyone who knows it can read your alerts.

## Demo mode of the panel

Opening the control panel from the public website (or adding `?demo=1` to the address) uses a simulated backend in your browser, so
you can click around without installing anything. A banner says so. Nothing there runs a real agent.
