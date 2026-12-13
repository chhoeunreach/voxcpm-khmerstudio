'use strict';
/* 🖼 Thumbnail: the AI picks the best frames (sharp, colourful, a clear face) and the thumbnail is drawn
   here on a canvas (the browser shapes Khmer text correctly): big title beside the face, colours, 4 layouts.
   Server: /thumb-candidates (job), /thumbnail (save to exports/), /api/word-ends (Khmer line breaks). */

const TH_SIZES = [['yt', '▶ YouTube 1280×720', 1280, 720], ['tt', '📱 TikTok / Reels 1080×1920', 1080, 1920], ['sq', '⬛ 1:1 1080×1080', 1080, 1080]];
const TH_LAYOUTS = [['side', 'អក្សរក្បែរមុខ'], ['bottom', 'អក្សរខាងក្រោម'], ['center', 'អក្សរធំកណ្តាល'], ['banner', 'ផ្ទាំងពណ៌ខាងលើ']];
const TH_THEMES = [
  { name: 'លឿង', main: '#ffffff', hl: '#ffd60a', stroke: '#000000', box: '#ffd60a', boxText: '#111111' },
  { name: 'ក្រហម', main: '#ffffff', hl: '#ff3b30', stroke: '#000000', box: '#e5302f', boxText: '#ffffff' },
  { name: 'ខៀវ', main: '#ffffff', hl: '#4fc3ff', stroke: '#06213a', box: '#1f5fd6', boxText: '#ffffff' },
  { name: 'បៃតង', main: '#ffffff', hl: '#39ff14', stroke: '#002b12', box: '#12a150', boxText: '#ffffff' },
  { name: 'ផ្កាឈូក', main: '#ffffff', hl: '#ff5ccd', stroke: '#2b0022', box: '#c2189b', boxText: '#ffffff' },
];
const TH = { cands: null, sel: 0, own: null, img: null, size: 'yt', layout: 'side', theme: 0, font: 'Kantumruy Pro',
  title: '', sub: '', zoom: 1, bright: 1.08, job: null };

async function openThumbnail() {
  await saveNow().catch(() => { });
  if (!TH.title) TH.title = S.p.name || '';
  const fonts = Object.keys(S.info.fonts || { 'Kantumruy Pro': 1 });
  const opt = (v, l, on) => `<option value="${esc(v)}" ${on ? 'selected' : ''}>${esc(l)}</option>`;
  const body = modal(`<h3>🖼 Thumbnail អូតូ</h3>
    <div class="hint">AI ជ្រើសរូបភាពល្អបំផុតពីវីដេអូ (ច្បាស់ · ពណ៌ស្រស់ · មុខមនុស្សច្បាស់) → ចំណងជើងធំក្បែរមុខ → រក្សាទុក JPG សម្រាប់ YouTube / TikTok</div>
    <div class="th-wrap">
      <div class="th-left">
        <div class="row"><b style="flex:1">① រូបភាព</b><button id="thFind">🔍 AI រករូបភាពល្អ</button>
          <label class="btn">⬆ រូបផ្ទាល់ខ្លួន<input id="thOwn" type="file" accept="image/*" hidden></label></div>
        <div id="thProg" class="hint"></div>
        <div class="th-cands" id="thCands"></div>
        <b>② ចំណងជើង</b>
        <textarea id="thTitle" rows="2" placeholder="ចំណងជើងធំ (ខ្លី ៣–៨ ពាក្យ ល្អបំផុត)">${esc(TH.title)}</textarea>
        <input id="thSub" type="text" placeholder="បន្ទាត់តូច (ស្រេចចិត្ត) ឧ. ភាគ ១ · ថ្មី!" value="${esc(TH.sub)}">
        <div class="grid2">
          <div><label>ទំហំ</label><select id="thSize">${TH_SIZES.map(([k, l]) => opt(k, l, k === TH.size)).join('')}</select></div>
          <div><label>Font</label><select id="thFont">${fonts.map(f => opt(f, fontLabel(f), f === TH.font)).join('')}</select></div>
        </div>
        <label>③ ប្លង់</label>
        <div class="vchips" id="thLayouts">${TH_LAYOUTS.map(([k, l]) => `<button data-layout="${k}" class="vchip ${k === TH.layout ? 'on' : ''}">${esc(l)}</button>`).join('')}</div>
        <label>ពណ៌</label>
        <div class="vchips" id="thThemes">${TH_THEMES.map((t, i) => `<button data-theme="${i}" class="vchip ${i === TH.theme ? 'on' : ''}"><span class="th-dot" style="background:${t.hl}"></span>${esc(t.name)}</button>`).join('')}</div>
        <div class="grid2">
          <div><label>ពង្រីក (Zoom) <span id="thZv"></span></label><input id="thZoom" type="range" min="1" max="2" step="0.05" value="${TH.zoom}"></div>
          <div><label>ពន្លឺ <span id="thBv"></span></label><input id="thBright" type="range" min="0.8" max="1.4" step="0.02" value="${TH.bright}"></div>
        </div>
      </div>
      <div class="th-right"><canvas id="thCanvas"></canvas><div id="thSaved" class="hint"></div></div>
    </div>
    <div class="modal-actions"><button id="thClose">បិទ</button><button id="thSave" class="primary">💾 រក្សាទុក Thumbnail</button></div>`);
  $('.modal-card').classList.add('tr-wide');
  const q = s => body.querySelector(s);
  const redraw = () => thDraw(q('#thCanvas'));
  q('#thClose').onclick = () => { if (TH.job) api(`/api/jobs/${TH.job}/cancel`, { method: 'POST' }).catch(() => { }); closeModal(); };
  q('#thFind').onclick = () => thFind(body, redraw);
  q('#thOwn').onchange = e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    TH.own = { url: URL.createObjectURL(f), face: null };
    TH.sel = -1;
    thPickImage(body, redraw);
  };
  q('#thTitle').oninput = e => { TH.title = e.target.value; thWords(redraw); };
  q('#thSub').oninput = e => { TH.sub = e.target.value; redraw(); };
  q('#thSize').onchange = e => { TH.size = e.target.value; redraw(); };
  q('#thFont').onchange = async e => { TH.font = e.target.value; await fontLoad(TH.font); document.fonts.load(`bold 80px "${TH.font}"`, 'កខ').finally(redraw); };
  q('#thZoom').oninput = e => { TH.zoom = +e.target.value; redraw(); };
  q('#thBright').oninput = e => { TH.bright = +e.target.value; redraw(); };
  body.querySelectorAll('[data-layout]').forEach(b => b.onclick = () => {
    TH.layout = b.dataset.layout; body.querySelectorAll('[data-layout]').forEach(x => x.classList.toggle('on', x === b)); redraw();
  });
  body.querySelectorAll('[data-theme]').forEach(b => b.onclick = () => {
    TH.theme = +b.dataset.theme; body.querySelectorAll('[data-theme]').forEach(x => x.classList.toggle('on', x === b)); redraw();
  });
  q('#thSave').onclick = () => thSave(body);
  await document.fonts.load(`bold 80px "${TH.font}"`, 'កខ').catch(() => { });
  thWords(redraw);
  if (TH.cands && TH.candsPid === S.pid) { thRenderCands(body, redraw); thPickImage(body, redraw); }
  else { TH.cands = null; TH.img = null; redraw(); thFind(body, redraw); }
}

/** Khmer line breaks for the title come from the server's word segmenter (khmer-nltk). */
function thWords(redraw) {
  const t = TH.title.replace(/\n/g, ' ');
  if (typeof csPrefetchWords === 'function' && /[ក-៿]/.test(t)) csPrefetchWords([t]).finally(redraw);
  else redraw();
}

async function thFind(body, redraw) {
  const q = s => body.querySelector(s);
  const prog = q('#thProg');
  q('#thFind').disabled = true;
  prog.textContent = '🔍 AI កំពុងមើលវីដេអូ រករូបភាពល្អ...';
  try {
    TH.job = (await api(`/api/projects/${S.pid}/thumb-candidates`, { method: 'POST', body: { keep: 8 } })).job;
    const labels = { frames: '🎞 កំពុងយករូបភាព', faces: '🙂 កំពុងរកមុខមនុស្ស', save: '💾 កំពុងរក្សាទុក' };
    const st = await pollJob(TH.job, s => { prog.textContent = `${labels[s.stage] || '⏳'} · ${Math.round((s.progress || 0) * 100)}%`; });
    TH.job = null;
    if (st.status !== 'done') throw new Error(st.status === 'cancelled' ? 'បានបោះបង់' : st.error);
    TH.cands = st.candidates; TH.candsPid = S.pid; TH.sel = 0; TH.own = null;
    prog.textContent = TH.cands.length ? `✅ ${TH.cands.length} រូបភាពល្អបំផុត (ល្អជាងគេនៅមុន) · ចុចដើម្បីជ្រើស` : 'រកមិនឃើញរូបភាព';
    thRenderCands(body, redraw);
    thPickImage(body, redraw);
  } catch (e) {
    prog.textContent = `❌ ${e.message}`;
  }
  q('#thFind').disabled = false;
}

function thRenderCands(body, redraw) {
  const box = body.querySelector('#thCands');
  box.innerHTML = (TH.cands || []).map((c, i) => `<button class="th-cand ${i === TH.sel ? 'on' : ''}" data-i="${i}" title="${fmtDur(c.t)} · ពិន្ទុ ${c.score}">
    <img src="${fileUrl(c.file)}" loading="lazy"><span>${i === 0 ? '⭐ ' : ''}${esc((c.why || []).join(' · ') || fmtDur(c.t))}</span></button>`).join('');
  box.querySelectorAll('[data-i]').forEach(b => b.onclick = () => {
    TH.sel = +b.dataset.i; TH.own = null;
    box.querySelectorAll('[data-i]').forEach(x => x.classList.toggle('on', x === b));
    thPickImage(body, redraw);
  });
}

function thPickImage(body, redraw) {
  const src = TH.sel >= 0 && TH.cands?.[TH.sel] ? { url: fileUrl(TH.cands[TH.sel].file), face: TH.cands[TH.sel].face } : TH.own;
  if (!src) return redraw();
  const img = new Image();
  img.onload = () => { TH.img = img; TH.face = src.face; redraw(); };
  img.src = src.url;
}

/** Title lines that fit maxW: breaks at spaces and Khmer word ends, at most `maxLines`. */
function thWrap(ctx, text, maxW, maxLines) {
  const flat = text.replace(/\n/g, ' ');
  const ends = typeof csWordEnds === 'function' && /[ក-៿]/.test(flat) ? csWordEnds(flat) : null;
  const pieces = [];
  let last = 0;
  for (let i = 1; i <= flat.length; i++) {
    if (i === flat.length || flat[i - 1] === ' ' || (ends && ends.has(i))) { pieces.push(flat.slice(last, i)); last = i; }
  }
  const lines = [];
  let cur = '';
  for (const p of pieces) {
    const t = cur + p;
    if (cur && ctx.measureText(t.trim()).width > maxW) { lines.push(cur.trim()); cur = p; } else cur = t;
  }
  if (cur.trim()) lines.push(cur.trim());
  return lines.length <= maxLines ? lines : null;
}

function thDraw(cv) {
  const [, , W, H] = TH_SIZES.find(s => s[0] === TH.size);
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d');
  const th = TH_THEMES[TH.theme];
  ctx.fillStyle = '#20242c'; ctx.fillRect(0, 0, W, H);
  const face = TH.face?.box;
  const fcx = face ? (face[0] + face[2]) / 2 : 0.5, fcy = face ? (face[1] + face[3]) / 2 : 0.45;
  // text goes on the side away from the face
  const textLeft = TH.layout === 'side' ? fcx >= 0.5 : true;
  if (TH.img) {
    const iw = TH.img.naturalWidth, ih = TH.img.naturalHeight;
    const k = Math.max(W / iw, H / ih) * TH.zoom;
    const dw = iw * k, dh = ih * k;
    // keep the face in view (and, beside the text, a little towards the free side)
    let tx = W / 2 - fcx * dw, ty = H * 0.42 - fcy * dh;
    if (TH.layout === 'side' && face) tx = (textLeft ? W * 0.7 : W * 0.3) - fcx * dw;
    tx = Math.min(0, Math.max(W - dw, tx)); ty = Math.min(0, Math.max(H - dh, ty));
    ctx.filter = `brightness(${TH.bright}) saturate(1.18) contrast(1.08)`;
    ctx.drawImage(TH.img, tx, ty, dw, dh);
    ctx.filter = 'none';
  }
  const text = TH.title.trim();
  const U = Math.min(W, H);
  let area;  // where the title goes: {x, y (centre), w, align}
  if (TH.layout === 'side') {
    const g = ctx.createLinearGradient(textLeft ? 0 : W, 0, textLeft ? W * 0.62 : W * 0.38, 0);
    g.addColorStop(0, 'rgba(0,0,0,0.72)'); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const wv = W > H ? W * 0.5 : W * 0.88;
    area = { x: W > H ? (textLeft ? W * 0.05 : W * 0.95) : W / 2, y: W > H ? H * 0.5 : H * 0.72, w: wv, align: W > H ? (textLeft ? 'left' : 'right') : 'center' };
  } else if (TH.layout === 'bottom') {
    const g = ctx.createLinearGradient(0, H, 0, H * 0.45);
    g.addColorStop(0, 'rgba(0,0,0,0.85)'); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    area = { x: W / 2, y: H * (W > H ? 0.76 : 0.8), w: W * 0.9, align: 'center' };
  } else if (TH.layout === 'center') {
    ctx.fillStyle = 'rgba(0,0,0,0.28)'; ctx.fillRect(0, 0, W, H);
    area = { x: W / 2, y: H * 0.5, w: W * 0.9, align: 'center' };
  } else {
    area = { x: W / 2, y: H * (W > H ? 0.16 : 0.12), w: W * 0.9, align: 'center', banner: true };
  }
  if (!text) return;
  // largest size whose lines fit (≤ 3 lines)
  let size = Math.round(U * (TH.layout === 'center' ? 0.2 : 0.16)), lines = null;
  for (; size > U * 0.05; size = Math.round(size * 0.92)) {
    ctx.font = `bold ${size}px "${TH.font}"`;
    lines = thWrap(ctx, text, area.w, 3);
    if (lines) break;
  }
  lines ||= [text];
  const lh = size * 1.32;
  const blockH = lh * lines.length;
  const sub = TH.sub.trim();
  const ss = Math.round(size * 0.42);
  const pad = size * 0.35;
  // the whole block (banner box, title, small line) stays inside the picture
  const top = area.banner ? pad * 0.6 : 0, below = sub ? ss * 1.9 : 0;
  const margin = U * 0.04;
  let y0 = area.y - (blockH + below) / 2 + lh / 2;
  y0 = Math.max(y0, margin + top + lh / 2);
  y0 = Math.min(y0, H - margin - below - (area.banner ? pad * 0.6 : 0) - blockH + lh / 2);
  if (area.banner) {
    const bw = Math.min(W, Math.max(...lines.map(l => ctx.measureText(l).width)) + pad * 4);
    ctx.fillStyle = th.box;
    ctx.fillRect(W / 2 - bw / 2, y0 - lh / 2 - pad * 0.6, bw, blockH + pad * 1.2);
  }
  ctx.textAlign = area.align; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
  lines.forEach((l, i) => {
    const y = y0 + i * lh;
    if (area.banner) { ctx.fillStyle = th.boxText; ctx.fillText(l, area.x, y); return; }
    ctx.shadowColor = 'rgba(0,0,0,0.55)'; ctx.shadowBlur = size * 0.25; ctx.shadowOffsetY = size * 0.06;
    ctx.lineWidth = size * 0.16; ctx.strokeStyle = th.stroke; ctx.strokeText(l, area.x, y);
    ctx.shadowColor = 'transparent';
    // the last line (or the only one) in the highlight colour: the eye reads it first
    ctx.fillStyle = (lines.length === 1 || i === lines.length - 1) ? th.hl : th.main;
    ctx.fillText(l, area.x, y);
  });
  if (sub) {
    ctx.font = `bold ${ss}px "${TH.font}"`;
    const sw = ctx.measureText(sub).width + ss;
    const sy = y0 + blockH - lh / 2 + (area.banner ? pad * 0.6 : 0) + ss * 1.05;
    const sx = area.align === 'left' ? area.x : area.align === 'right' ? area.x - sw : area.x - sw / 2;
    ctx.fillStyle = th.box; ctx.fillRect(sx, sy - ss * 0.7, sw, ss * 1.4);
    ctx.fillStyle = th.boxText; ctx.textAlign = 'left'; ctx.fillText(sub, sx + ss / 2, sy);
  }
}

async function thSave(body) {
  const cv = body.querySelector('#thCanvas');
  const out = body.querySelector('#thSaved');
  if (!TH.img) return toast('សូមជ្រើសរូបភាពជាមុន', true);
  const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.92));
  const [, , W, H] = TH_SIZES.find(s => s[0] === TH.size);
  const fd = new FormData();
  fd.append('file', blob, 'thumbnail.jpg');
  fd.append('name', `thumbnail_${S.p.name || 'video'}_${W}x${H}`);
  try {
    const r = await fetch(`/api/projects/${S.pid}/thumbnail`, { method: 'POST', body: fd });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || 'Save failed');
    out.innerHTML = `✅ បានរក្សាទុក (${Math.round(j.bytes / 1024)} KB${j.bytes > 2e6 ? ' · ⚠ YouTube ទទួលតែ ≤2MB' : ''}) · <a href="${j.url}" download>⬇ Download</a> · <a href="#" id="thFolder">📂 Folder</a>`;
    out.querySelector('#thFolder').onclick = e => { e.preventDefault(); api(`/api/projects/${S.pid}/open-folder`, { method: 'POST', body: {} }); };
    toast('🖼 បានរក្សាទុក Thumbnail ក្នុង exports/');
  } catch (e) { toast(e.message, true); }
}
