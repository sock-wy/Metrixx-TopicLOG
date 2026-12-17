// MP4 Maker inside Generating MP4: helper used by mp4.js for videos made from an HTML page or PDF
// (or an MP3 shown over one). Server: /api/mkr/. Each video is a folder in Topic Log Data/videos.
// window.TLMaker = { list(), start(body), draw(box, id, onChange), stop() }
(function () {
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const api = async (path, body) => {
    const r = await fetch('/api/mkr/' + path, body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  };
  const file = (id, p) => `/api/mkr/file/${encodeURIComponent(id)}/${p}`;
  const WPM = 140;
  const LABEL = { new: 'New', capturing: 'Capturing…', writing: 'Writing…', review: 'Ready to review', rendering: 'Rendering…', done: 'Done', error: 'Stopped' };
  const KIND = { html: 'HTML page', pdf: 'PDF', mp3: 'MP3 over a page' };
  let timer = null, lastKey = null, shownId = null;

  function stop() { clearTimeout(timer); timer = null; shownId = null; lastKey = null; }

  async function draw(box, id, onChange) {
    clearTimeout(timer);
    if (id !== shownId) { lastKey = null; shownId = id; }
    let s;
    try { s = await api('job/' + encodeURIComponent(id)); } catch (e) { box.innerHTML = `<div class="tl-card"><p class="tl-note">${esc(e.message)}</p></div>`; return; }
    if (shownId !== id) return;
    const working = s.busy || ['capturing', 'writing', 'rendering'].includes(s.status);
    if (working) timer = setTimeout(() => draw(box, id, onChange), 2500);
    const key = s.status + '|' + s.busy + '|' + (s.video || '');
    if (key === lastKey) { const lg = box.querySelector('.mkr-log'); if (lg) { lg.textContent = (s.log || []).slice(-12).join('\n'); lg.scrollTop = 1e9; } return; }
    const finished = lastKey && lastKey.split('|')[1] === 'true' && !s.busy;
    lastKey = key;
    if (finished && onChange) { setTimeout(onChange, 50); }
    const sc = s.script || { segments: [] }, shots = s.shots || [];
    const words = sc.segments.reduce((a, x) => a + x.text.split(/\s+/).filter(Boolean).length, 0);
    const opts = (sel) => shots.map((x) => `<option value="${esc(x.id)}"${x.id === sel ? ' selected' : ''}>${esc(x.id + ' · ' + x.label)}</option>`).join('');
    const editable = !working && ['review', 'done', 'error'].includes(s.status) && sc.segments.length;
    const segRow = (x) => `<div class="mkr-seg"><div><img src="${file(s.id, 'shots/' + x.shot + '.png')}" alt=""><select aria-label="Image">${opts(x.shot)}</select></div><textarea rows="4" aria-label="Narration">${esc(x.text)}</textarea><button type="button" class="mkr-x" title="Remove this part">×</button></div>`;
    const at = s.status === 'done' ? 3 : s.status === 'rendering' || (s.status === 'error' && s.video_tried) ? 2 : editable || s.status === 'review' ? 1 : 0;
    const label = s.mode === 'mp3' ? ['Upload', 'Match pages', 'Make the video'] : ['Upload the page', 'Review the script', 'Make the video'];
    box.innerHTML = `<div class="tl-card">
      <div class="mkr-stepper"></div>
      <h3>${esc(s.title)}</h3>
      <p class="tl-note">${esc(KIND[s.mode] || s.mode)} · ${esc(working ? 'Working…' : (LABEL[s.status] || s.status))}${s.created ? ' · ' + esc(new Date(s.created).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })) : ''}</p>
      <pre class="mkr-log">${esc((s.log || []).slice(-12).join('\n'))}</pre>
      ${s.status === 'error' ? `<p class="mp4-err">${esc(s.error || 'Stopped.')}</p>` : ''}
      ${s.video ? `<video class="mp4-video" controls preload="metadata" src="${file(s.id, encodeURIComponent(s.video))}?t=${Date.now()}"></video>` : ''}
      ${editable ? `<hr class="mkr-hr">
      <div class="mp4-row" style="justify-content:space-between"><b>Step 2 · Review the script</b><span class="tl-note" id="mkr-wc">${words} words · about ${(words / WPM).toFixed(1)} min</span></div>
      ${s.mode === 'mp3' ? '<p class="tl-note">Keep the words exactly as the recording says them; you can change which image shows with each part.</p>' : ''}
      <div class="mp4-row"><b>Title on screen</b><input class="ep-input" id="mkr-stitle" value="${esc(sc.title || '')}"></div>
      <div id="mkr-segs">${sc.segments.map(segRow).join('')}</div>
      <div class="mp4-row"><button class="btn" type="button" id="mkr-add">+ Add a part</button><button class="btn" type="button" id="mkr-save">Save script</button><span class="tl-note" id="mkr-saved"></span></div>
      ${s.mode !== 'mp3' ? `<details class="mkr-own"><summary>Ask Claude to rewrite</summary>
        <div class="mp4-row"><input class="ep-input" id="mkr-rnotes" placeholder="e.g. shorter, more on gold, fewer numbers"><label><input type="number" id="mkr-rmin" value="${Math.max(0.5, words / WPM).toFixed(1)}" step="0.5" style="width:5rem"> min</label><button class="btn" type="button" id="mkr-rw">Rewrite</button></div></details>` : ''}
      <div class="mp4-row mkr-go"><b>Step 3</b><button class="btn primary" type="button" id="mkr-render">${s.video ? 'Make the video again' : 'Make video'}</button><span class="tl-note">Saves the script, records the voice, renders on Shotstack (uses credits, about 3–6 minutes).</span></div>` : ''}
      <div class="mp4-row">${s.video ? `<a class="btn primary" href="${file(s.id, encodeURIComponent(s.video))}" download="${esc(s.video)}">Download MP4</a><button class="btn local-only" type="button" data-open="video">Show MP4 in folder</button>` : ''}<button class="btn local-only" type="button" data-open="folder">Open folder</button>${working ? '' : '<button class="btn" type="button" id="mkr-del">Delete</button>'}</div>
    </div>`;
    box.querySelector('.mkr-stepper').replaceWith(window.TLStepper(label, at, s.status === 'done' && !working));
    box.querySelectorAll('[data-open]').forEach((b) => b.addEventListener('click', () => api(`job/${encodeURIComponent(s.id)}/open`, { what: b.dataset.open }).catch(() => {})));
    const del = box.querySelector('#mkr-del');
    if (del) del.addEventListener('click', async () => {
      if (!confirm(`Delete "${s.title}" and its folder? This cannot be undone.`)) return;
      try { await api(`job/${encodeURIComponent(s.id)}/delete`, {}); stop(); box.innerHTML = ''; if (onChange) onChange(); } catch (e) { alert(e.message); }
    });
    if (s.video && !working) {  // Supercast title + description: its own app
      const b = document.createElement('button'); b.className = 'btn'; b.type = 'button'; b.textContent = 'Supercast title →';
      b.addEventListener('click', () => window.TLPub && window.TLPub.open('n:' + s.id));
      box.querySelector('.tl-card > .mp4-row:last-child').append(b);
    }
    if (s.video && !working && window.TLWatch) box.querySelector('.tl-card').append(window.TLWatch.row('n:' + s.id));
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
      try { await api(`job/${encodeURIComponent(s.id)}/rewrite`, { notes: box.querySelector('#mkr-rnotes').value, minutes: +box.querySelector('#mkr-rmin').value || 3, web: true }); lastKey = null; draw(box, id, onChange); if (onChange) onChange(); } catch (e) { alert(e.message); }
    });
    box.querySelector('#mkr-render').addEventListener('click', async () => {
      try { await save(); await api(`job/${encodeURIComponent(s.id)}/render`, {}); lastKey = null; draw(box, id, onChange); if (onChange) onChange(); } catch (e) { alert(e.message); }
    });
  }

  // shared 3-step indicator: steps = labels, at = index of the current step, done = all finished
  window.TLStepper = (steps, at, done) => {
    const ol = document.createElement('ol'); ol.className = 'stepper';
    ol.innerHTML = steps.map((t, i) => `<li class="${done || i < at ? 'done' : i === at ? 'now' : ''}"><span class="n">${done || i < at ? '✓' : i + 1}</span>${esc(t)}</li>`).join('');
    return ol;
  };

  window.TLMaker = {
    list: async () => (await api('jobs')).jobs,
    start: (body) => api('new', body),
    draw, stop,
  };
})();
