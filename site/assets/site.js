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

  // Docs search: loads the index the first time you type, then ranks by words in the title and text.
  var input = document.getElementById('docs-search');
  var box = document.getElementById('docs-results');
  if (!input || !box) return;
  var form = input.closest('form');
  if (form) form.addEventListener('submit', function (e) { e.preventDefault(); });
  var index = null;
  var loading = null;
  var root = input.getAttribute('data-root') || './';

  function load() {
    if (index) return Promise.resolve(index);
    if (!loading) {
      loading = fetch(input.getAttribute('data-index'))
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(function (data) { index = Array.isArray(data) ? data : []; return index; })
        .catch(function () { index = []; return index; });
    }
    return loading;
  }

  function score(entry, words) {
    var title = entry.t.toLowerCase();
    var text = (entry.d + ' ' + entry.x).toLowerCase();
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
    if (!items.length) {
      var none = document.createElement('p');
      none.textContent = 'Nothing found. Try fewer or different words.';
      none.style.padding = '0.6rem 0.8rem';
      box.appendChild(none);
    }
    items.forEach(function (entry) {
      var a = document.createElement('a');
      a.href = root + entry.u;
      var t = document.createElement('span');
      t.textContent = entry.t;
      var s = document.createElement('small');
      s.textContent = entry.d;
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
