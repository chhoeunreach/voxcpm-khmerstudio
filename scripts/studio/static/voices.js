'use strict';
/* Voice library: named speakers (female/male, age, timbre), voice styles by purpose,
   one-or-many selection (every voice × style combination for comparing), and multi-speaker
   dialogue ("Name: words" lines). Server: /api/voices*, /api/projects/{pid}/tts-batch. */

const TV = { voices: [], gender: 'all', many: false, selV: [], selS: [], cast: {}, vq: '', sq: '', vPop: false, sPop: false };
const AGE_KM = { child: 'ក្មេង', young: 'វ័យក្មេង', adult: 'វ័យកណ្ដាល', senior: 'ចាស់' };
const G_ICON = { female: '👩', male: '👨' };
const voiceById = id => TV.voices.find(v => v.id === id);
const SPEAKER_RE = /^\s*([^:៖\n]{1,30}?)\s*[:៖]\s*(.+)$/;

async function loadVoices() {
  try { TV.voices = (await api('/api/voices')).voices; } catch { TV.voices = []; }
  TV.selV = TV.selV.filter(voiceById);
  renderVoiceChips();
  renderCast();
}

/** Selected styles drive the hidden #ttsPreset (its change handler fills style/CFG/steps/pause). */
function syncPresetSelect() {
  const ps = $('#ttsPreset');
  const first = TV.selS[0] ?? '';
  if (ps.value !== first) { ps.value = first; ps.onchange?.(); }
}

function pick(list, id) {
  if (TV.many) return list.includes(id) ? list.filter(x => x !== id) : [...list, id];
  return list.length === 1 && list[0] === id ? [] : [id];
}

function renderVoiceChips() {
  const box = $('#ttsVoices');
  if (!box) return;
  box.innerHTML = '';
  const q = (TV.vq || '').trim().toLowerCase();
  let vs = TV.voices.filter(v => TV.gender === 'all' || v.gender === TV.gender);
  if (TV.vPop) vs = vs.filter(v => v.popular || v.locked);
  if (q) vs = vs.filter(v => [v.name, v.note, v.desc, v.age, v.gender, v.id].join(' ').toLowerCase().includes(q));
  vs.sort((a, b) => (Number(!!b.popular) - Number(!!a.popular)) || (Number(!!b.locked) - Number(!!a.locked)) || a.name.localeCompare(b.name));
  for (const v of vs) {
    const on = TV.selV.includes(v.id);
    const chip = h('button', {
      class: `vchip${on ? ' on' : ''}`,
      title: `${v.note || ''}\n${v.desc || ''}${v.locked ? '\n🔒 សំឡេងត្រូវបាន Lock — ដូចគ្នាគ្រប់ពេល' : '\n(មិនទាន់ Lock — សំឡេងអាចប្រែប្រួលបន្តិចរាល់ពេល)'}`,
      onclick: () => { TV.selV = pick(TV.selV, v.id); renderVoiceChips(); renderCast(); updateCombo(); },
    }, `${v.popular ? '⭐ ' : ''}${G_ICON[v.gender] || '🗣'} ${v.name}`, h('small', {}, ` ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}`));
    if (v.locked) {
      const play = h('span', { class: 'vplay', title: 'ស្ដាប់សំឡេងគំរូ' }, '▶');
      play.onclick = e => { e.stopPropagation(); playVoiceSample(v); };
      chip.append(play);
    }
    box.append(chip);
  }
  if (!vs.length) box.append(h('span', { class: 'hint' }, q || TV.vPop ? 'រកមិនឃើញអ្នកអានដែលត្រូវនឹងការស្វែងរក' : 'គ្មានអ្នកអាន — ចុច ⚙ គ្រប់គ្រងអ្នកអាន ដើម្បីបន្ថែម'));
  updateCombo();
}

function renderStyleChips() {
  const box = $('#ttsStyles');
  if (!box) return;
  box.innerHTML = '';
  const q = (TV.sq || '').trim().toLowerCase();
  let entries = Object.entries(S.info.presets || {});
  if (TV.sPop) entries = entries.filter(([, p]) => p.popular);
  if (q) entries = entries.filter(([k, p]) => [p.label, p.style, k].join(' ').toLowerCase().includes(q));
  entries.sort((a, b) => (Number(!!b[1].popular) - Number(!!a[1].popular)) || String(a[1].label || a[0]).localeCompare(String(b[1].label || b[0])));
  for (const [k, p] of entries) {
    const chip = h('button', { class: `vchip${TV.selS.includes(k) ? ' on' : ''}`, title: p.style || '' }, `${p.popular ? '⭐ ' : ''}${p.label || k}`);
    chip.onclick = () => { TV.selS = pick(TV.selS, k); renderStyleChips(); syncPresetSelect(); updateCombo(); };
    box.append(chip);
  }
  if (!entries.length) box.append(h('span', { class: 'hint' }, 'រកមិនឃើញប្រភេទសំឡេងដែលត្រូវនឹងការស្វែងរក'));
  updateCombo();
}

let _sampleAudio = null;
function playVoiceSample(v) {
  _sampleAudio?.pause();
  _sampleAudio = new Audio(`/api/voices/${encodeURIComponent(v.id)}/sample?v=${v.sample_v}`);
  _sampleAudio.play().catch(e => toast(e.message, true));
}

function ttsCombos() {
  const vs = TV.selV.length ? TV.selV : [null];
  const ss = TV.selS.length ? TV.selS : [$('#ttsPreset').value || ''];
  return vs.flatMap(v => ss.map(s => [v, s]));
}
const ttsIsBatch = () => $('#ttsDialogue').checked || ttsCombos().length > 1;

function updateCombo() {
  const el = $('#ttsCombo');
  if (!el) return;
  const n = ttsCombos().length;
  const vn = TV.selV.map(id => voiceById(id)?.name).filter(Boolean).join(', ') || 'សំឡេងតាម Style';
  const sn = TV.selS.map(k => S.info.presets?.[k]?.label || k).join(', ') || '(Style ផ្ទាល់ខ្លួន)';
  el.textContent = $('#ttsDialogue')?.checked
    ? '🎭 រឿងច្រើនតួ: បន្ទាត់នីមួយៗអានដោយអ្នកអានរបស់តួនោះ → ឯកសារសំឡេងមួយ'
    : n > 1 ? `✋ នឹងបង្កើត ${n} ឯកសារ (${vn} × ${sn}) ដើម្បីប្រៀបធៀប${n > 16 ? ' — អតិបរមា 16' : ''}`
      : `☝ ${vn} · ${sn}`;
  const btn = $('#btnTTS');
  if (btn && !btn.disabled) btn.textContent = $('#ttsDialogue')?.checked ? '🎭 បង្កើតរឿងច្រើនតួ' : n > 1 ? `🎙 បង្កើត ${Math.min(n, 16)} សំឡេង` : '🎙 បង្កើតសំឡេង';
}

/* ---------------------------------------------------------------- dialogue cast */
function dialogueSpeakers(text) {
  const names = [];
  for (const line of text.split(/\r?\n/)) {
    const m = SPEAKER_RE.exec(line);
    if (m && !/(https?|\d)$/.test(m[1]) && !names.includes(m[1].trim())) names.push(m[1].trim());
  }
  return names;
}

function renderCast() {
  const box = $('#ttsCast');
  if (!box) return;
  const on = $('#ttsDialogue').checked;
  box.classList.toggle('hidden', !on);
  if (!on) return;
  const names = dialogueSpeakers($('#ttsText').value);
  if (!names.length) {
    box.innerHTML = '<div class="hint">សរសេរជាបន្ទាត់ៗ៖<br>យាយ: ចៅៗ មកនេះមក។<br>ចៅ៖ បាទយាយ!<br>→ ជ្រើសអ្នកអានសម្រាប់តួនីមួយៗនៅទីនេះ</div>';
    return;
  }
  // default casting: a speaker with the same name, else the selected voices in turn, else alternate female/male
  const pool = TV.selV.length ? TV.selV : TV.voices.map(v => v.id);
  names.forEach((n, i) => {
    if (TV.cast[n] && voiceById(TV.cast[n])) return;
    const same = TV.voices.find(v => v.name === n);
    TV.cast[n] = same?.id || pool[i % Math.max(1, pool.length)] || '';
  });
  box.innerHTML = '<div class="hint">តួ → អ្នកអាន</div>' + names.map(n => `<div class="prop two"><span>${esc(n)}</span><select data-cast="${esc(n)}">
    ${TV.voices.map(v => `<option value="${v.id}" ${TV.cast[n] === v.id ? 'selected' : ''}>${G_ICON[v.gender] || ''} ${esc(v.name)} · ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}</option>`).join('')}
    </select></div>`).join('');
  box.querySelectorAll('[data-cast]').forEach(s => s.onchange = () => { TV.cast[s.dataset.cast] = s.value; });
}

/* ---------------------------------------------------------------- generation (many voices / dialogue) */
async function runTTSBatch(text) {
  const btn = $('#btnTTS'), state = $('#ttsState');
  const dialogue = $('#ttsDialogue').checked;
  const combos = ttsCombos();
  btn.disabled = true;
  const t0 = performance.now();
  let job;
  try {
    await saveNow();
    if (window.VoiceProg) VoiceProg.start('កំពុងបង្កើតសំឡេង...', { pct: 1 });
    job = (await api(`/api/projects/${S.pid}/tts-batch`, {
      method: 'POST',
      body: { ...ttsParams(), text, voices: [...new Set(combos.map(c => c[0]))], presets: [...new Set(combos.map(c => c[1]))], dialogue, cast: TV.cast },
    })).job;
  } catch (e) {
    btn.disabled = false; updateCombo();
    if (window.VoiceProg) VoiceProg.error(`បរាជ័យ: ${e.message}`);
    return toast(`TTS បរាជ័យ: ${e.message}`, true, 8000);
  }
  const stop = h('button', { class: 'danger', onclick: () => api(`/api/jobs/${job}/cancel`, { method: 'POST' }) }, '⏹ ឈប់');
  state.textContent = '';
  state.after(stop);
  let st;
  for (;;) {
    await new Promise(r => setTimeout(r, 700));
    try { st = await api(`/api/jobs/${job}`); } catch { continue; }
    const secs = Math.round((performance.now() - t0) / 1000);
    const doneN = st.done || 0;
    const totalN = st.total || combos.length || 1;
    // the server fills each voice's share sentence by sentence; finished voices are the floor
    const pct = Math.max(jobPct(st), Math.round((doneN / Math.max(1, totalN)) * 100));
    const left = jobLeft({ progress: pct / 100 }, secs);
    btn.textContent = `⏳ ${pct}% · ${doneN}/${totalN} · ${secs}s${left ? ` · ${left}` : ''}`;
    state.textContent = `${st.current || ''}${secs < 200 && !(st.done) ? ' (លើកដំបូងត្រូវផ្ទុក Model ១–៣ នាទី)' : ''}`;
    if (window.VoiceProg) VoiceProg.update(st.current || `កំពុងបង្កើតសំឡេង ${doneN}/${totalN}`, pct, `${doneN}/${totalN} · ${secs}s`);
    if (st.status !== 'running') break;
  }
  stop.remove();
  btn.disabled = false;
  updateCombo();
  const results = st.results || [];
  if (st.status === 'error') { if (window.VoiceProg) VoiceProg.error(`បរាជ័យ: ${st.error}`); toast(`TTS បរាជ័យ: ${st.error}`, true, 8000); }
  if (!results.length) {
    state.textContent = st.status === 'cancelled' ? 'បានឈប់' : '';
    if (window.VoiceProg) { if (st.status === 'cancelled') VoiceProg.error('បានឈប់'); else if (st.status !== 'error') VoiceProg.error('មិនមានលទ្ធផល'); }
    return;
  }
  const place = $('#ttsPlace').checked && voiceTrack();
  let at = snapFrame(S.t);
  commit(() => {
    for (const r of results) {
      S.p.media[r.media.id] = r.media;
      if (!place) continue;
      const c = newMediaClip(r.media, voiceTrack().id, at);
      addClipAt(c);
      if ($('#ttsSubs').checked) addSubtitles(r.segments, at, { voice: c.id, capAnim: $('#ttsCapAnim').value });
      at = snapFrame(at + r.media.duration + 0.5);
    }
  }, { media: true });
  state.textContent = `✅ ${results.length} ឯកសារ${st.status === 'cancelled' ? ' (បានឈប់មុនចប់)' : ''}${place ? ' · ដាក់តគ្នាលើ Timeline' : ' · នៅក្នុង Media'}`;
  if (window.VoiceProg) VoiceProg.done(`រួចរាល់ ${results.length} ឯកសារ${st.status === 'cancelled' ? ' (បានឈប់មុនចប់)' : ''}`);
  renderBatchResults(results);
}

function renderBatchResults(results) {
  const box = $('#ttsResults');
  box.innerHTML = '';
  $('#ttsResult').classList.add('hidden');
  for (const r of results) {
    const url = fileUrl(r.media.file);
    const label = r.dialogue ? '🎭 រឿងច្រើនតួ' : (r.label || r.media.name);
    const add = h('button', { title: 'ដាក់លើ Timeline ត្រង់ Playhead' }, '➕');
    add.onclick = () => {
      const tr = voiceTrack();
      if (!tr) return toast('គ្មាន Track សំឡេង', true);
      const start = snapFrame(S.t);
      commit(() => {
        const c = newMediaClip(S.p.media[r.media.id] || r.media, tr.id, start);
        addClipAt(c);
        if ($('#ttsSubs').checked) addSubtitles(r.segments, start, { voice: c.id, capAnim: $('#ttsCapAnim').value });
      });
    };
    box.append(h('div', { class: 'vres' },
      h('div', { class: 'vres-h' }, h('b', {}, label), h('small', { class: 'hint' }, ` ${r.media.duration.toFixed(1)}s`)),
      h('audio', { controls: true, src: url, preload: 'none' }),
      h('div', { class: 'row' }, h('a', { class: 'btn', href: url, download: `${label}.wav` }, '⬇ WAV'), add)));
  }
}

/* ---------------------------------------------------------------- manager: add / lock / own voice */
const DESC_BASE = {
  female: { child: 'A young girl about ten years old', young: 'A young Cambodian woman in her twenties', adult: 'A mature Cambodian woman in her forties', senior: 'An elderly Cambodian woman' },
  male: { child: 'A young boy about ten years old', young: 'A young Cambodian man in his twenties', adult: 'A middle-aged Cambodian man', senior: 'An elderly Cambodian man' },
};
const TIMBRES = [
  ['warm', 'កក់ក្ដៅ (warm)'], ['bright clear', 'ភ្លឺ ច្បាស់ (bright)'], ['deep resonant', 'ជ្រៅ (deep)'], ['soft gentle', 'ទន់ (soft)'],
  ['slightly husky', 'ស្អកបន្តិច (husky)'], ['energetic lively', 'មានថាមពល (energetic)'], ['calm steady', 'ស្ងប់ (calm)'], ['high-pitched sweet', 'សំឡេងខ្ពស់ (high)'],
];

async function openVoiceManager() {
  await loadVoices();
  const body = modal('<div id="vmBody"></div>');
  $('.modal-card').classList.add('vm-wide');
  renderVoiceManager(body.querySelector('#vmBody'));
}

function renderVoiceManager(box, editId = null) {
  const ed = editId ? voiceById(editId) : null;
  const row = v => `<tr data-id="${v.id}">
    <td>${G_ICON[v.gender] || ''} <b>${esc(v.name)}</b><br><small class="hint">${AGE_KM[v.age] || ''}${v.note ? ' · ' + esc(v.note) : ''}</small></td>
    <td><small>${v.cloned ? '🎤 សំឡេងពិត (Clone)' : v.locked ? '🔒 Lock រួច' : '📝 តាមការពិពណ៌នា'}</small></td>
    <td class="vm-acts">
      ${v.locked ? '<button data-a="play" title="ស្ដាប់">▶</button>' : ''}
      ${v.cloned ? '' : `<button data-a="lock" title="បង្កើតសំឡេងពីការពិពណ៌នា ហើយរក្សាទុកជាសំឡេងថេរ (ចុចម្ដងទៀត = សាកសំឡេងថ្មី)">${v.locked ? '🎲 សាកថ្មី' : '🔒 Lock'}</button>`}
      ${v.locked ? '<button data-a="unlock" title="លុបសំឡេងថេរ">🔓</button>' : ''}
      <button data-a="dup" title="ចម្លងជាអ្នកអានថ្មី (កែបាន)">⧉</button>
      ${v.builtin ? '' : '<button data-a="edit" title="កែ">✎</button><label class="btn" title="ប្រើសំឡេងពិត (wav/mp3 ៥–១៥s)">🎤<input data-a="upload" type="file" accept="audio/*" hidden></label><button data-a="del" class="danger" title="លុប">🗑</button>'}
    </td></tr>`;
  const g = ed?.gender || 'female', a = ed?.age || 'young';
  box.innerHTML = `<h3>👤 អ្នកអាន (ម្ចាស់សំឡេង)</h3>
    <div class="hint">🔒 <b>Lock</b> = បង្កើតសំឡេងម្ដង ហើយប្រើវាជាគំរូជានិច្ច → អ្នកអានម្នាក់ៗមានសំឡេងដូចគ្នាគ្រប់ប្រយោគ គ្រប់គម្រោង
      (បើមិន Lock សំឡេងពីការពិពណ៌នាអាចប្រែប្រួលបន្តិចរាល់ពេល)។ មិនពេញចិត្ត? ចុច 🎲 សាកថ្មី។ Style (ព័ត៌មាន/និទាន...) នៅតែប្រើបានជាមួយសំឡេងដែល Lock។</div>
    <div class="vm-list"><table>${['female', 'male'].map(gg => `<tr><th colspan="3">${G_ICON[gg]} ${gg === 'female' ? 'ស្រី' : 'ប្រុស'}</th></tr>`
      + TV.voices.filter(v => v.gender === gg).map(row).join('')).join('')}</table></div>
    <h4>${ed ? `✎ កែ "${esc(ed.name)}"` : '＋ បន្ថែមអ្នកអានថ្មី'}</h4>
    <div class="grid2">
      <div><label>ឈ្មោះ</label><input id="vmName" type="text" value="${esc(ed?.name || '')}" placeholder="ឧ. បូរ៉ា"></div>
      <div><label>ភេទ</label><select id="vmGender"><option value="female" ${g === 'female' ? 'selected' : ''}>👩 ស្រី</option><option value="male" ${g === 'male' ? 'selected' : ''}>👨 ប្រុស</option></select></div>
      <div><label>អាយុ</label><select id="vmAge">${Object.entries(AGE_KM).map(([k, l]) => `<option value="${k}" ${a === k ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div><label>លក្ខណៈសំឡេង</label><select id="vmTimbre">${TIMBRES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div>
    </div>
    <label>ការពិពណ៌នាសម្រាប់ AI (English · បំពេញអូតូ · កែបាន)</label>
    <input id="vmDesc" type="text" value="${esc(ed?.desc || '')}">
    <label>កំណត់ចំណាំ (ខ្មែរ)</label><input id="vmNote" type="text" value="${esc(ed?.note || '')}" placeholder="ឧ. សម្រាប់អានព័ត៌មាន">
    <div class="modal-actions">${ed ? '<button id="vmCancel">បោះបង់</button>' : ''}<button id="vmClose">បិទ</button><button id="vmSave" class="primary">${ed ? '💾 រក្សាទុក' : '＋ បន្ថែម'}</button></div>
    <div id="vmState" class="hint"></div>`;
  const q = s => box.querySelector(s);
  const autoDesc = () => {
    q('#vmDesc').value = `${DESC_BASE[q('#vmGender').value][q('#vmAge').value]}, ${q('#vmTimbre').value} voice`;
  };
  if (!ed) autoDesc();
  ['#vmGender', '#vmAge', '#vmTimbre'].forEach(s => { q(s).onchange = autoDesc; });
  q('#vmClose').onclick = closeModal;
  if (ed) q('#vmCancel').onclick = () => renderVoiceManager(box);
  q('#vmSave').onclick = async () => {
    try {
      const v = await api('/api/voices', {
        method: 'POST',
        body: { id: ed?.id, name: q('#vmName').value, gender: q('#vmGender').value, age: q('#vmAge').value, desc: q('#vmDesc').value, note: q('#vmNote').value },
      });
      await loadVoices();
      renderVoiceManager(box);
      toast(`✓ ${v.name} — ចុច 🔒 Lock ដើម្បីកំណត់សំឡេងថេរ ឬ 🎤 ដើម្បីប្រើសំឡេងពិត`, false, 6000);
    } catch (e) { toast(e.message, true); }
  };
  box.querySelectorAll('tr[data-id]').forEach(tr => {
    const v = voiceById(tr.dataset.id);
    tr.querySelectorAll('[data-a]').forEach(b => {
      const act = b.dataset.a;
      const run = async (fn, busy) => {
        const st = q('#vmState');
        box.querySelectorAll('button').forEach(x => { x.disabled = true; });
        st.textContent = busy || '';
        try { await fn(); await loadVoices(); renderVoiceManager(box); }
        catch (e) { toast(e.message, true, 8000); renderVoiceManager(box); }
      };
      if (act === 'upload') {
        b.onchange = () => {
          const f = b.files[0];
          if (!f) return;
          const fd = new FormData();
          fd.append('file', f, f.name);
          run(() => api(`/api/voices/${v.id}/upload`, { method: 'POST', body: fd }), '⬆ កំពុងរក្សាទុកសំឡេង...');
        };
        return;
      }
      b.onclick = () => {
        if (act === 'play') return playVoiceSample(v);
        if (act === 'edit') return renderVoiceManager(box, v.id);
        if (act === 'lock') {
          const t0 = performance.now();
          const tick = setInterval(() => { q('#vmState').textContent = `⏳ កំពុងបង្កើតសំឡេង ${v.name}... ${Math.round((performance.now() - t0) / 1000)}s (លើកដំបូងផ្ទុក Model ១–៣ នាទី)`; }, 500);
          return run(async () => {
            try {
              const nv = await api(`/api/voices/${v.id}/lock`, { method: 'POST', body: { model: $('#ttsModel').value, device: $('#ttsDevice').value } });
              playVoiceSample(nv);
            } finally { clearInterval(tick); }
          });
        }
        if (act === 'unlock') return run(() => api(`/api/voices/${v.id}/sample`, { method: 'DELETE' }));
        if (act === 'del') {
          if (!confirm(`លុបអ្នកអាន "${v.name}"?`)) return;
          TV.selV = TV.selV.filter(x => x !== v.id);
          return run(() => api(`/api/voices/${v.id}`, { method: 'DELETE' }));
        }
        if (act === 'dup') {
          return run(() => api('/api/voices', { method: 'POST', body: { name: `${v.name} 2`, gender: v.gender, age: v.age, desc: v.desc, note: v.note } }));
        }
      };
    });
  });
}

/** Called from initVoicePanel (app.js) once /api/info has loaded the styles. */
function initVoices() {
  const ps = $('#ttsPreset');
  if (ps.value) TV.selS = [ps.value];
  $$('#ttsGender button').forEach(b => b.onclick = () => {
    TV.gender = b.dataset.g;
    $$('#ttsGender button').forEach(x => x.classList.toggle('active', x === b));
    renderVoiceChips();
  });
  $$('#ttsMode button').forEach(b => b.onclick = () => {
    TV.many = b.dataset.m === 'many';
    $$('#ttsMode button').forEach(x => x.classList.toggle('active', x === b));
    if (!TV.many) { TV.selV = TV.selV.slice(0, 1); TV.selS = TV.selS.slice(0, 1); }
    renderVoiceChips(); renderStyleChips(); syncPresetSelect(); renderCast();
  });
  $('#ttsVoiceMgr').onclick = openVoiceManager;
  const vs = $('#ttsVoiceSearch');
  if (vs) vs.oninput = e => { TV.vq = e.target.value; renderVoiceChips(); };
  const vp = $('#ttsVoicePopular');
  if (vp) vp.onclick = () => { TV.vPop = !TV.vPop; vp.classList.toggle('active', TV.vPop); renderVoiceChips(); };
  const ss = $('#ttsStyleSearch');
  if (ss) ss.oninput = e => { TV.sq = e.target.value; renderStyleChips(); };
  const sp = $('#ttsStylePopular');
  if (sp) sp.onclick = () => { TV.sPop = !TV.sPop; sp.classList.toggle('active', TV.sPop); renderStyleChips(); };
  $('#ttsDialogue').onchange = () => { renderCast(); updateCombo(); };
  let tm;
  $('#ttsText').addEventListener('input', () => { clearTimeout(tm); tm = setTimeout(renderCast, 400); });
  renderStyleChips();
  loadVoices();
}
