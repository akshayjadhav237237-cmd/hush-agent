---
title: "Tutorial: phone control via ntfy"
description: Get push alerts and tap Yes or No on your phone when Hush hits a human gate, using a private ntfy.sh topic.
section: Tutorials
order: 3
---

Hush stays quiet during normal steps and alerts you when it hits a gate. Set `NTFY_TOPIC` to receive those alerts on your phone through [ntfy.sh](https://ntfy.sh) and reply to Yes/No approval prompts with one tap.

## Cost and privacy

- **Cost:** Free on ntfy.sh's public service. Self-hosting ntfy is optional.
- **Privacy:** Topics on ntfy.sh are public by default. Anyone who knows the topic name can read alerts or send fake replies. Treat your topic name like a password.

Hush refuses to enable one-tap phone buttons if the topic is shorter than 16 characters or matches a well-known default (`hush`, `default`, `test`, `alerts`, `notifications`, `hush-agent`).

## 1. Create a private topic

Generate a random topic name (32 hex characters after `hush-`):

```bash
python -c "import secrets; print('hush-' + secrets.token_hex(16))"
```

Save the output. Do not paste it into issues, logs, or screenshots.

## 2. Subscribe on your phone

1. Install the **ntfy** app on Android or iOS (or open `https://ntfy.sh/<your-topic>` in a browser).
2. Tap **+** and subscribe to the exact topic you generated.

## 3. Set the environment variable

In Windows PowerShell:

```powershell
$env:NTFY_TOPIC = "hush-<your-32-hex-chars>"
```

In Windows Command Prompt:

```cmd
set NTFY_TOPIC=hush-<your-32-hex-chars>
```

On macOS or Linux:

```bash
export NTFY_TOPIC="hush-<your-32-hex-chars>"
```

Restart the control panel or run `orchestrator.py` from the same shell. Hush reads `NTFY_TOPIC` from the environment and treats it as a secret (scrubbed from logs and console output).

## 4. How phone approvals work

When a run hits an approval question that contains `(yes/no)`, `[y/n]`, or `(y/n)`:

1. Hush creates a one-run reply topic: `<NTFY_TOPIC>-reply-<32 hex chars>`.
2. It sends a notification with **Yes** and **No** action buttons that post to that reply topic.
3. Hush polls the reply topic every 2 seconds.
4. Only the exact words `yes` and `no` posted **after** the question opened are accepted.

If you do not answer within 600 seconds (10 minutes), Hush fails closed with `DENIED` and stops with exit code 5. Raise or lower that wait with `HUSH_ASK_HUMAN_TIMEOUT`.

## 5. Turn off phone buttons (alerts only)

If you want push alerts without accepting replies from your phone, set:

```bash
export HUSH_PHONE_APPROVE=0
```

You can then answer only in the control panel, the overlay window, or the terminal.

## 6. Check your setup

Run the environment check:

```bash
python orchestrator.py --doctor
```

The `NTFY_TOPIC` row confirms whether mobile push notifications are enabled. It never prints the full topic name in diagnostics.

## Related pages

- [Configuration reference](/docs/configuration/) — all `NTFY_TOPIC`, `HUSH_PHONE_APPROVE`, and `HUSH_ASK_HUMAN_TIMEOUT` details.
- [Your first run](/docs/first-run/) — how human gates appear in the control panel.
- [Security](/security/) — how Hush scrubs secrets and fails closed.
