/* Search (the magnifier in the header; theme.js adds it and loads this file the first time it is needed).
   The first time the panel opens it reads the site's own pages as they are written and cuts them into pieces:
   every heading, every entry of the CV, every paragraph, list item and caption elsewhere. A search is every
   piece that holds all the words typed, best first, each with the line where the first word falls.
   A result's link carries the words and a mark of its piece (?find=…&in=…). On arrival, land() finds that piece
   on the page as it stands, opens it if it is a closed CV entry, brings the word to the middle of the window
   and marks every word that was typed. */
window.SiteSearch = (function () {
  'use strict';
  var HERE = document.currentScript.src;   /* the pages sit beside this file, whatever the address of the page asking (404.html) */
  var PAGES = [['cv.html', 'CV'], ['science.html', 'Science'], ['history.html', 'History'], ['sikh-studies.html', 'History'],
               ['medieval-italy.html', 'History'], ['history-of-medicine.html', 'History'], ['about.html', 'About']];
  var PIECES = 'h1, h2, h3, .d-row, p, li, dd, figcaption, blockquote', MOST = 20;
  var WITHIN = 'a, b, i, em, strong, sub, sup, abbr, cite, code, q, u, small, mark, span:not([class])';   /* elements that sit inside a line of text */
  var pieces = null, reading = null, panel = null, input, hits, count, button;

  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  /* lower case, and accented Latin letters as their plain ones ("Burçak" is found by "burcak"); letter for letter, so places in the text stay put */
  function fold(s) { return s.replace(/[À-ɏ]/g, function (c) { return c.normalize('NFD').charAt(0); }).toLowerCase(); }
  function typed(q) { return fold(q || '').split(/\s+/).filter(Boolean); }
  /* the text of a piece, without what the page's scripts add to it (the + of a CV entry), and with a space wherever one part
     ends and another begins: a date and the headline after it are two elements with nothing written between them */
  function words(el) {
    var c = el.cloneNode(true);
    [].forEach.call(c.querySelectorAll('script, style, svg, button'), function (x) { x.parentNode.removeChild(x); });
    [].forEach.call(c.querySelectorAll('*:not(' + WITHIN + ')'), function (x) { x.before(' '); x.after(' '); });
    return (c.textContent || '').replace(/\s+/g, ' ').trim();
  }
  function mark(s) { var h = 5381; for (var i = 0; i < s.length; i++) h = (h * 33 ^ s.charCodeAt(i)) >>> 0; return h.toString(36); }
  /* the pieces of a page, in order, each with its text and the name it goes by, if it has one of its own (a CV entry's
     headline; the term a description stands under, which is read with it). Not the menus; a list inside an entry belongs to the entry. */
  function each(main, fn) {
    [].forEach.call(main.querySelectorAll(PIECES), function (el) {
      if (el.closest('nav') || el.parentNode.closest(PIECES)) return;
      var dt = el.tagName === 'DD' && el.previousElementSibling, term = dt && dt.tagName === 'DT' ? words(dt) : '', b = el.matches('.d-row') && el.querySelector('.what b');
      fn(el, (term && term + ' ') + words(el), term || (b ? words(b) : ''));
    });
  }

  function cut(page, label, doc) {
    var main = doc.querySelector('main'), out = [], under = '';   /* under: the heading the piece stands under */
    if (main) each(main, function (el, text, name) {
      if (!text) return;
      var s = el.closest('section[id]');
      if (/^H\d$/.test(el.tagName)) name = under = text;
      out.push({ where: label + (name && under && name !== under ? ', ' + under : ''), title: name || under || label, text: text, low: fold(text), head: fold(name), page: page, anchor: s ? s.id : '',
                 rest: name ? text.replace(name, ' ').replace(/\s+/g, ' ').trim() : text });   /* what a result shows under its name: the text without the name */
    });
    return out;
  }
  function read() {
    if (!reading) reading = Promise.all(PAGES.map(function (p) {
      return fetch(new URL(p[0], HERE)).then(function (r) { return r.ok ? r.text() : ''; })
        .then(function (html) { return cut(p[0], p[1], new DOMParser().parseFromString(html, 'text/html')); })
        .catch(function () { return []; });
    })).then(function (lists) { pieces = [].concat.apply([], lists); });
    return reading;
  }

  function find(ws) {
    var starts = ws.map(function (w) { return new RegExp('(^|[^a-z0-9])' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')); });   /* the start of a word, not the middle of one */
    return pieces.map(function (p) {
      var score = -Math.min(p.text.length, 2000) / 2000;   /* of two equal finds, the shorter piece */
      for (var i = 0; i < ws.length; i++) {
        if (p.low.indexOf(ws[i]) < 0) return null;
        score += 1 + (starts[i].test(p.low) ? 2 : 0) + (p.head.indexOf(ws[i]) >= 0 ? 4 : 0);
      }
      return { p: p, score: score };
    }).filter(Boolean).sort(function (a, b) { return b.score - a.score; });
  }
  function lit(s, ws) {   /* a stretch of text with every word typed marked */
    var low = fold(s), marks = [], out = '', pos = 0;
    ws.forEach(function (w) { for (var i = low.indexOf(w); i >= 0; i = low.indexOf(w, i + w.length)) marks.push([i, i + w.length]); });
    marks.sort(function (a, b) { return a[0] - b[0]; }).forEach(function (m) {
      if (m[0] < pos) return;
      out += esc(s.slice(pos, m[0])) + '<mark>' + esc(s.slice(m[0], m[1])) + '</mark>'; pos = m[1];
    });
    return out + esc(s.slice(pos));
  }
  function line(t, ws) {   /* the text around the first word typed */
    var at = Math.max(0, fold(t).indexOf(ws[0])), from = Math.max(0, at - 60), to = Math.min(t.length, at + 110);
    if (from > 0) from = t.indexOf(' ', from) + 1;
    if (to < t.length) to = t.lastIndexOf(' ', to);
    return (from > 0 ? '… ' : '') + lit(t.slice(from, to), ws) + (to < t.length ? ' …' : '');
  }
  function link(p, ws) {
    var u = new URL(p.page, HERE);
    u.search = '?find=' + encodeURIComponent(ws.join(' ')) + '&in=' + mark(p.text); u.hash = p.anchor;
    return u.href;
  }

  function show() {
    var q = input.value.trim(), ws = typed(q);
    hits.innerHTML = '';
    if (!pieces) { count.textContent = 'Reading the site…'; return; }
    if (!ws.length) { count.textContent = 'Every word of the CV, Science, History and About.'; return; }
    var found = find(ws);
    count.textContent = !found.length ? 'Nothing on the site has “' + q + '”.' : found.length > MOST ? 'The nearest ' + MOST + ' of ' + found.length + ' places' : found.length === 1 ? '1 place' : found.length + ' places';
    hits.innerHTML = found.slice(0, MOST).map(function (r) {
      var p = r.p;
      return '<a class="hit" href="' + esc(link(p, ws)) + '"><span class="where">' + esc(p.where) + '</span><b>' + lit(p.title, ws) + '</b>' +
        (p.rest ? '<span class="line">' + line(p.rest, ws) + '</span>' : '') + '</a>';
    }).join('');
  }

  function build(top) {
    panel = document.createElement('div');
    panel.className = 'search'; panel.id = 'search'; panel.setAttribute('role', 'search'); panel.hidden = true;
    panel.innerHTML = '<label for="search-q">Search the site</label><input id="search-q" type="search" autocomplete="off" spellcheck="false" placeholder="a name, a place, a method">' +
      '<p class="search-n" aria-live="polite"></p><div class="search-hits"></div>';
    top.appendChild(panel);
    input = panel.querySelector('input'); count = panel.querySelector('.search-n'); hits = panel.querySelector('.search-hits');
    input.addEventListener('input', show);
    input.addEventListener('keydown', function (ev) { var a = ev.key === 'Enter' && hits.querySelector('a'); if (a) a.click(); });
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && !panel.hidden) { close(); button.focus(); } });
    document.addEventListener('click', function (ev) { if (!panel.hidden && !panel.contains(ev.target) && !button.contains(ev.target)) close(); });
  }
  function close() { panel.hidden = true; button.setAttribute('aria-expanded', 'false'); }
  function toggle(top, btn) {
    button = btn;
    if (!panel) build(top);
    if (!panel.hidden) return close();
    panel.hidden = false; button.setAttribute('aria-expanded', 'true');
    show(); input.focus(); input.select();
    read().then(show);
  }

  function land() {
    var q = new URLSearchParams(location.search), ws = typed(q.get('find')), k = q.get('in'), main = document.querySelector('main'), el = null;
    history.replaceState(null, '', location.pathname + location.hash);   /* the address goes back to the page's own */
    if (main) each(main, function (x, text) { if (!el && mark(text) === k) el = x; });
    if (!el) return;
    var closed = el.querySelector('.d-toggle[aria-expanded="false"]'), first = null, lights = window.Highlight && window.CSS && CSS.highlights && new Highlight();
    if (closed) closed.click();
    for (var walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), n; (n = walk.nextNode());) {
      var low = fold(n.data);
      ws.forEach(function (w) {
        for (var i = low.indexOf(w); i >= 0; i = low.indexOf(w, i + w.length)) {
          first = first || n.parentNode;
          if (lights) { var r = new Range(); r.setStart(n, i); r.setEnd(n, i + w.length); lights.add(r); }
        }
      });
    }
    if (lights) CSS.highlights.set('found', lights);
    (first || el).scrollIntoView({ block: 'center', behavior: 'instant' });
  }
  return { toggle: toggle, land: land };
})();
