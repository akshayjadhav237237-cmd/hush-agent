---
title: Frequently asked questions
description: Short, honest answers about what Hush is, what it costs, what leaves your computer and where it falls short.
section: Help
order: 2
faq: true
---

## About Hush

### What is Hush?

Hush is open-source software that builds a software project for you from a plain-language description. A Gemini or Gemma model
acts as the orchestrator. In **API only** mode it writes the files itself through the official Gemini API. In **Real** mode it
drives Claude (for the plan), Gemini Deep Research (for research) and the Antigravity coding app (for the build) on your
Windows desktop. It stays quiet while it works and asks you only when it needs a decision.

### Is it finished?

No. It is **pre-1.0**. The safety logic, control server and dashboard have automated tests. A complete real build with the API
engine, and a full real desktop run, have not been independently verified yet. See [Known limitations](/docs/limitations/).

### Who is it for?

People who can describe what they want but do not want to babysit a build: solo founders, students, people making a first
prototype. It is not yet for teams that need shared accounts, single sign-on or compliance reports. Those are on the
[roadmap](/roadmap/), not shipped.

## Cost and plans

### What does it cost?

Hush itself is free and open source. You pay the model providers directly for what you use. A run with the API engine uses your
Gemini API key. The **Insights** card in History shows the tokens your runs used, and you can enter your own prices to estimate cost. Hush
does not ship built-in prices, because they change.

### Is there a paid plan?

Not yet. Plans for individuals and teams are described on the [pricing page](/pricing/) as plans, with no price, because we have
not launched them. If you want one, tell us what you would need.

### Do I need Claude Pro or Gemini Advanced?

For the desktop engine, you need accounts that can use Claude, Gemini Deep Research and Antigravity, and their limits apply. For API only
mode you need just a Gemini API key. A free key is enough to try it, with lower limits.

## Privacy and safety

### What leaves my computer?

Your idea, and the files and messages the model needs to do the job, go to the model provider you chose (Google by default). Nothing goes
to Hush's developers. Hush has no analytics, no account and no telemetry. The update check contacts GitHub only when you press the button. Details
are on the [privacy page](/privacy/).

### Where are my API keys stored?

In the memory of the running server, or in your environment. They are not written to disk, and they are scrubbed from the console,
reports, downloads and logs.

### Is it safe to run?

It has safeguards: a command allowlist, project-folder confinement, a kill switch (`Ctrl+Alt+K`) and a mouse failsafe, a limit on
steps, and a tamper-evident log. It is **not a sandbox**, and the code it writes can be wrong or insecure. Run it on a computer where
a mistake is cheap, read what it builds, and keep valuable accounts out of it. See [Security](/security/).

### Can it break the terms of service of Claude or Gemini?

The desktop engine scripts consumer web pages, which can conflict with the provider's terms and may risk your account. Use accounts
you own and may automate, and consider a test account first. The API engine uses the documented API and does not have this issue.
Hush will not try to get around usage limits.

## Using it

### Does it work on Mac or Linux?

The **API only** mode runs anywhere Python 3.10 or newer runs, and in Docker. The desktop engine needs Windows 10 or 11.

### Can I use a different model?

Yes. Pick `gemma` or `openai` as the provider in Settings, and set a model name if you want one other than the default. The default is
`gemini-3.5-flash-lite`, with Gemma 4 (`gemma-4-26b-a4b-it`) as the automatic fallback. The OpenAI option is available for the orchestrator. The API engine builds with Gemini.

### Can I change the order of the steps?

Yes. The **Pipeline** tab lets you reorder, switch off and edit stages, preview the playbook, and export or import it as a file.

### How do I pause or stop it?

Press **Pause** in the control panel or press `Ctrl+Alt+P` (desktop runs, Windows only) to pause and resume. Press **Stop**, press `Ctrl+Alt+K`, or move the mouse to the top-left corner of the screen to stop.

### Can I run it all the time on a server?

The control panel and the API engine can run in Docker with a sign-in token. See [Self-hosting](/docs/self-hosting/). Run it behind
HTTPS, and read [Protect your server](/docs/protect-your-server/) first.

### Will it build exactly what I asked for?

It builds a first version. Specific briefs give better results. The **Improve my idea** button rewrites a rough sentence into a clearer
brief using one model call. Expect to review and adjust the result.

## Business and community

### Can I use what it builds commercially?

You own the output, subject to the terms of the models and tools that helped produce it and to any licences of code it includes. Check
those terms and review the code. This is not legal advice.

### How can I help?

Try it and [tell us what broke](/support/). Read [CONTRIBUTING](https://github.com/akshayjadhav237237-cmd/hush-agent/blob/main/CONTRIBUTING.md)
if you want to send code, docs or a bug report.

### How do I report a security problem?

Privately, through the process on the [Security page](/security/). Please do not open a public issue for it.
