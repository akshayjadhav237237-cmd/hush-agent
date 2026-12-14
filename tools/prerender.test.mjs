// The checks tools/prerender.mjs runs on the landing page's HTML before it goes into dist/index.html.
import assert from 'node:assert/strict';
import test from 'node:test';
import { check } from './prerender.mjs';

const GOOD = `
<div class="v2"><a href="#main-content">Skip to content</a>
<main id="main-content" tabindex="-1">
<section id="hero"><img src="./v2/media/hero-poster.webp" alt="" fetchpriority="high"/><h1>HUSH</h1><p>${'Words. '.repeat(40)}</p></section>
<section id="how"><div aria-hidden="true"></div></section>
<section id="gates"><div aria-hidden="true"></div></section>
<section id="faq"><div aria-hidden="true"></div></section>
</main></div>`;

test('a complete landing page passes', () => {
  assert.deepEqual(check(GOOD), []);
});

test('a page with no headline is refused', () => {
  const problems = check(GOOD.replace('<h1>HUSH</h1>', ''));
  assert.ok(problems.some((p) => p.includes('headline')));
});

test('a page without the poster image is refused, because the browser could not fetch it early', () => {
  const problems = check(GOOD.replaceAll('hero-poster.webp', 'other.webp'));
  assert.ok(problems.some((p) => p.includes('poster')));
});

test('a page missing a section the navigation points at is refused', () => {
  const problems = check(GOOD.replace('id="faq"', 'id="nope"'));
  assert.ok(problems.some((p) => p.includes('navigation')));
});

test('a video in the markup is refused: the browser adds it, so visitors who opt out never download it', () => {
  const problems = check(GOOD.replace('</section>', '<video></video></section>'));
  assert.ok(problems.some((p) => p.includes('<video>')));
});

test('an unfinished Suspense boundary is refused', () => {
  for (const marker of ['<!--$!-->', '<!--$?-->']) {
    const problems = check(GOOD + marker);
    assert.ok(problems.some((p) => p.includes('Suspense')), marker);
  }
});

test('an almost empty result is refused', () => {
  assert.ok(check('<div></div>').length > 0);
});
