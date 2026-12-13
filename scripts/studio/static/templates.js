'use strict';
/* Template Library: browse → preview → analyse footage → match scenes → customise → QC → generate
   an ordinary, fully editable timeline (server: templates.py + /api/templates*). */

const TP = {
  lib: [], cats: {}, state: { favorites: [], recent: [], uses: {} }, placeholders: {}, looks: [], textStyles: [],
  aspects: [], transitions: [],
  view: 'home', q: '', aspect: '',
  sel: null, variation: null, opts: {}, fixed: {}, media: null,
  rec: null, recBy: {}, prof: null, analysis: null, analyzing: false,
  plan: null, planSeq: 0, planTimer: null,
};

const KIND_COLORS = {
  intro: '#4f8cff', moment: '#5aa9e6', best: '#ffb703', funny: '#ff6b6b', reaction: '#ff8fab', freeze: '#e0e0e0',
  slam: '#ef233c', action: '#f77f00', fast: '#fcbf49', slowmo: '#8ecae6', group: '#90be6d', calm: '#76c893',
  photo: '#b5838d', montage: '#f4a261', celebrate: '#f15bb5', titlecard: '#9b5de5', logo: '#00bbf9',
  product: '#00f5d4', quote: '#c9ada7', cta: '#fee440', ending: '#6c757d', card: '#9b5de5', clip: '#888',
};

const tpCur = () => TP.lib.find(t => t.id === TP.sel);
const tpFav = id => TP.state.favorites.includes(id);
const tpOpt = (v, l, sel) => `<option value="${esc(v)}" ${sel ? 'selected' : ''}>${esc(l)}</option>`;

async function tpLoad() {
  const d = await api('/api/templates');
  TP.lib = d.templates; TP.cats = d.categories; TP.state = d.state; TP.placeholders = d.placeholders;
  TP.trending = d.trending || []; TP.events = d.events || []; TP.trendUpdated = d.trend_updated || '';
  TP.trendBy = Object.fromEntries(TP.trending.map(r => [r.id, r]));
  TP.looks = d.looks; TP.textStyles = d.text_styles; TP.aspects = d.aspects; TP.transitions = d.transitions;
}

/* ---------------------------------------------------------------- dialog shell */
async function openTemplates(selectId = null) {
  try { await tpLoad(); } catch (e) { return toast(e.message, true); }
  try { TP.libMusic = (await api('/api/audiolib')).items.some(x => x.kind === 'music'); } catch { TP.libMusic = false; }
  const body = modal(`<div class="tpl">
    <aside class="tpl-side" id="tpSide"></aside>
    <main class="tpl-main">
      <div class="tpl-head">
        <input id="tpQ" type="text" placeholder="🔍 ស្វែងរក Template (ឈ្មោះ · ប្រភេទ · Tag)">
        <select id="tpAspect"><option value="">ទម្រង់ទាំងអស់</option>${TP.aspects.map(a => tpOpt(a, a)).join('')}</select>
        <button id="tpAnalyze" title="វិភាគ Media ក្នុងគម្រោង ដើម្បីណែនាំ Template ដែលសមបំផុត">🔍 វិភាគ Media</button>
        <button id="tpClose" title="បិទ">✕</button>
      </div>
      <div id="tpAnState" class="hint"></div>
      <div id="tpList" class="tpl-list"></div>
    </main>
    <section class="tpl-detail" id="tpDetail"></section>
    <input id="tpImportFile" type="file" accept=".json,application/json" class="hidden">
    <input id="tpMediaFile" type="file" multiple accept="video/*,image/*,audio/*" class="hidden">
  </div>`);
  $('.modal-card').classList.add('tpl-wide');
  const q = s => body.querySelector(s);
  q('#tpClose').onclick = closeModal;
  q('#tpQ').oninput = e => { TP.q = e.target.value.trim().toLowerCase(); tpRenderList(); };
  q('#tpAspect').onchange = e => { TP.aspect = e.target.value; tpRenderList(); };
  q('#tpAnalyze').onclick = () => tpAnalyze(true);
  q('#tpImportFile').onchange = tpImport;
  q('#tpMediaFile').onchange = e => {
    const files = [...e.target.files];
    e.target.value = '';
    uploadFiles(files, () => { TP.media = null; tpAnalyze(false); });
  };
  TP.sel = null; TP.plan = null;
  tpRenderSide();
  tpRenderList();
  tpRenderDetail();
  if (selectId && TP.lib.some(t => t.id === selectId)) tpSelect(selectId, true);
  // recommendations are cheap once analysed (cached per file), so refresh them when footage exists
  if (Object.values(S.p.media).some(m => !m.gen && (m.kind === 'video' || m.kind === 'image'))) tpAnalyze(false);
}

function tpRenderSide() {
  const side = $('#tpSide');
  if (!side) return;
  const n = f => TP.lib.filter(f).length;
  const item = (view, label, count) =>
    `<button data-view="${esc(view)}" class="${TP.view === view ? 'active' : ''}">${label}${count !== undefined ? `<small>${count}</small>` : ''}</button>`;
  side.innerHTML = `
    ${item('home', '🏠 ទំព័រដើម')}
    ${item('trending', '🔥 Trending ឥឡូវនេះ', TP.trending.length)}
    ${item('all', '🗂 ទាំងអស់', n(t => t.builtin))}
    <div class="tpl-side-h">ប្រភេទ</div>
    ${Object.entries(TP.cats).map(([k, c]) => item(`cat:${k}`, `${c.icon} ${esc(c.label)}`, n(t => t.category === k && t.builtin))).join('')}
    ${item('tag:cinematic', '🎬 Cinematic', n(t => (t.tags || []).includes('cinematic')))}
    <div class="tpl-side-h">របស់ខ្ញុំ</div>
    ${item('mine', '📁 My Templates', n(t => !t.builtin))}
    ${item('fav', '★ ចូលចិត្ត', TP.state.favorites.length)}
    <div class="tpl-side-foot">
      <button id="tpSaveTl" title="រក្សាទុកការកាត់ត (V1) របស់ Timeline បច្ចុប្បន្នជា Template">💾 Timeline → Template</button>
      <button id="tpImportBtn" title="Import Template (.json)">⬆ Import Template</button>
    </div>`;
  side.querySelectorAll('[data-view]').forEach(b => b.onclick = () => { TP.view = b.dataset.view; tpRenderSide(); tpRenderList(); });
  $('#tpSaveTl').onclick = tpSaveTimeline;
  $('#tpImportBtn').onclick = () => $('#tpImportFile').click();
}

/* ---------------------------------------------------------------- list + cards */
function tpMatches(t) {
  if (TP.aspect && t.settings.aspect !== TP.aspect) return false;
  if (!TP.q) return true;
  const hay = [t.name, t.name_en, t.description, t.collection, TP.cats[t.category]?.label, ...(t.tags || []),
    TP.cats[t.category]?.icon, t.style?.music_label].join(' ');
  return khMatch(hay, TP.q, () => tpRenderList());
}

function tpCard(t) {
  const cat = TP.cats[t.category] || { color: '#555', icon: '🎞', label: t.category };
  const s = t.summary;
  const total = s.shots.reduce((a, x) => a + x.dur, 0) || 1;
  const strip = s.shots.map(x => `<i style="flex:${x.dur / total};background:${KIND_COLORS[x.kind] || '#888'}" title="${esc(x.kind)} ${x.dur}s"></i>`).join('');
  const rec = TP.recBy[t.id];
  const portrait = ['9:16', '4:5'].includes(t.settings.aspect);
  const el = h('div', { class: `tpl-card${TP.sel === t.id ? ' sel' : ''}`, 'data-id': t.id });
  el.innerHTML = `
    <div class="tpl-thumb" style="background:linear-gradient(135deg, ${cat.color}, #15151a 92%)">
      <span class="tpl-frame ${portrait ? 'p' : ''}"></span>
      <span class="tpl-ico">${cat.icon}</span>
      ${rec ? `<span class="tpl-score" title="${esc(rec.reasons.join('\n'))}">${rec.score}%</span>` : ''}
      ${!rec && TP.trendBy?.[t.id]?.score >= 45 ? `<span class="tpl-trend" title="${esc(TP.trendBy[t.id].reasons.join('\n'))}">🔥 ${TP.trendBy[t.id].score}</span>` : ''}
      <span class="tpl-fav ${tpFav(t.id) ? 'on' : ''}" title="ចូលចិត្ត">★</span>
      <div class="tpl-strip">${strip}</div>
    </div>
    <div class="tpl-name">${esc(t.name)}</div>
    <div class="tpl-meta">${esc(t.name_en || cat.label)} · ${esc(t.settings.aspect)} · ${s.duration}s · ${s.scenes} ឈុត</div>
    <div class="tpl-btns"><button data-a="prev">▶ មើល</button><button data-a="use" class="primary">✓ ប្រើ</button></div>`;
  el.onclick = e => {
    const a = e.target.closest('[data-a]')?.dataset.a;
    if (e.target.classList.contains('tpl-fav')) return tpToggleFav(t.id);
    if (a === 'prev') return tpSamplePreview(t.id);
    tpSelect(t.id, a === 'use');
  };
  return el;
}

function tpSection(title, items, hint = '') {
  const sec = h('div', { class: 'tpl-sec' });
  sec.append(h('h4', {}, title));
  if (hint) sec.append(h('div', { class: 'hint' }, hint));
  const grid = h('div', { class: 'tpl-grid' });
  items.forEach(t => grid.append(tpCard(t)));
  sec.append(grid);
  return sec;
}

function tpRenderList() {
  const list = $('#tpList');
  if (!list) return;
  list.innerHTML = '';
  const byId = id => TP.lib.find(t => t.id === id);
  const lib = TP.lib.filter(tpMatches);
  const v = TP.view;
  const searching = TP.q || TP.aspect;
  if (v === 'home' && !searching) {
    if (TP.events.length) list.append(tpEventBar());
    const hot = TP.trending.slice(0, 8).map(r => byId(r.id)).filter(Boolean);
    if (hot.length) list.append(tpSection('🔥 Trending ឥឡូវនេះ', hot, tpTrendHint()));
    if (TP.rec) {
      const top = TP.rec.slice(0, 8).map(r => byId(r.id)).filter(Boolean);
      list.append(tpSection('✨ ណែនាំសម្រាប់ Media របស់អ្នក', top, 'ពិន្ទុគណនាពី ចលនា · សំឡេង · ទម្រង់ · រូបថត · Logo · ភ្លេង ក្នុងគម្រោង (ដាក់កណ្ដុរលើពិន្ទុ ដើម្បីមើលហេតុផល)'));
    } else {
      const sec = h('div', { class: 'tpl-sec' }, h('h4', {}, '✨ ណែនាំសម្រាប់ Media របស់អ្នក'));
      sec.append(h('div', { class: 'tpl-empty' }, TP.analyzing ? '⏳ កំពុងវិភាគ Media...' :
        'Import វីដេអូ/រូបភាពចូលគម្រោង រួចចុច "🔍 វិភាគ Media" — ប្រព័ន្ធនឹងណែនាំ Template ដែលសមនឹង Footage របស់អ្នក'));
      list.append(sec);
    }
    list.append(tpSection('⭐ Featured', TP.lib.filter(t => t.featured)));
    const recent = TP.state.recent.map(byId).filter(Boolean);
    if (recent.length) list.append(tpSection('🕘 ប្រើថ្មីៗ', recent.slice(0, 8)));
    const popular = Object.entries(TP.state.uses).sort((a, b) => b[1] - a[1]).map(([id]) => byId(id)).filter(Boolean);
    if (popular.length) list.append(tpSection('🔥 ប្រើច្រើនបំផុតលើកុំព្យូទ័រនេះ', popular.slice(0, 8)));
    for (const [k, c] of Object.entries(TP.cats)) list.append(tpSection(`${c.icon} ${c.label}`, TP.lib.filter(t => t.builtin && t.category === k)));
    return;
  }
  let items = lib, title = `🔍 លទ្ធផល (${lib.length})`;
  if (TP.q) { /* a search always covers the whole library */ }
  else if (v === 'all') { items = lib.filter(t => t.builtin); title = '🗂 Template ទាំងអស់'; }
  else if (v === 'trending') {
    if (TP.events.length) list.append(tpEventBar());
    items = TP.trending.map(r => byId(r.id)).filter(t => t && tpMatches(t));
    list.append(tpSection('🔥 Trending ឥឡូវនេះ', items, tpTrendHint()));
    return;
  } else if (v.startsWith('event:')) {
    const ev = TP.events.find(e => e.id === v.slice(6));
    if (ev) {
      list.append(tpEventBar());
      list.append(tpSection(`🗓 ${ev.name} · ${tpWhen(ev)}`, ev.templates.map(byId).filter(Boolean),
        ev.approx ? '⚠ ថ្ងៃបុណ្យតាមចន្ទគតិ (ប្រហែល) — សូមពិនិត្យប្រតិទិនខ្មែរ' : ''));
      return;
    }
  }
  else if (v.startsWith('cat:')) { const k = v.slice(4); items = lib.filter(t => t.category === k && t.builtin); title = `${TP.cats[k].icon} ${TP.cats[k].label}`; }
  else if (v.startsWith('tag:')) { const k = v.slice(4); items = lib.filter(t => (t.tags || []).includes(k)); title = '🎬 Cinematic'; }
  else if (v === 'fav') { items = TP.state.favorites.map(byId).filter(t => t && tpMatches(t)); title = '★ ចូលចិត្ត'; }
  else if (v === 'mine') {
    const mine = lib.filter(t => !t.builtin);
    if (!mine.length) {
      list.append(h('div', { class: 'tpl-empty' }, 'មិនទាន់មាន Template ផ្ទាល់ខ្លួន — កាត់តវីដេអូលើ Timeline រួចចុច "💾 Timeline → Template", ឬ Import ឯកសារ .json'));
      return;
    }
    const groups = {};
    for (const t of mine) (groups[t.collection || 'ទូទៅ'] ||= []).push(t);
    for (const [g, ts] of Object.entries(groups)) list.append(tpSection(`📁 ${g}`, ts));
    return;
  } else if (v === 'home') { items = lib; }
  if (TP.rec && v !== 'fav') items = [...items].sort((a, b) => (TP.recBy[b.id]?.score || 0) - (TP.recBy[a.id]?.score || 0));
  list.append(items.length ? tpSection(title, items) : h('div', { class: 'tpl-empty' }, 'រកមិនឃើញ Template'));
}

function tpWhen(ev) {
  return ev.active ? '🎉 ឥឡូវនេះ' : ev.in_days === 0 ? 'ថ្ងៃនេះ' : ev.in_days === 1 ? 'ថ្ងៃស្អែក' : `នៅ ${ev.in_days} ថ្ងៃទៀត`;
}
function tpTrendHint() {
  return `ទម្រង់វីដេអូពេញនិយមលើ TikTok / Reels / Shorts + ពិធីបុណ្យខាងមុខ + Template ដែលអ្នកប្រើញឹកញាប់ (ទិន្នន័យ Trend: ${TP.trendUpdated} · មិនមែនទិន្នន័យផ្ទាល់ពី TikTok ទេ)`;
}
/** Festivals / shopping days coming soon: a chip each, opens its templates. */
function tpEventBar() {
  const bar = h('div', { class: 'tpl-events' }, h('span', { class: 'tpl-events-h' }, '🗓 ខាងមុខ:'));
  for (const ev of TP.events.slice(0, 6)) {
    const d = new Date(ev.date + 'T00:00:00');
    const b = h('button', { class: `tpl-event${ev.soon || ev.active ? ' soon' : ''}${TP.view === 'event:' + ev.id ? ' active' : ''}`,
      title: `${ev.date}${ev.approx ? ' (ប្រហែល — តាមចន្ទគតិ)' : ''}` },
      `${ev.name} · ${d.getDate()}/${d.getMonth() + 1}${ev.approx ? '~' : ''} · ${tpWhen(ev)}`);
    b.onclick = () => { TP.view = 'event:' + ev.id; tpRenderSide(); tpRenderList(); };
    bar.append(b);
  }
  return bar;
}

async function tpToggleFav(id) {
  try { TP.state.favorites = (await api(`/api/templates/${encodeURIComponent(id)}/favorite`, { method: 'POST' })).favorites; }
  catch (e) { return toast(e.message, true); }
  tpRenderSide(); tpRenderList(); tpRenderDetail();
}

/* ---------------------------------------------------------------- analysis + recommendations */
function tpMediaList() {
  return Object.values(S.p.media).filter(m => !m.gen && ['video', 'image', 'audio'].includes(m.kind));
}
function tpMediaSubset() {
  const all = tpMediaList();
  const on = TP.media || new Set(all.map(m => m.id));
  const out = {};
  for (const m of all) if (on.has(m.id)) out[m.id] = m;
  return out;
}

async function tpAnalyze(explicit) {
  const st = $('#tpAnState');
  const vis = Object.values(tpMediaSubset()).filter(m => m.kind !== 'audio');
  if (!vis.length) {
    if (explicit) toast('សូម Import វីដេអូ ឬរូបភាពចូលគម្រោងជាមុនសិន', true);
    return;
  }
  if (TP.analyzing) return;
  TP.analyzing = true;
  const btn = $('#tpAnalyze');
  if (btn) btn.disabled = true;
  if (st) st.textContent = '⏳ កំពុងវិភាគ Media (ចលនា · សំឡេង · ការកាត់ឈុត · ចង្វាក់ភ្លេង)...';
  tpRenderList();
  try {
    await saveNow();
    const job = (await api(`/api/projects/${S.pid}/template-analyze`, { method: 'POST', body: { media: tpMediaSubset() } })).job;
    let res;
    for (;;) {
      await new Promise(r => setTimeout(r, 600));
      res = await api(`/api/jobs/${job}`);
      if (res.status !== 'running') break;
      if (st) st.textContent = `⏳ កំពុងវិភាគ ${res.current || ''} (${Math.round((res.progress || 0) * 100)}%)`;
    }
    if (res.status !== 'done') throw new Error(res.error || 'វិភាគបរាជ័យ');
    TP.rec = res.recommendations; TP.prof = res.profile; TP.analysis = res.analysis;
    TP.recBy = Object.fromEntries(TP.rec.map(r => [r.id, r]));
    const p = TP.prof;
    if (st) st.textContent = `✓ វិភាគរួច: ${p.n_video} វីដេអូ (${p.footage_s}s) · ${p.n_photo} រូបភាព · ចលនា ${Math.round(p.motion * 100)}% · `
      + `សំឡេងខ្លាំង ${p.loud_peaks} កន្លែង${p.logos ? ` · Logo ${p.logos}` : ''}${p.tempo ? ` · ភ្លេង ${Math.round(p.tempo)} BPM` : ''}`;
  } catch (e) {
    if (st) st.textContent = `❌ ${e.message}`;
  } finally {
    TP.analyzing = false;
    if (btn) btn.disabled = false;
  }
  tpRenderList();
  if (TP.sel) { tpRenderDetail(); tpReplan(); }
}

/* ---------------------------------------------------------------- detail + apply workflow */
function tpSelect(id, focusApply = false) {
  if (TP.sel !== id) {
    const t = TP.lib.find(x => x.id === id);
    TP.sel = id;
    TP.variation = t?.variations?.[0]?.id || null;
    TP.fixed = {};
    TP.plan = null;
    const music = tpMediaList().find(m => m.kind === 'audio' && !m.tts && (m.duration || 0) >= 8);
    // no music in the project yet: let the AI choose one from the 🎵 library for this template's mood
    TP.opts = { music: music?.id || (TP.libMusic ? '@auto' : ''), texts: {} };
  }
  $$('.tpl-card').forEach(c => c.classList.toggle('sel', c.dataset.id === id));
  tpRenderDetail();
  tpReplan();
  if (focusApply) $('#tpApplyBox')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function tpTextKeys(t) {
  const keys = new Set();
  const scan = s => String(s || '').replace(/\{\{([A-Z_]+)\}\}/g, (_, k) => { keys.add(k); return ''; });
  for (const sc of t.scenes) for (const tx of sc.texts || []) scan(tx.text);
  return [...keys];
}

function tpProjectAspect() {
  const r = S.p.width / S.p.height;
  const known = { '16:9': 16 / 9, '9:16': 9 / 16, '1:1': 1, '4:5': 0.8 };
  return Object.entries(known).find(([, v]) => Math.abs(v - r) < 0.01)?.[0] || null;
}

function tpRenderDetail() {
  const box = $('#tpDetail');
  if (!box) return;
  const t = tpCur();
  if (!t) {
    box.innerHTML = `<div class="tpl-empty">ជ្រើស Template មួយ ដើម្បីមើលព័ត៌មាន ប្ដូរ និងប្រើ<br><br>
      <b>របៀបប្រើ</b><br>① ជ្រើស Template · ② Import Media · ③ AI វិភាគ និងដាក់ Footage ទៅតាមឈុត ·
      ④ ប្ដូរអក្សរ/ភ្លេង/ស្ទីល · ⑤ ពិនិត្យគុណភាព · ⑥ បង្កើត → Timeline ដែលកែបានទាំងស្រុង → Export</div>`;
    return;
  }
  const cat = TP.cats[t.category] || { label: t.category, icon: '🎞' };
  const s = t.summary, rec = TP.recBy[t.id];
  const o = TP.opts;
  const textKeys = tpTextKeys(t);
  const media = tpMediaList();
  const on = TP.media || new Set(media.map(m => m.id));
  const audio = media.filter(m => m.kind === 'audio');
  const fonts = Object.keys(S.info.fonts || {});
  const projAspect = tpProjectAspect();
  const hasTpl = S.p.clips.some(c => c.tpl);
  const mode = TP.mode || (hasTpl ? 'tpl' : S.p.clips.length ? 'all' : 'all');
  const st = TP.plan?.style || {};
  const num = (id, label, val, min, max, step, ph = '') =>
    `<div><label>${label}</label><input id="${id}" type="number" min="${min}" max="${max}" step="${step}" value="${val ?? ''}" placeholder="${ph}"></div>`;
  box.innerHTML = `
    <div class="tpl-dh">
      <div><div class="tpl-dname">${esc(t.name)}</div><div class="hint">${cat.icon} ${esc(cat.label)}${t.name_en ? ' · ' + esc(t.name_en) : ''}${t.builtin ? '' : ' · ផ្ទាល់ខ្លួន'}</div></div>
      <button id="tdFav" class="${tpFav(t.id) ? 'favon' : ''}" title="ចូលចិត្ត">★</button>
    </div>
    <div class="tpl-desc">${esc(t.description || '')}</div>
    <div class="tpl-facts">
      <span>📐 ${esc(t.settings.aspect)}</span><span>⏱ ~${s.duration}s</span><span>🎬 ${s.scenes} ឈុត</span>
      ${s.music ? `<span>🎵 ${esc(s.music)}</span>` : ''}${s.effects ? `<span>✨ ${esc(s.effects)}</span>` : ''}
    </div>
    <div class="hint">ត្រូវការ: ${s.placeholders.map(p => `<span class="chip">${esc(TP.placeholders[p]?.label || p)}</span>`).join(' ')}</div>
    ${rec ? `<div class="tpl-why"><b>${rec.score}% ស័ក្តិសម</b>${rec.reasons.map(r => `<div>✓ ${esc(r)}</div>`).join('')}</div>` : ''}
    ${(t.variations || []).length ? `<label>Variation (ស្ទីលផ្សេង ពី Media ដដែល)</label><div class="tpl-vars">${t.variations.map(v =>
      `<button data-var="${esc(v.id)}" class="${TP.variation === v.id ? 'active' : ''}">${esc(v.name)}</button>`).join('')}</div>` : ''}
    <div class="row tpl-acts">
      <button id="tdPrev">▶ មើលគំរូ</button>
      <a class="btn" href="/api/templates/${encodeURIComponent(t.id)}/export" download>⬇ Export</a>
      <button id="tdDup">⧉ ចម្លង</button>
      ${t.builtin ? '' : '<button id="tdEdit">✎ ឈ្មោះ/Collection</button><button id="tdDel" class="danger">🗑 លុប</button>'}
    </div>
    <div id="tdEditBox" class="hidden">
      <div class="grid2"><div><label>ឈ្មោះ</label><input id="tdName" type="text" value="${esc(t.name)}"></div>
      <div><label>Collection</label><input id="tdColl" type="text" value="${esc(t.collection || '')}" placeholder="ឧ. Client A"></div></div>
      <label>ពិពណ៌នា</label><input id="tdDesc" type="text" value="${esc(t.description || '')}">
      <div class="row" style="margin-top:6px"><button id="tdSave" class="primary">រក្សាទុក</button></div>
    </div>

    <div id="tpApplyBox" class="tpl-apply">
      <h4>① Media សម្រាប់ Template</h4>
      <div class="tpl-media">${media.length ? media.map(m => `<label class="check"><input type="checkbox" data-mid="${m.id}" ${on.has(m.id) ? 'checked' : ''}>
        ${m.kind === 'video' ? '🎞' : m.kind === 'image' ? '🖼' : '🎵'} ${esc(m.name)} <small>${m.duration ? (+m.duration).toFixed(1) + 's' : ''}${tpBrief(m.id)}</small></label>`).join('')
        : '<div class="hint">គម្រោងមិនទាន់មាន Media</div>'}</div>
      <button id="tdImport">＋ Import វីដេអូ / រូប / ភ្លេង</button>

      <h4>② ប្ដូរ (Quick)</h4>
      ${textKeys.map(k => `<label>${esc(TP.placeholders[k]?.label || k)}</label><input type="text" data-text="${k}" value="${esc(o.texts?.[k] ?? t.texts?.[k] ?? '')}">`).join('')}
      <div class="grid2">
        <div><label>ភ្លេងផ្ទៃក្រោយ</label><select id="toMusic"><option value="">— គ្មាន —</option><option value="@auto" ${o.music === '@auto' ? 'selected' : ''}>🎵 AI ជ្រើសពីបណ្ណាល័យ (តាមអារម្មណ៍)</option>${audio.map(m => tpOpt(m.id, m.name, o.music === m.id)).join('')}</select></div>
        <div><label>ទម្រង់${mode !== 'all' ? ' (តាមគម្រោង)' : ''}</label><select id="toAspect" ${mode !== 'all' ? 'disabled' : ''}>
          ${TP.aspects.map(a => tpOpt(a, a, (mode !== 'all' ? projAspect : (o.aspect || t.settings.aspect)) === a)).join('')}</select></div>
      </div>
      <details id="tdAdv" ${TP.advOpen ? 'open' : ''}><summary>⚙️ Advanced (ពេលវេលា · Transition · ចលនា · ពណ៌ · Font · សំឡេង)</summary>
        <div class="grid2">
          ${num('toDur', 'រយៈពេលសរុប (s)', o.duration, 3, 600, 0.5, `${s.duration} (ដើម)`)}
          <div><label>ល្បឿនកាត់ <b id="toPaceV">${(o.pace || 1).toFixed(1)}×</b></label><input id="toPace" type="range" min="0.5" max="2" step="0.1" value="${o.pace || 1}"></div>
          <div><label>Transition</label><select id="toTrans">${tpOpt('', `តាម Template (${st.transition || '…'})`)}${TRANSITIONS.filter(x => TP.transitions.includes(x.type)).map(x => tpOpt(x.type, x.label, o.transition === x.type)).join('')}</select></div>
          ${num('toTd', 'រយៈ Transition (s)', o.trans_dur, 0.1, 2, 0.05, st.trans_dur ?? '')}
          <div><label>កម្លាំងចលនា (Zoom/Pan)</label><select id="toMotion">${tpOpt('', `តាម Template (${st.motion ?? '…'})`)}${[[0, 'គ្មាន'], [0.5, 'ស្រាល'], [1, 'ធម្មតា'], [1.5, 'ខ្លាំង'], [2, 'ខ្លាំងណាស់']].map(([v, l]) => tpOpt(v, l, o.motion === v)).join('')}</select></div>
          <div><label>ពណ៌ (Look)</label><select id="toLook">${tpOpt('', `តាម Template (${st.look || '…'})`)}${TP.looks.map(l => tpOpt(l, l, o.look === l)).join('')}</select></div>
          <div><label>ដាក់រូប</label><select id="toFit">${tpOpt('', `តាម Template (${st.fit || '…'})`)}${tpOpt('fill', 'Fill (ពេញអេក្រង់)', o.fit === 'fill')}${tpOpt('fit', 'Fit (ពេញរូប + ផ្ទៃព្រាល)', o.fit === 'fit')}</select></div>
          <div><label>ស្ទីលអក្សរ</label><select id="toTs">${tpOpt('', `តាម Template (${st.text_style || '…'})`)}${TP.textStyles.map(x => tpOpt(x, x, o.text_style === x)).join('')}</select></div>
          <div><label>Font</label><select id="toFont">${tpOpt('', 'តាមស្ទីល')}${fonts.map(f => tpOpt(f, fontLabel(f), o.font === f)).join('')}</select></div>
          ${num('toMv', 'កម្រិតភ្លេង (0–1)', o.music_volume, 0, 1.5, 0.05, st.music_volume ?? '')}
          ${num('toOa', 'សំឡេងដើម Footage (0–1)', o.orig_audio, 0, 1.5, 0.05, st.orig_audio ?? '')}
          ${num('toSv', 'កម្រិត SFX (0–1)', o.sfx_volume, 0, 1.5, 0.05, st.sfx_volume ?? '')}
        </div>
        <label class="check"><input id="toSfx" type="checkbox" ${o.sfx === false ? '' : 'checked'}> Sound effects (whoosh · pop · boom...)</label>
        <label class="check"><input id="toOv" type="checkbox" ${o.overlays === false ? '' : 'checked'}> Overlays (flash · confetti · light leak)</label>
        <label class="check"><input id="toBeat" type="checkbox" ${(o.beat_sync ?? st.beat_sync) ? 'checked' : ''}> កាត់តាមចង្វាក់ភ្លេង (Beat sync)</label>
      </details>

      <h4>③ AI ដាក់ Footage តាមឈុត <small class="hint">(ប្ដូរបាន)</small></h4>
      <div id="tdPlan" class="tpl-plan"><div class="hint">⏳ ...</div></div>
      <h4>④ ពិនិត្យគុណភាព</h4>
      <div id="tdQc" class="tpl-qc"></div>

      <h4>⑤ បង្កើត</h4>
      <div class="tpl-modes">
        ${hasTpl ? `<label class="check"><input type="radio" name="tdMode" value="tpl" ${mode === 'tpl' ? 'checked' : ''}> ជំនួស Clip ដែល Template មុនបានបង្កើត (ប្ដូរ Variation)</label>` : ''}
        <label class="check"><input type="radio" name="tdMode" value="all" ${mode === 'all' ? 'checked' : ''}> ជំនួស Timeline ទាំងមូល${S.p.clips.length ? ` <small class="hint">(${S.p.clips.length} clip · Undo បាន)</small>` : ''}</label>
        <label class="check"><input type="radio" name="tdMode" value="append" ${mode === 'append' ? 'checked' : ''} ${projAspect ? '' : 'disabled'}> បន្ថែមនៅចុង Timeline${projAspect ? '' : ' <small class="hint">(ទំហំគម្រោងមិនមែន 16:9/9:16/1:1/4:5)</small>'}</label>
      </div>
      <button id="tdGo" class="primary wide" disabled>✨ បង្កើតវីដេអូពី Template</button>
      <div class="hint">លទ្ធផលជា Clip ធម្មតាលើ Timeline — កែ កាត់ ផ្លាស់ទី ប្ដូរអក្សរ/ពណ៌/ចលនា បានទាំងអស់ (Manual) រួចចុច Export</div>
    </div>`;
  const q = sel => box.querySelector(sel);
  q('#tdFav').onclick = () => tpToggleFav(t.id);
  q('#tdPrev').onclick = () => tpSamplePreview(t.id);
  q('#tdDup').onclick = () => tpDuplicate(t.id);
  if (!t.builtin) {
    q('#tdEdit').onclick = () => q('#tdEditBox').classList.toggle('hidden');
    q('#tdDel').onclick = () => tpDelete(t);
    q('#tdSave').onclick = () => tpPatch(t.id, { name: q('#tdName').value, collection: q('#tdColl').value, description: q('#tdDesc').value });
  }
  box.querySelectorAll('[data-var]').forEach(b => b.onclick = () => {
    TP.variation = b.dataset.var;
    box.querySelectorAll('[data-var]').forEach(x => x.classList.toggle('active', x === b));
    tpReplan();
  });
  box.querySelectorAll('[data-mid]').forEach(cb => cb.onchange = () => {
    TP.media = new Set([...box.querySelectorAll('[data-mid]')].filter(x => x.checked).map(x => x.dataset.mid));
    TP.fixed = {};
    tpReplan();
  });
  q('#tdImport').onclick = () => $('#tpMediaFile').click();
  box.querySelectorAll('[data-text]').forEach(inp => inp.oninput = () => { TP.opts.texts[inp.dataset.text] = inp.value; tpReplan(); });
  q('#tdAdv').ontoggle = e => { TP.advOpen = e.target.open; };
  const bind = (id, key, conv = v => v) => {
    const el = q(id);
    el.onchange = el.oninput = () => {
      const v = el.type === 'checkbox' ? el.checked : el.value;
      if (v === '' || v === null) delete TP.opts[key]; else TP.opts[key] = conv(v);
      if (id === '#toPace') q('#toPaceV').textContent = `${(+el.value).toFixed(1)}×`;
      tpReplan();
    };
  };
  bind('#toMusic', 'music');
  bind('#toAspect', 'aspect');
  bind('#toDur', 'duration', Number);
  bind('#toPace', 'pace', Number);
  bind('#toTrans', 'transition');
  bind('#toTd', 'trans_dur', Number);
  bind('#toMotion', 'motion', Number);
  bind('#toLook', 'look');
  bind('#toFit', 'fit');
  bind('#toTs', 'text_style');
  bind('#toFont', 'font');
  bind('#toMv', 'music_volume', Number);
  bind('#toOa', 'orig_audio', Number);
  bind('#toSv', 'sfx_volume', Number);
  bind('#toSfx', 'sfx');
  bind('#toOv', 'overlays');
  bind('#toBeat', 'beat_sync');
  box.querySelectorAll('[name=tdMode]').forEach(r => r.onchange = () => { TP.mode = r.value; tpRenderDetail(); tpReplan(); });
  q('#tdGo').onclick = tpGenerate;
  if (TP.plan) tpRenderPlan();
}

function tpBrief(mid) {
  const a = TP.analysis?.[mid];
  if (!a) return '';
  const bits = [];
  if (a.motion !== null && a.motion !== undefined) bits.push(`ចលនា ${Math.round(a.motion * 100)}%`);
  if (a.tempo) bits.push(`${Math.round(a.tempo)} BPM`);
  if (a.alpha) bits.push('PNG ថ្លា');
  if (a.cuts) bits.push(`${a.cuts} cut`);
  return bits.length ? ' · ' + bits.join(' · ') : '';
}

function tpRequestOpts() {
  const o = deep(TP.opts);
  const mode = $('[name=tdMode]:checked')?.value || 'all';
  if (mode !== 'all') o.aspect = tpProjectAspect() || o.aspect;
  if (!o.music) delete o.music;
  return o;
}

function tpReplan() {
  clearTimeout(TP.planTimer);
  const go = $('#tdGo');
  if (go) go.disabled = true;
  TP.planTimer = setTimeout(tpPlan, 250);
}

async function tpPlan() {
  const t = tpCur();
  if (!t || !$('#tdPlan')) return;
  const seq = ++TP.planSeq;
  const media = tpMediaSubset();
  if (!Object.values(media).some(m => m.kind !== 'audio')) {
    TP.plan = null;
    $('#tdPlan').innerHTML = '<div class="tpl-empty">គ្មានវីដេអូ/រូបភាព — សូម Import Media (ចុច ＋ ខាងលើ) ឬចុច "▶ មើលគំរូ" ដើម្បីមើល Template ជាមួយកាតគំរូ</div>';
    $('#tdQc').innerHTML = '';
    return;
  }
  $('#tdPlan').classList.add('busy');
  try {
    await saveNow();
    const res = await api(`/api/projects/${S.pid}/template-plan`, {
      method: 'POST', body: { template: t.id, variation: TP.variation, opts: tpRequestOpts(), media, fixed: TP.fixed },
    });
    if (seq !== TP.planSeq) return;
    TP.plan = res;
    tpRenderPlan();
  } catch (e) {
    if (seq !== TP.planSeq) return;
    TP.plan = null;
    const box = $('#tdPlan');
    if (box) box.innerHTML = `<div class="tpl-empty">❌ ${esc(e.message)}</div>`;
  } finally {
    $('#tdPlan')?.classList.remove('busy');
  }
}

function tpRenderPlan() {
  const box = $('#tdPlan'), qc = $('#tdQc'), p = TP.plan;
  if (!box || !p) return;
  const media = tpMediaSubset();
  const vis = Object.values(media).filter(m => m.kind !== 'audio');
  const rows = p.shots.map((s, i) => {
    const a = p.assignments[i];
    const label = s.placeholder ? (TP.placeholders[s.placeholder]?.label || s.placeholder) : s.special === 'freeze' ? 'Freeze frame' : 'កាតអក្សរ';
    let pick = '<span class="hint">អូតូ (ពី Template)</span>';
    if (s.placeholder) {
      pick = `<select data-shot="${i}"><option value="">${a ? '' : '— រំលង (គ្មាន Media សម) —'}</option>${vis.map(m =>
        tpOpt(m.id, m.name, a?.media === m.id)).join('')}</select>`;
    }
    const why = a ? `${a.manual ? '✋ ' : ''}${esc(a.reason)}${a.manual ? '' : ` · ${Math.round(a.score * 100)}%`}${media[a.media]?.kind === 'video' ? ` · @${(+a.in).toFixed(1)}s` : ''}` : (s.placeholder ? '<span class="warn">រំលង</span>' : '');
    return `<tr><td>${i + 1}</td><td><b>${esc(label)}</b><br><small class="hint">${esc(s.purpose)} · ${s.dur.toFixed(2)}s${s.speed !== 1 ? ` · ${s.speed}×` : ''}</small></td><td>${pick}</td><td><small>${why}</small></td></tr>`;
  }).join('');
  box.innerHTML = `<table><thead><tr><th>#</th><th>ឈុត</th><th>Footage</th><th>ហេតុផល</th></tr></thead><tbody>${rows}</tbody></table>
    ${Object.keys(TP.fixed).length ? '<button id="tdReset">↺ ឲ្យ AI ជ្រើសឡើងវិញទាំងអស់</button>' : ''}`;
  box.querySelectorAll('[data-shot]').forEach(sel => sel.onchange = () => {
    const i = +sel.dataset.shot;
    if (sel.value) TP.fixed[i] = { media: sel.value }; else delete TP.fixed[i];
    tpReplan();
  });
  const reset = box.querySelector('#tdReset');
  if (reset) reset.onclick = () => { TP.fixed = {}; tpReplan(); };
  const icon = { error: '⛔', warn: '⚠️', info: 'ℹ️' };
  qc.innerHTML = p.qc.length ? p.qc.map(x => `<div class="qc-${x.level}">${icon[x.level] || '•'} ${esc(x.msg)}${x.fix ? `<br><small class="hint">→ ${esc(x.fix)}</small>` : ''}</div>`).join('')
    : '<div class="qc-ok">✓ គ្មានបញ្ហា</div>';
  const go = $('#tdGo');
  if (go) go.disabled = p.qc.some(x => x.level === 'error') || !p.assignments.some(Boolean);
}

/* ---------------------------------------------------------------- generate onto the timeline */
const TP_TRACKS = {
  V1: { kind: 'video', name: 'V1' }, V2: { kind: 'video', name: 'V2' }, T2: { kind: 'text', name: 'Titles' },
  A2: { kind: 'audio', name: 'Music', role: 'music' }, A3: { kind: 'audio', name: 'SFX', role: 'sfx' },
};
function tpEnsureTracks(clips) {
  for (const id of new Set(clips.map(c => c.track))) {
    if (S.p.tracks.some(t => t.id === id)) continue;
    const tr = { id, ...(TP_TRACKS[id] || { kind: id[0] === 'A' ? 'audio' : id[0] === 'T' ? 'text' : 'video', name: id }) };
    const kinds = S.p.tracks.map(t => t.kind);
    if (tr.kind === 'audio') S.p.tracks.splice(kinds.lastIndexOf('audio') + 1 || S.p.tracks.length, 0, tr);
    else if (tr.kind === 'text') S.p.tracks.unshift(tr);
    else S.p.tracks.splice(Math.max(0, kinds.indexOf('video')), 0, tr);  // above existing video tracks
  }
}

async function tpGenerate() {
  const t = tpCur();
  if (!t || !TP.plan) return;
  const go = $('#tdGo');
  const mode = $('[name=tdMode]:checked')?.value || 'all';
  go.disabled = true;
  go.textContent = '⏳ កំពុងបង្កើត (SFX · Overlay · Freeze frame)...';
  let res;
  try {
    await saveNow();
    const opts = tpRequestOpts(), media = tpMediaSubset();
    if (opts.music === '@auto') {
      // the 🎵 library chooses music for the template's mood (long enough for the video when possible)
      go.textContent = '🎵 AI កំពុងជ្រើសភ្លេង...';
      try {
        const pick = await api(`/api/projects/${S.pid}/audiolib`, { method: 'POST', body: { label: t.summary?.music || '', min_dur: t.summary?.duration || 0 } });
        S.p.media[pick.media.id] = pick.media;
        media[pick.media.id] = pick.media;
        opts.music = pick.media.id;
        toast(`🎵 ${pick.item.title}${pick.item.credit ? ` · Credit: ${pick.item.credit}` : ''}`, false, 7000);
      } catch (e) { delete opts.music; toast(e.message, true, 6000); }
      go.textContent = '⏳ កំពុងបង្កើត (SFX · Overlay · Freeze frame)...';
    }
    res = await api(`/api/projects/${S.pid}/template-generate`, {
      method: 'POST',
      body: { template: t.id, variation: TP.variation, opts, media, assignments: TP.plan.assignments, fps: S.p.fps },
    });
  } catch (e) {
    go.disabled = false; go.textContent = '✨ បង្កើតវីដេអូពី Template';
    return toast(e.message, true, 8000);
  }
  let resized = false;
  commit(() => {
    Object.assign(S.p.media, res.media);
    let offset = 0;
    if (mode === 'all') {
      S.p.clips = [];
      if (S.p.width !== res.width || S.p.height !== res.height) { S.p.width = res.width; S.p.height = res.height; resized = true; }
    } else if (mode === 'tpl') {
      const old = S.p.clips.filter(c => c.tpl);
      offset = old.length ? Math.min(...old.map(c => c.start)) : 0;
      S.p.clips = S.p.clips.filter(c => !c.tpl);
    } else {
      offset = duration();
    }
    tpEnsureTracks(res.clips);
    for (const c of res.clips) {
      c.start = snapFrame(c.start + offset);
      S.p.clips.push(migrateClip(c));
    }
    S.sel.clear();
  }, { media: true });
  if (resized) { $('#projRes').textContent = `${S.p.width}×${S.p.height}`; resizeStage(); }
  closeModal();
  fitTimeline();
  seek(mode === 'append' ? snapFrame(res.clips.reduce((a, c) => Math.min(a, c.start), 1e9)) : 0);
  TP.state.recent = [t.id, ...TP.state.recent.filter(x => x !== t.id)];
  toast(`✅ បានបង្កើត "${t.name}" (${res.total.toFixed(1)}s) — ចុច ▶ មើល, កែលើ Timeline, រួច Export`
    + (res.notes.length ? `\n${res.notes.join('\n')}` : ''), false, 8000);
}

/* ---------------------------------------------------------------- sample preview (no user footage) */
async function tpSamplePreview(id) {
  const t = TP.lib.find(x => x.id === id);
  if (!t) return;
  toast('⏳ កំពុងរៀបចំគំរូ...', false, 20000);
  let res;
  try {
    await saveNow();
    const same = TP.sel === id;
    res = await api(`/api/templates/${encodeURIComponent(id)}/sample-preview`, {
      method: 'POST', body: { variation: same ? TP.variation : (t.variations?.[0]?.id || null), opts: same ? { aspect: TP.opts.aspect, texts: TP.opts.texts } : {} },
    });
  } catch (e) { return toast(e.message, true, 8000); }
  const back = S.pid !== res.project ? S.pid : (sessionStorage.getItem('kvs.tplReturn') || null);
  if (back) sessionStorage.setItem('kvs.tplReturn', back);
  closeModal();
  await openProject(res.project);
  tpPreviewBar(t, back);
  seek(0);
  togglePlay();
  toast(`▶ គំរូ "${t.name}" ជាមួយកាតគំរូ (SAMPLE) ជំនួស Footage របស់អ្នក`, false, 5000);
}

function tpPreviewBar(t, back) {
  $('#tplBar')?.remove();
  const bar = h('div', { id: 'tplBar' },
    h('span', {}, `🎞 កំពុងមើលគំរូ: ${t.name}`),
    h('button', { class: 'primary', onclick: async () => { await tpLeavePreview(back); openTemplates(t.id); } }, '✓ ប្រើ Template នេះជាមួយ Footage របស់ខ្ញុំ'),
    h('button', { onclick: () => tpLeavePreview(back) }, '↩ ត្រឡប់ទៅគម្រោងរបស់ខ្ញុំ'));
  document.body.append(bar);
}

async function tpLeavePreview(back) {
  $('#tplBar')?.remove();
  sessionStorage.removeItem('kvs.tplReturn');
  pause();
  if (back) await openProject(back);
}

/* ---------------------------------------------------------------- My Templates management */
async function tpRefresh(selectId) {
  await tpLoad();
  tpRenderSide(); tpRenderList();
  if (selectId !== undefined) { TP.sel = null; if (selectId) tpSelect(selectId); else tpRenderDetail(); }
}

async function tpDuplicate(id) {
  try {
    const t = await api(`/api/templates/${encodeURIComponent(id)}/duplicate`, { method: 'POST' });
    TP.view = 'mine';
    await tpRefresh(t.id);
    toast(`✓ បានចម្លងជា "${t.name}" ក្នុង My Templates`);
  } catch (e) { toast(e.message, true); }
}

async function tpPatch(id, body) {
  try {
    await api(`/api/templates/${encodeURIComponent(id)}`, { method: 'PATCH', body });
    await tpRefresh(id);
    toast('✓ បានរក្សាទុក');
  } catch (e) { toast(e.message, true); }
}

async function tpDelete(t) {
  if (!confirm(`លុប Template "${t.name}"? (គម្រោងដែលបានបង្កើតរួច មិនប៉ះពាល់ទេ)`)) return;
  try {
    await api(`/api/templates/${encodeURIComponent(t.id)}`, { method: 'DELETE' });
    await tpRefresh(null);
    toast('✓ បានលុប');
  } catch (e) { toast(e.message, true); }
}

async function tpImport(e) {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  const fd = new FormData();
  fd.append('file', f, f.name);
  try {
    const t = await api('/api/templates/import', { method: 'POST', body: fd });
    TP.view = 'mine';
    await tpRefresh(t.id);
    toast(`✓ បាន Import "${t.name}"`);
  } catch (err) { toast(err.message, true, 8000); }
}

function tpSaveTimeline() {
  const v1 = S.p.clips.filter(c => c.track === 'V1');
  if (!v1.length) return toast('Timeline គ្មាន Clip លើ V1 — កាត់តវីដេអូជាមុនសិន', true);
  const box = $('#tpDetail');
  TP.sel = null;
  $$('.tpl-card').forEach(c => c.classList.remove('sel'));
  box.innerHTML = `<h4>💾 រក្សាទុក Timeline ជា Template</h4>
    <div class="hint">រក្សាទុក: លំដាប់ និងរយៈពេលឈុត (V1) · Transition · ចលនា (Keyframe) · ពណ៌/Effect · ល្បឿន · អក្សរ (T2) · SFX/Overlay ដែល Template បង្កើត ·
      Footage ក្លាយជា Placeholder (មិនរក្សាទុក Path ឯកសារ) — ${v1.length} ឈុត</div>
    <label>ឈ្មោះ</label><input id="svName" type="text" value="${esc(S.p.name)}">
    <div class="grid2">
      <div><label>ប្រភេទ</label><select id="svCat">${Object.entries(TP.cats).map(([k, c]) => tpOpt(k, `${c.icon} ${c.label}`, k === 'fun')).join('')}</select></div>
      <div><label>Collection</label><input id="svColl" type="text" placeholder="ឧ. Client A / Wedding"></div>
    </div>
    <label>ពិពណ៌នា</label><input id="svDesc" type="text">
    <button id="svGo" class="primary wide">💾 រក្សាទុក</button>`;
  box.querySelector('#svGo').onclick = async () => {
    try {
      await saveNow();
      const t = await api(`/api/projects/${S.pid}/template-save`, {
        method: 'POST',
        body: { project: S.p, name: $('#svName').value.trim() || S.p.name, category: $('#svCat').value, collection: $('#svColl').value, description: $('#svDesc').value },
      });
      TP.view = 'mine';
      await tpRefresh(t.id);
      toast(`✓ បានរក្សាទុក "${t.name}" — ប្រើជាមួយ Footage ថ្មីបាន`);
    } catch (e) { toast(e.message, true, 8000); }
  };
}
