/* AI Studio (P0) - Script Writer / Characters / Voice Assignment.
 * Additive module: uses existing api()/modal()/toast()/esc() helpers. */
(() => {
  const AS = { project: null, voices: [], busy: false };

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
      config: { language: 'km', target_audience: 'general', category: 'story', tone: 'educational', duration_sec: 60, aspect: '16:9', style: '2d_cartoon' },
      script: { title:'', topic:'', source_text:'', introduction:'', ending:'', moral_lesson:'', raw_text:'' },
      scenes: [], characters: [], voice_assignments: []
    };
    return AS.project;
  }

  function collectSetup() {
    const p = ensureProject();
    p.name = val('asName') || p.name;
    p.project_type = val('asType') || p.project_type;
    p.config = {
      language: val('asLang') || 'km',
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
          <button id="asRun" class="primary">⚡ Generate Script + Detect</button>
        </div>
      </div>`);
    const card = document.querySelector('.modal-card');
    if (card) card.classList.add('as-wide');
    body.querySelector('#asClose').onclick = closeModal;
    body.querySelector('#asSave').onclick = saveProject;
    body.querySelector('#asRun').onclick = runGenerate;
    body.querySelectorAll('.as-step').forEach(b => b.onclick = () => { collectSetup(); renderBody(b.dataset.step); });
    renderBody(step);
  }

  function msg(t, err) {
    const el = document.getElementById('asMsg');
    if (!el) return;
    el.textContent = t || '';
    el.style.color = err ? '#ff8a8a' : '';
  }

  function renderBody(step) {
    const p = collectSetup();
    const host = document.getElementById('asBody');
    if (!host) return;
    document.querySelectorAll('.as-step').forEach(b => b.classList.toggle('on', b.dataset.step === step));

    if (step === 'setup') {
      const c = p.config;
      host.innerHTML = `
        <div class="grid2">
          <div><label>Project name</label><input id="asName" value="${esc(p.name||'')}"></div>
          <div><label>Project type</label><select id="asType">
            ${[['story_to_video','Story to Video'],['auto_editor','Auto Video Editor (plan)'],['dubbing','Translate/Dubbing (plan)']].map(([v,l])=>`<option value="${v}" ${p.project_type===v?'selected':''}>${l}</option>`).join('')}
          </select></div>
          <div><label>Story title</label><input id="asTitle" value="${esc(p.script.title||'')}"></div>
          <div><label>Topic</label><input id="asTopic" value="${esc(p.script.topic||'')}" placeholder="ប្រធានបទ / topic"></div>
        </div>
        <label>Source text (optional)</label><textarea id="asSource" rows="4" placeholder="Paste story/article/script...">${esc(p.script.source_text||'')}</textarea>
        <div class="grid2">
          <div><label>Language</label><select id="asLang"><option value="km" ${c.language==='km'?'selected':''}>Khmer</option><option value="en" ${c.language==='en'?'selected':''}>English</option></select></div>
          <div><label>Tone</label><select id="asTone">${[['educational','Educational'],['story','Story'],['news','News'],['promo','Promo/Sale'],['motivation','Motivation'],['funny','Funny'],['tips','Tips']].map(([v,l])=>`<option value="${v}" ${c.tone===v?'selected':''}>${l}</option>`).join('')}</select></div>
          <div><label>Target audience</label><input id="asAudience" value="${esc(c.target_audience||'general')}"></div>
          <div><label>Category</label><input id="asCategory" value="${esc(c.category||'story')}"></div>
          <div><label>Duration (sec)</label><input id="asDur" type="number" min="15" max="600" value="${esc(c.duration_sec||60)}"></div>
          <div><label>Aspect</label><select id="asAspect">${['16:9','9:16','1:1','4:5'].map(v=>`<option ${c.aspect===v?'selected':''}>${v}</option>`).join('')}</select></div>
          <div><label>Visual style</label><select id="asStyle">${[['2d_cartoon','2D Cartoon'],['2d_illustration','2D Illustration'],['3d','3D'],['motion_graphic','Motion Graphic'],['documentary','Documentary'],['buddhist','Buddhist illustration'],['realistic','Realistic']].map(([v,l])=>`<option value="${v}" ${c.style===v?'selected':''}>${l}</option>`).join('')}</select></div>
        </div>`;
      }

      if (step === 'script') {
        const sc = p.scenes || [];
        host.innerHTML = `
          <div class="hint">Generated/structured script (editable source stays in Setup). Provider: <b>${esc(p._provider||'—')}</b></div>
          <label>Title</label><input id="asScriptTitle" value="${esc(p.script.title||'')}" />
          <label>Raw script</label><textarea id="asRaw" rows="8">${esc(p.script.raw_text||'')}</textarea>
          <div class="hint">${sc.length} scene(s) detected.</div>
          <div class="as-list">${sc.map(s => `
            <div class="as-card">
              <div class="as-card-h">#${s.number} · ${esc(s.title||'Scene')}</div>
              <div class="hint">Narration</div><div>${esc(s.narration||'')}</div>
              <div class="hint">Visual prompt</div><div>${esc(s.visual_prompt||'')}</div>
              <div class="hint">Camera: ${esc(s.camera_angle||'')} · Motion: ${esc(s.camera_movement||'')} · ${esc(s.duration_sec||0)}s</div>
            </div>`).join('') || '<div class="hint">No scenes yet. Click “Generate Script + Detect”.</div>'}
          </div>`;
        const titleEl = host.querySelector('#asScriptTitle');
        const rawEl = host.querySelector('#asRaw');
        if (titleEl) titleEl.oninput = () => { p.script.title = titleEl.value; };
        if (rawEl) rawEl.oninput = () => { p.script.raw_text = rawEl.value; };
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
            if (p.characters[i]) p.characters[i][k] = el.value;
          };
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
          </div>`;
        host.querySelector('#asAutoVoices').onclick = autoAssign;
        host.querySelectorAll('[data-voice-for]').forEach(el => {
          el.onchange = () => {
            const cid = el.dataset.voiceFor;
            p.voice_assignments = (p.voice_assignments || []).map(a => a.character_id === cid ? { ...a, voice_id: el.value, mode: 'manual', voice_name: (AS.voices.find(v=>v.id===el.value)||{}).name || '' } : a);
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

    async function runGenerate() {
      collectSetup();
      const p = ensureProject();
      const topic = p.script.topic || p.script.title;
      const source = p.script.source_text || '';
      if (!topic && !source) { msg('Please enter a topic or source text first.', true); renderBody('setup'); return; }
      try {
        msg('Generating script/scenes/characters (local model if available, fallback otherwise)...');
        const r = await api('/api/studio/generate-script', { method: 'POST', body: {
          title: p.script.title, topic, source_text: source,
          language: p.config.language, tone: p.config.tone, duration_sec: p.config.duration_sec,
          use_ai: true
        }});
        p.script = { ...p.script, ...(r.script || {}), topic: topic, source_text: source };
        p.scenes = r.scenes || [];
        p.characters = r.characters || [];
        p.voice_assignments = r.voice_assignments || [];
        p._provider = r.provider || (r.script && r.script.meta && r.script.meta.provider) || '';
        msg(`Done. ${p.scenes.length} scenes, ${p.characters.length} characters. Provider: ${p._provider}`);
        renderBody('script');
      } catch (e) { msg(e.message || String(e), true); }
    }

    async function saveProject() {
      collectSetup();
      const p = ensureProject();
      try {
        msg('Saving...');
        let saved;
        if (p.id) saved = await api(`/api/studio/projects/${encodeURIComponent(p.id)}`, { method: 'PUT', body: p });
        else saved = await api('/api/studio/projects', { method: 'POST', body: p });
        AS.project = saved;
        msg(`Saved: ${saved.id}`);
      } catch (e) { msg(e.message || String(e), true); }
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
