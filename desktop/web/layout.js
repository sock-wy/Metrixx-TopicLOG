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
  const PUBLIC = document.documentElement.dataset.public === '1';  // public (user) version on the server: same layout, read-only
  if (CUSTOMER && !PUBLIC) return;  // the desktop customer edition keeps its own layout (Output only)

  // ------------------------------------------------------------------ sections and sub-tabs
  groups.append(h('button', { type: 'button', class: 'tl-group', 'data-group': 'support', 'aria-pressed': 'false' }, 'Support · History & Data'));
  groups.lastChild.addEventListener('click', () => { const t = tabs.querySelector('.tl-tab[data-group="support"]'); if (t) t.click(); });

  // pages of our own (Data sources under Support, Rank changes under Market): a tab + a section, shown like the built-in pages
  const own = [];
  function addPage(id, label, group, after) {
    const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-' + id, 'data-ep': id, 'data-group': group, 'aria-selected': 'false' }, label);
    const page = h('section', { class: 'tl-page', id, role: 'tabpanel', 'aria-labelledby': 'tab-' + id, hidden: true });
    (after || $('ranking')).after(page);
    tabs.append(tab);
    tab.addEventListener('click', () => {
      root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
      tabs.querySelectorAll('.tl-tab').forEach((x) => x.setAttribute('aria-selected', x === tab ? 'true' : 'false'));
      try { history.replaceState(null, '', '#' + id); } catch (e) { /* ignore */ }
    });
    own.push([tab, page]);
    if (location.hash === '#' + id) setTimeout(() => tab.click(), 0);
    return page;
  }
  tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (!b) return; for (const [t, p] of own) if (t !== b) { p.hidden = true; t.setAttribute('aria-selected', 'false'); } });

  // Data sources: its own page under Support (the Universe chips stay with the algorithm: they decide which topics compete)
  const srcPage = addPage('sources', 'Data sources', 'support');
  const srcCol = $('wb-sources');
  if (srcCol) {
    const uni = $('universe'), algo = $('wb-algo');
    if (uni && algo) algo.append(uni);
    const head = srcCol.querySelector('.wb-colhead'); if (head) head.remove();
    srcCol.classList.add('lx-sources');
    srcPage.append(h('div', { class: 'tl-card' }, h('h3', null, 'Data sources'),
      h('p', { class: 'tl-note' }, 'Where each pull gets its data, the status of the last pull, and the switches that put a source in or out of the score.'), srcCol));
  }
  // Tokens & credits (Dec 19): every paid API call Topic Log makes, what it used, what it cost, and what is left
  const usePage = addPage('usage', 'Tokens & credits', 'support', srcPage);
  (function () {
    const USES = {
      anthropic: 'Stories rerank, Ask Claude, script drafts, video scene plans, Supercast titles, the pull digest',
      elevenlabs: 'MP3 audio in the MYCAST voice, word timings for videos, transcripts',
      shotstack: 'Rendering the MP4 videos',
      adanos: 'Social attention (Reddit, X, news) in every pull',
      bigdata: 'Stock and ETF prices in every pull',
    };
    const usd = (v) => v == null ? '–' : v < 0.01 && v > 0 ? '<$0.01' : '$' + v.toFixed(v < 10 ? 2 : 0);
    const n = (v) => v == null ? '–' : Math.round(v).toLocaleString();
    const when = (iso) => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '–';
    const UNIT = { input_tokens: 'in tokens', output_tokens: 'out tokens', web_searches: 'web searches', characters: 'characters', minutes: 'min rendered', calls: 'calls', requests: 'requests' };
    const units = (u) => Object.entries(u || {}).filter(([k, v]) => UNIT[k] && v).map(([k, v]) => `${k === 'minutes' ? v.toFixed(2) : n(v)} ${UNIT[k]}`).join(' · ') || '–';
    const body = h('div');
    usePage.append(h('div', { class: 'tl-card' }, h('h3', null, 'Tokens & credits'),
      h('p', { class: 'tl-note' }, 'Every paid service Topic Log calls: what it is used for, what this month used and cost, what is left where the service reports it, and what each action costs. Costs are estimates from the list prices below; the billing pages have the exact figures.'), body));
    let busy = false;
    async function load() {
      if (busy) return; busy = true;
      put(body, h('p', { class: 'tl-note' }, 'Loading…'));
      try { draw(await (await fetch('/api/usage', { cache: 'no-store' })).json()); }
      catch (e) { put(body, h('p', { class: 'tl-note' }, 'Could not load: ' + e.message)); }
      busy = false;
    }
    function balance(p) {
      if (p.id === 'elevenlabs' && p.live && p.live.limit) {
        const left = p.live.limit - p.live.used, pct = Math.max(0, Math.min(100, 100 * p.live.used / p.live.limit));
        return h('div', null, h('b', null, `${n(left)} characters left`), h('span', { class: 'tl-note' }, ` of ${n(p.live.limit)} · ${p.live.tier || ''}${p.live.resets ? ' · resets ' + when(new Date(p.live.resets * 1000).toISOString()) : ''}`),
          h('div', { class: 'us-bar' }, h('i', { style: `width:${pct.toFixed(1)}%` })));
      }
      if (p.id === 'adanos' && p.live && p.live.quota_left != null) return h('div', null, h('b', null, `${n(Number(p.live.quota_left))} calls left this month`), h('span', { class: 'tl-note' }, ' (from the last Adanos response)'));
      return h('p', { class: 'tl-note' }, p.live_error || p.balance);
    }
    function draw(d) {
      if (d.error) { put(body, h('p', { class: 'tl-note' }, d.error)); return; }
      const cards = d.platforms.map((p) => h('div', { class: 'us-plat' },
        h('div', { class: 'us-top' }, h('b', null, p.name), h('a', { href: p.bill, target: '_blank', rel: 'noopener', class: 'tl-note' }, 'Billing ↗')),
        h('p', { class: 'tl-note' }, USES[p.id] || ''),
        h('div', { class: 'us-nums' }, h('div', null, h('span', null, 'This month'), h('b', null, usd(p.month_cost))), h('div', null, h('span', null, 'Today'), h('b', null, usd(p.today_cost))), h('div', null, h('span', null, 'Calls logged'), h('b', null, n(p.calls)))),
        h('p', { class: 'tl-note' }, units(p.month_units)),
        h('div', { class: 'us-bal' }, h('span', { class: 'tl-note' }, 'Left'), balance(p))));
      const feats = d.features.length ? h('table', { class: 'tl-table' }, h('thead', null, h('tr', null, ['Action', 'Runs', 'Average', 'Last run', 'Most', 'Services'].map((t) => h('th', null, t)))),
        h('tbody', null, d.features.map((f) => h('tr', null, h('td', null, f.feature), h('td', null, f.runs), h('td', null, usd(f.avg)), h('td', null, usd(f.last)), h('td', null, usd(f.max)), h('td', null, f.platforms.join(', '))))))
        : h('p', { class: 'tl-note' }, 'Nothing logged yet. Each paid call is logged from now on; until then, the typical costs below are the guide.');
      const est = h('table', { class: 'tl-table' }, h('thead', null, h('tr', null, ['Action', 'What it uses', 'Typical cost'].map((t) => h('th', null, t)))),
        h('tbody', null, d.estimates.map((e) => h('tr', null, h('td', null, e.action), h('td', { class: 'tl-note' }, e.how), h('td', null, e.usd)))));
      const recent = d.recent.length ? h('table', { class: 'tl-table' }, h('thead', null, h('tr', null, ['When', 'Service', 'Action', 'Used', 'Cost'].map((t) => h('th', null, t)))),
        h('tbody', null, d.recent.map((r) => h('tr', null, h('td', null, when(r.at)), h('td', null, r.platform), h('td', null, r.feature), h('td', { class: 'tl-note' }, units(r.units)), h('td', null, usd(r.cost))))))
        : h('p', { class: 'tl-note' }, 'No calls logged yet.');
      const RL = { anthropic_input_per_mtok: 'Claude input, $ per million tokens', anthropic_output_per_mtok: 'Claude output, $ per million tokens', anthropic_cache_write_per_mtok: 'Claude cache write, $ per million', anthropic_cache_read_per_mtok: 'Claude cache read, $ per million',
        anthropic_web_search_each: 'Claude web search, $ each', elevenlabs_per_1k_chars: 'ElevenLabs, $ per 1,000 characters', elevenlabs_per_request_other: 'ElevenLabs timings / transcript, $ per call', shotstack_per_minute: 'Shotstack, $ per rendered minute', adanos_per_call: 'Adanos, $ per call', bigdata_per_call: 'Bigdata.com, $ per call' };
      const ins = {};
      const rates = h('div', { class: 'us-rates' }, Object.entries(d.rates).map(([k, v]) => h('label', null, h('span', null, RL[k] || k), ins[k] = h('input', { type: 'number', step: 'any', min: '0', value: String(v) }))));
      const msg = h('span', { class: 'tl-note' });
      const save = h('button', { class: 'btn', type: 'button', onclick: async () => {
        msg.textContent = 'Saving…';
        try { const r = await (await fetch('/api/usage/rates', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ rates: Object.fromEntries(Object.entries(ins).map(([k, i]) => [k, Number(i.value)])) }) })).json(); draw(r); }
        catch (e) { msg.textContent = e.message; }
      } }, 'Save prices');
      put(body,
        h('div', { class: 'us-head' }, h('div', null, h('span', { class: 'tl-note' }, 'All services, this month'), h('b', { class: 'us-total' }, usd(d.month_total))),
          h('span', { class: 'tl-note' }, d.since ? 'Logging since ' + when(d.since) : 'Logging starts with the next paid call'),
          h('button', { class: 'btn', type: 'button', onclick: load }, 'Refresh')),
        h('div', { class: 'us-grid' }, cards),
        h('p', { class: 'tl-note' }, 'Free, no key: Kalshi, Polymarket, Kalshi perps, Coinbase · Binance · Kraken, Yahoo, Nasdaq, SEC.'),
        h('h4', null, 'Cost per action, measured'), feats,
        h('h4', null, 'Typical cost per action'), est,
        h('h4', null, 'Recent calls'), h('div', { class: 'us-scroll' }, recent),
        h('details', { class: 'us-prices' }, h('summary', null, 'Prices used for the estimates'), rates, h('div', { class: 'st-row' }, save, msg)));
    }
    const t = $('tab-usage'); if (t) t.addEventListener('click', load);
    if (location.hash === '#usage') setTimeout(load, 50);
  })();
  const usCss = document.createElement('style');
  usCss.textContent = `.us-head{display:flex;align-items:center;gap:18px;flex-wrap:wrap;margin:6px 0 14px}.us-head>div{display:flex;flex-direction:column}.us-total{font-size:28px}
.us-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px;margin-bottom:10px}
.us-plat{border:1px solid var(--line,#2a313e);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:6px}
.us-top{display:flex;justify-content:space-between;align-items:baseline}.us-nums{display:flex;gap:18px}.us-nums div{display:flex;flex-direction:column}.us-nums span{font-size:12px;opacity:.7}.us-nums b{font-size:18px}
.us-bal{border-top:1px solid var(--line,#2a313e);padding-top:6px}.us-bar{height:6px;border-radius:3px;background:rgba(127,127,127,.25);margin-top:6px;overflow:hidden}.us-bar i{display:block;height:100%;background:#895290}
.us-scroll{max-height:420px;overflow:auto}.us-rates{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:8px;margin:8px 0}.us-rates label{display:flex;justify-content:space-between;gap:8px;align-items:center;font-size:13px}.us-rates input{width:90px}
#usage h4{margin:18px 0 8px}#usage .tl-table th,#usage .tl-table td{text-align:left}`;
  document.head.append(usCss);
  // Rank changes moves to Market (what changed this pull and why); the daily-pick history stays in Support as Ranking history
  const rcPage = addPage('rankchg', 'Rank changes', 'market', $('ranks'));
  for (const id of ['card-rk-head', 'card-rk-drivers', 'rk-angles']) { const e = $(id); if (e) rcPage.append(e); }

  // regroup and reorder the sub-tabs
  const ORDER = [
    ['tab-brief', 'market', 'Briefing'], ['tab-moves', 'market', 'Market moves'], ['tab-rankchg', 'market', 'Rank changes'], ['tab-symbols', 'market', 'Topics & events'],
    ['tab-market', 'market', 'Market data'],
    ['tab-sources', 'support', 'Data sources'], ['tab-usage', 'support', 'Tokens & credits'], ['tab-ranks', 'support', 'Ranking history'], ['tab-daily', 'support', 'Daily picks'],
    ['tab-runs', 'support', 'Daily steps'], ['tab-raw', 'support', 'Raw data'],
  ];
  const appsFirst = tabs.querySelector('.tl-tab[data-group="apps"]');
  for (const [id, g, label] of ORDER) {
    const t = $(id);
    if (!t) continue;
    t.dataset.group = g; t.textContent = label;
    if (g === 'market') tabs.insertBefore(t, appsFirst); else tabs.append(t);
  }
  // nudge the section bar so it re-reads the groups (it watches aria-selected)
  const cur = tabs.querySelector('.tl-tab[aria-selected="true"]'); if (cur) { cur.setAttribute('aria-selected', 'false'); cur.setAttribute('aria-selected', 'true'); }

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
  // the small grey explanations under each control go into its ⓘ card, so the panel reads clean
  root.querySelectorAll('#wb-algo label > small, #wb-algo h4 > small').forEach((sm) => {
    const host = sm.parentElement, extra = sm.textContent.trim();
    if (!extra) return;
    const card = host.querySelector(':scope > .lx-tip .lx-tip-card');
    if (card) { card.append(h('span', { class: 'lx-tip-x' }, extra)); card.parentElement.setAttribute('aria-label', card.textContent); }
    else tip(host, extra);
    sm.classList.add('lx-hide');
  });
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
  const ssBar = h('div', { class: 'lx-bar' }, ssCount, h('span', { class: 'lx-sp' }), ssBtns.card, ssBtns.idea, window.TLLength.make(), ssBtns.script);
  const ss2nd = h('div', { class: 'tl-card lx-ss' },
    h('div', { class: 'lx-head' }, h('h3', null, 'Second screen'), ssMeta,
      h('button', { type: 'button', class: 'lx-link', onclick: () => { const t = $('tab-stories'); if (t) t.click(); } }, 'All stories →')),
    ssBar, ssList);
  const fsGrid = h('div', { class: 'lx-fs-grid' });
  const fsNote = h('span', { class: 'tl-note' });
  const fs1st = h('div', { class: 'lx-fs' }, h('div', { class: 'lx-head' }, h('h3', null, 'First screen'), fsNote), fsGrid);
  // Output order: latest ranking first (First screen cards, then the full table), then Claude's Second screen, then one topic's breakdown
  const colhead = out.querySelector('.wb-colhead');
  // First screen = the algorithm's ranking (pick tiles + full table); Second screen = Claude's picks, with the top-10 cards under them
  const fsHead = h('div', { class: 'lx-head' }, h('h3', null, 'First screen'), fsNote);
  fs1st.replaceChildren(h('div', { class: 'lx-head' }, h('h3', { class: 'lx-sub' }, 'Top 10 at a glance'), h('span', { class: 'tl-note' }, 'Where each came from and why it ranks')), fsGrid);
  const seq = [colhead, fsHead, $('pick'), $('card-table'), PUBLIC ? null : ss2nd, fs1st,
    out.querySelector(':scope > .cx-row'), out.querySelector(':scope > .cx-box'), $('card-detail')].filter(Boolean);
  for (const e of seq) out.append(e);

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
      const r = await fetch(`/api/story/${s.id}/script`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ minutes: window.TLLength.get() }) });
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

  // ------------------------------------------------------------------ Market: a small "Ask Claude" on every block (teaching questions)
  const SUGGEST = {
    _: ['What does this block tell me?', 'How do I read these numbers?', 'Quiz me on this block'],
    "Today's read": ['Why are these the top picks today?', 'What links the top five?'],
    'News on today': ['Which headline matters most for price, and why?', 'How does news sentiment work here?'],
    'Sectors on Adanos': ['What is the buzz score?', 'Which sector change is unusual?'],
    'Market moves': ['What is a sigma move?', 'Why does volume vs normal matter?', 'Walk me through the top row'],
    'What changed': ['What does "today vs the day before" compare?', 'Why do ranks jump so much?'],
    'Biggest rank moves': ['What drove the biggest climber?', 'Attention vs price vs money: what is the difference?'],
    'Topics': ['What is a topic vs an event?', 'How does a topic get into the pull?'],
    'Events': ['How do I read a prediction-market price as a probability?', 'What is open interest?'],
    'Venue appendix': ['What is the difference between Kalshi and Polymarket?', 'What are perps?'],
    'Kalshi series': ['What is a Kalshi series?', 'Why do some series stay unmapped?'],
    'Biggest abnormal': ['How is the abnormal move measured?', 'Is a 3σ move rare?'],
    'Prices': ['What do the 24h and 5-day columns tell me together?', 'Where do these prices come from?'],
  };
  const PAGE = { brief: 'Briefing', moves: 'Market moves', rankchg: 'Rank changes', symbols: 'Topics & events', market: 'Market data' };
  function askBox(card, page) {
    if (card.querySelector(':scope > .lx-ask-btn')) return;
    const title = ((card.querySelector('h3') || {}).textContent || PAGE[page]).trim();
    const sug = (Object.entries(SUGGEST).find(([k]) => k !== '_' && title.startsWith(k)) || [0, []])[1].concat(SUGGEST._).slice(0, 4);
    const log = h('div', { class: 'lx-ask-log', 'aria-live': 'polite' });
    const ta = h('textarea', { class: 'lx-ask-in', rows: '2', placeholder: 'Ask about this block…', 'aria-label': 'Question about ' + title });
    const msgs = [];
    const send = async (q) => {
      q = (q || ta.value).trim(); if (!q) return;
      ta.value = ''; msgs.push({ role: 'user', content: q });
      log.append(h('p', { class: 'lx-ask-q' }, q));
      const wait = h('p', { class: 'lx-ask-a tl-note' }, 'Claude is thinking…'); log.append(wait);
      go.disabled = true;
      try {
        let text = card.innerText.replace(/^\s*Ask Claude\s*/, ''); const pt = panel.innerText; if (pt) text = text.replace(pt, ''); text = text.slice(0, 12000);
        const r = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ messages: msgs, web: false, section: { page: PAGE[page], block: title, text } }) });
        const j = await r.json(); if (j.error) throw new Error(j.error);
        msgs.push({ role: 'assistant', content: j.text }); wait.className = 'lx-ask-a'; wait.textContent = j.text;
      } catch (e) { msgs.pop(); wait.textContent = e.message; }
      go.disabled = false; log.scrollTop = 1e9;
    };
    const go = h('button', { type: 'button', class: 'btn primary', onclick: () => send() }, 'Ask');
    ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) send(); });
    const panel = h('div', { class: 'lx-ask', hidden: true },
      h('div', { class: 'lx-ask-head' }, h('b', null, 'Ask Claude about ' + title), h('span', { class: 'tl-note' }, 'Learn what this block means. Text answers only.')),
      h('div', { class: 'lx-ask-sug' }, sug.map((q) => h('button', { type: 'button', class: 'lx-ask-chip', onclick: () => send(q) }, q))),
      log, h('div', { class: 'lx-ask-row' }, ta, go));
    const btn = h('button', { type: 'button', class: 'lx-ask-btn', 'aria-expanded': 'false', title: 'Ask Claude about this block',
      onclick: () => { panel.hidden = !panel.hidden; btn.setAttribute('aria-expanded', panel.hidden ? 'false' : 'true'); if (!panel.hidden) ta.focus(); } },
      h('span', { class: 'lx-ask-dot', 'aria-hidden': 'true' }), 'Ask Claude');
    card.classList.add('lx-askable');
    card.prepend(btn); card.append(panel);
  }
  function addAsk() {
    for (const page of Object.keys(PAGE)) {
      const pg = $(page); if (!pg) continue;
      pg.querySelectorAll(':scope > .tl-card, :scope > div > .tl-card').forEach((c) => { if (!c.closest('.rk-angles') && c.querySelector('h3')) askBox(c, page); });
    }
  }
  addAsk(); setTimeout(addAsk, 3000);
  // ------------------------------------------------------------------ Featured videos: the standardized MP4s picked in the full version
  {
    const fv = addPage('featured', 'Featured videos', 'workbench');
    const grid = h('div', { class: 'fv-grid' });
    const note = h('p', { class: 'tl-note' }, PUBLIC ? 'Short MYCAST videos on topics from the log: the move, the data behind it and what to watch.'
      : 'These videos show in the public version, in this order. Choose videos… changes them.');
    const pick = h('div', { class: 'fv-pick', hidden: true });
    const card = h('div', { class: 'tl-card' }, h('div', { class: 'lx-head' }, h('h3', null, 'Featured videos'),
      PUBLIC ? null : h('button', { type: 'button', class: 'btn', onclick: () => { pick.hidden = !pick.hidden; if (!pick.hidden) drawPick(); } }, 'Choose videos…')),
      note, pick, grid);
    fv.append(card);
    let data = { items: [], ids: [], available: [] };
    const draw = () => {
      grid.replaceChildren(...(data.items.length ? data.items.map((it) => h('figure', { class: 'fv-item' },
        h('video', { controls: '', preload: 'none', playsinline: '', src: it.url, poster: it.poster || undefined }),
        h('figcaption', null, h('b', null, it.title), h('span', { class: 'tl-note' }, [it.topic, it.date].filter(Boolean).join(' · ')))))
        : [h('p', { class: 'tl-note' }, 'No featured videos yet.')]));
    };
    const drawPick = () => {
      const chosen = [...data.ids];
      const list = h('div', { class: 'fv-list' });
      const row = (v) => {
        const cb = h('input', { type: 'checkbox' }); cb.checked = chosen.includes(v.id);
        cb.addEventListener('change', () => { const i = chosen.indexOf(v.id); if (cb.checked && i < 0) chosen.push(v.id); if (!cb.checked && i >= 0) chosen.splice(i, 1); });
        return h('label', { class: 'fv-row' }, cb, h('span', null, v.title), h('span', { class: 'tl-note' }, v.date));
      };
      list.append(...data.available.map(row));
      const msg = h('span', { class: 'tl-note' });
      const save = h('button', { type: 'button', class: 'btn primary', onclick: async () => {
        msg.textContent = 'Saving…';
        try {
          const r = await fetch('/api/showcase', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: chosen }) });
          const j = await r.json(); if (j.error) throw new Error(j.error);
          data = j; draw(); pick.hidden = true;
        } catch (e) { msg.textContent = e.message; }
      } }, 'Save');
      pick.replaceChildren(h('p', { class: 'tl-note' }, 'Tick the finished MP4s to feature (ticked order = shown order).'), list,
        h('div', { class: 'fv-actions' }, save, h('button', { type: 'button', class: 'btn', onclick: () => { pick.hidden = true; } }, 'Cancel'), msg));
    };
    fetch('/api/showcase').then((r) => r.json()).then((j) => { if (!j.error) { data = j; draw(); } }).catch(() => {});
  }
  // ------------------------------------------------------------------ full version: one click to see the public version, and back
  fetch('/api/status').then((r) => r.json()).then((st) => {
    if (!st.server) return;
    const prev = document.documentElement.dataset.preview === '1';
    if (!prev && PUBLIC) return;  // the real public password: no switch
    const sw = h('div', { class: 'lx-view' + (prev ? ' on' : '') },
      prev ? h('p', { class: 'lx-view-t' }, 'Viewing the public version') : null,
      h('a', { class: 'lx-view-btn', href: prev ? '/?view=full' : '/?view=public' }, prev ? '← Back to full version' : 'View as public'));
    const put = () => { const nav = document.querySelector('.lx-side .lx-nav'); if (nav) { nav.after(sw); return true; } return false; };
    if (!put()) { let n = 0; const t = setInterval(() => { if (put() || ++n > 40) { clearInterval(t); if (!sw.isConnected) document.body.append(sw); } }, 100); }
  }).catch(() => {});
  // ------------------------------------------------------------------ public (user) version: drop everything that makes content or costs money
  if (PUBLIC) {
    document.querySelectorAll('.tl-tab[data-group="apps"], .tl-group[data-group="apps"]').forEach((e) => e.remove());
    for (const id of ['tab-usage', 'tab-runs', 'tab-raw', 'tab-card', 'tab-epkeys']) { const t = $(id); if (t) t.remove(); }
    const fvTab = $('tab-featured'); if (fvTab) { fvTab.parentNode.prepend(fvTab); if (!location.hash || location.hash === '#featured') fvTab.click(); }
    const first = tabs.querySelector('.tl-tab[data-group="workbench"], .tl-tab'); if (first && !tabs.querySelector('.tl-tab[aria-selected="true"]')) first.click();
  }
})();
