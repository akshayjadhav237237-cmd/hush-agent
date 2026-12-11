# Hosted runner: design notes

**Status: a design. None of this is built.** Written 2026-12-11 so that the cost, the risks and the order of work are on paper before anyone writes code. It exists to be argued with.

The question it answers: *if people ask for it, what would it take to run Hush for them on our servers, safely?* The answer is "more than it looks like", mostly because we would be running **other people's AI-generated code**.

## 1. Why consider it at all

- The Team plan idea (shared pipelines, approvals, audit export, limits, single sign-on) is much easier to use and to sell if people do not have to run a server themselves.
- The API engine already works without a desktop, so it is the only engine that could run in a hosted setting. The desktop engine drives real websites with someone's personal accounts and **must never be hosted**.
- It is also the most expensive thing on the roadmap to get wrong. So we build it only if real buyers ask for it ([ROADMAP.md](ROADMAP.md), [METRICS.md](METRICS.md)).

## 2. What changes when it is not on your computer

| Today (local) | Hosted |
| ------------- | ------ |
| One user, who owns the machine | Many people, who do not trust each other |
| The model's code runs as you | The model's code runs as **our** infrastructure, for strangers |
| Secrets live in your memory or `.env` | Customers' keys must be stored by us, or passed per job |
| Loopback or one shared token | Real accounts, sessions, roles, single sign-on |
| The audit log is a file on your disk | The audit log is evidence **we** keep for them |
| The container is a convenience | Isolation is a security boundary and a legal one |

## 3. Shape of the system

```
                      ┌────────────────────────────────────────────┐
  browser / API  ───► │  Edge: TLS, WAF, rate limits               │
                      └───────────────┬────────────────────────────┘
                                      ▼
                      ┌────────────────────────────────────────────┐
                      │  Control plane (the existing FastAPI app,  │
                      │  made multi-tenant): accounts, projects,   │
                      │  pipelines, approvals, usage limits        │
                      └───────┬──────────────────────┬─────────────┘
                              │ jobs                 │ events
                              ▼                      ▼
                  ┌─────────────────────┐   ┌──────────────────────┐
                  │  Job queue          │   │  Audit service       │
                  └─────────┬───────────┘   │  append-only, signed │
                            ▼               │  and anchored        │
        ┌───────────────────────────────┐   └──────────────────────┘
        │  Runner pool: one sandbox per │            ▲
        │  job (microVM or gVisor),     │────────────┘
        │  no shared disk, egress via   │
        │  a filtering proxy            │───► model provider (HTTPS only)
        └──────────────┬────────────────┘
                       ▼
             ┌──────────────────────┐
             │  Artifact store      │  project files, reports,
             │  (per-tenant prefix) │  encrypted at rest
             └──────────────────────┘
```

### Pieces

1. **Edge.** TLS, a web application firewall, rate limits, and the same security headers the site already uses.
2. **Control plane.** The existing server, extended: real accounts and sessions, an organisation and project model, roles (owner, admin, member, viewer), a database instead of files for runs and settings, usage limits, and an approval queue. Roughly the Team features.
3. **Job queue.** Each run becomes a job with a time limit, a step limit and a spending limit set by the account.
4. **Runner.** One short-lived sandbox per job. The API engine runs inside it. When the job ends the sandbox is destroyed, and nothing carries over.
5. **Audit service.** Receives every event, keeps it append-only, signs batches, and anchors a digest outside our own database (see section 6).
6. **Artifact store.** Project files and reports, one prefix per tenant, encrypted at rest, with signed short-lived download links.

## 4. The runner is the hard part

An agent that writes and runs code is, from a security view, a **remote code execution service by design**. The command allowlist in the local product is a guardrail, not a boundary, and says so ([THREAT_MODEL.md](THREAT_MODEL.md)). For strangers' jobs we would need real isolation:

| Control | Why |
| ------- | --- |
| **MicroVM or user-space-kernel sandbox** (Firecracker-class, or gVisor) rather than a plain container | A shared kernel is a shared fate. A container escape would reach other customers |
| **No shared writable disk** between jobs; ephemeral root | Nothing survives to leak into the next job |
| **Egress through a filtering proxy** that allows only the model provider and an explicit package mirror | Without it, a script can send data anywhere, which is today's open gap |
| **No cloud metadata access**, no internal network access | A classic route from a sandbox into the platform |
| **CPU, memory, disk, process and time limits** | Stops mining, fork bombs and runaway cost |
| **Non-root user, dropped capabilities, seccomp profile, read-only system paths** | Same hardening the local compose file starts to apply |
| **Per-job credentials with the narrowest scope and the shortest life** | A job never holds more than it needs |

We would expect to **buy** most of this (a managed sandbox or microVM service) rather than build it. Building it ourselves is a company-sized project.

## 5. Customer secrets

Two options, not decided:

- **Bring your own key, passed per job.** The key lives in the sandbox's memory for the length of one job and is never stored by us. Simplest and safest. The customer manages the key's limits at the provider.
- **Stored key.** Encrypted with a key management service, decrypted only inside the job, access logged. More convenient and a much bigger responsibility.

Start with the first. Do **not** resell model usage in the first version. That would add billing, abuse and cost risk before we know if anyone wants the product.

## 6. Audit that holds up

The local log is tamper-evident but the person who owns the machine can rewrite all of it. A hosted log can do better:

- The audit service is separate from the runner and from the control plane. A sandbox can send events but cannot change or delete them.
- Each batch is hashed into the chain and **signed**. A digest of the chain is **anchored** somewhere we cannot quietly rewrite (a transparency log, a write-once bucket with object lock, or a customer-held record).
- Customers can export the log and a verification script. A buyer's auditor can check it without trusting us.

This is the feature most likely to justify the Team plan, so it is worth designing carefully.

## 7. Identity, tenancy and limits

- **Accounts:** email sign-in with a second factor to start. SSO through standard protocols (OIDC, SAML) for the Team plan.
- **Isolation of data:** every query carries a tenant id. Tests that try cross-tenant reads are part of the first version, not an afterthought.
- **Limits:** per account, per project and per job (time, steps, tokens, money). Hitting a limit pauses the run and asks.
- **Approvals:** a Team feature: an action in a configured list waits for a named approver. The local product's "Hush needs you" is the seed.

## 8. What would have to be true first

1. At least five buyer conversations produce a named need for hosting. The [metrics page](METRICS.md) says what counts.
2. The API engine is verified on real runs, with a known success rate.
3. We know what a run costs us in compute, storage and support, with real numbers.
4. We have a legal entity, a lawyer-reviewed privacy policy and terms, and a data processing agreement. See [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md).
5. An outside security review of the runner design, before any customer's code runs on it.

## 9. Order of work (if the answer is yes)

| Phase | What | Not included |
| ----- | ---- | ------------ |
| **A. Single-tenant pilot** | One deployment per design partner, on a cloud account **they** own or that we dedicate to them, with the compose setup as a base plus a reverse proxy and SSO | Multi-tenancy, self-service sign-up, billing |
| **B. Hardened runner** | Move jobs into a managed sandbox with filtered egress. Audit service with signing and anchoring | Public sign-up |
| **C. Multi-tenant beta** | Accounts, organisations, roles, limits, approvals, billing | Reselling model usage |
| **D. General availability** | Support, an uptime target, incident process, a published security report | |

Phase A is a service engagement with a few teams, and it teaches more than any amount of design. Do it before B.

## 10. Costs to understand (no numbers yet)

Compute for sandboxes, model usage if we ever resell it, storage and egress, an audit store, monitoring and on-call time, a security review, insurance, legal, support time. We have no measurements, so this page contains no prices and the pricing page has none either.

## 11. Open questions

- Do buyers want hosted at all, or do they prefer to run the container in their own cloud? (The second is far cheaper for us. Ask.)
- Is the audit log the real selling point? Test that before building the anchoring.
- Which regions and which data rules do early customers need?
- Which sandbox provider, and what does it cost at a realistic load?
- Does a hosted API engine need other models than Gemini to be worth paying for?
