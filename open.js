/* The homepage paragraph. A highlighted phrase (a.o) opens the rest of its sentence, the .m that
   follows it, in place; one is open at a time, and the address remembers which (#say-peptides).
   From 960 px wide, where the page is one screen, the type is refitted to the largest size at
   which the paragraph still fits its box; at its smallest it scrolls there. It is refitted again
   whenever the box changes size or a font arrives, since either changes how much room the words take. */
(function () {
  var para = document.getElementById('para');
  if (!para) return;
  var sheet = para.parentNode, openers = [].slice.call(para.querySelectorAll('a.o'));

  function fit() {
    para.style.fontSize = '';
    if (window.innerWidth < 960) return;
    var lo = 13, hi = Math.min(34, window.innerWidth * .0215), room = sheet.clientHeight - 1;   // a pixel to spare: a rounding must not leave the box scrolling
    function fits() { return para.getBoundingClientRect().height <= room; }
    para.style.fontSize = hi + 'px';
    if (fits()) return;
    for (var i = 0; i < 9; i++) {
      var mid = (lo + hi) / 2;
      para.style.fontSize = mid + 'px';
      if (fits()) lo = mid; else hi = mid;
    }
    para.style.fontSize = lo + 'px';
  }
  function show(key) {
    openers.forEach(function (o) {
      var k = o.getAttribute('href').slice(5), on = k === key;
      para.querySelector('[data-m="' + k + '"]').hidden = !on;
      o.setAttribute('aria-expanded', on);
    });
    sheet.scrollTop = 0;
    fit();
  }
  function fromHash() {
    var h = decodeURIComponent(location.hash.slice(1));
    show(h.indexOf('say-') === 0 ? h.slice(4) : '');
  }
  para.addEventListener('click', function (ev) {
    var o = ev.target.closest('a.o');
    if (!o) return;
    ev.preventDefault();
    var key = o.getAttribute('aria-expanded') === 'true' ? '' : o.getAttribute('href').slice(5);
    history.replaceState(null, '', key ? '#say-' + key : location.pathname + location.search);
    show(key);
  });
  window.addEventListener('hashchange', fromHash);
  window.addEventListener('resize', fit);
  window.addEventListener('load', fit);
  if (window.ResizeObserver) new ResizeObserver(fit).observe(sheet);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', fit);
  fromHash();
})();
