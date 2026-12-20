'use strict';
/* Auto Reframe: change the picture shape (16:9 → 9:16 / 1:1 / 4:5 …) and keep people in frame.
   Server: /api/projects/{pid}/reframe (people + face points + scene cuts → camera path), /duplicate. */

const RF_SHAPES = [
  ['1080x1920', '📱 9:16 — TikTok · Reels · Shorts'],
  ['1080x1080', '⬛ 1:1 — Facebook · Instagram'],
  ['1080x1350', '▯ 4:5 — Instagram/Facebook Feed'],
  ['1920x1080', '🖥 16:9 — YouTube (ពីវីដេអូបញ្ឈរ)'],
];
const RF_MODES = [
  ['smooth', '🎥 Camera ស្ងប់ · Pan ពេលចាំបាច់ (ណែនាំ · សម្ភាសន៍/និយាយ)'],
  ['follow', '🏃 តាមជាប់ (កីឡា · ដើរ · ចលនាច្រើន)'],
  ['center', '⊡ កណ្ដាលដដែល (គ្មាន AI · លឿន)'],
];
const rfVisual = c => (c.type === 'video' || c.type === 'image') && S.p.media[c.media] && S.p.media[c.media].kind !== 'audio';

function openReframe(onlyClip = null) {
  const all = S.p.clips.filter(rfVisual);
  if (!all.length) return toast('Timeline គ្មានវីដេអូ ឬរូបភាពសម្រាប់ Reframe', true);
  const sel = onlyClip ? [onlyClip] : selected().filter(rfVisual);
  const portrait = S.p.height > S.p.width;
  const body = modal(`<h3>📐 Auto Reframe — ប្តូរទម្រង់វីដេអូ ដោយ AI តាមមុខមនុស្ស</h3>
    <div class="hint">AI រកមនុស្ស និងមុខ (RT-DETR + ViTPose) · ដឹងពេលប្តូរឈុត · Camera រលូនដូចអ្នកថតពិត · កែបានក្រោយ (Keyframe x/y)</div>
    <div class="grid2">
      <div><label>ទម្រង់ថ្មី</label><select id="rfShape">${RF_SHAPES.map(([v, l]) => `<option value="${v}" ${v === (portrait ? '1920x1080' : '1080x1920') ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div><label>ចលនា Camera</label><select id="rfMode">${RF_MODES.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></div>
    </div>
    <label class="check"><input id="rfCopy" type="checkbox" checked> 📄 បង្កើតជាគម្រោងថ្មី (រក្សាគម្រោងដើម ${S.p.width}×${S.p.height} ដដែល)</label>
    <label class="check"><input id="rfSel" type="checkbox" ${sel.length && sel.length < all.length ? 'checked' : ''} ${sel.length ? '' : 'disabled'}> តែ Clip ដែលបានជ្រើស (${sel.length}) · មិនធីក = ទាំងអស់ (${all.length})</label>
    <label class="check"><input id="rfText" type="checkbox" checked> កែទីតាំង និងទំហំអក្សរ/Caption តាមទម្រង់ថ្មី</label>
    <div id="rfProgBox" class="hidden"><div class="progress"><div id="rfBar"></div></div><div id="rfProg" class="hint"></div></div>
    <div class="modal-actions"><button id="rfClose">បិទ</button><button id="rfGo" class="primary">📐 Reframe</button></div>`);
  const q = s => body.querySelector(s);
  q('#rfClose').onclick = closeModal;
  q('#rfGo').onclick = async () => {
    const [W, H] = q('#rfShape').value.split('x').map(Number);
    const mode = q('#rfMode').value, copy = q('#rfCopy').checked, text = q('#rfText').checked;
    const clips = q('#rfSel').checked ? sel : all;
    if (W === S.p.width && H === S.p.height && mode === 'center') return toast('ទម្រង់ដូចគ្នានឹងបច្ចុប្បន្ន', true);
    q('#rfGo').disabled = true;
    q('#rfProgBox').classList.remove('hidden');
    const prog = q('#rfProg'), bar = q('#rfBar');
    let results = [];
    try {
      await saveNow();
      if (mode !== 'center') {
        const items = clips.map(c => ({ clip: c.id, media: c.media, in: c.in || 0, len: c.dur * (c.speed || 1) }));
        const job = (await api(`/api/projects/${S.pid}/reframe`, { method: 'POST', body: { items, width: W, height: H, mode } })).job;
        const close = q('#rfClose');
        close.textContent = '⏹ បោះបង់';
        close.onclick = () => api(`/api/jobs/${job}/cancel`, { method: 'POST' });
        exportPoll = setInterval(() => { }, 1e6);
        const t0 = performance.now();
        const st = await pollJob(job, s => {
          prog.textContent = progressLine(s, (performance.now() - t0) / 1000, `🔍 AI កំពុងរកមនុស្ស និងមុខ ${Math.min((s.done || 0) + 1, items.length)}/${items.length}${s.current ? ` · ${s.current}` : ''} (លើកដំបូងទាញយក Model ~0.5GB)`);
          bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
        });
        clearInterval(exportPoll); exportPoll = null;
        close.textContent = 'បិទ'; close.onclick = closeModal;
        if (st.status !== 'done') throw new Error(st.status === 'cancelled' ? 'បានបោះបង់' : st.error);
        results = st.results || [];
      }
      const ids = new Set(clips.map(c => c.id));
      if (copy) {
        const p = deep(S.p);
        rfApply(p, results, ids, W, H, mode, text);
        const shape = RF_SHAPES.find(s => s[0] === `${W}x${H}`)?.[1].split('—')[0].replace(/[^\d:]/g, '') || `${W}x${H}`;
        const res = await api(`/api/projects/${S.pid}/duplicate`, { method: 'POST', body: { project: p, name: `${S.p.name} · ${shape}` } });
        closeModal();
        await openProject(res.id);
        toast(`✅ បានបង្កើតគម្រោងថ្មី ${W}×${H} — គម្រោងដើមនៅដដែល (📁 គម្រោង)`, false, 7000);
      } else {
        commit(() => rfApply(S.p, results, ids, W, H, mode, text));
        $('#projRes').textContent = `${W}×${H}`;
        resizeStage();
        closeModal();
        toast(`✅ Reframe ${W}×${H} រួចរាល់ · Ctrl+Z = ត្រឡប់វិញ`, false, 6000);
      }
      const ppl = results.length ? Math.round(100 * results.reduce((a, r) => a + r.people, 0) / results.length) : null;
      if (ppl !== null && ppl < 30) toast(`ℹ️ រកឃើញមនុស្សតែ ${ppl}% នៃវីដេអូ — ឈុតគ្មានមនុស្សនៅកណ្ដាល (កែ x បានក្នុង Effect Controls)`, false, 8000);
    } catch (e) {
      clearInterval(exportPoll); exportPoll = null;
      q('#rfGo').disabled = false;
      prog.textContent = `❌ ${e.message}`;
      toast(e.message, true, 8000);
    }
  };
}

function rfInterp(keys, t, k) {
  if (t <= keys[0][0]) return keys[0][k];
  for (let i = 1; i < keys.length; i++) {
    if (t < keys[i][0]) {
      const a = keys[i - 1], b = keys[i], q = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
      return a[k] + (b[k] - a[k]) * q;
    }
  }
  return keys[keys.length - 1][k];
}

/** Resize the project p to W×H; visual clips fill the frame and follow the camera path of the analysis. */
function rfApply(p, results, ids, W, H, mode, text) {
  const W0 = p.width, H0 = p.height, sx = W / W0, sy = H / H0;
  const byClip = Object.fromEntries(results.map(r => [r.clip, r]));
  for (const c of p.clips) {
    const m = p.media[c.media];
    if (ids.has(c.id) && m) {
      const crop = c.crop || {};
      const cl = crop.l || 0, cr = crop.r || 0, ct = crop.t || 0, cb = crop.b || 0;
      const cw = (m.width || W0) * Math.max(0.05, 1 - cl - cr), ch = (m.height || H0) * Math.max(0.05, 1 - ct - cb);
      const sc = c.scale ?? 1;
      const pw = cw * Math.max(W / cw, H / ch) * sc, ph = ch * Math.max(W / cw, H / ch) * sc;
      c.fit = 'fill';
      if (c.kf) { delete c.kf.x; delete c.kf.y; }
      const r = byClip[c.id];
      const toX = fx => {
        const f = (fx - cl) / Math.max(0.05, 1 - cl - cr);
        const x = W / 2 + (0.5 - f) * pw;
        return pw > W ? Math.round(Math.min(pw / 2, Math.max(W - pw / 2, x))) : W / 2;
      };
      const toY = fy => {
        const f = (fy - ct) / Math.max(0.05, 1 - ct - cb);
        const y = H / 2 + (0.5 - f) * ph;
        return ph > H ? Math.round(Math.min(ph / 2, Math.max(H - ph / 2, y))) : H / 2;
      };
      if (!r || !r.keys?.length) { c.x = W / 2; c.y = H / 2; continue; }
      const sp = c.speed || 1, t0 = c.in || 0;
      // source time → clip time; one key at each end of the clip so the path is complete
      let ks = r.keys.map(([t, x, y]) => [(t - t0) / sp, x, y]).filter(k => k[0] > 0.0005 && k[0] < c.dur - 0.0005);
      ks = [[0, rfInterp(r.keys, t0, 1), rfInterp(r.keys, t0, 2)], ...ks,
        [c.dur, rfInterp(r.keys, t0 + c.dur * sp, 1), rfInterp(r.keys, t0 + c.dur * sp, 2)]];
      const xs = ks.map(k => [+k[0].toFixed(3), toX(k[1])]), ys = ks.map(k => [+k[0].toFixed(3), toY(k[2])]);
      const still = a => a.every(v => Math.abs(v[1] - a[0][1]) < 1);
      c.x = xs[0][1]; c.y = ys[0][1];
      if (!still(xs)) (c.kf ||= {}).x = rfDedupe(xs);
      if (!still(ys)) (c.kf ||= {}).y = rfDedupe(ys);
      if (c.kf && !Object.keys(c.kf).length) delete c.kf;
      if (c.kf?.x || c.kf?.y) c.kfEase = mode === 'smooth';
    } else if (c.type === 'text' && text) {
      if (c.x !== undefined) c.x *= sx;
      if (c.y !== undefined) c.y *= sy;
      if (c.kf?.x) c.kf.x = c.kf.x.map(([t, v]) => [t, v * sx]);
      if (c.kf?.y) c.kf.y = c.kf.y.map(([t, v]) => [t, v * sy]);
      // narrower picture → slightly smaller letters, but still readable on a phone
      c.size = Math.round((c.size || 52) * Math.min(1, Math.min(sx, sy) * 1.8));
    } else if (c.type !== 'audio') {
      if (c.x !== undefined) c.x *= sx;
      if (c.y !== undefined) c.y *= sy;
      if (c.kf?.x) c.kf.x = c.kf.x.map(([t, v]) => [t, v * sx]);
      if (c.kf?.y) c.kf.y = c.kf.y.map(([t, v]) => [t, v * sy]);
    }
  }
  p.width = W; p.height = H;
}

/** Drop keys that repeat the previous value twice in a row (a held position needs only its two ends). */
function rfDedupe(a) {
  return a.filter((k, i) => i === 0 || i === a.length - 1 || !(Math.abs(k[1] - a[i - 1][1]) < 0.5 && Math.abs(k[1] - a[i + 1][1]) < 0.5));
}
