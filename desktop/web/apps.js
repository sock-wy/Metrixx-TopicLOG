// Listening to Market (was Apps): a left nav in workflow order (Today · Topic card · Script · Audio · Video · Supercast summary · Library)
// and a workspace on the right. Today and Audio come from flow.js.
// The pages themselves come from episode.js (Audio), mp4.js + maker.js (Video), publishapp.js (Supercast) and card.js (Topic card);
// this file moves them into the shell, adds the Library (every MP3 and MP4 in one list, /api/lib/) and keeps the nav in step.
(function () {
  const root = document.getElementById('dash-root');
  const tabsNav = root && root.querySelector('.tl-tabs');
  if (!tabsNav) return;
  const h = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v; else if (k === 'html') e.innerHTML = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  };
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter((c) => c != null && c !== false));
  const ICON = {
    episode: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    mp4: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="13" height="14" rx="2.5"/><path d="m16 10 5-3v10l-5-3"/></svg>',
    card: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 15v2M12 11v6M16 8v9"/></svg>',
    pub: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h10M4 18h7"/><path d="m16 15 2 2 4-4"/></svg>',
    stories: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h6M7 16.5h9"/></svg>',
    studio: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h16"/><path d="M14.5 4.5l5 5L9 20H4v-5z"/></svg>',
    today: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2.5"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
    audio: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></svg>',
    script: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7M9 7h4"/></svg>',
    library: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h4v14H4zM10 5h4v14h-4z"/><path d="m16.5 5.6 3.8-1 3.1 13.5-3.8 1z" transform="translate(-2 0)"/></svg>',
  };
  const NAV = [
    ['stories', 'Stories', 'What to make', 'Claude reranks the whole pull into story cards; add your own ideas; the ticker ranking is kept on its own tab. Filter by asset class and story type.'],
    ['studio', 'Studio', 'Script · MP3 · MP4 · PDF', 'One story at a time: the card, the script, the outputs, and Ask Claude (text only).'],
    ['pub', 'Supercast summary', 'Title and description', 'Title (≤ 25) and description (≤ 40) for any finished audio or video, or a recording made elsewhere.'],
    ['library', 'Library', 'Every MP3 and MP4', 'Everything made here: play, download, delete.'],
    ['sep', 'Tools'],
    ['card', 'Topic card', 'Analysis of one ticker', 'Any ranked topic as a one-page card or an Excel workbook.'],
    ['episode', 'Script', 'Every script', 'All scripts: from a ticker, an HTML page or PDF, or your own. Approve, then make the audio here.'],
    ['audio', 'Audio', 'Every MP3', 'Every finished MP3: play, download, make the video, write the Supercast summary.'],
    ['mp4', 'Video', 'Every MP4', 'An MP4 from an episode\'s audio (chart scenes) or from an HTML page or PDF (screenshots). Review first, then render.'],
  ];

  // ---------------------------------------------------------------- Library tab + page
  const libTab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-library', 'data-ep': 'library', 'data-group': 'apps', 'aria-selected': 'false' }, 'Library');
  tabsNav.append(libTab);
  const libPage = h('section', { class: 'tl-page', id: 'library', role: 'tabpanel', 'aria-labelledby': 'tab-library', hidden: true });
  [...root.querySelectorAll('.tl-page')].pop().after(libPage);
  libTab.addEventListener('click', () => {
    root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== libPage; });
    tabsNav.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === libTab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#library'); } catch (e) { /* ignore */ }
    loadLib();
  });
  tabsNav.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== libTab) { libPage.hidden = true; libTab.setAttribute('aria-selected', 'false'); } });

  // ---------------------------------------------------------------- the shell
  const navBox = h('nav', { class: 'apps-nav', 'aria-label': 'Listening to Market' },
    h('p', { class: 'apps-nav-label' }, 'Listening to Market'),
    NAV.map(([id, label, sub]) => id === 'sep' ? h('p', { class: 'apps-nav-label apps-nav-sep' }, label) : h('button', { type: 'button', class: 'apps-nav-item', 'data-id': id, onclick: () => { const t = document.getElementById('tab-' + id); if (t) t.click(); } },
      h('span', { class: 'apps-ico', html: ICON[id === 'episode' ? 'script' : id] }), h('span', { class: 'apps-nav-text' }, h('b', null, label), h('small', null, sub)),
      h('span', { class: 'apps-count', 'data-count': id }))));
  const headTitle = h('h2', { class: 'apps-title' });
  const headSub = h('p', { class: 'apps-sub' });
  const main = h('div', { class: 'apps-main' }, h('header', { class: 'apps-head' }, headTitle, headSub));
  const shell = h('div', { class: 'apps-shell', hidden: true }, navBox, main);
  tabsNav.after(shell);
  for (const id of ['stories', 'studio', 'card', 'episode', 'audio', 'mp4', 'pub']) { const p = document.getElementById(id); if (p) main.append(p); }
  main.append(libPage);

  function sync() {
    const sel = NAV.filter(([id]) => id !== 'sep').find(([id]) => (document.getElementById('tab-' + id) || {}).getAttribute?.('aria-selected') === 'true');
    shell.hidden = !sel;
    root.classList.toggle('apps-mode', !!sel);
    navBox.querySelectorAll('.apps-nav-item').forEach((b) => b.setAttribute('aria-current', sel && b.dataset.id === sel[0] ? 'page' : 'false'));
    if (sel) { headTitle.textContent = sel[1]; headSub.textContent = sel[3]; }
  }
  new MutationObserver(sync).observe(tabsNav, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
  sync();

  // nav counts from the Library list
  function counts(items) {
    const n = { episode: items.filter((i) => i.kind === 'audio').length, audio: items.filter((i) => i.kind === 'audio' && i.status === 'audio').length, mp4: items.filter((i) => i.kind === 'video').length, library: items.length };
    navBox.querySelectorAll('[data-count]').forEach((s) => { const v = n[s.dataset.count]; s.textContent = v ? String(v) : ''; });
  }

  // ---------------------------------------------------------------- Library
  const fmtSize = (b) => b >= 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b >= 1e6 ? (b / 1e6).toFixed(0) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB';
  const fmtDate = (d) => { if (!d) return '–'; const x = new Date(d.length <= 10 ? d + 'T12:00:00' : d); return isNaN(x) ? '–' : x.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' }); };
  const STATUS = { draft: ['Draft', 'muted'], approved: ['Approved', 'muted'], audio: ['Ready', 'ok'], discarded: ['Discarded', 'muted'], done: ['Ready', 'ok'],
    review: ['Needs review', 'warn'], error: ['Stopped', 'bad'], queued: ['Working', 'warn'], running: ['Working', 'warn'], rendering: ['Rendering', 'warn'],
    capturing: ['Working', 'warn'], writing: ['Writing', 'warn'], new: ['New', 'muted'] };
  const st = { q: '', kind: 'all', source: '', state: 'all', sort: 'new', sel: new Set(), open: null };
  let items = [], disk = null, total = 0;
  const q = h('input', { type: 'search', class: 'lib-search', placeholder: 'Search titles, topics, sources', 'aria-label': 'Search the library', oninput: (e) => { st.q = e.target.value.toLowerCase(); draw(); } });
  const kindSeg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Type' });
  for (const [k, l] of [['all', 'All'], ['audio', 'Audio'], ['video', 'Video']]) kindSeg.append(h('button', { type: 'button', 'data-k': k, onclick: () => { st.kind = k; draw(); } }, l));
  const stateSel = h('select', { 'aria-label': 'Status', onchange: (e) => { st.state = e.target.value; draw(); } },
    h('option', { value: 'all' }, 'Any status'), h('option', { value: 'ready' }, 'Ready'), h('option', { value: 'review' }, 'Needs review or working'),
    h('option', { value: 'published' }, 'On Supercast'), h('option', { value: 'unpublished' }, 'Not on Supercast'));
  const srcSel = h('select', { 'aria-label': 'Source', onchange: (e) => { st.source = e.target.value; draw(); } });
  const sortSel = h('select', { 'aria-label': 'Sort', onchange: (e) => { st.sort = e.target.value; draw(); } },
    h('option', { value: 'new' }, 'Newest first'), h('option', { value: 'old' }, 'Oldest first'), h('option', { value: 'big' }, 'Largest first'), h('option', { value: 'title' }, 'Title A–Z'));
  const summary = h('div', { class: 'lib-summary' });
  const bulk = h('div', { class: 'lib-bulk', hidden: true });
  const list = h('div', { class: 'lib-list', role: 'list' });
  libPage.append(h('div', { class: 'tl-card lib-card' },
    h('div', { class: 'lib-tools' }, q, kindSeg, srcSel, stateSel, sortSel), summary, bulk, list));

  async function loadLib() {
    put(list, h('p', { class: 'lib-empty' }, 'Loading…'));
    try {
      const d = await (await fetch('/api/lib/list', { cache: 'no-store' })).json();
      if (d.error) throw new Error(d.error);
      items = d.items; disk = d.disk; total = d.bytes;
      const srcs = [...new Set(items.map((i) => i.source).filter(Boolean))].sort();
      put(srcSel, h('option', { value: '' }, 'Any source'), srcs.map((s) => h('option', { value: s }, s)));
      srcSel.value = srcs.includes(st.source) ? st.source : '';
      st.sel = new Set([...st.sel].filter((k) => items.some((i) => i.key === k)));
      counts(items); draw();
    } catch (e) { put(list, h('p', { class: 'lib-empty' }, e.message)); }
  }
  window.TLLibrary = { refresh: loadLib };

  function visible() {
    let v = items.filter((i) => (st.kind === 'all' || i.kind === st.kind) && (!st.source || i.source === st.source));
    if (st.state === 'ready') v = v.filter((i) => ['audio', 'done'].includes(i.status));
    if (st.state === 'review') v = v.filter((i) => !['audio', 'done', 'discarded'].includes(i.status));
    if (st.state === 'published') v = v.filter((i) => i.published);
    if (st.state === 'unpublished') v = v.filter((i) => !i.published);
    if (st.q) v = v.filter((i) => [i.title, i.subtitle, i.topic, i.source, i.id].join(' ').toLowerCase().includes(st.q));
    const key = { new: (a, b) => (b.created || b.date || '').localeCompare(a.created || a.date || ''), old: (a, b) => (a.created || a.date || '').localeCompare(b.created || b.date || ''),
      big: (a, b) => b.bytes - a.bytes, title: (a, b) => a.title.localeCompare(b.title) }[st.sort];
    return v.sort(key);
  }

  function openItem(i) {
    const tab = document.getElementById('tab-' + i.open.tab);
    if (!tab) return;
    tab.click();
    setTimeout(() => {
      if (i.open.tab === 'episode' && window.TLEpisode) window.TLEpisode.open(i.open.id);
      if (i.open.tab === 'mp4' && window.TLVideo) window.TLVideo.select(i.open.id);
    }, 60);
  }

  function draw() {
    kindSeg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === st.kind ? 'true' : 'false'));
    const v = visible();
    const byKey = Object.fromEntries(items.map((i) => [i.key, i]));
    if (disk) disk.used = disk.total - disk.free;  // what is really taken, incl. space reserved for the system
    const used = disk ? disk.used / disk.total : 0;
    put(summary,
      h('span', null, h('b', null, String(items.length)), ' items · ', h('b', null, String(items.filter((i) => i.kind === 'audio').length)), ' audio · ',
        h('b', null, String(items.filter((i) => i.kind === 'video').length)), ' video · ', h('b', null, fmtSize(total)), ' in all'),
      disk ? h('span', { class: 'lib-disk', title: 'Disk of the machine that runs Topic Log' },
        h('span', { class: 'lib-diskbar' }, h('i', { style: `width:${(used * 100).toFixed(0)}%`, class: used > 0.8 ? 'hot' : '' })),
        `Disk ${fmtSize(disk.used)} of ${fmtSize(disk.total)} used · ${fmtSize(disk.free)} free`) : null);
    const n = st.sel.size;
    bulk.hidden = !n;
    put(bulk, h('span', null, `${n} selected · ${fmtSize([...st.sel].reduce((a, k) => a + ((byKey[k] || {}).bytes || 0), 0))}`),
      h('button', { type: 'button', class: 'btn', onclick: () => { st.sel.clear(); draw(); } }, 'Clear'),
      h('button', { type: 'button', class: 'btn danger', onclick: del }, `Delete ${n}`));
    if (!v.length) { put(list, h('p', { class: 'lib-empty' }, items.length ? 'Nothing matches these filters.' : 'Nothing made yet. Audio and videos appear here as you make them.')); return; }
    put(list, v.map((i) => {
      const [label, tone] = STATUS[i.status] || [i.status || '–', 'muted'];
      const links = (i.links || []).map((k) => byKey[k]).filter(Boolean);
      const row = h('div', { class: 'lib-row' + (st.open === i.key ? ' open' : ''), role: 'listitem' },
        h('label', { class: 'lib-check', title: 'Select' }, h('input', { type: 'checkbox', checked: st.sel.has(i.key) || null, 'aria-label': 'Select ' + i.title,
          onchange: (e) => { e.target.checked ? st.sel.add(i.key) : st.sel.delete(i.key); draw(); } })),
        h('span', { class: 'lib-kind ' + i.kind, html: i.kind === 'audio' ? ICON.episode : ICON.mp4, title: i.kind === 'audio' ? 'Audio (MP3)' : 'Video (MP4)' }),
        h('div', { class: 'lib-main' },
          h('button', { type: 'button', class: 'lib-title', onclick: () => openItem(i), title: 'Open in ' + (i.kind === 'audio' ? 'Script' : 'Video') }, i.title),
          h('div', { class: 'lib-meta' }, h('span', null, i.source || '–'), i.topic ? h('span', null, i.topic) : null, h('span', null, fmtDate(i.date)),
            links.map((l) => h('button', { type: 'button', class: 'lib-link', onclick: () => openItem(l), title: 'Open ' + l.title },
              (l.kind === 'video' ? '→ video · ' : '← audio · ') + l.title)))),
        h('span', { class: 'pill ' + tone }, label),
        i.kind === 'audio' ? h('span', { class: 'pill ' + (i.published ? 'plum' : 'muted') }, i.published ? 'On Supercast' : 'Not published') : h('span', { class: 'pill ghost' }, ''),
        h('span', { class: 'lib-size' }, fmtSize(i.bytes)),
        i.url ? h('button', { type: 'button', class: 'btn lib-play', onclick: () => { st.open = st.open === i.key ? null : i.key; draw(); } }, st.open === i.key ? 'Close' : (i.kind === 'audio' ? 'Play' : 'Watch')) : h('span', null));
      if (st.open !== i.key || !i.url) return row;
      return h('div', { class: 'lib-item' }, row, h('div', { class: 'lib-player' },
        i.kind === 'audio' ? h('audio', { controls: true, preload: 'none', src: i.url }) : h('video', { controls: true, preload: 'metadata', src: i.url }),
        h('a', { class: 'btn', href: i.url, download: i.file || '' }, 'Download')));
    }));
  }

  async function del() {
    const keys = [...st.sel];
    const pick = items.filter((i) => st.sel.has(i.key));
    const pub = pick.filter((i) => i.published).length;
    if (!confirm(`Delete ${keys.length} item${keys.length > 1 ? 's' : ''} and their folders for good?${pub ? `\n${pub} of them are on Supercast; this does not remove them there.` : ''}\nThis cannot be undone.`)) return;
    try {
      const r = await (await fetch('/api/lib/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keys }) })).json();
      st.sel.clear();
      if (r.failed && r.failed.length) alert('Not deleted:\n' + r.failed.map((f) => `${(items.find((i) => i.key === f.key) || {}).title || f.key}: ${f.error}`).join('\n'));
    } catch (e) { alert(e.message); }
    loadLib();
  }

  fetch('/api/lib/list', { cache: 'no-store' }).then((r) => r.json()).then((d) => { if (d.items) counts(d.items); }).catch(() => {});
  if (location.hash === '#library') libTab.click();
})();
