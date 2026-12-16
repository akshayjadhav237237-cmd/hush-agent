# Security questionnaire: answers for reviewers

**Status:** written 2026-12-11 for people who send a vendor-security form before trying Hush. The answers describe the open-source software in this repository. They were written from the code and the configuration files, not from an audit. Where something is not done, the answer says **No** or **Not yet**, not a softer word.

Hush the product is not a hosted service today. **There is no company-run cloud holding your data.** Many questions on a typical form therefore have the honest answer "not applicable, the software runs on your own computer". The details are in [THREAT_MODEL.md](THREAT_MODEL.md) and [SECURITY.md](SECURITY.md).

How to read the answers: **Yes** (done and in the repository), **Partly** (done with a stated gap), **No** (not done), **N/A** (does not apply to a locally-run tool).

## 1. Company and product

| # | Question | Answer |
| - | -------- | ------ |
| 1.1 | Who is the vendor? | An individual-led open-source project. The legal entity and registered address are **not set up yet**. Placeholders are marked in the draft terms page. |
| 1.2 | What does the product do? | It lets an AI model drive a software build from an idea: plan, research, build and report, while asking a human only when it must. Two modes: an API engine (files and a short command list) and a Windows desktop engine (browser and IDE). |
| 1.3 | Is it a hosted service (SaaS)? | **No.** It is software you run. A hosted offering is a plan, not a product. See [HOSTED_ARCHITECTURE.md](HOSTED_ARCHITECTURE.md). |
| 1.4 | License | Apache 2.0. |
| 1.5 | Maturity | Pre-release. No released version has been published. The desktop engine has not had a verified end-to-end run on live services. Do not buy or deploy it as if it were a mature product. |

## 2. Data handling

| # | Question | Answer |
| - | -------- | ------ |
| 2.1 | Does the vendor receive customer data? | **No.** The software has no telemetry, no accounts and no analytics. The vendor cannot see your ideas, files, keys or runs. |
| 2.2 | Where does customer data go? | To the AI provider you configure: Google (Gemini or Gemma) by default, OpenAI if you choose it. In desktop mode, screenshots and typed prompts also go to Claude and Gemini through their web interfaces. Optional: short alerts to ntfy.sh if you set a topic. Optional: a request to GitHub's public API when you press **Check for updates**. |
| 2.3 | Does the vendor use customer data to train models? | **N/A for Hush.** Hush trains nothing. Whether a provider trains on what you send is set by **their** terms and your plan with them. Check them before sending anything confidential. |
| 2.4 | Where is data stored? | On the computer (or container volume) that runs Hush, under the Hush data folder (`HUSH_HOME`): settings, run history (audit log, reports, screenshots) and the built project. |
| 2.5 | Is stored data encrypted at rest? | **No, not by Hush.** It relies on the operating system's disk encryption (for example BitLocker). API keys entered in the dashboard are held **only in memory**; keys you put in `.env` are in that file. |
| 2.6 | Is data encrypted in transit? | **Yes** for calls to providers (TLS, and certificate verification is never disabled). **Partly** for the control panel: it speaks plain HTTP on loopback. If you share it beyond your computer, you must put an HTTPS reverse proxy in front. |
| 2.7 | Can data be deleted? | **Yes.** A finished run can be deleted from History (the whole run folder is removed). The data folder can be deleted as a whole. Provider-side retention is under the provider's control. |
| 2.8 | Data retention | Hush keeps run history until you delete it. It has no automatic expiry. |
| 2.9 | Personal data | Hush does not ask for any. People may type some into an idea. The website's optional early-access form collects an email address ([privacy page](../site/privacy.md), a draft). |
| 2.10 | Data location / residency | You choose: wherever you run it. Provider processing location is the provider's. |
| 2.11 | Subprocessors | None for the software. Hosting for the public website is a static host. A form webhook, if the owner configures one, receives only the email address. |

## 3. Access control

| # | Question | Answer |
| - | -------- | ------ |
| 3.1 | How do users authenticate? | **Loopback mode:** no sign-in, only the person at the computer can reach it. **Network mode:** one shared access token (at least 16 characters, required, the server refuses to start without it). |
| 3.2 | Single sign-on, MFA | **No.** Not available. |
| 3.3 | Roles and permissions | **No.** One shared token, one level of access. No per-user history. |
| 3.4 | Session management | Random session ids held in memory, 12-hour lifetime, `HttpOnly`, `SameSite=Strict`, `Secure` over HTTPS. Restarting the server signs everyone out. |
| 3.5 | Brute-force protection | **Yes.** Constant-time compare, 10 sign-in attempts per 5 minutes per client. |
| 3.6 | Privileged access by the vendor | **N/A.** The vendor has no access to your installation. |
| 3.7 | Least privilege inside the product | **Partly.** The API engine confines file tools to one project folder and limits commands to a short list. Allowed interpreters run code as your user. The container adds a boundary. See [THREAT_MODEL.md](THREAT_MODEL.md). |

## 4. Application security

| # | Question | Answer |
| - | -------- | ------ |
| 4.1 | Secure development practices | Pull requests with a template, owners file, and CI gates: lint (ruff), types (mypy), static security analysis (bandit), unit tests with a 75% coverage floor on core and server code, web type-check and build. |
| 4.2 | Static analysis / SAST | **Yes:** CodeQL (Python and JavaScript/TypeScript) and bandit. |
| 4.3 | Dependency scanning | **Yes:** `pip-audit`, `npm audit --omit=dev`, Dependabot, dependency review on pull requests. |
| 4.4 | Secret scanning | **Yes:** Gitleaks over the full history in CI, on a weekly schedule and on pushes. Redaction of known key shapes in logs and notifications. |
| 4.5 | Penetration test | **No.** None has been done. |
| 4.6 | Bug bounty | **No.** There is a private reporting channel (GitHub private vulnerability reporting). Responses are goals, not guarantees: acknowledge in 5 working days, plan in 14 days, fix high severity in 30 days. |
| 4.7 | Input validation | **Yes** for settings and ids (allowlists, bounded numbers, a strict run-id pattern), request size limit of 512 KB, rate limits on state-changing routes. |
| 4.8 | Protection against web attacks (XSS, CSRF, clickjacking) | Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, Host and Origin checks, `SameSite=Strict` cookies, React escaping on the dashboard. |
| 4.9 | Third-party code | Open-source dependencies via `pip` (exact `==` pins in `requirements*.txt`) and `npm` (`package-lock.json`). |
| 4.10 | Software bill of materials | **Yes, in the release workflow** (CycloneDX). No release has been published yet. |
| 4.11 | Code signing | **No.** The Windows installer script and portable bundle are not code-signed. Windows will show a warning. |
| 4.12 | Build integrity | Release builds run in CI, publish `SHA256SUMS.txt` and a build provenance attestation. All 30 `uses:` references across `.github/workflows/` are pinned to 40-character commit SHAs. |

## 5. Logging and monitoring

| # | Question | Answer |
| - | -------- | ------ |
| 5.1 | Is activity logged? | **Yes.** Every run writes an append-only audit log (model text, tool calls and results, gates, limits, retries, finish). |
| 5.2 | Is the log tamper-evident? | **Yes, tamper-evident.** SHA-256 hash chain, checked with `verify_chain` or the **Verify audit** button. **Not tamper-proof:** someone able to rewrite the whole file can recompute it. There is no external anchor or signature. |
| 5.3 | Are secrets kept out of logs? | **Partly.** `audit.jsonl` runs `audit.redact()` on known key patterns (including Google, OpenAI-style, GitHub, Slack, AWS `AKIA`, npm, Vercel, JWT, and Bearer shapes) across fields including `idea` and `model_text` before writing (unknown formats pass). Pasted/clipboard tool payloads are stored as a length and hash unless `log_text` is on. `REPORT.md`, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, and `/api/diagnostics` scrub with `runner.redact_text()` / `redact_value()` (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`). However, `checkpoint.json` still stores raw `idea` on disk, and `/api/runs/{run_id}/download` zips raw project files without redaction. Do not type secrets into ideas or model prompts. |
| 5.4 | Central logging / SIEM | **No.** Logs are local files. |
| 5.5 | Alerting | Optional phone alerts through ntfy.sh. Not a security monitoring system. |

## 6. Network and infrastructure

| # | Question | Answer |
| - | -------- | ------ |
| 6.1 | Default network exposure | Listens on `127.0.0.1` only. |
| 6.2 | Can it be exposed on a network? | **Yes, deliberately.** Setting `HUSH_HOST` requires an access token or the server will not start. HTTPS is **not** provided by Hush. |
| 6.3 | Outbound connections | Model providers, optional ntfy.sh, optional GitHub API for updates. The API engine's command allowlist blocks `curl`, `wget`, `git push` and `pip install` (including after `NFKC` Unicode normalization; note on Windows `npm.CMD` still executes via `cmd.exe`). Scripts the model writes can still open connections. There is no egress filtering. |
| 6.4 | Container hardening | The Dockerfile runs as uid 10001. The compose file sets a read-only root filesystem, `tmpfs` for `/tmp`, all capabilities dropped and `no-new-privileges`, and publishes the port on loopback. |
| 6.5 | Is it safe to run untrusted ideas or multi-tenant? | **No.** Do not. It is a single-user tool. |

## 7. Vulnerability and incident management

| # | Question | Answer |
| - | -------- | ------ |
| 7.1 | How do I report a vulnerability? | GitHub private vulnerability reporting, described in [../SECURITY.md](../SECURITY.md). |
| 7.2 | Do you publish security advisories? | Yes, through GitHub security advisories when there is something to publish. None have been issued. |
| 7.3 | Incident response plan | A written procedure for a leaked credential ([SECURITY.md](SECURITY.md) section 4). There is **no 24-hour on-call**. |
| 7.4 | Breach notification | **N/A** for the software, since the vendor holds no customer data. For the website's email list, the commitments will be in the final privacy policy, which is not written yet. |

## 8. Compliance and certification

| # | Question | Answer |
| - | -------- | ------ |
| 8.1 | SOC 2 | **No.** |
| 8.2 | ISO 27001 | **No.** |
| 8.3 | HIPAA, PCI DSS, FedRAMP | **No.** Do not use Hush for regulated data. |
| 8.4 | GDPR | The software keeps data on your computer. A data processing agreement and a lawyer-reviewed privacy policy **do not exist yet**. The privacy and terms pages are drafts. |
| 8.5 | Insurance | **No** cyber insurance. |

## 9. Business continuity

| # | Question | Answer |
| - | -------- | ------ |
| 9.1 | Availability / SLA | **N/A.** Nothing hosted. No SLA is offered. |
| 9.2 | Backups | **N/A** for the vendor. Back up your own data folder. |
| 9.3 | What if the project stops? | The source is Apache 2.0, so you can keep running and changing your copy. |

## 10. AI-specific questions

| # | Question | Answer |
| - | -------- | ------ |
| 10.1 | Which models are used? | Gemini 3.5 Flash-Lite on the Gemini API as the controller (`GEMMA_MODEL`), with Gemma 4 (`GEMMA_FALLBACK_MODEL`, default `gemma-4-26b-a4b-it`) as fallback in CLI runs, the API engine, and the model self-test; optionally an OpenAI model for orchestration. Claude and Gemini Deep Research are driven through their websites in desktop mode. |
| 10.2 | Is there a human in the loop? | **Yes, by design.** The agent must stop and ask for logins, CAPTCHAs, destructive steps and unrecoverable failures. Alerts can reach a phone. This depends on the model following the rule: code enforces the command allowlist and file confinement, not every possible action. |
| 10.3 | Can the agent be stopped? | A stop button, a mouse-corner abort, and the `Ctrl+Alt+K` hotkey. The hotkey and corner abort are **not yet verified on physical hardware**. |
| 10.4 | Prompt injection | **Not solved.** Contained by limiting tools. See [THREAT_MODEL.md](THREAT_MODEL.md) section 5.2. |
| 10.5 | Can the model's work be audited? | Yes: the audit log, reports and the project folder are kept per run. |
| 10.6 | Accuracy and hallucination | The model can be wrong. Read what it builds. Hush offers no guarantee about the quality of generated code. |

## 11. What we cannot answer yet

- Real-world behaviour of the desktop engine on live services.
- An independent review or penetration test of any part of the system.
- Anything about a hosted, multi-user service. It does not exist.

If your review needs a document we do not have, say so through [Support](../site/support.md). We would rather hear it and fix it than guess.
