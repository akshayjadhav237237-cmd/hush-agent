# Security Policy

Hush runs on your computer and can drive a browser, an IDE and your files, so we take security reports seriously.
This page explains how to report a problem and what to expect. For how Hush is built to stay safe, read
[docs/SECURITY.md](docs/SECURITY.md) and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## Supported versions

Hush is pre-1.0 software. Security fixes are made on the `main` branch and shipped in the next release.
Please test against the latest `main` or the latest release before reporting.

| Version | Supported |
| ------- | --------- |
| latest release / `main` | yes |
| anything older | no, please upgrade |

## Reporting a vulnerability

**Please do not open a public issue, discussion or pull request for a security problem.**

Report it privately through GitHub:

1. Open <https://github.com/akshayjadhav237237-cmd/hush-agent/security/advisories/new>.
2. Describe what you found, how to reproduce it, which version or commit you tested, and what an attacker could do.
3. Add logs or a short proof of concept if you have one. Remove any real API keys first.

You can also read our machine-readable contact file at `/.well-known/security.txt` on the project website.

### What to expect

Hush is maintained by a very small team, so these are goals, not contractual promises:

- We aim to acknowledge your report within **5 working days**.
- We aim to confirm or dispute the issue and tell you our plan within **14 days**.
- We aim to ship a fix for confirmed high-severity issues within **30 days**, and sooner when we can.
- We will credit you in the release notes if you want that. Tell us how you would like to be named.
- We do not run a paid bug bounty at this time.

## What is in scope

- The control server (`agent/server/`): authentication, Host and Origin checks, input validation, rate limiting,
  file serving and download endpoints.
- Command execution and file access: the shell-free runner (`agent/core/shell_tool.py`), the command allowlist
  (`agent/core/command_safety.py`) and the confined file tools of the API engine (`agent/core/api_engine.py`).
- Secret handling: keys held in memory, redaction in logs, reports, console output and downloads.
- The tamper-evident audit log (`agent/core/audit.py`).
- The dashboard (`src/app/`) and the website (`src/v2/`, `site/`): cross-site scripting, unsafe links, header problems.
- The release and CI configuration in `.github/`.

## What is out of scope

- Terms-of-service questions about scripting third-party chat sites. See the notice in the README.
- Problems that need an attacker who already controls your computer, your browser profile, or your Windows account.
- Denial of service against a server that is only listening on your own machine.
- Weaknesses in third-party services (Claude, Gemini, Antigravity, Graphify, GitHub, Vercel). Please report those to the vendor.
- Social engineering of maintainers or users.
- Missing security headers on pages that are not served by us.
- Automated scanner output with no demonstrated impact.

## Safe harbour

If you act in good faith, stay within the scope above, avoid privacy violations and data destruction, and give us a
reasonable time to fix the issue before you publish it, we will not take legal action against you and we will work with you
to resolve it.

## Handling secrets safely

- Never put API keys in issues, pull requests, screenshots or logs. Hush redacts known key patterns, but redaction is a
  safety net, not a licence to paste secrets.
- If you think a key leaked, revoke it at the provider first, then tell us.
