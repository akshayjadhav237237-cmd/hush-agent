// HTML layout for the generated pages (docs, legal, pricing, changelog, 404). Plain template strings, no dependencies.
// Every link is built from `root` (the path from the page back to the site root), so the site works on a custom domain,
// on GitHub Pages under /hush-agent/, from a local folder, and from the Hush control server.

import { escapeHtml } from './markdown.mjs';

export const DOC_SECTIONS = ['Start here', 'Guides', 'Tutorials', 'Reference', 'Self-hosting', 'Help'];

const HEADER_LINKS = [
  ['Docs', 'docs/'],
  ['Pricing', 'pricing/'],
  ['Security', 'security/'],
  ['Changelog', 'changelog/'],
  ['Roadmap', 'roadmap/'],
];

const FOOTER_COLUMNS = (site) => [
  {
    title: 'Product',
    links: [
      ['Docs', 'docs/'],
      ['Control panel', 'app.html'],
      ['Pricing', 'pricing/'],
      ['Changelog', 'changelog/'],
      ['Roadmap', 'roadmap/'],
    ],
  },
  {
    title: 'Trust',
    links: [
      ['Security', 'security/'],
      ['Privacy', 'privacy/'],
      ['Terms', 'terms/'],
      ['Support', 'support/'],
    ],
  },
  {
    title: 'Project',
    links: [
      ['GitHub', site.repo, true],
      ['Releases', `${site.repo}/releases`, true],
      ['Report a bug', `${site.repo}/issues/new/choose`, true],
      ['License (Apache 2.0)', `${site.repo}/blob/main/LICENSE`, true],
    ],
  },
  {
    title: 'About',
    links: [
      ['About Hush', 'about/'],
      ['Press kit', 'press/'],
      ['Contributing', `${site.repo}/blob/main/CONTRIBUTING.md`, true],
      ['RSS: changelog', 'changelog/feed.xml'],
    ],
  },
];

const href = (root, target, external) => (external ? target : `${root}${target}`);

function headLinks(root, links) {
  return links
    .map(([label, target, external]) => {
      const ext = external ? ' target="_blank" rel="noopener noreferrer"' : '';
      return `<a href="${escapeHtml(href(root, target, external))}"${ext}>${escapeHtml(label)}</a>`;
    })
    .join('');
}

function docsSidebar(root, docsPages, currentSlug) {
  const groups = new Map(DOC_SECTIONS.map((s) => [s, []]));
  for (const p of docsPages) {
    const key = groups.has(p.section) ? p.section : 'Guides';
    groups.get(key).push(p);
  }
  const html = [...groups.entries()]
    .filter(([, pages]) => pages.length > 0)
    .map(
      ([name, pages]) =>
        `<div class="side-group"><p class="side-title">${escapeHtml(name)}</p><ul>${pages
          .map(
            (p) =>
              `<li><a href="${root}${p.slug}/"${p.slug === currentSlug ? ' aria-current="page"' : ''}>${escapeHtml(p.title)}</a></li>`,
          )
          .join('')}</ul></div>`,
    )
    .join('');
  return `<nav class="docs-side" aria-label="Documentation">${html}</nav>`;
}

function tocHtml(headings) {
  const items = headings.filter((h) => h.level === 2 || h.level === 3);
  if (items.length < 3) return '';
  return `<nav class="toc" aria-label="On this page"><p class="side-title">On this page</p><ul>${items
    .map((h) => `<li class="toc-${h.level}"><a href="#${h.id}">${escapeHtml(h.text)}</a></li>`)
    .join('')}</ul></nav>`;
}

function breadcrumbJson(site, page) {
  const parts = page.slug.split('/');
  const items = [{ '@type': 'ListItem', position: 1, name: 'Hush', item: `${site.url}/` }];
  let acc = '';
  parts.forEach((part, idx) => {
    acc += `${part}/`;
    const last = idx === parts.length - 1;
    items.push({
      '@type': 'ListItem',
      position: idx + 2,
      name: last ? page.title : part.replace(/-/g, ' ').replace(/^./, (c) => c.toUpperCase()),
      item: `${site.url}/${acc}`,
    });
  });
  return { '@type': 'BreadcrumbList', itemListElement: items };
}

function jsonLd(site, page) {
  const url = `${site.url}/${page.slug}/`;
  const graph = [breadcrumbJson(site, page)];
  graph.push({
    '@type': page.kind === 'docs' ? 'TechArticle' : 'WebPage',
    headline: page.title,
    name: page.title,
    description: page.description,
    url,
    inLanguage: 'en',
    isPartOf: { '@type': 'WebSite', name: 'Hush', url: `${site.url}/` },
    ...(site.author
      ? {
          author: { '@type': 'Person', name: site.author.name, url: site.author.url },
          publisher: { '@type': 'Person', name: site.author.name, url: site.author.url },
        }
      : { publisher: { '@type': 'Organization', name: 'Hush', url: `${site.url}/` } }),
    ...(page.updated ? { dateModified: page.updated } : {}),
  });
  if (page.faq && page.faq.length) {
    graph.push({
      '@type': 'FAQPage',
      mainEntity: page.faq.map((q) => ({
        '@type': 'Question',
        name: q.question,
        acceptedAnswer: { '@type': 'Answer', text: q.answer },
      })),
    });
  }
  // "<" is escaped so the data can never close the script tag.
  return JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replace(/</g, '\\u003c');
}

function pager(root, prev, next) {
  if (!prev && !next) return '';
  const cell = (p, dir) =>
    p
      ? `<a class="pager-${dir}" href="${root}${p.slug}/"><span>${dir === 'prev' ? 'Previous' : 'Next'}</span>${escapeHtml(p.title)}</a>`
      : '<span></span>';
  return `<nav class="pager" aria-label="Pages in this section">${cell(prev, 'prev')}${cell(next, 'next')}</nav>`;
}

/** The complete HTML document for a generated page. */
export function renderPage({ site, page, html, headings, docsPages = [], prev = null, next = null, extraBody = '' }) {
  const root = page.root;
  const canonical = `${site.url}/${page.slug}/`;
  const title = page.slug === 'docs' ? 'Hush documentation' : `${page.title} · Hush`;
  const isDocs = page.kind === 'docs';
  const toc = tocHtml(headings);
  const draft = page.draft
    ? '<div class="callout callout-warning" role="note"><p class="callout-title">Draft</p><p>This page is a draft prepared without legal review. It is not legal advice and may change before launch. Do not rely on it as a final policy.</p></div>'
    : '';
  const search = isDocs
    ? `<form class="docs-search" role="search"><label class="sr-only" for="docs-search">Search the docs</label><input id="docs-search" type="search" placeholder="Search the docs" autocomplete="off" data-index="${root}search-index.json" data-root="${root}"><div id="docs-results" class="docs-results" hidden></div></form>`
    : '';
  const edit = page.source
    ? `<p class="edit-link"><a href="${site.repo}/edit/main/${page.source}" target="_blank" rel="noopener noreferrer">Suggest a change to this page</a></p>`
    : '';
  const robots = page.noindex ? '<meta name="robots" content="noindex, follow">' : '';
  const analytics = site.analytics ? site.analytics : '';
  // The page's own address, with its trailing slash. Relative links (../site-assets/...) then work even if a host serves
  // /docs/faq without redirecting to /docs/faq/. The 404 page is served at any depth and uses absolute paths instead.
  const base = page.slug === '404' ? '' : `<base href="${escapeHtml(`${site.basePath}${page.slug}/`)}">\n`;

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
${base}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escapeHtml(title)}</title>
<meta name="description" content="${escapeHtml(page.description)}">
${site.author ? `<meta name="author" content="${escapeHtml(site.author.name)}">\n` : ''}${robots}
<link rel="canonical" href="${escapeHtml(canonical)}">
<meta name="theme-color" content="#000000">
<meta name="color-scheme" content="dark">
<link rel="icon" href="${root}favicon.svg" type="image/svg+xml">
<link rel="manifest" href="${root}manifest.webmanifest">
<link rel="alternate" type="application/rss+xml" title="Hush changelog" href="${root}changelog/feed.xml">
<link rel="stylesheet" href="${root}${site.assets.css}">
<meta property="og:type" content="${page.slug === 'docs' ? 'website' : 'article'}">
<meta property="og:site_name" content="Hush">
<meta property="og:title" content="${escapeHtml(page.title)}">
<meta property="og:description" content="${escapeHtml(page.description)}">
<meta property="og:url" content="${escapeHtml(canonical)}">
<meta property="og:image" content="${escapeHtml(site.url)}/og.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="${escapeHtml(page.title)}">
<meta name="twitter:description" content="${escapeHtml(page.description)}">
<meta name="twitter:image" content="${escapeHtml(site.url)}/og.png">
<script type="application/ld+json">${jsonLd(site, page)}</script>
${analytics}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap header-row">
    <a class="brand" href="${root}" aria-label="Hush home">HUSH<span class="dot" aria-hidden="true"></span></a>
    <nav class="primary" aria-label="Main">${headLinks(root, HEADER_LINKS)}</nav>
    <div class="header-cta">
      <a class="btn btn-ghost" href="${site.repo}" target="_blank" rel="noopener noreferrer">GitHub</a>
      <a class="btn" href="${root}app.html">Control panel</a>
    </div>
    <details class="menu">
      <summary aria-label="Open the menu"><span></span><span></span><span></span></summary>
      <nav aria-label="Menu">${headLinks(root, [...HEADER_LINKS, ['Control panel', 'app.html'], ['GitHub', site.repo, true]])}</nav>
    </details>
  </div>
</header>
<div class="wrap layout ${isDocs ? 'layout-docs' : 'layout-article'}">
${isDocs ? docsSidebar(root, docsPages, page.slug) : ''}
<main id="main" class="content" tabindex="-1">
<article>
<p class="eyebrow">[ ${escapeHtml((page.eyebrow || (isDocs ? 'DOCS' : page.title)).toUpperCase())} ]</p>
<h1 class="page-title">${escapeHtml(page.title)}</h1>
<p class="lede">${escapeHtml(page.description)}</p>
${search}
${draft}
${html}
${extraBody}
</article>
${pager(root, prev, next)}
${edit}
</main>
${toc ? `<aside class="toc-col">${toc}</aside>` : ''}
</div>
<footer class="site-footer">
  <div class="wrap">
    <div class="footer-grid">
      ${FOOTER_COLUMNS(site)
        .map(
          (c) =>
            `<div><p class="side-title">${escapeHtml(c.title)}</p><ul>${c.links
              .map(([label, target, external]) => {
                const ext = external ? ' target="_blank" rel="noopener noreferrer"' : '';
                return `<li><a href="${escapeHtml(href(root, target, external))}"${ext}>${escapeHtml(label)}</a></li>`;
              })
              .join('')}</ul></div>`,
        )
        .join('')}
    </div>
    <p class="footer-note">Hush v${escapeHtml(site.version)} · Apache 2.0 · Built by a small team. Hush is pre-1.0 software: read the <a href="${root}docs/limitations/">known limitations</a> before you rely on it.</p>
  </div>
</footer>
<script src="${root}${site.assets.js}" defer></script>
</body>
</html>
`;
}

/** The 404 page. It uses absolute paths from the site's base path because it is served at any depth. */
export function renderNotFound({ site }) {
  const base = site.basePath;
  const page = {
    slug: '404',
    title: 'Page not found',
    description: 'That page does not exist. It may have moved.',
    kind: 'page',
    root: base,
    noindex: true,
    eyebrow: '404',
  };
  const links = [
    ['Documentation', `${base}docs/`],
    ['Control panel', `${base}app.html`],
    ['Home', base],
  ]
    .map(([l, t]) => `<li><a href="${escapeHtml(t)}">${escapeHtml(l)}</a></li>`)
    .join('');
  const html = `<p>Check the address, or start from one of these:</p><ul>${links}</ul>`;
  return renderPage({ site, page, html, headings: [] }).replace(
    /<link rel="canonical"[^>]*>\n/,
    '',
  );
}
