/* One section at a time (science.html; styles in style.css under "Science, one project at a time").
   On a laptop or desktop the sections inside the [data-sections] block are listed down the left,
   in the same list the CV uses, and one shows at a time; science.html#ms opens on that one.
   Built here from the page as written, so without this script the page is all of them in a row. */
(function () {
  var box = document.querySelector('[data-sections]');
  var secs = [].filter.call(box.children, function (s) { return s.tagName === 'SECTION'; });
  var nav = document.createElement('nav'), list = document.createElement('ul'), panels = document.createElement('div'), links = [];
  nav.className = 'cv-index'; nav.setAttribute('aria-label', box.getAttribute('data-sections')); panels.className = 'sx-panels';
  nav.appendChild(list); box.appendChild(nav); box.appendChild(panels);
  secs.forEach(function (s) {
    var li = document.createElement('li'), a = document.createElement('a');
    a.href = '#' + s.id; a.textContent = s.getAttribute('data-name');
    li.appendChild(a); list.appendChild(li); links.push(a);
    panels.appendChild(s);
  });
  box.classList.add('is-built');
  function show(s, jump) {
    secs.forEach(function (x, i) { x.classList.toggle('is-on', x === s); links[i].setAttribute('aria-current', x === s); });
    /* the figures size themselves from the room they have; one that was hidden had none until now */
    window.dispatchEvent(new Event('resize'));
    /* a new section starts at its top (where the list shows; on a phone the sections stay in a row) */
    if (jump && nav.offsetWidth && box.getBoundingClientRect().top < 0) window.scrollTo({ top: box.getBoundingClientRect().top + window.pageYOffset, behavior: 'instant' });
  }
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
