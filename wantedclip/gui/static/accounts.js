/* Accounts: the sign-in screen, the account row in Settings, and the owner's page of accounts (see wantedclip/account.py and supabase/schema.sql). */
(function () {
  window.WantedAccounts = function ({ h, fill, api, icon, toast, openModal }) {
    const ago = (iso) => {
      if (!iso) return 'never';
      const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
      return m < 2 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' d ago';
    };
    const WHAT_IS_KEPT = 'What is kept: your email, a one-way code of this computer (not its name or anything on it), the app version, how many projects you start and clips you export each day, and whether the credit line and the watermark are on and which YouTube channel is connected. Never your videos, links, titles or file names. The owner of WantedClip can see this, can switch an account off and can set a monthly limit. You can delete your account and all of it in Settings.';

    /* ---------------------------------------------------------------- the sign-in screen: nothing else can be used until it is done */
    let gateModal = null, gateBox = null, mode = 'in', recheck = null, shown = '';
    function gate(a) {
      const need = !!(a && a.configured && !a.ok);
      if (!need) { clearTimeout(recheck); shown = ''; if (gateModal) { gateModal.close(); gateModal = null; } return; }
      if (!gateModal) { gateBox = h('div', {}); gateModal = openModal(gateBox, { blocking: true }); shown = ''; }
      const key = (a.signed_in ? 'in:' : 'out:') + a.code + ':' + a.message;
      if (key !== shown) { shown = key; paintGate(a); }                     // drawn again only when the situation changes (the page asks every 30 seconds: what is being typed must stay)
    }
    function paintGate(a) {
      const err = h('div', { class: 'err', hidden: true });
      const fail = (e) => { err.hidden = false; err.textContent = e.message; };
      if (a.signed_in) {                                                       // signed in, but this account cannot be used (switched off, another computer, not checked for days)
        const again = h('button', { class: 'btn primary', onclick: async (ev) => { ev.currentTarget.disabled = true; try { const st = await api('POST', '/api/account/check', {}); if (st.ok) location.reload(); else paintGate(st); } catch (e) { fail(e); ev.currentTarget.disabled = false; } } }, 'Check again');
        const out = h('button', { class: 'btn', onclick: async () => { try { await api('POST', '/api/account/sign-out', {}); location.reload(); } catch (e) { fail(e); } } }, 'Sign out');
        fill(gateBox, h('h2', {}, a.code === 'checking' ? 'One moment' : 'This account cannot be used'), h('p', {}, a.message), err, h('div', { class: 'wacts', style: { marginTop: '10px' } }, again, out));
        if (a.code === 'checking') { clearTimeout(recheck); recheck = setTimeout(() => again.click(), 2500); }
        return;
      }
      const email = h('input', { type: 'text', inputmode: 'email', autocomplete: 'email', placeholder: 'you@example.com', 'aria-label': 'Email' });
      const pass = h('input', { type: 'password', autocomplete: mode === 'up' ? 'new-password' : 'current-password', placeholder: mode === 'up' ? 'At least 8 characters' : 'Password', 'aria-label': 'Password' });
      const agree = h('input', { type: 'checkbox', id: 'acct-agree' });
      const go = h('button', { class: 'btn primary', onclick: async (ev) => {
        const btn = ev.currentTarget; btn.disabled = true; err.hidden = true;
        try {
          const st = await api('POST', mode === 'up' ? '/api/account/sign-up' : '/api/account/sign-in', { email: email.value, password: pass.value, consent: agree.checked });
          if (st.ok) location.reload(); else paintGate(st);
        } catch (e) { fail(e); btn.disabled = false; }
      } }, mode === 'up' ? 'Create my account' : 'Sign in');
      [email, pass].forEach((i) => i.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') go.click(); }));
      fill(gateBox,
        h('h2', {}, mode === 'up' ? 'Create your free account' : 'Sign in to WantedClip'),
        h('p', { class: 'hint' }, 'WantedClip is free. You need an account to use it; each computer can have one.'),
        h('div', { class: 'field' }, h('label', {}, 'Email'), email),
        h('div', { class: 'field' }, h('label', {}, 'Password'), pass),
        mode === 'up' ? h('div', { class: 'hint' }, WHAT_IS_KEPT) : null,
        mode === 'up' ? h('label', { class: 'toggle', style: { margin: '8px 0' } }, agree, h('span', { class: 'sw' }), 'I have read this') : null,
        err,
        h('div', { class: 'wacts', style: { marginTop: '10px' } }, go,
          h('button', { class: 'btn ghost', onclick: () => { mode = mode === 'up' ? 'in' : 'up'; paintGate(a); } }, mode === 'up' ? 'I already have an account' : 'Create an account')));
      email.focus();
    }

    /* ---------------------------------------------------------------- the account row in Settings */
    function settingsRow(a, close) {
      const limitText = a.limit == null ? 'No monthly limit.' : `${a.used_month} of ${a.limit} clips used this month.`;
      return h('div', { class: 'kv' },
        h('div', { class: 'k' }, h('b', {}, 'My account'), h('small', {}, `${a.email}. ${limitText}${a.is_admin ? ' You are the owner.' : ''}`)),
        h('div', { class: 'linkrow' },
          h('button', { class: 'btn small', title: 'Asks the account service again now (the app also does it by itself every 20 minutes)', onclick: async () => { try { await api('POST', '/api/account/check', {}); location.reload(); } catch (e) { toast(e.message, true); } } }, 'Check now'),
          h('button', { class: 'btn small', onclick: async () => { try { await api('POST', '/api/account/sign-out', {}); location.reload(); } catch (e) { toast(e.message, true); } } }, 'Sign out'),
          h('button', { class: 'btn small ghost', title: 'Deletes the account, its usage and the link to this computer', onclick: async () => {
            if (!confirm('Delete your account and everything kept about it? You can make a new account afterwards. Your projects and clips on this computer are not touched.')) return;
            try { await api('POST', '/api/account/delete', { confirm: true }); location.reload(); } catch (e) { toast(e.message, true); }
          } }, 'Delete my account and data')));
    }

    /* ---------------------------------------------------------------- the owner's page of accounts */
    function adminView() {
      const root = h('div', { class: 'page' });
      let timer = null, dead = false;
      const search = h('input', { type: 'text', placeholder: 'Search email, channel or computer code', 'aria-label': 'Search accounts', style: { maxWidth: '360px' } });
      const summaryEl = h('p', { class: 'hint', style: { margin: '0 0 6px' } }, 'Loading...');
      const downloadsEl = h('p', { class: 'hint', style: { margin: '0 0 12px' } });
      const listEl = h('div', { class: 'acct-wrap' });
      const yesno = (v, yes, no) => (v === true ? h('span', { class: 'tag good' }, yes) : v === false ? h('span', { class: 'tag warn' }, no) : h('span', { class: 'hint' }, '-'));

      async function act(label, fn) { try { await fn(); toast(label); await load(); } catch (e) { toast(e.message, true); } }
      function switchOff(u) {
        const reason = h('input', { type: 'text', maxlength: 200, placeholder: 'Why (they will see this)', 'aria-label': 'Reason' });
        const m = openModal(h('div', {}, h('h2', {}, `Switch off ${u.email}?`),
          h('p', { class: 'hint' }, 'The app stops working for them at its next check (within about 20 minutes, even without internet). You can switch it back on any time.'),
          h('div', { class: 'field' }, h('label', {}, 'Reason'), reason),
          h('div', { class: 'wacts', style: { marginTop: '10px' } },
            h('button', { class: 'btn primary', onclick: () => { m.close(); act('Switched off.', () => api('POST', '/api/admin/disable', { user: u.id, disabled: true, reason: reason.value })); } }, 'Switch off'),
            h('button', { class: 'btn ghost', onclick: () => m.close() }, 'Cancel'))));
        reason.focus();
      }
      function setLimit(u) {
        const n = h('input', { type: 'number', min: 0, step: 1, value: u.limit == null ? '' : u.limit, placeholder: 'Empty = no limit', 'aria-label': 'Clips a month' });
        const m = openModal(h('div', {}, h('h2', {}, `Limit for ${u.email}`),
          h('p', { class: 'hint' }, 'How many clips they can export each month. Empty means no limit; 0 means none.'),
          h('div', { class: 'field' }, h('label', {}, 'Clips a month'), n),
          h('div', { class: 'wacts', style: { marginTop: '10px' } },
            h('button', { class: 'btn primary', onclick: () => { m.close(); act('Saved.', () => api('POST', '/api/admin/limit', { user: u.id, limit: n.value === '' ? '' : Number(n.value) })); } }, 'Save'),
            h('button', { class: 'btn ghost', onclick: () => m.close() }, 'Cancel'))));
        n.focus();
      }
      const row = (u) => {
        const st = u.status || {};
        const mark = st.mark_on === false ? h('span', { class: 'tag ' + (st.code && st.code !== 'none' ? '' : 'warn') }, st.code && st.code !== 'none' ? 'Off with a code' : 'Off, no code') : st.mark_on === true ? h('span', { class: 'tag good' }, 'On') : h('span', { class: 'hint' }, '-');
        const actions = u.is_admin ? h('span', { class: 'tag' }, 'Owner') : h('div', { class: 'wacts' },
          u.disabled ? h('button', { class: 'btn small', onclick: () => act('Switched on.', () => api('POST', '/api/admin/disable', { user: u.id, disabled: false })) }, 'Switch on') : h('button', { class: 'btn small', onclick: () => switchOff(u) }, 'Switch off'),
          h('button', { class: 'btn small ghost', onclick: () => setLimit(u) }, 'Limit'),
          h('button', { class: 'btn small ghost', title: 'They changed computer: lets them sign in on the new one', onclick: () => { if (confirm(`Forget the computer of ${u.email}?`)) act('Reset.', () => api('POST', '/api/admin/reset-device', { user: u.id })); } }, 'Reset computer'));
        return h('tr', { class: u.disabled ? 'off' : '' },
          h('td', {}, h('b', {}, u.email), h('small', {}, `${ago(u.last_seen)} · v${u.app_version || '?'} · ${u.device ? 'computer ' + u.device : 'no computer yet'}`)),
          h('td', { class: 'num' }, `${u.clips_7d} / ${u.clips_30d} / ${u.clips_total}`, h('small', {}, `${u.projects} project${u.projects === 1 ? '' : 's'}`)),
          h('td', {}, yesno(st.credit_line, 'On', 'Off')),
          h('td', {}, mark),
          h('td', {}, st.channel ? h('span', {}, st.channel) : h('span', { class: 'hint' }, 'none')),
          h('td', {}, u.disabled ? h('span', { class: 'tag bad' }, 'Switched off') : h('span', { class: 'tag good' }, 'Active'), u.disabled && u.disabled_reason ? h('small', {}, u.disabled_reason) : null, u.limit != null ? h('small', {}, `Limit ${u.limit} a month`) : null),
          h('td', {}, actions));
      };
      async function load() {
        try {
          const r = await api('GET', '/api/admin/users?search=' + encodeURIComponent(search.value.trim()));
          if (dead) return;
          const s = r.summary || {};
          summaryEl.textContent = `${s.accounts} accounts · ${s.new_7d} new this week · ${s.active_7d} active this week · ${s.disabled} switched off · ${s.clips_30d} clips in the last 30 days`;
          fill(listEl, r.users.length ? h('table', { class: 'acct' },
            h('thead', {}, h('tr', {}, ['Account', 'Clips 7 days / 30 days / all', 'Credit line', 'Watermark', 'Channel', 'Status', ''].map((t) => h('th', {}, t)))),
            h('tbody', {}, r.users.map(row))) : h('div', { class: 'empty' }, 'No accounts match.'));
        } catch (e) { summaryEl.textContent = e.message; }
      }
      async function loadDownloads() {
        try {
          const r = await api('GET', '/api/admin/downloads');
          if (dead) return;
          downloadsEl.textContent = 'Downloads from GitHub: ' + r.releases.slice(0, 4).map((x) => `${x.tag} (${x.files.map((f) => `${/zip$/i.test(f.name) ? 'zip' : 'installer'} ${f.downloads}`).join(', ')})`).join(' · ');
        } catch (e) { downloadsEl.textContent = ''; }
      }
      search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 300); });
      root.append(h('div', { class: 'section-title' }, h('h2', {}, 'Accounts'), h('button', { class: 'btn small', onclick: () => { load(); loadDownloads(); } }, 'Refresh')),
        h('p', { class: 'hint', style: { margin: '0 0 10px' } }, 'Everyone who signed in. The numbers are only counts: clips exported and projects started. Switching an account off stops the app for that person at its next check.'),
        summaryEl, downloadsEl, h('div', { class: 'field', style: { marginBottom: '10px' } }, search), listEl);
      return { root, start() { load(); loadDownloads(); timer = null; }, destroy() { dead = true; clearTimeout(timer); } };
    }

    return { gate, settingsRow, adminView };
  };
})();
