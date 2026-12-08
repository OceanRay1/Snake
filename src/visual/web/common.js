/* common.js - tiny shared behaviour: header hairline on scroll, and a still forest for people who ask for reduced motion */
(function () {
  const header = document.querySelector('.site-header');
  const onScroll = () => {
    if (!header) return;
    if (window.scrollY > 8) header.setAttribute('data-scrolled', '');
    else header.removeAttribute('data-scrolled');
  };
  onScroll();
  window.addEventListener('scroll', onScroll, { passive: true });

  const bg = document.querySelector('.bg-video');
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  const syncBg = () => {
    if (!bg) return;
    if (calm.matches) bg.pause();
    else { const p = bg.play(); if (p && p.catch) p.catch(() => {}); }
  };
  syncBg();
  calm.addEventListener('change', syncBg);
})();
