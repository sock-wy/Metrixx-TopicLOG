// Generating MP4 > "From a page, PDF or MP3": the MP4 Maker inside Topic Log.
// HTML / PDF -> screenshots -> Claude writes the narration -> you edit -> Jim's voice -> Shotstack -> MP4.
// MP3 + script -> the script is split across the images (or title cards) and timed to the MP3.
// Talks to the server under /api/mkr/. Each video is a folder in Topic Log Data/videos.
(function () {
  const page = document.getElementById('mp4');
  if (!page) return;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const api = async (path, body) => {
    const r = await fetch('/api/mkr/' + path, body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  };
  const readFile = (f) => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok({ name: f.name, b64: String(r.result).split(',')[1] }); r.onerror = bad; r.readAsDataURL(f); });
  const readText = (f) => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = bad; r.readAsText(f); });
  const file = (id, p) => `/api/mkr/file/${encodeURIComponent(id)}/${p}`;
  const WPM = 140;
  const LABEL = { new: 'New', capturing: 'Capturing…', writing: 'Writing…', review: 'Ready to review', rendering: 'Rendering…', done: 'Done', error: 'Stopped' };

  const wrap = document.createElement('div');
  wrap.className = 'mkr';
  wrap.innerHTML = `
  <div class="tl-card mkr-new">
    <h3>From a page, PDF or MP3 <span class="mkr-tag">narrated video</span></h3>
    <p class="tl-note">HTML page (e.g. Market Status) or PDF → screenshots of every tab / page → Claude writes the narration (with web search) → you edit it here → Jim's voice (ElevenLabs) → captions → Shotstack renders a 1080p MP4. With an MP3, your script is timed to the recording instead. Nothing is paid for until <b>Make video</b>. Each video gets its own folder in Topic Log Data/videos.</p>
    <div class="mp4-row"><b>File</b><input type="file" id="mkr-f" accept=".html,.htm,.pdf,.mp3" aria-label="HTML, PDF or MP3 file"><input class="ep-input" id="mkr-title" placeholder="Title (optional)" aria-label="Title"></div>
    <div id="mkr-gen">
      <div class="mp4-row"><b>Length</b><label><input type="number" id="mkr-min" value="3" min="0.5" max="10" step="0.5" style="width:5rem" aria-label="Minutes"> minutes</label>
        <label><input type="checkbox" id="mkr-web" checked> Claude may search the web for today's context</label></div>
      <div class="mp4-row"><b>Angle</b><input class="ep-input" id="mkr-notes" placeholder="Optional, e.g. &quot;focus on AI stocks and the Fed&quot;" aria-label="Instructions for Claude"></div>
      <details class="mkr-own"><summary>Use my own script instead</summary><textarea id="mkr-own" rows="5" placeholder="Paste your narration; Claude only splits it across the images."></textarea></details>
    </div>
    <div id="mkr-mp3" hidden>
      <div class="mp4-row"><b>Script</b><span class="tl-note">required, word for word what the MP3 says</span><input type="file" id="mkr-sf" accept=".md,.txt,text/plain,text/markdown" aria-label="Script file"></div>
      <textarea id="mkr-script" rows="5" placeholder="…or paste the script here"></textarea>
      <div class="mp4-row"><b>Images</b><input type="file" id="mkr-vis" accept=".html,.htm,.pdf" aria-label="HTML or PDF to show"><span class="tl-note">optional HTML or PDF to show; without it, title cards</span></div>
    </div>
    <div class="mp4-row"><button class="btn primary" type="button" id="mkr-go">Write the script</button><span class="tl-note" id="mkr-msg"></span></div>
  </div>
  <div class="mp4-grid">
    <div class="tl-card"><h3>Narrated videos</h3><div class="mp4-list" id="mkr-list"></div></div>
    <div id="mkr-detail"></div>
  </div>`;
  page.append(wrap);
  const $ = (s) => wrap.querySelector(s);
  let cur = null, timer = null, lastKey = null;

  $('#mkr-f').addEventListener('change', () => {
    const mp3 = ($('#mkr-f').files[0] && $('#mkr-f').files[0].name || '').toLowerCase().endsWith('.mp3');
    $('#mkr-mp3').hidden = !mp3; $('#mkr-gen').hidden = mp3;
  });
  $('#mkr-sf').addEventListener('change', async () => { const f = $('#mkr-sf').files[0]; if (f) $('#mkr-script').value = await readText(f); });
  $('#mkr-go').addEventListener('click', async () => {
    const f = $('#mkr-f').files[0], msg = $('#mkr-msg');
    if (!f) { msg.textContent = 'Choose an HTML, PDF or MP3 file first.'; return; }
    const mp3 = f.name.toLowerCase().endsWith('.mp3');
    $('#mkr-go').disabled = true; msg.textContent = 'Uploading…';
    try {
      const b = { main: await readFile(f), title: $('#mkr-title').value, minutes: +$('#mkr-min').value || 3, notes: $('#mkr-notes').value,
        web: $('#mkr-web').checked, script: mp3 ? $('#mkr-script').value : $('#mkr-own').value };
      if (mp3 && $('#mkr-vis').files[0]) b.visual = await readFile($('#mkr-vis').files[0]);
      const r = await api('new', b);
      msg.textContent = ''; cur = r.id; lastKey = null; await refresh();
    } catch (e) { msg.textContent = e.message; }
    $('#mkr-go').disabled = false;
  });

  async function refresh() {
    let d;
    try { d = await api('jobs'); } catch (e) { $('#mkr-list').innerHTML = `<p class="tl-note">${esc(e.message)}</p>`; return; }
    if (!cur && d.jobs.length) cur = d.jobs[0].id;
    $('#mkr-list').innerHTML = d.jobs.length ? d.jobs.map((j) => `<button type="button" class="mp4-item${j.id === cur ? ' on' : ''}" data-id="${esc(j.id)}"><b>${esc(j.title || j.id)}</b><span>${esc((j.mode || '').toUpperCase())} · ${esc(j.busy ? 'Working…' : (LABEL[j.status] || j.status))} · ${esc((j.created || '').slice(0, 16).replace('T', ' '))}</span></button>`).join('')
      : '<p class="tl-note">No narrated videos yet.</p>';
    await draw();
  }
  $('#mkr-list').addEventListener('click', (e) => { const b = e.target.closest('[data-id]'); if (b) { cur = b.dataset.id; lastKey = null; refresh(); } });

  async function draw() {
    clearTimeout(timer);
    const box = $('#mkr-detail');
    if (!cur) { box.innerHTML = ''; return; }
    let s;
    try { s = await api('job/' + encodeURIComponent(cur)); } catch (e) { box.innerHTML = ''; return; }
    const working = s.busy || ['capturing', 'writing', 'rendering'].includes(s.status);
    if (working && !page.hidden) timer = setTimeout(() => { draw(); }, 2500);
    const key = s.status + '|' + s.busy + '|' + (s.video || '');
    if (key === lastKey) { const lg = box.querySelector('.mkr-log'); if (lg) { lg.textContent = (s.log || []).slice(-12).join('\n'); lg.scrollTop = 1e9; } return; }
    if (lastKey && lastKey.split('|')[1] === 'true' && !s.busy) setTimeout(refresh, 50);
    lastKey = key;
    const sc = s.script || { segments: [] }, shots = s.shots || [];
    const words = sc.segments.reduce((a, x) => a + x.text.split(/\s+/).filter(Boolean).length, 0);
    const opts = (sel) => shots.map((x) => `<option value="${esc(x.id)}"${x.id === sel ? ' selected' : ''}>${esc(x.id + ' · ' + x.label)}</option>`).join('');
    const editable = !working && ['review', 'done', 'error'].includes(s.status) && sc.segments.length;
    const segRow = (x) => `<div class="mkr-seg"><div><img src="${file(s.id, 'shots/' + x.shot + '.png')}" alt=""><select aria-label="Image">${opts(x.shot)}</select></div><textarea rows="4" aria-label="Narration">${esc(x.text)}</textarea><button type="button" class="mkr-x" title="Remove this part">×</button></div>`;
    box.innerHTML = `<div class="tl-card">
      <h3>${esc(s.title)}</h3>
      <p class="tl-note">${esc((s.mode || '').toUpperCase())} · ${esc(working ? 'Working…' : (LABEL[s.status] || s.status))}</p>
      <pre class="mkr-log">${esc((s.log || []).slice(-12).join('\n'))}</pre>
      ${s.status === 'error' ? `<p class="mp4-err">${esc(s.error || 'Stopped.')}</p>` : ''}
      ${s.video ? `<video class="mp4-video" controls preload="metadata" src="${file(s.id, encodeURIComponent(s.video))}?t=${Date.now()}"></video>` : ''}
      <div class="mp4-row">${s.video ? '<button class="btn" type="button" data-open="video">Show MP4 in folder</button>' : ''}<button class="btn" type="button" data-open="folder">Open folder</button></div>
      ${editable ? `<hr class="mkr-hr">
      <div class="mp4-row" style="justify-content:space-between"><b>Script</b><span class="tl-note" id="mkr-wc">${words} words · about ${(words / WPM).toFixed(1)} min</span></div>
      ${s.mode === 'mp3' ? '<p class="tl-note">MP3: keep the words exactly as the recording says them; you can change which image shows with each part.</p>' : ''}
      <div class="mp4-row"><b>Title on screen</b><input class="ep-input" id="mkr-stitle" value="${esc(sc.title || '')}"></div>
      <div id="mkr-segs">${sc.segments.map(segRow).join('')}</div>
      <div class="mp4-row"><button class="btn" type="button" id="mkr-add">+ Add a part</button><button class="btn" type="button" id="mkr-save">Save script</button><span class="tl-note" id="mkr-saved"></span></div>
      ${s.mode !== 'mp3' ? `<details class="mkr-own"><summary>Ask Claude to rewrite</summary>
        <div class="mp4-row"><input class="ep-input" id="mkr-rnotes" placeholder="e.g. shorter, more on gold, fewer numbers"><label><input type="number" id="mkr-rmin" value="${Math.max(0.5, words / WPM).toFixed(1)}" step="0.5" style="width:5rem"> min</label><button class="btn" type="button" id="mkr-rw">Rewrite</button></div></details>` : ''}
      <div class="mp4-row"><button class="btn primary" type="button" id="mkr-render">${s.video ? 'Make the video again' : 'Make video'}</button><span class="tl-note">Saves the script, records the voice, renders on Shotstack (uses credits, about 3–6 minutes).</span></div>` : ''}
    </div>`;
    box.querySelectorAll('[data-open]').forEach((b) => b.addEventListener('click', () => api(`job/${encodeURIComponent(s.id)}/open`, { what: b.dataset.open }).catch(() => {})));
    if (!editable) return;
    const segs = box.querySelector('#mkr-segs');
    const collect = () => ({ title: box.querySelector('#mkr-stitle').value, segments: [...segs.querySelectorAll('.mkr-seg')].map((d) => ({ shot: d.querySelector('select').value, text: d.querySelector('textarea').value })) });
    const recount = () => { const w = collect().segments.reduce((a, x) => a + x.text.split(/\s+/).filter(Boolean).length, 0); box.querySelector('#mkr-wc').textContent = `${w} words · about ${(w / WPM).toFixed(1)} min`; };
    segs.addEventListener('input', recount);
    segs.addEventListener('change', (e) => { if (e.target.tagName === 'SELECT') e.target.previousElementSibling.src = file(s.id, 'shots/' + e.target.value + '.png'); });
    segs.addEventListener('click', (e) => { if (e.target.classList.contains('mkr-x')) { e.target.closest('.mkr-seg').remove(); recount(); } });
    box.querySelector('#mkr-add').addEventListener('click', () => { segs.insertAdjacentHTML('beforeend', segRow({ shot: (shots[0] || {}).id || 's01', text: '' })); });
    const save = async () => { await api(`job/${encodeURIComponent(s.id)}/script`, collect()); box.querySelector('#mkr-saved').textContent = 'Saved.'; };
    box.querySelector('#mkr-save').addEventListener('click', () => save().catch((e) => alert(e.message)));
    const rw = box.querySelector('#mkr-rw');
    if (rw) rw.addEventListener('click', async () => {
      try { await api(`job/${encodeURIComponent(s.id)}/rewrite`, { notes: box.querySelector('#mkr-rnotes').value, minutes: +box.querySelector('#mkr-rmin').value || 3, web: true }); lastKey = null; draw(); } catch (e) { alert(e.message); }
    });
    box.querySelector('#mkr-render').addEventListener('click', async () => {
      try { await save(); await api(`job/${encodeURIComponent(s.id)}/render`, {}); lastKey = null; draw(); } catch (e) { alert(e.message); }
    });
  }

  // load when the Generating MP4 tab opens
  const tab = document.getElementById('tab-mp4');
  if (tab) tab.addEventListener('click', () => { lastKey = null; refresh(); });
  if (location.hash === '#mp4') refresh();
})();
