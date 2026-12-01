'use strict';
/* The video editor: a timeline like a phone editor's main track. Add clips of the app, downloads or files from this computer, cut and join them,
   trim the ends, drag to reorder, change the volume, and export one video. app.js hands over its helpers (h, api, icon...) once: WantedVideoEditor(deps). */
(() => {
window.WantedVideoEditor = (D) => {
  const { h, fill, api, icon, toast, openModal, TOKEN, mediaUrl } = D;
  const MIN = 0.1;                                                         // the shortest piece, seconds (the server holds the same limit)
  const FPS = 30;
  const FORMATS = [['vertical', 'Tall 9:16 (Shorts, TikTok, Reels)'], ['square', 'Square 1:1'], ['portrait', 'Tall 4:5 (Instagram)'], ['wide', 'Wide 16:9 (normal video)']];
  const RATIO = { vertical: 9 / 16, square: 1, portrait: 4 / 5, wide: 16 / 9 };
  const FITS = [['blur', 'Whole picture on a blurred copy of itself'], ['fill', 'Cut the picture to fill the screen'], ['black', 'Whole picture with black bars']];
  const FONTS = ['Arial', 'Arial Black', 'Impact', 'Verdana', 'Tahoma', 'Trebuchet MS', 'Georgia', 'Comic Sans MS', 'Courier New', 'Segoe UI'];      // the same list the server accepts
  const ANIMS = [['none', 'Just appears'], ['fade', 'Fades in and out'], ['pop', 'Pops in'], ['slide', 'Slides up']];
  const TEXT_LIMITS = { min: 2, max: 30 }, IMAGE_LIMITS = { min: 3, max: 100 };
  const POP = { color: '#FFFFFF', outline: '#000000', bg: '', shadow: true, upper: true, anim: 'pop' };                 // the look of the captions on the app's own clips
  const TEXT_PRESETS = [
    ['Pop', { ...POP, text: 'PUSHES', size: 6.5 }],
    ['Pop yellow', { ...POP, text: 'THIS.', size: 6.5, color: '#FFE600' }],
    ['Action', { ...POP, text: '*BOOM*', size: 8, y: 40 }],
    ['Name', { ...POP, text: 'Typical Gamer', size: 4.5, upper: false, anim: 'none', y: 9 }],
    ['Title', { text: 'Your title', size: 8, color: '#FFFFFF', outline: '#000000', bg: '', anim: 'pop' }],
    ['Yellow', { text: 'Yellow text', size: 7, color: '#FFD400', outline: '#000000', bg: '', anim: 'pop' }],
    ['Subtitle', { text: 'A line of words', size: 4.5, color: '#FFFFFF', outline: '', bg: '#000000', anim: 'fade', y: 80 }],
    ['News', { text: 'BREAKING', size: 5, color: '#FFFFFF', outline: '', bg: '#D7141A', anim: 'slide', y: 18 }],
    ['Neon', { text: 'Neon green', size: 7, color: '#39FF14', outline: '#000000', bg: '', anim: 'pop' }],
    ['Plain', { text: 'Plain white', size: 6, color: '#FFFFFF', outline: '', bg: '', anim: 'none' }],
  ];
  const EMOJI = ['🔥', '💀', '😂', '😭', '👀', '🎮', '🏆', '⚡', '💯', '❤️', '👑', '🤯', '😱', '🙌', '👍', '👎', '🚨', '💥', '✨', '🎯', '🚗', '🚓', '🌴', '💰', '😎', '🤣', '😡', '🥶', '🤔', '👏', '🙏', '💪'];
  const BADGES = [['live', 'LIVE', '#D7141A', '#FFFFFF'], ['subscribe', 'SUBSCRIBE', '#D7141A', '#FFFFFF'], ['like', 'LIKE', '#1877F2', '#FFFFFF'], ['wow', 'WOW!', '#FFD400', '#111111'],
    ['omg', 'OMG', '#8E24AA', '#FFFFFF'], ['new', 'NEW', '#16A34A', '#FFFFFF'], ['arrow', 'Arrow'], ['circle', 'Circle']];
  const aid = () => 'a' + Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('');
  const AUDIO_NAMES = { music: 'Music', sfx: 'Sound effect', voice: 'Voice-over' };
  const FILTER_NAMES = [['none', 'None'], ['vivid', 'Vivid'], ['punchy', 'Punchy'], ['cinematic', 'Cinematic'], ['warm', 'Warm'], ['cool', 'Cool'], ['vintage', 'Vintage'], ['bw', 'Black and white']];
  const TRANS_NAMES = [['none', 'None'], ['fade', 'Fade through black'], ['flash', 'Flash of white'], ['zoom', 'Zoom in'], ['slide', 'Slide in from the right']];
  const FILTER_CSS = { vivid: 'saturate(1.35) contrast(1.06)', punchy: 'contrast(1.15) saturate(1.2)', cinematic: 'contrast(1.1) saturate(0.9) sepia(0.12) hue-rotate(-8deg)', warm: 'sepia(0.18) saturate(1.1)',
    cool: 'hue-rotate(12deg) saturate(0.95) brightness(1.02)', vintage: 'saturate(0.75) contrast(0.95) sepia(0.25)', bw: 'grayscale(1) contrast(1.1)' };
  const PIECE_DEFAULTS = { speed: 1, filter: 'none', bright: 0, contrast: 1, sat: 1, trans: 'none', trans_len: 0.6 };
  const spd = (p) => Math.max(0.25, Number(p.speed) || 1);                  // how fast a clip plays; its length on the timeline is what it plays divided by that
  const plen = (p) => (p.out - p.in) / spd(p);
  const lookCss = (p) => [FILTER_CSS[p.filter] || '', (p.bright || 0) ? `brightness(${1 + p.bright * 1.2})` : '', (p.contrast || 1) !== 1 ? `contrast(${p.contrast})` : '', (p.sat == null ? 1 : p.sat) !== 1 ? `saturate(${p.sat})` : ''].filter(Boolean).join(' ');
  const oid = () => 'o' + Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('');
  const rid = () => 'c' + Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('');
  const r3 = (x) => Math.round(x * 1000) / 1000;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const fmtT = (t) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60); return `${m}:${(t - m * 60).toFixed(1).padStart(4, '0')}`; };
  const fmtLen = (t) => { t = Math.max(0, Math.round(t || 0)); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; };
  const typing = (e) => (e.target.tagName === 'INPUT' ? !/^(range|checkbox|button)$/.test(e.target.type) : /^(TEXTAREA|SELECT)$/.test(e.target.tagName)) || e.target.isContentEditable;

  /* ------------------------------------------------------------------ the list of edits */
  async function newEdit(add) {                                            // a new edit (optionally starting with a clip) and open it
    const r = await api('POST', '/api/videoeditor', add ? { add } : {});
    location.hash = '#/video/' + r.doc.id;
    return r.doc;
  }

  function listView() {
    const root = h('div', { class: 'page ve-listpage' });
    const grid = h('div', { class: 've-list' });
    let dead = false;
    const card = (e) => {
      const t = e.thumb && e.thumb.strip;
      const boxH = 120;
      const thumb = t ? h('div', { class: 've-cthumb', style: { height: boxH + 'px', width: Math.round(boxH * t.w / t.h) + 'px', backgroundImage: `url(${mediaUrl('/media/edit/' + e.id + '/' + e.thumb.media + '/strip', { n: t.n })})`, backgroundSize: 'auto 100%' } })
        : h('div', { class: 've-cthumb none', style: { height: boxH + 'px', width: '70px' } }, icon('film', 22));
      return h('div', { class: 've-card' },
        h('a', { class: 've-clink', href: '#/video/' + e.id }, h('div', { class: 've-cwrap' }, thumb),
          h('b', {}, e.name), h('small', {}, `${fmtLen(e.duration)} · ${e.pieces} clip${e.pieces === 1 ? '' : 's'}`)),
        h('button', { class: 'btn icon ghost small', title: 'Delete this edit', 'aria-label': 'Delete ' + e.name, onclick: async () => {
          if (!confirm(`Delete "${e.name}"? Your original clips and downloads are not touched.`)) return;
          try { await api('DELETE', '/api/videoeditor/' + e.id); load(); } catch (err) { toast(err.message, true); }
        } }, icon('trash', 15)));
    };
    async function load() {
      try {
        const r = await api('GET', '/api/videoeditor');
        if (dead) return;
        fill(grid, r.edits.length ? r.edits.map(card)
          : h('div', { class: 'empty' }, 'No edits yet. Press New edit, then add a clip from My clips, your Downloads or your computer, and cut it on the timeline.'));
      } catch (e) { fill(grid, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message))); }
    }
    root.append(h('div', { class: 'section-title' }, h('h2', {}, 'Video editor'),
      h('button', { class: 'btn primary', onclick: async (ev) => { ev.currentTarget.disabled = true; try { await newEdit(); } catch (e) { toast(e.message, true); ev.target.disabled = false; } } }, icon('plus', 16), 'New edit')),
      h('p', { class: 'hint', style: { margin: '0 0 14px' } }, 'Cut, join and change clips by hand, like in a phone editor. Add clips the app made, videos you downloaded or any video on your computer. The automatic Editor (the picture-frame one) still makes your clips by itself; here you take them after and change them.'),
      grid);
    return { root, start: load, destroy() { dead = true; } };
  }

  /* ------------------------------------------------------------------ one edit */
  function editView(eid) {
    const st = { doc: null, sel: null, selOv: null, selAu: null, selCap: null, head: 0, pps: 70, playing: false, hist: [], redo: [], tab: 'clips', lib: null, busy: new Set() };
    let dead = false, saveTimer = null, savingNow = Promise.resolve(), pollTimer = null, raf = 0, loaded = false;
    const root = h('div', { class: 've' });

    /* --- history: every change keeps the way things were before it, so Undo and Redo work as many times as you like */
    const snapshot = () => JSON.stringify({ main: st.doc.main, overlays: st.doc.overlays, audio: st.doc.audio, captions: st.doc.captions || null, format: st.doc.format, res: st.doc.res, fit: st.doc.fit });
    const restore = (s) => { const o = JSON.parse(s); Object.assign(st.doc, o); };
    const pushHistory = (before) => { st.hist.push(before); if (st.hist.length > 100) st.hist.shift(); st.redo.length = 0; };
    function change(fn) {
      const before = snapshot();
      fn();
      if (snapshot() !== before) { pushHistory(before); afterChange(); }
    }
    function afterChange() {
      if (st.sel && !st.doc.main.some((p) => p.id === st.sel)) st.sel = null;
      if (st.selOv && !st.doc.overlays.some((o) => o.id === st.selOv)) st.selOv = null;
      if (st.selAu && !st.doc.audio.some((a) => a.id === st.selAu)) st.selAu = null; st.selCap = null;
      if (st.selCap && !(st.doc.captions && st.doc.captions.lines.some((l) => l.id === st.selCap))) st.selCap = null;
      st.head = clamp(st.head, 0, total());
      renderTimeline(); renderInspector(); renderControls(); showAt(st.head); scheduleSave();
    }
    function undo() { if (!st.hist.length) return; st.redo.push(snapshot()); restore(st.hist.pop()); afterChange(); }
    function redo() { if (!st.redo.length) return; st.hist.push(snapshot()); restore(st.redo.pop()); afterChange(); }

    /* --- saving: a moment after the last change, and when you leave */
    const statusEl = h('span', { class: 've-status hint' }, '');
    function scheduleSave() { statusEl.textContent = 'Saving...'; clearTimeout(saveTimer); saveTimer = setTimeout(save, 500); }
    function body() { return { name: nameIn.value, format: st.doc.format, res: st.doc.res, fit: st.doc.fit, main: st.doc.main, overlays: st.doc.overlays, audio: st.doc.audio, captions: st.doc.captions || undefined }; }
    function save() {
      clearTimeout(saveTimer); saveTimer = null;
      if (!st.doc) return Promise.resolve();
      savingNow = savingNow.then(async () => {
        try {
          const r = await api('POST', '/api/videoeditor/' + eid, body());
          if (!dead) { mergeMedia(r.doc.media); statusEl.textContent = 'Saved'; }
        } catch (e) { if (!dead) { statusEl.textContent = 'Not saved'; toast(e.message, true); } }
      });
      return savingNow;
    }
    function mergeMedia(media) {                                           // the server finishes the preview copy and the strip of pictures in the background
      let changed = false;
      for (const [id, m] of Object.entries(media)) {
        const old = st.doc.media[id];
        if (!old || old.proxy !== m.proxy || JSON.stringify(old.strip) !== JSON.stringify(m.strip) || (m.wave && !old.wave)) changed = true;
        if (!old) st.waveTries = 0;
        st.doc.media[id] = m;
      }
      for (const id of Object.keys(st.doc.media)) if (!(id in media)) { delete st.doc.media[id]; changed = true; }
      if (changed) { renderTimeline(); renderMedia(); if (!st.playing) showAt(st.head); }
    }

    /* --- the timeline in numbers */
    const layout = () => { let t = 0; return st.doc.main.map((p) => { const o = { p, start: t, len: plen(p) }; t += o.len; return o; }); };
    const total = () => st.doc.main.reduce((s, p) => s + plen(p), 0);
    function locate(t) {
      const L = layout();
      for (let i = 0; i < L.length; i++) if (t >= L[i].start - 1e-6 && t < L[i].start + L[i].len - 1e-6) return { i, ...L[i], off: t - L[i].start };
      return null;
    }
    const selIndex = () => st.doc.main.findIndex((p) => p.id === st.sel);

    /* --- the preview: two video elements, so the next piece is ready before the playhead gets there */
    const vids = [h('video', { class: 've-v', playsinline: true, preload: 'auto' }), h('video', { class: 've-v', playsinline: true, preload: 'auto' })];
    const bgv = h('video', { class: 've-bgv', muted: true, playsinline: true, preload: 'auto' });
    bgv.muted = true;
    const note = h('div', { class: 've-note', hidden: true });
    const ovLayer = h('div', { class: 've-ovlayer' });
    const capv = h('div', { class: 've-capv', hidden: true });
    const fx = h('div', { class: 've-fx', hidden: true });                 // a dip through black or white while a transition plays
    const pcv = h('canvas', { class: 've-pcv', hidden: true });            // the camera and the gameplay put somewhere else (drawn from the playing video)
    const stage = h('div', { class: 've-stage' }, bgv, vids[0], vids[1], pcv, fx, capv, ovLayer, note);
    const stageBox = h('div', { class: 've-stagebox' }, stage);
    let cur = 0, curIdx = -1;
    const urlFor = (mid) => { const m = st.doc.media[mid]; return !m || m.proxy === 'pending' ? '' : `/media/edit/${eid}/${mid}?` + new URLSearchParams({ t: TOKEN, v: m.proxy || 'o' }); };
    function seekVid(v, x) {
      const go = () => { try { v.currentTime = x; } catch (e) { /* not ready yet */ } };
      if (v.readyState >= 1) go(); else v.addEventListener('loadedmetadata', go, { once: true });
    }
    function loadPiece(v, p) {                                             // put the piece's video in this element, waiting at the piece's first frame
      const m = st.doc.media[p.media], url = urlFor(p.media), key = p.media + ':' + ((m && m.proxy) || 'o');
      if (!url) { v.removeAttribute('src'); v.dataset.key = ''; return false; }
      if (v.dataset.key !== key) { v.src = url; v.dataset.key = key; v.load(); }
      v.volume = clamp(p.volume, 0, 1); v.playbackRate = spd(p); v.style.filter = lookCss(p);
      return true;
    }
    const activeVid = () => vids[cur];
    /* --- the camera and the gameplay: the same sums as editdoc.panel_layout (Python), so the preview shows what the export makes */
    const panelsSet = (ps) => !!ps && (!!ps.swap || ['game', 'face'].some((k) => ps[k] && ['x', 'y'].some((a) => (ps[k][a] || 0) !== 0) || ps[k] && ps[k].s != null && ps[k].s !== 100));
    const sameShape = (m) => { const r = RATIO[st.doc.format] || RATIO.vertical; return !!(m && m.w && m.h && Math.abs((m.w / m.h) / r - 1) < 0.02); };
    function panelLayout(mp, ps, W, H) {
      const sx = W / mp.w, sy = H / mp.h, rect = (k) => { const [x0, y0, x1, y1] = mp[k]; return [x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy]; };
      const base = { game: rect('game'), face: rect('face') };
      let order = Object.keys(base).sort((a, b) => base[a][1] - base[b][1]);
      const top = base[order[0]][1], gap = Math.max(0, base[order[1]][1] - (base[order[0]][1] + base[order[0]][3]));
      if (ps.swap) { order = order.reverse(); let y = top; order.forEach((k) => { base[k][1] = y; y += base[k][3] + gap; }); }
      const panels = ['game', 'face'].map((k) => {
        const [x, y, w, h] = base[k], c = ps[k] || {}, z = (c.s == null ? 100 : c.s) / 100;
        const cx = x + w / 2 + (c.x || 0) / 100 * W, cy = y + h / 2 + (c.y || 0) / 100 * H;
        return { name: k, src: rect(k), dst: [cx - w * z / 2, cy - h * z / 2, w * z, h * z] };
      });
      return { strip: top, panels };
    }
    function paintPanels() {
      const p = st.doc && st.doc.main[curIdx], v = activeVid(), m = p && st.doc.media[p.media];
      vids.forEach((x) => { x.style.opacity = ''; });
      if (!p || !m || !m.panels || !panelsSet(p.panels) || !sameShape(m) || v.readyState < 2 || !v.videoWidth) { pcv.hidden = true; return; }
      const cw = Math.max(120, Math.round(Math.min(stage.clientWidth * (window.devicePixelRatio || 1), 1080))), ch = Math.round(cw / (RATIO[st.doc.format] || RATIO.vertical));
      if (pcv.width !== cw || pcv.height !== ch) { pcv.width = cw; pcv.height = ch; }
      const lay = panelLayout(m.panels, p.panels, cw, ch), kx = v.videoWidth / cw, ky = v.videoHeight / ch, g = pcv.getContext('2d');
      g.fillStyle = '#000'; g.fillRect(0, 0, cw, ch);
      g.drawImage(v, 0, 0, v.videoWidth, Math.max(1, lay.strip * ky), 0, 0, cw, Math.max(1, lay.strip));            // the title strip stays where it was
      lay.panels.forEach((q) => g.drawImage(v, q.src[0] * kx, q.src[1] * ky, q.src[2] * kx, q.src[3] * ky, q.dst[0], q.dst[1], q.dst[2], q.dst[3]));
      pcv.style.filter = lookCss(p); pcv.hidden = false; v.style.opacity = 0;
    }
    vids.forEach((v) => { v.addEventListener('seeked', paintPanels); v.addEventListener('loadeddata', paintPanels); });
    function paintStage() {
      const ratio = RATIO[st.doc.format] || RATIO.vertical, W = stageBox.clientWidth, H = stageBox.clientHeight;      // the biggest picture of that shape that fits the box
      if (W > 20 && H > 20) { const w = Math.min(W - 4, (H - 4) * ratio); stage.style.width = Math.round(w) + 'px'; stage.style.height = Math.round(w / ratio) + 'px'; }
      stage.classList.toggle('fill', st.doc.fit === 'fill'); stage.classList.toggle('blurfit', st.doc.fit === 'blur');
      vids.forEach((v, k) => { v.style.visibility = k === cur ? 'visible' : 'hidden'; });
    }
    function showAt(t) {                                                   // show the picture at timeline time t (paused)
      if (!st.doc) return;
      paintStage();
      const loc = locate(Math.min(t, Math.max(0, total() - 1e-3)));
      if (!loc) { note.hidden = false; note.textContent = st.doc.main.length ? '' : 'Add a clip to start.'; vids.forEach((v) => { v.pause(); v.removeAttribute('src'); v.dataset.key = ''; }); bgv.removeAttribute('src'); bgv.dataset.src = ''; curIdx = -1; paintHead(); return; }
      const v = activeVid();
      v.pause();
      const ok = loadPiece(v, loc.p);
      note.hidden = ok; note.textContent = ok ? '' : 'Getting the preview of this video ready...';
      if (ok) seekVid(v, loc.p.in + loc.off * spd(loc.p));
      curIdx = loc.i;
      syncBg(ok ? urlFor(loc.p.media) : '', loc.p.in + loc.off * spd(loc.p), false, loc.p);
      prepareNext(loc.i);
      paintPanels();
      paintHead();
    }
    function syncBg(url, at, playing, p) {                                    // the blurred copy behind the picture is a second element playing the same file
      if (st.doc.fit !== 'blur' || !url) { bgv.style.display = 'none'; bgv.pause(); return; }
      bgv.style.display = '';
      if (p) { bgv.style.filter = 'blur(22px) ' + lookCss(p); bgv.playbackRate = spd(p); }
      if (bgv.dataset.src !== url) { bgv.src = url; bgv.dataset.src = url; }
      seekVid(bgv, at);
      if (playing) bgv.play().catch(() => {}); else bgv.pause();
    }
    function prepareNext(i) {
      const next = st.doc.main[i + 1], other = vids[1 - cur];
      if (!next) { other.pause(); return; }
      if (loadPiece(other, next)) { other.pause(); seekVid(other, next.in); }
    }
    function play() {
      if (!total()) return;
      if (st.head >= total() - 0.05) st.head = 0;
      showAt(st.head);
      const loc = locate(st.head);
      if (!loc) return;
      const v = activeVid();
      v.volume = clamp(loc.p.volume, 0, 1);
      st.playing = true; renderControls();
      v.play().catch(() => { st.playing = false; renderControls(); });
      syncBg(urlFor(loc.p.media), v.currentTime, true, loc.p);
      syncAudio(st.head, true);
      cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
    }
    function pause() { st.playing = false; vids.forEach((v) => v.pause()); bgv.pause(); stopAudio(); paintTransition(st.head); cancelAnimationFrame(raf); renderControls(); }
    function tick() {
      if (!st.playing || dead) return;
      const L = layout(), o = L[curIdx], v = activeVid();
      if (!o) { pause(); return; }
      if (v.currentTime >= o.p.out - 0.03 || (v.ended && v.currentTime > o.p.in)) {
        if (curIdx + 1 < L.length) { advance(curIdx + 1); } else { st.head = total(); pause(); paintHead(); return; }
      } else if (!v.paused || v.seeking) {
        st.head = o.start + Math.max(0, (v.currentTime - o.p.in) / spd(o.p));
        paintHead(); syncAudio(st.head, true);
      }
      paintPanels();
      raf = requestAnimationFrame(tick);
    }
    function advance(i) {                                                  // the playhead reaches the next piece: the prepared element takes over
      const old = activeVid(), p = st.doc.main[i];
      cur = 1 - cur; curIdx = i;
      const v = activeVid();
      if (!loadPiece(v, p)) { note.hidden = false; note.textContent = 'Getting the preview of this video ready...'; pause(); return; }
      note.hidden = true;
      v.volume = clamp(p.volume, 0, 1);
      if (Math.abs(v.currentTime - p.in) > 0.3) seekVid(v, p.in);
      v.play().catch(() => {});
      old.pause(); paintStage(); syncBg(urlFor(p.media), p.in, true, p); prepareNext(i); paintPanels();
    }
    function seek(t) {
      const was = st.playing;
      if (was) pause();
      st.head = clamp(t, 0, total());
      showAt(st.head);
      if (was) play();
    }
    function paintTransition(t) {                                          // the way a clip starts, shown while the video plays (a still picture shows the clip as it is)
      const clear = () => { fx.hidden = true; vids.forEach((v) => { v.style.transform = ''; }); bgv.style.transform = ''; bgv.style.visibility = ''; };
      if (!st.playing || !st.doc.main.length) { clear(); return; }
      const loc = locate(Math.min(t, Math.max(0, total() - 1e-3)));
      if (!loc) { clear(); return; }
      const p = loc.p, off = loc.off, L = plen(p), i = loc.i, kind = i > 0 ? (p.trans || 'none') : 'none', len = p.trans_len || 0.6, nxt = st.doc.main[i + 1];
      let alpha = 0, color = '#000', scale = 1, shift = 0;
      if (kind === 'fade' || kind === 'flash') { const half = Math.min(len / 2, L / 3); if (off < half) { alpha = 1 - off / half; color = kind === 'fade' ? '#000' : '#fff'; } }
      else if (kind === 'zoom') { const d = Math.min(len, L / 2); if (off < d) scale = 1 + 0.3 * (1 - off / d); if (off < 0.12) { alpha = 1 - off / 0.12; color = '#fff'; } }
      else if (kind === 'slide') { const d = Math.min(len, L / 2); if (off < d) shift = (1 - off / d) * 100; }
      if (nxt && (nxt.trans === 'fade' || nxt.trans === 'flash')) { const half = Math.min((nxt.trans_len || 0.6) / 2, L / 3), rem = L - off; if (rem < half) { alpha = Math.max(alpha, 1 - rem / half); color = nxt.trans === 'fade' ? '#000' : '#fff'; } }
      fx.hidden = alpha <= 0.01; fx.style.background = color; fx.style.opacity = String(alpha);
      vids.forEach((v, k) => { v.style.transform = k === cur && (shift || scale !== 1) ? `translateX(${shift}%) scale(${scale})` : ''; });
      bgv.style.visibility = shift ? 'hidden' : ''; bgv.style.transform = scale !== 1 ? `scale(${1.2 * scale})` : '';
    }
    function showTime() { timeEl.textContent = `${fmtT(st.head)} / ${fmtT(total())}`; }

    /* --- the pieces of the main track */
    function addPiece(mid) {
      const m = st.doc.media[mid];
      if (!m) return;
      const id = rid();
      change(() => { st.doc.main.push({ id, media: mid, in: 0, out: m.duration, volume: 1, ...PIECE_DEFAULTS }); });
      st.sel = id;
      const L = layout(), o = L.find((x) => x.p.id === id);
      renderTimeline(); renderInspector();
      if (o) { seek(o.start); scrollToHead(true); }
    }
    function split() {
      const loc = locate(st.head);
      if (!loc || loc.off < MIN || loc.len - loc.off < MIN) { toast('Move the white line to the middle of a clip first, then split.', true); return; }
      change(() => {
        const p = st.doc.main[loc.i], q = { ...p, id: rid(), in: r3(p.in + loc.off * spd(p)), trans: 'none' };           // the second half starts in the middle of the clip: no transition there
        p.out = q.in;
        st.doc.main.splice(loc.i + 1, 0, q);
        st.sel = q.id;
      });
    }
    function removeSelected() {
      if (st.selCap && st.doc.captions) { const k = st.doc.captions.lines.findIndex((l) => l.id === st.selCap); if (k >= 0) { change(() => { st.doc.captions.lines.splice(k, 1); st.selCap = null; }); return; } }
      if (st.selAu) { const k = st.doc.audio.findIndex((a) => a.id === st.selAu); if (k >= 0) { change(() => { st.doc.audio.splice(k, 1); st.selAu = null; st.selCap = null; }); return; } }
      if (st.selOv) { const k = st.doc.overlays.findIndex((o) => o.id === st.selOv); if (k >= 0) { change(() => { st.doc.overlays.splice(k, 1); st.selOv = null; }); return; } }
      const i = selIndex();
      if (i < 0) { toast('Click a clip, a text or a sticker on the timeline first.', true); return; }
      change(() => { st.doc.main.splice(i, 1); st.sel = st.doc.main[Math.min(i, st.doc.main.length - 1)]?.id || null; });
    }

    /* --- the timeline on the screen */
    const timeEl = h('span', { class: 've-time' }, '0:00.0 / 0:00.0');
    const playBtn = h('button', { class: 'btn icon', title: 'Play or pause (Space)', 'aria-label': 'Play or pause', onclick: () => (st.playing ? pause() : play()) });
    const undoBtn = h('button', { class: 'btn icon ghost', title: 'Undo (Ctrl+Z)', 'aria-label': 'Undo', onclick: undo }, icon('undo', 17));
    const redoBtn = h('button', { class: 'btn icon ghost', title: 'Redo (Ctrl+Y)', 'aria-label': 'Redo', onclick: redo }, icon('redo', 17));
    const splitBtn = h('button', { class: 'btn small', title: 'Cut the clip in two at the white line (S)', onclick: split }, icon('scissors', 15), 'Split');
    const delBtn = h('button', { class: 'btn small', title: 'Delete the chosen clip (Delete)', onclick: removeSelected }, icon('trash', 15), 'Delete');
    const zoom = h('input', { type: 'range', min: 10, max: 300, step: 1, value: st.pps, class: 've-zoom', 'aria-label': 'Zoom the timeline' });
    zoom.addEventListener('input', () => setZoom(Number(zoom.value)));
    const inner = h('div', { class: 've-inner' });
    const scroll = h('div', { class: 've-scroll' }, inner);
    scroll.addEventListener('wheel', (e) => { if (e.ctrlKey) { e.preventDefault(); setZoom(clamp(st.pps * (e.deltaY < 0 ? 1.15 : 1 / 1.15), 10, 300), e.clientX); } }, { passive: false });
    const head = h('div', { class: 've-head' }, h('i'));
    function renderControls() {
      fill(playBtn, icon(st.playing ? 'pause' : 'play', 17));
      undoBtn.disabled = !st.hist.length; redoBtn.disabled = !st.redo.length;
      const L = layout();
      splitBtn.disabled = !locate(st.head) || !L.length; delBtn.disabled = selIndex() < 0 && !st.selOv && !st.selAu && !st.selCap;
      showTime();
    }
    function paintHead() {
      head.style.left = (st.head * st.pps) + 'px';
      showTime();
      paintOverlays(st.head); paintCaptions(st.head); paintTransition(st.head);
      if (st.playing) scrollToHead(false);
    }
    function scrollToHead(center) {
      const x = st.head * st.pps, w = scroll.clientWidth;
      if (center ? (x < scroll.scrollLeft + 40 || x > scroll.scrollLeft + w - 40) : x > scroll.scrollLeft + w - 50) scroll.scrollLeft = Math.max(0, x - w * 0.3);
      else if (x < scroll.scrollLeft) scroll.scrollLeft = Math.max(0, x - 40);
    }
    function setZoom(v, anchorX) {
      const before = anchorX != null ? (scroll.scrollLeft + anchorX - scroll.getBoundingClientRect().left) / st.pps : st.head;
      st.pps = clamp(Math.round(v), 10, 300); zoom.value = st.pps;
      renderTimeline();
      const pos = before * st.pps;
      scroll.scrollLeft = Math.max(0, pos - (anchorX != null ? anchorX - scroll.getBoundingClientRect().left : scroll.clientWidth * 0.3));
    }
    function stepFor() { return st.pps >= 150 ? 0.5 : st.pps >= 80 ? 1 : st.pps >= 40 ? 2 : st.pps >= 22 ? 5 : st.pps >= 14 ? 10 : 15; }
    function ruler() {
      const step = stepFor(), box = h('div', { class: 've-ruler' }), end = Math.max(total() + 8, scroll.clientWidth / st.pps);
      for (let t = 0; t <= end; t += step) box.append(h('span', { class: 've-tick', style: { left: (t * st.pps) + 'px' } }, fmtLen(t)));
      box.addEventListener('pointerdown', (e) => {
        box.setPointerCapture(e.pointerId);
        const at = (ev) => clamp((ev.clientX - inner.getBoundingClientRect().left) / st.pps, 0, total());
        seek(at(e));
        const move = (ev) => seek(at(ev)), up = () => { box.removeEventListener('pointermove', move); box.removeEventListener('pointerup', up); };
        box.addEventListener('pointermove', move); box.addEventListener('pointerup', up);
      });
      return box;
    }
    function tiles(p, m, wpx) {                                            // the strip of small pictures, the part that belongs to this piece
      if (!m || !m.strip) return null;
      const bh = 54, fw = Math.max(8, Math.round(m.strip.w * bh / m.strip.h)), n = m.strip.n, url = mediaUrl(`/media/edit/${eid}/${m.id}/strip`, { n });
      const count = Math.max(1, Math.ceil(wpx / fw)), out = h('div', { class: 've-tiles' });
      for (let k = 0; k < count; k++) {
        const idx = clamp(Math.floor(((p.in + (k + 0.5) * fw / st.pps * spd(p)) / m.duration) * n), 0, n - 1);
        out.append(h('i', { style: { width: fw + 'px', backgroundImage: `url(${url})`, backgroundSize: `${n * fw}px 100%`, backgroundPosition: `-${idx * fw}px 0` } }));
      }
      return out;
    }
    function blockEl(o, i) {
      const m = st.doc.media[o.p.media], w = Math.max(6, o.len * st.pps);
      const b = h('div', { class: 've-piece' + (o.p.id === st.sel ? ' sel' : '') + (m && m.proxy === 'error' ? ' bad' : ''), style: { left: (o.start * st.pps) + 'px', width: w + 'px' }, 'data-id': o.p.id },
        tiles(o.p, m, w), h('span', { class: 've-pname' }, (m ? m.name : 'Missing video')), h('span', { class: 've-plen' }, (spd(o.p) !== 1 ? spd(o.p) + '× · ' : '') + fmtLen(o.len)),
        h('span', { class: 've-grip l', title: 'Drag to trim the start' }), h('span', { class: 've-grip r', title: 'Drag to trim the end' }));
      if (o.p.volume === 0) b.append(h('span', { class: 've-pmute', title: 'Muted' }, 'Muted'));
      if (o.p.filter && o.p.filter !== 'none' || o.p.bright || (o.p.contrast || 1) !== 1 || (o.p.sat == null ? 1 : o.p.sat) !== 1) b.append(h('span', { class: 've-pfx', title: 'It has a colour look' }, '◐'));
      b.addEventListener('pointerdown', (e) => pieceDown(e, b, o.p.id));
      return b;
    }
    function transMark(o, i) {                                             // a small diamond on every cut: filled when a transition is set
      const kind = o.p.trans || 'none';
      const b = h('button', { class: 've-tmark' + (kind !== 'none' ? ' on' : ''), style: { left: (o.start * st.pps) + 'px' }, title: kind === 'none' ? 'Add a transition into this clip' : 'Transition: ' + (TRANS_NAMES.find((x) => x[0] === kind) || [0, kind])[1], 'aria-label': 'Transition into clip ' + (i + 1) }, '◆');
      b.addEventListener('pointerdown', (e) => e.stopPropagation());
      b.addEventListener('click', () => { st.sel = o.p.id; st.selOv = st.selAu = st.selCap = null; renderTimeline(); renderInspector(); renderControls(); const sl = inspector.querySelector('.ve-transsel'); if (sl) { sl.scrollIntoView({ block: 'nearest' }); sl.focus(); } });
      return b;
    }
    const marker = h('div', { class: 've-marker', hidden: true });
    let track = h('div', { class: 've-track' });
    const overlayById = (id) => st.doc.overlays.find((o) => o.id === id);
    function laneAssign() {                                                // overlays that are on at the same time go on rows of their own
      const items = st.doc.overlays.slice().sort((a, b) => a.start - b.start || a.end - b.end), lanes = [], ends = [];
      for (const o of items) {
        let k = ends.findIndex((e) => e <= o.start + 1e-6);
        if (k < 0) { k = ends.length; ends.push(0); lanes.push([]); }
        ends[k] = o.end; lanes[k].push(o);
      }
      return lanes;
    }
    function ovBlock(o) {
      const m = o.kind === 'image' ? st.doc.media[o.media] : null, w = Math.max(10, (o.end - o.start) * st.pps);
      const label = o.kind === 'text' ? o.text.split('\n')[0] : (m ? 'Sticker' : 'Missing picture');
      const b = h('div', { class: 've-ov ' + o.kind + (o.id === st.selOv ? ' sel' : ''), style: { left: (o.start * st.pps) + 'px', width: w + 'px' }, 'data-oid': o.id, title: label },
        o.kind === 'image' && m ? h('img', { alt: '', src: mediaUrl(`/media/edit/${eid}/${m.id}`) }) : null, h('span', { class: 've-ovname' }, label),
        h('span', { class: 've-grip l', title: 'Drag to change when it starts' }), h('span', { class: 've-grip r', title: 'Drag to change when it ends' }));
      b.addEventListener('pointerdown', (e) => ovDown(e, b, o.id));
      return b;
    }
    function renderTimeline() {
      if (!st.doc) return;
      const L = layout();
      inner.style.width = Math.max(total() * st.pps + 260, scroll.clientWidth) + 'px';
      track = h('div', { class: 've-track' }, L.map(blockEl), L.map((o, i) => (i ? transMark(o, i) : null)), marker);
      track.addEventListener('pointerdown', (e) => { if (e.target === track) { st.sel = null; st.selOv = null; st.selAu = null; st.selCap = null; renderTimeline(); renderInspector(); renderControls(); paintOverlays(st.head); } });
      const lanes = laneAssign();
      const lanesEl = lanes.length ? h('div', { class: 've-lanes' }, lanes.map((lane) => h('div', { class: 've-lane' }, lane.map(ovBlock)))) : null;
      if (lanesEl) lanesEl.addEventListener('pointerdown', (e) => { if (e.target.classList.contains('ve-lane')) { st.selOv = null; st.selAu = null; st.selCap = null; renderTimeline(); renderInspector(); renderControls(); paintOverlays(st.head); } });
      const alanes = audioLaneAssign();
      const alanesEl = alanes.length ? h('div', { class: 've-lanes' }, alanes.map((lane) => h('div', { class: 've-lane' }, lane.map(auBlock)))) : null;
      if (alanesEl) alanesEl.addEventListener('pointerdown', (e) => { if (e.target.classList.contains('ve-lane')) { st.selAu = null; st.selCap = null; renderTimeline(); renderInspector(); renderControls(); } });
      const lines = st.doc.captions && st.doc.captions.on !== false ? st.doc.captions.lines : [];
      const clanesEl = lines.length ? h('div', { class: 've-lanes' }, h('div', { class: 've-lane' }, lines.map(capBlock))) : null;
      if (clanesEl) clanesEl.addEventListener('pointerdown', (e) => { if (e.target.classList.contains('ve-lane')) { st.selCap = null; renderTimeline(); renderInspector(); renderControls(); } });
      fill(inner, ruler(), track, lanesEl, clanesEl, alanesEl, head);
      head.style.left = (st.head * st.pps) + 'px';
      if (!L.length) track.append(h('div', { class: 've-empty' }, 'Your clips will appear here. Add one from the left.'));
    }

    /* --- dragging in the timeline: a grip trims a piece, the middle of a piece moves it */
    function pieceDown(e, b, id) {
      if (e.button !== 0) return;
      st.sel = id; st.selOv = null; st.selAu = null; st.selCap = null; renderInspector(); renderControls(); paintOverlays(st.head);
      document.querySelectorAll('.ve-piece.sel, .ve-ov.sel, .ve-au.sel, .ve-cap.sel').forEach((x) => x.classList.remove('sel')); b.classList.add('sel');
      const p = st.doc.main.find((x) => x.id === id), m = st.doc.media[p.media];
      const before = snapshot(), x0 = e.clientX;
      const grip = e.target.classList.contains('ve-grip') ? (e.target.classList.contains('l') ? 'l' : 'r') : '';
      const in0 = p.in, out0 = p.out;
      let moved = false, drop = -1;
      b.setPointerCapture(e.pointerId);
      const livePositions = () => { layout().forEach((o) => { const el = track.querySelector(`[data-id="${o.p.id}"]`); if (el) { el.style.left = (o.start * st.pps) + 'px'; el.style.width = Math.max(6, o.len * st.pps) + 'px'; } }); inner.style.width = Math.max(total() * st.pps + 260, scroll.clientWidth) + 'px'; };
      const move = (ev) => {
        const dx = ev.clientX - x0;
        if (!moved && Math.abs(dx) < 4) return;
        moved = true;
        if (grip) {
          const dt = dx / st.pps;
          if (grip === 'l') p.in = r3(clamp(in0 + dt * spd(p), 0, out0 - MIN)); else p.out = r3(clamp(out0 + dt * spd(p), in0 + MIN, m.duration));
          livePositions();
          b.querySelector('.ve-plen').textContent = (spd(p) !== 1 ? spd(p) + '× · ' : '') + fmtLen(plen(p));
        } else {
          b.classList.add('dragging'); b.style.transform = `translateX(${dx}px)`;
          const others = layout().filter((o) => o.p.id !== id), centre = parseFloat(b.style.left) + dx + parseFloat(b.style.width) / 2;
          drop = others.filter((o) => (o.start + o.len / 2) * st.pps < centre).length;
          const at = drop < others.length ? others[drop].start : others.length ? others[others.length - 1].start + others[others.length - 1].len : 0;
          marker.hidden = false; marker.style.left = (at * st.pps) + 'px';
        }
      };
      const up = (ev) => {
        b.removeEventListener('pointermove', move); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', up);
        marker.hidden = true;
        if (moved && !grip && drop >= 0) {
          const i = st.doc.main.findIndex((x) => x.id === id), [it] = st.doc.main.splice(i, 1);
          st.doc.main.splice(drop, 0, it);
        }
        if (snapshot() !== before) { pushHistory(before); afterChange(); } else { renderTimeline(); }
        if (!moved && !grip && ev.type === 'pointerup') { seek((ev.clientX - inner.getBoundingClientRect().left) / st.pps); renderControls(); }       // a click puts the white line there, so Split cuts at that spot
      };
      b.addEventListener('pointermove', move); b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up);
    }

    /* --- text, stickers and pictures */
    function selectOverlay(id) {
      st.selOv = id; st.sel = null; st.selAu = null; st.selCap = null;
      document.querySelectorAll('.ve-piece.sel, .ve-ov.sel, .ve-au.sel, .ve-cap.sel').forEach((x) => x.classList.remove('sel'));
      document.querySelectorAll(`.ve-ov[data-oid="${id}"]`).forEach((x) => x.classList.add('sel'));
      renderInspector(); renderControls(); paintOverlays(st.head);
    }
    function ovDown(e, b, id) {                                            // on the timeline: the middle moves it in time, a grip changes when it starts or ends
      if (e.button !== 0) return;
      selectOverlay(id);
      const o = overlayById(id), before = snapshot(), x0 = e.clientX, s0 = o.start, e0 = o.end;
      const grip = e.target.classList.contains('ve-grip') ? (e.target.classList.contains('l') ? 'l' : 'r') : '';
      let moved = false;
      b.setPointerCapture(e.pointerId);
      const move = (ev) => {
        const dt = (ev.clientX - x0) / st.pps;
        if (!moved && Math.abs(ev.clientX - x0) < 4) return;
        moved = true;
        if (grip === 'l') o.start = r3(clamp(s0 + dt, 0, e0 - MIN));
        else if (grip === 'r') o.end = r3(Math.max(s0 + MIN, e0 + dt));
        else { o.start = r3(Math.max(0, s0 + dt)); o.end = r3(o.start + (e0 - s0)); }
        b.style.left = (o.start * st.pps) + 'px'; b.style.width = Math.max(10, (o.end - o.start) * st.pps) + 'px';
        paintOverlays(st.head);
      };
      const up = (ev) => {
        b.removeEventListener('pointermove', move); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', up);
        if (snapshot() !== before) { pushHistory(before); afterChange(); selectOverlay(id); }
        else if (ev.type === 'pointerup') { const t = (ev.clientX - inner.getBoundingClientRect().left) / st.pps; seek(clamp(t, o.start, o.end - 0.01)); renderControls(); }       // a click puts the white line there, so you see it
      };
      b.addEventListener('pointermove', move); b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up);
    }
    /* --- captions: lines of words that were said (or typed), drawn like the captions of the app's own clips */
    const CAP_LOOKS = { pop: { text: '#FFFFFF', highlight: '#FFE600', outline: '#000000', upper: true, highlight_on: true }, green: { text: '#FFFFFF', highlight: '#39FF14', outline: '#000000', upper: true, highlight_on: true },
      minimal: { text: '#FFFFFF', highlight: '#FFFFFF', outline: '#000000', upper: false, highlight_on: false } };
    const CAP_SIZES = { small: 0.8, medium: 1, large: 1.25, xlarge: 1.5 };
    const caps = () => st.doc.captions;
    const ensureCaps = () => { if (!st.doc.captions) st.doc.captions = { on: true, style: 'pop', design: {}, lines: [] }; return st.doc.captions; };
    const capLine = (id) => (caps() ? caps().lines.find((l) => l.id === id) : null);
    const kid = () => 'k' + Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('');
    const capWords = (l) => { if (l.words && l.words.length) return l.words; const t = l.text.split(' ').filter(Boolean), span = (l.end - l.start) / Math.max(1, t.length); return t.map((w, i) => ({ w, s: l.start + i * span, e: l.start + (i + 1) * span })); };
    function capLook() { const c = caps(), d = c.design || {}; return { ...CAP_LOOKS[c.style] || CAP_LOOKS.pop, ...d, words: d.words || 3, font: d.font || 'Arial' }; }
    function paintCaptions(t) {                                            // the words on the picture, about as the finished video draws them
      const c = caps();
      const line = c && c.on !== false && c.lines.find((l) => t >= l.start - 1e-6 && t < l.end - 1e-6);
      if (!line) { capv.hidden = true; return; }
      const look = capLook(), ws = capWords(line);
      let at = 0;
      for (let i = 0; i < ws.length; i++) if (ws[i].s <= t + 1e-6) at = i;
      const per = Math.max(1, look.words), from = Math.floor(at / per) * per, chunk = ws.slice(from, from + per);
      const H = stage.clientHeight || 600, d = c.design || {}, fs = 0.052 * H * (CAP_SIZES[d.size || 'medium'] || 1) * ((d.caption_scale || 100) / 100);
      const y = d.caption_y != null ? d.caption_y : ({ bottom: 69, middle: 50, top: 15 }[d.position || 'bottom']);
      capv.hidden = false;
      capv.style.top = y + '%'; capv.style.fontFamily = `"${look.font}", Arial, sans-serif`; capv.style.fontSize = fs + 'px'; capv.style.webkitTextStroke = (fs * 0.14) + 'px ' + look.outline;
      fill(capv, chunk.map((w, k) => { const sp = h('span', {}, look.upper ? w.w.toUpperCase() : w.w); sp.style.color = look.highlight_on && from + k === at ? look.highlight : look.text; return [sp, ' ']; }));
    }
    function capBlock(l) {
      const w = Math.max(10, (l.end - l.start) * st.pps);
      const b = h('div', { class: 've-cap' + (l.id === st.selCap ? ' sel' : ''), style: { left: (l.start * st.pps) + 'px', width: w + 'px' }, 'data-kid': l.id, title: l.text },
        h('span', { class: 've-capname' }, l.text), h('span', { class: 've-grip l', title: 'Drag to change when it starts' }), h('span', { class: 've-grip r', title: 'Drag to change when it ends' }));
      b.addEventListener('pointerdown', (e) => capDown(e, b, l.id));
      return b;
    }
    function selectCaption(id) {
      st.selCap = id; st.sel = null; st.selOv = null; st.selAu = null;
      document.querySelectorAll('.ve-piece.sel, .ve-ov.sel, .ve-au.sel, .ve-cap.sel').forEach((x) => x.classList.remove('sel'));
      document.querySelectorAll(`.ve-cap[data-kid="${id}"]`).forEach((x) => x.classList.add('sel'));
      renderInspector(); renderControls(); paintOverlays(st.head);
    }
    function capDown(e, b, id) {                                           // the middle moves a line in time, the grips change when it starts or ends
      if (e.button !== 0) return;
      selectCaption(id);
      const l = capLine(id), before = snapshot(), x0 = e.clientX, s0 = l.start, e0 = l.end, w0 = l.words ? l.words.map((w) => ({ ...w })) : null;
      const grip = e.target.classList.contains('ve-grip') ? (e.target.classList.contains('l') ? 'l' : 'r') : '';
      let moved = false;
      b.setPointerCapture(e.pointerId);
      const move = (ev) => {
        const dt = (ev.clientX - x0) / st.pps;
        if (!moved && Math.abs(ev.clientX - x0) < 4) return;
        moved = true;
        if (grip === 'l') { l.start = r3(clamp(s0 + dt, 0, e0 - MIN)); delete l.words; }
        else if (grip === 'r') { l.end = r3(Math.max(s0 + MIN, e0 + dt)); delete l.words; }
        else { const d = Math.max(-s0, dt); l.start = r3(s0 + d); l.end = r3(e0 + d); if (w0) l.words = w0.map((w) => ({ ...w, s: r3(w.s + d), e: r3(w.e + d) })); }
        b.style.left = (l.start * st.pps) + 'px'; b.style.width = Math.max(10, (l.end - l.start) * st.pps) + 'px';
        paintCaptions(st.head);
      };
      const up = (ev) => {
        b.removeEventListener('pointermove', move); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', up);
        caps().lines.sort((a, c) => a.start - c.start);
        if (snapshot() !== before) { pushHistory(before); afterChange(); selectCaption(id); renderMedia(); }
        else if (ev.type === 'pointerup') { const t = (ev.clientX - inner.getBoundingClientRect().left) / st.pps; seek(clamp(t, l.start, l.end - 0.01)); renderControls(); }
      };
      b.addEventListener('pointermove', move); b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up);
    }
    let capTimer = null;
    async function makeCaptions(translate) {                               // listen to the speech of the clips on the timeline (a background job), then take the lines it wrote
      await save();
      st.cap = { message: 'Getting the sound ready...' }; renderMedia();
      try { await api('POST', `/api/videoeditor/${eid}/captions`, { translate }); } catch (e) { toast(e.message, true); st.cap = null; renderMedia(); return; }
      clearInterval(capTimer);
      capTimer = setInterval(async () => {
        try {
          const s = await api('GET', `/api/videoeditor/${eid}/captions`);
          if (s.state === 'running') { st.cap = { message: s.message }; const el = mediaBox.querySelector('.ve-capstatus'); if (el) el.textContent = s.message; return; }
          clearInterval(capTimer); st.cap = null;
          if (s.state === 'done') {
            const r = await api('GET', '/api/videoeditor/' + eid);
            change(() => { st.doc.captions = r.doc.captions; });
            toast(`Captions made from ${s.words} words. Fix any word by changing its line.`);
          } else toast(s.message || 'Could not make the captions.', true);
        } catch (e) { clearInterval(capTimer); st.cap = null; toast(e.message, true); }
        renderMedia();
      }, 1200);
    }
    function addCaptionLine() {
      const start = startFor(), line = { id: kid(), start, end: r3(start + 2), text: 'New caption' };
      change(() => { ensureCaps().lines.push(line); caps().lines.sort((a, c) => a.start - c.start); });
      selectCaption(line.id); renderTimeline(); renderMedia();
    }
    function captionsTab(body) {
      const c = caps(), d = c ? c.design : {};
      const running = !!st.cap;
      const lang = h('select', { 'aria-label': 'Which words' }, [['en', 'In English'], ['spoken', 'As spoken']].map(([v, t]) => h('option', { value: v }, t)));
      lang.value = st.capTranslate === false ? 'spoken' : 'en';
      lang.addEventListener('change', () => { st.capTranslate = lang.value === 'en'; });
      body.push(h('div', { class: 'hint' }, 'The app listens to the speech of the clips on the timeline and writes it as captions, the same look as the captions of your automatic clips. You can then fix the words and change how they look.'),
        h('div', { class: 'dfield' }, h('label', {}, 'Write the words'), lang, h('div', { class: 'hint' }, '"In English" writes English even when someone speaks another language.')),
        h('button', { class: 'btn small primary', disabled: running || !st.doc.main.length, onclick: () => makeCaptions(lang.value === 'en') }, icon('sparkle', 14), c && c.lines.length ? 'Make them again' : 'Make captions from the speech'),
        running ? h('div', { class: 'hint ve-capstatus' }, st.cap.message) : null,
        c && c.lines.length ? h('div', { class: 'hint' }, 'Making them again replaces the lines below (the look stays).') : null);
      if (!c) return;
      let burst = null;
      const live = (fn) => { if (!burst) burst = snapshot(); fn(); paintCaptions(st.head); statusEl.textContent = 'Saving...'; };
      const commit = () => { if (burst && snapshot() !== burst) { pushHistory(burst); renderControls(); scheduleSave(); } burst = null; };
      const range = (label, key, min, max, step, dflt, fmt) => {
        const inp = h('input', { type: 'range', min, max, step, value: d[key] != null ? d[key] : dflt, 'aria-label': label }), num = h('b', {}, fmt(d[key] != null ? d[key] : dflt));
        inp.addEventListener('input', () => live(() => { c.design[key] = Number(inp.value); num.textContent = fmt(c.design[key]); }));
        inp.addEventListener('change', commit);
        return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
      };
      const colour = (label, key) => {
        const look = capLook(), inp = h('input', { type: 'color', value: (c.design[key] || look[key]).toLowerCase(), 'aria-label': label });
        inp.addEventListener('input', () => live(() => { c.design[key] = inp.value.toUpperCase(); }));
        inp.addEventListener('change', commit);
        return h('div', { class: 've-colorrow' }, h('label', {}, label), inp);
      };
      const flag = (label, key, dflt) => {
        const box = h('input', { type: 'checkbox', checked: d[key] != null ? !!d[key] : dflt, 'aria-label': label });
        box.addEventListener('change', () => change(() => { c.design[key] = box.checked; }));
        return h('label', { class: 've-check' }, box, h('span', {}, label));
      };
      const select = (label, options, value, onChange) => { const sl = h('select', { 'aria-label': label }, options.map(([v, t]) => h('option', { value: v }, t))); sl.value = value; sl.addEventListener('change', () => onChange(sl.value)); return h('div', { class: 'dfield' }, h('label', {}, label), sl); };
      const exact = h('input', { type: 'checkbox', checked: d.caption_y != null, 'aria-label': 'Choose the height' });
      exact.addEventListener('change', () => change(() => { if (exact.checked) c.design.caption_y = 70; else delete c.design.caption_y; renderMedia(); }));
      body.push(h('label', { class: 've-check' }, h('input', { type: 'checkbox', checked: c.on !== false, 'aria-label': 'Show the captions', onchange: (e) => change(() => { c.on = e.target.checked; }) }), h('span', {}, 'Show the captions')),
        h('div', { class: 'dhead' }, 'How they look'),
        select('Style', [['pop', 'Pop (yellow word)'], ['green', 'Green word'], ['minimal', 'Minimal']], c.style || 'pop', (v) => change(() => { c.style = v; delete c.design.text; delete c.design.highlight; delete c.design.outline; renderMedia(); })),
        select('Font', FONTS.map((f) => [f, f]), d.font || 'Arial', (v) => change(() => { c.design.font = v; })),
        range('Size', 'caption_scale', 50, 200, 5, 100, (v) => v + '%'),
        range('Words at once', 'words', 1, 5, 1, 3, (v) => String(v)),
        h('label', { class: 've-check' }, exact, h('span', {}, 'Choose the height myself (else: low on the picture)')),
        d.caption_y != null ? range('Height', 'caption_y', 5, 95, 1, 70, (v) => v + '%') : null,
        flag('Capital letters', 'upper', capLook().upper), flag('Colour the word being said', 'highlight_on', capLook().highlight_on),
        colour('Words', 'text'), colour('The word being said', 'highlight'), colour('Outline', 'outline'),
        h('div', { class: 'dhead' }, `Lines (${c.lines.length})`),
        h('div', { class: 'wacts' }, h('button', { class: 'btn small', onclick: addCaptionLine }, icon('plus', 14), 'Add a line here'),
          c.lines.length ? h('button', { class: 'btn small ghost', onclick: () => { if (confirm('Take all the caption lines away?')) change(() => { c.lines = []; st.selCap = null; renderMedia(); }); } }, 'Clear all') : null),
        c.lines.map((l) => {
          const input = h('input', { type: 'text', class: 've-capin', value: l.text, maxlength: 200, 'aria-label': 'Caption at ' + fmtT(l.start) });
          input.addEventListener('focus', () => { selectCaption(l.id); seek(clamp(l.start + 0.01, 0, total())); });
          input.addEventListener('change', () => { const t = input.value.replace(/[{}\\<>]/g, '').replace(/\s+/g, ' ').trim(); if (!t) { input.value = l.text; toast('A caption can\'t be empty. Press the bin to take it away.', true); return; } if (t !== l.text) change(() => { l.text = t; delete l.words; }); });
          return h('div', { class: 've-capline' + (l.id === st.selCap ? ' sel' : ''), 'data-kid': l.id }, h('small', { class: 've-captime' }, fmtT(l.start)), input,
            h('button', { class: 'btn icon ghost small', title: 'Take this line away', 'aria-label': 'Delete the caption at ' + fmtT(l.start), onclick: () => change(() => { c.lines = c.lines.filter((x) => x.id !== l.id); if (st.selCap === l.id) st.selCap = null; renderMedia(); }) }, icon('trash', 14)));
        }));
    }
    /* --- sounds: music, sound effects and a voice-over, on rows under the clips */
    const audioById = (id) => st.doc.audio.find((a) => a.id === id);
    const auLen = (a) => a.out - a.in;
    function audioLaneAssign() {
      const items = st.doc.audio.slice().sort((a, b) => a.start - b.start), lanes = [], ends = [];
      for (const a of items) {
        let k = ends.findIndex((e) => e <= a.start + 1e-6);
        if (k < 0) { k = ends.length; ends.push(0); lanes.push([]); }
        ends[k] = a.start + auLen(a); lanes[k].push(a);
      }
      return lanes;
    }
    function drawWave(canvas, m, a) {                                      // the loudness of the part of the sound that this block plays
      const w = canvas.width, hh = canvas.height, x = canvas.getContext('2d');
      x.clearRect(0, 0, w, hh);
      if (!m || !m.wave || !m.wave.length) return;
      const n = m.wave.length;
      x.fillStyle = 'rgba(255,255,255,.75)';
      for (let px = 0; px < w; px++) {
        const t0 = a.in + (px / w) * auLen(a), t1 = a.in + ((px + 1) / w) * auLen(a);
        let top = 0;
        for (let i = Math.floor(t0 / m.duration * n); i <= Math.min(n - 1, Math.floor(t1 / m.duration * n)); i++) top = Math.max(top, m.wave[i]);
        const bar = Math.max(1, Math.round(top / 100 * hh));
        x.fillRect(px, (hh - bar) / 2, 1, bar);
      }
    }
    function auBlock(a) {
      const m = st.doc.media[a.media], w = Math.max(10, auLen(a) * st.pps);
      const canvas = h('canvas', { class: 've-wave', width: Math.min(4000, Math.round(w)), height: 22 });
      const b = h('div', { class: 've-au ' + a.kind + (a.id === st.selAu ? ' sel' : ''), style: { left: (a.start * st.pps) + 'px', width: w + 'px' }, 'data-aid': a.id, title: (m ? m.name : 'Missing sound') },
        canvas, h('span', { class: 've-auname' }, m ? m.name : 'Missing sound'),
        h('span', { class: 've-grip l', title: 'Drag to cut off the start of the sound' }), h('span', { class: 've-grip r', title: 'Drag to cut off the end of the sound' }));
      drawWave(canvas, m, a);
      b.addEventListener('pointerdown', (e) => auDown(e, b, a.id));
      return b;
    }
    function selectAudio(id) {
      st.selAu = id; st.sel = null; st.selOv = null; st.selCap = null;
      document.querySelectorAll('.ve-piece.sel, .ve-ov.sel, .ve-au.sel, .ve-cap.sel').forEach((x) => x.classList.remove('sel'));
      document.querySelectorAll(`.ve-au[data-aid="${id}"]`).forEach((x) => x.classList.add('sel'));
      renderInspector(); renderControls(); paintOverlays(st.head);
    }
    function auDown(e, b, id) {                                            // the middle moves the sound in time, the left grip cuts off its start, the right grip its end
      if (e.button !== 0) return;
      selectAudio(id);
      const a = audioById(id), m = st.doc.media[a.media], before = snapshot(), x0 = e.clientX, s0 = a.start, in0 = a.in, out0 = a.out;
      const grip = e.target.classList.contains('ve-grip') ? (e.target.classList.contains('l') ? 'l' : 'r') : '';
      let moved = false;
      b.setPointerCapture(e.pointerId);
      const move = (ev) => {
        const dt = (ev.clientX - x0) / st.pps;
        if (!moved && Math.abs(ev.clientX - x0) < 4) return;
        moved = true;
        if (grip === 'l') { const d = clamp(dt, -Math.min(in0, s0), out0 - in0 - MIN); a.in = r3(in0 + d); a.start = r3(s0 + d); }       // what is left stays at the same moment of the video
        else if (grip === 'r') a.out = r3(clamp(out0 + dt, in0 + MIN, m ? m.duration : out0));
        else a.start = r3(Math.max(0, s0 + dt));
        b.style.left = (a.start * st.pps) + 'px'; b.style.width = Math.max(10, auLen(a) * st.pps) + 'px';
      };
      const up = (ev) => {
        b.removeEventListener('pointermove', move); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', up);
        if (snapshot() !== before) { pushHistory(before); afterChange(); selectAudio(id); }
        else if (ev.type === 'pointerup') { renderControls(); }
      };
      b.addEventListener('pointermove', move); b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up);
    }
    /* the sound in the preview: one audio element for each sound, started and stopped as the white line goes by */
    const auEls = new Map();
    function syncAudio(t, playing) {
      const ids = new Set(st.doc.audio.map((a) => a.id));
      for (const [id, el] of auEls) if (!ids.has(id)) { el.pause(); auEls.delete(id); }
      for (const a of st.doc.audio) {
        const m = st.doc.media[a.media];
        if (!m) continue;
        let el = auEls.get(a.id);
        if (!el) { el = new Audio(); el.preload = 'auto'; el.src = mediaUrl(`/media/edit/${eid}/${a.media}`); auEls.set(a.id, el); }
        const inside = t >= a.start - 1e-6 && t < a.start + auLen(a) - 1e-6;
        if (playing && inside) {
          const want = a.in + (t - a.start);
          if (el.paused || Math.abs(el.currentTime - want) > 0.35) { try { el.currentTime = want; } catch (e) { /* not ready yet */ } el.play().catch(() => {}); }
          let f = 1;
          if (a.fade_in > 0) f = Math.min(f, (t - a.start) / a.fade_in);
          if (a.fade_out > 0) f = Math.min(f, (a.start + auLen(a) - t) / a.fade_out);
          el.volume = clamp(a.volume * clamp(f, 0, 1), 0, 1);
        } else if (!el.paused) el.pause();
      }
    }
    const stopAudio = () => { for (const el of auEls.values()) el.pause(); };
    const ovEls = new Map();                                               // the overlays that are drawn on the picture, by id
    let inspectorSync = () => {};
    function buildOvEl(o) {
      const px = Math.max(6, o.size / 100 * (stage.clientHeight || 600)), isSel = o.id === st.selOv;
      let el;
      if (o.kind === 'text') {
        const span = h('span', {}, o.text);
        el = h('div', { class: 've-ovi text' }, span);
        Object.assign(el.style, { fontFamily: `"${o.font}", Arial, sans-serif`, fontSize: px + 'px', fontWeight: o.bold ? '700' : '400', color: o.color });
        if (o.bg) { span.style.background = o.bg; span.style.padding = `${px * 0.22}px ${px * 0.32}px`; span.style.borderRadius = '3px'; }
        else if (o.outline) { span.style.webkitTextStroke = `${px * 0.16}px ${o.outline}`; span.style.paintOrder = 'stroke fill'; }
        if (o.upper) span.style.textTransform = 'uppercase';
        if (o.shadow) span.style.textShadow = `0 ${px * 0.05}px ${px * 0.06}px rgba(0,0,0,.55)`;
        el.addEventListener('dblclick', () => { const t = inspector.querySelector('textarea'); if (t) { t.focus(); t.select(); } });
      } else {
        el = h('div', { class: 've-ovi pic' }, h('img', { alt: '', draggable: 'false', src: mediaUrl(`/media/edit/${eid}/${o.media}`) }));
        el.style.width = (o.size / 100 * (stage.clientWidth || 340)) + 'px';
      }
      if (isSel) { el.classList.add('sel'); el.append(h('span', { class: 've-ovh', title: 'Drag to make it bigger or smaller' })); }
      el.addEventListener('pointerdown', (e) => ovStageDown(e, el, o.id));
      return el;
    }
    function paintOverlays(t) {
      if (!st.doc || !st.doc.overlays) return;
      const ids = new Set(st.doc.overlays.map((o) => o.id));
      for (const [id, rec] of ovEls) if (!ids.has(id)) { rec.el.remove(); ovEls.delete(id); }
      for (const o of st.doc.overlays) {
        const on = t >= o.start - 1e-6 && t < o.end - 1e-6;
        let rec = ovEls.get(o.id);
        if (!on) { if (rec) rec.el.style.display = 'none'; continue; }
        const key = JSON.stringify([o.text, o.font, o.size, o.color, o.outline, o.bg, o.bold, o.shadow, o.upper, o.media, o.id === st.selOv, stage.clientHeight, stage.clientWidth]);
        if (!rec || rec.key !== key) { if (rec) rec.el.remove(); rec = { el: buildOvEl(o), key }; ovEls.set(o.id, rec); ovLayer.append(rec.el); }
        const p = t - o.start, q = o.end - t, el = rec.el, H = stage.clientHeight || 600;
        let fade = 1, grow = 1, rise = 0;
        if (st.playing) {                                                  // the way it arrives is only shown while playing, so a still picture shows it as it will end up
          if (o.anim === 'fade' || o.anim === 'slide') fade = Math.min(1, p / 0.25, q / 0.25);
          if (o.anim === 'pop') grow = p < 0.18 ? 0.4 + 0.75 * p / 0.18 : p < 0.32 ? 1.15 - 0.15 * (p - 0.18) / 0.14 : 1;
          if (o.anim === 'slide' && p < 0.3) rise = (1 - p / 0.3) * 0.04 * H;
        }
        el.style.display = '';
        el.style.left = o.x + '%'; el.style.top = o.y + '%';
        el.style.opacity = String(clamp(o.opacity / 100 * Math.max(0, fade), 0, 1));
        el.style.transform = `translate(-50%, -50%) translateY(${rise}px) rotate(${o.rot || 0}deg) scale(${grow})`;
      }
    }
    function ovStageDown(e, el, id) {                                      // on the picture: drag to move it, drag the round handle to change its size
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      const wasSelected = st.selOv === id;
      if (!wasSelected) selectOverlay(id);
      const o = overlayById(id), before = snapshot(), rect = stage.getBoundingClientRect();
      const handle = e.target.classList.contains('ve-ovh');
      const x0 = e.clientX, y0 = e.clientY, ox = o.x, oy = o.y, size0 = o.size, lim = o.kind === 'text' ? TEXT_LIMITS : IMAGE_LIMITS;
      const cx = rect.left + o.x / 100 * rect.width, cy = rect.top + o.y / 100 * rect.height, d0 = Math.hypot(e.clientX - cx, e.clientY - cy) || 1;
      let moved = false;                                                   // listened to on the whole page: the element on the picture is rebuilt while its size changes
      const move = (ev) => {
        if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 3) return;
        moved = true;
        if (handle) o.size = Math.round(clamp(size0 * Math.hypot(ev.clientX - cx, ev.clientY - cy) / d0, lim.min, lim.max) * 10) / 10;
        else { o.x = Math.round(clamp(ox + (ev.clientX - x0) / rect.width * 100, 0, 100) * 10) / 10; o.y = Math.round(clamp(oy + (ev.clientY - y0) / rect.height * 100, 0, 100) * 10) / 10; }
        paintOverlays(st.head); inspectorSync(); statusEl.textContent = 'Saving...';
      };
      const up = () => {
        window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
        if (snapshot() !== before) { pushHistory(before); renderTimeline(); renderControls(); scheduleSave(); } else statusEl.textContent = statusEl.textContent === 'Saving...' ? 'Saved' : statusEl.textContent;
      };
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    }
    function startFor() { const t = total(); return r3(st.head >= t - 0.5 ? Math.max(0, t - 3) : st.head); }
    function addOverlay(o) {
      change(() => { st.doc.overlays.push(o); });
      selectOverlay(o.id);
      renderTimeline();
    }
    function addText(preset) {
      const start = startFor();
      addOverlay({ id: oid(), kind: 'text', start, end: r3(start + 3), x: 50, y: 50, rot: 0, opacity: 100, text: 'Your text', font: 'Arial', size: 7, color: '#FFFFFF', outline: '#000000', bg: '', bold: true, shadow: false, upper: false, anim: 'pop', ...preset });
      setTimeout(() => { const t = inspector.querySelector('textarea'); if (t) { t.focus(); t.select(); } }, 60);
    }
    function addImageOverlay(mid, size) {
      const start = startFor();
      addOverlay({ id: oid(), kind: 'image', media: mid, start, end: r3(start + 3), x: 50, y: 50, rot: 0, opacity: 100, size: size || 30, anim: 'pop' });
    }
    async function uploadPicture(blob, name) {
      const r = await fetch(`/api/videoeditor/${eid}/upload?name=` + encodeURIComponent(name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: blob });
      let d = {}; try { d = await r.json(); } catch (e) { /* not json */ }
      if (!r.ok) throw new Error(d.error || `Upload failed (${r.status})`);
      mergeMedia(d.doc.media);
      return d.media;
    }
    function drawSticker(spec) {                                           // stickers are drawn here, in the browser, as a picture with a see-through background
      const c = document.createElement('canvas'), x = c.getContext('2d');
      if (spec.emoji) {
        c.width = c.height = 512;
        x.font = '380px "Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", "Twemoji Mozilla", sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
        x.fillText(spec.emoji, 256, 280);
      } else if (spec.id === 'arrow') {
        c.width = 512; c.height = 320;
        x.beginPath(); x.moveTo(20, 110); x.lineTo(290, 110); x.lineTo(290, 30); x.lineTo(490, 160); x.lineTo(290, 290); x.lineTo(290, 210); x.lineTo(20, 210); x.closePath();
        x.fillStyle = '#E5301A'; x.fill(); x.lineWidth = 14; x.strokeStyle = '#FFFFFF'; x.lineJoin = 'round'; x.stroke();
      } else if (spec.id === 'circle') {
        c.width = c.height = 512;
        x.beginPath(); x.arc(256, 256, 218, 0, Math.PI * 2); x.lineWidth = 46; x.strokeStyle = '#FFFFFF'; x.stroke();
        x.beginPath(); x.arc(256, 256, 218, 0, Math.PI * 2); x.lineWidth = 30; x.strokeStyle = '#E5301A'; x.stroke();
      } else {
        c.width = 640; c.height = 220;
        const r = 44; x.beginPath(); x.roundRect(8, 8, 624, 204, r); x.fillStyle = spec.color; x.fill(); x.lineWidth = 10; x.strokeStyle = '#FFFFFF'; x.stroke();
        x.font = '900 120px Impact, "Arial Black", Arial, sans-serif'; x.fillStyle = spec.ink; x.textAlign = 'center'; x.textBaseline = 'middle';
        let size = 120; while (x.measureText(spec.label).width > 540 && size > 40) { size -= 6; x.font = `900 ${size}px Impact, "Arial Black", Arial, sans-serif`; }
        x.fillText(spec.label, 320, 120);
      }
      return new Promise((resolve) => c.toBlob(resolve, 'image/png'));
    }
    async function stickerMedia(spec) {                                    // the picture of a sticker: the one already in the edit, or drawn now and put there
      const key = 'sticker-' + spec.id;
      return Object.values(st.doc.media).find((x) => x.kind === 'image' && x.name === key) || uploadPicture(await drawSticker(spec), key + '.png');
    }
    const stickerSize = (spec) => (spec.emoji ? 20 : spec.id === 'arrow' || spec.id === 'circle' ? 24 : 40);
    async function addSticker(spec) {
      const key = 'sticker-' + spec.id;
      if (st.busy.has(key)) return;
      st.busy.add(key);
      try { addImageOverlay((await stickerMedia(spec)).id, stickerSize(spec)); } catch (e) { toast(e.message, true); }
      st.busy.delete(key);
    }
    async function addOwnPictures(files) {
      for (const f of files) {
        try { const m = await uploadPicture(f, f.name); addImageOverlay(m.id, 40); } catch (e) { toast(e.message, true); }
      }
    }
    function soundItem(m, kind, start, o = {}) {                           // music stops at the end of the video; fades and volume are what a song usually wants
      const t = total(), dur = m.duration;
      let len = dur;
      if (kind === 'music' && t > 0) { if (t - start < 1) start = 0; len = Math.min(dur, Math.max(MIN, t - start)); }
      return { id: aid(), kind, media: m.id, start: r3(Math.max(0, start)), in: 0, out: r3(len), volume: o.volume != null ? o.volume : (kind === 'music' ? 0.5 : 1), fade_in: o.fade_in || 0,
        fade_out: o.fade_out != null ? o.fade_out : (kind === 'music' ? r3(Math.min(1, len / 2)) : 0), duck: kind === 'music' && !!o.duck };
    }
    function addSoundItem(m, kind, at) {
      const item = soundItem(m, kind, at != null ? at : (kind === 'music' ? 0 : st.head));         // music goes under the whole video from the start, not at the white line
      change(() => { st.doc.audio.push(item); });
      selectAudio(item.id);
      renderTimeline();
      return item;
    }
    async function addSound(payload, kind, key, at) {
      if (st.busy.has(key)) return;
      st.busy.add(key); renderMedia();
      try {
        const r = await api('POST', `/api/videoeditor/${eid}/media`, payload);
        mergeMedia(r.doc.media);
        addSoundItem(r.doc.media[r.media.id], kind, at);
      } catch (e) { toast(e.message, true); }
      st.busy.delete(key); renderMedia();
    }
    async function uploadSound(file, kind, name, at) {
      const r = await fetch(`/api/videoeditor/${eid}/upload?as=sound&name=` + encodeURIComponent(name || file.name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: file });
      let d = {}; try { d = await r.json(); } catch (e) { /* not json */ }
      if (!r.ok) throw new Error(d.error || `Upload failed (${r.status})`);
      mergeMedia(d.doc.media);
      return addSoundItem(d.doc.media[d.media.id], kind, at);
    }
    async function addOwnSounds(files) {
      for (const f of files) { try { await uploadSound(f, 'music'); } catch (e) { toast(e.message, true); } }
    }
    const listen = new Audio();                                            // the little play buttons of the lists
    let listening = '';
    const stopListening = () => { listen.pause(); listening = ''; document.querySelectorAll('.ve-listen.on').forEach((b) => b.classList.remove('on')); };
    function listenTo(url, key, btn) {
      const was = listening === key;
      stopListening();
      if (was) return;
      listening = key; listen.src = url; listen.play().catch(() => { stopListening(); });
      btn.classList.add('on');
      listen.onended = stopListening;
    }
    let rec = null;                                                        // a voice-over being recorded: { recorder, stream, chunks, at, timer, button }
    async function toggleRecording(btn) {
      if (rec) { rec.recorder.stop(); return; }
      if (!navigator.mediaDevices || !window.MediaRecorder) { toast('This browser cannot record. Use the newest Chrome or Edge.', true); return; }
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { toast('The microphone is not available. Allow it in the browser, then try again.', true); return; }
      const recorder = new MediaRecorder(stream), chunks = [];
      rec = { recorder, stream, chunks, at: st.head, started: Date.now(), button: btn };
      recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      recorder.onstop = async () => {
        const mine = rec; rec = null; clearInterval(mine.timer);
        stream.getTracks().forEach((t) => t.stop());
        pause(); renderMedia();
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size < 500) { toast('Nothing was recorded.', true); return; }
        try { await uploadSound(blob, 'voice', 'voice-over.webm', mine.at); toast('The voice-over is on the timeline.'); } catch (e) { toast(e.message, true); }
      };
      recorder.start();
      rec.timer = setInterval(() => { const b = mediaBox.querySelector('.ve-recbtn'); if (rec && b) b.textContent = `Stop (${fmtLen((Date.now() - rec.started) / 1000)})`; }, 500);
      if (total() > 0) play();                                             // the video plays while you talk
      renderMedia();
    }
    const emojiId = (e) => Array.from(e).map((c) => c.codePointAt(0).toString(16)).filter((c) => c !== 'fe0f').join('-');

    /* --- the left side: where clips come from */
    const mediaBox = h('div', { class: 've-media' });
    const upNote = h('div', { class: 'hint' });
    async function addVideo(payload, label, key) {
      if (st.busy.has(key)) return;
      st.busy.add(key); renderMedia();
      try {
        const r = await api('POST', `/api/videoeditor/${eid}/media`, payload);
        mergeMedia(r.doc.media); addPiece(r.media.id);
        toast(`Added "${r.media.name}".`);
      } catch (e) { toast(e.message, true); }
      st.busy.delete(key); renderMedia();
    }
    function uploadFile(file) {
      return new Promise((resolve) => {
        const x = new XMLHttpRequest();
        x.open('POST', `/api/videoeditor/${eid}/upload?name=` + encodeURIComponent(file.name));
        x.setRequestHeader('X-Token', TOKEN);
        x.upload.onprogress = (e) => { if (e.lengthComputable) upNote.textContent = `Uploading ${file.name}: ${Math.round(e.loaded / e.total * 100)}%`; };
        x.onload = () => {
          let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { /* not json */ }
          if (x.status >= 200 && x.status < 300) { mergeMedia(d.doc.media); addPiece(d.media.id); upNote.textContent = ''; }
          else { toast(d.error || `Upload failed (${x.status})`, true); upNote.textContent = ''; }
          resolve();
        };
        x.onerror = () => { toast('The upload failed. Try again.', true); upNote.textContent = ''; resolve(); };
        x.send(file);
      });
    }
    async function chooseFromComputer() {
      try {
        const r = await api('GET', '/api/browse?kind=video');
        if (r.path) await addVideo({ path: r.path }, r.path, 'path');
      } catch (e) { toast(e.message, true); }
    }
    const tile = (thumb, title, sub, key, payload) => h('div', { class: 've-tile', title: 'Double-click to add it at the end' + (title ? ': ' + title : ''), ondblclick: () => addVideo(payload, title, key) },
      thumb, h('div', { class: 've-tmeta' }, h('b', {}, title), h('small', {}, sub)),
      h('button', { class: 'btn icon small', title: 'Use only its sound as music (under the whole video, no picture)', 'aria-label': 'Use the sound of ' + title + ' as music', disabled: st.busy.has(key + 'm'), onclick: () => addSound({ ...payload, as_sound: true }, 'music', key + 'm', 0) }, st.busy.has(key + 'm') ? h('span', { class: 'spinner' }) : icon('music', 15)),
      h('button', { class: 'btn icon small', title: 'Add to the timeline', 'aria-label': 'Add ' + title, disabled: st.busy.has(key), onclick: () => addVideo(payload, title, key) }, st.busy.has(key) ? h('span', { class: 'spinner' }) : icon('plus', 15)));
    function renderMedia() {
      if (!st.doc) return;
      const tabs = [['clips', 'Clips'], ['downloads', 'Downloads'], ['computer', 'Computer'], ['text', 'Text'], ['stickers', 'Stickers'], ['captions', 'Captions'], ['music', 'Music'], ['sounds', 'Sounds']];
      const body = [];
      if (st.tab === 'clips') {
        if (!st.lib) body.push(h('div', { class: 'hint' }, 'Looking for your clips...'));
        else if (!st.lib.clips.length) body.push(h('div', { class: 'hint' }, 'No exported clips yet. Clips that the app makes show up here once they are exported.'));
        else body.push(st.lib.clips.map((c) => tile(h('img', { class: 've-timg', alt: '', loading: 'lazy', src: mediaUrl(`/media/${c.pid}/clip/${c.idx}/cover`), onerror: (ev) => ev.target.remove() }),
          c.title, `${c.project ? c.project + ' · ' : ''}${fmtLen(c.seconds)}`, `c${c.pid}:${c.idx}`, { clip: { pid: c.pid, idx: c.idx } })));
      } else if (st.tab === 'downloads') {
        if (!st.lib) body.push(h('div', { class: 'hint' }, 'Looking...'));
        else if (!st.lib.downloads.length) body.push(h('div', { class: 'hint' }, 'Nothing downloaded yet. Videos you get with the Downloader show up here.'));
        else body.push(st.lib.downloads.map((d) => tile(h('div', { class: 've-timg none' }, icon('film', 18)), d.title, d.size ? `${Math.round(d.size / 1048576)} MB` : '', 'd' + d.id, { download: d.id })));
      } else if (st.tab === 'text') {
        body.push(h('div', { class: 'hint' }, 'Press a style to put text on the picture at the white line. Then change the words on the right, and drag it on the picture to move it.'),
          h('div', { class: 've-presets' }, TEXT_PRESETS.map(([name, o]) => {
            const sample = h('span', { class: 've-psample' }, o.text.length > 12 ? name : o.text);
            sample.style.color = o.color; sample.style.fontWeight = '800';
            if (o.bg) { sample.style.background = o.bg; sample.style.padding = '2px 8px'; sample.style.borderRadius = '3px'; }
            else if (o.outline) { sample.style.webkitTextStroke = '3px ' + o.outline; sample.style.paintOrder = 'stroke fill'; }
            if (o.shadow) sample.style.textShadow = '0 2px 3px rgba(0,0,0,.6)';
            return h('button', { class: 've-preset', title: 'Add "' + name + '" text', onclick: () => addText(o) }, sample, h('small', {}, name));
          })));
      } else if (st.tab === 'captions') {
        captionsTab(body);
      } else if (st.tab === 'music') {
        const row = (sg) => h('div', { class: 've-tile' }, h('button', { class: 'btn icon small ve-listen', title: 'Listen', 'aria-label': 'Listen to ' + sg.name, onclick: (ev) => listenTo(mediaUrl('/media/music/' + sg.id), 'm' + sg.id, ev.currentTarget) }, icon('play', 13)),
          h('div', { class: 've-tmeta' }, h('b', {}, sg.name), h('small', {}, (sg.about || (sg.builtin ? 'Made by the app' : 'Your song')) + (sg.seconds ? ' · ' + fmtLen(sg.seconds) : ''))),
          h('button', { class: 'btn icon small', title: 'Put it on the timeline', 'aria-label': 'Add ' + sg.name, disabled: st.busy.has('s' + sg.id), onclick: () => addSound({ song: sg.id }, 'music', 's' + sg.id) }, st.busy.has('s' + sg.id) ? h('span', { class: 'spinner' }) : icon('plus', 15)));
        const own = h('input', { type: 'file', accept: 'audio/*,video/*,.mp3,.wav,.m4a,.ogg,.flac,.mp4,.mov,.mkv,.webm', multiple: true, hidden: true });
        own.addEventListener('change', () => { const f = [...own.files]; own.value = ''; addOwnSounds(f); });
        body.push(h('div', { class: 'hint' }, 'Press + to put a song under the video from its start. It stops at the end of the video and fades out. A music video works too: only its sound is used. Your own songs are added on the Music page.'),
          !st.lib ? h('div', { class: 'hint' }, 'Looking...') : (st.lib.songs || []).map(row),
          h('div', { class: 'dhead' }, 'A song or music video from your computer'), h('button', { class: 'btn small', onclick: () => own.click() }, icon('upload', 14), 'Add a sound file...'), own);
      } else if (st.tab === 'sounds') {
        const fx = (label, payload, key, url) => h('div', { class: 've-tile' }, h('button', { class: 'btn icon small ve-listen', title: 'Listen', 'aria-label': 'Listen to ' + label, onclick: (ev) => listenTo(url, 'x' + key, ev.currentTarget) }, icon('play', 13)),
          h('div', { class: 've-tmeta' }, h('b', {}, label)),
          h('button', { class: 'btn icon small', title: 'Put it on the timeline', 'aria-label': 'Add ' + label, disabled: st.busy.has(key), onclick: () => addSound(payload, 'sfx', key) }, st.busy.has(key) ? h('span', { class: 'spinner' }) : icon('plus', 15)));
        const lib = st.lib && st.lib.sfx;
        body.push(h('div', { class: 'dhead' }, 'Voice-over'),
          h('button', { class: 'btn small ve-recbtn' + (rec ? ' primary' : ''), onclick: (ev) => toggleRecording(ev.currentTarget) }, rec ? `Stop (${fmtLen((Date.now() - rec.started) / 1000)})` : '● Record'),
          h('div', { class: 'hint' }, 'The video plays while you talk, and your voice goes on the timeline where the white line was. Use headphones so the video is not recorded too.'),
          h('div', { class: 'dhead' }, 'Sound effects'), !lib ? h('div', { class: 'hint' }, 'Looking...') : lib.library.map((e) => fx(e.label.split(' (')[0], { sfx: e.name }, 'f' + e.name, mediaUrl('/media/sfx/' + e.name))),
          lib && lib.custom.length ? [h('div', { class: 'dhead' }, 'Your sounds'), lib.custom.map((n) => fx(n.replace(/\.[A-Za-z0-9]+$/, ''), { sfxc: n }, 'u' + n, mediaUrl('/media/sfxc/' + encodeURIComponent(n))))] : null);
      } else if (st.tab === 'stickers') {
        const pic = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true });
        pic.addEventListener('change', () => { const f = [...pic.files]; pic.value = ''; addOwnPictures(f); });
        body.push(h('div', { class: 'hint' }, 'Press a sticker to put it on the picture at the white line. Drag it to move it, drag its round handle to change its size.'),
          h('div', { class: 'dhead' }, 'Emoji'),
          h('div', { class: 've-stickers' }, EMOJI.map((e) => h('button', { class: 've-sticker', title: 'Add ' + e, 'aria-label': 'Add sticker ' + e, onclick: () => addSticker({ id: emojiId(e), emoji: e }) }, e))),
          h('div', { class: 'dhead' }, 'Badges and shapes'),
          h('div', { class: 've-badges' }, BADGES.map(([id, label, color, ink]) => h('button', { class: 've-badge', title: 'Add ' + label, onclick: () => addSticker({ id, label, color, ink }) }, label))),
          h('div', { class: 'dhead' }, 'Your own picture'),
          h('button', { class: 'btn small', onclick: () => pic.click() }, icon('upload', 14), 'Add a picture...'), pic,
          h('div', { class: 'hint' }, 'A png with a see-through background looks best. A jpg or webp works too.'));
      } else {
        const drop = h('div', { class: 've-drop' }, icon('upload', 22), h('b', {}, 'Drop a video here'), h('small', {}, 'or'),
          h('button', { class: 'btn small', onclick: chooseFromComputer }, icon('folder', 14), 'Choose a video...'));
        ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
        ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
        drop.addEventListener('drop', async (e) => { for (const f of [...e.dataTransfer.files]) await uploadFile(f); });
        body.push(drop, upNote, h('div', { class: 'hint' }, 'A video you choose stays where it is (nothing is copied). A video you drop here is copied into this edit.'));
      }
      const used = Object.values(st.doc.media), scrolled = mediaBox.scrollTop;
      fill(mediaBox,
        h('div', { class: 've-tabs' }, tabs.map(([k, t]) => h('button', { class: 've-tab' + (st.tab === k ? ' on' : ''), onclick: () => { st.tab = k; stopListening(); renderMedia(); } }, t))),
        h('div', { class: 've-tiles-list' }, body),
        used.length ? h('div', { class: 've-used' }, h('div', { class: 'dhead' }, 'In this edit'),
          used.map((m) => h('div', { class: 've-urow' }, m.kind === 'image' ? h('img', { class: 've-uthumb', alt: '', src: mediaUrl(`/media/edit/${eid}/${m.id}`) }) : null,
            h('span', { class: 've-uname', title: m.name }, m.kind === 'image' ? 'Picture' : m.name), h('small', {}, m.kind === 'image' ? '' : fmtLen(m.duration) + (m.proxy === 'pending' ? ' · preparing' : '') + (m.kind === 'audio' ? ' · sound' : '')),
            h('button', { class: 'btn icon ghost small', title: m.kind === 'image' ? 'Put it on the picture again' : 'Add it to the timeline again', 'aria-label': 'Add ' + m.name + ' again', onclick: () => (m.kind === 'image' ? addImageOverlay(m.id, 30) : m.kind === 'audio' ? addSoundItem(m, m.duration > 8 ? 'music' : 'sfx') : addPiece(m.id)) }, icon('plus', 14)),
            h('button', { class: 'btn icon ghost small', title: 'Take it out of this edit (and its clips on the timeline)', 'aria-label': 'Remove ' + m.name, onclick: async () => {
              if (!confirm(m.kind === 'image' || m.kind === 'audio' ? 'Take this picture or sound out of the edit? Where it is on the timeline goes too.' : `Take "${m.name}" out of this edit? Its clips on the timeline go too. The original file is not deleted.`)) return;
              try { await save(); const r = await api('DELETE', `/api/videoeditor/${eid}/media/${m.id}`); change(() => { st.doc.main = st.doc.main.filter((p) => p.media !== m.id); st.doc.overlays = st.doc.overlays.filter((o) => o.media !== m.id); st.doc.audio = st.doc.audio.filter((a) => a.media !== m.id); }); mergeMedia(r.doc.media); } catch (e) { toast(e.message, true); }
            } }, icon('x', 14))))) : null);
      mediaBox.scrollTop = scrolled;
    }

    /* --- the right side: the video's shape, and the chosen clip */
    const inspector = h('div', { class: 've-inspector' });
    const sel = (label, options, value, onChange, hint) => {
      const s = h('select', { 'aria-label': label }, options.map(([v, t]) => h('option', { value: v }, t)));
      s.value = value; s.addEventListener('change', () => onChange(s.value));
      return h('div', { class: 'dfield' }, h('label', {}, label), s, hint ? h('div', { class: 'hint' }, hint) : null);
    };
    let volBurst = null;
    function captionInspector(l) {
      const ta = h('textarea', { class: 'multi', rows: 2, maxlength: 200, 'aria-label': 'The words of this caption' }, l.text);
      ta.addEventListener('input', () => { /* shown when you leave the box: the words' times are spread again then */ });
      ta.addEventListener('change', () => { const t = ta.value.replace(/[{}\\<>]/g, '').replace(/\s+/g, ' ').trim(); if (!t) { ta.value = l.text; toast('A caption can\'t be empty. Press Delete to take it away.', true); return; } if (t !== l.text) change(() => { l.text = t; delete l.words; renderMedia(); }); });
      const num = (label, get, set) => {
        const inp = h('input', { type: 'number', min: 0, step: 0.1, value: r3(get()), class: 'ednum', 'aria-label': label });
        inp.addEventListener('change', () => change(() => set(Number(inp.value) || 0)));
        return h('div', { class: 'dfield' }, h('label', {}, label), inp);
      };
      return h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'Caption'), h('div', { class: 'dfield' }, h('label', {}, 'The words'), ta),
        h('div', { class: 'hint' }, 'Change a word and leave the box: the captions on the picture follow. The look of all captions is on the Captions tab.'),
        h('div', { class: 'row2' }, num('Starts at (s)', () => l.start, (v) => { const len = l.end - l.start; l.start = Math.max(0, v); l.end = r3(l.start + len); delete l.words; }),
          num('Lasts (s)', () => l.end - l.start, (v) => { l.end = r3(l.start + Math.max(MIN, v)); delete l.words; })),
        h('div', { class: 'wacts' }, h('button', { class: 'btn small', onclick: removeSelected }, icon('trash', 14), 'Delete')));
    }
    function audioInspector(a) {
      const m = st.doc.media[a.media];
      let burst = null;
      const live = (fn) => { if (!burst) burst = snapshot(); fn(); statusEl.textContent = 'Saving...'; };
      const commit = () => { if (burst && snapshot() !== burst) { pushHistory(burst); renderTimeline(); renderControls(); scheduleSave(); } burst = null; };
      const range = (label, key, min, max, step, fmt, k = 1) => {                  // k: how many slider steps are one unit of the value (the volume is kept as 0 to 2 and shown as 0 to 200)
        const inp = h('input', { type: 'range', min, max, step, value: a[key] * k, 'aria-label': label }), num = h('b', {}, fmt(a[key] * k));
        inp.addEventListener('input', () => live(() => { a[key] = Number(inp.value) / k; num.textContent = fmt(a[key] * k); }));
        inp.addEventListener('change', commit);
        return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
      };
      const num = (label, get, set) => {
        const inp = h('input', { type: 'number', min: 0, step: 0.1, value: r3(get()), class: 'ednum', 'aria-label': label });
        inp.addEventListener('change', () => change(() => set(Number(inp.value) || 0)));
        return h('div', { class: 'dfield' }, h('label', {}, label), inp);
      };
      const maxFade = Math.max(0.1, Math.min(10, auLen(a) / 2));
      const duck = h('input', { type: 'checkbox', checked: !!a.duck, 'aria-label': 'Lower it while someone talks' });
      duck.addEventListener('change', () => change(() => { a.duck = duck.checked; }));
      const again = () => {                                                // copies one after the other until the end of the video
        const len = auLen(a), t = total(), copies = [];
        for (let s = a.start + len; s < t - 0.05 && copies.length < 40; s += len) {
          const out = Math.min(a.out, a.in + (t - s));
          if (out - a.in >= MIN) copies.push({ ...a, id: aid(), start: r3(s), out: r3(out), fade_in: 0 });
        }
        if (!copies.length) { toast('It already lasts to the end of the video.', true); return; }
        change(() => { st.doc.audio.push(...copies); });
      };
      return h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, AUDIO_NAMES[a.kind] || 'Sound'), h('div', { class: 'hint' }, m ? m.name : 'Missing sound'),
        range('Volume', 'volume', 0, 200, 5, (v) => Math.round(v) + '%', 100),
        h('div', { class: 'hint' }, 'Above 100% is louder in the finished video; the preview here cannot play it louder.'),
        h('div', { class: 'row2' }, range('Fade in', 'fade_in', 0, maxFade, 0.1, (v) => v + ' s'), range('Fade out', 'fade_out', 0, maxFade, 0.1, (v) => v + ' s')),
        h('div', { class: 'row2' }, num('Starts at (s)', () => a.start, (v) => { a.start = Math.max(0, v); }),
          num('Lasts (s)', () => auLen(a), (v) => { a.out = r3(Math.min(m ? m.duration : a.out, a.in + Math.max(MIN, v))); })),
        a.kind === 'music' ? h('label', { class: 've-check' }, duck, h('span', {}, 'Lower it while someone talks')) : null,
        a.kind === 'music' ? h('div', { class: 'hint' }, 'The finished video does this by itself; the preview here does not.') : null,
        h('div', { class: 'wacts' },
          a.kind === 'music' ? h('button', { class: 'btn small', title: 'Make copies one after the other until the video ends', onclick: again }, icon('refresh', 14), 'Repeat to the end') : null,
          h('button', { class: 'btn small', onclick: () => { const c = { ...a, id: aid(), start: r3(a.start + auLen(a)) }; change(() => { st.doc.audio.push(c); }); selectAudio(c.id); } }, icon('copy', 14), 'Duplicate'),
          h('button', { class: 'btn small', onclick: removeSelected }, icon('trash', 14), 'Delete')));
    }
    function overlayInspector(o) {
      let burst = null;
      const live = (fn) => { if (!burst) burst = snapshot(); fn(); paintOverlays(st.head); statusEl.textContent = 'Saving...'; };
      const commit = () => { if (burst && snapshot() !== burst) { pushHistory(burst); renderTimeline(); renderControls(); scheduleSave(); } burst = null; };
      const syncs = [];
      inspectorSync = () => syncs.forEach((f) => f());
      const range = (label, key, min, max, step, fmt) => {
        const inp = h('input', { type: 'range', min, max, step, value: o[key], 'aria-label': label }), num = h('b', {}, fmt(o[key]));
        inp.addEventListener('input', () => live(() => { o[key] = Number(inp.value); num.textContent = fmt(o[key]); }));
        inp.addEventListener('change', commit);
        syncs.push(() => { inp.value = o[key]; num.textContent = fmt(o[key]); });
        return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
      };
      const colour = (label, key, noneLabel, onValue) => {
        const inp = h('input', { type: 'color', value: (o[key] || onValue || '#000000').toLowerCase(), 'aria-label': label });
        const box = h('input', { type: 'checkbox', checked: !!o[key], 'aria-label': noneLabel || label });
        const paint = () => { inp.disabled = !o[key]; box.checked = !!o[key]; if (o[key]) inp.value = o[key].toLowerCase(); };
        inp.addEventListener('input', () => live(() => { o[key] = inp.value.toUpperCase(); }));
        inp.addEventListener('change', commit);
        box.addEventListener('change', () => change(() => { o[key] = box.checked ? (inp.value || onValue).toUpperCase() : ''; paint(); }));
        syncs.push(paint); paint();
        return h('div', { class: 've-colorrow' }, noneLabel ? h('label', { class: 've-check' }, box, h('span', {}, label)) : h('label', {}, label), inp);
      };
      const num = (label, get, set) => {
        const inp = h('input', { type: 'number', min: 0, step: 0.1, value: r3(get()), class: 'ednum', 'aria-label': label });
        inp.addEventListener('change', () => change(() => set(Number(inp.value) || 0)));
        syncs.push(() => { inp.value = r3(get()); });
        return h('div', { class: 'dfield' }, h('label', {}, label), inp);
      };
      const common = [
        h('div', { class: 'row2' }, num('Starts at (s)', () => o.start, (v) => { const len = o.end - o.start; o.start = Math.max(0, v); o.end = r3(o.start + len); }),
          num('Lasts (s)', () => o.end - o.start, (v) => { o.end = r3(o.start + Math.max(MIN, v)); })),
        sel('How it arrives', ANIMS, o.anim, (v) => change(() => { o.anim = v; })),
        range('Turn', 'rot', -180, 180, 1, (v) => v + '°'),
        range('Strength', 'opacity', 10, 100, 5, (v) => v + '%'),
        h('div', { class: 'row2' }, range('Left to right', 'x', 0, 100, 0.5, (v) => v + '%'), range('Up and down', 'y', 0, 100, 0.5, (v) => v + '%')),
        h('div', { class: 'wacts' }, h('button', { class: 'btn small', onclick: () => { const c = { ...o, id: oid(), start: r3(o.start + 0.5), end: r3(o.end + 0.5), x: clamp(o.x + 4, 0, 100), y: clamp(o.y + 4, 0, 100) }; addOverlay(c); } }, icon('copy', 14), 'Duplicate'),
          h('button', { class: 'btn small', onclick: removeSelected }, icon('trash', 14), 'Delete')),
      ];
      if (o.kind === 'image') {
        return h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'Sticker or picture'), range('Size', 'size', IMAGE_LIMITS.min, IMAGE_LIMITS.max, 1, (v) => v + '%'), ...common);
      }
      const ta = h('textarea', { class: 'multi', rows: 3, maxlength: 200, 'aria-label': 'The words' }, o.text);
      let before = o.text;
      ta.addEventListener('input', () => live(() => { o.text = ta.value.replace(/[{}\\<>]/g, ''); }));
      ta.addEventListener('change', () => { if (!o.text.trim()) { o.text = before; ta.value = before; paintOverlays(st.head); toast('A text can\'t be empty. Press Delete to take it away.', true); burst = null; return; } before = o.text; commit(); });
      syncs.push(() => { if (document.activeElement !== ta) ta.value = o.text; });
      const bold = h('input', { type: 'checkbox', checked: !!o.bold, 'aria-label': 'Bold' });
      bold.addEventListener('change', () => change(() => { o.bold = bold.checked; }));
      const flag = (key, label) => { const c = h('input', { type: 'checkbox', checked: !!o[key], 'aria-label': label }); c.addEventListener('change', () => change(() => { o[key] = c.checked; })); syncs.push(() => { c.checked = !!o[key]; }); return h('label', { class: 've-check' }, c, h('span', {}, label)); };
      return h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'Text'), h('div', { class: 'dfield' }, h('label', {}, 'The words'), ta),
        sel('Font', FONTS.map((f) => [f, f]), o.font, (v) => change(() => { o.font = v; })),
        range('Size', 'size', TEXT_LIMITS.min, TEXT_LIMITS.max, 0.5, (v) => v + '%'),
        h('label', { class: 've-check' }, bold, h('span', {}, 'Bold')), flag('upper', 'All capital letters'), flag('shadow', 'Shadow'),
        colour('Colour', 'color', null, '#FFFFFF'), colour('Outline', 'outline', 'Outline', '#000000'), colour('Box behind the words', 'bg', 'Box behind the words', '#000000'), ...common);
    }
    function pieceInspector(p, m, vol, volNum) {
      const i = st.doc.main.indexOf(p);
      let burst = null;
      const live = (fn) => { if (!burst) burst = snapshot(); fn(); const v = activeVid(); if (curIdx === i) { v.style.filter = lookCss(p); paintPanels(); } statusEl.textContent = 'Saving...'; };
      const commit = () => { if (burst && snapshot() !== burst) { pushHistory(burst); afterChange(); } burst = null; };
      const slider = (label, key, min, max, step, scale, fmt, dflt) => {
        const inp = h('input', { type: 'range', min, max, step, value: Math.round((p[key] == null ? dflt : p[key]) * scale), 'aria-label': label }), num = h('b', {}, fmt((p[key] == null ? dflt : p[key]) * scale));
        inp.addEventListener('input', () => live(() => { p[key] = Number(inp.value) / scale; num.textContent = fmt(Number(inp.value)); }));
        inp.addEventListener('change', commit);
        return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
      };
      const speedBtn = (x) => h('button', { class: 'btn small' + (spd(p) === x ? ' primary' : ''), onclick: () => change(() => { p.speed = x; }) }, x + '×');
      const speedIn = h('input', { type: 'range', min: 25, max: 400, step: 5, value: Math.round(spd(p) * 100), 'aria-label': 'Speed' }), speedNum = h('b', {}, spd(p) + '×');
      speedIn.addEventListener('input', () => { speedNum.textContent = Number(speedIn.value) / 100 + '×'; });
      speedIn.addEventListener('change', () => change(() => { p.speed = Number(speedIn.value) / 100; }));
      const look = sel('Colour look', FILTER_NAMES, p.filter || 'none', (v) => change(() => { p.filter = v; }));
      const sameAll = () => change(() => { st.doc.main.forEach((q) => { Object.assign(q, { filter: p.filter, bright: p.bright, contrast: p.contrast, sat: p.sat }); }); });
      const panelBox = (() => {                                                // where the camera and the gameplay sit: only for a clip that is made of those two panels
        if (!m || !m.panels) return null;
        if (!sameShape(m)) return h('div', { class: 've-transbox' }, h('div', { class: 'dhead' }, 'Camera and gameplay'), h('div', { class: 'hint' }, 'To move them, the video must have the shape of the finished video (change the shape back to Tall).'));
        const get = (name, key, dflt) => ((p.panels || {})[name] || {})[key] ?? dflt;
        const setP = (fn) => { p.panels = p.panels || {}; fn(p.panels); Object.keys(p.panels).forEach((k) => { if (p.panels[k] === 0 || p.panels[k] === false) delete p.panels[k]; }); if (!panelsSet(p.panels)) delete p.panels; };
        const pslider = (label, name, key, min, max, dflt, fmt) => {
          const inp = h('input', { type: 'range', min, max, step: 1, value: get(name, key, dflt), 'aria-label': label }), num = h('b', {}, fmt(get(name, key, dflt)));
          inp.addEventListener('input', () => live(() => { setP((ps) => { ps[name] = { ...(ps[name] || {}), [key]: Number(inp.value) }; }); num.textContent = fmt(Number(inp.value)); }));
          inp.addEventListener('change', commit);
          return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
        };
        const group = (title, name) => h('div', { class: 've-pgroup' }, h('div', { class: 'dhead' }, title),
          pslider('Up and down', name, 'y', -50, 50, 0, (v) => (v > 0 ? 'down ' : v < 0 ? 'up ' : '') + Math.abs(v) + '%'),
          pslider('Left and right', name, 'x', -50, 50, 0, (v) => (v > 0 ? 'right ' : v < 0 ? 'left ' : '') + Math.abs(v) + '%'),
          pslider('Size', name, 's', 40, 200, 100, (v) => v + '%'));
        return h('div', { class: 've-transbox' }, h('div', { class: 'dhead' }, 'Camera and gameplay'),
          h('div', { class: 'wacts' },
            h('button', { class: 'btn small' + ((p.panels || {}).swap ? ' primary' : ''), title: 'Put the camera where the gameplay is and the gameplay where the camera is', onclick: () => change(() => { setP((ps) => { ps.swap = ps.swap ? 0 : 1; }); }) }, 'Swap camera and gameplay'),
            h('button', { class: 'btn small ghost', onclick: () => change(() => { delete p.panels; }) }, 'Put them back')),
          group('Gameplay', 'game'), group('Camera', 'face'),
          h('div', { class: 'hint' }, 'To change it only for a part of the video, cut the clip with Split where the change should start and end, then pick that part. The camera is drawn on top of the gameplay when they overlap. Captions and titles burned into the clip move with their picture; split off an end card first.'));
      })();
      const frameBox = (() => {                                                // the camera and the gameplay framed again from the original recording
        const o = m && m.origin;
        if (!o && m && m.panels) return h('div', { class: 've-transbox' }, h('div', { class: 'dhead' }, 'Frame them again'),
          h('div', { class: 'hint' }, 'This video is no longer a copy of one of your clips, so the app cannot find the original recording for it. Take it out of the edit (the x next to it under "In this edit") and add the clip again from the Clips tab, and this box will show the sliders.'));
        if (!o) return null;
        const DEF = { game_zoom: 100, game_x: 0, game_y: 0, face_zoom: 100, face_pan_x: 0, face_pan_y: 0 };
        const key = p.id + ':' + p.media;
        const fr = (st.framing = st.framing || {})[key] = (st.framing || {})[key] || Object.fromEntries(Object.keys(DEF).map((k) => [k, (o.layout || {})[k] ?? DEF[k]]));
        const pic = h('img', { class: 've-refpic', alt: 'How it will look', hidden: true }), msg = h('div', { class: 'hint' }, 'Move a slider to see the picture from the original recording.');
        const nums = {};
        let timer = null, seq = 0;
        const atT = () => { const L = layout().find((x) => x.p.id === p.id); if (L && st.head >= L.start && st.head < L.start + L.len) return p.in + (st.head - L.start) * spd(p); return p.in + Math.min(0.4, (p.out - p.in) / 2); };
        async function refresh() {
          const mine = ++seq;
          try {
            const r = await fetch(`/api/videoeditor/${eid}/media/${m.id}/reframe-preview`, { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify({ t: atT(), layout: fr }) });
            if (mine !== seq) return;
            if (!r.ok) { const e = await r.json().catch(() => ({})); pic.hidden = true; msg.textContent = e.error || 'The picture could not be made.'; return; }
            const blob = await r.blob();
            if (pic.dataset.url) URL.revokeObjectURL(pic.dataset.url);
            pic.dataset.url = URL.createObjectURL(blob); pic.src = pic.dataset.url; pic.hidden = false; msg.textContent = 'This is how this part will look (from the original recording). Press Apply to make it.';
          } catch (e) { /* the next move tries again */ }
        }
        const later = () => { clearTimeout(timer); timer = setTimeout(refresh, 350); };
        const fslider = (label, k, min, max, fmt) => {
          const inp = h('input', { type: 'range', min, max, step: 1, value: fr[k], 'aria-label': label }), num = h('b', {}, fmt(fr[k]));
          nums[k] = { inp, num, fmt };
          inp.addEventListener('input', () => {
            fr[k] = Number(inp.value); num.textContent = fmt(fr[k]);
            if ((k === 'game_x' || k === 'game_y') && fr.game_zoom === 100 && fr[k] !== 0) { fr.game_zoom = 125; nums.game_zoom.inp.value = 125; nums.game_zoom.num.textContent = nums.game_zoom.fmt(125); }   // it can only move when it is zoomed in a little
            later();
          });
          return h('div', { class: 'dfield' }, h('label', {}, label), h('div', { class: 'rangerow' }, inp, num));
        };
        const dir = (neg, pos) => (v) => (v === 0 ? 'as it is' : (v > 0 ? pos : neg) + ' ' + Math.abs(v));
        const applyBtn = h('button', { class: 'btn small primary', title: 'Makes this part again from the original recording with this framing. The sound stays.', onclick: async () => {
          applyBtn.disabled = true; applyBtn.textContent = 'Making it...';
          try {
            await save();
            const r = await api('POST', `/api/videoeditor/${eid}/media/${m.id}/reframe`, { piece: p.id, layout: fr });
            mergeMedia(r.doc.media);
            change(() => { st.doc.main = r.doc.main; });
            toast('Done. This part now has the new framing.');
          } catch (e) { toast(e.message, true); applyBtn.disabled = false; applyBtn.textContent = 'Apply to this part'; }
        } }, 'Apply to this part');
        const resetBtn = h('button', { class: 'btn small ghost', onclick: () => { Object.assign(fr, Object.fromEntries(Object.keys(DEF).map((k) => [k, (o.layout || {})[k] ?? DEF[k]]))); Object.entries(nums).forEach(([k, n]) => { n.inp.value = fr[k]; n.num.textContent = n.fmt(fr[k]); }); later(); } }, 'Back to how it was');
        setTimeout(refresh, 0);
        return h('div', { class: 've-transbox' }, h('div', { class: 'dhead' }, 'Frame them again'),
          h('div', { class: 'hint' }, 'Uses the original recording, so you can bring a face that is half out of the picture back to the middle, or show a lower part of the gameplay. The camera and the gameplay stay where they are.'),
          pic, msg,
          h('div', { class: 've-pgroup' }, h('div', { class: 'dhead' }, 'Gameplay'),
            fslider('Zoom in', 'game_zoom', 100, 250, (v) => v + '%'),
            fslider('Show a higher or lower part', 'game_y', -50, 50, dir('higher', 'lower')),
            fslider('Show more to the left or right', 'game_x', -50, 50, dir('left', 'right'))),
          h('div', { class: 've-pgroup' }, h('div', { class: 'dhead' }, 'Camera'),
            fslider('Zoom (below 100% shows more around it)', 'face_zoom', 50, 250, (v) => v + '%'),
            fslider('Move it left or right', 'face_pan_x', -100, 100, dir('left', 'right')),
            fslider('Move it up or down', 'face_pan_y', -100, 100, dir('up', 'down'))),
          h('div', { class: 'wacts' }, applyBtn, resetBtn),
          h('div', { class: 'hint' }, 'To change only a moment of the video, cut it with Split first, then pick that part. Making a part again takes about as long as exporting a clip.'));
      })();
      const trans = i > 0 ? h('div', { class: 've-transbox' }, h('div', { class: 'dhead' }, 'How this clip starts'),
        (() => { const f = sel('Transition', TRANS_NAMES, p.trans || 'none', (v) => change(() => { p.trans = v; })); f.querySelector('select').classList.add('ve-transsel'); return f; })(),
        (p.trans || 'none') !== 'none' ? slider('How long', 'trans_len', 20, 200, 5, 100, (v) => (v / 100).toFixed(2).replace(/0$/, '') + ' s', 0.6) : null,
        h('div', { class: 'hint' }, 'The clips before and after keep their length. Fade and flash go through black or white at the cut; zoom and slide happen as this clip begins.')) : null;
      return h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'This clip'),
        h('div', { class: 'hint' }, `${m ? m.name : 'Missing video'}`),
        h('div', { class: 've-kv' }, h('span', {}, 'Plays'), h('b', {}, `${fmtT(p.in)} to ${fmtT(p.out)} of the video`)),
        h('div', { class: 've-kv' }, h('span', {}, 'Lasts on the timeline'), h('b', {}, fmtT(plen(p)))),
        h('div', { class: 'dfield' }, h('label', {}, 'Speed'), h('div', { class: 'rangerow' }, speedIn, speedNum), h('div', { class: 'wacts' }, [0.5, 1, 2].map(speedBtn)),
          h('div', { class: 'hint' }, 'Slower or faster: the clip gets longer or shorter on the timeline and its sound keeps its pitch. Things you put on top (text, stickers, sounds, captions) stay where they are in time.')),
        h('div', { class: 'dfield' }, h('label', {}, 'Volume'), h('div', { class: 'rangerow' }, vol, volNum),
          h('div', { class: 'hint' }, m && !m.audio ? 'This video has no sound.' : 'Above 100% is louder in the finished video; the preview here cannot play it louder.')),
        look, slider('Brightness', 'bright', -50, 50, 5, 100, (v) => (v > 0 ? '+' : '') + Math.round(v) + '%', 0), slider('Contrast', 'contrast', 50, 200, 5, 100, (v) => Math.round(v) + '%', 1), slider('Colour strength', 'sat', 0, 200, 5, 100, (v) => Math.round(v) + '%', 1),
        h('div', { class: 'wacts' }, h('button', { class: 'btn small', title: 'Give every clip this colour look and these three sliders', onclick: sameAll }, 'Same look on all clips'),
          h('button', { class: 'btn small ghost', onclick: () => change(() => { Object.assign(p, { filter: 'none', bright: 0, contrast: 1, sat: 1 }); }) }, 'Reset the look')),
        frameBox, panelBox, trans,
        h('div', { class: 'dfield' }, h('button', { class: 'btn small', title: 'If this clip has a title burned into the picture, take it off and put the words on the timeline as a text you can change', onclick: async (ev) => {
          const btn = ev.currentTarget; btn.disabled = true; btn.textContent = 'Working...';
          try {
            await save();
            const r = await api('POST', `/api/videoeditor/${eid}/media/${p.media}/untitle`, {});
            mergeMedia(r.doc.media);
            change(() => { st.doc.main = r.doc.main; st.doc.overlays = r.doc.overlays; });
            toast(r.covered ? 'The old picture is gone so the old title could not be removed. A black bar now covers it, with the title as text on it. Click the text to change it.' : 'The title is now a text on the timeline. Click it to change it.');
          } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Make the title changeable'; }
        } }, 'Make the title changeable'), h('div', { class: 'hint' }, 'For a clip that already has its title in the picture: it is made again without it, and the words become a text.')),
        h('div', { class: 'wacts' }, h('button', { class: 'btn small', onclick: () => change(() => { p.volume = p.volume === 0 ? 1 : 0; }) }, p.volume === 0 ? 'Unmute' : 'Mute'),
          h('button', { class: 'btn small', onclick: split }, icon('scissors', 14), 'Split here'), h('button', { class: 'btn small', onclick: removeSelected }, icon('trash', 14), 'Delete')));
    }
    function renderInspector() {
      if (!st.doc) return;
      const p = st.doc.main.find((x) => x.id === st.sel), m = p && st.doc.media[p.media];
      let clip;
      inspectorSync = () => {};
      if (p) {
        const vol = h('input', { type: 'range', min: 0, max: 200, step: 5, value: Math.round(p.volume * 100), 'aria-label': 'Volume of this clip' });
        const volNum = h('b', {}, Math.round(p.volume * 100) + '%');
        vol.addEventListener('input', () => {
          if (!volBurst) volBurst = snapshot();
          p.volume = Number(vol.value) / 100; volNum.textContent = vol.value + '%';
          const v = activeVid(); if (curIdx === selIndex()) v.volume = clamp(p.volume, 0, 1);
          statusEl.textContent = 'Saving...';
        });
        vol.addEventListener('change', () => { if (volBurst && snapshot() !== volBurst) { pushHistory(volBurst); renderTimeline(); renderControls(); scheduleSave(); } volBurst = null; });
        clip = pieceInspector(p, m, vol, volNum);      } else if (st.selCap && capLine(st.selCap)) {
        clip = captionInspector(capLine(st.selCap));
      } else if (st.selAu && audioById(st.selAu)) {
        clip = audioInspector(audioById(st.selAu));
      } else if (st.selOv && overlayById(st.selOv)) {
        clip = overlayInspector(overlayById(st.selOv));
      } else {
        inspectorSync = () => {};
        clip = h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'This clip'), h('div', { class: 'hint' }, 'Click a clip on the timeline to change its volume, split it or delete it. Drag its edges to trim it, and drag the clip itself to move it. Click a text or a sticker to change it.'));
      }
      const video = h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'The video'),
        sel('Shape', FORMATS, st.doc.format, (v) => change(() => { st.doc.format = v; })),
        sel('Quality', [['1080', 'Full (1080)'], ['720', 'Lighter (720)']], st.doc.res, (v) => change(() => { st.doc.res = v; })),
        sel('A clip that is not that shape', FITS, st.doc.fit, (v) => change(() => { st.doc.fit = v; }), 'For example a wide video on a tall screen.'));
      const chosen = !!(p || (st.selOv && overlayById(st.selOv)) || (st.selAu && audioById(st.selAu)) || (st.selCap && capLine(st.selCap)));
      fill(inspector,
        ...(chosen ? [clip, video] : [video, clip]),                       // what you chose comes first
        h('div', { class: 've-sect hint' }, 'When you export, you can also add the finished video to your Clips or post it to YouTube as Private.'));
    }

    /* --- the AI helper: say what you want, the app checks the operations the AI suggests, and they are done as one change that Undo takes back */
    const talk = [];                                                       // what was said, for follow-ups like "a bit more"
    const askIn = h('input', { type: 'text', class: 've-askin', maxlength: 400, 'aria-label': 'Tell the editor what to do', placeholder: 'Tell the editor what to do, for example: cut the first 3 seconds and make it black and white' });
    const askGo = h('button', { class: 'btn primary', type: 'button' }, icon('sparkle', 15), 'Do it');
    const askReply = h('div', { class: 've-askreply', 'aria-live': 'polite' });
    const describeEdit = () => ({
      duration: r3(total()), playhead: r3(st.head), format: st.doc.format, res: st.doc.res, fit: st.doc.fit,
      clips: layout().map((o) => ({ name: (st.doc.media[o.p.media] || {}).name || 'clip', start: r3(o.start), length: r3(o.len), speed: spd(o.p), volume: o.p.volume, filter: o.p.filter || 'none', transition: o.p.trans || 'none' })),
      overlays: st.doc.overlays.map((o, i) => ({ index: i, kind: o.kind, text: o.text || '', start: o.start, end: o.end })),
      sounds: st.doc.audio.map((a, i) => ({ index: i, kind: a.kind, name: (st.doc.media[a.media] || {}).name || '', start: a.start, length: r3(auLen(a)), volume: a.volume })),
      songs: ((st.lib && st.lib.songs) || []).map((x) => ({ id: x.id, name: x.name, seconds: x.seconds })),
      captions: st.doc.captions ? { on: st.doc.captions.on !== false, style: st.doc.captions.style || 'pop', lines: st.doc.captions.lines.length, first: (st.doc.captions.lines[0] || {}).text || '' } : null,
    });
    function splitMainAt(t) {                                              // cut the clip that plays at time t in two (false when t is at a cut already)
      const loc = locate(t);
      if (!loc || loc.off < MIN || loc.len - loc.off < MIN) return false;
      const p = st.doc.main[loc.i], q = { ...p, id: rid(), in: r3(p.in + loc.off * spd(p)), trans: 'none' };
      p.out = q.in; st.doc.main.splice(loc.i + 1, 0, q);
      return true;
    }
    const clipAt = (t) => { const L = layout(); return (L.find((o) => t >= o.start - 1e-6 && t < o.start + o.len - 1e-6) || L[L.length - 1] || {}).p || null; };
    const OPS_NEEDING_MEDIA = { add_music: (o) => ({ song: o.song }), add_sfx: (o) => (((st.lib && st.lib.sfx && st.lib.sfx.custom) || []).includes(o.name) ? { sfxc: o.name } : { sfx: o.name }) };
    const badgeSpec = (id) => { const b = BADGES.find((x) => x[0] === id); return b && b[2] ? { id, label: b[1], color: b[2], ink: b[3] } : { id }; };
    async function applyOps(ops) {                                         // returns what was done and what was not
      const skipped = [], prep = new Map();
      for (const [k, o] of ops.entries()) {                                // first: get the songs, effects and sticker pictures that some operations need
        try {
          if (OPS_NEEDING_MEDIA[o.op]) { const r = await api('POST', `/api/videoeditor/${eid}/media`, OPS_NEEDING_MEDIA[o.op](o)); mergeMedia(r.doc.media); prep.set(k, st.doc.media[r.media.id]); }
          else if (o.op === 'add_sticker') prep.set(k, await stickerMedia(o.emoji ? { id: emojiId(o.emoji), emoji: o.emoji } : badgeSpec(o.badge)));
        } catch (e) { skipped.push(`${o.op.replace(/_/g, ' ')} (${e.message})`); prep.set(k, null); }
      }
      const ovRef = st.doc.overlays.slice(), auRef = st.doc.audio.slice(), dropOv = new Set(), dropAu = new Set();      // the numbers the AI used are places in these lists as they were
      let done = 0, captions = null;
      const num = (v, lo, hi, d) => (v == null ? d : clamp(v, lo, hi));
      const doOp = (o, k) => {
        switch (o.op) {
          case 'cut': {
            const t = total(), from = o.from, to = o.to === 'end' ? t : Math.min(o.to, t);
            if (from >= to - MIN || from >= t || (from <= 0.001 && to >= t - 0.001)) return false;       // nothing there, or it would take the whole video away
            splitMainAt(to); splitMainAt(from);
            st.doc.main = layout().filter((x) => !(x.start >= from - 1e-3 && x.start + x.len <= to + 1e-3)).map((x) => x.p);
            return true;
          }
          case 'split': return splitMainAt(o.at);
          case 'delete_clip': { const p = clipAt(o.at); if (!p) return false; st.doc.main.splice(st.doc.main.indexOf(p), 1); return true; }
          case 'move_clip': { const p = clipAt(o.at); if (!p) return false; st.doc.main.splice(st.doc.main.indexOf(p), 1); st.doc.main.splice(clamp(o.position - 1, 0, st.doc.main.length), 0, p); return true; }
          case 'set_clip': {
            const targets = o.all ? st.doc.main : [clipAt(o.at)].filter(Boolean);
            if (!targets.length) return false;
            targets.forEach((p) => {
              ['speed', 'volume', 'filter', 'bright', 'contrast', 'sat'].forEach((key) => { if (o[key] !== undefined) p[key] = o[key]; });
              if (o.transition !== undefined) p.trans = o.transition;
              if (o.transition_length !== undefined) p.trans_len = o.transition_length;
            });
            return true;
          }
          case 'set_video': ['format', 'res', 'fit'].forEach((key) => { if (o[key] !== undefined) st.doc[key] = o[key]; }); return true;
          case 'add_text': {
            const start = o.start != null ? o.start : 0;
            st.doc.overlays.push({ id: oid(), kind: 'text', start: r3(start), end: r3(start + (o.length != null ? o.length : 3)), x: num(o.x, 0, 100, 50), y: num(o.y, 0, 100, 50), rot: num(o.rot, -180, 180, 0), opacity: num(o.opacity, 10, 100, 100),
              text: o.text, font: o.font || 'Arial', size: num(o.size, TEXT_LIMITS.min, TEXT_LIMITS.max, 7), color: o.color || '#FFFFFF', outline: o.outline !== undefined ? o.outline : '#000000', bg: o.bg || '', bold: o.bold !== undefined ? o.bold : true, shadow: !!o.shadow, upper: !!o.upper, anim: o.anim || 'pop' });
            return true;
          }
          case 'add_sticker': {
            const m = prep.get(k);
            if (!m) return false;
            const start = o.start != null ? o.start : 0;
            st.doc.overlays.push({ id: oid(), kind: 'image', media: m.id, start: r3(start), end: r3(start + (o.length != null ? o.length : 3)), x: num(o.x, 0, 100, 50), y: num(o.y, 0, 100, 50), rot: num(o.rot, -180, 180, 0), opacity: num(o.opacity, 10, 100, 100),
              size: num(o.size, IMAGE_LIMITS.min, IMAGE_LIMITS.max, stickerSize(o.emoji ? { emoji: 1 } : { id: o.badge })), anim: o.anim || 'pop' });
            return true;
          }
          case 'set_overlay': {
            const t = ovRef[o.index];
            if (!t || !st.doc.overlays.includes(t)) return false;
            const lim = t.kind === 'text' ? TEXT_LIMITS : IMAGE_LIMITS;
            if (o.text !== undefined && t.kind === 'text') t.text = o.text;
            ['x', 'y', 'rot', 'opacity', 'color', 'outline', 'bg', 'font', 'bold', 'shadow', 'upper', 'anim'].forEach((key) => { if (o[key] !== undefined && (t.kind === 'text' || !['color', 'outline', 'bg', 'font', 'bold', 'shadow', 'upper'].includes(key))) t[key] = o[key]; });
            if (o.size !== undefined) t.size = clamp(o.size, lim.min, lim.max);
            if (o.start !== undefined || o.length !== undefined) { const len = o.length != null ? o.length : t.end - t.start; t.start = r3(o.start != null ? o.start : t.start); t.end = r3(t.start + len); }
            return true;
          }
          case 'remove_overlay': { const t = ovRef[o.index]; if (!t) return false; dropOv.add(t); return true; }
          case 'clear_overlays': { st.doc.overlays.forEach((t) => { if (o.what === 'all' || (o.what === 'text') === (t.kind === 'text')) dropOv.add(t); }); return true; }
          case 'add_music': {
            const m = prep.get(k);
            if (!m) return false;
            st.doc.audio.push(soundItem(m, 'music', o.start != null ? o.start : 0, o));
            return true;
          }
          case 'add_sfx': {
            const m = prep.get(k);
            if (!m) return false;
            st.doc.audio.push(soundItem(m, 'sfx', o.at, o));
            return true;
          }
          case 'set_sound': {
            const a = auRef[o.index];
            if (!a || !st.doc.audio.includes(a)) return false;
            ['volume', 'start', 'fade_in', 'fade_out'].forEach((key) => { if (o[key] !== undefined) a[key] = o[key]; });
            if (o.duck !== undefined && a.kind === 'music') a.duck = o.duck;
            return true;
          }
          case 'remove_sound': { const a = auRef[o.index]; if (!a) return false; dropAu.add(a); return true; }
          case 'make_captions': captions = { english: o.english !== false }; return true;
          case 'set_captions': {
            const c = ensureCaps();
            if (o.on !== undefined) c.on = o.on;
            if (o.style !== undefined) { c.style = o.style; delete c.design.text; delete c.design.highlight; delete c.design.outline; }
            if (o.design) Object.assign(c.design, o.design);
            return true;
          }
          case 'clear_captions': if (!st.doc.captions) return false; st.doc.captions.lines = []; return true;
          default: return false;
        }
      };
      pause();
      change(() => {
        const say = (o) => (o.op === 'cut' ? `cut ${o.from} to ${o.to === 'end' ? 'the end' : o.to} s` : o.op.replace(/_/g, ' '));
        ops.forEach((o, k) => { let ok = false; try { ok = doOp(o, k); } catch (e) { ok = false; } if (ok) done++; else if (!skipped.includes(say(o))) skipped.push(say(o)); });
        if (dropOv.size) st.doc.overlays = st.doc.overlays.filter((t) => !dropOv.has(t));
        if (dropAu.size) st.doc.audio = st.doc.audio.filter((a) => !dropAu.has(a));
      });
      renderMedia();
      if (captions) makeCaptions(captions.english);                        // listening takes a while: it goes on in the background and is a change of its own when it is done
      return { done, skipped };
    }
    async function askTheEditor() {
      const text = askIn.value.trim();
      if (!text) { askIn.focus(); return; }
      askGo.disabled = askIn.disabled = true; askReply.classList.remove('bad'); askReply.textContent = 'Thinking...';
      try {
        const r = await api('POST', `/api/videoeditor/${eid}/ask`, { message: text, history: talk.slice(-6), state: describeEdit() });
        talk.push({ role: 'user', text }, { role: 'assistant', text: r.reply });
        let line = r.reply;
        if (r.ops.length) {
          const got = await applyOps(r.ops);
          line += got.skipped.length ? ` (${got.done} done. Could not do: ${got.skipped.join(', ')}.)` : '';
        }
        askReply.textContent = line;
        askIn.value = '';
      } catch (e) { askReply.classList.add('bad'); askReply.textContent = e.message; }
      askGo.disabled = askIn.disabled = false; askIn.focus();
    }
    askGo.addEventListener('click', askTheEditor);
    askIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); askTheEditor(); } });
    const askBox = h('div', { class: 've-ask' }, h('div', { class: 've-askrow' }, askIn, askGo),
      h('div', { class: 've-askchips' }, ['Cut the first 3 seconds', 'Make it black and white', 'Add the text WOW at 2 seconds', 'Put the Chill music on it', 'Make captions'].map((t) => h('button', { class: 'askchip', type: 'button', onclick: () => { askIn.value = t; askIn.focus(); } }, t)),
        h('span', { class: 've-askhint' }, 'Ctrl+Z takes it all back in one go')), askReply);

    /* --- the top bar and the export */
    const nameIn = h('input', { type: 'text', class: 've-name', maxlength: 60, 'aria-label': 'Name of this edit', placeholder: 'Name your video' });
    nameIn.addEventListener('change', scheduleSave);
    async function doExport() {
      pause();
      await save();
      try { await api('POST', `/api/videoeditor/${eid}/export`, {}); } catch (e) { toast(e.message, true); return; }
      const bar = h('i'), msg = h('div', { class: 'hint' }, 'Making your video...'), acts = h('div', { class: 'wacts' });
      const cancel = h('button', { class: 'btn small', onclick: () => api('POST', `/api/videoeditor/${eid}/export/cancel`, {}).catch(() => {}) }, 'Cancel');
      acts.append(cancel);
      const m = openModal(h('div', {}, h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Exporting'), h('div', { class: 'hint' }, st.doc.name))),
        h('div', { class: 've-bar' }, bar), msg, acts), { onClose: () => { clearInterval(timer); } });
      const timer = setInterval(async () => {
        try {
          const s = await api('GET', `/api/videoeditor/${eid}/export`);
          bar.style.width = Math.round((s.pct || 0) * 100) + '%';
          if (s.state === 'running') { msg.textContent = `Making your video... ${Math.round((s.pct || 0) * 100)}%`; return; }
          clearInterval(timer);
          if (s.state === 'done') {
            const extra = (s.message || '').replace(/^Done\.\s*/, '');
            msg.textContent = 'Done. Your video is ready.' + (s.saved_to ? ` A copy was also saved in ${s.saved_to}.` : '') + (extra && !/^Exported, but/.test(s.message) ? ' ' + extra : '');
            const sendOut = async (btn, post) => {                         // put the finished video among your clips, and maybe on YouTube as Private
              btn.disabled = true;
              try {
                const r = await api('POST', `/api/videoeditor/${eid}/send`, {});
                let line = (r.again ? 'Your clips have the newest video now.' : 'It is in your clips now.') + (r.campaign ? ` It is in the campaign "${r.campaign}", so its rules are added when you post it.` : ''), queued = false;
                if (post) {
                  const yt = await api('GET', '/api/youtube');
                  if (!yt.connected) line += ' To post it, connect your YouTube channel first (Settings, then YouTube channel).';
                  else {
                    const res = await api('POST', `/api/projects/${r.pid}/youtube`, { items: [{ idx: r.idx }], privacy: 'private' });
                    queued = !!res.queued;
                    line = queued ? 'Uploading to YouTube as Private' + ((res.campaigns || []).length ? ` with the rules of "${res.campaigns.join('", "')}"` : '') + '. It shows under Posted on the Clips page when it is there.' : ((res.skipped || []).map((x) => x.reason).join(' ') || line);
                  }
                }
                msg.textContent = line;
                fill(acts, h('a', { class: 'btn primary small', href: '#/clips', onclick: () => m.close() }, icon('layers', 14), 'Open my Clips'),
                  h('a', { class: 'btn small', href: '#/p/' + r.pid, onclick: () => m.close() }, 'Open it in Projects'), h('button', { class: 'btn small ghost', onclick: () => m.close() }, 'Close'));
              } catch (e) { toast(e.message, true); btn.disabled = false; }
            };
            fill(acts, h('a', { class: 'btn primary small', href: mediaUrl(`/media/edit/${eid}/export`, { dl: 1 }), download: '' }, icon('download', 14), 'Save the video'),
              h('button', { class: 'btn small', title: 'Puts it on your Clips page, where you can name it, put it in a campaign and post it like your other clips', onclick: (ev) => sendOut(ev.currentTarget, false) }, icon('layers', 14), 'Add to my Clips'),
              h('button', { class: 'btn small', title: 'Adds it to your Clips and uploads it to your YouTube channel as Private, so you can check it first', onclick: (ev) => sendOut(ev.currentTarget, true) }, icon('upload', 14), 'Post to YouTube (private)'),
              h('button', { class: 'btn small', onclick: () => api('POST', `/api/videoeditor/${eid}/open-folder`, {}).catch((e) => toast(e.message, true)) }, icon('folder', 14), 'Show in folder'),
              h('button', { class: 'btn small ghost', onclick: () => m.close() }, 'Close'));
          } else {
            msg.textContent = s.state === 'cancelled' ? 'Cancelled.' : (s.message || 'The export failed.');
            fill(acts, h('button', { class: 'btn small', onclick: () => m.close() }, 'Close'));
          }
        } catch (e) { clearInterval(timer); msg.textContent = e.message; fill(acts, h('button', { class: 'btn small', onclick: () => m.close() }, 'Close')); }
      }, 600);
    }
    const exportBtn = h('button', { class: 'btn primary', onclick: doExport }, icon('download', 16), 'Export');

    const onResize = () => { renderTimeline(); paintStage(); };

    /* --- the keyboard */
    function onKey(e) {
      if (dead || typing(e) || document.querySelector('.modal-bg')) return;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
      if (e.target.type === 'range' && /^(arrow|home|end)/.test(k)) return;                 // a focused slider keeps its own arrow keys
      if (mod && k === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); }
      else if (mod && k === 'y') { e.preventDefault(); redo(); }
      else if (mod) return;
      else if (k === ' ') { e.preventDefault(); if (st.playing) pause(); else play(); }
      else if (k === 's') { e.preventDefault(); split(); }
      else if (k === 'delete' || k === 'backspace') { e.preventDefault(); removeSelected(); }
      else if (k === 'arrowleft') { e.preventDefault(); seek(st.head - (e.shiftKey ? 1 : 1 / FPS)); scrollToHead(true); }
      else if (k === 'arrowright') { e.preventDefault(); seek(st.head + (e.shiftKey ? 1 : 1 / FPS)); scrollToHead(true); }
      else if (k === 'home') { e.preventDefault(); seek(0); scrollToHead(true); }
      else if (k === 'end') { e.preventDefault(); seek(total()); scrollToHead(true); }
    }

    /* --- put it together */
    root.append(
      h('div', { class: 've-top' }, h('a', { class: 'btn ghost small', href: '#/video' }, icon('arrowLeft', 15), 'My edits'), nameIn, statusEl, h('span', { class: 've-grow' }), exportBtn),
      askBox,
      h('div', { class: 've-main' },
        mediaBox,
        h('div', { class: 've-center' }, stageBox, h('div', { class: 've-controls' }, playBtn, timeEl)),
        inspector),
      h('div', { class: 've-tl' },
        h('div', { class: 've-tltools' }, undoBtn, redoBtn, h('span', { class: 've-sep' }), splitBtn, delBtn, h('span', { class: 've-grow' }), h('span', { class: 'hint' }, 'Zoom'), zoom),
        scroll));
    return {
      root,
      async start() {
        try {
          const r = await api('GET', '/api/videoeditor/' + eid);
          st.doc = r.doc;
        } catch (e) { fill(root, h('div', { class: 'page' }, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message)), h('a', { class: 'btn', href: '#/video' }, 'Back to my edits'))); return; }
        loaded = true;
        st.doc.overlays = st.doc.overlays || [];
        st.doc.audio = st.doc.audio || [];
        st.doc.captions = st.doc.captions || null;
        nameIn.value = st.doc.name; statusEl.textContent = 'Saved';
        st.sel = st.doc.main[0] ? null : null;
        renderMedia(); renderInspector(); renderTimeline(); renderControls(); showAt(0);
        document.addEventListener('keydown', onKey);
        api('GET', '/api/videoeditor/library').then((lib) => { st.lib = lib; renderMedia(); }).catch(() => { st.lib = { clips: [], downloads: [] }; renderMedia(); });
        pollTimer = setInterval(async () => {                              // the preview copy and the strips are made in the background
          if (dead || document.hidden) return;
          const waiting = Object.values(st.doc.media).some((m) => (m.kind === 'audio' ? !m.wave && (st.waveTries = (st.waveTries || 0) + 1) < 30 : m.kind !== 'image' && (m.proxy === 'pending' || !m.strip)));
          if (!waiting) return;
          try { const r = await api('GET', '/api/videoeditor/' + eid); if (!dead) mergeMedia(r.doc.media); } catch (e) { /* try again */ }
        }, 2500);
        window.addEventListener('resize', onResize);
      },
      destroy() {
        dead = true; cancelAnimationFrame(raf); clearInterval(pollTimer); clearTimeout(saveTimer); clearInterval(capTimer); stopAudio(); stopListening();
        if (rec) { try { rec.recorder.onstop = null; rec.recorder.stop(); rec.stream.getTracks().forEach((t) => t.stop()); } catch (e) { /* closing */ } clearInterval(rec.timer); rec = null; }
        document.removeEventListener('keydown', onKey); window.removeEventListener('resize', onResize);
        vids.forEach((v) => { v.pause(); v.removeAttribute('src'); v.load(); }); bgv.pause();
        if (loaded && saveTimer !== null) { try { fetch('/api/videoeditor/' + eid, { method: 'POST', keepalive: true, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify(body()) }); } catch (e) { /* the page is closing */ } }
      },
    };
  }

  return { listView, editView, newEdit };
};
})();
