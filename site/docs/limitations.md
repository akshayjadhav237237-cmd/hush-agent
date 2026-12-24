---
title: Known limitations
description: An honest list of what Hush does not do yet, what is verified, and what has only been tested with stand-ins.
section: Start here
order: 4
eyebrow: Limitations
---

We would rather you hear this from us. Hush is **pre-1.0 software**, built quickly and tested carefully, but not yet proven by
many people on many computers.

## What has and has not been verified

| Area | Status |
| ---- | ------ |
| Safety logic (allowlist, path confinement, escalation, audit chain, redaction) | Covered by automated tests that run on every change |
| Control server and dashboard | Covered by automated tests; used by the developers |
| Model connection (text and tool calls) | Passed the built-in self-test with a real Gemini key during development. One vision check hit a temporary service error and has not been repeated |
| **API engine, a full build with a real key** | Tested with a stand-in model. A complete real build has **not** been independently verified yet |
| **Desktop engine, a full run on a real Windows desktop** | **Not verified end to end.** Each piece (browser connection, selectors, window control, kill switch) has tests and self-tests, but the whole workflow against the live Claude, Gemini and Antigravity has not been run and watched by a person yet |
| Installer and portable bundle | Written, not yet built or tested on a clean machine. The installer is not code-signed, so Windows SmartScreen will warn |
| Docker image | Written, not yet built or tested in the real world |

When these change, this page changes. The [changelog](/changelog/) says when.

## Things that can break without warning

- **Websites change.** Claude, Gemini and Antigravity update their pages and apps. When a button moves, a step fails until the
  selectors are updated. Hush tells you which selector is stale (`--doctor-ui`) and escalates instead of guessing.
- **Usage limits.** Free and paid plans have limits that change. When a service says a limit is reached and says when it resets, Hush waits for the reset (up to 6 hours, and you can press Stop at any time) and then carries on. It does not try to evade limits.
- **Models make mistakes.** The code Hush builds can be wrong, incomplete or insecure. Read it and test it before you rely on it.
- **A build is a starting point.** Hush produces a first version of a project. Expect to review and adjust.

## Terms of service

Scripting a consumer chat page can conflict with its provider's terms and may risk your account. This applies to the
**desktop engine's** use of Claude and Gemini in the browser. The **API engine** uses documented APIs.

- Use accounts you own and are allowed to automate.
- Prefer a separate test account for your first runs.
- Read the terms of every service you connect.

## What Hush does not do

- It does not make a project safe, correct or legal. You are responsible for what you ship.
- It is not a sandbox. The command allowlist and path confinement reduce risk, but they are not a security boundary against a determined attacker. See [Security](/security/).
- It does not run the desktop engine or global hotkeys (`Ctrl+Alt+P`, `Ctrl+Alt+K`) on macOS or Linux. The API engine runs anywhere Python does.
- It does not sync runs between computers. History lives in the folder where Hush runs.
- It has no teams, shared pipelines or single sign-on yet. See the [roadmap](/roadmap/).
- It has no hosted version yet. Everything runs on your computer or your own server.

## Accessibility and languages

The control panel has been built with keyboard use, focus states and labels in mind, but it has not yet been reviewed by people
who use screen readers every day. It is in English only.

Found something that is not on this page? [Tell us](/support/).
