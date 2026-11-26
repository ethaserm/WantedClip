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
    const st = { doc: null, sel: null, head: 0, pps: 70, playing: false, hist: [], redo: [], tab: 'clips', lib: null, busy: new Set() };
    let dead = false, saveTimer = null, savingNow = Promise.resolve(), pollTimer = null, raf = 0, loaded = false;
    const root = h('div', { class: 've' });

    /* --- history: every change keeps the way things were before it, so Undo and Redo work as many times as you like */
    const snapshot = () => JSON.stringify({ main: st.doc.main, format: st.doc.format, res: st.doc.res, fit: st.doc.fit });
    const restore = (s) => { const o = JSON.parse(s); Object.assign(st.doc, o); };
    const pushHistory = (before) => { st.hist.push(before); if (st.hist.length > 100) st.hist.shift(); st.redo.length = 0; };
    function change(fn) {
      const before = snapshot();
      fn();
      if (snapshot() !== before) { pushHistory(before); afterChange(); }
    }
    function afterChange() {
      if (st.sel && !st.doc.main.some((p) => p.id === st.sel)) st.sel = null;
      st.head = clamp(st.head, 0, total());
      renderTimeline(); renderInspector(); renderControls(); showAt(st.head); scheduleSave();
    }
    function undo() { if (!st.hist.length) return; st.redo.push(snapshot()); restore(st.hist.pop()); afterChange(); }
    function redo() { if (!st.redo.length) return; st.hist.push(snapshot()); restore(st.redo.pop()); afterChange(); }

    /* --- saving: a moment after the last change, and when you leave */
    const statusEl = h('span', { class: 've-status hint' }, '');
    function scheduleSave() { statusEl.textContent = 'Saving...'; clearTimeout(saveTimer); saveTimer = setTimeout(save, 500); }
    function body() { return { name: nameIn.value, format: st.doc.format, res: st.doc.res, fit: st.doc.fit, main: st.doc.main }; }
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
        if (!old || old.proxy !== m.proxy || JSON.stringify(old.strip) !== JSON.stringify(m.strip)) changed = true;
        st.doc.media[id] = m;
      }
      for (const id of Object.keys(st.doc.media)) if (!(id in media)) { delete st.doc.media[id]; changed = true; }
      if (changed) { renderTimeline(); renderMedia(); if (!st.playing) showAt(st.head); }
    }

    /* --- the timeline in numbers */
    const layout = () => { let t = 0; return st.doc.main.map((p) => { const o = { p, start: t, len: p.out - p.in }; t += o.len; return o; }); };
    const total = () => st.doc.main.reduce((s, p) => s + (p.out - p.in), 0);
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
    const stage = h('div', { class: 've-stage' }, bgv, vids[0], vids[1], note);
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
      v.volume = clamp(p.volume, 0, 1);
      return true;
    }
    const activeVid = () => vids[cur];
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
      if (ok) seekVid(v, loc.p.in + loc.off);
      curIdx = loc.i;
      syncBg(ok ? urlFor(loc.p.media) : '', loc.p.in + loc.off, false);
      prepareNext(loc.i);
      paintHead();
    }
    function syncBg(url, at, playing) {                                    // the blurred copy behind the picture is a second element playing the same file
      if (st.doc.fit !== 'blur' || !url) { bgv.style.display = 'none'; bgv.pause(); return; }
      bgv.style.display = '';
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
      syncBg(urlFor(loc.p.media), v.currentTime, true);
      cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
    }
    function pause() { st.playing = false; vids.forEach((v) => v.pause()); bgv.pause(); cancelAnimationFrame(raf); renderControls(); }
    function tick() {
      if (!st.playing || dead) return;
      const L = layout(), o = L[curIdx], v = activeVid();
      if (!o) { pause(); return; }
      if (v.currentTime >= o.p.out - 0.03 || (v.ended && v.currentTime > o.p.in)) {
        if (curIdx + 1 < L.length) { advance(curIdx + 1); } else { st.head = total(); pause(); paintHead(); return; }
      } else if (!v.paused || v.seeking) {
        st.head = o.start + Math.max(0, v.currentTime - o.p.in);
        paintHead();
      }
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
      old.pause(); paintStage(); syncBg(urlFor(p.media), p.in, true); prepareNext(i);
    }
    function seek(t) {
      const was = st.playing;
      if (was) pause();
      st.head = clamp(t, 0, total());
      showAt(st.head);
      if (was) play();
    }
    function showTime() { timeEl.textContent = `${fmtT(st.head)} / ${fmtT(total())}`; }

    /* --- the pieces of the main track */
    function addPiece(mid) {
      const m = st.doc.media[mid];
      if (!m) return;
      const id = rid();
      change(() => { st.doc.main.push({ id, media: mid, in: 0, out: m.duration, volume: 1 }); });
      st.sel = id;
      const L = layout(), o = L.find((x) => x.p.id === id);
      renderTimeline(); renderInspector();
      if (o) { seek(o.start); scrollToHead(true); }
    }
    function split() {
      const loc = locate(st.head);
      if (!loc || loc.off < MIN || loc.len - loc.off < MIN) { toast('Move the white line to the middle of a clip first, then split.', true); return; }
      change(() => {
        const p = st.doc.main[loc.i], q = { ...p, id: rid(), in: r3(p.in + loc.off) };
        p.out = q.in;
        st.doc.main.splice(loc.i + 1, 0, q);
        st.sel = q.id;
      });
    }
    function removeSelected() {
      const i = selIndex();
      if (i < 0) { toast('Click a clip on the timeline first.', true); return; }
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
      splitBtn.disabled = !locate(st.head) || !L.length; delBtn.disabled = selIndex() < 0;
      showTime();
    }
    function paintHead() {
      head.style.left = (st.head * st.pps) + 'px';
      showTime();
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
        const idx = clamp(Math.floor(((p.in + (k + 0.5) * fw / st.pps) / m.duration) * n), 0, n - 1);
        out.append(h('i', { style: { width: fw + 'px', backgroundImage: `url(${url})`, backgroundSize: `${n * fw}px 100%`, backgroundPosition: `-${idx * fw}px 0` } }));
      }
      return out;
    }
    function blockEl(o, i) {
      const m = st.doc.media[o.p.media], w = Math.max(6, o.len * st.pps);
      const b = h('div', { class: 've-piece' + (o.p.id === st.sel ? ' sel' : '') + (m && m.proxy === 'error' ? ' bad' : ''), style: { left: (o.start * st.pps) + 'px', width: w + 'px' }, 'data-id': o.p.id },
        tiles(o.p, m, w), h('span', { class: 've-pname' }, (m ? m.name : 'Missing video')), h('span', { class: 've-plen' }, fmtLen(o.len)),
        h('span', { class: 've-grip l', title: 'Drag to trim the start' }), h('span', { class: 've-grip r', title: 'Drag to trim the end' }));
      if (o.p.volume === 0) b.append(h('span', { class: 've-pmute', title: 'Muted' }, 'Muted'));
      b.addEventListener('pointerdown', (e) => pieceDown(e, b, o.p.id));
      return b;
    }
    const marker = h('div', { class: 've-marker', hidden: true });
    let track = h('div', { class: 've-track' });
    function renderTimeline() {
      if (!st.doc) return;
      const L = layout();
      inner.style.width = Math.max(total() * st.pps + 260, scroll.clientWidth) + 'px';
      track = h('div', { class: 've-track' }, L.map(blockEl), marker);
      track.addEventListener('pointerdown', (e) => { if (e.target === track) { st.sel = null; renderTimeline(); renderInspector(); renderControls(); } });
      fill(inner, ruler(), track, head);
      head.style.left = (st.head * st.pps) + 'px';
      if (!L.length) track.append(h('div', { class: 've-empty' }, 'Your clips will appear here. Add one from the left.'));
    }

    /* --- dragging in the timeline: a grip trims a piece, the middle of a piece moves it */
    function pieceDown(e, b, id) {
      if (e.button !== 0) return;
      st.sel = id; renderInspector(); renderControls();
      document.querySelectorAll('.ve-piece.sel').forEach((x) => x.classList.remove('sel')); b.classList.add('sel');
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
          if (grip === 'l') p.in = r3(clamp(in0 + dt, 0, out0 - MIN)); else p.out = r3(clamp(out0 + dt, in0 + MIN, m.duration));
          livePositions();
          b.querySelector('.ve-plen').textContent = fmtLen(p.out - p.in);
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
      h('button', { class: 'btn icon small', title: 'Add to the timeline', 'aria-label': 'Add ' + title, disabled: st.busy.has(key), onclick: () => addVideo(payload, title, key) }, st.busy.has(key) ? h('span', { class: 'spinner' }) : icon('plus', 15)));
    function renderMedia() {
      if (!st.doc) return;
      const tabs = [['clips', 'My clips'], ['downloads', 'Downloads'], ['computer', 'This computer']];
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
      } else {
        const drop = h('div', { class: 've-drop' }, icon('upload', 22), h('b', {}, 'Drop a video here'), h('small', {}, 'or'),
          h('button', { class: 'btn small', onclick: chooseFromComputer }, icon('folder', 14), 'Choose a video...'));
        ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
        ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
        drop.addEventListener('drop', async (e) => { for (const f of [...e.dataTransfer.files]) await uploadFile(f); });
        body.push(drop, upNote, h('div', { class: 'hint' }, 'A video you choose stays where it is (nothing is copied). A video you drop here is copied into this edit.'));
      }
      const used = Object.values(st.doc.media);
      fill(mediaBox,
        h('div', { class: 've-tabs' }, tabs.map(([k, t]) => h('button', { class: 've-tab' + (st.tab === k ? ' on' : ''), onclick: () => { st.tab = k; renderMedia(); } }, t))),
        h('div', { class: 've-tiles-list' }, body),
        used.length ? h('div', { class: 've-used' }, h('div', { class: 'dhead' }, 'In this edit'),
          used.map((m) => h('div', { class: 've-urow' }, h('span', { class: 've-uname', title: m.name }, m.name), h('small', {}, fmtLen(m.duration) + (m.proxy === 'pending' ? ' · preparing' : '')),
            h('button', { class: 'btn icon ghost small', title: 'Add it to the timeline again', 'aria-label': 'Add ' + m.name + ' again', onclick: () => addPiece(m.id) }, icon('plus', 14)),
            h('button', { class: 'btn icon ghost small', title: 'Take it out of this edit (and its clips on the timeline)', 'aria-label': 'Remove ' + m.name, onclick: async () => {
              if (!confirm(`Take "${m.name}" out of this edit? Its clips on the timeline go too. The original file is not deleted.`)) return;
              try { await save(); const r = await api('DELETE', `/api/videoeditor/${eid}/media/${m.id}`); change(() => { st.doc.main = st.doc.main.filter((p) => p.media !== m.id); }); mergeMedia(r.doc.media); } catch (e) { toast(e.message, true); }
            } }, icon('x', 14))))) : null);
    }

    /* --- the right side: the video's shape, and the chosen clip */
    const inspector = h('div', { class: 've-inspector' });
    const sel = (label, options, value, onChange, hint) => {
      const s = h('select', { 'aria-label': label }, options.map(([v, t]) => h('option', { value: v }, t)));
      s.value = value; s.addEventListener('change', () => onChange(s.value));
      return h('div', { class: 'dfield' }, h('label', {}, label), s, hint ? h('div', { class: 'hint' }, hint) : null);
    };
    let volBurst = null;
    function renderInspector() {
      if (!st.doc) return;
      const p = st.doc.main.find((x) => x.id === st.sel), m = p && st.doc.media[p.media];
      let clip;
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
        clip = h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'This clip'),
          h('div', { class: 'hint' }, `${m ? m.name : 'Missing video'}`),
          h('div', { class: 've-kv' }, h('span', {}, 'Plays'), h('b', {}, `${fmtT(p.in)} to ${fmtT(p.out)} of the video`)),
          h('div', { class: 've-kv' }, h('span', {}, 'Length'), h('b', {}, fmtT(p.out - p.in))),
          h('div', { class: 'dfield' }, h('label', {}, 'Volume'), h('div', { class: 'rangerow' }, vol, volNum),
            h('div', { class: 'hint' }, m && !m.audio ? 'This video has no sound.' : 'Above 100% is louder in the finished video; the preview here cannot play it louder.')),
          h('div', { class: 'wacts' }, h('button', { class: 'btn small', onclick: () => change(() => { p.volume = p.volume === 0 ? 1 : 0; }) }, p.volume === 0 ? 'Unmute' : 'Mute'),
            h('button', { class: 'btn small', onclick: split }, icon('scissors', 14), 'Split here'), h('button', { class: 'btn small', onclick: removeSelected }, icon('trash', 14), 'Delete')));
      } else {
        clip = h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'This clip'), h('div', { class: 'hint' }, 'Click a clip on the timeline to change its volume, split it or delete it. Drag its edges to trim it, and drag the clip itself to move it.'));
      }
      fill(inspector,
        h('div', { class: 've-sect' }, h('div', { class: 'dhead' }, 'The video'),
          sel('Shape', FORMATS, st.doc.format, (v) => change(() => { st.doc.format = v; })),
          sel('Quality', [['1080', 'Full (1080)'], ['720', 'Lighter (720)']], st.doc.res, (v) => change(() => { st.doc.res = v; })),
          sel('A clip that is not that shape', FITS, st.doc.fit, (v) => change(() => { st.doc.fit = v; }), 'For example a wide video on a tall screen.')),
        clip,
        h('div', { class: 've-sect hint' }, 'Coming in the next updates: your own text and stickers, music and sound effects, voice-over, automatic captions, speed, transitions, filters and an AI helper.'));
    }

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
            msg.textContent = s.saved_to ? `Done. A copy was also saved in ${s.saved_to}` : 'Done. Your video is ready.';
            fill(acts, h('a', { class: 'btn primary small', href: mediaUrl(`/media/edit/${eid}/export`, { dl: 1 }), download: '' }, icon('download', 14), 'Save the video'),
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
        nameIn.value = st.doc.name; statusEl.textContent = 'Saved';
        st.sel = st.doc.main[0] ? null : null;
        renderMedia(); renderInspector(); renderTimeline(); renderControls(); showAt(0);
        document.addEventListener('keydown', onKey);
        api('GET', '/api/videoeditor/library').then((lib) => { st.lib = lib; renderMedia(); }).catch(() => { st.lib = { clips: [], downloads: [] }; renderMedia(); });
        pollTimer = setInterval(async () => {                              // the preview copy and the strips are made in the background
          if (dead || document.hidden) return;
          const waiting = Object.values(st.doc.media).some((m) => m.proxy === 'pending' || !m.strip);
          if (!waiting) return;
          try { const r = await api('GET', '/api/videoeditor/' + eid); if (!dead) mergeMedia(r.doc.media); } catch (e) { /* try again */ }
        }, 2500);
        window.addEventListener('resize', onResize);
      },
      destroy() {
        dead = true; cancelAnimationFrame(raf); clearInterval(pollTimer); clearTimeout(saveTimer);
        document.removeEventListener('keydown', onKey); window.removeEventListener('resize', onResize);
        vids.forEach((v) => { v.pause(); v.removeAttribute('src'); v.load(); }); bgv.pause();
        if (loaded && saveTimer !== null) { try { fetch('/api/videoeditor/' + eid, { method: 'POST', keepalive: true, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify(body()) }); } catch (e) { /* the page is closing */ } }
      },
    };
  }

  return { listView, editView, newEdit };
};
})();
