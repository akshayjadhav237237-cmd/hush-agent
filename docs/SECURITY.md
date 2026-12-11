# Hush Security Policy and Operational Hygiene

**Document Version:** 1.2.0  
**Repository:** `hush-agent`  
**Classification:** Public Security Specification  
**Last Updated:** 2026-12-11  
**Related:** [Threat model](THREAT_MODEL.md) · [Security questionnaire answers](SECURITY_QUESTIONNAIRE.md) · [Reporting a vulnerability](../SECURITY.md)  

---

## 1. Executive Summary & Security Philosophy

Hush is designed around the principles of **least privilege**, **defense-in-depth**, and **fail-closed operational safety**. Because autonomous agents interact directly with language models, local shell commands, desktop environments, and external web resources, robust security cannot rely on model self-restraint alone. Security boundaries must be enforced deterministically through code, environment isolation, tamper-evident logging, and human-in-the-loop escalation gates.

---

## 2. Credential & Secret Management

### 2.1 Environment Variables Only
- **Zero Secrets in Code or Logs:** API keys, access tokens, service credentials, and OIDC tokens must never be hardcoded in application source code, configuration files, prompt templates, unit tests, or documentation.
- **Runtime Injection:** All credentials and runtime configuration (including `GEMINI_API_KEY`, `OPENAI_API_KEY`, `NTFY_TOPIC`, and optional deployment tokens such as `VERCEL_OIDC_TOKEN`) are passed exclusively through process environment variables at runtime (or held strictly in memory by the local control server via `/api/secrets`).
- **Memory-Only Processing:** Model clients and network drivers load keys into memory on startup and do not persist them into workspace files, checkpoints, or serialized output artifacts.

### 2.2 Working Tree and Disk Hygiene
- **Strict Exclusion via Git and Deployment Ignore Rules:**
  Local configuration files containing secrets (`.env`, `.env.*`, `.env.local`) are strictly excluded from version control and deployment uploads via `.gitignore` and `.vercelignore`.
- **No Disk Storage of Ephemeral Tokens:**
  Active deployment tokens or temporary CI/CD credentials must never be written to plaintext files on local disk. If generated during automated workflows, they must be stored in secure operating system credential stores or ephemeral in-memory environment variables.

---

## 3. Tamper-Evident Audit Logging & Secret Redaction

### 3.1 What the Audit Log Holds
Every orchestrator session generates an append-only audit trail at `agent/runs/<run_id>/audit.jsonl`. This log captures all operational events required to reconstruct the execution lifecycle:

- `run_start`: Initial session configuration, run ID, and timestamp.
- `model_text`: Model reasoning and generated action plans (redacted).
- `tool_call`: Dispatched tool invocations, names, and parameters.
- `tool_result`: Output returned by local tools, command executions, and drivers.
- `screenshot`: Perceptual verification captures and perceptual hash records.
- `gate`: Human verification gate interventions and prompt-response records.
- `limit`: Rate-limiting and token quota cooldown events.
- `switch`: Multi-account browser profile switching events.
- `checkpoint`: Periodic state persistence for execution resume.
- `retry`: Automated retry attempts on transient model failures.
- `kill` / `failsafe_abort`: Operator emergency interrupt events.
- `resumed`: Session resume from saved checkpoint.
- `finish`: Successful task completion assertion.
- `max_steps`: Guardrail termination when exceeding configured step budget.

### 3.2 Cryptographic Hash Chaining
To guarantee tamper detection, audit logs employ cryptographic SHA-256 hash chaining:
- Every record entry includes a `prev` field containing the SHA-256 hexadecimal digest of the preceding line.
- The initial entry begins with a 64-character seed string of zeros (`0` * 64).
- Any alteration, deletion, insertion, or reordering of records invalidates subsequent hashes in the chain, detectable instantly via `agent.core.audit.verify_chain(path)`.

### 3.3 Automated Secret Redaction and Suppression
Before writing any event to disk, the audit subsystem passes all fields through recursive redaction (`agent.core.audit.redact`):
- **Pattern-Based Masking:** Strings are scanned against `SECRET_PATTERNS` regular expressions in `agent/core/audit.py`:
  - Google API Keys (`AIza[0-9A-Za-z_-]{20,}`) and Gemini `AQ.` Tokens (`AQ\.[A-Za-z0-9_-]{20,}`)
  - `sk-proj-` / `sk[-_]` / `[rp]k[-_](live|test)` Keys (`sk[-_](?:proj|ant|svcacct|admin|live|test)[-_][A-Za-z0-9_-]{8,}`, `sk[-_][A-Za-z0-9_-]{16,}`, `[rp]k[-_](?:live|test)[-_][A-Za-z0-9_-]{16,}`)
  - JSON Web Tokens (`eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+=*`)
  - GitHub Personal Access Tokens (`gh[pousr]_[A-Za-z0-9_-]{20,}`, `github_pat_[A-Za-z0-9_-]{20,}`)
  - HTTP Authorization Bearer Tokens (`Bearer[ \t]+[A-Za-z0-9_.\-~+/=]+` and lowercase `bearer[ \t]+[A-Za-z0-9_.\-~+/=]{20,}`)
  Matched patterns are replaced with `[REDACTED]` and truncated to `DEFAULT_REDACT_LIMIT` (200) characters without false-positives on normal words such as `"task"`. `Notifier.push()` (`agent/core/notify.py:67`) also runs `redact(message, limit=200)` before posting to `ntfy.sh`, warns on well-known public topics (`DEFAULT_PUBLIC_TOPICS`), and supports `auth_token` (`Authorization: Bearer ...`) and `generate_random_topic()`.
- **HTTP & Console Surface Redaction (`agent/server/runner.py`):** `runner.redact_text()` scrubs active in-memory/environment `SECRET_KEYS` (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `NTFY_TOPIC`) plus `redact(..., limit=-1)` and `_EXTRA_SECRET_RE` from subprocess console lines (`_reader`), `status()`/`list_runs()` `idea`, `_pending_question()`, and `POST /api/doctor` HTTP outputs. Note that direct stdout `print()` in `Notifier.ask_human()` (`agent/core/notify.py:95`) emits raw text when run outside `runner.py`.
- **Sensitive Tool Suppression:** Tools handling user input or clipboard state (`paste_text`, `read_clipboard`, `paste_artifact`) have their payloads masked when `log_text=False`. Instead of plaintext, the audit log records the character length and SHA-256 digest prefix (`_mask_value`), ensuring sensitive credentials copied to the system clipboard never leak into log files.

---

## 4. Incident Response: Leaked Credential Remediation & Rotation

If an API key, deployment token, or credential is suspected of being exposed or committed:

### Step 1: Immediate Provider Revocation
Revoke the credential immediately at the source identity provider:
- **Vercel OIDC / Deployment Tokens:** Revoke via Vercel Dashboard -> Project Settings -> Security / Access Tokens.
- **Google Cloud / AI Studio:** Delete the compromised key in Google Cloud Console Credentials or Google AI Studio API Key Manager.
- **OpenAI (or exposed `sk-...` Keys):** Revoke the affected key in the OpenAI Platform API Keys dashboard (or the issuing provider console).
- **GitHub Tokens:** Revoke under GitHub Settings -> Developer Settings -> Personal Access Tokens.

### Step 2: Verification of Invalidation
Test the revoked token using a command-line request (e.g. `curl -I -H "Authorization: Bearer <TOKEN>" ...`) to confirm the provider returns `401 Unauthorized` or `403 Forbidden`.

### Step 3: Local Disk Clean-up
Delete any untracked credential files on disk (e.g., `.env.local` or `.env` files). Never leave inactive or compromised keys on filesystem storage.

### Step 4: Repository and Git Assessment
Inspect git status and local history. If the token was never committed to git (e.g. uncommitted file on disk), deleting the file and verifying `.gitignore` prevents future exposure. If a credential was ever committed into public or shared git history:
- Consider the credential permanently compromised.
- Do not rely on git revert or squash alone; proceed with immediate token revocation.

### Step 5: Secure Rotation & Re-provisioning
1. Generate a new secret key with the narrowest scope and shortest expiration necessary.
2. Inject the new key via the hosting provider's secure secret manager (e.g., Vercel Project Environment Variables, GitHub Actions Secrets) or developer terminal session environment.
3. Ensure no developer writes the new key into tracked repository files.

### Step 6: Post-Mortem and Preventative Audit
1. Audit `.gitignore` and `.vercelignore` to ensure patterns like `.env*` and `.env.local` are present.
2. Confirm pre-commit hooks or automated secret scanning tools detect sensitive patterns before commit.
3. Document incident timelines, affected systems, and verification evidence.

---

## 5. Security Boundaries & Operational Limitations

### 5.1 Command Allowlist vs. OS Sandbox
The orchestrator incorporates a command inspection boundary (`agent/core/command_safety.py`):
- **Permitted Command Binaries:** Only commands in `ALLOWED_COMMANDS` (`git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, `cd`) may be invoked.
- **Blocked Substrings & Operators:** Chaining operators (`&&`, `||`, `;`, `|`), redirection (`>`, `<`), dangerous flags (`git -c`, `git push`, `pip install`), and destructive commands (`rm -rf`, `format`, `reg delete`) are blocked.
- **Sensitive Path Protection:** Access to restricted file patterns (`.env`, `.ssh`, `id_rsa`, `credentials`, `secrets`) is rejected.

> [!WARNING]
> **Operational Sanity Boundary vs. Sandboxing:**  
> The command allowlist is an *operational sanity boundary*, not an operating system virtualization sandbox. Commands executed via `python script.py` or `node script.js` run under the privileges of the executing host user. For multi-tenant or untrusted script execution, the agent must run inside an isolated Docker container, Windows Sandbox, or AppContainer with strict network egress filtering and filesystem virtualization.

### 5.2 Human Escalation Protocol (`notify_human`)
Certain operations exceed autonomous authority and mandate human approval:
- **Authentication & CAPTCHAs:** The agent must never attempt to bypass MFA or CAPTCHA challenges; it must pause and invoke `notify_human`.
- **Destructive File or Database Operations:** Dropping databases, deleting directories, or executing irreversible commands requires explicit operator consent.
- **Policy Violations & Unrecoverable Tool Failures:** When external conditions or non-retryable errors arise, execution halts and alerts the human operator via interactive console prompt or ntfy notification channel.

### 5.3 Emergency Failsafe & Kill Switch
Operators maintain continuous physical control over agent execution:
- **Mouse Corner Failsafe:** Moving the mouse pointer to `(0, 0)` immediately triggers `pyautogui.FailSafeException`, terminating execution with `EXIT_FAILSAFE` (`2`).
- **Global Hotkey Interrupt:** Pressing `Ctrl+Alt+K` sets the kill switch flag across all threads, terminating execution with `EXIT_KILL` (`3`).

---

## 6. Local Control Panel Server (`agent/server/`) Security

The local web control panel server (`python -m server.app`) enforces strict localhost isolation:

- **Loopback by Default, Token Required Otherwise (`agent/server/app.py`, `agent/server/security.py`):** Uvicorn binds to `127.0.0.1` (default port `8765`, overridable via `HUSH_PORT`). Setting `HUSH_HOST` to any other address makes `main()` refuse to start unless `HUSH_ACCESS_TOKEN` is set (exit code `2`); there is no override. The `local_only` HTTP middleware rejects any request whose `Host` or `Origin` hostname is not in `{"127.0.0.1", "localhost", "::1"}` plus the names in `HUSH_ALLOWED_HOSTS`, with HTTP `403`, mitigating DNS-rebinding and cross-site request forgery (CSRF).
- **Access Token and Sessions (`AccessGate`):** `HUSH_ACCESS_TOKEN` must be at least 16 characters. It is compared in constant time (`hmac.compare_digest`). A correct token earns a random session id held in server memory for 12 hours and sent as an `HttpOnly`, `SameSite=Strict` cookie (`Secure` when the request is HTTPS, or when `HUSH_TRUST_PROXY` is on and `X-Forwarded-Proto` says so). Scripts may send `Authorization: Bearer <token>`. Every `/api/` path except `/api/auth/*` and `/api/version` needs a session or bearer token. There is one shared token: no users, roles or per-user history.
- **Rate Limits and Size Limits (`RateLimiter`, `access_control` middleware):** sign-in (10 per 5 minutes), starting runs, saving keys, refining ideas, model tests, the doctor, update checks and other state-changing calls are limited per client, with HTTP `429` and `Retry-After`. Client identity is the socket address unless `HUSH_TRUST_PROXY` is set, in which case the first `X-Forwarded-For` entry is believed. Request bodies over 512 KB are refused with `413`. `HUSH_RATE_LIMIT=off` turns limits off (tests only).
- **Response Headers and Caching:** every response carries `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive `Content-Security-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy` and `Permissions-Policy`. `/api/` responses are `no-store`. FastAPI's own `/docs`, `/redoc` and `/openapi.json` are disabled.
- **Memory-Only Secret Handling:** Secrets submitted via `PUT /api/secrets` (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `NTFY_TOPIC`) are stored only in `RunManager.secrets` in process memory and forwarded into the child subprocess environment; `/api/settings` returns only boolean presence flags, never key values, and never writes secrets to disk.
- **Input & Path Validation (`agent/server/runner.py`):** `validate_settings()` and `clean_settings()` whitelist allowed fields (`provider`, `model` regex, bounded `max_steps` in `MIN_STEPS_LIMIT = 5` to `MAX_STEPS_LIMIT = 200` exposed via `GET /api/settings` and read dynamically by `src/app/SettingsView.tsx`, boolean mode flags, truncated `demo_answer`). `RUN_ID_RE` (`^[0-9]{8}-[0-9]{6}$`) rejects path traversal on `/api/runs/{run_id}/events` and `/api/runs/{run_id}/verify`, and `runner.redact_text()` scrubs active secrets and token patterns from console, status/`idea`, question, and `/api/doctor` HTTP responses.
- **Non-Removable Pipeline Safety Rules (`agent/core/pipeline.py`):** Custom pipelines editable in the UI (`agent/config/pipeline.json`, where `deep_research` precedes `build_spec`) are validated by `validate_pipeline()`, which raises `PipelineValidationError` (HTTP `422`) if an enabled stage reads an artifact not produced by an earlier enabled stage; `build_playbook()` always appends `_SAFETY_TAIL` verbatim so escalation and kill-switch directives cannot be removed.
- **Simulated Hosted/In-Browser Demo:** When `app.html` is served statically (for example on GitHub Pages) or launched with `?demo=1`, `src/app/main.tsx` installs `src/app/mock.ts`, which simulates API responses in the browser without starting `agent/server` or executing any commands.

---

## 9. Command Execution Model

- **No shell.** `run_cmd` never invokes a shell (`shell=False` everywhere). A command is checked against the allowlist, split into arguments and executed directly. Shell features such as chaining, redirection and expansion do not exist, so they cannot be injected.
- **Built-ins run in-process.** `dir`, `type`, `echo`, `mkdir` and `cd` are implemented natively and every path is resolved and confined to the project folder.
- **Control server.** The dashboard server binds to `127.0.0.1` unless `HUSH_HOST` says otherwise (which requires an access token), rejects foreign `Host` and `Origin` headers, sets `nosniff`, `X-Frame-Options: DENY`, `no-referrer` and a restrictive Content-Security-Policy, rate limits and bounds request sizes, and keeps API keys in memory only (never on disk, never returned by the API). The run id used to read logs is validated against a strict pattern.
- **Continuous checks.** CI runs ruff, mypy, bandit (medium and above), pip-audit, npm audit, the unit tests with a coverage floor, a type check and build of the web UI, CodeQL, secret scanning of the full history, and dependency review on pull requests. Dependabot proposes updates. Lighthouse runs on the website (see [PERFORMANCE.md](PERFORMANCE.md)).
- **Container.** The `Dockerfile` runs Hush as an unprivileged user (uid 10001), and `docker-compose.yml` adds a read-only root filesystem, a `tmpfs` for `/tmp`, all Linux capabilities dropped, `no-new-privileges`, and a port published on `127.0.0.1` only. It adds an operating-system boundary around the API engine's commands. It is **not** a hardened multi-tenant sandbox, and the container still has outbound network access. See [THREAT_MODEL.md](THREAT_MODEL.md).
- **Release.** The release workflow builds in CI and publishes a software bill of materials, checksums and a build provenance attestation. It has not produced a release yet, and the installer is not code-signed.
- **Known limits.** The allowlist is a guardrail, not an OS sandbox: permitted interpreters (`python`, `node`, `npm`) run user-level code inside the project folder. Real-desktop behaviour (kill hotkey, mouse-corner abort, browser and IDE automation) still needs verification on physical hardware.
