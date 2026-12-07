// Supercast (Apps): the title (<= 25), description (<= 40) and summary for any finished audio or video,
// or for a recording made somewhere else (uploaded here, transcribed by ElevenLabs). Server: /api/pub/ and /api/ep/upload.
// window.TLPub.open(key) jumps here with that item selected (keys as in the Library: a:<episode>, c:<chart job>, n:<page video>).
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
  const post = async (path, body) => {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  };
  const when = (iso) => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '';

  const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-pub', 'data-ep': 'pub', 'data-group': 'apps', 'aria-selected': 'false' }, 'Supercast');
  tabs.append(tab);
  const page = h('section', { class: 'tl-page', id: 'pub', role: 'tabpanel', 'aria-labelledby': 'tab-pub', hidden: true });
  [...root.querySelectorAll('.tl-page')].pop().after(page);
  function show() {
    root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
    tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#pub'); } catch (e) { /* ignore */ }
    load();
  }
  tab.addEventListener('click', show);
  tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== tab) { page.hidden = true; tab.setAttribute('aria-selected', 'false'); } });

  // upload a recording made elsewhere
  const uFile = h('input', { type: 'file', accept: '.mp3,.m4a,.wav,.mp4,.mov,.m4v,audio/*,video/mp4', 'aria-label': 'MP3 or MP4 file' });
  const uTitle = h('input', { class: 'ep-input', placeholder: 'Working title (optional)', 'aria-label': 'Working title' });
  const uMsg = h('span', { class: 'ep-msg' });
  const uBtn = h('button', { class: 'btn', type: 'button', onclick: async () => {
    const f = uFile.files[0]; if (!f) { uMsg.textContent = 'Choose a file first.'; return; }
    uBtn.disabled = true; uMsg.textContent = `Uploading ${(f.size / 1e6).toFixed(1)} MB…`;
    try {
      const b64 = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = bad; r.readAsDataURL(f); });
      const r = await post('/api/ep/upload', { file: { name: f.name, b64 }, title: uTitle.value });
      uFile.value = uTitle.value = ''; uMsg.textContent = 'Transcribing… the title follows in a minute or two.'; cur = 'a:' + r.id; load();
    } catch (e) { uMsg.textContent = e.message; }
    uBtn.disabled = false;
  } }, 'Upload and write title');
  const upCard = h('details', { class: 'tl-card pub-up' }, h('summary', null, h('b', null, 'Recording made somewhere else?'), ' Upload the MP3 or MP4'),
    h('div', { class: 'ep-new' }, uFile, uTitle, uBtn), uMsg);

  const list = h('div', { class: 'mp4-list' });
  const detail = h('div', { class: 'mp4-detail' });
  page.append(upCard, h('div', { class: 'mp4-grid' }, h('div', { class: 'tl-card' }, h('h3', null, 'Finished audio and video'), list), detail));

  let items = [], cur = null, timer = null;
  async function load() {
    try { items = (await (await fetch('/api/pub/list', { cache: 'no-store' })).json()).items || []; } catch (e) { put(list, h('p', { class: 'tl-note' }, e.message)); return; }
    if (!cur || !items.some((i) => i.key === cur)) cur = items.length ? items[0].key : null;
    put(list, items.length ? items.map((i) => h('button', { type: 'button', class: 'mp4-item' + (i.key === cur ? ' on' : ''), onclick: () => { cur = i.key; load(); } },
      h('b', null, i.title), h('span', null, `${i.kind === 'audio' ? 'Audio' : 'Video'} · ${when(i.created) || i.date || ''}${i.busy ? ' · working…' : (i.publish && i.publish.title ? ' · ✓ title' : ' · no title yet')}`)))
      : h('p', { class: 'tl-note' }, 'Nothing finished yet. Make an MP3 in Audio or an MP4 in Video, or upload a recording above.'));
    draw();
    clearTimeout(timer);
    if (!page.hidden && items.some((i) => i.busy)) timer = setTimeout(load, 3000);
  }

  function draw() {
    const i = items.find((x) => x.key === cur);
    if (!i) { put(detail); return; }
    const player = i.url ? (i.kind === 'audio' ? h('audio', { controls: true, preload: 'metadata', src: i.url, style: 'width:100%' })
      : h('video', { class: 'mp4-video', controls: true, preload: 'metadata', src: i.url })) : null;
    const box = window.TLPublish.box({
      pub: i.publish, busy: i.busy, canWrite: !i.busy,
      write: async () => { const r = await post('/api/pub/write', { key: i.key }); if (r.busy) { setTimeout(load, 1500); return null; } i.publish = r.publish; load(); return r.publish; },
      save: async (f) => { const r = await post('/api/pub/save', { key: i.key, ...f }); i.publish = r.publish; load(); return r.publish; },
    });
    put(detail, h('div', { class: 'tl-card' },
      h('h3', null, i.title),
      h('p', { class: 'tl-note' }, [i.kind === 'audio' ? 'Audio' : 'Video', i.source, when(i.created)].filter(Boolean).join(' · ')),
      player, h('section', { class: 'ep-step' }, h('h4', null, 'Title and description'), box)));
  }

  window.TLPub = { open: (key) => { cur = key; tab.click(); } };
  if (location.hash === '#pub') show();
})();
