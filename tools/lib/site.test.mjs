// Tests for docs search URL sanitization in site/assets/site.js. Run with: npm run test:site
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SITE_JS = readFileSync(join(ROOT, 'site', 'assets', 'site.js'), 'utf8');

async function runDocsSearch({
  rootAttr = '../../',
  indexAttr = '../../search-index.json',
  query = 'guide',
  entries = [],
  locationHref = 'https://example.com/docs/getting-started/',
  baseURI = 'https://example.com/docs/getting-started/',
}) {
  const listeners = {};
  const results = [];
  let fetchedUrl = null;

  const input = {
    value: query,
    getAttribute(name) {
      if (name === 'data-root') return rootAttr;
      if (name === 'data-index') return indexAttr;
      return null;
    },
    closest() {
      return null;
    },
    addEventListener(event, fn) {
      listeners[event] = fn;
    },
    blur() {},
  };

  const box = {
    hidden: true,
    set textContent(_v) {
      results.length = 0;
    },
    appendChild(node) {
      results.push(node);
    },
    contains() {
      return false;
    },
  };

  const context = {
    URL,
    String,
    Array,
    encodeURIComponent,
    setTimeout,
    navigator: {},
    window: {
      location: {
        href: locationHref,
        origin: new URL(locationHref).origin,
        protocol: new URL(locationHref).protocol,
      },
    },
    document: {
      baseURI,
      querySelectorAll() {
        return [];
      },
      getElementById(id) {
        if (id === 'docs-search') return input;
        if (id === 'docs-results') return box;
        return null;
      },
      createElement(tag) {
        return {
          tag,
          children: [],
          style: {},
          appendChild(child) {
            this.children.push(child);
          },
        };
      },
      addEventListener() {},
    },
    fetch: async (url) => {
      fetchedUrl = url;
      return { ok: true, json: async () => entries };
    },
  };

  vm.runInNewContext(SITE_JS, context);
  listeners.input();
  await new Promise((resolve) => setTimeout(resolve, 15));
  return { fetchedUrl, results, hidden: box.hidden };
}

test('docs search renders relative same-origin paths and rejects unsafe schemes and external URLs', async () => {
  const { fetchedUrl, results, hidden } = await runDocsSearch({
    entries: [
      { t: 'First run', d: 'guide', x: 'guide', u: 'docs/first-run/' },
      { t: 'JS URL', d: 'guide', x: 'guide', u: 'javascript:alert(1)' },
      { t: 'Data URL', d: 'guide', x: 'guide', u: 'data:text/html,<script>alert(1)</script>' },
      { t: 'VBScript URL', d: 'guide', x: 'guide', u: 'vbscript:msgbox(1)' },
      { t: 'Protocol relative', d: 'guide', x: 'guide', u: '//evil.example/guide' },
      { t: 'External HTTPS', d: 'guide', x: 'guide', u: 'https://evil.example/guide' },
      { t: 'Dot-dot escape', d: 'guide', x: 'guide', u: '../outside/' },
      { t: 'Backslash', d: 'guide', x: 'guide', u: 'docs\\evil\\' },
    ],
  });

  assert.equal(fetchedUrl, '../../search-index.json');
  assert.equal(hidden, false);
  assert.equal(results.length, 1);
  assert.equal(results[0].tag, 'a');
  assert.equal(results[0].href, '../../docs/first-run/');
});

test('docs search sanitizes untrusted data-root and data-index attributes', async () => {
  const { fetchedUrl, results } = await runDocsSearch({
    rootAttr: 'javascript:alert(1)',
    indexAttr: '//evil.example/search-index.json',
    entries: [{ t: 'First run', d: 'guide', x: 'guide', u: 'docs/first-run/' }],
  });

  assert.equal(fetchedUrl, './search-index.json');
  assert.equal(results.length, 1);
  assert.equal(results[0].href, './docs/first-run/');
});
