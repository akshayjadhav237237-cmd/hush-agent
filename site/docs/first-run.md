---
title: Your first run
description: Describe an app, watch Hush build it, answer its questions, and collect the result. A walk through the Run tab.
section: Start here
order: 2
---

This guide uses **API only** mode because it works on any computer and needs nothing but your Gemini key. The steps are the same
in the other modes.

## Before you start

- The control panel is open ([Getting started](/docs/getting-started/)).
- Your Gemini API key is saved in **Settings** and **Setup** shows a pass for the model test.

## 1. Describe what to build

On the **Run** tab, type one or two sentences into the idea box. Good ideas say what the app does and for whom:

> A single-page budget tracker. Add income and expenses, see a monthly total, and keep the data in the browser.

Not sure how to word it? Press **Improve my idea**. Hush rewrites a rough idea into a clearer brief using one model call with your
key. You can edit the result before you use it. Or pick a card from **Start from a template**.

## 2. Choose how to run

| Mode | What happens |
| ---- | ------------ |
| **Demo** | A simulated desktop. Safe. Nothing real is opened or built. |
| **API only** | Hush builds the project with the official Gemini API alone, in its own folder. No browser, no other websites, no desktop control. |
| **Real, visible** | Real Chrome and Antigravity windows appear on screen. Keep your hands off the mouse and keyboard. |
| **Real, background** | Claude and Gemini work in a hidden browser and Antigravity is minimized, so you can keep working. |

Choose **API only** for this walk through.

## 3. Start

Press **Start run** (or press <kbd>Ctrl</kbd> + <kbd>Enter</kbd> while you are typing). The page changes:

- **Status** shows the run, the step and the phase: research, plan, build, done.
- **Activity** lists what Hush is doing, in plain words, as it happens.
- **Live view** shows the newest screenshot of what the agent is looking at (when the mode has one).
- **Console** shows the raw output, with secrets scrubbed.

You can leave. If you allow notifications, the browser tab and a desktop alert tell you when Hush needs you or finishes.

## 4. Answer when it asks

Hush only interrupts you for things a program should not decide alone. A yellow **Hush needs you** card appears with the question.
Type your answer and press **Send**.

Typical reasons: a login or CAPTCHA, a missing key, a choice between two reasonable designs, or a command Hush is not allowed to
run on its own.

## 5. Steer if you like

While a run is going you can:

- **Pause** it. Hush finishes the step it is on, then waits. **Resume** continues.
- **Tell Hush something**, for example "use a dark theme" or "skip the login page". It reads your note before its next step.
- **Stop** it. Everything done so far is saved, and you can resume later from History.

## 6. Collect the result

When the run ends, three cards appear:

- **Run report**: a plain-language summary. Outcome, how far it got, what it produced, what went wrong, and what to do next.
- **What it built**: the files Hush built. **Open folder**, **Open in browser**, or **Download .zip**.
- **What it wrote**: the research prompt, the research report and the build prompts the run saved.

The **History** tab keeps every run. There you can also **Verify audit** (see [The audit log](/docs/audit-log/)), **Resume**, or **Delete** a run.

## What if the result is not what you wanted?

Hush is a builder, not a mind reader. Start another run with a more specific idea, or use [templates and pipelines](/docs/templates-and-pipelines/) to give it a better process. Details about what makes a good brief are in [the tutorial](/docs/tutorial-todo-app/).
