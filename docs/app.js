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
  fetch('https://api.github.com/repos/ethaserm/WantedClip/releases/latest')
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((rel) => {
      const v = String(rel.tag_name || '').replace(/^v/, '');
      const a = (rel.assets || []).find((x) => /Setup\.exe$/i.test(x.name));
      if (v) $$('[data-version]').forEach((n) => (n.textContent = v));
      if (a) $$('[data-size]').forEach((n) => (n.textContent = Math.round(a.size / 1048576) + ' MB'));
    })
    .catch(() => {});
})();

// ===== v2: editor demo, count-up, spotlight =====
(() => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // editor: type a request, then show the result
  const ed = $('#ed'), ai = $('#aiText');
  if (ed && ai) {
    const jobs = [
      ['cut the first 3 seconds and make it black and white', 0, 0],
      ['add the text GTA 6 at the start', 1, 1],
      ['put the Chill music on it, quiet', 2, 3],
      ['make the second clip twice as fast', 3, 0],
    ];
    const tabs = $$('.ed-tabs li', ed);
    const show = (step, tab) => { ed.dataset.step = step; tabs.forEach((t, i) => t.classList.toggle('on', i === tab)); };
    if (reduce) { ai.textContent = jobs[0][0]; show(0, 0); }
    else {
      let run = false, j = 0, timer;
      const sleep = (ms) => new Promise((r) => (timer = setTimeout(r, ms)));
      const loop = async () => {
        while (run) {
          const [text, step, tab] = jobs[j % jobs.length];
          ai.textContent = '';
          for (const ch of text) { if (!run) return; ai.textContent += ch; await sleep(34); }
          await sleep(450); if (!run) return;
          show(step, tab);
          await sleep(2800); if (!run) return;
          while (ai.textContent.length) { if (!run) return; ai.textContent = ai.textContent.slice(0, -2); await sleep(12); }
          j++;
        }
      };
      new IntersectionObserver((es) => es.forEach((e) => {
        if (e.isIntersecting && !run) { run = true; loop(); }
        else if (!e.isIntersecting) { run = false; clearTimeout(timer); }
      }), { threshold: 0.25 }).observe(ed);
    }
  }

  // stat count-up
  const cio = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return;
    cio.unobserve(e.target);
    const n = +e.target.dataset.count, t0 = performance.now(), d = 1100;
    const tick = (t) => {
      const p = Math.min(1, (t - t0) / d);
      e.target.textContent = Math.round(n * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), { threshold: 0.6 });
  if (!reduce) $$('[data-count]').forEach((el) => { el.textContent = '0'; cio.observe(el); });

  // card spotlight, desktop only
  if (matchMedia('(hover:hover) and (pointer:fine)').matches && !reduce) {
    document.addEventListener('pointermove', (e) => {
      const b = e.target.closest && e.target.closest('.bezel');
      if (!b) return;
      const r = b.getBoundingClientRect();
      b.style.setProperty('--mx', e.clientX - r.left + 'px');
      b.style.setProperty('--my', e.clientY - r.top + 'px');
    }, { passive: true });
  }
})();
