# Go-to-market plan

**Written:** 2026-12-11. **Status:** a plan. Every claim about who wants this is a hypothesis. There are no customers, no revenue and no usage numbers, and this page does not pretend otherwise. The business reasoning is in [BUSINESS.md](BUSINESS.md). How we will tell whether the plan works is in [METRICS.md](METRICS.md).

## 1. The one-sentence position

> **Hush hands a software task to an AI agent and speaks only when a human decision is needed. It stops itself when it is stuck, and it leaves a plain report and a tamper-evident log of what it did.**

The word that matters is **quiet**. Most coding agents fail in one of two ways: they ask for approval so often that people stop reading, or they run unchecked and loop or do something unsafe. Hush is built for the space between.

### What we say it is, and what we do not say

| We say | We do not say |
| ------ | ------------- |
| Open source (Apache 2.0). Runs on your computer with your own key. | "Enterprise ready", "production ready", "secure" without saying what is and is not covered |
| Pre-release. The API engine is the one to try first. | "Fully autonomous", "replaces developers" |
| A kill switch, a pause, an audit log and a report. | Any benchmark, customer, revenue, user count or "trusted by" claim |
| The desktop engine drives real sites and is unverified end to end. | That the desktop engine is allowed by those sites' terms |
| Not affiliated with Google, Anthropic or OpenAI. | Anything that suggests a partnership |

## 2. Who we think it is for (to be tested)

| Segment | Their problem | Why they might care | What they might pay for | Confidence |
| ------- | ------------- | ------------------- | ----------------------- | ---------- |
| **Solo builders and students** | They want a working prototype without sitting next to a tool for hours | Free, quiet, finishes with a report | Little or nothing. They are the top of the funnel and the source of word of mouth | Medium |
| **Freelancers and small agencies** | They turn client briefs into first drafts under time pressure | Speed, saved templates, a record to show clients | A low monthly fee, if it saves them hours | Low to medium |
| **Teams inside companies** | They want to delegate routine engineering work without losing control or being unable to explain what the agent did | Approvals, audit export, shared pipelines, usage limits, single sign-on | Per-seat fees. **This is the likely revenue segment and the one with the least proof** | Low |

We start with the first two because they are reachable for free. We learn from them what the third will need. We do not build for the third until we have talked to real buyers.

## 3. The competition, honestly

We do not compare features here, because tools change fast and anything we write would go stale or be unfair. Check each product's own pages before comparing. The landscape falls into four groups:

1. **Coding assistants inside the editor.** Strong at pair-programming. They keep the person in the loop all the time.
2. **Command-line and cloud coding agents from the model providers.** Strong on model quality. They are tied to one provider and are not built around cross-vendor control and audit.
3. **"Autonomous engineer" products.** Higher ambition and often higher price. Quality and trust vary.
4. **Workflow and automation tools** that call models inside fixed flows.

**Where Hush could win:** the control layer. Pause and kill, stuck detection, escalation only when needed, an audit trail you can verify, and independence from any one model provider. **Where it will not win:** raw model quality and raw coding ability. Those belong to the providers, and a provider can ship its own control layer at any time. That is the main strategic risk.

## 4. Stages

### Stage 0: Make it findable and honest (before any launch)

- The verification pass and first real runs in [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md).
- A README and a site where a stranger can get a first result in about ten minutes using Demo mode, and a real result using API only mode.
- A 90-second demo video ([DEMO_SCRIPT.md](DEMO_SCRIPT.md)).

### Stage 1: Ten people, one at a time (weeks 1 to 4)

The goal is learning, not reach. Find ten people who build software and have not seen Hush. Watch each one install it and run it, in person or on a call, **without helping**. Write down every stumble. Fix the top three. Do it again.

Where to find them for free: classmates and hackathon contacts, the Pune developer and student communities, friends of friends, people who commented on similar tools, and your own LinkedIn network. Ask for 30 minutes and offer to share what you learn.

### Stage 2: Public launch (weeks 4 to 6)

Do it once, with the checklist done. Copy for each channel is in [LAUNCH_COPY.md](LAUNCH_COPY.md).

| Channel | What to do | Care needed |
| ------- | ---------- | ----------- |
| **GitHub** | Good README, topics, a release with notes, "good first issue" labels, a pinned discussion for ideas | Answer every issue quickly. A silent repository looks dead |
| **Show HN** | One post, a plain title, the link to the repository, a first comment that says what it is and what is not done | Read the site guidelines. No asking friends to upvote. Be present for hours |
| **Product Hunt** | A launch with the video and a clear tagline | Prepare assets in advance. Same rule: no vote asking |
| **LinkedIn and X** | A short story: the problem, a 30-second clip, the link | Honest about the stage. Tag nobody who has not agreed |
| **Reddit and forums** | Only places where the topic fits, only where self-promotion is allowed | Read each community's rules first. One post per community, ever |
| **Hackathons and student groups** | Offer a short talk or a workshop using Demo mode | Free. Good for word of mouth in your own city |

### Stage 3: Content that keeps working (ongoing)

The docs site already holds tutorials. Turn the strongest into posts that help whether or not someone uses Hush:

- "Why your coding agent keeps asking permission, and what to do about it."
- "What a tamper-evident audit log can and cannot prove."
- "Running an AI agent that can run commands: the safe-ish way (and why a command allowlist is not a sandbox)."
- "Build a small app with an agent in ten minutes, start to finish."
- A public changelog and a "what we got wrong" post after the first month.

Each post should link to the matching docs page and to the repository, and should say when it was written.

### Stage 4: Design partners for Team (months 2 to 3, only if Stage 1 and 2 go well)

Find three to five teams. Offer free use in return for a weekly 30-minute conversation and permission to describe what they said (anonymised, unless they agree). The questions are about **their** work, not about Hush: what they delegated last month, what they would never hand to an agent, who has to approve it, what they would need to show an auditor. Only then ask what they would pay, and what they pay for similar things today.

Do not write prices on the site before at least five such conversations. The [pricing page](../site/pricing.md) says the plans are planned and has no prices on purpose.

## 5. Outreach, if you write to people

Keep it short, specific and easy to decline. Never write to someone you cannot name a reason for.

> Hi *name*. I saw your post about *specific thing*. I am building an open-source tool called Hush that runs an AI agent on a software task and only interrupts a person when it has to. It is early and I do not want to sell you anything. Could I watch you try it for 20 minutes and learn where it gets in your way? I will share what I learn with you.

Do not send the same message to a list. Do not use anyone's email address that you were not given. Follow the rules of every platform you use.

## 6. What it costs

Almost nothing in money. A domain if you want one, and the hosting free tier. The real cost is your time: about 10 hours a week for stages 1 and 2, and the discipline to stop building and start talking to people. The risk of the plan is not spending too little. It is spending months building before anyone has used it.

## 7. The first 90 days, week by week

| Weeks | Do | Learn |
| ----- | -- | ----- |
| 1 to 2 | Verification pass. First real API-engine run. First watched desktop run if you have the hardware | Does it work at all? What breaks first? |
| 3 to 4 | Ten watched first runs. Fix the top three problems | How many first runs finish? Where do people stop? |
| 5 to 6 | Public launch. Answer everything | Who shows up, and what do they ask for? |
| 7 to 8 | Five conversations with people who manage engineers | What would they need? What do they pay for today? |
| 9 to 12 | Design partners, hosted-runner prototype **only if** asked for, price tests | Would anyone pay? For which feature? |

At the end of week 12, use the thresholds in [METRICS.md](METRICS.md) to decide: continue, change direction or stop. Stopping is a valid result, not a failure.

## 8. Risks to the plan

| Risk | What reduces it |
| ---- | --------------- |
| The desktop engine breaks other sites' terms or stops working when they change their pages | Lead with the API engine. Keep the warning visible. Do not sell the desktop engine |
| A model provider ships the same thing | Stay provider-neutral. Focus on control, audit and teams |
| Small models write uneven code | Bounded rounds, a report, honest "done" checks, and clear expectations on the site |
| An agent that runs commands does harm | Command allowlist, confined files, kill switch, container option, and the honest limits in [THREAT_MODEL.md](THREAT_MODEL.md). An OS-level sandbox is needed before running other people's tasks on a server |
| Nobody wants it | Find out in weeks, not months. See section 7 |
| Overpromising | The table in section 1. Re-read it before every post |
