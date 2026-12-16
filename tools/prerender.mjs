// Puts the landing page's first screens into dist/index.html as real HTML.
//
// The landing page is a React app. Without this step the page is empty until the scripts have downloaded and run, so
// nothing is drawn for about three seconds on a slow phone. With it, the hero (poster, headline, text, button) is in the
// HTML itself, and React takes that markup over in the browser (src/v2/main.tsx) instead of drawing it again.
//
// Run by `npm run build`, after `vite build` (the page) and `vite build --ssr` (a server copy of the same code).
// The build fails when the markup is missing something it must have, so a change that breaks pre-rendering is caught here
// and not in production.
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const DIST = join(ROOT, 'dist');
const SSR_DIR = join(ROOT, '.prerender');
const EMPTY_ROOT = '<div id="root"></div>';

function fail(message) {
  console.error(`prerender: ${message}`);
  process.exit(1);
}

/** What the pre-rendered markup must contain. Each entry is [what it is, a test]. */
export const REQUIRED = [
  ['the page headline', (html) => /<h1[\s>]/.test(html)],
  ['the hero poster image, so the browser can fetch it before any script runs', (html) => html.includes('hero-poster.webp')],
  ['the skip link and its target', (html) => html.includes('href="#main-content"') && html.includes('id="main-content"')],
  ['the sections the navigation points at', (html) => ['how', 'gates', 'faq'].every((id) => html.includes(`id="${id}"`))],
];

/** What it must not contain: a video (added by the browser, see VideoBg) or the marker React uses for a boundary it gave up on. */
export const FORBIDDEN = [
  ['a <video> element', (html) => html.includes('<video')],
  ['an unfinished Suspense boundary (<!--$!-->)', (html) => html.includes('<!--$!-->')],
  ['an unfinished Suspense boundary (<!--$?-->)', (html) => html.includes('<!--$?-->')],
];

export function check(markup) {
  const problems = [];
  if (markup.length < 500) problems.push(`the markup is only ${markup.length} characters long`);
  for (const [what, ok] of REQUIRED) if (!ok(markup)) problems.push(`missing: ${what}`);
  for (const [what, found] of FORBIDDEN) if (found(markup)) problems.push(`must not contain ${what}`);
  return problems;
}

async function main() {
  const entry = join(SSR_DIR, 'entry-server.js');
  if (!existsSync(entry)) fail('.prerender/entry-server.js is missing. Run `vite build --ssr src/v2/entry-server.tsx --outDir .prerender` first.');
  const indexPath = join(DIST, 'index.html');

  const { render } = await import(pathToFileURL(entry).href);
  // React puts <link rel="preload"> hints for images at the start of what it renders. They belong in <head>, where the
  // browser finds them first and where React does not have to match them against anything when it takes over.
  const hints = [];
  let markup = render();
  for (let m = /^<link rel="preload"[^>]*\/>/.exec(markup); m; m = /^<link rel="preload"[^>]*\/>/.exec(markup)) {
    hints.push(m[0]);
    markup = markup.slice(m[0].length);
  }
  const problems = check(markup);
  if (problems.length) fail(`the rendered landing page is not usable:\n  - ${problems.join('\n  - ')}`);

  let html;
  try {
    html = readFileSync(indexPath, 'utf8');
  } catch {
    fail('dist/index.html is missing. Run `vite build` first.');
  }
  if (!html.includes(EMPTY_ROOT)) fail('dist/index.html has no empty <div id="root"></div> to fill (already pre-rendered?)');
  const hintTags = hints.map((tag) => `    ${tag}\n`).join('');
  writeFileSync(
    indexPath,
    html.replace(EMPTY_ROOT, () => `<div id="root">${markup}</div>`).replace('</head>', () => `${hintTags}  </head>`),
  );
  rmSync(SSR_DIR, { recursive: true, force: true });
  console.log(`Pre-rendered the landing page (${(markup.length / 1024).toFixed(1)} KB of HTML, ${hints.length} preload hint(s) in <head>).`);
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) await main();
