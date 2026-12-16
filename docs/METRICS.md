# Metrics: what we measure and what would change our mind

**Written:** 2026-12-11. **Every value in this document is blank.** There is nothing to report because nobody outside the project has used Hush yet. The point of this page is to decide **in advance** what to count and what result would change the plan, so that we do not pick the story after seeing the data.

## 1. Ground rules

1. **The app has no telemetry, and that stays.** Hush sends nothing home, so we cannot count its users. Numbers come from three honest places: people we **watch** using it, people who **tell** us (and agree to), and **public** signals such as GitHub and the website.
2. **Small numbers are fine if they are real.** Ten watched sessions teach more than a thousand anonymous page views. Always write the number of people next to a percentage ("6 of 10", never just "60%").
3. **Write the definition before the number.** If a definition changes, say so and start a new row.
4. **Leave blank what you did not measure.** Do not estimate. Do not round up.
5. **Never publish a number that you cannot reproduce.** The press page, the pitch and the site only use figures that appear in the log at the bottom of this page.

## 2. The numbers

### 2.1 Does it work for a stranger? (the most important group)

| Metric | Definition | Where it comes from |
| ------ | ---------- | ------------------- |
| **Unaided first-run success** | Out of people who have never used Hush, how many install it, start a real run in API only mode and end with a finished run, using only the docs and without help from us | Watched sessions. Count: *finished unaided / sessions* |
| **Time to first result** | Minutes from opening Getting started to opening the first finished run's report | Stopwatch in the watched session |
| **Setup stops** | Number of times a person gets stuck before the run starts, with a one-line cause for each | Notes from the session, grouped by cause |
| **Demo-mode completion** | Share who finish the Demo mode run (CLI `--demo` still requires a model API key; only the static browser mock `app.html?demo=1` needs no key) | Watched sessions. A cheap first test of the interface |
| **Run outcome mix** | Of real runs: finished, plan ready, stuck, step limit, model failure, killed | The **Insights** panel on the History tab, which computes this on the person's own computer from their audit logs. Ask them to read it out or show it |

### 2.2 Does it keep its promise to stay quiet?

| Metric | Definition | Where it comes from |
| ------ | ---------- | ------------------- |
| **Human asks per run** | How many times Hush stopped to ask a person | Insights (`human_asks`) |
| **Asks that were necessary** | Of those asks, how many the person says they actually had to answer | Ask after the run |
| **Stuck rate** | Share of real runs that end stuck, at the step limit or with a model failure | Insights |
| **Surprises** | Times Hush did something the person did not expect or want | Watched sessions, and the "Report a problem" flow |

If asks per run is high, the product is not quiet. If it is zero on runs that fail, it may be silently stuck. Both are worth reading, not only counting.

### 2.3 Do they trust it?

| Metric | Definition | Where it comes from |
| ------ | ---------- | ------------------- |
| **Trust feature use** | Did the person open the report, press Pause, use the note box, press **Verify audit**? Without being told to | Watched sessions |
| **Would leave it alone** | After the run: "Would you leave this running while you do something else?" Yes, no, with reasons | Interview question. Write the reasons down word for word |
| **Reading the log** | Whether anyone reads the audit log without being asked | Watched sessions. We expect almost nobody to, which is fine: the log is there for when it matters |

### 2.4 Do they come back?

| Metric | Definition | Where it comes from |
| ------ | ---------- | ------------------- |
| **Second run in 14 days** | Share who start a second real run within 14 days **without being asked** | A message to each person after two weeks, and their Insights activity (it shows 14 days) |
| **Third run** | The same for a third run | Same |

### 2.5 Would anyone pay?

| Metric | Definition | Where it comes from |
| ------ | ---------- | ------------------- |
| **Buyer conversations** | Number of conversations with people who manage engineers or buy tools | Our notes. Count only real conversations, not messages sent |
| **Named need** | In how many of those did the person name a **specific** need unprompted (an approval step, an audit export, a limit)? | Notes |
| **Current spend** | In how many did the person describe what they pay today for something related? | Notes |
| **Design partners** | Teams who agreed to weekly conversations | A list |
| **Willingness to pay** | In how many did the person say a price or budget out loud? | Notes. Do not count "sounds interesting" |

### 2.6 Reach (useful, but the weakest signal)

| Metric | Source | Note |
| ------ | ------ | ---- |
| Repository stars and forks | GitHub | Easy to chase and easy to misread. Never the goal |
| Clones and visitors | GitHub, Insights, Traffic. Only visible to the owner and only for 14 days, so copy it each week | Includes bots |
| Release downloads | GitHub releases | Zero until the first release |
| Website visitors | Privacy-friendly analytics **only if** you turn it on (see [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md)); otherwise the host's own numbers | Say which |
| Early-access signups | The waitlist webhook's destination | Count addresses, never publish them |
| Issues opened, closed and time to first reply | GitHub | A quality signal for us, not for a pitch |

### 2.7 Our own health

| Metric | Target to aim for | Source |
| ------ | ----------------- | ------ |
| First reply to an issue | Within 2 working days | GitHub |
| Acknowledge a security report | Within 5 working days (the published goal) | Private advisories |
| CI on the main branch | Green | GitHub Actions |
| Lighthouse (landing, docs, dashboard) | See the budgets in [PERFORMANCE.md](PERFORMANCE.md) | Lighthouse CI |
| Dependency and secret alerts | Zero open for more than a week | GitHub security tab |

## 3. What would change our mind

These thresholds are **proposed now, before any data exists**. Change them before you look at results, not after.

Run at least **two rounds of ten watched sessions**, with fixes in between, then decide.

| If this happens | Then |
| --------------- | ---- |
| At least 7 of 10 watched first runs finish unaided **and** at least 3 of 10 start a second run within 14 days without being asked **and** at least 2 buyer conversations produce a named need | **Continue and invest.** Start design partners. Consider a hosted-runner prototype |
| First runs finish but almost nobody returns | The tool works but is not needed often. Look for the recurring job, or keep it as a small open-source project |
| People return but no buyer names a need or a budget | Stay open source. Re-think the paid plans. Do not build Team features |
| Fewer than 3 of 10 finish unaided after two rounds of fixes | The first-run experience or the model path is not good enough. Fix that before any other work, or stop |
| Nobody would pay and nobody returns | Stop, write down what was learned, and keep the code up as a portfolio and learning project |

Stopping is a legitimate outcome of a test. It is cheaper to learn it at week 12 than at month 12.

## 4. Questions to ask after a watched session

Ask them, in this order, and write the answers down in the person's own words.

1. What did you expect it to do before you started?
2. What was the most confusing moment?
3. Did you trust it to run without you? Why or why not?
4. What did it do that you did not expect?
5. What would you have to see before you left it running overnight?
6. What do you use today for this? What do you pay?
7. Who else would want this? (Only then) Would it be all right if we contacted them?

Ask for permission to write down what they said, and tell them you will not use their name.

## 5. What we will not measure

- Individual people inside the app. There are no accounts and no tracking. We will not add them to collect these numbers.
- Anything from someone who has not agreed to take part.
- Content of ideas, prompts or projects. We ask about outcomes, not about what people built.

## 6. Measurement log

Add a row only when the number is real. Keep old rows.

| Date | Metric | Value | People or runs (n) | How it was measured | Notes |
| ---- | ------ | ----- | ------------------ | ------------------- | ----- |
| | | | | | |
