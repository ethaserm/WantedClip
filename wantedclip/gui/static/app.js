'use strict';
(() => {
const TOKEN = document.body.dataset.token;
const $app = document.getElementById('app');

/* ------------------------------------------------------------------ helpers */
const ICONS = {
  home: '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
  menu: '<line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/>',
  radio: '<circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49m-8.48-.01a6 6 0 0 1 0-8.49m11.31-2.82a10 10 0 0 1 0 14.14m-14.14 0a10 10 0 0 1 0-14.14"/>',
  layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
  tag: '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>',
  user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  pause: '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  volume: '<path d="M11 5L6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 010 7"/><path d="M18.5 5.5a9 9 0 010 13"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
  trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
  film: '<rect x="2" y="2" width="20" height="20" rx="2.2"/><line x1="7" y1="2" x2="7" y2="22"/><line x1="17" y1="2" x2="17" y2="22"/><line x1="2" y1="12" x2="22" y2="12"/><line x1="2" y1="7" x2="7" y2="7"/><line x1="2" y1="17" x2="7" y2="17"/><line x1="17" y1="17" x2="22" y2="17"/><line x1="17" y1="7" x2="22" y2="7"/>',
  alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  chevron: '<polyline points="9 18 15 12 9 6"/>',
  arrowLeft: '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/>',
  sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
  search: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  undo: '<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
  redo: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.13-9.36L23 10"/>'
};
function icon(name, size = 18) {
  const s = document.createElement('span');
  s.className = 'ic';
  s.innerHTML = `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</svg>`;
  return s;
}

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  const add = (kid) => {
    if (kid == null || kid === false) return;
    if (Array.isArray(kid)) kid.forEach(add);
    else el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  };
  kids.forEach(add);
  return el;
}

/* replace an element's children, skipping null/false and flattening arrays */
function fill(el, ...kids) {
  el.replaceChildren();
  const add = (kid) => {
    if (kid == null || kid === false) return;
    if (Array.isArray(kid)) kid.forEach(add);
    else el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  };
  kids.forEach(add);
  return el;
}
function autosize(el) {
  el.style.height = 'auto';
  if (el.scrollHeight) el.style.height = el.scrollHeight + 'px';
}

let WA = null;                                                  // the accounts screens (accounts.js)
async function api(method, url, body) {
  const r = await fetch(url, {
    method, headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (r.status === 401 && !window.__signingIn) { window.__signingIn = true; location.reload(); }  // login expired
  if (data && data.code === 'account_required' && WA) { if (lastStatus) lastStatus.account = data.account; WA.gate(data.account); }     // no good account is signed in: the sign-in screen opens
  if (!r.ok) throw new Error((data && data.error) || `Something went wrong (${r.status})`);
  return data;
}
const isPublic = () => !!(lastStatus && lastStatus.public);  // true on the website version
const hideTools = () => isPublic() && !(lastStatus && lastStatus.tools);  // the Downloader and add-on tabs (shown on your own Colab)
const mediaUrl = (path, q = {}) => path + '?' + new URLSearchParams({ t: TOKEN, ...q }).toString();

function toast(msg, bad = false) {
  const el = h('div', { class: 'toast' + (bad ? ' bad' : '') }, msg);
  document.getElementById('toast-root').append(el);
  setTimeout(() => el.remove(), bad ? 6000 : 3200);
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* not allowed here: fall back */ }
  const ta = h('textarea', { style: { position: 'fixed', opacity: '0', top: '0' } });
  ta.value = text; document.body.append(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

function openModal(content, { wide = false, onClose, blocking = false } = {}) {
  // blocking: no Escape, no click-outside, no X button - used only for the one question the app needs a real answer to before it can be used (see askUsage).
  const bg = h('div', { class: 'modal-bg' });
  const box = h('div', { class: 'modal' + (wide ? ' wide' : '') }, content);
  bg.append(box);
  const close = () => { bg.remove(); document.removeEventListener('keydown', onKey); if (onClose) onClose(); };
  const onKey = (e) => { if (e.key === 'Escape' && !blocking) close(); };
  bg.addEventListener('mousedown', (e) => { if (e.target === bg && !blocking) close(); });
  document.addEventListener('keydown', onKey);
  document.getElementById('modal-root').append(bg);
  return { close, box };
}

const fmtDur = (t) => {
  t = Math.max(0, Math.round(t || 0));
  const hh = Math.floor(t / 3600), mm = Math.floor((t % 3600) / 60), ss = t % 60;
  return hh ? `${hh}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}` : `${mm}:${String(ss).padStart(2, '0')}`;
};
const songName = (n) => String(n || '').replace(/\.[A-Za-z0-9]{2,5}$/, '');
/* add songs to the library, one after another; gives back the newest library and the ids of the songs that were added */
function sendSong(file, onProgress) {                 // an upload that reports how far it is (fetch cannot)
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open('POST', '/api/music?name=' + encodeURIComponent(file.name));
    x.setRequestHeader('X-Token', TOKEN);
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    x.onload = () => {
      let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { /* not JSON */ }
      if (x.status >= 200 && x.status < 300) resolve(d); else reject(new Error(d.error || `The app answered with error ${x.status}.`));
    };
    x.onerror = () => reject(new Error('The upload stopped. Is the app still running? (Its black window must stay open.)'));
    x.send(file);
  });
}
/* Songs or videos from this computer, chosen in Windows' own window (the browser's picker can freeze on a long list of file types, and nothing needs to be uploaded:
   the app reads the files where they are). `fallback` is used when there is no such window here. */
async function addSongsFromComputer(say, fallback) {
  const tell = say || ((text, state) => { if (state !== 'busy' && state !== 'idle') toast(text, state === 'bad'); });
  let r;
  try { tell('Choose the songs or videos in the window that opens (it may be behind this one)...', 'busy', 0); r = await api('POST', '/api/browse?kind=music', {}); }
  catch (e) {
    if (fallback && /file picker/i.test(e.message)) { tell('', 'idle'); fallback(); return { brand: null, added: [], failed: 0 }; }
    tell(e.message, 'bad'); return { brand: null, added: [], failed: 1 };
  }
  const paths = (r && r.paths) || [];
  if (!paths.length) { tell('', 'idle'); return { brand: null, added: [], failed: 0 }; }
  tell(`Adding ${paths.length === 1 ? 'the song' : paths.length + ' songs'}... (the sound of a long video takes a minute)`, 'busy', 1);
  try {
    const d = await api('POST', '/api/music/from-paths', { paths });
    const ids = d.added_ids || [], bad = d.problems || [];
    tell(`${ids.length === 1 ? 'Song added' : ids.length + ' songs added'}. ${bad.length ? 'Not added: ' + bad.join(' ') : 'They are in the list below.'}`, bad.length ? 'bad' : 'done');
    return { brand: d, added: ids, failed: bad.length };
  } catch (e) { tell(e.message, 'bad'); return { brand: null, added: [], failed: 1 }; }
}
/* `say(text, state, fraction)` shows what is happening (state: busy, done, bad); without it, pop-up messages are used */
async function uploadSongFiles(files, say) {
  const tell = say || ((text, state, frac) => { if (state !== 'busy' || !frac || frac >= 1) toast(text, state === 'bad'); });      // pop-ups: not on every step of the progress
  const added = []; let latest = null, failed = 0;
  for (const [n, f] of [...files].entries()) {
    const video = /\.(mp4|mkv|mov|webm|m4v|avi|flv|ts)$/i.test(f.name), of = files.length > 1 ? ` (${n + 1} of ${files.length})` : '';
    tell(`${video ? 'Sending the video' : 'Sending'} ${songName(f.name)}${of}...`, 'busy', 0);
    try {
      const d = await sendSong(f, (frac) => tell(frac >= 1 ? `${video ? 'Taking the sound out of' : 'Adding'} ${songName(f.name)}${of}...` : `Sending ${songName(f.name)}${of}: ${Math.round(frac * 100)}%`, 'busy', frac));
      latest = d; added.push(d.added);
    } catch (err) { failed += 1; tell(`${songName(f.name)}: ${err.message}`, 'bad'); }
  }
  if (added.length) tell(added.length === 1 ? 'Song added. It is in the list below.' : `${added.length} songs added. They are in the list below.`, 'done');
  return { brand: latest, added, failed };
}
const fmtClock = (t) => {
  t = Math.max(0, t || 0);
  const hh = Math.floor(t / 3600), mm = Math.floor((t % 3600) / 60), ss = (t % 60).toFixed(1).padStart(4, '0');
  return hh ? `${hh}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
};
function parseClock(text) {
  const parts = String(text).trim().split(':').map(Number);
  if (!parts.length || parts.length > 3 || parts.some((n) => !isFinite(n) || n < 0)) return null;
  return parts.reduce((acc, n) => acc * 60 + n, 0);
}
const stem = (name) => name.replace(/\.[^.]+$/, '');
const running = (p) => ['queued', 'analyzing', 'rendering'].includes(p.status);
const STAGES = {
  queued: 'Waiting in line', download: 'Downloading the video', transcribe: 'Transcribing speech',
  highlights: 'Finding the best moments', render: 'Exporting clips', done: 'Done',
};
const scoreColor = (s) => (s >= 80 ? 'var(--good)' : s >= 60 ? 'var(--accent)' : 'var(--warn)');

function setVal(el, v) { if (document.activeElement !== el && el.value !== String(v)) el.value = v; }

/* ------------------------------------------------------------------ header: status + settings */
const statusChip = document.getElementById('status-chip');
const settingsBtn = document.getElementById('settings-btn');
settingsBtn.setAttribute('aria-label', 'Settings');
settingsBtn.append(icon('sliders'), h('span', { class: 'btn-label' }, ' Settings'));
let lastStatus = null;

async function refreshStatus() {
  try { lastStatus = await api('GET', '/api/status'); } catch (e) { return; }
  const s = lastStatus;
  let dot = 'warn', text = 'Basic mode: no AI found';
  if (!s.ffmpeg) { dot = 'bad'; text = 'ffmpeg missing'; }
  else if (s.public && s.groq_key) { dot = 'good'; text = 'Online AI ready (Groq)'; }
  else if (s.public) { text = 'Basic mode: add a Groq key for AI'; }
  else if (s.ollama.ok) { dot = 'good'; text = `Local AI ready: ${s.ollama.model}`; }
  else if (s.groq_key) { dot = 'good'; text = 'Online AI ready (Groq)'; }
  statusChip.replaceChildren(h('span', { class: 'dot ' + dot }), text);
  statusChip.style.cursor = 'pointer';
  paintUpdate();
  if (WA) WA.gate(s.account);
}
const updateCard = document.getElementById('update-card');
const updateBar = document.getElementById('update-bar');
let lookedAt = 0;
async function lookForUpdate(say) {                                              // asks GitHub now; "say" shows the answer
  lookedAt = Date.now();
  try {
    const u = await api('POST', say ? '/api/update/check' : '/api/update/check?bg=1', {});   // a quiet look never makes the page wait
    await refreshStatus();
    if (say) toast(u.error ? u.error : u.available ? `Version ${u.version} is ready: press Update now.` : `You have the newest version (${u.current}).`, !!u.error);
  } catch (e) { if (say) toast(e.message, true); }
}
function paintUpdate() {
  const u = lastStatus && lastStatus.update;
  if (!u || !u.available) {
    updateBar.hidden = true;
    updateCard.hidden = false;                                                   // always there, so people can look for themselves
    fill(updateCard, h('button', { class: 'uplink', type: 'button', onclick: () => lookForUpdate(true) }, 'Check for updates'));
    return;
  }
  updateCard.hidden = false;
  fill(updateCard, h('b', {}, `Version ${u.version} is ready`), h('button', { class: 'btn small primary', onclick: openUpdate }, icon('download', 15), 'Update now'));
  fill(updateBar, h('span', {}, `A new version of WantedClip is ready (${u.version}).`), h('button', { class: 'btn small', onclick: openUpdate }, icon('download', 15), 'Update now'));
  updateBar.hidden = false;
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - lookedAt > 10 * 60 * 1000) lookForUpdate(false); });   // came back to the app: look again
setTimeout(() => lookForUpdate(false), 4000);                                    // and once soon after it opens
async function openUpdate() {
  let u;
  try { u = await api('GET', '/api/update'); } catch (e) { return toast(e.message, true); }
  let watching = 0;
  try { watching = ((await api('GET', '/api/streams')).watches || []).filter((w) => ['waiting', 'recording', 'retrying'].includes(w.status)).length; } catch (e) { /* no streams here */ }
  const body = h('div', {});
  const m = openModal(body);
  const close = h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'));
  const head = (text) => h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Update WantedClip'), h('div', { class: 'hint' }, text)), close);
  const showProgress = () => {
    const bar = h('i'), line = h('div', { class: 'hint' }, 'Starting ...');
    fill(body, head(`Updating to version ${u.version}`), h('div', { class: 'upbar' }, bar), line,
      h('div', { class: 'hint' }, 'Keep this page open. WantedClip closes for about a minute while it swaps its files, then opens again by itself. Your projects and clips are not touched.'));
    let seen = false;
    const tick = async () => {
      try {
        const st = await api('GET', '/api/update');
        if (st.error) { fill(body, head('The update did not finish'), h('p', {}, st.error), h('button', { class: 'btn', onclick: () => m.close() }, 'Close')); return; }
        bar.style.width = (st.phase === 'installing' ? 100 : st.pct) + '%';
        line.textContent = st.phase === 'installing' ? 'Installing ... WantedClip restarts in a moment.' : `Downloading ${st.pct}%`;
        if (st.phase === 'idle' && st.current === u.version) { location.reload(); return; }
        seen = true;
      } catch (e) { line.textContent = seen ? 'Restarting ...' : line.textContent; }       // the app is gone for a moment while it updates
      try { const s2 = await fetch('/api/status', { headers: { 'X-Token': TOKEN } }); const d = await s2.json(); if (d.version === u.version) { location.reload(); return; } } catch (e) { /* not back yet */ }
      setTimeout(tick, 2000);
    };
    setTimeout(tick, 1500);
  };
  const go = h('button', { class: 'btn primary', onclick: async () => {
    go.disabled = true;
    try {
      const list = await api('GET', '/api/projects').catch(() => []);
      if (list.some((p) => ['queued', 'analyzing', 'rendering'].includes(p.status) && !p.stream) && !confirm('A project is still being made. Updating restarts the app; the project carries on by itself afterwards. Update now?')) { go.disabled = false; return; }
      await api('POST', '/api/update/install', {}); showProgress();
    } catch (e) { toast(e.message, true); go.disabled = false; }
  } }, icon('download', 16), 'Update now');
  fill(body, head(`Version ${u.version} is ready (you have ${u.current})`),
    u.notes ? h('p', { class: 'hint', style: { whiteSpace: 'pre-wrap' } }, u.notes.slice(0, 600)) : null,
    !u.can_install ? h('div', { class: 'err' }, 'This copy cannot update itself here (it needs Windows, and to be installed with WantedClip-Setup.exe or unpacked from the WantedClip zip). Download the new version instead.') : null,
    watching ? h('div', { class: 'hint', style: { color: 'var(--warn)' } }, `${watching} stream${watching === 1 ? ' is' : 's are'} being recorded. They pause for about a minute and carry on by themselves afterwards (looking back over what they missed, up to about 15 minutes).`) : null,
    h('div', { class: 'dfoot' }, u.can_install ? go : null, h('button', { class: 'btn ghost', onclick: () => m.close() }, 'Not now')));
}
statusChip.addEventListener('click', openSettings);
settingsBtn.addEventListener('click', openSettings);

/* the sidebar: on a phone it is a drawer opened with the menu button */
const shell = document.getElementById('shell');
const menuBtn = document.getElementById('menu-btn');
menuBtn.append(icon('menu', 22));
const setMenu = (open) => { shell.classList.toggle('open', open); menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false'); };
menuBtn.addEventListener('click', () => setMenu(!shell.classList.contains('open')));
document.getElementById('scrim').addEventListener('click', () => setMenu(false));
window.addEventListener('hashchange', () => setMenu(false));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });
document.getElementById('verline').textContent = 'WantedClip ' + (document.body.dataset.version || '');
const NAV = { home: ['Dashboard', 'home'], projects: ['Projects', 'film'], download: ['Downloader', 'download'], video: ['Video editor', 'scissors'], streams: ['Streams', 'radio'], clips: ['Clips', 'layers'], editor: ['Editor', 'edit'], campaigns: ['Campaigns', 'tag'], music: ['Music', 'music'], sounds: ['Sound effects', 'volume'], admin: ['Accounts', 'user'] };
for (const [key, [, ic]] of Object.entries(NAV)) document.getElementById('nav-' + key).prepend(icon(ic, 18));

const USAGE_TEXT = 'Once a day the app sends a small note to the person who made it: a random number (not linked to you), the app version, your Windows version, a name only if you type one, and how many times you started a project, exported a clip, watched a stream, edited a video or looked a streamer up. Never your videos, links, channels, file names or anything you typed. Off sends nothing.';
let usageAsked = false;
function askUsage() {
  // Shown before anything else in the app, and it cannot be closed without pressing one of the two buttons (no X, no Escape, no click-outside: see
  // openModal's "blocking" option) - so everyone answers once. But the answer itself is always real: "No thanks" is a full-size button, does not send
  // anything, and is never asked again. This is the one place this app is allowed to make a question impossible to skip - never the answer itself.
  const st = lastStatus && lastStatus.stats;
  if (usageAsked || !st || !st.ask) return;
  usageAsked = true;
  const who = (lastStatus.promo && lastStatus.promo.name) || 'the maker';
  const name = h('input', { type: 'text', maxlength: 40, placeholder: 'Your name (you can leave this empty)', 'aria-label': 'Your name (optional)' });
  const answer = async (yes) => {
    try { await api('POST', '/api/stats', { choice: yes, name: name.value }); await refreshStatus(); toast(yes ? 'Thank you!' : 'OK. Nothing is sent.'); } catch (e) { toast(e.message, true); return; }
    m.close();
  };
  const m = openModal(h('div', {},
    h('h2', {}, 'Help make WantedClip better?'),
    h('p', {}, `WantedClip is free, so a quick "yes" is the best way to say thanks. It shows ${who} which parts people really use, so the next updates fix and improve those first. Without it, they are guessing. ` + USAGE_TEXT),
    h('div', { class: 'field' }, h('label', {}, 'Your name (optional)'), name),
    h('div', { class: 'wacts', style: { marginTop: '10px' } }, h('button', { class: 'btn primary', onclick: () => answer(true) }, 'Yes, I\'ll help'), h('button', { class: 'btn', onclick: () => answer(false) }, 'No thanks')),
    h('div', { class: 'hint' }, 'Pick one to carry on. You can change your answer any time in Settings.')), { blocking: true });
}
async function openSettings() {
  await refreshStatus();
  const s = lastStatus || { ollama: {}, home: '' };
  const keyIn = h('input', { type: 'password', placeholder: s.groq_key ? 'Key saved (type to replace)' : 'Paste your Groq API key', autocomplete: 'off' });
  const row = (title, sub, right) => h('div', { class: 'kv' }, h('div', { class: 'k' }, h('b', {}, title), h('small', {}, sub)), right);
  const tag = (ok, yes, no) => h('span', { class: 'tag ' + (ok ? 'good' : 'warn') }, ok ? yes : no);
  const m = openModal(h('div', {},
    h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Settings'), h('div', { class: 'hint' }, `WantedClip v${s.version || ''}`)),
      h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
    s.public || !WA || !s.account || !s.account.configured || !s.account.signed_in ? null : WA.settingsRow(s.account),
    s.public ? null : row('Local AI (Ollama)', s.ollama.ok ? `Using ${s.ollama.model}` : 'Free and private. Install Ollama from ollama.com and download a model, then reopen this.', tag(s.ollama.ok, 'Ready', 'Not found')),
    s.public ? row('Video tools (ffmpeg)', 'Needed to cut and export clips.', tag(s.ffmpeg, 'Ready', 'Missing')) : null,
    s.public ? null : (() => {
      const box = h('div', { class: 'linkrow' });
      let timer = null;
      const paint = (f) => {
        clearTimeout(timer);
        const btn = h('button', { class: 'btn small' + (f.old ? ' primary' : ''), disabled: f.busy, onclick: async () => { try { paint(await api('POST', '/api/ffmpeg/update', {})); } catch (e) { toast(e.message, true); } } }, f.busy ? 'Working...' : (f.own ? 'Update the video tools' : 'Get newer video tools'));
        fill(box, h('div', { class: 'hint', style: { margin: 0, flex: 1, overflowWrap: 'anywhere' } }, (f.busy ? f.message : f.error ? f.error : (f.version || 'Not found')) + (f.old && !f.busy ? ' - this is very old: the video editor may fail to export. Press the button.' : '')), f.windows ? btn : null);
        if (f.busy) timer = setTimeout(() => api('GET', '/api/ffmpeg').then(paint).catch(() => {}), 1500);
      };
      api('GET', '/api/ffmpeg').then(paint).catch(() => {});
      return row('Video tools (ffmpeg)', 'The program that cuts and joins the video. A very old copy on the computer can make the video editor fail. This downloads a free newer one just for WantedClip (about 90 MB) and changes nothing else.', box);
    })(),
    row('Captions', 'Burned-in animated captions.', tag(s.captions, 'Available', 'Not in this ffmpeg')),
    s.public ? null : (() => {
      const input = h('input', { type: 'text', value: s.export_folder || '', placeholder: 'e.g. C:\\Users\\you\\OneDrive\\Clips', 'aria-label': 'Folder for finished clips' });
      const save = h('button', { class: 'btn small', onclick: async () => {
        try { await api('POST', '/api/settings', { export_folder: input.value }); toast(input.value.trim() ? 'Saved. Finished clips are now copied there too.' : 'Turned off.'); }
        catch (e) { toast(e.message, true); }
      } }, 'Save');
      const sub = h('select', { 'aria-label': 'Folder for each day' }, [['', 'No (all clips together)'], ['date', 'Yes, named with today\'s date (2026-11-11)'], ['day', 'Yes, named Day 01, Day 02... from a start date']].map(([v, t]) => h('option', { value: v }, t)));
      sub.value = s.export_subfolder || '';
      const start = h('input', { type: 'text', value: s.export_day_start || '', placeholder: 'Day 01 is: 2026-11-12', 'aria-label': 'Start date', style: { maxWidth: '170px' } });
      const saveDay = h('button', { class: 'btn small', onclick: async () => {
        try { const r = await api('POST', '/api/settings', { export_subfolder: sub.value, export_day_start: start.value }); start.value = r.export_day_start || ''; toast(sub.value ? 'Saved. Each day\'s clips go in their own folder.' : 'Turned off.'); }
        catch (e) { toast(e.message, true); }
      } }, 'Save');
      return h('div', { style: { marginTop: '14px' } }, h('div', { class: 'label' }, 'Also save finished clips in this folder'),
        h('div', { class: 'linkrow' }, input, s.drive_suggestion ? h('button', { class: 'btn small', title: s.drive_suggestion, onclick: () => { input.value = s.drive_suggestion; } }, 'Use my Google Drive') : null, save),
        h('div', { class: 'hint' }, 'In File Explorer, open the folder, click the address bar, copy the path and paste it here. Leave it empty to turn this off. Pointing it at your Google Drive folder puts every finished clip on all your devices.'),
        h('div', { class: 'label', style: { marginTop: '10px' } }, 'A folder for each day inside it?'),
        h('div', { class: 'linkrow' }, sub, start, saveDay),
        h('div', { class: 'hint' }, 'The folder is made for you the day you export. With "Day 01, Day 02" the start date is Day 01.'));
    })(),
    s.public ? null : (() => {
      const input = h('input', { type: 'text', value: s.autoclip_folder || '', placeholder: 'e.g. G:\\My Drive\\Videos to clip', 'aria-label': 'Folder of videos for Auto Clip' });
      const keep = h('select', { 'aria-label': 'Clips per video' }, [4, 6, 8, 10, 12].map((n) => h('option', { value: n }, `${n} clips from each video`)));
      keep.value = String(s.autoclip_keep || 8);
      const save = h('button', { class: 'btn small', onclick: async () => {
        try { await api('POST', '/api/settings', { autoclip_folder: input.value, autoclip_keep: Number(keep.value) }); toast(input.value.trim() ? 'Saved. Auto Clip will clip every video in that folder.' : 'Saved.'); }
        catch (e) { toast(e.message, true); }
      } }, 'Save');
      return h('div', { style: { marginTop: '14px' } }, h('div', { class: 'label' }, 'Auto Clip: take the videos from this folder'),
        h('div', { class: 'linkrow' }, input, keep, save),
        h('div', { class: 'hint' }, 'Put your videos in a folder (for example one in your Google Drive, which shows up as the G: drive) and paste its full path here. Double-click "Auto Clip.bat" (or schedule it with "Schedule Auto Clip.bat") and it clips every video in it, then moves each finished video into a "done" folder inside it. Videos that were added in the last 2 minutes wait for the next run, in case they are still syncing. The finished clips go to the export folder above.'));
    })(),
    s.public ? null : (() => {
      const pw = h('input', { type: 'password', placeholder: s.remote_password_set ? 'Password saved (type a new one to change it)' : 'Choose a password (8 or more characters)', autocomplete: 'new-password', 'aria-label': 'Password for other devices' });
      const on = toggle('Let my phone and other devices open this app (they need the password)', !!s.remote_access, () => {});
      const save = h('button', { class: 'btn small primary', onclick: async () => {
        try {
          const r = await api('POST', '/api/settings', { remote_access: on.querySelector('input').checked, remote_password: pw.value });
          pw.value = ''; s.remote_access = r.remote_access; s.remote_password_set = r.remote_password_set;
          toast(r.remote_access ? 'Saved. Close the app and start it again, then open the address shown on your phone.' : 'Saved. Close the app and start it again: other devices can no longer open it.');
          m.close(); openSettings();
        } catch (e) { toast(e.message, true); }
      } }, 'Save');
      return h('div', { style: { marginTop: '14px' } }, h('div', { class: 'label' }, 'Use it from my phone and other devices'),
        on, h('div', { class: 'linkrow', style: { marginTop: '8px' } }, pw, save),
        s.remote_access ? h('div', { class: 'hint' }, (s.remote_running ? 'On now. ' : 'Switched on: it starts the next time you start the app. ') + (s.remote_addresses.length ? 'Open one of these on your phone (the phone must be on the same Wi-Fi, or on Tailscale): ' + s.remote_addresses.join('   ') : 'No network address was found.')) : null,
        h('div', { class: 'hint' }, 'The app keeps running on this computer; your phone is a window onto it, so your projects, streams and clips are the same everywhere. For use away from home install the free Tailscale app on this computer and your phone and use the address it gives this computer (it starts with 100.). Without it, only devices on your own Wi-Fi can open the app. On a public Wi-Fi leave this off. The first time, Windows may ask to let WantedClip through its firewall: allow it on private networks.'));
    })(),
    (() => {
      const text = h('input', { type: 'text', value: s.watermark_text || '', maxlength: 24, placeholder: 'e.g. @WantedLevel', 'aria-label': 'Watermark words' });
      const placed = /^[\d.]+,[\d.]+$/.test(s.watermark_pos || '') ? [[s.watermark_pos, 'Anywhere (set in the Editor)']] : [];
      const corner = h('select', { 'aria-label': 'Watermark corner' }, [['top-right', 'Top right'], ['top-left', 'Top left'], ['bottom-right', 'Bottom right'], ['bottom-left', 'Bottom left'], ...placed].map(([v, t]) => h('option', { value: v }, t)));
      corner.value = s.watermark_pos || 'top-right';
      const save = h('button', { class: 'btn small primary', onclick: async () => {
        try { await api('POST', '/api/settings', { watermark_text: text.value, watermark_pos: corner.value }); toast(text.value.trim() ? 'Saved. Every clip you export from now on carries this watermark.' : 'Saved. Clips carry the app\'s own name mark.'); }
        catch (e) { toast(e.message, true); }
      } }, 'Save');
      return h('div', { style: { marginTop: '14px' } }, h('div', { class: 'label' }, 'Watermark: type what it should say'),
        h('div', { class: 'linkrow' }, text, corner, save),
        h('div', { class: 'hint' }, 'It is added to every clip by itself and plays over and over in the corner, so you never place it by hand. Clips you already exported show "Re-export" until you export them again. You can see it in the Editor before you save.'));
    })(),
    s.public ? null : (() => {
      const line = h('div', { class: 'hint' }, `WantedClip version ${s.version || ''}`);
      const token = h('input', { type: 'password', placeholder: s.update_token_set ? 'Token saved (paste a new one to replace it)' : 'Paste the GitHub token here', autocomplete: 'off', 'aria-label': 'GitHub token for updates' });
      const saveTok = h('button', { class: 'btn small', onclick: async () => {
        try { await api('POST', '/api/settings', { update_token: token.value }); token.value = ''; toast('Saved. Press Check now.'); } catch (e) { toast(e.message, true); }
      } }, 'Save token');
      const check = h('button', { class: 'btn small primary', onclick: async (e) => {
        e.target.disabled = true; line.textContent = 'Looking ...';
        try {
          const u = await api('POST', '/api/update/check', {});
          line.textContent = u.error ? u.error : u.available ? `Version ${u.version} is ready: press Update now (bottom left).` : `You have the newest version (${u.current}).`;
          await refreshStatus();
        } catch (err) { line.textContent = err.message; }
        e.target.disabled = false;
      } }, 'Check now');
      const auto = toggle('Look for new versions by myself (about every 30 minutes)', s.update_auto !== false, (v) => api('POST', '/api/settings', { update_auto: v }).catch((err) => toast(err.message, true)));
      return h('div', { style: { marginTop: '14px' } }, h('div', { class: 'label' }, 'Updates'), line, h('div', { class: 'linkrow' }, check), auto,
        h('details', { class: 'more' }, h('summary', {}, 'The project is private, so the app needs a free GitHub token to see new versions'),
          h('ol', { class: 'hint' },
            h('li', {}, 'On github.com click your picture (top right), Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token.'),
            h('li', {}, 'Name it "WantedClip updates". Expiration: 1 year (when it runs out, make a new one). Repository access: Only select repositories, then choose ethaserm/FreeOpusClip.'),
            h('li', {}, 'Under Permissions press the + Add permissions button, tick Contents, and make sure it says Read-only. Nothing else is needed.'),
            h('li', {}, 'Press Generate token, copy it (you only see it once) and paste it below. For a friend, make another token the same way (name it after them) and give them that one, never yours: you can cancel it on GitHub any time.')),
          h('div', { class: 'linkrow' }, token, saveTok)));
    })(),
    s.public ? null : row('Make clips faster with my video chip', (() => {
      const c = s.video_chip || {};
      return 'Most computers have a chip made for making videos (NVIDIA, Intel or AMD), several times faster than the processor. ' + (!s.hw_encode ? 'It is off, so the processor does the work.' : c.failed ? 'It did not work on this computer, so the processor does the work (the switch off and on tries it again).' : !c.checked ? 'Looking for it...' : c.using ? 'Found: ' + c.using + '. Clips and edits are made with it.' : 'None was found here, so the processor does the work.') + ' Files can be a little bigger. If a clip ever looks wrong, switch this off and export it again.';
    })(), toggle('', !!s.hw_encode, async (v) => { try { await api('POST', '/api/settings', { hw_encode: v }); toast(v ? 'On.' : 'Off. The processor makes the videos.'); await refreshStatus(); } catch (e) { toast(e.message, true); } })),
    s.public ? null : row('Network certificate problem?', 'If YouTube fails with "CERTIFICATE_VERIFY_FAILED" (some school, work and antivirus networks do this), turn this on: the app then allows YouTube even if this network\'s security certificate can\'t be checked. Only on a network you trust. Restart the app after changing it.',
      toggle('', !!s.ignore_certs, async (v) => { try { await api('POST', '/api/settings', { ignore_certs: v }); toast(v ? 'On. Close the app and start it again.' : 'Off. Close the app and start it again.'); } catch (e) { toast(e.message, true); } })),
    s.public ? null : (() => {
      const sel = h('select', { 'aria-label': 'YouTube login' }, [['', 'None'], ['chrome', 'Chrome'], ['edge', 'Edge'], ['firefox', 'Firefox'], ['brave', 'Brave']].map(([v, t]) => h('option', { value: v }, t)));
      sel.value = s.cookies_browser || '';
      sel.addEventListener('change', async () => { try { await api('POST', '/api/settings', { cookies_browser: sel.value }); toast('Saved.'); } catch (e) { toast(e.message, true); } });
      return row('YouTube login (age-restricted videos)', 'Only needed for videos YouTube asks you to sign in for. Pick the browser you are signed in with, and close it before downloading.', sel);
    })(),
    s.public || !s.promo ? null : row('Follow ' + s.promo.name, 'The channel behind this app: ' + s.promo.blurb, h('div', { class: 'linkrow' }, h('a', { class: 'btn small primary', href: s.promo.subscribe, target: '_blank', rel: 'noopener' }, 'Open the channel'), s.promo.discord ? h('a', { class: 'btn small', href: s.promo.discord, target: '_blank', rel: 'noopener' }, 'Join the Discord') : null)),
    s.public || !s.promo ? null : row('A line about ' + s.promo.name + ' in my YouTube descriptions', `When the app posts a clip to YouTube, its description ends with: "${s.promo.credit}". It is never added to a clip that is in a campaign (a campaign's own rules come first). Switch it off here any time.`,
      toggle('', !!s.promo.credit_on, async (v) => { try { await api('POST', '/api/settings', { credit_line: v }); toast(v ? 'On.' : 'Off. Descriptions end as you wrote them.'); await refreshStatus(); } catch (e) { toast(e.message, true); } })),
    s.public || !s.plan || (!s.plan.selling && !s.plan.has_key) ? null : (() => {      // hidden until there is something to buy
      const p = s.plan;
      const usage = p.limit == null ? 'No limit on clip exports.' : `${p.used} of ${p.limit} clip exports used this month.`;
      const key = h('input', { type: 'text', placeholder: p.has_key ? `Key saved (ends ${p.key_hint})` : 'Paste your licence key', 'aria-label': 'Licence key from your receipt email', autocomplete: 'off', style: { maxWidth: '260px' } });
      const send = async (value, okText) => { try { await api('POST', '/api/plan', { key: value }); toast(okText); await refreshStatus(); m.close(); openSettings(); } catch (e) { toast(e.message, true); } };
      return row('Plan: ' + p.name, usage + (p.plan === 'free' ? ' Free clips carry the WantedClip mark. Starter and Pro remove it.' : p.plan === 'friend' ? ' You have a friend pass.' : '') + (p.stale ? ' Your subscription could not be checked for a while: connect to the internet so the app can confirm it.' : ''),
        h('div', { class: 'linkrow' }, key,
          h('button', { class: 'btn small primary', onclick: () => key.value.trim() && send(key.value.trim(), 'Thank you! Your plan is on.') }, 'Use key'),
          p.plan === 'free' ? h('a', { class: 'btn small', href: p.buy_url, target: '_blank', rel: 'noopener' }, 'Subscribe') : h('a', { class: 'btn small', href: p.manage_url, target: '_blank', rel: 'noopener' }, 'Manage'),
          p.has_key ? h('button', { class: 'btn small ghost', onclick: () => send('', 'The key was taken off this computer.') }, 'Remove key') : null));
    })(),
    s.public || !s.outro ? null : (() => {
      const o = s.outro, df = o.defaults;
      const save = async (patch, quiet) => { try { await api('POST', '/api/settings', patch); if (!quiet) toast('Saved. Clips you export from now on get this end card.'); await refreshStatus(); } catch (e) { toast(e.message, true); } };
      const modeSel = h('select', { 'aria-label': 'End card after every clip' }, [['off', 'No end card'], ['builtin', "The app's own card"], ['custom', 'My own video']].map(([v, t]) => h('option', { value: v }, t)));
      modeSel.value = o.mode;
      const field = (label, key, value, dflt, max) => { const i = h('input', { type: 'text', value, maxlength: max, placeholder: dflt, 'aria-label': label }); return [h('div', { class: 'label', style: { marginTop: '10px' } }, label), i]; };
      const [tl, ti] = field('First line', 'outro_title', o.title, df.title, 60), [nl, ni] = field('The big name', 'outro_name', o.name, df.name, 24), [ll, li] = field('Last line (your link)', 'outro_line', o.line, df.line, 60);
      const secs = h('input', { type: 'range', min: 2, max: 6, step: 0.5, value: o.seconds, 'aria-label': 'How long the end card stays' });
      const secsOut = h('span', { class: 'hint', style: { margin: '0 0 0 10px' } }, o.seconds + ' s');
      const preview = h('img', { alt: 'What the end card looks like', style: { width: '150px', borderRadius: '10px', border: '1px solid var(--border)', display: o.mode === 'builtin' ? 'block' : 'none', marginTop: '10px' } });
      const showPreview = () => { preview.src = mediaUrl('/api/outro/preview', { title: ti.value, name: ni.value, line: li.value, v: Date.now() }); };
      if (o.mode === 'builtin') showPreview();
      const builtin = h('div', { style: { display: o.mode === 'builtin' ? 'block' : 'none' } }, tl, ti, nl, ni, ll, li,
        h('div', { class: 'label', style: { marginTop: '10px' } }, 'How long it stays'), h('div', { class: 'linkrow' }, secs, secsOut), preview);
      [ti, ni, li].forEach((el) => el.addEventListener('change', async () => { await save({ outro_title: ti.value, outro_name: ni.value, outro_line: li.value }, true); showPreview(); }));
      secs.addEventListener('input', () => { secsOut.textContent = secs.value + ' s'; });
      secs.addEventListener('change', () => save({ outro_seconds: Number(secs.value) }, true));
      const file = h('input', { type: 'file', accept: o.types.join(','), style: { display: 'none' } });
      file.addEventListener('change', async () => {
        const f = file.files[0]; file.value = '';
        if (!f) return;
        try {
          const r = await fetch('/api/outro/file?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: f });
          const d = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(d.error || 'Upload failed (' + r.status + ')');
          toast(d.trimmed ? 'Added. Only the first 10 seconds are used.' : 'Added. Every clip you export from now on ends with it.');
          await refreshStatus(); m.close(); openSettings();
        } catch (e) { toast(e.message, true); }
      });
      const custom = h('div', { style: { display: o.mode === 'custom' ? 'block' : 'none', marginTop: '10px' } },
        o.has_file ? h('div', { class: 'hint', style: { margin: '0 0 8px' } }, 'Using: ' + (o.file_name || 'your video')) : h('div', { class: 'hint', style: { margin: '0 0 8px' } }, 'No video added yet. Choose one (mp4, mov, webm or gif, up to 10 seconds, up to ' + o.limit_mb + ' MB). It is fitted to each clip, filling the picture.'),
        h('div', { class: 'linkrow' }, h('button', { class: 'btn small primary', onclick: () => file.click() }, o.has_file ? 'Choose another video' : 'Choose a video'),
          o.has_file ? h('button', { class: 'btn small ghost', onclick: async () => { try { await api('DELETE', '/api/outro/file'); await refreshStatus(); m.close(); openSettings(); } catch (e) { toast(e.message, true); } } }, 'Remove it') : null), file);
      modeSel.addEventListener('change', async () => {
        builtin.style.display = modeSel.value === 'builtin' ? 'block' : 'none'; custom.style.display = modeSel.value === 'custom' ? 'block' : 'none'; preview.style.display = modeSel.value === 'builtin' ? 'block' : 'none';
        if (modeSel.value === 'builtin') showPreview();
        await save({ outro: modeSel.value });
      });
      return row('End card after every clip', 'A short closing scene added after the last word, for example "Want to make clips like this? WantedClip, free, link in bio". Clips get a few seconds longer. Not added to campaign clips.',
        h('div', {}, modeSel, builtin, custom));
    })(),
    s.public ? null : (() => {
      const code = h('input', { type: 'text', placeholder: s.mark_removed ? 'The mark is off' : 'The free code', 'aria-label': 'Code to remove the WantedClip mark', autocomplete: 'off', style: { maxWidth: '200px' } });
      const send = async (value, okText) => { try { const r = await api('POST', '/api/licence', { code: value }); await refreshStatus(); code.value = ''; code.placeholder = r.mark_removed ? 'The mark is off' : 'The free code'; toast(okText(r)); } catch (e) { toast(e.message, true); } };
      return row('The WantedClip mark on my clips', s.mark_removed ? 'The small animated "WantedClip" mark is off. You can put it back.' : (s.code_switched_off ? 'The code you typed was switched off by the owner, so the mark is back. Ask for a new code. ' : '') + `Every clip carries a small animated "WantedClip" mark. Subscribe to ${s.promo ? s.promo.name : 'the channel'} and ask for the free code, then type it here to take the mark off (or type your own words under Watermark in the Editor).`,
        h('div', { class: 'linkrow' }, code, h('button', { class: 'btn small', onclick: () => code.value.trim() && send(code.value.trim(), (r) => (r.mark_removed ? 'The mark is off now.' : 'Done.')) }, 'Use code'),
          s.mark_removed ? h('button', { class: 'btn small ghost', onclick: () => send('', () => 'The mark is back on your clips.') }, 'Put the mark back') : null));
    })(),
    s.public || !s.stats || !s.stats.configured ? null : (() => {
      const name = h('input', { type: 'text', value: s.stats.name || '', maxlength: 40, placeholder: 'Your name (you can leave this empty)', 'aria-label': 'Your name (optional)', style: { maxWidth: '220px' } });
      const save = async (yes) => { try { await api('POST', '/api/stats', { choice: yes, name: name.value }); await refreshStatus(); toast(yes ? 'Saved. Thank you!' : 'Off. Nothing is sent.'); } catch (e) { toast(e.message, true); } };
      name.addEventListener('change', () => { if (s.stats.choice === true) save(true); });
      return row('Count me as a user', USAGE_TEXT, h('div', { class: 'linkrow' }, toggle('', s.stats.choice === true, (v) => save(v)), name));
    })(),
    row('Disguise mode', 'Changes how the whole app looks and what everything is called, so it looks like a plain study notes page. Just a look. You can also press Alt+Shift+D anywhere.',
      toggle('', window.FOCDisguise && window.FOCDisguise.on(), (v) => window.FOCDisguise && window.FOCDisguise.set(v))),
    s.public ? null : row('YouTube channel', 'Connect your channel to upload clips from the app, with their titles, descriptions and tags.', h('button', { class: 'btn small', id: 'yt-settings', onclick: () => { m.close(); openYouTube(); } }, icon('upload', 15), 'Set up')),
    s.public && !s.tools ? null : row('YouTube downloads helper', s.js_runtime ? `Found: ${s.js_runtime}. YouTube downloads can use it.` : 'Not found. YouTube downloads need a small helper program now. Double-click "Update Downloader.bat" in the app folder, or see the README.', tag(!!s.js_runtime, 'Ready', 'Missing')),
    s.public ? null : row('Check my setup', 'Tries the downloader, the YouTube helper, the internet, a real YouTube link, the disk, your folders and your YouTube login, and says what to fix.', h('button', { class: 'btn small primary', id: 'selfcheck', onclick: () => { m.close(); openSelfCheck(); } }, icon('check', 15), 'Check')),
    s.public ? null : row('Graphics card (faster)', s.gpu ? 'An NVIDIA card was found, so speech recognition can use it.' : 'Optional. With an NVIDIA card, speech recognition is much faster. See Enable GPU.bat.', tag(s.gpu, 'Found', 'Not used')),
    h('div', { style: { marginTop: '16px' } },
      h('div', { class: 'label' }, 'Free online AI (optional): Groq key'),
      h('div', { class: 'linkrow' }, keyIn, h('button', { class: 'btn', onclick: async () => {
        if (!keyIn.value.trim()) return toast('Paste a key first.', true);
        try { await api('POST', '/api/settings', { groq_key: keyIn.value }); keyIn.value = ''; toast('Key saved on this computer.'); refreshStatus(); }
        catch (e) { toast(e.message, true); }
      } }, 'Save')),
      h('div', { class: 'hint' }, 'Get a free key at console.groq.com. It is only stored on this computer.')),
    s.public
      ? h('div', { class: 'hint', style: { marginTop: '18px' } }, 'This is the website version. Download your clips when they are ready: the site clears its storage when it restarts.')
      : h('div', { style: { marginTop: '18px', display: 'flex', alignItems: 'center', gap: '10px' } },
        h('div', { class: 'hint', style: { flex: 1, margin: 0, overflowWrap: 'anywhere' } }, `Your projects are saved in ${s.home}`),
        h('button', { class: 'btn small', onclick: () => api('POST', '/api/open-folder', {}).catch((e) => toast(e.message, true)) }, icon('folder', 15), 'Open')),
  ));
}

/* ------------------------------------------------------------------ YouTube channel (connect) */
const YT_PRIVACIES = [['private', 'Private (only you can see it)'], ['unlisted', 'Unlisted (anyone with the link)'], ['public', 'Public']];
const ytLink = (href, text) => h('a', { href, target: '_blank', rel: 'noopener' }, text);
const YT_NOTE = 'Good to know: Google can keep every video that a brand-new app uploads private until Google has reviewed the app (a free form, it takes a while). '
  + 'WantedClip tells you after each upload when that happens, and you can then set the videos to Public in YouTube Studio (select them all, Visibility, Public). '
  + 'A new Google project can upload about 6 videos a day.';

async function openYouTube(onClose) {
  let st, lastUrl = '';
  try { st = await api('GET', '/api/youtube'); } catch (e) { toast(e.message, true); return; }
  const body = h('div');
  let timer = null;
  const stop = () => { clearInterval(timer); timer = null; };
  const m = openModal(h('div', {},
    h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'YouTube channel'), h('div', { class: 'hint' }, 'Connect your channel, then upload clips from the app with their titles, descriptions and tags.')),
      h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
    body), { onClose: () => { stop(); if (onClose) onClose(st); } });

  const act = async (fn) => { try { st = await fn(); } catch (e) { toast(e.message, true); } draw(); };
  const poll = () => {
    stop();
    timer = setInterval(async () => {
      try { st = await api('GET', '/api/youtube'); } catch (e) { return; }
      if (!st.connecting) { stop(); draw(); if (st.connected) toast('Connected to ' + ((st.channel && st.channel.title) || 'your channel') + '.'); }
    }, 1500);
  };
  const note = () => h('div', { class: 'ytnote', style: { marginTop: '14px' } }, YT_NOTE);

  function setup() {
    const file = h('input', { type: 'file', accept: '.json,application/json', style: { display: 'none' } });
    file.addEventListener('change', async () => {
      const f = file.files[0]; file.value = '';
      if (f) act(async () => api('POST', '/api/youtube/client', { json: await f.text() }));
    });
    return h('div', {},
      h('div', { class: 'label' }, 'One-time setup: a sign-in key from Google (about 10 minutes, free)'),
      h('ol', { class: 'ytsteps' },
        h('li', {}, 'Open ', ytLink('https://console.cloud.google.com/projectcreate', 'Google Cloud'), ', signed in with the Google account that owns your channel, and create a project (any name).'),
        h('li', {}, 'Open ', ytLink('https://console.cloud.google.com/apis/library/youtube.googleapis.com', 'YouTube Data API v3'), ' and press Enable.'),
        h('li', {}, 'Open the ', ytLink('https://console.cloud.google.com/apis/credentials/consent', 'consent screen (now called Google Auth Platform)'), ' with your project selected at the top. If it says "not configured yet", press Get started: app name WantedClip and your email, Audience = External, your email again, tick the box, Create.'),
        h('li', {}, 'In the left menu press Audience. Under Test users press Add users and add your own Google address (the one that owns your channel). Then press Publish app and confirm, so your login does not run out after 7 days.'),
        h('li', {}, 'In the left menu press Clients, then Create client, choose "Desktop app", press Create, then Download JSON.'),
        h('li', {}, 'Choose the downloaded file here:')),
      h('div', {}, h('button', { class: 'btn primary', onclick: () => file.click() }, icon('upload', 16), 'Choose the .json key file'), file),
      note());
  }

  function keyed() {
    return h('div', {},
      h('div', { class: 'kv' }, h('div', { class: 'k' }, h('b', {}, 'Key file saved'), h('small', {}, 'Now sign in with the Google account that owns your channel.')), h('span', { class: 'tag good' }, 'Ready')),
      st.connecting ? h('div', { class: 'ytnote', style: { margin: '12px 0' } }, h('span', { class: 'spinner', style: { width: '13px', height: '13px', borderWidth: '2px', marginRight: '8px' } }),
        'Finish signing in in the browser tab that just opened: pick your channel and tick every permission box. ',
        lastUrl ? h('span', {}, 'No tab? ', ytLink(lastUrl, 'Open Google\'s page')) : null) : null,
      st.connecting && lastUrl ? (() => {
        const box = h('input', { type: 'text', placeholder: 'http://127.0.0.1:.../?state=...&code=...', 'aria-label': 'The address Google sent you to' });
        return h('div', { class: 'field', style: { margin: '10px 0' } },
          h('label', {}, 'Signing in on your phone, or on another device than the one running the app?'),
          h('div', { class: 'hint' }, 'After you allow it, Google sends the browser to a page that says it can\'t be reached. That is expected. Copy the WHOLE address from the address bar (it starts with http://127.0.0.1) and paste it here.'),
          h('div', { class: 'linkrow' }, box, h('button', { class: 'btn small primary', onclick: async () => {
            try { st = await api('POST', '/api/youtube/finish', { url: box.value }); stop(); draw(); if (st.connected) toast('Connected to ' + ((st.channel && st.channel.title) || 'your channel') + '.'); }
            catch (e) { toast(e.message, true); }
          } }, 'Finish')));
      })() : null,
      st.error ? h('div', { class: 'err', style: { margin: '12px 0' } }, icon('alert', 20), h('div', {}, h('p', {}, st.error))) : null,
      h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px' } },
        h('button', { class: 'btn primary', disabled: st.connecting, onclick: async () => {
          try { const r = await api('POST', '/api/youtube/connect', {}); lastUrl = r.url; st = r; draw(); poll(); } catch (e) { toast(e.message, true); }
        } }, icon('link', 16), st.connecting ? 'Waiting for Google...' : 'Connect channel'),
        st.connecting ? h('button', { class: 'btn', onclick: () => { stop(); act(() => api('POST', '/api/youtube/disconnect', {})); } }, 'Cancel') : null,
        h('button', { class: 'btn ghost small', onclick: () => { if (confirm('Remove the saved key file and start the setup again?')) { stop(); act(() => api('DELETE', '/api/youtube/client')); } } }, 'Use a different key file')),
      note());
  }

  function connected() {
    const ch = st.channel || {};
    const prefs = st.prefs || {};
    const save = async (patch) => { try { st = await api('POST', '/api/youtube/prefs', patch); toast('Saved.'); } catch (e) { toast(e.message, true); } };
    const privSel = h('select', { 'aria-label': 'Who can watch' }, YT_PRIVACIES.map(([v, t]) => h('option', { value: v }, t)));
    privSel.value = prefs.privacy || 'private';
    privSel.addEventListener('change', () => save({ privacy: privSel.value }));
    const catSel = h('select', { 'aria-label': 'Category' }, Object.entries(st.categories || {}).map(([v, t]) => h('option', { value: v }, t)));
    catSel.value = prefs.category || '20';
    catSel.addEventListener('change', () => save({ category: catSel.value }));
    const row = (title, sub, right) => h('div', { class: 'kv' }, h('div', { class: 'k' }, h('b', {}, title), h('small', {}, sub)), right);
    return h('div', {},
      row(ch.title || 'Your channel', [ch.handle, 'Connected. Use the "Upload to YouTube" button inside any project.'].filter(Boolean).join(' · '), h('span', { class: 'tag good' }, 'Connected')),
      row('Who can watch by default', 'You can change it each time you upload.', privSel),
      row('Category', 'Shown on the video page.', catSel),
      h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '14px' } },
        h('button', { class: 'btn', onclick: () => { if (confirm('Disconnect this channel? Clips already uploaded stay on YouTube.')) act(() => api('POST', '/api/youtube/disconnect', {})); } }, 'Disconnect'),
        h('button', { class: 'btn ghost small', onclick: () => { if (confirm('Remove the key file and the login from this computer?')) act(() => api('DELETE', '/api/youtube/client')); } }, 'Remove key file')),
      note());
  }

  function draw() {
    if (st.connected) fill(body, connected());
    else if (st.client) fill(body, keyed());
    else fill(body, setup());
  }
  draw();
  if (st.connecting) poll();
}

/* ------------------------------------------------------------------ check my setup */
function openSelfCheck(firstUrl = '') {
  const body = h('div');
  const urlIn = h('input', { type: 'text', placeholder: 'Optional: a YouTube link to try opening (a live stream is best)', value: firstUrl, 'aria-label': 'Link to try' });
  const m = openModal(h('div', {},
    h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Check my setup'), h('div', { class: 'hint' }, 'Tries everything the app needs and tells you what to fix. It takes up to a minute.')),
      h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
    h('div', { class: 'linkrow' }, urlIn, h('button', { class: 'btn small primary', onclick: () => run() }, icon('refresh', 15), 'Check again')), body), { wide: true });
  let report = '';
  async function run() {
    fill(body, h('div', { class: 'hint', style: { margin: '18px 0' } }, h('span', { class: 'spinner', style: { width: '14px', height: '14px', borderWidth: '2px', marginRight: '8px' } }), 'Checking...'));
    try {
      const r = await api('POST', '/api/selfcheck', { url: urlIn.value.trim() });
      report = r.report;
      const bad = r.rows.filter((x) => x.state === 'bad').length, warn = r.rows.filter((x) => x.state === 'warn').length;
      fill(body,
        h('div', { class: 'ytnote', style: { margin: '12px 0', background: bad ? 'var(--bad-bg)' : warn ? 'var(--warn-bg)' : 'var(--good-bg)' } },
          bad ? `${bad} thing${bad > 1 ? 's' : ''} to fix (red). Fix the first red one, then check again.` : warn ? 'Everything essential works. A few things are worth a look (amber).' : 'Everything checks out.'),
        r.rows.map((x) => h('div', { class: 'kv' }, h('div', { class: 'k' }, h('b', {}, x.title), h('small', { style: { overflowWrap: 'anywhere' } }, x.detail), x.fix && x.state !== 'ok' ? h('small', { style: { color: 'var(--text)', marginTop: '3px' } }, 'Fix: ' + x.fix) : null),
          h('span', { class: 'tag ' + (x.state === 'ok' ? 'good' : x.state === 'bad' ? 'bad' : 'warn') }, x.state === 'ok' ? 'OK' : x.state === 'bad' ? 'Fix this' : 'Look'))),
        h('div', { class: 'hint' }, 'Tried opening: ' + r.tried),
        h('div', { style: { display: 'flex', gap: '8px', marginTop: '12px' } },
          h('button', { class: 'btn small', onclick: async () => { toast(await copyText(report) ? 'Copied. Paste it into a message.' : 'Could not copy.', false); } }, icon('copy', 14), 'Copy this report')));
    } catch (e) { fill(body, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message))); }
  }
  run();
}

/* ------------------------------------------------------------------ shared UI pieces */
const CAPTION_DEFS = [['pop', 'Pop', 'hl'], ['green', 'Green', 'hl g'], ['minimal', 'Minimal', ''], ['none', 'None', null]];
function styleChips(current, onPick) {
  const wrap = h('div', { class: 'styles' });
  const chips = {};
  CAPTION_DEFS.forEach(([key, label, cls]) => {
    chips[key] = h('button', { type: 'button', class: 'style-chip', onclick: () => { set(key); onPick(key); } },
      key === 'none' ? h('span', {}, '—') : h('span', {}, 'Hello ', cls === '' ? 'World' : h('span', { class: cls }, 'World')),
      h('small', {}, label));
    wrap.append(chips[key]);
  });
  const set = (v) => Object.entries(chips).forEach(([k, el]) => el.classList.toggle('on', k === v));
  set(current);
  return { el: wrap, set };
}
function selectField(label, options, value, onChange, hint) {
  const sel = h('select', {}, options.map(([v, t]) => h('option', { value: v }, t)));
  sel.value = value;
  sel.addEventListener('change', () => onChange(sel.value));
  return h('div', { class: 'field' }, h('label', {}, label), sel, hint ? h('div', { class: 'hint' }, hint) : null);
}
function toggle(label, checked, onChange) {
  const input = h('input', { type: 'checkbox' });
  input.checked = !!checked;
  input.addEventListener('change', () => onChange(input.checked));
  return h('label', { class: 'toggle' }, input, h('span', { class: 'sw' }), label);
}
const REFRAMES = [['facecam', 'Game on top, face below'], ['facecam_up', 'Face on top, game below'], ['player', 'Zoom on the player'], ['action', 'Follow the action'], ['face', 'Follow the face'], ['auto', 'Auto (the app chooses)'], ['center', 'Middle of the picture'], ['letterbox', 'Whole screen, black bars'], ['fit', 'Whole screen, blurred sides'], ['squash', 'Squeezed tall']];
const REFRAME_HELP = {
  facecam: 'The gameplay big on top and the streamer\'s webcam in its own panel under it. Best for streams.',
  facecam_up: 'The streamer\'s webcam on top and the gameplay under it.',
  player: 'A close crop that stays near the middle of the screen, where the character is in most third-person games.',
  action: 'A crop that follows whatever moves most on screen.',
  face: 'A crop that follows the speaker\'s face. For people talking to the camera.',
  auto: 'Follows the face when there is one, otherwise the whole screen with blurred sides.',
  center: 'Just the middle of the picture, never moving.',
  letterbox: 'The whole picture, small, in the middle of the tall frame with black above and below.',
  fit: 'The whole picture in the middle with a blurred copy of it filling the rest.',
  squash: 'The whole picture stretched to fill the tall frame. Looks squeezed from the sides.'
};
/* a short list of choices as one row of buttons; `sel` is the (unseen) <select> that holds the value and does the saving */
function chipPick(label, sel, options) {
  const row = h('div', { class: 'chips', role: 'group', 'aria-label': label });
  for (const [v, t] of options) row.append(h('button', { type: 'button', class: 'chip-b', 'data-v': v, onclick: () => { sel.value = v; sel.dispatchEvent(new Event('change')); } }, t));
  const paint = () => { for (const b of row.children) { const on = b.dataset.v === sel.value; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); } };
  sel.addEventListener('change', paint);
  paint();
  return { el: h('div', { class: 'cfield' }, h('span', { class: 'clabel' }, label), row), paint };
}
/* one switch for the two webcam layouts: the streamer on top (gameplay below) or the gameplay on top (streamer below) */
function faceSwitch(get, onPick) {
  const mk = (value, title, sub) => h('button', { type: 'button', class: 'fs-b', 'data-v': value, onclick: () => onPick(value) },
    h('span', { class: 'fs-pic ' + value }, h('i'), h('i')), h('span', { class: 'fs-t' }, h('b', {}, title), h('small', {}, sub)));
  const el = h('div', { class: 'faceswitch', role: 'group', 'aria-label': 'Which goes on top' }, mk('facecam_up', 'Streamer on top', 'Gameplay below'), mk('facecam', 'Gameplay on top', 'Streamer below'));
  const update = () => el.querySelectorAll('.fs-b').forEach((b) => { const on = b.dataset.v === get(); b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  update();
  return { el, update };
}
const BACKDROPS = [['black', 'Black'], ['blur', 'Blurred picture']];
const GRADES = [['off', 'Original colours'], ['vivid', 'Vivid'], ['punchy', 'Punchy (contrast and sharper)'], ['cinematic', 'Cinematic'], ['warm', 'Warm'], ['cool', 'Cool'], ['vintage', 'Vintage'], ['bw', 'Black and white']];
const TITLE_MODES = [['video', 'The video\'s name, all clip (like "GTA VI Trailer 1")'], ['hook', 'A hook line, first 3 seconds']];
const HOOK_DEFAULTS = { clean: ['#FFFFFF', '#000000'], gold: ['#FFD400', '#000000'], news: ['#FFFFFF', '#D7141A'], soft: ['#FFFFFF', '#000000'], box: ['#000000', '#FFFFFF'] };   // [words, outline or box] of each title style
const HOOK_STYLE_LIST = [['clean', 'Clean: no background'], ['gold', 'Gold: no background'], ['news', 'Breaking news: red box'], ['soft', 'Soft: see-through dark box'], ['box', 'Box: white box, black words']];
const SOUNDS = [['keep', 'Keep the video\'s sound'], ['low', 'Turn it down (30%)'], ['off', 'Remove it (use my own music)']];
const ENDINGS = [['off', 'Just stop'], ['loop', 'Loop back to the start']];
const endingOf = (v) => ({ card: 'off', both: 'loop' }[v] || v || 'loop');
const FADES = [['off', 'Off'], ['on', 'Fade in and out']];
const ZOOMS = [['off', 'Off'], ['subtle', 'Slow push-in'], ['dynamic', 'Punch in on sentences']];
const SORTS = [['found', 'Order found'], ['score', 'Best score first'], ['time', 'Order in the video']];
const TIGHTENS = [['off', 'Off'], ['natural', 'Cut ums and long pauses'], ['tight', 'Tighter (cut more pauses)']];
const AUTO_MUSICS = [['auto', 'Automatic (the app picks)'], ['hype', 'Hype'], ['dark', 'Dark'], ['chill', 'Chill'], ['off', 'None']];
const MUSIC_VOLUMES = [[10, 'Very quiet'], [20, 'Quiet'], [30, 'Medium'], [45, 'Loud']];
const MUSIC_DUCKS = [['strong', 'Lower a lot while someone talks'], ['gentle', 'Lower a little while someone talks'], ['off', "Don't lower it - keep playing"]];
const POST_PLATFORMS = [['tiktok', 'TikTok'], ['instagram', 'Instagram Reels'], ['shorts', 'YouTube Shorts']];
const RESES = [['1080', 'Full HD (sharper)'], ['720', 'Faster (HD 720)']];
const FORMATS = [['vertical', 'Tall 9:16 (Shorts, TikTok, Reels)'], ['square', 'Square 1:1'], ['portrait', 'Tall 4:5 (Instagram)'], ['wide', 'Wide 16:9 (normal video)']];
const parseLinks = (text) => [...new Set((text || '').match(/https?:\/\/[^\s]+/gi) || [])];

function uploadFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
    x.setRequestHeader('X-Token', TOKEN);
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    x.onload = () => {
      let d = {};
      try { d = JSON.parse(x.responseText); } catch (e) { /* ignore */ }
      x.status < 300 ? resolve(d) : reject(new Error(d.error || 'Upload failed'));
    };
    x.onerror = () => reject(new Error('Upload failed. Is the app still running?'));
    x.send(file);
  });
}

/* ------------------------------------------------------------------ home */
function homeView() {
  const state = { picked: null, url: '', opts: null, showOpts: false, uploading: null, campaign: '' };      // the campaign is chosen per project here and is not remembered for the next one
  const root = h('div', { class: 'page' });
  const createSlot = h('div', { class: 'create' });
  const projSlot = h('div');
  root.append(
    h('div', { class: 'hero' }, h('h1', {}, 'Turn long videos into ', h('span', {}, 'viral clips')),
      h('p', {}, isPublic() ? 'Drop in a video and get short, captioned clips ready to post.' : 'Free and private. Everything runs on your own computer.')),
    createSlot, projSlot);
  let timer = null, dead = false;
  const fileInput = h('input', { type: 'file', accept: '.mp4,.mov,.mkv,.avi,.webm,.m4v', hidden: true });
  root.append(fileInput);  // must be in the page for some browsers to open it

  async function pickFile(file) {
    if (!file) return;
    state.uploading = 0; render();
    try {
      const d = await uploadFile(file, (f) => { state.uploading = f; paintUpload(); });
      state.picked = { path: d.path, name: file.name };
    } catch (e) { toast(e.message, true); }
    state.uploading = null; render();
  }
  fileInput.addEventListener('change', () => { pickFile(fileInput.files[0]); fileInput.value = ''; });

  async function browse() {
    if (isPublic()) { fileInput.click(); return; }  // on the website the browser's own picker uploads the file
    try {
      const d = await api('POST', '/api/browse');
      if (d.path) { state.picked = { path: d.path, name: d.path.split(/[\\/]/).pop() }; render(); }
    } catch (e) {
      if (/picker/i.test(e.message)) fileInput.click(); else toast(e.message, true);
    }
  }

  async function go() {
    if (state.picked) {
      try {
        const p = await api('POST', '/api/projects', { options: { ...state.opts, campaign: state.campaign || '' }, path: state.picked.path, title: stem(state.picked.name) });
        location.hash = '#/p/' + p.id;
      } catch (e) { toast(e.message, true); }
      return;
    }
    const links = parseLinks(state.url);
    let first = null, made = 0;
    for (const url of links) {  // each link becomes its own project; they run one after another
      try { const p = await api('POST', '/api/projects', { options: { ...state.opts, campaign: state.campaign || '' }, url }); first = first || p; made++; }
      catch (e) { toast(`${url}: ${e.message}`, true); }
    }
    if (!made) return;
    if (made === 1) { location.hash = '#/p/' + first.id; return; }
    toast(`Queued ${made} videos. They run one after another, and you can leave this page.`);
    state.url = ''; render(); refreshProjects();
  }

  // every choice on the start screen is remembered at once, so it never springs back to a default when you look at another tab
  let saveTimer = null;
  const saveOpts = () => { clearTimeout(saveTimer); saveTimer = setTimeout(() => { api('POST', '/api/settings', { options: state.opts }).catch(() => {}); }, 300); };

  let upBar = null;
  function paintUpload() { if (upBar) upBar.style.width = Math.round((state.uploading || 0) * 100) + '%'; }

  function render() {
    if (dead || !state.opts) return;
    const o = state.opts;
    let top;
    if (state.uploading !== null) {
      upBar = h('i');
      top = h('div', { class: 'drop' }, h('div', { class: 'big-ic' }, icon('upload', 26)),
        h('h3', {}, 'Loading your video...'), h('div', { class: 'progress-up' }, upBar));
      paintUpload();
    } else if (state.picked) {
      top = h('div', { class: 'picked' }, icon('check', 22), h('span', { class: 'name' }, state.picked.name),
        h('button', { class: 'btn small ghost', onclick: () => { state.picked = null; render(); } }, 'Change'));
    } else {
      const drop = h('div', { class: 'drop' },
        h('div', { class: 'big-ic' }, icon('film', 26)),
        h('h3', {}, 'Drop a video here'),
        h('p', {}, 'MP4, MOV, MKV and more. Long videos are fine.'),
        h('div', { class: 'row' }, h('button', { class: 'btn primary', onclick: browse }, icon('upload', 17), 'Choose a video')));
      ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
      ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
      drop.addEventListener('drop', (e) => pickFile(e.dataTransfer.files[0]));
      top = drop;
    }

    const urlIn = h('textarea', { class: 'multi', rows: 1, placeholder: 'Paste a YouTube or video link. Paste several, one per line, to queue them all.' });
    urlIn.value = state.url;
    urlIn.addEventListener('input', () => {
      state.url = urlIn.value; urlIn.style.height = 'auto'; urlIn.style.height = Math.min(urlIn.scrollHeight, 170) + 'px'; syncGo();
    });
    urlIn.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (!goBtn.disabled) go(); } });
    const goLabel = document.createTextNode('Get clips');
    const goBtn = h('button', { class: 'btn primary big', onclick: go }, goLabel);
    const syncGo = () => {
      const n = parseLinks(state.url).length;
      goBtn.disabled = !(state.picked || n);
      goLabel.textContent = !state.picked && n > 1 ? `Get clips for ${n} videos` : 'Get clips';
    };

    const styles = styleChips(o.caption_style, (v) => { o.caption_style = v; });
    const optsGrid = h('div', { class: 'opts' },
      h('div', { class: 'field' }, h('label', {}, 'How many clips'),
        (() => { const n = h('input', { type: 'number', min: 1, max: 20, value: o.n }); n.addEventListener('change', () => { o.n = Math.max(1, Math.min(20, +n.value || 5)); n.value = o.n; }); return n; })()),
      selectField('Clip length', [['short', 'Under 30 seconds'], ['medium', 'Up to 60 seconds'], ['long', '60 to 90 seconds'], ['extra', 'Up to 3 minutes']], o.length, (v) => { o.length = v; }),
      isPublic()
        ? selectField('Who picks the best moments', [['groq', 'Smart: online AI (Groq)'], ['none', 'Basic: no AI']], o.llm === 'groq' ? 'groq' : 'none', (v) => { o.llm = v; },
          'Smart needs a Groq key (set it in Settings). Basic needs nothing.')
        : selectField('Who picks the best moments', [['auto', 'Smart: local AI'], ['groq', 'Smart: online AI (Groq)'], ['none', 'Basic: no AI']], o.llm, (v) => { o.llm = v; },
          'Smart = Ollama on this computer (or a free Groq key). Basic needs nothing installed.'),
      h('div', { class: 'field wide' }, h('label', {}, 'What should we look for? (optional)'),
        (() => { const f = h('input', { type: 'text', maxlength: 200, placeholder: 'e.g. funny moments, money advice, the story about...', value: o.find || '' }); f.addEventListener('input', () => { o.find = f.value; }); return f; })(),
        h('div', { class: 'hint' }, 'Only used when a Smart option is on.')),
      h('div', { class: 'field wide' }, h('label', {}, 'Caption style'), styles.el),
      selectField('Pick moments by', [['auto', 'Automatic (by action if there is little talking)'], ['text', 'What is said'], ['action', 'Action: fast cuts and loud sound']], o.pick || 'auto', (v) => { o.pick = v; }, 'Trailers and gameplay work best with action.'),
      (() => { const f = selectField('Framing', REFRAMES, o.reframe, (v) => { o.reframe = v; }); f.append(galleryLink(() => o.reframe, (v) => { o.reframe = v; f.querySelector('select').value = v; })); return f; })(),
      selectField('Whole-screen background', BACKDROPS, o.backdrop || 'black', (v) => { o.backdrop = v; }, 'Behind the picture when Framing is "Whole screen on black".'),
      selectField('Format', FORMATS, o.format || 'vertical', (v) => { o.format = v; }),
      selectField('Tighten', TIGHTENS, o.tighten || 'off', (v) => { o.tighten = v; }, 'Cut "um"s and long pauses so clips move faster.'),
      selectField('Zoom', ZOOMS, o.zoom || 'off', (v) => { o.zoom = v; }, 'A slow push-in, or a punch-in that changes with each sentence.'),
      selectField('Colour look', GRADES, o.grade || 'off', (v) => { o.grade = v; }, 'Changes the colours of the whole clip.'),
      selectField('Title on screen', TITLE_MODES, o.title_mode || 'video', (v) => { o.title_mode = v; }, 'What is written at the top of the clip. The video\'s name is taken from the video\'s title and stays for the whole clip.'),
      selectField('Music when the sound is removed', AUTO_MUSICS, o.auto_music || 'auto', (v) => { o.auto_music = v; }, 'With "Original sound: Remove it" and no song chosen, the app adds one of its own tracks (made inside the app, so nothing is copyrighted). Automatic picks the mood from how strong the clip is.'),
      selectField('Original sound', SOUNDS, o.sound || 'keep', (v) => { o.sound = v; }, 'Remove it so no licensed music from the video stays in your clip. The app then adds its own music by itself (or your song, if you chose one).'),
      selectField('Ending', ENDINGS, endingOf(o.ending), (v) => { o.ending = v; }, 'Loop: the last moment blends back into the first, so a Short loops without a jump.'),
      selectField('Fade', FADES, o.fade || 'off', (v) => { o.fade = v; }, 'Fades in from black at the start and out at the end, picture and sound.'),
      (state.looks || []).length ? selectField('Start from a saved look', [['', 'None (use the settings here)'], ...state.looks.map((n) => [n, n])], o.look || '', (v) => { o.look = v; }, 'Your captions, logo, progress bar and audio settings.') : null,
      selectField('Export quality', RESES, o.res, (v) => { o.res = v; }),
      selectField('Speech recognition', [['tiny', 'Fastest (less accurate)'], ['base', 'Fast (good for laptops)'], ['small', 'Balanced'], ['medium', 'Best accuracy (slow)']], o.whisper, (v) => { o.whisper = v; }),
      h('div', { class: 'field wide' }, h('label', {}, 'Names and words to expect'),
        (() => { const i = h('input', { type: 'text', maxlength: 300, value: o.vocabulary || '', placeholder: 'e.g. Lucia, Jason, Vice City, Leonida, Rockstar, GTA VI', 'aria-label': 'Names and words to expect' }); i.addEventListener('input', () => { o.vocabulary = i.value; }); return i; })(),
        h('div', { class: 'hint' }, 'Names and unusual words the video says, so the captions spell them right. Separate with commas. Remembered for next time.')),
      h('div', { class: 'field wide' }, h('label', {}, 'Tags to always add (YouTube)'),
        (() => { const i = h('input', { type: 'text', maxlength: 200, value: o.base_tags || '', placeholder: 'e.g. gta 6, gta vi, rockstar games', 'aria-label': 'Tags to always add' }); i.addEventListener('input', () => { o.base_tags = i.value; }); return i; })(),
        h('div', { class: 'hint' }, 'Added to every YouTube Shorts post, with "shorts" and tags made for each clip (about 12 in all).')),
      selectField('Captions', [['1', 'In English (translated)'], ['0', 'In the language spoken']], o.translate === false ? '0' : '1', (v) => { o.translate = v === '1'; }),
      selectField('Spoken language', [['', 'Auto-detect'], ['en', 'English'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German'], ['pt', 'Portuguese'], ['it', 'Italian'], ['nl', 'Dutch'], ['pl', 'Polish'], ['ru', 'Russian'], ['tr', 'Turkish'], ['ar', 'Arabic'], ['hi', 'Hindi'], ['ja', 'Japanese'], ['ko', 'Korean'], ['zh', 'Chinese']], o.language, (v) => { o.language = v; }),
      h('div', { class: 'field wide', style: { display: 'flex', gap: '28px', flexWrap: 'wrap' } },
        toggle('Show a hook title at the start', o.hook, (v) => { o.hook = v; }),
        toggle('Export clips automatically', o.auto_render, (v) => { o.auto_render = v; }),
        toggle('Even out the volume', o.normalize, (v) => { o.normalize = v; })));
    ['change', 'input', 'click'].forEach((ev) => optsGrid.addEventListener(ev, saveOpts));
    optsGrid.style.display = state.showOpts ? '' : 'none';
    const optsToggle = h('button', { class: 'opts-toggle', type: 'button', onclick: () => {
      state.showOpts = !state.showOpts; optsGrid.style.display = state.showOpts ? '' : 'none';
      chev.style.transform = state.showOpts ? 'rotate(90deg)' : '';
    } });
    const chev = icon('chevron', 16); chev.style.transition = 'transform .15s'; chev.style.transform = state.showOpts ? 'rotate(90deg)' : '';
    optsToggle.append(chev, 'Options');

    if (state.campaign && !CAMPS.list.some((c) => c.id === state.campaign)) state.campaign = '';                      // a campaign that was deleted meanwhile
    const campRow = isPublic() || !CAMPS.list.length ? null : h('div', { class: 'field', style: { marginTop: '16px', maxWidth: '420px' } },
      selectField('Campaign (optional)', campOptions([['', 'No campaign']]), state.campaign, (v) => { state.campaign = v; }, 'Every clip of this project gets the campaign\'s banner and its posting rules. You can still change a single clip later.'));
    createSlot.replaceChildren(h('div', { class: 'card' },
      top,
      state.picked || state.uploading !== null ? null : [h('div', { class: 'or' }, 'or paste a link'), h('div', { class: 'linkrow' }, urlIn)],
      campRow, optsToggle, optsGrid, h('div', { class: 'go' }, goBtn)));
    syncGo();
  }

  const statusLine = (p) => {
    if (p.status === 'ready') return `${p.clips} clips · ${p.exported} exported · ${fmtDur(p.duration)}`;
    if (p.status === 'error') return 'Something went wrong. Open to see why.';
    if (p.status === 'cancelled') return 'Cancelled';
    return `${STAGES[p.stage] || 'Working'}... ${Math.round((p.progress || 0) * 100)}%`;
  };
  async function refreshProjects() {
    let list;
    try { list = await api('GET', '/api/projects'); } catch (e) { return; }
    if (dead) return;
    const streams = new Map();                                                         // the recordings and parts of one stream are one card, not many
    for (const p of list) if (p.stream) { const k = p.streamer.toLowerCase(); if (!streams.has(k)) streams.set(k, []); streams.get(k).push(p); }
    const streamCards = [...streams.values()].map((g) => {
      const newest = g.slice().sort((a, b) => b.created - a.created)[0];
      const clips = g.reduce((n, p) => n + p.clips, 0), done = g.reduce((n, p) => n + p.exported, 0), busy = g.some((p) => ['queued', 'analyzing', 'rendering'].includes(p.status));
      const thumb = newest.thumb_start != null ? h('img', { src: mediaUrl(`/media/${newest.id}/thumb`, { s: newest.thumb_start }), alt: '', loading: 'lazy', onerror: (e) => e.target.remove() }) : null;
      const el = h('a', { class: 'pcard', href: '#/clips?s=' + encodeURIComponent(newest.streamer) },
        h('div', { class: 'pthumb' }, icon('film', 34), thumb, h('span', { class: 'badge-best' }, 'Stream')),
        h('div', { class: 'pbody' }, h('div', { class: 'ptitle-s' }, newest.streamer),
          h('div', { class: 'pmeta' }, busy ? h('span', { class: 'spinner', style: { width: '13px', height: '13px', borderWidth: '2px' } }) : h('span', { class: 'dot good' }), `${clips} clip${clips === 1 ? '' : 's'} · ${done} exported` + (g.length > 1 ? ` · ${g.length} recordings` : ''))),
        h('button', { class: 'btn icon small pdel', title: 'Delete this stream and all its clips', onclick: async (e) => {
          e.preventDefault(); e.stopPropagation();
          if (!confirm(`Delete "${newest.streamer}" with ${clips} clip${clips === 1 ? '' : 's'}${g.length > 1 ? ' from ' + g.length + ' recordings' : ''}?`)) return;
          try { for (const p of g) await api('DELETE', '/api/projects/' + p.id); refreshProjects(); } catch (err) { toast(err.message, true); }
        } }, icon('trash', 16)));
      return { el, created: newest.created || 0 };
    });
    const cards = list.filter((p) => !p.stream).map((p) => {
      const thumb = p.thumb_start != null ? h('img', { src: mediaUrl(`/media/${p.id}/thumb`, { s: p.thumb_start }), alt: '', loading: 'lazy', onerror: (e) => e.target.remove() }) : null;
      const active = ['queued', 'analyzing', 'rendering'].includes(p.status);
      const el = h('a', { class: 'pcard', href: '#/p/' + p.id },
        h('div', { class: 'pthumb' }, icon('film', 34), thumb, p.best != null ? h('span', { class: 'badge-best' }, '★ ' + Math.round(p.best)) : null),
        h('div', { class: 'pbody' },
          h('div', { class: 'ptitle-s' }, p.title),
          h('div', { class: 'pmeta' }, active ? h('span', { class: 'spinner', style: { width: '13px', height: '13px', borderWidth: '2px' } }) : h('span', { class: 'dot ' + (p.status === 'ready' ? 'good' : p.status === 'error' ? 'bad' : 'warn') }), statusLine(p)),
          active ? h('div', { class: 'pbar' }, h('i', { style: { width: Math.round((p.progress || 0) * 100) + '%' } })) : null),
        h('button', { class: 'btn icon small pdel', title: 'Delete project', onclick: async (e) => {
          e.preventDefault(); e.stopPropagation();
          if (!confirm(`Delete "${p.title}" and its clips?`)) return;
          try { await api('DELETE', '/api/projects/' + p.id); refreshProjects(); } catch (err) { toast(err.message, true); }
        } }, icon('trash', 16)));
      return { el, created: p.created || 0 };
    });
    const everything = [...streamCards, ...cards].sort((a, b) => b.created - a.created).map((x) => x.el);       // the newest at the top, whether it is a stream or a video you added
    projSlot.replaceChildren(
      h('div', { class: 'section-title' }, h('h2', {}, 'Your projects')),
      everything.length ? h('div', { class: 'projects' }, everything) : h('div', { class: 'empty' }, 'Nothing here yet. Add your first video above.'));
  }

  const onVisible = () => { if (!document.hidden) refreshProjects(); };

  return {
    root,
    async start() {
      try { state.opts = { ...(await api('GET', '/api/settings')), find: '', look: '' }; } catch (e) { toast(e.message, true); return; }
      try { state.looks = (await api('GET', '/api/brand')).looks || []; } catch (e) { state.looks = []; }
      await loadCampaigns().catch(() => {});                                                              // so the Campaign choice under the link box has its list
      render(); refreshProjects();
      timer = setInterval(refreshProjects, 2000);
      document.addEventListener('visibilitychange', onVisible);
    },
    destroy() { dead = true; clearInterval(timer); document.removeEventListener('visibilitychange', onVisible); },
  };
}

/* ------------------------------------------------------------------ project page */
function projectView(pid) {
  let p = null, dead = false, timer = null, busyFetch = false;
  const cards = [];
  const ytJobs = new Map();                        // clip uid -> the state of its YouTube upload
  let ytWatch = null;
  const root = h('div', { class: 'page' });
  const head = h('div', { class: 'phead' });
  const meta = h('p', { class: 'pmeta2' });
  const statusSlot = h('div');
  const toolSlot = h('div');
  const grid = h('div', { class: 'clips' });
  root.append(head, meta, statusSlot, toolSlot, grid);

  const chips = { caption: null };
  const selected = new Set();                      // ids (uid) of the clips ticked for "Export selected"
  let sortMode = 'found';
  try { sortMode = localStorage.getItem('foc_sort') || 'found'; } catch (err) { /* storage may be blocked */ }
  if (!SORTS.some(([k]) => k === sortMode)) sortMode = 'found';
  const exportTargets = () => (selected.size ? p.clips.map((c, i) => (selected.has(c.uid) ? i : -1)).filter((i) => i >= 0) : null);
  function applySort() {
    const idxs = p.clips.map((_, i) => i);
    const key = { found: (i) => i, score: (i) => -((p.clips[i].scorer === 'manual') ? -1 : p.clips[i].score), time: (i) => p.clips[i].start }[sortMode];
    idxs.sort((a, b) => key(a) - key(b) || a - b);
    idxs.forEach((ci, pos) => { if (cards[ci]) cards[ci].root.style.order = pos; });
  }
  let customTag = null;
  let titleStyleSel = null;
  let toolKey = '';

  // audio: even out the volume, background music (a library of songs shared by all projects; each project plays one of them)
  let brand = { music: null, songs: [] };
  const audio = {};
  let songPlayer = null;
  const songList = () => brand.songs || [];
  const songNow = () => songList().find((x) => x.id === p.export.music_track) || songList().find((x) => x.default) || songList()[0] || null;
  function stopSong() {
    if (songPlayer) { songPlayer.pause(); songPlayer = null; }
    if (audio.play) { audio.play.replaceChildren(icon('play', 14)); audio.play.title = 'Play a preview of this song'; }
  }
  function playSong() {
    const cur = songNow();
    if (songPlayer || !cur) { stopSong(); return; }
    const a = new Audio(mediaUrl('/media/music/' + cur.id));
    songPlayer = a;
    a.addEventListener('ended', () => { if (songPlayer === a) stopSong(); });
    a.play().then(() => { if (songPlayer === a) { audio.play.replaceChildren(icon('pause', 14)); audio.play.title = 'Stop the preview'; } })
      .catch(() => { if (songPlayer === a) stopSong(); toast('Could not play it here.', true); });
  }
  function syncAudio() {
    if (!audio.norm) return;
    const e = p.export, list = songList(), cur = songNow();
    audio.norm.checked = !!e.normalize;
    audio.music.checked = !!e.music && !!cur;
    audio.music.disabled = !cur;
    audio.vol.value = String([10, 20, 30, 45].reduce((best, v) => (Math.abs(v - (e.music_volume || 20)) < Math.abs(best - (e.music_volume || 20)) ? v : best), 20));
    audio.vol.disabled = !cur;
    const on = !!e.music && !!cur;
    if (audio.auto) { audio.auto.value = e.auto_music || 'auto'; audio.auto.style.display = e.sound === 'off' && !on ? '' : 'none'; }   // only used when the video's own sound is removed and no song plays
    const opt = (x) => h('option', { value: x.id }, `${x.builtin ? `${x.name} (${x.about.toLowerCase()})` : songName(x.name)} - ${fmtDur(x.duration)}${x.default ? ' - default' : ''}`);
    const mine = list.filter((x) => !x.builtin), built = list.filter((x) => x.builtin);
    audio.song.replaceChildren(...(mine.length ? [h('optgroup', { label: 'My songs' }, mine.map(opt)), h('optgroup', { label: 'Built-in' }, built.map(opt))] : built.map(opt)));
    if (cur) audio.song.value = cur.id;
    for (const el of [audio.song, audio.play, audio.vol, audio.duck]) el.style.display = on ? '' : 'none';
    audio.remove.style.display = on && !cur.builtin ? '' : 'none';
    audio.def.style.display = on && !cur.default ? '' : 'none';
    audio.none.style.display = cur ? 'none' : '';
    if (audio.duck) audio.duck.value = e.music_duck || 'strong';
  }
  async function loadBrand() { try { brand = await api('GET', '/api/brand'); syncAudio(); paintCards(); } catch (err) { /* the toolbar still works without it */ } }

  let writing = false;
  async function writeText(indexes) {
    if (writing) return;
    writing = true;
    toast('Writing titles and hooks...');
    try {
      p = await api('POST', `/api/projects/${pid}/write-text`, indexes ? { indexes } : {});
      paint();
      toast('Done. Export the clips again to put the new hook text on the videos.');
    } catch (e) { toast(e.message, true); }
    writing = false;
  }

  let writingPosts = false;
  async function writePosts(indexes, platform) {
    if (writingPosts) return false;
    writingPosts = true;
    toast('Writing post text...');
    try {
      const r = await api('POST', `/api/projects/${pid}/post-text`, { platform, ...(indexes ? { indexes } : {}) });
      const used = r._used_ai, err = r._ai_error;
      delete r._used_ai; delete r._ai_error;
      p = r; paint();
      toast(used ? 'Post text written. Edit it, then copy it into your app.'
        : 'Basic post text written from the clip words. Add a Groq key in Settings for better ones.' + (err && !/Groq key/.test(err) ? ' (' + err + ')' : ''));
      writingPosts = false;
      return true;
    } catch (e) { toast(e.message, true); }
    writingPosts = false;
    return false;
  }

  function postAllDialog() {
    const sel = h('select', { 'aria-label': 'Platform' }, POST_PLATFORMS.map(([v, t]) => h('option', { value: v }, t)));
    sel.value = 'shorts';
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Post text for every clip'), h('div', { class: 'hint' }, 'A short description and hashtags for each clip, ready to copy into the app you post to. You can edit each one under the clip afterwards.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'opts' }, h('div', { class: 'field' }, h('label', {}, 'Where will you post?'), sel)),
      h('div', { class: 'go' }, h('button', { class: 'btn primary', id: 'post-all-go', onclick: async () => {
        if (await writePosts(null, sel.value)) { m.close(); document.querySelectorAll('details.post').forEach((d) => { d.open = true; }); }
      } }, icon('sparkle', 16), 'Write for all clips'))));
  }

  /* ---- upload to YouTube */
  const ytActive = (j) => !!j && (j.state === 'queued' || j.state === 'uploading');
  const ytPct = (j) => (j.total ? Math.round((100 * j.sent) / j.total) : 0);
  const ytState = (uid) => { const j = ytJobs.get(uid); return j ? j.state + Math.floor(ytPct(j) / 10) : ''; };
  const ytWhen = (y) => (y.restricted ? 'kept private by YouTube' : y.publish_at ? 'goes public ' + new Date(y.publish_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : y.privacy);

  function watchUploads() {
    if (ytWatch) return;
    ytWatch = setInterval(async () => {
      let st;
      try { st = await api('GET', '/api/youtube'); } catch (e) { return; }
      const mine = st.uploads.filter((u) => u.pid === pid);
      ytJobs.clear(); mine.forEach((u) => ytJobs.set(u.uid, u));
      if (mine.some(ytActive)) { cards.forEach((c) => c.update()); return; }
      clearInterval(ytWatch); ytWatch = null;
      try { p = await api('GET', '/api/projects/' + pid); paint(); } catch (e) { /* the page refreshes on the next change */ }
      const done = mine.filter((u) => u.state === 'done'), failed = mine.filter((u) => u.state === 'error');
      if (done.length) toast(`${done.length} clip${done.length > 1 ? 's' : ''} uploaded to YouTube.` + (done.some((u) => u.restricted) ? ' YouTube kept them private: see the note on each clip.' : ''), false);
      if (failed.length) toast(failed[0].error, true);
    }, 1200);
  }

  async function youtubeDialog(only, retry = true) {
    let plan;
    try { plan = await api('GET', `/api/projects/${pid}/youtube`); } catch (e) { toast(e.message, true); return; }
    if (!plan.connected) {
      if (retry) openYouTube((st) => { if (st && st.connected) youtubeDialog(only, false); });
      return;
    }
    const clips = plan.clips.filter((c) => !only || only.includes(c.idx));
    const picks = new Map();
    let poller = null;
    const priv = h('select', { 'aria-label': 'Who can watch' }, [...YT_PRIVACIES, ['schedule', 'Schedule (private until the time you choose)']].map(([v, t]) => h('option', { value: v }, t)));
    priv.value = plan.prefs.privacy;
    const cat = h('select', { 'aria-label': 'Category' }, Object.entries(plan.categories).map(([v, t]) => h('option', { value: v }, t)));
    cat.value = plan.prefs.category;
    const tomorrow = new Date(Date.now() + 86400000); tomorrow.setHours(18, 0, 0, 0);
    const pad = (n) => String(n).padStart(2, '0');
    const when = h('input', { type: 'datetime-local', 'aria-label': 'First publish time', value: `${tomorrow.getFullYear()}-${pad(tomorrow.getMonth() + 1)}-${pad(tomorrow.getDate())}T18:00` });
    const gap = h('input', { type: 'number', min: 1, max: 72, value: 6, 'aria-label': 'Hours between clips', style: { width: '80px' } });
    const sched = h('div', { class: 'opts', style: { display: 'none' } },
      h('div', { class: 'field' }, h('label', {}, 'First one goes public at'), when),
      h('div', { class: 'field' }, h('label', {}, 'Then one more every (hours)'), gap));
    const quota = h('div', { class: 'hint warn', style: { display: 'none' } }, 'A new Google project can upload about 6 videos a day. The rest would fail, so upload 6 now and the others tomorrow.');
    const go = h('button', { class: 'btn primary' });
    const stopBtn = h('button', { class: 'btn', style: { display: 'none' }, onclick: async () => { try { await api('POST', '/api/youtube/cancel', { pid }); } catch (e) { toast(e.message, true); } } }, 'Cancel uploads');

    const rows = clips.map((c) => {
      const box = h('input', { type: 'checkbox', 'aria-label': `Upload clip ${c.idx + 1}` });
      box.checked = c.ready && !c.youtube;
      box.disabled = !c.ready;
      box.addEventListener('change', sync);
      picks.set(c.idx, box);
      const stat = h('div', { class: 'hint', style: { margin: '4px 0 0' } });
      const bar = h('div', { class: 'ytbar', style: { display: 'none' } }, h('i'));
      const el = h('div', { class: 'ytrow' }, box,
        h('div', { class: 'yt-main' },
          h('div', { class: 'yt-title' }, `#${c.idx + 1}  ${c.title}`),
          h('div', { class: 'hint', style: { margin: '2px 0 0' } }, `${Math.round(c.seconds)} s` + (c.basic ? ' · basic text (write better text with the AI first if you like)' : '') + (c.stale ? ' · edited since it was exported' : '')),
          stat, bar,
          h('details', {}, h('summary', {}, 'What will be sent'),
            h('pre', {}, c.description + (c.tags.length ? '\n\nTags: ' + c.tags.join(', ') : '')))));
      const show = (job) => {
        const y = c.youtube;
        let text = '', cls = '', pct = null;
        if (!c.ready) { text = 'Export this clip first.'; cls = 'warn'; }
        else if (job && job.state === 'queued') text = 'Waiting in line...';
        else if (job && job.state === 'uploading') { text = `Uploading ${ytPct(job)}%`; pct = ytPct(job); }
        else if (job && job.state === 'error') { text = job.error; cls = 'bad'; }
        else if (job && job.state === 'done') { text = 'Uploaded (' + ytWhen(job) + ').'; cls = job.restricted ? 'warn' : 'good'; }
        else if (y) { text = 'Already on YouTube (' + ytWhen(y) + ').'; cls = 'good'; }
        stat.textContent = text;
        stat.style.color = cls === 'bad' ? 'var(--bad)' : cls === 'good' ? 'var(--good)' : cls === 'warn' ? 'var(--warn)' : '';
        bar.style.display = pct == null ? 'none' : '';
        if (pct != null) bar.firstChild.style.width = pct + '%';
        el.classList.toggle('off', !c.ready);
      };
      show(plan.uploads.find((u) => u.pid === pid && u.uid === c.uid));
      return { c, el, show };
    });

    function sync() {
      const n = [...picks.values()].filter((b) => b.checked).length;
      sched.style.display = priv.value === 'schedule' ? '' : 'none';
      quota.style.display = n > 6 ? '' : 'none';
      const busy = plan.uploads.some((u) => u.pid === pid && ytActive(u));
      go.replaceChildren(icon('upload', 16), n ? `Upload ${n} clip${n > 1 ? 's' : ''}` : 'Upload');
      go.disabled = !n;
      stopBtn.style.display = busy ? '' : 'none';
    }
    priv.addEventListener('change', sync);

    go.addEventListener('click', async () => {
      const idxs = clips.filter((c) => picks.get(c.idx).checked).map((c) => c.idx);
      if (!idxs.length) return;
      const scheduled = priv.value === 'schedule';
      let items = idxs.map((idx) => ({ idx }));
      if (scheduled) {
        const start = new Date(when.value).getTime(), every = Math.max(1, Math.min(72, Number(gap.value) || 6));
        if (!isFinite(start) || start < Date.now() + 120000) { toast('Pick a first publish time in the future.', true); return; }
        items = idxs.map((idx, i) => ({ idx, publish_at: new Date(start + i * every * 3600000).toISOString() }));
      }
      go.disabled = true;
      try {
        const r = await api('POST', `/api/projects/${pid}/youtube`, { items, privacy: scheduled ? 'private' : priv.value, category: cat.value, again: idxs.some((i) => clips.find((c) => c.idx === i).youtube) });
        plan.uploads = r.uploads;
        if (r.skipped && r.skipped.length) toast(r.skipped.map((s) => s.reason).join(' '), true);
        if (r.queued) { toast(`Uploading ${r.queued} clip${r.queued > 1 ? 's' : ''}. You can close this window: it carries on while the app is open.`); watchUploads(); }
      } catch (e) { toast(e.message, true); }
      sync();
    });

    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Upload to YouTube'),
        plan.credit ? h('div', { class: 'hint' }, `Each description ends with: "${plan.credit}" (not for clips in a campaign). Turn it off in Settings.`) : null,
        h('div', { class: 'hint' }, `Channel: ${(plan.channel && plan.channel.title) || 'your channel'}. Each clip goes with its own title, description, hashtags and tags (edit them under the clip, "Post text").`)),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'opts' }, h('div', { class: 'field' }, h('label', {}, 'Who can watch'), priv), h('div', { class: 'field' }, h('label', {}, 'Category'), cat)),
      sched, quota,
      h('div', { class: 'ytnote', style: { margin: '12px 0 0' } }, 'Tip: try one clip first. Google can keep videos from a brand-new app private until it has reviewed the app. If that happens, WantedClip says so, and you can set the video to Public in YouTube Studio.'),
      h('div', { class: 'ytlist' }, rows.map((r) => r.el)),
      h('div', { class: 'dfoot' }, go, stopBtn,
        h('button', { class: 'btn ghost small', style: { marginLeft: 'auto' }, onclick: () => { m.close(); openYouTube(() => {}); } }, 'Channel settings'))),
      { wide: true, onClose: () => clearInterval(poller) });
    sync();
    poller = setInterval(async () => {
      try {
        const st = await api('GET', '/api/youtube');
        plan.uploads = st.uploads;
        rows.forEach((r) => r.show(st.uploads.find((u) => u.pid === pid && u.uid === r.c.uid)));
        sync();
      } catch (e) { /* try again next time */ }
    }, 1200);
  }

  function viewLog() {
    fetch(`/api/projects/${pid}/log`, { headers: { 'X-Token': TOKEN } }).then((r) => r.text()).then((text) => {
      const m = openModal(h('div', {}, h('div', { class: 'mhead' }, h('h2', {}, 'Details'), h('button', { class: 'btn icon ghost', onclick: () => m.close() }, icon('x'))),
        h('pre', { style: { whiteSpace: 'pre-wrap', fontSize: '12px', color: 'var(--muted)', maxHeight: '60vh', overflow: 'auto' } }, text || 'Nothing logged yet.')), { wide: true });
    });
  }

  const titleBox = h('input', { class: 'h1-edit', type: 'text', maxlength: 120, 'aria-label': 'Video name', title: 'Click to rename this video' });
  titleBox.addEventListener('change', async () => {
    const v = titleBox.value.trim();
    if (!v || v === p.title) { titleBox.value = p.title; return; }
    try { p = await api('POST', `/api/projects/${pid}/rename`, { title: v }); paint(); toast('Renamed. Exported files were renamed too.'); }
    catch (err) { toast(err.message, true); titleBox.value = p.title; }
  });
  titleBox.addEventListener('keydown', (e) => { if (e.key === 'Enter') titleBox.blur(); });

  function paintHead() {
    fill(head,
      h('a', { class: 'btn ghost small', href: '#/projects' }, icon('arrowLeft', 16), 'Projects'),
      titleBox,
      isPublic() ? null : h('button', { class: 'btn small', onclick: () => api('POST', `/api/projects/${pid}/open-folder`, {}).catch((e) => toast(e.message, true)) }, icon('folder', 16), 'Open folder'),
      h('button', { class: 'btn small danger', onclick: async () => {
        if (!confirm('Delete this project and its clips?')) return;
        try { await api('DELETE', '/api/projects/' + pid); location.hash = '#/projects'; } catch (e) { toast(e.message, true); }
      } }, icon('trash', 16), 'Delete'));
    if (document.activeElement !== titleBox) titleBox.value = p.title;
    meta.textContent = [p.source_name, p.duration ? fmtDur(p.duration) + ' long' : null, p.clips.length ? `${p.clips.length} clips found` : null, p.footage_deleted ? 'The recording was deleted when the stream ended. The exported clips are kept.' : null].filter(Boolean).join(' · ');
  }

  function stepsFor() {
    const list = [];
    if (p.source_url) list.push(['download', 'Download']);
    list.push(['transcribe', 'Transcribe'], ['highlights', 'Find clips']);
    return list;
  }

  const refs = {};
  let etaRef = { key: '', t0: 0, p0: 0 };
  function paintStatus() {
    const busyAnalyze = p.status === 'queued' || p.status === 'analyzing';
    const busyRender = p.status === 'rendering';
    const key = [p.status, p.error && p.error.slice(0, 60), p.stage].join('|');
    if (refs.key !== key) {
      refs.key = key;
      statusSlot.replaceChildren();
      if (busyAnalyze) {
        const order = stepsFor().map((s) => s[0]);
        const cur = order.indexOf(p.stage);
        refs.bar = h('i'); refs.msg = h('span', { class: 'msg' }); refs.pct = h('span', { class: 'pctlabel' });
        statusSlot.append(h('div', { class: 'card status-card' },
          h('div', { class: 'steps' }, stepsFor().map(([k, label], i) => h('span', { class: 'step ' + (i < cur ? 'done' : i === cur ? 'active' : '') }, i < cur ? icon('check', 14) : i === cur ? h('span', { class: 'spinner', style: { width: '13px', height: '13px', borderWidth: '2px' } }) : null, label))),
          h('div', { class: 'bar' }, refs.bar),
          h('div', { class: 'status-row' }, refs.msg, h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center' } }, refs.pct,
            h('button', { class: 'btn small', onclick: () => api('POST', `/api/projects/${pid}/cancel`, {}).catch((e) => toast(e.message, true)) }, 'Cancel')))));
      } else if (busyRender) {
        refs.bar = h('i'); refs.msg = h('span', { class: 'msg' }); refs.pct = h('span', { class: 'pctlabel' });
        statusSlot.append(h('div', { class: 'card' }, h('div', { class: 'bar' }, refs.bar),
          h('div', { class: 'status-row' }, h('span', { style: { display: 'flex', gap: '10px', alignItems: 'center' } }, h('span', { class: 'spinner' }), refs.msg),
            h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center' } }, refs.pct,
              h('button', { class: 'btn small', onclick: () => api('POST', `/api/projects/${pid}/cancel`, {}).catch((e) => toast(e.message, true)) }, 'Cancel')))));
      } else if (p.status === 'error' || p.status === 'cancelled' || p.error) {
        const cancelled = p.status === 'cancelled';
        statusSlot.append(h('div', { class: 'err' }, icon(cancelled ? 'x' : 'alert', 22), h('div', {},
          h('p', {}, cancelled ? 'This project was cancelled.' : (p.error || 'Something went wrong.')),
          h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' } },
            !p.clips.length ? h('button', { class: 'btn small primary', onclick: async () => { try { p = await api('POST', `/api/projects/${pid}/retry`, {}); paint(); } catch (e) { toast(e.message, true); } } }, icon('refresh', 15), 'Try again') : null,
            h('button', { class: 'btn small', onclick: viewLog }, 'Show details'),
            ...(p.source_url && !cancelled && !p.clips.length && !isPublic() ? backupButtons(p.source_url) : [])),
          p.source_url && !cancelled && !p.clips.length && !isPublic() ? h('div', { class: 'hint', style: { marginTop: '8px' } }, 'The link not working? Save the video with YTDown, then drag the file into the app (Projects page).') : null)));
      }
    }
    if (refs.bar && (busyAnalyze || busyRender)) {
      const pct = Math.round((p.progress || 0) * 100);
      refs.bar.style.width = pct + '%';
      const stageKey = p.status + '|' + p.stage;
      if (etaRef.key !== stageKey || (p.progress || 0) < etaRef.p0) etaRef = { key: stageKey, t0: Date.now(), p0: p.progress || 0 };
      const elapsed = (Date.now() - etaRef.t0) / 1000, advanced = (p.progress || 0) - etaRef.p0;
      let eta = '';
      if (elapsed > 6 && advanced > 0.02 && (p.progress || 0) < 0.97) {
        const left = elapsed * (1 - (p.progress || 0)) / advanced;
        eta = left < 45 ? ' · under a minute left' : ` · about ${Math.round(left / 60)} min left`;
      }
      refs.pct.textContent = pct + '%' + eta;
      refs.msg.textContent = p.message || STAGES[p.stage] || '';
    }
  }

  function paintToolbar() {
    if (!p.clips.length) { toolSlot.replaceChildren(); toolKey = ''; return; }
    const e = p.export;
    const key = 'tools|' + CAMPS.sig;
    if (toolKey !== key) {
      toolKey = key;
      const post = async (patch) => {
        try { p = await api('POST', `/api/projects/${pid}/export-settings`, patch); paintCards(); syncAudio(); } catch (err) { toast(err.message, true); }
      };
      chips.caption = styleChips(e.caption_style, (v) => post({ caption_style: v, design: {} }));   // a preset replaces any custom look
      customTag = h('span', { class: 'tag', title: 'You changed fonts, colours or layout' }, 'Customized');
      const picker = (label, options, value, key) => h('div', { class: 'grp' }, h('span', { class: 'lab' }, label),
        (() => { const sel = selectField('', options, value, (v) => post({ [key]: v })); sel.querySelector('label').remove(); return sel; })());
      toolSlot.replaceChildren(h('div', { class: 'card toolbar col' },
        h('div', { class: 'trow' },
          h('div', { class: 'grp' }, h('span', { class: 'lab' }, 'Captions'), chips.caption.el,
            h('button', { class: 'btn small', title: 'Choose fonts, colours, size and position, with a live preview', onclick: openDesigner }, icon('sliders', 15), 'Design'),
            h('button', { class: 'btn small', title: 'Save these settings as a named look, or apply one you saved', onclick: openLooks }, icon('sparkle', 15), 'Looks'),
            customTag),
          (() => {
            const g = picker('Framing', REFRAMES, e.reframe, 'reframe'), sel = g.querySelector('select');
            const fsw = faceSwitch(() => sel.value, async (v) => { sel.value = v; fsw.update(); await post({ reframe: v }); });
            sel.addEventListener('change', fsw.update);
            g.append(h('button', { class: 'btn icon small ghost', title: 'See what each layout looks like', 'aria-label': 'See what each layout looks like', onclick: () => openLayoutPicker(e.reframe, (v) => post({ reframe: v })) }, icon('film', 15))); return [g, h('div', { class: 'grp' }, h('span', { class: 'lab' }, 'On top'), fsw.el)]; })(),
          picker('Format', FORMATS, e.format || 'vertical', 'format'),
          picker('Quality', RESES, e.res, 'res'),
          picker('Campaign', campOptions([['', 'No campaign']]), e.campaign || '', 'campaign'),
          toggle('Hook title', e.hook, (v) => post({ hook: v }))),
        h('details', { class: 'more' }, h('summary', {}, 'More settings'),
          h('div', { class: 'trow' },
          picker('Whole-screen background', BACKDROPS, e.backdrop || 'black', 'backdrop'),
          picker('Tighten', TIGHTENS, e.tighten || 'off', 'tighten'),
          picker('Zoom', ZOOMS, e.zoom || 'off', 'zoom'),
          picker('Colour look', GRADES, e.grade || 'off', 'grade'),
          picker('Fade', FADES, e.fade || 'off', 'fade'),
          picker('Title on screen', TITLE_MODES, e.title_mode || 'hook', 'title_mode'),
          (() => {
            const f = selectField('', HOOK_STYLE_LIST, (e.design || {}).hook_style || 'clean', (v) => {
              const d = { ...(p.export.design || {}) }; delete d.hook_bg; delete d.hook_color;
              if (v === 'clean') delete d.hook_style; else d.hook_style = v;
              post({ design: d });
            });
            f.querySelector('label').remove(); titleStyleSel = f.querySelector('select');
            return h('div', { class: 'grp' }, h('span', { class: 'lab' }, 'Title style'), f);
          })(),
          picker('Ending', ENDINGS, endingOf(e.ending), 'ending'),
          picker('Original sound', SOUNDS, e.sound || 'keep', 'sound'))),
        h('div', { class: 'trow' }, (() => {
          const file = h('input', { type: 'file', multiple: true, accept: '.mp3,.m4a,.aac,.wav,.ogg,.flac,.opus,.mp4,.mkv,.mov,.webm', style: { display: 'none' } });
          file.addEventListener('change', async () => {
            const files = [...file.files]; file.value = '';
            if (!files.length) return;
            const r = await uploadSongFiles(files);
            if (!r.brand) return;
            brand = r.brand; stopSong(); syncAudio();
            await post({ music_track: r.added[r.added.length - 1], music: true });                  // the song you just added plays in this project
          });
          const volSel = h('select', { 'aria-label': 'Music volume' }, MUSIC_VOLUMES.map(([v, t]) => h('option', { value: v }, t)));
          volSel.addEventListener('change', () => post({ music_volume: Number(volSel.value) }));
          const duckSel = h('select', { 'aria-label': 'While someone talks', title: 'What the music does while someone in the clip is talking' }, MUSIC_DUCKS.map(([v, t]) => h('option', { value: v }, t)));
          duckSel.addEventListener('change', () => post({ music_duck: duckSel.value }));
          audio.duck = duckSel;
          const normTog = toggle('Even out volume', e.normalize, (v) => post({ normalize: v }));
          const musTog = toggle('Background music', e.music, (v) => post({ music: v }));
          audio.norm = normTog.querySelector('input'); audio.music = musTog.querySelector('input'); audio.vol = volSel;
          audio.song = h('select', { 'aria-label': 'Song', title: 'The song this project plays' });
          audio.song.addEventListener('change', () => { stopSong(); post({ music_track: audio.song.value, music: true }); });
          audio.play = h('button', { class: 'btn icon ghost small', 'aria-label': 'Play a preview of this song', title: 'Play a preview of this song', onclick: playSong }, icon('play', 14));
          audio.def = h('button', { class: 'btn small ghost', title: 'Streams, and projects that have not chosen a song, play this one', onclick: async () => {
            const cur = songNow(); if (!cur) return;
            try { brand = await api('POST', '/api/music/default?id=' + cur.id); syncAudio(); toast('Streams, and projects with no song of their own, play this one now.'); } catch (err) { toast(err.message, true); }
          } }, 'Make default');
          audio.remove = h('button', { class: 'btn icon ghost small', title: 'Remove this song from your songs', 'aria-label': 'Remove this song from your songs', onclick: async () => {
            const cur = songNow(); if (!cur) return;
            if (!confirm(`Remove "${songName(cur.name)}" from your songs? Clips you already exported keep it until you export them again.`)) return;
            try {
              stopSong(); brand = await api('DELETE', '/api/music?id=' + cur.id); syncAudio();
              if (!songList().length) await post({ music: false, music_track: '' });
              else if (p.export.music_track === cur.id) await post({ music_track: '' });
            } catch (err) { toast(err.message, true); }
          } }, icon('trash', 14));
          audio.none = h('span', { class: 'hint', style: { margin: 0 } }, 'No songs yet');
          const autoSel = h('select', { 'aria-label': 'Music the app adds when the original sound is removed', title: 'Used when Original sound is "Remove it" and no song is chosen' }, AUTO_MUSICS.map(([v, t]) => h('option', { value: v }, 'Auto music: ' + t)));
          autoSel.value = e.auto_music || 'auto';
          autoSel.addEventListener('change', () => post({ auto_music: autoSel.value }));
          audio.auto = autoSel;
          return h('div', { class: 'grp' }, h('span', { class: 'lab' }, 'Audio'), normTog, musTog, audio.song, audio.play, audio.def, audio.remove, audio.none,
            duckSel,
            h('button', { class: 'btn small', title: 'Add songs from your computer: sound files, or videos (their whole sound is taken out). Pick as many as you like.', onclick: async () => {
              if (isPublic()) { file.click(); return; }
              const r = await addSongsFromComputer(null, () => file.click());
              if (!r.brand) return;
              brand = r.brand; stopSong(); syncAudio();
              await post({ music_track: r.added[r.added.length - 1], music: true });
            } }, icon('upload', 14), 'Add songs'),
            file, volSel, autoSel, duckSel);
        })()),
        h('div', { class: 'trow end' },
          h('button', { class: 'btn', id: 'find-moment', title: 'Search what was said and make a clip from it', onclick: findMomentDialog }, icon('search', 16), 'Find a moment'),
          h('button', { class: 'btn', id: 'find-more', title: 'Look for more clips in this video', onclick: findMoreDialog }, 'Find more clips'),
          h('button', { class: 'btn', title: 'Add a clip from any moment you choose', onclick: addClipDialog }, icon('scissors', 16), 'Add a clip'),
          h('button', { class: 'btn', id: 'write-text', title: 'Keep the same moments, but have the AI write catchier titles and hook lines', onclick: () => writeText(null) }, 'Titles & hooks with AI'),
          h('button', { class: 'btn', id: 'post-all', title: 'Write a description and hashtags for every clip, ready to paste into TikTok, Reels or Shorts', onclick: postAllDialog }, icon('copy', 16), 'Post text'),
          isPublic() ? null : h('button', { class: 'btn', id: 'yt-upload', title: 'Upload the exported clips to your YouTube channel with their titles, descriptions and tags', onclick: () => youtubeDialog(null) }, icon('upload', 16), 'Upload to YouTube'),
          h('a', { class: 'btn', id: 'zip-all', href: mediaUrl(`/media/${pid}/zip`), download: '', title: 'All exported clips in one zip, with a list of titles and hooks' }, icon('download', 16), 'Download all (.zip)'),
          h('button', { class: 'btn primary', id: 'export-all', onclick: async () => {
            try { p = await api('POST', `/api/projects/${pid}/export`, selected.size ? { indexes: exportTargets() } : {}); paint(); } catch (err) { toast(err.message, true); }
          } }, icon('download', 17), 'Export all'))));
      // sorting and selecting sit at the left of the action row
      const sortSel = h('select', { 'aria-label': 'Sort clips' }, SORTS.map(([v, t]) => h('option', { value: v }, t)));
      sortSel.value = sortMode;
      sortSel.addEventListener('change', () => { sortMode = sortSel.value; try { localStorage.setItem('foc_sort', sortMode); } catch (err) { /* fine */ } applySort(); });
      const allBox = h('input', { type: 'checkbox', id: 'select-all' });
      allBox.addEventListener('change', () => {
        selected.clear();
        if (allBox.checked) p.clips.forEach((c) => selected.add(c.uid));
        cards.forEach((c) => c.update()); syncExportBtn();
      });
      toolSlot.querySelector('.trow.end').prepend(h('div', { class: 'grp', style: { marginRight: 'auto' } }, h('span', { class: 'lab' }, 'Sort'), sortSel,
        h('label', { class: 'pickall', title: 'Tick clips to export only some of them' }, allBox, 'Select all')));
    } else {
      chips.caption.set(e.caption_style);
    }
    syncAudio();
    if (titleStyleSel) titleStyleSel.value = (e.design || {}).hook_style || 'clean';
    if (customTag) customTag.style.display = Object.keys(e.design || {}).length ? '' : 'none';
    const btn = document.getElementById('export-all');
    if (btn) btn.disabled = running(p);
    syncExportBtn();
    const zip = document.getElementById('zip-all');
    if (zip) zip.classList.toggle('disabled', !p.clips.some((c) => c.render === 'done'));
  }

  async function openLooks() {
    let info;
    try { info = await api('GET', '/api/brand'); } catch (err) { return toast(err.message, true); }
    const list = h('div', { class: 'looklist' });
    const paintList = () => fill(list, info.looks.length
      ? info.looks.map((name) => h('div', { class: 'kv' }, h('div', { class: 'k' }, h('b', {}, name)),
        h('div', { style: { display: 'flex', gap: '8px' } },
          h('button', { class: 'btn small primary', onclick: async () => {
            try { p = await api('POST', `/api/projects/${pid}/apply-look`, { name }); toolKey = ''; paint(); m.close(); toast(`"${name}" applied. Export the clips again to use it.`); } catch (err) { toast(err.message, true); }
          } }, icon('check', 14), 'Use'),
          h('button', { class: 'btn small ghost danger', 'aria-label': `Delete ${name}`, onclick: async () => {
            if (!confirm(`Delete the look "${name}"?`)) return;
            try { info = await api('DELETE', '/api/looks?name=' + encodeURIComponent(name)); paintList(); } catch (err) { toast(err.message, true); }
          } }, icon('trash', 14)))))
      : h('div', { class: 'hint' }, 'You have not saved any looks yet.'));
    const nameIn = h('input', { type: 'text', maxlength: 40, placeholder: 'Name this look, e.g. My channel', 'aria-label': 'Look name' });
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Your looks'), h('div', { class: 'hint' }, 'A look is your caption design, logo, progress bar, audio, format and other export settings under one name. Save it once, then reuse it on any video.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      list,
      h('div', { class: 'label', style: { marginTop: '16px' } }, 'Save the current settings'),
      h('div', { class: 'linkrow' }, nameIn, h('button', { class: 'btn primary', id: 'save-look', onclick: async () => {
        if (!nameIn.value.trim()) return toast('Give the look a name first.', true);
        try { info = await api('POST', '/api/looks', { name: nameIn.value, project: pid }); nameIn.value = ''; paintList(); toast('Look saved.'); } catch (err) { toast(err.message, true); }
      } }, 'Save'))));
    paintList();
  }

  let brandInfo = { logo: null, looks: [] };
  async function openDesigner() {
    let meta;
    try { meta = await api('GET', '/api/caption-styles'); brandInfo = await api('GET', '/api/brand'); } catch (err) { return toast(err.message, true); }
    const e = p.export;
    const draft = { style: e.caption_style === 'none' ? 'pop' : e.caption_style, design: { ...(e.design || {}) }, brand: { ...(e.brand || {}) }, clip: 0, t: 0.8,
      hook: e.hook, format: e.format || 'vertical', reframe: e.reframe, captionsOn: e.caption_style !== 'none' };
    const ctrl = {};
    const eff = () => {
      const f = { ...meta.presets[draft.style], ...draft.design };
      f.hook_style = f.hook_style || meta.hook_default;
      const hs = meta.hook_styles[f.hook_style] || meta.hook_styles[meta.hook_default];
      f.hook_color = f.hook_color || hs.color; f.hook_bg = f.hook_bg || hs.edge;       // what the chosen title style looks like unless you picked colours
      return f;
    };
    const syncControls = () => { const f = eff(); Object.entries(ctrl).forEach(([k, c]) => c.set(f[k])); };
    let timer = null, seq = 0, lastUrl = null;
    const img = h('img', { alt: 'Preview of the clip with its captions' });
    const note = h('div', { class: 'dnote' });
    const frame = h('div', { class: 'dframe' }, img, h('div', { class: 'dspin' }, h('span', { class: 'spinner' })));
    async function refresh() {
      const mine = ++seq;
      frame.classList.add('busy'); note.textContent = '';
      try {
        const r = await fetch(`/api/projects/${pid}/preview`, { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
          body: JSON.stringify({ clip: draft.clip, t: draft.t, caption_style: draft.captionsOn ? draft.style : 'none', design: draft.design,
            hook: draft.hook, format: draft.format, reframe: draft.reframe, brand: draft.brand }) });
        if (mine !== seq) return;
        if (!r.ok) { let d = {}; try { d = await r.json(); } catch (x) { /* not json */ } note.textContent = d.error || 'Could not draw the preview.'; return; }
        const url = URL.createObjectURL(await r.blob());
        if (mine !== seq) { URL.revokeObjectURL(url); return; }
        img.src = url; if (lastUrl) URL.revokeObjectURL(lastUrl); lastUrl = url;
      } catch (x) { if (mine === seq) note.textContent = 'Could not reach the app.'; }
      finally { if (mine === seq) frame.classList.remove('busy'); }
    }
    const schedule = () => { clearTimeout(timer); timer = setTimeout(refresh, 200); };
    const setDesign = (k, v) => { draft.design[k] = v; syncControls(); schedule(); };

    const seg = (key, options) => {
      const wrap = h('div', { class: 'seg' }), btns = {};
      options.forEach(([v, l]) => { btns[v] = h('button', { type: 'button', class: 'seg-b', onclick: () => setDesign(key, v) }, l); wrap.append(btns[v]); });
      ctrl[key] = { set: (v) => Object.entries(btns).forEach(([k, b]) => b.classList.toggle('on', String(k) === String(v))) };
      return wrap;
    };
    const color = (key, label) => {
      const input = h('input', { type: 'color', 'aria-label': label });
      input.addEventListener('input', () => setDesign(key, input.value.toUpperCase()));
      ctrl[key] = { set: (v) => { input.value = (v || '#000000').toLowerCase(); } };
      return h('label', { class: 'swatch' }, input, label);
    };
    const flag = (key, label) => {
      const t = toggle(label, false, (v) => setDesign(key, v));
      ctrl[key] = { set: (v) => { t.querySelector('input').checked = !!v; } };
      return t;
    };
    const hookStyleSeg = () => {
      const wrap = h('div', { class: 'seg' }), btns = {};
      Object.entries(meta.hook_styles).forEach(([v, d]) => {
        btns[v] = h('button', { type: 'button', class: 'seg-b', title: d.label, onclick: () => {
          delete draft.design.hook_bg; delete draft.design.hook_color;               // a new style starts from its own colours
          if (v === meta.hook_default) delete draft.design.hook_style; else draft.design.hook_style = v;
          syncControls(); schedule();
        } }, d.label.split(':')[0]);
        wrap.append(btns[v]);
      });
      ctrl.hook_style = { set: (v) => Object.entries(btns).forEach(([k, b]) => b.classList.toggle('on', k === (v || meta.hook_default))) };
      return wrap;
    };
    const fontSel = h('select', {}, meta.fonts.map((f) => h('option', { value: f }, f)));
    fontSel.addEventListener('change', () => setDesign('font', fontSel.value));
    ctrl.font = { set: (v) => { fontSel.value = v || 'Arial'; } };

    const presetRow = h('div', { class: 'styles' });
    const presetBtns = {};
    CAPTION_DEFS.filter(([k]) => k !== 'none').forEach(([key, label, cls]) => {
      presetBtns[key] = h('button', { type: 'button', class: 'style-chip', onclick: () => { draft.style = key; draft.design = {}; draft.captionsOn = true; syncControls(); markPresets(); schedule(); } },
        h('span', {}, 'Hello ', cls === '' ? 'World' : h('span', { class: cls }, 'World')), h('small', {}, label));
      presetRow.append(presetBtns[key]);
    });
    const markPresets = () => Object.entries(presetBtns).forEach(([k, b]) => b.classList.toggle('on', k === draft.style));

    const clipSel = h('select', {}, p.clips.map((c, i) => h('option', { value: i }, `#${i + 1}  ${c.title || 'Clip'}`.slice(0, 48))));
    clipSel.addEventListener('change', () => { draft.clip = +clipSel.value; updateSlider(); schedule(); });
    const slider = h('input', { type: 'range', min: 0, max: 10, step: 0.1, value: draft.t });
    const stamp = h('span', { class: 'hint' });
    const updateSlider = () => { const c = p.clips[draft.clip]; slider.max = Math.max(1, Math.min(c.end - c.start - 0.1, 12)).toFixed(1); draft.t = Math.min(draft.t, +slider.max); slider.value = draft.t; stamp.textContent = draft.t.toFixed(1) + 's into the clip'; };
    slider.addEventListener('input', () => { draft.t = +slider.value; stamp.textContent = draft.t.toFixed(1) + 's into the clip'; schedule(); });
    // logo + progress bar (shared brand kit)
    const BR = { logo: false, logo_pos: 'top-right', logo_size: 'medium', logo_opacity: 90, bar: false, bar_color: '#FF3D81', bar_pos: 'bottom', bar_size: 'medium' };
    const bctrl = {};
    const syncBrand = () => { const b = { ...BR, ...draft.brand }; Object.entries(bctrl).forEach(([k, c]) => c.set(b[k])); };
    const setBrand = (k, v) => { draft.brand[k] = v; syncBrand(); schedule(); };
    const bseg = (key, options) => {
      const wrap = h('div', { class: 'seg' }), btns = {};
      options.forEach(([v, l]) => { btns[v] = h('button', { type: 'button', class: 'seg-b', onclick: () => setBrand(key, v) }, l); wrap.append(btns[v]); });
      bctrl[key] = { set: (v) => Object.entries(btns).forEach(([k, b]) => b.classList.toggle('on', String(k) === String(v))) };
      return wrap;
    };
    const bflag = (key, label) => { const t = toggle(label, false, (v) => setBrand(key, v)); bctrl[key] = { set: (v) => { t.querySelector('input').checked = !!v; } }; return t; };
    const bcolor = (key, label) => {
      const input = h('input', { type: 'color', 'aria-label': label });
      input.addEventListener('input', () => setBrand(key, input.value.toUpperCase()));
      bctrl[key] = { set: (v) => { input.value = (v || '#ff3d81').toLowerCase(); } };
      return h('label', { class: 'swatch' }, input, label);
    };
    const logoName = h('span', { class: 'hint', style: { margin: 0 } });
    const logoThumb = h('img', { alt: '', class: 'logo-thumb', style: { display: 'none' } });
    const logoFile = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp', style: { display: 'none' } });
    const logoRemove = h('button', { class: 'btn icon ghost small', 'aria-label': 'Remove the logo', title: 'Remove the logo', style: { display: 'none' }, onclick: async () => {
      try { brandInfo = await api('DELETE', '/api/logo'); draft.brand.logo = false; syncLogo(); syncBrand(); schedule(); } catch (err) { toast(err.message, true); }
    } }, icon('x', 14));
    const syncLogo = () => {
      const lg = brandInfo && brandInfo.logo;
      logoName.textContent = lg ? lg.name : 'No logo chosen';
      logoThumb.style.display = lg ? '' : 'none'; logoRemove.style.display = lg ? '' : 'none';
      if (lg) logoThumb.src = mediaUrl('/api/brand/logo', { v: Date.now() });
    };
    logoFile.addEventListener('change', async () => {
      const f = logoFile.files[0]; logoFile.value = '';
      if (!f) return;
      try {
        const r = await fetch('/api/logo?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: f });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || `Upload failed (${r.status})`);
        brandInfo = d; draft.brand.logo = true; syncLogo(); syncBrand(); schedule();
      } catch (err) { toast(err.message, true); }
    });
    const hookOn = toggle('Show the title', draft.hook, (v) => { draft.hook = v; schedule(); });
    const capsOn = toggle('Show captions', draft.captionsOn, (v) => { draft.captionsOn = v; schedule(); });

    const save = async () => {
      try {
        p = await api('POST', `/api/projects/${pid}/export-settings`, { caption_style: draft.captionsOn ? draft.style : 'none', design: draft.design, hook: draft.hook, brand: draft.brand });
        m.close(); paint();
        toast('Saved for all clips. Export again to apply it to the videos.');
      } catch (err) { toast(err.message, true); }
    };
    const field = (label, ...kids) => h('div', { class: 'dfield' }, h('div', { class: 'lab' }, label), kids);
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Design your captions and brand'), h('div', { class: 'hint' }, 'The picture on the right is how a real frame will look. Nothing changes until you save.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'designer' },
        h('div', { class: 'dcontrols' },
          field('Start from', presetRow),
          capsOn,
          field('Font', fontSel),
          field('Size', seg('size', [['small', 'S'], ['medium', 'M'], ['large', 'L'], ['xlarge', 'XL']])),
          field('Position', seg('position', [['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']])),
          field('Words on screen', seg('words', [[1, '1'], [2, '2'], [3, '3'], [4, '4'], [5, '5']])),
          h('div', { class: 'dfield colors' }, color('text', 'Text'), color('highlight', 'Spoken word'), color('outline', 'Outline')),
          h('div', { class: 'dfield colors' }, flag('upper', 'CAPITALS'), flag('highlight_on', 'Highlight the spoken word')),
          h('div', { class: 'dsep' }),
          hookOn,
          field('Title style', hookStyleSeg()),
          h('div', { class: 'dfield colors' }, color('hook_color', 'Title words'), color('hook_bg', 'Title edge or box')),
          field('Title position', seg('hook_position', [['top', 'Top'], ['middle', 'Middle']])),
          h('div', { class: 'dsep' }),
          h('div', { class: 'lab' }, 'Logo'),
          h('div', { class: 'dfield colors' }, logoThumb, logoName, h('button', { class: 'btn small', onclick: () => logoFile.click() }, icon('upload', 14), 'Choose logo'), logoFile, logoRemove),
          bflag('logo', 'Show my logo'),
          field('Corner', bseg('logo_pos', [['top-left', 'Top left'], ['top-right', 'Top right'], ['bottom-left', 'Bottom left'], ['bottom-right', 'Bottom right']])),
          field('Size', bseg('logo_size', [['small', 'S'], ['medium', 'M'], ['large', 'L']])),
          field('Strength', bseg('logo_opacity', [[100, '100%'], [75, '75%'], [50, '50%']])),
          h('div', { class: 'dsep' }),
          h('div', { class: 'lab' }, 'Progress bar'),
          bflag('bar', 'Show a progress bar'),
          h('div', { class: 'dfield colors' }, bcolor('bar_color', 'Bar colour')),
          field('Edge', bseg('bar_pos', [['top', 'Top'], ['bottom', 'Bottom']])),
          field('Thickness', bseg('bar_size', [['thin', 'Thin'], ['medium', 'Medium'], ['thick', 'Thick']]))),
        h('div', { class: 'dpreview' },
          field('Preview clip', clipSel), frame, note, field('Moment', slider, stamp))),
      h('div', { class: 'dfoot' },
        h('button', { class: 'btn ghost', onclick: () => { draft.design = {}; draft.brand = {}; syncControls(); syncBrand(); schedule(); } }, icon('refresh', 15), 'Reset to the preset'),
        h('div', { class: 'spacer' }),
        h('button', { class: 'btn', onclick: () => m.close() }, 'Cancel'),
        h('button', { class: 'btn primary', onclick: save }, icon('check', 16), 'Save for all clips'))),
      { wide: true, onClose: () => { clearTimeout(timer); seq++; if (lastUrl) URL.revokeObjectURL(lastUrl); } });
    syncControls(); syncBrand(); syncLogo(); markPresets(); updateSlider(); refresh();
  }

  // search what was said, and make a clip from a hit
  function findMomentDialog() {
    const input = h('input', { type: 'text', maxlength: 100, placeholder: 'A word or phrase, e.g. "compound interest"', 'aria-label': 'What to look for', autofocus: true });
    const results = h('div', { class: 'looklist' });
    const hint = h('div', { class: 'hint' }, 'Searches everything that was said in this video.');
    const clock = (t) => fmtDur(t);
    async function search() {
      const q = input.value.trim();
      if (q.length < 2) return toast('Type a word or phrase first.', true);
      fill(results, h('div', { class: 'hint' }, 'Searching...'));
      try {
        const r = (await api('POST', `/api/projects/${pid}/search`, { q })).results;
        fill(results, r.length ? r.map((hit) => {
          const add = h('button', { class: 'btn small primary', title: `Make a ${fmtDur(hit.clip[1] - hit.clip[0])} clip from ${clock(hit.clip[0])}`, onclick: async () => {
            add.disabled = true;
            try { p = await api('POST', `/api/projects/${pid}/clips`, { start: hit.clip[0], end: hit.clip[1] }); paint(); add.replaceChildren(icon('check', 14), 'Added'); }
            catch (err) { toast(err.message, true); add.disabled = false; }
          } }, icon('scissors', 14), 'Make a clip');
          return h('div', { class: 'kv hit' }, h('span', { class: 'tag' }, clock(hit.start)),
            h('div', { class: 'k' }, h('small', {}, hit.before + ' '), h('mark', {}, hit.match), h('small', {}, ' ' + hit.after)), add);
        }) : h('div', { class: 'hint' }, 'Nothing like that was said. Try a single word, or fewer words.'));
        hint.textContent = r.length ? `${r.length} place${r.length > 1 ? 's' : ''} found. A clip made from one starts at the beginning of that sentence.` : '';
      } catch (err) { fill(results, h('div', { class: 'hint' }, err.message)); }
    }
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') search(); });
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Find a moment'), h('div', { class: 'hint' }, 'Remember something they said? Search for it and turn it into a clip.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'linkrow' }, input, h('button', { class: 'btn primary', id: 'search-go', onclick: search }, 'Search')),
      hint, results), { wide: true });
    input.focus();
  }

  // ask for more clips, optionally about a topic
  let moreFrom = null;
  function findMoreDialog() {
    const topic = h('input', { type: 'text', maxlength: 200, placeholder: 'Optional, e.g. funny moments, advice, the story about...', 'aria-label': 'What to look for' });
    const count = selectField('How many more?', [[2, '2'], [3, '3'], [5, '5'], [8, '8']], 3, () => {});
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Find more clips'), h('div', { class: 'hint' }, 'Look through the video again for moments that are not already clips. Your current clips stay as they are.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'opts' }, h('div', { class: 'field wide' }, h('label', {}, 'What should we look for?'), topic), count),
      h('div', { class: 'go' }, h('button', { class: 'btn primary', id: 'more-go', onclick: async () => {
        try {
          moreFrom = p.clips.length;
          p = await api('POST', `/api/projects/${pid}/find-more`, { find: topic.value, n: Number(count.querySelector('select').value) });
          m.close(); paint();
        } catch (err) { moreFrom = null; toast(err.message, true); }
      } }, icon('sparkle', 16), 'Find more'))));
  }

  function addClipDialog() {
    const startIn = h('input', { type: 'text', value: '0:00', 'aria-label': 'Start time' });
    const endIn = h('input', { type: 'text', value: '0:30', 'aria-label': 'End time' });
    const titleIn = h('input', { type: 'text', maxlength: 120, placeholder: 'Optional. Left blank, it is named from what is said.', 'aria-label': 'Title' });
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'Add a clip'), h('div', { class: 'hint' }, 'Pick any moment, even one the app did not choose. Type where it starts and ends, like 1:23.')),
        h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'opts' }, h('div', { class: 'field' }, h('label', {}, 'Starts at'), startIn), h('div', { class: 'field' }, h('label', {}, 'Ends at'), endIn),
        h('div', { class: 'field wide' }, h('label', {}, 'Title'), titleIn)),
      h('div', { class: 'go' }, h('button', { class: 'btn primary', onclick: async () => {
        const a = parseClock(startIn.value), b = parseClock(endIn.value);
        if (a == null || b == null) return toast('Use a time like 1:23 or 83.5', true);
        try {
          p = await api('POST', `/api/projects/${pid}/clips`, { start: a, end: b, title: titleIn.value });
          m.close(); paint(); toast('Clip added. Click Export clip when you are ready.');
          const last = grid.lastElementChild; if (last) last.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } catch (err) { toast(err.message, true); }
      } }, icon('scissors', 16), 'Add clip'))));
  }

  function paintCards() {
    while (cards.length > p.clips.length) cards.pop().root.remove();   // a clip was removed
    while (cards.length < p.clips.length) {
      const c = clipCard(cards.length);
      cards.push(c); grid.append(c.root);
    }
    for (const uid of [...selected]) if (!p.clips.some((c) => c.uid === uid)) selected.delete(uid);
    cards.forEach((c, i) => c.update());
    applySort();
    syncExportBtn();
  }

  function syncExportBtn() {
    const btn = document.getElementById('export-all');
    if (!btn) return;
    const label = selected.size ? `Export selected (${selected.size})` : 'Export all';
    if (btn.dataset.label !== label) { btn.dataset.label = label; btn.replaceChildren(icon('download', 17), label); }
    const all = document.getElementById('select-all');
    if (all) { all.checked = p.clips.length > 0 && selected.size === p.clips.length; all.indeterminate = selected.size > 0 && selected.size < p.clips.length; }
  }

  function clipCard(idx) {
    const get = () => p.clips[idx];
    const pickBox = h('input', { type: 'checkbox', 'aria-label': 'Select this clip' });
    pickBox.addEventListener('change', () => {
      const c = get(); if (!c) return;
      if (pickBox.checked) selected.add(c.uid); else selected.delete(c.uid);
      syncExportBtn();
    });
    const pick = h('label', { class: 'pick', title: 'Select this clip (then use Export selected)' }, pickBox);
    const rank = h('div', { class: 'rank' }, '#' + (idx + 1));
    const dur = h('div', { class: 'dur' });
    const phone = h('div', { class: 'phone' });
    const ringNum = h('span'); const ring = h('div', { class: 'ring' }, ringNum); const ringLabel = h('small', {}, 'Score');
    const titleIn = h('textarea', { class: 'edit t', rows: 1, maxlength: 120, 'aria-label': 'Clip title' });
    const hookIn = h('textarea', { class: 'edit k', rows: 1, maxlength: 120, placeholder: 'Hook text shown at the start', 'aria-label': 'Hook text' });
    const screenIn = h('textarea', { class: 'edit k', rows: 1, maxlength: 80, placeholder: 'On-screen title for the whole clip (optional)', 'aria-label': 'On-screen title', title: 'Text shown on the picture for the whole clip. Leave empty to use the hook line / the project setting.' });
    [titleIn, hookIn, screenIn].forEach((el) => {
      el.addEventListener('input', () => autosize(el));
      el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); el.blur(); } });
    });
    const startIn = h('input', { type: 'text', 'aria-label': 'Start time' });
    const endIn = h('input', { type: 'text', 'aria-label': 'End time' });
    const layoutSel = h('select', { 'aria-label': 'Layout for this clip', title: 'Choose how this one clip is framed' }, [['', 'Same as the project'], ...REFRAMES].map(([v, t]) => h('option', { value: v }, t)));
    layoutSel.addEventListener('change', () => patch({ reframe: layoutSel.value }));
    const campSel = h('select', { 'aria-label': 'Campaign for this clip', title: 'Is this clip for a campaign? It gets the campaign\'s banner and rules.' });
    campSel.addEventListener('change', () => patch({ campaign: campSel.value }));
    const musicSel = h('select', { 'aria-label': 'Music for this clip', title: 'Pick a song for only this clip, or turn music off just here' });
    musicSel.addEventListener('change', () => patch({ music_track: musicSel.value }));
    function syncMusicSel() {
      const list = songList();
      fill(musicSel, [['', "Same as the project"], ['none', 'No music on this clip'], ...list.map((x) => [x.id, x.builtin ? `${x.name} (${x.about.toLowerCase()})` : songName(x.name)])]
        .map(([v, t]) => h('option', { value: v }, t)));
      const c = get();
      musicSel.value = c && list.some((x) => x.id === c.music_track) ? c.music_track : (c && c.music_track === 'none' ? 'none' : '');
    }
    let campKey = '', campBoxKey = '';
    const campBox = h('details', { class: 'why campbox' });
    function paintCampaign(c) {
      const camp = campById(c.campaign_id);
      if (!c.campaign_id || !camp || !(c.checks || []).length) { campBox.style.display = 'none'; campBoxKey = ''; return; }
      campBox.style.display = '';
      const key = JSON.stringify([c.campaign_id, camp.name, c.checks]);
      if (key === campBoxKey) return;
      campBoxKey = key;
      const met = c.checks.filter((r) => r.ok === true).length;
      const ticked = () => [...campBox.querySelectorAll('input[data-id]')].filter((i) => i.checked).map((i) => i.dataset.id);
      fill(campBox, h('summary', {}, `Campaign: ${camp.name} · ${met} of ${c.checks.length} done`),
        h('div', { class: 'checks' }, c.checks.map((r) => (r.id.startsWith('note:')
          ? h('label', { class: 'chk' }, h('input', { type: 'checkbox', checked: r.ok === true, 'data-id': r.id, onchange: () => patch({ rules_done: ticked() }) }), h('span', {}, r.text))
          : h('div', { class: 'chk ' + (r.ok ? 'ok' : 'no') }, h('span', { class: 'chk-ic' }, icon(r.ok ? 'check' : 'x', 14)), h('span', {}, r.text))))),
        h('div', { class: 'hint' }, 'The hashtags and lines the campaign needs are added to the post for you (Post text, and the YouTube upload). The title and the length are yours to fix.'));
    }
    const why = h('details', { class: 'why' });
    // fix the words in this clip's captions (the timing is kept)
    const capArea = h('textarea', { class: 'multi', rows: 4, 'aria-label': 'Caption text', spellcheck: 'true' });
    const capMsg = h('div', { class: 'hint' });
    let capLoaded = false;
    const loadCaps = async () => {
      try {
        const d = await api('GET', `/api/projects/${pid}/clips/${idx}/text`);
        capArea.value = d.text; capMsg.textContent = d.edited ? 'You have edited these captions.' : 'Fix any wrong words, then save. Each word keeps its timing.';
      } catch (err) { capMsg.textContent = err.message; }
    };
    const saveCaps = async (body) => {
      try {
        p.clips[idx] = await api('POST', `/api/projects/${pid}/clips/${idx}/text`, body);
        await loadCaps(); update(); toast(body.reset ? 'Captions reset to what was said.' : 'Saved. Export the clip again to put the new words on the video.');
      } catch (err) { toast(err.message, true); }
    };
    const capEdit = h('details', { class: 'why' }, h('summary', {}, 'Edit caption text'), capArea, capMsg,
      h('div', { style: { display: 'flex', gap: '8px', marginTop: '8px' } },
        h('button', { class: 'btn small primary', onclick: () => saveCaps({ text: capArea.value }) }, icon('check', 14), 'Save captions'),
        h('button', { class: 'btn small ghost', onclick: () => saveCaps({ reset: true }) }, icon('refresh', 14), 'Reset')));
    capEdit.addEventListener('toggle', () => { if (capEdit.open && !capLoaded) { capLoaded = true; loadCaps(); } });
    // sound effects: pick a sound and a moment; the export mixes it in
    const sfxList = h('div'), sfxSel = h('select', { 'aria-label': 'Sound effect' });
    let sfxInfo = null, sfxKey = null, preview = null;
    const sfxAt = h('input', { type: 'text', value: '0:00.0', 'aria-label': 'Moment in the clip', title: 'Minutes and seconds into the exported clip, like 0:03.5', style: { width: '84px' } });
    const sfxVol = h('select', { 'aria-label': 'Volume' }, [[100, 'Loud'], [70, 'Medium'], [40, 'Quiet']].map(([v, t]) => h('option', { value: v }, t)));
    sfxVol.value = '70';
    const sfxName = (n) => (n.startsWith('custom:') ? 'Mine: ' + n.slice(7) : ((sfxInfo && (sfxInfo.library.find((x) => x.name === n) || {}).label) || n).split(' (')[0]);
    const sfxUrl = (n) => (n.startsWith('custom:') ? mediaUrl('/media/sfxc/' + n.slice(7)) : mediaUrl('/media/sfx/' + n));
    const sfxPlay = (n) => { try { if (preview) preview.pause(); preview = new Audio(sfxUrl(n)); preview.play().catch(() => toast('Could not play it here.', true)); } catch (e) { /* no sound */ } };
    const sfxSave = async (items) => {
      try {
        p.clips[idx] = await api('POST', `/api/projects/${pid}/clips/${idx}/sfx`, { items });
        update(); toast('Saved. Export the clip again to put the sound in the video.');
      } catch (err) { toast(err.message, true); }
    };
    const fillSfxSel = () => {
      if (!sfxInfo) return;
      const keep = sfxSel.value;
      fill(sfxSel, sfxInfo.library.map((x) => h('option', { value: x.name }, x.label)), sfxInfo.custom.map((f) => h('option', { value: 'custom:' + f }, 'Mine: ' + f)));
      if (keep) sfxSel.value = keep;
    };
    const sfxFile = h('input', { type: 'file', accept: '.mp3,.wav,.m4a,.aac,.ogg,.flac', style: { display: 'none' } });
    sfxFile.addEventListener('change', async () => {
      const f = sfxFile.files[0]; sfxFile.value = '';
      if (!f) return;
      try {
        const r = await fetch('/api/sfx?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: f });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || `Upload failed (${r.status})`);
        sfxInfo = d; fillSfxSel(); sfxSel.value = d.name; toast('Added. Pick it from the list.');
      } catch (err) { toast(err.message, true); }
    });
    const framing = {};
    function framingRow(key, label, lo, hi, dflt) {
      const range = h('input', { type: 'range', min: lo, max: hi, step: 1, 'aria-label': label });
      const num = h('input', { type: 'number', min: lo, max: hi, step: 1, class: 'ednum', 'aria-label': label + ' (number)' });
      const set = (v) => {
        v = Math.max(lo, Math.min(hi, Math.round(Number(v))));
        if (!isFinite(v)) return;
        if (v === dflt) delete framing[key]; else framing[key] = v;
        range.value = num.value = v;
        patch({ framing });
      };
      range.addEventListener('input', () => set(range.value));
      num.addEventListener('change', () => set(num.value));
      const reset = h('button', { class: 'btn icon ghost small', title: "Back to the project's own value", onclick: () => set(dflt) }, '↺');
      return { key, dflt, show: () => { const v = framing[key] === undefined ? dflt : framing[key]; range.value = v; num.value = v; }, el: h('div', { class: 'edrow' }, h('label', {}, label), h('div', { class: 'edctl' }, range, num, reset)) };
    }
    const fFaceZoom = framingRow('face_zoom', 'Zoom the face in or out', 50, 250, 100);
    const fGameZoom = framingRow('game_zoom', 'Zoom the gameplay in or out', 100, 250, 100);
    const fGameX = framingRow('game_x', 'Move the gameplay left or right', -50, 50, 0);
    const fGameY = framingRow('game_y', 'Move the gameplay up or down', -50, 50, 0);
    const fWholeTog = toggle('Show the whole gameplay picture (not cropped where the face sits)', false, (v) => { if (v) framing.game_whole = 1; else delete framing.game_whole; patch({ framing }); });
    const framingRows = [fFaceZoom, fGameZoom, fGameX, fGameY];
    const framingBox = h('details', { class: 'why' }, h('summary', {}, 'Framing (this clip only)'),
      h('div', { class: 'hint', style: { margin: '6px 0' } }, 'Fix the zoom and position for just this clip, for example to see the car better, or zoom out so the face is not so close.'),
      framingRows.map((r) => r.el), fWholeTog,
      h('button', { class: 'btn small ghost', onclick: () => { for (const k of ['face_zoom', 'game_zoom', 'game_x', 'game_y', 'game_whole']) delete framing[k]; patch({ framing }); } }, 'Reset all to the project\'s look'));
    function syncFraming() {
      const c = get();
      Object.assign(framing, c && c.framing ? c.framing : {});
      for (const k of Object.keys(framing)) if (!(c && c.framing && k in c.framing)) delete framing[k];
      framingRows.forEach((r) => r.show());
      fWholeTog.querySelector('input').checked = !!framing.game_whole;
    }
    const sfxBox = h('details', { class: 'why' }, h('summary', {}, 'Sound effects'),
      h('div', { class: 'hint', style: { margin: '6px 0' } }, 'Pick a sound and the moment it should play, then press Add. Play the exported video, pause where you want the sound, and press "Use the video\'s time". Export the clip again to put the sounds in.'),
      sfxList,
      h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center', marginTop: '8px' } },
        sfxSel,
        h('button', { class: 'btn small ghost', title: 'Listen to it', onclick: () => sfxSel.value && sfxPlay(sfxSel.value) }, icon('play', 13), 'Listen'),
        h('span', { class: 'hint', style: { margin: 0 } }, 'at'), sfxAt,
        h('button', { class: 'btn small ghost', title: 'Use the time the video above is paused at', onclick: () => { const v = phone.querySelector('video'); if (v) sfxAt.value = fmtClock(v.currentTime); else toast('Export the clip first, then pause its video where you want the sound.', true); } }, 'Use the video\'s time'),
        sfxVol,
        h('button', { class: 'btn small primary', onclick: () => {
          const at = parseClock(sfxAt.value);
          if (at == null) return toast('Write the moment like 0:03.5', true);
          if (!sfxSel.value) return toast('Pick a sound first.', true);
          sfxSave([...((get() || {}).sfx || []), { name: sfxSel.value, at, vol: Number(sfxVol.value) }]);
        } }, icon('check', 14), 'Add'),
        h('button', { class: 'btn small ghost', onclick: () => sfxFile.click() }, icon('upload', 13), 'Add my own sound'), sfxFile));
    const summarySfx = sfxBox.querySelector('summary');
    sfxBox.addEventListener('toggle', async () => {
      if (sfxBox.open && !sfxInfo) { try { sfxInfo = await api('GET', '/api/sfx'); fillSfxSel(); update(); } catch (err) { toast(err.message, true); } }
    });
    // description + hashtags to paste when posting
    const postSel = h('select', { 'aria-label': 'Platform' }, POST_PLATFORMS.map(([v, t]) => h('option', { value: v }, t)));
    postSel.value = 'shorts';
    const postTitle = h('input', { type: 'text', maxlength: 100, 'aria-label': 'Title', placeholder: 'Title (YouTube Shorts)' });
    const postDesc = h('textarea', { class: 'multi', rows: 4, maxlength: 1500, 'aria-label': 'Post description', spellcheck: 'true', placeholder: 'Press "Write" and a description appears here.' });
    const postTags = h('input', { type: 'text', 'aria-label': 'Hashtags', placeholder: '#hashtags' });
    const postKw = h('textarea', { class: 'multi', rows: 3, 'aria-label': 'YouTube tags', spellcheck: 'false', placeholder: 'Tags for YouTube Studio, separated by commas (Shorts only)' });
    const postHint = h('div', { class: 'hint' });
    const isShorts = () => postSel.value === 'shorts';
    const showShorts = () => { postTitle.style.display = postKw.style.display = isShorts() ? '' : 'none'; };
    postSel.addEventListener('change', showShorts);
    const postAll = () => [isShorts() ? postTitle.value.trim() : '', postDesc.value.trim(), postTags.value.trim()].filter(Boolean).join('\n\n');
    const savePost = async () => {
      try {
        p.clips[idx] = await api('POST', `/api/projects/${pid}/clips/${idx}/post`, { title: postTitle.value, description: postDesc.value, hashtags: postTags.value, tags: postKw.value, platform: postSel.value });
        update(); toast('Saved.');
      } catch (err) { toast(err.message, true); }
    };
    const postBox = h('details', { class: 'why post' }, h('summary', {}, 'Post text'),
      h('div', { class: 'field', style: { margin: '8px 0' } }, postSel), postTitle, postDesc,
      h('div', { style: { marginTop: '8px' } }, postTags), h('div', { style: { marginTop: '8px' } }, postKw), postHint,
      h('div', { style: { display: 'flex', gap: '8px', marginTop: '8px', flexWrap: 'wrap' } },
        h('button', { class: 'btn small primary', onclick: () => writePosts([idx], postSel.value) }, icon('sparkle', 14), 'Write'),
        h('button', { class: 'btn small', onclick: async () => {
          const text = postAll();
          if (!text) return toast('Nothing to copy yet. Press Write first.', true);
          toast(await copyText(text) ? 'Copied. Paste it into your post.' : 'Could not copy. Select the text and copy it by hand.', false);
        } }, icon('copy', 14), 'Copy'),
        h('button', { class: 'btn small', onclick: async () => {
          if (!postKw.value.trim()) return toast('No tags yet. Press Write first.', true);
          toast(await copyText(postKw.value.trim()) ? 'Tags copied. Paste them into the Tags box in YouTube Studio.' : 'Could not copy the tags.', false);
        } }, icon('copy', 14), 'Copy tags'),
        h('button', { class: 'btn small ghost', onclick: savePost }, icon('check', 14), 'Save my edits')));
    // caption files and the cover image
    const extraLinks = h('div', { class: 'links' });
    const extras = h('details', { class: 'why' }, h('summary', {}, 'Caption file and cover image'), extraLinks);
    let extraKey = '';
    const tags = h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' } });
    const actions = h('div', { class: 'actions' });
    const errEl = h('div', { class: 'hint', style: { color: 'var(--bad)', display: 'none', overflowWrap: 'anywhere' } });
    let mediaKey = '', actionKey = '', whyKey = '', postKey = null, pctEl = null;

    async function patch(body) {
      try {
        const c = await api('POST', `/api/projects/${pid}/clips/${idx}`, body);
        p.clips[idx] = c; update();
        if (capEdit.open) loadCaps(); else capLoaded = false;
      } catch (e) { toast(e.message, true); update(true); }
    }
    titleIn.addEventListener('change', () => patch({ title: titleIn.value }));
    hookIn.addEventListener('change', () => patch({ hook: hookIn.value }));
    screenIn.addEventListener('change', () => patch({ screen_text: screenIn.value }));
    const commitTimes = () => {
      const s = parseClock(startIn.value), e = parseClock(endIn.value);
      if (s == null || e == null) { toast('Use a time like 1:23 or 83.5', true); return update(true); }
      patch({ start: s, end: e });
    };
    startIn.addEventListener('change', commitTimes); endIn.addEventListener('change', commitTimes);

    const exportBtn = (label, primary) => h('button', { class: 'btn small' + (primary ? ' primary' : ''), onclick: async () => {
      try { p = await api('POST', `/api/projects/${pid}/export`, { indexes: [idx] }); paint(); } catch (e) { toast(e.message, true); }
    } }, icon('download', 15), label);
    const previewBtn = () => h('button', { class: 'btn small ghost', onclick: () => previewSource(pid, get(), idx) }, icon('play', 14), 'Preview cut');
    const removeBtn = () => h('button', { class: 'btn small ghost danger', title: 'Remove this clip', 'aria-label': 'Remove this clip', onclick: async () => {
      if (!confirm('Remove this clip? Its exported video is deleted too.')) return;
      try { p = await api('DELETE', `/api/projects/${pid}/clips/${idx}`); paint(); } catch (e) { toast(e.message, true); }
    } }, icon('trash', 14));
    const rewriteBtn = () => h('button', { class: 'btn small ghost', title: 'Have the AI write a new title and hook for this clip', onclick: () => writeText([idx]) }, icon('sparkle', 14), 'New title');

    function update(force) {
      const c = get();
      if (!c) return;
      rank.textContent = '#' + (idx + 1);
      pickBox.checked = selected.has(c.uid);
      dur.textContent = fmtDur(c.end - c.start);
      const manual = c.scorer === 'manual';
      ring.style.setProperty('--v', manual ? 0 : Math.round(c.score));
      ring.style.setProperty('--c', scoreColor(c.score));
      ringNum.textContent = manual ? '—' : Math.round(c.score);
      ringLabel.textContent = manual ? 'Yours' : 'Score';
      setVal(titleIn, c.title || ''); setVal(hookIn, c.hook || ''); setVal(screenIn, c.screen_text || '');
      requestAnimationFrame(() => { autosize(titleIn); autosize(hookIn); autosize(screenIn); });
      setVal(startIn, fmtClock(c.start)); setVal(endIn, fmtClock(c.end)); setVal(layoutSel, c.reframe || ''); syncMusicSel(); syncFraming();
      const ck = CAMPS.sig + '|' + (p.export.campaign || '');
      if (campKey !== ck) {
        campKey = ck;
        const pc = campById(p.export.campaign);
        fill(campSel, [['', `Project default: ${pc ? pc.name : 'none'}`], ['none', 'Not a campaign clip'], ...CAMPS.list.map((x) => [x.id, x.name])].map(([v, t]) => h('option', { value: v }, t)));
      }
      setVal(campSel, c.campaign || '');
      paintCampaign(c);
      if (force) { startIn.value = fmtClock(c.start); endIn.value = fmtClock(c.end); }

      // media area
      const poster = mediaUrl(`/media/${pid}/thumb`, { s: c.start });
      if (c.render === 'done' && c.file) {
        const k = 'done|' + c.file;
        if (mediaKey !== k) {
          mediaKey = k; pctEl = null;
          phone.replaceChildren(rank, dur, h('video', { controls: true, playsinline: true, preload: 'metadata', poster: mediaUrl(`/media/${pid}/clipthumb/${idx}`, { v: c.file }), src: mediaUrl(`/media/${pid}/clip/${idx}`, { v: c.file }) }));
        }
      } else {
        const k = `thumb|${c.start}|${c.render}`;
        if (mediaKey !== k) {
          mediaKey = k;
          let over;
          if (c.render === 'queued' || c.render === 'rendering') {
            pctEl = h('b', { class: 'pctlabel' });
            over = h('div', { class: 'over' }, h('span', { class: 'spinner' }), pctEl, h('span', {}, c.render === 'queued' ? 'Waiting...' : 'Exporting'));
          } else if (c.render === 'error') {
            pctEl = null;
            over = h('div', { class: 'over' }, icon('alert', 24), h('span', {}, 'Export failed'));
          } else {
            pctEl = null;
            over = h('div', { class: 'over light' }, h('button', { class: 'btn icon', style: { borderRadius: '50%', width: '46px', height: '46px', background: 'rgba(255,255,255,.18)', backdropFilter: 'blur(6px)' }, onclick: () => previewSource(pid, get(), idx), 'aria-label': 'Preview the cut' }, icon('play', 20)));
          }
          phone.replaceChildren(h('img', { src: poster, alt: '', onerror: (e) => e.target.remove() }), rank, dur, over);
        }
        if (pctEl) pctEl.textContent = Math.round((c.pct || 0) * 100) + '%';
      }

      // tags + actions
      const akey = [c.render, c.stale, c.file, c.error, c.captions_edited, c.tightened, c.saved_to, c.copy_error, JSON.stringify(c.youtube || ''), ytState(c.uid)].join('|');
      if (actionKey !== akey) {
        actionKey = akey;
        const busy = c.render === 'queued' || c.render === 'rendering';
        fill(tags,
          c.stale ? h('span', { class: 'tag warn' }, 'Edited: export again to apply') : null,
          c.captions_edited ? h('span', { class: 'tag' }, 'Captions edited') : null,
          c.saved_to ? h('span', { class: 'tag good', title: c.saved_to }, 'Copied to your folder') : null,
          c.copy_error ? h('span', { class: 'tag bad', title: c.copy_error }, 'Copy to folder failed') : null,
          ytActive(ytJobs.get(c.uid)) ? h('span', { class: 'tag' }, h('span', { class: 'spinner', style: { width: '11px', height: '11px', borderWidth: '2px' } }), ytJobs.get(c.uid).state === 'queued' ? 'Waiting to upload' : `Uploading to YouTube ${ytPct(ytJobs.get(c.uid))}%`) : null,
          c.youtube ? h('a', { class: 'tag ' + (c.youtube.restricted ? 'warn' : 'good'), href: c.youtube.url, target: '_blank', rel: 'noopener',
            title: c.youtube.restricted ? 'YouTube kept this video private because Google has not reviewed WantedClip yet. Open YouTube Studio and set it to Public.' : 'Open it on YouTube' }, 'On YouTube · ' + ytWhen(c.youtube)) : null,
          c.youtube && c.youtube.restricted ? h('a', { class: 'tag', href: c.youtube.studio, target: '_blank', rel: 'noopener' }, 'Open in Studio') : null,
          c.render === 'done' && c.tightened > 0 ? h('span', { class: 'tag', title: 'Ums and long pauses were cut out' }, `Tightened: ${c.tightened.toFixed(1)}s shorter`) : null,
          c.render === 'done' && !c.stale ? h('span', { class: 'tag good' }, icon('check', 13), 'Exported' + (c.layout ? ' · ' + ({ face: 'face-tracked', action: 'followed the action', fit: 'blurred fit', letterbox: 'whole screen', squash: 'squeezed to fit', facecam: 'game + facecam', facecam_up: 'facecam + game', center: 'centered' }[c.layout] || c.layout) : '')) : null,
          c.render === 'error' ? h('span', { class: 'tag bad', title: c.error }, 'Export failed') : null);
        actions.replaceChildren();
        if (busy) actions.append(h('button', { class: 'btn small', disabled: true }, 'Exporting...'));
        else if (c.render === 'done') actions.append(
          h('a', { class: 'btn small' + (c.stale ? '' : ' primary'), href: mediaUrl(`/media/${pid}/clip/${idx}`, { dl: 1 }), download: '' }, icon('download', 15), 'Download'),
          p.edit ? h('a', { class: 'btn small', href: '#/video/' + p.edit.id, title: 'Change this video in the video editor (then export it and add it to your clips again)' }, icon('scissors', 15), 'Open the edit') : exportBtn('Re-export', c.stale), isPublic() || !VE || p.edit ? null : h('button', { class: 'btn small', title: 'Open this clip in the video editor to cut, join and change it by hand', onclick: (e) => openInVideoEditor(pid, idx, e.currentTarget) }, icon('scissors', 15), 'Video editor'), isPublic() ? null : h('button', { class: 'btn small', title: 'Upload this clip to your YouTube channel with its title, description and tags', onclick: () => youtubeDialog([idx]) }, icon('upload', 15), 'YouTube'), previewBtn(), rewriteBtn(), removeBtn());
        else actions.append(exportBtn(c.render === 'error' ? 'Try again' : 'Export clip', true), previewBtn(), rewriteBtn(), removeBtn());
      }
      errEl.textContent = c.render === 'error' ? (c.error || 'Export failed.') : '';
      errEl.style.display = errEl.textContent ? '' : 'none';

      // caption file and cover image
      const ek = [c.render, c.file].join('|');
      if (extraKey !== ek) {
        extraKey = ek;
        const link = (label, path, q, title) => h('a', { class: 'btn small', href: mediaUrl(`/media/${pid}/clip/${idx}/${path}`, q), download: '', title }, icon('download', 14), label);
        fill(extraLinks,
          link('Captions (.srt)', 'captions', { fmt: 'srt' }, 'For editing apps and most platforms'),
          link('Captions (.vtt)', 'captions', { fmt: 'vtt' }, 'For web video players'),
          c.render === 'done' ? link('Cover image (.jpg)', 'cover', { dl: 1 }, 'A frame from the clip, with the hook title on it')
            : h('span', { class: 'hint' }, 'Export the clip to get a cover image.'));
      }

      // sound effects
      const skey = JSON.stringify(c.sfx || []) + (sfxInfo ? '1' : '0');
      if (sfxKey !== skey) {
        sfxKey = skey;
        summarySfx.textContent = (c.sfx || []).length ? `Sound effects (${c.sfx.length})` : 'Sound effects';
        fill(sfxList, (c.sfx || []).map((e, n) => h('div', { class: 'moment' },
          h('b', {}, sfxName(e.name)), h('span', { class: 'hint', style: { margin: 0 } }, `at ${fmtClock(e.at)} · ${e.vol}%`),
          h('button', { class: 'btn small ghost', onclick: () => sfxPlay(e.name) }, icon('play', 13)),
          h('button', { class: 'btn small ghost danger', 'aria-label': 'Remove this sound', onclick: () => sfxSave(c.sfx.filter((_, k) => k !== n)) }, icon('trash', 13)))));
      }

      // post text
      const post = c.post || {};
      const pkey = JSON.stringify(post);
      if (postKey !== pkey) {
        postKey = pkey;
        setVal(postDesc, post.description || ''); setVal(postTags, (post.hashtags || []).join(' '));
        setVal(postTitle, post.title || ''); setVal(postKw, (post.tags || []).join(', '));
        if (post.platform && document.activeElement !== postSel) postSel.value = post.platform;
        showShorts();
        postHint.textContent = !c.post ? '' : post.edited ? 'Your edited version.' : post.ai ? 'Written by the AI. Check it before you post.' : 'Basic version made from the clip words. Add a Groq key in Settings for better ones.';
      }

      // why
      const wkey = [c.reason, JSON.stringify(c.scores)].join('|');
      if (whyKey !== wkey) {
        whyKey = wkey;
        const subs = ['hook', 'flow', 'value', 'trend'].filter((k) => c.scores && c.scores[k] != null);
        fill(why, h('summary', {}, 'Why this clip?'),
          c.reason ? h('p', {}, c.reason) : null,
          subs.map((k) => h('div', { class: 'sub' }, h('span', {}, k[0].toUpperCase() + k.slice(1)), h('div', { class: 'b' }, h('i', { style: { width: Math.max(0, Math.min(100, c.scores[k])) + '%' } })), h('span', {}, Math.round(c.scores[k])))),
          !subs.length && !c.reason ? h('p', {}, 'Picked by the basic scorer (pace, pauses, hook words).') : null);
      }
    }

    const root = h('article', { class: 'clip' }, pick, phone,
      h('div', { class: 'cbody' },
        h('div', { class: 'crow' },
          h('div', { class: 'ring-wrap' }, ring, ringLabel),
          h('div', { class: 'titles' }, titleIn, hookIn, screenIn)),
        h('div', { class: 'times' },
          h('div', { class: 'tf' }, h('div', { class: 'lab' }, 'Start'), startIn),
          h('div', { class: 'tf' }, h('div', { class: 'lab' }, 'End'), endIn),
          h('div', { class: 'tf', style: { width: '240px' } }, h('div', { class: 'lab' }, 'Layout'), layoutSel),
          h('div', { class: 'tf', style: { width: '220px' } }, h('div', { class: 'lab' }, 'Music'), musicSel),
          h('div', { class: 'tf', style: { width: '240px' } }, h('div', { class: 'lab' }, 'Campaign'), campSel)),
        why, campBox, framingBox, capEdit, sfxBox, postBox, extras, tags, errEl, actions));
    return { root, update };
  }

  function paint() { paintHead(); paintStatus(); paintToolbar(); paintCards(); }

  // Chrome slows or freezes timers in background tabs: catch up the moment this tab is shown again
  const onVisible = () => { if (!document.hidden) tick(); };

  async function tick() {
    if (dead || busyFetch || !p) return;
    if (!running(p) && !p.clips.some((c) => c.render === 'queued' || c.render === 'rendering')) return;
    busyFetch = true;
    try {
      const next = await api('GET', '/api/projects/' + pid);
      if (!dead) {
        p = next; paint();
        if (moreFrom != null && p.status === 'ready') {
          const added = p.clips.length - moreFrom; moreFrom = null;
          if (p.error) toast(p.error, true);
          else toast(added > 0 ? `Found ${added} more clip${added > 1 ? 's' : ''}.` : 'No new moments found. Try different words in the box.');
        }
      }
    }
    catch (e) { /* server busy; try next tick */ }
    busyFetch = false;
  }

  return {
    root,
    async start() {
      try { p = await api('GET', '/api/projects/' + pid); await loadCampaigns(); }
      catch (e) { root.replaceChildren(h('div', { class: 'err' }, icon('alert', 22), h('div', {}, h('p', {}, e.message), h('a', { class: 'btn small', href: '#/projects' }, 'Back to projects')))); return; }
      paint();
      loadBrand();
      timer = setInterval(tick, 1000);
      document.addEventListener('visibilitychange', onVisible);
      watchUploads();
    },
    destroy() { dead = true; stopSong(); clearInterval(timer); clearInterval(ytWatch); ytWatch = null; document.removeEventListener('visibilitychange', onVisible); },
  };
}

function previewSource(pid, clip, idx) {
  // First try the original video. If the browser cannot play it (a stream recording is an MPEG-TS file, some downloads are .mkv or
  // HEVC), ask the app for a small playable copy of just this clip.
  let usingCopy = false;
  const v = h('video', { controls: true, playsinline: true, src: mediaUrl(`/media/${pid}/source`) });
  const note = h('div', { class: 'hint', style: { marginTop: '10px' } }, 'This is the original video, not cropped or captioned. Export the clip to see the final version.');
  v.addEventListener('loadedmetadata', () => { if (!usingCopy) v.currentTime = clip.start; v.play().catch(() => {}); });
  v.addEventListener('timeupdate', () => { if (!usingCopy && v.currentTime >= clip.end) v.currentTime = clip.start; });
  v.addEventListener('ended', () => { if (usingCopy) { v.currentTime = 0; v.play().catch(() => {}); } });
  v.addEventListener('error', () => {
    if (usingCopy || idx == null) { note.textContent = "Your browser can't play this video format, so there's no preview. Exporting still works."; return; }
    usingCopy = true;
    note.textContent = 'Preparing a preview of this clip (a few seconds) ...';
    v.src = mediaUrl(`/media/${pid}/clip-preview/${idx}`);
    v.addEventListener('loadeddata', () => { note.textContent = 'This is the original video, not cropped or captioned. Export the clip to see the final version.'; }, { once: true });
  });
  const m = openModal(h('div', {}, h('div', { class: 'mhead' }, h('h2', {}, 'Preview the cut'), h('button', { class: 'btn icon ghost', onclick: () => m.close() }, icon('x'))), v, note), { wide: true, onClose: () => { v.pause(); v.removeAttribute('src'); v.load(); } });
}

/* ------------------------------------------------------------------ downloader */
// A website that can save a YouTube video as a file when the app's own download fails. Then drag the file into the app.
const BACKUP_SITE = 'https://ytdown.com/';
function backupButtons(url) {
  return [
    h('a', { class: 'btn small', href: BACKUP_SITE, target: '_blank', rel: 'noopener', title: 'Opens another site that can save the video as a file. Then drag the file into the app.' }, icon('download', 14), 'Get it on YTDown instead'),
    url ? h('button', { class: 'btn small', onclick: () => { try { navigator.clipboard.writeText(url); toast('Link copied. Paste it into YTDown, then drag the saved file into the app.'); } catch (e) { toast('Could not copy. Select the link and copy it yourself.', true); } } }, 'Copy the link') : null,
  ];
}
const DL_QUALITIES = [['best', 'Best quality (up to 1080p video)'], ['720', 'Smaller (720p video)'], ['480', 'Smallest (480p video)'], ['audio', 'Sound only (mp3)']];
function downloadView() {
  let dead = false, timer = null, items = [], folder = '';
  const root = h('div', { class: 'page' });
  const links = h('textarea', { class: 'multi', rows: 3, placeholder: 'Paste one or more YouTube links, one per line', 'aria-label': 'Links to download' });
  const quality = selectField('Quality', DL_QUALITIES, 'best', () => {});
  const length = selectField('If it is a live stream, record for', [[5, '5 minutes'], [10, '10 minutes'], [30, '30 minutes'], [60, '1 hour'], [120, '2 hours'], [0, 'Until I press Stop']], 30, () => {}, 'Live streams are recorded as they happen. You can then make clips from the recording.');
  const list = h('div');
  const go = h('button', { class: 'btn primary', id: 'dl-go', onclick: async () => {
    const urls = links.value.split(/\s+/).filter(Boolean);
    if (!urls.length) return toast('Paste a link first.', true);
    try {
      const r = await api('POST', '/api/downloads', { urls, quality: quality.querySelector('select').value, minutes: Number(length.querySelector('select').value) });
      items = r.items; links.value = ''; paint(); toast('Downloading...');
    } catch (e) { toast(e.message, true); }
  } }, icon('download', 17), 'Download');
  async function load() { try { const r = await api('GET', '/api/downloads'); items = r.items; folder = r.folder; paint(); } catch (e) { fill(list, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message))); } }
  const fmtSize = (b) => (b > 1e9 ? (b / 1e9).toFixed(1) + ' GB' : (b / 1e6).toFixed(1) + ' MB');
  function row(it) {
    const active = it.status === 'queued' || it.status === 'downloading';
    const bar = h('div', { class: 'bar' }, h('i', { style: { width: Math.round((it.progress || 0) * 100) + '%' } }));
    const status = it.status === 'done' ? h('span', { class: 'tag good' }, icon('check', 13), `Done · ${fmtSize(it.size)}`)
      : it.status === 'error' ? h('span', { class: 'tag bad' }, 'Failed')
        : it.status === 'cancelled' ? h('span', { class: 'tag' }, 'Cancelled') : h('span', { class: 'tag' }, it.message || 'Waiting...');
    return h('div', { class: 'dl-item' },
      h('div', { class: 't' }, it.live ? h('span', { class: 'tag bad', style: { marginRight: '8px' } }, 'LIVE') : null, it.title || it.url), h('div', { class: 'u' }, it.url + '  ·  ' + (DL_QUALITIES.find(([k]) => k === it.quality) || ['', it.quality])[1]),
      active ? bar : null, h('div', {}, status),
      it.status === 'error' ? h('div', { class: 'hint', style: { color: 'var(--bad)' } }, it.error) : null,
      h('div', { class: 'dl-actions' },
        ...(it.status === 'error' ? backupButtons(it.url) : []),
        it.status === 'done' && it.quality !== 'audio' ? h('button', { class: 'btn small primary', onclick: async () => {
          try { const p = await api('POST', '/api/projects', { path: it.path, title: it.title, options: {} }); location.hash = '#/p/' + p.id; } catch (e) { toast(e.message, true); }
        } }, icon('scissors', 14), 'Make clips from this') : null,
        it.status === 'done' && !isPublic() ? h('button', { class: 'btn small', title: 'Take the whole sound of this download into your music (Music page)', onclick: async (e) => {
          e.target.disabled = true;
          try { await api('POST', `/api/downloads/${it.id}/music`, {}); toast('Added to your music. Find it on the Music page.'); } catch (err) { toast(err.message, true); }
          e.target.disabled = false;
        } }, icon('music', 14), 'Use as music') : null,
        it.status === 'done' ? h('a', { class: 'btn small', href: mediaUrl(`/media/downloads/${it.id}/file`), download: '' }, icon('download', 14), 'Save a copy') : null,
        it.status === 'done' && !isPublic() ? h('button', { class: 'btn small', onclick: () => api('POST', `/api/downloads/${it.id}/open-folder`, {}).catch((e) => toast(e.message, true)) }, icon('folder', 14), 'Show in folder') : null,
        active && it.live ? h('button', { class: 'btn small primary', title: 'Stop recording and keep what has been recorded', onclick: () => api('POST', `/api/downloads/${it.id}/stop`, {}).catch((e) => toast(e.message, true)) }, 'Stop and keep') : null,
        active ? h('button', { class: 'btn small', title: it.live ? 'Stop and throw the recording away' : '', onclick: () => api('POST', `/api/downloads/${it.id}/cancel`, {}).catch((e) => toast(e.message, true)) }, 'Cancel') : null,
        !active ? h('button', { class: 'btn small ghost danger', title: 'Remove from the list' + (it.status === 'done' ? ' and delete the file' : ''), onclick: async () => {
          if (it.status === 'done' && !confirm('Remove this from the list and delete the downloaded file?')) return;
          try { const r = await api('DELETE', `/api/downloads/${it.id}` + (it.status === 'done' ? '?file=1' : '')); items = r.items; paint(); } catch (e) { toast(e.message, true); }
        } }, icon('trash', 14), 'Remove') : null));
  }
  function paint() {
    fill(list, items.length ? items.map(row) : h('div', { class: 'empty' }, 'Nothing downloaded yet. Paste a link above.'));
  }
  root.append(
    h('div', { class: 'section-title' }, h('h2', {}, 'Downloader')),
    h('p', { class: 'hint' }, 'Save a video (or just its sound) from a link to this computer. Nothing is clipped until you choose "Make clips". Private, members-only and age-restricted videos can\'t be downloaded.'),
    h('div', { class: 'card', style: { padding: '16px', display: 'grid', gap: '12px' } }, links, quality, length, h('div', {}, go)),
    h('div', { class: 'section-title' }, h('h2', {}, 'Your downloads')), h('div', { class: 'card', style: { padding: '4px 16px' } }, list));
  return {
    root,
    async start() {
      await load();
      timer = setInterval(() => { if (!dead && (document.hidden === false) && items.some((i) => i.status === 'queued' || i.status === 'downloading')) load(); }, 1000);
    },
    destroy() { dead = true; clearInterval(timer); },
  };
}


/* ------------------------------------------------------------------ streams (watch a channel, it clips live) */
const BUILDUPS = [[15, '15 seconds'], [30, '30 seconds'], [60, '1 minute'], [120, '2 minutes'], [300, '5 minutes']];
function backLine(w) {
  const b = w.back || { state: 'off' };
  if (!w.lookback || b.state === 'off') return null;
  if (b.state === 'rewinding') return h('div', { class: 'hint' }, `${b.text} ${b.pct}%`);
  if (b.state === 'failed' || b.state === 'unavailable') return h('div', { class: 'hint warn' }, b.text);
  return h('div', { class: 'hint' }, b.text);
}
function chatLine(w) {
  const c = w.chat || { state: 'none', count: 0 };
  if (!['recording', 'stopped', 'error'].includes(w.status) || c.state === 'none') return null;
  const n = c.count || 0;
  if (c.state === 'missing') return h('div', { class: 'hint warn' }, 'Not reading chat: ' + c.text + ' The recording carries on without it.');
  if (c.state === 'failed' || c.state === 'retrying') return h('div', { class: 'hint warn' }, 'Chat is not connected. ' + c.text + (n ? ` (${n} messages read so far)` : ''));
  if (w.status === 'recording' && c.state === 'connected' && n === 0 && w.elapsed > 120) return h('div', { class: 'hint warn' }, 'Chat is connected but no messages have come through yet.');
  return h('div', { class: 'hint' }, w.status === 'recording' && c.state === 'connecting' ? 'Connecting to the chat ...' : `Chat: ${n.toLocaleString()} message${n === 1 ? '' : 's'} read`);
}
const LOOKBACKS = [[0, 'Off: only from now on'], [15, 'The last 15 minutes (quick)'], [60, 'The last hour (big download)'], [180, 'The last 3 hours (big download)'], [1000, 'The whole stream (biggest download)']];
function chime(kind) {
  /* a short sound so you do not have to watch the page: two rising notes for a clip, two low ones for a recording that dropped */
  try {
    if (localStorage.getItem('wc-sound') === '0') return;
    const ctx = chime.ctx || (chime.ctx = new (window.AudioContext || window.webkitAudioContext)());
    if (ctx.state === 'suspended') ctx.resume();
    (kind === 'drop' ? [[330, 0], [247, 0.25]] : [[660, 0], [880, 0.15]]).forEach(([f, at]) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = 'sine'; o.frequency.value = f; g.gain.setValueAtTime(0.0001, ctx.currentTime + at);
      g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + at + 0.28);
      o.connect(g); g.connect(ctx.destination); o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + 0.3);
    });
  } catch (e) { /* no sound is fine */ }
}
const STREAM_STATUS = { retrying: ['Could not record: trying again', 'bad'], waiting: ['Waiting for it to go live...', ''], recording: ['Recording and watching chat', 'good'], stopping: ['Finishing up...', ''], stopped: ['Stopped', ''], error: ['Problem', 'bad'] };
/* ------------------------------------------------------------------ what each layout looks like */
const layoutThumbs = new Map();
async function layoutThumb(mode) {
  if (!layoutThumbs.has(mode)) {
    layoutThumbs.set(mode, (async () => {
      const r = await fetch('/api/editor/sample-preview', { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
        body: JSON.stringify({ reframe: mode, size: 'small', backdrop: 'blur', hook: false, caption_style: 'none', layout: {}, design: {}, watermark_text: '' }) });
      if (!r.ok) throw new Error('no picture');
      return URL.createObjectURL(await r.blob());
    })());
  }
  return layoutThumbs.get(mode);
}
function openLayoutPicker(current, onPick) {
  const grid = h('div', { class: 'laygrid' });
  const m = openModal(h('div', {},
    h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, 'How each layout looks'), h('div', { class: 'hint' }, 'On a made-up picture: a game with a webcam in the corner. Click one to use it.')),
      h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))), grid), { wide: true });
  for (const [value, name] of REFRAMES) {
    const img = h('img', { alt: name, class: 'laythumb' });
    grid.append(h('button', { class: 'laycard' + (value === current ? ' on' : ''), type: 'button', onclick: () => { m.close(); onPick(value); } },
      h('div', { class: 'layframe' }, img, h('span', { class: 'spinner' })), h('b', {}, name), h('small', {}, REFRAME_HELP[value] || '')));
    layoutThumb(value).then((url) => { img.src = url; img.parentElement.classList.add('ready'); }).catch(() => {});
  }
}
const galleryLink = (get, onPick) => h('button', { class: 'btn ghost small', type: 'button', style: { justifySelf: 'start' }, onclick: () => openLayoutPicker(get(), onPick) }, icon('film', 14), 'See what each looks like');

/* ------------------------------------------------------------------ stream radar */
// Looks for big live streams (a game or tag, streamers you name, or any big stream), tells you, and can start watching them by itself.
function radarBeep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [[880, 0], [1175, 0.16]].forEach(([f, at]) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.connect(g); g.connect(ctx.destination);
      g.gain.setValueAtTime(0.0001, ctx.currentTime + at); g.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + at + 0.28);
      o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + 0.3);
    });
  } catch (e) { /* no sound is fine */ }
}
let radarSeen = null;                                   // the newest alert this page already knows about
async function radarAlerts() {
  if (isPublic() || !(lastStatus && lastStatus.streams)) return;
  try {
    const r = await api('GET', '/api/radar/events?since=' + (radarSeen == null ? 1000000000 : radarSeen));   // the first look only learns where the list is up to
    const fresh = radarSeen == null ? [] : r.events;
    radarSeen = r.last;
    for (const ev of fresh) {
      if (ev.kind === 'live') {
        toast(ev.text, false); radarBeep();
        if ('Notification' in window && Notification.permission === 'granted') {
          const n = new Notification('Stream is live', { body: ev.text });
          n.onclick = () => { window.focus(); location.hash = '#/streams'; };
        }
      } else if (ev.kind === 'watching') toast(ev.text, false);
      else if (ev.kind === 'error') toast(ev.text, true);
    }
  } catch (e) { /* the radar is not available here */ }
}

function radarCard() {
  let st = null, looking = false;
  const save = async (patch) => { try { st = await api('POST', '/api/radar', patch); sync(); } catch (e) { toast(e.message, true); sync(); } };       // a refused change puts the old value back
  const status = h('div', { class: 'hint' });
  const liveList = h('div');
  const eventList = h('div');
  const onBox = toggle('Look for big live streams', false, (v) => save({ on: v }));
  const num = (label, key, hint, step = 100) => {
    const i = h('input', { type: 'number', min: 0, step, 'aria-label': label });
    i.addEventListener('change', () => save({ [key]: Number(i.value) }));
    return { i, el: h('div', { class: 'field' }, h('label', {}, label), i, hint ? h('div', { class: 'hint' }, hint) : null) };
  };
  const text = (label, key, hint, type = 'text', placeholder = '') => {
    const i = h('input', { type, 'aria-label': label, placeholder, autocomplete: 'off' });
    i.addEventListener('change', () => { if (type !== 'password' || i.value.trim()) save({ [key]: i.value }); if (type === 'password') i.value = ''; });
    return { i, el: h('div', { class: 'field' }, h('label', {}, label), i, hint ? h('div', { class: 'hint' }, hint) : null) };
  };
  const pick = (label, key, options, hint) => {
    const f = selectField(label, options, options[0][0], (v) => save({ [key]: Number(v) }), hint);
    return { i: f.querySelector('select'), el: f };
  };
  const kw = text('Words, a game or a tag', 'keywords', 'Put a comma between them. For example: gta 6, valorant, just chatting, irl. "gta 6" also finds GTA VI.');
  const streamers = text('Streamers', 'streamers', 'Names or channel links, with a comma between. For example: kaicenat, xqc. It finds them when they go live, whatever they play (Twitch and YouTube).', 'text', 'kaicenat, xqc');
  const anyOn = toggle('Any big stream, any game, any streamer (needs the free Twitch key below)', false, (v) => save({ anything: v }));
  const minV = num('Alert me from this many viewers', 'min_viewers');
  const every = pick('Look every', 'every', [[2, '2 minutes'], [3, '3 minutes'], [5, '5 minutes'], [10, '10 minutes'], [15, '15 minutes'], [30, '30 minutes']]);
  const maxAuto = pick('Watch at once (by itself)', 'max_auto', [[1, '1 stream'], [2, '2 streams'], [3, '3 streams'], [4, '4 streams'], [6, '6 streams'], [8, '8 streams'], [10, '10 streams'], [12, '12 streams']], 'Each recording takes disk space and internet speed.');
  const hours = pick('Stop each watch after', 'max_hours', [[0, 'Never (until I stop it)'], [2, '2 hours'], [4, '4 hours'], [6, '6 hours'], [8, '8 hours'], [12, '12 hours']], 'Recordings are big: 1 to 2.5 GB an hour.');
  const late = pick('If I am late, clip what I missed', 'lookback', LOOKBACKS, 'The longer choices download the stream from its start first. The live part is clipped meanwhile.');
  const autoOn = toggle('Record big streams by itself (off: it only tells me)', false, (v) => save({ auto_watch: v }));
  const ntfy = text('Alerts on your phone (free, optional)', 'ntfy', 'Install the free ntfy app and subscribe to the same made-up name (like gtaradar-9f3k2x).');
  const alertClips = toggle('Message my phone when a clip is made', true, (v) => save({ alert_clips: v }));
  const alertProblems = toggle('Message my phone when a recording needs me', true, (v) => save({ alert_problems: v }));
  const twId = text('Twitch Client ID', 'twitch_id', '');
  const twSecret = text('Twitch Client Secret', 'twitch_secret', 'Free keys from dev.twitch.tv/console (redirect http://localhost).', 'password');
  const lookBtn = h('button', { class: 'btn small primary', onclick: async () => {
    if (looking) return;
    looking = true; lookBtn.textContent = 'Looking...';
    const before = st ? st.status.last : 0;
    try {
      await api('POST', '/api/radar/check', {});
      for (let n = 0; n < 40; n += 1) {                           // a look can take half a minute
        await new Promise((r) => setTimeout(r, 1500));
        st = await api('GET', '/api/radar'); sync();
        if (st.status.last !== before && !st.status.checking) break;
      }
    } catch (e) { toast(e.message, true); }
    looking = false; lookBtn.textContent = 'Look now';
  } }, 'Look now');
  const allow = h('button', { class: 'btn small', onclick: async () => {
    if (!('Notification' in window)) return toast('This browser can\'t show notifications.', true);
    const r = await Notification.requestPermission();
    toast(r === 'granted' ? 'You will get a notification when a big stream goes live.' : 'Notifications are off.');
  } }, 'Allow alerts');

  const fmtTime = (t) => (t ? new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '');
  function sync() {
    if (!st) return;
    const c = st.settings;
    onBox.querySelector('input').checked = !!c.on;
    autoOn.querySelector('input').checked = !!c.auto_watch;
    anyOn.querySelector('input').checked = !!c.anything;
    alertClips.querySelector('input').checked = c.alert_clips !== false;
    alertProblems.querySelector('input').checked = c.alert_problems !== false;
    const put = (el, v) => { if (document.activeElement !== el) el.value = v; };
    put(kw.i, c.keywords); put(streamers.i, c.streamers); put(minV.i, c.min_viewers); put(every.i, c.every); put(maxAuto.i, c.max_auto); put(hours.i, c.max_hours); put(late.i, c.lookback); put(ntfy.i, c.ntfy); put(twId.i, c.twitch_id);
    twSecret.i.placeholder = c.twitch_secret_set ? 'Saved (type to replace)' : '';
    const s = st.status;
    status.textContent = s.last
      ? `Last look ${fmtTime(s.last)} · YouTube: ${s.youtube || '-'} · Twitch: ${s.twitch || '-'}` + (s.phone ? ` · ${s.phone}` : '')
      : (c.on ? 'Looking for the first time...' : 'Off. Switch it on, or press Look now.');
    fill(liveList, st.live.length ? st.live.map((i) => h('div', { class: 'moment' },
      h('span', { class: 'tag ' + (i.platform === 'twitch' ? '' : 'bad') }, i.platform === 'twitch' ? 'Twitch' : 'YouTube'),
      h('b', {}, i.channel || 'Streamer'), h('span', { class: 'tag ' + (i.big ? 'good' : '') }, i.viewers.toLocaleString() + ' watching'),
      h('span', { class: 'hint', style: { flex: '1 1 220px', margin: 0 } }, i.title),
      i.watching ? h('span', { class: 'tag good' }, icon('check', 13), 'Watching')
        : h('button', { class: 'btn small' + (i.big ? ' primary' : ''), onclick: async () => { try { await api('POST', '/api/radar/watch', { key: i.key }); toast('Watching ' + (i.channel || 'it') + '.'); st = await api('GET', '/api/radar'); sync(); } catch (e) { toast(e.message, true); } } }, 'Watch it')))
      : h('div', { class: 'hint' }, 'No matching live streams yet.'));
    fill(eventList, st.events.slice(0, 6).map((e) => h('div', { class: 'hint', style: { margin: '2px 0' } }, `${fmtTime(e.time)}  ${e.text}`)));
  }
  const el = h('div', { class: 'card', style: { padding: '16px', display: 'grid', gap: '12px', marginBottom: '18px' } },
    h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } }, h('h3', { style: { margin: 0, fontSize: '16px' } }, 'Stream radar'), onBox, h('span', { style: { flex: 1 } }), lookBtn, allow),
    status, h('div', { class: 'radar-live' }, liveList),
    h('div', { class: 'opts' }, kw.el, streamers.el), anyOn,       // what to look for: not folded away, it is the first thing to choose
    h('div', { class: 'opts' }, late.el),                       // not folded away: it decides what Watch it does when you are late
    h('details', { class: 'more' }, h('summary', {}, 'Radar settings'),
      h('div', { class: 'opts', style: { marginTop: '10px' } }, minV.el, every.el, maxAuto.el, hours.el), autoOn,
      h('details', { class: 'more' }, h('summary', {}, 'Phone alerts and Twitch keys'), h('div', { class: 'opts', style: { marginTop: '10px' } }, ntfy.el, twId.el, twSecret.el), h('div', { style: { display: 'grid', gap: '8px', marginTop: '10px' } }, alertClips, alertProblems))),
    eventList);
  return { el, async refresh() { try { st = await api('GET', '/api/radar'); sync(); } catch (e) { status.textContent = e.message; } } };
}

/* ------------------------------------------------------------------ the most watched live streams right now, no words needed */
function topCard() {
  let busy = false, shown = false;
  const out = h('div', { style: { display: 'grid', gap: '8px' } });
  const which = h('select', { 'aria-label': 'Which site', style: { width: 'auto', flex: '0 0 auto' } }, h('option', { value: 'all' }, 'Twitch and YouTube'), h('option', { value: 'twitch' }, 'Twitch only'), h('option', { value: 'youtube' }, 'YouTube only'));
  let last = null;
  function paint() {
    if (!last) return;
    const rows = last.items.filter((i) => which.value === 'all' || i.platform === which.value);
    const parts = last.problems.map((p) => h('div', { class: 'hint' }, p));
    if (!rows.length) parts.push(h('div', { class: 'hint' }, 'Nothing came back. Press Refresh in a minute.'));
    rows.forEach((i, n) => parts.push(h('div', { class: 'moment' },
      h('b', { style: { minWidth: '22px' } }, String(n + 1)),
      h('span', { class: 'tag ' + (i.platform === 'twitch' ? '' : 'bad') }, i.platform === 'twitch' ? 'Twitch' : 'YouTube'),
      h('b', {}, i.channel || 'Streamer'), h('span', { class: 'tag good' }, (i.viewers || 0).toLocaleString() + ' watching'),
      i.game ? h('span', { class: 'tag' }, i.game) : null,
      h('span', { class: 'hint', style: { flex: '1 1 220px', margin: 0 } }, i.title),
      i.watching ? h('span', { class: 'tag good' }, icon('check', 13), 'Watching')
        : h('button', { class: 'btn small primary', title: 'Records it and clips the moments by itself', onclick: async (e) => {
          const b = e.currentTarget; b.disabled = true;
          try { await api('POST', '/api/streamer/watch', { url: i.url, name: i.channel }); toast('Watching ' + (i.channel || 'it') + ' now. Its clips appear under Clips.'); i.watching = true; paint(); }
          catch (err) { toast(err.message, true); b.disabled = false; }
        } }, 'Watch live'))));
    fill(out, parts);
  }
  async function load(fresh) {
    if (busy) return;
    busy = true; go.disabled = true; go.textContent = 'Looking...';
    if (!shown) fill(out, h('div', { class: 'hint' }, 'Getting the biggest live streams... this takes a few seconds.'));
    try { last = await api('GET', '/api/radar/top' + (fresh ? '?fresh=1' : '')); shown = true; paint(); } catch (e) { fill(out, h('div', { class: 'err' }, e.message)); }
    busy = false; go.disabled = false; go.textContent = shown ? 'Refresh' : 'Show them';
  }
  const go = h('button', { class: 'btn small primary', onclick: () => load(shown) }, 'Show them');
  which.addEventListener('change', paint);
  const el = h('div', { class: 'card', style: { padding: '16px', display: 'grid', gap: '10px', marginBottom: '18px' } },
    h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } }, h('h3', { style: { margin: 0, fontSize: '16px', flex: '1 1 auto' } }, 'Most watched right now'), which, go),
    h('div', { class: 'hint', style: { margin: 0 } }, 'The live streams with the most viewers on Twitch and YouTube, any game, any streamer. No searching. Press Watch live to record one and clip it.'),
    out);
  return { el };
}

/* ------------------------------------------------------------------ find a streamer: live now, streamed lately, posted lately */
function streamerCard() {
  let busy = false;
  const q = h('input', { type: 'text', maxlength: 120, placeholder: 'A streamer\'s name or channel link, e.g. kaicenat', 'aria-label': 'Streamer to look up', autocomplete: 'off' });
  const out = h('div', { style: { display: 'grid', gap: '8px' } });
  const ago = (t) => {
    const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
    return m < 2 ? 'just now' : m < 60 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago';
  };
  const length = (s) => (s ? fmtDur(s) : '');
  const note = (text, bad) => fill(out, h('div', { class: bad ? 'err' : 'hint' }, text));
  function row(i, r) {
    const kind = i.kind === 'live' ? ['LIVE now', 'bad'] : i.kind === 'stream' ? ['Past stream', ''] : ['Video', ''];
    const bits = [i.kind === 'live' ? (i.views != null ? i.views.toLocaleString() + ' watching' : '') : (i.ts ? ago(i.ts) : 'date unknown'), length(i.seconds), i.kind !== 'live' && i.views != null ? i.views.toLocaleString() + ' views' : ''].filter(Boolean).join(' · ');
    const go = h('button', { class: 'btn small' + (i.recent ? ' primary' : ''), title: i.kind === 'live' ? 'Records it and clips the moments by itself (and what you missed, as set under the radar)' : 'Downloads it, finds the best moments and makes clips',
      onclick: async (e) => {
        const b = e.currentTarget; b.disabled = true;
        try {
          if (i.kind === 'live') { await api('POST', '/api/streamer/watch', { url: i.url, name: i.channel }); toast('Watching ' + (i.channel || 'it') + ' now. Its clips appear under Clips.'); }
          else { const p = await api('POST', '/api/projects', { url: i.url, title: (i.channel ? i.channel + ': ' : '') + i.title }); toast('Making clips from it. It is under Projects.'); location.hash = '#/p/' + p.id; }
        } catch (err) { toast(err.message, true); b.disabled = false; }
      } }, i.kind === 'live' ? 'Watch live' : 'Make clips');
    return h('div', { class: 'moment' },
      h('span', { class: 'tag ' + kind[1] }, kind[0]), h('span', { class: 'tag' }, i.platform === 'twitch' ? 'Twitch' : 'YouTube'),
      i.recent && i.kind !== 'live' ? h('span', { class: 'tag good' }, 'Recent') : null,
      h('a', { href: i.url, target: '_blank', rel: 'noopener', style: { flex: '1 1 260px', color: 'inherit', textDecoration: 'none' }, title: 'Open it in a new tab' }, h('b', {}, i.title || '(no title)')),
      h('span', { class: 'hint', style: { margin: 0 } }, bits), go);
  }
  function show(r) {
    const parts = [];
    for (const c of r.channels) parts.push(h('div', { class: 'moment' }, h('span', { class: 'tag' }, c.platform === 'twitch' ? 'Twitch' : 'YouTube'),
      h('a', { href: c.url, target: '_blank', rel: 'noopener', style: { color: 'inherit' } }, h('b', {}, c.name)),
      c.live ? h('span', { class: 'tag bad' }, 'LIVE now' + (c.viewers != null ? ' · ' + c.viewers.toLocaleString() + ' watching' : '')) : h('span', { class: 'tag' }, 'not live')));
    if (r.channels.length) {
      const live = r.items.some((i) => i.kind === 'live'), recent = r.items.filter((i) => i.kind !== 'live' && i.recent).length;
      parts.push(h('div', { style: { fontWeight: 650 } }, live ? 'Live right now: you can watch it and clip it as it happens.'
        : recent ? `Yes: ${recent} stream${recent === 1 ? '' : 's'} or video${recent === 1 ? '' : 's'} in the last ${r.recent_days} days. Press Make clips on one.`
        : r.items.length ? `Nothing in the last ${r.recent_days} days. The newest is from ${ago(r.newest || 0)}.` : 'No streams or videos found on their channel.'));
    }
    r.notes.forEach((n) => parts.push(h('div', { class: /^No (Twitch|YouTube) channel found/.test(n) ? 'hint' : 'err' }, n)));          // a site that did not answer is shown as a problem, a channel that is not there as a note
    if (!r.channels.length && !r.problems) parts.push(h('div', { class: 'hint' }, 'Check the spelling, or paste the link of their Twitch or YouTube channel.'));
    r.items.forEach((i) => parts.push(row(i, r)));
    fill(out, parts);
  }
  async function look() {
    const text = q.value.trim();
    if (busy) return;
    if (!text) return note('Type a streamer\'s name, or paste the link of their channel.', true);
    busy = true; go.disabled = true; go.textContent = 'Looking...'; note('Going to their channels... this takes a few seconds.');
    try { show(await api('POST', '/api/streamer/look', { query: text })); } catch (e) { note(e.message, true); }
    busy = false; go.disabled = false; go.textContent = 'Look';
  }
  const go = h('button', { class: 'btn small primary', onclick: look }, 'Look');
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') look(); });
  const el = h('div', { class: 'card', style: { padding: '16px', display: 'grid', gap: '10px', marginBottom: '18px' } },
    h('h3', { style: { margin: 0, fontSize: '16px' } }, 'Find a streamer'),
    h('div', { class: 'hint', style: { margin: 0 } }, 'Type a streamer\'s name or paste their channel link. The app goes to their Twitch and YouTube channels and shows if they are live, streamed lately or posted a video lately, so you can clip it.'),
    h('div', { style: { display: 'flex', gap: '10px', flexWrap: 'wrap' } }, h('div', { style: { flex: '1 1 260px' } }, q), go), out);
  return { el };
}

/* ------------------------------------------------------------------ keep watching (sleep, lid, shutdown) */
function formatCard() {
  const cur = () => (lastStatus && lastStatus.stream_format) || { reframe: 'action' };
  const same = [['', 'My Settings']];
  const fields = {};
  const campSlot = h('div', { class: 'cfield' }), lookSlot = h('div', { class: 'cfield' });
  const chips = [];
  let facesUpdate = () => {};
  let lookSel = null;
  const syncFields = (f) => { for (const k of ['reframe', 'caption_style', 'title_mode', 'format', 'backdrop']) if (fields[k]) fields[k].value = f[k] !== undefined ? String(f[k]) : (k === 'reframe' ? 'facecam' : ''); chips.forEach((c) => c.paint()); facesUpdate(); };
  const paintLook = async () => {                                   // "My custom design": a look saved in a project (Design, Looks) used for the clips streams make
    let looks = [];
    try { looks = (await api('GET', '/api/brand')).looks || []; } catch (e) { /* none */ }
    const cur = (lastStatus && lastStatus.stream_format && lastStatus.stream_format.look) || '';
    lookSlot.style.display = looks.length ? '' : 'none';                       // nothing saved: nothing to choose, so no bar
    const lf = selectField('', [['', 'None (use the choices below)'], ...looks.map((n) => [n, n])], looks.includes(cur) ? cur : '', async (v) => {
      try {
        const r = await api('POST', '/api/streams/look', { name: v });
        if (lastStatus) lastStatus.stream_format = r.stream_format;
        syncFields(r.stream_format);
        toast(v ? `Stream clips use your design "${v}" now.` : 'Stream clips use the choices below again.');
      } catch (e) { toast(e.message, true); }
    });
    lf.querySelector('label').remove();
    fill(lookSlot, h('span', { class: 'clabel' }, 'My custom design'), lf);
    lookSel = lookSlot.querySelector('select');
  };
  paintLook();
  const paintCamp = () => {
    const cf = selectField('', campOptions([['', 'None (not a campaign)']]), CAMPS.stream, async (v) => {
      try { await api('POST', '/api/campaigns/stream', { campaign: v }); CAMPS.stream = v; toast(v ? 'Stream clips are for that campaign now: its banner and its rules.' : 'Stream clips are not for a campaign now.'); }
      catch (e) { toast(e.message, true); }
    });
    cf.querySelector('label').remove();
    fill(campSlot, h('span', { class: 'clabel' }, 'Campaign'), cf);
  };
  loadCampaigns().then(paintCamp);
  const save = async () => {
    const body = {};
    Object.entries(fields).forEach(([k, sel]) => { if (sel.value) body[k] = (k === 'quality' || k === 'keep_minutes') ? Number(sel.value) : sel.value; });
    try {
      const r = await api('POST', '/api/settings', { stream_format: body });
      if (lastStatus) lastStatus.stream_format = r.stream_format || body;
      if (lookSel) lookSel.value = '';                                // you changed something by hand: it is your own mix now, not the saved design
      toast('Saved. New stream clips use this (clips already exported show "Re-export").');
    } catch (e) { toast(e.message, true); }
  };
  const make = (label, key, options, withSame, dflt) => {
    const f = selectField(label, withSame ? same.concat(options) : options, (key in cur() ? cur()[key] : (withSame ? '' : dflt !== undefined ? dflt : options[0][0])), save);
    fields[key] = f.querySelector('select');
    return f;
  };
  // the choices that are held in a hidden <select> and shown as buttons
  const held = (label, key, options, withSame, dflt) => {
    const f = make(label, key, options, withSame, dflt);
    const c = chipPick(label, fields[key], (withSame ? same : []).concat(options));
    chips.push(c);
    return c.el;
  };
  const SAME = [['', 'Same as Settings']];
  const layout = (() => {
    const f = make('Framing', 'reframe', REFRAMES, false), sel = fields.reframe;       // the full list lives in "More options"
    const fsw = faceSwitch(() => sel.value, (v) => { sel.value = v; sel.dispatchEvent(new Event('change')); });
    sel.addEventListener('change', fsw.update);
    facesUpdate = fsw.update;
    return { f, el: h('div', { class: 'cfield' }, h('span', { class: 'clabel' }, 'Layout'), h('div', { class: 'cbox' }, fsw.el, galleryLink(() => sel.value, (v) => { sel.value = v; sel.dispatchEvent(new Event('change')); }))) };
  })();
  const titleOptions = [['hook', 'A line they say'], ['video', 'Streamer name'], ['none', 'No title']];
  const captionOptions = CAPTION_DEFS.map(([v, t]) => [v, t]);
  const shapeOptions = [['vertical', 'Tall 9:16'], ['square', 'Square'], ['portrait', 'Tall 4:5'], ['wide', 'Wide 16:9']];
  const words = (() => {                                           // English captions, whatever the streamer speaks: a setting of the whole app, not of this card
    const f = selectField('', [['1', 'In English'], ['0', 'As spoken']], lastStatus && lastStatus.translate === false ? '0' : '1', async (v) => {
      try { await api('POST', '/api/settings', { translate: v === '1' }); if (lastStatus) lastStatus.translate = v === '1'; toast(v === '1' ? 'Captions will be in English, even when the streamer speaks another language.' : 'Captions will be in the language they speak.'); }
      catch (e) { toast(e.message, true); }
    });
    const sel = f.querySelector('select');
    const c = chipPick('Caption words', sel, [['1', 'In English'], ['0', 'As spoken']]);
    c.el.querySelectorAll('.chip-b')[0].title = 'The speech engine in this app translates other languages into English by itself. Free, on your computer.';
    return c.el;
  })();
  const rows = [
    lookSlot, layout.el,
    held('Captions', 'caption_style', captionOptions, true), words, held('Title', 'title_mode', titleOptions, true), held('Shape', 'format', shapeOptions, true)];
  const more = [
    (() => { const f = layout.f; f.classList.add('cfield'); const l = f.querySelector('label'); if (l) l.className = 'clabel'; return f; })(),
    held('Background', 'backdrop', [['blur', 'Blurred'], ['black', 'Black']], true),
    campSlot,
    held('Recording quality', 'quality', [[720, '720p'], [1080, '1080p'], [2160, 'Best']], false, 1080),
    (() => {
      const f = selectField('', [['', 'Keep the recording'], ['delete', 'Delete the recording, keep the clips']], cur().after || '', save);
      fields.after = f.querySelector('select');
      f.querySelector('label').remove();
      const c = chipPick('When a stream is done', fields.after, [['', 'Keep the recording'], ['delete', 'Keep only the clips']]);
      c.el.querySelectorAll('.chip-b')[1].title = 'Every clip is exported first, then the raw recording is deleted. Moments that were only flagged can no longer be clipped.';
      chips.push(c);
      return c.el;
    })(),
    (() => { const f = make('Footage with no clips is deleted after', 'keep_minutes', [[60, '1 hour'], [120, '2 hours'], [240, '4 hours'], [480, '8 hours'], [0, 'Never']], false, 120); f.classList.add('cfield'); const l = f.querySelector('label'); if (l) l.className = 'clabel'; return f; })()];
  return {
    el: h('div', { class: 'card fmtcard' },
      h('h3', { class: 'cardh' }, 'Clip look'),
      h('div', { class: 'hint' }, 'How the clips from streams look. Everything else follows your Settings.'),
      h('div', { class: 'cfields' }, rows),
      h('details', { class: 'more' }, h('summary', {}, 'More options'), h('div', { class: 'cfields' }, more))),
  };
}
function powerCard() {
  let st = null;
  const line = h('div', { class: 'hint', style: { margin: 0 } }), lid = h('div', { class: 'hint', style: { margin: 0 } });
  const btn = h('button', { class: 'btn small' });
  const el = h('div', { class: 'card', style: { padding: '14px 16px', display: 'none', gap: '8px', marginBottom: '18px' } },
    h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } }, h('h3', { style: { margin: 0, fontSize: '16px' } }, 'Keep watching'), line),
    h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } }, lid, btn),
    h('div', { class: 'hint', style: { margin: 0 } }, 'Shutting down or restarting stops everything. Start the app again and it picks the streams up where they were, looking back over what it missed (up to about 15 minutes). Double-click "Start With Windows.bat" once and the app starts by itself when you sign in. Keep a laptop plugged in and in the open: a closed laptop that is recording gets warm.'));
  function paint() {
    if (!st || !st.supported) { el.style.display = 'none'; return; }
    el.style.display = 'grid';
    line.textContent = st.keeping_awake ? 'The computer is being kept awake (the screen can still turn off).' : (st.needs_awake ? 'Starting to keep the computer awake...' : 'Nothing is being watched, so the computer may sleep as usual.');
    if (!st.lid) { lid.textContent = 'This computer has no lid setting.'; btn.style.display = 'none'; return; }
    btn.style.display = '';
    lid.textContent = 'Closing the laptop lid: ' + (st.lid_sleeps ? 'puts it to sleep, which stops every watch.' : 'does nothing, so the watches carry on.');
    btn.textContent = st.lid_sleeps ? 'Keep watching with the lid closed' : 'Back to normal (sleep when closed)';
    btn.className = 'btn small' + (st.lid_sleeps ? ' primary' : '');
  }
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    try { st = await api('POST', '/api/power/lid', { mode: st.lid_sleeps ? 'keep' : 'normal' }); paint(); toast(st.lid_sleeps ? 'Closing the lid puts it to sleep again.' : 'Done. You can close the lid now: the streams keep being watched.'); }
    catch (e) { toast(e.message, true); }
    btn.disabled = false;
  });
  return { el, async refresh() { try { st = await api('GET', '/api/power'); paint(); } catch (e) { el.style.display = 'none'; } } };
}

function streamsView() {
  let dead = false, timer = null, powerTimer = null, watches = [], known = new Set();
  const root = h('div', { class: 'page' });
  const url = h('input', { type: 'text', placeholder: 'Paste a Twitch or YouTube channel or live link, e.g. https://www.twitch.tv/name', 'aria-label': 'Channel or live stream link' });
  const slider = (label, min, max, value, hint, fmt) => {
    const out = h('b', {}, fmt ? fmt(value) : String(value));
    const input = h('input', { type: 'range', min, max, value, 'aria-label': label });
    input.addEventListener('input', () => { out.textContent = fmt ? fmt(Number(input.value)) : input.value; });
    return { input, el: h('div', { class: 'field' }, h('label', {}, label + ': ', out), input, h('div', { class: 'hint' }, hint)) };
  };
  const sens = slider('Sensitivity', 50, 95, 75, 'Higher flags more moments. Lower flags only the big ones.');
  const auto = slider('Clip by itself above a rating of', 0, 100, 60, 'Moments rated higher than this become clips automatically. The rest are only flagged: you press "Clip it" on the ones you like.');
  const build = selectField('Build-up kept before the moment', BUILDUPS, 15, () => {}, 'Chat reacts after something happens, so the clip starts before the chat began to climb.');
  const look = selectField('If the stream is already live, look back at what I missed', LOOKBACKS, 15, () => {}, 'It goes back, downloads the part you missed and finds its loudest moments (YouTube keeps no old chat, so this goes by sound). YouTube only lets a quick rewind reach back about 15 minutes. The longer choices download the stream from its start (several GB, can take a while) and keep the part you asked for.');
  const exportAuto = h('div', { class: 'field' }, toggle('Export every clip by itself, as a finished vertical video (uses your export settings and folder)', true, () => {}));
  const list = h('div', { class: 'watchgrid' });
  const summary = h('div', { class: 'hint', style: { margin: '0 0 8px' } });
  const radar = radarCard();
  const finder = streamerCard();
  const top = topCard();
  const power = powerCard();
  const format = formatCard();
  const start = h('button', { class: 'btn primary', onclick: async () => {
    if (!/^https?:\/\//.test(url.value.trim())) return toast('Paste a link that starts with https://', true);
    try {
      await api('POST', '/api/streams', { url: url.value.trim(), sensitivity: Number(sens.input.value), autoclip: Number(auto.input.value), buildup: Number(build.querySelector('select').value), lookback: Number(look.querySelector('select').value), auto_export: exportAuto.querySelector('input').checked });
      url.value = ''; await load(); toast('Watching. You can close this page: it keeps going while the app is open.');
    } catch (e) { toast(e.message, true); }
  } }, icon('play', 16), 'Start watching');
  const notify = h('button', { class: 'btn small', onclick: async () => {
    if (!('Notification' in window)) return toast('This browser can\'t show notifications.', true);
    const r = await Notification.requestPermission();
    toast(r === 'granted' ? 'You will get a notification when a clip is made.' : 'Notifications are off.');
  } }, 'Notify me');
  let lost = 0;
  async function load() {
    try { const r = await api('GET', '/api/streams'); watches = r.watches; disk = r.disk || null; if (lost) { lost = 0; summary.style.color = ''; } paint(); }
    catch (e) {
      if (/fetch|network|load failed/i.test(e.message)) {                // the app itself cannot be reached: keep what was shown, and keep trying
        lost += 1; summary.style.color = 'var(--bad)';
        summary.textContent = 'Lost contact with the app (it may be restarting by itself: start it again with Start WantedClip.bat if this stays). Trying again... ' + lost;
      } else fill(list, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message)));
    }
  }
  function moment(w, m) {
    const state = m.state === 'clipped' ? h('span', { class: 'tag good' }, icon('check', 13), m.manual ? 'Clipped (you)' : 'Clipped') : h('span', { class: 'tag' }, 'Flagged');
    return h('div', { class: 'moment' },
      h('b', {}, '#' + m.n), h('span', {}, m.time), h('span', { class: 'tag' }, 'Rating ' + m.rating), h('span', { class: 'hint' }, m.source === 'video' ? 'From the sound' + (m.top.length ? ' · ' + m.top.join(', ') : '') : (m.ratio ? m.ratio + 'x normal chat' + (m.top.length ? ' · ' + m.top.join(', ') : '') : 'Clip now')),
      state, m.state === 'flagged' ? h('button', { class: 'btn small primary', onclick: async () => { try { await api('POST', `/api/streams/${w.id}/moments/${m.n}/clip`, {}); await load(); } catch (e) { toast(e.message, true); } } }, 'Clip it') : null);
  }
  const openWatches = new Set();                       // cards whose "More" is open: kept when the list repaints every few seconds
  function card(w) {
    const [text, kind] = STREAM_STATUS[w.status] || [w.status, ''];
    const active = ['waiting', 'recording', 'stopping', 'retrying'].includes(w.status);
    const mins = Math.floor(w.elapsed / 60);
    const flagged = w.moments.filter((m) => m.state === 'flagged').length;
    const hasProject = !!(w.project || (w.back && w.back.project));
    const stats = [w.status === 'recording' ? `${mins} min watched` : null, `${w.clips} clip${w.clips === 1 ? '' : 's'}`, flagged ? `${flagged} moment${flagged === 1 ? '' : 's'} to look at` : null,
      w.size ? `${(w.size / 1e9).toFixed(1)} GB` : null, w.chat && w.chat.count ? `${w.chat.count.toLocaleString()} chat messages` : null].filter(Boolean);
    const showMsg = (w.status === 'stopped' || w.status === 'waiting' || w.status === 'retrying' || w.status === 'error') && w.message && w.message !== text;
    const more = h('details', { class: 'wmore' }, h('summary', {}, 'More' + (w.moments.length ? ` · ${w.moments.length} moment${w.moments.length === 1 ? '' : 's'}` : '')),
      h('div', { class: 'u' }, w.url),
      w.size && w.free ? h('div', { class: 'hint' }, `${(w.free / 1e9).toFixed(0)} GB free on this computer`) : null,
      backLine(w), chatLine(w),
      h('div', { class: 'hint' }, `Sensitivity ${w.sensitivity} · clips by itself above ${w.autoclip} · build-up ${w.buildup >= 60 ? w.buildup / 60 + ' min' : w.buildup + ' s'}` + (w.auto_export ? ' · exports by itself' : '')),
      w.moments.length ? h('div', { class: 'moments' }, ...w.moments.slice().reverse().map((m) => moment(w, m))) : (w.status === 'recording' ? h('div', { class: 'hint' }, 'Learning what normal chat looks like. Moments appear after about 5 minutes.') : null),
      w.log && w.log.length ? h('details', { class: 'more' }, h('summary', {}, 'What happened'), ...w.log.map((t) => h('div', { class: 'hint' }, t))) : null,
      h('div', { class: 'wacts', style: { marginTop: '6px' } },
        w.back && w.back.project ? h('a', { class: 'btn small', href: '#/p/' + w.back.project }, 'Open the earlier part') : null,
        ...((w.parts || []).length > 1 ? w.parts.slice(0, -1).map((p, i) => h('a', { class: 'btn small', href: '#/p/' + p.project }, 'Part ' + (i + 1))) : []),
        hasProject && !w.auto_export ? h('button', { class: 'btn small', onclick: async () => { try { const r = await api('POST', `/api/streams/${w.id}/auto-export`, { on: true }); await load(); toast(r.queued ? `Exporting ${r.queued} clip${r.queued === 1 ? '' : 's'}. New clips will be exported by themselves.` : 'New clips will be exported by themselves.'); } catch (e) { toast(e.message, true); } } }, 'Export clips by themselves') : null,
        w.auto_export && hasProject ? h('button', { class: 'btn small ghost', title: 'Stop exporting new clips by themselves', onclick: async () => { try { await api('POST', `/api/streams/${w.id}/auto-export`, { on: false }); await load(); } catch (e) { toast(e.message, true); } } }, 'Auto-export: on') : null));
    more.open = openWatches.has(w.id);
    more.addEventListener('toggle', () => { if (more.open) openWatches.add(w.id); else openWatches.delete(w.id); });
    return h('div', { class: 'wcard' + (w.status === 'retrying' || w.status === 'error' ? ' bad' : w.status === 'recording' ? ' live' : '') },
      h('div', { class: 'wt' }, w.status === 'recording' ? h('span', { class: 'tag bad' }, 'LIVE') : null, h('span', { class: 'n', title: w.url }, w.name), h('span', { class: 'tag ' + kind }, w.status === 'error' ? 'Problem' : text)),
      h('div', { class: 'wstats' }, stats.map((t) => h('span', {}, t))),
      showMsg ? h('div', { class: w.status === 'retrying' || w.status === 'error' ? 'hint warn' : 'hint', style: { overflowWrap: 'anywhere', margin: 0 } }, w.message) : null,
      h('div', { class: 'wacts' },
        w.project ? h('a', { class: 'btn small primary', href: '#/p/' + w.project }, icon('scissors', 14), w.parts && w.parts.length > 1 ? 'Latest clips' : 'Open the clips') : null,
        w.status === 'recording' ? h('button', { class: 'btn small', onclick: async () => { try { await api('POST', `/api/streams/${w.id}/clip-now`, {}); await load(); toast('Clipped the last 45 seconds.'); } catch (e) { toast(e.message, true); } } }, 'Clip now') : null,
        w.status === 'retrying' ? h('button', { class: 'btn small', title: 'Tries everything with this stream link and says what is wrong', onclick: () => openSelfCheck(w.url) }, 'Find out why') : null,
        w.status === 'retrying' ? h('button', { class: 'btn small primary', title: 'Updates the part of the app that opens YouTube streams (about a minute), then you start the app again', onclick: async (e) => {
          e.target.disabled = true; e.target.textContent = 'Updating (about a minute)...';
          try { const r = await api('POST', '/api/streams/update-downloader', {}); toast('Updated' + (r.version ? ' to ' + r.version : '') + '. Close the app window and start it again, then press Watch it.'); }
          catch (err) { toast(err.message, true); }
          e.target.disabled = false; e.target.textContent = 'Update the downloader';
        } }, 'Update the downloader') : null,
        active ? h('button', { class: 'btn small', onclick: () => api('POST', `/api/streams/${w.id}/stop`, {}).then(load).catch((e) => toast(e.message, true)) }, 'Stop') : null,
        !active ? h('button', { class: 'btn small ghost danger', onclick: () => api('DELETE', `/api/streams/${w.id}`).then(load).catch((e) => toast(e.message, true)) }, icon('trash', 14), 'Remove') : null),
      more);
  }
  let disk = null, firstPaint = true;
  const lastState = new Map();
  function paint() {
    for (const w of watches) {
      if (!firstPaint && lastState.get(w.id) === 'recording' && ['retrying', 'error'].includes(w.status)) chime('drop');
      lastState.set(w.id, w.status);
    }
    for (const w of watches) for (const m of w.moments) {
      const key = w.id + ':' + m.n;
      if (!known.has(key)) {
        known.add(key);
        if (m.state === 'clipped' && !firstPaint) chime('clip');
        if (m.state === 'clipped' && known.size > 0 && 'Notification' in window && Notification.permission === 'granted' && !document.hasFocus()) new Notification(w.name + ': new clip', { body: `Moment at ${m.time}, rating ${m.rating}` });
      }
    }
    const live = watches.filter((w) => w.status === 'recording').length, waiting = watches.filter((w) => ['waiting', 'retrying'].includes(w.status)).length;
    const gb = (b) => (b / 1e9 >= 10 ? Math.round(b / 1e9) : (b / 1e9).toFixed(1)) + ' GB';
    const low = disk && disk.hours_left != null && disk.hours_left < 8;
    const diskText = disk && watches.length ? ` · Disk: ${gb(disk.free)} free` + (disk.rate_per_hour > 1e8 ? `, recording ${gb(disk.rate_per_hour)} an hour` : '') + (low ? `: it will be full in about ${disk.hours_left} hours. Stop a stream, or choose 720p under Recording quality.` : '') : '';
    fill(summary, watches.length ? `${watches.length} stream${watches.length === 1 ? '' : 's'}: ${live} recording, ${waiting} waiting or retrying · ${watches.reduce((n, w) => n + w.clips, 0)} clips so far` + diskText : '');
    if (!lost) summary.style.color = low ? 'var(--bad)' : '';
    firstPaint = false;
    const rank = { recording: 0, retrying: 1, waiting: 2, stopping: 3 };
    const ordered = watches.slice().sort((a, b) => (rank[a.status] ?? 9) - (rank[b.status] ?? 9));   // the ones recording first
    fill(list, watches.length ? ordered.map(card) : h('div', { class: 'empty', style: { gridColumn: '1 / -1' } }, 'No streams watched yet. Use the radar below, or add a link.'));
  }
  const addBox = h('details', { class: 'card addbox', style: { padding: '12px 16px', marginBottom: '18px' } }, h('summary', { style: { cursor: 'pointer', fontWeight: 650 } }, 'Add a channel or live link yourself'),
    h('div', { style: { display: 'grid', gap: '12px', marginTop: '12px' } }, url, sens.el, auto.el, build, look, exportAuto, h('div', { style: { display: 'flex', gap: '10px' } }, start, notify)));
  root.append(...[
    h('div', { class: 'section-title', style: { marginTop: '8px' } }, h('h2', {}, 'Watching')),
    summary, list,
    h('div', { style: { margin: '0 0 14px' } }, toggle('Play a sound for new clips and problems', localStorage.getItem('wc-sound') !== '0', (v) => { try { localStorage.setItem('wc-sound', v ? '1' : '0'); } catch (e) { /* kept for this visit only */ } if (v) chime('clip'); })),
    top.el,
    finder.el,
    format.el,
    radar.el,
    power.el,
    addBox,
    lastStatus && lastStatus.chat_helper === false ? h('div', { class: 'card', style: { padding: '14px 16px', display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
      h('div', { class: 'hint', style: { flex: '1 1 260px' } }, 'Twitch chat needs a small free helper. YouTube chat works without it.'),
      h('button', { class: 'btn small primary', onclick: async (e) => {
        e.target.disabled = true; e.target.textContent = 'Installing...';
        try { await api('POST', '/api/streams/install-helper', {}); await refreshStatus(true); toast('Installed. You can start watching.'); location.reload(); }
        catch (err) { toast(err.message, true); e.target.disabled = false; e.target.textContent = 'Install the chat helper'; }
      } }, 'Install the chat helper')) : null,
    h('details', { class: 'more howto' }, h('summary', {}, 'How watching works'), h('p', { class: 'hint' }, 'A watch records the stream, reads the chat and clips the moments the chat goes wild. Keep the app open and the computer on. Up to 12 streams at once. A watch carries on until you press Stop.')),
    h('div', { class: 'wacts' }, h('button', { class: 'btn ghost small', title: 'Deletes the projects of streams that have no clips in them (older versions made one for every stream), and their recordings. Streams being watched now are not touched.', onclick: async (e) => { if (!confirm('Delete every stream project that has no clips in it, with its recording? Streams being watched now are not touched.')) return; e.target.disabled = true; try { const r = await api('POST', '/api/streams/clean-empty', {}); toast(r.removed ? `Deleted ${r.removed} empty project${r.removed === 1 ? '' : 's'}.` : 'There were no empty stream projects.'); } catch (err) { toast(err.message, true); } e.target.disabled = false; } }, 'Delete empty stream projects'))].filter(Boolean));
  return {
    root,
    async start() {
      await load(); radar.refresh(); power.refresh();
      timer = setInterval(() => { if (!dead && document.hidden === false) { load(); radar.refresh(); } }, 3000);
      powerTimer = setInterval(() => { if (!dead && document.hidden === false) power.refresh(); }, 15000);
    },
    destroy() { dead = true; clearInterval(timer); clearInterval(powerTimer); },
  };
}

/* ------------------------------------------------------------------ private add-ons */
// Add-ons live in a folder on this computer (never in the app). They get a few helpers and can add a tab.
const addonTabs = {};
window.FOC = {
  h, fill, api, icon, toast, selectField, toggle, mediaUrl, openModal, fmtDur, TOKEN,
  addTab({ id, label, view }) {
    addonTabs[id] = { label, view };
    const box = document.getElementById('nav-extra');
    box.hidden = false;
    box.append(h('a', { href: '#/x/' + id, id: 'nav-x-' + id }, icon('sparkle', 18), label));
    syncAddonNav();
  },
};
function syncAddonNav() {
  document.querySelectorAll('#nav-extra a[id^="nav-x-"]').forEach((a) => a.classList.toggle('on', location.hash === '#/x/' + a.id.slice(6)));
}
const extensionsReady = (async () => {
  try {
    await refreshStatus();
    if (hideTools()) return;
    for (const ext of await api('GET', '/api/extensions')) {
      for (const css of ext.css) document.head.append(h('link', { rel: 'stylesheet', href: mediaUrl(`/media/x/${ext.name}/${css}`) }));
      for (const js of ext.js) {
        await new Promise((done) => { const s = h('script', { src: mediaUrl(`/media/x/${ext.name}/${js}`) }); s.onload = s.onerror = done; document.body.append(s); });
      }
    }
  } catch (e) { /* add-ons are optional: the app works without them */ }
})();


/* ------------------------------------------------------------------ the day's clips: one list for all streams */
function clipsView() {
  const root = h('div', { class: 'page' });
  let rows = [], filter = 'todo', timer = null, dead = false, sortBy = 'new';
  const only = new URLSearchParams((location.hash.split('?')[1] || '')).get('s') || '';          // coming from a stream's card on the Projects page: just that stream
  const FILTERS = [['todo', 'To post'], ['posted', 'Posted'], ['skipped', 'Skipped'], ['all', 'All']];
  const grid = h('div', { class: 'clipgroups' });
  const tabs = h('div', { class: 'wacts', style: { marginBottom: '12px', alignItems: 'center' } });
  const jobbox = h('div', { class: 'hint', style: { margin: '0 0 12px', display: 'none' } });         // what the exporter is doing, shown while clips are waiting
  async function jobs() {
    if (!rows.some((r) => r.render === 'queued' || r.render === 'rendering')) { jobbox.style.display = 'none'; return; }
    try {
      const j = await api('GET', '/api/jobs');
      const mins = (n) => (n < 90 ? n + ' s' : Math.round(n / 60) + ' min');
      let t;
      if (j.current) t = `The exporter is working on "${j.current.title}" (${j.current.kind === 'render' ? 'exporting' : j.current.kind}) for ${mins(j.current.seconds)}.` + (j.waiting ? ` ${j.waiting} more waiting.` : '') + (j.current.seconds > 120 && j.where ? ' It is in: ' + j.where.slice(-3).join(' \u2192 ') : '');
      else if (j.healed) t = `Nothing was running, so ${j.healed} clip${j.healed === 1 ? '' : 's'} that waited for nothing ${j.healed === 1 ? 'was' : 'were'} put back. Press Export on them again.`;
      else if (j.restarted) t = 'The exporter had stopped. It has been started again.';
      else t = j.waiting ? `${j.waiting} job${j.waiting === 1 ? '' : 's'} waiting to start.` : 'Starting...';
      jobbox.textContent = t; jobbox.style.display = '';
      if (j.healed || j.restarted) setTimeout(load, 500);
    } catch (e) { /* the page looks again in a few seconds */ }
  }
  const inList = (r, f) => (f === 'all' ? true : f === 'posted' ? !!r.youtube : f === 'skipped' ? r.skipped : !r.youtube && !r.skipped);
  async function load() {
    try { rows = (await api('GET', '/api/clips/day')).clips; paint(); jobs(); }
    catch (e) { painted = ''; if (!/fetch|network|load failed/i.test(e.message)) fill(grid, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message))); }
  }
  async function post(r, btn) {
    btn.disabled = true;
    try {
      const st = await api('GET', '/api/youtube');
      if (!st.connected) { toast('Connect your YouTube channel first: Settings, then YouTube channel.', true); btn.disabled = false; return; }
      const res = await api('POST', `/api/projects/${r.pid}/youtube`, { items: [{ idx: r.idx }], privacy: 'private' });
      const camp = (res.campaigns || []).length ? ` With the rules of "${res.campaigns.join('", "')}" (title words, lines and hashtags).` : (CAMPS.list.length ? ' No campaign is set for this clip, so no campaign rules were added.' : '');
      toast(res.queued ? 'Uploading as Private. It shows under Posted when it is on YouTube.' + camp : ((res.skipped || []).map((s) => s.reason).join(' ') || 'Nothing was uploaded.'), !res.queued);
    } catch (e) { toast(e.message, true); }
    btn.disabled = false; load();
  }
  async function exportIt(r, btn) {
    btn.disabled = true;
    try { await api('POST', `/api/projects/${r.pid}/export`, { indexes: [r.idx] }); toast('Exporting. It appears here when it is ready.'); } catch (e) { toast(e.message, true); btn.disabled = false; }
    load();
  }
  function campaignPick(r) {                                                                 // which campaign this clip is for: its banner and its posting rules
    const sel = h('select', { 'aria-label': 'Campaign of this clip', title: 'The campaign this clip is for. Its posting rules (title words, description lines, hashtags) are added when you post it.',
      onchange: async () => {
        sel.disabled = true;
        try { await api('POST', `/api/projects/${r.pid}/clips/${r.idx}`, { campaign: sel.value }); toast(sel.value === 'none' ? 'No campaign on this clip.' : sel.value === '' ? 'This clip follows its project.' : 'Campaign set. Export the clip again to put its banner on the video.'); }
        catch (e) { toast(e.message, true); }
        sel.disabled = false; load();
      } },
      h('option', { value: '' }, r.campaign && !r.campaign_own ? 'Campaign: ' + ((CAMPS.list.find((c) => c.id === r.campaign) || {}).name || 'of the project') : 'Campaign: none yet'),
      h('option', { value: 'none' }, 'No campaign'),
      ...CAMPS.list.map((c) => h('option', { value: c.id }, c.name)));
    sel.value = r.campaign_own || '';
    return sel;
  }
  function editIt(r) {
    const title = h('input', { type: 'text', value: r.title, maxlength: 120, 'aria-label': 'Title' });
    const hook = h('input', { type: 'text', value: r.hook, maxlength: 120, 'aria-label': 'Title line on the video' });
    const m = openModal(h('div', {},
      h('div', { class: 'mhead' }, h('h2', {}, 'Edit the title'), h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
      h('div', { class: 'field' }, h('label', {}, 'Title (used when you post it)'), title),
      h('div', { class: 'field' }, h('label', {}, 'Line shown on the video for the first 3 seconds'), hook),
      h('div', { class: 'hint' }, r.ready ? 'The clip is exported again with the new line.' : 'It is used when the clip is exported.'),
      h('div', { class: 'wacts', style: { marginTop: '10px' } }, h('button', { class: 'btn primary', onclick: async (e) => {
        e.target.disabled = true;
        try {
          await api('POST', `/api/projects/${r.pid}/clips/${r.idx}`, { title: title.value.trim(), hook: hook.value.trim() });
          if (r.ready && hook.value.trim() !== r.hook) await api('POST', `/api/projects/${r.pid}/export`, { indexes: [r.idx] });
          toast(r.ready && hook.value.trim() !== r.hook ? 'Saved. Exporting it again with the new line.' : 'Saved.'); m.close(); load();
        } catch (err) { toast(err.message, true); e.target.disabled = false; }
      } }, 'Save'), h('button', { class: 'btn ghost', onclick: () => m.close() }, 'Cancel'))));
  }
  async function skip(r, on) { try { await api('POST', `/api/projects/${r.pid}/clips/${r.idx}/skip`, { skip: on }); } catch (e) { toast(e.message, true); } load(); }
  const ago = (t) => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : new Date(t * 1000).toLocaleDateString(); };
  const ytWhenAny = (y) => (y.restricted ? 'kept private by YouTube' : y.publish_at ? 'goes public ' + new Date(y.publish_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : y.privacy || 'uploaded');
  function card(r) {
    const thumb = mediaUrl(`/media/${r.pid}/thumb`, { s: r.start });
    const media = r.ready ? h('video', { controls: true, playsinline: true, preload: 'metadata', poster: mediaUrl(`/media/${r.pid}/clipthumb/${r.idx}`, { v: r.file }), src: mediaUrl(`/media/${r.pid}/clip/${r.idx}`, { v: r.file }) })
      : h('div', { class: 'clipmedia-empty' }, h('img', { src: thumb, alt: '', loading: 'lazy', onerror: (e) => e.target.remove() }),
        h('span', {}, r.render === 'queued' || r.render === 'rendering' ? (r.say || 'Exporting...') : r.render === 'error' ? 'Export failed' : 'Not exported yet'));
    const exportBtn = !r.ready && !['queued', 'rendering'].includes(r.render) ? h('button', { class: 'btn small', onclick: (e) => exportIt(r, e.target) }, 'Export') : null;
    return h('div', { class: 'clipcard' + (r.skipped ? ' skipped' : '') },
      h('div', { class: 'clipmedia' }, media),
      h('div', { class: 'clipinfo' },
        h('div', { class: 'wt' }, h('span', { class: 'n' }, r.title || '(no title yet)')),
        r.hook ? h('div', { class: 'cliphook' }, '“' + r.hook + '”') : null,
        h('div', { class: 'wstats' }, h('span', {}, r.streamer), h('span', {}, 'Rating ' + r.rating), h('span', {}, Math.round(r.seconds) + ' s'), h('span', { 'data-made': r.made }, ago(r.made))),
        r.reason ? h('div', { class: 'hint', style: { margin: 0 } }, r.reason) : null,
        r.similar ? h('div', { class: 'tag warn', title: r.similar.title }, `Maybe the same moment as ${r.similar.streamer}'s clip (made ${r.similar.seconds} s apart)`) : null,
        r.youtube ? h('a', { class: 'tag good', href: r.youtube.url, target: '_blank', rel: 'noopener' }, icon('check', 13), 'Posted · ' + ytWhenAny(r.youtube)) : null,
        r.youtube && r.youtube.sent && r.youtube.sent.title ? h('details', { class: 'more' }, h('summary', {}, 'What the app sent to YouTube'),
          h('div', { class: 'hint' }, h('b', {}, 'Title: '), r.youtube.sent.title), h('div', { class: 'hint', style: { whiteSpace: 'pre-wrap' } }, h('b', {}, 'Description: '), '\n' + (r.youtube.sent.description || ''))) : null,
        r.other_channel ? h('span', { class: 'tag', title: 'It was posted to a different channel than the one connected now, so it can be posted again' }, 'Posted on ' + r.other_channel + ' (old channel)') : null,
        h('div', { class: 'wacts' },
          exportBtn,
          CAMPS.list.length && !r.youtube ? campaignPick(r) : null,
          r.ready && !r.youtube && !r.skipped ? h('button', { class: 'btn small primary', title: 'Uploads it to your YouTube channel as Private, so you can check it before it goes public', onclick: (e) => post(r, e.target) }, icon('upload', 14), 'Post (private)') : null,
          r.ready && VE ? h('button', { class: 'btn small ghost', title: 'Open it in the video editor to cut, join and change it by hand', onclick: (e) => openInVideoEditor(r.pid, r.idx, e.currentTarget) }, icon('scissors', 14), 'Video editor') : null,
          !r.youtube ? h('button', { class: 'btn small ghost', title: 'Change the title or the line shown on the video', onclick: () => editIt(r) }, 'Edit') : null,
          !r.youtube ? (r.skipped ? h('button', { class: 'btn small', onclick: () => skip(r, false) }, 'Bring back') : h('button', { class: 'btn small ghost', onclick: () => skip(r, true) }, 'Skip')) : null,
          h('a', { class: 'btn small ghost', href: '#/p/' + r.pid, title: 'Open its project to change the cut, captions or look' }, 'Open'))));
  }
  // A card is only built again when something it shows has changed. This page looks again every 5 seconds: if it built every card (and every video) each time,
  // a clip you are watching would start over after a few seconds and every picture would show the loading circle again.
  const cards = new Map();                                                                     // "project:clip" -> { sig, el }
  function cardFor(r) {
    const key = r.pid + ':' + r.idx, sig = JSON.stringify(r), hit = cards.get(key);
    if (hit && hit.sig === sig) { const t = hit.el.querySelector('[data-made]'); if (t) t.textContent = ago(r.made); return hit.el; }
    const el = card(r);
    const keep = hit && hit.el.querySelector('video'), now = el.querySelector('video');
    if (keep && now && keep.getAttribute('src') === now.getAttribute('src')) now.replaceWith(keep);     // only the words around the video changed: the same video keeps playing
    cards.set(key, { sig, el });
    return el;
  }
  let painted = '';
  function paint() {
    const view = JSON.stringify([rows, filter, sortBy, only]);
    if (view === painted) return;                                                             // nothing to show differently: leave the page (and the playing video) alone
    painted = view;
    const live = new Set(rows.map((r) => r.pid + ':' + r.idx));
    for (const k of [...cards.keys()]) if (!live.has(k)) cards.delete(k);
    tabs.replaceChildren(...[...FILTERS.map(([k, t]) => h('button', { class: 'btn small' + (filter === k ? ' primary' : ''), onclick: () => { filter = k; paint(); } }, `${t} (${rows.filter((r) => inList(r, k)).length})`)),
      h('span', { style: { flex: 1 } }),
      only ? h('a', { class: 'btn small ghost', href: '#/clips' }, 'Show every stream') : null,
      h('button', { class: 'btn small ghost', title: 'Put the best rated clips of each stream first, or the newest', onclick: () => { sortBy = sortBy === 'new' ? 'best' : 'new'; paint(); } }, sortBy === 'new' ? 'Newest first' : 'Best rated first')].filter(Boolean));
    const list = rows.filter((r) => inList(r, filter) && (!only || r.streamer.toLowerCase() === only.toLowerCase()));
    const groups = new Map();                                                               // every clip of one stream together, whichever recording or project it came from
    for (const r of list) { const k = r.streamer.toLowerCase(); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
    const order = (a, b) => (sortBy === 'best' ? b.rating - a.rating || b.made - a.made : b.made - a.made);
    const sections = [...groups.values()].map((g) => g.sort(order)).sort((a, b) => (sortBy === 'best' ? Math.max(...b.map((r) => r.rating)) - Math.max(...a.map((r) => r.rating)) : Math.max(...b.map((r) => r.made)) - Math.max(...a.map((r) => r.made))));
    const waiting = (g) => g.filter((r) => !r.ready && r.render !== 'error').length;
    fill(grid, sections.length ? sections.map((g) => {
      const all = rows.filter((r) => r.streamer.toLowerCase() === g[0].streamer.toLowerCase());
      return h('details', { class: 'clipgroup', open: true },
        h('summary', {}, h('b', {}, g[0].streamer), h('span', { class: 'hint' }, ` ${g.length} clip${g.length === 1 ? '' : 's'}` + ` · ${all.filter((r) => r.ready).length} exported` + (waiting(all) ? ` · ${waiting(all)} exporting or waiting` : '') + ` · best rating ${Math.max(...g.map((r) => r.rating))}`)),
        h('div', { class: 'clipgrid' }, g.map(cardFor)));
    }) : h('div', { class: 'empty' }, rows.length ? 'Nothing in this list.' : 'No clips from streams yet. They appear here as soon as a stream makes one.'));
  }
  root.append(h('div', { class: 'section-title', style: { marginTop: '8px' } }, h('h2', {}, 'Clips from streams')),
    h('p', { class: 'hint', style: { margin: '0 0 12px' } }, 'Every clip the streams have made, newest first, from all of them in one list. Post sends a clip to your channel as Private so you can check it first; Skip puts it aside.'),
    jobbox, tabs, grid);
  return {
    root,
    async start() { await loadCampaigns(); await load(); timer = setInterval(() => { if (!dead && document.hidden === false) load(); }, 5000); },
    destroy() { dead = true; clearInterval(timer); },
  };
}

/* ------------------------------------------------------------------ the editor: change everything, see it beside the controls, press Update */
function editorView() {
  const root = h('div', { class: 'page' });
  let info = null, dead = false, seq = 0, timer = null, lastUrl = null;
  const S = { reframe: 'facecam', format: 'vertical', backdrop: 'blur', caption_style: 'pop', title_mode: 'hook', layout: {}, design: {}, source: 'sample', t: 1.6, guides: false, mark_text: '', mark_pos: 'top-right', campaign: '' };
  const img = h('img', { alt: 'Preview of the clip', class: 'dimg' });
  const note = h('div', { class: 'dnote' });
  const wmHandle = h('div', { class: 'wm-handle', title: 'Drag the watermark anywhere' }, 'Watermark');
  const frame = h('div', { class: 'dframe edframe' }, img, h('div', { class: 'dspin' }, h('span', { class: 'spinner' })), wmHandle);
  const panel = h('div', { class: 'edpanel' });
  const previewBox = h('div', { class: 'edpreview' });
  const TITLES = [['hook', 'A line from what they say, first 3 seconds'], ['video', 'The streamer\'s name, all clip'], ['none', 'No title']];
  const BACKDROPS = [['blur', 'A blurred copy of the picture'], ['black', 'Black']];
  const CAPTION_STYLES = [['pop', 'Pop (yellow highlight)'], ['green', 'Green highlight'], ['minimal', 'Minimal'], ['none', 'No captions']];
  const sync = [];                                   // functions that redraw the controls from S (after a reset)

  async function refresh() {
    const mine = ++seq;
    frame.classList.add('busy'); note.textContent = '';
    const common = { reframe: S.reframe, format: S.format, backdrop: S.backdrop, caption_style: S.caption_style, layout: S.layout, design: S.design, hook: S.title_mode !== 'none',
      size: 'large', guides: S.guides, watermark_text: S.mark_text, watermark_pos: S.mark_pos, campaign: S.campaign || 'none' };
    try {
      let r;
      if (S.source === 'sample') {
        r = await fetch('/api/editor/sample-preview', { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...common, t: S.t, title_text: S.title_mode === 'video' ? 'Typical Gamer' : '' }) });
      } else {
        const [pid, idx] = S.source.split(':');
        r = await fetch(`/api/projects/${pid}/preview`, { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...common, clip: Number(idx), t: S.t, title_mode: S.title_mode === 'video' ? 'video' : 'hook' }) });
      }
      if (mine !== seq) return;
      if (!r.ok) { let d = {}; try { d = await r.json(); } catch (x) { /* not json */ } note.textContent = d.error || 'Could not draw the preview.'; return; }
      const url = URL.createObjectURL(await r.blob());
      if (mine !== seq) { URL.revokeObjectURL(url); return; }
      img.src = url; if (lastUrl) URL.revokeObjectURL(lastUrl); lastUrl = url;
    } catch (x) { if (mine === seq) note.textContent = 'Could not reach the app.'; }
    finally { if (mine === seq) frame.classList.remove('busy'); }
  }
  const schedule = () => { clearTimeout(timer); timer = setTimeout(refresh, 220); };
  const changed = () => schedule();

  /* a number you can change with a slider or by typing it; "reset" puts the app's own value back */
  function numberRow(store, key, label, lo, hi, dflt, opts = {}) {
    const get = () => (store[key] === undefined ? dflt : store[key]);
    const range = h('input', { type: 'range', min: lo, max: hi, step: 1, 'aria-label': label });
    const num = h('input', { type: 'number', min: lo, max: hi, step: 1, class: 'ednum', 'aria-label': label + ' (number)' });
    const auto = opts.auto ? h('label', { class: 'edauto' }, h('input', { type: 'checkbox' }), 'Auto') : null;
    const show = () => {
      const v = get();
      range.value = v; num.value = v;
      if (auto) { const on = store[key] === undefined; auto.querySelector('input').checked = on; range.disabled = num.disabled = on; }
    };
    const set = (v) => {
      v = Math.max(lo, Math.min(hi, Math.round(Number(v))));
      if (!isFinite(v)) return;
      if (v === dflt && !opts.keepDefault) delete store[key]; else store[key] = v;
      show(); changed();
    };
    range.addEventListener('input', () => set(range.value));
    num.addEventListener('change', () => set(num.value));
    if (auto) auto.querySelector('input').addEventListener('change', (e) => { if (e.target.checked) delete store[key]; else store[key] = get() === undefined ? dflt : (opts.autoStart ?? dflt); show(); changed(); });
    const reset = h('button', { class: 'btn icon ghost small', title: 'Back to the app\'s own value', onclick: () => { delete store[key]; show(); changed(); } }, '↺');
    sync.push(show); show();
    return h('div', { class: 'edrow' }, h('label', {}, label), h('div', { class: 'edctl' }, range, num, auto, reset), opts.hint ? h('div', { class: 'hint' }, opts.hint) : null);
  }
  const layoutRow = (key, label, hint, extra = {}) => { const L = info.limits[key]; return numberRow(S.layout, key, label, L.min, L.max, L.default, { hint, ...extra }); };
  // where the watermark sits: a corner, or "x,y" (percent) anywhere. The marker on the preview and the sliders show and change it.
  const MARK_SPOT = { 'top-right': [82, 20], 'top-left': [18, 20], 'bottom-right': [82, 75], 'bottom-left': [18, 75] };      // about where each corner puts the middle of the mark
  const markFree = () => /^[\d.]+,[\d.]+$/.test(S.mark_pos || '');
  const markXY = () => (markFree() ? S.mark_pos.split(',').map(Number) : (MARK_SPOT[S.mark_pos] || MARK_SPOT['top-right']));
  const fmtXY = (x, y) => `${Math.round(x * 10) / 10},${Math.round(y * 10) / 10}`;
  let markPaint = () => {};
  function placeMark() {                                           // against the picture itself (the frame can be a little wider)
    const [x, y] = markXY();
    wmHandle.style.left = (img.offsetLeft + x / 100 * img.offsetWidth) + 'px'; wmHandle.style.top = (img.offsetTop + y / 100 * img.offsetHeight) + 'px';
  }
  img.addEventListener('load', placeMark);
  let markDrag = null;
  wmHandle.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const r = wmHandle.getBoundingClientRect();
    markDrag = { dx: e.clientX - (r.left + r.width / 2), dy: e.clientY - (r.top + r.height / 2) };
    wmHandle.setPointerCapture(e.pointerId);
  });
  wmHandle.addEventListener('pointermove', (e) => {
    if (!markDrag) return;
    const r = img.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, (e.clientX - markDrag.dx - r.left) / r.width * 100)), y = Math.max(0, Math.min(100, (e.clientY - markDrag.dy - r.top) / r.height * 100));
    S.mark_pos = fmtXY(x, y); markPaint();
  });
  const endMarkDrag = () => { if (markDrag) { markDrag = null; changed(); } };
  wmHandle.addEventListener('pointerup', endMarkDrag); wmHandle.addEventListener('pointercancel', endMarkDrag);
  function markRows() {
    const sel = h('select', { 'aria-label': 'Where the watermark sits' }, [...CORNERS, ['free', 'Anywhere (drag it on the picture)']].map(([v, t]) => h('option', { value: v }, t)));
    const xs = h('input', { type: 'range', min: 0, max: 100, step: 0.5, 'aria-label': 'Watermark, left to right' });
    const ys = h('input', { type: 'range', min: 0, max: 100, step: 0.5, 'aria-label': 'Watermark, up and down' });
    markPaint = () => { sel.value = markFree() ? 'free' : S.mark_pos; const [x, y] = markXY(); xs.value = x; ys.value = y; placeMark(); };
    sel.addEventListener('input', () => { if (sel.value === 'free') { const [x, y] = markXY(); S.mark_pos = fmtXY(x, y); } else S.mark_pos = sel.value; markPaint(); changed(); });
    [xs, ys].forEach((el) => el.addEventListener('input', () => { S.mark_pos = fmtXY(Number(xs.value), Number(ys.value)); markPaint(); changed(); }));
    sync.push(() => markPaint()); markPaint();
    const row = (label, ctl) => h('div', { class: 'edrow' }, h('label', {}, label), ctl);
    return h('div', { class: 'edgroup' }, row('Where it sits', sel), row('Left to right', xs), row('Up and down', ys),
      h('div', { class: 'hint' }, 'Or drag the "Watermark" marker on the picture on the right. The real mark plays over and over around that spot.'));
  }
  function colorRow(key, label) {
    const input = h('input', { type: 'color', 'aria-label': label });
    const own = () => { const d = HOOK_DEFAULTS[S.design.hook_style || 'clean']; return d && (key === 'hook_color' ? d[0] : key === 'hook_bg' ? d[1] : null); };       // the title style's own colour, shown while you have not chosen one
    const show = () => { input.value = (S.design[key] || own() || '#ffffff').toLowerCase(); input.classList.toggle('unset', !S.design[key]); };
    input.addEventListener('input', () => { S.design[key] = input.value.toUpperCase(); show(); changed(); });
    const reset = h('button', { class: 'btn icon ghost small', title: 'The style\'s own colour', onclick: () => { delete S.design[key]; show(); changed(); } }, '↺');
    sync.push(show); show();
    return h('div', { class: 'edrow edinline' }, h('label', {}, label), h('div', { class: 'edctl' }, input, reset));
  }
  function choiceRow(label, options, get, set, hint) {
    const f = selectField(label, options, get(), (v) => { set(v); changed(); }, hint);
    const sel = f.querySelector('select');
    sync.push(() => { sel.value = get(); });
    return f;
  }
  function toggleRow(label, key, dflt) {
    const t = toggle(label, S.design[key] === undefined ? dflt : S.design[key], (v) => { S.design[key] = v; changed(); });
    sync.push(() => { t.querySelector('input').checked = S.design[key] === undefined ? dflt : S.design[key]; });
    return t;
  }
  function section(title, ...rows) { return h('details', { class: 'edsec', open: true }, h('summary', {}, title), h('div', { class: 'edbody' }, ...rows)); }

  function faceBoxRow() {
    const DEFAULT_BOX = [1.5, 65, 25, 97];
    const on = h('input', { type: 'checkbox' });
    const inputs = ['Left', 'Top', 'Right', 'Bottom'].map((t, i) => {
      const n = h('input', { type: 'number', min: 0, max: 100, step: 0.5, class: 'ednum', 'aria-label': 'Facecam box ' + t });
      n.addEventListener('change', () => { const b = (S.layout.face_box || DEFAULT_BOX).slice(); b[i] = Math.max(0, Math.min(100, Number(n.value))); S.layout.face_box = b; show(); changed(); });
      return n;
    });
    const show = () => { const b = S.layout.face_box; on.checked = !!b; inputs.forEach((n, i) => { n.disabled = !b; n.value = b ? b[i] : DEFAULT_BOX[i]; }); };
    on.addEventListener('change', () => { if (on.checked) S.layout.face_box = DEFAULT_BOX.slice(); else delete S.layout.face_box; show(); changed(); });
    sync.push(show); show();
    return h('div', { class: 'edrow' }, h('label', { class: 'edauto' }, on, 'Draw the facecam box by hand (otherwise the app looks for it)'),
      h('div', { class: 'edbox' }, ...['Left', 'Top', 'Right', 'Bottom'].map((t, i) => h('label', {}, t + ' %', inputs[i]))),
      h('div', { class: 'hint' }, 'Where the streamer\'s face is in the original picture, as a share of its width and height. The sample picture has it at the bottom left.'));
  }

  const replaceIn = (obj, src) => { Object.keys(obj).forEach((k) => delete obj[k]); Object.assign(obj, JSON.parse(JSON.stringify(src))); };      // the sliders keep their own pointer to S.layout and S.design: change them in place

  /* "Talk to the Editor": say what you want, the AI answers with a list of settings to change (checked by the app), they are applied like you moved the controls, and Undo brings the last look back */
  function askBox() {
    const talk = [];                                                       // what was said, for follow-ups like "a bit more"
    const undo = [];                                                       // the Editor as it was before each change
    const snap = () => JSON.parse(JSON.stringify({ reframe: S.reframe, format: S.format, backdrop: S.backdrop, caption_style: S.caption_style, title_mode: S.title_mode,
      layout: S.layout, design: S.design, mark_text: S.mark_text, mark_pos: S.mark_pos }));
    const restore = (v) => {
      S.reframe = v.reframe; S.format = v.format; S.backdrop = v.backdrop; S.caption_style = v.caption_style; S.title_mode = v.title_mode; S.mark_text = v.mark_text; S.mark_pos = v.mark_pos;
      replaceIn(S.layout, v.layout); replaceIn(S.design, v.design);
      sync.forEach((f) => f()); changed();
    };
    const apply = (ch) => {
      undo.push(snap());
      ['reframe', 'format', 'backdrop', 'caption_style', 'title_mode'].forEach((k) => { if (ch[k] !== undefined) S[k] = ch[k]; });
      if (ch.watermark_text !== undefined) S.mark_text = ch.watermark_text;
      if (ch.watermark_pos !== undefined) S.mark_pos = ch.watermark_pos;
      [[S.design, ch.design], [S.layout, ch.layout]].forEach(([store, list]) => Object.entries(list || {}).forEach(([k, v]) => { if (v === null) delete store[k]; else store[k] = v; }));
      sync.forEach((f) => f()); changed();
    };
    const input = h('input', { type: 'text', class: 'askin', maxlength: 400, placeholder: 'Tell the Editor what to change, for example: make the captions yellow and bigger', 'aria-label': 'Tell the Editor what to change' });
    const reply = h('div', { class: 'askreply', 'aria-live': 'polite' });
    const undoBtn = h('button', { class: 'btn small ghost', type: 'button', style: { display: 'none' }, onclick: () => {
      const v = undo.pop(); if (!v) return;
      restore(v); reply.textContent = 'Put it back the way it was.'; undoBtn.style.display = undo.length ? '' : 'none';
    } }, 'Undo');
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Change it');
    async function send() {
      const text = input.value.trim();
      if (!text) { input.focus(); return; }
      go.disabled = input.disabled = true; reply.classList.remove('bad'); reply.textContent = 'Thinking...';
      try {
        const r = await api('POST', '/api/editor/ask', { message: text, history: talk.slice(-6), state: snap() });
        talk.push({ role: 'user', text }, { role: 'assistant', text: r.reply });
        reply.textContent = r.reply;
        if (Object.keys(r.changes || {}).length) { apply(r.changes); undoBtn.style.display = ''; }
        input.value = '';
      } catch (e) { reply.classList.add('bad'); reply.textContent = e.message; }
      go.disabled = input.disabled = false; input.focus();
    }
    go.addEventListener('click', send);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); send(); } });
    const chips = ['Make the captions bigger', 'Make the captions yellow', 'Put the face on top', 'Make the title gold', 'Move the captions to the middle'].map((t) => h('button', { class: 'askchip', type: 'button', onclick: () => { input.value = t; input.focus(); } }, t));
    return h('div', { class: 'askbox card' }, h('div', { class: 'askrow' }, input, go, undoBtn), h('div', { class: 'askchips' }, ...chips), reply);
  }

  function build() {
    const L = info.limits;
    const source = selectField('Preview with', [['sample', 'A made-up sample picture'], ...info.samples.map((s) => [s.pid + ':' + s.idx, s.label])], S.source, (v) => { S.source = v; momentRow.style.display = v === 'sample' ? 'none' : ''; const s = info.samples.find((x) => x.pid + ':' + x.idx === v); moment.max = s ? Math.max(1, Math.floor(s.seconds)) : 30; schedule(); },
      'Your own clips show the real picture, and the real facecam the app finds.');
    const moment = h('input', { type: 'range', min: 0, max: 30, step: 0.5, value: 1, 'aria-label': 'Moment in the clip' });
    moment.addEventListener('input', () => { S.t = Number(moment.value); schedule(); });
    const momentRow = h('div', { class: 'edrow', style: { display: 'none' } }, h('label', {}, 'Moment in the clip'), h('div', { class: 'edctl' }, moment));
    const target = selectField('Update', [['streams', 'New stream clips and the streams being watched now'], ['all-streams', 'Every stream project in my list too'],
      ...info.projects.map((p) => [p.id, 'Only the project: ' + p.title])], 'streams', () => {}, 'Where the changes go when you press Update.');
    const reexport = toggle('Export the clips that are already exported again', true, () => {});
    const update = h('button', { class: 'btn primary', onclick: async (e) => {
      e.target.disabled = true;
      try {
        const r = await api('POST', '/api/editor/apply', { target: target.querySelector('select').value, reframe: S.reframe, format: S.format, backdrop: S.backdrop,
          caption_style: S.caption_style, title_mode: S.title_mode, layout: S.layout, design: S.design, watermark_text: S.mark_text, watermark_pos: S.mark_pos,
          reexport: reexport.querySelector('input').checked });
        toast(r.queued ? `Updated. Exporting ${r.queued} clip${r.queued === 1 ? '' : 's'} again with the new look; new clips use it too.` : 'Updated. New clips use this look; clips already exported show "Re-export".');
      } catch (err) { toast(err.message, true); }
      e.target.disabled = false;
    } }, icon('check', 16), 'Update');
    const resetAll = h('button', { class: 'btn ghost', onclick: () => { replaceIn(S.layout, {}); replaceIn(S.design, {}); S.reframe = 'facecam'; S.format = 'vertical'; S.backdrop = 'blur'; S.caption_style = 'pop'; S.title_mode = 'hook'; sync.forEach((f) => f()); refresh(); } }, 'Start again from the app\'s look');

    const designPos = (key, label, presetKey, presetOptions) => h('div', {}, numberRow(S.design, key, label, key === 'title_y' ? 3 : 5, key === 'title_y' ? 90 : 95, 0, { auto: true, keepDefault: true, autoStart: key === 'title_y' ? 10 : 78, hint: 'How far down the frame the middle of the words sits. Auto uses the preset below.' }),
      choiceRow('Preset (used while Position is Auto)', presetOptions, () => S.design[presetKey] || presetOptions[0][0], (v) => { S.design[presetKey] = v; }));

    panel.replaceChildren(
      section('Look',
        (() => {
          const f = choiceRow('Framing', REFRAMES, () => S.reframe, (v) => { S.reframe = v; fsw.update(); });
          const fsw = faceSwitch(() => S.reframe, (v) => { S.reframe = v; f.querySelector('select').value = v; fsw.update(); changed(); });
          sync.push(fsw.update);
          f.append(galleryLink(() => S.reframe, (v) => { S.reframe = v; f.querySelector('select').value = v; fsw.update(); changed(); }));
          return h('div', { class: 'edgroup' }, h('div', { class: 'edrow' }, h('label', {}, 'Which goes on top?'), fsw.el, h('div', { class: 'hint' }, 'One click to swap the streamer and the gameplay. It sets Framing below.')), f);
        })(),
        choiceRow('Shape', FORMATS, () => S.format, (v) => { S.format = v; }),
        choiceRow('Background behind the picture', BACKDROPS, () => S.backdrop, (v) => { S.backdrop = v; }),
        choiceRow('Captions', CAPTION_STYLES, () => S.caption_style, (v) => { S.caption_style = v; }),
        choiceRow('Title', TITLES, () => S.title_mode, (v) => { S.title_mode = v; })),
      section('Game and face panels (the two layouts with a webcam panel)',
        layoutRow('top', 'Space above, for the title', '% of the frame height'),
        layoutRow('bottom', 'Space below'),
        layoutRow('gap', 'Space between the two panels'),
        layoutRow('game_share', 'How much room the gameplay gets', 'The face gets the rest. 62 means gameplay about 6 parts and face about 4. Higher = bigger gameplay, smaller face.'),
        layoutRow('game_zoom', 'Zoom into the game picture'),
        layoutRow('game_x', 'Move the game picture left or right'),
        layoutRow('game_y', 'Move the game picture up or down'),
        layoutRow('face_scale', 'Width of the face panel (smaller = a sharper face)'),
        layoutRow('face_x', 'Move the face panel left or right'),
        layoutRow('face_zoom', 'Zoom into the face'),
        layoutRow('face_focus', 'Show more of the top or the bottom of the face', '0 = the top of the webcam picture, 100 = the bottom. It only matters when the panel is wider than the webcam picture, so a little has to be cut off.'),
        layoutRow('face_pan_x', 'Move what the camera shows left or right', 'Brings a face that is half out of the camera panel back to the middle. 0 = as the app found it; the sign says which way.'),
        layoutRow('face_pan_y', 'Move what the camera shows up or down', 'The same, up or down.'),
        faceBoxRow()),
      section('Watermark (on every clip)',
        (() => {
          const text = h('input', { type: 'text', value: S.mark_text, maxlength: 24, placeholder: 'Type what it should say, e.g. @WantedLevel', 'aria-label': 'Watermark words' });
          text.addEventListener('input', () => { S.mark_text = text.value; changed(); });
          sync.push(() => { text.value = S.mark_text; });
          return h('div', { class: 'field' }, h('label', {}, 'Words'), text, h('div', { class: 'hint' }, 'Empty = the app\'s own name mark. It plays over and over in the corner; you never place it by hand. Saved for every clip when you press Update.'));
        })(),
        markRows()),
      section('Cropped layouts (follow the player, follow the action, face, centre)',
        layoutRow('crop_zoom', 'Zoom in'),
        layoutRow('crop_x', 'Move the picture left or right'),
        layoutRow('crop_y', 'Move the picture up or down')),
      section('Whole-screen layout',
        layoutRow('picture_scale', 'Size of the picture'),
        layoutRow('picture_y', 'Move the picture up or down')),
      section('Title',
        numberRow(S.design, 'title_scale', 'Size', 50, 200, 100),
        designPos('title_y', 'Position', 'hook_position', [['top', 'Top'], ['middle', 'Middle']]),
        choiceRow('Style', HOOK_STYLE_LIST, () => S.design.hook_style || 'clean', (v) => { S.design.hook_style = v; sync.forEach((f) => f()); }),
        colorRow('hook_color', 'Words colour'), colorRow('hook_bg', 'Outline or box colour')),
      section('Captions',
        numberRow(S.design, 'caption_scale', 'Size', 50, 200, 100),
        designPos('caption_y', 'Position', 'position', [['bottom', 'Bottom'], ['middle', 'Middle'], ['top', 'Top']]),
        choiceRow('Font', info.fonts.map((f) => [f, f]), () => S.design.font || 'Arial', (v) => { S.design.font = v; }),
        numberRow(S.design, 'words', 'Words on screen at once', 1, 5, 3),
        colorRow('text', 'Words colour'), colorRow('highlight', 'Word being spoken'), colorRow('outline', 'Outline colour'),
        toggleRow('Capital letters', 'upper', true), toggleRow('Colour the word being spoken', 'highlight_on', true)));
    const guides = toggle('Show the outlines of the panels', S.guides, (v) => { S.guides = v; changed(); });
    const campPick = selectField('Show the banner of a campaign', campOptions([['', 'None (just the clip)']]), S.campaign, (v) => { S.campaign = v; changed(); }, 'Only to look at it here. Campaigns are set up on the Campaigns page.');
    const lookName = h('input', { type: 'text', maxlength: 40, placeholder: 'Name it, e.g. Streamer on top', 'aria-label': 'Name for this design' });
    const saveLook = h('button', { class: 'btn', type: 'button', onclick: async () => {
      if (!lookName.value.trim()) { toast('Give the design a name first.', true); lookName.focus(); return; }
      try {
        await api('POST', '/api/looks/editor', { name: lookName.value, reframe: S.reframe, format: S.format, backdrop: S.backdrop, caption_style: S.caption_style, title_mode: S.title_mode, layout: S.layout, design: S.design });
        toast(`Saved as "${lookName.value.trim()}". Pick it under "My custom design" on the Streams page, or with Looks in a project.`); lookName.value = '';
      } catch (err) { toast(err.message, true); }
    } }, icon('sparkle', 15), 'Save as my design');
    const saveBox = h('div', { class: 'edupdate' }, h('b', {}, 'Keep this design'), h('div', { class: 'linkrow' }, lookName, saveLook),
      h('div', { class: 'hint' }, 'Saves what you see here under a name, so you can pick it later for stream clips (Streams page, My custom design) or for a project (Looks). It does not change any clip by itself.'));
    previewBox.replaceChildren(h('div', { class: 'dhead' }, 'Preview'), frame, note, guides, campPick, source, momentRow, h('div', { class: 'edupdate' }, target, reexport, h('div', { class: 'wacts' }, update, resetAll)), saveBox);
  }

  root.append(h('div', { class: 'section-title', style: { marginTop: '8px' } }, h('h2', {}, 'Editor')),
    h('p', { class: 'hint', style: { margin: '0 0 12px' } }, 'Change anything on the left and the picture on the right follows. Nothing changes in your clips until you press Update.'),
    h('div', { class: 'editorgrid' }, panel, previewBox));
  return {
    root,
    async start() {
      try { info = await api('GET', '/api/editor'); } catch (e) { fill(panel, h('div', { class: 'err' }, icon('alert', 22), h('div', {}, e.message))); return; }
      const st = info.stream || {}, cfg = info.settings || {};
      S.reframe = st.reframe || 'facecam'; S.format = st.format || cfg.format || 'vertical'; S.backdrop = st.backdrop || 'blur';
      S.caption_style = st.caption_style || cfg.caption_style || 'pop'; S.title_mode = st.title_mode === 'none' ? 'none' : st.title_mode || 'hook';
      S.layout = { ...(st.layout || {}) }; S.design = { ...(st.design || {}) };
      S.mark_text = cfg.watermark_text || ''; S.mark_pos = cfg.watermark_pos || 'top-right';
      await loadCampaigns();
      build(); refresh();
      root.insertBefore(askBox(), root.querySelector('.editorgrid'));
    },
    destroy() { dead = true; clearTimeout(timer); if (lastUrl) URL.revokeObjectURL(lastUrl); },
  };
}

/* ------------------------------------------------------------------ campaigns */
// A campaign is a banner picture on the video plus the rules the posts have to follow. You can run several; a clip is a campaign clip or not.
const CAMPS = { list: [], stream: '', sig: '' };
async function loadCampaigns() {
  try {
    const d = await api('GET', '/api/campaigns');
    CAMPS.list = d.campaigns; CAMPS.stream = d.stream || '';
    CAMPS.sig = d.campaigns.map((c) => c.id + ':' + c.name).join('|');
  } catch (e) { /* the list stays as it was */ }
  return CAMPS;
}
const campOptions = (first) => [...first, ...CAMPS.list.map((c) => [c.id, c.name])];
const campById = (id) => CAMPS.list.find((c) => c.id === id) || null;
const CORNERS = [['top-left', 'Top left'], ['top-right', 'Top right'], ['bottom-left', 'Bottom left'], ['bottom-right', 'Bottom right']];
const campThumb = (c) => (c.banner ? h('img', { class: 'camp-thumb', alt: '', src: mediaUrl('/api/campaigns/' + c.id + '/banner', { v: c.banner.rev }) }) : h('div', { class: 'camp-thumb none' }, icon('tag', 20)));

function ruleChips(rules) {
  const r = rules || {}, out = [];
  (r.hashtags || []).forEach((t) => out.push(t));
  if (r.add_text) out.push('A line in the description');
  (r.title_words || []).forEach((w) => out.push(`Title says "${w}"`));
  if (r.min_seconds || r.max_seconds) out.push(r.min_seconds && r.max_seconds ? `${r.min_seconds} to ${r.max_seconds} seconds` : r.max_seconds ? `Up to ${r.max_seconds} seconds` : `At least ${r.min_seconds} seconds`);
  if ((r.notes || []).length) out.push(`${r.notes.length} other rule${r.notes.length === 1 ? '' : 's'}`);
  if (r.submit_minutes) out.push(`Submit within ${r.submit_minutes} min`);
  return out.map((t) => h('span', { class: 'tag' }, t));
}

function openCampaignEditor(existing, done) {
  const c = existing ? JSON.parse(JSON.stringify(existing)) : { name: '', banner: null, banner_pos: 'bottom-right', banner_pct: 40, banner_opacity: 100, rules: {} };
  const r = c.rules || {};
  let file = null, removed = false, objectUrl = null, anim = null;
  const isMovie = (f) => /\.(mp4|mov|webm|m4v|mkv)$/i.test(f.name) || /^video\//.test(f.type);         // a video in the preview is played; a gif or picture is shown as it is
  const isMoving = (f) => isMovie(f) || /\.gif$/i.test(f.name);
  const cutGreen = h('input', { type: 'checkbox', checked: true, 'aria-label': 'Cut out the green background' });
  const cutRow = h('label', { class: 'cutrow', style: 'display:none' }, cutGreen, h('span', {}, 'Cut out the green background'));
  const name = h('input', { type: 'text', value: c.name, maxlength: 40, placeholder: 'e.g. ClipUp, GTA 6 clips', 'aria-label': 'Campaign name' });
  // the preview: the sample picture with the banner laid over it where it will really be
  const base = h('img', { class: 'cp-base', alt: '' }), banner = h('img', { class: 'cp-banner', alt: '' });
  const stage = h('div', { class: 'cp-stage' }, base, banner);
  layoutThumb('facecam').then((url) => { base.src = url; }).catch(() => {});
  let bx = c.banner_x != null ? c.banner_x : null, by = c.banner_y != null ? c.banner_y : null, lastCorner = c.banner_pos;      // placed anywhere: where the middle of it is, in percent
  const corner = h('select', { 'aria-label': 'Where the banner sits' }, [...CORNERS, ['free', 'Anywhere (drag it on the picture)']].map(([v, t]) => h('option', { value: v }, t)));
  corner.value = bx != null ? 'free' : c.banner_pos;
  const isFree = () => corner.value === 'free';
  const xs = h('input', { type: 'range', min: 0, max: 100, step: 0.5, 'aria-label': 'Banner, left to right' });
  const ys = h('input', { type: 'range', min: 0, max: 100, step: 0.5, 'aria-label': 'Banner, up and down' });
  const clamp = (v) => Math.max(0, Math.min(100, Math.round(v * 10) / 10));
  const cornerCenter = (pos) => {                                             // about where a corner puts the middle of the banner
    const ar = banner.naturalWidth && banner.naturalHeight ? banner.naturalHeight / banner.naturalWidth : 0.25;
    const w = Number(pct.value), hh = w * ar * (9 / 16), [v, hz] = pos.split('-');
    return [clamp(hz === 'left' ? 4 + w / 2 : 96 - w / 2), clamp(v === 'top' ? 5 + hh / 2 : 93 - hh / 2)];
  };
  const pct = h('input', { type: 'range', min: 8, max: 60, step: 1, value: c.banner_pct, 'aria-label': 'Banner width' });
  const pctNum = h('b', {}, c.banner_pct + '%');
  const strength = h('select', { 'aria-label': 'Strength' }, [[100, '100% (solid)'], [75, '75%'], [50, '50% (see-through)']].map(([v, t]) => h('option', { value: v }, t)));
  strength.value = String(c.banner_opacity);
  if (!strength.value) strength.value = '100';
  const fileIn = h('input', { type: 'file', accept: 'image/*,video/*,.gif,.mp4,.mov,.webm', hidden: true });
  const fileName = h('span', { class: 'hint' });
  const stopAnim = () => { if (anim) { anim.stop = true; anim = null; } };
  const greenEdge = (cx, w, hh) => {                                            // true when the corners of the picture are a flat green screen
    let r = 0, g = 0, b = 0, n = 0, seen = 0;
    const m = Math.max(2, Math.min(8, Math.floor(Math.min(w, hh) / 10)));
    for (const [x, y] of [[0, 0], [w - m, 0], [0, hh - m], [w - m, hh - m]]) {
      const d = cx.getImageData(x, y, m, m).data;
      for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; seen += d[i + 3]; n++; }
    }
    if (!seen) return null;                                                      // nothing was drawn yet: look again on the next picture
    r /= n; g /= n; b /= n;
    return g > 120 && g > r * 1.8 && g > b * 1.8;
  };
  const playMoving = (url, keyed) => {                                           // the moving watermark in the preview: the video with the green cut out, drawn again and again
    stopAnim();
    const me = anim = { stop: false };
    const v = document.createElement('video');
    v.muted = true; v.loop = true; v.playsInline = true; v.src = url;
    const cv = document.createElement('canvas'), cx = cv.getContext('2d', { willReadFrequently: true });
    let last = 0, green = null;
    const tick = (now) => {
      if (me.stop || !banner.isConnected) { v.pause(); v.removeAttribute('src'); v.load(); return; }
      if (v.videoWidth && v.readyState >= 2 && now - last > 70) {                                     // about 14 pictures a second is plenty for a preview
        last = now;
        const k = Math.min(1, 420 / v.videoWidth);
        cv.width = Math.max(2, Math.round(v.videoWidth * k)); cv.height = Math.max(2, Math.round(v.videoHeight * k));
        cx.drawImage(v, 0, 0, cv.width, cv.height);
        if (green === null) green = keyed === 'auto' ? greenEdge(cx, cv.width, cv.height) : !!keyed;
        if (green === null) { requestAnimationFrame(tick); return; }
        if (green) {
          const img = cx.getImageData(0, 0, cv.width, cv.height), a = img.data;
          for (let i = 0; i < a.length; i += 4) { if (a[i + 1] > 100 && a[i + 1] > a[i] * 1.5 && a[i + 1] > a[i + 2] * 1.5) a[i + 3] = 0; }
          cx.putImageData(img, 0, 0);
        }
        banner.dataset.src = 'live'; banner.src = cv.toDataURL('image/png');
      }
      requestAnimationFrame(tick);
    };
    v.play().catch(() => {});
    requestAnimationFrame(tick);
  };
  const paintBanner = () => {
    const savedMoving = !!(c.banner && !removed && !file && c.banner.moving);
    const src = file ? objectUrl : (c.banner && !removed ? mediaUrl('/api/campaigns/' + c.id + '/banner', { v: c.banner.rev }) : '');
    banner.style.display = src ? '' : 'none';
    cutRow.style.display = file && isMoving(file) ? '' : 'none';
    if (!src) stopAnim();
    const wantLive = (file && isMovie(file)) ? 'new:' + objectUrl + cutGreen.checked : (savedMoving ? 'old:' + c.banner.rev : '');
    if (wantLive) {
      if (banner.dataset.live !== wantLive) {
        banner.dataset.live = wantLive;
        if (file) playMoving(objectUrl, cutGreen.checked ? 'auto' : false);
        else playMoving(mediaUrl('/api/campaigns/' + c.id + '/banner-video', { v: c.banner.rev }), c.banner.key === 'green');
      }
    } else {
      if (banner.dataset.live) { stopAnim(); banner.dataset.live = ''; banner.dataset.src = ''; }
      if (src && banner.dataset.src !== src) { banner.src = src; banner.dataset.src = src; }
    }
    banner.style.width = pct.value + '%';
    banner.style.opacity = Number(strength.value) / 100;
    if (isFree()) {
      banner.style.left = bx + '%'; banner.style.top = by + '%'; banner.style.right = 'auto'; banner.style.bottom = 'auto'; banner.style.transform = 'translate(-50%, -50%)';
    } else {
      const [v, hz] = corner.value.split('-');
      banner.style.left = hz === 'left' ? '4%' : 'auto'; banner.style.right = hz === 'right' ? '4%' : 'auto';
      banner.style.top = v === 'top' ? '5%' : 'auto'; banner.style.bottom = v === 'bottom' ? '7%' : 'auto'; banner.style.transform = '';
    }
    const [cx, cy] = isFree() ? [bx, by] : cornerCenter(corner.value);
    xs.value = cx; ys.value = cy;
    pctNum.textContent = pct.value + '%';
    fileName.textContent = file ? file.name : (c.banner && !removed ? c.banner.name + (c.banner.moving ? (c.banner.key === 'green' ? ' (moving, green cut out)' : ' (moving)') : '') : 'Nothing yet');
  };
  [pct, strength, cutGreen].forEach((el) => el.addEventListener('input', paintBanner));
  banner.addEventListener('load', paintBanner);
  corner.addEventListener('input', () => {
    if (isFree()) { [bx, by] = cornerCenter(lastCorner); } else { lastCorner = corner.value; bx = by = null; }
    paintBanner();
  });
  [xs, ys].forEach((el) => el.addEventListener('input', () => {
    if (!isFree()) { lastCorner = corner.value; corner.value = 'free'; }
    bx = Number(xs.value); by = Number(ys.value); paintBanner();
  }));
  let drag = null;                                                              // drag the banner on the picture
  banner.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const sr = stage.getBoundingClientRect(), br = banner.getBoundingClientRect();
    drag = { dx: e.clientX - (br.left + br.width / 2), dy: e.clientY - (br.top + br.height / 2), sr };
    if (!isFree()) { lastCorner = corner.value; [bx, by] = cornerCenter(corner.value); corner.value = 'free'; paintBanner(); }
    banner.setPointerCapture(e.pointerId);
  });
  banner.addEventListener('pointermove', (e) => {
    if (!drag) return;
    bx = clamp((e.clientX - drag.dx - drag.sr.left) / drag.sr.width * 100); by = clamp((e.clientY - drag.dy - drag.sr.top) / drag.sr.height * 100); paintBanner();
  });
  ['pointerup', 'pointercancel'].forEach((ev) => banner.addEventListener(ev, () => { drag = null; }));
  fileIn.addEventListener('change', () => {
    const f = fileIn.files[0]; fileIn.value = '';
    if (!f) return;
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    file = f; removed = false; objectUrl = URL.createObjectURL(f); paintBanner();
  });
  const tags = h('input', { type: 'text', value: (r.hashtags || []).join(' '), placeholder: '#clipup #gta6', 'aria-label': 'Hashtags the post must have' });
  const addText = h('textarea', { class: 'multi', rows: 2, placeholder: 'Clipped with ClipUp.live', 'aria-label': 'Lines to add to the description' }, (r.add_text || ''));
  const titleWords = h('input', { type: 'text', value: (r.title_words || []).join(', '), placeholder: 'GTA 6', 'aria-label': 'Words the title must say' });
  const minS = h('input', { type: 'number', min: 3, max: 300, value: r.min_seconds || '', placeholder: 'any', 'aria-label': 'Shortest clip in seconds' });
  const maxS = h('input', { type: 'number', min: 3, max: 300, value: r.max_seconds || '', placeholder: 'any', 'aria-label': 'Longest clip in seconds' });
  const notes = h('textarea', { class: 'multi', rows: 3, placeholder: 'One rule per line, for example:\nPost between 5pm and 9pm\nTag the creator in the first comment', 'aria-label': 'Other rules' }, (r.notes || []).join('\n'));
  const link = h('input', { type: 'text', value: r.link || '', placeholder: 'https://... (the campaign page, optional)', 'aria-label': 'Campaign link' });
  const submitMin = h('input', { type: 'number', min: 1, max: 1440, value: r.submit_minutes || '', placeholder: 'no limit', 'aria-label': 'Submit within this many minutes of posting' });
  const field = (label, control, hint) => h('div', { class: 'dfield' }, h('label', {}, label), control, hint ? h('div', { class: 'hint' }, hint) : null);
  const save = h('button', { class: 'btn primary', onclick: async () => {
    if (!name.value.trim()) { toast('Give the campaign a name.', true); name.focus(); return; }
    save.disabled = true;
    const body = { name: name.value, banner_pos: isFree() ? lastCorner : corner.value, banner_x: isFree() ? bx : null, banner_y: isFree() ? by : null, banner_pct: Number(pct.value), banner_opacity: Number(strength.value),
      rules: { hashtags: tags.value, add_text: addText.value, title_words: titleWords.value, min_seconds: Number(minS.value) || 0, max_seconds: Number(maxS.value) || 0, notes: notes.value, link: link.value, submit_minutes: Number(submitMin.value) || 0 } };
    try {
      let id = c.id;
      if (id) await api('POST', '/api/campaigns/' + id, body); else id = (await api('POST', '/api/campaigns', body)).saved;
      if (removed && c.banner && !file) await api('DELETE', `/api/campaigns/${id}/banner`);
      if (file) {
        const res = await fetch(`/api/campaigns/${id}/banner?name=` + encodeURIComponent(file.name) + (isMoving(file) ? '&key=' + (cutGreen.checked ? 'auto' : 'none') : ''), { method: 'POST', headers: { 'X-Token': TOKEN }, body: file });
        const d = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(d.error || `Upload failed (${res.status})`);
      }
      await loadCampaigns();
      m.close();
      toast(existing ? 'Saved. Clips in this campaign show "Re-export" if the banner changed.' : 'Campaign saved. Choose it for a project, a clip or the streams.');
      if (done) done(id);
    } catch (e) { toast(e.message, true); save.disabled = false; }
  } }, icon('check', 16), existing ? 'Save' : 'Add the campaign');
  const m = openModal(h('div', {},
    h('div', { class: 'mhead' }, h('div', {}, h('h2', {}, existing ? 'Edit the campaign' : 'New campaign'), h('div', { class: 'hint' }, 'A banner picture on the video, and the rules the posts have to follow.')),
      h('button', { class: 'btn icon ghost', onclick: () => m.close(), 'aria-label': 'Close' }, icon('x'))),
    h('div', { class: 'campedit' },
      h('div', { class: 'campform' },
        field('Name', name),
        h('div', { class: 'dfield' }, h('label', {}, 'Watermark or banner'),
          h('div', { class: 'wacts' }, h('button', { class: 'btn small', type: 'button', onclick: () => fileIn.click() }, icon('upload', 14), 'Choose file'),
            h('button', { class: 'btn small ghost', type: 'button', onclick: () => { file = null; removed = true; paintBanner(); } }, 'Remove'), fileIn, fileName),
          cutRow,
          h('div', { class: 'hint' }, 'What the campaign gives you: a picture (a PNG with a see-through background looks best) or a moving watermark (a video or gif, often on a green background). It plays over every clip of the campaign, the whole way through, instead of your logo.')),
        h('div', { class: 'row2' }, field('Where it sits', corner), field('Strength', strength)),
        h('div', { class: 'row2' }, field('Left to right', xs), field('Up and down', ys)),
        field('Width', h('div', { class: 'rangerow' }, pct, pctNum), 'How wide the banner is, as a share of the video. Drag the banner on the picture to put it anywhere.'),
        h('h3', { class: 'camp-h' }, 'Rules for the post'),
        field('Hashtags the post must have', tags, 'Added to the post for you, and kept there when you edit it.'),
        field('Lines to add to the description', addText, 'For example "Clipped with ClipUp.live". Added for you.'),
        field('Words the title must say', titleWords, 'Separate with commas. The app checks the title; it does not rewrite it.'),
        h('div', { class: 'row2' }, field('Shortest clip (seconds)', minS), field('Longest clip (seconds)', maxS)),
        field('Other rules', notes, 'Rules only you can check. Each gets a tick box on the clip.'),
        field('Submit within (minutes after posting)', submitMin, 'Some campaigns only take a post for a short time, for example 30 minutes. After you upload a clip from the app, a countdown shows until the time is up.'),
        field('Campaign page', link)),
      h('div', { class: 'cp-side' }, h('div', { class: 'dhead' }, 'Preview'), stage, h('div', { class: 'hint' }, 'A made-up picture. The banner sits where it will on the real clip. Drag it to move it.'))),
    h('div', { class: 'dfoot' }, save, h('button', { class: 'btn ghost', onclick: () => m.close() }, 'Cancel'))), { wide: true });
  paintBanner();
  setTimeout(() => name.focus(), 50);
}

function campaignsView() {
  const root = h('div', { class: 'page' });
  const streamSlot = h('div'), list = h('div', { class: 'campgrid' });
  let dead = false;
  const used = (n) => `${n} clip${n === 1 ? '' : 's'} in this campaign`;
  const card = (c) => h('div', { class: 'card campcard' },
    h('div', { class: 'camp-top' }, campThumb(c), h('div', { class: 'camp-name' }, h('b', {}, c.name), h('small', {}, used(c.clips || 0)))),
    h('div', { class: 'camp-chips' }, ruleChips(c.rules), ruleChips(c.rules).length ? null : h('span', { class: 'hint' }, 'No posting rules')),
    h('div', { class: 'wacts' },
      h('button', { class: 'btn small', onclick: () => openCampaignEditor(c, load) }, icon('edit', 14), 'Edit'),
      c.rules && c.rules.link ? h('a', { class: 'btn small ghost', href: c.rules.link, target: '_blank', rel: 'noopener' }, 'Campaign page') : null,
      h('button', { class: 'btn small ghost danger', onclick: async () => {
        if (!confirm(`Delete the campaign "${c.name}"? Clips in it stop being campaign clips (exported videos keep their banner until you export them again).`)) return;
        try { await api('DELETE', '/api/campaigns/' + c.id); await load(); } catch (e) { toast(e.message, true); }
      } }, icon('trash', 14), 'Delete')));
  function paint() {
    const sel = selectField('', campOptions([['', 'No campaign']]), CAMPS.stream, async (v) => {
      try { await api('POST', '/api/campaigns/stream', { campaign: v }); CAMPS.stream = v; toast(v ? 'The clips streams make are for this campaign from now on (clips already exported show "Re-export").' : 'Stream clips are not for a campaign now.'); }
      catch (e) { toast(e.message, true); }
    });
    sel.querySelector('label').remove();
    fill(streamSlot, CAMPS.list.length ? h('div', { class: 'card camp-stream' }, h('div', {}, h('b', {}, 'Clips the streams make by themselves'), h('div', { class: 'hint' }, 'Are made for this campaign: its banner and its rules. You can still change one clip in its project.')), sel) : null);
    fill(list, CAMPS.list.length ? CAMPS.list.map(card)
      : h('div', { class: 'empty' }, 'No campaigns yet. A campaign is the banner picture a campaign asks for on the video, plus the rules for the post (hashtags, a line in the description, words in the title, a length). Add one and choose it for a project, a clip or your streams.'));
  }
  async function load() { await loadCampaigns(); if (!dead) paint(); }
  root.append(
    h('div', { class: 'dash-head' }, h('div', {}, h('h1', {}, 'Campaigns'), h('p', { class: 'hint' }, 'Run several at once. Every clip is a campaign clip or not.')),
      h('button', { class: 'btn primary', onclick: () => openCampaignEditor(null, load) }, icon('plus', 16), 'New campaign')),
    streamSlot, list);
  return { root, start() { load(); }, destroy() { dead = true; } };
}

/* ------------------------------------------------------------------ the music library */
function musicView() {
  const root = h('div', { class: 'page' });
  const mine = h('div', { class: 'songgrid' }), built = h('div', { class: 'songgrid' });
  let dead = false, info = { songs: [] };
  const file = h('input', { type: 'file', multiple: true, accept: '.mp3,.m4a,.aac,.wav,.ogg,.flac,.opus,.mp4,.mkv,.mov,.webm', style: { display: 'none' } });
  const bar = h('i'), statusText = h('span'), status = h('div', { class: 'upstatus', hidden: true, role: 'status' }, statusText, h('div', { class: 'upbar2' }, bar));
  const say = (text, state, frac) => {
    if (dead) return;
    if (state === 'idle') { status.hidden = true; return; }
    status.hidden = false; status.className = 'upstatus ' + (state || '');
    statusText.textContent = text; bar.style.width = state === 'busy' ? Math.round((frac || 0) * 100) + '%' : '0';
    status.querySelector('.upbar2').style.display = state === 'busy' ? '' : 'none';
  };
  const take = async (files) => {
    if (!files.length) return;
    const r = await uploadSongFiles(files, say);
    if (r.brand && !dead) { info = r.brand; paint(); }
  };
  file.addEventListener('change', () => { const files = [...file.files]; file.value = ''; take(files); });
  const choose = async () => {
    if (isPublic()) { file.click(); return; }
    const r = await addSongsFromComputer(say, () => file.click());
    if (r.brand && !dead) { info = r.brand; paint(); }
  };
  const SONG_LINKS = ['https://www.youtube.com/watch?v=9wCfNFmpL1s', 'https://www.youtube.com/watch?v=9E6b3swbnWg'];
  const yt = (() => {                                       // songs from YouTube: only the sound is taken, on this computer
    const input = h('input', { type: 'text', placeholder: 'Paste a YouTube link, or type a song name', 'aria-label': 'YouTube link or song name' });
    const results = h('div', { class: 'sfresults' });
    const addLink = async (url, label) => {
      say(`Getting ${label} from YouTube... (a few seconds)`, 'busy', 1);
      try { info = await api('POST', '/api/music/from-link', { url }); paint(); say(`Added ${label}. It is in My songs.`, 'done'); }
      catch (e) { say(e.message, 'bad'); }
    };
    const find = async (q) => {
      const text = String(q === undefined ? input.value : q).trim();
      if (!text) return;
      input.value = text; fill(results, h('div', { class: 'hint' }, 'Looking...'));
      try {
        const r = await api('POST', '/api/music/search', { q: text });
        fill(results, r.results.length ? r.results.map((x) => h('div', { class: 'sfrow' },
          h('div', { class: 'sfinfo' }, h('b', {}, x.title), h('small', {}, [x.channel, x.seconds ? fmtDur(x.seconds) : ''].filter(Boolean).join(' · '))),
          h('a', { class: 'btn small ghost', href: x.url, target: '_blank', rel: 'noopener', title: 'Listen to it on YouTube first' }, 'Listen'),
          h('button', { class: 'btn small primary', onclick: () => addLink(x.url, x.title) }, 'Add')))
          : h('div', { class: 'hint' }, 'Nothing found. Try other words.'));
      } catch (e) { fill(results, h('div', { class: 'hint warn' }, e.message)); }
    };
    input.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') find(); });
    const chip = (label, fn) => h('button', { type: 'button', class: 'chip-b', onclick: fn }, label);
    return h('div', { class: 'card sfcard' },
      h('h3', { class: 'cardh' }, 'Add from YouTube'),
      h('div', { class: 'hint' }, 'The app takes just the sound, on your computer.'),
      h('div', { class: 'sfbar' }, input, h('button', { class: 'btn primary', onclick: () => find() }, icon('search', 16), 'Find')),
      h('div', { class: 'chips sfchips' },
        chip('Add QKThr', () => addLink(SONG_LINKS[0], 'QKThr')), chip('Add my second song', () => addLink(SONG_LINKS[1], 'your second song')),
        ...['gta 6 edit sound', 'phonk', 'viral sound'].map((q) => chip('Find: ' + q, () => find(q)))),
      results);
  })();
  root.addEventListener('dragover', (e) => { e.preventDefault(); root.classList.add('dropping'); });
  root.addEventListener('dragleave', (e) => { if (e.target === root) root.classList.remove('dropping'); });
  root.addEventListener('drop', (e) => { e.preventDefault(); root.classList.remove('dropping'); take([...(e.dataTransfer ? e.dataTransfer.files : [])]); });
  const makeDefault = (x) => h('button', { class: 'btn small ghost', title: 'Streams, and projects that have not chosen a song, play this one', onclick: async () => {
    try { info = await api('POST', '/api/music/default?id=' + x.id); paint(); toast('Streams, and projects with no song of their own, play this one now.'); } catch (e) { toast(e.message, true); }
  } }, 'Make default');
  const row = (x) => h('div', { class: 'card songrow' },
    h('div', { class: 'song-top' }, h('span', { class: 'tile-ic' }, icon('music', 20)),
      h('div', { class: 'song-name' }, h('b', {}, x.builtin ? x.name : songName(x.name)), h('small', {}, (x.builtin ? x.about + ' · ' : '') + fmtDur(x.duration))),
      x.default ? h('span', { class: 'tag good', title: 'Streams, and projects that have not chosen a song, play this one' }, 'Default') : makeDefault(x),
      x.builtin ? null : h('button', { class: 'btn icon ghost small', title: 'Remove this song', 'aria-label': 'Remove ' + songName(x.name), onclick: async () => {
        if (!confirm(`Remove "${songName(x.name)}" from your songs? Clips you already exported keep it until you export them again.`)) return;
        try { info = await api('DELETE', '/api/music?id=' + x.id); paint(); } catch (e) { toast(e.message, true); }
      } }, icon('trash', 14))),
    h('audio', { controls: true, preload: 'none', src: mediaUrl('/media/music/' + x.id) }));
  function paint() {
    const list = info.songs || [];
    fill(mine, list.filter((x) => !x.builtin).map(row).concat(list.some((x) => !x.builtin) ? [] : [h('div', { class: 'empty small' }, 'Nothing here yet. Press Add songs to use your own.')]));
    fill(built, list.filter((x) => x.builtin).map(row));
  }
  root.addEventListener('play', (ev) => { root.querySelectorAll('audio').forEach((a) => { if (a !== ev.target) a.pause(); }); }, true);
  root.append(
    h('div', { class: 'dash-head' }, h('div', {}, h('h1', {}, 'Music'), h('p', { class: 'hint' }, 'Play a song to hear it. Pick one for each project in the Editor. Add sound files or videos (or drop them on this page): a video\'s sound is taken out.')),
      h('button', { class: 'btn primary', onclick: choose }, icon('upload', 16), 'Add songs'), file),
    status, yt,
    h('h2', { class: 'sechead' }, 'My songs'), mine,
    h('h2', { class: 'sechead' }, 'Built-in music'), h('p', { class: 'hint songnote' }, 'Made by the app, so nobody can claim it.'), built,
    h('p', { class: 'hint songnote' }, 'Songs by other artists can get a video muted or claimed on YouTube. Free ones: YouTube Studio, Audio library.'));
  async function load() { try { info = await api('GET', '/api/brand'); } catch (e) { toast(e.message, true); } if (!dead) paint(); }
  return { root, start() { load(); }, destroy() { dead = true; root.querySelectorAll('audio').forEach((a) => a.pause()); } };
}

/* ------------------------------------------------------------------ sound effects */
function soundsView() {
  const root = h('div', { class: 'page' });
  const mine = h('div', { class: 'songgrid' }), memes = h('div', { class: 'songgrid' }), basics = h('div', { class: 'songgrid' });
  let dead = false, info = { library: [], custom: [] }, filter = '', audio = null, playingKey = '';
  const file = h('input', { type: 'file', multiple: true, accept: '.mp3,.m4a,.aac,.wav,.ogg,.flac,.opus,.mp4,.mkv,.mov,.webm', style: { display: 'none' } });
  const bar = h('i'), statusText = h('span'), status = h('div', { class: 'upstatus', hidden: true, role: 'status' }, statusText, h('div', { class: 'upbar2' }, bar));
  const say = (text, state, frac) => {
    if (dead) return;
    if (state === 'idle') { status.hidden = true; return; }
    status.hidden = false; status.className = 'upstatus ' + (state || '');
    statusText.textContent = text; bar.style.width = state === 'busy' ? Math.round((frac || 0) * 100) + '%' : '0';
    status.querySelector('.upbar2').style.display = state === 'busy' ? '' : 'none';
  };
  const stop = () => { if (audio) { audio.pause(); audio = null; } playingKey = ''; root.querySelectorAll('.sfxplay.on').forEach((b) => b.classList.remove('on')); };
  const play = (key, url, btn) => {
    const same = playingKey === key; stop();
    if (same) return;
    audio = new Audio(url); playingKey = key; btn.classList.add('on');
    audio.onended = stop; audio.play().catch(() => { stop(); toast('Could not play that sound.', true); });
  };
  const take = async (files) => {
    if (!files.length) return;
    const problems = []; let added = 0;
    for (let i = 0; i < files.length; i++) {
      say(`Adding ${i + 1} of ${files.length}: ${files[i].name}`, 'busy', i / files.length);
      try {
        const r = await fetch('/api/sfx?name=' + encodeURIComponent(files[i].name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: files[i] });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || 'Upload failed (' + r.status + ')');
        info = { library: d.library, custom: d.custom }; added++;
      } catch (e) { problems.push(files[i].name + ': ' + e.message); }
    }
    if (dead) return;
    paint();
    say(added ? `Added ${added} sound${added === 1 ? '' : 's'}.` + (problems.length ? ' Not added: ' + problems.join(' ') : '') : problems.join(' '), problems.length && !added ? 'bad' : 'done');
  };
  file.addEventListener('change', () => { const files = [...file.files]; file.value = ''; take(files); });
  /* one long recording with many sounds: cut at the quiet gaps, then choose which pieces to keep */
  const splitBox = h('div');
  let split = null, splitAudio = null, splitStop = null;
  const stopSplitAudio = () => { if (splitAudio) { splitAudio.pause(); splitAudio.ontimeupdate = null; splitAudio = null; } root.querySelectorAll('.splitplay.on').forEach((b) => b.classList.remove('on')); };
  const fmtSec = (v) => (Math.round(v * 10) / 10).toFixed(1);
  const playPiece = (p, btn) => {
    const same = splitAudio && btn.classList.contains('on'); stopSplitAudio();
    if (same) return;
    splitAudio = new Audio(mediaUrl('/media/sfxpending/' + split.id)); btn.classList.add('on');
    splitAudio.addEventListener('loadedmetadata', () => { splitAudio.currentTime = p.start; splitAudio.play().catch(() => stopSplitAudio()); }, { once: true });
    splitAudio.ontimeupdate = () => { if (splitAudio && splitAudio.currentTime >= p.end) stopSplitAudio(); };
  };
  const closeSplit = async (cancel) => {
    stopSplitAudio();
    const id = split && split.id; split = null; renderSplit();
    if (cancel && id) api('POST', '/api/sfx/split/cancel', { id }).catch(() => {});
  };
  const openSplit = (d) => { split = { ...d, pieces: d.pieces.map((p) => ({ ...p, keep: true, name: '' })) }; renderSplit(); splitBox.scrollIntoView({ behavior: 'smooth', block: 'start' }); };
  const redetect = async (level) => {
    try { const d = await api('POST', '/api/sfx/split/detect', { id: split.id, level }); stopSplitAudio(); openSplit(d); } catch (e) { toast(e.message, true); }
  };
  function renderSplit() {
    if (!split) { fill(splitBox, null); return; }
    const num = (value, onChange) => { const i = h('input', { type: 'number', step: '0.1', min: '0', value: fmtSec(value), style: { width: '78px' } }); i.addEventListener('change', () => onChange(Math.max(0, Number(i.value) || 0))); return i; };
    const level = h('select', { 'aria-label': 'How readily the recording is cut' }, [['fewer', 'Fewer, longer pieces'], ['normal', 'Normal'], ['more', 'More, shorter pieces']].map(([v, t]) => h('option', { value: v }, t)));
    level.value = split.level; level.addEventListener('change', () => { if (!split.pieces.some((p) => p.name) || confirm('Your names for these pieces are lost when it is cut again. Go on?')) redetect(level.value); else level.value = split.level; });
    const base = split.title.replace(/[^\w ]+/g, ' ').trim().slice(0, 24) || 'sound';
    const countEl = h('span'), addBtn = h('button', { class: 'btn primary', onclick: save });
    const sync = () => { const n = split.pieces.filter((p) => p.keep).length; countEl.textContent = n; addBtn.disabled = !n; };
    const rows = split.pieces.map((p, i) => {
      const keep = h('input', { type: 'checkbox', checked: p.keep, 'aria-label': 'Keep sound ' + (i + 1) }); keep.addEventListener('change', () => { p.keep = keep.checked; sync(); });
      const play = h('button', { class: 'btn icon small splitplay', title: 'Listen', 'aria-label': 'Listen to sound ' + (i + 1), onclick: () => playPiece(p, play) }, icon('play', 14));
      const name = h('input', { type: 'text', placeholder: `${base} ${String(i + 1).padStart(2, '0')}`, maxlength: 60, 'aria-label': 'Name of sound ' + (i + 1) }); name.addEventListener('input', () => { p.name = name.value; });
      return h('div', { class: 'sfrow splitrow' }, keep, play, name, num(p.start, (v) => { p.start = v; }), h('span', { class: 'hint', style: { margin: 0 } }, 'to'), num(p.end, (v) => { p.end = v; }));
    });
    async function save() {
      const chosen = split.pieces.filter((p) => p.keep).map((p) => ({ start: p.start, end: p.end, name: p.name }));
      if (!chosen.length) return;
      addBtn.disabled = true; say(`Cutting ${chosen.length} sounds...`, 'busy', 1);
      try {
        const d = await api('POST', '/api/sfx/split/save', { id: split.id, pieces: chosen });
        info = { library: d.library, custom: d.custom }; stopSplitAudio(); split = null; renderSplit(); paint();
        say(`Added ${d.added.length} sound${d.added.length === 1 ? '' : 's'} to My sounds.` + (d.problems.length ? ' ' + d.problems.join(' ') : ''), 'done');
      } catch (e) { say(e.message, 'bad'); addBtn.disabled = false; }
    }
    addBtn.append('Add ', countEl, ' sounds'); sync();
    fill(splitBox, h('div', { class: 'card sfcard' },
      h('h3', { class: 'cardh' }, `Found ${split.pieces.length} sound${split.pieces.length === 1 ? '' : 's'} in "${split.title}"`),
      h('div', { class: 'hint' }, `The recording is ${Math.floor(split.seconds / 60)}:${String(Math.round(split.seconds % 60)).padStart(2, '0')} long and was cut where it goes quiet. Press play to hear each piece, untick the ones you do not want, and fix the start and end (in seconds) if a piece is cut badly. A sound can be at most ${split.max} seconds.`),
      h('div', { class: 'linkrow', style: { margin: '10px 0' } }, level),
      split.pieces.length ? rows : h('div', { class: 'hint warn' }, 'No gaps were found, so it is one long sound. Try "More, shorter pieces", or use Add sounds for a short file.'),
      h('div', { class: 'linkrow', style: { marginTop: '12px' } }, addBtn, h('button', { class: 'btn ghost', onclick: () => closeSplit(true) }, 'Cancel'))));
  }
  const startSplit = async (promise, label) => {
    say(`${label} (a minute for a long video)...`, 'busy', 1);
    try { const d = await promise; say('', 'idle'); openSplit(d); } catch (e) { say(e.message, 'bad'); }
  };
  const splitFile = h('input', { type: 'file', accept: '.mp3,.m4a,.aac,.wav,.ogg,.flac,.opus,.mp4,.mkv,.mov,.webm', style: { display: 'none' } });
  splitFile.addEventListener('change', () => {
    const f = splitFile.files[0]; splitFile.value = '';
    if (!f) return;
    startSplit(fetch('/api/sfx/split/file?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'X-Token': TOKEN }, body: f }).then(async (r) => { const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || 'Upload failed (' + r.status + ')'); return d; }), `Listening to ${f.name}`);
  });
  const MEME_SEARCHES = ['vine boom', 'bruh', 'sad violin meme', 'oh no no no', 'sheesh', 'emotional damage', 'anime wow', 'taco bell bong', 'sus', 'fahhh'];
  const yt = (() => {
    const input = h('input', { type: 'text', placeholder: 'A meme sound to look for, or paste a YouTube link', 'aria-label': 'Look for a sound effect on YouTube' });
    const results = h('div', { class: 'sfresults' });
    const addLink = async (url, label) => {
      say(`Getting ${label}... (a few seconds)`, 'busy', 1);
      try { const d = await api('POST', '/api/sfx/from-link', { url }); info = { library: d.library, custom: d.custom }; paint(); say(`Added "${label}". It is in My sounds.`, 'done'); }
      catch (e) { say(e.message, 'bad'); }
    };
    const find = async (q) => {
      const text = String(q === undefined ? input.value : q).trim();
      if (!text) return;
      input.value = text; fill(results, h('div', { class: 'hint' }, 'Looking...'));
      try {
        const query = /^https?:/i.test(text) ? text : text + ' sound effect';
        const r = await api('POST', '/api/sfx/search', { q: query });
        fill(results, r.results.length ? r.results.map((x) => h('div', { class: 'sfrow' },
          h('div', { class: 'sfinfo' }, h('b', {}, x.title), h('small', {}, [x.channel, x.seconds ? fmtDur(x.seconds) : ''].filter(Boolean).join(' · '))),
          h('a', { class: 'btn small ghost', href: x.url, target: '_blank', rel: 'noopener', title: 'Listen to it on YouTube first' }, 'Listen'),
          h('button', { class: 'btn small', title: 'For a video with many sounds in it (like "top 20 meme sounds"): find each sound and choose which to keep', onclick: () => startSplit(api('POST', '/api/sfx/split/link', { url: x.url }), `Getting "${x.title}"`) }, 'Split into sounds'),
          h('button', { class: 'btn small primary', title: 'Keep the first 12 seconds as one sound', onclick: () => addLink(x.url, x.title) }, 'Add')))
          : h('div', { class: 'hint' }, 'Nothing found. Try other words.'));
      } catch (e) { fill(results, h('div', { class: 'hint warn' }, e.message)); }
    };
    input.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') find(); });
    const chip = (label, fn) => h('button', { type: 'button', class: 'chip-b', onclick: fn }, label);
    return h('div', { class: 'card sfcard' },
      h('h3', { class: 'cardh' }, 'Find a sound online'),
      h('div', { class: 'hint' }, 'Type a meme sound and the app looks for it on YouTube. Press Add and it keeps the first 12 seconds of its sound, on your computer. Only add sounds you are allowed to use.'),
      h('div', { class: 'sfbar' }, input, h('button', { class: 'btn primary', onclick: () => find() }, icon('search', 16), 'Find')),
      h('div', { class: 'chips sfchips' }, ...MEME_SEARCHES.map((q) => chip(q, () => find(q)))),
      results);
  })();
  root.addEventListener('dragover', (e) => { e.preventDefault(); root.classList.add('dropping'); });
  root.addEventListener('dragleave', (e) => { if (e.target === root) root.classList.remove('dropping'); });
  root.addEventListener('drop', (e) => { e.preventDefault(); root.classList.remove('dropping'); take([...(e.dataTransfer ? e.dataTransfer.files : [])]); });
  const row = (key, name, sub, url, onDelete, onRename) => {
    const btn = h('button', { class: 'btn icon small sfxplay', title: 'Listen', 'aria-label': 'Listen to ' + name, onclick: () => play(key, url, btn) }, icon('play', 14));
    const label = h('b', {}, name), nameBox = h('div', { class: 'song-name' }, label, h('small', {}, sub));
    const edit = () => {                                                  // the name turns into a box: Enter keeps it, Escape leaves it
      const box = h('input', { type: 'text', value: name, maxlength: 60, 'aria-label': 'New name for ' + name, style: { width: '100%' } });
      let done = false;
      const finish = async (save) => {
        if (done) return; done = true;
        const value = box.value.trim();
        if (save && value && value !== name) await onRename(value, () => { done = false; box.focus(); });
        else fill(nameBox, label, h('small', {}, sub));
      };
      box.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); finish(true); } else if (ev.key === 'Escape') finish(false); });
      box.addEventListener('blur', () => finish(true));
      fill(nameBox, box); box.focus(); box.select();
    };
    return h('div', { class: 'card songrow' }, h('div', { class: 'song-top' }, btn, nameBox,
      onRename ? h('button', { class: 'btn icon ghost small', title: 'Rename this sound', 'aria-label': 'Rename ' + name, onclick: edit }, icon('edit', 14)) : null,
      onDelete ? h('button', { class: 'btn icon ghost small', title: 'Remove this sound', 'aria-label': 'Remove ' + name, onclick: onDelete }, icon('trash', 14)) : null));
  };
  const nice = (f) => f.replace(/\.[A-Za-z0-9]+$/, '').replace(/[_-]+/g, ' ');
  const match = (text) => !filter || text.toLowerCase().includes(filter);
  function paint() {
    stop();
    const mineList = (info.custom || []).filter((f) => match(nice(f)));
    fill(mine, mineList.length ? mineList.map((f) => row('c:' + f, nice(f), 'Mine', mediaUrl('/media/sfxc/' + encodeURIComponent(f)), async () => {
      if (!confirm(`Remove "${nice(f)}" from your sounds? Clips you already exported keep it until you export them again.`)) return;
      try { const d = await api('DELETE', '/api/sfx?name=' + encodeURIComponent(f)); info = { library: d.library, custom: d.custom }; paint(); } catch (e) { toast(e.message, true); }
    }, async (to, retry) => {
      try { const d = await api('POST', '/api/sfx/rename', { name: f, to }); info = { library: d.library, custom: d.custom }; paint(); toast('Renamed.'); } catch (e) { toast(e.message, true); retry(); }
    })) : [h('div', { class: 'empty small' }, (info.custom || []).length ? 'No sound of yours matches that.' : 'Nothing here yet. Press Add sounds, drop files on this page, or find some online above.')]);
    const lib = (g) => (info.library || []).filter((x) => x.group === g && match(x.label));
    fill(memes, lib('meme').map((x) => row('b:' + x.name, x.label, 'Made by the app', mediaUrl('/media/sfx/' + x.name))));
    fill(basics, lib('basic').map((x) => row('b:' + x.name, x.label, 'Made by the app', mediaUrl('/media/sfx/' + x.name))));
  }
  const search = h('input', { type: 'text', placeholder: 'Search my sounds and the built-in ones', 'aria-label': 'Search sounds', style: { maxWidth: '360px' } });
  search.addEventListener('input', () => { filter = search.value.trim().toLowerCase(); paint(); });
  root.append(
    h('div', { class: 'dash-head' }, h('div', {}, h('h1', {}, 'Sound effects'), h('p', { class: 'hint' }, 'Add as many as you like: drop sound files (or short videos, their sound is taken out) on this page, or find meme sounds online. Use them on a clip (open the clip, Sound effects) or in the video editor (Sounds).')),
      h('div', { class: 'linkrow' }, h('button', { class: 'btn', title: 'A long recording with many sounds (like a "top 20 meme sounds" video file): it is cut into separate sounds', onclick: () => splitFile.click() }, 'Split a long file'),
        h('button', { class: 'btn primary', onclick: () => file.click() }, icon('upload', 16), 'Add sounds')), file, splitFile),
    status, splitBox, yt, h('div', { style: { margin: '18px 0 4px' } }, search),
    h('h2', { class: 'sechead' }, 'My sounds'), mine,
    h('h2', { class: 'sechead' }, 'Meme sounds'), h('p', { class: 'hint songnote' }, 'Made by the app in the style of the famous sounds, so nobody can claim them. They are not copies of the original recordings: for those, use Find a sound online or add your own files.'), memes,
    h('h2', { class: 'sechead' }, 'Other effects'), basics);
  async function load() { try { info = await api('GET', '/api/sfx'); } catch (e) { toast(e.message, true); } if (!dead) paint(); }
  return { root, start() { load(); }, destroy() { dead = true; stop(); stopSplitAudio(); if (split) api('POST', '/api/sfx/split/cancel', { id: split.id }).catch(() => {}); } };
}

/* ------------------------------------------------------------------ the dashboard */
function dashboardView() {
  const root = h('div', { class: 'page dash' });
  let timer = null, dead = false;
  const tile = (href, ic, title, sub) => h('a', { class: 'tile', href }, h('span', { class: 'tile-ic' }, icon(ic, 22)), h('span', {}, h('b', {}, title), h('small', {}, sub)));
  const stat = (label, value, sub, href) => h('a', { class: 'stat', href }, h('small', {}, label), h('b', {}, String(value)), h('span', {}, sub));
  const statsRow = h('div', { class: 'stats' });
  const channelBox = h('div', {});
  const watchBox = h('div', { class: 'card dcard' }), postBox = h('div', { class: 'card dcard' }), campBox = h('div', { class: 'card dcard' }), projBox = h('div', { class: 'card dcard' });
  const head = (title, href, more) => h('div', { class: 'dcard-h' }, h('h2', {}, title), href ? h('a', { class: 'btn small ghost', href }, more || 'Open') : null);
  const WATCH_TEXT = { waiting: 'Waiting for it to go live', recording: 'Recording', retrying: 'Trying again', stopping: 'Stopping' };
  root.append(
    h('div', { class: 'dash-head' }, h('div', {}, h('h1', {}, 'Dashboard'))),
    h('div', { class: 'tiles' },
      tile('#/projects', 'film', 'Clip a video', 'Paste a link or add a file'), tile('#/streams', 'radio', 'Watch a stream', 'Record it and clip it live'),
      tile('#/campaigns', 'tag', 'Campaigns', 'Banners and posting rules'), tile('#/editor', 'edit', 'Editor', 'Change how clips look')),
    channelBox, statsRow, h('div', { class: 'dashcols' }, h('div', { class: 'dashcol' }, watchBox, postBox), h('div', { class: 'dashcol' }, campBox, projBox)));
  async function load() {
    const [projects, streams, day] = await Promise.all([
      api('GET', '/api/projects').catch(() => []), api('GET', '/api/streams').catch(() => ({ watches: [] })), api('GET', '/api/clips/day').catch(() => ({ clips: [] })), loadCampaigns()]);
    if (dead) return;
    const pr = lastStatus && !lastStatus.public && lastStatus.promo;
    fill(channelBox, pr ? h('div', { class: 'card', style: { padding: '12px 16px', margin: '0 0 14px', display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
      h('div', { style: { flex: '1 1 260px' } }, h('b', {}, 'Follow ' + pr.name), h('div', { class: 'hint', style: { margin: 0 } }, 'The channel behind this app: ' + pr.blurb)),
      h('a', { class: 'btn small primary', href: pr.subscribe, target: '_blank', rel: 'noopener' }, 'Open the channel'),
      pr.discord ? h('a', { class: 'btn small', href: pr.discord, target: '_blank', rel: 'noopener' }, 'Join the Discord') : null) : null);
    const active = (streams.watches || []).filter((w) => ['waiting', 'recording', 'retrying', 'stopping'].includes(w.status));
    const recording = active.filter((w) => w.status === 'recording').length;
    const toPost = (day.clips || []).filter((r) => !r.youtube && !r.skipped);
    const made = projects.reduce((n, p) => n + p.clips, 0), exported = projects.reduce((n, p) => n + p.exported, 0);
    const inCamp = CAMPS.list.reduce((n, c) => n + (c.clips || 0), 0);
    fill(statsRow,
      stat('Watching streams', active.length, recording ? `${recording} recording now` : active.length ? 'Waiting for them to go live' : 'None yet', '#/streams'),
      stat('Clips to post', toPost.length, toPost.length ? 'Made by the streams' : 'Nothing waiting', '#/clips'),
      stat('Clips made', made, `${exported} exported`, '#/projects'),
      stat('Campaigns', CAMPS.list.length, `${inCamp} clip${inCamp === 1 ? '' : 's'} in campaigns`, '#/campaigns'));
    fill(watchBox, head('Streams', '#/streams', 'Open Streams'),
      active.length ? active.slice(0, 6).map((w) => h('a', { class: 'drow', href: '#/streams' }, h('span', { class: 'dot ' + (w.status === 'recording' ? 'good' : w.status === 'retrying' ? 'bad' : 'warn') }), h('span', { class: 'dgrow' }, h('b', {}, w.name), h('small', {}, WATCH_TEXT[w.status] || w.message || ''))))
        : h('div', { class: 'empty small' }, 'No stream is being watched. Add one on the Streams page and it records and clips by itself.'));
    fill(postBox, head('Clips to post', '#/clips', 'Open Clips'),
      toPost.length ? toPost.slice(0, 6).map((r) => h('a', { class: 'drow', href: '#/clips?s=' + encodeURIComponent(r.streamer) }, h('span', { class: 'rate' }, r.rating), h('span', { class: 'dgrow' }, h('b', {}, r.title || 'Clip'), h('small', {}, r.streamer + (r.ready ? '' : ' · not exported yet')))))
        : h('div', { class: 'empty small' }, 'Nothing waiting. Clips the streams make show up here.'));
    fill(campBox, head('Campaigns', '#/campaigns', 'Open Campaigns'),
      CAMPS.list.length ? CAMPS.list.slice(0, 6).map((c) => h('a', { class: 'drow', href: '#/campaigns' }, campThumb(c), h('span', { class: 'dgrow' }, h('b', {}, c.name), h('small', {}, `${c.clips || 0} clip${c.clips === 1 ? '' : 's'}`))))
        : h('div', { class: 'empty small' }, 'No campaigns yet. Add the banner and the rules of one and every clip you choose carries them.'));
    const recent = projects.slice(0, 6);
    fill(projBox, head('Recent projects', '#/projects', 'All projects'),
      recent.length ? recent.map((p) => h('a', { class: 'drow', href: p.stream ? '#/clips?s=' + encodeURIComponent(p.streamer) : '#/p/' + p.id },
        h('span', { class: 'dot ' + (p.status === 'ready' ? 'good' : p.status === 'error' ? 'bad' : 'warn') }), h('span', { class: 'dgrow' }, h('b', {}, p.stream ? p.streamer : p.title), h('small', {}, `${p.clips} clip${p.clips === 1 ? '' : 's'} · ${p.exported} exported`))))
        : h('div', { class: 'empty small' }, 'No projects yet. Start with "Clip a video".'));
  }
  return { root, start() { load(); timer = setInterval(() => { if (!dead && !document.hidden) load(); }, 5000); }, destroy() { dead = true; clearInterval(timer); } };
}

/* ------------------------------------------------------------------ router */
let view = null;
WA = window.WantedAccounts ? window.WantedAccounts({ h, fill, api, icon, toast, openModal }) : null;
const VE = window.WantedVideoEditor ? window.WantedVideoEditor({ h, fill, api, icon, toast, openModal, TOKEN, mediaUrl }) : null;      // the video editor lives in videoeditor.js
const openInVideoEditor = async (pid, idx, btn) => {                                   // "Video editor" button on an exported clip: a new edit that starts with it, opened at once (making the title changeable is a button in the clip's panel, it needs the clip made again)
  if (btn) btn.disabled = true;
  try { await VE.newEdit({ clip: { pid, idx } }); } catch (e) { toast(e.message, true); if (btn) btn.disabled = false; }
};
const videoPage = () => { const m = location.hash.match(/^#\/video\/([0-9a-f]{8})/); return m ? VE.editView(m[1]) : VE.listView(); };
const adminPage = () => WA.adminView();
const TOOL_PAGES = [['#/admin', adminPage], ['#/video', videoPage], ['#/download', downloadView], ['#/streams', streamsView], ['#/clips', clipsView], ['#/editor', editorView], ['#/campaigns', campaignsView], ['#/music', musicView], ['#/sounds', soundsView]];
function pickView() {
  const hash = location.hash;
  if (!hideTools()) for (const [prefix, make] of TOOL_PAGES) if (hash.startsWith(prefix)) return make();
  if (hash.startsWith('#/projects') || hideTools()) return homeView();      // the projects list (the only page of the website version)
  return dashboardView();
}
function currentSection() {
  const hash = location.hash;
  if (/^#\/p\//.test(hash) || hash.startsWith('#/projects')) return 'projects';
  if (/^#\/x\//.test(hash)) return 'x';
  for (const key of ['download', 'video', 'streams', 'clips', 'editor', 'campaigns', 'music', 'sounds', 'admin']) if (hash.startsWith('#/' + key)) return hideTools() ? 'projects' : key;
  return hideTools() ? 'projects' : 'home';
}
function syncNav() {
  const section = currentSection(), tools = !hideTools();
  for (const key of Object.keys(NAV)) {
    const a = document.getElementById('nav-' + key);
    a.style.display = key === 'admin' ? '' : key === 'projects' || tools ? '' : 'none';
    a.classList.toggle('on', section === key);
    if (section === key) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  document.querySelectorAll('.navgroup[data-tool]').forEach((g) => { g.style.display = tools ? '' : 'none'; });
  const ownerGroup = document.getElementById('nav-owner');
  if (ownerGroup) ownerGroup.hidden = !(lastStatus && lastStatus.account && lastStatus.account.is_admin);                  // only the owner sees the page of accounts
  const extra = document.getElementById('nav-extra');
  if (extra) extra.style.visibility = tools ? '' : 'hidden';
  const hereX = document.querySelector('#nav-extra a.on');
  document.getElementById('mobile-title').textContent = section === 'x' ? (hereX ? hereX.textContent : '') : (NAV[section] || [''])[0];
}
async function route() {
  if (view && view.destroy) view.destroy();
  if (!lastStatus) await refreshStatus();  // pages adapt to the website version, so know which one this is
  askUsage();
  const m = location.hash.match(/^#\/p\/([0-9a-f]{10})/);
  await extensionsReady;
  const x = location.hash.match(/^#\/x\/([a-z0-9_-]+)/);
  view = m ? projectView(m[1]) : x && addonTabs[x[1]] ? addonTabs[x[1]].view() : pickView();
  syncAddonNav();
  syncNav();
  $app.replaceChildren(view.root);
  window.scrollTo(0, 0);
  view.start();
}
/* the countdown for campaigns that only take a post for a while after it was posted */
const submitCard = h('div', { id: 'submit-card', class: 'submit-card', hidden: true, role: 'status', 'aria-live': 'polite' });
document.body.append(submitCard);
let submitWindows = [], submitSkew = 0;
const warned = new Set();
const clockText = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function paintSubmit() {
  const now = Date.now() / 1000 + submitSkew;
  submitCard.hidden = !submitWindows.length;
  const ordered = submitWindows.slice().sort((a, b) => ((a.deadline > now) === (b.deadline > now) ? a.deadline - b.deadline : (a.deadline > now ? -1 : 1)));      // the open ones first, soonest first
  fill(submitCard, ordered.map((w) => {
    const left = w.deadline - now, open = left > 0;
    const key = `${w.pid}:${w.idx}:${w.deadline}`;
    if (open && left <= 600 && !warned.has(key)) {                                          // ten minutes left: once
      warned.add(key);
      toast(`10 minutes left to submit "${w.title}" to ${w.campaign}.`, true); chime('drop');
      try { if ('Notification' in window && Notification.permission === 'granted' && !document.hasFocus()) new Notification('Submit your clip', { body: `${w.title}: ${clockText(left)} left for ${w.campaign}` }); } catch (e) { /* no notifications here */ }
    }
    return h('div', { class: 'submit-item' + (!open ? ' late' : left <= 300 ? ' soon' : '') },
      h('div', { class: 'submit-top' }, h('b', {}, w.title), h('span', { class: 'hint' }, w.campaign)),
      open ? h('div', { class: 'submit-clock' }, clockText(left), h('small', {}, ' left to submit')) : h('div', { class: 'submit-clock' }, 'Time is up', h('small', {}, ' too late to submit')),
      h('div', { class: 'wacts' },
        open ? h('button', { class: 'btn small primary', onclick: async () => { try { await navigator.clipboard.writeText(w.url); toast('Link copied.'); } catch (e) { window.prompt('Copy this link:', w.url); } } }, icon('copy', 14), 'Copy link') : null,
        open && w.link ? h('a', { class: 'btn small', href: w.link, target: '_blank', rel: 'noopener' }, 'Open the campaign page') : null,
        h('button', { class: 'btn small ghost', onclick: async () => {
          try { await api('POST', `/api/projects/${w.pid}/clips/${w.idx}/submitted`, {}); submitWindows = submitWindows.filter((x) => x !== w); paintSubmit(); } catch (e) { toast(e.message, true); }
        } }, open ? 'Done, I submitted it' : 'Dismiss')));
  }));
}
async function pollSubmit() {
  if (document.hidden || (lastStatus && lastStatus.public)) return;
  try { const r = await api('GET', '/api/submit-windows'); submitSkew = r.now - Date.now() / 1000; submitWindows = r.windows || []; paintSubmit(); } catch (e) { /* the app is busy or restarting */ }
}
setInterval(pollSubmit, 10000);
setInterval(() => { if (submitWindows.length) paintSubmit(); }, 1000);

// a missed drop must not make the browser navigate away to the video file
['dragover', 'drop'].forEach((ev) => window.addEventListener(ev, (e) => e.preventDefault()));
window.addEventListener('hashchange', route);
setInterval(refreshStatus, 30000);
setInterval(radarAlerts, 15000);
refreshStatus().then(radarAlerts).then(pollSubmit);
route();
})();
