'use strict';
/* 📦 Batch Export / Publish: many projects × many picture shapes in one go (narrower = Auto Reframe on faces,
   wider = blurred background), then AI title / description / hashtags for TikTok, YouTube and Facebook.
   Server: /api/projects, /reframe, /export, /publish-info, /open-folder. */

const BX_SHAPES = [
  ['orig', 'ដូចដើម', 0, 0], ['916', '📱 9:16 TikTok · Reels · Shorts', 1080, 1920], ['11', '⬛ 1:1 Instagram · Facebook', 1080, 1080],
  ['45', '▯ 4:5 Feed', 1080, 1350], ['169', '🖥 16:9 YouTube', 1920, 1080],
];
const BX = { pick: null, shapes: ['orig'], quality: 'high', info: true, lang: '', q: '', running: false, cancel: false, job: null };

const bxVisual = (p, c) => (c.type === 'video' || c.type === 'image') && p.media[c.media] && p.media[c.media].kind !== 'audio';

/** A copy of project p (on disk as pid) at W×H: narrower → follow faces (Auto Reframe), wider → blurred sides. */
async function bxConvert(pid, p, W, H, onTick) {
  const q = deep(p);
  const a0 = q.width / q.height, a1 = W / H;
  const vis = q.clips.filter(c => bxVisual(q, c));
  if (a1 < a0 - 0.01 && vis.length) {
    const items = vis.map(c => ({ clip: c.id, media: c.media, in: c.in || 0, len: c.dur * (c.speed || 1) }));
    const job = (await api(`/api/projects/${pid}/reframe`, { method: 'POST', body: { items, width: W, height: H, mode: 'smooth' } })).job;
    BX.job = job;
    const st = await pollJob(job, onTick);
    if (st.status !== 'done') throw new Error(st.error || 'Reframe failed');
    rfApply(q, st.results || [], new Set(vis.map(c => c.id)), W, H, 'smooth', true);
    return bxFitText(q);
  }
  // same or wider shape: scale positions; pictures that no longer cover the frame get a blurred background
  rfApply(q, [], new Set(), W, H, 'smooth', true);
  if (a1 > a0 + 0.01) for (const c of vis) {
    if (c.fit === 'fill' || !c.fit) c.fit = 'blur';
    c.x = W / 2; c.y = H / 2;
    if (c.kf) { delete c.kf.x; delete c.kf.y; }
  }
  return bxFitText(q);
}

/** Text that became wider than the new picture is made smaller (keeps a small margin). */
function bxFitText(q) {
  for (const c of q.clips) if (c.type === 'text') csFit(c, q.width * 0.92, c.capAnim === 'pop' ? CAP_POP : 1);
  return q;
}

async function openBatch() {
  let list;
  try { await saveNow(); list = await api('/api/projects'); } catch (e) { return toast(e.message, true); }
  if (!BX.pick) BX.pick = new Set([S.pid]);
  const opt = (v, l, on) => `<option value="${esc(v)}" ${on ? 'selected' : ''}>${esc(l)}</option>`;
  const langs = S.info.langs || {};
  const body = modal(`<h3>📦 Batch Export / Publish</h3>
    <div class="hint">Export គម្រោងច្រើនក្នុងពេលតែមួយ ជាទម្រង់ច្រើន (ទម្រង់តូចជាង = Auto Reframe តាមមុខមនុស្ស · ធំជាង = ផ្ទៃក្រោយព្រិល) + AI សរសេរចំណងជើង ការពិពណ៌នា និង Hashtag · គម្រោងដើមមិនប្តូរ</div>
    <div class="row"><input id="bxQ" type="text" placeholder="🔍 ស្វែងរកគម្រោង..." value="${esc(BX.q)}" style="flex:1">
      <button id="bxAll">☑ ទាំងអស់</button><button id="bxNone">☐ គ្មាន</button><button id="bxToday">📅 ថ្ងៃនេះ</button></div>
    <div class="bx-list" id="bxList"></div>
    <label>ទម្រង់ (ជ្រើសបានច្រើន)</label>
    <div class="vchips" id="bxShapes">${BX_SHAPES.map(([k, l]) => `<button data-shape="${k}" class="vchip ${BX.shapes.includes(k) ? 'on' : ''}">${esc(l)}</button>`).join('')}</div>
    <div class="grid2">
      <div><label>គុណភាព</label><select id="bxQual">${opt('high', 'ខ្ពស់ (ណែនាំ)', BX.quality === 'high')}${opt('medium', 'មធ្យម (File តូច)', BX.quality === 'medium')}${opt('small', 'តូច (ផ្ញើលឿន)', BX.quality === 'small')}</select></div>
      <div><label>ភាសាចំណងជើង / Hashtag</label><select id="bxLang">${opt('', 'ដូចភាសាវីដេអូ', !BX.lang)}${Object.entries(langs).map(([k, l]) => opt(k, l, k === BX.lang)).join('')}</select></div>
    </div>
    <label class="check"><input id="bxInfo" type="checkbox" ${BX.info ? 'checked' : ''}> 📝 AI សរសេរចំណងជើង + ការពិពណ៌នា + Hashtag (TikTok · YouTube · Facebook) + Credit ភ្លេង</label>
    <div id="bxSum" class="hint"></div>
    <div id="bxProgBox" class="hidden"><div class="progress"><div id="bxBar"></div></div><div id="bxProg" class="hint"></div></div>
    <div id="bxOut"></div>
    <div class="modal-actions"><button id="bxClose">បិទ</button><button id="bxGo" class="primary">📦 ចាប់ផ្តើម</button></div>`);
  $('.modal-card').classList.add('tr-wide');
  const q = s => body.querySelector(s);
  const day = new Date(); day.setHours(0, 0, 0, 0);
  const shown = () => list.filter(x => !BX.q || x.name.toLowerCase().includes(BX.q.toLowerCase()));
  const sum = () => {
    const n = BX.pick.size, k = BX.shapes.length;
    q('#bxSum').textContent = `${n} គម្រោង × ${k} ទម្រង់ = ${n * k} វីដេអូ${BX.info ? ` + ចំណងជើង/Hashtag ${n}` : ''}`;
    q('#bxGo').disabled = BX.running || !n || !k;
  };
  const draw = () => {
    q('#bxList').innerHTML = shown().map(x => `<label class="check bx-item"><input type="checkbox" data-pid="${x.id}" ${BX.pick.has(x.id) ? 'checked' : ''}>
      <span class="bx-name">${esc(x.name)}${x.id === S.pid ? ' <span class="chip">កំពុងបើក</span>' : ''}</span>
      <span class="hint">${x.width && x.height ? `${x.width}×${x.height}` : ''} · ${new Date(x.mtime * 1000).toLocaleString()}</span></label>`).join('') || '<div class="hint">គ្មានគម្រោង</div>';
    q('#bxList').querySelectorAll('[data-pid]').forEach(b => b.onchange = () => { b.checked ? BX.pick.add(b.dataset.pid) : BX.pick.delete(b.dataset.pid); sum(); });
    sum();
  };
  q('#bxQ').oninput = e => { BX.q = e.target.value; draw(); };
  q('#bxAll').onclick = () => { shown().forEach(x => BX.pick.add(x.id)); draw(); };
  q('#bxNone').onclick = () => { BX.pick.clear(); draw(); };
  q('#bxToday').onclick = () => { BX.pick = new Set(list.filter(x => x.mtime * 1000 >= day.getTime()).map(x => x.id)); draw(); };
  body.querySelectorAll('[data-shape]').forEach(b => b.onclick = () => {
    const k = b.dataset.shape;
    BX.shapes = BX.shapes.includes(k) ? BX.shapes.filter(x => x !== k) : [...BX.shapes, k];
    b.classList.toggle('on', BX.shapes.includes(k));
    sum();
  });
  q('#bxInfo').onchange = e => { BX.info = e.target.checked; sum(); };
  q('#bxClose').onclick = () => {
    if (BX.running) {
      BX.cancel = true;
      if (BX.job) api(`/api/jobs/${BX.job}/cancel`, { method: 'POST' }).catch(() => { });
      return;
    }
    closeModal();
  };
  q('#bxGo').onclick = () => bxRun(body, list);
  draw();
}

async function bxRun(body, list) {
  const q = s => body.querySelector(s);
  BX.quality = q('#bxQual').value; BX.lang = q('#bxLang').value;
  const pids = list.filter(x => BX.pick.has(x.id)).map(x => x.id);
  const shapes = BX_SHAPES.filter(s => BX.shapes.includes(s[0]));
  const total = pids.length * shapes.length + (BX.info ? pids.length : 0);
  BX.running = true; BX.cancel = false;
  q('#bxGo').disabled = true;
  q('#bxClose').textContent = '⏹ បោះបង់';
  q('#bxProgBox').classList.remove('hidden');
  const out = q('#bxOut');
  out.innerHTML = '<div class="bx-res"></div>';
  const res = out.querySelector('.bx-res');
  const prog = q('#bxProg'), bar = q('#bxBar');
  let done = 0, ok = 0, bad = 0;
  const step = (frac = 0) => { bar.style.width = `${Math.round(100 * (done + frac) / Math.max(1, total))}%`; };
  const t0 = performance.now();
  for (const [pi, pid] of pids.entries()) {
    if (BX.cancel) break;
    let p;
    try { p = await api(`/api/projects/${pid}`); } catch (e) { bad++; continue; }
    const row = h('div', { class: 'bx-row' }, h('b', {}, `🎬 ${p.name}`));
    const files = h('div', { class: 'bx-files' });
    row.append(files);
    res.append(row);
    for (const [k, label, W0, H0] of shapes) {
      if (BX.cancel) break;
      const W = W0 || p.width, H = H0 || p.height;
      const tag = k === 'orig' ? `${p.width}x${p.height}` : `${W}x${H}`;
      const item = h('span', { class: 'chip' }, `⏳ ${tag}`);
      files.append(item);
      prog.textContent = `${pi + 1}/${pids.length} · ${p.name} · ${label}`;
      try {
        let proj = p;
        if (W !== p.width || H !== p.height) {
          const reframeLabel = `${prog.textContent} · 📐 Reframe...`;
          const reframeStarted = performance.now();
          prog.textContent = progressLine(null, 0, reframeLabel);
          proj = await bxConvert(pid, p, W, H, s => {
            prog.textContent = progressLine(s, (performance.now() - reframeStarted) / 1000, reframeLabel);
            step((s.progress || 0) * 0.5);
          });
        }
        if (!proj.clips.some(c => c.enabled !== false)) throw new Error('Timeline ទទេ');
        const job = (await api(`/api/projects/${pid}/export`, { method: 'POST', body: { project: proj, options: { format: 'mp4', quality: BX.quality, filename: `${proj.name}_${tag}` } } })).job;
        BX.job = job;
        const st = await pollJob(job, s => { prog.textContent = `${pi + 1}/${pids.length} · ${p.name} · ${label} · ⬆ ${Math.round((s.progress || 0) * 100)}%`; step(0.5 + (s.progress || 0) * 0.5); });
        if (st.status !== 'done') throw new Error(st.status === 'cancelled' ? 'បានបោះបង់' : st.error || 'Export failed');
        item.textContent = `✅ ${tag}`;
        if (st.url) { item.title = st.output || ''; }
        ok++;
      } catch (e) {
        item.textContent = `❌ ${tag}`; item.title = e.message; item.classList.add('bad');
        bad++;
      }
      done++; step();
    }
    if (BX.info && !BX.cancel) {
      const infoLabel = `${pi + 1}/${pids.length} · ${p.name} · 📝 AI កំពុងសរសេរចំណងជើង/Hashtag...`;
      const infoStarted = performance.now();
      prog.textContent = progressLine(null, 0, infoLabel);
      try {
        const job = (await api(`/api/projects/${pid}/publish-info`, { method: 'POST', body: { project: p, lang: BX.lang, unload: pi === pids.length - 1 } })).job;
        BX.job = job;
        const st = await pollJob(job, s => {
          prog.textContent = progressLine(s, (performance.now() - infoStarted) / 1000, infoLabel);
        });
        if (st.status !== 'done') throw new Error(st.error || 'AI failed');
        row.append(bxInfoCard(st.result));
      } catch (e) {
        row.append(h('div', { class: 'hint' }, `❌ ចំណងជើង/Hashtag: ${e.message}`));
      }
      done++; step();
    }
    row.append(h('button', { onclick: () => api(`/api/projects/${pid}/open-folder`, { method: 'POST', body: {} }) }, '📂 Folder'));
  }
  BX.running = false; BX.job = null;
  bar.style.width = '100%';
  prog.textContent = `${BX.cancel ? '⏹ បានបោះបង់' : '✅ រួចរាល់'} · ${ok} វីដេអូ${bad ? ` · ❌ ${bad}` : ''} · ${Math.round((performance.now() - t0) / 1000)}s · ឯកសារនៅក្នុង Folder exports របស់គម្រោងនីមួយៗ`;
  q('#bxClose').textContent = 'បិទ';
  q('#bxGo').disabled = false;
}

/** Title / description / hashtags with a copy button per platform. */
function bxInfoCard(r) {
  const p = r.platforms;
  const box = h('div', { class: 'bx-info' });
  const blocks = [['🎵 TikTok', p.tiktok], ['▶ YouTube — ចំណងជើង', p.youtube_title], ['▶ YouTube — ការពិពណ៌នា', p.youtube_description], ['📘 Facebook', p.facebook]];
  for (const [label, text] of blocks) {
    const ta = h('textarea', { rows: Math.min(6, Math.max(1, Math.ceil(text.length / 90) + (text.match(/\n/g) || []).length)) });
    ta.value = text;
    const copy = h('button', { onclick: async () => { try { await navigator.clipboard.writeText(ta.value); } catch { ta.select(); document.execCommand('copy'); } toast(`📋 បាន Copy ${label}`); } }, '📋');
    box.append(h('div', { class: 'bx-plat' }, h('div', { class: 'bx-plat-h' }, h('b', {}, label), copy), ta));
  }
  if (r.credits?.length) box.append(h('div', { class: 'hint' }, `⚠ Credit CC BY ត្រូវបានបញ្ចូលក្នុងការពិពណ៌នា (${r.credits.length})`));
  return box;
}
