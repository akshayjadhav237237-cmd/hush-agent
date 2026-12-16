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
| `--selftest [STAGE]` | `basic` (the default), `model`, `chrome`, `claude`, `gemini`, `antigravity`, `killtest [gate]` or `all` |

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

## The control server

```bash
python -m server.app           # http://127.0.0.1:8765/
python -m server.app --open    # and open it in your browser
```

Listening address, port, sign-in and host rules are set with environment variables. See the [configuration reference](/docs/configuration/).
