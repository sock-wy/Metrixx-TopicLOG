// Shared "Publish" box for both Apps tools (Episode, Generating MP4): summary, title (<= 25) and description (<= 40)
// for Supercast. Claude writes them from the script or transcript; you can edit, save and copy them.
// window.TLPublish.box({ pub, busy, canWrite, write: async () => newPub, save: async ({title, description, summary}) => newPub })
(function () {
  const TMAX = 25, DMAX = 40;
  const h = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  };
  function box(o) {
    let pub = o.pub || {};
    const t = h('input', { class: 'ep-input', maxlength: '60', 'aria-label': 'Episode title for Supercast' });
    const d = h('input', { class: 'ep-input', maxlength: '80', 'aria-label': 'Episode description for Supercast' });
    const s = h('textarea', { class: 'mkr-ta pub-sum', rows: '3', 'aria-label': 'Summary' });
    const tc = h('span', { class: 'pub-n' }), dc = h('span', { class: 'pub-n' });
    const msg = h('span', { class: 'ep-msg' });
    const fill = () => { t.value = pub.title || ''; d.value = pub.description || ''; s.value = pub.summary || ''; count(); };
    const count = () => {
      tc.textContent = `${t.value.length}/${TMAX}`; tc.classList.toggle('over', t.value.length > TMAX);
      dc.textContent = `${d.value.length}/${DMAX}`; dc.classList.toggle('over', d.value.length > DMAX);
    };
    [t, d, s].forEach((x) => x.addEventListener('input', () => { count(); saveBtn.disabled = false; }));
    const writeBtn = h('button', { class: 'btn' + (pub.title ? '' : ' primary'), type: 'button', disabled: !!o.busy || !o.canWrite,
      title: o.canWrite ? 'Claude reads the script or transcript and writes all three' : 'Needs a script or a transcript first',
      onclick: async () => {
        writeBtn.disabled = true; msg.textContent = 'Claude is writing…';
        try { const p = await o.write(); if (p) { pub = p; fill(); } msg.textContent = p ? '' : 'Working… this updates by itself.'; }
        catch (e) { msg.textContent = e.message; }
        writeBtn.disabled = false;
      } }, o.busy === 'publish' ? 'Writing…' : pub.title ? 'Rewrite with Claude' : 'Write with Claude');
    const saveBtn = h('button', { class: 'btn', type: 'button', disabled: true, onclick: async () => {
      if (t.value.length > TMAX || d.value.length > DMAX) { msg.textContent = `Keep the title to ${TMAX} and the description to ${DMAX} characters.`; return; }
      try { const p = await o.save({ title: t.value, description: d.value, summary: s.value }); if (p) pub = p; saveBtn.disabled = true; msg.textContent = 'Saved.'; }
      catch (e) { msg.textContent = e.message; }
    } }, 'Save');
    const copyBtn = h('button', { class: 'btn', type: 'button', onclick: async () => {
      const text = `Title: ${t.value}\nDescription: ${d.value}\n\n${s.value}`;
      try { await navigator.clipboard.writeText(text); msg.textContent = 'Copied.'; } catch (e) { msg.textContent = 'Copy blocked: select the text instead.'; }
    } }, 'Copy');
    fill();
    return h('div', { class: 'pub-box' },
      h('div', { class: 'pub-head' }, h('b', null, 'Publish · Supercast'), h('span', { class: 'ep-msg' },
        pub.error ? 'Last try failed: ' + pub.error : !pub.at && pub.title ? 'Typed in by hand' : pub.at ? `Written ${new Date(pub.at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}${pub.from ? ' from the ' + pub.from : ''}${pub.edited ? ' · edited' : ''}` : 'Not written yet')),
      h('label', { class: 'pub-f' }, h('span', null, 'Title'), t, tc),
      h('label', { class: 'pub-f' }, h('span', null, 'Description'), d, dc),
      h('label', { class: 'pub-f pub-s' }, h('span', null, 'Summary'), s),
      h('div', { class: 'ep-row' }, writeBtn, saveBtn, copyBtn, msg));
  }
  window.TLPublish = { box, TMAX, DMAX };
})();
