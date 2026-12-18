---
title: Privacy
description: What data Hush and this website handle, where it goes, and what you control. A draft in plain language.
eyebrow: Privacy
draft: true
---

This is a plain-language description of how Hush handles data. It is a draft: no lawyer has reviewed it, and it will be replaced
by a formal policy before any paid service launches. **Last reviewed:** December 2026.

## The short version

- **Hush runs on your computer.** The people who make it do not receive your ideas, files, keys or runs.
- Hush has **no accounts, no telemetry and no analytics** inside the app.
- Your ideas and the files the model needs **are sent to the model provider you choose**, because that is how a model works.
- Your **API keys are kept in memory**, not written to disk by Hush.

## What the software handles

| Data | Where it goes | How long it stays |
| ---- | ------------- | ----------------- |
| Your idea, plan, prompts and the files a run reads or writes | To the model provider you configured: Google (Gemini or Gemma) by default, OpenAI if you pick it. They process it under their own terms and privacy policy | Whatever the provider keeps. Check their policy |
| Screenshots and page text (desktop engine) | To the model provider so it can see the screen. With `--privacy-shield`, everything outside the window being worked in is blurred first. In Real mode the websites you drive (Claude, Gemini) also receive what Hush types | Under those services' terms |
| API keys | Held in the memory of the running server, or in your environment. Sent only to the provider they belong to | Until you stop the server |
| Run history: audit log, report, built project, recent screenshots and the run replay (up to about 150 small screenshots, off with `HUSH_REPLAY=0`) | **Stored on your computer** in the run's folder | Until you delete the run (History → Delete) or the folder |
| Daily usage totals (model calls and tokens, no content) | **Stored on your computer** in `usage_daily.json` in the Hush data folder, for the last 7 days | Until you delete the file |
| Phone alerts (optional) | If you set `NTFY_TOPIC`, short messages go to ntfy.sh when Hush needs you. Anyone who knows your topic name can read them, so choose a hard-to-guess one | Under ntfy's policy |
| Update check (optional) | Only when you press **Check for updates**. It asks GitHub's public API for the newest release, so GitHub sees your IP address | Under GitHub's policy |
| Diagnostics | **Copy diagnostics** puts a redacted bundle on your clipboard. Nothing is sent anywhere unless you paste it | On your clipboard |

The audit log keeps what the model said, which commands ran and the paths of files. It does not keep your keys, and it keeps the
length and a hash of pasted text instead of the text unless you turn **log_text** on.

If you [self-host](/docs/self-hosting/) Hush, **you** are responsible for that server and the data on it. We have no access to it.

## This website

- The site is static pages served by our hosting providers. Like any web host, they keep standard server logs, which include IP
  addresses and the pages requested.
- The site sets **no cookies**. Search runs in your browser against a static file.
- The pages may use cookieless, privacy-friendly page-view counting. If that is turned on, it does not follow you between sites,
  and this page will name the tool.
- The control panel (`app.html`) never loads analytics.
- Fonts and images are served from the same site, not from third-party networks.

### Early-access requests

The landing page has an early-access form. It asks for **an email address** and, if you like, a sentence about what you would build. Here is what happens to them:

- The address goes to a small function on the site (`/api/waitlist`), which passes them on to **a webhook the site owner sets up**.
  The function does not keep a copy and does not write the address to its own logs.
- If no webhook is set up (for example on a copy of the site hosted somewhere else), the form says it cannot take requests and
  points you to the GitHub option below. Nothing is stored.
- **Where the addresses end up** depends on that webhook, such as a chat channel, a spreadsheet or a mailing tool. Before the form
  is switched on for real, this page will name the service.
- We use the address only to reply to you about early access and to understand what people want.
- To have your address removed, ask through the [Support page](/support/). A dedicated privacy address will be added before launch.

**An early-access note opened as a GitHub issue is public**, so do not put private details in it.

## Your choices

- Delete any run from **History**, or delete the data folder, to remove it from your computer.
- Choose which provider and model sees your work. Demo mode touches no website, though the model still sees your idea.
- Leave the optional features off: phone alerts and the update check are off until you use them.
- Ask us what we hold. Because the software keeps your data on your own computer, we hold almost none. For anything that
  comes from the website or a request you made, contact us as described on the [Support page](/support/). A dedicated privacy
  address will be added before launch.

## Children

Hush is a developer tool. It is not aimed at children, and we do not knowingly collect data from them.

## Changes

We will change this page when what Hush does changes, and the [changelog](/changelog/) will say so. Questions go through [Support](/support/).
