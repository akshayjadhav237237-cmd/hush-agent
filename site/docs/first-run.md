---
title: Your first run
description: Describe an app, watch Hush build it, answer its questions, and collect the result.
section: Start here
order: 2
---

Use **API only** mode for your first run. It works on Windows, macOS, and Linux and needs only a Gemini API key (`gemini-3.5-flash-lite` by default, with `gemma-4-26b-a4b-it` as the automatic fallback).

## Before you start

- The control panel is running ([Getting started](/docs/getting-started/)).
- Your Gemini API key is saved in **Settings**, and **Setup** passes the model test.

## 1. Write the brief

On the **Run** tab, type one or two concrete sentences: what the app does, who uses it, and where data lives.

> A single-page budget tracker. Add income and expenses, show a monthly total, and store data in browser localStorage.

Press **Improve my idea** to turn a rough note into a structured brief (one model call with your key). Edit the output before starting, or pick a card from **Start from a template**.

## 2. Pick a mode

| Mode | What happens |
| ---- | ------------ |
| **Demo** | Simulated desktop. Nothing real is opened or built. Still uses your Gemini key for the model. |
| **API only** | Builds inside `runs/<run-id>/project` with the Gemini API only. No browser, no desktop control. |
| **Real, visible** | Opens Chrome and Antigravity on screen. Keep your hands off the mouse and keyboard. |
| **Real, background** | Runs Claude and Gemini in a hidden browser and minimizes Antigravity. |

Select **API only**.

## 3. Start and monitor

Press **Start run** (<kbd>Ctrl</kbd> + <kbd>Enter</kbd> in the idea box).

- **Status** shows the current step and phase (`research`, `plan`, `build`, `done`).
- **Activity** lists each action in plain words.
- **Live view** shows the latest screenshot when the mode captures one.
- **Console** shows raw output with secrets scrubbed.

You can leave the tab open and step away. If you want alerts on your phone, follow [Tutorial: phone control via ntfy](/docs/tutorial-phone-control/).

## 4. Answer when it stops

Hush stops only at a gate: a login, CAPTCHA, missing key, ambiguous requirement, or blocked command. A yellow **Hush needs you** card appears. Type your reply and press **Send**.

Unanswered questions time out after 600 seconds by default (`HUSH_ASK_HUMAN_TIMEOUT`) and exit with code `5`.

## 5. Pause, steer, or stop

- **Pause / Resume:** Click **Pause** in the panel, or press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>P</kbd> during desktop runs (Windows only). Hush finishes the current step, then waits.
- **Note:** Use **Tell Hush something** (for example, "use a dark theme" or "skip login"). It reads your note before the next step.
- **Stop:** Click **Stop**, press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>K</kbd> (desktop runs), or move the mouse to the top-left corner `(0, 0)`. Progress is saved so you can resume from **History**.

## 6. Collect what it built

When the run ends, three cards appear:

- **Run report:** Outcome, step count, files produced, errors, and next steps.
- **What it built:** Project files with **Open folder**, **Open in browser**, and **Download .zip**.
- **What it wrote:** Saved research prompt, research report, and build prompts.

Open **History** to **Verify audit** ([The audit log](/docs/audit-log/)), **Resume**, or **Delete** past runs. For desktop runs that capture screenshots, see [Tutorial: run replay](/docs/tutorial-replay/).

## Cost controls

You pay your model provider for tokens. To cap a run before starting:

- Lower **Step limit** in **Settings** (default `80`, max `200`).
- Set **Max calls** (`--max-calls N`) or pass `--max-tokens N` on the CLI. Either cap stops cleanly with exit code `9`.

For a second pass or a better brief, read [Tutorial: build a to-do app](/docs/tutorial-todo-app/).
