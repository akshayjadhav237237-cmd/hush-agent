#!/usr/bin/env node
// Builds the static pages of the Hush website into dist/ (run after `vite build`, see the "build" script in package.json).
//
//   site/**/*.md     docs, tutorials, legal and company pages (Markdown with a small front-matter block)
//   CHANGELOG.md     becomes /changelog/ and an RSS feed
//
// It also writes sitemap.xml, robots.txt, 404.html, manifest.webmanifest, llms.txt, search-index.json and
// .well-known/security.txt, rewrites the site address inside the landing page when SITE_URL is set, and checks that every
// internal link points at a real file (warnings by default; set SITE_STRICT=1 to fail the build).
//
// Environment (all optional):
//   SITE_URL          public address of the site, e.g. https://hush.example.com  (Vercel's production domain is used if unset)
//   PLAUSIBLE_DOMAIN  adds the privacy-friendly Plausible script to public pages (never to the control panel)
//   SITE_STRICT       1 = a broken internal link fails the build

import { mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { escapeHtml, parseFrontMatter, renderMarkdown, slugify, stripMarkdown } from './lib/markdown.mjs';
import { DOC_SECTIONS, renderNotFound, renderPage } from './lib/layout.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const DIST = join(ROOT, 'dist');
const SITE_DIR = join(ROOT, 'site');
const DEFAULT_URL = 'https://akshayjadhav237237-cmd.github.io/hush-agent';
const REPO = 'https://github.com/akshayjadhav237237-cmd/hush-agent';
/** The person who builds Hush, named on every page and in its structured data. */
const AUTHOR = { name: 'Akshay Jadhav', url: 'https://github.com/akshayjadhav237237-cmd' };
const STRICT = process.env.SITE_STRICT === '1';

const warnings = [];
const warn = (msg) => {
  warnings.push(msg);
  console.warn(`  warning: ${msg}`);
};

function readVersion() {
  const text = readFileSync(join(ROOT, 'agent', 'core', 'version.py'), 'utf8');
  const m = /^__version__\s*=\s*"([^"]+)"/m.exec(text);
  if (!m) throw new Error('Could not read __version__ from agent/core/version.py');
  return m[1];
}

function siteUrl() {
  let url = process.env.SITE_URL || (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : DEFAULT_URL);
  url = url.trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[^\s/]+(\/[^\s]*)?$/.test(url)) throw new Error(`SITE_URL is not a valid web address: ${url}`);
  return url;
}

function walk(dir) {
  let entries;
  try {
    entries = readdirSync(dir);
  } catch (err) {
    if (err && err.code === 'ENOENT') return [];
    throw err;
  }
  const out = [];
  for (const name of entries.sort()) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) out.push(...walk(full));
    else out.push(full);
  }
  return out;
}

function write(rel, content) {
  const target = join(DIST, rel);
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, content);
}

const posix = (p) => p.split(sep).join('/');
const rootFor = (slug) => '../'.repeat(slug.split('/').length);

/** Questions and answers for FAQPage structured data: every "### Question" heading and the text under it. */
function extractFaq(body) {
  const faq = [];
  let current = null;
  for (const line of body.split('\n')) {
    const q = /^###\s+(.*?)\s*#*\s*$/.exec(line);
    if (q) {
      current = { question: stripMarkdown(q[1]), lines: [] };
      faq.push(current);
    } else if (/^#{1,2}\s/.test(line)) {
      current = null;
    } else if (current) {
      current.lines.push(line);
    }
  }
  return faq
    .map((f) => ({ question: f.question, answer: stripMarkdown(f.lines.join('\n')).slice(0, 900) }))
    .filter((f) => f.question && f.answer);
}

function loadPages() {
  const pages = [];
  for (const file of walk(SITE_DIR)) {
    if (!file.endsWith('.md')) continue;
    const rel = posix(relative(SITE_DIR, file)).replace(/\.md$/, '');
    const slug = rel === 'index' ? '' : rel.replace(/\/index$/, '');
    if (!slug) {
      warn(`site/${rel}.md has no page address (the landing page is built by Vite); skipped`);
      continue;
    }
    const { data, body } = parseFrontMatter(readFileSync(file, 'utf8'));
    if (!data.title || !data.description) throw new Error(`site/${rel}.md needs "title" and "description" in its front matter`);
    pages.push({
      slug,
      title: String(data.title),
      description: String(data.description),
      kind: slug === 'docs' || slug.startsWith('docs/') ? 'docs' : 'page',
      section: String(data.section || 'Guides'),
      order: typeof data.order === 'number' ? data.order : 100,
      draft: data.draft === true,
      noindex: data.noindex === true,
      updated: data.updated ? String(data.updated) : '',
      eyebrow: data.eyebrow ? String(data.eyebrow) : '',
      hub: data.hub === true || slug === 'docs',
      faq: data.faq === true ? extractFaq(body) : null,
      source: `site/${rel}.md`,
      body,
      root: rootFor(slug),
    });
  }
  return pages;
}

function changelogPage() {
  const path = join(ROOT, 'CHANGELOG.md');
  let raw;
  try {
    raw = readFileSync(path, 'utf8');
  } catch (err) {
    if (err && err.code === 'ENOENT') return null;
    throw err;
  }
  const body = raw.replace(/^# .*\n/, '');
  return {
    slug: 'changelog',
    title: 'Changelog',
    description: 'What changed in each version of Hush, newest first.',
    kind: 'page',
    section: '',
    order: 0,
    draft: false,
    noindex: false,
    updated: '',
    eyebrow: 'CHANGELOG',
    hub: false,
    faq: null,
    source: 'CHANGELOG.md',
    body,
    root: rootFor('changelog'),
    repoLinks: true,
  };
}

function docsOrder(pages) {
  const rank = (p) => {
    const i = DOC_SECTIONS.indexOf(p.section);
    return i === -1 ? DOC_SECTIONS.indexOf('Guides') : i;
  };
  return pages
    .filter((p) => p.kind === 'docs' && p.slug !== 'docs')
    .sort((a, b) => rank(a) - rank(b) || a.order - b.order || a.title.localeCompare(b.title));
}

function hubHtml(root, docsPages) {
  const groups = DOC_SECTIONS.map((name) => ({ name, pages: docsPages.filter((p) => (DOC_SECTIONS.includes(p.section) ? p.section : 'Guides') === name) })).filter(
    (g) => g.pages.length,
  );
  return groups
    .map(
      (g) =>
        `<h2 id="${slugify(g.name)}-pages">${escapeHtml(g.name)}</h2><ul class="card-grid">${g.pages
          .map((p) => `<li><a href="${root}${p.slug}/"><strong>${escapeHtml(p.title)}</strong><span>${escapeHtml(p.description)}</span></a></li>`)
          .join('')}</ul>`,
    )
    .join('');
}

function changelogFeed(url, body) {
  const items = [];
  let cur = null;
  for (const line of body.split('\n')) {
    const h = /^##\s+(.*)$/.exec(line);
    if (h) {
      cur = { heading: h[1].trim(), lines: [] };
      items.push(cur);
    } else if (cur) {
      cur.lines.push(line);
    }
  }
  const xml = items
    .slice(0, 20)
    .map((it) => {
      const m = /^\[([^\]]+)\](?:\s*-\s*(.*))?$/.exec(it.heading);
      const version = m ? m[1] : it.heading;
      const name = m && m[2] ? m[2] : '';
      const link = `${url}/changelog/#${slugify(it.heading)}`;
      const html = renderMarkdown(it.lines.join('\n'), { root: '', repoBase: REPO }).html.replace(/]]>/g, ']]]]><![CDATA[>');
      return `<item><title>${escapeHtml(`Hush ${version}${name ? ` - ${name}` : ''}`)}</title><link>${escapeHtml(link)}</link><guid isPermaLink="false">${escapeHtml(`hush-${version}`)}</guid><description><![CDATA[${html}]]></description></item>`;
    })
    .join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Hush changelog</title><link>${escapeHtml(url)}/changelog/</link><description>What changed in each version of Hush.</description><language>en</language>
${xml}
</channel></rss>
`;
}

/** The same self-hosted fonts the control panel uses (installed with npm), so the docs match the product. */
const FONTS = [
  { family: 'Inter Tight', weight: '400', style: 'normal', pkg: '@fontsource/inter-tight', file: 'inter-tight-latin-400-normal.woff2' },
  { family: 'Inter Tight', weight: '500', style: 'normal', pkg: '@fontsource/inter-tight', file: 'inter-tight-latin-500-normal.woff2' },
  { family: 'Inter Tight', weight: '600', style: 'normal', pkg: '@fontsource/inter-tight', file: 'inter-tight-latin-600-normal.woff2' },
  { family: 'Inter Tight', weight: '700', style: 'normal', pkg: '@fontsource/inter-tight', file: 'inter-tight-latin-700-normal.woff2' },
  { family: 'Instrument Serif', weight: '400', style: 'italic', pkg: '@fontsource/instrument-serif', file: 'instrument-serif-latin-400-italic.woff2' },
  { family: 'JetBrains Mono', weight: '100 800', style: 'normal', pkg: '@fontsource-variable/jetbrains-mono', file: 'jetbrains-mono-latin-wght-normal.woff2' },
];

/** Copy the font files next to the site styles (with a content hash in the name) and return their @font-face rules. */
function copyFonts() {
  const rules = [];
  for (const f of FONTS) {
    const src = join(ROOT, 'node_modules', f.pkg, 'files', f.file);
    let data;
    try {
      data = readFileSync(src);
    } catch (err) {
      if (err && err.code === 'ENOENT') {
        warn(`font file ${f.file} is missing (run npm ci); the docs use system fonts for ${f.family}`);
        continue;
      }
      throw err;
    }
    const hash = createHash('sha256').update(data).digest('hex').slice(0, 10);
    const name = f.file.replace(/\.woff2$/, `.${hash}.woff2`);
    mkdirSync(join(DIST, 'site-assets', 'fonts'), { recursive: true });
    writeFileSync(join(DIST, 'site-assets', 'fonts', name), data);
    rules.push(
      `@font-face{font-family:"${f.family}";font-style:${f.style};font-weight:${f.weight};font-display:swap;src:url("fonts/${name}") format("woff2")}`,
    );
  }
  return rules.join('\n');
}

function copyAssets() {
  const names = { css: 'site.css', js: 'site.js' };
  const fontCss = copyFonts();
  const out = {};
  for (const [key, name] of Object.entries(names)) {
    const src = join(SITE_DIR, 'assets', name);
    let data;
    try {
      data = readFileSync(src);
    } catch (err) {
      if (err && err.code === 'ENOENT') throw new Error(`Missing site/assets/${name}`);
      throw err;
    }
    if (key === 'css' && fontCss) data = Buffer.from(`${fontCss}\n${data.toString('utf8')}`);
    const hash = createHash('sha256').update(data).digest('hex').slice(0, 10);
    const file = `site-assets/${name.replace(/\.(\w+)$/, `.${hash}.$1`)}`;
    mkdirSync(join(DIST, 'site-assets'), { recursive: true });
    writeFileSync(join(DIST, file), data);
    out[key] = file;
  }
  return out;
}

function hasPlausibleScript(html) {
  for (const m of html.matchAll(/<script\b([^>]*)>/gi)) {
    const srcMatch = /(?:^|\s)src\s*=\s*(?:"([^"]*)"|'([^']*)')/i.exec(m[1]);
    if (!srcMatch) continue;
    const src = srcMatch[1] ?? srcMatch[2] ?? '';
    try {
      const parsed = new URL(src);
      if (parsed.hostname === 'plausible.io') return true;
    } catch {
      // Relative or invalid script src is not Plausible.
    }
  }
  return false;
}

/** Point the landing page, control panel and v1 page at SITE_URL, and add analytics to public pages only. */
function patchBuiltPages(url, analytics) {
  for (const name of ['index.html', 'app.html', 'v1.html']) {
    const path = join(DIST, name);
    let html;
    try {
      html = readFileSync(path, 'utf8');
    } catch (err) {
      if (err && err.code === 'ENOENT') continue;
      throw err;
    }
    if (url !== DEFAULT_URL) html = html.split(DEFAULT_URL).join(url);
    if (analytics && name !== 'app.html' && !hasPlausibleScript(html)) html = html.replace('</head>', `${analytics}\n</head>`);
    writeFileSync(path, html);
  }
}

function analyticsSnippet() {
  const domain = (process.env.PLAUSIBLE_DOMAIN || process.env.VITE_PLAUSIBLE_DOMAIN || '').trim();
  if (!domain) return '';
  if (!/^[a-z0-9.-]+$/i.test(domain)) {
    warn(`PLAUSIBLE_DOMAIN "${domain}" is not a valid domain; analytics left out`);
    return '';
  }
  return `<script defer data-domain="${domain}" src="https://plausible.io/js/script.js"></script>`;
}

function checkLinks(basePath) {
  const broken = [];
  const htmlFiles = walk(DIST).filter((f) => f.endsWith('.html'));
  for (const file of htmlFiles) {
    const html = readFileSync(file, 'utf8');
    const dir = dirname(file);
    for (const m of html.matchAll(/\b(?:href|src)="([^"#?][^"]*)"/g)) {
      let target = m[1].replace(/&amp;/g, '&');
      if (/^([a-z][a-z0-9+.-]*:|\/\/|data:)/i.test(target)) continue;
      target = target.split('#')[0].split('?')[0];
      if (!target) continue;
      let full;
      if (target.startsWith('/')) {
        if (!target.startsWith(basePath)) continue;
        full = join(DIST, target.slice(basePath.length));
      } else {
        full = resolve(dir, target);
      }
      let stat = null;
      try {
        stat = statSync(full);
      } catch (err) {
        if (!err || err.code !== 'ENOENT') throw err;
      }
      if (target.endsWith('/') || (stat && stat.isDirectory())) full = join(full, 'index.html');
      try {
        statSync(full);
      } catch (err) {
        if (err && err.code === 'ENOENT') broken.push(`${posix(relative(DIST, file))} -> ${m[1]}`);
        else throw err;
      }
    }
  }
  return broken;
}

function main() {
  console.log('Building site pages...');
  mkdirSync(DIST, { recursive: true });
  const version = readVersion();
  const url = siteUrl();
  const basePath = `${new URL(url).pathname.replace(/\/+$/, '')}/`;
  const analytics = analyticsSnippet();
  const assets = copyAssets();
  const site = { name: 'Hush', url, basePath, version, repo: REPO, assets, analytics, author: AUTHOR };

  const pages = loadPages();
  const log = changelogPage();
  if (log) pages.push(log);
  const slugs = new Set();
  for (const p of pages) {
    if (slugs.has(p.slug)) throw new Error(`Two pages have the address /${p.slug}/`);
    slugs.add(p.slug);
  }

  const docsPages = docsOrder(pages);
  const searchIndex = [];
  for (const page of pages) {
    const ctx = { root: page.root, repoBase: page.repoLinks ? REPO : '' };
    let { html, headings } = renderMarkdown(page.body, ctx);
    if (page.hub) html += hubHtml(page.root, docsPages);
    const at = docsPages.findIndex((p) => p.slug === page.slug);
    const prev = at > 0 ? docsPages[at - 1] : null;
    const next = at >= 0 && at < docsPages.length - 1 ? docsPages[at + 1] : null;
    write(`${page.slug}/index.html`, renderPage({ site, page, html, headings, docsPages, prev, next }));
    if (!page.noindex) {
      searchIndex.push({ t: page.title, u: `${page.slug}/`, d: page.description, x: stripMarkdown(page.body).slice(0, 1500) });
    }
  }

  if (log) write('changelog/feed.xml', changelogFeed(url, log.body));
  write('search-index.json', JSON.stringify(searchIndex));
  write('404.html', renderNotFound({ site }));

  const indexable = pages.filter((p) => !p.noindex);
  const sitemapUrls = [
    `  <url><loc>${escapeHtml(`${url}/`)}</loc></url>`,
    ...indexable.map((p) => {
      const lastmod = /^\d{4}-\d{2}-\d{2}$/.test(p.updated) ? `<lastmod>${p.updated}</lastmod>` : '';
      return `  <url><loc>${escapeHtml(`${url}/${p.slug}/`)}</loc>${lastmod}</url>`;
    }),
  ];
  write(
    'sitemap.xml',
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${sitemapUrls.join('\n')}\n</urlset>\n`,
  );
  // Keep crawlers off API routes; app.html sets its own `noindex, follow` meta tag.
  write('robots.txt', `User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: ${url}/sitemap.xml\n`);
  const expires = new Date(Date.now() + 365 * 24 * 3600 * 1000).toISOString().replace(/\.\d+Z$/, 'Z');
  write(
    '.well-known/security.txt',
    `Contact: ${REPO}/security/advisories/new\nExpires: ${expires}\nPreferred-Languages: en\nCanonical: ${url}/.well-known/security.txt\nPolicy: ${url}/security/\n`,
  );
  write(
    'llms.txt',
    `# Hush\n\n> Hush builds software quietly: you describe an app, it plans, researches, builds and checks the work, and only stops you when a person is really needed. Open source (Apache 2.0). Pre-1.0.\n\n## Docs\n${docsPages
      .map((p) => `- [${p.title}](${url}/${p.slug}/): ${p.description}`)
      .join('\n')}\n\n## Trust\n- [Security](${url}/security/): how Hush stays safe and how to report a problem\n- [Privacy](${url}/privacy/): what leaves your computer\n- [Known limitations](${url}/docs/limitations/): what is not verified yet\n\n## Project\n- [Source code](${REPO})\n- [Changelog](${url}/changelog/)\n- [Roadmap](${url}/roadmap/)\n`,
  );

  patchBuiltPages(url, analytics);

  const broken = checkLinks(basePath);
  for (const b of broken) warn(`broken link: ${b}`);
  console.log(`Built ${pages.length} pages for ${url}/ (version ${version}).`);
  if (warnings.length) console.log(`${warnings.length} warning(s).`);
  if (STRICT && broken.length) {
    console.error(`SITE_STRICT=1 and ${broken.length} link(s) are broken.`);
    process.exitCode = 1;
  }
}

main();
