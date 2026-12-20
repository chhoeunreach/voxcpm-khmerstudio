/* 🧩 Plugins: installed packs (effects, overlays, LUTs, motion graphics), free packs, import / export.
   Pack format and HTTP API: see the team spec (resources/packs/<id>/pack.json, /api/packs...). */
const PL = { tab: 'installed', pack: 'all', kind: '', q: '', packs: null, catalog: null, form: null, jobs: {}, exportUrl: '' };
const PL_KINDS = [['', 'ទាំងអស់'], ['effect', '✨ Effect'], ['overlay', '🌟 Overlay'], ['lut', '🎨 LUT'], ['mogrt', '🔠 Motion Graphic']];
const PL_KIND_LABEL = { effect: '✨ Effect', overlay: '🌟 Overlay', lut: '🎨 LUT', mogrt: '🔠 Motion Graphic' };
const PL_LICENSES = ['CC0-1.0', 'CC-BY-4.0', 'CC-BY-SA-4.0', 'Public domain', 'Own work'];

/* ---------------------------------------------------------------- data */
async function packsLoad(force) {
  if (!PL.packs || force) PL.packs = (await api('/api/packs')).packs || [];
  return { packs: PL.packs };
}
/** "<packId>/<itemId>" → {pack, item} (null when unknown; call packsLoad() first). */
function packItem(ref) {
  const i = String(ref || '').indexOf('/');
  if (i < 0 || !PL.packs) return null;
  const pack = PL.packs.find(p => p.id === ref.slice(0, i));
  const item = pack?.items?.find(x => x.id === ref.slice(i + 1));
  return item ? { pack, item } : null;
}
async function plResolve(ref) {
  let r = packItem(ref);
  if (!r) { await packsLoad(true); r = packItem(ref); }
  if (!r) throw new Error(`រកមិនឃើញ Plugin: ${ref}`);
  return r;
}

/* ---------------------------------------------------------------- motion presets (mirror of templates.py motion_kf) */
function plRng(seed) {
  let a = (seed >>> 0) || 1;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
/** {kf, props} for a motion preset over `dur` seconds (k = intensity). */
function motionKf(name, dur, W, H, k = 1, seed = 1) {
  const z = 0.08 * k;
  if (name === 'kenburns') name = seed % 2 === 0 ? 'zoomin' : 'zoomout';
  if (name === 'zoomin') return { kf: { scale: [[0, 1], [dur, 1 + z]] }, props: {} };
  if (name === 'zoomout') return { kf: { scale: [[0, 1 + z], [dur, 1]] }, props: {} };
  if (name === 'panleft' || name === 'panright') {
    const d = W * 0.035 * k * (name === 'panright' ? 1 : -1);
    return { kf: { x: [[0, W / 2 - d], [dur, W / 2 + d]] }, props: { scale: 1 + 0.09 * k } };
  }
  if (name === 'drift') return { kf: { scale: [[0, 1.02], [dur, 1.02 + 0.05 * k]], x: [[0, W / 2 - W * 0.012 * k], [dur, W / 2 + W * 0.012 * k]] }, props: {} };
  if (name === 'punch') { const p = Math.min(0.14, dur * 0.3); return { kf: { scale: [[0, 1], [p, 1 + 0.28 * k], [dur, 1 + 0.33 * k]] }, props: {} }; }
  if (name === 'productzoom') return { kf: { scale: [[0, 1], [dur, 1 + 0.16 * k]] }, props: {} };
  if (name === 'bounce') return { kf: { scale: [[0, 1 + 0.22 * k], [0.12, 0.97], [0.24, 1 + 0.04 * k], [Math.min(dur, 0.36), 1]] }, props: {} };
  if (name === 'shake' || name === 'slam') {
    const rnd = plRng(seed + 7), amp = 16 * k * W / 1920, n = Math.floor(Math.min(dur, 0.6) / 0.05);
    const xs = [[0, W / 2]], ys = [[0, H / 2]];
    for (let i = 1; i <= n; i++) {
      const f = 1 - i / (n + 1), t = +(i * 0.05).toFixed(3);
      xs.push([t, W / 2 + (rnd() * 2 - 1) * amp * f]);
      ys.push([t, H / 2 + (rnd() * 2 - 1) * amp * f]);
    }
    const tEnd = +((n + 1) * 0.05).toFixed(3);
    xs.push([tEnd, W / 2]); ys.push([tEnd, H / 2]);
    const kf = { x: xs, y: ys };
    if (name === 'slam') { kf.scale = [[0, 1 + 0.55 * k], [Math.min(0.18, dur * 0.4), 1.06], [dur, 1.08]]; return { kf, props: {} }; }
    return { kf, props: { scale: 1 + 0.07 * k } };
  }
  return { kf: {}, props: {} };
}

/* ---------------------------------------------------------------- apply */
const plPct = v => jobPct({ progress: v > 1 ? v / 100 : v });
async function plPackMedia(ref) {
  await saveNow();
  return api(`/api/projects/${S.pid}/pack-media`, { method: 'POST', body: { ref } });
}

/** Look of an effect item on one visual clip (inside a commit). */
function plEffectOn(c, ef, lut, seed) {
  const W = S.p.width, H = S.p.height;
  if (ef.fx) c.fx = { ...FX_DEFAULT, ...ef.fx };
  if (ef.motion || ef.kfr) {
    c.kf ||= {};
    for (const k of ['x', 'y', 'scale', 'rot']) delete c.kf[k];
    if (ef.motion && !ef.kfr) {
      const { kf, props } = motionKf(ef.motion, c.dur, W, H, 1, seed);
      const dx = (+c.x || W / 2) - W / 2, dy = (+c.y || H / 2) - H / 2;  // presets move around the clip's own position
      if (kf.x) c.kf.x = kf.x.map(([t, v]) => [t, v + dx]);
      if (kf.y) c.kf.y = kf.y.map(([t, v]) => [t, v + dy]);
      if (kf.scale) c.kf.scale = kf.scale;
      if (props.scale !== undefined) c.scale = props.scale;
      else if (!kf.scale) c.scale = 1;
    } else {
      // exported look: keyframes with times as a fraction of the clip and x/y as a fraction of the frame
      for (const [k, keys] of Object.entries(ef.kfr)) {
        if (!['x', 'y', 'scale', 'rot', 'opacity'].includes(k) || !keys?.length) continue;
        c.kf[k] = keys.map(([tf, v]) => [snapFrame(tf * c.dur), k === 'x' ? v * W : k === 'y' ? v * H : v]);
      }
      c.kfEase = !!ef.kfEase;
    }
  }
  if (ef.transition) c.trans = { type: ef.transition, dur: +ef.transDur || +c.trans?.dur || 0.5 };
  if (ef.fadeIn !== undefined) c.fadeIn = +ef.fadeIn || 0;
  if (ef.fadeOut !== undefined) c.fadeOut = +ef.fadeOut || 0;
  if (lut) c.lut = lut;
}

/** Overlay clips over [s, e) on the top video track (a new "FX" track above when it is busy there). */
function plPlaceOverlay(m, item, s, e) {
  const vids = S.p.tracks.filter(t => t.kind === 'video');
  let top = vids[0];
  const busy = tr => !tr || tr.locked || S.p.clips.some(c => c.track === tr.id && c.start < e - EPS && c.start + c.dur > s + EPS);
  if (busy(top)) {
    let n = 1;
    while (S.p.tracks.some(t => t.id === `V${n}`)) n++;
    const tr = { id: `V${n}`, kind: 'video', name: 'FX' };
    S.p.tracks.splice(Math.max(0, S.p.tracks.indexOf(top)), 0, tr);
    top = tr;
  }
  const made = [];
  const piece = m.kind === 'video' && m.duration > 0.2 ? m.duration : e - s;  // tile short videos
  for (let t = s; t < e - 0.5 / fps(); t += piece) {
    const c = newMediaClip(m, top.id, t);
    c.dur = snapFrame(Math.min(piece, e - t));
    c.fit = 'fill';
    c.mute = true;
    c.volume = 0;
    if ((item.blend || m.blend) === 'screen') c.blend = 'screen';
    addClipAt(c);
    made.push(c);
  }
  return made;
}

/** Apply a pack item (effect / lut / overlay / mogrt) to the given clips — one undo step. */
async function applyPackItem(ref, clips = [], opts = {}) {
  const { pack, item } = await plResolve(ref);
  if (item.kind === 'mogrt') return insertMogrt(ref, opts.values || {}, opts.at ?? S.t);
  const vis = (clips || []).filter(c => c && isVisual(c));
  const ef = item.kind === 'effect' ? (item.effect || {}) : {};
  if ((item.kind === 'effect' || item.kind === 'lut') && !vis.length) throw new Error('សូមជ្រើស Clip វីដេអូ ឬ រូបភាព ជាមុន');
  // server work first, then one commit
  let lut = null, ovm = null, ovItem = null;
  const lutRef = item.kind === 'lut' ? ref : ef.lut ? `${pack.id}/${ef.lut}` : null;
  if (lutRef) lut = (await plPackMedia(lutRef)).lut;
  const ovRef = item.kind === 'overlay' ? ref : ef.overlay ? `${pack.id}/${ef.overlay}` : null;
  if (ovRef) {
    ovItem = (await plResolve(ovRef)).item;
    ovm = (await plPackMedia(ovRef)).media;
    ovm = Object.values(S.p.media).find(m => m.file === ovm.file) || ovm;  // same file already in the project: reuse it
  }
  let s = opts.start, e = opts.end;
  if (s === undefined || e === undefined) {
    if (vis.length) { s = Math.min(...vis.map(c => c.start)); e = Math.max(...vis.map(c => c.start + c.dur)); }
    else { s = snapFrame(S.t); e = s + 5; }
  }
  let made = [];
  commit(() => {
    if (ovm) S.p.media[ovm.id] = ovm;
    if (item.kind !== 'overlay') vis.forEach((c, i) => plEffectOn(clipById(c.id) || c, ef, lut, i + 1));
    if (ovm) made = plPlaceOverlay(ovm, ovItem, snapFrame(s), snapFrame(e));
    if (item.kind === 'overlay' && made.length) S.sel = new Set(made.map(c => c.id));
  }, { media: !!ovm });
  return { item, clips: made, lut };
}

/** Insert a motion-graphic template at time `at` with its {{key}} fields filled. */
async function insertMogrt(ref, values = {}, at = S.t) {
  const { item } = await plResolve(ref);
  if (item.kind !== 'mogrt') throw new Error('មិនមែន Motion Graphic');
  const W = S.p.width, H = S.p.height, k = Math.min(W, H) / 1080;
  const vals = {};
  for (const f of item.fields || []) vals[f.key] = values[f.key] ?? f.default ?? '';
  Object.assign(vals, values);
  const fill = s => String(s ?? '').replace(/\{\{\s*([\w-]+)\s*\}\}/g, (_, key) => vals[key] ?? '');
  const t0 = snapFrame(Math.max(0, at));
  const span = (c) => [t0 + (+c.start || 0), t0 + (+c.start || 0) + (+c.dur || item.dur || 4)];
  const made = [];
  commit(() => {
    const layers = [...new Set((item.clips || []).map(c => +c.layer || 0))].sort((a, b) => a - b);
    const trackOf = {};
    const used = new Set();
    for (const L of layers) {
      const mine = item.clips.filter(c => (+c.layer || 0) === L);
      const free = tr => !tr.locked && !tr.subtitle && !used.has(tr.id)
        && !mine.some(mc => { const [a, b] = span(mc); return S.p.clips.some(c => c.track === tr.id && c.start < b - EPS && c.start + c.dur > a + EPS); });
      // layer 0 = lowest free text track; higher layers go above it
      let tr = S.p.tracks.filter(t => t.kind === 'text').reverse().find(free);
      if (!tr) {
        let n = 1;
        while (S.p.tracks.some(t => t.id === `T${n}`)) n++;
        tr = { id: `T${n}`, kind: 'text', name: `T${n}` };
        S.p.tracks.splice(0, 0, tr);
      }
      used.add(tr.id);
      trackOf[L] = tr.id;
    }
    for (const mc of item.clips || []) {
      const props = deep(mc.props || {});
      for (const key of ['size', 'outline', 'boxPad']) if (props[key] !== undefined) props[key] = +props[key] * k;
      if (+mc.sizer > 0) props.size = +mc.sizer * Math.min(W, H);  // size as a fraction of the short side
      const kf = {};
      for (const [p, keys] of Object.entries(mc.kfr || {})) {
        if (!keys?.length) continue;
        kf[p] = keys.map(([t, v]) => [+t, p === 'x' ? v * W : p === 'y' ? v * H : +v]);
      }
      const c = newTextClip(trackOf[+mc.layer || 0], t0 + (+mc.start || 0), {
        ...props, text: fill(mc.text), x: (mc.xr ?? 0.5) * W, y: (mc.yr ?? 0.5) * H, kf, kfEase: !!mc.kfEase,
      });
      c.dur = snapFrame(Math.max(1 / fps(), +mc.dur || item.dur || 4));
      addClipAt(c);
      made.push(c);
    }
    S.sel = new Set(made.map(c => c.id));
  });
  return made;
}

/* ---------------------------------------------------------------- pack from the project */
/** Nearest motion preset for a clip's keyframes (zoom in/out, pan, drift, shake). */
function plGuessMotion(c) {
  const sk = keysOf(c, 'scale'), xk = keysOf(c, 'x'), yk = keysOf(c, 'y');
  const dir = k => (k && k.length > 1 ? Math.sign(k[k.length - 1][1] - k[0][1]) : 0);
  if ((xk?.length || 0) > 4 || (yk?.length || 0) > 4) return 'shake';
  if (xk && sk && dir(xk)) return 'drift';
  if (xk && dir(xk)) return dir(xk) > 0 ? 'panright' : 'panleft';
  if (sk && sk.length > 2 && sk[0][1] > sk[1][1]) return 'bounce';
  if (sk && dir(sk)) return dir(sk) > 0 ? (sk.length > 2 ? 'punch' : 'zoomin') : 'zoomout';
  return null;
}
const PL_SKIP = new Set(['id', 'track', 'type', 'start', 'dur', 'enabled', 'text', 'x', 'y', 'kf', 'kfEase', 'media', 'in', 'speed', 'capT0', 'capLen', 'voice', 'narr']);
/** Items made from the current selection: texts → one mogrt, a visual clip's look → effect (+ lut), images/videos → overlays. */
function plItemsFromSelection(name) {
  const W = S.p.width, H = S.p.height, k = Math.min(W, H) / 1080;
  const sel = selected(), items = [];
  const base = (name || 'pack').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'item';
  const texts = sel.filter(c => c.type === 'text');
  if (texts.length) {
    const t0 = Math.min(...texts.map(c => c.start)), t1 = Math.max(...texts.map(c => c.start + c.dur));
    // layer = order of the text tracks from the bottom up
    const order = S.p.tracks.filter(t => t.kind === 'text').reverse().map(t => t.id).filter(id => texts.some(c => c.track === id));
    const fields = [];
    const clips = texts.sort((a, b) => a.start - b.start).map((c, i) => {
      const key = `text${i + 1}`;
      fields.push({ key, label: `អត្ថបទ ${i + 1}`, default: c.text || '' });
      const props = {};
      for (const [p, v] of Object.entries(c)) if (!PL_SKIP.has(p) && v !== undefined) props[p] = deep(v);
      for (const p of ['size', 'outline', 'boxPad']) if (typeof props[p] === 'number') props[p] = +(props[p] / k).toFixed(2);
      const kfr = {};
      for (const p of KF_PROPS) {
        const keys = keysOf(c, p);
        if (keys) kfr[p] = keys.map(([t, v]) => [+t.toFixed(3), p === 'x' ? +(v / W).toFixed(4) : p === 'y' ? +(v / H).toFixed(4) : v]);
      }
      return {
        layer: order.indexOf(c.track), start: +(c.start - t0).toFixed(3), dur: +c.dur.toFixed(3), text: `{{${key}}}`, props,
        xr: +((+c.x || W / 2) / W).toFixed(4), yr: +((+c.y || H / 2) / H).toFixed(4), kfr, kfEase: !!c.kfEase,
        sizer: +((+c.size || 64) / Math.min(W, H)).toFixed(4),
      };
    });
    items.push({ id: `${base}_title`, kind: 'mogrt', name: `${name || 'Title'} · Motion`, tags: [], dur: +(t1 - t0).toFixed(3), fields, clips });
  }
  const vis = sel.filter(isVisual);
  if (vis.length) {
    const c = vis[0];
    const ef = {};
    const fx = {};
    for (const [p, v] of Object.entries(c.fx || {})) if (FX_DEFAULT[p] !== undefined && v !== FX_DEFAULT[p]) fx[p] = v;
    if (Object.keys(fx).length) ef.fx = fx;
    const kfr = {};
    for (const p of KF_PROPS) {
      const keys = keysOf(c, p);
      if (keys) kfr[p] = keys.map(([t, v]) => [+(t / c.dur).toFixed(4), p === 'x' ? +(v / W).toFixed(4) : p === 'y' ? +(v / H).toFixed(4) : v]);
    }
    if (Object.keys(kfr).length) {
      ef.kfr = kfr;  // exact keyframes (kept when the pack format allows them)
      ef.kfEase = !!c.kfEase;
      const mo = plGuessMotion(c);
      if (mo) ef.motion = mo;  // portable: the nearest motion preset
    }
    if (c.trans?.type && c.trans.type !== 'none') { ef.transition = c.trans.type; ef.transDur = c.trans.dur; }
    if (c.fadeIn) ef.fadeIn = c.fadeIn;
    if (c.fadeOut) ef.fadeOut = c.fadeOut;
    if (c.lut) {
      const lutId = `${base}_lut`;
      items.push({ id: lutId, kind: 'lut', name: `${name || 'Look'} · LUT`, tags: [], file: c.lut });
      ef.lut = lutId;
    }
    if (Object.keys(ef).length) items.push({ id: `${base}_look`, kind: 'effect', name: `${name || 'Look'} · Effect`, tags: [], effect: ef });
    const seen = new Set();
    for (const v of vis) {
      const m = mediaOf(v);
      if (!m || seen.has(m.id)) continue;
      seen.add(m.id);
      items.push({
        id: `${base}_ov${seen.size}`, kind: 'overlay', name: m.name || `Overlay ${seen.size}`, tags: [], file: m.file,
        blend: v.blend === 'screen' ? 'screen' : 'normal', alpha: !!m.alpha, duration: m.kind === 'video' ? +(m.duration || 0) : 0,
        ...(m.credit ? { credit: m.credit } : {}), ...(m.license ? { license: m.license } : {}),
      });
    }
  }
  return items;
}

/* ---------------------------------------------------------------- window */
function openPlugins(tab) {
  if (tab) PL.tab = tab;
  PL.form = null;
  const body = modal(`<h3>🧩 Plugins — Effect · Overlay · LUT · Motion Graphic</h3>
    <div class="ph-tabs pl-tabs"><button data-pltab="installed">🧩 បានដំឡើង</button><button data-pltab="free">⬇ ឥតគិតថ្លៃ</button><button data-pltab="io">📦 Import / Export</button></div>
    <div id="plPane" class="pl-pane"></div>
    <div class="modal-actions"><span id="plState" class="hint" style="margin-right:auto"></span><button id="plClose">បិទ</button></div>`);
  $('.modal-card').classList.add('tr-wide');
  const q = s => body.querySelector(s);
  q('#plClose').onclick = closeModal;
  const state = t => { const el = q('#plState'); if (el) el.textContent = t || ''; };
  const tabs = () => body.querySelectorAll('[data-pltab]').forEach(b => {
    b.classList.toggle('on', b.dataset.pltab === PL.tab);
    b.onclick = () => { PL.tab = b.dataset.pltab; PL.form = null; tabs(); draw(); };
  });
  const run = async (btn, fn) => {
    if (btn) btn.disabled = true;
    try { await fn(); } catch (e) { toast(e.message, true, 6000); } finally { if (btn && btn.isConnected) btn.disabled = false; state(''); }
  };

  /* ---- installed */
  const selVis = () => selected().filter(isVisual);
  const thumbHtml = (p, x) => {
    const isVid = x.kind === 'overlay' && /\.(webm|mp4|mov)$/i.test(x.file || '');
    const img = x.thumb_url ? `<img loading="lazy" src="${esc(x.thumb_url)}" alt="">`
      : x.kind === 'overlay' && !isVid && x.url ? `<img loading="lazy" src="${esc(x.url)}" alt="">`
        : `<div class="pl-icon">${{ effect: '✨', lut: '🎨', mogrt: '🔠', overlay: '🌟' }[x.kind] || '🧩'}</div>`;
    return `<div class="pl-thumb${x.blend === 'screen' ? ' screen' : ''}">${img}${isVid && x.url ? `<video muted loop playsinline preload="none" data-src="${esc(x.url)}"></video>` : ''}
      <span class="pl-kind">${PL_KIND_LABEL[x.kind] || x.kind}</span></div>`;
  };
  const card = (p, x) => {
    const ref = `${p.id}/${x.id}`, needSel = x.kind === 'effect' || x.kind === 'lut';
    const lic = x.license || p.license || '', credit = x.credit || p.credit || '';
    const act = needSel ? `<button class="primary" data-plapply="${esc(ref)}" ${selVis().length ? '' : 'disabled title="ជ្រើស Clip វីដេអូ/រូបភាព ជាមុន"'}>✨ ដាក់លើ Clip ដែលបានជ្រើស</button>`
      : x.kind === 'overlay' ? `<button class="primary" data-plapply="${esc(ref)}">＋ ដាក់លើ Timeline</button>`
        : `<button class="primary" data-plmogrt="${esc(ref)}">＋ ដាក់លើ Timeline…</button>`;
    return `<div class="pl-card" data-ref="${esc(ref)}">${thumbHtml(p, x)}
      <div class="pl-info"><div class="pl-name" title="${esc(x.name)}">${esc(x.name)}</div>
        <div class="pl-tags">${(x.tags || []).slice(0, 5).map(t => `<span>${esc(t)}</span>`).join('')}</div>
        <div class="hint pl-lic" title="${esc(credit)}">${esc(lic)}${credit ? ` · ${esc(credit)}` : ''}${PL.pack === 'all' ? ` · ${esc(p.name)}` : ''}</div></div>
      <div class="pl-btns">${act}</div></div>`;
  };
  const drawGrid = () => {
    const g = q('#plGrid');
    if (!g) return;
    const list = [];
    for (const p of PL.packs || []) {
      if (PL.pack !== 'all' && p.id !== PL.pack) continue;
      for (const x of p.items || []) {
        if (PL.kind && x.kind !== PL.kind) continue;
        if (!khMatch(`${x.name} ${(x.tags || []).join(' ')} ${x.kind} ${p.name}`, PL.q, drawGrid)) continue;
        list.push([p, x]);
      }
    }
    g.innerHTML = list.length ? list.map(([p, x]) => card(p, x)).join('')
      : `<div class="hint" style="padding:20px">${PL.packs?.length ? 'រកមិនឃើញ — សាកពាក្យផ្សេង ឬ ប្រភេទផ្សេង' : 'មិនទាន់មាន Pack — ទៅ “⬇ ឥតគិតថ្លៃ”'}</div>`;
    g.querySelectorAll('.pl-card').forEach(cd => {
      const v = cd.querySelector('video');
      if (!v) return;
      cd.onmouseenter = () => { if (!v.src) v.src = v.dataset.src; v.classList.add('on'); v.play().catch(() => {}); };
      cd.onmouseleave = () => { v.pause(); v.classList.remove('on'); };
    });
    g.querySelectorAll('[data-plapply]').forEach(b => b.onclick = () => run(b, async () => {
      state('⏳ កំពុងដាក់...');
      const ref = b.dataset.plapply, { item } = packItem(ref);
      const r = await applyPackItem(ref, selVis());
      toast(item.kind === 'overlay' ? `✅ Overlay “${item.name}” — ${r.clips.length} Clip${item.credit ? ` · Credit: ${item.credit}` : ''}` : `✅ ${item.name} → ${selVis().length} Clip`);
    }));
    g.querySelectorAll('[data-plmogrt]').forEach(b => b.onclick = () => { PL.form = b.dataset.plmogrt; draw(); });
  };
  const drawForm = () => {
    const r = packItem(PL.form);
    if (!r) { PL.form = null; return draw(); }
    const { item } = r;
    q('#plPane').innerHTML = `<div class="pl-form"><h4>🔠 ${esc(item.name)} <span class="hint">· ${(+item.dur || 0).toFixed(1)}s · ដាក់ត្រង់ Playhead ${tc(S.t)}</span></h4>
      ${(item.fields || []).map(f => `<label class="pl-field"><span>${esc(f.label || f.key)}</span>
        ${String(f.default || '').length > 40 || String(f.default || '').includes('\n') ? `<textarea data-fk="${esc(f.key)}" rows="2">${esc(f.default || '')}</textarea>` : `<input type="text" data-fk="${esc(f.key)}" value="${esc(f.default || '')}">`}</label>`).join('')
      || '<div class="hint">Template នេះគ្មានអត្ថបទត្រូវបំពេញ</div>'}
      <div class="modal-actions"><button id="plBack">← ត្រឡប់</button><button id="plIns" class="primary">＋ ដាក់លើ Timeline</button></div></div>`;
    q('#plBack').onclick = () => { PL.form = null; draw(); };
    q('#plIns').onclick = () => run(q('#plIns'), async () => {
      const vals = {};
      q('#plPane').querySelectorAll('[data-fk]').forEach(el => { vals[el.dataset.fk] = el.value; });
      const made = await insertMogrt(PL.form, vals, S.t);
      toast(`✅ ${item.name} — ${made.length} Clip អក្សរ`);
      PL.form = null;
      draw();
    });
  };
  const drawInstalled = async () => {
    const pane = q('#plPane');
    if (!PL.packs) {
      pane.innerHTML = '<div class="hint" style="padding:20px">⏳</div>';
      try { await packsLoad(); } catch (e) { pane.innerHTML = `<div class="hint" style="padding:20px">⚠ ${esc(e.message)}</div>`; return; }
    }
    if (PL.form) return drawForm();
    if (PL.pack !== 'all' && !PL.packs.some(p => p.id === PL.pack)) PL.pack = 'all';
    const nSel = selVis().length;
    pane.innerHTML = `<div class="row pl-bar">
        <select id="plPack"><option value="all">📦 Pack ទាំងអស់</option>${PL.packs.map(p => `<option value="${esc(p.id)}"${PL.pack === p.id ? ' selected' : ''}>${esc(p.name)} (${p.items?.length || 0})</option>`).join('')}</select>
        <input id="plQ" type="text" placeholder="🔍 ស្វែងរក (ឧ. warm, ភ្លើង, news, សប្បាយ)" value="${esc(PL.q)}">
      </div>
      <div class="vchips pl-chips">${PL_KINDS.map(([k, l]) => `<button class="vchip${PL.kind === k ? ' on' : ''}" data-plkind="${k}">${l}</button>`).join('')}
        <span class="hint pl-selinfo">${nSel ? `✔ បានជ្រើស ${nSel} Clip រូបភាព/វីដេអូ` : 'ជ្រើស Clip លើ Timeline ដើម្បីដាក់ Effect / LUT'}</span></div>
      <div id="plGrid" class="pl-grid"></div>`;
    q('#plPack').onchange = e => { PL.pack = e.target.value; drawGrid(); };
    q('#plQ').oninput = e => { PL.q = e.target.value; drawGrid(); };
    pane.querySelectorAll('[data-plkind]').forEach(b => b.onclick = () => {
      PL.kind = b.dataset.plkind;
      pane.querySelectorAll('[data-plkind]').forEach(x => x.classList.toggle('on', x === b));
      drawGrid();
    });
    drawGrid();
  };

  /* ---- free packs */
  const pollJob = (id, job) => new Promise(resolve => {
    const tick = async () => {
      let st;
      try { st = await api(`/api/jobs/${job}`); } catch { return setTimeout(tick, 1500); }
      if (!st) return setTimeout(tick, 1500);
      PL.jobs[id] = { job, ...st };
      const bar = q(`[data-plprog="${CSS.escape(id)}"]`);
      if (bar) {
        bar.querySelector('i').style.width = `${plPct(st.progress)}%`;
        bar.querySelector('span').textContent = [`${plPct(st.progress)}%`, st.stage || st.status].filter(Boolean).join(' · ');
      }
      if (st.status === 'running' || st.status === 'queued') return setTimeout(tick, 1000);
      resolve(st);
    };
    tick();
  });
  const drawFree = async () => {
    const pane = q('#plPane');
    pane.innerHTML = '<div class="hint" style="padding:20px">⏳</div>';
    try {
      [PL.catalog] = await Promise.all([api('/api/packs/catalog').then(r => r.catalog || []), packsLoad()]);
    } catch (e) { pane.innerHTML = `<div class="hint" style="padding:20px">⚠ ${esc(e.message)}</div>`; return; }
    const builtin = (PL.packs || []).filter(p => p.source === 'builtin');
    const row = (x, isBuiltin) => {
      const job = PL.jobs[x.id], busy = job && (job.status === 'running' || job.status === 'queued');
      const nItems = Array.isArray(x.items) ? x.items.length : +x.items || 0;
      return `<div class="pl-cat${x.installed || isBuiltin ? ' have' : ''}">
        <div class="pl-cat-main"><b>${esc(x.name)}</b>${isBuiltin ? ' <span class="pl-badge">Builtin</span>' : ''}
          <div class="hint">${esc(x.desc || '')}</div>
          <div class="hint">⚖ ${esc(x.license || '')}${x.credit ? ` · ${esc(x.credit)}` : ''} · ${nItems} items${x.size_mb ? ` · ${(+x.size_mb).toFixed(1)} MB` : ''}</div>
          ${busy ? `<div class="pl-prog" data-plprog="${esc(x.id)}"><i style="width:${plPct(job.progress)}%"></i><span>${plPct(job.progress)}%${job.stage ? ` · ${esc(job.stage)}` : ''}</span></div>` : ''}</div>
        <div>${isBuiltin ? '<span class="hint">✓ មានស្រាប់</span>' : x.installed ? '<span class="hint">✓ បានដំឡើង</span>'
          : `<button class="primary" data-plinst="${esc(x.id)}" ${busy ? 'disabled' : ''}>⬇ ដំឡើង</button>`}</div></div>`;
    };
    pane.innerHTML = `<div class="hint">Pack ឥតគិតថ្លៃ (CC0 / Public domain / CC BY — Credit បង្ហាញក្នុង Export អូតូ)។ ទាញយកម្តង ប្រើក្រៅបណ្ដាញបាន។</div>
      <div class="pl-cats">${builtin.map(p => row({ ...p, desc: p.desc || 'Effect · Overlay · LUT · Motion Graphic' }, true)).join('')}
      ${PL.catalog.map(x => row(x, false)).join('') || '<div class="hint" style="padding:12px">Catalog ទទេ</div>'}</div>`;
    pane.querySelectorAll('[data-plinst]').forEach(b => b.onclick = () => run(b, async () => {
      const id = b.dataset.plinst;
      const { job } = await api('/api/packs/install', { method: 'POST', body: { id } });
      PL.jobs[id] = { job, status: 'running', progress: 0, stage: 'start' };
      if (PL.tab === 'free') drawFree();
      const st = await pollJob(id, job);
      if (st.status === 'done') { toast('✅ បានដំឡើង Pack'); await packsLoad(true); } else toast(`⚠ ${st.error || st.stage || st.status}`, true, 7000);
      delete PL.jobs[id];
      if (PL.tab === 'free' && q('#plPane')) drawFree();
    }));
  };

  /* ---- import / export */
  const drawIO = async () => {
    const pane = q('#plPane');
    pane.innerHTML = '<div class="hint" style="padding:20px">⏳</div>';
    try { await packsLoad(); } catch (e) { pane.innerHTML = `<div class="hint" style="padding:20px">⚠ ${esc(e.message)}</div>`; return; }
    const preview = plItemsFromSelection('x');
    const cnt = k => preview.filter(i => i.kind === k).length;
    pane.innerHTML = `<div class="pl-io">
      <section><h4>⬆ Import Pack (.zip)</h4>
        <div class="hint">.zip ដែលមាន pack.json (Pack ពីអ្នកផ្សេង ឬ ដែលអ្នកបាន Export)</div>
        <div class="row"><input id="plZip" type="file" accept=".zip,application/zip"><button id="plImp" class="primary">⬆ Import</button></div></section>
      <section><h4>📦 Pack ដែលបានដំឡើង</h4><div class="pl-plist">${PL.packs.map(p => `<div class="pl-prow">
        <span><b>${esc(p.name)}</b> <span class="hint">v${esc(p.version || '1.0')} · ${esc(p.author || '')} · ${esc(p.license || '')} · ${p.items?.length || 0} items${p.source ? ` · ${esc(p.source)}` : ''}</span></span>
        <a class="btn" href="/api/packs/${encodeURIComponent(p.id)}/zip" download>⬇ Export .zip</a>
        ${p.id === 'starter' ? '' : `<button data-pldel="${esc(p.id)}" title="លុប Pack">🗑</button>`}</div>`).join('')}</div></section>
      <section><h4>🛠 បង្កើត Pack ពីគម្រោង</h4>
        <div class="hint">ជ្រើស Clip លើ Timeline: អក្សរ → Motion Graphic (${cnt('mogrt')}) · Look របស់ Clip វីដេអូ/រូប (fx, motion, transition, LUT) → Effect (${cnt('effect')}${cnt('lut') ? ` + ${cnt('lut')} LUT` : ''}) · រូប/វីដេអូ → Overlay (${cnt('overlay')})</div>
        <div class="pl-exgrid">
          <label>ឈ្មោះ Pack<input id="plExName" type="text" value="${esc(S.p?.name || 'My Pack')}"></label>
          <label>អ្នកបង្កើត<input id="plExAuthor" type="text" value=""></label>
          <label>អាជ្ញាប័ណ្ណ<select id="plExLic">${PL_LICENSES.map(l => `<option>${l}</option>`).join('')}</select></label>
          <label>Credit<input id="plExCredit" type="text" value=""></label></div>
        <div class="row"><button id="plExport" class="primary" ${preview.length ? '' : 'disabled'}>📦 បង្កើត Pack</button>
          <span id="plExOut" class="hint">${PL.exportUrl ? `<a href="${esc(PL.exportUrl)}" download>⬇ ទាញយក .zip</a>` : preview.length ? '' : 'មិនទាន់ជ្រើស Clip'}</span></div></section></div>`;
    q('#plImp').onclick = () => run(q('#plImp'), async () => {
      const f = q('#plZip').files?.[0];
      if (!f) throw new Error('ជ្រើសឯកសារ .zip ជាមុន');
      state('⏳ កំពុង Import...');
      const fd = new FormData();
      fd.append('file', f);
      const r = await api('/api/packs/import', { method: 'POST', body: fd });
      await packsLoad(true);
      toast(`✅ បាន Import “${r.pack?.name || ''}” (${r.pack?.items?.length || 0} items)`);
      drawIO();
    });
    pane.querySelectorAll('[data-pldel]').forEach(b => b.onclick = () => run(b, async () => {
      const p = PL.packs.find(x => x.id === b.dataset.pldel);
      if (!confirm(`លុប Pack “${p?.name || b.dataset.pldel}”?`)) return;
      await api(`/api/packs/${encodeURIComponent(b.dataset.pldel)}`, { method: 'DELETE' });
      await packsLoad(true);
      toast('🗑 បានលុប Pack');
      drawIO();
    }));
    q('#plExport').onclick = () => run(q('#plExport'), async () => {
      const name = q('#plExName').value.trim() || 'My Pack';
      const items = plItemsFromSelection(name);
      if (!items.length) throw new Error('មិនទាន់ជ្រើស Clip');
      state('⏳ កំពុងបង្កើត Pack...');
      await saveNow();
      const r = await api('/api/packs/export', {
        method: 'POST', body: { name, author: q('#plExAuthor').value.trim(), license: q('#plExLic').value, credit: q('#plExCredit').value.trim(), items, pid: S.pid },
      });
      PL.exportUrl = r.url;
      q('#plExOut').innerHTML = `<a href="${esc(r.url)}" download>⬇ ទាញយក .zip</a> · ${items.length} items`;
      toast('✅ Pack រួចរាល់ — ចុច “ទាញយក .zip”');
    });
  };

  const draw = () => (PL.tab === 'free' ? drawFree() : PL.tab === 'io' ? drawIO() : drawInstalled());
  tabs();
  draw();
}
