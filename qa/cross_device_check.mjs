import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const DEFAULT_BASE_URL = 'http://localhost:4175';

const PAGES = [
  { name: 'landing', path: '/' },
  { name: 'docs-index', path: '/docs/' },
  { name: 'docs-getting-started', path: '/docs/getting-started/' },
  { name: 'security', path: '/security/' },
  { name: 'dashboard', path: '/app.html?demo=1' },
];

const VIEWPORTS = [
  { width: 320, height: 720 },
  { width: 360, height: 740 },
  { width: 390, height: 844 },
  { width: 430, height: 880 },
  { width: 600, height: 800 },
  { width: 768, height: 900 },
  { width: 820, height: 900 },
  { width: 1024, height: 768 },
  { width: 1180, height: 820 },
  { width: 1280, height: 720 },
  { width: 1366, height: 768 },
  { width: 1440, height: 900 },
  { width: 1536, height: 864 },
  { width: 1920, height: 1080 },
  { width: 2560, height: 1440 },
];

const PHONE_WIDTHS = new Set([320, 360, 390, 430]);
const REDUCED_MOTION_PAGES = [
  { name: 'landing', path: '/' },
  { name: 'docs-index', path: '/docs/' },
  { name: 'dashboard', path: '/app.html?demo=1' },
];
const REDUCED_MOTION_VIEWPORTS = [
  { width: 390, height: 844 },
  { width: 1280, height: 720 },
];

function parseArgs(argv) {
  const args = {
    baseUrl: process.env.BASE_URL || DEFAULT_BASE_URL,
    out: path.resolve('qa', 'cross_device_results.json'),
    shotsDir: null,
    channel: process.env.PW_CHANNEL || null,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--base-url' && argv[i + 1]) {
      args.baseUrl = argv[++i];
    } else if (a.startsWith('--base-url=')) {
      args.baseUrl = a.slice('--base-url='.length);
    } else if (a === '--out' && argv[i + 1]) {
      args.out = path.resolve(argv[++i]);
    } else if (a.startsWith('--out=')) {
      args.out = path.resolve(a.slice('--out='.length));
    } else if (a === '--shots-dir' && argv[i + 1]) {
      args.shotsDir = path.resolve(argv[++i]);
    } else if (a.startsWith('--shots-dir=')) {
      args.shotsDir = path.resolve(a.slice('--shots-dir='.length));
    } else if (a === '--channel' && argv[i + 1]) {
      args.channel = argv[++i];
    } else if (a.startsWith('--channel=')) {
      args.channel = a.slice('--channel='.length);
    }
  }
  args.baseUrl = args.baseUrl.replace(/\/+$/, '');
  return args;
}

async function launchBrowser(requestedChannel) {
  if (requestedChannel) {
    return chromium.launch({ channel: requestedChannel });
  }
  try {
    return await chromium.launch();
  } catch (err) {
    for (const ch of ['chrome', 'msedge']) {
      try {
        return await chromium.launch({ channel: ch });
      } catch {
        // try next installed channel
      }
    }
    throw err;
  }
}

function attachIssueListeners(page, label, collector) {
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      collector.consoleErrors.push({ where: label, text });
    }
  });
  page.on('pageerror', (err) => {
    collector.pageErrors.push({ where: label, message: String(err?.message || err) });
  });
  page.on('response', (res) => {
    if (res.status() >= 400) {
      collector.httpErrors.push({
        where: label,
        status: res.status(),
        url: res.url(),
        resourceType: res.request().resourceType(),
      });
    }
  });
  page.on('requestfailed', (req) => {
    const errText = req.failure()?.errorText || 'unknown';
    // Ignore aborted media downloads caused by closing pages quickly
    if (errText === 'net::ERR_ABORTED') return;
    collector.failedRequests.push({
      where: label,
      url: req.url(),
      resourceType: req.resourceType(),
      errorText: errText,
    });
  });
}

async function waitAndSettle(page) {
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) {
      await document.fonts.ready;
    }
  });
  await page.waitForTimeout(250);
}

async function runDomAudit(page, isPhone) {
  return page.evaluate((checkTapTargets) => {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const docScrollW = document.documentElement.scrollWidth;
    const bodyScrollW = document.body ? document.body.scrollWidth : 0;

    function shortSelector(el) {
      if (!el || el.nodeType !== 1) return '';
      if (el.id) return `#${el.id}`;
      const tag = el.tagName.toLowerCase();
      const aria = el.getAttribute('aria-label');
      if (aria) return `${tag}[aria-label="${aria.slice(0, 40)}"]`;
      const cls =
        typeof el.className === 'string'
          ? el.className
              .trim()
              .split(/\s+/)
              .filter((c) => c && c.length < 32 && !c.includes('[') && !c.includes('/'))
              .slice(0, 3)
              .join('.')
          : '';
      const parent = el.parentElement;
      const parentTag = parent && parent.tagName ? parent.tagName.toLowerCase() : '';
      const prefix = parent?.id ? `#${parent.id} > ` : parentTag && parentTag !== 'body' ? `${parentTag} > ` : '';
      return `${prefix}${tag}${cls ? `.${cls}` : ''}`;
    }

    function shortText(el) {
      return (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 48);
    }

    function isHiddenByStyle(el) {
      let cur = el;
      while (cur && cur.nodeType === 1) {
        if (cur.hidden) return true;
        const st = getComputedStyle(cur);
        if (st.display === 'none' || st.visibility === 'hidden' || st.visibility === 'collapse') return true;
        const op = parseFloat(st.opacity);
        if (!Number.isNaN(op) && op <= 0.02) return true;
        // sr-only detection
        if (st.position === 'absolute' || st.position === 'fixed') {
          const r = cur.getBoundingClientRect();
          if (r.width <= 2 && r.height <= 2 && (st.overflow === 'hidden' || st.clip !== 'auto' || st.clipPath !== 'none')) {
            return true;
          }
        }
        cur = cur.parentElement;
      }
      return false;
    }

    function isInsideClosedDetails(el) {
      let cur = el.parentElement;
      while (cur && cur.nodeType === 1) {
        if (cur.tagName === 'DETAILS' && !cur.open) {
          // Only summary child directly inside closed details is visible
          let direct = el;
          let inSummary = false;
          while (direct && direct !== cur) {
            if (direct.tagName === 'SUMMARY' && direct.parentElement === cur) {
              inSummary = true;
              break;
            }
            direct = direct.parentElement;
          }
          if (!inSummary) return true;
        }
        cur = cur.parentElement;
      }
      return false;
    }

    function isAriaHiddenDecorative(el) {
      let cur = el;
      while (cur && cur.nodeType === 1) {
        if (cur.getAttribute('aria-hidden') === 'true') return true;
        cur = cur.parentElement;
      }
      return false;
    }

    function isScrollableX(el) {
      const st = getComputedStyle(el);
      return (st.overflowX === 'auto' || st.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 1;
    }

    function isInsideScrollableX(el) {
      let cur = el.parentElement;
      while (cur && cur !== document.documentElement && cur !== document.body) {
        if (isScrollableX(cur)) return cur;
        cur = cur.parentElement;
      }
      return null;
    }

    function visibleClipBox(el) {
      let left = -Infinity;
      let right = Infinity;
      let top = -Infinity;
      let bottom = Infinity;
      let cur = el.parentElement;
      while (cur && cur !== document.documentElement) {
        const st = getComputedStyle(cur);
        const cx = st.overflowX;
        const cy = st.overflowY;
        const cr = cur.getBoundingClientRect();
        if (cx === 'hidden' || cx === 'clip' || cx === 'auto' || cx === 'scroll') {
          left = Math.max(left, cr.left);
          right = Math.min(right, cr.right);
        }
        if (cy === 'hidden' || cy === 'clip' || cy === 'auto' || cy === 'scroll') {
          top = Math.max(top, cr.top);
          bottom = Math.min(bottom, cr.bottom);
        }
        cur = cur.parentElement;
      }
      return { left, right, top, bottom };
    }

    function intersectRects(a, b) {
      const left = Math.max(a.left, b.left);
      const right = Math.min(a.right, b.right);
      const top = Math.max(a.top, b.top);
      const bottom = Math.min(a.bottom, b.bottom);
      if (right <= left || bottom <= top) return null;
      return { left, right, top, bottom, width: right - left, height: bottom - top };
    }

    // 1. Horizontal overflow offenders
    const overflowOffenders = [];
    if (docScrollW > vw + 1) {
      for (const el of document.querySelectorAll('*')) {
        if (el === document.documentElement || el === document.body) continue;
        if (isHiddenByStyle(el) || isInsideClosedDetails(el)) continue;
        if (isInsideScrollableX(el)) continue;
        const st = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        // Skip decorative full-bleed aria-hidden elements clipped by an ancestor
        const clip = visibleClipBox(el);
        const effRight = Math.min(r.right, clip.right);
        const effLeft = Math.max(r.left, clip.left);
        if (effRight > vw + 1 || effLeft < -1) {
          if (st.pointerEvents === 'none' && isAriaHiddenDecorative(el)) continue;
          overflowOffenders.push({
            selector: shortSelector(el),
            text: shortText(el),
            left: Math.round(r.left * 10) / 10,
            right: Math.round(r.right * 10) / 10,
            effLeft: Math.round(effLeft * 10) / 10,
            effRight: Math.round(effRight * 10) / 10,
          });
        }
      }
    }

    // 2. Overlapping visible text (using exact glyph line rects via Range)
    const textEntries = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
        const el = node.parentElement;
        if (!el) return NodeFilter.FILTER_REJECT;
        if (el.closest('script, style, noscript, svg, template')) return NodeFilter.FILTER_REJECT;
        if (isInsideClosedDetails(el) || isHiddenByStyle(el) || isAriaHiddenDecorative(el)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      },
    });

    function blockContainer(el) {
      let cur = el;
      while (cur && cur !== document.body) {
        const d = getComputedStyle(cur).display;
        if (d !== 'inline' && d !== 'contents') return cur;
        cur = cur.parentElement;
      }
      return document.body;
    }

    function isFixedOrSticky(el) {
      let cur = el;
      while (cur && cur !== document.body) {
        const p = getComputedStyle(cur).position;
        if (p === 'fixed' || p === 'sticky') return true;
        cur = cur.parentElement;
      }
      return false;
    }

    function isInteractiveOrInlineRun(aEl, bEl) {
      // Same block container and both are inline flow descendants inside it
      if (blockContainer(aEl) === blockContainer(bEl)) {
        const da = getComputedStyle(aEl).display;
        const db = getComputedStyle(bEl).display;
        if (da === 'inline' || db === 'inline') return true;
      }
      return false;
    }

    let node;
    while ((node = walker.nextNode())) {
      const el = node.parentElement;
      const range = document.createRange();
      range.selectNodeContents(node);
      const rawRects = Array.from(range.getClientRects()).filter((r) => r.width >= 2 && r.height >= 2);
      if (!rawRects.length) continue;
      const clip = visibleClipBox(el);
      const fontSize = parseFloat(getComputedStyle(el).fontSize) || 14;
      // Slightly inset vertically to ignore harmless font-box leading overlap (ascender/descender boxes)
      const vInset = Math.min(2, fontSize * 0.12);
      for (const rr of rawRects) {
        const tightened = {
          left: rr.left + 0.5,
          right: rr.right - 0.5,
          top: rr.top + vInset,
          bottom: rr.bottom - vInset,
        };
        if (tightened.right <= tightened.left || tightened.bottom <= tightened.top) continue;
        const vis = intersectRects(tightened, clip);
        if (!vis || vis.width < 2 || vis.height < 2) continue;
        textEntries.push({
          el,
          text: node.nodeValue.replace(/\s+/g, ' ').trim().slice(0, 40),
          rect: vis,
          isFixed: isFixedOrSticky(el),
        });
      }
    }

    const overlaps = [];
    const seenOverlapPairs = new Set();
    for (let i = 0; i < textEntries.length; i += 1) {
      const a = textEntries[i];
      for (let j = i + 1; j < textEntries.length; j += 1) {
        const b = textEntries[j];
        // Fast vertical reject
        if (b.rect.top >= a.rect.bottom || a.rect.top >= b.rect.bottom) continue;
        if (b.rect.left >= a.rect.right || a.rect.left >= b.rect.right) continue;
        if (a.el === b.el) continue;
        if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
        if (isInteractiveOrInlineRun(a.el, b.el)) continue;
        // Skip overlaps purely involving fixed/sticky skip-links or offscreen navs already caught
        const inter = intersectRects(a.rect, b.rect);
        if (!inter) continue;
        // Require non-trivial overlap (at least 3px wide AND 4px tall)
        if (inter.width < 3 || inter.height < 4) continue;
        const key = `${shortSelector(a.el)}|${a.text}||${shortSelector(b.el)}|${b.text}`;
        if (seenOverlapPairs.has(key)) continue;
        seenOverlapPairs.add(key);
        const aElRect = a.el.getBoundingClientRect();
        const bElRect = b.el.getBoundingClientRect();
        const boxInter = intersectRects(aElRect, bElRect);
        overlaps.push({
          a: {
            selector: shortSelector(a.el),
            text: a.text,
            rect: { l: Math.round(a.rect.left), t: Math.round(a.rect.top), r: Math.round(a.rect.right), b: Math.round(a.rect.bottom) },
            fontSize: Math.round(parseFloat(getComputedStyle(a.el).fontSize) * 10) / 10,
            lineHeight: getComputedStyle(a.el).lineHeight,
          },
          b: {
            selector: shortSelector(b.el),
            text: b.text,
            rect: { l: Math.round(b.rect.left), t: Math.round(b.rect.top), r: Math.round(b.rect.right), b: Math.round(b.rect.bottom) },
            fontSize: Math.round(parseFloat(getComputedStyle(b.el).fontSize) * 10) / 10,
            lineHeight: getComputedStyle(b.el).lineHeight,
          },
          overlapW: Math.round(inter.width * 10) / 10,
          overlapH: Math.round(inter.height * 10) / 10,
          elementBoxesOverlap: Boolean(boxInter && boxInter.width >= 2 && boxInter.height >= 2),
        });
      }
    }

    // 3. Clipped off-screen horizontally (viewport edge OR inside overflow-hidden/clip parent)
    const clipped = [];
    const seenClipped = new Set();
    const clipCandidates = document.querySelectorAll(
      'a, button, input, select, textarea, summary, h1, h2, h3, h4, h5, h6, p, li, nav, header, footer, [role="button"], [role="tab"], [role="alert"], [role="status"], code, pre, table, blockquote'
    );
    for (const el of clipCandidates) {
      if (isHiddenByStyle(el) || isInsideClosedDetails(el) || isAriaHiddenDecorative(el)) continue;
      if (isInsideScrollableX(el)) continue;
      const st = getComputedStyle(el);
      if (st.pointerEvents === 'none') continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      // Ignore skip-links parked off-top
      if (r.bottom <= 0 && el.classList.contains('skip')) continue;

      let reason = null;
      if (r.right > vw + 1) reason = `viewport-right(${Math.round(r.right)}>${vw})`;
      else if (r.left < -1) reason = `viewport-left(${Math.round(r.left)}<0)`;
      else {
        // Check immediate clipping ancestors
        let anc = el.parentElement;
        while (anc && anc !== document.documentElement) {
          const ast = getComputedStyle(anc);
          if (ast.overflowX === 'hidden' || ast.overflowX === 'clip') {
            const ar = anc.getBoundingClientRect();
            if (r.right > ar.right + 1.5 && ar.width > 2) {
              reason = `parent-right(${shortSelector(anc)}:${Math.round(r.right)}>${Math.round(ar.right)})`;
              break;
            }
            if (r.left < ar.left - 1.5 && ar.width > 2) {
              reason = `parent-left(${shortSelector(anc)}:${Math.round(r.left)}<${Math.round(ar.left)})`;
              break;
            }
          }
          anc = anc.parentElement;
        }
      }

      if (reason) {
        const key = `${shortSelector(el)}|${reason}`;
        if (seenClipped.has(key)) continue;
        seenClipped.add(key);
        clipped.push({
          selector: shortSelector(el),
          text: shortText(el),
          reason,
          rect: { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), width: Math.round(r.width) },
        });
      }
    }

    // 4. Tap targets < 44x44px (phone widths)
    const tapTargets = { controls: [], inlineProse: [] };
    if (checkTapTargets) {
      const interactives = document.querySelectorAll(
        'a[href], button, input, select, textarea, summary, [role="button"], [role="link"], [role="tab"]'
      );
      for (const el of interactives) {
        if (isHiddenByStyle(el) || isInsideClosedDetails(el)) continue;
        if (el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true') continue;
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        // Skip hidden skip-to-content links sitting above viewport
        if (r.bottom <= 0 && (el.classList.contains('skip') || /skip/i.test(el.textContent || ''))) continue;

        if (r.width < 44 || r.height < 44) {
          const st = getComputedStyle(el);
          const parent = el.parentElement;
          const parentTag = parent ? parent.tagName.toLowerCase() : '';
          const isProseTag = ['p', 'li', 'td', 'th', 'dd', 'dt', 'blockquote', 'small', 'figcaption'].includes(parentTag);
          const isInlineLink =
            el.tagName === 'A' &&
            st.display === 'inline' &&
            isProseTag &&
            !el.closest('nav, header, footer, .card-grid, .pager, .docs-results');
          // Also check if parent has non-whitespace text outside this link
          let hasSiblingText = false;
          if (isInlineLink && parent) {
            for (const ch of parent.childNodes) {
              if (ch !== el && ch.nodeType === 3 && ch.nodeValue && ch.nodeValue.trim().length > 0) {
                hasSiblingText = true;
                break;
              }
            }
          }
          const entry = {
            selector: shortSelector(el),
            tag: el.tagName.toLowerCase(),
            text: shortText(el) || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '',
            width: Math.round(r.width * 10) / 10,
            height: Math.round(r.height * 10) / 10,
          };
          if (isInlineLink && hasSiblingText) {
            tapTargets.inlineProse.push(entry);
          } else {
            tapTargets.controls.push(entry);
          }
        }
      }
    }

    // Extra diagnostic: nav wrapping / hero overlap explicit check
    const heroH1 = document.querySelector('#hero h1');
    const heroP = document.querySelector('#hero p');
    const heroCta = document.querySelector('#hero a[href]:not([aria-label="Hush Home"])');
    let heroCheck = null;
    if (heroH1) {
      const h1r = heroH1.getBoundingClientRect();
      const pr = heroP ? heroP.getBoundingClientRect() : null;
      const cr = heroCta ? heroCta.getBoundingClientRect() : null;
      heroCheck = {
        h1OverlapsP: Boolean(pr && intersectRects(h1r, pr)),
        h1OverlapsCta: Boolean(cr && intersectRects(h1r, cr)),
        pOverlapsCta: Boolean(pr && cr && intersectRects(pr, cr)),
      };
    }

    // Check top nav wrapping via vertical center spread (>10px indicates multiple rows)
    const navLinks = Array.from(document.querySelectorAll('nav[aria-label="Main Navigation"] a, nav[aria-label="Sections"] button, header .primary a')).filter(
      (el) => !isHiddenByStyle(el)
    );
    const navCenters = navLinks.map((el) => {
      const r = el.getBoundingClientRect();
      return r.top + r.height / 2;
    });
    const navSpread = navCenters.length > 1 ? Math.max(...navCenters) - Math.min(...navCenters) : 0;
    const navRowCount = navSpread > 10 ? 2 : navLinks.length > 0 ? 1 : 0;

    return {
      viewport: { vw, vh },
      scrollY: Math.round(window.scrollY),
      docScrollW,
      bodyScrollW,
      hasHorizontalOverflow: docScrollW > vw + 1,
      overflowOffenders: overflowOffenders.slice(0, 15),
      overlapCount: overlaps.length,
      overlaps: overlaps.slice(0, 20),
      clippedCount: clipped.length,
      clipped: clipped.slice(0, 20),
      tapTargets,
      heroCheck,
      navItemCount: navLinks.length,
      navRowCount,
      navCenterSpreadPx: Math.round(navSpread * 10) / 10,
    };
  }, isPhone);
}

async function testMobileMenu(browser, baseUrl, pageSpec, issues) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const label = `mobile-menu:${pageSpec.path}@390`;
  attachIssueListeners(page, label, issues);

  await page.goto(`${baseUrl}${pageSpec.path}`, { waitUntil: 'networkidle' });
  await waitAndSettle(page);

  let result = { page: pageSpec.path, menuFound: false };

  // Pattern A: Landing page accessible dialog
  const landingTrigger = page.locator('button[aria-controls="mobile-nav-dialog"]');
  if ((await landingTrigger.count()) > 0 && (await landingTrigger.first().isVisible())) {
    const triggerBox = await landingTrigger.first().boundingBox();
    await landingTrigger.first().click();
    await page.waitForTimeout(150);

    const dialog = page.locator('#mobile-nav-dialog');
    const opened = await dialog.isVisible();
    const expandedAfterOpen = await landingTrigger.first().getAttribute('aria-expanded');
    const initialFocus = await page.evaluate(() => {
      const ae = document.activeElement;
      return ae ? { tag: ae.tagName.toLowerCase(), label: ae.getAttribute('aria-label') || ae.textContent?.trim() || '', inDialog: Boolean(ae.closest('#mobile-nav-dialog')) } : null;
    });

    const focusCount = await page.evaluate(() => {
      const d = document.getElementById('mobile-nav-dialog');
      if (!d) return 0;
      return d.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])').length;
    });

    const tabTrace = [];
    let escapedFocus = false;
    let wrappedForward = false;
    const firstLabel = initialFocus?.label || '';
    for (let i = 0; i < focusCount + 2; i += 1) {
      await page.keyboard.press('Tab');
      const cur = await page.evaluate(() => {
        const ae = document.activeElement;
        return ae ? { tag: ae.tagName.toLowerCase(), label: (ae.getAttribute('aria-label') || ae.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 32), inDialog: Boolean(ae.closest('#mobile-nav-dialog')) } : null;
      });
      tabTrace.push(cur);
      if (!cur || !cur.inDialog) escapedFocus = true;
      if (i >= focusCount - 1 && cur && cur.inDialog && cur.label === firstLabel) wrappedForward = true;
    }

    // Focus first item explicitly then test Shift+Tab wrap
    await page.evaluate(() => {
      const d = document.getElementById('mobile-nav-dialog');
      const first = d?.querySelector('button, [href]');
      if (first) first.focus();
    });
    await page.keyboard.press('Shift+Tab');
    const afterShiftTab = await page.evaluate(() => {
      const ae = document.activeElement;
      return ae ? { tag: ae.tagName.toLowerCase(), label: (ae.getAttribute('aria-label') || ae.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 32), inDialog: Boolean(ae.closest('#mobile-nav-dialog')) } : null;
    });
    const wrappedBackward = Boolean(afterShiftTab && afterShiftTab.inDialog);

    await page.keyboard.press('Escape');
    await page.waitForTimeout(100);
    const closedOnEscape = !(await dialog.isVisible());
    const expandedAfterClose = await landingTrigger.first().getAttribute('aria-expanded');
    const focusRestored = await page.evaluate(() => {
      const ae = document.activeElement;
      return Boolean(ae && ae.getAttribute('aria-controls') === 'mobile-nav-dialog');
    });

    result = {
      page: pageSpec.path,
      kind: 'dialog',
      menuFound: true,
      triggerSize: triggerBox ? { w: Math.round(triggerBox.width * 10) / 10, h: Math.round(triggerBox.height * 10) / 10 } : null,
      opened,
      expandedAfterOpen,
      initialFocus,
      focusableCount: focusCount,
      escapedFocus,
      wrappedForward,
      wrappedBackward,
      afterShiftTab,
      closedOnEscape,
      expandedAfterClose,
      focusRestored,
      tabTrace,
    };
  } else {
    // Pattern B: Static docs <details class="menu">
    const detailsMenu = page.locator('details.menu');
    if ((await detailsMenu.count()) > 0 && (await detailsMenu.first().isVisible())) {
      const summary = detailsMenu.locator('summary');
      const triggerBox = await summary.boundingBox();
      await summary.click();
      await page.waitForTimeout(100);
      const opened = await detailsMenu.evaluate((d) => d.open);
      const navVisible = await detailsMenu.locator('nav').isVisible();
      const linkCount = await detailsMenu.locator('nav a').count();

      let escapedFocus = false;
      const tabTrace = [];
      for (let i = 0; i < linkCount + 2; i += 1) {
        await page.keyboard.press('Tab');
        const cur = await page.evaluate(() => {
          const ae = document.activeElement;
          return ae ? { tag: ae.tagName.toLowerCase(), text: (ae.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 32), inMenu: Boolean(ae.closest('details.menu')) } : null;
        });
        tabTrace.push(cur);
        if (!cur || !cur.inMenu) escapedFocus = true;
      }

      // Focus summary again or a link inside, then press Escape
      await detailsMenu.locator('nav a').first().focus();
      await page.keyboard.press('Escape');
      await page.waitForTimeout(100);
      const closedOnEscape = !(await detailsMenu.evaluate((d) => d.open));
      const focusRestored = await page.evaluate(() => {
        const ae = document.activeElement;
        return Boolean(ae && ae.tagName === 'SUMMARY' && ae.closest('details.menu'));
      });

      result = {
        page: pageSpec.path,
        kind: 'details',
        menuFound: true,
        triggerSize: triggerBox ? { w: Math.round(triggerBox.width * 10) / 10, h: Math.round(triggerBox.height * 10) / 10 } : null,
        opened,
        navVisible,
        focusableCount: linkCount,
        escapedFocus,
        closedOnEscape,
        focusRestored,
        tabTrace,
      };
    }
  }

  await ctx.close();
  return result;
}

async function testReducedMotion(browser, baseUrl, issues) {
  const results = [];
  for (const pageSpec of REDUCED_MOTION_PAGES) {
    for (const vp of REDUCED_MOTION_VIEWPORTS) {
      const ctx = await browser.newContext({
        viewport: vp,
        deviceScaleFactor: 1,
        reducedMotion: 'reduce',
      });
      const page = await ctx.newPage();
      const label = `reduced-motion:${pageSpec.path}@${vp.width}`;
      attachIssueListeners(page, label, issues);

      const mediaRequests = [];
      page.on('request', (req) => {
        const url = req.url();
        if (/\.(mp4|webm)(\?|$)/i.test(url)) {
          mediaRequests.push(url);
        }
      });

      await page.goto(`${baseUrl}${pageSpec.path}`, { waitUntil: 'networkidle' });
      await waitAndSettle(page);

      const info = await page.evaluate(() => {
        const videos = Array.from(document.querySelectorAll('video')).map((v) => ({
          src: v.currentSrc || v.getAttribute('src') || '',
          poster: v.getAttribute('poster') || '',
          paused: v.paused,
        }));
        const posterImgs = Array.from(document.querySelectorAll('img')).map((img) => ({
          src: img.getAttribute('src') || '',
          alt: img.alt || '',
          loading: img.getAttribute('loading') || 'auto',
          complete: img.complete,
          naturalWidth: img.naturalWidth,
          naturalHeight: img.naturalHeight,
        }));
        return {
          prefersReducedMotion: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
          videoCount: videos.length,
          videos,
          posterImgs,
          htmlScrollBehavior: getComputedStyle(document.documentElement).scrollBehavior,
        };
      });

      results.push({
        page: pageSpec.name,
        path: pageSpec.path,
        viewport: `${vp.width}x${vp.height}`,
        ...info,
        videoRequests: mediaRequests,
      });

      await ctx.close();
    }
  }
  return results;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const shotsDir = args.shotsDir;
  if (shotsDir) fs.mkdirSync(shotsDir, { recursive: true });
  fs.mkdirSync(path.dirname(args.out), { recursive: true });

  const browser = await launchBrowser(args.channel);
  const issues = {
    consoleErrors: [],
    pageErrors: [],
    httpErrors: [],
    failedRequests: [],
  };

  const matrix = [];
  const shotsTaken = [];
  const shotsPerPage = new Map();

  try {
    for (const pageSpec of PAGES) {
      for (const vp of VIEWPORTS) {
        const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 });
        const page = await ctx.newPage();
        const label = `${pageSpec.name}@${vp.width}x${vp.height}`;
        attachIssueListeners(page, label, issues);

        // Track before-scroll and after-scroll? First load at scrollY=0 so hero/sticky checks match initial paint.
        const resp = await page.goto(`${args.baseUrl}${pageSpec.path}`, { waitUntil: 'networkidle', timeout: 30000 });
        await waitAndSettle(page);

        const isPhone = PHONE_WIDTHS.has(vp.width);
        const topAudit = await runDomAudit(page, isPhone);

        // Scroll through once using instant jumps so scroll-behavior: smooth never leaves the page mid-scroll
        await page.evaluate(async () => {
          const h = document.body.scrollHeight;
          for (let y = 0; y <= h; y += Math.max(400, window.innerHeight)) {
            window.scrollTo({ top: y, behavior: 'instant' });
            await new Promise((r) => setTimeout(r, 80));
          }
          window.scrollTo({ top: 0, behavior: 'instant' });
          await new Promise((r) => setTimeout(r, 200));
        });
        await waitAndSettle(page);

        const postScrollAudit = await runDomAudit(page, isPhone);

        // Merge findings conservatively: prefer postScrollAudit (reveals settled), union any unique top-only overlaps
        const mergedOverlaps = [...postScrollAudit.overlaps];
        const seenOv = new Set(mergedOverlaps.map((o) => `${o.a.selector}|${o.a.text}||${o.b.selector}|${o.b.text}`));
        for (const o of topAudit.overlaps) {
          const k = `${o.a.selector}|${o.a.text}||${o.b.selector}|${o.b.text}`;
          if (!seenOv.has(k)) {
            mergedOverlaps.push(o);
            seenOv.add(k);
          }
        }

        const record = {
          page: pageSpec.name,
          path: pageSpec.path,
          status: resp ? resp.status() : 0,
          width: vp.width,
          height: vp.height,
          scrollY: postScrollAudit.scrollY,
          docScrollW: postScrollAudit.docScrollW,
          hasHorizontalOverflow: topAudit.hasHorizontalOverflow || postScrollAudit.hasHorizontalOverflow,
          overflowOffenders: postScrollAudit.overflowOffenders.length ? postScrollAudit.overflowOffenders : topAudit.overflowOffenders,
          overlapCount: mergedOverlaps.length,
          overlaps: mergedOverlaps,
          clippedCount: postScrollAudit.clippedCount,
          clipped: postScrollAudit.clipped,
          tapTargets: postScrollAudit.tapTargets,
          heroCheck: topAudit.heroCheck,
          navItemCount: topAudit.navItemCount,
          navRowCount: topAudit.navRowCount,
          navCenterSpreadPx: topAudit.navCenterSpreadPx,
        };
        matrix.push(record);

        // Save compact JPEG screenshot only if --shots-dir passed and a real defect appeared on this combo
        const hasRealBoxOverlap = record.overlaps.some((o) => o.elementBoxesOverlap);
        const pageShotCount = shotsPerPage.get(pageSpec.name) || 0;
        if (
          shotsDir &&
          shotsTaken.length < 10 &&
          pageShotCount < 2 &&
          (record.hasHorizontalOverflow || hasRealBoxOverlap || record.clippedCount > 0)
        ) {
          const fileName = `defect-${pageSpec.name}-${vp.width}.jpg`;
          const outPath = path.join(shotsDir, fileName);
          if (!record.hasHorizontalOverflow && record.clippedCount === 0 && hasRealBoxOverlap) {
            const firstOv = record.overlaps.find((o) => o.elementBoxesOverlap);
            if (firstOv?.b?.rect?.t > vp.height - 60) {
              await page.evaluate((y) => window.scrollTo({ top: Math.max(0, y - 160), behavior: 'instant' }), firstOv.b.rect.t);
              await page.waitForTimeout(100);
            }
          }
          await page.screenshot({ path: outPath, type: 'jpeg', quality: 65, fullPage: false });
          shotsPerPage.set(pageSpec.name, pageShotCount + 1);
          shotsTaken.push({ file: outPath, reason: { overflow: record.hasHorizontalOverflow, realBoxOverlap: hasRealBoxOverlap, overlaps: record.overlapCount, clipped: record.clippedCount } });
        }

        await ctx.close();
      }
    }

    const mobileMenus = [
      await testMobileMenu(browser, args.baseUrl, { name: 'landing', path: '/' }, issues),
      await testMobileMenu(browser, args.baseUrl, { name: 'docs-index', path: '/docs/' }, issues),
      await testMobileMenu(browser, args.baseUrl, { name: 'docs-getting-started', path: '/docs/getting-started/' }, issues),
      await testMobileMenu(browser, args.baseUrl, { name: 'security', path: '/security/' }, issues),
    ];

    const reducedMotion = await testReducedMotion(browser, args.baseUrl, issues);

    // Deduplicate error logs
    function dedupe(arr, keyFn) {
      const map = new Map();
      for (const item of arr) {
        const k = keyFn(item);
        if (!map.has(k)) {
          map.set(k, { ...item, occurrences: [item.where] });
        } else {
          const cur = map.get(k);
          if (!cur.occurrences.includes(item.where)) cur.occurrences.push(item.where);
        }
      }
      return Array.from(map.values()).map(({ where, ...rest }) => ({ ...rest, count: rest.occurrences.length }));
    }

    const summary = {
      baseUrl: args.baseUrl,
      timestamp: new Date().toISOString(),
      pages: PAGES.map((p) => p.path),
      widths: VIEWPORTS.map((v) => v.width),
      perPageSummary: PAGES.map((p) => {
        const rows = matrix.filter((r) => r.page === p.name);
        return {
          page: p.name,
          path: p.path,
          widthsChecked: rows.length,
          overflowWidths: rows.filter((r) => r.hasHorizontalOverflow).map((r) => r.width),
          overlapWidths: rows.filter((r) => r.overlapCount > 0).map((r) => `${r.width}(${r.overlapCount}${r.overlaps.some((o) => o.elementBoxesOverlap) ? '*' : ''})`),
          realBoxOverlapWidths: rows.filter((r) => r.overlaps.some((o) => o.elementBoxesOverlap)).map((r) => r.width),
          clippedWidths: rows.filter((r) => r.clippedCount > 0).map((r) => `${r.width}(${r.clippedCount})`),
          multiRowNavWidths: rows.filter((r) => r.navRowCount > 1).map((r) => `${r.width}(${r.navRowCount})`),
          phoneTapControlIssues: rows
            .filter((r) => PHONE_WIDTHS.has(r.width))
            .map((r) => ({ width: r.width, count: r.tapTargets.controls.length, inlineProseCount: r.tapTargets.inlineProse.length })),
        };
      }),
      mobileMenus,
      reducedMotion,
      errors: {
        consoleErrors: dedupe(issues.consoleErrors, (e) => e.text),
        pageErrors: dedupe(issues.pageErrors, (e) => e.message),
        httpErrors: dedupe(issues.httpErrors, (e) => `${e.status}|${e.url}`),
        failedRequests: dedupe(issues.failedRequests, (e) => `${e.errorText}|${e.url}`),
      },
      shotsTaken,
      matrix,
    };

    fs.writeFileSync(args.out, JSON.stringify(summary, null, 2), 'utf8');
    console.log(`Saved cross-device audit report to ${args.out}`);
    console.log(JSON.stringify({
      perPageSummary: summary.perPageSummary,
      mobileMenus: summary.mobileMenus.map(({ tabTrace, ...rest }) => rest),
      reducedMotion: summary.reducedMotion.map((r) => {
        const eagerImgs = r.posterImgs.filter((i) => i.loading !== 'lazy');
        const lazyImgs = r.posterImgs.filter((i) => i.loading === 'lazy');
        return {
          page: r.page,
          viewport: r.viewport,
          prefersReducedMotion: r.prefersReducedMotion,
          videoCount: r.videoCount,
          videoRequests: r.videoRequests,
          eagerPostersLoaded: eagerImgs.every((i) => i.complete && i.naturalWidth > 0),
          eagerCount: eagerImgs.length,
          lazyCount: lazyImgs.length,
          htmlScrollBehavior: r.htmlScrollBehavior,
        };
      }),
      errors: summary.errors,
    }, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
