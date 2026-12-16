# Hush Landing Page v2 Architecture

## Overview
Hush v2 is now the primary landing page (`index.html`), replacing the original v1 landing page which remains preserved at `v1.html`, alongside the local Control Panel entry point (`app.html`). The v2 experience lives in `src/v2/`, `public/v2/`, `docs/`, `qa/`, and `index.html`. The v1 components live in `src/features/**`, `src/styles/**`, `src/data/**`, and `v1.html`.

## File Map & Ownership

### Core Entrypoints & Shell
- `vite.config.ts`: Multi-entry configuration (`index.html`, `v1.html`, and `app.html`) with `/api` dev proxy to `http://127.0.0.1:8765`.
- `package.json`: Font dependencies (`@fontsource/inter-tight`, `@fontsource/instrument-serif`, `@fontsource-variable/jetbrains-mono`, `@fontsource-variable/geist`, `@fontsource-variable/geist-mono`) and devDependency `@playwright/test`.
- `index.html`: Primary v2 entry HTML document (`/src/v2/main.tsx`).
- `v1.html`: Preserved v1 showcase entry HTML document (`/src/main.tsx`).
- `app.html`: Control Panel entry HTML document (`/src/app/main.tsx`).
- `src/v2/main.tsx`: React DOM mount for v2.
- `src/v2/App.tsx`: Master composition of v2 sections (`Hero`, `Manifesto`, `Bento`, `How`, `Gates`, `Compare`, `Stats`, `Faq`, `ControlPanelCta`, `Footer`).
- `src/v2/styles/v2.css`: Scoped design tokens, typography, and variable remapping under `.v2`.
- `src/v2/ui/*`: Reusable atomic UI components (`Section`, `Container`, `Eyebrow`, `SerifItalic`, `PillButton`, `useReducedMotion`).
- `src/v2/data/*`: `copy.v2.ts`, `extraFaq.ts`, `media.ts`, and `adapters.ts`.
- `docs/V2_ARCHITECTURE.md`: This architecture specification.
- `docs/LANDING_SWAP.md`: Record of the completed swap to root `index.html` and rollback notes.

### Subagent M — Media (`public/v2/media/*`, `src/v2/data/media.ts`, `docs/MEDIA_CREDITS.md`)
- Hero and Bento video assets, transcoding, posters, dimensions, credits and rights.

### Subagent A — Nav + Hero (`src/v2/features/hero/*`, `src/v2/ui/VideoBg.tsx`)
- Floating black pill navigation with active section detection and mobile Radix Dialog sheet.
- Hero viewport panel with inset radius, VideoBg, accessible play/pause toggle, giant responsive wordmark, CTA pill button, and scroll cue.

### Subagent B — Manifesto + Reveal Primitives (`src/v2/features/manifesto/*`, `src/v2/ui/reveal/*`)
- Centered dark card (~40px radius).
- `WordReveal`: Scroll-linked opacity reveal per word using Motion `useScroll`/`useTransform`.
- `LineReveal`: Scroll-linked opacity reveal per rendered line using font-ready measurement and ResizeObserver.
- Zero layout shift, full fallback under reduced motion and no-JS.

### Subagent C — Bento (`src/v2/features/bento/*`)
- 4-column responsive grid (1 column mobile, 2 tablet, 4 desktop).
- Centered `Inter Tight` title (`#E1E0CC`) and muted subtitle.
- Tile 0: Video background (`HERO`/`BENTO_MEDIA`) with bottom caption (`Plan. Build. Verify.`).
- Tiles 1–3 (Cards 01–03): `#212121` cards with thumbnail images (`public/v2/media/bento-01.webp`–`bento-03.webp`), mono numerals, Lucide checkmarks, and links populated from `bentoCards()`.

### Subagent D — How It Works (`src/v2/features/how/*`)
- 3-node timeline tracking scroll progress with active highlights.
- Phases 01, 02, 03 corresponding to Claude planning, Gemini Deep Research, and Antigravity + Graphify build loop.

### Subagent E — Gates + Compare (`src/v2/features/gates/*`, `src/v2/features/compare/*`)
- Attention Gates: 3x2 grid driven by `gatesList()` with enforcement labels ("Enforced in code" vs "Judged by the model") and verification summary footnote.
- System Comparatives: Monospace diff window (`hush.workflow.diff`) highlighting manual vs Hush workflows with `+` and `-` indicators.

### Subagent F — Replay + Stats + Control Panel CTA (`src/v2/features/replay/*`, `src/v2/features/stats/*`, `src/v2/features/controlpanel/*`)
- Stats: Dynamic metric cards (`UNIT TESTS PASSING`, `POLICY GATES`, `ENGINES COORDINATED`) driven by `stats()` with accessible count-up animation.
- Control Panel CTA (`ControlPanelCta`): Links to `./app.html` and states clearly in UI copy that the hosted/static control panel uses simulated data.
- Replay (`ReplaySection.tsx`): Present in `src/v2/features/replay/` (not currently mounted in `src/v2/App.tsx`).

### Subagent G — FAQ + Footer (`src/v2/features/faq/*`, `src/v2/features/footer/*`)
- FAQ: Radix Accordion with expandable numbered items, custom `+` / `×` icons, and green active indicator. Includes terms and responsible use entry.
- Footer: Wordmark, quick links, external repository links, the Hush & Gemma 4 Apache 2.0 license statement, and the separate Graphify Apache 2.0 attribution sentence.

### QA Subagent Q (`qa/*`, `docs/QA_V2.md`)
- Playwright-driven automated visual regression, responsiveness (360px, 768px, 1280px, 1920px), accessibility, contrast, and performance audit.

## Pre-rendering (`tools/prerender.mjs`, `src/v2/entry-server.tsx`)

The built landing page (`dist/index.html`) already contains the hero and manifesto as HTML. `npm run build` does it in three steps: `vite build` (the page), `vite build --ssr src/v2/entry-server.tsx --outDir .prerender` (a server copy of the same code), then `node tools/prerender.mjs`, which renders `<App />` to a string, puts it inside `<div id="root">`, moves React's image preload hint into `<head>`, and removes `.prerender/`. `src/v2/main.tsx` hydrates when the container is not empty and draws from scratch otherwise (`vite dev`).

Rules for code under `src/v2/` so the server and the first browser render produce the same markup:

- Do not read `window`, `document`, `navigator` or the visitor's preferences while rendering. Use an effect, or `useIsClient()` (`src/v2/ui/useIsClient.ts`), which is false on the server and during hydration.
- `useReducedMotion()` returns false for the first render and the real value straight after.
- Anything heavy or optional (the hero video, the lazy sections in `App.tsx`) renders a placeholder until `useIsClient()` is true. Do not put a `Suspense` boundary around something that suspends during the server render; the build rejects the markers it leaves behind.
- Media paths use `./` (see `src/v2/data/media.ts`), so the page works under any address.

## Data Flow & Adapters
All claims and statistics are resolved at build time via `src/v2/data/adapters.ts`:
1. `stats()`: Extracts `TEST_COUNT` via dynamic eager glob (`import.meta.glob('/src/data/testcount.ts')`), policy gate count from `ATTENTION_GATES.length`, and coordinated engines count.
2. `gatesList()`: Imports `ATTENTION_GATES` from `src/data/gates.ts`.
3. `faqList()`: Combines `FAQ_ITEMS` from `src/data/faq.ts` and `EXTRA_FAQ_ITEMS` from `src/v2/data/extraFaq.ts`.
4. `verificationSummary()`: Safely probes for optional `verification.ts` / `verification.json` and formats verified check counts, returning `null` if missing.
5. `bentoCards()`: Dynamically includes or excludes the Graphify graph stall alert based on `GRAPH_STALL_VERIFIED` from `src/data/brand.ts`.

## Styling Tokens
Tokens are strictly scoped to `.v2` in `src/v2/styles/v2.css`:
- Background (`--v2-bg`): `#000000`
- Cards (`--v2-card` / `--v2-card-2`): `#141414` (surface 1), `#1B1B1B` (surface 2)
- Borders (`--v2-line`): `rgba(255, 255, 255, 0.08)`
- Primary Text / Headline (`--v2-text` / `--v2-headline`): `#F5F0E8`
- Muted Text (`--v2-muted`): `rgba(245, 240, 232, 0.55)`
- Accent (`--v2-accent`): `#dedbc8`
- Link (`--v2-link`): `#7C93F5`
- Warning / Attention (`--v2-warning`): `#FFB020` (used strictly for human intervention moments)
- Diff Add (`--v2-diff-add` / `--v2-diff-add-bg`): `#dedbc8` on `#141410`
- Diff Del (`--v2-diff-del` / `--v2-diff-del-bg`): `#FF6B6B` on `#170909`

## Control Panel Entrypoint (`app.html` & `src/app/`)
- `app.html` mounts `src/app/main.tsx` (`ControlApp.tsx`) with six tabs: **Setup**, **Run**, **Pipeline** (`agent/config/pipeline.json`, where `deep_research` runs before `build_spec` and `validate_pipeline()` rejects dependency-violating configs with `PipelineValidationError`), **History** (insights, audit verification & resume), **Settings** (modes, provider/model, step slider bounded dynamically by `max_steps_limit` = `MAX_STEPS_LIMIT = 200` from `GET /api/settings`, memory-only secrets, and `--doctor`), and **Help** (quick start, shortcuts, version/update check, and diagnostics bundle).
- When connected locally to `python -m server.app` (`127.0.0.1:8765`, or proxied via Vite `/api` during `npm run dev`), `src/app/api.ts` communicates with the real `agent/server` FastAPI backend, where `runner.redact_text()` / `redact_value()` scrub active secrets (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`) and token patterns from console, status/`idea`, question, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, `/api/diagnostics`, and `/api/doctor` HTTP outputs.
- When hosted statically (e.g. GitHub Pages) or opened with `?demo=1`, `src/app/main.tsx` installs `src/app/mock.ts` — an **in-browser simulated backend** (no real subprocesses, no real desktop actions, and simulated `/api/doctor` output).
