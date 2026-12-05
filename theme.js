/* Light/dark switch, and the colours a visitor picks. Until the visitor chooses, the site follows the
   device setting; the switch saves an explicit choice (localStorage) that every page honours, and the
   colours panel beside it saves a palette: a highlighter (blue, green, purple or a hex of their own)
   and, if they like, their own page and text colours, from which style.css mixes everything between.
   Loaded in <head> without defer so a saved choice applies before the first paint. Pages that draw
   with theme colours listen for 'themechange'. The magnifier beside the two opens the search (search.js,
   loaded the first time it is needed). */
(function () {
  var root = document.documentElement, KEY = 'theme', PKEY = 'palette', me = document.currentScript;
  function saved(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function keep(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function hex(v) { return /^#[0-9a-f]{6}$/i.test(v || '') ? v : ''; }
  function lum(h) {   /* how light a colour is, 0 to 1 */
    var n = parseInt(h.slice(1), 16), f = function (c) { c /= 255; return c <= .03928 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4); };
    return .2126 * f(n >> 16) + .7152 * f(n >> 8 & 255) + .0722 * f(n & 255);
  }

  /* pal: { bg, ink, accent } are a page colour, a text colour and a second ink; { hl } is the highlighter */
  var pal = {};
  try { pal = JSON.parse(saved(PKEY)) || {}; } catch (e) {}
  function own() { return !!(hex(pal.bg) && hex(pal.ink)); }
  function paint() {
    var s = root.style, t = saved(KEY);
    ['--bg', '--ink', '--accent', '--hl'].forEach(function (k) { s.removeProperty(k); });
    root.removeAttribute('data-palette'); root.removeAttribute('data-hl');
    if (own()) {   /* their page colour decides whether the rest of the site dresses for light or dark */
      s.setProperty('--bg', pal.bg); s.setProperty('--ink', pal.ink);
      if (hex(pal.accent)) s.setProperty('--accent', pal.accent);
      root.setAttribute('data-palette', '');
      root.setAttribute('data-theme', lum(pal.bg) < .3 ? 'dark' : 'light');
    } else if (t === 'light' || t === 'dark') root.setAttribute('data-theme', t);
    else root.removeAttribute('data-theme');
    if (hex(pal.hl)) s.setProperty('--hl', pal.hl);
    else if (pal.hl) root.setAttribute('data-hl', pal.hl);
  }
  paint();

  var mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
  function current() { return root.getAttribute('data-theme') || (mq && mq.matches ? 'dark' : 'light'); }
  function changed() { keep(PKEY, Object.keys(pal).length ? JSON.stringify(pal) : null); paint(); document.dispatchEvent(new Event('themechange')); }

  var MOON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/></svg>';
  var SUN = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M5.3 18.7l1.6-1.6M17.1 6.9l1.6-1.6"/></svg>';
  var INKS = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9.2" cy="9.2" r="5.4"/><circle cx="14.8" cy="14.8" r="5.4"/></svg>';
  var GLASS = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.6" cy="10.6" r="6.3"/><path d="M15.3 15.3l5.2 5.2"/></svg>';
  var HL = [['blue', '#C9D5FF'], ['green', '#BFE5C4'], ['purple', '#DCCDF7']];
  var WHITE_AND_BLUE = { bg: '#FFFFFF', ink: '#1B2CA0', accent: '#A85A00' };

  document.addEventListener('DOMContentLoaded', function () {
    var host = document.querySelector('.top .nav, .bar');
    if (!host) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'theme-toggle';
    function paintBtn() {
      var dark = current() === 'dark';
      btn.innerHTML = dark ? SUN : MOON;
      btn.title = dark ? 'Switch to light mode' : 'Switch to dark mode';
      btn.setAttribute('aria-label', btn.title);
    }
    btn.addEventListener('click', function () {   /* the switch goes back to the site's own light or dark page; a chosen highlighter stays */
      var next = current() === 'dark' ? 'light' : 'dark';
      delete pal.bg; delete pal.ink; delete pal.accent;
      keep(KEY, next);
      changed(); paintBtn(); fill();
    });
    if (mq && mq.addEventListener) mq.addEventListener('change', paintBtn);
    paintBtn();
    host.appendChild(btn);

    /* ---- the colours panel: only where there is a site header to hang it from ---- */
    var top = document.querySelector('.top'), panel = null;
    function now(k) { var v = getComputedStyle(root).getPropertyValue(k).trim(); return hex(v) ? v.toLowerCase() : ''; }
    function fill(skip) {   /* show the colours in use; skip is the box being typed in */
      if (!panel) return;
      [['bg', '--bg'], ['ink', '--ink'], ['hl', '--hl']].forEach(function (f) {
        var v = now(f[1]);
        if (!v) return;
        var c = panel.querySelector('[data-c="' + f[0] + '"]'), h = panel.querySelector('[data-h="' + f[0] + '"]');
        if (c !== skip) c.value = v;
        if (h !== skip) h.value = v.toUpperCase();
      });
      panel.querySelector('[data-set="paper"]').setAttribute('aria-pressed', !own());
      panel.querySelector('[data-set="blue"]').setAttribute('aria-pressed', own() && pal.bg.toUpperCase() === WHITE_AND_BLUE.bg && pal.ink.toUpperCase() === WHITE_AND_BLUE.ink);
      HL.forEach(function (x) { panel.querySelector('[data-hl="' + x[0] + '"]').setAttribute('aria-pressed', (pal.hl || 'blue') === x[0]); });
    }
    function set(k, v, from) {
      if (k === 'hl') pal.hl = v;
      else {
        if (!own()) { pal.bg = now('--bg') || '#ffffff'; pal.ink = now('--ink') || '#000000'; }   /* start from the page as it is */
        pal[k] = v; delete pal.accent;
      }
      changed(); paintBtn(); fill(from);
    }
    function build() {
      panel = document.createElement('div');
      panel.className = 'colours'; panel.id = 'colours';
      panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Colours');
      panel.innerHTML = '<p>Page</p><div class="row"><button type="button" data-set="paper">Paper</button><button type="button" data-set="blue">White and blue</button></div>' +
        '<p>Highlight</p><div class="row">' + HL.map(function (x) { return '<button type="button" class="dot" data-hl="' + x[0] + '" title="' + x[0] + '" aria-label="' + x[0] + ' highlight" style="background:' + x[1] + '"></button>'; }).join('') + '</div>' +
        '<p>Your own, as a hex code</p>' + [['bg', 'Page'], ['ink', 'Text'], ['hl', 'Highlight']].map(function (f) {
          return '<label>' + f[1] + '<input type="color" data-c="' + f[0] + '" aria-label="' + f[1] + ' colour"><input type="text" data-h="' + f[0] + '" maxlength="7" spellcheck="false" autocomplete="off" aria-label="' + f[1] + ' colour as a hex code"></label>';
        }).join('') + '<div class="row" style="margin-top:.9rem"><button type="button" data-set="reset">Back to the site’s own colours</button></div>';
      panel.addEventListener('click', function (ev) {
        var b = ev.target.closest('button');
        if (!b) return;
        var to = b.getAttribute('data-set');
        if (b.hasAttribute('data-hl')) { pal.hl = b.getAttribute('data-hl'); if (pal.hl === 'blue') delete pal.hl; }
        else if (to === 'blue') { pal.bg = WHITE_AND_BLUE.bg; pal.ink = WHITE_AND_BLUE.ink; pal.accent = WHITE_AND_BLUE.accent; }
        else if (to === 'paper') { delete pal.bg; delete pal.ink; delete pal.accent; }
        else if (to === 'reset') pal = {};
        changed(); paintBtn(); fill();
      });
      panel.addEventListener('input', function (ev) {
        var k = ev.target.getAttribute('data-c') || ev.target.getAttribute('data-h'), v = ev.target.value.trim();
        if (v && v.charAt(0) !== '#') v = '#' + v;
        if (k && hex(v)) set(k, v, ev.target);
      });
      top.appendChild(panel);
    }
    if (!top) return;
    var cb = document.createElement('button');
    cb.type = 'button';
    cb.className = 'theme-toggle';
    cb.innerHTML = INKS;
    cb.title = 'Choose colours';
    cb.setAttribute('aria-label', cb.title);
    cb.setAttribute('aria-expanded', 'false');
    function show(on) {
      if (on && !panel) build();
      if (panel) panel.hidden = !on;
      cb.setAttribute('aria-expanded', on);
      if (on) fill();
    }
    cb.addEventListener('click', function () { show(cb.getAttribute('aria-expanded') !== 'true'); });
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && cb.getAttribute('aria-expanded') === 'true') { show(false); cb.focus(); } });
    document.addEventListener('click', function (ev) { if (panel && !panel.hidden && !panel.contains(ev.target) && !cb.contains(ev.target)) show(false); });
    host.appendChild(cb);

    /* ---- search: the magnifier stands first of the three; a result's link (?find=) is finished on the page it leads to ---- */
    var sb = document.createElement('button'), file = null;
    sb.type = 'button';
    sb.className = 'theme-toggle';
    sb.innerHTML = GLASS;
    sb.title = 'Search the site';
    sb.setAttribute('aria-label', sb.title);
    sb.setAttribute('aria-expanded', 'false');
    function search(then) {
      if (window.SiteSearch) return then();
      if (!file) { file = document.createElement('script'); file.src = new URL('search.js?v=1', me.src); document.head.appendChild(file); }
      file.addEventListener('load', then);
    }
    sb.addEventListener('click', function () { search(function () { window.SiteSearch.toggle(top, sb); }); });
    host.insertBefore(sb, btn);
    if (/[?&]find=/.test(location.search)) search(function () { window.SiteSearch.land(); });
  });
})();

/* Email links: the address is never written whole in the page (tools/build.py hide_mail); a link
   carries its parts and is joined into a mailto: only when someone clicks it. */
document.addEventListener('click', function (e) {
  var a = e.target.closest && e.target.closest('a[data-u]');
  if (!a) return;
  e.preventDefault();
  location.href = 'mailto:' + a.getAttribute('data-u') + '@' + a.getAttribute('data-d') + '.' + a.getAttribute('data-t');
});
