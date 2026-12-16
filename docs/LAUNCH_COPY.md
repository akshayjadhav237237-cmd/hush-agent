# Launch copy

**Written:** 2026-12-11. Drafts to edit in your own voice. Use them **only after** the blockers in [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md) are done.

Replace anything in `<angle brackets>`. The repository is `https://github.com/akshayjadhav237237-cmd/hush-agent`.

## Rules for every post

1. **Say what it is and what it is not.** Pre-release, open source, one person or a small team. The desktop engine is not verified end to end. Say it in the first comment.
2. **No claims you cannot show.** No user numbers, no customers, no benchmarks, no "production ready", no "secure" without saying how.
3. **Do not ask for upvotes, stars or reviews**, or ask friends to. Most communities ban it and it backfires.
4. **Read each community's rules** before posting. Post once.
5. **Be there.** Stay for several hours and reply to everyone, including the harsh ones. "Good point, that is not built yet" is a fine answer.
6. **Be plain about how it was made.** People will ask whether AI tools helped write it. Answer directly.
7. **Not affiliated** with Google, Anthropic or OpenAI. Do not use their logos in the post.

## The short descriptions (reuse everywhere)

- **Tagline (8 words):** Hush builds quietly and speaks only when it must.
- **One line (under 100 characters):** An open-source supervisor that lets an AI agent build software and only interrupts you when it has to.
- **Two lines:** Hush hands a software task to an AI agent, shows what it is doing, and speaks only when a human decision is needed. It stops itself when stuck and leaves a plain report and a tamper-evident log.
- **Repository "About":** Quiet AI agent supervisor: builds software from an idea, asks only when it must, keeps a verifiable audit log.
- **Topics:** `ai-agents`, `agent-orchestration`, `gemini`, `gemma`, `autonomous-agents`, `audit-log`, `fastapi`, `react`, `developer-tools`, `open-source`

## Show HN

**Title** (keep it plain, no hype):

> Show HN: Hush – an AI agent supervisor that only interrupts you when it has to

**Link:** the repository (not the landing page).

**First comment** (post it right away, as the author):

> Hi HN. I built Hush because I could not leave coding agents alone. Some ask for approval every few steps, so I stopped reading and clicked yes. Others run unchecked and loop or burn money.
>
> Hush runs a software task from an idea, shows a live view, lets you pause or leave a note, and speaks only when a human decision is needed (a login, a CAPTCHA, a destructive step, or an error it cannot recover from). It notices when it is stuck, waits out usage limits, and writes a report plus a hash-chained audit log you can verify with one click.
>
> There are two engines. The API engine uses only the official Gemini API, works on any OS, and can run in a container. The desktop engine (Windows 11 only) drives Claude, Gemini and an IDE through a real browser. I trust the first one more. **The desktop engine has not had a full run against the live sites yet**, and automating those sites may break their terms, so please read that part of the docs before trying it.
>
> Honest limits: the command allowlist is a guardrail, not a sandbox. Prompt injection is contained, not solved. The audit log is tamper-evident, not tamper-proof. There is no outside security review. The threat model is here: `<link to docs/THREAT_MODEL.md>`.
>
> It is Apache 2.0. Parts of the code were written with AI help; happy to talk about how. What I would most like to know: where does it get in your way on first run? `<link to Getting started>`

## Product Hunt

- **Name:** Hush
- **Tagline (60 characters max):** The AI agent that only speaks when it must
- **Description (260 characters max):** Hand a software task to an AI agent and get on with your day. Hush shows what it is doing, stops itself when stuck, asks only when a human decision is needed, and leaves a report and a tamper-evident log. Open source.
- **Topics:** Developer Tools, Artificial Intelligence, Open Source
- **Gallery order:** the 90-second demo video; the live view; the report; the audit verification; the pipeline editor. Real screens only.
- **First comment (maker):**

> Hi everyone, I am `<name>`. I built Hush because I could not trust a coding agent to run while I did something else. It is open source and early, and I am looking for people to try it and tell me where it breaks.
>
> What it does: you give it an idea, it works through plan, research and build, and it only interrupts you when it has to. You can pause, leave notes and stop it. Every run leaves a plain report and a log you can verify.
>
> What it does not do yet: I have not verified the desktop engine end to end on the live sites, and there are no paid plans. If you would pay for team features (approvals, audit export, limits), I would like to hear what you would need.

## LinkedIn

> I spent `<time>` building something I wanted for myself: an AI agent supervisor that stays quiet.
>
> Most coding agents either ask permission every few steps (so you stop reading) or run unchecked (so you cannot trust them). Hush does the work, shows you what it is doing, and speaks only when a human decision is needed. When it is stuck, it stops. When it finishes, you get a plain report and a log you can verify.
>
> It is open source and early. The API engine is the one to try first. The desktop engine is not yet verified end to end, and I say so in the docs.
>
> If you build software and have 20 minutes, I would love to watch you try it and learn where it gets in your way. `<link>`
>
> #opensource #ai #developertools

*(Do not tag people or companies who have not agreed. Add a short clip rather than a screenshot.)*

## X / short thread

1. I built an AI agent supervisor that only talks when it has to. Hush runs a software task, shows what it is doing, and stops itself when stuck. Open source. `<link>`
2. The problem: agents either ask permission every few steps, or run unchecked. Both fail. The interruption is the product.
3. It leaves a plain report and a hash-chained log you can verify with one click. Tamper-evident, not tamper-proof, and the docs say exactly where the limits are.
4. Early and honest: the API engine is the one to try. The Windows desktop engine is not yet verified on the live sites.
5. I would like to watch you try it for 20 minutes. Tell me where it gets in your way. `<link>`

## Email to people you know

**Subject:** Could I watch you try something for 20 minutes?

> Hi `<name>`,
>
> I have been building an open-source tool called Hush: an AI agent supervisor that runs a software task and only interrupts you when a human decision is needed. It is early, and I need to see where real people get stuck.
>
> Would you be willing to install it and run one small project while I watch (on a call or in person)? I will not help unless you ask. It takes about 20 minutes. I will share what I learn.
>
> Thank you,
> `<name>`

Send each one separately, to people you already know. Never send this to a purchased or scraped list.

## Reply templates

**"Does it work?"**
> The API engine works in my tests and I have used it on `<what you have really done>`. The desktop engine has not had a full run on the live sites yet. I would rather say that than guess.

**"Isn't this against the terms of Claude/Gemini?"**
> It might be for the desktop engine, and those sites can change. That is why the API engine, which uses only official APIs, is the one I recommend, and the docs say so on the first page of that section.

**"Is it safe to run?"**
> Safer than most, not safe in the way a sandbox is. The allowlist stops mistakes, there is no shell, and there is a container option. A script the model writes still runs as you. Details: `<link to threat model>`.

**"How is it different from `<tool>`?"**
> I will not claim to beat it at coding. I am aiming at the layer around the agent: when it speaks, how it stops, and what it leaves behind to audit. If `<tool>` already does that for you, use it.

**"Are you going to charge for it?"**
> The tool stays free and open source. I may add paid features for teams (approvals, audit export, limits). There are no prices, because I have not asked anyone yet.

**"Bug report"**
> Thank you, that is useful. Could you open an issue with the template so the diagnostics are attached? `<link>` I will look within two working days.

## After the post

- Pin the first comment. Fix typos in the docs the same day someone finds them.
- Collect every question asked twice. Add them to the FAQ.
- Thank people who report problems, publicly.
- Write down what you learned within a week. Add it to the changelog and to [METRICS.md](METRICS.md)'s log if you measured anything.
