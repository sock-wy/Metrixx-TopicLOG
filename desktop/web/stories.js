// Listening to Market › Stories and Studio.
//   Stories: Claude's rerank of the whole pull (5–8 story cards), the editor's ideas, and the original ticker ranking (kept on its own).
//   Studio:  one story at a time: the card, the script (the Script editor, borrowed), outputs MP3 · MP4 · PDF, and Ask Claude (text only).
// Server: /api/story/* and /api/chat (desktop/stories.py). Loaded before apps.js, which puts both pages into the shell.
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
    for (const c of kids.flat(Infinity)) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  };
  const put = (el, ...kids) => el.replaceChildren(...kids.flat(Infinity).filter((c) => c != null && c !== false));
  const api = async (path, body) => {
    const r = await fetch('/api/story/' + path, body === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (j && j.error) throw new Error(j.error); return j;
  };
  const post = async (url, body) => { const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }); const j = await r.json(); if (j && j.error) throw new Error(j.error); return j; };
  const day = (s) => { if (!s) return ''; const x = new Date(String(s).length <= 10 ? s + 'T12:00:00' : s); return isNaN(x) ? '' : x.toLocaleDateString('en-CA'); };
  const bucket = (d) => { if (!d) return 'Older'; const n = Math.round((new Date(new Date().toLocaleDateString('en-CA') + 'T12:00:00') - new Date(d + 'T12:00:00')) / 864e5); return n <= 0 ? 'Today' : n === 1 ? 'Yesterday' : n < 7 ? 'This week' : 'Older'; };
  const STATUS = { new: ['New', 'muted'], scripted: ['Script drafted', 'warn'], approved: ['Script approved', 'warn'], audio: ['MP3 ready', 'ok'], video: ['MP4 ready', 'ok'], published: ['On Supercast', 'plum'], dismissed: ['Dismissed', 'muted'] };
  const FMT = { MP4: 'ok', MP3: 'plum', PDF: 'warn' };

  function addPage(id, label, before) {
    const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-' + id, 'data-ep': id, 'data-group': 'apps', 'aria-selected': 'false' }, label);
    if (before) tabs.insertBefore(tab, before); else tabs.append(tab);
    const page = h('section', { class: 'tl-page', id, role: 'tabpanel', 'aria-labelledby': 'tab-' + id, hidden: true });
    [...root.querySelectorAll('.tl-page')].pop().after(page);
    const P = { tab, page, onShow: null };
    tab.addEventListener('click', () => {
      root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
      tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
      try { history.replaceState(null, '', '#' + id); } catch (e) { /* ignore */ }
      if (P.onShow) P.onShow();
    });
    tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== tab) { page.hidden = true; tab.setAttribute('aria-selected', 'false'); } });
    return P;
  }

  // ================================================================== Stories
  const firstApp = tabs.querySelector('.tl-tab[data-group="apps"]');
  const SP = addPage('stories', 'Stories', firstApp);
  let D = null, timer = null, view = 'stories';
  const sel = { asset_classes: new Set(), types: new Set() };
  try { const s = JSON.parse(localStorage.getItem('tl-story-filters') || '{}'); (s.a || []).forEach((x) => sel.asset_classes.add(x)); (s.t || []).forEach((x) => sel.types.add(x)); } catch (e) { /* ignore */ }
  const keepSel = () => { try { localStorage.setItem('tl-story-filters', JSON.stringify({ a: [...sel.asset_classes], t: [...sel.types] })); } catch (e) { /* ignore */ } };

  const presetSel = h('select', { 'aria-label': 'Preset', onchange: () => { const p = (D.presets || {})[presetSel.value]; if (!p) return; sel.asset_classes = new Set(p.asset_classes); sel.types = new Set(p.types); keepSel(); draw(); } });
  const chipsA = h('div', { class: 'st-chips', role: 'group', 'aria-label': 'Asset classes' });
  const chipsT = h('div', { class: 'st-chips', role: 'group', 'aria-label': 'Story types' });
  const runMsg = h('span', { class: 'tl-note' });
  const autoSel = h('select', { 'aria-label': 'Automatic rerank', onchange: async () => { try { await api('auto', { mode: autoSel.value }); } catch (e) { runMsg.textContent = e.message; } } },
    h('option', { value: 'record' }, 'Auto: after the 17:00 pull'), h('option', { value: 'all' }, 'Auto: after every pull'), h('option', { value: 'off' }, 'Auto: off'));
  const rerankBtn = h('button', { type: 'button', class: 'btn primary', onclick: async () => {
    rerankBtn.disabled = true; runMsg.textContent = 'Claude is reading the whole pull…';
    try { await api('rerank', { asset_classes: [...sel.asset_classes], types: [...sel.types] }); load(); } catch (e) { runMsg.textContent = e.message; rerankBtn.disabled = false; }
  } }, 'Rerank now');
  const seg = h('div', { class: 'seg', role: 'tablist', 'aria-label': 'View' });
  for (const [k, l] of [['stories', 'Stories'], ['ideas', 'Ideas']]) seg.append(h('button', { type: 'button', 'data-k': k, onclick: () => { view = k; draw(); } }, l));
  const body = h('div', { class: 'st-body' });
  // ideas form
  const ideaText = h('textarea', { class: 'mkr-ta', rows: '3', placeholder: 'An idea, e.g. "gold and bitcoin have traded together this week" or "why are airlines up on a quiet news day?"', 'aria-label': 'Your idea' });
  let ideaRef = null;
  const ideaMsg = h('span', { class: 'tl-note' });
  const ideaBtn = h('button', { type: 'button', class: 'btn primary', onclick: async () => {
    ideaBtn.disabled = true; ideaMsg.textContent = 'Claude is checking the idea against the data…';
    try { await api('idea', { text: ideaText.value, ref: ideaRef }); ideaText.value = ''; ideaRef = null; load(); } catch (e) { ideaMsg.textContent = e.message; }
    ideaBtn.disabled = false;
  } }, 'Build a story');

  SP.page.append(h('div', { class: 'tl-card st-tools' },
    h('div', { class: 'card-head' }, h('h3', null, 'What to make'), seg),
    h('div', { class: 'st-row' }, h('b', null, 'Preset'), presetSel,
      h('button', { type: 'button', class: 'btn', onclick: async () => { const n = prompt('Save these filters as a preset. Name:'); if (!n) return; try { const r = await api('preset', { name: n, asset_classes: [...sel.asset_classes], types: [...sel.types] }); D.presets = r.presets; draw(); presetSel.value = n; } catch (e) { runMsg.textContent = e.message; } } }, 'Save as preset'),
      h('span', { class: 'st-spacer' }), autoSel, rerankBtn),
    h('div', { class: 'st-row' }, h('b', null, 'Assets'), chipsA),
    h('div', { class: 'st-row' }, h('b', null, 'Types'), chipsT),
    h('p', { class: 'tl-note' }, runMsg)), body);

  const studio = (id) => { if (window.TLStudio) window.TLStudio.open(id); };
  function card(s) {
    const [sl, st] = STATUS[s.status] || [s.status, 'muted'];
    return h('article', { class: 'tl-card st-card' + (s.status === 'dismissed' ? ' st-dim' : '') },
      h('div', { class: 'st-top' },
        s.rank && s.source === 'rerank' ? h('span', { class: 'st-rank' }, '#' + s.rank) : h('span', { class: 'pill plum' }, 'Idea'),
        h('b', { class: 'st-label' }, s.label),
        h('span', { class: 'pill muted' }, s.type), ...(s.asset_classes || []).map((a) => h('span', { class: 'pill ghost' }, a)),
        h('span', { class: 'st-spacer' }),
        h('span', { class: 'pill ' + (FMT[s.format] || 'muted'), title: s.format_why || '' }, '→ ' + s.format),
        h('span', { class: 'st-score', title: 'Editor score' }, String(s.score ?? '')),
        h('span', { class: 'pill ' + st }, sl)),
      h('p', { class: 'st-head' }, s.headline),
      s.supported === false ? h('p', { class: 'st-warn' }, 'The data does not support this idea well: ' + ((s.gaps || []).join(' · ') || 'see the card')) : null,
      h('ul', { class: 'st-an' }, (s.analysis || []).map((a) => h('li', null, a))),
      h('details', { class: 'st-ev' }, h('summary', null, `Evidence (${(s.evidence || []).length})` + (s.keywords && s.keywords.length ? ' · ' + s.keywords.join(', ') : '')),
        h('ul', null, (s.evidence || []).map((e) => h('li', null, e.fact, h('span', { class: 'tl-note' }, ` (${e.from})`)))),
        s.idea ? h('p', { class: 'tl-note' }, 'Your idea: ' + s.idea) : null),
      h('div', { class: 'st-act' },
        h('button', { type: 'button', class: 'btn primary', onclick: () => studio(s.id) }, s.episode_id ? 'Open in Studio' : 'Write script in Studio'),
        h('button', { type: 'button', class: 'btn', onclick: () => window.TLCard && s.tickers && s.tickers[0] && window.TLCard.open(s.tickers[0]) }, 'Topic card'),
        s.status === 'dismissed' ? h('button', { type: 'button', class: 'btn', onclick: () => setStatus(s, 'new') }, 'Restore')
          : s.status === 'new' ? h('button', { type: 'button', class: 'btn', onclick: () => setStatus(s, 'dismissed') }, 'Dismiss') : null));
  }
  async function setStatus(s, status) { try { await api(s.id + '/status', { status }); load(); } catch (e) { runMsg.textContent = e.message; } }
  const fits = (s) => (!sel.asset_classes.size || (s.asset_classes || []).some((a) => sel.asset_classes.has(a))) && (!sel.types.size || sel.types.has(s.type));

  let tickerTop = null;
  async function drawTickers() {
    if (!tickerTop) { try { tickerTop = (await (await fetch('/api/ep/list', { cache: 'no-store' })).json()).candidates; } catch (e) { tickerTop = { top: [] }; } }
    const top = tickerTop.top || [];
    put(body, h('div', { class: 'tl-card' }, h('div', { class: 'card-head' }, h('h3', null, 'Ticker ranking'), h('span', { class: 'tl-note' }, 'The original Topic Log ranking, one ticker per row. Write a script for one ticker the classic way.')),
      top.length ? h('table', { class: 'tl-table' }, h('thead', null, h('tr', null, h('th', null, '#'), h('th', { class: 'l' }, 'Topic'), h('th', { class: 'l' }, 'Catalyst'), h('th', null, ''))),
        h('tbody', null, top.map((t) => h('tr', null, h('td', null, '#' + t.rank), h('td', { class: 'l' }, h('b', null, t.topic), ' ', h('span', { class: 'tl-note' }, t.name || '')),
          h('td', { class: 'l' }, t.catalyst || ''),
          h('td', { class: 'flow-act' }, h('button', { type: 'button', class: 'btn', onclick: () => window.TLCard && window.TLCard.open(t.topic) }, 'Topic card'),
            h('button', { type: 'button', class: 'btn', onclick: () => { ideaText.value = `${t.topic}: `; ideaRef = { topic: t.topic, rank: t.rank }; view = 'ideas'; draw(); ideaText.focus(); } }, '+ Idea'),
            h('button', { type: 'button', class: 'btn primary', onclick: () => window.TLEpisode && window.TLEpisode.draft(t.topic, 'market') }, 'Write script'))))))
        : h('p', { class: 'tl-note' }, 'No pull yet.')));
  }

  function draw() {
    if (!D) return;
    seg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === view ? 'true' : 'false'));
    const keepP = presetSel.value;
    put(presetSel, h('option', { value: '' }, 'Choose a preset…'), Object.keys(D.presets || {}).map((n) => h('option', { value: n }, n)));
    if (keepP && (D.presets || {})[keepP]) presetSel.value = keepP;
    autoSel.value = D.auto || 'record';
    const chip = (set, v) => h('button', { type: 'button', class: 'st-chip', 'aria-pressed': set.has(v) ? 'true' : 'false', onclick: () => { set.has(v) ? set.delete(v) : set.add(v); keepSel(); draw(); } }, v);
    put(chipsA, D.asset_classes.map((a) => chip(sel.asset_classes, a)), h('span', { class: 'tl-note' }, sel.asset_classes.size ? '' : 'all'));
    put(chipsT, D.types.map((t) => chip(sel.types, t)), h('span', { class: 'tl-note' }, sel.types.size ? '' : 'all'));
    const busy = Object.values(D.busy || {});
    const lastR = [...(D.runs || [])].reverse().find((r) => r.kind === 'rerank');
    rerankBtn.disabled = busy.includes('rerank') || !D.has_key;
    runMsg.textContent = !D.has_key ? 'Add the Anthropic key with Episode keys… in the app bar to use Stories.'
      : busy.includes('rerank') ? 'Claude is reading the whole pull… (about a minute)'
      : lastR ? (lastR.status === 'error' ? 'Last rerank stopped: ' + lastR.error : `Last rerank ${new Date(lastR.at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })} (${lastR.trigger}) · pull ${lastR.pull || ''}`) : 'No rerank yet. Rerank now, or wait for the 17:00 pull.';
    if (view === 'tickers') view = 'stories';
    if (view === 'ideas') {
      const ideas = D.stories.filter((s) => s.source === 'idea');
      const pend = (D.runs || []).filter((r) => r.kind === 'idea' && r.status === 'running');
      const err = [...(D.runs || [])].reverse().find((r) => r.kind === 'idea' && r.status === 'error');
      put(body, h('div', { class: 'tl-card' }, h('div', { class: 'card-head' }, h('h3', null, 'Your ideas'), h('span', { class: 'tl-note' }, 'Claude checks the idea against this pull and turns it into a story card. It says so when the data does not back it.')),
        ideaText, h('div', { class: 'st-row' }, ideaBtn, ideaMsg),
        pend.map((r) => h('p', { class: 'tl-note' }, 'Building: ' + r.idea)), err ? h('p', { class: 'st-warn' }, 'Last idea stopped: ' + err.error) : null),
        ideas.length ? ideas.map(card) : h('p', { class: 'tl-note' }, 'No ideas yet. Use the box above, or "+ Idea" in Changes › Moves.'));
      return;
    }
    const list = D.stories.filter((s) => s.status !== 'dismissed' && fits(s));
    const hidden = D.stories.filter((s) => s.status !== 'dismissed' && !fits(s)).length;
    const groups = {};
    list.forEach((s) => (groups[bucket(day(s.day || s.created))] ||= []).push(s));
    put(body, list.length ? ['Today', 'Yesterday', 'This week', 'Older'].filter((b) => groups[b]).map((b) => [h('h4', { class: 'flow-bucket' }, b),
      groups[b].sort((x, y) => (y.day || '').localeCompare(x.day || '') || (x.source === y.source ? (x.rank || 99) - (y.rank || 99) : x.source === 'rerank' ? -1 : 1)).map(card)])
      : h('p', { class: 'tl-note' }, D.stories.length ? 'No story fits these filters.' : 'No stories yet. Press Rerank now.'),
      hidden ? h('p', { class: 'tl-note' }, `${hidden} more outside the filters.`) : null);
  }

  async function load() {
    try { D = await api('list'); } catch (e) { put(body, h('p', { class: 'tl-note' }, e.message)); return; }
    draw();
    clearTimeout(timer);
    if (Object.keys(D.busy || {}).length && !SP.page.hidden) timer = setTimeout(load, 4000);
  }
  SP.onShow = () => { tickerTop = null; load(); };

  window.TLStories = {
    idea: (text, ref) => { SP.tab.click(); view = 'ideas'; ideaText.value = text || ''; ideaRef = ref || null; setTimeout(() => { draw(); ideaText.focus(); }, 80); },
    list: () => D,
  };

  // ================================================================== Studio
  const ST = addPage('studio', 'Studio', SP.tab.nextSibling);
  let cur = null, curStory = null;
  const pick = h('select', { 'aria-label': 'Story', onchange: () => open(pick.value) });
  const cardBox = h('div');
  const stepsBox = h('div', { class: 'sd-steps' });
  const outMsg = h('span', { class: 'tl-note' });
  const scriptBox = h('div', { class: 'sd-script' });
  const chatLog = h('div', { class: 'sd-log', 'aria-live': 'polite' });
  const chatIn = h('textarea', { rows: '3', class: 'mkr-ta', placeholder: 'Ask Claude about this story: what drove it, what to watch, what to say in the script…', 'aria-label': 'Ask Claude',
    onkeydown: (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) send(); } });
  const chatWeb = h('input', { type: 'checkbox', checked: true });
  const chatBtn = h('button', { type: 'button', class: 'btn primary', onclick: () => send() }, 'Ask');
  const chats = {};  // story id -> messages
  ST.page.append(h('div', { class: 'sd-grid' },
    h('div', { class: 'sd-main' },
      h('div', { class: 'tl-card' }, h('div', { class: 'card-head' }, h('h3', null, 'Story'), pick), cardBox),
      h('div', { class: 'tl-card' }, h('h3', null, 'Make it'), stepsBox, h('p', null, outMsg)),
      scriptBox),
    h('aside', { class: 'tl-card sd-chat' }, h('h3', null, 'Ask Claude'), h('p', { class: 'tl-note' }, 'Text answers only. Knows this story and the latest pull.'),
      chatLog, chatIn, h('div', { class: 'st-row' }, chatBtn, h('label', { class: 'tl-note' }, chatWeb, ' may search the web')))));

  function drawChat() {
    const m = chats[cur] || [];
    put(chatLog, m.length ? m.map((x) => h('div', { class: 'sd-msg ' + x.role }, h('b', null, x.role === 'user' ? 'You' : 'Claude'), h('div', null, x.content)))
      : h('p', { class: 'tl-note' }, 'Try: "What actually drove this?" · "What should the cold open say?" · "Is this better as MP3 or MP4?"'));
    chatLog.scrollTop = chatLog.scrollHeight;
  }
  async function send() {
    const q = chatIn.value.trim(); if (!q || !cur) return;
    const m = (chats[cur] ||= []); m.push({ role: 'user', content: q }); chatIn.value = ''; drawChat();
    chatBtn.disabled = true; chatLog.append(h('p', { class: 'tl-note sd-wait' }, 'Claude is thinking…'));
    try { const r = await post('/api/chat', { messages: m, story_id: cur, web: chatWeb.checked }); m.push({ role: 'assistant', content: r.text || '(no answer)' }); }
    catch (e) { m.push({ role: 'assistant', content: 'Error: ' + e.message }); }
    chatBtn.disabled = false; drawChat();
  }

  function drawCard(s) {
    put(cardBox, s ? [
      h('div', { class: 'st-top' }, h('b', { class: 'st-label' }, s.label), h('span', { class: 'pill muted' }, s.type), ...(s.asset_classes || []).map((a) => h('span', { class: 'pill ghost' }, a)),
        h('span', { class: 'st-spacer' }), h('span', { class: 'pill ' + (FMT[s.format] || 'muted') }, 'Suggested: ' + s.format)),
      h('p', { class: 'st-head' }, s.headline), s.format_why ? h('p', { class: 'tl-note' }, s.format_why) : null,
      h('ul', { class: 'st-an' }, (s.analysis || []).map((a) => h('li', null, a))),
      h('details', { class: 'st-ev' }, h('summary', null, 'Evidence'), h('ul', null, (s.evidence || []).map((e) => h('li', null, e.fact, h('span', { class: 'tl-note' }, ` (${e.from})`)))))]
      : h('p', { class: 'tl-note' }, 'Pick a story above, or open one from Stories.'));
  }
  function drawSteps(s, ep) {
    if (!s) { put(stepsBox); return; }
    const st = ep ? ep.status : null;
    const has = { script: !!s.episode_id, approved: ['approved', 'audio'].includes(st) || ['approved', 'audio', 'video', 'published'].includes(s.status), audio: st === 'audio' || ['audio', 'video', 'published'].includes(s.status), video: ['video', 'published'].includes(s.status) };
    const step = (n, label, done, btn, note) => h('div', { class: 'sd-step' + (done ? ' done' : '') }, h('span', { class: 'sd-n' }, done ? '✓' : String(n)), h('div', null, h('b', null, label), note ? h('p', { class: 'tl-note' }, note) : null), btn);
    put(stepsBox,
      step(1, 'Script', has.script, has.script ? null : h('span', { class: 'sd-len' }, window.TLLength.make(), h('button', { type: 'button', class: 'btn primary', onclick: writeScript }, 'Write script')), has.script ? (has.approved ? 'Approved' : 'Review and approve it below') : 'Claude drafts it from the card and the pull (with web search)'),
      step(2, 'MP3', has.audio, null, has.audio ? 'Ready' : has.approved ? 'Press Make audio in the script below' : 'After the script is approved'),
      step(3, 'MP4', has.video, h('button', { type: 'button', class: 'btn' + (s.format === 'MP4' ? ' primary' : ''), disabled: !has.audio || null, onclick: makeVideo }, has.video ? 'Open video' : 'Make MP4'), has.video || !window.TLChartPick ? 'Chart scenes over the MP3 (Video)' : h('span', { class: 'cp-inline' }, 'Charts:', window.TLChartPick.make())),
      step(4, 'PDF', false, h('button', { type: 'button', class: 'btn' + (s.format === 'PDF' ? ' primary' : ''), onclick: makePdf }, 'PDF card'), 'One page: the card and its evidence'),
      step(5, 'Supercast', s.status === 'published', h('button', { type: 'button', class: 'btn', disabled: !has.audio || null, onclick: () => { const b = document.getElementById('tab-pub'); if (b) b.click(); } }, 'Supercast summary'), 'Title and description, then publish'));
  }
  async function writeScript() {
    outMsg.textContent = 'Claude is drafting the script…';
    try { const r = await api(cur + '/script', { minutes: window.TLLength.get() }); curStory = await api(cur); await window.TLEpisode.mount(scriptBox, r.episode); outMsg.textContent = ''; drawSteps(curStory, window.TLEpisode.current()); }
    catch (e) { outMsg.textContent = e.message; }
  }
  async function makeVideo() {
    if (curStory.status === 'video' && curStory.video_key) { document.getElementById('tab-mp4').click(); setTimeout(() => window.TLVideo && window.TLVideo.select(curStory.video_key), 80); return; }
    outMsg.textContent = 'Starting the video…';
    try { const r = await post('/api/mp4/start', { episode: curStory.episode_id, charts: window.TLChartPick ? window.TLChartPick.saved() : undefined }); outMsg.textContent = ''; document.getElementById('tab-mp4').click(); setTimeout(() => window.TLVideo && window.TLVideo.select('c:' + r.job), 80); }
    catch (e) { outMsg.textContent = e.message; }
  }
  async function makePdf() {
    outMsg.textContent = 'Making the PDF…';
    try { const r = await api(cur + '/pdf', {}); outMsg.textContent = 'Saved ' + r.path.split('/').pop(); if (r.url) { const a = h('a', { href: r.url, download: '' }); document.body.append(a); a.click(); a.remove(); } }
    catch (e) { outMsg.textContent = e.message; }
  }
  async function open(id) {
    cur = id || null;
    let d = D; if (!d) { try { d = D = await api('list'); } catch (e) { d = { stories: [] }; } }
    put(pick, h('option', { value: '' }, 'Choose a story…'), d.stories.filter((s) => s.status !== 'dismissed' || s.id === cur).map((s) => h('option', { value: s.id }, `${day(s.day)} · ${s.label} (${s.type})`)));
    pick.value = cur || '';
    curStory = null;
    if (cur) { try { curStory = await api(cur); } catch (e) { outMsg.textContent = e.message; } }
    drawCard(curStory); drawChat();
    if (curStory && curStory.episode_id && window.TLEpisode) { await window.TLEpisode.mount(scriptBox, curStory.episode_id); drawSteps(curStory, window.TLEpisode.current()); }
    else { put(scriptBox); drawSteps(curStory, null); }
  }
  ST.onShow = () => open(cur);
  window.TLStudio = {
    open: (id) => { cur = id; ST.tab.click(); },
    changed: async (ep) => { if (!curStory || !ep || ep.id !== curStory.episode_id || ST.page.hidden) return; try { curStory = await api(cur); } catch (e) { return; } drawSteps(curStory, ep); },
  };

  for (const [hash, p] of [['#stories', SP], ['#studio', ST]]) if (location.hash === hash) setTimeout(() => p.tab.click(), 0);
})();
