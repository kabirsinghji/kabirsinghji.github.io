/* The CV with less scrolling (cv.html; styles in style.css under the same heading).
   1. Each entry shows its headline; its bullets, roles and projects open on a click.
   2. On a laptop or desktop the sections are listed down the left and one shows at a time.
   Both are built here from the page as tools/build.py writes it, so without this script, and
   in print, the page is simply the whole CV. */
(function () {
  var main = document.querySelector('main');
  if (!main) return;

  /* ---- 1. entries that open ---- */
  var rows = [];
  function set(row, open) {
    var more = row.querySelector('.d-more'), btn = row.querySelector('.d-toggle');
    /* "until-found" lets find-in-page reach into a closed entry, where the browser supports it */
    if (open) more.removeAttribute('hidden'); else more.setAttribute('hidden', 'until-found');
    row.classList.toggle('is-open', open);
    btn.setAttribute('aria-expanded', open);
    btn.textContent = open ? '–' : '+';
  }
  main.querySelectorAll('.d-sec .d-row > .what').forEach(function (what) {
    var extra = [].filter.call(what.children, function (el) { return /^(UL|FIGURE)$/.test(el.tagName) || /\bd-(project|role)\b/.test(el.className); });
    if (!extra.length) return;
    var row = what.parentNode, more = document.createElement('div'), btn = document.createElement('button');
    more.className = 'd-more';
    what.insertBefore(more, extra[0]);
    extra.forEach(function (el) { more.appendChild(el); });
    btn.type = 'button'; btn.className = 'd-toggle';
    btn.setAttribute('aria-label', 'Details of ' + (what.querySelector('b') || what).textContent.trim());
    what.insertBefore(btn, more);
    row.classList.add('has-more');
    rows.push(row);
    set(row, false);
    /* the headline or the + opens it; a link in it still goes where it says, and selecting text does nothing */
    what.addEventListener('click', function (ev) {
      if (ev.target.closest('a, .d-more') || String(window.getSelection())) return;
      set(row, !row.classList.contains('is-open'));
    });
    more.addEventListener('beforematch', function () { set(row, true); });
  });
  var bar = document.querySelector('.d-buttons');
  if (bar && rows.length) {
    var all = document.createElement('button'), allOpen = false;
    all.type = 'button'; all.className = 'd-open-all'; all.textContent = 'Open every entry';
    all.addEventListener('click', function () {
      allOpen = !allOpen;
      rows.forEach(function (r) { set(r, allOpen); });
      all.textContent = allOpen ? 'Close every entry' : 'Open every entry';
    });
    bar.appendChild(all);
  }

  /* ---- 2. one section at a time ---- */
  var secs = [].filter.call(main.children, function (s) { return s.tagName === 'SECTION' && !s.classList.contains('d-head'); });
  if (secs.length < 2) return;
  var NAMES = { timeline: 'Timeline', protein: 'As a protein' };   /* shorter in the list than the headings on the page */
  var box = document.createElement('div'), nav = document.createElement('nav'), list = document.createElement('ul'), panels = document.createElement('div'), links = [];
  box.className = 'cv-tabbed'; nav.className = 'cv-index'; nav.setAttribute('aria-label', 'Sections of the CV'); panels.className = 'cv-panels';
  nav.appendChild(list); box.appendChild(nav); box.appendChild(panels);
  main.insertBefore(box, secs[0]);
  secs.forEach(function (s) {
    var id = s.id || (s.querySelector('[id]') || {}).id || '', h = s.querySelector('h2');
    /* entries in the section; a group's title row (the one with its own border colour) is not one */
    var count = s.querySelectorAll('.d-row').length - s.querySelectorAll('.d-row[style]').length;
    var li = document.createElement('li'), a = document.createElement('a');
    a.href = '#' + id; a.textContent = NAMES[id] || (h ? h.textContent.trim() : id);
    if (count > 1) { var n = document.createElement('span'); n.className = 'n'; n.textContent = count; a.appendChild(n); }
    li.appendChild(a); list.appendChild(li); links.push(a);
    panels.appendChild(s);
  });
  function show(s, jump) {
    secs.forEach(function (x, i) { x.classList.toggle('is-on', x === s); links[i].setAttribute('aria-current', x === s); });
    /* a new section starts at its top, not wherever the last one was scrolled to */
    if (jump && box.getBoundingClientRect().top < 0) window.scrollTo({ top: box.getBoundingClientRect().top + window.pageYOffset, behavior: 'instant' });
  }
  /* cv.html#research, or #protein from the long way round, opens on that section */
  function fromHash(jump) {
    var el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    var s = el && secs.filter(function (x) { return x === el || x.contains(el); })[0];
    show(s || secs[0], jump);
  }
  links.forEach(function (a, i) {
    a.addEventListener('click', function (ev) {
      ev.preventDefault();
      history.replaceState(null, '', a.getAttribute('href'));
      show(secs[i], true);
    });
  });
  window.addEventListener('hashchange', function () { fromHash(true); });
  fromHash(false);
})();
