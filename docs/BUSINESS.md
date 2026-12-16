# Hush as a business

*A working brief, not a pitch deck. Everything here is a hypothesis until a real user confirms it. Nothing below claims customers, revenue or traction, because there are none yet.*

## The problem
AI coding agents are now good enough to build small software, but using them is tiring. Either they ask permission every few steps (people stop reading and click Approve), or they run unchecked and loop, waste money or do something unsafe. Teams that would like to hand work to an agent have no record of what it did and no way to stop it cleanly.

## The product
Hush hands a software task to an AI agent and **speaks only when a human decision is needed**. It runs the task, shows what it is doing, pauses or takes instructions on request, stops itself when it is stuck, and writes a plain-language report and a tamper-evident log of everything it did.

Two engines:
- **API engine** (the product we can sell): builds with the official model API only. No desktop, no browser, no third-party websites. Runs unattended on any operating system, so it can later run on a server.
- **Desktop engine** (the demo and the power-user mode): drives Claude, Gemini and the Antigravity IDE through a browser and the desktop.

## Why the API engine matters
The desktop engine automates consumer websites whose terms may forbid it, and it breaks whenever those sites change their pages. A company cannot be built on that. The API engine depends only on a model provider's official, paid API, which is both permitted and stable.

## Who it is for (to be validated)
1. **Solo builders and students** who want working prototypes without babysitting a tool. They pay little or nothing; they are the top of the funnel.
2. **Small agencies and freelancers** who turn client briefs into first drafts. They would pay for speed, saved templates and a record to show clients.
3. **Teams in companies** that want to delegate routine engineering safely. They would pay for approvals, audit exports, shared pipelines and usage limits. This is the likely revenue segment, and the one that needs the most proof.

## What we would charge (hypotheses, not offers)
| Plan | Idea | Price hypothesis |
|---|---|---|
| Open source | Run it yourself with your own key | Free |
| Pro | History across machines, saved templates, support | Low monthly fee per person |
| Team | Shared pipelines, approvals, audit export, limits, single sign-on | Per-seat monthly fee |

Customers bring their own model key at first, so Hush has no model cost to resell. Prices must be tested with real users before they are written anywhere customers can see.

## What makes it defensible (honestly)
- The **trust layer**: pause, kill switch, escalation only when needed, stuck detection, audit trail. Model providers will not prioritise this for every customer; teams that must justify an agent's actions will.
- Workflow and templates tuned to real tasks, built up through use.
- It is **not** defensible on model quality or on raw coding ability. Those belong to the model providers.

## Main risks
1. **Terms of service**: the desktop engine may breach the sites it automates. Mitigation: make the API engine the default and the only thing we sell.
2. **Model providers ship this themselves.** Mitigation: be model-agnostic (Gemini and OpenAI paths exist) and focus on control and audit, which providers are slow to build for teams.
3. **Quality**: small models produce uneven code. Mitigation: bounded rounds, reports, human questions, and honest "done" criteria.
4. **Safety and liability**: an agent that runs commands can do harm. Mitigation: shell-free confined commands, project-folder sandbox, kill switch; an OS-level sandbox is still needed before running other people's tasks on a server.
5. **Unproven demand.** Nobody has been asked to pay yet.

## What must be proven next (in order)
1. A stranger can install Hush, run the API engine and get a working small project without help. *Measure:* share of first runs that finish, and minutes to first result.
2. People come back. *Measure:* second and third runs per user in the first two weeks.
3. Someone would pay for the team features. *Measure:* five conversations with people who manage engineers; ask what they would need, not whether they like it.
4. The trust features matter. *Measure:* how often users read the report, pause, or use the audit trail.

## Next 90 days
- Weeks 1-2: get the API engine to finish real runs reliably on the target model; fix what breaks.
- Weeks 3-4: ten people outside the team try it; watch them, fix the first-run experience.
- Weeks 5-8: add a hosted runner prototype (the dashboard in the cloud, runs on a server with an OS-level sandbox) for the team plan.
- Weeks 9-12: talk to team buyers, test price points, decide whether to keep going.

## What is built today
**Product:** open-source engine and dashboard; API and desktop engines; live view, pause, notes, stuck protection, run reports, a hash-chained audit log, templates, run queue, History insights, project download; first-run setup checks; a control server with an optional access token (required off your own computer), rate limits, update check and a redacted diagnostics bundle.

**Packaging:** Docker image and compose file for the API engine, a portable Windows bundle script and an installer script (neither code-signed).

**Website and trust:** landing page with an early-access form, documentation and tutorials, security, privacy and terms pages (the last two are drafts), pricing and roadmap pages, a press kit, and a security policy.

**Engineering:** CI for tests, lint, types, static analysis, dependency and secret scanning, CodeQL, Lighthouse and a release workflow that produces an SBOM and a build provenance record.

**Business documents:** this brief and [GO_TO_MARKET.md](GO_TO_MARKET.md), [METRICS.md](METRICS.md), [ROADMAP.md](ROADMAP.md), [PITCH_DECK.md](PITCH_DECK.md), [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md), [LAUNCH_COPY.md](LAUNCH_COPY.md), [DEMO_SCRIPT.md](DEMO_SCRIPT.md), [HOSTED_ARCHITECTURE.md](HOSTED_ARCHITECTURE.md), [PERFORMANCE.md](PERFORMANCE.md), [THREAT_MODEL.md](THREAT_MODEL.md) and [SECURITY_QUESTIONNAIRE.md](SECURITY_QUESTIONNAIRE.md).

**Not yet true:** the desktop engine has not been run end to end against the real sites; the newest code has not had its verification pass ([LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md)); nothing has been tested with outside users; there are no customers, no revenue and no prices; there is no legal entity; and no outside security review has been done.
