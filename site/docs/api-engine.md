---
title: The API engine
description: Build a project with only a Gemini API key. Tools, folder limits, command allowlist, finish checks, and cost caps.
section: Guides
order: 1
---

The **API engine** builds a project using only the official Gemini API (`gemini-3.5-flash-lite` by default, with `gemma-4-26b-a4b-it` as the automatic fallback). It never opens a browser, controls your screen, or visits consumer chat sites. It runs on Windows, macOS, Linux, and inside the [Docker image](/docs/self-hosting/).

Select **API only** on the Run tab, or run:

```bash
python orchestrator.py --engine api "your app idea"
```

## Tools the model gets

The model calls six tools until it calls `finish`:

| Tool | What it does |
| ---- | ------------ |
| `list_files` | Lists files and folders inside the project folder |
| `read_file` | Reads a project file (up to 40,000 characters) |
| `write_file` | Writes a complete file (up to 200,000 characters; max 300 files per project) |
| `run_cmd` | Runs one allowlisted command without a shell |
| `notify_human` | Asks you a question and waits (default timeout 600s) |
| `finish` | Ends the run with a summary |

Built-in instructions tell the model to write `PLAN.md` first, prefer plain HTML/CSS/JS unless the brief requires something else, check its work, write `README.md`, and then call `finish`.

## Project folder confinement

Each run builds in `runs/<run-id>/project`. Absolute paths, `..` traversal, symlinks that escape the folder, and sensitive filenames are refused. When the run ends, **What it built** lets you open the folder or download a zip.

## Command allowlist

`run_cmd` accepts only: `git` (local, read-mostly), `npm`, `node`, `python`, `pip` (no `install`), `dir`, `type`, `echo`, and `mkdir`.

It runs with no shell. Pipes, redirects, chaining (`&&`, `;`), `curl`, `wget`, `pip install`, `git push`, and paths outside the project folder are refused.

> [!WARNING]
> The allowlist is a guardrail, not a sandbox. A script the model writes and runs with `python` or `node` executes with your user permissions. Run inside the [Docker container](/docs/self-hosting/) if you want an OS-level boundary.

## The finish check

Before Hush accepts `finish`, it checks that the project is not empty and that local files referenced in HTML (for example, `app.js` in a `<script>` tag) exist. If something is missing, Hush rejects the finish call and tells the model what to fix—at most **twice**, so a stuck model cannot loop forever.

## Controls and limits

API runs support **Pause**, **Tell Hush something**, **Stop**, stuck detection (exit code `8`), checkpoints (`--resume`), the [audit log](/docs/audit-log/), and the end-of-run report. Desktop-only hotkeys (`Ctrl+Alt+P`, `Ctrl+Alt+K`) and `--privacy-shield` do not apply because there is no desktop to capture or guard.

## Cost and caps

You pay your model provider per token. Hush records usage per call and totals it in the run report and **Insights**.

Ways to limit spend:

- `--max-calls N` (or `HUSH_CALL_LIMIT`) — stop cleanly after `N` model calls (exit code `9`).
- `--max-tokens N` (or `HUSH_TOKEN_LIMIT`) — stop cleanly after about `N` prompt + answer tokens (exit code `9`).
- `--max-steps N` — lower the loop step cap (default `80`, max `200`).
- **Improve my idea** — spend one call upfront for a clearer brief so the build wastes fewer steps.
- `--model NAME` — pick another model if it fits your project.

Hush ships with no built-in prices because provider pricing changes. Enter current rates in **Insights** for estimates.

## When to use the desktop engine

Use the [desktop engine](/docs/desktop-engine/) only when you want Claude for planning, Gemini Deep Research for investigation, and Antigravity for editing—and you accept the Windows setup and terms-of-service trade-offs.
