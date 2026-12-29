// Script (Listening to Market; tab id kept as "episode"): write a script, approve it, make an MP3 in Jim's voice three ways, then review -> approve -> MP3.
//   From a topic: Claude drafts the script from this pull's digest (with web search).
//   From HTML / PDF: Claude writes a spoken script that describes the page or PDF.
//   My own script: paste a finished script (e.g. Jim's); no Claude draft.
// Supercast title and description live in their own app (publishapp.js); recordings made elsewhere are uploaded there.
// Talks to the local server under /api/ep/.
(function () {
  const root = document.getElementById('dash-root');
  const tabs = root.querySelector('.tl-tabs');
  const pages = () => [...root.querySelectorAll('.tl-page')];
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
    const r = await fetch('/api/ep/' + path, body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (!r.ok && j.error) throw new Error(j.error); return j;  // an episode object has its own error field
  };
  const fmt = (iso) => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–';
  const words = (s) => (s.trim().match(/\S+/g) || []).length;
  const STATUS = { draft: 'Draft', approved: 'Approved', audio: 'Audio made', discarded: 'Discarded' };
  const BUSY = { drafting: 'Drafting…', audio: 'Making audio…', transcribing: 'Transcribing…', publish: 'Writing title…' };
  const SRC = { claude: 'Claude draft', own: 'Own script', file: 'Uploaded file', doc: 'From HTML / PDF' };
  const download = (url) => { const a = h('a', { href: url, download: '' }); document.body.append(a); a.click(); a.remove(); };

  // ---------------------------------------------------------------- tab + page
  const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-episode', 'data-ep': '1', 'data-group': 'apps', 'aria-selected': 'false' }, 'Audio');
  tabs.append(tab);
  const page = h('section', { class: 'tl-page', id: 'episode', role: 'tabpanel', 'aria-labelledby': 'tab-episode', hidden: true });
  const last = pages().pop(); last.after(page);
  function show() {
    if (editor.parentNode !== grid) { grid.append(editor); mounted = null; }
    pages().forEach((p) => { p.hidden = p !== page; });
    tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#episode'); } catch (e) { /* ignore */ }
    refresh();
  }
  tab.addEventListener('click', show);
  tabs.querySelectorAll('.tl-tab:not([data-ep])').forEach((b) => b.addEventListener('click', () => { page.hidden = true; tab.setAttribute('aria-selected', 'false'); }));

  // ---------------------------------------------------------------- new episode: one card, three ways in
  let cur = null, dirty = false, timer = null, keys = {};
  const guard = () => !dirty || confirm('Discard unsaved edits in the open episode?');
  // 1 · from a topic
  const pick = h('select', { 'aria-label': 'Topic for the episode' });
  const styleSel = h('select', { 'aria-label': 'Angle of the script' },
    h('option', { value: 'market' }, 'Market angle'), h('option', { value: 'teaching' }, 'Teaching moment'));
  const draftBtn = h('button', { class: 'btn primary', type: 'button' }, 'Draft script');
  const newMsg = h('span', { class: 'ep-msg' });
  // 2 · own script
  const pTitle = h('input', { class: 'ep-input', placeholder: 'Title', 'aria-label': 'Title of your script' });
  const pTopic = h('input', { class: 'ep-input short', placeholder: 'Ticker (optional)', 'aria-label': 'Ticker or topic' });
  const pText = h('textarea', { class: 'mkr-ta', rows: '6', placeholder: 'Paste the full spoken script here.', 'aria-label': 'Your script' });
  const pMsg = h('span', { class: 'ep-msg' });
  const pBtn = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
    if (!guard()) return;
    pBtn.disabled = true;
    try { const ep = await api('paste', { title: pTitle.value, topic: pTopic.value, script: pText.value });
      pTitle.value = pTopic.value = pText.value = ''; pMsg.textContent = ''; dirty = false; await open(ep.id);
    } catch (e) { pMsg.textContent = e.message; }
    pBtn.disabled = false; refresh();
  } }, 'Use this script');
  // 4 · from an HTML page or PDF: Claude writes a spoken script describing it, then the usual review → approve → MP3
  const dFile = h('input', { type: 'file', accept: '.html,.htm,.pdf', 'aria-label': 'HTML page or PDF' });
  const dTitle = h('input', { class: 'ep-input', placeholder: 'Title (optional)', 'aria-label': 'Title' });
  const dMin = h('input', { type: 'number', value: '4', min: '1', max: '12', step: '0.5', style: 'width:5rem', 'aria-label': 'Minutes' });
  const dNotes = h('input', { class: 'ep-input', placeholder: 'Angle (optional), e.g. "for new users, explain each section"', 'aria-label': 'Angle for Claude' });
  const dWeb = h('input', { type: 'checkbox' });
  const dMsg = h('span', { class: 'ep-msg' });
  const dBtn = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
    const f = dFile.files[0]; if (!f) { dMsg.textContent = 'Choose an HTML page or a PDF first.'; return; }
    if (!guard()) return;
    dBtn.disabled = true; dMsg.textContent = 'Uploading…';
    try {
      const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = bad; r.readAsDataURL(f); });
      const r = await api('fromdoc', { file: { name: f.name, b64 }, title: dTitle.value, minutes: +dMin.value || 4, notes: dNotes.value, web: dWeb.checked });
      dFile.value = dTitle.value = dNotes.value = ''; dMsg.textContent = ''; dirty = false; await open(r.id);
    } catch (e) { dMsg.textContent = e.message; }
    dBtn.disabled = false; refresh();
  } }, 'Write the script');
  const ways = {
    topic: ['From a topic', h('div', null, h('div', { class: 'ep-new' }, pick, styleSel, window.TLLength.make(), draftBtn), h('p', { class: 'tl-note' }, newMsg),
      h('p', { class: 'tl-note' }, 'Market angle: what moved, why, what to watch. Teaching moment: the story as a worked example of one concept.'))],
    doc: ['From HTML / PDF', h('div', null, h('div', { class: 'ep-new' }, h('label', { class: 'drop' }, dFile), dTitle),
      h('div', { class: 'ep-new' }, h('label', null, dMin, ' minutes'), dNotes, h('label', { class: 'chk' }, dWeb, ' Claude may search the web')),
      h('div', { class: 'ep-row' }, dBtn, dMsg))],
    own: ['My own script', h('div', null, h('div', { class: 'ep-new' }, pTitle, pTopic), pText, h('div', { class: 'ep-row' }, pBtn, pMsg))],
  };
  const seg = h('div', { class: 'seg', role: 'tablist', 'aria-label': 'How to start' });
  const wayBox = h('div', { class: 'seg-body' });
  let way = 'topic';
  function setWay(k) {
    way = k;
    seg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === k ? 'true' : 'false'));
    put(wayBox, ways[k][1]);
  }
  for (const [k, [label]] of Object.entries(ways)) seg.append(h('button', { type: 'button', 'data-k': k, 'aria-pressed': 'false', onclick: () => setWay(k) }, label));
  setWay(way);
  const newCard = h('div', { class: 'tl-card' }, h('div', { class: 'card-head' }, h('h3', null, 'New episode'), seg), wayBox);
  const list = h('div', { class: 'ep-list' });
  const editor = h('div', { class: 'tl-card' }, h('div', { class: 'ep-empty' }, 'Start a new episode above, or pick one on the left.'));
  const grid = h('div', { class: 'ep-grid' }, h('div', { class: 'ep-list-wrap' }, h('p', { class: 'tl-note', style: 'margin-bottom:6px' }, 'Episodes'), list), editor);
  page.append(newCard, grid);
  let mounted = null;  // Studio borrows the editor (TLEpisode.mount); Script takes it back when shown

  async function refresh() {
    let d;
    try { d = await api('list'); } catch (e) { newMsg.textContent = e.message; return; }
    keys = d.keys || {};
    const run = d.candidates.run;
    const prev = pick.value;
    pick.replaceChildren(...(d.candidates.top.length ? [
      ...d.candidates.top.map((t) => h('option', { value: t.topic }, `#${t.rank} ${t.topic} · ${t.name || ''}${t.catalyst ? ' · ' + t.catalyst : ''}`)),
      h('option', { value: '' }, 'Let Claude choose from the top 3'),
    ] : [h('option', { value: '' }, 'No digest yet: pull first')]));
    if (prev && [...pick.options].some((o) => o.value === prev)) pick.value = prev;
    const missing = !keys.anthropic_api_key;
    draftBtn.disabled = !d.candidates.top.length || missing;
    const hm = (run && run.run_et || '').slice(11, 16); const mins = hm ? Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3)) : -1;
    const ct = hm ? `${String((Number(hm.slice(0, 2)) + 23) % 24).padStart(2, '0')}:${hm.slice(3)} CT` : '';
    newMsg.textContent = missing ? 'Add the Anthropic key with Episode keys… in the app bar first.'
      : run ? `Topics from the pull of ${run.run_et.slice(0, 10)} ${ct}${mins >= 16 * 60 + 10 ? ' (pick of record)' : ''}.` : '';
    const eps = d.episodes.filter((e) => e.source !== 'file' && (e.status !== 'discarded' || (cur && cur.id === e.id)));  // uploads live in Supercast
    list.replaceChildren(...(eps.length ? eps.map((e) => h('button', {
      class: 'ep-item', type: 'button', 'aria-current': cur && cur.id === e.id ? 'true' : 'false', onclick: () => open(e.id),
    }, h('span', { class: 't' }, (e.publish && e.publish.title) || e.title || e.topic || 'Working…'),
    h('span', { class: 'm' }, h('span', { class: 'ep-status ' + (e.busy ? 'busy' : e.status) }, e.busy ? BUSY[e.busy] || 'Working…' : STATUS[e.status] || e.status),
      [fmt(e.created), e.topic, SRC[e.source]].filter(Boolean).join(' · ')))) : [h('p', { class: 'tl-note' }, 'None yet.')]));
    if (cur) {
      const fresh = d.episodes.find((e) => e.id === cur.id);
      if (fresh && (fresh.busy || cur.busy) && !dirty) open(cur.id, true);
    }
    clearTimeout(timer);
    if (d.episodes.some((e) => e.busy) && (!page.hidden || (mounted && mounted.isConnected && mounted.offsetParent))) timer = setTimeout(refresh, 3000);
    if (window.TLStudio && mounted) window.TLStudio.changed(cur);
  }

  draftBtn.addEventListener('click', async () => {
    if (!guard()) return;
    draftBtn.disabled = true;
    try { const r = await api('new', { topic: pick.value || null, style: styleSel.value, minutes: window.TLLength.get() }); dirty = false; await open(r.id); } catch (e) { newMsg.textContent = e.message; }
    draftBtn.disabled = false; refresh();
  });

  async function open(id, quiet) {
    if (!quiet && dirty && cur && cur.id !== id && !confirm('Discard unsaved edits?')) return;
    try { cur = await api(id); } catch (e) { put(editor, h('p', { class: 'ep-err' }, e.message)); return; }
    dirty = false; render(); if (!quiet) refresh();
  }

  async function act(action, body, msgEl) {
    try { cur = await api(`${cur.id}/${action}`, body || {}); dirty = false; render(); refresh(); return true; }
    catch (e) { (msgEl || editor.querySelector('.ep-msg.act')).textContent = e.message; return false; }
  }

  // ---------------------------------------------------------------- editor: script → approve → audio → publish
  const step = (n, title, ...kids) => h('section', { class: 'ep-step' }, h('h4', null, h('span', { class: 'n' }, n), title), ...kids);
  function render() {
    const ep = cur; if (!ep) return;
    const v = ep.versions[ep.versions.length - 1];
    const busy = ep.busy;
    if (!v) {
      put(editor, h('div', { class: 'ep-empty' }, busy === 'transcribing' ? 'Transcribing the recording… (about a minute per 10 minutes of audio)'
        : busy && ep.style === 'doc' ? `Claude is reading ${(ep.doc && ep.doc.name) || 'the document'} and writing the script… (1–3 minutes)`
        : busy ? `Claude is reading the digest and checking the story on the web${ep.topic ? ' for ' + ep.topic : ''}… (1–3 minutes)` : 'No draft.'),
        ep.error ? h('p', { class: 'ep-err' }, 'Failed: ' + ep.error) : null);
      return;
    }
    const isFile = !!ep.uploaded;
    const title = h('input', { class: 'ep-title', value: v.title || '', 'aria-label': 'Working title', oninput: () => { dirty = true; saveBtn.disabled = false; } });
    const ta = h('textarea', { class: 'ep-script', 'aria-label': isFile ? 'Transcript' : 'Script', spellcheck: 'true' });
    ta.value = v.script || '';
    const count = h('span');
    const upd = () => { const n = words(ta.value); count.textContent = `${n} words · about ${(n / 140).toFixed(1)} min spoken`; };
    ta.addEventListener('input', () => { dirty = true; saveBtn.disabled = false; upd(); }); upd();
    const msg = h('span', { class: 'ep-msg act' });
    const approved = ep.status === 'approved' || ep.status === 'audio';
    const saveBtn = h('button', { class: 'btn', type: 'button', disabled: true, onclick: () => act('save', { title: title.value, script: ta.value }) }, 'Save edits');
    const approveBtn = isFile ? null : h('button', { class: 'btn primary', type: 'button', disabled: !!busy || approved && !dirty,
      onclick: () => act('approve', { title: title.value, script: ta.value }) }, approved && !dirty ? `Approved (v${ep.approved_version})` : 'Approve');
    const exp = async (format) => { try { const r = await api(`${ep.id}/export`, { format }); if (r.url) download(r.url); msg.textContent = r.url ? 'Downloaded.' : 'Saved ' + r.path; } catch (e) { msg.textContent = e.message; } };
    const more = h('details', { class: 'more' }, h('summary', null, 'More'), h('div', { class: 'more-menu' },
      approved && !isFile ? h('button', { class: 'btn', type: 'button', disabled: !!busy, onclick: () => act('unapprove') }, 'Back to draft') : null,
      h('button', { class: 'btn', type: 'button', onclick: () => exp('md') }, 'Export .md'),
      h('button', { class: 'btn', type: 'button', onclick: () => exp('txt') }, 'Export .txt'),
      h('button', { class: 'btn danger', type: 'button', disabled: !!busy, onclick: () => { if (confirm('Discard this episode? It stays on disk but leaves the list.')) act('discard'); } }, 'Discard')));
    // Claude revisions (Claude drafts only)
    let ask = null;
    if (!ep.own_script) {
      const note = h('input', { class: 'ep-input', placeholder: 'What to change, e.g. "shorter Teaching Moment, open with the 777X"', 'aria-label': 'Revision note' });
      const isDoc = ep.style === 'doc';
      const other = (ep.style || 'market') === 'market' ? 'teaching' : 'market';
      const regen = async (style) => {
        if (dirty && !confirm('Rewrite from the last saved version? Unsaved edits are lost.')) return;
        if (await act('regen', { note: note.value, style })) note.value = '';
      };
      ask = h('details', { class: 'ep-ask' }, h('summary', null, 'Ask Claude to change it'), h('div', { class: 'ep-row' }, note,
        h('button', { class: 'btn', type: 'button', disabled: !!busy, onclick: () => regen() }, busy === 'drafting' ? 'Rewriting…' : 'Rewrite'),
        isDoc ? null : h('button', { class: 'btn', type: 'button', disabled: !!busy, onclick: () => regen(other) }, other === 'teaching' ? 'As Teaching moment' : 'As Market angle')));
    }
    // audio / video
    const media = [];
    if (isFile && ep.has_video) media.push(h('video', { class: 'mp4-video', controls: true, preload: 'metadata', src: `/api/ep/${ep.id}/media` }));
    if (ep.has_audio) media.push(h('audio', { controls: true, preload: 'metadata', src: `/api/ep/${ep.id}/audio.mp3?t=${encodeURIComponent(ep.audio.at)}` }));
    let audioStep;
    if (isFile) {
      audioStep = step(2, ep.has_video ? 'Recording (video)' : 'Recording', h('div', { class: 'ep-row' }, ...media,
        h('span', { class: 'ep-msg' }, `${ep.uploaded.file} · ${(ep.uploaded.bytes / 1e6).toFixed(1)} MB${ep.has_audio ? ' · ready for Video' : ''}`)));
    } else {
      const audioReady = approved && !dirty;
      const hasKeys = keys.elevenlabs_api_key && keys.elevenlabs_voice_id;
      const audioBtn = h('button', { class: 'btn primary', type: 'button', disabled: !!busy || !audioReady || !hasKeys,
        title: !hasKeys ? 'Set the ElevenLabs key and voice ID with Episode keys…' : audioReady ? 'Read the approved script in Jim\'s voice' : 'Approve the script first',
        onclick: () => act('audio') }, busy === 'audio' ? 'Making audio…' : ep.has_audio ? 'Make audio again' : 'Make audio');
      audioStep = step(2, 'Audio', h('div', { class: 'ep-row' }, audioBtn, ...media,
        ep.has_audio ? h('a', { class: 'btn', href: `/api/ep/${ep.id}/audio.mp3`, download: `${ep.id}.mp3` }, 'Download MP3') : null,
        ep.has_audio ? h('button', { class: 'btn local-only', type: 'button', onclick: () => api(`${ep.id}/reveal`, {}) }, 'Show file') : null,
        ep.has_audio ? h('button', { class: 'btn primary', type: 'button', title: 'Chart scenes over this MP3 (opens Video)', onclick: async (e) => {
          e.target.disabled = true;
          try {
            const r = await (await fetch('/api/mp4/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ episode: ep.id, charts: window.TLChartPick ? window.TLChartPick.saved() : undefined }) })).json();
            if (r.error) throw new Error(r.error);
            document.getElementById('tab-mp4').click(); setTimeout(() => window.TLVideo && window.TLVideo.select('c:' + r.job), 80);
          } catch (err) { alert(err.message); e.target.disabled = false; }
        } }, 'Make video →') : null,
        ep.has_audio && window.TLChartPick ? h('span', { class: 'cp-inline' }, 'Charts:', window.TLChartPick.make()) : null,
        h('span', { class: 'ep-msg' }, ep.has_audio ? `v${ep.audio.version} · ${(ep.audio.bytes / 1e6).toFixed(1)} MB${ep.audio.version !== ep.approved_version ? ' · made from an older version' : ''}`
          : !audioReady ? (dirty ? 'Save and approve your edits first.' : 'Approve the script first.') : '')));
    }
    // Supercast title + description: its own app
    const pubLine = h('div', { class: 'ep-row' },
      h('span', { class: 'ep-msg' }, ep.publish && ep.publish.title ? `“${ep.publish.title}” · ${ep.publish.description || ''}` : 'No title yet.'),
      h('button', { class: 'btn', type: 'button', disabled: !ep.has_audio, title: ep.has_audio ? '' : 'Make the audio first',
        onclick: () => window.TLPub && window.TLPub.open('a:' + ep.id) }, 'Supercast title →'));
    const verSel = h('select', { class: 'ep-input', style: 'flex:0 0 auto', 'aria-label': 'Version history', onchange: () => {
      const n = Number(verSel.value); if (n === v.n) return;
      if (confirm(`Restore version ${n} as a new version?`)) act('restore', { n }); else verSel.value = String(v.n);
    } }, ...ep.versions.slice().reverse().map((x) => h('option', { value: String(x.n) }, `v${x.n} · ${x.source}${x.note ? ': ' + x.note.slice(0, 40) : ''} · ${fmt(x.at)}`)));
    verSel.value = String(v.n);
    const f = v.frame || {};
    const frameRows = [['Tags', (f.tags || []).join(' · ')], ['Headline', f.headline], ['Deck', f.deck],
      ...(f.beats || []).map((b, i) => [`Beat ${i + 1}`, b]),
      ...(f.probabilities || []).map((p, i) => [`Probability ${i + 1}`, [p.venue, p.label, p.prob, p.note].filter(Boolean).join(' · ')]),
      ['Net Read', f.netread]].filter((r) => r[1]);
    put(editor,
      h('div', { class: 'ep-head' }, title, h('span', { class: 'ep-status ' + (busy ? 'busy' : ep.status) }, busy ? BUSY[busy] || 'Working…' : STATUS[ep.status]), verSel),
      h('div', { class: 'ep-meta' }, ep.name || ep.topic ? h('span', null, [ep.name, ep.topic && `(${ep.topic})`].filter(Boolean).join(' ')) : null, h('span', null, ep.date),
        h('span', { class: 'ep-style' }, isFile ? 'Uploaded file' : ep.style === 'doc' ? 'From ' + ((ep.doc && ep.doc.name) || 'a document') : ep.own_script ? 'Own script' : (ep.style || 'market') === 'teaching' ? 'Teaching moment' : 'Market angle'),
        ep.run && ep.run.run_et ? h('span', null, `pull ${ep.run.run_et} ET`) : null, v.searches != null ? h('span', null, `${v.searches} web searches`) : null, count),
      v.why ? h('p', { class: 'ep-why' }, v.why) : null,
      ep.error ? h('p', { class: 'ep-err' }, 'Last step failed: ' + ep.error) : null,
      step(1, isFile ? 'Transcript' : 'Script',
        (v.checks || []).length ? h('div', { class: 'ep-checks' }, h('h4', null, 'Check before recording'), h('ul', null, ...v.checks.map((c) => h('li', null, c)))) : null,
        ta, h('div', { class: 'ep-row' }, saveBtn, approveBtn, more, msg), ask),
      audioStep,
      step(3, 'Supercast', pubLine),
      frameRows.length ? h('details', null, h('summary', null, 'Audio frame fields'), h('table', { class: 'tl-table ep-frame' }, h('tbody', null,
        ...frameRows.map(([k, val]) => h('tr', null, h('td', null, k), h('td', null, String(val).replace(/<\/?(em|b)>/g, ''))))))) : null,
      (v.sources || []).length ? h('details', { class: 'ep-src' }, h('summary', null, `Sources (${v.sources.length})`),
        h('ul', null, ...v.sources.map((s) => h('li', null, h('a', { href: s.url, target: '_blank', rel: 'noopener' }, s.title || s.url))))) : null,
    );
  }

  // ---------------------------------------------------------------- keys in the app bar
  const bar = document.querySelector('.app-bar');
  const quit = document.getElementById('ab-quit');
  const kBtn = h('button', { type: 'button', id: 'ab-epkeys', title: 'Anthropic, ElevenLabs and Shotstack keys for MYCAST episodes and videos' }, 'Episode keys…');
  const inp = (ph, label) => h('input', { type: 'password', placeholder: ph, 'aria-label': label, size: '16' });
  const kA = inp('Anthropic sk-ant-…', 'Anthropic API key'), kE = inp('ElevenLabs key', 'ElevenLabs API key'), kV = inp('Voice ID', 'ElevenLabs voice ID');
  kV.type = 'text';
  const kS = inp('Shotstack key', 'Shotstack API key');
  const kSE = h('select', { 'aria-label': 'Shotstack environment' }, h('option', { value: 'stage' }, 'Shotstack stage'), h('option', { value: 'v1' }, 'Shotstack production'));
  const kMsg = h('span');
  const kForm = h('span', { id: 'ab-keysform', hidden: true }, kA, kE, kV, kS, kSE, h('button', { type: 'button', onclick: async () => {
    const body = { anthropic_api_key: kA.value, elevenlabs_api_key: kE.value, elevenlabs_voice_id: kV.value, shotstack_api_key: kS.value, shotstack_env: kSE.value };
    try { keys = await api('keys', body); kA.value = kE.value = kV.value = kS.value = ''; kForm.hidden = true; refresh(); if (cur) render(); } catch (e) { kMsg.textContent = e.message; }
  } }, 'Save'), kMsg);
  kBtn.addEventListener('click', async () => {
    kForm.hidden = !kForm.hidden;
    if (!kForm.hidden) {
      try { keys = await api('keys'); } catch (e) { /* ignore */ }
      kA.placeholder = keys.anthropic_api_key ? 'Anthropic key set (type to replace)' : 'Anthropic sk-ant-…';
      kE.placeholder = keys.elevenlabs_api_key ? 'ElevenLabs key set' : 'ElevenLabs key';
      kV.placeholder = keys.elevenlabs_voice_id ? 'Voice ID set' : 'Voice ID';
      kS.placeholder = keys.shotstack_api_key ? 'Shotstack key set' : 'Shotstack key';
      kSE.value = keys.shotstack_env || 'stage';
      kMsg.textContent = keys.path ? `Stored in ${keys.path}` : '';
      kA.focus();
    }
  });
  bar.insertBefore(kBtn, quit); bar.insertBefore(kForm, quit);

  window.TLEpisode = {
    open: (id) => open(id),
    mount: async (box, id) => { mounted = box; box.replaceChildren(editor); if (id) await open(id); else refresh(); },
    current: () => cur,
    draft: async (topic, style) => {  // Changes › Moves "Generate script": show Script and draft this topic right away
      show();
      if (!guard()) return;
      newMsg.textContent = `Drafting a script for ${topic}…`;
      try { const r = await api('new', { topic, style: style || 'market', minutes: window.TLLength.get() }); dirty = false; await open(r.id); newMsg.textContent = ''; } catch (e) { newMsg.textContent = e.message; }
      refresh();
    },
  };
  if (location.hash === '#episode') show(); else refresh();
})();
