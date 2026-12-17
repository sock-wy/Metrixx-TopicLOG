// Layout (Dec 17): four sections.
//   Workbench                  Algorithm (controls) + Output: Second screen (Claude's rerank) above the First screen (algorithm ranking cards),
//                              then the full ranking table and the topic breakdown, unchanged.
//   Market                     Briefing · Market moves · Topics & events
//   Listening to Market        unchanged (apps.js)
//   Support · History & Data   Data sources · Rank changes · Daily picks · Daily steps · Market data · Raw data
// Nothing is removed: pages and panels are only moved. Loaded last, after apps.js.
(function () {
  const root = document.getElementById('dash-root');
  const tabs = root && root.querySelector('.tl-tabs');
  const groups = root && root.querySelector('.tl-groups');
  if (!tabs || !groups || !window.TL) return;
  const CUSTOMER = document.documentElement.dataset.edition === 'customer';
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
  const $ = (id) => document.getElementById(id);
  const num = (v) => typeof v === 'number' && isFinite(v);
  if (CUSTOMER) return;  // the public edition keeps its own layout (Output only)

  // ------------------------------------------------------------------ sections and sub-tabs
  groups.append(h('button', { type: 'button', class: 'tl-group', 'data-group': 'support', 'aria-pressed': 'false' }, 'Support · History & Data'));
  groups.lastChild.addEventListener('click', () => { const t = tabs.querySelector('.tl-tab[data-group="support"]'); if (t) t.click(); });

  // Data sources: its own page under Support (the Universe chips stay with the algorithm: they decide which topics compete)
  const srcTab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-sources', 'data-ep': 'sources', 'data-group': 'support', 'aria-selected': 'false' }, 'Data sources');
  const srcPage = h('section', { class: 'tl-page', id: 'sources', role: 'tabpanel', 'aria-labelledby': 'tab-sources', hidden: true });
  const srcCol = $('wb-sources');
  $('ranking').after(srcPage);
  if (srcCol) {
    const uni = $('universe'), algo = $('wb-algo');
    if (uni && algo) algo.append(uni);
    const head = srcCol.querySelector('.wb-colhead'); if (head) head.remove();
    srcCol.classList.add('lx-sources');
    srcPage.append(h('div', { class: 'tl-card' }, h('h3', null, 'Data sources'),
      h('p', { class: 'tl-note' }, 'Where each pull gets its data, the status of the last pull, and the switches that put a source in or out of the score.'), srcCol));
  }
  srcTab.addEventListener('click', () => {
    root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== srcPage; });
    tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === srcTab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#sources'); } catch (e) { /* ignore */ }
  });
  tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== srcTab) { srcPage.hidden = true; srcTab.setAttribute('aria-selected', 'false'); } });

  // regroup and reorder the sub-tabs
  const ORDER = [
    ['tab-brief', 'market', 'Briefing'], ['tab-moves', 'market', 'Market moves'], ['tab-symbols', 'market', 'Topics & events'],
    ['tab-sources', 'support', 'Data sources'], ['tab-ranks', 'support', 'Rank changes'], ['tab-daily', 'support', 'Daily picks'],
    ['tab-runs', 'support', 'Daily steps'], ['tab-market', 'support', 'Market data'], ['tab-raw', 'support', 'Raw data'],
  ];
  const appsFirst = tabs.querySelector('.tl-tab[data-group="apps"]');
  for (const [id, g, label] of ORDER) {
    const t = id === 'tab-sources' ? srcTab : $(id);
    if (!t) continue;
    t.dataset.group = g; t.textContent = label;
    if (g === 'market') tabs.insertBefore(t, appsFirst); else tabs.append(t);
  }
  // nudge the section bar so it re-reads the groups (it watches aria-selected)
  const cur = tabs.querySelector('.tl-tab[aria-selected="true"]'); if (cur) { cur.setAttribute('aria-selected', 'false'); cur.setAttribute('aria-selected', 'true'); }
  if (location.hash === '#sources') setTimeout(() => srcTab.click(), 0);

  // ------------------------------------------------------------------ tiny hover cards (ⓘ)
  function tip(target, text) {
    if (!target || target.querySelector(':scope > .lx-tip')) return;
    const t = h('span', { class: 'lx-tip', tabindex: '0', role: 'note', 'aria-label': text, onclick: (e) => e.preventDefault() }, h('span', { class: 'lx-tip-i', 'aria-hidden': 'true' }, 'i'), h('span', { class: 'lx-tip-card' }, text));
    const small = target.querySelector(':scope > small');
    if (small) target.insertBefore(t, small); else target.append(t);
  }
  const h4 = (id) => { const e = $(id); return e && e.querySelector('h4'); };
  const lab = (key) => document.querySelector(`label[for="p-${key}"]`);
  tip(h4('alg-weights'), 'How much each input counts. Each topic gets a percentile per input; the score is the weighted average.');
  tip(h4('alg-gates'), 'Pass/fail checks before scoring. A topic that fails one is left out of the ranking.');
  tip(h4('alg-quality'), 'Scales the score down for thin markets: wide spreads, many zero-trade strikes, few signal sources.');
  tip(h4('alg-tiers'), 'T1–T4 labels from the inputs. "Rank by" sorts by tier first; "label only" just shows them.');
  tip(h4('universe'), 'Which sources may bring in topics, and which asset classes compete.');
  const WT = {
    attention_shift: 'Mentions on Reddit, X and news vs their 20-day normal.',
    attention_x: 'Mentions on X vs their 20-day normal.',
    activity_shift: 'Mentions over 3 days vs the 3 days before.',
    money_flow: 'Kalshi and Polymarket 24h volume vs normal.',
    money_stock: 'Kalshi and Polymarket open interest vs its normal.',
    market_move: 'How far prediction-market prices moved in a day.',
    sentiment_shift: 'Change in sentiment from Adanos, either direction.',
    momentum: '24h price move divided by daily volatility.',
    volume_abn: 'Trading volume so far today vs normal.',
  };
  for (const [k, t] of Object.entries(WT)) tip(lab('w_' + k), t);
  tip(lab('g2_mode'), 'A topic must have Kalshi or Polymarket activity to be ranked. "Any" also accepts social or exchange activity; off ranks everything.');
  tip(lab('g3_zero'), 'Out if more than this share of the strikes nearest 50% had no trades.');
  tip(lab('g3_spread'), 'Out if the average bid-ask spread is wider than this.');
  const formula = root.querySelector('#wb-algo .formula'); if (formula) formula.title = 'quality × cooldown × weighted average of percentile ranks';

  // ------------------------------------------------------------------ Workbench: Second screen + First screen
  root.querySelector('.wb').classList.add('lx-wb');
  const out = $('wb-out');
  const ss = { stories: [], sel: new Set(), busy: false, msg: '' };
  const ssList = h('div', { class: 'lx-ss-list' });
  const ssCount = h('span', { class: 'tl-note' });
  const ssMeta = h('span', { class: 'lx-badge' });
  const ssBtns = {
    card: h('button', { type: 'button', class: 'btn', title: 'Topic card of the first ticker', onclick: () => { const s = picked()[0]; if (s && window.TLCard) window.TLCard.open((s.tickers || [])[0] || s.label); } }, 'View analysis'),
    idea: h('button', { type: 'button', class: 'btn', title: 'Start an idea from these stories', onclick: () => { const p = picked(); if (p.length && window.TLStories) window.TLStories.idea(p.map((s) => `${s.label}: ${s.headline || ''}`).join('\n') + '\n— '); } }, '+ Idea'),
    script: h('button', { type: 'button', class: 'btn primary', title: 'Claude writes the script; it opens in Studio', onclick: genScript }, 'Generate script'),
  };
  const ssBar = h('div', { class: 'lx-bar' }, ssCount, h('span', { class: 'lx-sp' }), ssBtns.card, ssBtns.idea, ssBtns.script);
  const ss2nd = h('div', { class: 'tl-card lx-ss' },
    h('div', { class: 'lx-head' }, h('h3', null, 'Second screen'), ssMeta,
      h('button', { type: 'button', class: 'lx-link', onclick: () => { const t = $('tab-stories'); if (t) t.click(); } }, 'All stories →')),
    ssBar, ssList);
  const fsGrid = h('div', { class: 'lx-fs-grid' });
  const fsNote = h('span', { class: 'tl-note' });
  const fs1st = h('div', { class: 'lx-fs' }, h('div', { class: 'lx-head' }, h('h3', null, 'First screen'), fsNote), fsGrid);
  const colhead = out.querySelector('.wb-colhead');
  (colhead || out.firstChild).after(ss2nd, fs1st);
  const tableCard = $('card-table');
  if (tableCard) tableCard.before(h('h3', { class: 'lx-sub' }, 'Full ranking'));

  const picked = () => ss.stories.filter((s) => ss.sel.has(s.id));
  function paintBar() {
    const n = picked().length;
    ssCount.textContent = ss.msg || (n ? `${n} selected` : ss.stories.length ? 'Tick stories, then choose an action' : '');
    ssBtns.idea.disabled = !n || null;
    ssBtns.card.disabled = ssBtns.script.disabled = n !== 1 || ss.busy || null;
  }
  async function genScript() {
    const s = picked()[0]; if (!s) return;
    if (s.episode_id) { window.TLStudio && window.TLStudio.open(s.id); return; }
    ss.busy = true; ss.msg = 'Claude is drafting the script…'; paintBar();
    try {
      const r = await fetch(`/api/story/${s.id}/script`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const j = await r.json(); if (j.error) throw new Error(j.error);
      ss.msg = ''; window.TLStudio && window.TLStudio.open(s.id);
    } catch (e) { ss.msg = e.message; }
    ss.busy = false; paintBar();
  }
  async function loadStories() {
    try {
      const d = await (await fetch('/api/story/list', { cache: 'no-store' })).json();
      if (d.error) throw new Error(d.error);
      const rr = (d.stories || []).filter((s) => s.source === 'rerank' && s.status !== 'dismissed');
      const lastRun = rr.reduce((m, s) => ((s.run || s.day || '') > m ? (s.run || s.day || '') : m), '');
      ss.stories = rr.filter((s) => (s.run || s.day || '') === lastRun).sort((a, b) => (a.rank || 99) - (b.rank || 99)).slice(0, 10);
      ss.run = lastRun; ss.has_key = d.has_key; ss.busy_rr = Object.keys(d.busy || {}).includes('rerank');
    } catch (e) { ss.stories = []; ss.err = e.message; }
    drawSecond(); drawFirst();
  }
  async function rerankNow() {
    ss.msg = 'Claude is reading the whole pull… (about a minute)'; paintBar();
    try { await fetch('/api/story/rerank', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ asset_classes: [], types: [] }) }); } catch (e) { /* shown by the poll */ }
    setTimeout(function poll() { loadStories().then(() => { if (ss.busy_rr) setTimeout(poll, 5000); else { ss.msg = ''; paintBar(); } }); }, 5000);
  }
  function drawSecond() {
    ss.sel = new Set([...ss.sel].filter((id) => ss.stories.some((s) => s.id === id)));
    ssMeta.textContent = ss.stories.length ? `Chosen by Claude · ${ss.stories.length}${ss.run ? ' · ' + ss.run : ''}` : 'Chosen by Claude';
    if (!ss.stories.length) {
      put(ssList, h('div', { class: 'lx-empty' }, ss.err ? ss.err : ss.busy_rr ? 'Claude is reranking this pull…' : 'No second screen for this pull yet.',
        !ss.busy_rr && ss.has_key ? h('button', { type: 'button', class: 'btn', onclick: rerankNow }, 'Rerank now') : null));
      paintBar(); return;
    }
    put(ssList, ss.stories.map((s) => h('label', { class: 'lx-ss-row' + (ss.sel.has(s.id) ? ' sel' : '') },
      h('input', { type: 'checkbox', class: 'lx-check', checked: ss.sel.has(s.id) || null, 'aria-label': 'Select ' + s.label,
        onchange: (e) => { e.target.checked ? ss.sel.add(s.id) : ss.sel.delete(s.id); e.target.closest('.lx-ss-row').classList.toggle('sel', e.target.checked); paintBar(); } }),
      h('b', { class: 'lx-ss-label' }, s.label),
      h('span', { class: 'lx-chip mono' }, `${s.type || 'Story'} → ${s.format || '–'}`),
      h('span', { class: 'lx-ss-why' }, s.headline || ''),
      s.episode_id ? h('span', { class: 'lx-chip ok' }, s.status === 'video' || s.status === 'published' ? s.status : 'scripted') : null)));
    paintBar();
  }

  // First screen: the algorithm's top 10 as small cards. Source + one line on why it ranks (from its strongest inputs).
  const SRC = { kalshi: 'Kalshi', polymarket: 'Polymarket', adanos: 'Adanos', movers: 'Mover' };
  const sig = (v, d = 1) => (v > 0 ? '+' : '') + v.toFixed(d);
  function why(r) {
    const S = window.TL.settings(), C = window.TL.COMP;
    const parts = C.map(([c, label]) => ({ c, label, p: r.my_p ? r.my_p[c] : null, w: S['w_' + c] || 0 }))
      .filter((x) => x.p != null && x.w > 0).sort((a, b) => b.w * b.p - a.w * a.p).slice(0, 3).filter((x) => x.p >= 0.6);
    const say = (x) => {
      const top = `top ${Math.max(1, Math.round((1 - x.p) * 100))}%`;
      if (x.c === 'momentum' && num(r.chg_24h)) return `price ${sig(r.chg_24h * 100)}%${num(r.abnormal_move) ? ` (${Math.abs(r.abnormal_move).toFixed(1)}σ)` : ''}`;
      if (x.c === 'volume_abn' && num(r.volume_abn)) return `volume ${Math.exp(r.volume_abn).toFixed(1)}× normal`;
      if (x.c === 'attention_shift') return `attention ${top}`;
      if (x.c === 'attention_x') return `X attention ${top}`;
      if (x.c === 'money_stock') return `prediction-market OI ${top}`;
      if (x.c === 'money_flow') return `prediction-market volume ${top}`;
      return `${x.label.toLowerCase()} ${top}`;
    };
    const s = parts.map(say);
    if (!s.length && num(r.chg_24h)) s.push(`price ${sig(r.chg_24h * 100)}%`);
    const t = s.join(' · ');
    return t ? t[0].toUpperCase() + t.slice(1) + '.' : 'Ranks on a mix of inputs, none standing out.';
  }
  let rankChg = {};
  fetch('/api/data/rank_changes', { cache: 'no-store' }).then((r) => r.json()).then((rc) => {
    const vp = ((Array.isArray(rc) ? rc[0] : rc) || {}).vs_prev_pull || {};
    for (const e of vp.entered || []) rankChg[e.topic] = 'NEW';
    for (const m of vp.movers || []) if (num(m.change) && m.change) rankChg[m.topic] = m.change;
    drawFirst();
  }).catch(() => {});
  function drawFirst() {
    const res = window.TL.result();
    const top = (res.live || []).slice(0, 10);
    fsNote.textContent = res.live && res.live.length ? `Algorithm ranking · ${res.live.length} topics passed the gates` : '';
    if (!top.length) { put(fsGrid, h('p', { class: 'tl-note' }, 'No ranking yet: pull first.')); return; }
    const inStory = {};
    for (const s of ss.stories) for (const t of s.tickers || []) if (!inStory[t]) inStory[t] = s;
    put(fsGrid, top.map((r) => {
      const c = rankChg[r.topic];
      const chip = c === 'NEW' ? h('span', { class: 'lx-rc new' }, 'NEW') : num(c) ? h('span', { class: 'lx-rc ' + (c > 0 ? 'up' : 'dn') }, (c > 0 ? '▲' : '▼') + Math.abs(c)) : null;
      const srcs = (r.origin || '').split(',').map((o) => SRC[o]).filter(Boolean);
      const st = inStory[r.topic];
      return h('button', { type: 'button', class: 'lx-tk', title: 'Show the breakdown below', onclick: () => { window.TL.select(r.topic); const d = $('card-detail'); if (d) d.scrollIntoView({ behavior: 'smooth', block: 'start' }); } },
        h('span', { class: 'lx-tk-top' }, h('span', { class: 'lx-tk-n' }, '#' + r.my_rank), h('b', null, r.topic), h('span', { class: 'lx-tk-name' }, r.name || ''), chip),
        h('span', { class: 'lx-tk-src' }, srcs.length ? srcs.join(' · ') : r.asset_class || ''),
        h('span', { class: 'lx-tk-why' }, why(r)),
        st ? h('span', { class: 'lx-tk-st' }, '◆ in story: ' + st.label) : null);
    }));
  }
  document.addEventListener('tl:ranked', drawFirst);
  loadStories();
  setInterval(() => { if (!$('ranking').hidden) loadStories(); }, 120000);
  $('tab-ranking').addEventListener('click', () => loadStories());

  // ------------------------------------------------------------------ Market › Briefing: counts by asset class on top
  const tiles = h('div', { class: 'lx-tiles' });
  $('brief').prepend(tiles);
  const CLASS = { macro: 'Macro', theme: 'Themes', equity: 'Equities', crypto: 'Crypto', commodity: 'Commodities', index: 'Indices', fx: 'FX', rates: 'Rates' };
  function drawTiles() {
    const live = window.TL.result().live || [];
    if (!live.length) { put(tiles); return; }
    const n = {};
    for (const r of live) n[r.asset_class || 'other'] = (n[r.asset_class || 'other'] || 0) + 1;
    put(tiles, Object.entries(n).sort((a, b) => b[1] - a[1]).map(([k, v]) => h('div', { class: 'lx-tile' },
      h('span', { class: 'lx-tile-k' }, CLASS[k] || k), h('b', null, String(v)), h('span', { class: 'tl-note' }, 'topics ranked'))));
  }
  document.addEventListener('tl:ranked', drawTiles);
  drawFirst(); drawTiles();
})();
