'use strict';
/* ✂ Auto highlights: a long video → the best 30–60 s moments → one short project each (captions, title,
   optional 9:16 reframe, optional MP4 export). Server: /api/projects/{pid}/highlights, /reframe, /duplicate, /export. */

const HL = { media: null, list: null, opts: { count: 5, len: '30-60', cap: 'km', shape: '1080x1920', exp: false, ai: true, title: true, capStyle: 'tiktok' } };

function hlMediaList() {
  return Object.values(S.p.media).filter(m => m.kind === 'video' && m.hasAudio && !m.gen && (m.duration || 0) >= 20);
}

function openHighlights(mediaId = null) {
  const list = hlMediaList();
  if (mediaId) HL.media = mediaId;
  if (!list.some(m => m.id === HL.media)) HL.media = list.sort((a, b) => (b.duration || 0) - (a.duration || 0))[0]?.id || null;
  if (HL.list && HL.listMedia !== HL.media) HL.list = null;
  const body = modal('<div id="hlBody"></div>');
  $('.modal-card').classList.add('tr-wide');
  HL.list ? hlRenderResults(body.querySelector('#hlBody')) : hlRenderSetup(body.querySelector('#hlBody'));
}

function hlRenderSetup(box) {
  const list = hlMediaList(), o = HL.opts;
  const langs = S.info.langs || { km: 'ខ្មែរ' };
  const opt = (v, l, sel) => `<option value="${esc(v)}" ${sel ? 'selected' : ''}>${esc(l)}</option>`;
  box.innerHTML = `<h3>✂ កាត់ Highlight អូតូ — វីដេអូវែង → វីដេអូខ្លីៗ</h3>
    <div class="hint">AI ស្ដាប់ និងមើលវីដេអូទាំងមូល → រកឈុតល្អៗ (ចំណាប់អារម្មណ៍ខ្លាំង · សំឡេងរំភើប · ប្រយោគពេញលេញ · AI អានអត្ថបទ) → វីដេអូខ្លីនីមួយៗមាន Caption + ចំណងជើង · ដំណើរការលើកុំព្យូទ័រនេះ</div>
    <label>① វីដេអូវែង</label>
    <div class="row"><select id="hlMedia" style="flex:1">${list.length ? list.map(m => opt(m.id, `🎞 ${m.name} · ${fmtDur(m.duration || 0)}`, m.id === HL.media)).join('')
      : '<option value="">— គ្មានវីដេអូ (≥20 វិនាទី មានសំឡេង) —</option>'}</select>
      <label class="btn primary">⬆ Upload វីដេអូ<input id="hlUpload" type="file" accept="video/*" hidden></label></div>
    <div class="grid2">
      <div><label>② ចំនួនវីដេអូខ្លី</label><select id="hlCount">${[2, 3, 5, 8, 10].map(n => opt(n, `${n} វីដេអូ`, n === o.count)).join('')}</select></div>
      <div><label>រយៈពេលនីមួយៗ</label><select id="hlLen">${[['15-30', '15–30 វិនាទី'], ['30-60', '30–60 វិនាទី (ណែនាំ)'], ['45-90', '45–90 វិនាទី']].map(([v, l]) => opt(v, l, v === o.len)).join('')}</select></div>
      <div><label>③ Caption ជាភាសា</label><select id="hlCap">${opt('', 'ភាសាដើម (ដូចការនិយាយ)', !o.cap)}${Object.entries(langs).map(([k, l]) => opt(k, l, k === o.cap)).join('')}</select></div>
      <div><label>④ ទម្រង់</label><select id="hlShape">${opt('', `ដូចដើម (${S.p.width}×${S.p.height})`, !o.shape)}${opt('1080x1920', '📱 9:16 TikTok/Reels/Shorts (Auto Reframe)', o.shape === '1080x1920')}${opt('1080x1080', '⬛ 1:1', o.shape === '1080x1080')}</select></div>
    </div>
    <label class="check"><input id="hlAi" type="checkbox" ${o.ai ? 'checked' : ''}> 🧠 AI អានអត្ថបទ ជ្រើសឈុត និងដាក់ចំណងជើង (Qwen2.5 · លើកដំបូងទាញយក ~6GB · មិនទាន់ល្អសម្រាប់វីដេអូនិយាយខ្មែរ)</label>
    <div id="hlProgBox" class="hidden"><div class="progress"><div id="hlBar"></div></div><div id="hlProg" class="hint"></div></div>
    <div class="modal-actions"><button id="hlClose">បិទ</button><button id="hlGo" class="primary">✂ រកឈុតល្អៗ</button></div>`;
  const q = s => box.querySelector(s);
  q('#hlClose').onclick = closeModal;
  q('#hlUpload').onchange = e => {
    const files = [...e.target.files];
    e.target.value = '';
    q('#hlProgBox').classList.remove('hidden');
    q('#hlProg').textContent = '⬆ កំពុង Upload...';
    uploadFiles(files, ms => {
      const m = ms.find(x => x.kind === 'video');
      if (m) HL.media = m.id;
      hlRenderSetup(box);
    });
  };
  q('#hlGo').onclick = async () => {
    HL.media = q('#hlMedia').value;
    Object.assign(o, { count: +q('#hlCount').value, len: q('#hlLen').value, cap: q('#hlCap').value, shape: q('#hlShape').value, ai: q('#hlAi').checked });
    if (!HL.media) return toast('សូម Upload វីដេអូវែងជាមុនសិន', true);
    const [minL, maxL] = o.len.split('-').map(Number);
    const go = q('#hlGo'), prog = q('#hlProg'), bar = q('#hlBar');
    go.disabled = true;
    q('#hlProgBox').classList.remove('hidden');
    let job;
    try {
      await saveNow();
      job = (await api(`/api/projects/${S.pid}/highlights`, { method: 'POST', body: { media: HL.media, count: o.count, min_len: minL, max_len: maxL, caption_lang: o.cap, ai: o.ai } })).job;
    } catch (e) { go.disabled = false; return toast(e.message, true, 8000); }
    const cancel = h('button', { onclick: () => api(`/api/jobs/${job}/cancel`, { method: 'POST' }) }, '⏹ បោះបង់');
    q('#hlClose').replaceWith(cancel);
    const t0 = performance.now();
    const labels = { audio: '🎧 កំពុងអានសំឡេង...', detect: '🔍 កំពុងស្គាល់ភាសា...', load: '📦 កំពុងផ្ទុក Model...', transcribe: '📝 កំពុងស្ដាប់ និងសរសេរ',
      energy: '🎭 កំពុងវាស់ថាមពលសំឡេង...', motion: '🎞 កំពុងមើលចលនារូបភាព...', ai: '🧠 AI កំពុងអានអត្ថបទ រកឈុតល្អ', titles: '🏷 កំពុងដាក់ចំណងជើង...' };
    const st = await pollJob(job, s => {
      prog.textContent = progressLine(s, (performance.now() - t0) / 1000, `${labels[s.stage] || '⏳'}${s.current && s.stage === 'ai' ? ` ${s.current}` : ''}${s.detected ? ` · ភាសា: ${langLabel(s.detected)}` : ''}`);
      bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
    });
    if (st.status !== 'done') {
      cancel.replaceWith(h('button', { onclick: closeModal }, 'បិទ'));
      go.disabled = false;
      prog.textContent = st.status === 'cancelled' ? 'បានបោះបង់' : `❌ ${st.error}`;
      return;
    }
    HL.list = st.highlights.map(x => ({ ...x, on: true }));
    HL.listMedia = HL.media;
    HL.source = st.source;
    HL.capLang = st.caption_lang;
    hlRenderResults(box);
  };
}

function hlRenderResults(box) {
  const m = S.p.media[HL.media];
  const o = HL.opts;
  box.innerHTML = `<h3>✂ ឈុតល្អៗ ${HL.list.length} — ${esc(m?.name || '')}</h3>
    <div class="hint">ពិនិត្យ ▶ · កែចំណងជើង · ដកការជ្រើសឈុតដែលមិនចង់បាន · បង្កើត = គម្រោងថ្មីមួយសម្រាប់វីដេអូខ្លីនីមួយៗ (គម្រោងនេះនៅដដែល)</div>
    <div class="hl-list">${HL.list.map((x, i) => `<div class="hl-card" data-i="${i}">
      <video preload="metadata" src="${fileUrl(m.proxy || m.file)}#t=${x.start},${x.end}" muted></video>
      <div class="hl-info">
        <label class="check"><input type="checkbox" data-on ${x.on ? 'checked' : ''}> <b>#${x.n}</b> ${fmtDur(x.start)}–${fmtDur(x.end)} · ${Math.round(x.end - x.start)}s ${x.ai ? '<span class="chip">🧠 AI ជ្រើស</span>' : ''}</label>
        <input type="text" data-title value="${esc(x.title_tr || x.title)}" placeholder="ចំណងជើង">
        <div class="hl-meter" title="ពិន្ទុ"><div style="width:${Math.max(8, Math.min(100, x.score * 22))}%"></div></div>
        <div class="hint">${x.why ? esc(x.why) + ' · ' : ''}🎭 ថាមពល ${x.parts.energy ?? '–'} · 🗣 ${Math.round((x.parts.speech ?? 0) * 100)}% និយាយ</div>
        <div class="hint hl-text">“${esc((x.rows[0]?.tr || x.rows[0]?.text || '').slice(0, 110))}…”</div>
        <button data-play>▶ មើល</button>
      </div></div>`).join('')}</div>
    <div class="row hl-out">
      <label class="check"><input id="hlTitle" type="checkbox" ${o.title ? 'checked' : ''}> 🏷 ចំណងជើងនៅខាងលើ (៣ វិនាទីដំបូង)</label>
      <label class="check"><input id="hlExp" type="checkbox" ${o.exp ? 'checked' : ''}> ⬆ Export MP4 ភ្លាមៗ</label>
      <label>✨ Caption <select id="hlCapStyle">${CAP_STYLES.map(st => `<option value="${st.id}" ${st.id === o.capStyle ? 'selected' : ''}>${esc(st.label)} — ${esc(st.desc)}</option>`).join('')}</select></label>
      <span class="hint">ទម្រង់: ${o.shape ? o.shape.replace('x', '×') : 'ដូចដើម'} · Caption: ${esc(langLabel(HL.capLang || HL.source))}</span></div>
    <div id="hlProgBox" class="hidden"><div class="progress"><div id="hlBar"></div></div><div id="hlProg" class="hint"></div></div>
    <div id="hlDone"></div>
    <div class="modal-actions"><button id="hlBack">⬅ រកម្តងទៀត</button><button id="hlClose">បិទ</button><button id="hlMake" class="primary">✨ បង្កើតវីដេអូខ្លី</button></div>`;
  const q = s => box.querySelector(s);
  box.querySelectorAll('.hl-card').forEach(card => {
    const x = HL.list[+card.dataset.i], v = card.querySelector('video');
    card.querySelector('[data-on]').onchange = e => { x.on = e.target.checked; };
    card.querySelector('[data-title]').oninput = e => { x.title_tr = e.target.value; };
    card.querySelector('[data-play]').onclick = () => {
      box.querySelectorAll('.hl-card video').forEach(o2 => { if (o2 !== v) o2.pause(); });
      if (!v.paused) return v.pause();
      v.muted = false;
      if (v.currentTime < x.start || v.currentTime >= x.end - 0.2) v.currentTime = x.start;
      v.play();
      v.ontimeupdate = () => { if (v.currentTime >= x.end) v.pause(); };
    };
  });
  q('#hlBack').onclick = () => { HL.list = null; hlRenderSetup(box); };
  q('#hlClose').onclick = () => { box.querySelectorAll('video').forEach(v => v.pause()); closeModal(); };
  q('#hlMake').onclick = () => hlMake(box);
}

/** One short project per chosen highlight. */
async function hlMake(box) {
  const q = s => box.querySelector(s);
  const pick = HL.list.filter(x => x.on);
  if (!pick.length) return toast('សូមជ្រើសយ៉ាងហោចណាស់មួយឈុត', true);
  box.querySelectorAll('video').forEach(v => v.pause());
  HL.opts.title = q('#hlTitle').checked;
  HL.opts.exp = q('#hlExp').checked;
  HL.opts.capStyle = q('#hlCapStyle').value;
  const m = S.p.media[HL.media];
  const go = q('#hlMake'), prog = q('#hlProg'), bar = q('#hlBar');
  go.disabled = true;
  q('#hlProgBox').classList.remove('hidden');
  const made = [];
  try {
    await saveNow();
    const vTrack = S.p.tracks.filter(t => t.kind === 'video').slice(-1)[0];
    const subTrack = S.p.tracks.find(t => t.kind === 'text' && t.subtitle) || S.p.tracks.find(t => t.kind === 'text');
    const titleTrack = S.p.tracks.find(t => t.kind === 'text' && t !== subTrack) || subTrack;
    const { subtitle, label, desc, ...capProps } = TEXT_PRESETS.find(p => p.subtitle);
    // 1) build every project (same size as this one for now)
    const projects = [];
    for (const x of pick) {
      const p = deep(S.p);
      p.clips = [];
      p.markers = [];
      p.media = { [m.id]: deep(m) };
      delete p.inPoint; delete p.outPoint;
      const len = +(x.end - x.start).toFixed(3);
      const v = newMediaClip(m, vTrack.id, 0);
      Object.assign(v, { in: x.start, dur: snapFrame(len), fadeIn: 0, fadeOut: 0.3 });
      p.clips.push(v);
      const lang = HL.capLang || HL.source;
      const rows = x.rows.map(r => ({ start: Math.max(0, r.start - x.start), end: Math.min(len, r.end - x.start), text: (lang !== HL.source && r.tr) || r.text }));
      const segs = (await api('/api/caption-split', { method: 'POST', body: { rows, max_chars: HL.opts.shape === '1080x1920' ? 30 : 42, lang } })).segments;
      for (const s of segs) {
        const c = newTextClip(subTrack.id, s.start, { ...deep(capProps), text: s.text });
        c.dur = Math.max(0.4, snapFrame(Math.min(len, s.end) - s.start));
        p.clips.push(c);
      }
      const title = (x.title_tr || x.title || '').trim();
      if (HL.opts.title && title) {
        const t = newTextClip(titleTrack.id, 0, { text: title, size: Math.round(S.p.height * 0.06), bold: true, box: true, boxColor: '#e0482a', boxOpacity: 0.92, y: S.p.height * 0.13, fadeIn: 0.2, fadeOut: 0.3 });
        t.dur = Math.min(3, len);
        t.hlTitle = true;
        p.clips.push(t);
      }
      p.name = `${S.p.name} · #${x.n} ${title}`.slice(0, 60);
      projects.push({ x, p, v });
    }
    // 2) one Auto Reframe job for all of them
    if (HL.opts.shape) {
      const [W, H] = HL.opts.shape.split('x').map(Number);
      const label = '📐 AI កំពុង Reframe តាមមុខមនុស្ស...';
      const reframeStarted = performance.now();
      prog.textContent = progressLine(null, 0, label);
      const items = projects.map(({ x, v }) => ({ clip: v.id, media: m.id, in: x.start, len: v.dur }));
      const job = (await api(`/api/projects/${S.pid}/reframe`, { method: 'POST', body: { items, width: W, height: H, mode: 'smooth' } })).job;
      const st = await pollJob(job, s => {
        prog.textContent = progressLine(s, (performance.now() - reframeStarted) / 1000, label);
        bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
      });
      if (st.status !== 'done') throw new Error(st.error || 'Reframe failed');
      for (const { p, v } of projects) rfApply(p, st.results.filter(r => r.clip === v.id), new Set([v.id]), W, H, 'smooth', true);
    }
    // social-video caption style on the (possibly new) picture size; the title keeps its own look
    await csPrefetchWords(projects.flatMap(({ p }) => p.clips.filter(c => c.track === subTrack.id).map(c => c.text)));
    for (const { p } of projects) {
      const titles = p.clips.filter(c => c.hlTitle);
      p.clips = p.clips.filter(c => !c.hlTitle);
      capStyleApply(p, subTrack.id, HL.opts.capStyle, { ...csDefaultsFor(p), emph: true });
      p.clips.push(...titles);
    }
    // 3) save as new projects (+ export)
    for (const [k, { x, p }] of projects.entries()) {
      prog.textContent = `${jobPct({ progress: k / projects.length })}% · 💾 កំពុងបង្កើតគម្រោង ${k + 1}/${projects.length}: ${x.title_tr || x.title}`;
      bar.style.width = `${Math.round((k / projects.length) * 100)}%`;
      const res = await api(`/api/projects/${S.pid}/duplicate`, { method: 'POST', body: { project: p, name: p.name } });
      const item = { id: res.id, name: p.name, file: null };
      if (HL.opts.exp) {
        const job = (await api(`/api/projects/${res.id}/export`, { method: 'POST', body: { project: p, options: { format: 'mp4', quality: 'high', filename: `highlight_${x.n}` } } })).job;
        const st = await pollJob(job, s => {
          prog.textContent = `⬆ Export ${k + 1}/${projects.length} · ${Math.round((s.progress || 0) * 100)}%`;
          bar.style.width = `${Math.round(((k + (s.progress || 0)) / projects.length) * 100)}%`;
        });
        item.file = st.status === 'done' ? (st.file || st.output || true) : null;
        item.err = st.status === 'done' ? null : st.error;
      }
      made.push(item);
    }
    bar.style.width = '100%';
    prog.textContent = `✅ បានបង្កើត ${made.length} វីដេអូខ្លី`;
    q('#hlDone').innerHTML = `<div class="hl-made">${made.map(it => `<div class="row"><span style="flex:1">🎬 ${esc(it.name)}${it.file ? ' · ✅ MP4' : it.err ? ` · ❌ ${esc(it.err)}` : ''}</span>
      ${it.file ? `<button data-folder="${it.id}">📂 Folder</button>` : ''}<button data-open="${it.id}">✏️ បើកកែ</button></div>`).join('')}</div>`;
    q('#hlDone').querySelectorAll('[data-open]').forEach(b => b.onclick = async () => { closeModal(); await openProject(b.dataset.open); });
    q('#hlDone').querySelectorAll('[data-folder]').forEach(b => b.onclick = () => api(`/api/projects/${b.dataset.folder}/open-folder`, { method: 'POST', body: {} }));
  } catch (e) {
    prog.textContent = `❌ ${e.message}`;
    toast(e.message, true, 8000);
  }
  go.disabled = false;
}
