# syntax=docker/dockerfile:1.7
#
# Hush control server + dashboard for the API engine (official Gemini API, no browser, no screen control).
# The desktop engine drives apps on a Windows desktop, so it is not part of this image.
#
#   docker compose up --build        (needs HUSH_ACCESS_TOKEN in .env, see .env.example)

# ---- Build the dashboard ------------------------------------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.ts index.html app.html v1.html ./
COPY public ./public
COPY src ./src
# The documentation pages are built from site/*.md and CHANGELOG.md, so the control panel can link to them offline.
COPY site ./site
COPY tools ./tools
COPY CHANGELOG.md ./CHANGELOG.md
COPY agent/core/version.py ./agent/core/version.py
# The landing page's first screens are rendered into index.html (tools/prerender.mjs), the same steps as `npm run build`.
RUN npx vite build \
 && npx vite build --ssr src/v2/entry-server.tsx --outDir .prerender \
 && node tools/prerender.mjs \
 && node tools/build-pages.mjs

# ---- Run the server -----------------------------------------------------------------------------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HUSH_HOME=/data \
    HUSH_HOST=0.0.0.0 \
    HUSH_PORT=8765

RUN useradd --create-home --uid 10001 hush \
    && mkdir -p /data \
    && chown hush:hush /data

WORKDIR /app/agent
COPY agent/requirements-api.txt ./requirements-api.txt
RUN pip install -r requirements-api.txt

COPY agent/orchestrator.py ./orchestrator.py
COPY agent/core ./core
COPY agent/server ./server
COPY agent/config ./config
COPY --from=web /src/dist /app/dist

USER hush
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/api/auth/status', timeout=4).status == 200 else 1)"

CMD ["python", "-m", "server.app"]
