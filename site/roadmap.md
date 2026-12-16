---
title: Roadmap
description: What we are working on now, what comes next, what we are only considering, and what we will not do.
eyebrow: Roadmap
---

This is a plan, not a promise. Dates move, and the order changes with what people tell us. The [changelog](/changelog/) says what has
actually shipped.

## Now

- **Prove the basics with real people.** Watch strangers install Hush, run API only mode and get a working small project. Fix what
  blocks them. Measure how many first runs finish and how long a first result takes.
- **A first verified Windows desktop run.** Run the whole real workflow against live Claude, Gemini and Antigravity, watched by a
  person, and fix what breaks. Until then the desktop engine is described as unverified in [Known limitations](/docs/limitations/).
- **A smooth first run.** Setup checks, templates, the tour and the tutorials, shaped by where new users get stuck.
- **Documentation and trust pages.** This site: guides, reference, security and privacy pages, kept honest.

## Next

- A tested installer and portable bundle on clean Windows machines, and code signing so SmartScreen stops warning
- A published Docker image with a build provenance record
- Better recovery when a run gets stuck, with clearer suggestions in its report
- More templates and example briefs for common small projects
- An accessibility review with people who use screen readers every day
- Real contact addresses for security, conduct and support, and a legal entity behind the legal pages

## Under consideration

Ideas that depend on what people ask for. **None of this is built.**

- More model providers for the API engine
- Run history and templates that follow you across computers (Pro)
- Shared pipelines, approvals before risky steps, audit export, usage limits and single sign-on (Team)
- A hosted runner with an operating-system sandbox, so tasks from several people stay apart
- Webhooks and a stable, versioned public API (today's [control server API](/docs/api-reference/) can change)

## Not planned

- Getting around usage limits, or around the terms of other services
- Storing or typing your passwords
- Telemetry or accounts in the local app by default
- A desktop engine for macOS or Linux. API only mode already runs anywhere Python does

## Tell us what matters

The best input is a concrete problem: what you were trying to do and where Hush got in the way. Open a
[feature request](https://github.com/akshayjadhav237237-cmd/hush-agent/issues/new?template=feature_request.yml), or tell us what you would pay for in
an [early-access note](https://github.com/akshayjadhav237237-cmd/hush-agent/issues/new?template=early_access.yml).
