---
title: The API engine
description: Build a project with just a Gemini API key. How the API-only mode works, what it can touch, and how to control cost.
section: Guides
order: 1
---

The **API engine** is the simplest and safest way to use Hush. It talks only to the official Gemini API. It does not open a
browser, control your screen, or visit other websites. It works on Windows, macOS and Linux, and it is the engine the
[Docker image](/docs/self-hosting/) runs.

Choose it with **API only** on the Run tab, or `--engine api` on the command line.

## What it does

The model gets six tools and works until it calls `finish`:

| Tool | What it does |
| ---- | ------------ |
| `list_files` | Lists files and folders inside the project folder |
| `read_file` | Reads a file in the project (up to 40,000 characters) |
| `write_file` | Writes a complete file in the project (up to 200,000 characters; at most 300 files in a project) |
| `run_cmd` | Runs one allowlisted command, with no shell |
| `notify_human` | Asks you a question and waits |
| `finish` | Says the work is done, with a summary |

The built-in instructions tell the model to write a `PLAN.md` first, build with plain HTML, CSS and JavaScript unless the request
needs something else, check its own work, write a `README.md`, and then finish.

## Where the work goes

Each run builds in its own folder: `runs/<run id>/project`. Nothing outside it can be read or written: absolute paths, `..`,
links that escape the folder, and sensitive file names are refused. When the run ends, **What it built** on the Run tab shows the
files and lets you open the folder or download a zip.

## What commands may run

`run_cmd` accepts a short list of programs: `git` (local, read-mostly), `npm`, `node`, `python`, `pip` (not `install`), `dir`,
`type`, `echo` and `mkdir`. It runs without a shell, so pipes, redirects, chaining (`&&`, `;`), downloads (`curl`, `wget`),
`pip install`, `git push` and anything that touches paths outside the project are refused.

> [!WARNING]
> The allowlist is a guardrail, not a sandbox. A script the model writes and then runs with `python` or `node` runs with your
> user's permissions. If you run Hush on a machine that holds anything precious, use the [container](/docs/self-hosting/),
> which adds an operating-system boundary.

## The finish check

The model cannot just say "done". Before `finish` is accepted, Hush checks that the project is not empty and that local files the
pages refer to (for example `app.js` in a `<script>` tag) exist. If something is wrong, the model is told what and sent back to
fix it. It can be sent back **twice at most**, so a stubborn model cannot loop forever.

## Staying in control

Everything the other engine offers still applies: **Pause**, **Tell Hush something**, **Stop**, the step limit, stuck detection,
checkpoints you can resume from, the [audit log](/docs/audit-log/) and the end-of-run report. The kill hotkey is not available because
there is no desktop to guard.

## Cost

You pay your model provider for tokens. Hush records the tokens each model call used and sums them in the run report and in
[Insights](/docs/queue-and-insights/). Ways to spend less:

- Lower the **step limit** in Settings. The default is 80 and the maximum is 200.
- Use **Improve my idea** once, then edit the result. A clearer brief means fewer wasted steps.
- Choose a smaller model in **Settings → Model override** if quality is good enough for your project.
- Switch to **Demo** or **Real** mode with **Plan only** (a dry run) if you want a plan without building; `--plan-only` is not used by the API engine.

Hush has no built-in prices because they change. Enter your provider's current prices in Insights to see an estimate.

## When to use the desktop engine instead

Use the [desktop engine](/docs/desktop-engine/) when you want the full workflow with Claude for planning, Gemini Deep Research for
investigation and Antigravity for coding, and you accept the extra setup and the terms-of-service considerations.
