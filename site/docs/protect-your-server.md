---
title: Protect your server
description: The access token, the host checks and the rate limits, and a checklist for exposing Hush beyond your own computer.
section: Self-hosting
order: 2
---

On your own computer, Hush listens on `127.0.0.1` only and needs no sign-in. The moment it can be reached from somewhere else, it
needs protection, because the server can start runs that spend your API credits and write files.

## What protects the server

**1. Listening address.** The default is `127.0.0.1`. If you set `HUSH_HOST` to anything else, the server **refuses to start**
unless `HUSH_ACCESS_TOKEN` is set. There is no override. That is on purpose.

**2. Access token.** With `HUSH_ACCESS_TOKEN` set (at least 16 characters), the control panel shows a sign-in screen. The token is
compared in constant time. A correct token earns a random session cookie that is `HttpOnly`, `SameSite=Strict`, marked `Secure`
over HTTPS, and expires after 12 hours. Scripts can send `Authorization: Bearer <token>` instead.

**3. Host and origin checks.** A request whose `Host` or `Origin` is not this machine or in `HUSH_ALLOWED_HOSTS` is refused. This
stops a malicious web page in your browser from talking to a local Hush (DNS rebinding and cross-site requests).

**4. Rate limits.** Starting runs, saving keys, refining ideas, model tests, the doctor and the sign-in endpoint have per-client limits. Sign-in
allows 10 attempts per 5 minutes. A limited request gets HTTP 429 with `Retry-After`.

**5. Size limits and strict headers.** API bodies over 512 KB are refused. Responses carry `X-Content-Type-Options`, `X-Frame-Options`,
a content security policy, `Referrer-Policy`, `Permissions-Policy` and cross-origin isolation headers.

**6. No secrets on disk.** API keys live in server memory (or your environment). They are scrubbed from console output, reports,
downloads and logs.

## Checklist before you expose it

- [ ] I set a long random `HUSH_ACCESS_TOKEN` and keep it in a password manager, not in the repository.
- [ ] The server is behind HTTPS (Caddy, nginx, Traefik or a tunnel with TLS).
- [ ] `HUSH_ALLOWED_HOSTS` lists my public name and nothing else.
- [ ] If there is a proxy, I set `HUSH_TRUST_PROXY=1` and the proxy overwrites `X-Forwarded-For`.
- [ ] I use a Gemini key with a **spending limit** or quota that I am comfortable losing.
- [ ] I run the API engine in the container, not the desktop engine on a machine I use for other things.
- [ ] I keep the container updated (`git pull` and rebuild).
- [ ] I know that everyone with the token can use my key to run the model.

## What this does not give you

- **Separate users.** There is one shared token and one shared history. It is for you and people you trust.
- **Audit of who did what.** Runs are not tagged with a person.
- **A hardened sandbox.** See [Self-hosting](/docs/self-hosting/).

If you need those, see the Team plan on the [roadmap](/roadmap/) and tell us what you need.

## Reporting a problem

Found a way around any of this? Please report it privately. See [Security](/security/).
