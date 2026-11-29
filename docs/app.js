(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // waveform
  const wave = $('#wave');
  if (wave) {
    for (let i = 0; i < 64; i++) {
      const b = document.createElement('i');
      const h = 14 + Math.abs(Math.sin(i * 0.55) * 22) + ((i * 37) % 11);
      b.style.height = Math.min(100, h * 1.6) + '%';
      wave.appendChild(b);
    }
  }

  // scroll reveals (IntersectionObserver, no scroll listeners)
  const io = new IntersectionObserver((es) => {
    es.forEach((e) => {
      if (!e.isIntersecting) return;
      e.target.classList.add('in');
      const r = e.target.querySelector('.radar');
      if (r) r.classList.add('go');
      io.unobserve(e.target);
    });
  }, { threshold: 0.15, rootMargin: '0px 0px -6% 0px' });
  $$('.reveal').forEach((el) => io.observe(el));

  // mobile menu
  const burger = $('.burger'), menu = $('#menu');
  const setMenu = (open) => {
    burger.setAttribute('aria-expanded', open);
    burger.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    menu.classList.toggle('open', open);
    menu.setAttribute('aria-hidden', !open);
    document.body.style.overflow = open ? 'hidden' : '';
  };
  burger.addEventListener('click', () => setMenu(burger.getAttribute('aria-expanded') !== 'true'));
  $$('a', menu).forEach((a) => a.addEventListener('click', () => setMenu(false)));
  addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });

  // caption word highlight loop
  const words = $$('#capLine span');
  if (words.length && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    let i = 0;
    setInterval(() => {
      words.forEach((w) => w.classList.remove('on'));
      words[i % words.length].classList.add('on');
      i++;
    }, 420);
  } else if (words[2]) words[2].classList.add('on');

  // latest version and size from GitHub, falls back to the HTML defaults
  fetch('https://api.github.com/repos/ethaserm/FreeOpusClip/releases/latest')
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((rel) => {
      const v = String(rel.tag_name || '').replace(/^v/, '');
      const a = (rel.assets || []).find((x) => /Setup\.exe$/i.test(x.name));
      if (v) $$('[data-version]').forEach((n) => (n.textContent = v));
      if (a) $$('[data-size]').forEach((n) => (n.textContent = Math.round(a.size / 1048576) + ' MB'));
    })
    .catch(() => {});
})();
