'use strict';
/* Website -> Video section (classic script loaded before app.js).
   Uses app.js globals only inside functions; all module globals are prefixed with `web`. */

const webState = {
  newMode: false,
  newFromSid: null,
  busy: false,
  analyzingSid: null,
  scanningSid: null,
  loginJob: null,
  secret: { key: '', value: '' }, // typed password: in memory only, until it is sent
  loginCheckTimer: null,
  lastRenderSid: null,
  lastRenderMode: null,
  drafts: {},
  observer: null,
  chain: {
    active: false,
    runId: 0,
    sid: null,
    phase: '',
    step: 0,
    failedStep: 0,
    error: '',
    buildSettings: null,
  },
};

const webASPECTS = [
  ['16:9', '16:9 (1920×1080)'],
  ['9:16', '9:16 (1080×1920)'],
  ['1:1', '1:1 (1080×1080)'],
  ['4:5', '4:5 (1080×1350)'],
];
const webTONES = [
  ['educational', 'អប់រំ / ចំណេះដឹង (Educational)'],
  ['news', 'ព័ត៌មាន (News)'],
  ['story', 'និទានកថា (Story)'],
  ['promo', 'ផ្សព្វផ្សាយ (Promo)'],
  ['tips', 'គន្លឹះ (Tips)'],
];
const webLANGS = [
  ['km', 'ភាសាខ្មែរ (Khmer)'],
  ['en', 'ភាសាអង់គ្លេស (English)'],
];
const webPAGES = [
  [1, '1 — ទំព័រនេះប៉ុណ្ណោះ (This page only)'],
  [3, '3 ទំព័រ (3 pages)'],
  [5, '5 ទំព័រ (5 pages)'],
  [8, '8 ទំព័រ (8 pages)'],
];
const webDURATIONS = [30, 60, 90, 120, 180];
const webSYS_DURATIONS = [30, 60, 90, 120, 180, 240, 300, 600];
const webMAX_SYS_PAGES = 30;

function webInjectCss() {
  if (document.getElementById('webCss')) return;
  const st = document.createElement('style');
  st.id = 'webCss';
  st.textContent = `
    .web-url { font-size: 15px !important; padding: 10px 12px !important; }
    .web-scene { display: grid; grid-template-columns: 185px minmax(0, 1fr); gap: 12px; align-items: start; }
    .web-thumb { width: 100%; aspect-ratio: 16/9; object-fit: contain; background: #0c0c0e; border: 1px solid var(--line); border-radius: 7px; display: block; }
    .web-thumb-empty { min-height: 104px; display: flex; align-items: center; justify-content: center; background: #0c0c0e; border: 1px solid var(--line); border-radius: 7px; color: var(--dim); font-size: 24px; }
    .scene.web-muted { opacity: .55; }
    .web-video { width: 100%; max-height: 440px; background: #000; border-radius: 8px; display: block; }
    .web-mode-tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; padding-bottom: 12px; border-bottom: 1px solid var(--line); }
    .web-mode-tab { background: #141418; border: 1px solid var(--line); border-radius: 8px; padding: 7px 13px; font-weight: 600; color: var(--dim); }
    .web-mode-tab:hover { color: var(--text); border-color: #55555e; }
    .web-mode-tab.on { background: #23304a; border-color: var(--accent); color: #dbe7ff; }
    .web-sys-step { border: 1px solid var(--line); border-radius: 9px; padding: 12px 14px; margin-bottom: 12px; background: #17171b; }
    .web-sys-step-h { font-weight: 700; font-size: 13px; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .web-login-box { border: 1px solid #2b4d86; background: #152035; border-radius: 9px; padding: 12px 14px; margin-top: 10px; }
    .web-login-confirm { background: #1f7a4c !important; border-color: var(--ok) !important; color: #fff !important; font-weight: 700; padding: 9px 18px !important; font-size: 14px !important; }
    .web-login-confirm:hover { filter: brightness(1.1); }
    .web-login-fields { display: grid; grid-template-columns: 1fr 1fr auto; gap: 10px; align-items: end; margin-top: 8px; }
    .web-login-fields .row input { flex: 1; min-width: 0; }
    @media (max-width: 760px) { .web-login-fields { grid-template-columns: 1fr; } }
    .web-badge-ok { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 20px; background: #14251e; border: 1px solid #245c43; color: var(--ok); font-size: 12px; font-weight: 600; }
    .web-tree { max-height: 320px; overflow-y: auto; border: 1px solid var(--line); border-radius: 8px; background: #121215; padding: 6px 8px; margin-top: 8px; }
    .web-tree-group { margin-bottom: 8px; }
    .web-tree-group:last-child { margin-bottom: 0; }
    .web-tree-ghead { display: flex; align-items: center; gap: 8px; padding: 5px 6px; background: #1b1b21; border-radius: 6px; font-weight: 600; font-size: 12px; position: sticky; top: -6px; z-index: 1; }
    .web-tree-items { padding-left: 18px; margin-top: 3px; }
    .web-tree-item { display: flex; align-items: center; gap: 8px; padding: 4px 6px; border-radius: 5px; cursor: pointer; margin: 1px 0; }
    .web-tree-item:hover { background: #1e1e25; }
    .web-tree-title { font-size: 12.5px; color: var(--text); }
    .web-tree-path { font-size: 11.5px; color: var(--dim); font-family: ui-monospace, 'Cascadia Code', Consolas, monospace; overflow-wrap: anywhere; }
    .web-chosen-list { max-height: 280px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; margin-bottom: 10px; }
    .web-chosen-row { display: flex; align-items: center; gap: 7px; padding: 7px 9px; border: 1px solid var(--line); border-radius: 7px; background: #141418; }
    .web-chosen-row .n { color: var(--dim); font-size: 11.5px; min-width: 24px; }
    .web-chosen-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
    @media (max-width: 760px) { .web-scene { grid-template-columns: 1fr; } }
  `;
  document.head.appendChild(st);
}

function webSafeHttpUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  try {
    const u = new URL(s);
    return (u.protocol === 'http:' || u.protocol === 'https:') ? u.href : '';
  } catch {
    return '';
  }
}

function webReadableUrl(url) {
  try { return decodeURI(url); } catch { return url; }
}

function webSafeAssetUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  if (s.startsWith('/') && !s.startsWith('//')) return s;
  return webSafeHttpUrl(s);
}

function webParseUrlInput(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  const hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)/.test(s); // "localhost:8000" is a host and a port
  if (hasScheme && !/^https?:/i.test(s)) return null;
  try {
    // same rule as the server: a system on this computer or the local network is plain http
    const local = /^(localhost|[^/:]+\.localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/i.test(s);
    const normalized = hasScheme ? s : (local ? 'http://' : 'https://') + s;
    const u = new URL(normalized);
    if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !u.hostname) return null;
    if (u.username || u.password) return null;
    return { raw: s, normalized, href: u.href, origin: u.origin, host: u.hostname };
  } catch {
    return null;
  }
}

function webParseManualPageUrl(raw, systemUrl) {
  const sys = webParseUrlInput(systemUrl);
  if (!sys) return { error: 'សូមបញ្ចូលតំណភ្ជាប់ System ជាមុនសិន (Enter system URL first)' };
  const s = String(raw || '').trim();
  if (!s) return { error: 'សូមបញ្ចូលតំណភ្ជាប់ទំព័រ (Enter a page URL)' };
  try {
    let u;
    if (s.startsWith('/') && !s.startsWith('//')) {
      u = new URL(s, sys.origin);
    } else {
      const hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s);
      if (hasScheme && !/^https?:/i.test(s)) {
        return { error: 'អនុញ្ញាតតែតំណភ្ជាប់ http(s) ប៉ុណ្ណោះ (Only http(s) URLs allowed)' };
      }
      u = new URL(hasScheme ? s : 'https://' + s);
    }
    if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !u.hostname || u.username || u.password) {
      return { error: 'តំណភ្ជាប់មិនត្រឹមត្រូវ (Invalid URL)' };
    }
    if (u.origin !== sys.origin) {
      return { error: `ត្រូវតែជា Origin ដូចគ្នានឹង System (${sys.origin}) (Must match system origin)` };
    }
    return { url: u.href };
  } catch {
    return { error: 'តំណភ្ជាប់មិនត្រឹមត្រូវ (Invalid URL)' };
  }
}

function webShortPath(rawUrl) {
  const s = String(rawUrl || '').trim();
  if (!s) return '';
  try {
    const u = new URL(s);
    const p = (u.pathname || '/') + (u.search || '') + (u.hash || '');
    return webReadableUrl(p);
  } catch {
    return webReadableUrl(s);
  }
}

function webGetDraft(key) {
  if (!webState.drafts[key]) webState.drafts[key] = {};
  return webState.drafts[key];
}

function webSysStorageKey(sid) {
  return 'aistudio.web.sys.' + sid;
}

function webLoadSysStorage(sid) {
  if (!sid) return null;
  try {
    const raw = localStorage.getItem(webSysStorageKey(sid));
    if (!raw) return null;
    const data = JSON.parse(raw);
    return (data && typeof data === 'object') ? data : null;
  } catch {
    return null;
  }
}

function webSaveSysStorage(sid, sys) {
  if (!sid || !sys) return;
  try {
    const cleanList = (arr) => (Array.isArray(arr) ? arr : [])
      .map((it) => ({
        url: webSafeHttpUrl(it && it.url),
        title: String((it && it.title) || ''),
        group: String((it && it.group) || ''),
      }))
      .filter((it) => it.url);
    localStorage.setItem(webSysStorageKey(sid), JSON.stringify({
      selected: cleanList(sys.selected).slice(0, webMAX_SYS_PAGES),
      manualPages: cleanList(sys.manualPages),
      deep: !!sys.deep,
      touched: true,
    }));
  } catch { /* ignore storage quota errors */ }
}

function webEnsureSysDraft(draft) {
  if (!draft.sys) {
    draft.sys = {
      deep: false,
      search: '',
      manualUrl: '',
      manualPages: [],
      selected: [],
      selectedInit: false,
      treeScrollTop: 0,
      chosenScrollTop: 0,
      loginUser: '',
      loginCheckUrl: '',
      loginSaved: false,
      loginChecking: false,
    };
  }
  return draft.sys;
}

function webInitSysDraft(p, draft, sid) {
  const sys = webEnsureSysDraft(draft);
  if (sys.selectedInit) return sys;
  sys.selectedInit = true;

  const discovered = (p && p.source && p.source.system && Array.isArray(p.source.system.pages))
    ? p.source.system.pages
    : [];
  const discMap = new Map();
  discovered.forEach((pg) => {
    const u = webSafeHttpUrl(pg && pg.url);
    if (u && !discMap.has(u)) {
      discMap.set(u, { url: u, title: String(pg.title || ''), group: String(pg.group || '') });
    }
  });

  const saved = webLoadSysStorage(sid);
  if (saved && Array.isArray(saved.manualPages)) {
    const seenM = new Set();
    sys.manualPages = [];
    saved.manualPages.forEach((pg) => {
      const u = webSafeHttpUrl(pg && pg.url);
      if (u && !seenM.has(u)) {
        seenM.add(u);
        sys.manualPages.push({
          url: u,
          title: String(pg.title || webShortPath(u)),
          group: String(pg.group || 'បន្ថែមដោយដៃ (Manual)'),
        });
      }
    });
  }
  if (saved && typeof saved.deep === 'boolean') sys.deep = saved.deep;

  const manualMap = new Map();
  sys.manualPages.forEach((pg) => { manualMap.set(pg.url, pg); });

  const websiteSel = (p && p.source && p.source.website && Array.isArray(p.source.website.selected))
    ? p.source.website.selected
    : [];

  let sourceList = null;
  if (saved && Array.isArray(saved.selected) && (saved.selected.length > 0 || (saved.touched && !websiteSel.length))) {
    sourceList = saved.selected;
  } else if (websiteSel.length) {
    sourceList = websiteSel;
  }

  if (sourceList) {
    const seen = new Set();
    sys.selected = [];
    for (const item of sourceList) {
      if (sys.selected.length >= webMAX_SYS_PAGES) break;
      const rawUrl = typeof item === 'string' ? item : (item && item.url);
      const u = webSafeHttpUrl(rawUrl);
      if (!u || seen.has(u)) continue;
      seen.add(u);
      const known = discMap.get(u) || manualMap.get(u);
      const itemTitle = (item && typeof item === 'object' && item.title) ? String(item.title) : '';
      const itemGroup = (item && typeof item === 'object' && item.group !== undefined) ? String(item.group) : '';
      const entry = {
        url: u,
        title: itemTitle || (known && known.title) || webShortPath(u),
        group: itemGroup || (known && known.group) || '',
      };
      sys.selected.push(entry);
      if (!discMap.has(u) && !manualMap.has(u)) {
        const mp = { url: u, title: entry.title, group: entry.group || 'បន្ថែមដោយដៃ (Manual)' };
        sys.manualPages.push(mp);
        manualMap.set(u, mp);
      }
    }
  }
  return sys;
}

function webMergedSystemPages(p, sysDraft) {
  const discovered = (p && p.source && p.source.system && Array.isArray(p.source.system.pages))
    ? p.source.system.pages
    : [];
  const manual = (sysDraft && Array.isArray(sysDraft.manualPages)) ? sysDraft.manualPages : [];
  const out = [];
  const seen = new Set();
  const pushPage = (pg, fallbackGroup) => {
    const u = webSafeHttpUrl(pg && pg.url);
    if (!u || seen.has(u)) return;
    seen.add(u);
    out.push({
      url: u,
      title: String((pg && pg.title) || '').trim() || webShortPath(u),
      group: String((pg && pg.group) || '').trim() || fallbackGroup,
      rawGroup: String((pg && pg.group) || ''),
    });
  };
  discovered.forEach((pg) => pushPage(pg, 'ទូទៅ (General)'));
  manual.forEach((pg) => pushPage(pg, 'បន្ថែមដោយដៃ (Manual)'));
  return out;
}

function webGetMode(p, draft) {
  if (draft && ['public', 'system', 'record'].includes(draft.mode)) return draft.mode;
  if (p && p.source && p.source.recording) return 'record';
  return (p && p.source && p.source.system) ? 'system' : 'public';
}

function webSceneSig(p) {
  const scenes = (p && p.script && p.script.scenes) || [];
  return JSON.stringify(scenes);
}

function webScenesFromProject(p) {
  const scenes = (p && p.script && p.script.scenes) || [];
  return scenes.map((s, idx) => ({
    orig: { ...s },
    title: s.title || '',
    text: s.text || '',
    keep: true,
    origIndex: idx,
  }));
}

function webSyncSceneInputs(sid) {
  const draft = webGetDraft(sid);
  if (!draft.scenes) return;
  $$('[data-wscene]', main).forEach((row) => {
    const idx = Number(row.dataset.wscene);
    const entry = draft.scenes[idx];
    if (!entry) return;
    const t = $('[data-wf="title"]', row);
    const tx = $('[data-wf="text"]', row);
    const kp = $('[data-wf="keep"]', row);
    if (t) entry.title = t.value;
    if (tx) entry.text = tx.value;
    if (kp) entry.keep = kp.checked;
  });
}

function webClearObserver() {
  if (webState.observer) {
    webState.observer.disconnect();
    webState.observer = null;
  }
}

function webDetectAnalyzeSubstep() {
  const jt = document.getElementById('jobText');
  const jp = document.getElementById('jobProgress');
  const txt = (jt && jt.textContent) || '';
  const pct = jp ? parseFloat(jp.style.width) || 0 : 0;
  if (/script|write|សរសេរ|llm|ai/i.test(txt) || pct >= 50) return 2;
  return 1;
}

function webObserveAnalyzeSubstep(sid) {
  webClearObserver();
  const c = webState.chain;
  if (!c.active || c.sid !== sid || c.phase !== 'analyze') return;
  const jt = document.getElementById('jobText');
  const jp = document.getElementById('jobProgress');
  if (!jt && !jp) return;
  const apply = () => {
    const box = document.getElementById('webChainSteps');
    if (!c.active || c.sid !== sid || c.phase !== 'analyze' || !box) {
      webClearObserver();
      return;
    }
    const sub = webDetectAnalyzeSubstep();
    c.step = sub;
    const s1 = box.querySelector('[data-wstep="1"]');
    const s2 = box.querySelector('[data-wstep="2"]');
    if (s1) s1.className = 'step ' + (sub >= 2 ? 'done' : 'running');
    if (s2) s2.className = 'step ' + (sub >= 2 ? 'running' : 'pending');
  };
  const obs = new MutationObserver(apply);
  if (jt) obs.observe(jt, { childList: true, characterData: true, subtree: true });
  if (jp) obs.observe(jp, { attributes: true, attributeFilter: ['style'] });
  webState.observer = obs;
  apply();
}

function webStepsHtml(sid) {
  const c = webState.chain;
  if (c.sid !== sid) return '';
  if (!c.active && !c.step && !c.failedStep) return '';
  const labels = [
    [1, '1 អាន Website'],
    [2, '2 សរសេរ'],
    [3, '3 សំឡេង'],
    [4, '4 Render'],
  ];
  let cur = c.step;
  if (c.active && c.phase === 'analyze') {
    cur = webDetectAnalyzeSubstep();
    c.step = cur;
  }
  const pills = labels.map(([n, label]) => {
    let cls = 'pending';
    if (c.failedStep === n) cls = 'error';
    else if (c.failedStep && n < c.failedStep) cls = 'done';
    else if (c.active) cls = n < cur ? 'done' : n === cur ? 'running' : 'pending';
    else if (c.step >= 5) cls = 'done';
    return `<span class="step ${cls}" data-wstep="${n}">${esc(label)}</span>`;
  }).join('');
  return `
    <div class="card">
      <div class="row">
        <b>⚡ ដំណើរការបង្កើតវីដេអូ (Pipeline progress)</b>
        <span class="spacer"></span>
        ${c.active ? '<span class="hint">កំពុងដំណើរការ... (Running)</span>' : c.failedStep ? `<span class="hint" style="color:#ff9a9d">${esc(c.error || 'Stopped')}</span>` : '<span class="hint" style="color:var(--ok)">រួចរាល់ (Completed)</span>'}
      </div>
      <div class="steps" id="webChainSteps">${pills}</div>
    </div>`;
}

function webSelectOpts(pairs, selected) {
  return pairs.map(([val, label]) =>
    `<option value="${esc(val)}" ${String(val) === String(selected) ? 'selected' : ''}>${esc(label)}</option>`
  ).join('');
}

function webClosestPageOpt(n) {
  const num = Number(n) || 1;
  const vals = webPAGES.map((x) => x[0]);
  return vals.find((v) => v >= num) || vals[vals.length - 1];
}

function webDefaultFormVals(p, draft, isSystem = false) {
  const w = (p && p.source && p.source.website) || {};
  const sys = (p && p.source && p.source.system) || {};
  const st = (p && p.settings) || {};
  const f = (draft && draft.form) || {};
  const durs = isSystem ? webSYS_DURATIONS : webDURATIONS;
  const dur = Number(f.seconds ?? st.duration) || 60;
  const defaultUrl = isSystem
    ? (sys.url || w.url || '') // the address the login was saved for
    : (w.final_url || w.url || sys.final_url || sys.url || '');
  return {
    url: f.url ?? defaultUrl,
    max_pages: Number(f.max_pages ?? st.max_pages ?? webClosestPageOpt(w.max_pages || w.pages || 1)) || 1,
    seconds: durs.includes(dur) ? dur : 60,
    tone: f.tone ?? (st.tone || 'educational'),
    lang: f.lang ?? ((p && p.target_lang) || st.lang || 'km'),
    aspect: f.aspect ?? (st.aspect || (p && p.aspect) || '16:9'),
    voice: f.voice ?? (st.voice || 'm_vichet'),
    hide: f.hide !== false,
  };
}

function webDefaultBuildVals(p, draft) {
  const st = (p && p.settings) || {};
  const b = (draft && draft.build) || {};
  return {
    voice: b.voice ?? (st.voice || ''),
    aspect: b.aspect ?? (st.aspect || (p && p.aspect) || '16:9'),
    cap_style: b.cap_style ?? (st.cap_style || 'box'),
    ken_burns: b.ken_burns !== undefined ? b.ken_burns : (st.ken_burns !== false),
  };
}

function webModeSwitchHtml(mode, disabled) {
  const dis = disabled ? 'disabled' : '';
  return `
    <div class="web-mode-tabs" role="tablist">
      <button type="button" class="web-mode-tab ${mode === 'public' ? 'on' : ''}" data-web-mode="public" ${dis}>📰 អត្ថបទ / Website សាធារណៈ</button>
      <button type="button" class="web-mode-tab ${mode === 'system' ? 'on' : ''}" data-web-mode="system" ${dis}>🖥 System របស់ខ្ញុំ (Login + ជ្រើស Menu)</button>
      <button type="button" class="web-mode-tab ${mode === 'record' ? 'on' : ''}" data-web-mode="record" ${dis}>⏺ ថតជំហានពិត (Record steps)</button>
    </div>`;
}

function webRecordNewCardHtml(vals, disabled) {
  const dis = disabled ? 'disabled' : '';
  return `
    <div class="card" id="webAnalyzeCard">
      ${webModeSwitchHtml('record', disabled)}
      <h3>⏺ ថតជំហានពិត → វីដេអូណែនាំ (Record real steps → tutorial)</h3>
      <div class="hint">អ្នកធ្វើការងារក្នុង Browser ធម្មតា ហើយរាល់ការចុច និងបំពេញ ក្លាយជាជំហានមួយក្នុងវីដេអូ មាន Mouse ប្រអប់ក្រហម Zoom និងសំឡេងណែនាំ។</div>
      <form id="webRecordForm">
        <label for="webUrl">តំណភ្ជាប់ System (URL)</label>
        <div class="row nowrap">
          <input type="text" id="webUrl" value="${esc(vals.url)}" placeholder="https://my-system.example.com" ${dis}>
          <button type="submit" class="primary" ${dis}>បន្ត (Continue) →</button>
        </div>
      </form>
    </div>`;
}

function webAnalyzeCardHtml(vals, disabled, isExisting, hasScript) {
  const dis = disabled ? 'disabled' : '';
  const durPairs = webDURATIONS.map((s) => [s, `${s} វិនាទី (${s}s)`]);
  return `
    <div class="card" id="webAnalyzeCard">
      ${webModeSwitchHtml('public', disabled)}
      <h3>${isExisting ? '🔄 វិភាគគេហទំព័រឡើងវិញ (Re-analyze website)' : '🌐 បញ្ចូលតំណភ្ជាប់គេហទំព័រ (Enter website URL)'}</h3>
      <form id="webAnalyzeForm" novalidate>
        <label for="webUrl">តំណភ្ជាប់គេហទំព័រ (Website URL)</label>
        <input type="url" id="webUrl" class="web-url" value="${esc(vals.url)}" placeholder="https://example.com/article" ${dis} required>
        <div class="grid3">
          <div><label for="webPages">ចំនួនទំព័រ (Pages)</label>
            <select id="webPages" ${dis}>${webSelectOpts(webPAGES, vals.max_pages)}</select></div>
          <div><label for="webSeconds">រយៈពេល (Duration)</label>
            <select id="webSeconds" ${dis}>${webSelectOpts(durPairs, vals.seconds)}</select></div>
          <div><label for="webTone">សំនួនភាសា (Tone)</label>
            <select id="webTone" ${dis}>${webSelectOpts(webTONES, vals.tone)}</select></div>
        </div>
        <div class="grid3">
          <div><label for="webLang">ភាសា (Language)</label>
            <select id="webLang" ${dis}>${webSelectOpts(webLANGS, vals.lang)}</select></div>
          <div><label for="webAspect">ទំហំវីដេអូ (Aspect)</label>
            <select id="webAspect" ${dis}>${webSelectOpts(webASPECTS, vals.aspect)}</select></div>
          <div><label for="webVoice">សំឡេងអ្នកអាន (Voice)</label>
            <select id="webVoice" ${dis}>${voiceOptions(vals.voice)}</select></div>
        </div>
        <div class="row" style="margin-top:14px">
          <button type="submit" class="primary" id="webBtnAnalyze" ${dis}>🔎 វិភាគ &amp; សរសេរ Script</button>
          <button type="button" class="accent" id="webBtnOneClick" ${dis}>⚡ ធ្វើវីដេអូភ្លាម</button>
          ${hasScript ? '<span class="hint">ការវិភាគឡើងវិញនឹងជំនួស Script បច្ចុប្បន្ន (Re-analyzing replaces current script).</span>' : ''}
        </div>
      </form>
    </div>`;
}

function webLoginStatusHtml(sid, sysDraft, urlVal, disabled) {
  if (!sid) return '';
  const parsed = webParseUrlInput(urlVal);
  if (!parsed) return '';
  if (sysDraft.loginChecking && sysDraft.loginCheckUrl === parsed.normalized) {
    return '<span class="hint">កំពុងពិនិត្យស្ថានភាព Login...</span>';
  }
  if (sysDraft.loginSaved && sysDraft.loginCheckUrl === parsed.normalized) {
    return `<span class="web-badge-ok">✅ បានរក្សា Login</span>
      <button type="button" class="small" id="webBtnForgetLogin" ${disabled ? 'disabled' : ''}>ភ្លេច Login</button>`;
  }
  return '';
}

/* User + password of the system (both the "my system" and the "record" tab). */
function webLoginFieldsHtml(draftKey, sysDraft, disabled) {
  const dis = disabled ? 'disabled' : '';
  const pass = webState.secret.key === draftKey ? webState.secret.value : '';
  return `
    <div class="web-login-fields">
      <div><label for="webLoginUser">👤 ឈ្មោះអ្នកប្រើ / អ៊ីមែល / លេខទូរស័ព្ទ (User)</label>
        <input type="text" id="webLoginUser" maxlength="200" value="${esc(sysDraft.loginUser || '')}" autocomplete="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore ${dis}></div>
      <div><label for="webLoginPass">🔑 ពាក្យសម្ងាត់ (Password)</label>
        <div class="row nowrap">
          <input type="password" id="webLoginPass" maxlength="200" value="${esc(pass)}" autocomplete="new-password" data-lpignore="true" data-1p-ignore ${dis}>
          <button type="button" class="small" id="webBtnPassShow" title="បង្ហាញ / លាក់ (Show / hide)" aria-label="Show password" ${dis}>👁</button>
        </div></div>
      <button type="button" class="primary" id="webBtnSignIn" ${dis}>🔐 Login</button>
    </div>
    <div class="row" style="margin-top:8px">
      <span class="hint">System មាន Captcha ឬលេខកូដបញ្ជាក់?</span>
      <button type="button" class="small" id="webBtnLogin" ${dis}>បើក Browser ដើម្បី Login</button>
    </div>
    <div class="hint" style="margin-top:6px">បំពេញតែពេល System ត្រូវការ Login។ ពាក្យសម្ងាត់ប្រើតែម្តងពេលចូល ហើយមិនត្រូវបានរក្សាទុកទេ — រក្សាទុកតែ Session លើកុំព្យូទ័រនេះ។ (Password is used once and never stored.)</div>`;
}

function webLoginUrlValue() {
  const el = $('#webUrl', main) || $('#wrecUrl', main);
  return el ? el.value.trim() : '';
}

function webBindLoginFields(draftKey, isNew, p) {
  const sysDraft = webEnsureSysDraft(webGetDraft(draftKey));
  const userEl = $('#webLoginUser', main);
  const passEl = $('#webLoginPass', main);
  if (!userEl || !passEl) return;
  if (webState.secret.key !== draftKey) webState.secret = { key: draftKey, value: '' };
  userEl.addEventListener('input', () => { sysDraft.loginUser = userEl.value; });
  passEl.addEventListener('input', () => { webState.secret = { key: draftKey, value: passEl.value }; });
  const signIn = () => {
    if (!passEl.value) {
      toast('សូមបំពេញពាក្យសម្ងាត់ (Enter the password)', true);
      passEl.focus();
      return;
    }
    webStartLoginJob(isNew, p, { auto: true });
  };
  [userEl, passEl].forEach((el) => el.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    if (el === userEl && !passEl.value) passEl.focus(); else signIn();
  }));
  $('#webBtnSignIn', main).addEventListener('click', signIn);
  $('#webBtnPassShow', main).addEventListener('click', () => { passEl.type = passEl.type === 'password' ? 'text' : 'password'; });
  $('#webBtnLogin', main).addEventListener('click', () => webStartLoginJob(isNew, p));
}

/* A typed but unused password means "log in first, then do this". */
function webLoginFirst(draftKey, isNew, p, then) {
  if (webState.secret.key !== draftKey || !webState.secret.value) return false;
  webStartLoginJob(isNew, p, { auto: true, then });
  return true;
}

function webLoginBoxHtml(loginJob) {
  if (!loginJob) return '';
  if (loginJob.waiting_login) {
    return `
      <div class="web-login-box">
        <div style="font-weight:700;margin-bottom:6px">🔐 Browser បានបើកហើយ — សូម Login ក្នុងផ្ទាំង Browser ដែលទើបបើក</div>
        <div class="hint" style="margin-bottom:10px">សូមវាយបញ្ចូលគណនីរបស់អ្នកនៅក្នុងផ្ទាំង Browser ដែលបានបើក រួចហើយត្រឡប់មកចុចប៊ូតុងខាងក្រោម។ (Log in in the window that opened, then press confirm.)</div>
        <div class="row">
          <button type="button" class="web-login-confirm" id="webBtnLoginConfirm" ${(loginJob.confirming || loginJob.cancelling) ? 'disabled' : ''}>
            ${loginJob.confirming ? '⏳ កំពុងរក្សាទុក Session...' : '✅ ខ្ញុំ Login រួចហើយ'}
          </button>
          <button type="button" class="danger" id="webBtnLoginCancel" ${loginJob.cancelling ? 'disabled' : ''}>បោះបង់ (Cancel)</button>
        </div>
      </div>`;
  }
  return `
    <div class="web-login-box">
      <div class="row">
        <span>⏳ ${loginJob.auto ? 'កំពុង Login ចូល System... (Logging in...)' : 'កំពុងបើក Browser សម្រាប់ Login... (Opening browser for login...)'}</span>
        <span class="spacer"></span>
        <button type="button" class="small danger" id="webBtnLoginCancel" ${loginJob.cancelling ? 'disabled' : ''}>បោះបង់ (Cancel)</button>
      </div>
    </div>`;
}

function webGroupPagesMap(allPages, searchText) {
  const q = String(searchText || '').trim().toLowerCase();
  const groups = new Map();
  let matchCount = 0;
  allPages.forEach((pg) => {
    if (q) {
      const hay = `${pg.title} ${pg.url} ${pg.group}`.toLowerCase();
      if (!hay.includes(q)) return;
    }
    matchCount++;
    if (!groups.has(pg.group)) groups.set(pg.group, []);
    groups.get(pg.group).push(pg);
  });
  return { groups, matchCount };
}

function webSysTreeHtml(allPages, sysDraft, disabled) {
  if (!allPages.length) {
    return '<div class="hint" style="margin-top:8px">មិនទាន់មានទំព័រទេ។ សូមចុច "🗺 ស្កេន Menu ទាំងអស់" ឬបន្ថែម URL ដោយដៃខាងក្រោម។ (No pages yet — scan menu or add URL by hand below.)</div>';
  }
  const { groups, matchCount } = webGroupPagesMap(allPages, sysDraft.search);
  if (!matchCount) {
    return `<div class="hint" style="margin-top:8px">រកមិនឃើញទំព័រត្រូវនឹង "${esc(sysDraft.search)}" ទេ។ (No matching pages.)</div>`;
  }
  const dis = disabled ? 'disabled' : '';
  const selectedSet = new Set((sysDraft.selected || []).map((x) => x.url));
  const parts = [];
  groups.forEach((items, grpName) => {
    const selInGrp = items.filter((pg) => selectedSet.has(pg.url)).length;
    const rows = items.map((pg) => `
      <label class="web-tree-item">
        <input type="checkbox" data-sys-page="${esc(pg.url)}" ${selectedSet.has(pg.url) ? 'checked' : ''} ${dis}>
        <span class="web-tree-title">${esc(pg.title)}</span>
        <span class="web-tree-path">${esc(webShortPath(pg.url))}</span>
      </label>`).join('');
    parts.push(`
      <div class="web-tree-group">
        <label class="web-tree-ghead">
          <input type="checkbox" data-sys-group="${esc(grpName)}" ${dis}>
          <span>${esc(grpName)}</span>
          <span class="hint" data-sys-gcount="${esc(grpName)}">(${selInGrp}/${items.length})</span>
        </label>
        <div class="web-tree-items">${rows}</div>
      </div>`);
  });
  return `<div class="web-tree" id="webPageTreeWrap">${parts.join('')}</div>`;
}

function webSysChosenHtml(sysDraft, disabled) {
  const selected = sysDraft.selected || [];
  if (!selected.length) {
    return '<div class="hint" style="margin-bottom:10px">មិនទាន់បានជ្រើសទំព័រណាមួយនៅឡើយទេ។ សូមធីកជ្រើសទំព័រនៅជំហានទី ២។ (No pages selected yet.)</div>';
  }
  const dis = disabled ? 'disabled' : '';
  const total = selected.length;
  return `
    <div class="web-chosen-list" id="webChosenList">
      ${selected.map((item, idx) => `
        <div class="web-chosen-row" data-sys-chosen="${idx}">
          <span class="n">#${idx + 1}</span>
          <div class="web-chosen-meta">
            <input type="text" data-sys-title="${idx}" value="${esc(item.title)}" placeholder="ចំណងជើងទំព័រ (Page title)" ${dis}>
            <span class="web-tree-path">${esc(webShortPath(item.url))}${item.group ? ` · ${esc(item.group)}` : ''}</span>
          </div>
          <button type="button" class="small" data-sys-move="up" data-i="${idx}" ${(disabled || idx === 0) ? 'disabled' : ''} title="រំកិលឡើងលើ (Move up)">↑</button>
          <button type="button" class="small" data-sys-move="down" data-i="${idx}" ${(disabled || idx >= total - 1) ? 'disabled' : ''} title="រំកិលចុះក្រោម (Move down)">↓</button>
          <button type="button" class="small danger" data-sys-rm="${idx}" ${dis} title="ដកចេញ (Remove)">✕</button>
        </div>`).join('')}
    </div>`;
}

function webSysPerPageHtml(seconds, count) {
  if (!count) {
    return '<div class="hint" style="margin-top:8px">ជ្រើសទំព័រយ៉ាងហោចណាស់ ១ ដើម្បីប៉ាន់ស្មានរយៈពេលក្នុង ១ ទំព័រ។ (Select at least 1 page.)</div>';
  }
  const per = (Number(seconds) || 60) / count;
  const perTxt = per >= 10 ? String(Math.round(per)) : per.toFixed(1);
  return `
    <div class="hint" style="margin-top:8px">⏱ ប៉ាន់ស្មានប្រហែល <b>~${esc(perTxt)} វិនាទី/ទំព័រ</b> (${count} ទំព័រ · សរុប ${esc(seconds)}s)</div>
    ${per < 5 ? `<div class="alert warn" style="margin-top:6px">⚠️ រយៈពេលសម្រាប់ទំព័រនីមួយៗតិចជាង ៥ វិនាទី (~${esc(perTxt)}s/ទំព័រ)។ សូមបង្កើនរយៈពេលសរុប ឬកាត់បន្ថយចំនួនទំព័រ! (Less than 5s per page.)</div>` : ''}`;
}

function webSystemCardHtml(p, sid, vals, sysDraft, disabled, hasScript) {
  const dis = disabled ? 'disabled' : '';
  const sysData = (p && p.source && p.source.system) || null;
  const allPages = webMergedSystemPages(p, sysDraft);
  const selectedCount = (sysDraft.selected || []).length;
  const activeLoginJob = (webState.loginJob && (!sid || webState.loginJob.sid === sid)) ? webState.loginJob : null;
  const durPairs = webSYS_DURATIONS.map((s) => [s, `${s} វិនាទី (${s}s)`]);
  const warnings = (sysData && Array.isArray(sysData.warnings)) ? sysData.warnings : [];

  return `
    <div class="card" id="webAnalyzeCard">
      ${webModeSwitchHtml('system', disabled)}
      <h3>🖥 ថត System របស់ខ្ញុំជាវីដេអូ (System Tutorial Video)</h3>

      <div class="web-sys-step">
        <div class="web-sys-step-h">
          <span>ជំហានទី ១ · តំណភ្ជាប់ System និង Login (Step 1 · URL &amp; optional login)</span>
          <span class="spacer"></span>
          <span class="row" id="webLoginStatus">${webLoginStatusHtml(sid, sysDraft, vals.url, disabled)}</span>
        </div>
        <label for="webUrl">តំណភ្ជាប់ System (System URL)</label>
        <input type="url" id="webUrl" class="web-url" value="${esc(vals.url)}" placeholder="https://my-system.example.com/admin" ${dis}>
        ${webLoginFieldsHtml(sid || '__new__', sysDraft, disabled)}
        <div id="webLoginBox">${webLoginBoxHtml(activeLoginJob)}</div>
      </div>

      <div class="web-sys-step">
        <div class="web-sys-step-h">
          <span>ជំហានទី ២ · ស្កេន Menu និងជ្រើសទំព័រ (Step 2 · Scan &amp; select pages)</span>
          <span class="spacer"></span>
          <span class="pill" id="webSelectedCounter">បានជ្រើស ${selectedCount} / ${webMAX_SYS_PAGES}</span>
        </div>
        <div class="row">
          <button type="button" class="primary" id="webBtnScan" ${dis}>🗺 ស្កេន Menu ទាំងអស់</button>
          <label class="inline"><input type="checkbox" id="webSysDeep" ${sysDraft.deep ? 'checked' : ''} ${dis}> ស្កេនជ្រៅ (យូរជាង)</label>
        </div>
        ${sysData && sysData.login_page ? '<div class="alert warn" style="margin-top:8px">🔒 គេហទំព័រនេះទាមទារឱ្យ Login ជាមុនសិន (This site wants a login). សូមបំពេញ User និង Password នៅជំហានទី ១ រួចចុចស្កេនម្តងទៀត។</div>' : ''}
        ${warnings.length ? `<div class="alert warn" style="margin-top:8px">${warnings.map((w) => `• ${esc(w)}`).join('<br>')}</div>` : ''}
        <div class="row" style="margin-top:10px">
          <input type="search" id="webPageSearch" style="flex:1;min-width:180px" value="${esc(sysDraft.search)}" placeholder="🔍 ស្វែងរកតាមចំណងជើង ឬ Path... (Search pages...)" ${dis}>
          <button type="button" class="small" id="webBtnSelAll" ${(disabled || !allPages.length) ? 'disabled' : ''}>ជ្រើសទាំងអស់ (All)</button>
          <button type="button" class="small" id="webBtnSelNone" ${(disabled || !selectedCount) ? 'disabled' : ''}>ដកទាំងអស់ (None)</button>
        </div>
        <div id="webPageTreeContainer">${webSysTreeHtml(allPages, sysDraft, disabled)}</div>
        <div class="row" style="margin-top:10px">
          <input type="text" id="webManualUrl" style="flex:1;min-width:200px" value="${esc(sysDraft.manualUrl)}" placeholder="បន្ថែម URL ទំព័រដោយដៃ (same origin ឧ. /reports ឬ https://...)" ${dis}>
          <button type="button" class="small" id="webBtnManualAdd" ${dis}>＋ បន្ថែមទំព័រ (Add URL)</button>
        </div>
      </div>

      <div class="web-sys-step" style="margin-bottom:0">
        <div class="web-sys-step-h">
          <span>ជំហានទី ៣ · លំដាប់ទំព័រ និងការកំណត់វីដេអូ (Step 3 · Order, options &amp; generate)</span>
        </div>
        <div id="webChosenWrap">${webSysChosenHtml(sysDraft, disabled)}</div>
        <div class="grid3">
          <div><label for="webSeconds">រយៈពេល (Duration)</label>
            <select id="webSeconds" ${dis}>${webSelectOpts(durPairs, vals.seconds)}</select></div>
          <div><label for="webTone">សំនួនភាសា (Tone)</label>
            <select id="webTone" ${dis}>${webSelectOpts(webTONES, vals.tone)}</select></div>
          <div><label for="webLang">ភាសា (Language)</label>
            <select id="webLang" ${dis}>${webSelectOpts(webLANGS, vals.lang)}</select></div>
        </div>
        <div class="grid2">
          <div><label for="webAspect">ទំហំវីដេអូ (Aspect)</label>
            <select id="webAspect" ${dis}>${webSelectOpts(webASPECTS, vals.aspect)}</select></div>
          <div><label for="webVoice">សំឡេងអ្នកអាន (Voice)</label>
            <select id="webVoice" ${dis}>${voiceOptions(vals.voice)}</select></div>
        </div>
        <label class="inline" style="margin-top:10px"><input type="checkbox" id="webHide" ${vals.hide !== false ? 'checked' : ''} ${dis}> 🔒 ព្រាលទិន្នន័យឯកជនក្នុងរូប (ឈ្មោះ លេខទូរស័ព្ទ អ៊ីមែល តម្លៃ...) (Blur private data)</label>
        <div id="webPerPageInfo">${webSysPerPageHtml(vals.seconds, selectedCount)}</div>
        <div class="row" style="margin-top:14px">
          <button type="button" class="primary" id="webBtnSysAnalyze" ${(disabled || !selectedCount) ? 'disabled' : ''}>🔎 សរសេរ Script ពី Page ដែលជ្រើស</button>
          <button type="button" class="accent" id="webBtnSysOneClick" ${(disabled || !selectedCount) ? 'disabled' : ''}>⚡ ធ្វើវីដេអូភ្លាម</button>
          ${hasScript ? '<span class="hint">ការវិភាគឡើងវិញនឹងជំនួស Script បច្ចុប្បន្ន (Re-analyzing replaces current script).</span>' : ''}
        </div>
      </div>
    </div>`;
}

function webReadFormVals(draftForm) {
  const prev = draftForm || {};
  return {
    url: webLoginUrlValue() || ($('#webUrl', main) ? '' : (prev.url || '')),
    hide: $('#webHide', main) ? $('#webHide', main).checked : prev.hide !== false,
    max_pages: $('#webPages', main) ? (Number($('#webPages', main).value) || 1) : (prev.max_pages || 1),
    seconds: Number($('#webSeconds', main) && $('#webSeconds', main).value) || prev.seconds || 60,
    tone: ($('#webTone', main) && $('#webTone', main).value) || prev.tone || 'educational',
    lang: ($('#webLang', main) && $('#webLang', main).value) || prev.lang || 'km',
    aspect: ($('#webAspect', main) && $('#webAspect', main).value) || prev.aspect || '16:9',
    voice: $('#webVoice', main) ? $('#webVoice', main).value : (prev.voice || ''),
  };
}

function webReadBuildVals(fallbackSettings) {
  const st = fallbackSettings || {};
  const bv = $('#webBuildVoice', main);
  const ba = $('#webBuildAspect', main);
  const bc = $('#webBuildCap', main);
  const bk = $('#webBuildKen', main);
  return {
    voice: bv ? bv.value : (st.voice || ''),
    aspect: ba ? ba.value : (st.aspect || '16:9'),
    cap_style: bc ? bc.value : (st.cap_style || 'box'),
    ken_burns: bk ? bk.checked : (st.ken_burns !== false),
    preset: st.preset || 'reading',
  };
}

function webSceneCardHtml(entry, idx, total, sid, updated, frames, disabled) {
  const s = entry.orig || {};
  let frameIdx = -1;
  if (s.id) frameIdx = frames.findIndex((f) => f && f.scene_id === s.id);
  const frame = frameIdx >= 0 ? frames[frameIdx] : null;
  const hasImg = !!(frame && frame.file);
  const imgUrl = hasImg
    ? `${API}/projects/${encodeURIComponent(sid)}/storyboard/${frameIdx}/image?v=${encodeURIComponent(updated || '')}`
    : '';
  const dis = disabled ? 'disabled' : '';
  const est = Number(s.duration) > 0 ? fmtDur(s.duration) : '—';
  return `
    <div class="scene ${entry.keep ? '' : 'web-muted'}" data-wscene="${idx}">
      <div class="web-scene">
        <div>
          ${hasImg
            ? `<img class="web-thumb" loading="lazy" src="${esc(imgUrl)}" alt="${esc(entry.title || '')}">`
            : '<div class="web-thumb-empty">🖼</div>'}
          <div class="row" style="margin-top:7px;justify-content:space-between">
            <span class="hint">ប៉ាន់ស្មាន (Est.): ${esc(est)}</span>
          </div>
        </div>
        <div>
          <div class="head">
            <span class="n">#${idx + 1}</span>
            <input type="text" data-wf="title" value="${esc(entry.title)}" placeholder="ចំណងជើងឈុត (Scene title)" style="flex:1" ${dis}>
            <button type="button" class="small" data-wmove="up" data-i="${idx}" ${(disabled || idx === 0) ? 'disabled' : ''} title="រំកិលឡើងលើ (Move up)">↑</button>
            <button type="button" class="small" data-wmove="down" data-i="${idx}" ${(disabled || idx >= total - 1) ? 'disabled' : ''} title="រំកិលចុះក្រោម (Move down)">↓</button>
          </div>
          <label>អត្ថបទអាន (Narration)</label>
          <textarea rows="3" data-wf="text" placeholder="អត្ថបទអានសម្រាប់ឈុតនេះ... (Narration)" ${dis}>${esc(entry.text)}</textarea>
          <div class="row" style="margin-top:8px">
            <label class="inline"><input type="checkbox" data-wf="keep" ${entry.keep ? 'checked' : ''} ${dis}> ប្រើឈុតនេះ (Use this scene)</label>
          </div>
        </div>
      </div>
    </div>`;
}

function webSourceCardHtml(p) {
  const w = (p.source && p.source.website) || null;
  const sys = (p.source && p.source.system) || null;
  if (!w && !sys) {
    return `<div class="card"><h3>📄 ព័ត៌មានប្រភព (Source)</h3>
      <div class="hint">មិនទាន់បានវិភាគគេហទំព័រនៅឡើយទេ។ (Not analyzed yet.)</div></div>`;
  }
  if (!w && sys) {
    const safeSysUrl = webSafeHttpUrl(sys.final_url || sys.url || '');
    const sysWarnings = Array.isArray(sys.warnings) ? sys.warnings : [];
    const pageCount = Array.isArray(sys.pages) ? sys.pages.length : 0;
    return `
      <div class="card">
        <h3>📄 ព័ត៌មានប្រភព System (System source)</h3>
        <div class="kv">
          <span class="k">ចំណងជើង (Title)</span><span>${esc(sys.title || '—')}</span>
          <span class="k">គេហទំព័រ (Site)</span><span>${esc(sys.site || '—')}</span>
          <span class="k">តំណភ្ជាប់ (URL)</span><span>${safeSysUrl
            ? `<a href="${esc(safeSysUrl)}" target="_blank" rel="noopener" style="overflow-wrap:anywhere">${esc(webReadableUrl(safeSysUrl))}</a>`
            : esc(sys.final_url || sys.url || '—')}</span>
          <span class="k">Menu ដែលរកឃើញ</span><span>${esc(pageCount)} ទំព័រ (pages)</span>
        </div>
        ${sysWarnings.length ? `<div class="alert warn" style="margin-top:10px"><b>ការព្រមាន (Warnings):</b><br>${sysWarnings.map((x) => `• ${esc(x)}`).join('<br>')}</div>` : ''}
      </div>`;
  }
  const safeUrl = webSafeHttpUrl(w.final_url || w.url || '');
  const warnings = Array.isArray(w.warnings) ? w.warnings : [];
  const selCount = Array.isArray(w.selected) ? w.selected.length : 0;
  return `
    <div class="card">
      <h3>📄 ព័ត៌មានប្រភព (Source)</h3>
      <div class="kv">
        <span class="k">ចំណងជើង (Title)</span><span>${esc(w.title || '—')}</span>
        <span class="k">គេហទំព័រ (Site)</span><span>${esc(w.site || '—')}</span>
        <span class="k">តំណភ្ជាប់ (URL)</span><span>${safeUrl
          ? `<a href="${esc(safeUrl)}" target="_blank" rel="noopener" style="overflow-wrap:anywhere">${esc(webReadableUrl(safeUrl))}</a>`
          : esc(w.final_url || w.url || '—')}</span>
        <span class="k">វិធីសាស្ត្រ (Method)</span><span>${esc(w.method || '—')}${selCount ? ` · ${esc(selCount)} ទំព័រដែលបានជ្រើស (selected)` : (w.pages ? ` · ${esc(w.pages)} ទំព័រ (pages)` : '')}</span>
      </div>
      ${warnings.length ? `<div class="alert warn" style="margin-top:10px"><b>ការព្រមាន (Warnings):</b><br>${warnings.map((x) => `• ${esc(x)}`).join('<br>')}</div>` : ''}
    </div>`;
}

function webOutputCardHtml(p) {
  const outputs = (p.render && p.render.outputs) || [];
  let latest = null;
  let safeUrl = '';
  for (let i = outputs.length - 1; i >= 0; i--) {
    const u = outputs[i] && webSafeAssetUrl(outputs[i].url);
    if (u) { latest = outputs[i]; safeUrl = u; break; }
  }
  if (!latest && !p.editor_pid) return '';
  const fname = latest ? ((latest.file || '').split(/[\\/]/).pop() || 'video.mp4') : '';
  return `
    <div class="card">
      <h3>🎞 លទ្ធផលវីដេអូ (Rendered video)</h3>
      ${latest ? `
        <video class="web-video" controls preload="metadata" src="${esc(safeUrl)}"></video>
        <div class="row" style="margin-top:10px">
          <a href="${esc(safeUrl)}" download><button type="button" class="primary">⬇ ទាញយកវីដេអូ (Download)</button></a>
          ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}"><button type="button">🎬 បើក Editor (Open Editor) ↗</button></a>` : ''}
          <span class="spacer"></span>
          <span class="hint">${esc(fname)}${latest.size ? ' · ' + esc(bytes(latest.size)) : ''}</span>
        </div>`
      : `<div class="row">
          <span class="hint">Timeline រួចរាល់ តែមិនទាន់បាន Render MP4 នៅឡើយទេ។ (Timeline ready, not rendered yet.)</span>
          <span class="spacer"></span>
          <a href="/?project=${encodeURIComponent(p.editor_pid)}"><button type="button">🎬 បើក Editor (Open Editor) ↗</button></a>
        </div>`}
    </div>`;
}

function webStartRenderJob(sid, runId) {
  const c = webState.chain;
  c.phase = 'render';
  c.step = 4;
  api(`/projects/${encodeURIComponent(sid)}/render`, { method: 'POST', body: { format: 'mp4' } })
    .then((r) => {
      if (!c.active || c.runId !== runId) return;
      const jid = jobIdFrom(r);
      if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
      watchJob(jid, (j) => {
        if (!c.active || c.runId !== runId) return;
        c.active = false;
        if (j.status === 'done') {
          c.step = 5;
          c.failedStep = 0;
          c.error = '';
        } else {
          c.failedStep = 4;
          c.error = j.error || j.status;
        }
      });
    })
    .catch((err) => {
      if (!c.active || c.runId !== runId) return;
      c.active = false;
      c.failedStep = 4;
      c.error = err.message;
      toast(err.message, true);
      if (S.section === 'website') render();
    });
}

function webStartBuildJob(sid, runId, buildSettings) {
  const c = webState.chain;
  c.phase = 'build';
  c.step = 3;
  const body = { settings: buildSettings, stock: false };
  api(`/projects/${encodeURIComponent(sid)}/build`, { method: 'POST', body })
    .then((r) => {
      if (!c.active || c.runId !== runId) return;
      const jid = jobIdFrom(r);
      if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
      watchJob(jid, (j) => {
        if (!c.active || c.runId !== runId) return;
        if (j.status !== 'done') {
          c.active = false;
          c.failedStep = 3;
          c.error = j.error || j.status;
          return;
        }
        webStartRenderJob(sid, runId);
      });
    })
    .catch((err) => {
      if (!c.active || c.runId !== runId) return;
      c.active = false;
      c.failedStep = 3;
      c.error = err.message;
      toast(err.message, true);
      if (S.section === 'website') render();
    });
}

async function webSaveScenes(sid, p) {
  webSyncSceneInputs(sid);
  const draft = webGetDraft(sid);
  const entries = draft.scenes || [];
  if (!entries.length) {
    throw new Error('មិនមាន Script សម្រាប់រក្សាទុកទេ (No script to save)');
  }
  const kept = entries
    .filter((e) => e.keep)
    .map((e) => ({ ...e.orig, title: e.title, text: e.text }));
  if (!kept.length) {
    throw new Error('សូមជ្រើសរើសយ៉ាងហោចណាស់ ១ ឈុត (Select at least one scene)');
  }
  const title = (p.script && p.script.title) ? p.script.title : p.title;
  const updated = await api(`/projects/${encodeURIComponent(sid)}/script`, {
    method: 'PUT',
    body: { title, scenes: kept },
  });
  if (S.sid === sid) S.project = updated;
  draft.sceneSig = webSceneSig(updated);
  draft.scenes = webScenesFromProject(updated);
  return updated;
}

async function webCreateWebsiteProject(parsed, vals, mode) {
  const created = await api('/projects', {
    method: 'POST',
    body: { type: 'website', title: parsed.host, aspect: vals.aspect, target_lang: vals.lang },
  });
  const sid = created.id;
  const newDraft = webGetDraft('__new__');
  const migratedSys = newDraft.sys ? {
    ...newDraft.sys,
    manualPages: [...(newDraft.sys.manualPages || [])],
    selected: [...(newDraft.sys.selected || [])],
    selectedInit: true,
    loginCheckUrl: '',
    loginSaved: false,
    loginChecking: false,
  } : null;
  webState.drafts[sid] = {
    mode: mode || newDraft.mode || 'public',
    form: { ...vals },
    build: newDraft.build ? { ...newDraft.build } : {},
    ...(migratedSys ? { sys: migratedSys } : {}),
  };
  if (migratedSys) webSaveSysStorage(sid, migratedSys);
  delete webState.drafts.__new__;
  webState.newMode = false;
  await loadProjects();
  await selectProject(sid, false);
  return sid;
}

function webRenderLoginStatusEl(sid, sysDraft, urlVal, disabled) {
  const box = $('#webLoginStatus', main);
  if (!box) return;
  box.innerHTML = webLoginStatusHtml(sid, sysDraft, urlVal, disabled);
  const forgetBtn = $('#webBtnForgetLogin', box);
  if (forgetBtn) {
    forgetBtn.addEventListener('click', () => webForgetLogin(sid, webLoginUrlValue() || urlVal));
  }
}

async function webCheckLoginStatus(sid, rawUrl) {
  if (!sid) return;
  const draft = webGetDraft(sid);
  const sysDraft = webEnsureSysDraft(draft);
  const parsed = webParseUrlInput(rawUrl);
  const disabled = webState.busy || webState.chain.active || !!webState.analyzingSid || !!webState.scanningSid || !!webState.loginJob;
  if (!parsed) {
    sysDraft.loginCheckUrl = '';
    sysDraft.loginSaved = false;
    sysDraft.loginChecking = false;
    if (S.section === 'website' && S.sid === sid && !webState.newMode) {
      webRenderLoginStatusEl(sid, sysDraft, rawUrl, disabled);
    }
    return;
  }
  const targetUrl = parsed.normalized;
  sysDraft.loginCheckUrl = targetUrl;
  sysDraft.loginChecking = true;
  if (S.section === 'website' && S.sid === sid && !webState.newMode) {
    webRenderLoginStatusEl(sid, sysDraft, targetUrl, disabled);
  }
  try {
    const res = await api(`/projects/${encodeURIComponent(sid)}/website/login?url=${encodeURIComponent(targetUrl)}`);
    if (sysDraft.loginCheckUrl !== targetUrl) return;
    sysDraft.loginChecking = false;
    sysDraft.loginSaved = !!(res && res.saved);
  } catch {
    if (sysDraft.loginCheckUrl !== targetUrl) return;
    sysDraft.loginChecking = false;
    sysDraft.loginSaved = false;
  }
  if (S.section === 'website' && S.sid === sid && !webState.newMode) {
    const curDisabled = webState.busy || webState.chain.active || !!webState.analyzingSid || !!webState.scanningSid || !!webState.loginJob;
    webRenderLoginStatusEl(sid, sysDraft, targetUrl, curDisabled);
  }
}

function webScheduleLoginCheck(sid, rawUrl) {
  clearTimeout(webState.loginCheckTimer);
  if (!sid) return;
  webState.loginCheckTimer = setTimeout(() => {
    webCheckLoginStatus(sid, rawUrl);
  }, 350);
}

async function webForgetLogin(sid, rawUrl) {
  if (!sid) return;
  const parsed = webParseUrlInput(rawUrl);
  if (!parsed) return;
  const btn = $('#webBtnForgetLogin', main);
  if (btn) btn.disabled = true;
  try {
    await api(`/projects/${encodeURIComponent(sid)}/website/login?url=${encodeURIComponent(parsed.normalized)}`, {
      method: 'DELETE',
    });
    const sysDraft = webEnsureSysDraft(webGetDraft(sid));
    sysDraft.loginSaved = false;
    sysDraft.loginChecking = false;
    toast('បានលុប Session Login រួចរាល់ (Login forgotten)');
    const disabled = webState.busy || webState.chain.active || !!webState.analyzingSid || !!webState.scanningSid || !!webState.loginJob;
    webRenderLoginStatusEl(sid, sysDraft, parsed.normalized, disabled);
  } catch (err) {
    toast(err.message, true);
    if (btn) btn.disabled = false;
  }
}

function webBindLoginBoxButtons() {
  const confirmBtn = $('#webBtnLoginConfirm', main);
  if (confirmBtn) confirmBtn.addEventListener('click', webConfirmLoginJob);
  const cancelBtn = $('#webBtnLoginCancel', main);
  if (cancelBtn) cancelBtn.addEventListener('click', webCancelLoginJob);
}

function webRefreshLoginBox() {
  const box = $('#webLoginBox', main);
  if (!box) return;
  const lj = webState.loginJob;
  const show = (lj && (!S.sid || lj.sid === S.sid)) ? lj : null;
  box.innerHTML = webLoginBoxHtml(show);
  webBindLoginBoxButtons();
}

async function webConfirmLoginJob() {
  const lj = webState.loginJob;
  if (!lj || lj.confirming || lj.cancelling) return;
  lj.confirming = true;
  webRefreshLoginBox();
  try {
    await api(`/projects/${encodeURIComponent(lj.sid)}/website/login/confirm`, {
      method: 'POST',
      body: { job: lj.jobId },
    });
  } catch (err) {
    if (webState.loginJob && webState.loginJob.jobId === lj.jobId) {
      lj.confirming = false;
      webRefreshLoginBox();
    }
    toast(err.message, true);
  }
}

async function webCancelLoginJob() {
  const lj = webState.loginJob;
  if (!lj || lj.cancelling) return;
  lj.cancelling = true;
  webRefreshLoginBox();
  try {
    await api(`/jobs/${encodeURIComponent(lj.jobId)}/cancel`, { method: 'POST' });
    toast('បានស្នើសុំបោះបង់ (Cancel requested)');
  } catch (err) {
    if (webState.loginJob && webState.loginJob.jobId === lj.jobId) {
      lj.cancelling = false;
      webRefreshLoginBox();
    }
    toast(err.message, true);
  }
}

async function webPollLoginJob(jobId, sid, misses = 0) {
  const lj = webState.loginJob;
  if (!lj || lj.jobId !== jobId) return;
  let j;
  try {
    j = await api('/jobs/' + encodeURIComponent(jobId));
  } catch (err) {
    if (!webState.loginJob || webState.loginJob.jobId !== jobId) return;
    if (misses + 1 < 5) {
      setTimeout(() => webPollLoginJob(jobId, sid, misses + 1), 1500);
      return;
    }
    webState.loginJob = null;
    toast(err.message, true);
    if (S.section === 'website') render();
    return;
  }
  if (!webState.loginJob || webState.loginJob.jobId !== jobId) return;

  if (['done', 'error', 'cancelled'].includes(j.status)) {
    webState.loginJob = null;
    const sysDraft = webEnsureSysDraft(webGetDraft(sid));
    sysDraft.loginCheckUrl = '';
    if (j.status === 'done') {
      toast('បានរក្សា Login រួចរាល់ (Login session saved)');
    } else if (j.status === 'cancelled') {
      toast('បានបោះបង់ Login (Login cancelled)');
    } else {
      toast(j.error || ('Login ' + j.status), true, 8000);
    }
    await loadProjects();
    await refreshProject();
    if (S.section === 'website') render();
    if (j.status === 'done' && lj.then && S.section === 'website' && S.sid === sid && S.project) lj.then(S.project);
    return;
  }

  const prevWaiting = lj.waiting_login;
  const prevStatus = lj.status;
  lj.waiting_login = !!j.waiting_login;
  lj.status = j.status || 'running';
  if ((prevWaiting !== lj.waiting_login || prevStatus !== lj.status)
      && S.section === 'website' && S.sid === sid && !webState.newMode) {
    webRefreshLoginBox();
  }
  setTimeout(() => webPollLoginJob(jobId, sid, 0), 1000);
}

async function webStartLoginJob(isNew, p, { auto = false, then = null } = {}) {
  if (webState.busy || webState.chain.active || webState.analyzingSid || webState.scanningSid || webState.loginJob) return;
  const draftKey = isNew ? '__new__' : p.id;
  const draft = webGetDraft(draftKey);
  const vals = webReadFormVals(draft.form);
  draft.form = vals;
  const parsed = webParseUrlInput(vals.url);
  if (!parsed) {
    toast('សូមបញ្ចូលតំណភ្ជាប់ http(s) ត្រឹមត្រូវ (Enter a valid system URL)', true);
    const inp = $('#webUrl', main) || $('#wrecUrl', main);
    if (inp) inp.focus();
    return;
  }

  const account = auto
    ? { user: (webEnsureSysDraft(draft).loginUser || '').trim(), password: webState.secret.value }
    : {};
  webState.secret = { key: '', value: '' };
  webState.busy = true;
  let sid = p ? p.id : null;
  try {
    if (isNew) {
      sid = await webCreateWebsiteProject(parsed, vals, 'system');
    }
    const res = await api(`/projects/${encodeURIComponent(sid)}/website/login`, {
      method: 'POST',
      body: { url: parsed.normalized, ...account },
    });
    const jid = jobIdFrom(res);
    if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
    webState.loginJob = {
      sid,
      jobId: jid,
      status: (res.job && res.job.status) || 'running',
      waiting_login: !!(res.job && res.job.waiting_login),
      auto,
      then,
      confirming: false,
      cancelling: false,
      error: '',
    };
    webState.busy = false;
    webPollLoginJob(jid, sid, 0);
    render();
  } catch (err) {
    webState.busy = false;
    toast(err.message, true);
    render();
  }
}

async function webStartDiscoverJob(isNew, p) {
  if (webState.busy || webState.chain.active || webState.analyzingSid || webState.scanningSid || webState.loginJob) return;
  const draftKey = isNew ? '__new__' : p.id;
  const draft = webGetDraft(draftKey);
  const sysDraft = webEnsureSysDraft(draft);
  const vals = webReadFormVals(draft.form);
  draft.form = vals;
  const parsed = webParseUrlInput(vals.url);
  if (!parsed) {
    toast('សូមបញ្ចូលតំណភ្ជាប់ http(s) ត្រឹមត្រូវ (Enter a valid system URL)', true);
    const inp = $('#webUrl', main);
    if (inp) inp.focus();
    return;
  }
  if (webLoginFirst(draftKey, isNew, p, (proj) => webStartDiscoverJob(false, proj))) return;

  webState.busy = true;
  let sid = p ? p.id : null;
  try {
    if (isNew) {
      sid = await webCreateWebsiteProject(parsed, vals, 'system');
    }
    const targetDraft = webGetDraft(sid);
    const targetSys = webEnsureSysDraft(targetDraft);
    webSaveSysStorage(sid, targetSys);
    webState.scanningSid = sid;

    const res = await api(`/projects/${encodeURIComponent(sid)}/website/discover`, {
      method: 'POST',
      body: { url: parsed.normalized, deep: !!sysDraft.deep },
    });
    const jid = jobIdFrom(res);
    if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');

    webState.busy = false;
    watchJob(jid, (j) => {
      if (webState.scanningSid === sid) webState.scanningSid = null;
      if (j.status === 'done') {
        const d = webGetDraft(sid);
        d.mode = 'system';
        if (d.sys) d.sys.loginCheckUrl = '';
      }
    });
    render();
  } catch (err) {
    webState.busy = false;
    webState.scanningSid = null;
    toast(err.message, true);
    render();
  }
}

async function webHandleAnalyzeSubmit({ isNew, oneClick, isSystem = false, p, hasScript }) {
  if (webState.busy || webState.chain.active || webState.analyzingSid || webState.scanningSid || webState.loginJob) return;
  const draftKey = isNew ? '__new__' : p.id;
  const draft = webGetDraft(draftKey);
  const vals = webReadFormVals(draft.form);
  draft.form = vals;
  const parsed = webParseUrlInput(vals.url);
  if (!parsed) {
    toast('សូមបញ្ចូលតំណភ្ជាប់ http(s) ត្រឹមត្រូវ (Enter a valid website URL)', true);
    const inp = $('#webUrl', main);
    if (inp) inp.focus();
    return;
  }

  const sysDraft = isSystem ? webEnsureSysDraft(draft) : null;
  const sysPages = isSystem
    ? (sysDraft.selected || []).slice(0, webMAX_SYS_PAGES).map((it) => ({
        url: it.url,
        title: it.title || webShortPath(it.url),
        group: it.group || '',
      }))
    : null;
  if (isSystem && (!sysPages || !sysPages.length)) {
    toast('សូមជ្រើសរើសយ៉ាងហោចណាស់ ១ ទំព័រ (Select at least one page)', true);
    return;
  }

  if (!isNew && hasScript) {
    const ok = confirm('មាន Script រួចហើយ។ តើអ្នកចង់វិភាគគេហទំព័រឡើងវិញ និងជំនួស Script បច្ចុប្បន្នមែនទេ?\n(A script already exists. Analyze again and replace it?)');
    if (!ok) return;
  }

  webState.busy = true;
  let sid = p ? p.id : null;
  try {
    if (isNew) {
      sid = await webCreateWebsiteProject(parsed, vals, isSystem ? 'system' : 'public');
    } else if (isSystem) {
      webSaveSysStorage(sid, sysDraft);
    }

    const patched = await api(`/projects/${encodeURIComponent(sid)}`, {
      method: 'PATCH',
      body: { settings: { voice: vals.voice } },
    });
    if (patched && patched.id && S.sid === sid) S.project = patched;

    const analyzeBody = isSystem
      ? {
          url: parsed.normalized,
          pages: sysPages,
          hide: vals.hide,
          seconds: vals.seconds,
          tone: vals.tone,
          lang: vals.lang,
          aspect: vals.aspect,
        }
      : {
          url: parsed.raw,
          max_pages: vals.max_pages,
          seconds: vals.seconds,
          tone: vals.tone,
          lang: vals.lang,
          aspect: vals.aspect,
        };

    const runId = ++webState.chain.runId;
    if (oneClick) {
      const bVals = isNew
        ? { voice: vals.voice, aspect: vals.aspect, cap_style: 'box', ken_burns: true, preset: 'reading' }
        : { ...webReadBuildVals(p && p.settings), voice: vals.voice, aspect: vals.aspect };
      webState.chain = {
        active: true,
        runId,
        sid,
        phase: 'analyze',
        step: 1,
        failedStep: 0,
        error: '',
        buildSettings: bVals,
      };
    } else {
      webState.analyzingSid = sid;
      if (webState.chain.sid === sid && !webState.chain.active) {
        webState.chain.step = 0;
        webState.chain.failedStep = 0;
        webState.chain.error = '';
      }
    }

    const res = await api(`/projects/${encodeURIComponent(sid)}/website/analyze`, {
      method: 'POST',
      body: analyzeBody,
    });
    const jid = jobIdFrom(res);
    if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');

    webState.busy = false;
    watchJob(jid, (j) => {
      if (j.status === 'done') {
        if (isSystem) {
          const d = webGetDraft(sid);
          d.sceneSig = null;
          d.scenes = null;
          d.mode = 'system';
          if (d.sys) webSaveSysStorage(sid, d.sys);
        } else {
          delete webState.drafts[sid];
        }
      }
      if (!oneClick) {
        if (webState.analyzingSid === sid) webState.analyzingSid = null;
        return;
      }
      const c = webState.chain;
      if (!c.active || c.runId !== runId) return;
      if (j.status !== 'done') {
        c.active = false;
        c.failedStep = c.step || 1;
        c.error = j.error || j.status;
        return;
      }
      webStartBuildJob(sid, runId, c.buildSettings);
    });
    render();
  } catch (err) {
    webState.busy = false;
    webState.analyzingSid = null;
    if (oneClick && webState.chain.active) {
      webState.chain.failedStep = webState.chain.step || 1;
      webState.chain.error = err.message;
    }
    webState.chain.active = false;
    toast(err.message, true);
    render();
  }
}

async function webHandleBuildAndRender(p) {
  const sid = p.id;
  if (webState.busy || webState.chain.active || webState.analyzingSid || webState.scanningSid || webState.loginJob) return;
  const bVals = webReadBuildVals(p.settings);
  webState.busy = true;
  try {
    await webSaveScenes(sid, p);
    const runId = ++webState.chain.runId;
    webState.chain = {
      active: true,
      runId,
      sid,
      phase: 'build',
      step: 3,
      failedStep: 0,
      error: '',
      buildSettings: bVals,
    };
    webState.busy = false;
    webStartBuildJob(sid, runId, bVals);
    render();
  } catch (err) {
    webState.busy = false;
    webState.chain.active = false;
    toast(err.message, true);
  }
}

function webBindFormDraft(draftKey, isSystem = false) {
  const draft = webGetDraft(draftKey);
  const fields = ['#webUrl', '#webPages', '#webSeconds', '#webTone', '#webLang', '#webAspect', '#webVoice', '#webHide'];
  const sync = (sel) => {
    draft.form = webReadFormVals(draft.form);
    if (isSystem && sel === '#webUrl' && draftKey !== '__new__') {
      webScheduleLoginCheck(draftKey, draft.form.url);
    }
    if (isSystem && sel === '#webSeconds') {
      const infoEl = $('#webPerPageInfo', main);
      const sysDraft = webEnsureSysDraft(draft);
      if (infoEl) infoEl.innerHTML = webSysPerPageHtml(draft.form.seconds, (sysDraft.selected || []).length);
    }
  };
  fields.forEach((sel) => {
    const el = $(sel, main);
    if (!el) return;
    el.addEventListener(el.tagName === 'INPUT' ? 'input' : 'change', () => sync(sel));
  });
}

function webBindModeSwitch(draftKey) {
  $$('[data-web-mode]', main).forEach((btn) => {
    btn.addEventListener('click', () => {
      const nextMode = btn.dataset.webMode;
      const draft = webGetDraft(draftKey);
      const curMode = draft.mode || 'public';
      if (nextMode === curMode) return;
      draft.form = webReadFormVals(draft.form);
      draft.mode = nextMode;
      render();
    });
  });
}

function webApplyGroupCheckboxStates(allPages, sysDraft, disabled) {
  const { groups } = webGroupPagesMap(allPages, sysDraft.search);
  const selectedSet = new Set((sysDraft.selected || []).map((x) => x.url));
  $$('[data-sys-page]', main).forEach((cb) => {
    cb.checked = selectedSet.has(cb.dataset.sysPage);
    cb.disabled = !!disabled;
  });
  $$('[data-sys-group]', main).forEach((cb) => {
    const grp = cb.dataset.sysGroup;
    const items = groups.get(grp) || [];
    const total = items.length;
    const count = items.filter((pg) => selectedSet.has(pg.url)).length;
    cb.checked = total > 0 && count === total;
    cb.indeterminate = count > 0 && count < total;
    cb.disabled = !!disabled;
  });
  $$('[data-sys-gcount]', main).forEach((el) => {
    const grp = el.dataset.sysGcount;
    const items = groups.get(grp) || [];
    const count = items.filter((pg) => selectedSet.has(pg.url)).length;
    el.textContent = `(${count}/${items.length})`;
  });
}

function webBindSystemEvents(p, sid, isNew, hasScript, disabled) {
  const draftKey = isNew ? '__new__' : sid;
  const draft = webGetDraft(draftKey);
  const sysDraft = webEnsureSysDraft(draft);

  const persist = () => {
    if (!isNew && sid) webSaveSysStorage(sid, sysDraft);
  };

  const togglePageSelection = (pg, checked) => {
    const idx = sysDraft.selected.findIndex((x) => x.url === pg.url);
    if (checked) {
      if (idx >= 0) return true;
      if (sysDraft.selected.length >= webMAX_SYS_PAGES) {
        toast(`អាចជ្រើសបានច្រើនបំផុត ${webMAX_SYS_PAGES} ទំព័រ (Maximum ${webMAX_SYS_PAGES} pages)`, true);
        return false;
      }
      sysDraft.selected.push({
        url: pg.url,
        title: pg.title || webShortPath(pg.url),
        group: pg.rawGroup !== undefined ? pg.rawGroup : (pg.group || ''),
      });
      return true;
    }
    if (idx >= 0) sysDraft.selected.splice(idx, 1);
    return true;
  };

  const syncPanels = ({ refreshTree = true, refreshChosen = true } = {}) => {
    const allPages = webMergedSystemPages(p, sysDraft);
    const selectedCount = sysDraft.selected.length;
    const seconds = (draft.form && draft.form.seconds) || Number($('#webSeconds', main) && $('#webSeconds', main).value) || 60;

    if (refreshTree) {
      const oldTree = $('#webPageTreeWrap', main);
      if (oldTree) sysDraft.treeScrollTop = oldTree.scrollTop;
      const treeContainer = $('#webPageTreeContainer', main);
      if (treeContainer) {
        treeContainer.innerHTML = webSysTreeHtml(allPages, sysDraft, disabled);
        bindTreeEvents();
        const newTree = $('#webPageTreeWrap', main);
        if (newTree) newTree.scrollTop = sysDraft.treeScrollTop || 0;
      }
    } else {
      webApplyGroupCheckboxStates(allPages, sysDraft, disabled);
    }

    if (refreshChosen) {
      const oldChosen = $('#webChosenList', main);
      if (oldChosen) sysDraft.chosenScrollTop = oldChosen.scrollTop;
      const chosenWrap = $('#webChosenWrap', main);
      if (chosenWrap) {
        chosenWrap.innerHTML = webSysChosenHtml(sysDraft, disabled);
        bindChosenEvents();
        const newChosen = $('#webChosenList', main);
        if (newChosen) newChosen.scrollTop = sysDraft.chosenScrollTop || 0;
      }
    }

    const counterEl = $('#webSelectedCounter', main);
    if (counterEl) counterEl.textContent = `បានជ្រើស ${selectedCount} / ${webMAX_SYS_PAGES}`;
    const infoEl = $('#webPerPageInfo', main);
    if (infoEl) infoEl.innerHTML = webSysPerPageHtml(seconds, selectedCount);

    const selAllBtn = $('#webBtnSelAll', main);
    if (selAllBtn) selAllBtn.disabled = disabled || !allPages.length;
    const selNoneBtn = $('#webBtnSelNone', main);
    if (selNoneBtn) selNoneBtn.disabled = disabled || !selectedCount;
    const analyzeBtn = $('#webBtnSysAnalyze', main);
    if (analyzeBtn) analyzeBtn.disabled = disabled || !selectedCount;
    const oneClickBtn = $('#webBtnSysOneClick', main);
    if (oneClickBtn) oneClickBtn.disabled = disabled || !selectedCount;
  };

  function bindTreeEvents() {
    const treeEl = $('#webPageTreeWrap', main);
    if (treeEl) {
      treeEl.addEventListener('scroll', () => { sysDraft.treeScrollTop = treeEl.scrollTop; });
    }
    const allPages = webMergedSystemPages(p, sysDraft);
    const pageMap = new Map(allPages.map((pg) => [pg.url, pg]));
    const { groups } = webGroupPagesMap(allPages, sysDraft.search);

    $$('[data-sys-page]', main).forEach((cb) => {
      cb.addEventListener('change', () => {
        const pg = pageMap.get(cb.dataset.sysPage);
        if (!pg) return;
        const ok = togglePageSelection(pg, cb.checked);
        if (!ok) { cb.checked = false; return; }
        persist();
        syncPanels({ refreshTree: false, refreshChosen: true });
      });
    });

    $$('[data-sys-group]', main).forEach((cb) => {
      cb.addEventListener('change', () => {
        const items = groups.get(cb.dataset.sysGroup) || [];
        for (const pg of items) {
          if (!togglePageSelection(pg, cb.checked)) break;
        }
        persist();
        syncPanels({ refreshTree: false, refreshChosen: true });
      });
    });

    webApplyGroupCheckboxStates(allPages, sysDraft, disabled);
  }

  function bindChosenEvents() {
    const chosenEl = $('#webChosenList', main);
    if (chosenEl) {
      chosenEl.addEventListener('scroll', () => { sysDraft.chosenScrollTop = chosenEl.scrollTop; });
    }
    $$('[data-sys-title]', main).forEach((inp) => {
      inp.addEventListener('input', () => {
        const idx = Number(inp.dataset.sysTitle);
        if (sysDraft.selected[idx]) {
          sysDraft.selected[idx].title = inp.value;
          persist();
        }
      });
    });
    $$('[data-sys-move]', main).forEach((btn) => {
      btn.addEventListener('click', () => {
        const i = Number(btn.dataset.i);
        const dir = btn.dataset.sysMove === 'up' ? -1 : 1;
        const j = i + dir;
        if (j < 0 || j >= sysDraft.selected.length) return;
        const tmp = sysDraft.selected[i];
        sysDraft.selected[i] = sysDraft.selected[j];
        sysDraft.selected[j] = tmp;
        persist();
        syncPanels({ refreshTree: false, refreshChosen: true });
      });
    });
    $$('[data-sys-rm]', main).forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.sysRm);
        if (idx < 0 || idx >= sysDraft.selected.length) return;
        sysDraft.selected.splice(idx, 1);
        persist();
        syncPanels({ refreshTree: false, refreshChosen: true });
      });
    });
  }

  bindTreeEvents();
  bindChosenEvents();
  webBindLoginBoxButtons();

  const forgetBtn = $('#webBtnForgetLogin', main);
  if (forgetBtn) {
    forgetBtn.addEventListener('click', () => {
      const urlVal = ($('#webUrl', main) && $('#webUrl', main).value) || (draft.form && draft.form.url) || '';
      webForgetLogin(sid, urlVal);
    });
  }

  webBindLoginFields(draftKey, isNew, p);

  const deepCb = $('#webSysDeep', main);
  if (deepCb) {
    deepCb.addEventListener('change', () => {
      sysDraft.deep = deepCb.checked;
      persist();
    });
  }

  const scanBtn = $('#webBtnScan', main);
  if (scanBtn) {
    scanBtn.addEventListener('click', () => webStartDiscoverJob(isNew, p));
  }

  const searchEl = $('#webPageSearch', main);
  if (searchEl) {
    searchEl.addEventListener('input', () => {
      sysDraft.search = searchEl.value;
      syncPanels({ refreshTree: true, refreshChosen: false });
    });
  }

  const selAllBtn = $('#webBtnSelAll', main);
  if (selAllBtn) {
    selAllBtn.addEventListener('click', () => {
      const allPages = webMergedSystemPages(p, sysDraft);
      const { groups } = webGroupPagesMap(allPages, sysDraft.search);
      let capped = false;
      groups.forEach((items) => {
        for (const pg of items) {
          if (!togglePageSelection(pg, true)) { capped = true; break; }
        }
      });
      persist();
      syncPanels({ refreshTree: false, refreshChosen: true });
      if (capped) toast(`បានជ្រើសដល់កម្រិតអតិបរមា ${webMAX_SYS_PAGES} ទំព័រ (Reached max ${webMAX_SYS_PAGES} pages)`);
    });
  }

  const selNoneBtn = $('#webBtnSelNone', main);
  if (selNoneBtn) {
    selNoneBtn.addEventListener('click', () => {
      sysDraft.selected = [];
      persist();
      syncPanels({ refreshTree: false, refreshChosen: true });
    });
  }

  const manualInp = $('#webManualUrl', main);
  const addManualPage = () => {
    const rawPage = manualInp ? manualInp.value : sysDraft.manualUrl;
    const sysData = (p && p.source && p.source.system) || null;
    const typed = webParseUrlInput($('#webUrl', main) && $('#webUrl', main).value);
    const sysUrl = (sysData && (!typed || typed.normalized === sysData.url) && sysData.final_url) || (typed && typed.normalized) || '';
    const parsed = webParseManualPageUrl(rawPage, sysUrl);
    if (parsed.error) {
      toast(parsed.error, true);
      if (manualInp) manualInp.focus();
      return;
    }
    const allPages = webMergedSystemPages(p, sysDraft);
    let existing = allPages.find((pg) => pg.url === parsed.url);
    if (!existing) {
      const entry = {
        url: parsed.url,
        title: webShortPath(parsed.url) || parsed.url,
        group: 'បន្ថែមដោយដៃ (Manual)',
      };
      sysDraft.manualPages.push(entry);
      existing = { ...entry, rawGroup: entry.group };
    }
    togglePageSelection(existing, true);
    sysDraft.manualUrl = '';
    if (manualInp) manualInp.value = '';
    persist();
    syncPanels({ refreshTree: true, refreshChosen: true });
  };
  if (manualInp) {
    manualInp.addEventListener('input', () => { sysDraft.manualUrl = manualInp.value; });
    manualInp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        addManualPage();
      }
    });
  }
  const manualBtn = $('#webBtnManualAdd', main);
  if (manualBtn) {
    manualBtn.addEventListener('click', addManualPage);
  }

  const analyzeBtn = $('#webBtnSysAnalyze', main);
  if (analyzeBtn) {
    analyzeBtn.addEventListener('click', () => {
      webHandleAnalyzeSubmit({ isNew, oneClick: false, isSystem: true, p, hasScript });
    });
  }
  const oneBtn = $('#webBtnSysOneClick', main);
  if (oneBtn) {
    oneBtn.addEventListener('click', () => {
      webHandleAnalyzeSubmit({ isNew, oneClick: true, isSystem: true, p, hasScript });
    });
  }
}

async function secWebsite() {
  webInjectCss();
  webClearObserver();
  await loadVoices();

  const p = S.project;
  if (webState.newMode && (S.sid || null) !== webState.newFromSid) {
    webState.newMode = false;
  }
  const isWebsiteProj = !!(p && p.type === 'website');
  const showModeA = !isWebsiteProj || webState.newMode;
  const globalRunning = webState.busy || webState.chain.active || !!webState.analyzingSid || !!webState.scanningSid || !!webState.loginJob || wrecBusy();
  const locked = globalRunning;
  if (wrecState.dialog && (webState.newMode || !p || wrecState.dialog.sid !== p.id)) wrecState.dialog.close();

  const curDraftKey = showModeA ? '__new__' : p.id;
  const curDraft = webGetDraft(curDraftKey);
  const curMode = showModeA ? (curDraft.mode || 'public') : webGetMode(p, curDraft);

  let prevMainScroll = 0;
  const keepScroll = !!$('#webAnalyzeCard', main)
    && webState.lastRenderSid === curDraftKey
    && webState.lastRenderMode === curMode;
  if (keepScroll) {
    prevMainScroll = main.scrollTop;
    const oldTree = $('#webPageTreeWrap', main);
    if (oldTree && curDraft.sys) curDraft.sys.treeScrollTop = oldTree.scrollTop;
    const oldChosen = $('#webChosenList', main);
    if (oldChosen && curDraft.sys) curDraft.sys.chosenScrollTop = oldChosen.scrollTop;
  }
  webState.lastRenderSid = curDraftKey;
  webState.lastRenderMode = curMode;

  if (showModeA) {
    const draft = curDraft;
    const mode = curMode;
    if (!draft.mode) draft.mode = mode;
    const sysDraft = webEnsureSysDraft(draft);
    const vals = webDefaultFormVals(null, draft, mode === 'system');
    const list = S.projects.filter((x) => x.type === 'website');
    const backBtn = isWebsiteProj
      ? `<button type="button" id="webBtnBack">← ត្រឡប់ទៅគម្រោង (Back to project)</button>`
      : '';
    main.innerHTML = `
      ${head(
        '🌐 គេហទំព័រ → វីដេអូ (Website → Video)',
        'បញ្ចូលតំណភ្ជាប់គេហទំព័រ ដើម្បីអានខ្លឹមសារ ថតរូប សរសេរ Script និងបង្កើតវីដេអូជាភាសាខ្មែរ។ (Capture a website, write Khmer narration and render an MP4.)',
        backBtn,
      )}
      ${webState.chain.active ? `<div class="alert">⏳ កំពុងដំណើរការបង្កើតវីដេអូ... (A video job is currently running.)</div>` : ''}
      ${mode === 'record' ? webRecordNewCardHtml(vals, locked) : mode === 'system'
        ? webSystemCardHtml(null, null, vals, sysDraft, globalRunning, false)
        : webAnalyzeCardHtml(vals, globalRunning, false, false)}
      <div class="card">
        <h3>🗂 គម្រោងគេហទំព័រដែលមានស្រាប់ (Existing website projects)</h3>
        ${projectGrid(list, 'website')}
      </div>`;

    webBindModeSwitch('__new__');
    webBindFormDraft('__new__', mode === 'system');
    const backEl = $('#webBtnBack', main);
    if (backEl) backEl.addEventListener('click', () => { webState.newMode = false; render(); });
    $$('.pcard[data-open]', main).forEach((card) => {
      card.addEventListener('click', () => { webState.newMode = false; });
    });

    if (mode === 'record') {
      $('#webRecordForm', main).addEventListener('submit', async (e) => {
        e.preventDefault();
        const form = webReadFormVals(draft.form);
        const parsed = webParseUrlInput(form.url);
        if (!parsed) { toast('សូមបញ្ចូលតំណភ្ជាប់ http(s) ត្រឹមត្រូវ (Enter a valid URL)', true); return; }
        if (webState.busy) return;
        webState.busy = true;
        try {
          const sid = await webCreateWebsiteProject(parsed, form, 'record');
          wrecGetDraft(sid).form = { url: parsed.normalized, aspect: form.aspect, touched: true };
        } catch (err) {
          toast(err.message, true);
        }
        webState.busy = false;
        render();
      });
    } else if (mode === 'system') {
      webBindSystemEvents(null, null, true, false, globalRunning);
      const treeEl = $('#webPageTreeWrap', main);
      if (treeEl) treeEl.scrollTop = sysDraft.treeScrollTop || 0;
      const chosenEl = $('#webChosenList', main);
      if (chosenEl) chosenEl.scrollTop = sysDraft.chosenScrollTop || 0;
    } else {
      const form = $('#webAnalyzeForm', main);
      if (form) {
        form.addEventListener('submit', (e) => {
          e.preventDefault();
          webHandleAnalyzeSubmit({ isNew: true, oneClick: false, isSystem: false, p: null, hasScript: false });
        });
      }
      const oneBtn = $('#webBtnOneClick', main);
      if (oneBtn) {
        oneBtn.addEventListener('click', () => {
          webHandleAnalyzeSubmit({ isNew: true, oneClick: true, isSystem: false, p: null, hasScript: false });
        });
      }
    }
    if (keepScroll) main.scrollTop = prevMainScroll;
    return;
  }

  // Mode B: Existing website project open
  const sid = p.id;
  const draft = curDraft;
  const mode = curMode;
  if (!draft.mode) draft.mode = mode;
  const sysDraft = webInitSysDraft(p, draft, sid);

  const sig = webSceneSig(p);
  if (draft.sceneSig !== sig) {
    draft.sceneSig = sig;
    draft.scenes = webScenesFromProject(p);
  }
  const scenes = draft.scenes || [];
  const hasScript = ((p.script && p.script.scenes) || []).length > 0;
  const frames = (p.storyboard && p.storyboard.frames) || [];
  const formVals = webDefaultFormVals(p, draft, mode === 'system');
  const buildVals = webDefaultBuildVals(p, draft);
  const analyzedAspect = (p.settings && p.settings.aspect) || '';
  const hasWebsite = !!(p.source && (p.source.website || p.source.recording));
  const aspectMismatch = hasWebsite && analyzedAspect && buildVals.aspect !== analyzedAspect;
  const otherChainRunning = globalRunning && !wrecBusy() && webState.chain.sid !== sid && webState.analyzingSid !== sid
    && webState.scanningSid !== sid && (!webState.loginJob || webState.loginJob.sid !== sid);

  main.innerHTML = `
    ${head(
      `🌐 ${esc(p.title || 'Website')}`,
      `គេហទំព័រ → វីដេអូ (Website → Video) · ${statusBadge(p.status)}${p.editor_pid ? ' · មាន Timeline (linked)' : ''}`,
      `<button type="button" id="webBtnNew">＋ គេហទំព័រថ្មី (New website)</button>
       ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}"><button type="button">🎬 បើក Editor (Open Editor) ↗</button></a>` : ''}`,
    )}
    ${stagesHtml(p)}
    ${otherChainRunning ? `<div class="alert warn">⏳ មានដំណើរការផ្សេងកំពុងរត់លើគម្រោងផ្សេង។ (Another job is running on a different project.)</div>` : ''}
    ${webStepsHtml(sid)}
    ${mode === 'record'
      ? `<div class="card" id="webAnalyzeCard">${webModeSwitchHtml('record', locked)}
          <div class="web-sys-step" style="margin-bottom:0">
            <div class="web-sys-step-h"><span>🔐 Login ចូល System (បើត្រូវការ)</span><span class="spacer"></span>
              <span class="row" id="webLoginStatus"></span></div>
            ${webLoginFieldsHtml(sid, sysDraft, globalRunning)}
            <div id="webLoginBox">${webLoginBoxHtml(webState.loginJob && webState.loginJob.sid === sid ? webState.loginJob : null)}</div>
          </div></div>${wrecPanelHtml(p, globalRunning)}`
      : mode === 'system'
      ? webSystemCardHtml(p, sid, formVals, sysDraft, globalRunning, hasScript)
      : webAnalyzeCardHtml(formVals, globalRunning, true, hasScript)}
    ${mode === 'record' ? '' : webSourceCardHtml(p)}
    <div class="card flush">
      <h3>✍️ ឈុត និងអត្ថបទអាន (Scenes &amp; narration) <span class="hint">${scenes.length} ឈុត (scenes)</span></h3>
      <div class="card-body">
        ${scenes.length
          ? scenes.map((entry, idx) => webSceneCardHtml(entry, idx, scenes.length, sid, p.updated, frames, locked)).join('')
            + `<div class="row end" style="margin-top:10px">
                <button type="button" id="webBtnSaveScript" ${locked ? 'disabled' : ''}>💾 រក្សាទុក Script (Save script)</button>
              </div>`
          : '<div class="empty"><span class="big">🌐</span>មិនទាន់មាន Script ទេ។ សូមវិភាគគេហទំព័រខាងលើជាមុនសិន។ (No scenes yet. Analyze a website above.)</div>'}
      </div>
    </div>
    <div class="card">
      <h3>🎙 សំឡេង និងការបង្កើតវីដេអូ (Voice &amp; video options)</h3>
      <div class="grid2">
        <div><label for="webBuildVoice">សំឡេងអ្នកអាន (Voice)</label>
          <select id="webBuildVoice" ${locked ? 'disabled' : ''}>${voiceOptions(buildVals.voice)}</select></div>
        <div><label for="webBuildAspect">ទំហំវីដេអូ (Aspect)</label>
          <select id="webBuildAspect" ${locked ? 'disabled' : ''}>${webSelectOpts(webASPECTS, buildVals.aspect)}</select></div>
      </div>
      <div class="grid2">
        <div><label for="webBuildCap">ម៉ូតអក្សររត់ (Caption style)</label>
          <select id="webBuildCap" ${locked ? 'disabled' : ''}>${webSelectOpts([['outline', 'គែមអក្សរ (Outline)'], ['box', 'ប្រអប់ផ្ទៃក្រោយ (Box)']], buildVals.cap_style)}</select></div>
        <div><label>ចលនារូបភាព (Ken Burns motion)</label>
          <label class="inline"><input type="checkbox" id="webBuildKen" ${buildVals.ken_burns ? 'checked' : ''} ${locked ? 'disabled' : ''}> ចលនា Zoom យឺតៗ (Slow zoom on stills)</label></div>
      </div>
      <div class="alert warn ${aspectMismatch ? '' : 'hidden'}" id="webAspectWarn">
        ⚠️ ទំហំវីដេអូដែលបានជ្រើសខុសពីទំហំដែលបានវិភាគ (${esc(analyzedAspect)})។ សូមវិភាគគេហទំព័រឡើងវិញដើម្បីថតរូបតាមទំហំថ្មី!
        (Aspect differs from analyzed ${esc(analyzedAspect)} — please analyze again.)
      </div>
      <div class="row" style="margin-top:12px">
        <button type="button" class="primary" id="webBtnBuildRender" ${(locked || !scenes.length) ? 'disabled' : ''}>🎬 បង្កើតវីដេអូ</button>
        <span class="hint">រក្សាទុក Script → បង្កើតសំឡេង/Timeline → Render MP4 (Save → Build → Render)</span>
      </div>
    </div>
    ${webOutputCardHtml(p)}`;

  webObserveAnalyzeSubstep(sid);
  webBindModeSwitch(sid);
  webBindFormDraft(sid, mode === 'system');
  if (mode === 'record') {
    wrecBind(p, globalRunning);
    webBindLoginFields(sid, false, p);
    webBindLoginBoxButtons();
    const wUrl = $('#wrecUrl', main);
    if (wUrl) wUrl.addEventListener('input', () => webScheduleLoginCheck(sid, wUrl.value));
    webRenderLoginStatusEl(sid, sysDraft, webLoginUrlValue(), globalRunning);
    const typed = webParseUrlInput(webLoginUrlValue());
    if (typed && sysDraft.loginCheckUrl !== typed.normalized && !sysDraft.loginChecking) webCheckLoginStatus(sid, typed.normalized);
  }

  const btnNew = $('#webBtnNew', main);
  if (btnNew) {
    btnNew.addEventListener('click', () => {
      webState.newMode = true;
      webState.newFromSid = S.sid || null;
      render();
    });
  }

  if (mode === 'system') {
    webBindSystemEvents(p, sid, false, hasScript, globalRunning);
    const treeEl = $('#webPageTreeWrap', main);
    if (treeEl) treeEl.scrollTop = sysDraft.treeScrollTop || 0;
    const chosenEl = $('#webChosenList', main);
    if (chosenEl) chosenEl.scrollTop = sysDraft.chosenScrollTop || 0;

    const parsedUrl = webParseUrlInput(formVals.url);
    if (parsedUrl && sysDraft.loginCheckUrl !== parsedUrl.normalized && !sysDraft.loginChecking) {
      webCheckLoginStatus(sid, parsedUrl.normalized);
    }
  } else {
    const form = $('#webAnalyzeForm', main);
    if (form) {
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        webHandleAnalyzeSubmit({ isNew: false, oneClick: false, isSystem: false, p, hasScript });
      });
    }
    const oneBtn = $('#webBtnOneClick', main);
    if (oneBtn) {
      oneBtn.addEventListener('click', () => {
        webHandleAnalyzeSubmit({ isNew: false, oneClick: true, isSystem: false, p, hasScript });
      });
    }
  }

  // Scene editing & reordering
  $$('[data-wscene]', main).forEach((row) => {
    const idx = Number(row.dataset.wscene);
    const entry = scenes[idx];
    if (!entry) return;
    const t = $('[data-wf="title"]', row);
    const tx = $('[data-wf="text"]', row);
    const kp = $('[data-wf="keep"]', row);
    if (t) t.addEventListener('input', () => { entry.title = t.value; });
    if (tx) tx.addEventListener('input', () => { entry.text = tx.value; });
    if (kp) kp.addEventListener('change', () => {
      entry.keep = kp.checked;
      row.classList.toggle('web-muted', !entry.keep);
    });
  });

  $$('[data-wmove]', main).forEach((btn) => {
    btn.addEventListener('click', () => {
      webSyncSceneInputs(sid);
      const i = Number(btn.dataset.i);
      const dir = btn.dataset.wmove === 'up' ? -1 : 1;
      const j = i + dir;
      if (j < 0 || j >= scenes.length) return;
      const tmp = scenes[i];
      scenes[i] = scenes[j];
      scenes[j] = tmp;
      render();
    });
  });

  const saveBtn = $('#webBtnSaveScript', main);
  if (saveBtn) {
    saveBtn.addEventListener('click', async () => {
      saveBtn.disabled = true;
      try {
        await webSaveScenes(sid, p);
        toast('បានរក្សាទុក Script រួចរាល់ (Script saved)');
        render();
      } catch (err) {
        toast(err.message, true);
        saveBtn.disabled = false;
      }
    });
  }

  // Build options draft + aspect mismatch warning
  const syncBuild = () => {
    const bv = webReadBuildVals(p.settings);
    webGetDraft(sid).build = {
      voice: bv.voice,
      aspect: bv.aspect,
      cap_style: bv.cap_style,
      ken_burns: bv.ken_burns,
    };
    const warnEl = $('#webAspectWarn', main);
    if (warnEl) {
      const mismatch = hasWebsite && analyzedAspect && bv.aspect !== analyzedAspect;
      warnEl.classList.toggle('hidden', !mismatch);
    }
  };
  ['#webBuildVoice', '#webBuildAspect', '#webBuildCap', '#webBuildKen'].forEach((sel) => {
    const el = $(sel, main);
    if (el) el.addEventListener('change', syncBuild);
  });

  const buildRenderBtn = $('#webBtnBuildRender', main);
  if (buildRenderBtn) {
    buildRenderBtn.addEventListener('click', () => webHandleBuildAndRender(p));
  }

  if (keepScroll) main.scrollTop = prevMainScroll;
}
