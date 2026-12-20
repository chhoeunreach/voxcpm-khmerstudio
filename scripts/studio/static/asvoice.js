'use strict';
/* AI Studio · 4. Voices: the tools of the 🎙 សំឡេង AI menu, for every character of the story.
   Speaker (search, popular, gender, sample), voice style, clone, CFG/steps/pause, listen & compare before
   building, and the reading settings shared by all. Uses the voice library of voices.js (TV, loadVoices).
   ASVoices.render(host, project) · .line(project, character) · .settings(project) · .stop() */
const ASVoices = (() => {
  const V = { cid: '', gender: 'all', q: '', sq: '', pop: false, sPop: false, many: false, cv: [], cs: [],
    text: {}, results: {}, job: null, rec: null, undo: null };
  const DEFAULTS = { model: '', device: 'auto', lang_mode: 'auto', lang_split: false, speak_numbers: true, prosody: true,
    verify: 2, line_pause_ms: 450, cap_chars: 0, cap_anim: 'karaoke' };
  const TUNE = ['cfg', 'steps', 'pause_ms'];
  const MAX_TAKES = 8;
  let P = null, HOST = null;

  const el = s => HOST?.querySelector(s);
  const chars = () => P.characters || [];
  const current = () => chars().find(c => c.id === V.cid) || chars()[0];
  const presets = () => S.info?.presets || {};
  const same = (a, b) => String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase();
  const isOpen = () => !!HOST?.isConnected && !document.getElementById('modal').classList.contains('hidden');

  function settings(p) {
    p.config = p.config || {};
    p.config.tts = { ...DEFAULTS, ...(p.config.tts || {}) };
    return p.config.tts;
  }

  /** The saved row of one character (made when missing). */
  function row(p, ch) {
    p.voice_assignments = p.voice_assignments || [];
    let r = p.voice_assignments.find(a => a.character_id === ch.id);
    if (!r) p.voice_assignments.push(r = { character_id: ch.id, character_name: ch.name || '', voice_id: '', mode: 'auto' });
    return r;
  }

  /** How a character speaks, as the server reads it. */
  function line(p, ch) {
    if (!ch) return { voice: '', preset: 'reading' };
    const r = (p.voice_assignments || []).find(a => a.character_id === ch.id) || {};
    const out = { voice: r.voice_id || '', preset: r.preset ?? 'reading' };
    if (r.style_text) out.style = r.style_text;
    for (const k of TUNE) if (r[k] != null && r[k] !== '') out[k] = r[k];
    return out;
  }

  function linesOf(p, ch) {
    const out = [];
    for (const s of p.scenes || []) {
      const d = s.dialogue || [];
      for (const x of d) if (same(x.speaker, ch.name)) out.push(x.text);
      if (!d.length && ch.role === 'narrator' && s.narration) out.push(s.narration);
    }
    return out.filter(t => String(t || '').trim());
  }

  const voiceLabel = id => { const v = voiceById(id); return v ? `${G_ICON[v.gender] || '🗣'} ${v.name}` : 'សំឡេងតាម Style'; };
  const styleLabel = k => (k ? presets()[k]?.label || k : '(Style ផ្ទាល់ខ្លួន)');

  /* ---------------------------------------------------------------- screen */
  function render(host, p) {
    if (P !== p) V.undo = null;
    HOST = host; P = p;
    if (!chars().length) {
      host.innerHTML = '<div class="hint">មិនទាន់មានតួអង្គទេ — សូមបង្កើត Script ក្នុងជំហាន 2 ជាមុនសិន។</div>';
      return;
    }
    if (!chars().some(c => c.id === V.cid)) V.cid = chars()[0].id;
    const t = settings(p);
    const opt = (v, l, cur) => `<option value="${esc(v)}" ${String(cur) === String(v) ? 'selected' : ''}>${esc(l)}</option>`;
    const chk = (k, l, title = '') => `<label class="check" title="${esc(title)}"><input type="checkbox" data-set="${k}" ${t[k] ? 'checked' : ''}> ${l}</label>`;
    host.innerHTML = `
      <div class="asv">
        <div class="asv-cast">
          <div class="asv-cast-h"><b>👥 តួអង្គ</b><button id="asAutoVoices" class="small" title="ជ្រើសសំឡេងតាមភេទ អាយុ និងតួនាទី">⚡ Auto</button></div>
          <div id="asvCast"></div>
        </div>
        <div class="asv-main">
          <div id="asvWho" class="asv-who"></div>
          <div class="vhead"><label>👤 អ្នកអាន</label>
            <span class="seg" id="asvGender">${[['all', 'ទាំងអស់'], ['female', '👩 ស្រី'], ['male', '👨 ប្រុស']].map(([g, l]) => `<button data-g="${g}" class="${V.gender === g ? 'active' : ''}">${l}</button>`).join('')}</span></div>
          <div class="row asv-find"><input id="asvQ" type="text" value="${esc(V.q)}" placeholder="🔍 ស្វែងរកអ្នកអាន / សំឡេង...">
            <button id="asvPop" class="small ${V.pop ? 'active' : ''}">⭐ ពេញនិយម</button>
            <button id="asvMgr" class="small" title="បន្ថែម · កែ · Lock · Clone អ្នកអាន">⚙ គ្រប់គ្រង</button></div>
          <div id="asvVoices" class="vchips"></div>
          <label>🎭 ប្រភេទសំឡេង (សម្រាប់អ្វី)</label>
          <div class="row asv-find"><input id="asvSq" type="text" value="${esc(V.sq)}" placeholder="🔍 ស្វែងរកប្រភេទសំឡេង...">
            <button id="asvSPop" class="small ${V.sPop ? 'active' : ''}">⭐ ពេញនិយម</button>
            <button id="asvAll" class="small" title="ប្រើប្រភេទសំឡេង និងការកំណត់នេះ ជាមួយតួអង្គទាំងអស់ (អ្នកអាននៅដដែល)">⇉ ដាក់ឱ្យគ្រប់តួ</button></div>
          <div id="asvStyles" class="vchips"></div>
          <details class="asv-box"><summary>🎤 Clone សំឡេងពិត សម្រាប់តួនេះ</summary>
            <div class="hint">សំណាក ៥–១៥ វិនាទី ច្បាស់ គ្មានភ្លេង → រក្សាទុកជាអ្នកអានថ្មី ហើយដាក់ឱ្យតួនេះភ្លាម។ ប្រើតែសំឡេងដែលអ្នកមានសិទ្ធិ។</div>
            <div class="row"><button id="asvRec">🎤 ថតសំឡេង</button>
              <label class="btn">⬆ Upload សំណាក<input id="asvFile" type="file" accept="audio/*" hidden></label>
              <button id="asvFromTl" title="Clip សំឡេង/វីដេអូ ដែលបានជ្រើសលើ Timeline របស់ Editor">🎬 ពី Timeline</button></div>
            <div id="asvRecState" class="hint"></div></details>
          <details class="asv-box"><summary>🔧 កម្រិតខ្ពស់ សម្រាប់តួនេះ</summary>
            <label>Style (English)</label><input id="asvStyle" type="text">
            <div class="grid2" id="asvTune"></div></details>
          <div class="asv-box asv-try">
            <div class="vhead"><label>🎧 ស្ដាប់សាក</label>
              <span class="seg" id="asvMode"><button data-m="one" class="${V.many ? '' : 'active'}">☝ តែមួយ</button><button data-m="many" class="${V.many ? 'active' : ''}" title="ជ្រើសអ្នកអាន/ប្រភេទច្រើន ដើម្បីប្រៀបធៀប">✋ ប្រៀបធៀបច្រើន</button></span></div>
            <textarea id="asvText" rows="2"></textarea>
            <div class="row"><button id="asvGo" class="primary"></button>
              <button id="asvSample" class="small">📝 អត្ថបទគំរូ</button><button id="asvOwn" class="small">↺ អត្ថបទរបស់តួ</button>
              <span id="asvCombo" class="hint"></span></div>
            <div id="asvProg" class="hint"></div><div id="asvResults"></div></div>
        </div>
      </div>
      <details class="asv-box" id="asvShared"><summary>⚙ ការកំណត់រួម (គ្រប់តួអង្គ)</summary>
        <div class="grid2">
          <div><label>🌐 ភាសាក្នុងអត្ថបទ</label><select data-set="lang_mode">${opt('auto', '🤖 ឆ្លាតវៃ (ខ្មែរ · English · 中文)', t.lang_mode)}${opt('native', '🌍 តាមភាសាដើម (native)', t.lang_mode)}${opt('khmer', '🇰🇭 ខ្មែរទាំងអស់', t.lang_mode)}</select></div>
          <div><label>👂 AI ស្ដាប់ពិនិត្យ</label><select data-set="verify" data-num="1">${opt(0, 'បិទ (លឿន)', t.verify)}${opt(2, '២ ដង (ច្បាស់ជាង)', t.verify)}${opt(3, '៣ ដង (ច្បាស់បំផុត · យឺត)', t.verify)}</select></div>
          <div><label>ឈប់រវាងអ្នកនិយាយ <output>${t.line_pause_ms}</output> ms</label><input type="range" min="0" max="1500" step="50" value="${t.line_pause_ms}" data-set="line_pause_ms" data-num="1"></div>
          <div><label>ចលនា Subtitle</label><select data-set="cap_anim">${CAP_ANIMS.map(([v, l]) => opt(v, l, t.cap_anim)).join('')}</select></div>
          <div><label>Subtitle ប្រវែង</label><select data-set="cap_chars" data-num="1">${opt(0, 'Auto (តាមទំហំវីដេអូ)', t.cap_chars)}${[20, 30, 45, 60, 90].map(n => opt(n, `${n} តួអក្សរ`, t.cap_chars)).join('')}</select></div>
          <div><label>Device</label><select data-set="device">${['auto', 'cuda', 'cpu'].map(d => opt(d, d, t.device)).join('')}</select></div>
          <div><label>Model</label><input type="text" data-set="model" list="ttsModelList" value="${esc(t.model)}" placeholder="${esc(S.info?.models?.[0] || 'openbmb/VoxCPM2')}"></div>
        </div>
        <div class="as-out">
          ${chk('speak_numbers', 'អានលេខជាពាក្យខ្មែរ')}
          ${chk('prosody', '🎼 សំនៀងខ្មែរ', 'អានប្រយោគពេញ · ឈប់តាមវណ្ណយុត្តិ')}
          ${chk('lang_split', '🔀 អានភាសានីមួយៗដាច់ពីគ្នា (សាកល្បង)', 'យឺតជាងបន្តិច')}
        </div>
        <div class="row"><button id="asvLex">📖 វចនានុក្រមសំឡេង</button>
          <button id="asvClean" title="លុប Link សញ្ញាមិនចាំបាច់ និងចន្លោះលើស ក្នុងគ្រប់ Scene">${V.undo ? '↩ ត្រឡប់អត្ថបទដើម' : '🧹 Optimize អត្ថបទទាំងអស់'}</button></div>
      </details>`;
    wire();
    drawAll();
  }

  function drawAll() { drawCast(); drawWho(); drawVoices(); drawStyles(); drawTune(); drawTry(); drawResults(); }
  function mark(box, b) { el(box).querySelectorAll('button').forEach(x => x.classList.toggle('active', x === b)); }
  /** Comparing starts from the voice the character has now. */
  function seedCompare() {
    const l = line(P, current());
    V.cv = V.many && l.voice ? [l.voice] : [];
    V.cs = V.many ? [l.preset] : [];
  }

  function wire() {
    el('#asvGender').querySelectorAll('button').forEach(b => { b.onclick = () => { V.gender = b.dataset.g; mark('#asvGender', b); drawVoices(); }; });
    el('#asvMode').querySelectorAll('button').forEach(b => {
      b.onclick = () => { V.many = b.dataset.m === 'many'; seedCompare(); mark('#asvMode', b); drawVoices(); drawStyles(); drawTry(); };
    });
    el('#asvQ').oninput = e => { V.q = e.target.value; drawVoices(); };
    el('#asvSq').oninput = e => { V.sq = e.target.value; drawStyles(); };
    el('#asvPop').onclick = e => { V.pop = !V.pop; e.target.classList.toggle('active', V.pop); drawVoices(); };
    el('#asvSPop').onclick = e => { V.sPop = !V.sPop; e.target.classList.toggle('active', V.sPop); drawStyles(); };
    el('#asvMgr').onclick = () => sub(openVoiceManager);
    el('#asvLex').onclick = () => sub(openLexicon);
    el('#asvClean').onclick = cleanAll;
    el('#asvAll').onclick = () => {
      const from = row(P, current());
      for (const c of chars()) {
        const r = row(P, c);
        if (r === from) continue;
        for (const k of ['preset', 'style_text', ...TUNE]) { if (from[k] === undefined) delete r[k]; else r[k] = from[k]; }
      }
      drawCast();
      toast(`✓ គ្រប់តួអង្គប្រើ ${styleLabel(line(P, current()).preset)}`);
    };
    el('#asvText').oninput = e => { V.text[V.cid] = e.target.value; };
    el('#asvOwn').onclick = () => { delete V.text[V.cid]; drawTry(); };
    el('#asvSample').onclick = () => {
      const s = presets()[line(P, current()).preset]?.sample;
      if (!s) return toast('ប្រភេទនេះគ្មានអត្ថបទគំរូ', true);
      V.text[V.cid] = s;
      drawTry();
    };
    el('#asvStyle').oninput = e => { row(P, current()).style_text = e.target.value.trim(); };
    el('#asvFile').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) cloneFrom(f); };
    el('#asvRec').onclick = record;
    el('#asvFromTl').onclick = cloneFromTimeline;
    HOST.querySelectorAll('[data-set]').forEach(x => {
      x.oninput = x.onchange = () => {
        const v = x.type === 'checkbox' ? x.checked : x.dataset.num ? +x.value : x.value.trim();
        settings(P)[x.dataset.set] = v;
        const out = x.parentElement.querySelector('output');
        if (out) out.textContent = v;
      };
    });
  }

  function samplePlay(v) {
    const play = h('span', { class: 'vplay', title: 'ស្ដាប់សំឡេងគំរូ' }, '▶');
    play.onclick = e => { e.stopPropagation(); playVoiceSample(v); };
    return play;
  }

  function drawCast() {
    const box = el('#asvCast');
    if (!box) return;
    box.innerHTML = '';
    for (const c of chars()) {
      const l = line(P, c), v = voiceById(l.voice);
      const b = h('button', { class: `asv-char${c.id === V.cid ? ' on' : ''}` },
        h('b', {}, c.name || 'Character'),
        h('small', {}, `${voiceLabel(l.voice)} · ${styleLabel(l.preset)}`),
        h('small', { class: 'hint' }, `${c.role || ''} · ${linesOf(P, c).length} បន្ទាត់`));
      if (v?.locked) b.append(samplePlay(v));
      b.onclick = () => {
        if (V.rec) return toast('សូមបញ្ឈប់ការថតសិន', true);
        V.cid = c.id;
        seedCompare();
        drawAll();
      };
      box.append(b);
    }
  }

  function drawWho() {
    const c = current(), l = line(P, c);
    el('#asvWho').innerHTML = `<b>${esc(c.name || 'Character')}</b> <span class="hint">${esc([c.role, c.gender, c.age_group].filter(Boolean).join(' · '))}</span>
      <div>${esc(voiceLabel(l.voice))} · ${esc(styleLabel(l.preset))}</div>`;
  }

  function assign(voice, preset) {
    const r = row(P, current());
    if (voice !== undefined) { r.voice_id = voice; r.voice_name = voiceById(voice)?.name || ''; r.mode = 'manual'; }
    if (preset !== undefined) { r.preset = preset; delete r.style_text; TUNE.forEach(k => delete r[k]); }
    drawCast(); drawWho(); drawVoices(); drawStyles(); drawTune(); drawTry();
  }
  const flip = (list, id) => (list.includes(id) ? list.filter(x => x !== id) : [...list, id]);

  function drawVoices() {
    const box = el('#asvVoices');
    if (!box) return;
    const q = V.q.trim().toLowerCase(), cur = line(P, current()).voice, top = box.scrollTop;
    const vs = TV.voices.filter(v => (V.gender === 'all' || v.gender === V.gender) && (!V.pop || v.popular || v.locked)
      && (!q || [v.name, v.note, v.desc, v.age, v.gender, v.id].join(' ').toLowerCase().includes(q)))
      .sort((a, b) => (!!b.popular - !!a.popular) || (!!b.locked - !!a.locked) || a.name.localeCompare(b.name));
    box.innerHTML = '';
    for (const v of vs) {
      const on = V.many ? V.cv.includes(v.id) : v.id === cur;
      const chip = h('button', { class: `vchip${on ? ' on' : ''}`,
        title: `${v.note || ''}\n${v.desc || ''}${v.locked ? '\n🔒 សំឡេងដូចគ្នាគ្រប់ពេល' : '\n(មិនទាន់ Lock — សំឡេងអាចប្រែប្រួលរវាងបន្ទាត់)'}` },
      `${v.popular ? '⭐ ' : ''}${v.cloned ? '🎤' : G_ICON[v.gender] || '🗣'} ${v.name}`, h('small', {}, ` ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}`));
      chip.dataset.v = v.id;
      chip.onclick = () => { if (V.many) { V.cv = flip(V.cv, v.id); drawVoices(); drawTry(); } else assign(v.id === cur ? '' : v.id); };
      if (v.locked) chip.append(samplePlay(v));
      box.append(chip);
    }
    if (!vs.length) box.append(h('span', { class: 'hint' }, 'រកមិនឃើញអ្នកអាន'));
    box.scrollTop = top;
  }

  function drawStyles() {
    const box = el('#asvStyles');
    if (!box) return;
    const q = V.sq.trim().toLowerCase(), cur = line(P, current()).preset, top = box.scrollTop;
    const list = Object.entries(presets())
      .filter(([k, p]) => (!V.sPop || p.popular) && (!q || [p.label, p.style, k].join(' ').toLowerCase().includes(q)))
      .sort((a, b) => (!!b[1].popular - !!a[1].popular) || String(a[1].label || a[0]).localeCompare(String(b[1].label || b[0])));
    box.innerHTML = '';
    for (const [k, p] of list) {
      const on = V.many ? V.cs.includes(k) : k === cur;
      const chip = h('button', { class: `vchip${on ? ' on' : ''}`, title: p.style || '' }, `${p.popular ? '⭐ ' : ''}${p.label || k}`);
      chip.dataset.s = k;
      chip.onclick = () => { if (V.many) { V.cs = flip(V.cs, k); drawStyles(); drawTry(); } else assign(undefined, k === cur ? '' : k); };
      box.append(chip);
    }
    if (!list.length) box.append(h('span', { class: 'hint' }, 'រកមិនឃើញប្រភេទសំឡេង'));
    box.scrollTop = top;
  }

  function drawTune() {
    const c = current(), p = presets()[line(P, c).preset] || {}, r = row(P, c);
    el('#asvStyle').value = r.style_text || '';
    el('#asvStyle').placeholder = p.style || 'calm, warm, slow storytelling…';
    const base = { cfg: p.cfg_value ?? 2, steps: p.inference_timesteps ?? 10, pause_ms: p.pause_ms ?? 250 };
    el('#asvTune').innerHTML = [['cfg', 'CFG', 1, 4, 0.1], ['steps', 'Steps', 4, 30, 1], ['pause_ms', 'ឈប់រវាងប្រយោគ ms', 0, 1000, 10]].map(([k, l, a, b, s]) =>
      `<div><label>${l} <output>${r[k] ?? base[k]}</output></label><input type="range" data-tune="${k}" min="${a}" max="${b}" step="${s}" value="${r[k] ?? base[k]}"></div>`).join('')
      + '<div style="align-self:end"><button id="asvReset" class="small">↺ តាមប្រភេទសំឡេង</button></div>';
    el('#asvTune').querySelectorAll('[data-tune]').forEach(x => {
      x.oninput = () => { row(P, c)[x.dataset.tune] = +x.value; x.parentElement.querySelector('output').textContent = x.value; };
    });
    el('#asvReset').onclick = () => { const rr = row(P, c); TUNE.forEach(k => delete rr[k]); delete rr.style_text; drawTune(); };
  }

  /* ---------------------------------------------------------------- listen / compare */
  function takes() {
    const l = line(P, current());
    const label = t => ({ ...t, label: `${voiceLabel(t.voice)} · ${styleLabel(t.preset)}` });
    if (!V.many) return [label(l)];
    const vs = V.cv.length ? V.cv : [l.voice], ss = V.cs.length ? V.cs : [l.preset];
    return vs.flatMap(voice => ss.map(preset => label(preset === l.preset ? { ...l, voice } : { voice, preset })));
  }

  function drawTry() {
    if (!el('#asvText')) return;
    const c = current(), own = linesOf(P, c).join(' ').slice(0, 220), n = takes().length;
    el('#asvText').value = V.text[c.id] ?? (own || presets().reading?.sample?.slice(0, 120) || '');
    el('#asvCombo').textContent = V.many ? `✋ ${n} សំឡេង${n > MAX_TAKES ? ` — អតិបរមា ${MAX_TAKES}` : ''}` : takes()[0].label;
    drawJob();
  }

  function drawJob() {
    const b = el('#asvGo');
    if (!b) return;
    b.textContent = V.job ? '⏹ ឈប់' : V.many ? `🎙 បង្កើត ${Math.min(MAX_TAKES, takes().length)} សំឡេង` : '▶ ស្ដាប់សំឡេងនេះ';
    b.classList.toggle('danger', !!V.job);
    b.classList.toggle('primary', !V.job);
    b.onclick = V.job ? stop : listen;
  }

  function stop() {
    if (!V.job) return;
    V.job.stop = true;
    if (V.job.id) api(`/api/studio/script-jobs/${V.job.id}/cancel`, { method: 'POST', body: {} }).catch(() => {});
  }

  async function listen() {
    if (V.job) return;
    const text = el('#asvText').value.trim();
    if (!text) return toast('សូមវាយអត្ថបទជាមុនសិន', true);
    const cid = V.cid, list = takes().slice(0, MAX_TAKES), me = V.job = { id: null, stop: false };
    const say = (t, err) => { const x = el('#asvProg'); if (x) { x.textContent = t; x.style.color = err ? '#ff8a8a' : ''; } };
    drawJob();
    say('⏳ កំពុងចាប់ផ្តើម…');
    try {
      const st = askOtherLang(text, { ...settings(P) });  // Thai and others are asked first
      me.id = (await api('/api/studio/voice-preview', { method: 'POST', body: { text, takes: list, settings: st } })).job_id;
      if (me.stop) await api(`/api/studio/script-jobs/${me.id}/cancel`, { method: 'POST', body: {} });
      let j, misses = 0;
      for (;;) {
        await new Promise(r => setTimeout(r, 600));
        try { j = await api(`/api/studio/script-jobs/${me.id}`); misses = 0; } catch (e) { if (++misses >= 8) throw e; continue; }
        if (j.status !== 'running') break;
        say(`⏳ ${progressLine(j, j.elapsed, j.loading ? 'កំពុងផ្ទុក Model សំឡេង (លើកដំបូង ១–៣ នាទី)' : list.length > 1 ? `${j.done + 1}/${j.total}` : '')}`);
      }
      if (j.status === 'error') throw new Error(j.error);
      if (j.status === 'cancelled') return say('បានឈប់');
      V.results[cid] = j.result.takes.map(x => ({ ...x, take: list[x.i] }));
      say(`✅ រួចរាល់ (${fmtJobDur(j.elapsed)})`);
      if (cid === V.cid && isOpen()) drawResults(list.length === 1);
    } catch (e) {
      say(`បរាជ័យ: ${e.message}`, true);
    } finally { V.job = null; drawJob(); }
  }

  function drawResults(play = false) {
    const box = el('#asvResults');
    if (!box) return;
    box.innerHTML = '';
    for (const r of V.results[V.cid] || []) {
      const audio = h('audio', { controls: true, src: r.url, preload: 'none' });
      const use = h('button', { class: 'primary small' }, '✓ ប្រើសំឡេងនេះ');
      use.onclick = () => {
        const rr = row(P, current()), t = r.take;
        rr.preset = t.preset;
        if (t.style) rr.style_text = t.style; else delete rr.style_text;
        TUNE.forEach(k => { if (t[k] != null) rr[k] = t[k]; else delete rr[k]; });
        assign(t.voice);
        toast(`✓ ${current().name}: ${r.label}`);
      };
      box.append(h('div', { class: 'vres' },
        h('div', { class: 'vres-h' }, h('b', {}, r.label), h('small', { class: 'hint' }, ` ${r.duration.toFixed(1)}s`)), audio,
        h('div', { class: 'row' }, h('a', { class: 'btn', href: r.url, download: `${r.label.replace(/[\\/:*?"<>|]/g, '')}.wav` }, '⬇ WAV'), use)));
      if (play) audio.play().catch(() => {});
    }
  }

  /* ---------------------------------------------------------------- clone: a real voice for this character */
  function freeName(want) {
    const used = new Set(TV.voices.map(v => v.name.trim().toLowerCase()));
    let name = want.slice(0, 34), i = 2;
    while (used.has(name.toLowerCase())) name = `${want.slice(0, 34)} ${i++}`;
    return name;
  }
  const recSay = t => { const x = el('#asvRecState'); if (x) x.textContent = t; };

  async function useNew(c, id) {
    await loadVoices();
    const r = Object.assign(row(P, c), { voice_id: id, voice_name: voiceById(id)?.name || '', mode: 'manual' });
    if (!isOpen()) return;
    seedCompare();
    drawCast(); drawWho(); drawVoices(); drawTry();
    recSay(`✓ ${c.name} ប្រើសំឡេង "${r.voice_name}"`);
  }

  async function cloneFrom(file) {
    const c = current();
    let v = null;
    recSay('⬆ កំពុងរក្សាទុកសំឡេង...');
    try {
      const age = { child: 'child', young_adult: 'young', elderly: 'senior' }[c.age_group] || 'adult';
      // unknown: like the voice the character had until now
      const gender = ['female', 'male'].includes(c.gender) ? c.gender : voiceById(line(P, c).voice)?.gender || 'female';
      v = await api('/api/voices', { method: 'POST', body: { name: freeName(c.name || 'Voice'), gender, age, desc: '', note: 'AI Studio clone' } });
      const fd = new FormData();
      fd.append('file', file, file.name);
      await api(`/api/voices/${v.id}/upload`, { method: 'POST', body: fd });
      await useNew(c, v.id);
    } catch (e) {
      if (v) await api(`/api/voices/${v.id}`, { method: 'DELETE' }).catch(() => {});  // no half-made speaker
      recSay(`បរាជ័យ: ${e.message}`);
    }
  }

  async function cloneFromTimeline() {
    const clip = selected().find(x => (x.type === 'audio' || x.type === 'video') && mediaOf(x)?.hasAudio);
    if (!clip) return recSay('សូមជ្រើស Clip សំឡេង/វីដេអូ លើ Timeline ជាមុនសិន (បិទផ្ទាំងនេះ → ចុចលើ Clip → បើក AI Studio វិញ)');
    const c = current(), m = mediaOf(clip), start = clip.in || 0;
    recSay('⏳ កំពុងយកសំឡេងពី Timeline...');
    try {
      await saveNow();
      const end = Math.min(m.duration || 20, start + Math.min(20, clip.dur * (clip.speed || 1)));
      const r = await api(`/api/projects/${S.pid}/media-to-voices`, { method: 'POST',
        body: { items: [{ id: m.id, start, end, name: freeName(c.name || 'Voice') }], media_ids: [m.id] } });
      const id = r.created?.[0]?.id;
      if (!id) throw new Error(r.skipped?.[0]?.reason || 'មិនអាចបង្កើតសំឡេង');
      await useNew(c, id);
    } catch (e) { recSay(`បរាជ័យ: ${e.message}`); }
  }

  async function record() {
    if (V.rec) return V.rec.stop();
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } });
    } catch (e) { return recSay(`មិនអាចបើក Microphone: ${e.message}`); }
    const chunks = [], t0 = performance.now(), rec = V.rec = new MediaRecorder(stream);
    const btn = t => { const b = el('#asvRec'); if (b) { b.textContent = t; b.classList.toggle('danger', !!V.rec); } };
    const secs = () => (performance.now() - t0) / 1000;
    const tick = setInterval(() => {
      if (secs() >= 20 || !isOpen()) { if (rec.state === 'recording') rec.stop(); return; }
      recSay(`🔴 កំពុងថត ${secs().toFixed(0)}s — អានឱ្យច្បាស់ ៥–១៥ វិនាទី`);
    }, 250);
    rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    rec.onstop = () => {
      const long = secs();
      clearInterval(tick);
      stream.getTracks().forEach(t => t.stop());
      V.rec = null;
      btn('🎤 ថតសំឡេង');
      if (!isOpen()) return;  // the dialog was closed: nothing is kept
      if (long < 2.5) return recSay('ខ្លីពេក សូមថតម្តងទៀត');
      cloneFrom(new File([new Blob(chunks, { type: chunks[0]?.type || 'audio/webm' })], 'voice.webm'));
    };
    rec.start();
    btn('⏹ ឈប់ថត');
  }

  /* ---------------------------------------------------------------- whole script */
  function cleanAll() {
    const b = el('#asvClean');
    if (V.undo) {
      V.undo.forEach(([o, k, t]) => { o[k] = t; });
      V.undo = null;
      b.textContent = '🧹 Optimize អត្ថបទទាំងអស់';
      drawTry();
      return toast('↩ បានត្រឡប់អត្ថបទដើមវិញ');
    }
    const done = [];
    for (const s of P.scenes || []) {
      for (const [o, k] of [[s, 'narration'], ...(s.dialogue || []).map(d => [d, 'text'])]) {
        const old = String(o[k] || ''), now = cleanForSpeech(old).replace(/\s+/g, ' ').trim();
        // the clean-up keeps Khmer and Latin letters only: leave Chinese lines, and lines it would empty, alone
        if (!old.trim() || now === old || now.length < old.trim().length * 0.4 || /[\u3400-\u9FFF]/.test(old)) continue;
        done.push([o, k, old]);
        o[k] = now;
      }
    }
    if (!done.length) return toast('✓ អត្ថបទស្អាតរួចហើយ');
    V.undo = done;
    b.textContent = '↩ ត្រឡប់អត្ថបទដើម';
    drawTry();
    toast(`✓ សម្អាត ${done.length} បន្ទាត់`);
  }

  /** Another dialog (voice manager, dictionary) takes the place of this one; come back here when it closes. */
  async function sub(openIt) {
    const m = document.getElementById('modal');
    const back = () => window.openAiStudioStep?.('voices');
    document.querySelector('.modal-card').classList.remove('as-wide');
    const ob = new MutationObserver(async () => {
      if (!m.classList.contains('hidden')) return;
      ob.disconnect();
      await loadVoices();
      back();
    });
    ob.observe(m, { attributes: true, attributeFilter: ['class'] });
    try { await openIt(); } catch (e) { ob.disconnect(); toast(e.message, true); back(); }
  }

  return { render, line, settings, stop };
})();
