// Tests for the website's Markdown renderer and page layout. Run with: npm run test:site
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { renderPage } from './layout.mjs';
import { escapeHtml, parseFrontMatter, renderMarkdown, resolveHref, slugify, stripMarkdown } from './markdown.mjs';

test('escapeHtml escapes the characters that matter', () => {
  assert.equal(escapeHtml('<a href="x">&</a>'), '&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;');
});

test('slugify makes GitHub-style heading ids', () => {
  assert.equal(slugify('Getting started!'), 'getting-started');
  assert.equal(slugify('What `leaves` my computer?'), 'what-leaves-my-computer');
  assert.equal(slugify('  A  --  B  '), 'a-b');
  assert.equal(slugify('<<script>Hello</script>>'), 'hello');
  assert.equal(slugify('<scr<script>ipt>Hello</script> <img src=x'), 'ipthello-img-srcx');
  assert.equal(slugify('<<SCRIPT>Title</SCRIPT>>'), 'title');
});

test('parseFrontMatter reads text, numbers and booleans', () => {
  const { data, body } = parseFrontMatter('---\ntitle: "Hello"\norder: 3\ndraft: true\nfaq: false\n---\n# Body\n');
  assert.deepEqual(data, { title: 'Hello', order: 3, draft: true, faq: false });
  assert.equal(body, '# Body\n');
});

test('parseFrontMatter leaves text without a block alone', () => {
  const { data, body } = parseFrontMatter('# Just text');
  assert.deepEqual(data, {});
  assert.equal(body, '# Just text');
});

test('stripMarkdown gives plain text', () => {
  assert.equal(stripMarkdown('## Hello **world**, see [docs](/docs/) and `code`.'), 'Hello world, see docs and code.');
});

test('headings get ids, and repeated headings get unique ids', () => {
  const { html, headings } = renderMarkdown('## Install\n\n## Install\n');
  assert.ok(html.includes('<h2 id="install">'));
  assert.ok(html.includes('<h2 id="install-1">'));
  assert.deepEqual(
    headings.map((h) => h.id),
    ['install', 'install-1'],
  );
});

test('raw HTML in a page is escaped, so content can never inject script', () => {
  const { html } = renderMarkdown('Hello <script>alert(1)</script> and <SCRIPT>alert(2)</SCRIPT> world');
  assert.ok(!/<script\b[^>]*>/i.test(html));
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('&lt;SCRIPT&gt;'));
});

test('code spans and fenced code are escaped and kept as written', () => {
  const { html } = renderMarkdown('Use `a < b` here.\n\n```bash\necho "<hi>"\n```\n');
  assert.ok(html.includes('<code>a &lt; b</code>'));
  assert.ok(html.includes('class="language-bash"'));
  assert.ok(html.includes('echo &quot;&lt;hi&gt;&quot;'));
});

test('tables render a header and rows, and an escaped pipe stays inside its cell', () => {
  const { html } = renderMarkdown('| Flag | Meaning |\n| ---- | ------- |\n| `--a\\|b` | does a or b |\n');
  assert.ok(html.includes('<th>Flag</th>'));
  assert.ok(html.includes('<code>--a|b</code>'));
  assert.equal((html.match(/<tr>/g) ?? []).length, 2);
});

test('alerts become callouts', () => {
  const { html } = renderMarkdown('> [!WARNING]\n> Be careful.\n');
  assert.ok(html.includes('callout callout-warning'));
  assert.ok(html.includes('Be careful.'));
});

test('unordered, nested and ordered lists', () => {
  const { html } = renderMarkdown('- one\n- two\n  - inner\n\n1. first\n2. second\n');
  assert.ok(html.includes('<li>one</li>'));
  assert.ok(html.includes('<li>inner</li>'));
  assert.ok(html.includes('<ol><li>first</li><li>second</li></ol>'));
});

test('links to this site become relative to the current page, and outside links open safely', () => {
  const { html } = renderMarkdown('[Docs](/docs/) and [Out](https://example.com) and [Part](#x)', { root: '../../' });
  assert.ok(html.includes('href="../../docs/"'));
  assert.ok(html.includes('href="https://example.com" target="_blank" rel="noopener noreferrer"'));
  assert.ok(html.includes('href="#x"'));
});

test('reference-style links are resolved', () => {
  const { html } = renderMarkdown('See [the guide][g].\n\n[g]: /docs/getting-started/\n', { root: './' });
  assert.ok(html.includes('href="./docs/getting-started/"'));
});

test('repository file links point at GitHub only when a repository address is given', () => {
  assert.deepEqual(resolveHref('docs/X.md', { repoBase: 'https://github.com/o/r' }), {
    href: 'https://github.com/o/r/blob/main/docs/X.md',
    external: true,
  });
  assert.deepEqual(resolveHref('docs/X.md', {}), { href: 'docs/X.md', external: false });
});

const SITE = {
  name: 'Hush',
  url: 'https://example.com',
  basePath: '/',
  version: '0.0.0',
  repo: 'https://github.com/o/r',
  assets: { css: 'site-assets/site.abc.css', js: 'site-assets/site.abc.js' },
  analytics: '',
};

const PAGE = {
  slug: 'docs/example',
  title: 'Example',
  description: 'An example page.',
  kind: 'docs',
  section: 'Guides',
  order: 1,
  draft: false,
  noindex: false,
  updated: '',
  eyebrow: '',
  hub: false,
  faq: null,
  source: 'site/docs/example.md',
  body: '',
  root: '../../',
};

test('a generated page has its own base address, a canonical link and no inline script code', () => {
  const html = renderPage({ site: SITE, page: PAGE, html: '<p>Hi</p>', headings: [], docsPages: [PAGE] });
  assert.ok(html.includes('<base href="/docs/example/">'));
  assert.ok(html.includes('<link rel="canonical" href="https://example.com/docs/example/">'));
  // The only script elements are structured data and the one external file, so a strict Content-Security-Policy works.
  const scripts = [...html.matchAll(/<script\b[^>]*>/gi)].map((m) => m[0]);
  assert.equal(scripts.length, 2);
  assert.equal([...html.matchAll(/<\/script\b[^>]*>/gi)].length, 2);
  assert.ok(scripts.every((tag) => /type="application\/ld\+json"/i.test(tag) || /\bsrc="/i.test(tag)));
  assert.ok(!/\son[a-z]+="/i.test(html));
});

test('a draft page shows a visible draft notice', () => {
  const html = renderPage({ site: SITE, page: { ...PAGE, draft: true }, html: '', headings: [], docsPages: [PAGE] });
  assert.ok(html.includes('This page is a draft'));
});

test('a page marked noindex says so to search engines', () => {
  const html = renderPage({ site: SITE, page: { ...PAGE, noindex: true }, html: '', headings: [], docsPages: [PAGE] });
  assert.ok(html.includes('<meta name="robots" content="noindex, follow">'));
});
