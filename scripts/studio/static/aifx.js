'use strict';
/* ✨ AI Effect: the small AI chooses a look, overlay, motion, transition and title template for every scene
   (POST /api/aifx/plan), the user reviews the table, and everything is applied through the 🧩 Plugins
   functions (applyPackItem / insertMogrt / plEffectOn from plugins.js) as ONE undo step. */

const AIFX_STYLES = [['auto', '🤖 Auto (AI មើលអត្ថបទ)'], ['cinematic', '🎬 Cinematic'], ['news', '📰 ព័ត៌មាន'], ['festive', '🎉 បុណ្យ'],
  ['memory', '📜 អនុស្សាវរីយ៍'], ['promo', '🛍 Promo'], ['calm', '🍃 ស្ងប់']];
const AIFX_MOTIONS = [['zoomin', 'Zoom ចូល'], ['zoomout', 'Zoom ចេញ'], ['panleft', 'Pan ←'], ['panright', 'Pan →'], ['drift', 'Drift'],
  ['punch', 'Punch'], ['bounce', 'Bounce'], ['shake', 'Shake'], ['slam', 'Slam'], ['', '— មិនប្តូរ']];
const AIFX_STAGES = { load: 'កំពុងរៀបចំ…', llm: '🤖 AI កំពុងគិត (Qwen)…', done: 'រួចរាល់' };
const AIFX = { plan: null, items: [] };

(function aifxStyle() {
  const st = document.createElement('style');
  st.textContent = `
.modal-card.aifx-wide { width: min(1180px, 96vw); }
.aifx-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
.aifx-table th { text-align: left; color: var(--dim); font-weight: 600; padding: 4px; border-bottom: 1px solid var(--line); position: sticky; top: 0; background: var(--panel); }
.aifx-table td { padding: 4px; border-bottom: 1px solid var(--line); vertical-align: middle; }
.aifx-table select { width: 100%; min-width: 90px; font-size: 12px; }
.aifx-table .aifx-txt { max-width: 230px; color: var(--dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.aifx-table .aifx-why { cursor: help; color: var(--accent); }
.aifx-scroll { max-height: 52vh; overflow: auto; }
.aifx-top { display: flex; gap: 10px; align-items: end; flex-wrap: wrap; }
.aifx-top > div { min-width: 200px; }`;
  document.head.appendChild(st);
})();

/** Every installed pack item, flattened for the server: {ref, kind, name, tags, effect}. */
async function aifxItems() {
  if (typeof packsLoad !== 'function') return null;
  try {
    const { packs } = await packsLoad();
    return (packs || []).flatMap(p => (p.items || []).filter(it => ['effect', 'lut', 'overlay', 'mogrt'].includes(it.kind))
      .map(it => ({ ref: `${p.id}/${it.id}`, kind: it.kind, name: it.name || it.id, tags: it.tags || [], effect: it.effect || {} })));
  } catch { return null; }
}

/** Ask the server for a plan; onProg(job) while it runs. */
async function aifxPlan(pid, style, onProg, isAlive = () => true) {
  const items = await aifxItems();
  AIFX.items = items || [];
  const body = { pid, style };
  if (items) body.items = items;
  const job = (await api('/api/aifx/plan', { method: 'POST', body })).job;
  for (;;) {
    await new Promise(r => setTimeout(r, 700));
    if (!isAlive()) { api(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {}); throw new Error('cancelled'); }
    let st;
    try { st = await api(`/api/jobs/${job}`); } catch { continue; }
    if (!st) continue;
    if (st.status === 'running') { onProg?.(st); continue; }
    if (st.status === 'done') return st.result;
    throw new Error(st.error || st.status);
  }
}

/** Apply a plan (rows: {start, end, clips, title_text, text, look, overlay, motion, transition, title}) as one undo step. */
async function aifxApply(rows) {
  if (typeof applyPackItem !== 'function') throw new Error('🧩 Plugins មិនទាន់មាន (plugins.js)');
  const snap = JSON.stringify(S.p), n0 = S.undo.length, errs = [];
  const done = { look: 0, overlay: 0, motion: 0, transition: 0, title: 0 };
  const sceneClips = r => (r.clips || []).map(clipById).filter(c => c && isVisual(c));
  const transBefore = {};
  rows.forEach(r => sceneClips(r).forEach(c => { transBefore[c.id] = deep(c.trans || { type: 'none', dur: 0.5 }); }));
  try {
    // 1. looks: one call per look for all its clips
    const byLook = {};
    rows.forEach(r => { if (r.look) (byLook[r.look] ||= []).push(...sceneClips(r)); });
    for (const [ref, clips] of Object.entries(byLook)) {
      try { await applyPackItem(ref, clips); done.look += clips.length; } catch (e) { errs.push(`${ref}: ${e.message}`); }
    }
    // 2. motion + transition (the scene's first clip gets the transition into the scene)
    const W = S.p.width, H = S.p.height;
    commit(() => {
      rows.forEach((r, i) => {
        const clips = sceneClips(r);
        clips.forEach((c, j) => {
          if (r.motion) {
            if (typeof plEffectOn === 'function') plEffectOn(c, { motion: r.motion }, null, i + j + 1);
            else if (typeof motionKf === 'function') { const m = motionKf(r.motion, c.dur, W, H, 1, i + j + 1); c.kf = { ...(c.kf || {}), ...m.kf }; Object.assign(c, m.props); }
            done.motion++;
          }
          c.trans = j === 0 && r.transition ? { type: r.transition, dur: transBefore[c.id]?.dur || 0.5 } : transBefore[c.id] || c.trans;
        });
        if (r.transition && r.transition !== 'none' && clips.length) done.transition++;
      });
    });
    // 3. overlays over the scene
    for (const r of rows) {
      if (!r.overlay) continue;
      try { await applyPackItem(r.overlay, [], { start: r.start, end: r.end }); done.overlay++; } catch (e) { errs.push(`${r.overlay}: ${e.message}`); }
    }
    // 4. title templates: replace the plain title of that scene
    for (const [i, r] of rows.entries()) {
      if (!r.title) continue;
      try {
        const it = packItem(r.title)?.item;
        const txt = (r.title_text || r.text || S.p.name || '').slice(0, 60);
        const keys = (it?.fields || []).map(f => f.key);
        // the scene title goes into the "title"-like field (else the first one); a chapter number into "num"
        const tkey = keys.find(k => /title|heading|line1|name|text/i.test(k)) || keys.find(k => !/^(num|no|number)$/i.test(k)) || 'title';
        const values = { [tkey]: txt };
        const nkey = keys.find(k => /^(num|no|number)$/i.test(k));
        if (nkey) values[nkey] = String(rows.slice(0, i + 1).filter(x => x.title).length).replace(/\d/g, d => '០១២៣៤៥៦៧៨៩'[d]);
        const old = S.p.clips.filter(c => c.type === 'text' && !trackById(c.track)?.subtitle && (!r.title_text || c.text === r.title_text)
          && c.start < r.end - EPS && c.start + c.dur > r.start + EPS);
        if (old.length) commit(() => { S.p.clips = S.p.clips.filter(c => !old.includes(c)); });
        await insertMogrt(r.title, values, r.start);
        done.title++;
      } catch (e) { errs.push(`${r.title}: ${e.message}`); }
    }
  } finally {
    // everything above as ONE undo step
    S.undo.length = Math.min(S.undo.length, n0);
    if (JSON.stringify(S.p) !== snap) pushUndo(snap);
    S.sel = new Set();
    changed({ media: true });
  }
  return { done, errs };
}

function aifxSummary(d) {
  return [d.look && `🎨 Look ${d.look}`, d.motion && `🎥 Motion ${d.motion}`, d.transition && `🔀 Transition ${d.transition}`,
    d.overlay && `🌟 Overlay ${d.overlay}`, d.title && `🔠 Title ${d.title}`].filter(Boolean).join(' · ');
}

/* ---------------------------------------------------------------- dialog */
function aifxOptions(kind, cur) {
  // looks = LUTs + effects that change colour (motion-only presets are in the Motion column)
  const isLook = it => it.kind === 'lut' || (it.kind === 'effect' && (it.effect?.fx || it.effect?.lut));
  const its = AIFX.items.filter(it => kind === 'look' ? isLook(it) : it.kind === kind);
  const o = (v, l) => `<option value="${esc(v)}"${v === (cur || '') ? ' selected' : ''}>${esc(l)}</option>`;
  const known = its.some(it => it.ref === cur);
  return o('', '— គ្មាន') + (cur && !known ? o(cur, cur) : '')
    + its.map(it => o(it.ref, `${it.kind === 'lut' ? '🎨 ' : '✨ '}${it.name}${it.effect?.overlay ? ' + 🌟' : ''}`)).join('');
}

function aifxRender(body) {
  const rows = AIFX.plan.scenes;
  const sel = (i, k, html) => `<select data-r="${i}" data-k="${k}">${html}</select>`;
  const mo = cur => AIFX_MOTIONS.map(([v, l]) => `<option value="${v}"${v === (cur || '') ? ' selected' : ''}>${l}</option>`).join('');
  const tr = cur => TRANSITIONS.map(t => `<option value="${t.type}"${t.type === (cur || 'none') ? ' selected' : ''}>${esc(t.label)}</option>`).join('');
  body.querySelector('#afxReview').innerHTML = `
    <div class="aifx-top">
      <div><label>🎨 Look ទាំងវីដេអូ</label><select id="afxLookAll">${aifxOptions('look', rows[0]?.look)}</select></div>
      <div class="hint" style="flex:1">${rows.length} Scene · ដាក់ម៉ៅស៍លើ ℹ ដើម្បីមើលហេតុផល AI · កែបានគ្រប់ប្រអប់${AIFX.plan.llm_error ? ' · ⚠ AI មិនដំណើរការ — ប្រើច្បាប់ស្វ័យប្រវត្តិ' : ''}</div>
    </div>
    <div class="aifx-scroll"><table class="aifx-table">
      <tr><th>#</th><th>ពេល</th><th>អត្ថបទ</th><th>Look</th><th>Overlay</th><th>Motion</th><th>Transition</th><th>Title</th><th></th></tr>
      ${rows.map((r, i) => `<tr data-row="${i}" title="${esc(r.reason || '')}">
        <td>${i + 1}</td><td>${tc(r.start)}</td>
        <td class="aifx-txt">${esc(r.title_text ? `${r.title_text} — ${r.text}` : r.text || '—')}</td>
        <td>${sel(i, 'look', aifxOptions('look', r.look))}</td>
        <td>${sel(i, 'overlay', aifxOptions('overlay', r.overlay))}</td>
        <td>${sel(i, 'motion', mo(r.motion))}</td>
        <td>${sel(i, 'transition', tr(r.transition))}</td>
        <td>${sel(i, 'title', aifxOptions('mogrt', r.title))}</td>
        <td class="aifx-why" title="${esc(r.reason || '')}">ℹ</td></tr>`).join('')}
    </table></div>`;
  body.querySelectorAll('select[data-r]').forEach(s => {
    s.onchange = () => { rows[+s.dataset.r][s.dataset.k] = s.value || null; };
  });
  body.querySelector('#afxLookAll').onchange = e => {
    rows.forEach(r => { r.look = e.target.value || null; });
    body.querySelectorAll('select[data-k="look"]').forEach(s => { s.innerHTML = aifxOptions('look', e.target.value); });
  };
  body.querySelector('#afxApply').disabled = !rows.length;
}

async function openAiFx() {
  if (!S.pid) return toast('សូមបើកគម្រោងជាមុន', true);
  const body = modal(`<h3>✨ AI Effect</h3>
    <div class="hint">AI មើល Caption / ចំណងជើងនៃ Scene នីមួយៗ ហើយជ្រើស Look · Overlay · Motion · Transition · Title ពី 🧩 Plugins</div>
    <div class="aifx-top" style="margin-top:8px">
      <div><label>រចនាប័ទ្ម</label><select id="afxStyle">${AIFX_STYLES.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></div>
      <button id="afxThink" class="primary">✨ AI គិត</button>
    </div>
    <div id="afxProg" class="hidden"><div class="progress"><div></div></div><div class="hint" id="afxStage"></div></div>
    <div id="afxReview"></div>
    <div class="modal-actions"><button id="afxClose">បិទ</button><button id="afxApply" class="primary" disabled>✓ ដាក់ទាំងអស់</button></div>`);
  $('.modal-card').classList.add('aifx-wide');
  const alive = () => body.isConnected && !$('#modal').classList.contains('hidden') && !!body.querySelector('#afxThink');
  body.querySelector('#afxClose').onclick = closeModal;
  body.querySelector('#afxThink').onclick = async () => {
    const btn = body.querySelector('#afxThink');
    btn.disabled = true;
    body.querySelector('#afxApply').disabled = true;
    body.querySelector('#afxReview').innerHTML = '';
    const pr = body.querySelector('#afxProg');
    pr.classList.remove('hidden');
    const started = performance.now();
    const show = st => {
      pr.querySelector('.progress > div').style.width = `${Math.round((st.progress || 0) * 100)}%`;
      body.querySelector('#afxStage').textContent = progressLine(st, (performance.now() - started) / 1000, AIFX_STAGES[st.stage] || st.stage);
    };
    show({ stage: 'load' });
    try {
      await saveNow();
      AIFX.plan = await aifxPlan(S.pid, body.querySelector('#afxStyle').value, show, alive);
      if (!AIFX.plan.scenes.length) throw new Error('រកមិនឃើញ Clip វីដេអូ/រូបភាព លើ Timeline');
      show({ progress: 1, stage: 'done' });
      aifxRender(body);
    } catch (e) {
      if (alive()) toast(e.message, true);
    } finally {
      if (alive()) { btn.disabled = false; pr.classList.add('hidden'); }
    }
  };
  body.querySelector('#afxApply').onclick = async () => {
    if (!AIFX.plan?.scenes?.length) return;
    body.querySelector('#afxApply').disabled = true;
    try {
      const { done, errs } = await aifxApply(AIFX.plan.scenes);
      closeModal();
      toast(`✨ AI បានដាក់ ${aifxSummary(done) || 'Effect'} — Ctrl+Z ១ដង ដើម្បីដកចេញ${errs.length ? ` · ⚠ ${errs.length} បរាជ័យ: ${errs[0]}` : ''}`, !!errs.length, 9000);
    } catch (e) {
      toast(e.message, true);
      body.querySelector('#afxApply').disabled = false;
    }
  };
}

/** Text → video: plan + apply automatically (no review) once the new project is open. */
async function aifxAuto(pid) {
  if (typeof applyPackItem !== 'function' || S.pid !== pid) return;
  const prev = $('#toast').classList.contains('hidden') ? '' : $('#toast').textContent;
  const prevErr = $('#toast').classList.contains('error');
  const started = performance.now();
  try {
    const plan = await aifxPlan(pid, 'auto', st => {
      toast(progressLine(st, (performance.now() - started) / 1000, `✨ AI Effect · ${AIFX_STAGES[st.stage] || st.stage || ''}`), false, 1800);
    }, () => S.pid === pid);
    if (S.pid !== pid || !plan.scenes.length) return;
    const { done, errs } = await aifxApply(plan.scenes);
    toast(`✨ AI បានដាក់ ${aifxSummary(done) || 'Effect'} (Ctrl+Z ដើម្បីដកចេញ)${prev ? ` · ${prev}` : ''}${errs.length ? ` · ⚠ ${errs[0]}` : ''}`,
      prevErr || !!errs.length, prev ? 15000 : 9000);
  } catch (e) {
    if (e.message !== 'cancelled') toast(`✨ AI Effect: ${e.message}`, true);
  }
}
window.openAiFx = openAiFx;
window.aifxAuto = aifxAuto;
