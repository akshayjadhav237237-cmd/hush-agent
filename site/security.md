---
title: Security
description: How Hush is built to stay safe, what it does not protect against, and how to report a vulnerability.
eyebrow: Security
---

Hush can run commands, drive a browser and an editor, and hold your API keys. We build it on three rules: **least privilege**,
**fail closed**, and **never rely on the model to behave**. Safety is enforced in code, not by asking the model nicely.

> [!NOTE]
> Hush is pre-1.0. It has had no third-party security audit or penetration test, and holds no certification such as SOC 2 or
> ISO 27001. This page says what exists today, and where the gaps are.

## What is in place today

### Your keys

- API keys live in the memory of the running server, or in your environment. They are never written to disk by Hush.
- Known key patterns and your own keys are scrubbed from the console, reports, downloads, the audit log and diagnostics.
- `.env` files are git-ignored and excluded from deployments. A secret scanner runs on the repository and its full history.

### The control panel

- It listens on your own computer only (`127.0.0.1`). Requests for any other host or from any other origin are refused, which blocks
  DNS-rebinding and cross-site attacks from web pages.
- To listen anywhere else you **must** set an access token of at least 16 characters, or the server refuses to start. The token is
  compared in constant time, and sessions are `HttpOnly`, `SameSite=Strict` cookies that expire after 12 hours.
- Sign-in and the actions that cost money or change state are rate limited. Request bodies are size limited.
- Responses carry a strict content security policy, `nosniff`, framing protection, `no-referrer` and cross-origin isolation headers. API
  responses are never cached.

### Commands and files

- The API engine's commands are **shell-free** and limited to an allowlist. Installing packages, pushing to a remote, downloading
  with `curl` and chaining or redirecting commands are blocked.
- File tools are confined to the run's project folder, with limits on file size and count. Paths that escape the folder are refused.
- Runs have a step limit. A progress guard stops a run that is repeating itself, and an escalation gate asks you before anything
  risky.
- A kill switch (`Ctrl+Alt+K`), pause/resume hotkey (`Ctrl+Alt+P`, Windows only), and mouse failsafe stop or pause desktop runs.
- `--privacy-shield` blurs inactive windows in screenshots sent to the model.
- Phone approval buttons (`ntfy.sh`) are disabled on short or public default topic names.

### Records

- Every run writes a **hash-chained audit log**. Changing or removing an entry breaks the chain, and **Verify audit** in History shows it.
  This is tamper-*evident*, not tamper-proof: someone who controls your computer can rewrite everything.
- Raw pasted text is not logged by default. Only its length and a hash are kept.

### The code and the release

- Dependencies are pinned. CI runs a linter, a type checker, a security linter (Bandit), dependency audits for Python and npm, and a test
  suite with a coverage floor on every change.
- CodeQL scans the code. Dependabot proposes updates. Pull requests are reviewed for new vulnerable dependencies.
- GitHub Actions in our workflows are pinned to commit hashes where possible.
- The release workflow is set up to build in CI and publish a software bill of materials, checksums and a build provenance
  attestation. No release has gone through it yet, and installers are **not code-signed** yet.

## What Hush does not protect against

- **It is not a sandbox.** The allowlist and folder confinement lower risk. They are not a boundary against a determined
  attacker, and the desktop engine acts with your own permissions. Run it on a machine where a mistake is cheap.
- **A model can be tricked.** Text on a web page or in a file can try to steer the model (prompt injection). Hush limits what the
  model can do, and shows you what it did. It cannot make a model immune.
- **Code it writes can be insecure.** Review before you ship.
- **Shared server, shared token.** There are no separate users yet. Do not let people you do not trust use your server.
- **Your computer.** Anything that already controls your computer, browser profile or Windows account controls Hush too.

## Report a vulnerability

Please report it **privately**, not in a public issue.

1. Open a [private security advisory](https://github.com/akshayjadhav237237-cmd/hush-agent/security/advisories/new) on GitHub.
2. Say what you found, how to reproduce it, which version you tested and what an attacker could do. Remove real keys first.

What to expect from a very small team: acknowledgement within **5 working days**, a plan within **14 days**, and a fix for
confirmed high-severity problems within **30 days**, sooner when we can. These are goals, not guarantees. We credit reporters
who want credit. We do not run a paid bounty yet. If you act in good faith we will not take legal action against you. The full
policy is in [SECURITY.md](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/SECURITY.md), and a machine-readable
contact is at [/.well-known/security.txt](/.well-known/security.txt).

## Read more

- [Protect your server](/docs/protect-your-server/): access token, host rules, rate limits and a checklist
- [Security policy and operational hygiene](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/docs/SECURITY.md)
- [Threat model](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/docs/THREAT_MODEL.md): what we defend, from whom, and what we accept
- [Security questionnaire answers](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/docs/SECURITY_QUESTIONNAIRE.md): honest answers to the questions company buyers ask
- [Known limitations](/docs/limitations/)
