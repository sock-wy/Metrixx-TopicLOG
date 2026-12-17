// Left navigation (Dec 17): one sidebar for the whole app, like a website. Every page is one click away; the section bar,
// the sub-tab row and the Listening to Market side menu stay in the page (hidden) and are driven from here.
// Keys (Data keys, Episode keys), Data folder and Quit move from the app bar to the foot of the sidebar.
// The app bar keeps status, Schedule, Pull now and Refresh view. Loaded after layout.js.
(function () {
  const root = document.getElementById('dash-root');
  const tabs = root && root.querySelector('.tl-tabs');
  if (!tabs || document.documentElement.dataset.edition === 'customer') return;
  const h = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v; else if (k === 'html') e.innerHTML = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  };
  const $ = (id) => document.getElementById(id);
  const ICON = {
    workbench: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    market: '<path d="m3 17 6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    apps: '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    support: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    keys: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M17 6l3 3M15 8l2 2"/>',
  };
  const svg = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;
  const NAV = [
    ['workbench', 'Workbench', [['tab-ranking', 'Algorithm & output']]],
    ['market', 'Market', [['tab-brief', 'Briefing'], ['tab-moves', 'Market moves'], ['tab-symbols', 'Topics & events']]],
    ['apps', 'Listening to Market', [['tab-stories', 'Stories', 'stories'], ['tab-studio', 'Studio'], ['tab-pub', 'Supercast summary'], ['tab-library', 'Library', 'library'],
      ['sep', 'Tools'], ['tab-card', 'Topic card'], ['tab-episode', 'Script', 'episode'], ['tab-audio', 'Audio', 'audio'], ['tab-mp4', 'Video', 'mp4']]],
    ['support', 'Support · History & Data', [['tab-sources', 'Data sources'], ['tab-ranks', 'Rank changes'], ['tab-daily', 'Daily picks'], ['tab-runs', 'Daily steps'], ['tab-market', 'Market data'], ['tab-raw', 'Raw data']]],
  ];
  const items = [];
  const nav = h('nav', { class: 'lx-nav', 'aria-label': 'Topic Log' }, NAV.map(([g, label, kids]) => h('div', { class: 'lx-nav-sec', 'data-g': g },
    h('p', { class: 'lx-nav-h' }, h('span', { class: 'lx-nav-ico', html: svg(g) }), label),
    kids.map(([id, l, count]) => {
      if (id === 'sep') return h('p', { class: 'lx-nav-sep' }, l);
      if (!$(id)) return null;
      const b = h('button', { type: 'button', class: 'lx-nav-item', 'data-tab': id, onclick: () => { const t = $(id); if (t) { t.click(); window.scrollTo({ top: 0 }); } } },
        h('span', null, l), count ? h('span', { class: 'lx-nav-n', 'data-count': count }) : null);
      items.push(b); return b;
    }))));

  // keys and machine actions at the foot
  const foot = h('div', { class: 'lx-nav-foot' }, h('p', { class: 'lx-nav-h' }, h('span', { class: 'lx-nav-ico', html: svg('keys') }), 'Keys & app'));
  const move = (id, label) => { const e = $(id); if (!e) return; if (label) e.textContent = label; foot.append(e); };
  move('ab-keybtn', 'Data keys'); move('ab-key'); move('ab-keyform');
  move('ab-epkeys', 'Episode keys'); move('ab-keysform');
  move('ab-folder', 'Data folder'); move('ab-quit');
  const side = h('aside', { class: 'lx-side' }, nav, foot);
  document.body.append(side);
  document.body.classList.add('lx-side-on');

  // keep the sidebar under the (sticky) app bar
  const bar = document.querySelector('.app-bar');
  const fit = () => { document.documentElement.style.setProperty('--lx-bar-h', (bar ? bar.offsetHeight : 0) + 'px'); };
  fit(); window.addEventListener('resize', fit); if (bar && window.ResizeObserver) new ResizeObserver(fit).observe(bar);

  // which page is showing
  function sync() {
    const sel = tabs.querySelector('.tl-tab[aria-selected="true"]');
    const id = sel ? sel.id : 'tab-ranking';
    items.forEach((b) => b.setAttribute('aria-current', b.dataset.tab === id ? 'page' : 'false'));
    nav.querySelectorAll('.lx-nav-sec').forEach((s) => s.classList.toggle('on', !!s.querySelector('[aria-current="page"]')));
  }
  new MutationObserver(sync).observe(tabs, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
  sync();

  // counts from the Listening to Market menu (Library list)
  const appsNav = root.querySelector('.apps-nav');
  function counts() { nav.querySelectorAll('[data-count]').forEach((s) => { const src = appsNav && appsNav.querySelector(`[data-count="${s.dataset.count}"]`); s.textContent = src ? src.textContent : ''; }); }
  if (appsNav) new MutationObserver(counts).observe(appsNav, { subtree: true, childList: true, characterData: true });
  counts();
})();
