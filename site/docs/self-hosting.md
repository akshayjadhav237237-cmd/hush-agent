---
title: Self-hosting with Docker
description: Run the control panel and the API engine in a container on a server or a spare computer, with sign-in and a data volume.
section: Self-hosting
order: 1
---

The Docker image runs the **control panel and the API engine**. It does not include the desktop engine, because that needs a
Windows desktop. Use it to keep Hush running on a server, a home lab machine, or a small cloud VM.

> [!NOTE]
> The image has been written but not yet built and tested by anyone outside the development team. Treat it as a good starting
> point and [tell us](/support/) what you find.

## What you need

- Docker with Compose v2
- A Gemini API key
- A long random access token (the server refuses to start in a container without one)

## Quick start

```bash
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent
cp .env.example .env
```

Edit `.env`:

```bash
HUSH_ACCESS_TOKEN=paste-a-long-random-value-here
GEMINI_API_KEY=your-key            # or leave empty and paste it in Settings later
```

Make a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

```bash
docker compose up --build
```

Open <http://localhost:8765/>, enter the access token once, and use **API only** mode.

## What the compose file does

- Publishes the port on `127.0.0.1` only, so only that computer can reach it.
- Stores runs, settings and built projects in the `hush-data` volume (`/data` in the container).
- Runs as an unprivileged user, with a read-only root filesystem, all Linux capabilities dropped and `no-new-privileges`.
- Restarts the container unless you stop it.

## Using it from other computers

Change the port mapping to `"8765:8765"`, or better, put a reverse proxy in front. Whatever you do:

1. Keep `HUSH_ACCESS_TOKEN` long and secret.
2. **Use HTTPS** before the server is reachable from the internet. The token and the session cookie must never cross the network in clear text. Let Caddy, nginx or Traefik terminate TLS.
3. Add your public name to `HUSH_ALLOWED_HOSTS` (for example `hush.example.com`). Without it the server refuses requests for that name.
4. If a proxy sets `X-Forwarded-For` and `X-Forwarded-Proto`, set `HUSH_TRUST_PROXY=1` so rate limits count the real client and the cookie is marked Secure.

An example Caddy configuration:

```text
hush.example.com {
  reverse_proxy 127.0.0.1:8765
}
```

See [Protect your server](/docs/protect-your-server/) for the full checklist.

## Backups and upgrades

- **Back up** the volume: `docker run --rm -v hush-data:/data -v "$PWD":/backup alpine tar czf /backup/hush-data.tgz -C /data .`
- **Upgrade**: `git pull`, then `docker compose up --build -d`. Your data volume is kept.
- **Remove everything**: `docker compose down -v` deletes the volume too. Be sure first.

## Limits of the container

The container adds an operating-system boundary around the API engine's commands, which is a real improvement over running them on your
own desktop. It is still not a hardened multi-tenant sandbox. Do not offer one Hush server to people you do not trust with each
other's data. Per-user isolation is part of the hosted design on the [roadmap](/roadmap/), not something this image provides.
