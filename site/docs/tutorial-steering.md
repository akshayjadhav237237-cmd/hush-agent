---
title: "Tutorial: steer a run"
description: Pause, send notes, answer questions, stop and resume. How to stay in control without watching every step.
section: Tutorials
order: 2
---

Hush is built so you do not have to watch it. But when you do want to steer, you have four tools.

## Answer a question

When Hush needs a person, the Run tab shows a yellow **Hush needs you** card, the tab title becomes "(!) Hush needs you", and (if you
allowed notifications) your computer shows an alert. Type your answer and press **Send**.

What you can say:

- For a login or CAPTCHA, do it in the window Hush opened, then reply "done".
- For a choice, say which option and why in a few words.
- For a missing key, add it in **Settings**, then reply "done".

Press **Send** with an empty reply to simply continue.

## Pause and resume

Press **Pause**. Hush finishes the step it is on and then waits. Nothing is lost. Press **Resume** when you are ready. Use this when
you need the computer for a minute, want to read the activity so far, or want to add a note first.

## Tell Hush something

While a run is going, **Tell Hush something** sends a message the agent reads before its next step. Examples:

- "Use a dark theme."
- "Skip the login page, this is a single-user app."
- "The button text should say Save, not Submit."

Keep notes short and specific. Up to a handful can wait unread at once. If you send too many, Hush asks you to wait for it to
read them.

## Stop and resume later

**Stop** ends the run safely and keeps everything saved so far. In **History**, pick the run and press **Resume** to continue from its
last checkpoint, or use **Resume last** on the Run tab.

If a run stops by itself, the report says why:

| Reason | Meaning | What to do |
| ------ | ------- | ---------- |
| Stuck (code 8) | It repeated itself or kept failing | Read the last problems, add a note or change the idea, resume |
| Step limit (code 4) | It used all its steps | Raise the step limit or resume |
| Killed (code 3) | You pressed the kill hotkey or Stop | Resume when ready |
| Failsafe (code 2) | The mouse reached the top-left corner | Resume when ready |
| Error (code 1) | Something failed | Read the report and the console, fix the cause, resume |

## When to step in, and when not to

Let it run when the activity shows steady progress. Step in when you see the same action repeated, a stage taking far longer than
the others, or a result moving away from what you wanted. A short note early is cheaper than a long correction later.
