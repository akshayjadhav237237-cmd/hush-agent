---
title: How Hush works
description: The idea behind Hush, the two engines, the escalation rules and what happens during a run.
section: Start here
order: 3
---

## The idea

Most agents that control a computer ask too much. "Should I click this?" "Should I continue?" People learn to click Approve
without reading, and the one question that mattered gets the same reflex as the hundred that did not.

Hush turns that around. Ordinary steps run quietly at machine speed. It stops you only when a **gate** is reached, a point where
a human has to decide, sign in, or fix something. Everything else is recorded in a log you can read afterwards.

## The cast

- **The orchestrator model.** Gemini 3.5 Flash-Lite by default, with Google's open Gemma 4 model as the automatic fallback (or as the main model with `--model gemma-4-26b-a4b-it`), both reached through the Gemini API. It plans each step, looks at screenshots, and decides when to ask you.
- **Claude** writes the plan and the build prompts. (Desktop engine only.)
- **Gemini Deep Research** investigates the idea. (Desktop engine only.)
- **Antigravity** is the coding IDE where the build happens. (Desktop engine only.)
- **Graphify** maps the code so Hush can see whether a build round made progress.

## Two engines

| | Desktop engine | API engine |
| - | -------------- | ---------- |
| How it works | Drives real apps on a Windows desktop: Claude and Gemini in Chrome, and Antigravity | Calls the official Gemini API and uses a small set of file and command tools in its own folder |
| Needs | Windows, Chrome, Antigravity, Graphify, signed-in accounts | A Gemini API key |
| Where it runs | Your Windows computer | Anywhere, including [a container](/docs/self-hosting/) |
| Best for | The full research, plan and build workflow with the tools you already use | A dependable, low-risk way to build a project |
| Risk | Scripting consumer chat pages can conflict with their terms of service | Uses a documented API |

Pick the engine with the **How to run** buttons on the Run tab, or `--engine api` on the command line.

## What happens during a run

1. **Intake.** You describe the app.
2. **Research.** The orchestrator asks for a research brief, and (desktop engine) has Gemini Deep Research investigate it.
3. **Plan.** The findings become step-by-step build instructions.
4. **Build.** The code is written in the project folder, by Antigravity or by the API engine's file tools.
5. **Review.** Hush checks what exists. It maps the code, compares it with the last round and decides whether to do another round.
6. **Finish.** Hush writes a report. The API engine will not accept an empty or broken "finished" message: it checks that something was built and that local files the page refers to exist, and sends the agent back to work, up to twice.

You can reorder, switch off or rewrite stages in the **Pipeline** tab. See [Templates and pipelines](/docs/templates-and-pipelines/).

## When Hush stops and asks

Hush escalates to a person, in code and not only because a model felt unsure, when it meets:

- a login, 2FA, CAPTCHA, biometric prompt or password,
- a missing key or an exhausted usage limit,
- a reply that starts with `NEEDS_HUMAN`, meaning the requirement is ambiguous,
- a command that is not on the allowlist, a path outside the project, or anything destructive,
- no progress: the same code twice in a row, or the same screen again and again.

If a run repeats itself or keeps failing, Hush stops with the reason **stuck** (exit code 8) instead of burning your credits.

## How you keep control

- **Pause, note, stop** from the control panel, any time.
- **Pause/resume hotkey:** <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>P</kbd> for desktop runs (Windows only).
- **Emergency stop:** <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>K</kbd> for desktop runs, or move the mouse to the top-left corner `(0, 0)`.
- **Privacy shield:** `--privacy-shield` blurs every window except the active one before screenshots go to the model.
- **Caps:** `--max-steps` (default `80`, max `200`), `--max-calls`, and `--max-tokens` (exit code `9`).
- **Audit log:** a hash-chained record of every step. See [The audit log](/docs/audit-log/).

For the security model in full, read [Security](/security/).
