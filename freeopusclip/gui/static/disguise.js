/* Disguise mode: makes the app look like a plain study-notes page. Just a look: nothing else about the app changes.
   Saved in this browser only. Turn it on in Settings, or press Alt+Shift+D anywhere. */
(function () {
  const KEY = 'foc_disguise';
  let on = false;
  try { on = localStorage.getItem(KEY) === '1'; } catch (e) { /* private mode: it just won't be remembered */ }
  const api = {
    on: () => on,
    set(v) { try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) { /* ignore */ } location.reload(); },
    toggle() { api.set(!on); },
  };
  window.FOCDisguise = api;
  document.addEventListener('keydown', (e) => {
    if (e.altKey && e.shiftKey && (e.key === 'D' || e.key === 'd')) { e.preventDefault(); api.toggle(); }
  });
  if (!on) return;

  document.documentElement.dataset.disguise = '1';
  document.title = 'Study Notes';
  const NOTE = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%232f6fb5'/%3E%3Crect x='9' y='7' width='14' height='18' rx='2' fill='white'/%3E%3Cpath d='M12 12h8M12 16h8M12 20h5' stroke='%232f6fb5' stroke-width='1.6' stroke-linecap='round'/%3E%3C/svg%3E";

  const WORDS = [
    [/\bFreeOpusClip\b/g, 'Study Notes'], [/\bProjects\b/g, 'Notebooks'], [/\bProject\b/g, 'Notebook'], [/\bprojects\b/g, 'notebooks'], [/\bproject\b/g, 'notebook'],
    [/\bDownloader\b/g, 'Files'], [/^(\s*)Today(\s*)$/, '$1Planner$2'], [/\bSettings\b/g, 'Options'],
    [/\bClips\b/g, 'Notes'], [/\bclips\b/g, 'notes'], [/\bClip\b/g, 'Note'], [/\bclip\b/g, 'note'],
    [/\bVideos\b/g, 'Files'], [/\bvideos\b/g, 'files'], [/\bVideo\b/g, 'File'], [/\bvideo\b/g, 'file'],
    [/\bExporting\b/g, 'Saving'], [/\bExported\b/g, 'Saved'], [/\bExport\b/g, 'Save'], [/\bexport\b/g, 'save'],
    [/\bCaptions\b/g, 'Annotations'], [/\bcaptions\b/g, 'annotations'], [/\bCaption\b/g, 'Annotation'], [/\bcaption\b/g, 'annotation'],
    [/\bShorts\b/g, 'Pages'], [/\bShort\b/g, 'Page'], [/\bYouTube\b/g, 'Web'], [/\bhook\b/g, 'heading'], [/\bHook\b/g, 'Heading'],
    [/\bTranscrib(e|ing)\b/g, 'Read$1'], [/\bGroq\b/g, 'Cloud'], [/\bviral\b/g, 'useful'], [/\bWhisper\b/g, 'Reader'],
  ];
  // file names such as "Update Downloader.bat" must stay exactly as they are, or the instruction would point at a file that doesn't exist
  const FILE_NAME = /("[^"]+\.(?:bat|txt|zip|ps1|json|mp4|ipynb)")/gi;
  const swapPlain = (s) => { let t = s; for (const [re, to] of WORDS) t = t.replace(re, to); return t; };
  const swap = (s) => s.split(FILE_NAME).map((part, i) => (i % 2 ? part : swapPlain(part))).join('');
  const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'INPUT', 'SELECT', 'OPTION']);
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const skip = (el) => !el || SKIP.has(el.tagName) || el.isContentEditable;

  function text(node) {
    if (skip(node.parentElement)) return;
    const t = swap(node.nodeValue);
    if (t !== node.nodeValue) node.nodeValue = t;
  }
  function walk(root) {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1 || SKIP.has(root.tagName)) return;
    const els = [root, ...root.querySelectorAll('*')];
    for (const el of els) {
      for (const a of ATTRS) { const v = el.getAttribute && el.getAttribute(a); if (v) { const t = swap(v); if (t !== v) el.setAttribute(a, t); } }
    }
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) text(n);
  }

  function start() {
    const icon = document.querySelector('link[rel="icon"]');
    if (icon) icon.href = NOTE;
    const logo = document.querySelector('.logo');
    if (logo) logo.innerHTML = '<svg viewBox="0 0 32 32" width="30" height="30"><rect width="32" height="32" rx="6" fill="#2f6fb5"/><rect x="9" y="7" width="14" height="18" rx="2" fill="#fff"/><path d="M12 12h8M12 16h8M12 20h5" stroke="#2f6fb5" stroke-width="1.6" stroke-linecap="round"/></svg>';
    const name = document.querySelector('.brand-name');
    if (name) name.innerHTML = 'Study <b>Notes</b>';
    walk(document.body);
    new MutationObserver((list) => {
      for (const m of list) {
        if (m.type === 'characterData') text(m.target);
        else m.addedNodes.forEach((n) => { if (!(n.classList && n.classList.contains('brand-name'))) walk(n); });
      }
      document.title = 'Study Notes';
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();
