---
title: Pricing
description: Hush is free and open source. Paid plans are planned, not launched, and have no price yet.
eyebrow: Pricing
---

Hush is **free and open source** under the Apache License 2.0. You run it yourself and pay the model provider directly for what
you use. There are no paid plans yet, and we will not publish a price until we have tested one with real users.

## Open source: free, available now

- The whole repository: desktop engine, API engine, control panel, pipeline editor, queue, insights, audit log and reports
- Self-hosting with Docker and an access token
- Community support through GitHub issues and the [documentation](/docs/)
- You bring your own model keys, so Hush adds no model cost on top

[Get started](/docs/getting-started/) or [read the code](https://github.com/akshayjadhav237237-cmd/hush-agent).

## Pro: planned

For individuals and freelancers who want less setup and more continuity. **These are ideas we are weighing, not promises:**

- Run history and saved templates that follow you across computers
- A signed installer with update notices
- Email support

Status: not built, not for sale, no price.

## Team: planned

For groups that want to hand routine engineering to an agent with oversight. **Also ideas, and the least proven of the three:**

- Shared pipelines and templates
- Approvals before risky steps
- Audit export and usage limits
- Single sign-on
- A hosted runner with an operating-system sandbox, so tasks from several people stay apart

Status: not built, not for sale, no price. We will talk to people who manage engineers before building any of it.

## What you pay today

| Cost | Who gets it | Notes |
| ---- | ----------- | ----- |
| Hush | nobody | Free |
| Model usage | The model provider | API only mode uses your Gemini API key. A free key is enough to try it, with lower limits |
| Chat plans | Claude, Gemini | Real mode (the desktop engine) uses accounts you already pay for. Their limits apply |
| Your computer or server | You | Hush runs on your own hardware |

Hush shows the tokens each run used. In **History → Insights** you can enter the prices from your provider's page to see an
estimate. Hush has no built-in prices, because they change and we would rather show nothing than a wrong number.

### Keeping spending in check

- Use a Gemini key with a spending limit or quota you are comfortable with.
- Lower the **Step limit** in Settings. Every run stops at that ceiling.
- Start with a small project and read its token totals before running bigger ones.

## Tell us what you would pay for

If one of the planned plans fits you, or none of them do, we want to hear it, in your words. Open an
[early-access note](https://github.com/akshayjadhav237237-cmd/hush-agent/issues/new?template=early_access.yml) on GitHub. It is a
public issue, so do not put private details in it. Or see [Support](/support/) for other ways to reach us.

## How we will decide

We will ask what people need before choosing a number, and test the price with a few of them before we put it here. When a plan
launches, this page will say exactly what it includes, and the [roadmap](/roadmap/) and [changelog](/changelog/) will say when
it changed.
