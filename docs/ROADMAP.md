# Roadmap

**Written:** 2026-12-11. The public version of this page is [the Roadmap on the website](../site/roadmap.md). This file holds the same plan with the working detail behind it.

A roadmap is a plan, not a promise. Dates move, the order changes with what people tell us, and nothing below is a commitment to any customer. What has shipped is in the [changelog](../CHANGELOG.md).

## How we choose what to build

1. **Trust before features.** A user who cannot stop, audit or understand a run will not leave it alone, which is the whole point of the product. Safety and clarity come first.
2. **Real people before real scale.** Until strangers have finished a run without help, work on first-run problems beats new capabilities.
3. **Only sell what we can stand behind.** The API engine depends on an official, paid API. The desktop engine automates consumer websites whose terms and pages can change. The first is what a business can rest on.
4. **Say what is unverified.** If we have not run it, the docs say so.

## Now (the next 4 to 6 weeks)

| Theme | What | Done when |
| ----- | ---- | --------- |
| Verify | Run the whole verification pass in [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md): tests, builds, Docker, installer, Lighthouse | Every box in section 2.1 is ticked, and the real scores are written down |
| First real runs | API engine on a live key, then the desktop engine on Windows 11, watched by a person | Both runs recorded in [REAL_RUN.md](REAL_RUN.md) with what broke and what was fixed |
| Safety nets | Check `Ctrl+Alt+K`, the mouse-corner abort, Stop and pause on real hardware | Written confirmation, or a bug filed |
| First-run experience | Watch three people who have never used it. Fix where they stop | Three people finish a first run without help, or we know exactly why not |
| Trust pages | Docs, security, privacy and terms drafts, press kit | Published, lawyer review requested |

## Next (roughly the following 2 to 3 months)

- A tested installer and portable bundle on clean Windows machines. Code signing, so SmartScreen stops warning.
- A published Docker image with a build provenance record.
- Better recovery when a run gets stuck: clearer next-step suggestions in the run report.
- More templates and example briefs for small, common projects.
- An accessibility review with people who use screen readers daily.
- Real contact addresses (security, conduct, support) and a legal entity behind the legal pages.
- Pin remaining GitHub Actions to commit SHAs, and raise the Lighthouse assertions from warnings to errors.
- A hosted runner **prototype**, built only if early users ask for it (design in [HOSTED_ARCHITECTURE.md](HOSTED_ARCHITECTURE.md)).

## Under consideration (nothing here is built)

These depend on what people ask for and on whether anyone would pay.

- More model providers for the API engine.
- Pro: run history and templates that follow you across computers, and priority support.
- Team: shared pipelines, approvals before risky steps, audit export, usage limits, single sign-on.
- A hosted runner with an operating-system sandbox so work from several people stays apart.
- Webhooks and a stable, versioned public API. Today's [control server API](../site/docs/api-reference.md) can change between versions.
- Signed audit logs, anchored outside the machine, so the log is tamper-proof and not only tamper-evident.
- Egress filtering for the container, so a script the model writes cannot reach arbitrary hosts.

## Not planned

- Getting around usage limits, or around the terms of other services.
- Storing or typing your passwords.
- Telemetry or accounts in the local app by default.
- A desktop engine for macOS or Linux. API only mode already runs wherever Python does.

## What would change the plan

| If we learn... | We would... |
| -------------- | ----------- |
| First runs often fail for one reason | Stop adding features and fix that reason |
| People love API only mode and ignore the desktop engine | Move the desktop engine to "advanced" in the docs and the pitch |
| Team buyers care about audit and approvals more than speed | Build approvals and audit export first |
| Nobody would pay for anything we can describe | Keep it open source and low effort, or stop |
| Another provider ships the same control layer for free | Focus on what they will not do: cross-model control and audit for teams |

## How to influence this

Open a [feature request](https://github.com/akshayjadhav237237-cmd/hush-agent/issues/new?template=feature_request.yml) that says what you were trying to do and where Hush got in the way. If you would pay for something, say what and why in an [early-access note](https://github.com/akshayjadhav237237-cmd/hush-agent/issues/new?template=early_access.yml). Those are public, so leave out private details.
