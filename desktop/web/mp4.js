// Chart picker (shared): which TradingView chart types this video may use. The last choice is remembered as the default.
// Viewing page (shared): open, copy the share link, download the page as HTML.
window.TLWatch = {
  row(key) {
    const d = document.createElement('div'); d.className = 'mp4-row cp-watch';
    const msg = document.createElement('span'); msg.className = 'tl-note';
    const btn = (t, cls, fn) => { const b = document.createElement('button'); b.type = 'button'; b.className = cls; b.textContent = t; b.addEventListener('click', fn); return b; };
    const link = async () => { const r = await (await fetch('/api/watch/link?key=' + encodeURIComponent(key), { cache: 'no-store' })).json(); if (r.error) throw new Error(r.error); return r.url; };
    const b = document.createElement('b'); b.textContent = 'Viewing page';
    d.append(b,
      btn('Open page', 'btn primary', async () => { try { window.open(await link(), '_blank', 'noopener'); } catch (e) { msg.textContent = e.message; } }),
      btn('Copy link', 'btn', async () => { try { const u = await link(); await navigator.clipboard.writeText(u); msg.textContent = 'Link copied. Anyone with it can watch; no password needed.'; } catch (e) { msg.textContent = e.message; } }),
      Object.assign(document.createElement('a'), { className: 'btn', href: '/api/watch/html?key=' + encodeURIComponent(key), textContent: 'Download HTML' }), msg);
    return d;
  },
};
window.TLChartPick = (function () {
  const KINDS = [['price', 'Price', 'One instrument: candles, line, area or baseline'], ['indicators', 'Indicators', 'MA, Bollinger, RSI or MACD on the price chart'],
    ['compare', 'Compare', 'Several tickers, each from 0%'], ['probability', 'Kalshi probability', 'A prediction market\'s YES price over time'],
    ['yieldcurve', 'Yield curve', 'U.S. Treasury yields by maturity']];
  const KEY = 'tl.mp4charts';
  const saved = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); if (Array.isArray(v)) return v; } catch (e) { /* none */ } return ['price']; };
  const save = (v) => { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { /* ignore */ } };
  const label = (v) => v.length ? KINDS.filter(([k]) => v.includes(k)).map(([, l]) => l).join(' · ') : 'no data charts';
  function make() {
    const box = document.createElement('div'); box.className = 'cp-box'; box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Charts in this video');
    const cur = saved();
    for (const [k, l, t] of KINDS) {
      const lab = document.createElement('label'); lab.className = 'cp-chip'; lab.title = t;
      const c = document.createElement('input'); c.type = 'checkbox'; c.value = k; c.checked = cur.includes(k);
      c.addEventListener('change', () => { if (k === 'indicators' && c.checked) { const p = box.querySelector('input[value="price"]'); p.checked = true; } if (k === 'price' && !c.checked) box.querySelector('input[value="indicators"]').checked = false; save(value()); });
      lab.append(c, ' ' + l); box.append(lab);
    }
    const value = () => [...box.querySelectorAll('input:checked')].map((c) => c.value);
    box.value = value;
    return box;
  }
  return { make, saved, label, KINDS };
})();
// Video (Apps): one New video form with two sources, one Videos list.
// From an episode (its MP3 + approved script -> chart scenes) uses /api/mp4/ and Topic Log Data/episodes;
// from an HTML page or PDF (upload -> review the script -> make the video) uses the MP4 Maker in maker.js (/api/mkr/) and Topic Log Data/videos.
(function () {
  const root = document.getElementById('dash-root');
  const tabs = root && root.querySelector('.tl-tabs');
  if (!tabs) return;
  const h = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  };
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter((c) => c != null && c !== false));
  const api = async (path, body) => {
    const r = await fetch('/api/mp4/' + path, body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  };
  const STEPS = [['align', 'Word timings'], ['plan', 'Scene plan'], ['data', 'Prices & checks'], ['charts', 'Scene images'],
                 ['upload', 'Upload'], ['timeline', 'Timeline'], ['render', 'Render']];
  const STATUS = { queued: 'Queued', running: 'Working…', review: 'Ready to review', rendering: 'Rendering…', done: 'Done', error: 'Stopped', new: 'New', capturing: 'Capturing…', writing: 'Writing…' };
  const when = (iso) => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '';
  const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

  // ---------------------------------------------------------------- tab + page
  const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-mp4', 'data-ep': 'mp4', 'data-group': 'apps', 'aria-selected': 'false' }, 'Video');
  tabs.append(tab);
  const page = h('section', { class: 'tl-page', id: 'mp4', role: 'tabpanel', 'aria-labelledby': 'tab-mp4', hidden: true });
  [...root.querySelectorAll('.tl-page')].pop().after(page);
  let timer = null, cur = null, data = null;
  function show() {
    root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
    tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#mp4'); } catch (e) { /* ignore */ }
    refresh();
  }
  tab.addEventListener('click', show);
  tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== tab) { page.hidden = true; tab.setAttribute('aria-selected', 'false'); } });

  // ---------------------------------------------------------------- new video (one form, two sources)
  const SOURCES = { page: 'HTML page or PDF', episode: 'From an episode' };
  const srcSel = { value: 'page' };
  const seg = h('div', { class: 'seg', role: 'tablist', 'aria-label': 'Source' });
  for (const [k, label] of Object.entries(SOURCES)) seg.append(h('button', { type: 'button', 'data-k': k, 'aria-pressed': 'false', onclick: () => { srcSel.value = k; srcChanged(); } }, label));
  const epSel = h('select', { 'aria-label': 'Episode with audio' });
  const pageIn = h('input', { type: 'file', accept: '.html,.htm,.pdf', 'aria-label': 'HTML page or PDF' });
  const titleIn = h('input', { class: 'ep-input', placeholder: 'Title (optional)', 'aria-label': 'Title' });
  const minIn = h('input', { type: 'number', value: '3', min: '0.5', max: '10', step: '0.5', style: 'width:5rem', 'aria-label': 'Minutes' });
  const webIn = h('input', { type: 'checkbox', checked: true });
  const notesIn = h('input', { class: 'ep-input', placeholder: 'Angle (optional), e.g. "focus on AI stocks and the Fed"', 'aria-label': 'Angle for Claude' });
  const chartPick = window.TLChartPick.make();
  const ownIn = h('textarea', { rows: '4', class: 'mkr-ta', placeholder: 'Optional: paste your own narration; Claude only splits it across the pages.' });
  const msg = h('span', { class: 'tl-note' });
  const keysLine = h('p', { class: 'tl-note' });
  const read = (f, how) => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = bad; r[how](f); });
  const b64 = async (f) => ({ name: f.name, b64: String(await read(f, 'readAsDataURL')).split(',')[1] });
  const rows = {
    episode: h('div', null, h('div', { class: 'mp4-row' }, h('b', null, 'Episode'), epSel),
      h('div', { class: 'mp4-row' }, h('b', null, 'Charts'), chartPick, h('span', { class: 'tl-note' }, 'Only the ticked chart types are used. If one can\'t be made (no data), the review says so.'))),
    page: h('div', null,
      h('div', { class: 'mp4-row' }, h('b', null, 'File'), h('label', { class: 'drop' }, pageIn)),
      h('div', { class: 'mp4-row' }, h('b', null, 'Length'), h('label', null, minIn, ' minutes'), h('label', null, webIn, ' Claude may search the web for today\'s context')),
      h('div', { class: 'mp4-row' }, h('b', null, 'Angle'), notesIn),
      h('details', { class: 'mkr-own' }, h('summary', null, 'Use my own script instead'), ownIn)),
  };
  const HELP = {
    episode: 'Use when the MP3 already exists in Audio: its voice over chart scenes.',
    page: 'Use for a page or PDF with no audio yet: Claude writes the narration, the pictures are screenshots.',
  };
  const FLOW = {
    page: ['Upload the page', 'Review the script', 'Make the video'],
    episode: ['Pick the episode', 'Review the scenes', 'Render'],
  };
  const flow = h('ol', { class: 'stepper' });
  const help = h('p', { class: 'tl-note' });
  function srcChanged() {
    seg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === srcSel.value ? 'true' : 'false'));
    for (const [k, el] of Object.entries(rows)) el.hidden = k !== srcSel.value;
    go.textContent = srcSel.value === 'page' ? 'Start · write the script' : 'Start · plan the scenes';
    help.textContent = HELP[srcSel.value];
    put(flow, FLOW[srcSel.value].map((t, i) => h('li', { class: i === 0 ? 'now' : '' }, h('span', { class: 'n' }, String(i + 1)), t)));
  }
  const go = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
    msg.textContent = 'Starting…'; go.disabled = true;
    try {
      const src = srcSel.value;
      if (src === 'episode') {
        if (!epSel.value) throw new Error('No episode with audio yet.');
        cur = 'c:' + (await api('start', { episode: epSel.value, charts: chartPick.value() })).job;
      } else {
        const f = pageIn.files[0];
        if (!f) throw new Error('Choose an HTML page or a PDF.');
        cur = 'n:' + (await window.TLMaker.start({ main: await b64(f), title: titleIn.value, minutes: +minIn.value || 3, notes: notesIn.value, web: webIn.checked, script: ownIn.value })).id;
      }
      msg.textContent = '';
      await refresh();
    } catch (e) { msg.textContent = e.message; }
    go.disabled = false;
  } }, 'Start · write the script');
  const newCard = h('div', { class: 'tl-card' },
    h('div', { class: 'card-head' }, h('h3', null, 'New video'), seg),
    flow, help, rows.page, rows.episode,
    h('div', { class: 'mp4-row' }, h('b', null, 'Title'), titleIn),
    h('div', { class: 'mp4-row' }, go, msg),
    h('details', { class: 'keys-note' }, h('summary', null, 'Keys and folders'), keysLine));
  srcChanged();
  const list = h('div', { class: 'mp4-list' });
  const detail = h('div', { class: 'mp4-detail' });
  page.append(newCard, h('div', { class: 'mp4-grid' }, h('div', { class: 'tl-card' }, h('h3', null, 'Videos'), list), detail));

  // ---------------------------------------------------------------- data
  let narrated = [];
  const KIND = { html: 'Page', pdf: 'PDF', mp3: 'MP3 + page' };  // mp3 = older videos made before that source was removed
  async function refresh() {
    try { data = await api('jobs'); } catch (e) { put(list, h('p', { class: 'tl-note' }, e.message)); return; }
    try { narrated = window.TLMaker ? (await window.TLMaker.list()) : []; } catch (e) { narrated = []; }
    const k = data.keys;
    put(keysLine, `Keys: Anthropic ${k.anthropic ? '✓' : '✗'} · ElevenLabs ${k.elevenlabs ? '✓' : '✗'} · Shotstack ${k.shotstack ? '✓ (' + (k.shotstack_env === 'v1' ? 'production' : 'stage, watermarked') + ')' : '✗'} · prices from ${k.prices}. Set keys with Episode keys… and Data keys… in the app bar. Videos are saved in Topic Log Data/episodes (charts) and Topic Log Data/videos (pages).`);
    const keep = epSel.value;
    put(epSel, data.episodes.length ? data.episodes.map((e) => h('option', { value: e.id }, `${e.date || ''} · ${e.topic || e.title || e.id}`)) : h('option', { value: '' }, 'No episode with audio yet'));
    if (keep) epSel.value = keep;
    const busyC = (j) => (data.busy || []).includes(j.folder);
    const all = [...data.jobs.map((j) => ({ key: 'c:' + j.folder, sort: j.created || j.folder, at: j.created, title: j.title || j.folder,
        sub: `From an episode · ${STATUS[j.status] || j.status}`, busy: busyC(j), del: () => api('delete', { job: j.folder }) })),
      ...narrated.map((j) => ({ key: 'n:' + j.id, sort: j.created || j.id, at: j.created, title: j.title || j.id,
        sub: `${KIND[j.mode] || j.mode} · ${j.busy ? 'Working…' : (STATUS[j.status] || j.status)}`, busy: j.busy, del: () => fetch(`/api/mkr/job/${encodeURIComponent(j.id)}/delete`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json()).then((r) => { if (r.error) throw new Error(r.error); }) }))]
      .sort((a, b) => (a.sort < b.sort ? 1 : -1));
    if (!cur || !all.some((x) => x.key === cur)) cur = all.length ? all[0].key : null;
    const bucket = (at) => { const d = at ? new Date(at) : null; if (!d || isNaN(d)) return 'Older'; const n = Math.round((new Date().setHours(12, 0, 0, 0) - new Date(d).setHours(12, 0, 0, 0)) / 864e5); return n <= 0 ? 'Today' : n === 1 ? 'Yesterday' : n < 7 ? 'This week' : 'Older'; };
    let lastB = null;
    put(list, all.length ? all.map((x) => [(() => { const b = bucket(x.at); if (b === lastB) return null; lastB = b; return h('h4', { class: 'flow-bucket' }, b); })(), h('div', { class: 'mp4-item' + (x.key === cur ? ' on' : ''), role: 'button', tabindex: '0',
        onclick: () => { cur = x.key; refresh(); }, onkeydown: (e) => { if (e.key === 'Enter') { cur = x.key; refresh(); } } },
      h('b', null, x.title), h('span', { class: 'mp4-when' }, when(x.at)), h('span', null, x.sub),
      x.busy ? null : h('button', { type: 'button', class: 'mp4-del', title: 'Delete this video', 'aria-label': 'Delete ' + x.title, onclick: async (e) => {
        e.stopPropagation();
        if (!confirm(`Delete "${x.title}" and its folder? This cannot be undone.`)) return;
        try { await x.del(); if (cur === x.key) cur = null; if (window.TLMaker) window.TLMaker.stop(); refresh(); } catch (err) { alert(err.message); }
      } }, '×'))]).flat() : h('p', { class: 'tl-note' }, 'No videos yet.'));
    draw();
    clearTimeout(timer);
    if (!page.hidden && data.jobs.some((j) => ['queued', 'running', 'rendering'].includes(j.status))) timer = setTimeout(refresh, 3000);
  }

  function draw() {
    if (cur && cur.startsWith('n:')) { if (window.TLMaker) window.TLMaker.draw(detail, cur.slice(2), refresh); return; }
    if (window.TLMaker) window.TLMaker.stop();
    const j = data && cur && data.jobs.find((x) => 'c:' + x.folder === cur);
    if (!j) { put(detail); return; }
    const file = (p) => `/api/mp4/file/${encodeURIComponent(j.folder)}/${p}`;
    const steps = h('ol', { class: 'mp4-steps' }, STEPS.map(([k, label]) => {
      const s = (j.steps || {})[k] || {};
      return h('li', { class: 'st-' + (s.status || 'todo') }, h('b', null, label), s.msg ? h('span', null, ' · ' + s.msg) : null);
    }));
    const at = j.status === 'done' ? 3 : ['rendering'].includes(j.status) || (j.status === 'error' && (j.steps || {}).upload) ? 2 : j.status === 'review' || j.scenes ? 1 : 0;
    const kids = [window.TLStepper(FLOW.episode, at, j.status === 'done'), h('h3', null, j.title || j.folder), h('p', { class: 'tl-note' }, `${STATUS[j.status] || j.status} · ${when(j.created)}`), steps];
    if (j.status === 'error') {
      kids.push(h('p', { class: 'mp4-err' }, j.error || 'Stopped.'),
        h('button', { class: 'btn', type: 'button', onclick: async () => { await api(j.steps && j.steps.upload ? 'render' : 'retry', { job: j.folder }); refresh(); } }, 'Retry'));
    }
    if (Array.isArray(j.charts)) kids.push(h('p', { class: 'tl-note' }, 'Charts chosen: ' + window.TLChartPick.label(j.charts)));
    if ((j.notices || []).length) kids.push(h('div', { class: 'mp4-checks cp-notes' }, h('b', null, 'Charts: what could not be made'), h('ul', null, j.notices.map((n) => h('li', null, n)))));
    if (j.status === 'review' || j.status === 'done' || (j.status === 'error' && j.scenes)) {
      if ((j.checks || []).length) kids.push(h('div', { class: 'mp4-checks' }, h('b', null, 'Check before rendering'), h('ul', null, j.checks.map((c) => h('li', { class: c.level }, c.msg)))));
      kids.push(h('div', { class: 'mp4-scenes' }, (j.scenes || []).map((s) => h('figure', null,
        h('a', { href: file(s.image), target: '_blank' }, h('img', { src: file(s.image) + '?t=' + encodeURIComponent(j.updated || ''), alt: `Scene ${s.n}`, loading: 'lazy' })),
        h('figcaption', null, h('b', null, `${s.n} · ${mmss(s.start)}–${mmss(s.end)}`), ` ${s.type} · starts at "${s.anchor || 'the beginning'}"`)))));
    }
    if (j.status === 'review') {
      const note = h('input', { class: 'ep-input', placeholder: 'Change something: e.g. "use a price chart for scene 4, shorter title on scene 2"', 'aria-label': 'Changes to the plan' });
      const env = data.keys.shotstack_env === 'v1' ? 'production (uses credits)' : 'stage (free, watermarked)';
      kids.push(h('div', { class: 'mp4-row' }, note, h('button', { class: 'btn', type: 'button', onclick: async () => { if (!note.value.trim()) return; await api('revise', { job: j.folder, note: note.value }); refresh(); } }, 'Redo plan')),
        h('div', { class: 'mp4-row' }, h('button', { class: 'btn primary', type: 'button', disabled: !data.keys.shotstack, onclick: async () => {
          try { await api('render', { job: j.folder }); refresh(); } catch (e) { alert(e.message); }
        } }, `Render on Shotstack · ${env}`)));
    }
    if (j.status === 'done' && j.video) {
      kids.push(h('video', { src: file(j.video), controls: true, class: 'mp4-video', preload: 'metadata' }),
        h('div', { class: 'mp4-row' }, h('a', { class: 'btn primary', href: file(j.video), download: j.video }, 'Download MP4'),
          h('button', { class: 'btn local-only', type: 'button', onclick: () => api('open', { job: j.folder, what: 'video' }) }, 'Show MP4 in folder')));
    }
    kids.push(h('div', { class: 'mp4-row' }, h('button', { class: 'btn local-only', type: 'button', onclick: () => api('open', { job: j.folder, what: 'folder' }) }, 'Open folder'),
      j.status === 'done' && j.video ? h('button', { class: 'btn', type: 'button', onclick: () => window.TLPub && window.TLPub.open('c:' + j.folder) }, 'Supercast title →') : null));
    if (j.status === 'done' && j.video) kids.push(window.TLWatch.row('c:' + j.folder));
    put(detail, h('div', { class: 'tl-card' }, kids));
  }
  window.TLVideo = { select: (key) => { cur = key; refresh(); } };
  if (location.hash === '#mp4') show();
})();
