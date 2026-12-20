'use strict';
/* AI Studio appearance — theme presets, font, text size, density, corner radius and custom colours.
   Loaded in <head> before app.js so the saved look is applied before the first paint (no flash).
   Storage (Contract 2): localStorage "aistudio.appearance" = {preset, font, fs, density, radius, colors:{bg,panel,field,text,accent}}
   mirrored to the server via PATCH /api/video-studio/system/settings {"appearance": {...}}. */
(function () {
  const KEY = 'aistudio.appearance';
  const API = '/api/video-studio';
  const FALLBACK = "'Khmer OS Battambang', 'Khmer OS Siemreap', 'Leelawadee UI', 'Segoe UI', system-ui, sans-serif";
  const SAMPLE = 'សួស្តី AI Studio — Aa 123';

  const presets = {
    'Dark Pro': { label: 'Dark Pro', km: 'ងងឹត', colors: { bg: '#141416', panel: '#1e1e21', field: '#121214', text: '#e7e7ec', accent: '#4f8cff' } },
    'Light': { label: 'Light', km: 'ភ្លឺ', colors: { bg: '#f3f4f7', panel: '#ffffff', field: '#ffffff', text: '#1b2230', accent: '#2563eb' } },
    'Midnight Blue': { label: 'Midnight Blue', km: 'ខៀវយប់', colors: { bg: '#0b1222', panel: '#131d33', field: '#0a1120', text: '#e2e9f6', accent: '#5b9dff' } },
    'High Contrast': { label: 'High Contrast', km: 'កម្រិតពណ៌ខ្ពស់', colors: { bg: '#000000', panel: '#0d0d0d', field: '#000000', text: '#ffffff', accent: '#ffd60a' } },
    'Warm Sepia': { label: 'Warm Sepia', km: 'ពណ៌ក្រដាស', colors: { bg: '#f1e9dc', panel: '#fbf6ee', field: '#fffdf8', text: '#3a2e21', accent: '#b4611a' } },
  };
  const DENSITY = {
    compact: { label: 'Compact', km: 'តឹង', pad: 12, gap: 9, py: 4, px: 7 },
    comfortable: { label: 'Comfortable', km: 'ធម្មតា', pad: 16, gap: 12, py: 6, px: 9 },
    spacious: { label: 'Spacious', km: 'ធូរ', pad: 22, gap: 16, py: 9, px: 12 },
  };
  const COLOR_KEYS = [
    ['bg', 'Page background', 'ផ្ទៃខាងក្រោយ'],
    ['panel', 'Panel / card', 'ផ្ទៃកាត'],
    ['field', 'Field background', 'ផ្ទៃប្រអប់'],
    ['text', 'Text', 'អក្សរ'],
    ['accent', 'Accent (buttons, links)', 'ពណ៌សំខាន់'],
  ];
  const DEFAULTS = { preset: 'Dark Pro', font: 'Kantumruy Pro', fs: 13, density: 'comfortable', radius: 8, colors: { ...presets['Dark Pro'].colors } };

  /* ---------------------------------------------------------- colour math */
  const HEX = /^#[0-9a-f]{6}$/i;
  const normHex = (v) => {
    let s = String(v || '').trim().toLowerCase();
    if (/^#?[0-9a-f]{3}$/.test(s)) s = s.replace('#', '').split('').map((c) => c + c).join('');
    if (!s.startsWith('#')) s = '#' + s;
    return HEX.test(s) ? s : null;
  };
  const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const hex = (a) => '#' + a.map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, '0')).join('');
  const mix = (a, b, t) => { const x = rgb(a); const y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); };
  const lum = (h) => {
    const c = rgb(h).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const contrast = (a, b) => { const x = lum(a); const y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

  function derive(c) {
    const light = lum(c.bg) > 0.4;
    const strong = contrast(c.text, c.bg) >= 18; // high-contrast themes get firmer lines
    return {
      light,
      '--bg': c.bg, '--panel': c.panel, '--field': c.field, '--text': c.text, '--accent': c.accent,
      '--panel2': mix(c.panel, c.text, light ? 0.05 : 0.065),
      '--line': mix(c.panel, c.text, strong ? 0.4 : light ? 0.14 : 0.14),
      '--field-line': mix(c.field, c.text, strong ? 0.55 : light ? 0.24 : 0.19),
      '--dim': mix(c.text, c.bg, strong ? 0.22 : 0.36),
      '--accent2': mix(c.accent, '#000000', light ? 0.16 : 0.2),
      '--on-accent': contrast('#111111', c.accent) >= contrast('#ffffff', c.accent) ? '#111111' : '#ffffff',
      '--ok': light ? '#15803d' : '#3ecf8e',
      '--warn': light ? '#b45309' : '#f5a524',
      '--danger': light ? '#dc2626' : '#e5484d',
    };
  }

  /* ---------------------------------------------------------- state */
  const clone = (o) => JSON.parse(JSON.stringify(o));
  function sanitize(o) {
    const src = o && typeof o === 'object' ? o : {};
    const out = clone(DEFAULTS);
    if (typeof src.preset === 'string' && src.preset) out.preset = src.preset;
    if (typeof src.font === 'string' && src.font.trim()) out.font = src.font.trim().slice(0, 80);
    const fs = Number(src.fs); if (fs >= 12 && fs <= 18) out.fs = Math.round(fs * 2) / 2;
    if (DENSITY[src.density]) out.density = src.density;
    const r = (src.radius === null || src.radius === '' || typeof src.radius === 'boolean') ? NaN : Number(src.radius);
    if (Number.isFinite(r) && r >= 0 && r <= 14) out.radius = Math.round(r);
    // colours: start from the preset's palette (if known), then the saved ones
    if (presets[out.preset]) out.colors = { ...presets[out.preset].colors };
    const sc = src.colors && typeof src.colors === 'object' ? src.colors : {};
    COLOR_KEYS.forEach(([k]) => { const h = normHex(sc[k]); if (h) out.colors[k] = h; });
    return out;
  }
  function readLocal() {
    try { const raw = localStorage.getItem(KEY); return raw ? sanitize(JSON.parse(raw)) : null; } catch { return null; }
  }
  function writeLocal(o) { try { localStorage.setItem(KEY, JSON.stringify(o)); } catch { /* private mode */ } }

  let saved = readLocal() || clone(DEFAULTS); // what is persisted
  let current = clone(saved); // what is on screen (may be an unsaved preview)

  /* ---------------------------------------------------------- fonts */
  const cssStr = (s) => "'" + String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "'";
  const faces = new Set();
  const alias = (family) => 'AS-' + family;
  const fontStack = (family) => `${cssStr(family)}, ${cssStr(alias(family))}, ${FALLBACK}`;
  function loadFont(family) {
    if (!family || faces.has(family)) return;
    faces.add(family);
    // Registered under an alias so an installed font keeps all its real weights (Regular/Bold files);
    // the alias (server file, browser picks the format) is used only when the family is not installed.
    const css = `@font-face { font-family: ${cssStr(alias(family))}; src: local(${cssStr(family)}), url('/api/fonts/file/${encodeURIComponent(family)}'); font-display: swap; }\n`;
    let st = document.getElementById('apFontFaces');
    if (!st) { st = document.createElement('style'); st.id = 'apFontFaces'; (document.head || document.documentElement).appendChild(st); }
    st.appendChild(document.createTextNode(css));
  }
  let fontCache = null;
  async function fontList() {
    if (fontCache) return fontCache;
    try {
      const r = await fetch('/api/fonts');
      const d = await r.json();
      const all = Object.entries((d && d.fonts) || {});
      const km = all.filter(([, v]) => v && v.khmer).map(([k]) => k);
      fontCache = (km.length ? km : all.map(([k]) => k)).filter((f) => !f.startsWith('.')).sort((a, b) => a.localeCompare(b));
    } catch { fontCache = []; }
    if (!fontCache.includes(DEFAULTS.font)) fontCache.unshift(DEFAULTS.font);
    return fontCache;
  }

  /* ---------------------------------------------------------- apply */
  function apply(obj) {
    const a = sanitize(obj);
    const root = document.documentElement;
    const d = derive(a.colors);
    const den = DENSITY[a.density];
    Object.entries(d).forEach(([k, v]) => { if (k.startsWith('--')) root.style.setProperty(k, v); });
    loadFont(a.font);
    root.style.setProperty('--font', fontStack(a.font));
    root.style.setProperty('--fs', a.fs + 'px');
    root.style.setProperty('--radius', a.radius + 'px');
    root.style.setProperty('--radius-sm', Math.round(a.radius * 0.75) + 'px');
    root.style.setProperty('--pad', den.pad + 'px');
    root.style.setProperty('--gap', den.gap + 'px');
    root.style.setProperty('--field-py', den.py + 'px');
    root.style.setProperty('--field-px', den.px + 'px');
    root.dataset.scheme = d.light ? 'light' : 'dark';
    root.dataset.preset = a.preset;
    current = a;
    return a;
  }

  let saveTimer = null;
  let gen = 0; // bumped on every local save, so a slower /system read cannot overwrite it
  const PENDING = KEY + '.pending'; // set while the last local save has not reached the server
  const setPending = (on) => { try { if (on) localStorage.setItem(PENDING, '1'); else localStorage.removeItem(PENDING); } catch { /* ignore */ } };
  const isPending = () => { try { return localStorage.getItem(PENDING) === '1'; } catch { return false; } };
  async function pushServer(o) {
    let ok = false;
    try {
      const r = await fetch(API + '/system/settings', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appearance: o }),
      });
      ok = r.ok;
    } catch { ok = false; }
    if (JSON.stringify(o) === JSON.stringify(saved)) setPending(!ok); // only the latest save decides
    return ok;
  }
  function persist(o, immediate) {
    gen++;
    saved = clone(o);
    writeLocal(saved);
    setPending(true);
    clearTimeout(saveTimer);
    if (immediate) return pushServer(saved);
    return new Promise((res) => { saveTimer = setTimeout(() => res(pushServer(saved)), 400); });
  }

  function get() { return clone(saved); }
  function set(patch) {
    const p = patch || {};
    const next = { ...saved, ...p, colors: { ...saved.colors, ...(p.colors || {}) } };
    if (p.preset && presets[p.preset] && !p.colors) next.colors = { ...presets[p.preset].colors };
    const a = apply(next);
    return persist(a, true);
  }
  function reset() { apply(DEFAULTS); return persist(clone(DEFAULTS), true); }

  // Apply now (we are in <head>: before first paint), then sync from the server.
  apply(saved);
  async function syncServer() {
    // the last local save never reached the server (offline / server down): push it, do not pull
    if (isPending()) { await pushServer(saved); return; }
    const myGen = gen;
    try {
      const r = await fetch(API + '/system');
      if (!r.ok) return;
      const d = await r.json();
      const srv = d && d.settings && d.settings.appearance;
      if (!srv || typeof srv !== 'object') return;
      if (myGen !== gen || isPending()) return; // a local save happened meanwhile: it is newer
      const s = sanitize(srv);
      if (JSON.stringify(s) === JSON.stringify(saved)) return;
      if (panelDirty()) return; // do not touch an open, unsaved edit (Undo must still go back to the local save)
      saved = s; writeLocal(s); apply(s);
      if (activePanel && activePanel.isConnected) renderPanel(activePanel);
    } catch { /* offline: keep local */ }
  }

  /* ---------------------------------------------------------- Settings panel */
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let activePanel = null;
  let renderToken = 0;
  let draft = null;
  const panelDirty = () => !!(draft && activePanel && activePanel.isConnected && JSON.stringify(draft) !== JSON.stringify(saved));

  function swatch(name, p) {
    const c = p.colors; const d = derive(c);
    const chrome = mix(c.bg, c.panel, 0.45);
    return `<button type="button" class="ap-preset" data-preset="${esc(name)}" aria-pressed="false" title="${esc(p.label)} · ${esc(p.km)}">
      <span class="sw" style="background:${c.bg}">
        <i class="s" style="background:${chrome};border-right:1px solid ${d['--line']}"></i>
        <i class="p" style="background:${c.panel};border:1px solid ${d['--line']}"></i>
        <i class="f" style="background:${c.field};border:1px solid ${d['--field-line']}"></i>
        <i class="a" style="background:${c.accent}"></i>
      </span>
      <span class="nm">${esc(p.label)}</span><span class="hint" style="margin-top:-6px">${esc(p.km)}</span>
    </button>`;
  }

  async function renderPanel(container) {
    if (!container) return;
    const token = ++renderToken;
    activePanel = container;
    draft = clone(current); // keeps an unsaved preview if Settings re-renders
    const fonts = [...await fontList()];
    if (token !== renderToken || !container.isConnected) return; // user moved on, or a newer render started
    draft = clone(current);
    if (draft.font && !fonts.includes(draft.font)) fonts.unshift(draft.font);
    container.innerHTML = `
      <h3>🎨 Appearance <span class="hint">· រូបរាង — theme, font, size, spacing and colours for the whole AI Studio</span></h3>
      <div class="ap-wrap">
        <div class="ap-form">
          <div class="ap-sec">
            <div class="ap-t">Theme preset <small>រចនាប័ទ្ម</small></div>
            <div class="ap-presets" role="group" aria-label="Theme preset">
              ${Object.entries(presets).map(([n, p]) => swatch(n, p)).join('')}
            </div>
          </div>
          <div class="ap-sec">
            <div class="grid2">
              <div>
                <label for="apFont">Font · ពុម្ពអក្សរ</label>
                <select id="apFont">${fonts.map((f) => `<option value="${esc(f)}">${esc(f)}</option>`).join('')}</select>
              </div>
              <div>
                <label for="apFs">Text size · ទំហំអក្សរ</label>
                <div class="ap-range"><input type="range" id="apFs" min="12" max="18" step="0.5"><output id="apFsOut" for="apFs"></output></div>
              </div>
            </div>
            <div class="ap-font-sample" id="apSample" aria-live="polite">${esc(SAMPLE)}</div>
          </div>
          <div class="ap-sec">
            <div class="grid2">
              <div>
                <label id="apDenLbl">Density (spacing &amp; padding) · គម្លាត</label>
                <div class="ap-seg" role="group" aria-labelledby="apDenLbl">
                  ${Object.entries(DENSITY).map(([k, v]) => `<button type="button" data-density="${k}" aria-pressed="false" title="${esc(v.km)} · padding ${v.pad}px">${esc(v.label)}</button>`).join('')}
                </div>
              </div>
              <div>
                <label for="apRadius">Corner radius · ជ្រុងមូល</label>
                <div class="ap-range"><input type="range" id="apRadius" min="0" max="14" step="1"><output id="apRadiusOut" for="apRadius"></output></div>
              </div>
            </div>
          </div>
          <div class="ap-sec">
            <div class="ap-t">Colours <small>ពណ៌ — custom colours switch the preset to “Custom”</small></div>
            <div class="ap-colors">
              ${COLOR_KEYS.map(([k, en, km]) => `
                <div>
                  <label for="apHex_${k}">${esc(en)} · ${esc(km)}</label>
                  <div class="ap-color">
                    <input type="color" id="apCol_${k}" data-col="${k}" aria-label="${esc(en)} colour picker">
                    <input type="text" id="apHex_${k}" data-hex="${k}" maxlength="7" spellcheck="false" autocomplete="off">
                  </div>
                </div>`).join('')}
            </div>
            <div class="hint" id="apContrast" style="margin-top:8px"></div>
          </div>
          <div class="ap-actions">
            <button type="button" class="primary" id="apSave">💾 Save appearance</button>
            <button type="button" id="apRevert">Undo changes</button>
            <button type="button" class="ghost" id="apReset" title="Back to Dark Pro, Kantumruy Pro, 13px, comfortable">↺ Reset to default</button>
            <span class="ap-dirty hidden" id="apDirty">● Unsaved changes (preview only)</span>
          </div>
        </div>
        <div class="ap-preview">
          <div class="hint" style="margin-bottom:6px">Live preview · មើលជាមុន</div>
          <div class="pv-frame" inert aria-hidden="true">
            <div class="pv-bar"><span class="dot"></span>Story → Video <span class="spacer"></span><span class="badge running">running</span></div>
            <div class="pv-body">
              <div class="card">
                <h3>Scene 1 · ឈុតទី១</h3>
                <label for="apPvTitle">Title · ចំណងជើង</label>
                <input type="text" id="apPvTitle" value="រឿងព្រេងខ្មែរ — Khmer folk tale">
                <div class="grid2">
                  <div><label for="apPvSel">Voice · សំឡេង</label><select id="apPvSel"><option>Narrator (female)</option><option>Narrator (male)</option></select></div>
                  <div><label for="apPvNum">Duration (s)</label><input type="number" id="apPvNum" value="60"></div>
                </div>
                <label for="apPvTxt">Narration · ការនិទាន</label>
                <textarea id="apPvTxt" rows="2">កាលពីព្រេងនាយ មានក្មេងប្រុសម្នាក់… Once upon a time…</textarea>
                <div class="alert ok" style="margin:10px 0 0">✅ Script saved · បានរក្សាទុក</div>
                <div class="row" style="margin-top:12px">
                  <button type="button" class="primary">Generate</button><button type="button">Preview</button>
                  <button type="button" class="small danger">Delete</button><span class="spacer"></span><a href="#settings" tabindex="-1">Link</a>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>`;
    bindPanel(container);
    syncControls(container);
  }

  function syncControls(c) {
    const q = (s) => c.querySelector(s);
    c.querySelectorAll('[data-preset]').forEach((b) => {
      const on = b.dataset.preset === draft.preset;
      b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
    });
    q('#apFont').value = draft.font;
    q('#apFs').value = draft.fs; q('#apFsOut').textContent = draft.fs + 'px';
    q('#apRadius').value = draft.radius; q('#apRadiusOut').textContent = draft.radius + 'px';
    c.querySelectorAll('[data-density]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.density === draft.density)));
    COLOR_KEYS.forEach(([k]) => {
      q('#apCol_' + k).value = draft.colors[k];
      const t = q('#apHex_' + k);
      if (document.activeElement !== t) { t.value = draft.colors[k]; t.classList.remove('bad'); }
    });
    q('#apSample').style.fontFamily = fontStack(draft.font);
    const cr = contrast(draft.colors.text, draft.colors.bg);
    const cp = contrast(draft.colors.text, draft.colors.panel);
    const cf = contrast(draft.colors.text, draft.colors.field);
    const ok = Math.min(cr, cp, cf) >= 4.5;
    q('#apContrast').innerHTML = `Text contrast: page ${cr.toFixed(1)}:1 · panel ${cp.toFixed(1)}:1 · field ${cf.toFixed(1)}:1 — ${ok
      ? '<span style="color:var(--ok-text)">✓ readable (WCAG AA)</span>'
      : '<span style="color:var(--danger-text)">⚠ low contrast — text may be hard to read · អក្សរពិបាកមើល</span>'}`;
    const clean = JSON.stringify(draft) === JSON.stringify(saved);
    q('#apDirty').classList.toggle('hidden', clean);
    q('#apRevert').disabled = clean;
  }

  function bindPanel(c) {
    const q = (s) => c.querySelector(s);
    const update = (patch) => {
      draft = { ...draft, ...patch, colors: { ...draft.colors, ...(patch.colors || {}) } };
      apply(draft); // live: the whole app previews it
      syncControls(c);
    };
    c.querySelectorAll('[data-preset]').forEach((b) => b.addEventListener('click', () => {
      const p = presets[b.dataset.preset];
      update({ preset: b.dataset.preset, colors: { ...p.colors } });
    }));
    q('#apFont').addEventListener('change', (e) => update({ font: e.target.value }));
    q('#apFs').addEventListener('input', (e) => update({ fs: Number(e.target.value) }));
    q('#apRadius').addEventListener('input', (e) => update({ radius: Number(e.target.value) }));
    c.querySelectorAll('[data-density]').forEach((b) => b.addEventListener('click', () => update({ density: b.dataset.density })));
    COLOR_KEYS.forEach(([k]) => {
      q('#apCol_' + k).addEventListener('input', (e) => update({ preset: 'Custom', colors: { [k]: e.target.value } }));
      const t = q('#apHex_' + k);
      t.addEventListener('input', () => {
        const v = t.value.trim();
        const full = /^#?[0-9a-f]{6}$/i.test(v) ? normHex(v) : null; // 3-digit shorthand waits for change/blur
        t.classList.toggle('bad', !full && !/^#?[0-9a-f]{0,6}$/i.test(v));
        if (full) { t.classList.remove('bad'); if (full !== draft.colors[k]) update({ preset: 'Custom', colors: { [k]: full } }); }
      });
      t.addEventListener('change', () => {
        const h = normHex(t.value);
        if (h && h !== draft.colors[k]) update({ preset: 'Custom', colors: { [k]: h } });
      });
      t.addEventListener('blur', () => { t.value = draft.colors[k]; t.classList.remove('bad'); });
    });
    q('#apSave').addEventListener('click', async () => {
      const btn = q('#apSave'); btn.disabled = true;
      const ok = await persist(sanitize(draft), true);
      draft = clone(saved); syncControls(c); btn.disabled = false;
      note(ok ? 'Appearance saved · បានរក្សាទុករូបរាង' : 'Saved in this browser; server not reachable', !ok);
    });
    q('#apRevert').addEventListener('click', () => { draft = clone(saved); apply(saved); syncControls(c); });
    q('#apReset').addEventListener('click', async () => {
      draft = clone(DEFAULTS); apply(draft);
      const ok = await persist(clone(DEFAULTS), true);
      syncControls(c);
      note(ok ? 'Appearance reset to default · កំណត់ឡើងវិញ' : 'Reset in this browser; server not reachable', !ok);
    });
  }

  function note(msg, err) {
    if (typeof window.toast === 'function') { window.toast(msg, err); return; }
    const box = document.getElementById('toasts'); if (!box) return;
    const el = document.createElement('div'); el.className = 'toast' + (err ? ' error' : ''); el.textContent = msg;
    box.appendChild(el); setTimeout(() => el.remove(), 4000);
  }

  // Leaving Settings with an unsaved preview: go back to the saved look.
  window.addEventListener('hashchange', () => {
    if (draft && JSON.stringify(current) !== JSON.stringify(saved) && !(activePanel && activePanel.isConnected && location.hash === '#settings')) {
      draft = null; apply(saved);
    }
  });

  document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('btnAppearance');
    if (btn) btn.addEventListener('click', () => {
      if (location.hash === '#settings') {
        const card = document.getElementById('apCard');
        if (card) card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      } else location.hash = '#settings';
    });
    syncServer();
  });

  window.Appearance = { get, set, apply, reset, presets, renderPanel, defaults: clone(DEFAULTS), density: DENSITY };
})();
