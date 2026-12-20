'use strict';
/* Video translation: speech → text (auto language) → translation (one or many languages) →
   review/edit table → captions (optionally bilingual) + AI dubbing + original voice removal + .srt.
   Server: /api/projects/{pid}/translate-video, /api/translate, /api/caption-split, /dub, /separate. */

const TRS = { media: null, rows: null, source: null, targets: ['km'], job: null, speakers: [], cast: {}, spkOpt: 'auto' };
const SPK_COLORS = ['#ffffff', '#ffe08a', '#8fd3ff', '#b8f5a0', '#ffb3c7', '#d7b8ff', '#ffc58f', '#9ff0e6'];
const spkColor = i => SPK_COLORS[i % SPK_COLORS.length];
const spkMulti = () => (TRS.speakers || []).length > 1;
const EMOS = [['neutral', '😐 ធម្មតា'], ['calm', '😌 ស្ងប់'], ['happy', '😊 សប្បាយ'], ['excited', '🤩 រំភើប'], ['angry', '😠 ខឹង'], ['sad', '😢 ក្រៀមក្រំ']];
const spkName = i => TRS.speakers.find(s => s.id === i)?.name || `អ្នកនិយាយ ${i + 1}`;

/** Give every speaker a different library voice of their gender (locked voices first: same voice every time). */
function trAutoCast() {
  const used = new Set();
  TRS.cast = {};
  for (const sp of TRS.speakers) {
    const pool = TV.voices.filter(v => v.gender === sp.gender).sort((a, b) => (b.locked ? 1 : 0) - (a.locked ? 1 : 0));
    const v = pool.find(x => !used.has(x.id)) || pool[0] || TV.voices.find(x => !used.has(x.id)) || TV.voices[0];
    if (v) { TRS.cast[sp.id] = v.id; used.add(v.id); }
  }
}
const MT_MODELS = [['1.3B', 'NLLB 1.3B (ល្អ · ណែនាំ)'], ['600M', 'NLLB 600M (លឿន)'], ['3.3B', 'NLLB 3.3B (ល្អបំផុត · ទាញយក ~17GB លើកដំបូង)']];
const langLabel = k => (S.info.langs || {})[k] || k;

function trMediaList() {
  return Object.values(S.p.media).filter(m => !m.gen && !m.tts && (m.kind === 'audio' || (m.kind === 'video' && m.hasAudio)));
}

async function pollJob(id, onTick) {
  for (;;) {
    await new Promise(r => setTimeout(r, 700));
    let st;
    try { st = await api(`/api/jobs/${id}`); } catch { continue; }
    if (!st) continue;
    onTick?.(st);
    if (st.status !== 'running') return st;
  }
}

/* ---------------------------------------------------------------- dialog */
function openTranslate(mediaId = null) {
  const list = trMediaList();
  if (mediaId) TRS.media = mediaId;
  if (!list.some(m => m.id === TRS.media)) {
    const sel = selected().find(c => c.media && list.some(m => m.id === c.media));
    TRS.media = sel?.media || list[0]?.id || null;
  }
  if (TRS.rows && TRS.rowsMedia !== TRS.media) TRS.rows = null;
  const body = modal('<div id="trBody"></div>');
  $('.modal-card').classList.add('tr-wide');
  TRS.rows ? trRenderReview(body.querySelector('#trBody')) : trRenderSetup(body.querySelector('#trBody'));
}

function trRenderSetup(box) {
  const list = trMediaList();
  const langs = S.info.langs || { km: 'ខ្មែរ' };
  box.innerHTML = `<h3>🌐 បកប្រែវីដេអូ (Auto Caption + បកប្រែ + បញ្ចូលសំឡេង)</h3>
    <div class="hint">Upload វីដេអូ → AI ស្ដាប់ និងសរសេរ (ស្គាល់ភាសាអូតូ) → បកប្រែជាខ្មែរ ឬភាសាផ្សេង → ពិនិត្យ/កែ → Caption + សំឡេង AI លើ Timeline · ដំណើរការលើកុំព្យូទ័រនេះទាំងស្រុង (ឥតគិតថ្លៃ)</div>
    <label>① វីដេអូ / សំឡេង</label>
    <div class="row"><select id="trMedia" style="flex:1">${list.length ? list.map(m => `<option value="${m.id}" ${m.id === TRS.media ? 'selected' : ''}>${m.kind === 'video' ? '🎞' : '🎵'} ${esc(m.name)} · ${fmtDur(m.duration || 0)}</option>`).join('')
      : '<option value="">— មិនទាន់មាន —</option>'}</select>
      <label class="btn primary">⬆ Upload វីដេអូ<input id="trUpload" type="file" accept="video/*,audio/*" hidden></label></div>
    <div class="grid2">
      <div><label>② ភាសាដើម (និយាយក្នុងវីដេអូ)</label><select id="trSrc"><option value="auto">🔍 ស្គាល់អូតូ</option>${Object.entries(langs).map(([k, l]) => `<option value="${k}" ${TRS.source === k ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>
      <div><label>គុណភាពបកប្រែ</label><select id="trMt">${MT_MODELS.map(([k, l]) => `<option value="${k}" ${(TRS.mt || '1.3B') === k ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div><label>👥 ចំនួនអ្នកនិយាយ</label><select id="trSpk">${[['auto', '🔍 AI រាប់អូតូ'], ['off', '១ នាក់ (មិនបែងចែក)'], ...[2, 3, 4, 5, 6].map(n => [String(n), `${n} នាក់`])]
        .map(([v, l]) => `<option value="${v}" ${TRS.spkOpt === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="hint" style="align-self:end">បែងចែកតួនីមួយៗ → Caption ពណ៌ផ្សេងគ្នា និងសំឡេង AI ផ្ទាល់ខ្លួន · ដឹងចំនួនច្បាស់ = ជ្រើសលេខ (ត្រឹមត្រូវជាង)</div>
    </div>
    <label>③ បកប្រែទៅជា (ជ្រើសបានច្រើន)</label>
    <div id="trTargets" class="vchips">${Object.entries(langs).map(([k, l]) => `<button data-l="${k}" class="vchip ${TRS.targets.includes(k) ? 'on' : ''}">${esc(l)}</button>`).join('')}</div>
    <details><summary>🔧 Model ស្ដាប់សំឡេង (Speech-to-text)</summary>
      <select id="trAsr"><option value="">អូតូ (ខ្មែរ → Whisper ខ្មែរ · ភាសាផ្សេង → Whisper large-v3-turbo)</option>${(S.info.asr_models || []).map(m => `<option>${esc(m)}</option>`).join('')}</select></details>
    <div id="trProgBox" class="hidden"><div class="progress"><div id="trBar"></div></div><div id="trProg" class="hint"></div></div>
    <div class="modal-actions"><button id="trClose">បិទ</button><button id="trGo" class="primary">🌐 ចាប់ផ្តើមស្ដាប់ និងបកប្រែ</button></div>`;
  const q = s => box.querySelector(s);
  q('#trClose').onclick = closeModal;
  q('#trTargets').querySelectorAll('[data-l]').forEach(b => b.onclick = () => {
    const k = b.dataset.l;
    TRS.targets = TRS.targets.includes(k) ? TRS.targets.filter(x => x !== k) : [...TRS.targets, k];
    b.classList.toggle('on', TRS.targets.includes(k));
  });
  q('#trUpload').onchange = e => {
    const files = [...e.target.files];
    e.target.value = '';
    q('#trProgBox').classList.remove('hidden');
    q('#trProg').textContent = '⬆ កំពុង Upload...';
    uploadFiles(files, ms => {
      const m = ms.find(x => x.kind === 'video' || x.kind === 'audio');
      if (m) TRS.media = m.id;
      if (m && !S.p.clips.some(c => c.media === m.id)) {
        // a new video goes straight onto the timeline, so the captions line up with it
        commit(() => {
          const tr = m.kind === 'audio' ? firstTrack('audio', t => t.role !== 'voice') : firstTrack('video');
          if (tr) addClipAt(newMediaClip(m, tr.id, S.p.clips.length ? snapFrame(duration()) : 0));
        });
      }
      trRenderSetup(box);
    });
  };
  q('#trGo').onclick = async () => {
    TRS.media = q('#trMedia').value;
    TRS.source = q('#trSrc').value === 'auto' ? null : q('#trSrc').value;
    TRS.mt = q('#trMt').value;
    TRS.spkOpt = q('#trSpk').value;
    if (!TRS.media) return toast('សូម Upload វីដេអូជាមុនសិន', true);
    if (!TRS.targets.length) return toast('សូមជ្រើសភាសាបកប្រែយ៉ាងហោចណាស់មួយ', true);
    const go = q('#trGo'), prog = q('#trProg'), bar = q('#trBar');
    go.disabled = true;
    q('#trProgBox').classList.remove('hidden');
    let job;
    try {
      await saveNow();
      job = (await api(`/api/projects/${S.pid}/translate-video`, {
        method: 'POST',
        body: { media: TRS.media, source: q('#trSrc').value, targets: TRS.targets, mt_model: TRS.mt, asr_model: q('#trAsr').value || null, speakers: TRS.spkOpt },
      })).job;
    } catch (e) { go.disabled = false; return toast(e.message, true, 8000); }
    const cancel = h('button', { onclick: () => api(`/api/jobs/${job}/cancel`, { method: 'POST' }) }, '⏹ បោះបង់');
    q('#trClose').replaceWith(cancel);
    exportPoll = setInterval(() => {}, 1e6); // keep the dialog open while working
    const t0 = performance.now();
    const labels = {
      audio: '🎧 កំពុងអានសំឡេង...', detect: '🔍 កំពុងស្គាល់ភាសា...', load: '📦 កំពុងផ្ទុក Model ស្ដាប់សំឡេង (លើកដំបូង ១–២ នាទី)...',
      transcribe: '📝 កំពុងស្ដាប់ និងសរសេរ', translate: '🌐 កំពុងបកប្រែ',
      speakers: '👥 កំពុងបែងចែកអ្នកនិយាយ...', emotion: '🎭 កំពុងស្ដាប់អារម្មណ៍សំឡេងដើម...', voices: '🎤 កំពុងរក្សាទុកសំឡេងដើមរបស់តួនីមួយៗ...',
    };
    const st = await pollJob(job, s => {
      const extra = s.stage === 'translate' ? ` → ${langLabel(s.current || '')} (${s.mt_done || 0}/${s.mt_total || '?'})` : '';
      const who = s.speakers?.length ? ` · 👥 ${s.speakers.length} នាក់` : '';
      prog.textContent = progressLine(s, (performance.now() - t0) / 1000, `${labels[s.stage] || '⏳'}${s.detected ? ` · ភាសា: ${langLabel(s.detected)}` : ''}${who}${extra}`);
      bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
    });
    clearInterval(exportPoll); exportPoll = null;
    if (st.status !== 'done') {
      cancel.replaceWith(h('button', { onclick: closeModal }, 'បិទ'));
      go.disabled = false;
      prog.textContent = st.status === 'cancelled' ? 'បានបោះបង់' : `❌ ${st.error}`;
      return;
    }
    if (!st.rows.length) {
      go.disabled = false;
      cancel.replaceWith(h('button', { onclick: closeModal }, 'បិទ'));
      prog.textContent = '⚠ រកមិនឃើញសំឡេងនិយាយក្នុងវីដេអូនេះ';
      return;
    }
    Object.assign(TRS, { rows: st.rows, source: st.source, targets: st.targets.length ? st.targets : TRS.targets, rowsMedia: TRS.media, speakers: st.speakers || [] });
    trAutoCast();
    trRenderReview(box);
  };
}

/* ---------------------------------------------------------------- review / edit / apply */
function trRenderReview(box) {
  const m = S.p.media[TRS.media];
  const langs = [TRS.source, ...TRS.targets];
  const capDefault = TRS.targets.includes('km') ? 'km' : TRS.targets[0] || TRS.source;
  const opt = (v, l, sel) => `<option value="${esc(v)}" ${sel ? 'selected' : ''}>${esc(l)}</option>`;
  const multi = spkMulti();
  const spkSel = r => multi ? `<select class="tr-spksel" data-spk title="អ្នកនិយាយ" style="border-color:${spkColor(r.speaker || 0)}">${TRS.speakers.map(sp => opt(sp.id, sp.name, sp.id === r.speaker)).join('')}</select>` : '';
  const rows = TRS.rows.map((r, i) => `<tr data-i="${i}" ${multi ? `style="box-shadow:inset 4px 0 ${spkColor(r.speaker || 0)}"` : ''}>
      <td class="tr-t">${spkSel(r)}${r.emotion ? `<select class="tr-emo" data-emo title="អារម្មណ៍ (សំឡេង AI និយាយតាម)">${EMOS.map(([v, l]) => opt(v, l, v === r.emotion)).join('')}</select>` : ''}${fmtDur(r.start)}<br><small>${fmtDur(r.end)}</small><br><button data-play="${i}" title="ស្ដាប់ឈុតនេះ">▶</button></td>
      <td><textarea data-k="src" rows="3">${esc(r.text)}</textarea></td>
      ${TRS.targets.map(k => `<td><textarea data-k="${k}" rows="3">${esc(r.tr?.[k] || '')}</textarea><button class="tr-re" data-re="${k}" title="បកប្រែជួរនេះឡើងវិញពីអត្ថបទដើម">🔄</button></td>`).join('')}
    </tr>`).join('');
  box.innerHTML = `<h3>🌐 ពិនិត្យ និងកែការបកប្រែ — ${esc(m?.name || '')}</h3>
    <div class="hint">ភាសាដើម: <b>${esc(langLabel(TRS.source))}</b> · ${TRS.rows.length} ប្រយោគ · កែអក្សរក្នុងតារាងបានផ្ទាល់ · 🔄 = បកប្រែជួរនោះឡើងវិញ (បន្ទាប់ពីកែអត្ថបទដើម) ·
      ⚠ ការបកប្រែដោយម៉ាស៊ីនអាចខុសខ្លះ (ជាពិសេសឈ្មោះ និងពាក្យបច្ចេកទេស) — សូមពិនិត្យមុនប្រើ</div>
    ${multi ? `<div class="tr-cast"><div class="hint"><b>👥 រកឃើញអ្នកនិយាយ ${TRS.speakers.length} នាក់</b> · ដាក់ឈ្មោះ · ជ្រើសសំឡេង AI សម្រាប់តួនីមួយៗ · បើ AI ចាត់ខុស កែតាមជួរក្នុងតារាង (ប្រអប់ឈ្មោះខាងឆ្វេង)</div>${trCastHtml()}</div>` : ''}
    <div class="tr-table"><table><thead><tr><th>ពេល</th><th>${esc(langLabel(TRS.source))} (ដើម)</th>${TRS.targets.map(k => `<th>${esc(langLabel(k))}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="row tr-srt"><span class="hint">⬇ ទាញយក Subtitle (.srt):</span>${langs.map(k => `<button data-srt="${k}">${esc(langLabel(k))}</button>`).join('')}</div>
    <div class="tr-opts">
      <div class="tr-col">
        <label class="check"><input id="trCap" type="checkbox" checked> <b>📝 Caption</b></label>
        <div class="grid2">
          <div><label>ភាសា Caption</label><select id="trCapLang">${langs.map(k => opt(k, langLabel(k), k === capDefault)).join('')}</select></div>
          <div><label>ភាសាទីពីរ (ពីរភាសា)</label><select id="trCap2">${opt('', '— គ្មាន —', true)}${langs.map(k => opt(k, langLabel(k))).join('')}</select></div>
          <div><label>ចលនាពាក្យ</label><select id="trAnim">${CAP_ANIMS.map(([v, l]) => opt(v, l, v === 'none')).join('')}</select></div>
          <div><label>តួអក្សរ/បន្ទាត់</label><input id="trMax" type="number" value="42" min="12" max="90"></div>
        </div>
        ${multi ? `<label class="check"><input id="trSpkColor" type="checkbox" checked> 🎨 ពណ៌អក្សរតាមអ្នកនិយាយ</label>
        <label class="check"><input id="trSpkName" type="checkbox"> 🏷 បង្ហាញឈ្មោះអ្នកនិយាយមុនប្រយោគ (ឈ្មោះ: ...)</label>` : ''}
      </div>
      <div class="tr-col">
        <label class="check"><input id="trDub" type="checkbox" ${TRS.targets.length ? '' : 'disabled'}> <b>🎙 បញ្ចូលសំឡេង AI (Dubbing)</b></label>
        <div class="grid2">
          <div><label>ភាសាសំឡេង</label><select id="trDubLang">${TRS.targets.map(k => opt(k, langLabel(k), k === capDefault)).join('')}</select></div>
          <div><label>អ្នកអាន</label><select id="trVoice">${multi ? opt('@cast', '👥 តាមអ្នកនិយាយនីមួយៗ (ខាងលើ)', true) : ''}${opt('', '— តាមផ្ទាំង 🎙 សំឡេង AI —')}${TV.voices.map(v => opt(v.id, `${G_ICON[v.gender] || ''} ${v.name} · ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}`, !multi && v.id === TV.selV[0])).join('')}</select></div>
          <div><label>ប្រភេទសំឡេង</label><select id="trStyle">${Object.entries(S.info.presets || {}).map(([k, p]) => opt(k, p.label || k, k === (TV.selS[0] || 'reading'))).join('')}</select></div>
          <div><label>សំឡេងដើមក្នុងវីដេអូ</label><select id="trOrig">
            ${opt('separate', '🎵 លុបសំឡេងនិយាយ · ទុកភ្លេង/Effect (AI)', true)}${opt('low', '🔉 បន្ថយមក 15%')}${opt('mute', '🔇 បិទទាំងស្រុង')}${opt('keep', '🔊 ទុកដដែល')}</select></div>
        </div>
        <label class="check"><input id="trShort" type="checkbox" checked> ✂ ប្រយោគវែងពេក → AI និយាយខ្លីជាងមុន (រក្សាអត្ថន័យ) ឬលឿនបន្តិច ឱ្យល្មមពេល</label>
        <label class="check"><input id="trEmo" type="checkbox" checked ${TRS.rows.some(r => r.emotion) ? '' : 'disabled'}> 🎭 រក្សាអារម្មណ៍សំឡេងដើម (សប្បាយ · ខឹង · ស្ងប់ ... · កែបានក្នុងតារាង)</label>
        <label class="check"><input id="trFit" type="checkbox" checked> បើនៅតែវែង បង្រួមល្បឿនសំឡេង (អតិបរមា 1.5×)</label>
      </div>
    </div>
    <div id="trProgBox" class="hidden"><div class="progress"><div id="trBar"></div></div><div id="trProg" class="hint"></div></div>
    <div class="modal-actions"><button id="trBack">⬅ បកប្រែវីដេអូផ្សេង</button><button id="trClose">បិទ</button><button id="trApply" class="primary">✨ ដាក់លើ Timeline</button></div>`;
  const q = s => box.querySelector(s);
  box.querySelectorAll('tr[data-i] textarea').forEach(ta => ta.oninput = () => {
    const r = TRS.rows[+ta.closest('tr').dataset.i];
    if (ta.dataset.k === 'src') r.text = ta.value; else { r.tr[ta.dataset.k] = ta.value; (r.edited ||= {})[ta.dataset.k] = true; }
  });
  box.querySelectorAll('[data-re]').forEach(b => b.onclick = async () => {
    const tr = b.closest('tr'), r = TRS.rows[+tr.dataset.i], k = b.dataset.re;
    b.disabled = true; b.textContent = '⏳';
    try {
      const res = await api('/api/translate', { method: 'POST', body: { texts: [r.text], source: TRS.source, target: k, mt_model: TRS.mt } });
      r.tr[k] = res.texts[0];
      if (r.edited) delete r.edited[k];
      tr.querySelector(`textarea[data-k="${k}"]`).value = r.tr[k];
    } catch (e) { toast(e.message, true); }
    b.disabled = false; b.textContent = '🔄';
  });
  box.querySelectorAll('[data-play]').forEach(b => b.onclick = () => trPlayRow(TRS.rows[+b.dataset.play]));
  box.querySelectorAll('[data-srt]').forEach(b => b.onclick = () => trDownloadSrt(b.dataset.srt, +q('#trMax').value, q('#trSpkName')?.checked));
  box.querySelectorAll('[data-emo]').forEach(sel => sel.onchange = () => { TRS.rows[+sel.closest('tr').dataset.i].emotion = sel.value; });
  box.querySelectorAll('[data-spk]').forEach(sel => sel.onchange = () => {
    const tr = sel.closest('tr'), r = TRS.rows[+tr.dataset.i];
    r.speaker = +sel.value;
    sel.style.borderColor = spkColor(r.speaker);
    tr.style.boxShadow = `inset 4px 0 ${spkColor(r.speaker)}`;
  });
  trBindCast(box);
  q('#trBack').onclick = () => { TRS.rows = null; trRenderSetup(box); };
  q('#trClose').onclick = closeModal;
  q('#trApply').onclick = () => trApply(box);
}

const trText = (r, k) => (k === TRS.source ? r.text : r.tr?.[k]) || '';

function trVoiceOptions(sp) {
  const cur = TRS.cast[sp.id];
  const mine = TV.voices.filter(v => v.gender === sp.gender), other = TV.voices.filter(v => v.gender !== sp.gender);
  const o = (v, l) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(l)}</option>`;
  const vo = v => o(v.id, `${G_ICON[v.gender] || ''} ${v.name} · ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}`);
  return (sp.ref ? o(`spk:${sp.ref}`, '🎤 សំឡេងដើមរបស់គាត់ (Clone · និយាយភាសាថ្មី)') : '')
    + `<optgroup label="${sp.gender === 'female' ? 'សំឡេងស្រី' : 'សំឡេងប្រុស'}">${mine.map(vo).join('')}</optgroup>`
    + (other.length ? `<optgroup label="ផ្សេងទៀត">${other.map(vo).join('')}</optgroup>` : '');
}

function trCastHtml() {
  return TRS.speakers.map(sp => {
    const n = TRS.rows.filter(r => r.speaker === sp.id).length;
    return `<div class="tr-spk" data-s="${sp.id}">
      <span class="spk-dot" style="background:${spkColor(sp.id)}"></span>
      <input type="text" data-sname value="${esc(sp.name)}" maxlength="30">
      <button data-sg title="ប្តូរភេទ (ស្រី/ប្រុស)">${sp.gender === 'female' ? '♀ ស្រី' : '♂ ប្រុស'}</button>
      <small class="hint">${n} ប្រយោគ · ${Math.round(sp.dur || 0)}s</small>
      <button data-shear title="ស្ដាប់ប្រយោគដំបូងរបស់គាត់">▶</button>
      <select data-svoice>${trVoiceOptions(sp)}</select></div>`;
  }).join('');
}

function trBindCast(box) {
  box.querySelectorAll('.tr-spk').forEach(el => {
    const sp = TRS.speakers.find(s => s.id === +el.dataset.s);
    el.querySelector('[data-sname]').oninput = e => {
      sp.name = e.target.value || `អ្នកនិយាយ ${sp.id + 1}`;
      box.querySelectorAll(`[data-spk] option[value="${sp.id}"]`).forEach(o => { o.textContent = sp.name; });
    };
    el.querySelector('[data-sg]').onclick = () => {
      sp.gender = sp.gender === 'female' ? 'male' : 'female';
      // a library voice of the other gender no longer fits: pick an unused one of the new gender
      const cur = TV.voices.find(v => v.id === TRS.cast[sp.id]);
      if (cur && cur.gender !== sp.gender) {
        const used = new Set(Object.values(TRS.cast));
        const pool = TV.voices.filter(v => v.gender === sp.gender).sort((a, b) => (b.locked ? 1 : 0) - (a.locked ? 1 : 0));
        const v = pool.find(x => !used.has(x.id)) || pool[0];
        if (v) TRS.cast[sp.id] = v.id;
      }
      el.querySelector('[data-sg]').textContent = sp.gender === 'female' ? '♀ ស្រី' : '♂ ប្រុស';
      el.querySelector('[data-svoice]').innerHTML = trVoiceOptions(sp);
    };
    el.querySelector('[data-svoice]').onchange = e => { TRS.cast[sp.id] = e.target.value; };
    el.querySelector('[data-shear]').onclick = () => {
      const r = TRS.rows.find(x => x.speaker === sp.id);
      if (r) trPlayRow(r);
    };
  });
}

/** Where the media sits on the timeline: a clip using it (selected first), for media time → timeline time. */
function trClipFor(mid) {
  const cs = S.p.clips.filter(c => c.media === mid && c.type !== 'text');
  return cs.find(c => S.sel.has(c.id)) || cs.sort((a, b) => a.start - b.start)[0] || null;
}
function trToTimeline(clip, t) {
  const sp = clip.speed || 1;
  return clip.start + (t - (clip.in || 0)) / sp;
}

function trPlayRow(r) {
  const clip = trClipFor(TRS.media);
  if (!clip) return toast('វីដេអូមិនទាន់នៅលើ Timeline', true);
  seek(Math.max(0, trToTimeline(clip, r.start)));
  if (!S.playing) togglePlay();
  const stopAt = trToTimeline(clip, r.end);
  const iv = setInterval(() => { if (!S.playing || S.t >= stopAt) { if (S.playing) pause(); clearInterval(iv); } }, 100);
}

async function trSegments(lang, maxChars, names = false) {
  const named = names && spkMulti();
  const rows = TRS.rows.map(r => {
    const t = trText(r, lang);
    return { start: r.start, end: r.end, text: named && t.trim() ? `${spkName(r.speaker || 0)}: ${t}` : t };
  });
  const segs = (await api('/api/caption-split', { method: 'POST', body: { rows, max_chars: maxChars, lang } })).segments;
  for (const s of segs) s.speaker = TRS.rows[s.row]?.speaker ?? 0;
  return segs;
}

async function trDownloadSrt(lang, maxChars, names = false) {
  const segs = await trSegments(lang, maxChars || 42, names);
  const ts = t => {
    const ms = Math.round(t * 1000);
    const p = (n, w = 2) => String(n).padStart(w, '0');
    return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`;
  };
  const srt = segs.map((s, i) => `${i + 1}\n${ts(s.start)} --> ${ts(s.end)}\n${s.text}\n`).join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['﻿' + srt], { type: 'application/x-subrip' }));
  a.download = `${(S.p.media[TRS.media]?.name || 'video').replace(/\.[^.]+$/, '')}.${lang}.srt`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

function trTextTrack(name, after = null) {
  let tr = S.p.tracks.find(t => t.kind === 'text' && t.name === name);
  if (!tr) {
    let n = 1;
    while (S.p.tracks.some(t => t.id === `T${n}`)) n++;
    tr = { id: `T${n}`, kind: 'text', name, subtitle: true };
    const idx = after ? S.p.tracks.indexOf(after) : 0;
    S.p.tracks.splice(Math.max(0, idx), 0, tr);
  }
  return tr;
}

async function trApply(box) {
  const q = s => box.querySelector(s);
  const m = S.p.media[TRS.media];
  if (!m) return toast('រកមិនឃើញវីដេអូ', true);
  const cap = q('#trCap').checked, capLang = q('#trCapLang').value, cap2 = q('#trCap2').value;
  const dub = q('#trDub').checked, dubLang = q('#trDubLang').value, orig = q('#trOrig').value, fit = q('#trFit').checked;
  const maxChars = +q('#trMax').value || 42, anim = q('#trAnim').value;
  const spkColors = !!q('#trSpkColor')?.checked, spkNames = !!q('#trSpkName')?.checked;
  if (!cap && !dub) return toast('សូមជ្រើស Caption ឬ សំឡេង AI', true);
  const go = q('#trApply'), prog = q('#trProg'), bar = q('#trBar');
  go.disabled = true;
  q('#trProgBox').classList.remove('hidden');
  exportPoll = setInterval(() => {}, 1e6);
  const done = () => { clearInterval(exportPoll); exportPoll = null; go.disabled = false; };
  try {
    await saveNow();
    let dubs = [], bg = null, shorter = 0, faster = 0;
    if (dub) {
      const byCast = q('#trVoice').value === '@cast';
      const params = { ...ttsParams(), voice: (byCast ? '' : q('#trVoice').value) || ttsParams().voice, preset: q('#trStyle').value, style: '', speak_numbers: dubLang === 'km' };
      if (params.voice) delete params.ref_media;
      // each speaker keeps their own voice (library voice, or "spk:..." = their original voice cloned)
      Object.assign(params, { keep_emotion: q('#trEmo').checked, fit_text: q('#trShort').checked, source: TRS.source, target: dubLang, mt_model: TRS.mt });
      const starts = TRS.rows.map(r => r.start);
      const rows = TRS.rows.map((r, i) => ({
        id: r.id, start: r.start, end: r.end, text: trText(r, dubLang), emotion: r.emotion,
        // seconds this line may last: until the next line starts (short pauses can be used)
        room: Math.max(r.end - r.start, Math.min((starts[i + 1] ?? r.end + 1) - r.start, r.end - r.start + 1.2)),
        // the original line can be rewritten shorter only when the translation was not edited by hand
        src: dubLang !== TRS.source && !r.edited?.[dubLang] ? r.text : '',
        ...(byCast ? { voice: TRS.cast[r.speaker || 0] || '' } : {}),
      }));
      const job = (await api(`/api/projects/${S.pid}/dub`, { method: 'POST', body: { rows, params } })).job;
      const t0 = performance.now();
      const st = await pollJob(job, s => {
        prog.textContent = progressLine(s, (performance.now() - t0) / 1000, `🎙 កំពុងបង្កើតសំឡេង ${s.done || 0}/${rows.length}${s.current ? ` · ${s.current}` : ''}`);
        bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
      });
      if (st.status === 'error') throw new Error(st.error);
      dubs = st.results || [];
      for (const d of dubs) {  // a line said shorter: its text (and caption) follow
        const r = TRS.rows.find(x => x.id === d.row);
        if (r && d.text && d.fit?.includes('shorter') && dubLang !== TRS.source) { r.tr[dubLang] = d.text; shorter++; }
        if (d.fit?.includes('faster')) faster++;
      }
      if (orig === 'separate') {
        const separateStarted = performance.now();
        const sj = (await api(`/api/projects/${S.pid}/separate`, { method: 'POST', body: { media: m.id } })).job;
        const s2 = await pollJob(sj, s => {
          prog.textContent = progressLine(s, (performance.now() - separateStarted) / 1000, '🎵 កំពុងបំបែកសំឡេងនិយាយចេញពីភ្លេង (AI · លើកដំបូងទាញយក Model ~300MB)...');
          bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
        });
        if (s2.status !== 'done') throw new Error(s2.error || 'Separation failed');
        bg = s2.background;
        S.p.media[s2.vocals.id] = s2.vocals;
      }
    }
    const segs = cap ? await trSegments(capLang, maxChars, spkNames) : [];
    const segs2 = cap && cap2 && cap2 !== capLang ? await trSegments(cap2, Math.round(maxChars * 1.2)) : [];
    commit(() => {
      let clip = trClipFor(m.id);
      if (!clip) {
        const tr = m.kind === 'audio' ? firstTrack('audio', t => t.role !== 'voice') : firstTrack('video');
        clip = newMediaClip(m, tr.id, S.p.clips.length ? snapFrame(duration()) : 0);
        addClipAt(clip);
      }
      const t0 = clip.in || 0, t1 = t0 + clip.dur * (clip.speed || 1);
      const inside = s => s.end > t0 + 0.05 && s.start < t1 - 0.05;
      const map = s => ({ start: Math.max(clip.start, trToTimeline(clip, s.start)), end: Math.min(clip.start + clip.dur, trToTimeline(clip, s.end)), text: s.text });
      const lo = clip.start, hi = clip.start + clip.dur;
      const clearRange = trId => { S.p.clips = S.p.clips.filter(c => !(c.track === trId && c.start < hi - EPS && c.start + c.dur > lo + EPS)); };
      if (cap) {
        const tr = trTextTrack(`CC ${langLabel(capLang)}`);
        clearRange(tr.id);
        const capExtra = anim && anim !== 'none' ? { capAnim: anim } : {};
        if (spkColors) {
          for (const sp of TRS.speakers) {
            addSubtitles(segs.filter(s => s.speaker === sp.id && inside(s)).map(map), 0, { ...capExtra, color: spkColor(sp.id) }, tr.id);
          }
        } else addSubtitles(segs.filter(inside).map(map), 0, capExtra, tr.id);
        if (segs2.length) {
          const tr2 = trTextTrack(`CC ${langLabel(cap2)}`, tr);
          clearRange(tr2.id);
          const H = S.p.height;
          addSubtitles(segs2.filter(inside).map(map), 0, { y: H * 0.86 - 92, size: 40, color: '#ffe08a', boxOpacity: 0.4 }, tr2.id);
        }
      }
      if (dub && dubs.length) {
        const vt = voiceTrack();
        const starts = dubs.map(d => d.start).sort((a, b) => a - b);
        for (const d of dubs) {
          if (!inside(d)) continue;
          S.p.media[d.media.id] = d.media;
          const at = snapFrame(Math.max(clip.start, trToTimeline(clip, d.start)));
          const v = newMediaClip(d.media, vt.id, at);
          const next = starts.find(x => x > d.start + EPS);
          const room = Math.min(hi, next !== undefined ? trToTimeline(clip, next) : hi) - at;
          if (fit && room > 0.3 && v.dur > room) {
            v.speed = Math.min(1.5, v.dur / room);
            v.dur = snapFrame(v.dur / v.speed);
          }
          addClipAt(v);
        }
        if (orig === 'low') clip.volume = 0.15;
        if (orig === 'mute' || orig === 'separate') clip.mute = true;
        if (bg) {
          S.p.media[bg.id] = bg;
          const mt = firstTrack('audio', t => t.role === 'music') || firstTrack('audio', t => t.role !== 'voice');
          const b = newMediaClip(bg, mt.id, clip.start);
          Object.assign(b, { in: clip.in || 0, dur: clip.dur, speed: clip.speed || 1 });
          addClipAt(b);
        }
      }
    }, { media: true });
    done();
    closeModal();
    toast(`✅ បានដាក់${cap ? ` Caption ${langLabel(capLang)}${segs2.length ? ` + ${langLabel(cap2)}` : ''}` : ''}${dub ? ` · សំឡេង AI ${dubs.length} ប្រយោគ${shorter ? ` (✂ ខ្លីជាងមុន ${shorter}` : ''}${faster ? `${shorter ? ' · ' : ' ('}⏩ លឿនបន្តិច ${faster}` : ''}${shorter || faster ? ')' : ''}` : ''} — ចុច ▶ មើល រួច Export`, false, 9000);
  } catch (e) {
    done();
    prog.textContent = `❌ ${e.message}`;
    toast(e.message, true, 8000);
  }
}

/* ---------------------------------------------------------------- translate an existing subtitle track */
function openTranslateTrack(tr) {
  const clips = S.p.clips.filter(c => c.track === tr.id && c.type === 'text' && c.text?.trim()).sort((a, b) => a.start - b.start);
  if (!clips.length) return toast('Track នេះគ្មានអក្សរ', true);
  const langs = S.info.langs || {};
  const body = modal(`<h3>🌐 បកប្រែ Track "${esc(tr.name)}" (${clips.length} Clip)</h3>
    <div class="grid2">
      <div><label>ពីភាសា</label><select id="ttSrc"><option value="auto">🔍 ស្គាល់អូតូ</option>${Object.entries(langs).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select></div>
      <div><label>ទៅភាសា</label><select id="ttTgt">${Object.entries(langs).map(([k, l]) => `<option value="${k}" ${k === 'km' ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>
      <div><label>គុណភាព</label><select id="ttMt">${MT_MODELS.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div>
    </div>
    <label class="check"><input id="ttNew" type="checkbox" checked> ដាក់លើ Track ថ្មី (ទុក Track ដើម) · មិនធីក = ជំនួសអក្សរដើម</label>
    <div id="ttState" class="hint"></div>
    <div class="modal-actions"><button id="ttClose">បិទ</button><button id="ttGo" class="primary">🌐 បកប្រែ</button></div>`);
  const q = s => body.querySelector(s);
  q('#ttClose').onclick = closeModal;
  q('#ttGo').onclick = async () => {
    q('#ttGo').disabled = true;
    q('#ttState').textContent = '⏳ កំពុងបកប្រែ (លើកដំបូងផ្ទុក Model ~៣០ វិនាទី)...';
    let res;
    try {
      res = await api('/api/translate', { method: 'POST', body: { texts: clips.map(c => c.text), source: q('#ttSrc').value, target: q('#ttTgt').value, mt_model: q('#ttMt').value } });
    } catch (e) { q('#ttGo').disabled = false; q('#ttState').textContent = ''; return toast(e.message, true, 8000); }
    const tgt = q('#ttTgt').value;
    commit(() => {
      if (q('#ttNew').checked) {
        const nt = trTextTrack(`${tr.name} · ${langLabel(tgt)}`, tr);
        for (const [i, c] of clips.entries()) {
          const d = deep(c);
          d.id = uid(); d.track = nt.id; d.text = res.texts[i]; delete d.voice;
          // sit just above the original line instead of on top of it
          d.y = (d.y ?? S.p.height * 0.86) - (d.size || 52) * 1.9;
          if (d.kf?.y) delete d.kf.y;
          S.p.clips.push(d);
        }
      } else {
        clips.forEach((c, i) => { c.text = res.texts[i]; });
      }
    });
    closeModal();
    toast(`✅ បានបកប្រែ ${clips.length} Clip (${langLabel(res.source)} → ${langLabel(tgt)})`);
  };
}
