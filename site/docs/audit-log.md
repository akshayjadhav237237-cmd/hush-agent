---
title: The audit log
description: Every run writes a tamper-evident, secret-scrubbed log. What it holds, how the hash chain works, and how to verify it.
section: Guides
order: 7
---

Every run writes `runs/<run id>/audit.jsonl`: one JSON object per line, one line per event (the run starting, a tool call, a tool
result, a question to you, a checkpoint, the finish). It is how you answer "what did it actually do?" after the fact.

## What it holds

- The event name, a sequence number, a timestamp and the seconds since the run began.
- For tool calls: the tool and its arguments. For results: a short result text.
- For model messages: the text and the tokens used.
- For anything that handles pasted text (a prompt sent to a chat, the clipboard): a **length and a short hash** by default, not the text. Switch on **Log raw text in audit** in Settings if you want the text, and understand that it then sits on disk.

## What it never holds

Known API key patterns (Gemini, OpenAI-style, GitHub tokens, bearer tokens, JWTs) are replaced with `[REDACTED]` before a line is
written, and your keys currently held in the server's memory are scrubbed from console output, reports and downloads.

> [!NOTE]
> Redaction recognizes common key shapes. It is a safety net, not a promise. Do not type secrets into an idea, a note or a reply.

## The hash chain

Each line carries the hash of the line before it, starting from a seed that is random per run and stored next to the log
(`audit.seed`). Change, delete or reorder any line and every later hash stops matching.

**Verify audit** (History tab) walks the chain and tells you whether it is intact and how many events it covered. From the command
line, the same check is available through the server at `GET /api/runs/<id>/verify`.

## What the chain proves, and what it does not

It proves that the log **has not been edited since it was written** by anyone who does not also rewrite every following line and the
seed. It does not prove the log is complete if someone with full access to the folder deletes the whole run, and it does not
prove that what a tool reported is true.

For stronger guarantees, copy the final hash somewhere you trust (a ticket, a commit message) when a run matters. A hosted
version could anchor chains for you. That is on the [roadmap](/roadmap/), not built.

## Run reports

At the end of every run Hush also writes `REPORT.md`: outcome, what to do next, how far the workflow got, tokens, artifacts, the
last problems and the most used tools. It is shown in the control panel and is plain Markdown on disk.
