// Topic card tab (Apps): pick any ranked topic → preview its one-page card → download it as HTML (short card)
// or Excel (this topic in full + the whole market at this pull). Server: /api/card/.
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
  const tab = h('button', { class: 'tl-tab', role: 'tab', id: 'tab-card', 'data-ep': 'card', 'data-group': 'apps', 'aria-selected': 'false' }, 'Topic card');
  tabs.append(tab);
  const page = h('section', { class: 'tl-page', id: 'card', role: 'tabpanel', 'aria-labelledby': 'tab-card', hidden: true });
  [...root.querySelectorAll('.tl-page')].pop().after(page);
  function show() {
    root.querySelectorAll('.tl-page').forEach((p) => { p.hidden = p !== page; });
    tabs.querySelectorAll('.tl-tab').forEach((b) => b.setAttribute('aria-selected', b === tab ? 'true' : 'false'));
    try { history.replaceState(null, '', '#card'); } catch (e) { /* ignore */ }
    load();
  }
  tab.addEventListener('click', show);
  tabs.addEventListener('click', (e) => { const b = e.target.closest('.tl-tab'); if (b && b !== tab) { page.hidden = true; tab.setAttribute('aria-selected', 'false'); } });

  const sel = h('select', { 'aria-label': 'Topic' });
  const find = h('input', { class: 'ep-input short', type: 'search', placeholder: 'Find a ticker', 'aria-label': 'Find a ticker' });
  const msg = h('span', { class: 'ep-msg' });
  const frame = h('iframe', { class: 'card-frame', title: 'Topic card preview' });
  let all = [], want = null;
  const exp = (format) => async () => {
    if (!sel.value) return;
    msg.textContent = format === 'xlsx' ? 'Building the workbook…' : 'Saving…';
    try {
      const r = await (await fetch('/api/card/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ topic: sel.value, format }) })).json();
      if (r.error) throw new Error(r.error);
      if (r.url) { const a = h('a', { href: r.url, download: '' }); document.body.append(a); a.click(); a.remove(); msg.textContent = 'Downloaded.'; }
      else msg.textContent = 'Saved to ' + r.path;
    } catch (e) { msg.textContent = e.message; }
  };
  page.append(h('div', { class: 'tl-card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Choose a topic'),
      h('span', { class: 'tl-note' }, 'One topic from the latest pull. The card is short; the Excel has everything on the topic plus the whole market.')),
    h('div', { class: 'ep-new' }, find, sel,
      h('button', { class: 'btn primary', type: 'button', onclick: exp('html') }, 'Download card (HTML)'),
      h('button', { class: 'btn', type: 'button', onclick: exp('xlsx') }, 'Download Excel'), msg)),
  frame);
  const preview = () => { if (sel.value) frame.src = '/api/card/preview?topic=' + encodeURIComponent(sel.value); msg.textContent = ''; };
  sel.addEventListener('change', preview);
  find.addEventListener('input', () => {
    const q = find.value.trim().toUpperCase();
    const hit = all.find((t) => t.topic === q) || all.find((t) => t.topic.startsWith(q) || (t.name || '').toUpperCase().includes(q));
    if (q && hit && sel.value !== hit.topic) { sel.value = hit.topic; preview(); }
  });
  async function load() {
    try {
      const d = await (await fetch('/api/card/topics', { cache: 'no-store' })).json();
      const keep = sel.value;
      all = d.topics || [];
      sel.replaceChildren(...(all.length ? all.map((t) => h('option', { value: t.topic }, `#${t.rank} ${t.topic} · ${t.name || ''}`)) : [h('option', { value: '' }, 'No pull yet')]));
      if (keep && all.some((t) => t.topic === keep)) sel.value = keep;
      if (want) { if (!all.some((t) => t.topic === want)) sel.prepend(h('option', { value: want }, want)); sel.value = want; want = null; }
      preview();
    } catch (e) { msg.textContent = String(e.message || e); }
  }
  window.TLCard = { open: (t) => { want = t; show(); } };  // from Changes › Moves and Today
  if (location.hash === '#card') show();
})();
