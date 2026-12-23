---
title: Command-line reference
description: Every option of orchestrator.py and the control server, and what each exit code means.
section: Reference
order: 2
---

Run these from the `agent` folder. The control panel starts the same program for you; the command line is for scripts, diagnostics and
people who prefer it.

```bash
python orchestrator.py [options] ["what to build"]
python -m server.app [--open]
```

## Starting a run

| Option | Meaning |
| ------ | ------- |
| `"what to build"` | The idea, as plain text (after any options, or after `--`) |
| `--engine desktop\|api` | `api` builds with the model API only; `desktop` drives Claude, Gemini and Antigravity |
| `--demo` | Simulated desktop. Still needs a Gemini key for the model |
| `--demo-limit` | Pretend a usage limit is reached (demo) |
| `--demo-answer TEXT` | A prepared answer for the human prompt in demo mode |
| `--plan-only` | Produce the plan without executing desktop or browser actions |
| `--background` | Hidden browser, minimized Antigravity. Needs a prior `--login` |
| `--pipeline [PATH]` | Use your custom stage pipeline (no path means your saved one, or the default) |
| `--provider gemma\|openai` | The orchestrating model provider |
| `--model NAME` | The model name |
| `--max-steps N` | Step ceiling (default 80) |
| `--log-text` | Write raw pasted text to the audit log |
| `--resume [RUN_ID]` | Continue an interrupted run (the newest one if no id) |
| `--browser NAME` | `chrome`, `brave`, `edge`, `chromium` or `auto` |
| `--quick-research` | Use a normal Gemini chat instead of Deep Research, to try the later steps quickly |
| `--no-self-heal` | Ask you instead of looking for a moved button with the model |
| `--no-overlay` | Hide the on-screen cursor and the glass control window |
| `--privacy-shield` | Blur every window except the one in front before a screenshot goes to the model |
| `--max-calls N` | Stop cleanly after N model calls (exit code 9) |
| `--max-tokens N` | Stop cleanly after N tokens (exit code 9) |
| `--skip-preflight` | Skip the automatic check a real Windows run does before it starts |
| `--account-switch` | Experimental: switch Chrome profiles when a usage limit appears. Works only with `--demo` or `--plan-only`, needs `--i-accept-account-switch-terms`, and reads the profile names from `HUSH_CHROME_PROFILES` |

> [!WARNING]
> Switching accounts to get around a usage limit can break the terms of the services involved and can get accounts restricted. Use
> only accounts that belong to you. Hush never stores or types passwords. This option is off by default and is not used by the
> control panel.

## Setting up and diagnosing

| Option | Meaning |
| ------ | ------- |
| `--login` | Open a visible Chrome to sign in to Claude and Gemini once |
| `--doctor` | Check the environment and capabilities |
| `--doctor-ui` | Check that the Claude and Gemini page selectors still work |
| `--calibrate` | Record Antigravity's input coordinates |
| `--preflight` | Check everything a desktop run needs and print a fix for each problem |
| `--bar-tour` | A 30-second demo of the cursor and the glass control window |
| `--bar` | Open the glass control window on its own and type what to build |
| `--replay [RUN_ID]` | Rebuild `replay.html` for a run (the newest one if no id) |
| `--import-profile` | Copy your Claude and Gemini sign-in from your own browser profile into the Hush profile |
| `--forget-browser-profile` | Delete the Hush copy of the profile for the selected browser. Your own profile is never touched |
| `--selftest [STAGE]` | `basic` (the default), `model`, `chrome`, `claude`, `gemini`, `antigravity`, `killtest [gate]` or `all` |
| `--start-at TIME` | Delay start until `HH:MM` (local) or an ISO 8601 timestamp (`HUSH_START_AT`) |
| `--quiet-hours RANGE` | Wait outside a quiet window `HH:MM-HH:MM`, e.g. `22:00-07:00` (`HUSH_QUIET_HOURS`) |
| `--webhook-url URL` | Optional HTTPS webhook URL for run start/finish alerts (`HUSH_WEBHOOK_URL`) |
| `--webhook-format FMT` | Webhook payload format: `generic`, `slack`, or `discord` (`HUSH_WEBHOOK_FORMAT`) |

`--login`, `--doctor`, `--doctor-ui`, `--calibrate` and `--selftest` are the diagnostic options. Use only one at a time, and do not
combine any of them with `--demo`, `--resume`, `--plan-only` or `--account-switch`. Hush stops with an error if you do.

## Exit codes

| Code | Name | Meaning |
| ---- | ---- | ------- |
| 0 | Finished | The agent reported the task complete |
| 1 | Error | Stopped with an error. Read the report, fix the cause, resume |
| 2 | Failsafe | The mouse reached the top-left corner |
| 3 | Killed | `Ctrl+Alt+K` or Stop |
| 4 | Step limit | All steps used. Raise `--max-steps` or resume |
| 5 | Model or human gate failed | The model was unavailable, or a question went unanswered |
| 6 | Not an interactive desktop | Run Hush from your normal logged-in Windows session |
| 7 | Kill test timeout | The kill-switch test saw no key press in time |
| 8 | Stuck | The agent repeated itself or kept failing |
| 9 | Usage limit | A call or token limit you set was reached. Resume later |

## The control server

```bash
python -m server.app           # http://127.0.0.1:8765/
python -m server.app --open    # and open it in your browser
```

Listening address, port, sign-in and host rules are set with environment variables. See the [configuration reference](/docs/configuration/).
