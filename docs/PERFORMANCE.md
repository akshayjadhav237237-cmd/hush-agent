# Performance plan

**Written:** 2026-12-11. **No Lighthouse or load measurement has been run on this branch**, so there are no scores in this document. The results table in section 7 is empty on purpose and gets filled in the first time someone runs the checks in section 5. What this page does contain is the targets, the design choices that were made to meet them, the known risks, and the exact way to measure.

## 1. What "fast" means for Hush

Hush has three surfaces with different jobs:

| Surface | What matters | Why |
| ------- | ------------ | --- |
| **Landing page** (`index.html`) | First paint and LCP on a slow phone, total weight | It is the first impression for every visitor from a post or a search |
| **Docs and trust pages** (`/docs/`, `/security/`, `/pricing/` and the rest) | Near-instant load, readable without JavaScript | People arrive from search to answer one question |
| **Dashboard** (`app.html`) | Responsiveness while a run streams, small first load | Someone watches it for a long time |

The agent's own speed (time per run, tokens, steps) is covered in section 6.

## 2. Targets

These are goals, not results.

### Lighthouse (mobile emulation, the default)

| Category | Target | Config |
| -------- | ------ | ------ |
| Performance | 90 or more | `lighthouserc.json`, currently `warn` |
| Accessibility | 95 or more | currently `warn` |
| Best practices | 90 or more | currently `warn` |
| SEO | 95 or more | currently `warn` |
| Largest Contentful Paint | 2.5 s or less | `warn` |
| Cumulative Layout Shift | 0.1 or less | `warn` |
| Total Blocking Time | 300 ms or less | `warn` |
| JavaScript transferred | 400 KB or less | `warn` |
| CSS transferred | 100 KB or less | `warn` |

The assertions are warnings until the first green run exists. After that, change `warn` to `error` in `lighthouserc.json` so a regression fails the pull request. That step is on [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md).

### Budgets (`budget.json`)

| Resource | Budget |
| -------- | ------ |
| Scripts | 400 KB |
| Stylesheets | 100 KB |
| Fonts | 250 KB |
| Images | 500 KB |
| HTML document | 60 KB |
| Everything | 2500 KB |
| Third-party requests | 3 |
| First Contentful Paint | 1800 ms |
| Largest Contentful Paint | 2500 ms |
| Time to Interactive | 3800 ms |

`budget.json` is **not** read by Lighthouse CI. Use it by hand (section 5). Video is not a separate line, so it counts against the "everything" total.

## 3. Design choices that protect performance

Found by reading the code. They are intentions that still need a measurement to confirm.

**Landing page**

- Sections below the first screens load as separate JavaScript chunks (`React.lazy` in `src/v2/App.tsx`), each with reserved height so nothing jumps.
- The hero's LCP element is a 20 KB WebP poster loaded eagerly with high priority. The video starts on top of it.
- The hero video is offered as **WebM first** (about 0.9 MB), with an MP4 only as a fallback for browsers that cannot play WebM. The MP4 was re-encoded on 2026-12-11 from 16 MB to about 2.4 MB with no visible loss in a side-by-side frame check ([MEDIA_CREDITS.md](MEDIA_CREDITS.md)). Before this change, browsers fetched the 16 MB MP4 first.
- The video in the feature grid is not mounted until the grid scrolls into view.
- Video is skipped entirely for people who ask for reduced motion or who have Data Saver on. They see the poster.
- Fonts are self-hosted (`@fontsource`, woff2) with `font-display: swap`. No request goes to Google Fonts.
- Built files are content-hashed and cached for a year as immutable (`vercel.json`). Pages are re-checked on each visit, which is the hosts' default, and the local control server does the same in `cache_policy`.
- No third-party scripts. Optional cookieless analytics adds one script and needs a CSP change ([LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md)).

**Docs pages**

- Plain HTML, one small stylesheet (about 11 KB before compression) and one small deferred script (about 4 KB: copy buttons on code blocks, and the search). Readable with JavaScript off.
- Fonts self-hosted and copied at build time. Images, if any, are local.
- The site search is a static JSON index searched in the browser. There is no search service.

**Dashboard**

- Tabs load on demand, so the first screen does not include the Pipeline, History or Help code.
- The server compresses text responses (JSON, HTML, JS, CSS) and skips things already compressed (images, video, fonts, zip files).

## 4. Known risks to check first

| Risk | Why it matters | What to look at |
| ---- | -------------- | --------------- |
| **Hero video weight** | Even at 0.9 MB it is the largest asset on the first screen. The MP4 fallback is 2.4 MB | Network panel on a throttled mobile profile: does the video delay anything the user sees? If so, start it after the `load` event |
| **Film-grain overlay** | The hero draws a noise texture from an SVG filter. Filters can be costly to paint on low-end phones | Performance panel: paint time and long tasks while scrolling the hero. Replace the SVG filter with a pre-rendered tiny PNG if it shows up |
| **Total weight** | The budget total is 2500 KB. Poster, fonts, scripts, feature images and a video together can pass it | Run Lighthouse with `--budget-path` and read the breakdown |
| **Layout shift** from late-loading sections and fonts | CLS budget is 0.1 | The Lighthouse "layout shift culprits" list |
| **Dashboard long polling** | A run streams updates. Too frequent updates can cost CPU on a laptop | Profile the Run tab during a run |
| **Compression on the host** | Lighthouse CI against a local preview does not compress, which is why `uses-text-compression` is turned off in the config. Real hosts compress | Check the live URL once with PageSpeed Insights |
| **Waitlist function cold start** | The first request after idle can be slow | Measure `POST /api/waitlist` timing on the live site. It only matters to a person waiting for the button to answer |

## 5. How to measure

### In CI (no setup)

The **Lighthouse** workflow (`.github/workflows/lighthouse.yml`) runs on pull requests that touch the site, builds it, serves it with `vite preview`, and audits these pages three times each: the landing page, the docs home, Getting started, Pricing, Security, and the dashboard in its simulated mode (`app.html?demo=1`). Reports are uploaded as a build artifact. Read the median, not the best run.

### On your computer

```bash
npm ci
npm run build
npx vite preview --port 4173 --strictPort
```

In a second terminal:

```bash
npx lighthouse http://localhost:4173/index.html --budget-path=budget.json --output=html --output-path=./lhci_reports/landing.html --chrome-flags="--headless=new"
```

Repeat for the other pages. Open the HTML reports. Run each three times and keep the median.

### On the live site

Paste the public address into PageSpeed Insights for lab data and, once the site has enough visitors, field data. Run WebPageTest from a slow mobile profile for a filmstrip and a waterfall.

### What to write down

Put the **median of three runs** in the table in section 7 with the date, the commit, the device profile and any throttling. If a number is a single run, say so.

## 6. Agent and server performance

Run speed is mostly the model's speed, but Hush decides how many steps and tokens a task needs.

- **Insights** on the History tab shows, from the run's own audit logs and on your own computer: runs, success rate, average time of finished runs, tokens in and out, and how often Hush asked a human.
- **Step limit** (5 to 200, default 80) bounds a run.
- **Stuck detection and the usage-limit wait** stop it from burning time or tokens in a loop.
- Watch for these patterns in the first real runs: many steps with little progress, a high number of tokens for a small project, and long waits on usage limits. They show where a better prompt, template or pipeline would help.
- The control server compresses text responses and does not cache anything under `/api/`.

Nothing here has been profiled yet. Do it during the first real runs ([LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md), section 2.2).

## 7. Results log

Add a row per run. Keep old rows. All 2026-12-14 rows below are medians of 3 Lighthouse 13.5.0 runs against `npm ci && npm run build` served via `npx vite preview --port 4173 --strictPort`.

| Date | Commit | Page | Device profile | Perf | A11y | Best practices | SEO | LCP | CLS | TBT | Weight | Notes |
| ---- | ------ | ---- | -------------- | ---- | ---- | -------------- | --- | --- | --- | --- | ------ | ----- |
| 2026-12-14 | `1463b30` | `/` | mobile (LH 13.5.0, median of 3) | 82 | 95 | 100 | 100 | 3587 ms | 0.0001 | 146 ms | 1570.7 KiB (1,608,354 B) | FCP 3157 ms (>1800 ms budget), LCP 3587 ms (>2500 ms budget), TTI 4215 ms (>3800 ms budget); Perf 82 (<90 target); A11y: `LineReveal` initial `opacity: 0.14` contrast + Footer `<h4>` heading order |
| 2026-12-14 | `1463b30` | `/app.html?demo=1` | mobile (LH 13.5.0, median of 3) | 90 | 96 | 100 | 100 | 2576 ms | 0.1047 | 0 ms | 241.4 KiB (247,183 B) | FCP 2576 ms (>1800 ms budget), LCP 2576 ms (>2500 ms budget), CLS 0.1047 (>0.1 target, `LiveView` font swap); A11y: `<ol>` contains `<div>` in `EventFeed` |
| 2026-12-14 | `1463b30` | `/app.html` | mobile (LH 13.5.0, median of 3) | 92 | 96 | 96 | 100 | 2770 ms | 0.0145 | 0 ms | 243.4 KiB (249,218 B) | FCP 2579 ms (>1800 ms budget), LCP 2770 ms (>2500 ms budget); BP 96: `/api/*` returns 502 without control server; A11y: `<ol>` contains `<div>` in `EventFeed` |
| 2026-12-14 | `1463b30` | `/docs/` | mobile (LH 13.5.0, median of 3) | 100 | 92 | 96 | 100 | 904 ms | 0 | 0 ms | 11.1 KiB (11,323 B) | `budget.json` pass; `<base href="/hush-agent/docs/">` breaks `site.*.css` (200 HTML fallback), `site.*.js` (404) & manifest on `vite preview` (A11y 92 <95, BP 96). With `SITE_URL=http://localhost:4173` (1 run): 100/100/100/100, LCP 1516 ms, 94.3 KiB |
| 2026-12-14 | `1463b30` | `/docs/getting-started/` | mobile (LH 13.5.0, median of 3) | 100 | 92 | 96 | 100 | 906 ms | 0 | 0 ms | 11.7 KiB (11,944 B) | `budget.json` pass; same `<base href="/hush-agent/...">` CSS/JS/manifest failure on `vite preview` (A11y 92 <95, BP 96) |
| 2026-12-14 | `1463b30` | `/security/` | mobile (LH 13.5.0, median of 3) | 100 | 91 | 96 | 92 | 906 ms | 0 | 0 ms | 11.7 KiB (11,949 B) | `budget.json` pass; same `<base href="/hush-agent/...">` CSS/JS/manifest failure on `vite preview` (A11y 91 <95, BP 96) + unhidden mobile TOC `Read more` link (SEO 92 <95). With `SITE_URL=http://localhost:4173` (1 run): 100/100/100/100, LCP 1515 ms, 94.9 KiB |
| 2026-12-14 | `1463b30` | `/terms/` | mobile (LH 13.5.0, median of 3) | 100 | 91 | 96 | 100 | 906 ms | 0 | 0 ms | 10.8 KiB (11,043 B) | `budget.json` pass; same `<base href="/hush-agent/...">` CSS/JS/manifest failure on `vite preview` (A11y 91 <95, BP 96) |
| 2026-12-14 | `1463b30` | `/pricing/` | mobile (LH 13.5.0, median of 3) | 100 | 90 | 96 | 100 | 906 ms | 0 | 0 ms | 10.6 KiB (10,871 B) | `budget.json` pass; same `<base href="/hush-agent/...">` CSS/JS/manifest failure on `vite preview` (A11y 90 <95, BP 96) |
| 2026-12-14 | follow-up fixes (see commit log) | `/` | mobile (LH 13.5.0, median of 3, Linux container, Playwright Chromium) | 82 | 97 | 100 | 100 | 3593 ms | 0 | 135 ms | 1566.1 KiB | After removing the duplicate skip link and the footer heading skip: A11y 95 to 97. Perf, FCP (3232 ms) and LCP are unchanged, so the landing page still misses the FCP, LCP and 90-point targets. Measured on a different machine from the rows above: compare the A11y change, not the milliseconds |

### `budget.json` & threshold check (2026-12-14)

Lighthouse 13.5.0 no longer emits `performance-budget` / `timing-budget` audits from `--budget-path`, so each median was checked directly against `budget.json` (`resource-summary` transferred sizes, request counts, and timings) and `lighthouserc.json`:

- **`budget.json` timing budgets missed:**
  - `first-contentful-paint` (`<= 1800 ms`): missed on `/` (`3157 ms`), `/app.html?demo=1` (`2576 ms`), and `/app.html` (`2579 ms`).
  - `largest-contentful-paint` (`<= 2500 ms`): missed on `/` (`3587 ms`), `/app.html?demo=1` (`2576 ms`), and `/app.html` (`2770 ms`).
  - `interactive` (`<= 3800 ms`): missed on `/` (`4215 ms`).
- **`budget.json` resource budgets:** all transferred sizes (`script <= 400 KB`, max 158.4 KiB on `/`; `stylesheet <= 100 KB`, max 20.0 KiB; `font <= 250 KB`, max 150.6 KiB; `image <= 500 KB`, max 318.9 KiB; `document <= 60 KB`, max 4.7 KiB; `total <= 2500 KB`, max 1570.7 KiB) and third-party requests (`<= 3`, measured `0`) passed across all 8 pages. (Note on uncompressed `dist/` assets: `app-BBTZxk1s.css` is `114.30 kB` raw and `main-BtY0bgLv.css` is `98.41 kB` raw due to bundled `@fontsource` subset rules, though gzipped transfers are `20.12 kB` and `18.81 kB`.)
- **`lighthouserc.json` threshold misses:** `/` Performance `82 < 90`; `/` and `/app.html*` LCP `> 2500 ms`; `/app.html?demo=1` CLS `0.1047 > 0.1`; docs/legal/pricing Accessibility `90–92 < 95` (and `/security/` SEO `92 < 95`) under default `npm run build` due to `<base href="/hush-agent/...">` failing to load `site.*.css` and `site.*.js` on `vite preview`.

### What was tried on the landing page, and what did not help (2026-12-14)

- A `<link rel="preload" as="image" fetchpriority="high">` for the hero poster (the largest element painted, found late because the page is drawn by JavaScript) made no measurable difference in Lighthouse (LCP 3626 ms against 3593 ms, FCP unchanged), so it was not kept.
- The remaining cost is that the first paint waits for JavaScript: the page is a client-rendered React app, so nothing is drawn until the scripts download and run. The real fix is to put the hero's markup in the HTML and let React take over (pre-rendering), which has not been done. Until it is, treat the landing page's FCP and LCP budgets as missed.
- The three small bento thumbnails were 1280x1280 images shown at 40 to 48 px (about 277 KB in total, loaded lazily). They are now 144x144 (about 10 KB in total) with no visible difference at the size they are shown.

## 8. When a number is bad

| Problem | First thing to try |
| ------- | ------------------ |
| Slow LCP | Is the poster the LCP element? Is it preloaded and small? Is anything blocking render? |
| High TBT | Look for long tasks in the profile. Split or defer the script. Check the grain effect |
| Large total weight | Find the biggest files in the network panel. Video first, then images, then fonts |
| CLS above 0.1 | Reserve space for the late element: image sizes, the lazy sections, font fallbacks |
| Low accessibility score | Read the specific failing audits. Fix the cause, never the check |
| Low SEO score | Titles, descriptions, canonical links and `robots.txt`. Remember the dashboard page is a tool, not content |
| Fails only on CI | Compare the CI machine's reports to a local run. Shared runners are noisy. Raise the run count before loosening a threshold |

Never loosen a budget to make a check pass without writing why in the commit message.
