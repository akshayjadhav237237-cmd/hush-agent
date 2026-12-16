// A small Markdown renderer for the Hush website. No dependencies, so the site build adds nothing to package-lock.json.
//
// Supported: headings (with ids), paragraphs, **bold**, *italic*, `code`, links, images, fenced code, block quotes,
// GitHub-style alerts ([!NOTE], [!WARNING], ...), ordered/unordered lists (nested), tables, horizontal rules, reference-style
// links. Raw HTML in the source is always escaped, so a content file can never inject markup or script.

export function escapeHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** "Getting started!" becomes "getting-started" (the same idea as GitHub's heading ids). */
export function slugify(text) {
  let clean = String(text).toLowerCase();
  let prev;
  do {
    prev = clean;
    clean = clean.replace(/<[^>]*>/g, '');
  } while (clean !== prev);
  clean = clean.replace(/[<>]/g, '');
  return clean
    .replace(/[`*_~]/g, '')
    .replace(/[^\p{L}\p{N}\s-]/gu, '')
    .trim()
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-');
}

/** Reads the `key: value` block between two `---` lines at the top of a file. */
export function parseFrontMatter(src) {
  const text = String(src).replace(/^﻿/, '');
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
  if (!m) return { data: {}, body: text };
  const data = {};
  for (const line of m[1].split(/\r?\n/)) {
    const kv = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line);
    if (!kv) continue;
    let v = kv[2].trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
    data[kv[1]] = v === 'true' ? true : v === 'false' ? false : /^-?\d+$/.test(v) ? Number(v) : v;
  }
  return { data, body: text.slice(m[0].length) };
}

/** Plain text of some Markdown, for descriptions and the search index. */
export function stripMarkdown(md) {
  return String(md)
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}>\s?\[!\w+\]\s*$/gm, '')
    .replace(/^\s{0,3}[#>*+-]+\s*/gm, '')
    .replace(/^\s*\d+[.)]\s+/gm, '')
    .replace(/[*_~|]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

const ALERTS = {
  NOTE: 'Note',
  TIP: 'Tip',
  IMPORTANT: 'Important',
  WARNING: 'Warning',
  CAUTION: 'Caution',
};

const HOLD = '\u0000';

/**
 * Turn a link target into the address to put in the page.
 *  - "/docs/x/"      a page of this site: made relative to the current page (works on any host and sub-path)
 *  - "#part"         left alone
 *  - "https://..."   an outside link: opens safely
 *  - "docs/X.md"     a file in the repository (only when ctx.repoBase is set): points at GitHub
 */
export function resolveHref(url, ctx = {}) {
  const u = url.trim();
  if (u === '' || u.startsWith('#')) return { href: u, external: false };
  if (/^(https?:)?\/\//i.test(u)) return { href: u, external: true };
  if (/^(mailto|tel):/i.test(u)) return { href: u, external: false };
  if (u.startsWith('/')) {
    const root = ctx.root ?? './';
    return { href: root + u.slice(1), external: false };
  }
  if (ctx.repoBase) {
    return { href: `${ctx.repoBase}/blob/main/${u.replace(/^\.\//, '')}`, external: true };
  }
  return { href: u, external: false };
}

function renderInline(text, ctx, refs) {
  const holds = [];
  const keep = (html) => {
    holds.push(html);
    return `${HOLD}${holds.length - 1}${HOLD}`;
  };

  // Code spans first, so nothing inside them is touched.
  let s = String(text).replace(/(`+)([\s\S]*?[^`])\1(?!`)/g, (_m, _t, code) => keep(`<code>${escapeHtml(code.trim())}</code>`));

  // Autolinks <https://...>
  s = s.replace(/<(https?:\/\/[^\s>]+)>/g, (_m, url) => {
    const { href } = resolveHref(url, ctx);
    return keep(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(url)}</a>`);
  });

  // Images ![alt](src "title")
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)/g, (_m, alt, src) => {
    const { href } = resolveHref(src, ctx);
    return keep(`<img src="${escapeHtml(href)}" alt="${escapeHtml(alt)}" loading="lazy" decoding="async">`);
  });

  // Inline links [text](url "title") and reference links [text][ref] / [ref]
  const linkHtml = (label, url, title) => {
    const { href, external } = resolveHref(url, ctx);
    const attrs = external ? ' target="_blank" rel="noopener noreferrer"' : '';
    const t = title ? ` title="${escapeHtml(title)}"` : '';
    return keep(`<a href="${escapeHtml(href)}"${t}${attrs}>${renderInline(label, ctx, refs)}</a>`);
  };
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)/g, (_m, label, url, title) => linkHtml(label, url, title));
  s = s.replace(/\[([^\]]+)\]\[([^\]]*)\]/g, (m, label, ref) => {
    const hit = refs[(ref || label).toLowerCase()];
    return hit ? linkHtml(label, hit, '') : m;
  });
  s = s.replace(/\[([^\]]+)\](?!\()/g, (m, label) => {
    const hit = refs[label.toLowerCase()];
    return hit ? linkHtml(label, hit, '') : m;
  });

  s = escapeHtml(s);
  s = s.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[^\w*])__([^_\n]+?)__(?![\w_])/g, '$1<strong>$2</strong>');
  s = s.replace(/(^|[^\w*])\*([^*\s][^*\n]*?)\*(?![\w*])/g, '$1<em>$2</em>');
  s = s.replace(/(^|[^\w_])_([^_\s][^_\n]*?)_(?![\w_])/g, '$1<em>$2</em>');
  s = s.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
  s = s.replace(/ {2,}\n/g, '<br>\n');

  // Put the protected pieces back. A piece may itself hold others (a link whose text has code), so repeat.
  for (let i = 0; i < 4 && s.includes(HOLD); i += 1) {
    s = s.replace(new RegExp(`${HOLD}(\\d+)${HOLD}`, 'g'), (_m, n) => holds[Number(n)] ?? '');
  }
  return s;
}

const FENCE = /^(\s*)(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const HR = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/;
const LIST_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$/;

const splitRow = (line) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split(/(?<!\\)\|/)
    .map((c) => c.trim().replace(/\\\|/g, '|'));

function startsBlock(line, next) {
  return (
    FENCE.test(line) ||
    HEADING.test(line) ||
    HR.test(line) ||
    /^\s{0,3}>/.test(line) ||
    LIST_ITEM.test(line) ||
    (line.includes('|') && next !== undefined && TABLE_SEP.test(next))
  );
}

function renderBlocks(lines, ctx, refs, headings, used) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (/^\s*$/.test(line)) {
      i += 1;
      continue;
    }

    let m = FENCE.exec(line);
    if (m) {
      const [, indent, fence, lang] = m;
      const body = [];
      i += 1;
      while (i < lines.length) {
        const close = new RegExp(`^\\s*${fence[0]}{${fence.length},}\\s*$`);
        if (close.test(lines[i])) break;
        body.push(lines[i].startsWith(indent) ? lines[i].slice(indent.length) : lines[i]);
        i += 1;
      }
      i += 1;
      const cls = lang ? ` class="language-${escapeHtml(lang)}" data-lang="${escapeHtml(lang)}"` : '';
      out.push(`<div class="code-block"><pre><code${cls}>${escapeHtml(body.join('\n'))}</code></pre></div>`);
      continue;
    }

    m = HEADING.exec(line);
    if (m) {
      const level = m[1].length;
      const raw = m[2];
      let id = slugify(raw) || 'section';
      const seen = used.get(id) ?? 0;
      used.set(id, seen + 1);
      if (seen > 0) id = `${id}-${seen}`;
      headings.push({ level, id, text: stripMarkdown(raw) });
      out.push(
        `<h${level} id="${id}">${renderInline(raw, ctx, refs)}<a class="anchor" href="#${id}" aria-label="Link to this section">#</a></h${level}>`,
      );
      i += 1;
      continue;
    }

    if (HR.test(line)) {
      out.push('<hr>');
      i += 1;
      continue;
    }

    if (/^\s{0,3}>/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s{0,3}>/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s{0,3}>\s?/, ''));
        i += 1;
      }
      const alert = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$/.exec(quote[0] ?? '');
      if (alert) {
        const kind = alert[1];
        const inner = renderBlocks(quote.slice(1), ctx, refs, [], new Map());
        out.push(
          `<div class="callout callout-${kind.toLowerCase()}" role="note"><p class="callout-title">${ALERTS[kind]}</p>${inner}</div>`,
        );
      } else {
        out.push(`<blockquote>${renderBlocks(quote, ctx, refs, [], new Map())}</blockquote>`);
      }
      continue;
    }

    if (line.includes('|') && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1])) {
      const head = splitRow(line);
      const aligns = splitRow(lines[i + 1]).map((c) => (/^:-+:$/.test(c) ? 'center' : /^-+:$/.test(c) ? 'right' : /^:-+$/.test(c) ? 'left' : ''));
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes('|') && !/^\s*$/.test(lines[i])) {
        rows.push(splitRow(lines[i]));
        i += 1;
      }
      const cell = (tag, text, idx) => {
        const a = aligns[idx] ? ` style="text-align:${aligns[idx]}"` : '';
        return `<${tag}${a}>${renderInline(text ?? '', ctx, refs)}</${tag}>`;
      };
      out.push(
        `<div class="table-wrap"><table><thead><tr>${head.map((c, k) => cell('th', c, k)).join('')}</tr></thead><tbody>${rows
          .map((r) => `<tr>${head.map((_c, k) => cell('td', r[k], k)).join('')}</tr>`)
          .join('')}</tbody></table></div>`,
      );
      continue;
    }

    m = LIST_ITEM.exec(line);
    if (m) {
      const baseIndent = m[1].length;
      const ordered = /\d/.test(m[2]);
      const items = [];
      let current = null;
      while (i < lines.length) {
        const l = lines[i];
        const lm = LIST_ITEM.exec(l);
        if (lm && lm[1].length === baseIndent && /\d/.test(lm[2]) === ordered) {
          current = { first: lm[3], rest: [], contentIndent: lm[1].length + lm[2].length + 1 };
          items.push(current);
          i += 1;
        } else if (lm && lm[1].length < baseIndent) {
          break;
        } else if (/^\s*$/.test(l)) {
          // A blank line continues the list only when more indented content follows.
          let j = i;
          while (j < lines.length && /^\s*$/.test(lines[j])) j += 1;
          if (j < lines.length && current && (/^\s+\S/.test(lines[j]) && lines[j].search(/\S/) > baseIndent)) {
            for (; i < j; i += 1) current.rest.push('');
          } else {
            break;
          }
        } else if (current && l.search(/\S/) > baseIndent) {
          current.rest.push(l.slice(Math.min(current.contentIndent, l.search(/\S/))));
          i += 1;
        } else if (current && !startsBlock(l, lines[i + 1])) {
          current.rest.push(l.trim()); // lazy continuation of the item's paragraph
          i += 1;
        } else {
          break;
        }
      }
      const tag = ordered ? 'ol' : 'ul';
      const html = items
        .map((it) => {
          let inner = renderBlocks([it.first, ...it.rest], ctx, refs, [], new Map());
          const single = /^<p>([\s\S]*)<\/p>$/.exec(inner);
          if (single && !single[1].includes('<p>')) inner = single[1];
          return `<li>${inner}</li>`;
        })
        .join('');
      out.push(`<${tag}>${html}</${tag}>`);
      continue;
    }

    const para = [line];
    i += 1;
    while (i < lines.length && !/^\s*$/.test(lines[i]) && !startsBlock(lines[i], lines[i + 1])) {
      para.push(lines[i]);
      i += 1;
    }
    out.push(`<p>${renderInline(para.join('\n'), ctx, refs)}</p>`);
  }
  return out.join('\n');
}

/**
 * Render Markdown to HTML. Returns { html, headings } where headings lists every heading (level, id, text),
 * which the page layout turns into a table of contents.
 * ctx.root     path from this page back to the site root, such as "../../"
 * ctx.repoBase repository URL; when set, relative links like docs/X.md point at GitHub
 */
export function renderMarkdown(src, ctx = {}) {
  const refs = {};
  const kept = [];
  for (const line of String(src).replace(/\r\n?/g, '\n').split('\n')) {
    const def = /^\s{0,3}\[([^\]]+)\]:\s*(\S+)\s*$/.exec(line);
    if (def) refs[def[1].toLowerCase()] = def[2];
    else kept.push(line);
  }
  const headings = [];
  const html = renderBlocks(kept, ctx, refs, headings, new Map());
  return { html, headings };
}
