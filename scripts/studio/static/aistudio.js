/* AI Studio (P0) - Script Writer / Characters / Voice Assignment.
 * Additive module: uses existing api()/modal()/toast()/esc() helpers. */
(() => {
  const AS = { project: null, voices: [], busy: false, touched: new Set(), sugTimer: 0, sugSeq: 0, step: 'setup', builtFrom: null,
    out: { stock: true, captions: true, music: true } };

  function h(tag, attrs = {}, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'class') el.className = v;
      else if (k === 'html') el.innerHTML = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else el.setAttribute(k, v);
    }
    for (const c of children.flat()) {
      if (c == null) continue;
      el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    }
    return el;
  }

  function val(id) { const el = document.getElementById(id); return el ? el.value : ''; }
  function setVal(id, v) { const el = document.getElementById(id); if (el) el.value = v ?? ''; }

  async function loadVoices() {
    if (AS.voices.length) return AS.voices;
    try { AS.voices = (await api('/api/studio/voices')).voices || []; } catch { AS.voices = []; }
    return AS.voices;
  }

  function voiceOptions(selected) {
    const opts = ['<option value="">— ជ្រើសសំឡេង —</option>'];
    for (const v of AS.voices) {
      const label = `${v.name || v.id} · ${v.gender || ''} · ${v.age || ''}`.replace(/\s+·\s+·\s+/g, ' · ').trim();
      opts.push(`<option value="${esc(v.id)}" ${v.id === selected ? 'selected' : ''}>${esc(label)}</option>`);
    }
    return opts.join('');
  }

  function renderStep(active) {
    const steps = [['setup','1. Project'],['script','2. Script'],['chars','3. Characters'],['voices','4. Voices']];
    return `<div class="as-steps">${steps.map(([k,l]) => `<button class="as-step ${active===k?'on':''}" data-step="${k}">${l}</button>`).join('')}</div>`;
  }

  function ensureProject() {
    if (AS.project) return AS.project;
    AS.project = {
      name: 'AI Story Project', project_type: 'story_to_video', status: 'draft',
      config: { language: 'auto', target_audience: 'general', category: 'story', tone: 'educational', duration_sec: 60, aspect: '16:9', style: '2d_cartoon' },
      script: { title:'', topic:'', source_text:'', introduction:'', ending:'', moral_lesson:'', raw_text:'' },
      scenes: [], characters: [], voice_assignments: []
    };
    return AS.project;
  }

  function collectSetup() {
    const p = ensureProject();
    if (!document.getElementById('asName')) return p;  // another step is open: keep what was entered
    p.name = val('asName') || p.name;
    p.project_type = val('asType') || p.project_type;
    p.config = {
      language: val('asLang') || 'auto',
      target_audience: val('asAudience') || 'general',
      category: val('asCategory') || 'story',
      tone: val('asTone') || 'educational',
      duration_sec: Math.max(15, Math.min(600, parseInt(val('asDur') || '60', 10) || 60)),
      aspect: val('asAspect') || '16:9',
      style: val('asStyle') || '2d_cartoon',
    };
    p.script = p.script || {};
    p.script.title = val('asTitle');
    p.script.topic = val('asTopic');
    p.script.source_text = val('asSource');
    return p;
  }

  function open(step = 'setup') {
    ensureProject();
    const p = AS.project;
    const c = p.config || {};
    const s = p.script || {};
    const body = modal(`
      <div class="as-wrap">
        <div class="as-head">
          <h3>🤖 AI Studio <span class="hint">(P0: Script · Scenes · Characters · Voices)</span></h3>
          <div class="hint">Local workflow · no fake generation · uses existing local models when available</div>
        </div>
        ${renderStep(step)}
        <div id="asBody"></div>
        <div id="asMsg" class="hint" style="margin-top:8px;min-height:18px"></div>
        <div class="modal-actions">
          <button id="asClose">បិទ</button>
          <button id="asSave">💾 Save Project</button>
          <button id="asRun">⚡ Generate Script + Detect</button>
          <button id="asBack">← Back</button>
          <button id="asNext" class="primary">Next →</button>
        </div>
      </div>`);
    const card = document.querySelector('.modal-card');
    if (card) card.classList.add('as-wide');
    body.querySelector('#asClose').onclick = closeModal;
    body.querySelector('#asSave').onclick = saveProject;
    body.querySelector('#asRun').onclick = runGenerate;
    body.querySelector('#asBack').onclick = goBack;
    body.querySelector('#asNext').onclick = goNext;
    if (AS.busy) { setRunButton(true); msg('⏳ Still generating — progress appears here in a moment.'); }
    body.querySelectorAll('.as-step').forEach(b => b.onclick = () => {
      const p = collectSetup(), to = b.dataset.step;
      // 3 and 4 need the scenes and characters that 2 makes
      if (STEPS.indexOf(to) > 1 && !(p.scenes || []).length) return msg('⚠️ សូមបង្កើត Scene ក្នុង 2. Script ជាមុនសិន (ចុច បន្ទាប់ →)');
      goStep(to);
    });
    renderBody(step);
  }

  /* ---- suggestions from the source text ---- */
  const SUG_FIELDS = [['name', 'asName'], ['project_type', 'asType'], ['title', 'asTitle'], ['topic', 'asTopic'], ['language', 'asLang']];
  const LANG_NAMES = { km: 'ខ្មែរ', en: 'English', zh: '中文' };

  function wireSuggest(host) {
    for (const [, id] of SUG_FIELDS) {
      const el = host.querySelector('#' + id);
      if (!el) continue;
      const mark = () => { AS.touched.add(id); showChip(id, null); };
      el.addEventListener('input', mark);
      el.addEventListener('change', mark);
    }
    const src = host.querySelector('#asSource');
    if (src) src.addEventListener('input', () => {
      clearTimeout(AS.sugTimer);
      AS.sugTimer = setTimeout(() => suggest(false), 600);
    });
    const ai = host.querySelector('#asSuggestAI');
    if (ai) ai.onclick = () => suggest(true);
  }

  function showChip(id, value, label) {
    const slot = document.querySelector(`.as-sug[data-sug-for="${id}"]`);
    if (!slot) return;
    slot.innerHTML = '';
    if (value == null) return;
    const b = h('button', { type: 'button', class: 'as-sug-chip', title: 'Click to use this suggestion' }, `💡 ${label || value}`);
    b.onclick = () => { setField(id, value); AS.touched.add(id); slot.innerHTML = ''; collectSetup(); };
    slot.appendChild(b);
  }

  function setField(id, value) {
    const el = document.getElementById(id);
    if (!el) return;
    el.value = value;
    el.classList.remove('as-filled'); void el.offsetWidth; el.classList.add('as-filled');
  }

  function applySuggest(d) {
    for (const [key, id] of SUG_FIELDS) {
      const v = d[key];
      const el = document.getElementById(id);
      if (!v || !el) continue;
      const label = el.tagName === 'SELECT' ? ((Array.from(el.options).find(o => o.value === v) || {}).text || v) : v;
      const isDefault = id === 'asName' && el.value === 'AI Story Project';
      if (!AS.touched.has(id) || !el.value.trim() || isDefault) { if (el.value !== v) setField(id, v); showChip(id, null); }
      else if (el.value !== v) showChip(id, v, label);
      else showChip(id, null);
    }
    const langs = (d.languages || []).map(l => LANG_NAMES[l] || l);
    const ln = document.getElementById('asLangNote');
    if (ln) ln.textContent = langs.length ? `Detected in source: ${langs.join(' + ')}${langs.length > 1 ? ' — each part is read in its own language' : ''}` : '';
    collectSetup();
  }

  async function suggest(ai) {
    const text = val('asSource').trim();
    const note = document.getElementById('asSugNote');
    const btn = document.getElementById('asSuggestAI');
    if (!text) { if (note) note.textContent = ai ? 'Paste the source text first.' : ''; return; }
    if (ai) clearTimeout(AS.sugTimer);  // a quick suggestion still waiting would overwrite the AI's progress
    const seq = ++AS.sugSeq;
    try {
      let d;
      if (!ai) {
        d = await api('/api/studio/suggest-setup', { method: 'POST', body: { source_text: text } });
        if (seq !== AS.sugSeq) return;  // an older quick suggestion arriving late
      } else {
        if (btn) { btn.disabled = true; btn.textContent = '✨ AI is reading…'; }
        const { job_id } = await api('/api/studio/suggest-setup', { method: 'POST', body: { source_text: text, ai: true, background: true } });
        let job, misses = 0;
        for (;;) {
          await new Promise(r => setTimeout(r, 700));
          try { job = await api(`/api/studio/script-jobs/${job_id}`); misses = 0; }
          catch (e) { if (++misses >= 8) throw new Error(`Lost the AI job: ${e.message}`); continue; }
          if (seq !== AS.sugSeq) return;  // the text changed meanwhile: this answer is for old text
          if (job.status !== 'running') break;
          if (note) note.innerHTML = `<div class="as-gen as-gen-sm"><div class="as-gen-row"><span class="as-spin"></span><span>${esc(job.detail || '✨ Bionic is reading the source text…')}</span><b class="as-gen-pct">${jobPct(job)}%</b></div>
            <div class="as-gen-bar"><i style="width:${Math.max(2, jobPct(job))}%"></i></div>
            <div class="as-gen-sub"><span>⏱ ${fmtJobDur(job.elapsed || 0)}</span>${jobLeft(job, job.elapsed || 0) ? `<span>${jobLeft(job, job.elapsed || 0)}</span>` : ''}</div></div>`;
        }
        if (job.status !== 'done') throw new Error(job.error || 'AI suggestion failed');
        if (seq !== AS.sugSeq) return;
        d = job.result || {};
      }
      applySuggest(d || {});
      if (note) note.textContent = ai
        ? (d.source === 'ai' ? '✨ 100% — AI suggestions applied. Fields you typed yourself show a 💡 suggestion instead.' : 'AI was not available — suggested from the text instead.')
        : '💡 Suggested from the source text. Fields you typed yourself are kept.';
    } catch (e) {
      if (note) note.textContent = e.message || String(e);
    } finally {
      if (ai && btn) { btn.disabled = false; btn.textContent = '✨ Suggest with AI'; }
    }
  }

  function msg(t, err) {
    const el = document.getElementById('asMsg');
    if (!el) return;
    el.textContent = t || '';
    el.style.color = err ? '#ff8a8a' : '';
  }

  function renderBody(step, collect = true) {
    const p = collect ? collectSetup() : ensureProject();
    const host = document.getElementById('asBody');
    if (!host) return;
    AS.step = step;
    updateNav();

    if (step === 'setup') {
      const c = p.config;
      host.innerHTML = `
        <div class="grid2">
          <div><label>Project name</label><input id="asName" value="${esc(p.name||'')}"><div class="as-sug" data-sug-for="asName"></div></div>
          <div><label>Project type</label><select id="asType">
            ${[['story_to_video','Story to Video'],['auto_editor','Auto Video Editor (plan)'],['dubbing','Translate/Dubbing (plan)']].map(([v,l])=>`<option value="${v}" ${p.project_type===v?'selected':''}>${l}</option>`).join('')}
          </select><div class="as-sug" data-sug-for="asType"></div></div>
          <div><label>Story title</label><input id="asTitle" value="${esc(p.script.title||'')}" placeholder="ចំណងជើង / title"><div class="as-sug" data-sug-for="asTitle"></div></div>
          <div><label>Topic</label><input id="asTopic" value="${esc(p.script.topic||'')}" placeholder="ប្រធានបទ / topic"><div class="as-sug" data-sug-for="asTopic"></div></div>
        </div>
        <div class="as-src-head">
          <label for="asSource">Source text (optional)</label>
          <button type="button" id="asSuggestAI" class="as-ai-btn" title="Bionic reads the source text and suggests name, type, title and topic">✨ Suggest with AI</button>
        </div>
        <textarea id="asSource" rows="4" placeholder="Paste story/article/script... — name, type, title, topic and language are suggested from it">${esc(p.script.source_text||'')}</textarea>
        <div id="asSugNote" class="as-sug-note"></div>
        <div class="grid2">
          <div><label>Language</label><select id="asLang">${[['auto','Auto · multi-language (ខ្មែរ · English · 中文)'],['km','Khmer · ខ្មែរ'],['en','English'],['zh','Chinese · 中文']].map(([v,l])=>`<option value="${v}" ${(c.language||'auto')===v?'selected':''}>${l}</option>`).join('')}</select><div class="as-sug" data-sug-for="asLang"></div><div id="asLangNote" class="as-sug-note"></div></div>
          <div><label>Tone</label><select id="asTone">${[['educational','Educational'],['story','Story'],['news','News'],['promo','Promo/Sale'],['motivation','Motivation'],['funny','Funny'],['tips','Tips']].map(([v,l])=>`<option value="${v}" ${c.tone===v?'selected':''}>${l}</option>`).join('')}</select></div>
          <div><label>Target audience</label><input id="asAudience" value="${esc(c.target_audience||'general')}"></div>
          <div><label>Category</label><input id="asCategory" value="${esc(c.category||'story')}"></div>
          <div><label>Duration (sec)</label><input id="asDur" type="number" min="15" max="600" value="${esc(c.duration_sec||60)}"></div>
          <div><label>Aspect</label><select id="asAspect">${['16:9','9:16','1:1','4:5'].map(v=>`<option ${c.aspect===v?'selected':''}>${v}</option>`).join('')}</select></div>
          <div><label>Visual style</label><select id="asStyle">${[['2d_cartoon','2D Cartoon'],['2d_illustration','2D Illustration'],['3d','3D'],['motion_graphic','Motion Graphic'],['documentary','Documentary'],['buddhist','Buddhist illustration'],['realistic','Realistic']].map(([v,l])=>`<option value="${v}" ${c.style===v?'selected':''}>${l}</option>`).join('')}</select></div>
        </div>`;
      }

      if (step === 'setup') wireSuggest(host);

      if (step === 'script') {
        const sc = p.scenes || [];
        host.innerHTML = `
          <div class="hint">✍ Write or paste your script here and press ⚡ Generate — scenes, characters, name, title and topic are filled in for you.${p._provider ? ` Provider: <b>${esc(p._provider)}</b>` : ''}</div>
          <label>Title</label><input id="asScriptTitle" value="${esc(p.script.title||'')}" placeholder="Filled in automatically" />
          <label>Script</label><textarea id="asRaw" rows="8" placeholder="Paste or write the story / script here… (Name: line = dialogue)">${esc(p.script.raw_text||'')}</textarea>
          <div class="hint">${sc.length} scene(s) detected.</div>
          <div class="as-list">${sc.map(s => `
            <div class="as-card">
              <div class="as-card-h">#${s.number} · ${esc(s.title||'Scene')}</div>
              <div class="hint">Narration</div><div>${esc(s.narration||'')}</div>
              <div class="hint">Visual prompt</div><div>${esc(s.visual_prompt||'')}</div>
              ${s.photo_query ? `<div class="hint">🖼 Photo search: ${esc(s.photo_query)}</div>` : ''}
              <div class="hint">Camera: ${esc(s.camera_angle||'')} · Motion: ${esc(s.camera_movement||'')} · ${esc(s.duration_sec||0)}s</div>
            </div>`).join('') || '<div class="hint">No scenes yet. Click “Generate Script + Detect”.</div>'}
          </div>`;
        const titleEl = host.querySelector('#asScriptTitle');
        const rawEl = host.querySelector('#asRaw');
        if (titleEl) titleEl.oninput = () => { p.script.title = titleEl.value; AS.touched.add('asTitle'); };
        if (rawEl) rawEl.oninput = () => { p.script.raw_text = rawEl.value; AS.rawEdited = true; };
      }

      if (step === 'chars') {
        const chars = p.characters || [];
        host.innerHTML = `
          <div class="hint">Detected characters (edit basic fields, then go to Voices).</div>
          <div class="as-list">${chars.map((ch, i) => `
            <div class="as-card">
              <div class="grid2">
                <div><label>Name</label><input data-ch="${i}" data-k="name" value="${esc(ch.name||'')}"></div>
                <div><label>Role</label><select data-ch="${i}" data-k="role">${['narrator','main','supporting','antagonist','background'].map(r=>`<option value="${r}" ${ch.role===r?'selected':''}>${r}</option>`).join('')}</select></div>
                <div><label>Gender</label><select data-ch="${i}" data-k="gender">${['neutral','female','male'].map(r=>`<option value="${r}" ${ch.gender===r?'selected':''}>${r}</option>`).join('')}</select></div>
                <div><label>Age group</label><select data-ch="${i}" data-k="age_group">${['child','young_adult','adult','elderly'].map(r=>`<option value="${r}" ${ch.age_group===r?'selected':''}>${r}</option>`).join('')}</select></div>
              </div>
              <label>Description prompt</label><input data-ch="${i}" data-k="description_prompt" value="${esc(ch.description_prompt||'')}" placeholder="Consistent visual description for storyboard">
            </div>`).join('') || '<div class="hint">No characters yet. Generate script first.</div>'}
          </div>`;
        host.querySelectorAll('[data-ch]').forEach(el => {
          el.oninput = el.onchange = () => {
            const i = parseInt(el.dataset.ch, 10); const k = el.dataset.k;
            const ch = p.characters[i];
            if (!ch) return;
            ch[k] = el.value;
          };
          if (el.dataset.k === 'name') {  // a renamed character keeps its lines
            let old = el.value;
            el.onchange = () => {
              const now = el.value.trim();
              if (!now) { el.value = old; p.characters[+el.dataset.ch].name = old; return; }
              (p.scenes || []).forEach(s => (s.dialogue || []).forEach(d => { if (sameName(d.speaker, old)) d.speaker = now; }));
              p.characters[+el.dataset.ch].name = now;
              old = now;
            };
          }
        });
      }

      if (step === 'voices') {
        const chars = p.characters || [];
        const asg = p.voice_assignments || [];
        const byId = Object.fromEntries(asg.map(a => [a.character_id, a]));
        host.innerHTML = `
          <div class="row" style="margin-bottom:8px;gap:8px;align-items:center;">
            <button id="asAutoVoices" class="small">⚡ Auto assign voices</button>
            <span class="hint">Auto uses gender/age/role against the local voice library.</span>
          </div>
          <div class="as-list">${chars.map(ch => {
            const a = byId[ch.id] || {};
            return `<div class="as-card">
              <div class="as-card-h">${esc(ch.name||'Character')} <span class="hint">(${esc(ch.role||'')}, ${esc(ch.gender||'')}, ${esc(ch.age_group||'')})</span></div>
              <label>Voice</label>
              <select data-voice-for="${esc(ch.id)}">${voiceOptions(a.voice_id)}</select>
              <div class="hint">Mode: ${esc(a.mode||'auto')} · Style: ${esc(a.style||'storytelling')} · ${esc(a.voice_name||'')}</div>
            </div>`;
          }).join('') || '<div class="hint">No characters yet. Generate script first.</div>'}
          </div>
          <div class="as-out">
            ${[['stock', '🖼 Free photo for each scene'], ['captions', '💬 Captions'], ['music', '🎵 Background music']].map(([k, l]) =>
              `<label class="check"><input type="checkbox" data-out="${k}" ${AS.out[k] ? 'checked' : ''}> ${l}</label>`).join('')}
          </div>`;
        host.querySelectorAll('[data-out]').forEach(el => { el.onchange = () => { AS.out[el.dataset.out] = el.checked; }; });
        host.querySelector('#asAutoVoices').onclick = autoAssign;
        host.querySelectorAll('[data-voice-for]').forEach(el => {
          el.onchange = () => {
            const cid = el.dataset.voiceFor;
const ch = chars.find(x => x.id === cid) || {};
            const set = { voice_id: el.value, mode: 'manual', voice_name: (AS.voices.find(v => v.id === el.value) || {}).name || '' };
            const rows = p.voice_assignments ||= [];
            const row = rows.find(x => x.character_id === cid);
            if (row) Object.assign(row, set);
            else rows.push({ character_id: cid, character_name: ch.name || '', style: 'storytelling', ...set });
            msg('Voice updated (manual).');
          };
        });
      }
    }

    async function autoAssign() {
      collectSetup();
      const p = ensureProject();
      try {
        msg('Assigning voices...');
        const r = await api('/api/studio/assign-voices', { method: 'POST', body: { characters: p.characters || [], language: (p.config||{}).language || 'km' } });
        p.voice_assignments = r.voice_assignments || [];
        msg('Auto voice assignment ready.');
        renderBody('voices');
      } catch (e) { msg(e.message || String(e), true); }
    }

    const GEN_STAGES = {
      start: 'Preparing…',
      ai: { source: '🤖 AI (Bionic) is reading your story: scene titles, picture prompts, characters…', topic: '🤖 AI (Bionic) is writing the script…' },
      translate: '🌐 Translating to Khmer…',
      fix: '🛠 Re-writing sentences the translator found hard…',
      characters: '👥 Detecting characters & assigning voices…',
      cancelling: 'Cancelling…',
    };

    function genProgress(job) {
      const el = document.getElementById('asMsg');
      if (!el) return;
      const st = GEN_STAGES[job.stage];
      const label = job.detail || ((st && typeof st === 'object') ? st[job.mode] : (st || job.stage || 'Working…'));
      const pct = jobPct(job);
      const t = job.elapsed || 0;
      const left = jobLeft(job, t);
      el.style.color = '';
      el.innerHTML = `<div class="as-gen"><div class="as-gen-row"><span class="as-spin"></span><span>${esc(label)}</span><b class="as-gen-pct">${pct}%</b></div>
        <div class="as-gen-bar"><i style="width:${Math.max(2, pct)}%"></i></div>
        <div class="as-gen-sub"><span>⏱ ${fmtJobDur(t)}</span>${left ? `<span>${left}</span>` : ''}</div>
        ${job.mode === 'topic' ? '<div class="as-gen-tip">Writing from a topic takes a few minutes. Tip: paste your own story in Source text or in 2. Script — it is split into scenes right away.</div>' : ''}</div>`;
    }

    function setRunButton(running) {
      const b = document.getElementById('asRun');
      if (!b) return;
      b.textContent = running ? '■ Cancel' : (ensureProject().scenes || []).length ? '⚡ Generate again' : '⚡ Generate Script + Detect';
      b.classList.toggle('danger', running);
      b.onclick = running ? cancelGenerate : runGenerate;
      updateNav();
    }

    async function cancelGenerate() {
      if (!AS.job) return;
      try { await api(`/api/studio/script-jobs/${AS.job}/cancel`, { method: 'POST', body: {} }); } catch {}
    }

    function nothingToBuild(onScript) {
      const box = document.getElementById(onScript ? 'asRaw' : 'asSource');
      if (box) { box.focus(); box.classList.remove('as-filled'); void box.offsetWidth; box.classList.add('as-filled'); }
      msg(onScript ? '✍ Paste or write your script in the box, then press ⚡ Generate.'
                   : '✍ Paste your story in Source text (or write it in 2. Script), then press ⚡ Generate.');
    }

    async function autoFill(p, text) {
      // name / type / title / topic from the text, for every field the user did not fill in by hand
      try {
        const d = await api('/api/studio/suggest-setup', { method: 'POST', body: { source_text: text } });
        const free = id => !AS.touched.has(id);
        if (d.name && (free('asName') || !p.name || p.name === 'AI Story Project')) p.name = d.name;
        if (d.title && (free('asTitle') || !p.script.title)) p.script.title = d.title;
        if (d.topic && (free('asTopic') || !p.script.topic)) p.script.topic = d.topic;
        if (d.project_type && free('asType')) p.project_type = d.project_type;
        if (document.getElementById('asName')) {  // keep the Project step in step with p
          setVal('asName', p.name); setVal('asTitle', p.script.title); setVal('asTopic', p.script.topic); setVal('asType', p.project_type);
        }
      } catch { /* the script still builds without these */ }
    }

    async function runGenerate() {
      if (AS.busy) return;  // set before the first await: a double click starts nothing twice
      AS.busy = true;
      updateNav();
      try { await generate(); } finally { AS.busy = false; AS.job = null; setRunButton(false); }
    }

    async function generate() {
      collectSetup();
      const p = ensureProject();
      const onScript = !!document.getElementById('asRaw');
      // build from the story in step 1, or from the script written / pasted in step 2
      let source = (p.script.source_text || '').trim();
      const raw = (p.script.raw_text || '').trim();
      if (onScript && raw && (AS.rawEdited || !source)) source = raw;
      if (source && !p.script.source_text) p.script.source_text = source;
      if (!source && !(p.script.topic || p.script.title)) return nothingToBuild(onScript);
      if (source) await autoFill(p, source);
      const topic = p.script.topic || p.script.title;
      // a title the user typed is kept; otherwise the AI may suggest a better one
      const title = AS.touched.has('asTitle') ? p.script.title : '';
      try {
        const start = await api('/api/studio/generate-script', { method: 'POST', body: {
          title, topic, source_text: source,
          language: p.config.language, tone: p.config.tone, duration_sec: p.config.duration_sec,
          use_ai: true, background: true
        }});
        AS.job = start.job_id;
        setRunButton(true);
        genProgress({ stage: 'start', mode: start.mode, progress: 0.02, elapsed: 0 });
        let job, misses = 0;
        for (;;) {
          await new Promise(r => setTimeout(r, 800));
          try { job = await api(`/api/studio/script-jobs/${AS.job}`); misses = 0; }
          catch (e) { if (++misses >= 8) throw new Error(`Lost the job: ${e.message}`); continue; }
          if (job.status !== 'running') break;
          genProgress(job);
        }
        if (job.status === 'cancelled') { msg('Cancelled.'); return; }
        if (job.status === 'error') { msg(job.error || 'Script generation failed.', true); return; }
        genProgress({ ...job, progress: 1, detail: '✓ Done' });
        const r = job.result || {};
        const keepTitle = p.script.title;
        p.script = { ...p.script, ...(r.script || {}), topic, source_text: source };
        if (AS.touched.has('asTitle') && keepTitle) p.script.title = keepTitle;
        if (!AS.touched.has('asName') && p.script.title) p.name = p.script.title.slice(0, 48);
        AS.rawEdited = false;
        AS.builtFrom = source;
        p.scenes = r.scenes || [];
        p.characters = r.characters || [];
        p.voice_assignments = r.voice_assignments || [];
        p._provider = r.provider || '';
        const meta = (r.script && r.script.meta) || {};
        const how = meta.ai ? 'AI added titles, picture prompts and characters'
          : (job.mode === 'source' ? (meta.ai_error ? `AI was not available (${meta.ai_error}) — scenes from your text only` : 'scenes from your text') : `provider: ${p._provider}`);
        renderBody('script', false);
        msg(`✅ 100% · done in ${fmtJobDur(job.elapsed || 0)} — ${p.scenes.length} scenes, ${p.characters.length} characters (${how}). Check the scenes, then press បន្ទាប់ →`);
      } catch (e) {
        msg(e.message || String(e), true);
      }
    }

    async function saveProject() {
      collectSetup();
      const p = ensureProject();
      try {
        msg('Saving...');
        let saved;
        if (p.id) saved = await api(`/api/studio/projects/${encodeURIComponent(p.id)}`, { method: 'PUT', body: p });
        else saved = await api('/api/studio/projects', { method: 'POST', body: p });
        Object.assign(p, saved);  // same object: the open step keeps editing the live project
        msg(`Saved: ${saved.id}`);
        return true;
      } catch (e) { msg(e.message || String(e), true); return false; }
    }

  /* ---- step by step: 1 → 2 → 3 → 4 → video open in the editor ---- */
  const STEPS = ['setup', 'script', 'chars', 'voices'];
  const NEXT = { setup: 'បន្ទាប់: 2. Script →', script: 'បន្ទាប់: 3. Characters →', chars: 'បន្ទាប់: 4. Voices →', voices: '🎬 Open in Editor' };
  const SIZES = { '16:9': [1920, 1080], '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350] };
  const MOODS = { educational: ['corporate', 'calm'], story: ['calm', 'romantic'], news: ['corporate'], promo: ['energetic', 'happy'],
    motivation: ['epic', 'energetic'], funny: ['funny', 'happy'], tips: ['happy', 'corporate'] };

  function sameName(a, b) { return String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase(); }

  function updateNav() {
    const next = document.getElementById('asNext');
    if (!next) return;
    const p = ensureProject(), at = STEPS.indexOf(AS.step), scenes = (p.scenes || []).length;
    const ready = [scenes, scenes, scenes && (p.characters || []).length, 0];
    document.querySelectorAll('.as-step').forEach(b => {
      const i = STEPS.indexOf(b.dataset.step);
      b.classList.toggle('on', i === at);
      b.classList.toggle('done', i < at && !!ready[i]);
    });
    document.getElementById('asBack').classList.toggle('hidden', at === 0);
    const run = document.getElementById('asRun');
    run.classList.toggle('hidden', at > 1 && !AS.busy);
    if (!AS.busy) run.textContent = scenes ? '⚡ Generate again' : '⚡ Generate Script + Detect';
    next.textContent = NEXT[AS.step];
    next.disabled = AS.busy;
  }

  function goStep(step) {
    collectSetup();
    if (!AS.busy) msg('');
    renderBody(step);
    document.querySelector('.modal-card')?.scrollTo(0, 0);
  }

  function goBack() { goStep(STEPS[Math.max(0, STEPS.indexOf(AS.step) - 1)]); }

  async function goNext() {
    if (AS.busy) return;
    const p = collectSetup(), s = p.script || {};
    const source = (s.source_text || '').trim();
    if (AS.step === 'setup') {
      const changed = AS.builtFrom !== null && source && source !== AS.builtFrom;
      goStep('script');
      if (changed) AS.rawEdited = false;  // the story in step 1 is the newer one
      if (changed || (!(p.scenes || []).length && (source || (s.raw_text || '').trim() || s.topic || s.title))) await runGenerate();
    } else if (AS.step === 'script') {
      // a new or edited script becomes scenes first; Next again goes on
      if (!(p.scenes || []).length || (AS.rawEdited && (s.raw_text || '').trim())) return runGenerate();
      goStep('chars');
    } else if (AS.step === 'chars') {
      goStep('voices');
      const has = new Set((p.voice_assignments || []).map(a => a.character_id));
      if ((p.characters || []).some(c => !has.has(c.id))) await autoAssign();
    } else await openInEditor();
  }

  /** Scenes + voices -> what /api/docvideo reads: the text (one block per scene) and who says each line. */
  function videoJob(p) {
    const chars = p.characters || [];
    const voiceOf = c => ((p.voice_assignments || []).find(a => a.character_id === c?.id) || {}).voice_id || '';
    const narrator = voiceOf(chars.find(c => c.role === 'narrator'));
    const flat = t => String(t || '').replace(/\s+/g, ' ').trim();
    const blocks = [], lines = [], visuals = [];
    for (const s of p.scenes || []) {
      let rows = (s.dialogue || []).map(d => ({ voice: voiceOf(chars.find(c => sameName(c.name, d.speaker))) || narrator, text: flat(d.text) })).filter(r => r.text);
      if (!rows.length && flat(s.narration)) rows = [{ voice: narrator, text: flat(s.narration) }];
      if (!rows.length) continue;
      const title = /^scene\s*\d+$/i.test(flat(s.title)) ? '' : flat(s.title).slice(0, 70).replace(/[\s។៕.!?]+$/, '');
      blocks.push(`${title ? `${title}\n` : ''}${rows.map(r => r.text).join(' ')}`);
      lines.push(rows);
      visuals.push(flat(s.photo_query) || flat(s.visual_prompt || s.title).split(',')[0]);  // short search words; a drawing prompt is too long to find photos
    }
    const c = p.config || {}, [width, height] = SIZES[c.aspect] || SIZES['16:9'];
    return { text: blocks.join('\n\n') + '\n', options: {
      name: p.name || p.script.title || 'AI Studio', width, height, fps: 30, preset: 'reading', voice: narrator, scene_lines: lines,
      speak_numbers: true, prosody: true, verify: 2, read_titles: false, captions: AS.out.captions, cap_anim: 'karaoke',
      cap_entrance: 'pop', cap_style: 'outline', transition: 'dissolve', gap: 0.6, ken_burns: true,
      ...(AS.out.stock ? { stock: true, visuals, stock_topic: p.script.topic || p.script.title || '' } : {}),
      ...(AS.out.music ? { music: '@auto', moods: MOODS[c.tone] || [] } : {}),
    } };
  }

  async function openInEditor() {
    const p = collectSetup();
    const v = videoJob(p);
    if (!v.options.scene_lines.length) { goStep('script'); return nothingToBuild(true); }
    AS.busy = true;
    updateNav();
    const body = document.getElementById('modalBody');
    const form = [...body.children];
    const run = h('div', { id: 'asBuild' });
    let job = null, stop = false;
    const back = () => { prog.stop(); run.remove(); form.forEach(el => el.classList.remove('dv-away')); };
    const unlock = () => { clearInterval(exportPoll); exportPoll = null; AS.busy = false; updateNav(); };
    let prog;
    try {
      if (!(await saveProject())) { AS.busy = false; updateNav(); return; }  // the reason is in the message line
      await saveNow();  // the project that is open in the editor now
      form.forEach(el => el.classList.add('dv-away'));
      body.appendChild(run);
      exportPoll = setInterval(() => {}, 1e6);  // keeps the dialog open while working
      prog = dvProgress(run, ['upload', 'read', ...(AS.out.stock ? ['stock'] : []), 'tts', ...(AS.out.music ? ['music'] : []), 'save'], {
        onCancel: () => { stop = true; if (job) api(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {}); },
        onBack: back,
      });
      const fd = new FormData();
      fd.append('file', new File([v.text], 'ai-studio.txt', { type: 'text/plain' }));
      fd.append('options', JSON.stringify(v.options));
      job = (await api('/api/docvideo', { method: 'POST', body: fd })).job;
      if (stop) api(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {});
      let st, misses = 0;
      for (;;) {
        await new Promise(r => setTimeout(r, 700));
        try { st = await api(`/api/jobs/${job}`); misses = 0; }
        catch (e) { if (++misses >= 8) throw new Error(`Lost the job: ${e.message}`); continue; }
        if (st.status !== 'running') break;
        prog.update(st);
      }
      if (st.status !== 'done') { unlock(); return prog.fail(st.error || '', st.status === 'cancelled'); }
      prog.done();
      await new Promise(r => setTimeout(r, 900));
      prog.stop();
      unlock();
      closeModal();
      run.remove();
      await openProject(st.project);
      toast(`✅ វីដេអូរួចរាល់ — ពិនិត្យលើ Timeline រួចចុច Export${st.music ? ` · 🎵 ${st.music.title}${st.music.credit ? ` (Credit: ${st.music.credit})` : ''}` : ''}`, false, 8000);
    } catch (e) {
      unlock();
      if (prog && run.isConnected) prog.fail(e.message || String(e), false);
      else toast(e.message || String(e), true);
    }
  }

  async function openStudio() {
    await loadVoices();
    open('setup');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('btnAiStudio');
    if (btn) btn.addEventListener('click', () => { openStudio().catch(e => toast(e.message || String(e), true)); });

    // Premiere-like menu bar behavior
    const groups = [...document.querySelectorAll('.menu-group')];
    function closeMenus(except) {
      groups.forEach(g => { if (g !== except) g.classList.remove('open'); });
    }
    function positionDrop(g) {
      const d = g.querySelector('.menu-drop');
      if (!d) return;
      d.style.left = '0';
      d.style.right = 'auto';
      d.style.maxHeight = '';
      const gr = g.getBoundingClientRect();
      let w = d.getBoundingClientRect().width || 260;
      if (w > window.innerWidth - 16) {
        w = window.innerWidth - 16;
        d.style.width = w + 'px';
      }
      const maxLeft = window.innerWidth - w - 8;
      const desiredLeft = Math.max(8, Math.min(gr.left, maxLeft));
      d.style.left = Math.round(desiredLeft - gr.left) + 'px';
      const r = d.getBoundingClientRect();
      if (r.bottom > window.innerHeight - 8) {
        d.style.maxHeight = Math.max(120, window.innerHeight - r.top - 12) + 'px';
      }
    }
    groups.forEach(g => {
      const root = g.querySelector('.menu-root');
      if (!root) return;
      root.addEventListener('click', (e) => {
        e.preventDefault();
        const willOpen = !g.classList.contains('open');
        closeMenus();
        g.classList.toggle('open', willOpen);
        if (willOpen) positionDrop(g);
      });
      g.addEventListener('mouseenter', () => {
        if (groups.some(x => x.classList.contains('open'))) { closeMenus(); g.classList.add('open'); positionDrop(g); }
      });
    });
    window.addEventListener('resize', () => {
      const open = groups.find(g => g.classList.contains('open'));
      if (open) positionDrop(open);
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('.menu-group')) closeMenus();
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenus(); });
    document.querySelectorAll('.menu-item').forEach(item => {
      item.addEventListener('click', () => closeMenus());
    });

    // Menu items that trigger existing timeline/preview actions via their real buttons.
    document.querySelectorAll('[data-click]').forEach(item => {
      item.addEventListener('click', () => {
        const target = document.getElementById(item.dataset.click);
        if (target) target.click();
      });
    });

    // Keep quick export working (existing handlers bind to #btnExport)
    const quick = document.getElementById('btnQuickExport');
    const realExport = document.getElementById('btnExport');
    if (quick && realExport) quick.addEventListener('click', () => realExport.click());
  });
})();
