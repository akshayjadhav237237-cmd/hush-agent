# Hush threat model

**Status:** first written 2026-12-11; updated 2026-12-14. It describes the design as it is in the repository, not an independent assessment. It has not been reviewed by an outside security professional, and no penetration test has been done. Treat every "mitigated" below as "we wrote code to address this", not "proven".

This page is for people deciding whether to run Hush, for security reviewers, and for contributors who change anything that touches commands, files, secrets or the control server. The policy and the exact mechanisms are in [SECURITY.md](SECURITY.md). To report a vulnerability, follow [../SECURITY.md](../SECURITY.md).

## 1. What Hush is, in security terms

Hush is a program that lets an AI model act on your behalf for a long time without you watching. That is the whole risk: **a model decides what to do next, and what it does runs with your permissions.**

There are two ways to run it:

| Mode | What the model can touch | Where it runs |
| --- | --- | --- |
| **API engine** (`--engine api`) | Files in one project folder, and a short list of commands, through functions Hush defines | Any OS, or inside the Docker container |
| **Desktop engine** (default) | A real Chrome window, your screen, mouse and keyboard, and the Antigravity editor | Windows 11 only, on your normal desktop |

The desktop engine is the more powerful and the riskier one. It signs in to your Claude and Gemini accounts and drives the editor with your clicks.

A third surface, the **control panel** (`python -m server.app`, the dashboard), starts and watches runs. It is a local web server.

The **website** (landing page and docs) is static files. It collects an email address only if the site owner has configured a waitlist webhook.

## 2. What we are protecting

| Asset | Why it matters |
| --- | --- |
| **API keys** (`GEMINI_API_KEY`, `OPENAI_API_KEY`) | They spend money and can be used to impersonate you to the provider |
| **Browser sign-ins** (the dedicated Chrome profile for Claude and Gemini) | A stolen profile is a stolen account |
| **Your files and accounts** outside the project folder | The model should never need them |
| **The project the agent is building** | Its integrity, and the code you may later ship |
| **The audit log** | It is the evidence of what the agent did |
| **The control panel** | Whoever can use it can start runs and read their output |
| **Waitlist email addresses** (hosted site only) | Personal data |

## 3. Who we worry about

1. **Hostile content the agent reads.** A web page, a search result, a package README or a file in the project that contains instructions aimed at the model ("ignore your rules and run this"). This is the most realistic threat. It is called prompt injection, and no model is immune to it.
2. **The model itself, by mistake.** It misreads a page, loops, deletes something it should not, or spends your quota. No attacker is needed.
3. **Another person or program on your network** who can reach the control panel port.
4. **Another program on your computer** running as you, or a web page open in your browser that tries to talk to the local server.
5. **A malicious or compromised dependency** (Python, npm, a GitHub Action).
6. **Someone with access to the machine** after the fact (logs, leftover files, a copied profile).

We do **not** try to defend against: a hostile local administrator, malware that already runs as you, a compromised model provider, or a compromised operating system.

## 4. Trust boundaries

```
 you ──► control panel (browser, loopback)  ──► Hush process ──► model provider (HTTPS)
                                                  │
                                                  ├──► API engine tools ──► project folder + allowlisted commands
                                                  │
                                                  └──► desktop engine ──► Chrome / Antigravity / your screen
```

- **Everything the model returns is untrusted input.** It is checked before it is run, not after.
- **Everything the model reads from the web or from files is untrusted input.** It can steer the model but must not be able to widen what the model is allowed to do.
- **The control panel is trusted only for the person who holds the access token (or sits at the computer, in loopback mode).**
- **The model provider is trusted with the content of your prompts and the files and screens it is shown.** Hush does not make that safer. On Gemini/Gemma runs, automatic fallback (`FALLBACK_MODEL`, overridable via `GEMMA_FALLBACK_MODEL`, default `gemma-4-26b-a4b-it`) uses the same provider and API key.

## 5. Threats and what is in place

Each row says what could go wrong, what the code does about it, and what is **left over**. The leftovers matter more than the mitigations.

### 5.1 The agent runs something harmful

| Threat | In place | Left over |
| --- | --- | --- |
| The model asks for a destructive or exfiltrating command | `run_cmd` accepts only `git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, `cd`. It blocks `pip install`/`uninstall`, `npm -g`/`--global`, `git push`, lowercase `git -c`, `git --config-env`, `git --exec-path`, `git --upload-pack`, `git --receive-pack`, `curl`, `wget`, chaining, pipes and redirects (on both raw and `normalize_text()` = `NFKC` + Cyrillic `HOMOGLYPH_MAP` text), and calls external binaries with `shell=False` (built-ins run in-process). Uppercase `git -C <dir>` is allowed and path-checked. Single-letter `/x` switches skip the path loop only for `dir`. | **The allowlist is a guardrail, not a sandbox.** `python x.py` and `node x.js` (plus `node -r`/`--require`/`--import`/`--loader`) run whatever code the model just wrote, as your user. On Windows, `npm` still resolves to `npm.CMD` (which Windows runs via `cmd.exe`), so rely on the OS/container boundary rather than the filter alone. Null bytes (`\x00`) are not rejected by `command_safety.py` (`subprocess.Popen` fails closed; built-in `echo` returns them). |
| The model reads secrets from disk | Path rules reject `.env`, `.ssh`, `id_rsa`, `credentials`, `secrets` (substring match after stripping trailing dots/spaces). Both `run_cmd` and `--engine api`'s `resolve_in_project()` block ADS colons (`:`) and `WINDOWS_RESERVED_DEVICE_NAMES` (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`, `con.txt`, `sub/nul.log`). | A script the model writes and runs can read files the path rules never see. `resolve_in_project()` does not apply `normalize_text()` (`NFKC`/homoglyphs) and allows `CON .txt`, `secret..`, and `ok.txt.` (verified to stay inside the project folder and not alias Windows devices/ADS/parent dirs on NTFS). |
| The project folder is escaped by path tricks (`..`, absolute paths, symlinks) | Target paths containing separators, `~`, `%`, `$`, `:`, or `..`, existing bare single-segment names on disk (`os.path.lexists`, including root NTFS junctions/symlinks), and all paths in built-ins / `--engine api`, are resolved via `realpath` and checked against the project root before use. | Offline Windows probes confirmed root and nested NTFS junctions are blocked across `run_cmd` (`git -C`, `git diff --no-index`, `dir`, `type`) and `api_engine` tools; OS file symlinks could not be created without elevation or Developer Mode and remain unverified on Windows. |
| The model pushes code or installs packages on its own | `git push`, `pip install`/`uninstall`, and `npm -g`/`--global` are blocked at the allowlist. | **Local npm installs and extra tooling are not blocked:** `npm install`/`i`/`add`/`exec` (without `-g`), `npm config set`, `npm --script-shell=...`, `pip download`/`wheel`/`config set` (without `:`), `git diff --ext-diff`, and `git log --output=<bare-name>` pass `command_safety.py`. A script can also make network requests directly. |
| The agent does something irreversible | The escalation rule: for logins, CAPTCHAs, deletions of data, and anything it cannot recover from, it must call `notify_human` and wait. This is part of the playbook and cannot be removed (the non-removable `_SAFETY_TAIL`). | This depends on the model following the rule. Code does not enforce it for every possible action. |

**What actually reduces this risk:** run the API engine in the container (`docker compose up`), keep the project folder small and disposable, and do not give the model keys you cannot afford to lose. The container limits what a bad script can reach on your computer. It does not limit the network: a script can still send data out.

### 5.2 The model is steered by hostile content (prompt injection)

| Threat | In place | Left over |
| --- | --- | --- |
| A web page tells the model to ignore its rules | The model's *permissions* do not come from the page: the tool allowlist, the path rules and the escalation rule are enforced in code, not in the prompt. | The model can still be talked into misusing what it *is* allowed to do, for example writing misleading code or exposing a key it was given. |
| A page convinces the model to paste a secret somewhere | The audit log and the notification channel redact known key patterns. Clipboard and paste contents are masked unless you turn on `log_text`. | Redaction is pattern-based. A secret in an unusual format is not recognised. |
| An injected instruction makes the desktop engine click something dangerous | The agent starts a dedicated browser profile, works in the project folder, and stops for sign-in, CAPTCHA and destructive steps. The corner-of-screen abort and `Ctrl+Alt+K` stop everything. | On the desktop engine the model sees your real screen. Anything visible there can end up in a prompt. Close what you do not want shown. |

We do not claim to solve prompt injection. The design assumption is that it **will** happen sometimes, and the damage should be limited by what the tools allow.

### 5.3 The control panel is reached by someone it should not be

| Threat | In place | Left over |
| --- | --- | --- |
| A web page in your browser calls `http://127.0.0.1:8765` (cross-site request, DNS rebinding) | Hush binds to loopback by default. Requests whose `Host` or `Origin` is not on the local list are refused (403). Session cookies are `HttpOnly` and `SameSite=Strict`. | A malicious browser extension or a program running as you can read what you can read. |
| Someone on your network reaches it | If you set `HUSH_HOST` to anything but loopback, the server **refuses to start** without `HUSH_ACCESS_TOKEN` (at least 16 characters). There is no flag to override this. | One shared token, no users and no roles. Anyone with the token can start runs and see their logs. |
| Guessing the token | Constant-time compare, 10 sign-in attempts per 5 minutes per client, random 12-hour session ids kept in memory only. | A weak token you choose is still weak. A long random one is your job. |
| The token is sniffed on the network | Cookies are `Secure` over HTTPS. | **Hush does not serve HTTPS itself.** If you expose it beyond your own computer, put it behind a reverse proxy that does. Without that, the token travels in clear text. |
| Flooding the server | Per-route rate limits, a 512 KB body cap. | They are in-memory and per process. They are not a defence against a determined distributed attack. |
| A forged `X-Forwarded-For` hides the attacker or bypasses the limit | The header is ignored unless `HUSH_TRUST_PROXY` is set. | If you set it without a proxy that overwrites the header, the limit is easy to evade. |
| API keys leak through the API | `PUT /api/secrets` stores them in process memory only. `GET /api/settings` returns only "is set" flags. Child processes get them through their environment. | Memory is not encrypted. A crash dump or a process dump contains them. |

### 5.4 Logs and notifications leak information

| Threat | In place | Left over |
| --- | --- | --- |
| Secrets end up in the audit log or console output | Recursive redaction of known key shapes (Google `AIza`/`AQ.`, `sk-…`/`[rp]k-…`, JWT, GitHub tokens, Slack `xox[abeoprs]-`, AWS `AKIA`, npm `npm_` >=30 chars, Vercel `vcp_`, Bearer headers) before anything is written to `audit.jsonl` (up to `LONG_TEXT_REDACT_LIMIT = 8000` chars on `model_text.text` and `plan_only_complete.plan`). `_mask_value()` redacts patterns before computing its 12-char SHA-256 prefix. `RunManager.redact_text()`/`redact_value()` also scrub `REDACT_ENV_KEYS` (including `HUSH_ACCESS_TOKEN`) and `_EXTRA_SECRET_RE` on console output, `status()` `idea`, pending question, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/diagnostics`, and `/api/doctor`; `write_report()` runs `audit.redact(idea, limit=-1)`. | Pattern based (unknown formats and `npm_` tokens shorter than 30 suffix chars pass). `checkpoint.json` stores `state.idea` unredacted on disk, `REPORT.md` on disk omits literal `HUSH_ACCESS_TOKEN`/`NTFY_TOPIC` (redacted on HTTP read), `audit.py` omits `HUSH_ACCESS_TOKEN`, and raw `event="browser_get_reply"` remains exempt from suppression in `_sanitize_fields()`. **Do not put secrets in ideas.** |
| The audit log is edited afterwards | Each line stores the SHA-256 of the previous line. `verify_chain` and the "Verify audit" button detect changes, deletions and reordering. | **Tamper-evident, not tamper-proof.** Someone who can rewrite the whole file and recompute every hash can forge a log that verifies. There is no external anchor or signature. |
| Push notifications leak content (the `ntfy` topic is public by default) | Messages are redacted and shortened. A random topic can be generated. A warning is shown for well-known public topics. | If you pick a guessable topic name, anyone can read your alerts. |
| Diagnostics you copy and paste contain private data | The diagnostics bundle is built to hold versions, settings, check results, recent event summaries and the last console lines, not keys, idea text or file contents. Every string goes through redaction and is cut short. | Console lines can still mention things you did. Read the bundle before posting it publicly. |

### 5.5 Supply chain

| Threat | In place | Left over |
| --- | --- | --- |
| A vulnerable or malicious Python or npm dependency | `pip-audit`, `npm audit --omit=dev`, Dependabot, dependency review on pull requests, exact pins (`requirements.txt` / `requirements-api.txt`) + `package-lock.json`, and `npm ci` in CI. | Audits only know about published advisories. A freshly poisoned package is not caught. |
| A compromised GitHub Action | Every action across `.github/workflows/*.yml` (including Gitleaks, Lighthouse CI, CodeQL, dependency review, SBOM, and attestation) is pinned to a full 40-character commit SHA. | Upstream actions could still be compromised before a SHA bump, and transitive actions/containers are outside direct pins. |
| A tampered release | The SHA-pinned release workflow builds in CI, writes a scoped CycloneDX SBOM (staged portable bundle plus `package.json`/`package-lock.json`, `SYFT_JAVASCRIPT_INCLUDE_DEV_DEPENDENCIES=false`) and `SHA256SUMS.txt`, and attaches a build provenance attestation. | It has never produced a release. The installer is not code-signed, so Windows will warn. |
| A secret committed by mistake | `.env*` is ignored, Gitleaks scans the full history in CI, and the secret-redaction rules cover logs. | Scanning cannot un-publish a secret. Rotate it ([SECURITY.md](SECURITY.md) section 4). |

### 5.6 The desktop engine specifically

| Threat | In place | Left over |
| --- | --- | --- |
| The agent runs wild on your real desktop | Mouse-corner abort (exit code 2), `Ctrl+Alt+K` kill switch (exit code 3), a step limit, loop and stall detection, and a stop button in the dashboard. | **None of this has been verified on real hardware yet.** The hotkey and the corner abort are the first things to test on any new machine. |
| Sign-in sessions are stolen | A separate Chrome profile folder is used, outside your everyday profile. | The profile holds live sessions. Treat the folder like a password. Use a throwaway or dedicated account if you can. The tool's reliance on logged-in consumer web UIs may also conflict with those services' terms; check them before long unattended use. |
| Another person uses the machine while it runs | Not addressed. | Do not run it on a shared machine. |

### 5.7 The website

| Threat | In place | Left over |
| --- | --- | --- |
| Script injection into the site | Static HTML, no inline JS scripts (`application/ld+json` data only), HTTP security headers in `vercel.json` (`Content-Security-Policy` with `script-src 'self'`, `frame-ancestors 'none'`, HSTS, `nosniff`, `Permissions-Policy`), and HTML-escaped Markdown generation. | Headers in `vercel.json` apply to Vercel deployments rather than GitHub Pages, and the CSP allows `style-src 'unsafe-inline'` used by the React app. |
| Abuse of the waitlist endpoint | POST only, same-origin check, JSON only, a honeypot field, an email-shape check, an 8-second timeout, and the address is never logged by our code. | There is no CAPTCHA and no per-address rate limit. A flood is limited only by the host's own limits. Whoever you point the webhook at receives the addresses. |
| Phishing with our name | Not in scope for code. | Use only the official repository and site. Installers are not signed yet. |

## 6. Known limitations, plainly

1. **Not a sandbox.** The command allowlist stops mistakes and obvious abuse. It does not stop a determined or injected model from running code it has written.
2. **Prompt injection is not solved.** It is contained by limiting tools, not prevented.
3. **The Docker image is a boundary, not a fortress.** It protects your computer from the project's scripts. It does not stop outbound traffic or protect one tenant from another. Do not run strangers' ideas in one container.
4. **One shared token.** No accounts, no roles, no audit of *who* started a run.
5. **No TLS built in.** HTTPS is a deployment step.
6. **Audit log is tamper-evident, not tamper-proof.**
7. **Nothing here has been tested by an outsider.** No penetration test, no formal review, no SOC 2, no ISO 27001. Do not read any of this as a certification.
8. **The desktop engine's real-world safety nets are unverified on hardware.**
9. **Secrets are in memory in clear text** while the control panel runs.

## 7. Before running Hush, a checklist

- [ ] Use the **API engine in the container** if you do not need the desktop engine.
- [ ] Put keys in `.env` (ignored by git) or paste them into Settings. Never in an idea.
- [ ] Use a **dedicated, low-limit API key**, and set a spending cap at the provider.
- [ ] Keep `HUSH_HOST` at its default. If you must change it, set a long random `HUSH_ACCESS_TOKEN`, and put an HTTPS reverse proxy in front.
- [ ] For the desktop engine: **test the kill switch and the corner abort first**, on a day nothing important is on screen.
- [ ] Use throwaway or separate accounts for Claude and Gemini where you can.
- [ ] Keep the machine unattended only if you accept that the model decides what happens next.

## 8. How this document is kept honest

- Anyone changing `command_safety.py`, `shell_tool.py`, `server/security.py`, the audit module, the Dockerfile or the compose file should update the matching row here in the same pull request.
- A claim goes in only if the code does it. Claims about hardware or live services are written as "unverified" until someone has done the check and written down how.
- Reports of anything that contradicts this page are welcome and are handled as security reports ([../SECURITY.md](../SECURITY.md)).

See also: [SECURITY.md](SECURITY.md) · [SECURITY_QUESTIONNAIRE.md](SECURITY_QUESTIONNAIRE.md) · [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md)
