'use strict';
/* Project / URL -> Word, PPT & Video workspace (4 steps: source, sections, edit, output).
   Text from the server comes from scraped pages, so it is untrusted: every node is built with h()
   (text nodes + setAttribute), never innerHTML, and links/images must pass safeUrl(). */
(() => {
  const BASE = '/api/auto-doc-ppt-video';
  const KEY = 'kvs.docgen.v1';
  const DOUBT = 0.35;
  const MAX_FAILS = 20;   // failed polls in a row (20 s or more) before asking the user

  const STEPS = [['ប្រភព', 'Source'], ['ផ្នែក', 'Sections']];
  const JOB_TITLE = {
    analyze: '🔍 កំពុងវិភាគប្រភព…', plan: '⚙ កំពុងរៀបចំឯកសារ…', generate: '⚙ កំពុងបង្កើតឯកសារ…',
  };
  const SEC_KIND = { page: '🌐 ទំព័រ', readme: '📘 README', routes: '🔀 Routes', structure: '🗂 រចនាសម្ព័ន្ធ' };
  const SLIDE_KIND = { overview: 'ទិដ្ឋភាពទូទៅ', features: 'មុខងារ', section: 'ផ្នែក', summary: 'សង្ខេប' };
  const TEMPLATES = [
    ['tutorial', '📘 ណែនាំ (Tutorial / User Guide)'], ['presentation', '📊 បទបង្ហាញ (Presentation)'],
    ['report', '📑 របាយការណ៍ (Formal Report)'], ['entertainment', '🎉 កម្សាន្ត (Entertainment)'],
    ['comedy', '😄 កំប្លែង (Comedy / Fun)'],
  ];
  const ROLES = ['Admin', 'Manager', 'Staff / Cashier', 'Customer / User'];
  const FILES = {
    word: ['📄', 'Word (.docx)'], ppt: ['📊', 'PowerPoint (.pptx)'], video: ['🎬', 'Video (.mp4)'], srt: ['💬', 'Subtitle (.srt)'],
  };

  const fresh = () => ({
    step: 1, type: 'directory', source: '', maxPages: 12, login: false,
    opt: { language: 'km', template_style: 'tutorial', company_name: '', role_name: '', use_ai: true },
    analysis: null, picked: [],
    plan: null, planAid: null, planSig: '', dirty: false, rev: 0, cur: 0,
    fmt: { word: true, ppt: true, video: false }, voice: '', voiceMode: 'single', captions: true,
    result: null, resultJob: null, resultRev: 0, job: null,
  });

  let D = load();           // the document being made; kept in localStorage so a reload loses nothing
  let job = null;           // running job: {id, kind, t0, meta, st, lost, ...}
  let note = null;          // {error, text}
  let ui = null;            // DOM of the workspace, built on first open
  let isOpen = false, opener = null, inerted = [];
  let voices = null;        // groups from /voices
  let lastDel = null;       // last deleted slide, for undo
  const removedShots = new WeakMap();

  /* ---------------------------------------------------------------- helpers */
  const list = v => (Array.isArray(v) ? v : []);
  const str = v => (v === null || v === undefined ? '' : String(v));
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const errText = e => {
    const m = str(e?.message || e);
    return !m || m.includes('[object') ? 'ទិន្នន័យដែលបានផ្ញើមិនត្រឹមត្រូវ (Invalid request)' : m;
  };
  function safeUrl(u, params) {
    if (typeof u !== 'string' || !u) return null;
    try {
      const x = new URL(u, location.origin);
      if (x.origin !== location.origin || !x.pathname.startsWith('/api/')) return null;
      for (const [k, v] of Object.entries(params || {})) x.searchParams.set(k, v);
      return x.pathname + x.search;
    } catch { return null; }
  }
  function fmtSize(n) {
    n = +n || 0;
    if (n >= 1048576) return `${(n / 1048576).toFixed(1)} MB`;
    return n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
  }
  function load() {
    const d = fresh();
    try {
      const s = JSON.parse(localStorage.getItem(KEY) || 'null');
      if (s && typeof s === 'object') {
        Object.assign(d, s, { opt: { ...d.opt, ...s.opt }, fmt: { ...d.fmt, ...s.fmt } });
        if (!d.analysis) d.step = 1;
        else if (d.step > 2 && !d.plan) d.step = 2;
      }
    } catch { return fresh(); }
    return d;
  }
  let saveT = 0;
  function persist(now) {
    clearTimeout(saveT);
    const go = () => { try { localStorage.setItem(KEY, JSON.stringify(D)); } catch { /* storage full: the open page still has it */ } };
    if (now) go(); else saveT = setTimeout(go, 300);
  }
  window.addEventListener('pagehide', () => { if (ui) persist(true); });

  function field(label, control, hint) {
    const id = control.id || (control.id = `dg_${uid()}`);
    const hid = hint ? `${id}_h` : null;
    if (hid) control.setAttribute('aria-describedby', hid);
    return h('div', { class: 'dg-field' }, h('label', { for: id }, label), control, hint ? h('div', { class: 'hint', id: hid }, hint) : null);
  }
  function select(opts, value, onchange) {
    const el = h('select', {}, ...opts.map(([v, l]) => h('option', { value: v }, l)));
    el.value = value;
    el.onchange = () => onchange(el.value);
    return el;
  }
  function text(value, oninput, attrs = {}) {
    const el = h(attrs.rows ? 'textarea' : 'input', attrs.rows ? attrs : { type: 'text', ...attrs });
    el.value = str(value);
    el.oninput = () => oninput(el.value);
    return el;
  }
  function check(label, value, onchange, hint) {
    const box = h('input', { type: 'checkbox' });
    box.checked = !!value;
    box.onchange = () => onchange(box.checked);
    return h('label', { class: 'dg-check' }, box, h('span', {}, label, hint ? h('small', {}, hint) : null));
  }
  function shotImg(url, alt, cls) {
    const u = safeUrl(url);
    const empty = () => h('div', { class: `${cls} dg-noshot`, 'aria-hidden': 'true' }, '🖼');
    if (!u) return empty();
    const img = h('img', { class: cls, src: u, alt, loading: 'lazy' });
    img.onerror = () => img.replaceWith(empty());
    return img;
  }
  function warnBox(items) {
    items = list(items).map(str).filter(Boolean);
    if (!items.length) return null;
    return h('details', { class: 'dg-warn', open: items.length <= 3 },
      h('summary', {}, `⚠ ចំណាំ (${items.length})`), h('ul', {}, ...items.map(w => h('li', {}, w))));
  }

  /* ---------------------------------------------------------------- open / close */
  function open() {
    if (isOpen) return;
    if (!ui) build();
    opener = document.activeElement;
    try { pause(); } catch { /* the editor has not started yet */ }
    isOpen = true;
    ui.root.classList.remove('hidden');
    inerted = [...document.body.children].filter(el => el !== ui.root && el.id !== 'toast' && el.tagName !== 'SCRIPT' && !el.inert);
    inerted.forEach(el => { el.inert = true; });
    document.body.classList.add('dg-open');
    render();
    ui.root.focus();
    if (!job && D.step === 1) $('#dgSource')?.focus();
    if (job?.lost) resume();
  }
  function close() {
    if (!isOpen) return;
    isOpen = false;
    $('video', ui.root)?.pause();
    toggleHistory(false);
    persist(true);
    ui.root.classList.add('hidden');
    document.body.classList.remove('dg-open');
    inerted.forEach(el => { el.inert = false; });
    if (opener?.isConnected && opener !== document.body) opener.focus();
  }

  const isField = el => /^(TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable
    || (el.tagName === 'INPUT' && !/^(checkbox|radio|button)$/.test(el.type));

  // Window + capture runs before the editor's own document-level shortcuts. Nothing in the workspace listens for
  // keydown, so the event can stop here; the browser's own handling (typing, Space on a button) still happens.
  window.addEventListener('keydown', ev => {
    if (!isOpen) return;
    ev.stopImmediatePropagation();
    if (ev.isComposing) return;
    const key = str(ev.key).toLowerCase();
    if ((ev.ctrlKey || ev.metaKey) && (key === 's' || key === 'e')) { ev.preventDefault(); persist(true); return; }
    if ((ev.ctrlKey || ev.metaKey) && key === 'a' && !isField(ev.target)) { ev.preventDefault(); return; }   // not the whole page
    if (key !== 'escape') return;
    if (isField(ev.target) && ui.root.contains(ev.target)) { (ui.drawerOpen ? ui.drawer : ui.root).focus(); return; }
    if (ui.drawerOpen) toggleHistory(false); else close();
  }, true);

  function build() {
    ui = { drawerOpen: false };
    ui.steps = h('ol', { class: 'dg-steps' });
    ui.note = h('div', { class: 'dg-note hidden', role: 'alert' });
    ui.body = h('div', { class: 'dg-body' });
    ui.prog = buildProgress();
    ui.foot = h('div', { class: 'dg-foot' });
    ui.history = h('button', { type: 'button', onclick: () => toggleHistory(true) }, '🕘 ប្រវត្តិ');
    ui.fresh = h('button', { type: 'button', onclick: newDoc }, '＋ ឯកសារថ្មី');
    ui.shell = h('div', { class: 'dg-shell' },
      h('div', { class: 'dg-head' },
        h('h2', { id: 'dgTitle' }, '📊 Project / URL → Word, PPT & Video'),
        h('div', { class: 'dg-head-btns' }, ui.history, ui.fresh,
          h('button', { type: 'button', id: 'dgClose', onclick: close, title: 'Esc' }, '✕ បិទ'))),
      h('nav', { 'aria-label': 'ជំហាន (Steps)' }, ui.steps),
      ui.note, h('div', { class: 'dg-main' }, ui.body, ui.prog.el), ui.foot);
    ui.drawerList = h('div', { class: 'dg-hist' });
    ui.drawer = h('aside', { class: 'dg-drawer', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'dgHistTitle', tabindex: '-1' },
      h('div', { class: 'dg-drawer-head' }, h('h3', { id: 'dgHistTitle' }, '🕘 ប្រវត្តិឯកសារ (History)'),
        h('button', { type: 'button', onclick: () => toggleHistory(false) }, '✕ បិទ')),
      ui.drawerList);
    ui.scrim = h('div', { class: 'dg-scrim hidden', onclick: ev => { if (ev.target === ui.scrim) toggleHistory(false); } }, ui.drawer);
    ui.root = h('div', { id: 'docgen', class: 'dg hidden', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'dgTitle', tabindex: '-1' },
      ui.shell, ui.scrim);
    // a file dropped here must not be uploaded to the project behind the window
    for (const t of ['dragover', 'drop']) ui.root.addEventListener(t, ev => { if (ev.dataTransfer?.types.includes('Files')) ev.preventDefault(); ev.stopPropagation(); });
    document.body.append(ui.root);
  }

  /* ---------------------------------------------------------------- render */
  const canGo = n => n === 1 || (n === 2 ? !!D.analysis : !!D.plan);
  function go(n) {
    if (job || !canGo(n)) return;
    D.step = n; note = null;
    persist(); render();
    ui.body.scrollTop = 0;
    if (!ui.root.contains(document.activeElement)) ui.root.focus();
  }
  function setNote(msg, error = true) {
    note = msg ? { text: msg, error } : null;
    renderNote();
  }
  function renderNote() {
    ui.note.className = `dg-note${note ? (note.error ? ' error' : '') : ' hidden'}`;
    ui.note.replaceChildren(...(note ? [h('span', {}, note.text),
      h('button', { type: 'button', 'aria-label': 'បិទសារ', onclick: () => setNote('') }, '✕')] : []));
  }
  function render() {
    if (!ui) return;
    const at = D.step;
    ui.steps.replaceChildren(...STEPS.map(([km, en], i) => {
      const n = i + 1;
      return h('li', { class: n === at ? 'on' : n < at ? 'done' : '' },
        h('button', { type: 'button', disabled: !!job || !canGo(n), 'aria-current': n === at ? 'step' : null, onclick: () => go(n) },
          h('b', {}, n < at ? '✓' : String(n)), h('span', {}, km, h('small', {}, en))));
    }));
    renderNote();
    ui.fresh.disabled = !!job;
    ui.body.classList.toggle('hidden', !!job);
    ui.foot.classList.toggle('hidden', !!job);
    ui.prog.el.classList.toggle('hidden', !job);
    if (job) { ui.body.replaceChildren(); paintJob(); return; }
    const [body, foot] = [step1, step2, step3, step4][at - 1]();
    ui.body.className = `dg-body dg-s${at}`;
    ui.body.replaceChildren(...body.filter(Boolean));
    ui.foot.replaceChildren(
      at > 1 ? h('button', { type: 'button', onclick: () => go(at - 1) }, '← ថយក្រោយ') : h('span'),
      h('div', { class: 'dg-foot-r' }, ...foot.filter(Boolean)));
  }
  const nextBtn = (label, onclick, extra = {}) => h('button', { type: 'button', class: 'primary dg-next', onclick, ...extra }, label);

  /* ---------------------------------------------------------------- 1. source */
  function step1() {
    const typeBtns = [['directory', '📁 Folder គម្រោង', 'កូដក្នុងកុំព្យូទ័រ (Local project)'],
      ['url', '🌐 គេហទំព័រ / URL', 'Web App ក្នុងម៉ាស៊ីន ឬ Online']].map(([v, l, d]) => {
      const r = h('input', { type: 'radio', name: 'dgType', value: v });
      r.onchange = () => { D.type = v; setNote(''); sync(); persist(); };
      return h('label', { class: 'dg-choice' }, r, h('span', {}, h('b', {}, l), h('small', {}, d)));
    });
    const src = text(D.source, v => {
      D.source = v;
      const t = /^\s*https?:\/\//i.test(v) ? 'url' : /^\s*"?([a-z]:[\\/]|\\\\)/i.test(v) ? 'directory' : D.type;
      if (t !== D.type) { D.type = t; sync(); }
      loginSoon(); persist();
    }, { id: 'dgSource', autocomplete: 'off', spellcheck: 'false' });
    const lab = h('label', { for: 'dgSource' });
    const browse = h('button', { type: 'button' }, '📁 រើស Folder');
    browse.onclick = async () => {
      browse.disabled = true; browse.textContent = '⏳ សូមរើសក្នុងបង្អួចដែលបានបើក…';
      try {
        const { path } = await api(`${BASE}/browse-dir`);
        if (path) { D.source = str(path); src.value = D.source; persist(); }
      } catch (e) { setNote(errText(e)); }
      browse.disabled = false; browse.textContent = '📁 រើស Folder';
    };
    const pages = h('input', { type: 'number', min: 1, max: 40, step: 1, value: D.maxPages });
    pages.oninput = () => { const n = parseInt(pages.value, 10); if (n) { D.maxPages = clamp(n, 1, 40); persist(); } };
    pages.onchange = () => { pages.value = D.maxPages; };
    const saved = h('div', { class: 'dg-login', 'aria-live': 'polite' });
    const login = check('🔐 ត្រូវ Login មុនចូលមើល', D.login, v => { D.login = v; checkLogin(); persist(); },
      'កម្មវិធីនឹងបើក Browser ឱ្យអ្នក Login ដោយខ្លួនឯង រួចបន្តវិភាគ');
    const urlOnly = h('div', { class: 'dg-urlonly' }, login, saved);

    let loginT = 0, ask = 0;
    const loginSoon = () => { clearTimeout(loginT); loginT = setTimeout(checkLogin, 600); };
    async function checkLogin() {
      const my = ++ask, source = cleanSource();
      saved.replaceChildren();
      if (D.type !== 'url' || !D.login || !/^https?:\/\/[^/]/i.test(source)) return;
      let r;
      try { r = await api(`${BASE}/login?source=${encodeURIComponent(source)}`); } catch { return; }
      if (my !== ask || !saved.isConnected) return;
      if (!r.saved) { saved.append(h('span', { class: 'hint' }, 'មិនទាន់មាន Login រក្សាទុកសម្រាប់គេហទំព័រនេះទេ')); return; }
      const forget = h('button', { type: 'button' }, '🗑 បំភ្លេច Login');
      forget.onclick = async () => {
        forget.disabled = true;
        try { await api(`${BASE}/forget-login`, { method: 'POST', body: { source } }); toast('✓ បានលុប Login ដែលរក្សាទុក'); checkLogin(); }
        catch (e) { forget.disabled = false; setNote(errText(e)); }
      };
      saved.append(h('span', { class: 'dg-ok' }, '✓ មាន Login រក្សាទុករួចហើយ'), forget);
    }
    function sync() {
      const url = D.type === 'url';
      typeBtns.forEach(b => { const r = $('input', b); r.checked = r.value === D.type; });
      lab.textContent = url ? 'អាសយដ្ឋានគេហទំព័រ (URL)' : 'ទីតាំង Folder គម្រោង';
      src.placeholder = url ? 'ឧ. http://localhost:3000 ឬ https://example.com' : 'ឧ. C:\\my-project';
      browse.classList.toggle('hidden', url);
      urlOnly.classList.toggle('hidden', !url);
      checkLogin();
    }
    const form = h('form', { class: 'dg-card dg-source', onsubmit: ev => { ev.preventDefault(); analyze(); } },
      h('h3', {}, 'តើអ្នកចង់បង្កើតឯកសារពីអ្វី?'),
      h('div', { class: 'dg-choices', role: 'radiogroup', 'aria-label': 'ប្រភេទប្រភព (Source type)' }, ...typeBtns),
      h('div', { class: 'dg-field' }, lab, h('div', { class: 'dg-inline' }, src, browse)),
      urlOnly, h('p', { class: 'hint' }, 'ខ្លឹមសារយកចេញពីប្រភពពិតប៉ុណ្ណោះ។ អ្នកអាចកែអត្ថបទទាំងអស់មុនបង្កើតឯកសារ។'));
    sync();
    return [[form], [D.analysis ? h('button', { type: 'button', onclick: () => go(2) }, 'ទៅលទ្ធផលមុន →') : null, nextBtn('🔍 វិភាគ (Analyze)', analyze)]];
  }
  function cleanSource() {
    let s = D.source.trim().replace(/^"(.*)"$/, '$1').trim();
    if (D.type === 'url' && s && !/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) {
      s = (/^(localhost|\d+\.\d+\.\d+\.\d+)([:/]|$)/i.test(s) ? 'http://' : 'https://') + s;
    }
    return s;
  }
  function analyze() {
    const source = cleanSource();
    const bad = !source ? (D.type === 'url' ? 'សូមបញ្ចូល URL ជាមុនសិន' : 'សូមរើស Folder គម្រោងជាមុនសិន')
      : D.type === 'url' && !/^https?:\/\/[^/]/i.test(source) ? 'URL ត្រូវចាប់ផ្តើមដោយ http:// ឬ https://' : '';
    if (bad) { setNote(bad); $('#dgSource')?.focus(); return; }
    if (D.plan && D.dirty && !confirm('អ្នកបានកែ Slide រួចហើយ។ ការវិភាគថ្មីនឹងលុបការកែទាំងនោះ។ បន្តទេ?')) return;
    D.source = source;
    startJob('analyze', {
      source, source_type: D.type, interactive_login: D.type === 'url' && D.login, max_pages: D.maxPages,
    });
  }

  /* ---------------------------------------------------------------- 2. sections */
  const sections = () => list(D.analysis?.sections);
  const planSig = () => JSON.stringify([D.analysis?.analysis_id, D.picked, D.opt]);
  function step2() {
    const a = D.analysis, o = D.opt, secs = sections();
    const count = h('span', { class: 'dg-count', 'aria-live': 'polite' });
    const boxes = [];
    const foot = h('div', { class: 'dg-foot-r' });
    const changed = () => {
      count.textContent = `បានរើស ${D.picked.length}/${secs.length}`;
      const btnLabel = o.output_format === 'video'
        ? '🎬 បញ្ជូនចូល Timeline'
        : '⚡ បង្កើតឯកសារ →';
      foot.replaceChildren(nextBtn(btnLabel, plan, { disabled: !D.picked.length }));
      persist();
    };
    const pickAll = on => { D.picked = on ? secs.map(s => s.index) : []; boxes.forEach(b => { b.checked = on; }); changed(); };
    const cards = secs.map(s => {
      const box = h('input', { type: 'checkbox' });
      box.checked = D.picked.includes(s.index);
      box.onchange = () => { D.picked = secs.map(x => x.index).filter(i => (i === s.index ? box.checked : D.picked.includes(i))); changed(); };
      boxes.push(box);
      return h('label', { class: 'dg-sec' }, shotImg(s.shot, '', 'dg-sec-shot'),
        h('div', { class: 'dg-sec-txt' },
          h('div', { class: 'dg-sec-top' }, box, h('b', {}, str(s.title) || '(គ្មានចំណងជើង)')),
          h('span', { class: 'dg-tag' }, SEC_KIND[s.kind] || str(s.kind)),
          h('p', {}, str(s.preview)),
          s.source ? h('small', { class: 'dg-src', title: str(s.source) }, str(s.source)) : null));
    });
    const set = k => v => { o[k] = v; changed(); };
    if (!o.output_format) o.output_format = 'word';
    if (o.include_screenshots === undefined) o.include_screenshots = true;
    if (!o.voice) o.voice = 'km-KH-SreymomNeural';
    if (!o.voice_mode) o.voice_mode = 'single';

    const voiceBox = h('div', { style: o.output_format === 'video' ? '' : 'display:none' },
      field('សំឡេង AI (AI Voice)', select([
        ['km-KH-SreymomNeural', '🇰🇭 ខ្មែរ - ស្រីមុំ (Female)'],
        ['km-KH-PisethNeural', '🇰🇭 ខ្មែរ - ពិសិដ្ឋ (Male)'],
        ['en-US-AriaNeural', '🇺🇸 English - Aria (Female)'],
        ['en-US-GuyNeural', '🇺🇸 English - Guy (Male)'],
      ], o.voice, set('voice'))),
      field('អ្នកអាន (Voice Mode)', select([
        ['single', '☝ អ្នកអានតែមួយ (Single)'],
        ['multi', '✋ អ្នកអានច្រើន (Multi-Speaker)'],
      ], o.voice_mode, set('voice_mode'))));

    const side = h('aside', { class: 'dg-side dg-card', 'aria-label': 'ជម្រើសឯកសារ (Options)' },
      h('h3', {}, 'ជម្រើសឯកសារ'),
      field('ប្រភេទឯកសារ (ជ្រើសបានតែមួយ)', select([
        ['word', '📄 Word (.docx) — Final'],
        ['ppt', '📊 PowerPoint (.pptx) — Final'],
        ['video', '🎬 Video — បញ្ជូនចូល Timeline'],
      ], o.output_format, v => {
        o.output_format = v;
        voiceBox.style.display = v === 'video' ? '' : 'none';
        changed();
      })),
      check('🖼 យកទាំង Screenshot ផង', o.include_screenshots, set('include_screenshots'), 'បើដោះធីក នឹងយកតែទិន្នន័យអត្ថបទប៉ុណ្ណោះ។'),
      field('ភាសា (Language)', select([['km', 'ភាសាខ្មែរ'], ['en', 'English']], o.language, set('language'))),
      field('រចនាប័ទ្ម (Template)', select(TEMPLATES, o.template_style, set('template_style'))),
      field('ក្រុមហ៊ុន / Brand', text(o.company_name, set('company_name'), { placeholder: 'មិនបាច់ក៏បាន', maxlength: 80 })),
      field('សម្រាប់តួនាទី (Role)', text(o.role_name, set('role_name'), { list: 'dgRoles', placeholder: 'ឧ. Admin, Staff…', maxlength: 60 })),
      h('datalist', { id: 'dgRoles' }, ...ROLES.map(r => h('option', { value: r }))),
      voiceBox,
      check('✨ ប្រើ AI ពន្យល់', o.use_ai, set('use_ai'), 'AI ក្នុងម៉ាស៊ីនសរសេរការពន្យល់ពេញលេញ ជំនួសអត្ថបទដើម។ ចំណាយពេលយូរជាង។'));
    const main = h('div', { class: 'dg-secs-wrap' },
      h('div', { class: 'dg-intro' }, h('h3', {}, str(a.title) || '(គ្មានចំណងជើង)'),
        a.summary ? h('p', {}, str(a.summary)) : null,
        h('div', { class: 'dg-chips' }, ...list(a.tech_stack).map(t => h('span', { class: 'dg-chip' }, str(t)))),
        list(a.features).length ? h('details', { class: 'dg-feats' }, h('summary', {}, `មុខងារដែលរកឃើញ (${a.features.length})`),
          h('ul', {}, ...a.features.map(f => h('li', {}, str(f))))) : null),
      warnBox(a.warnings),
      h('div', { class: 'dg-bar' }, h('b', {}, 'រើសផ្នែកដែលត្រូវដាក់ក្នុងឯកសារ'), count,
        h('button', { type: 'button', onclick: () => pickAll(true) }, 'រើសទាំងអស់'),
        h('button', { type: 'button', onclick: () => pickAll(false) }, 'ដោះទាំងអស់')),
      secs.length ? h('div', { class: 'dg-secs' }, ...cards) : h('p', { class: 'dg-empty' }, 'រកមិនឃើញផ្នែកណាមួយទេ។ សូមសាកប្រភពផ្សេង ឬបន្ថែមចំនួនទំព័រ។'));
    changed();
    return [[main, side], [foot]];
  }
  function plan() {
    if (!D.picked.length) return setNote('សូមរើសយ៉ាងហោចណាស់មួយផ្នែក');
    if (D.plan && D.dirty && !confirm('អ្នកបានកែ Slide រួចហើយ។ ការរៀបចំថ្មីនឹងសរសេរជំនួសការកែទាំងនោះ។ បន្តទេ?')) return;
    const aid = D.analysis.analysis_id;
    startJob('plan', {
      analysis_id: aid, sections: [...D.picked], ...D.opt,
      company_name: D.opt.company_name.trim(), role_name: D.opt.role_name.trim(),
    }, { aid, sig: planSig() });
  }

  /* ---------------------------------------------------------------- 3. edit (D.cur: -1 = the document itself) */
  const doubtful = s => typeof s.check === 'number' && s.check < DOUBT;
  function step3() {
    const p = D.plan, slides = p.slides;
    D.cur = clamp(Math.trunc(+D.cur) || 0, -1, slides.length - 1);
    if (lastDel?.plan !== p) lastDel = null;
    const touch = () => { D.dirty = true; D.rev++; persist(); };
    const items = h('div', { class: 'dg-slides' });
    const editor = h('section', { class: 'dg-editor dg-card', 'aria-label': 'កែ Slide' });
    const tool = (icon, label, onclick) => h('button', { type: 'button', title: label, 'aria-label': label, onclick }, icon);
    const next = nextBtn('បន្តទៅបង្កើត →', () => go(4));

    const label = (s, i) => [
      h('span', { class: 'dg-num' }, String(i + 1)), shotImg(s.shot, '', 'dg-mini'),
      h('span', { class: 'dg-sl-txt' }, h('b', {}, str(s.title).trim() || '(គ្មានចំណងជើង)'), h('small', {}, SLIDE_KIND[s.kind] || str(s.kind))),
      doubtful(s) ? h('span', { class: 'dg-doubt', title: 'ការបកប្រែគួរពិនិត្យ' }, '⚠ ពិនិត្យ') : null];
    const btn = (i, kids) => h('button', { type: 'button', class: 'dg-sl', 'data-i': i, onclick: () => pick(i) }, ...kids);
    function marks() {
      $$('.dg-sl', items).forEach(b => {
        const on = +b.dataset.i === D.cur;
        b.classList.toggle('on', on);
        b.setAttribute('aria-current', on ? 'true' : 'false');
      });
      const none = D.cur < 0;
      up.disabled = none || D.cur === 0; down.disabled = none || D.cur >= slides.length - 1;
      dup.disabled = del.disabled = none;
      undoBtn.classList.toggle('hidden', !lastDel);
      next.disabled = !slides.length;
    }
    function drawList() {
      items.replaceChildren(btn(-1, [h('span', { class: 'dg-num' }, '📄'),
        h('span', { class: 'dg-sl-txt' }, h('b', {}, 'ព័ត៌មានឯកសារ'), h('small', {}, 'ចំណងជើង និងសេចក្តីផ្តើម'))]),
      ...slides.map((s, i) => btn(i, label(s, i))));
      marks();
    }
    const refresh = () => { $(`.dg-sl[data-i="${D.cur}"]`, items)?.replaceChildren(...label(slides[D.cur], D.cur).filter(Boolean)); };
    const reveal = () => $('.dg-sl.on', items)?.scrollIntoView({ block: 'nearest' });
    function pick(i) { D.cur = i; marks(); drawEditor(); persist(); }
    function relist(i) { D.cur = i; touch(); drawList(); drawEditor(); reveal(); }
    const move = d => { const i = D.cur, j = i + d; [slides[i], slides[j]] = [slides[j], slides[i]]; relist(j); };
    const up = tool('↑', 'រំកិលឡើងលើ', () => move(-1));
    const down = tool('↓', 'រំកិលចុះក្រោម', () => move(1));
    const dup = tool('⧉', 'ចម្លង Slide', () => { slides.splice(D.cur + 1, 0, deep(slides[D.cur])); relist(D.cur + 1); });
    const del = tool('🗑', 'លុប Slide', () => {
      lastDel = { plan: p, i: D.cur, slide: slides.splice(D.cur, 1)[0] };
      relist(Math.min(D.cur, slides.length - 1));
    });
    const add = h('button', { type: 'button', onclick: () => {
      const at = D.cur < 0 ? slides.length : D.cur + 1;
      slides.splice(at, 0, { title: '', bullets: [], narration: '', kind: 'section', source: '', shot: null, shot_id: null, check: null });
      relist(at);
      $('input', editor)?.focus();
    } }, '＋ ថែម');
    const undoBtn = h('button', { type: 'button', onclick: () => {
      const at = Math.min(lastDel.i, slides.length);
      slides.splice(at, 0, lastDel.slide);
      lastDel = null; relist(at);
    } }, '↶ យក Slide ដែលបានលុបមកវិញ');

    function drawEditor() {
      editor.scrollTop = 0;
      if (D.cur < 0) {
        const set = k => v => { p[k] = v; touch(); };
        editor.replaceChildren(h('h3', {}, '📄 ព័ត៌មានឯកសារ'),
          field('ចំណងជើង (Title)', text(p.title, set('title'), { maxlength: 200 })),
          field('ចំណងជើងរង (Subtitle)', text(p.subtitle, set('subtitle'))),
          field('សេចក្តីផ្តើម (Overview)', text(p.overview, set('overview'), { rows: 9 })));
        return;
      }
      const s = slides[D.cur];
      const set = k => v => { s[k] = v; touch(); if (k === 'title') refresh(); };
      const shot = h('div', { class: 'dg-shotbox' });
      const shotBtn = (txt, fn) => h('button', { type: 'button', onclick: () => { fn(); touch(); refresh(); drawShot(); $('button', shot)?.focus(); } }, txt);
      const drawShot = () => {
        const old = removedShots.get(s);
        shot.replaceChildren(h('div', { class: 'dg-lab' }, 'រូបអេក្រង់ (Screenshot)'), shotImg(s.shot, 'រូបអេក្រង់នៃ Slide នេះ', 'dg-shot'),
          s.shot_id || s.shot ? shotBtn('✕ ដករូបចេញ', () => { removedShots.set(s, { shot: s.shot, shot_id: s.shot_id }); s.shot = s.shot_id = null; })
            : old ? shotBtn('↶ ដាក់រូបមកវិញ', () => { Object.assign(s, old); removedShots.delete(s); })
              : h('div', { class: 'hint' }, 'Slide នេះគ្មានរូប'));
      };
      drawShot();
      editor.replaceChildren(...[
        h('h3', {}, `Slide ${D.cur + 1} / ${slides.length}`),
        doubtful(s) ? h('div', { class: 'dg-doubtbar' }, h('span', {}, '⚠ ការបកប្រែដោយម៉ាស៊ីនប្រហែលមិនត្រឹមត្រូវ។ សូមអាន និងកែអត្ថបទនេះ។'),
          h('button', { type: 'button', onclick: () => { s.check = null; touch(); refresh(); drawEditor(); $('input', editor)?.focus(); } }, '✓ ពិនិត្យរួច')) : null,
        h('div', { class: 'dg-ed-grid' },
          h('div', {},
            field('ចំណងជើង (Title)', text(s.title, set('title'), { maxlength: 200 })),
            field('ចំណុចសំខាន់ៗ (Bullets)', text(list(s.bullets).join('\n'), v => set('bullets')(v.split('\n')), { rows: 5 }), 'មួយបន្ទាត់ = មួយចំណុច'),
            field('អត្ថបទអាន (Narration)', text(s.narration, set('narration'), { rows: 5 }), 'សំឡេង AI នឹងអានអត្ថបទនេះក្នុងវីដេអូ')),
          shot)].filter(Boolean));
    }
    drawList(); drawEditor();
    const left = h('div', { class: 'dg-left' },
      h('div', { class: 'dg-tools', role: 'toolbar', 'aria-label': 'ឧបករណ៍ Slide' }, up, down, dup, del, add), undoBtn, items);
    requestAnimationFrame(reveal);
    return [[warnBox(p.warnings), h('div', { class: 'dg-edit' }, left, editor)], [next]];
  }

  /* ---------------------------------------------------------------- 4. output */
  function step4() {
    const run = nextBtn('', generate);
    const voiceBox = h('fieldset', { class: 'dg-voice' });
    const need = h('div', { class: 'dg-need', role: 'status' }, 'សូមរើសយ៉ាងហោចណាស់មួយប្រភេទ');
    const sync = () => {
      const any = Object.values(D.fmt).some(Boolean);
      run.disabled = !any;
      run.textContent = D.result ? '⚡ បង្កើតម្តងទៀត' : '⚡ ចាប់ផ្តើមបង្កើត (Generate)';
      need.classList.toggle('hidden', any);
      voiceBox.classList.toggle('hidden', !D.fmt.video);
    };
    const fmts = ['word', 'ppt', 'video'].map(k => {
      const box = h('input', { type: 'checkbox' });
      box.checked = D.fmt[k];
      box.onchange = () => { D.fmt[k] = box.checked; sync(); persist(); };
      return h('label', { class: 'dg-choice' }, box, h('span', {}, h('b', {}, `${FILES[k][0]} ${FILES[k][1]}`)));
    });
    const voiceHost = h('div');
    voiceBox.append(h('legend', {}, 'សំឡេង និងវីដេអូ'), voiceHost,
      field('អ្នកអាន (Speakers)', select([['single', '☝ ម្នាក់អានទាំងអស់ (Single)'], ['multi', '👥 ច្រើននាក់ប្តូរវេនគ្នា (Multi)']], D.voiceMode, v => { D.voiceMode = v; persist(); })),
      check('💬 ដាក់អក្សររត់ (Captions)', D.captions, v => { D.captions = v; persist(); }));
    drawVoices(voiceHost);
    sync();
    const left = h('div', { class: 'dg-card dg-out' }, h('h3', {}, 'ប្រភេទឯកសារ'),
      h('div', { class: 'dg-fmts', role: 'group', 'aria-label': 'ប្រភេទឯកសារ (Formats)' }, ...fmts), need, voiceBox);
    return [[left, results()], [run]];
  }
  async function drawVoices(host) {
    if (!voices) {
      host.replaceChildren(h('p', { class: 'hint' }, '⏳ កំពុងផ្ទុកបញ្ជីសំឡេង…'));
      try { voices = list((await api(`${BASE}/voices`)).groups); } catch (e) {
        host.replaceChildren(h('p', { class: 'dg-need' }, errText(e)), h('button', { type: 'button', onclick: () => drawVoices(host) }, '↻ សាកម្តងទៀត'));
        return;
      }
    }
    const lang = D.plan?.language || 'km';
    const groups = voices.filter(g => (g.lang === lang || g.lang === 'any') && list(g.voices).length);
    const ids = groups.flatMap(g => g.voices.map(v => str(v.id)));
    if (!ids.includes(D.voice)) D.voice = ids[0] || '';
    if (!ids.length) { host.replaceChildren(h('p', { class: 'dg-need' }, 'គ្មានសំឡេងសម្រាប់ភាសានេះទេ')); return; }
    const sel = h('select', {}, ...groups.map(g => h('optgroup', { label: str(g.label) }, ...g.voices.map(v => h('option', { value: str(v.id) }, str(v.name))))));
    sel.value = D.voice;
    sel.onchange = () => { D.voice = sel.value; persist(); };
    host.replaceChildren(field('សំឡេង AI (Voice)', sel));
  }
  function fileRow(f) {
    const [icon, name] = FILES[f.kind] || ['📎', str(f.kind)];
    const u = safeUrl(f.url, { dl: 1 });
    return h('div', { class: 'dg-file' }, h('span', { class: 'dg-file-ico', 'aria-hidden': 'true' }, icon),
      h('div', { class: 'dg-file-txt' }, h('b', {}, name), h('small', { title: str(f.name) }, `${fmtSize(f.size)} · ${str(f.name)}`)),
      u ? h('a', { class: 'btn primary', href: u, download: str(f.name), 'aria-label': `ទាញយក ${name}` }, '⬇ ទាញយក') : h('span', { class: 'hint' }, 'មិនមាន'));
  }
  function results() {
    const r = D.result;
    if (!r) {
      return h('div', { class: 'dg-card dg-res dg-res-empty' }, h('span', { 'aria-hidden': 'true' }, '📦'),
        h('p', {}, `${str(D.plan.title)} · ${D.plan.slides.length} Slide`), h('p', { class: 'hint' }, 'ឯកសារដែលបង្កើតរួចនឹងបង្ហាញនៅទីនេះ'));
    }
    const files = list(r.files), vid = files.find(f => f.kind === 'video'), vu = vid && safeUrl(vid.url);
    const imp = h('button', { type: 'button', class: 'accent', onclick: () => importVideo(imp) }, '🎬 នាំវីដេអូចូល Media គម្រោង');
    return h('section', { class: 'dg-card dg-res', 'aria-label': 'លទ្ធផល (Results)' },
      h('h3', {}, `✅ ${str(r.title) || 'រួចរាល់'}`),
      D.resultRev !== D.rev ? h('p', { class: 'dg-need' }, 'Slide ត្រូវបានកែក្រោយពេលបង្កើតឯកសារនេះ។ ចុច «បង្កើតម្តងទៀត» ដើម្បីទទួលការកែថ្មី។') : null,
      warnBox(r.warnings),
      h('div', { class: 'dg-files' }, ...files.map(fileRow)),
      vu ? h('video', { class: 'dg-video', src: vu, controls: true, preload: 'metadata', 'aria-label': 'វីដេអូលទ្ធផល' }) : null,
      h('div', { class: 'dg-bar' }, vu ? imp : null, h('button', { type: 'button', onclick: newDoc }, '＋ ឯកសារថ្មី')));
  }
  function generate() {
    const p = D.plan, formats = Object.keys(D.fmt).filter(k => D.fmt[k]);
    const bullets = s => list(s.bullets).map(b => str(b).replace(/^\s*•\s*/, '').trim()).filter(Boolean);
    const blank = p.slides.findIndex(s => !str(s.title).trim() && !bullets(s).length && !str(s.narration).trim());
    if (!p.slides.length) return setNote('ឯកសារនេះគ្មាន Slide ទេ');
    if (blank >= 0) { D.cur = blank; go(3); setNote(`Slide ${blank + 1} ទទេ។ សូមសរសេរអត្ថបទ ឬលុបវាចោល។`); return; }
    if (D.fmt.video && (!voices || !D.voice)) return setNote('សូមរើសសំឡេង AI សម្រាប់វីដេអូជាមុនសិន');
    startJob('generate', {
      analysis_id: D.planAid, plan: { ...p, slides: p.slides.map(s => ({ ...s, bullets: bullets(s) })) },
      formats, voice: D.voice, voice_mode: D.voiceMode, captions: D.captions,
    }, { rev: D.rev });
  }
  async function importVideo(btn) {
    const pid = S.pid;
    if (!pid || !S.p) return setNote('សូមបើកគម្រោងក្នុង Editor ជាមុនសិន');
    const old = btn.textContent;
    btn.disabled = true; btn.textContent = '⏳ កំពុងនាំចូល…';
    try {
      const { media } = await api(`${BASE}/import`, { method: 'POST', body: { job_id: D.resultJob, project_id: pid } });
      if (!media?.id) throw new Error('Import បរាជ័យ');
      // same as after an upload; if another project was opened meanwhile, the server already saved it in the first one
      if (S.pid === pid) commit(() => { S.p.media[media.id] = media; }, { media: true });
      btn.textContent = '✓ នៅក្នុង Media ហើយ';
      toast('✓ បាននាំវីដេអូចូល Media។ បិទបង្អួចនេះ រួចអូសវាទៅ Timeline', false, 6000);
    } catch (e) { btn.disabled = false; btn.textContent = old; setNote(errText(e)); }
  }
  function newDoc() {
    if (job) return;
    if (D.plan && D.dirty && D.resultRev !== D.rev && !confirm('Slide ដែលអ្នកបានកែមិនទាន់បានបង្កើតជាឯកសារទេ។ ចាប់ផ្តើមឯកសារថ្មី ហើយបោះបង់វា?')) return;
    const { opt, type, maxPages, fmt, voice, voiceMode, captions } = D;
    D = { ...fresh(), opt, type, maxPages, fmt, voice, voiceMode, captions };
    note = null; lastDel = null;
    persist(true); render();
    $('#dgSource')?.focus();
  }

  /* ---------------------------------------------------------------- jobs + the shared progress panel */
  function buildProgress() {
    const P = {
      title: h('h3'), status: h('p', { class: 'dg-pstat', 'aria-live': 'polite' }), pct: h('b', {}, '0%'), time: h('span'),
      fill: h('div'),
      ok: h('button', { type: 'button', class: 'primary dg-loginok', onclick: confirmLogin }, '✅ ខ្ញុំបាន Login រួចហើយ បន្ត'),
      cancel: h('button', { type: 'button', class: 'danger', onclick: cancelJob }, '⏹ បោះបង់'),
      retry: h('button', { type: 'button', class: 'primary', onclick: () => resume() }, '↻ ភ្ជាប់ម្តងទៀត'),
    };
    P.bar = h('div', { class: 'dg-pbar', role: 'progressbar', 'aria-label': 'ដំណើរការ', 'aria-valuemin': 0, 'aria-valuemax': 100 }, P.fill);
    P.login = h('div', { class: 'dg-plogin hidden', role: 'alert' },
      h('p', {}, '🔐 បង្អួច Browser មួយបានបើក។ សូម Login ក្នុងបង្អួចនោះ រួចត្រឡប់មកចុចប៊ូតុងខាងក្រោម។'), P.ok);
    P.el = h('section', { class: 'dg-prog dg-card hidden', 'aria-label': 'ដំណើរការ (Progress)' },
      P.title, P.status, P.bar, h('div', { class: 'dg-pmeta' }, P.pct, P.time), P.login,
      h('p', { class: 'hint' }, 'អ្នកអាចបិទបង្អួចនេះបាន។ ការងារនៅតែបន្ត។'), h('div', { class: 'dg-pbtn' }, P.retry, P.cancel));
    return P;
  }
  function paintJob() {
    if (!ui || !job) return;
    const P = ui.prog, st = job.st || {}, pct = clamp(Math.round(+st.progress || 0), 0, 100);
    const put = (el, t) => { if (el.textContent !== t) el.textContent = t; };
    put(P.title, JOB_TITLE[job.kind] || '⏳');
    put(P.status, job.lost ? '⚠ បាត់ការតភ្ជាប់ទៅ Studio Server។ ការងារអាចនៅដំណើរការ។'
      : job.shaky ? '⏳ កំពុងភ្ជាប់ទៅ Server ឡើងវិញ…' : job.cancelling ? 'កំពុងបោះបង់…' : str(st.status) || 'កំពុងចាប់ផ្តើម…');
    put(P.pct, `${pct}%`);
    put(P.time, `⏱ ${dvpTime((Date.now() - job.t0) / 1000)}`);
    P.fill.style.width = `${pct}%`;
    P.bar.setAttribute('aria-valuenow', pct);
    const wait = !!st.waiting_login && !job.cancelling && !job.lost;
    if (wait && isOpen && !ui.drawerOpen && P.login.classList.contains('hidden')) requestAnimationFrame(() => P.ok.focus());
    P.login.classList.toggle('hidden', !wait);
    P.ok.disabled = Date.now() < (job.confirmedUntil || 0);
    P.cancel.disabled = !job.id || !!job.cancelling;
    P.retry.classList.toggle('hidden', !job.lost);
  }
  setInterval(() => { if (isOpen && job) paintJob(); }, 500);

  async function startJob(kind, body, meta = {}) {
    if (job) return;
    const j = job = { id: null, kind, t0: Date.now(), meta };
    note = null;
    render();
    ui.root.focus();
    try {
      j.id = (await api(`${BASE}/${kind}`, { method: 'POST', body })).job_id;
      if (!j.id) throw new Error('Server មិនបានផ្តល់លេខការងារ (job_id)');
    } catch (e) { endJob(errText(e)); return; }
    D.job = { id: j.id, kind, t0: j.t0, meta };
    persist(true);
    poll(j);
  }
  function endJob(msg, error = true) {
    job = null; D.job = null;
    note = msg ? { text: msg, error } : null;
    persist(true); render();
    if (isOpen && !ui.drawerOpen) ui.root.focus();
    if (!isOpen && msg) toast(msg, error, 6000);
  }
  async function poll(j) {
    let fails = 0, missing = 0;
    while (job === j) {
      let st = null, code = 0;
      try {
        const r = await fetch(`${BASE}/status/${encodeURIComponent(j.id)}`, { cache: 'no-store', signal: AbortSignal.timeout(15000) });
        code = r.status;
        if (r.ok) st = await r.json();
      } catch { /* counted below */ }
      if (job !== j) return;
      if (st) {
        fails = missing = 0; j.shaky = false;
        if (st.waiting_login && !j.st?.waiting_login && !isOpen) toast('🔐 ត្រូវការ Login។ សូមបើក Doc/PPT/Video ម្តងទៀត', false, 8000);
        j.st = st;
        if (st.done) { finish(j, st); return; }
      } else if (code === 404) {
        if (++missing >= 2) { endJob('រកការងារនេះមិនឃើញទេ (Server ប្រហែលបាន Restart)។ សូមសាកម្តងទៀត។'); return; }
      } else if (++fails >= MAX_FAILS) { j.lost = true; paintJob(); return; }
      else if (fails >= 3) j.shaky = true;
      paintJob();
      await sleep(1000);
    }
  }
  function resume() {
    if (!job?.lost) return;
    job.lost = false; job.shaky = true;
    paintJob(); poll(job);
  }
  function finish(j, st) {
    if (st.cancelled) return endJob('បានបោះបង់ការងារ', false);
    if (st.error) return endJob(str(st.error));
    if (j.kind === 'analyze' && st.analysis) {
      D.analysis = st.analysis;
      D.picked = sections().map(s => s.index);
      Object.assign(D, { plan: null, planAid: null, planSig: '', dirty: false, result: null, resultJob: null, step: 2 });
    } else if (j.kind === 'plan' && st.plan) {
      D.plan = { ...st.plan, slides: list(st.plan.slides) };
      const fmtMap = { word: 'docx', ppt: 'pptx', video: 'mp4' };
      D.formats = [fmtMap[D.opt.output_format] || 'docx'];
      Object.assign(D, { planAid: j.meta.aid, planSig: j.meta.sig, dirty: false, rev: D.rev + 1, cur: 0 });
      endJob('');
      generate();
      return;
    } else if (j.kind === 'generate' && st.result) {
      Object.assign(D, { result: st.result, resultJob: j.id, resultRev: j.meta.rev, step: 4 });
    } else return endJob('Server មិនបានផ្តល់លទ្ធផល។ សូមសាកម្តងទៀត។');
    endJob('');
    if (ui) ui.body.scrollTop = 0;
    if (!isOpen) toast('✓ Doc/PPT/Video: ជំហាននេះរួចរាល់ហើយ', false, 6000);
  }
  async function cancelJob() {
    const j = job;
    if (!j?.id || j.cancelling) return;
    j.cancelling = true; paintJob();
    try { await api(`${BASE}/cancel/${encodeURIComponent(j.id)}`, { method: 'POST' }); } catch (e) {
      if (job !== j) return;
      if (j.lost) return endJob('បានឈប់តាមដានការងារ', false);
      j.cancelling = false; paintJob(); toast(errText(e), true, 6000);
      return;
    }
    if (job === j) resume();
  }
  async function confirmLogin() {
    const j = job;
    if (!j?.id) return;
    j.confirmedUntil = Date.now() + 5000; paintJob();   // the button comes back if the server still waits
    try { await api(`${BASE}/confirm-login/${encodeURIComponent(j.id)}`, { method: 'POST' }); }
    catch (e) { j.confirmedUntil = 0; toast(errText(e), true, 6000); paintJob(); }
  }

  /* ---------------------------------------------------------------- history */
  function toggleHistory(on) {
    if (ui.drawerOpen === on) return;
    ui.drawerOpen = on;
    ui.scrim.classList.toggle('hidden', !on);
    ui.shell.inert = on;
    if (on) { ui.drawer.focus(); drawHistory(); } else if (isOpen) ui.history.focus();
  }
  async function drawHistory() {
    const host = ui.drawerList;
    host.replaceChildren(h('p', { class: 'hint' }, '⏳ កំពុងផ្ទុក…'));
    let items;
    try { items = list((await api(`${BASE}/history`)).items); } catch (e) {
      host.replaceChildren(h('p', { class: 'dg-need' }, errText(e)), h('button', { type: 'button', onclick: drawHistory }, '↻ សាកម្តងទៀត'));
      return;
    }
    const empty = () => { if (!host.childElementCount) host.append(h('p', { class: 'dg-empty' }, 'មិនទាន់មានឯកសារនៅឡើយទេ')); };
    host.replaceChildren(...items.map(it => {
      const del = h('button', { type: 'button', class: 'danger', 'aria-label': `លុប ${str(it.title)}` }, '🗑 លុប');
      const when = new Date((+it.created || 0) * 1000).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
      const card = h('article', { class: 'dg-card' }, h('h4', {}, str(it.title) || '(គ្មានចំណងជើង)'),
        h('small', { class: 'dg-src', title: str(it.source) }, [when, str(it.language).toUpperCase(), str(it.source)].filter(Boolean).join(' · ')),
        ...list(it.files).map(fileRow), h('div', { class: 'dg-bar' }, del));
      del.onclick = async () => {
        if (!confirm(`លុប «${str(it.title)}» និងឯកសារទាំងអស់របស់វា? មិនអាចយកមកវិញបានទេ។`)) return;
        del.disabled = true;
        try { await api(`${BASE}/history/${encodeURIComponent(it.job_id)}`, { method: 'DELETE' }); } catch (e) {
          del.disabled = false; toast(errText(e), true, 6000); return;
        }
        card.remove(); empty();
        if (ui.drawerOpen) ui.drawer.focus();
        if (D.resultJob === it.job_id) { D.result = D.resultJob = null; persist(); if (D.step === 4 && !job) render(); }
      };
      return card;
    }));
    empty();
  }

  /* ---------------------------------------------------------------- buttons in the editor */
  $('#btnAutoDocPptVideo')?.addEventListener('click', open);
  $('#btnAutoDocPptVideoTop')?.addEventListener('click', open);
  // this "tab" has no panel of its own: open the window and leave the current tab as it is
  $('#tabDocGenBtn')?.parentElement.addEventListener('click', ev => {
    if (ev.target.closest('#tabDocGenBtn')) { ev.stopPropagation(); open(); }
  }, true);

  const fs = $('#btnFullscreen');
  fs?.addEventListener('click', () => {
    const p = document.fullscreenElement ? document.exitFullscreen?.() : document.documentElement.requestFullscreen?.();
    p?.catch(() => toast('Browser មិនអនុញ្ញាត Fullscreen ទេ', true));
  });
  document.addEventListener('fullscreenchange', () => { if (fs) fs.textContent = document.fullscreenElement ? '🗗 Exit Fullscreen' : '⛶ Fullscreen'; });

  // a job that was running when the page was reloaded
  if (D.job?.id) { job = { ...D.job, meta: D.job.meta || {} }; poll(job); }
})();
