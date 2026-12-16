# Pitch outline

**Written:** 2026-12-11. This is an outline for a talk or a deck, not a finished deck. It works for a mentor session, a hackathon demo, a judging panel or a first investor chat. Cut it down for shorter slots (a 3-minute version is at the bottom).

**One rule:** every slide says only what is true today. Where there is no proof yet, the slide says what we will do to get it. A pitch that admits "pre-release, here is how we find out" is stronger than one that gets caught overclaiming.

## The story in one breath

AI agents can now build small software on their own, but people cannot leave them alone. They either ask for approval every few steps, so people stop reading and click yes, or they run unchecked and loop, waste money or do something unsafe. **Hush is the supervisor that fixes that: it works quietly, speaks only when a human decision is needed, stops itself when it is stuck, and leaves a report and a tamper-evident log.**

## Slides

### 1. Title
**Hush. Builds quietly. Speaks only when it must.**
Open source, Apache 2.0. Your name and one line about you. *(Do not put a logo of any company that has not agreed.)*

### 2. The problem
- Today's agents interrupt constantly, or never.
- Both fail: people stop reading approvals, or an unwatched agent does harm or burns money.
- Nobody can answer afterwards: *what did it do, and why?*
- *Say it with one real example from your own use, in one sentence.*

### 3. The insight
**The interruption is the product.** A useful agent knows the few moments when a human must decide, and stays out of the way the rest of the time. That judgment, plus a way to stop it and to prove what it did, is the missing layer.

### 4. Show it (the demo)
A real screen, not a mock-up. Show:
1. Type an idea. Press Start.
2. Watch it work in the live view. Pause it. Leave it a note.
3. It stops and asks one question. You answer.
4. It finishes. Open the report. Press **Verify audit**.

If the real run is not safe to do live, use **Demo mode** and **say it is Demo mode**. The script is in [DEMO_SCRIPT.md](DEMO_SCRIPT.md).

### 5. How it works
- A planner model (Google Gemma 4) decides the next step.
- It drives the best tool for each stage: Claude for the plan, Gemini Deep Research for facts, the Antigravity editor for the build, Graphify for a map of the code.
- **Two engines:** the **API engine** uses only official model APIs and runs anywhere. The **desktop engine** drives real websites and the editor on Windows 11.
- Every stage is a pipeline you can reorder and switch off.

### 6. The trust layer (this is the product)
| What | How |
| ---- | --- |
| Stop it | Stop button, `Ctrl+Alt+K`, mouse-corner abort |
| It asks only when it must | Logins, CAPTCHAs, destructive steps, unrecoverable errors |
| It notices when it is stuck | Loop and progress detection, step limit, usage-limit waiting |
| Prove what happened | Append-only audit log with a SHA-256 hash chain, one-click **Verify audit** |
| Limit the blast radius | Command allowlist, no shell, project-folder confinement, container option |
| Protect secrets | Keys stay in memory, redacted from logs and alerts |

Be exact: the log is tamper-**evident**, the allowlist is a guardrail and **not** an operating-system sandbox, and the desktop safety nets are not yet verified on real hardware. Saying this yourself builds credibility. See [THREAT_MODEL.md](THREAT_MODEL.md).

### 7. Why now
- Models are good enough to finish small projects, but not trustworthy enough to leave alone.
- Teams want to delegate routine engineering work and have to justify what the agent did.
- Model providers are racing on capability. Control, audit and neutrality across providers get less attention. *(This is a bet, not a fact. Say so.)*

### 8. Who it is for
1. Solo builders and students (top of the funnel, free).
2. Freelancers and small agencies (speed, templates, a record for clients).
3. Teams in companies (approvals, audit export, limits, single sign-on). **Likely revenue, least proof.**

*All three are hypotheses. We have not yet tested them with people who would pay.*

### 9. Business model (hypothesis)
| Plan | Idea | Price |
| ---- | ---- | ----- |
| Open source | Run it yourself with your own key | Free |
| Pro | History across machines, saved templates, support | Not set |
| Team | Shared pipelines, approvals, audit export, limits, single sign-on | Not set |

Customers bring their own model key at first, so there is no model cost to resell. **Prices are not set because we have not asked yet.**

### 10. Where we are (be exact)
| Built | Verified | Not yet |
| ----- | -------- | ------- |
| Two engines, dashboard, server with access token and rate limits, History insights, templates, Docker image, installer scripts, website and docs, security automation | Unit tests, a one-laptop self-test of the desktop tools | A full real run on the live sites, outside users, any revenue or customers, an outside security review |

This table is the "traction" slide. Do not add a number that is not in [METRICS.md](METRICS.md)'s log.

### 11. Competition and defensibility
- Many agents exist: editor assistants, provider command-line agents, "autonomous engineer" products, workflow tools. Do not compare feature by feature.
- **Where we may win:** the control layer, neutral across providers, with audit that a team can show.
- **Where we will not win:** raw model quality.
- **Biggest risk:** a provider ships its own control layer.

### 12. The plan
Weeks 1 to 2 verify and fix. Weeks 3 to 4 watch ten strangers use it. Weeks 5 to 6 launch. Weeks 7 to 12 talk to buyers and decide, using the thresholds in [METRICS.md](METRICS.md). Full plan in [GO_TO_MARKET.md](GO_TO_MARKET.md) and [ROADMAP.md](ROADMAP.md).

### 13. The ask
Pick what is true for the room:
- **Mentor or judge:** "Tell us the first thing you would break, and who you would show this to."
- **Possible users:** "Give us 30 minutes and let us watch you use it."
- **Buyers:** "Tell us what you would need before you let an agent touch your codebase."
- **Investors:** "We are not raising yet. We are finding out if there is something here. Here is the test and the date we will know."

## Questions you will be asked, and honest answers

**Is this just a wrapper around other tools?**
The orchestration is the point: choosing the next step, knowing when to stop, keeping a record. But yes, it depends on other models and tools, and it will only be as good as they are. The value we are testing is the control layer.

**Does the desktop engine break other sites' terms?**
It may. Those sites could forbid automation, and their pages change. That is why the API engine, which uses only official paid APIs, is the one we would sell. The desktop engine is a power-user mode, and the site says so.

**What stops Google or Anthropic from building this?**
Nothing. If they do, a neutral, open, auditable layer across several providers is still different from one provider's own tool. It is a risk, and we put it on the first page of the business brief.

**Does it work?**
The parts work in tests. The API engine and the safety features have unit tests. A full run on the live sites has not been done yet, and we will tell you the result when it has.

**How is it secure?**
Honestly: layered guardrails, not a sandbox. Commands are allowlisted, there is no shell, files are confined to a project folder, keys stay in memory, the log is hash-chained, the server needs a token off-loopback, and a container option exists. There is no outside review or penetration test yet. Prompt injection is contained, not solved. See [THREAT_MODEL.md](THREAT_MODEL.md).

**Who are your customers?**
None yet. Here is how we find the first ten users and the first five buyer conversations.

**How do you make money?**
Planned: paid plans for individuals and teams on top of the free open-source tool. We have not set prices and we will not until we have asked real buyers.

**Why you?**
Say your real reason, in one honest sentence. Do not invent credentials.

## The 3-minute version

1. (20 s) The problem, with one example.
2. (20 s) The idea: the interruption is the product.
3. (90 s) The demo: start, watch, one question, finish, verify audit.
4. (30 s) The trust layer, with the honest limits.
5. (20 s) Where we are, and the ask.

## Checklist before you present

- [ ] Run the demo once, on the same computer, the same hour. Have Demo mode ready as a fallback.
- [ ] The repository link opens and the README loads.
- [ ] Every number on a slide is in [METRICS.md](METRICS.md)'s log, or is not on a slide.
- [ ] You can say, from memory, what is built, what is verified and what is not.
- [ ] Nobody is named or shown without their permission.
