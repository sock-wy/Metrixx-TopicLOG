// Listening to Market (was "Apps"): one topic is the thread through every step.
//   Changes › Moves  – the 5–10 market moves of the latest pull, each with "View analysis" (Topic card) and "Generate script" (Script).
//   Today            – every topic being worked on, grouped by date, with a chip per step: Card · Script · Audio · Video · Supercast.
//   Audio            – every finished MP3, with "Make video" and "Supercast summary".
// Moves are computed here from the pull's own data (/api/data/topic_log, /api/data/rank_changes); nothing new on the server.
// Loaded before apps.js, which puts the Today and Audio pages into the Listening to Market shell.
(function () {
  const root = document.getElementById('dash-root');
  const tabs = root && root.querySelector('.tl-tabs');
  if (!tabs) return;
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
  const getJSON = async (url) => { const r = await fetch(url, { cache: 'no-store' }); const j = await r.json(); if (j && j.error) throw new Error(j.error); return j; };
  const num = (v) => typeof v === 'number' && isFinite(v);
  const localDay = (d) => { const x = d ? new Date(String(d).length <= 10 ? d + 'T12:00:00' : d) : null; return x && !isNaN(x) ? x.toLocaleDateString('en-CA') : ''; };
  const today = () => new Date().toLocaleDateString('en-CA');

  // renames: the section, the Audio app (it writes scripts) and the Supercast app
  const grp = document.querySelector('.tl-group[data-group="apps"]');
  if (grp) grp.textContent = 'Listening to Market';
  const rename = () => {
    const ep = document.getElementById('tab-episode'); if (ep) ep.textContent = 'Script';
    const pub = document.getElementById('tab-pub'); if (pub) pub.textContent = 'Supercast summary';
  };
  rename();

  // a tab + page that hides itself when another tab is chosen (same pattern as the other apps)
  function addPage(id, label, group, before) {
    const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-' + id, 'data-ep': id, 'data-group': group, 'aria-selected': 'false' }, label);
    if (before) tabs.insertBefore(tab, before); else tabs.append(tab);
    const page = h('section', { class: 'tl-page', id, role: 'tabpanel', 'aria-labelledby': 'tab-' + id, hidden: true });
    [...root.querySelectorAll('.tl-page')].pop().after(page);
    const api = { tab, page, onShow: null };
    tab.addEventListener('click', () => {
      root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
      tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
      try { history.replaceState(null, '', '#' + id); } catch (e) { /* ignore */ }
      if (api.onShow) api.onShow();
    });
    tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== tab) { page.hidden = true; tab.setAttribute('aria-selected', 'false'); } });
    return api;
  }

  // ------------------------------------------------------------------ moves (shared by Moves and Today)
  const TKEY = 'tl-moves-thresholds';
  const TDEF = { z: 2, vol: 2, att: 2, rank: 10, max: 10, min: 5 };
  let T = { ...TDEF };
  try { T = { ...TDEF, ...JSON.parse(localStorage.getItem(TKEY) || '{}') }; } catch (e) { /* defaults */ }
  const PRI = { High: 0, Medium: 1, Watch: 2 };

  async function computeMoves() {
    const [rows, rc] = await Promise.all([getJSON('/api/data/topic_log'), getJSON('/api/data/rank_changes').catch(() => ({}))]);
    const list = Array.isArray(rows) ? rows : [];
    const vp = (rc && rc.vs_prev_pull) || {};
    const entered = Object.fromEntries((vp.entered || []).map((e) => [e.topic, e]));
    const movers = Object.fromEntries((vp.movers || []).map((m) => [m.topic, m]));
    const runDay = localDay((list[0] || {}).run_ts || (list[0] || {}).price_ts) || today();
    const all = list.map((r) => {
      const z = num(r.abnormal_move) ? r.abnormal_move : null;
      const va = num(r.volume_abn) ? r.volume_abn : num(r.vol_abn) ? r.vol_abn : null;
      const vol = va != null ? Math.exp(va) : null;
      const att = num(r.attention_shift) ? Math.exp(r.attention_shift) : null;
      const en = entered[r.topic], mv = movers[r.topic];
      const rankChg = en ? (en.prev_rank != null ? en.prev_rank - en.rank : null) : mv ? mv.change : null;
      const why = [];
      if (z != null && Math.abs(z) >= T.z) why.push('Price');
      if (vol != null && vol >= T.vol) why.push('Volume');
      if (att != null && att >= T.att) why.push('Attention');
      if (en || (rankChg != null && rankChg >= T.rank)) why.push('Rank');
      const pri = why.includes('Price') && why.includes('Attention') ? 'High' : why.length >= 2 ? 'Medium' : 'Watch';
      return { topic: r.topic, name: r.name, rank: r.pick_rank, chg: num(r.chg_24h) ? r.chg_24h : null, z, vol, att, rankChg, entered: !!en, why, pri,
        event_id: `${runDay}_${r.topic}_${(why[0] || 'watch').toLowerCase()}` };
    });
    let picked = all.filter((m) => m.why.length).sort((a, b) => PRI[a.pri] - PRI[b.pri] || b.why.length - a.why.length || Math.abs(b.z || 0) - Math.abs(a.z || 0)).slice(0, T.max);
    if (picked.length < T.min) {  // a quiet pull: fill up with the largest price moves (≥ 1σ), marked Watch
      const have = new Set(picked.map((m) => m.topic));
      picked = picked.concat(all.filter((m) => !have.has(m.topic) && m.z != null && Math.abs(m.z) >= 1).sort((a, b) => Math.abs(b.z) - Math.abs(a.z)).slice(0, T.min - picked.length));
    }
    return { day: runDay, moves: picked };
  }

  // what exists for a topic: from the Library list (every MP3 and MP4 made here)
  async function libItems() { try { return (await getJSON('/api/lib/list')).items || []; } catch (e) { return []; } }
  function stepsFor(topic, items) {
    const mine = items.filter((i) => (i.topic || '').toUpperCase() === String(topic || '').toUpperCase());
    const audio = mine.filter((i) => i.kind === 'audio');
    const video = mine.filter((i) => i.kind === 'video');
    return {
      script: audio[0] || null,
      audio: audio.find((i) => i.status === 'audio') || null,
      video: video.find((i) => i.status === 'done') || video[0] || null,
      published: mine.find((i) => i.published) || null,
    };
  }
  const open = {
    card: (t) => window.TLCard && window.TLCard.open(t),
    script: (t, it) => { if (it && it.open && window.TLEpisode) { document.getElementById('tab-episode').click(); setTimeout(() => window.TLEpisode.open(it.open.id), 60); } else if (window.TLEpisode) window.TLEpisode.draft(t, 'market'); },
    audio: () => { const b = document.getElementById('tab-audio'); if (b) b.click(); },
    video: (it) => { document.getElementById('tab-mp4').click(); if (it && it.open && window.TLVideo) setTimeout(() => window.TLVideo.select(it.open.id), 60); },
    pub: () => { const b = document.getElementById('tab-pub'); if (b) b.click(); },
  };
  function chips(topic, s) {
    const c = (label, done, title, fn) => h('button', { type: 'button', class: 'pill flow-chip ' + (done ? 'ok' : 'muted'), title, onclick: fn }, (done ? '✓ ' : '') + label);
    return h('span', { class: 'flow-chips' },
      c('Card', true, 'Open the topic card', () => open.card(topic)),
      c('Script', !!s.script, s.script ? 'Open the script' : 'Write a script', () => open.script(topic, s.script)),
      c('Audio', !!s.audio, 'Audio', () => open.audio()),
      c('Video', !!(s.video && s.video.status === 'done'), 'Video', () => open.video(s.video)),
      c('Supercast', !!s.published, 'Supercast summary', () => open.pub()));
  }
  const fx = (v, d, suf) => v == null ? '–' : v.toFixed(d) + suf;
  const pct = (v) => v == null ? '–' : (v > 0 ? '+' : '') + (v * 100).toFixed(2) + '%';

  // ------------------------------------------------------------------ Changes › Moves
  const mv = addPage('moves', 'Moves', 'changes', document.getElementById('tab-ranks'));
  const mvNote = h('p', { class: 'tl-note' });
  const mvList = h('div', { class: 'flow-list' });
  const tIn = (k, label, step) => h('label', { class: 'flow-t' }, label, ' ', h('input', { type: 'number', value: String(T[k]), step: String(step), min: '0', style: 'width:4.5rem',
    onchange: (e) => { T[k] = +e.target.value || TDEF[k]; try { localStorage.setItem(TKEY, JSON.stringify(T)); } catch (err) { /* ignore */ } drawMoves(); } }));
  mv.page.append(h('div', { class: 'tl-card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Market moves this pull'),
      h('span', { class: 'tl-note' }, 'Price = 24h move ÷ 20-day daily σ. Volume and attention = today vs the 20-day normal. Rank = new in the top 20 or up by the places set. Price and attention together = High.')),
    h('details', { class: 'flow-rules' }, h('summary', null, 'Rules'),
      h('div', { class: 'ep-new' }, tIn('z', 'Price ≥ σ', 0.5), tIn('vol', 'Volume ≥ ×', 0.5), tIn('att', 'Attention ≥ ×', 0.5), tIn('rank', 'Rank up ≥', 1), tIn('min', 'Show at least', 1), tIn('max', 'at most', 1),
        h('button', { type: 'button', class: 'btn', onclick: () => { T = { ...TDEF }; try { localStorage.removeItem(TKEY); } catch (e) { /* ignore */ } mv.page.querySelectorAll('.flow-t input').forEach((i, n) => { i.value = String(T[['z', 'vol', 'att', 'rank', 'min', 'max'][n]]); }); drawMoves(); } }, 'Reset'))),
    mvNote, mvList));
  async function drawMoves() {
    put(mvList, h('p', { class: 'tl-note' }, 'Loading…'));
    try {
      const [{ day, moves }, items] = await Promise.all([computeMoves(), libItems()]);
      mvNote.textContent = moves.length ? `${moves.length} moves from the pull of ${day}.` : '';
      if (!moves.length) { put(mvList, h('p', { class: 'tl-note' }, 'No moves yet: pull first.')); return; }
      put(mvList, h('table', { class: 'tl-table flow-table' },
        h('thead', null, h('tr', null, ['#', 'Topic', 'Move', 'σ', 'Volume', 'Attention', 'Rank', 'Why', '', 'Steps'].map((x, i) => h('th', { class: i === 1 || i === 7 ? 'l' : '' }, x)))),
        h('tbody', null, moves.map((m) => h('tr', null,
          h('td', null, m.rank != null ? '#' + m.rank : '–'),
          h('td', { class: 'l' }, h('b', null, m.topic), m.name ? h('span', { class: 'tl-note' }, ' ' + m.name) : null),
          h('td', { class: m.chg == null ? '' : m.chg < 0 ? 'neg' : 'pos' }, pct(m.chg)),
          h('td', null, fx(m.z, 1, 'σ')), h('td', null, fx(m.vol, 1, '×')), h('td', null, fx(m.att, 1, '×')),
          h('td', null, m.entered ? 'new' : m.rankChg != null ? (m.rankChg > 0 ? '+' : '') + m.rankChg : '–'),
          h('td', { class: 'l' }, h('span', { class: 'pill ' + (m.pri === 'High' ? 'bad' : m.pri === 'Medium' ? 'warn' : 'muted') }, m.pri), ' ', m.why.join(' · ') || 'largest move'),
          h('td', { class: 'flow-act' },
            h('button', { type: 'button', class: 'btn', onclick: () => open.card(m.topic) }, 'View analysis'),
            h('button', { type: 'button', class: 'btn primary', onclick: () => open.script(m.topic, stepsFor(m.topic, items).script) }, 'Generate script')),
          h('td', null, chips(m.topic, stepsFor(m.topic, items))))))));
    } catch (e) { put(mvList, h('p', { class: 'tl-note' }, e.message)); }
  }
  mv.onShow = drawMoves;

  // ------------------------------------------------------------------ Listening to Market › Today
  const td = addPage('today', 'Today', 'apps', tabs.querySelector('.tl-tab[data-group="apps"]'));  // first app tab: the section opens on Today
  const tdBox = h('div');
  td.page.append(tdBox);
  const BUCKETS = ['Today', 'Yesterday', 'This week', 'Older'];
  function bucket(day) {
    if (!day) return 'Older';
    const d0 = new Date(today() + 'T12:00:00'), d = new Date(day + 'T12:00:00');
    const n = Math.round((d0 - d) / 864e5);
    return n <= 0 ? 'Today' : n === 1 ? 'Yesterday' : n < 7 ? 'This week' : 'Older';
  }
  async function drawToday() {
    put(tdBox, h('p', { class: 'tl-note' }, 'Loading…'));
    const [mvs, items] = await Promise.all([computeMoves().catch(() => ({ day: today(), moves: [] })), libItems()]);
    const rows = new Map();  // date|topic -> row
    for (const i of items) {
      const t = i.topic || i.title, d = localDay(i.date || i.created);
      const k = d + '|' + String(t).toUpperCase();
      if (!rows.has(k)) rows.set(k, { day: d, topic: i.topic, title: i.title, move: null });
    }
    for (const m of mvs.moves) {
      const k = mvs.day + '|' + m.topic.toUpperCase();
      if (rows.has(k)) rows.get(k).move = m; else rows.set(k, { day: mvs.day, topic: m.topic, title: m.name || m.topic, move: m });
    }
    const groups = Object.fromEntries(BUCKETS.map((b) => [b, []]));
    [...rows.values()].sort((a, b) => (b.day || '').localeCompare(a.day || '')).forEach((r) => groups[bucket(r.day)].push(r));
    put(tdBox, BUCKETS.filter((b) => groups[b].length).map((b, gi) => h('details', { class: 'tl-card flow-day', open: gi === 0 || b === 'Today' || null },
      h('summary', null, h('b', null, b), h('span', { class: 'tl-note' }, ` ${groups[b].length} topic${groups[b].length > 1 ? 's' : ''}`)),
      h('div', { class: 'flow-rows' }, groups[b].map((r) => h('div', { class: 'flow-row' },
        h('span', { class: 'flow-date' }, r.day || '–'),
        h('span', { class: 'flow-main' }, h('b', null, r.topic || '–'), ' ', h('span', { class: 'tl-note' }, r.title && r.title !== r.topic ? r.title : ''),
          r.move ? h('span', { class: 'pill ' + (r.move.pri === 'High' ? 'bad' : 'warn') }, `${r.move.pri} · ${r.move.why.join(' · ') || 'move'}`) : null),
        r.topic ? chips(r.topic, stepsFor(r.topic, items)) : null))))));
    if (!rows.size) put(tdBox, h('p', { class: 'tl-note' }, 'Nothing yet. Pick a move in Changes › Moves, or write a script.'));
  }
  td.onShow = drawToday;

  // ------------------------------------------------------------------ Listening to Market › Audio (finished MP3s)
  const au = addPage('audio', 'Audio', 'apps');
  const auBox = h('div', { class: 'tl-card' });
  au.page.append(auBox);
  async function drawAudio() {
    put(auBox, h('p', { class: 'tl-note' }, 'Loading…'));
    const items = (await libItems()).filter((i) => i.kind === 'audio' && i.status === 'audio' && i.url);
    if (!items.length) { put(auBox, h('p', { class: 'tl-note' }, 'No MP3 yet. Approve a script in Script, then make the audio there.')); return; }
    items.sort((a, b) => (b.created || b.date || '').localeCompare(a.created || a.date || ''));
    let lastB = null;
    put(auBox, items.map((i) => {
      const b = bucket(localDay(i.date || i.created));
      const head = b !== lastB ? h('h4', { class: 'flow-bucket' }, b) : null; lastB = b;
      return [head, h('div', { class: 'flow-audio' },
        h('div', { class: 'flow-main' }, h('b', null, i.title), h('span', { class: 'tl-note' }, ' ' + [i.topic, localDay(i.date || i.created)].filter(Boolean).join(' · ')),
          i.published ? h('span', { class: 'pill plum' }, 'On Supercast') : null),
        h('audio', { controls: true, preload: 'none', src: i.url }),
        h('span', { class: 'flow-act' },
          h('button', { type: 'button', class: 'btn', onclick: () => open.script(i.topic, i) }, 'Script'),
          h('button', { type: 'button', class: 'btn primary', onclick: () => open.video() }, 'Make video'),
          h('button', { type: 'button', class: 'btn', onclick: () => open.pub() }, 'Supercast summary'),
          h('a', { class: 'btn', href: i.url, download: i.file || '' }, 'Download')))];
    }).flat());
  }
  au.onShow = drawAudio;

  window.TLFlow = { moves: computeMoves, renameTabs: rename };
  for (const [hash, p] of [['#moves', mv], ['#today', td], ['#audio', au]]) if (location.hash === hash) setTimeout(() => p.tab.click(), 0);
})();
