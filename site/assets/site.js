/* Hush website: copy buttons for code blocks and search for the docs. No frameworks, no tracking. */
(function () {
  'use strict';

  // Copy buttons
  document.querySelectorAll('.code-block').forEach(function (block) {
    var pre = block.querySelector('pre');
    if (!pre || !navigator.clipboard) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'copy';
    btn.textContent = 'Copy';
    btn.addEventListener('click', function () {
      navigator.clipboard.writeText(pre.innerText).then(
        function () {
          btn.textContent = 'Copied';
          setTimeout(function () { btn.textContent = 'Copy'; }, 1600);
        },
        function () {
          btn.textContent = 'Press Ctrl+C';
          setTimeout(function () { btn.textContent = 'Copy'; }, 1600);
        }
      );
    });
    block.appendChild(btn);
  });

  // Mobile menu: Escape closes and restores focus; Tab wraps inside the open menu.
  document.querySelectorAll('details.menu').forEach(function (menu) {
    var summary = menu.querySelector('summary');
    if (!summary) return;
    menu.addEventListener('keydown', function (e) {
      if (!menu.open) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        menu.open = false;
        summary.focus();
        return;
      }
      if (e.key === 'Tab') {
        var links = Array.prototype.slice.call(menu.querySelectorAll('nav a[href], nav button:not([disabled])'));
        var items = [summary].concat(links);
        if (items.length < 2) return;
        var first = items[0];
        var last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    });
    menu.querySelectorAll('nav a').forEach(function (a) {
      a.addEventListener('click', function () { menu.open = false; });
    });
  });

  // Docs search: loads the index the first time you type, then ranks by words in the title and text.
  var input = document.getElementById('docs-search');
  var box = document.getElementById('docs-results');
  if (!input || !box) return;
  var form = input.closest('form');
  if (form) form.addEventListener('submit', function (e) { e.preventDefault(); });
  var index = null;
  var loading = null;
  function safeRoot(raw) {
    if (typeof raw !== 'string') return './';
    var s = raw.trim();
    if (!s || s === './') return './';
    if (/^(?:\.\.\/)+$/.test(s)) {
      var depth = s.length / 3;
      var rel = '';
      for (var i = 0; i < depth; i += 1) rel += '../';
      return rel;
    }
    if (/^\/(?:[A-Za-z0-9._-]+\/)*$/.test(s)) {
      var segs = s.split('/').filter(Boolean);
      if (!segs.length) return '/';
      return '/' + segs.map(encodeURIComponent).join('/') + '/';
    }
    return './';
  }

  function safeRelativePath(raw) {
    if (typeof raw !== 'string') return null;
    var s = raw.trim();
    if (!s || s.length > 512) return null;
    if (s.charAt(0) === '/' || s.indexOf('\\') !== -1 || s.indexOf(':') !== -1 || s.indexOf('//') !== -1) return null;
    if (/[\s\u0000-\u001f\u007f]/.test(s)) return null;
    var trailing = s.charAt(s.length - 1) === '/';
    var body = trailing ? s.slice(0, -1) : s;
    if (!body) return null;
    var parts = body.split('/');
    var clean = [];
    for (var i = 0; i < parts.length; i += 1) {
      var seg = parts[i];
      if (!seg || seg === '.' || seg === '..' || !/^[A-Za-z0-9._-]+$/.test(seg)) return null;
      clean.push(encodeURIComponent(seg));
    }
    return clean.join('/') + (trailing ? '/' : '');
  }

  function isSameOriginUrl(resolved) {
    if (window.location.protocol === 'file:') {
      return resolved.protocol === 'file:' && !resolved.hostname;
    }
    return (
      (resolved.protocol === 'http:' || resolved.protocol === 'https:') &&
      resolved.origin === window.location.origin
    );
  }

  function safeHref(rootDir, rawPath) {
    var rel = safeRelativePath(rawPath);
    if (!rel) return null;
    var candidate = rootDir + rel;
    try {
      var base = document.baseURI || window.location.href;
      var resolved = new URL(candidate, base);
      if (!isSameOriginUrl(resolved)) return null;
      return candidate;
    } catch (_e) {
      return null;
    }
  }

  function safeIndexUrl(rootDir, rawIndex) {
    if (typeof rawIndex === 'string') {
      var s = rawIndex.trim();
      var base = document.baseURI || window.location.href;
      try {
        var resolved = new URL(s, base);
        if (isSameOriginUrl(resolved) && s.indexOf('//') !== 0 && s.indexOf(':') === -1 && s.indexOf('\\') === -1) {
          if (s.indexOf(rootDir) === 0) {
            var tail = safeRelativePath(s.slice(rootDir.length));
            if (tail) return rootDir + tail;
          } else if (s.charAt(0) === '/') {
            var rootTail = safeRelativePath(s.slice(1));
            if (rootTail) return '/' + rootTail;
          }
        }
      } catch (_e) {
        // Fall back to default relative search index below.
      }
    }
    return rootDir + 'search-index.json';
  }

  var root = safeRoot(input.getAttribute('data-root'));
  var indexUrl = safeIndexUrl(root, input.getAttribute('data-index'));

  function load() {
    if (index) return Promise.resolve(index);
    if (!loading) {
      loading = fetch(indexUrl)
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(function (data) { index = Array.isArray(data) ? data : []; return index; })
        .catch(function () { index = []; return index; });
    }
    return loading;
  }

  function score(entry, words) {
    if (!entry || typeof entry !== 'object') return 0;
    var title = String(entry.t || '').toLowerCase();
    var text = (String(entry.d || '') + ' ' + String(entry.x || '')).toLowerCase();
    var total = 0;
    for (var i = 0; i < words.length; i += 1) {
      var w = words[i];
      var inTitle = title.indexOf(w) !== -1;
      var inText = text.indexOf(w) !== -1;
      if (!inTitle && !inText) return 0;
      total += (inTitle ? 5 : 0) + (inText ? 1 : 0);
    }
    return total;
  }

  function show(items) {
    box.textContent = '';
    var valid = [];
    items.forEach(function (entry) {
      if (!entry || typeof entry !== 'object') return;
      var href = safeHref(root, entry.u);
      if (href) valid.push({ entry: entry, href: href });
    });
    if (!valid.length) {
      var none = document.createElement('p');
      none.textContent = 'Nothing found. Try fewer or different words.';
      none.style.padding = '0.6rem 0.8rem';
      box.appendChild(none);
    }
    valid.forEach(function (item) {
      var a = document.createElement('a');
      a.href = item.href;
      var t = document.createElement('span');
      t.textContent = String(item.entry.t || '');
      var s = document.createElement('small');
      s.textContent = String(item.entry.d || '');
      a.appendChild(t);
      a.appendChild(s);
      box.appendChild(a);
    });
    box.hidden = false;
  }

  input.addEventListener('input', function () {
    var q = input.value.trim().toLowerCase();
    if (q.length < 2) { box.hidden = true; return; }
    var words = q.split(/\s+/);
    load().then(function (data) {
      var hits = data
        .map(function (e) { return { e: e, s: score(e, words) }; })
        .filter(function (h) { return h.s > 0; })
        .sort(function (a, b) { return b.s - a.s; })
        .slice(0, 8)
        .map(function (h) { return h.e; });
      show(hits);
    });
  });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { box.hidden = true; input.blur(); }
  });
  document.addEventListener('click', function (e) {
    if (!box.contains(e.target) && e.target !== input) box.hidden = true;
  });
})();
