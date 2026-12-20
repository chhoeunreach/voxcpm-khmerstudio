'use strict';
/* Core state, helpers, model operations. Timing/transform maths in clipState()
   must match scripts/studio/render.py so the preview equals the export. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const uid = () => Math.random().toString(36).slice(2, 10);
const ease = q => q * q * (3 - 2 * q);
const deep = o => JSON.parse(JSON.stringify(o));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const SLIDES = new Set(['slideleft', 'slideright', 'slideup', 'slidedown']);
const OVERLAP = new Set(['dissolve', 'zoom', ...SLIDES]);
const ZOOM_T = 0.3;
const TRACK_H = { video: 58, audio: 52, text: 34 };
const FX_DEFAULT = { brightness: 1, contrast: 1, saturate: 1, grayscale: 0, sepia: 0, hue: 0, blur: 0, vignette: 0 };

const S = {
  pid: null, p: null, info: { fonts: {}, presets: {}, models: [] },
  sel: new Set(), t: 0, playing: false, pxs: 60, tool: 'select', snap: true, loop: false,
  undo: [], redo: [], clipboard: null, saveTimer: null, saving: false, dirty: false,
  ext: {}, dip: {},
};

/* ---------------------------------------------------------------- API */
/* One line of real progress for a running job: "45% · ✍ writing · 410 tokens · 25 tok/s · ~1m 10s left".
   job.progress is 0..1, job.detail is what the server is doing right now; elapsed is seconds so far. */
function fmtJobDur(s) {
  s = Math.max(0, Math.round(s));
  return s >= 60 ? `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s` : `${s}s`;
}
function jobPct(j) { return Math.max(0, Math.min(100, Math.round((Number(j && j.progress) || 0) * 100))); }
function jobLeft(j, elapsed) {
  const p = Number(j && j.progress) || 0;
  if (p < 0.08 || p >= 1 || elapsed < 4) return '';
  return `~${fmtJobDur(elapsed / p * (1 - p))} left`;
}
function progressLine(j, elapsed, label = '') {
  return [`${jobPct(j)}%`, label, j && j.detail, fmtJobDur(elapsed || 0), jobLeft(j, elapsed || 0)].filter(Boolean).join(' · ');
}

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.body && !(o.body instanceof FormData)) {
    o.headers = { 'Content-Type': 'application/json' };
    o.body = JSON.stringify(o.body);
  }
  let r;
  for (let k = 0; ; k++) {
    try { r = await fetch(path, o); break; } catch (e) {
      // the server could not be reached (restarting, stopped, or this tab is on another port):
      // read-only requests try again for a few seconds; a change is never sent twice
      if (k < 3 && (!o.method || o.method === 'GET')) { await new Promise(res => setTimeout(res, 1200)); continue; }
      throw new Error(`⚠ មិនអាចភ្ជាប់ទៅ Studio Server (${location.host}) — សូមពិនិត្យថាបង្អួច Server នៅបើក (ឬកំពុងចាប់ផ្តើម) រួច Refresh ទំព័រ ហើយសាកម្តងទៀត`);
    }
  }
  if (!r.ok) {
    let d = r.statusText;
    try { d = (await r.json()).detail || d; } catch { /* ignore */ }
    throw new Error(d);
  }
  return r.json();
}

function toast(msg, error = false, ms = 3200) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast' + (error ? ' error' : '');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add('hidden'), ms);
}

/* ---------------------------------------------------------------- time */
const fps = () => S.p?.fps || 30;
const snapFrame = t => Math.round(t * fps()) / fps();
function tc(t) {
  const f = fps();
  const total = Math.max(0, Math.round(t * f));
  const fr = total % f, s = Math.floor(total / f);
  const pad = n => String(n).padStart(2, '0');
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor(s / 60) % 60)}:${pad(s % 60)}:${pad(fr)}`;
}
function fmtDur(t) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60), s = Math.floor(t % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

/* ---------------------------------------------------------------- lookups */
const trackById = id => S.p.tracks.find(t => t.id === id);
const clipById = id => S.p.clips.find(c => c.id === id);
const mediaOf = c => (c && c.media ? S.p.media[c.media] : null);
const fileUrl = rel => `/files/${S.pid}/${rel}`;
const kindFits = (type, trackKind) =>
  (trackKind === 'video' && (type === 'video' || type === 'image')) ||
  (trackKind === 'audio' && type === 'audio') || (trackKind === 'text' && type === 'text');
const isVisual = c => c.type === 'video' || c.type === 'image';
const fontRatio = f => S.info.fonts?.[f]?.ratio || 1.25;

function duration() {
  let e = 0;
  for (const c of S.p.clips) if (c.enabled !== false) e = Math.max(e, c.start + c.dur);
  return e;
}

function selected() { return [...S.sel].map(clipById).filter(Boolean); }

/* ---------------------------------------------------------------- transitions */
function computeTransitions() {
  const ext = {}, dip = {}, f = fps();
  const byTrack = {};
  for (const c of S.p.clips) if (c.enabled !== false && c.dur > 0) (byTrack[c.track] ||= []).push(c);
  for (const list of Object.values(byTrack)) {
    list.sort((a, b) => a.start - b.start);
    for (let i = 1; i < list.length; i++) {
      const prev = list[i - 1], cur = list[i];
      const tr = cur.trans || {}, d = +tr.dur || 0;
      if (!tr.type || tr.type === 'none' || d <= 0) continue;
      if (Math.abs(prev.start + prev.dur - cur.start) > 1.5 / f) continue;
      if (OVERLAP.has(tr.type)) ext[prev.id] = Math.max(ext[prev.id] || 0, Math.min(d, cur.dur));
      else if (tr.type === 'dip') dip[prev.id] = Math.max(dip[prev.id] || 0, Math.min(d, prev.dur));
    }
  }
  S.ext = ext; S.dip = dip;
}

/* ---------------------------------------------------------------- keyframes
   c.kf = { x: [[localTime, value], ...], y, scale, rot, opacity } (time from clip start).
   A property without keyframes uses its static value c[prop]. Mirrors render.py. */
const KF_PROPS = ['x', 'y', 'scale', 'rot', 'opacity'];
function propDefault(c, k) {
  if (c[k] !== undefined && c[k] !== null) return +c[k];
  return { x: S.p.width / 2, y: S.p.height / 2, scale: 1, rot: 0, opacity: 1 }[k];
}
const keysOf = (c, k) => (c.kf?.[k]?.length ? c.kf[k] : null);
const isKeyed = c => !!c.kf && KF_PROPS.some(k => keysOf(c, k));
function interpKeys(keys, u, easeOn) {
  if (u <= keys[0][0]) return keys[0][1];
  for (let i = 0; i < keys.length - 1; i++) {
    const [t0, v0] = keys[i], [t1, v1] = keys[i + 1];
    if (u < t1) {
      let q = t1 > t0 ? (u - t0) / (t1 - t0) : 1;
      if (easeOn) q = ease(q);
      return v0 + (v1 - v0) * q;
    }
  }
  return keys[keys.length - 1][1];
}
function valAt(c, k, u) {
  const keys = keysOf(c, k);
  return keys ? interpKeys(keys, u, !!c.kfEase) : propDefault(c, k);
}
const localT = c => clamp(snapFrame(S.t - c.start), 0, c.dur);
/** Set a property; when keyframed, add/update the keyframe at local time u. */
function setProp(c, k, v, u = localT(c)) {
  const keys = keysOf(c, k);
  if (!keys) { c[k] = v; return; }
  const half = 0.5 / fps();
  const hit = keys.find(kk => Math.abs(kk[0] - u) < half);
  if (hit) hit[1] = v;
  else { keys.push([u, v]); keys.sort((a, b) => a[0] - b[0]); }
}
function keyAt(c, k, u = localT(c)) {
  const keys = keysOf(c, k);
  return keys ? keys.find(kk => Math.abs(kk[0] - u) < 0.5 / fps()) : null;
}
/** Stopwatch: start keyframing (first key at playhead) or stop (keep current value). */
function toggleKeyframing(c, k) {
  const u = localT(c);
  if (keysOf(c, k)) { c[k] = valAt(c, k, u); delete c.kf[k]; }
  else { c.kf ||= {}; c.kf[k] = [[u, propDefault(c, k)]]; }
}
/** Diamond button: add a keyframe at the playhead, or remove the one there. */
function toggleKeyAt(c, k) {
  const u = localT(c);
  if (!keysOf(c, k)) { c.kf ||= {}; c.kf[k] = [[u, propDefault(c, k)]]; return; }
  const hit = keyAt(c, k, u);
  if (hit) {
    const v = valAt(c, k, u);
    c.kf[k] = c.kf[k].filter(kk => kk !== hit);
    if (!c.kf[k].length) { delete c.kf[k]; c[k] = v; }
  } else setProp(c, k, valAt(c, k, u), u);
}
function allKeyTimes(c) {
  const ts = new Set();
  for (const k of KF_PROPS) for (const [t] of keysOf(c, k) || []) ts.add(+t.toFixed(4));
  return [...ts].sort((a, b) => a - b);
}
/** Shift keyframes when the clip's head moves (keeps keys at the same timeline time). */
function shiftKeys(c, d) {
  if (!c.kf) return;
  for (const k of KF_PROPS) if (c.kf[k]) c.kf[k] = c.kf[k].map(([t, v]) => [t - d, v]);
}
/** Old projects: start->end 'anim' block becomes two keyframes. */
function migrateClip(c) {
  const a = c.anim;
  if (a) {
    if (a.on) {
      for (const k of ['x', 'y', 'scale', 'rot']) {
        if (a[k] === undefined) continue;
        const v0 = propDefault(c, k);
        if (Math.abs(a[k] - v0) > 1e-9) { c.kf ||= {}; c.kf[k] = [[0, v0], [c.dur, +a[k]]]; }
      }
    }
    delete c.anim;
  }
  return c;
}

/** Visual state of a clip at time t (mirrors render.py). Returns null when not visible. */
function clipState(c, t) {
  const W = S.p.width, H = S.p.height;
  const e = S.ext[c.id] || 0;
  const u = t - c.start, dur = c.dur, total = dur + e;
  if (u < 0 || u >= total || dur <= 0) return null;
  const p = clamp(u / dur, 0, 1);
  let x = valAt(c, 'x', u), y = valAt(c, 'y', u), scale = valAt(c, 'scale', u), rot = valAt(c, 'rot', u);
  const opacity = clamp(valAt(c, 'opacity', u), 0, 1);
  const tr = c.trans || {};
  let ttype = tr.type || 'none';
  const td = Math.min(+tr.dur || 0, dur);
  if (td <= 0) ttype = 'none';
  let fi = +c.fadeIn || 0;
  if (ttype === 'dissolve' || ttype === 'dip' || ttype === 'zoom') fi = Math.max(fi, td);
  const fo = Math.max(+c.fadeOut || 0, S.dip[c.id] || 0);
  let fade = 1;
  if (fi > 0) fade *= clamp(u / fi, 0, 1);
  if (fo > 0) fade *= clamp((total - u) / fo, 0, 1);
  const isText = c.type === 'text';
  if (ttype === 'zoom' && !isText) scale *= 1 + ZOOM_T * (1 - ease(clamp(u / td, 0, 1)));
  if (SLIDES.has(ttype)) {
    const q = clamp(u / td, 0, 1);
    const off = isText ? 1 - q : 1 - ease(q);
    if (ttype === 'slideleft') x += W * off;
    else if (ttype === 'slideright') x -= W * off;
    else if (ttype === 'slideup') y += H * off;
    else y -= H * off;
  }
  return { x, y, scale: isText ? Math.max(0.01, scale) : scale, rot, alpha: opacity * fade, fade, u, p };
}

/* ---------------------------------------------------------------- animated captions
 * Mirror of caption_units()/caption_times()/caption_unit_states() in render.py.
 * Units are Khmer orthographic syllables (Khmer has no spaces between words). */
const CAP_ANIMS = [
  ['none', 'គ្មាន'], ['karaoke', 'Karaoke (ពណ៌តាមការអាន)'], ['highlight', 'Highlight ពាក្យកំពុងអាន'],
  ['reveal', 'លេចម្តងមួយពាក្យ'], ['revealhl', 'លេចម្តងមួយពាក្យ + Highlight'],
  ['pop', 'Pop — ពាក្យកំពុងអានធំ + ពណ៌ (TikTok)'], ['pill', 'ប្រអប់ពណ៌លើពាក្យកំពុងអាន (TikTok)'],
];
const CAP_POP = 1.25, CAP_PILL_PAD = 0.14;
const CAP_EMPH = /[0-9០-៩]/;
/** Units always in the highlight colour: numbers (capEmph). Mirror of caption_emph() in render.py. */
function captionEmph(c, units) { return units.map(u => !!c.capEmph && CAP_EMPH.test(u.text)); }
const CAP_SPAN = 0.95;
const KH_SYL = '[ក-ឳ](?:្[ក-ឳ]|[឴-៑៓៝\u200C\u200D])*';
const CAP_TOKEN = new RegExp(`(${KH_SYL})|([\\s\u200B]+)|((?:[^\\s\u200Bក-៿]|[០-៹])+)|([\\s\\S])`, 'g');
const CAP_PUNCT = /^[.,!?;:)\]}»"'’”%…\-–—។-ៜ]+$/;
const CAP_LONE = /^[ក-អ]$/;
const CAP_FINAL = /^[ក-អ][់-៏]+$/;

function captionUnits(text) {
  const units = [];
  String(text ?? '').split('\n').forEach((line, li) => {
    const toks = [...line.matchAll(CAP_TOKEN)].map(m => [m[0], m[1] !== undefined ? 'k' : m[2] !== undefined ? 's' : m[3] !== undefined ? 'w' : 'x']);
    const cur = [];
    let lead = '', prev = ['', 's'];
    toks.forEach(([tok, kind], i) => {
      if (kind === 's') {
        if (cur.length) cur[cur.length - 1].text += tok; else lead += tok;
        prev = [tok, kind];
        return;
      }
      const afterKhmer = prev[1] === 'k';
      const nxt = toks[i + 1] || ['', 's'];
      const lone = kind === 'k' && CAP_LONE.test(tok);
      const attach = cur.length > 0 && (
        CAP_PUNCT.test(tok) || kind === 'x'
        || (lone && afterKhmer && !(nxt[1] === 'k' && CAP_FINAL.test(nxt[0])))
        || (kind === 'k' && afterKhmer && CAP_FINAL.test(tok)));
      if (attach) cur[cur.length - 1].text += tok;
      else { cur.push({ line: li, text: lead + tok }); lead = ''; }
      prev = [tok, kind];
    });
    if (lead && cur.length) cur[cur.length - 1].text += lead;
    for (const u of cur) u.w = Math.max(1, [...u.text.replace(/[\s\u200B]/g, '')].length);
    units.push(...cur);
  });
  return units;
}

function captionTimes(c, units) {
  const total = units.reduce((s, u) => s + u.w, 0) || 1;
  const span = (+c.capLen || c.dur) * CAP_SPAN, t0 = +c.capT0 || 0;
  let acc = 0;
  return units.map(u => { const t = t0 + span * acc / total; acc += u.w; return t; });
}

/** [visible, highlighted] per unit at local time u. */
function captionUnitStates(mode, times, u) {
  let cur = -1;
  times.forEach((t, i) => { if (t <= u + 1e-4) cur = i; });
  return times.map((_, i) => {
    const spoken = i <= cur;
    if (mode === 'karaoke') return [true, spoken];
    if (mode === 'highlight') return [true, i === cur];
    if (mode === 'reveal') return [spoken, false];
    if (mode === 'revealhl') return [spoken, i === cur];
    if (mode === 'pop' || mode === 'pill') return [true, i === cur];
    return [true, false];
  });
}

/** Audio gain factor for fades/transitions (mirrors render.py audio chain). */
function audioGain(c, t) {
  const e = S.ext[c.id] || 0;
  const u = t - c.start, total = c.dur + e;
  if (u < 0 || u >= total) return 0;
  const tr = c.trans || {};
  let fi = +c.fadeIn || 0;
  if (tr.type && tr.type !== 'none') fi = Math.max(fi, Math.min(+tr.dur || 0, c.dur));
  const fo = Math.max(+c.fadeOut || 0, e, S.dip[c.id] || 0);
  let g = 1;
  if (fi > 0) g *= clamp(u / fi, 0, 1);
  if (fo > 0) g *= clamp((total - u) / fo, 0, 1);
  return g;
}

/* ---------------------------------------------------------------- undo + save */
function pushUndo(snapshot) {
  S.undo.push(snapshot ?? JSON.stringify(S.p));
  if (S.undo.length > 150) S.undo.shift();
  S.redo = [];
}
function undo() {
  if (!S.undo.length) return;
  S.redo.push(JSON.stringify(S.p));
  S.p = JSON.parse(S.undo.pop());
  S.sel = new Set([...S.sel].filter(id => clipById(id)));
  changed({ media: true });
}
function redo() {
  if (!S.redo.length) return;
  S.undo.push(JSON.stringify(S.p));
  S.p = JSON.parse(S.redo.pop());
  S.sel = new Set([...S.sel].filter(id => clipById(id)));
  changed({ media: true });
}
/** Mutate the project with undo support. */
function commit(fn, opts = {}) {
  pushUndo();
  fn();
  changed(opts);
}
function changed(opts = {}) {
  computeTransitions();
  S.dirty = true;
  scheduleSave();
  if (opts.media) renderMedia();
  renderTimeline();
  if (opts.inspector !== false) renderInspector();
  requestDraw();
}
function scheduleSave() {
  $('#saveState').textContent = '● មិនទាន់ Save';
  clearTimeout(S.saveTimer);
  S.saveTimer = setTimeout(saveNow, 1200);
}
async function saveNow() {
  if (!S.pid || !S.dirty) return;
  clearTimeout(S.saveTimer);
  S.dirty = false;
  try {
    await api(`/api/projects/${S.pid}`, { method: 'PUT', body: S.p });
    $('#saveState').textContent = '✓ បាន Save';
  } catch (e) {
    S.dirty = true;
    $('#saveState').textContent = '⚠ Save បរាជ័យ';
  }
}

/* ---------------------------------------------------------------- clip factory */
function newVisualProps() {
  return {
    x: S.p.width / 2, y: S.p.height / 2, scale: 1, rot: 0, opacity: 1, fit: 'fit',
    flipH: false, flipV: false, crop: { l: 0, r: 0, t: 0, b: 0 }, kf: {}, fx: { ...FX_DEFAULT },
    key: { on: false, color: '#00ff00', similarity: 0.3, blend: 0.1, spill: true },
  };
}
function newMediaClip(m, trackId, start) {
  const type = m.kind;
  const c = {
    id: uid(), track: trackId, type, media: m.id, start: snapFrame(start), in: 0,
    dur: type === 'image' ? 5 : Math.max(1 / fps(), m.duration || 5), speed: 1, enabled: true,
    volume: 1, mute: false, fadeIn: 0, fadeOut: 0, trans: { type: 'none', dur: 0.5 },
  };
  if (type !== 'audio') Object.assign(c, newVisualProps());
  return c;
}
const TEXT_DEFAULT = {
  text: 'អត្ថបទរបស់អ្នក', font: 'Kantumruy Pro', size: 72, color: '#ffffff', bold: true,
  outline: 0, outlineColor: '#000000', box: false, boxColor: '#000000', boxOpacity: 0.6, boxPad: 16,
  shadow: false, scale: 1, rot: 0, opacity: 1, kf: {}, fadeIn: 0, fadeOut: 0,
};
function newTextClip(trackId, start, preset = {}) {
  const W = S.p.width, H = S.p.height;
  return migrateClip({
    id: uid(), track: trackId, type: 'text', start: snapFrame(start), dur: 4, enabled: true,
    x: W / 2, y: H / 2, ...deep(TEXT_DEFAULT), trans: { type: 'none', dur: 0.5 }, ...deep(preset),
  });
}

/* ---------------------------------------------------------------- edit ops */
const EPS = 1e-4;
function maxDurFor(c) {
  const m = mediaOf(c);
  if (!m || c.type === 'image' || c.type === 'text' || !m.duration) return Infinity;
  return Math.max(1 / fps(), (m.duration - (c.in || 0)) / (c.speed || 1));
}

function splitClip(c, t) {
  const f = 1 / fps();
  if (t <= c.start + f / 2 || t >= c.start + c.dur - f / 2) return null;
  const c2 = deep(c);
  c2.id = uid();
  const local = t - c.start;
  c2.start = t;
  c2.dur = c.start + c.dur - t;
  if (c.in !== undefined) c2.in = (c.in || 0) + local * (c.speed || 1);
  c2.trans = { type: 'none', dur: c.trans?.dur || 0.5 };
  c2.fadeIn = 0;
  c.fadeOut = 0;
  for (const k of KF_PROPS) {
    const keys = keysOf(c, k);
    if (!keys) continue;
    const mid = valAt(c, k, local);
    c.kf[k] = keys.filter(([kt]) => kt < local - 1e-6).concat([[local, mid]]);
    c2.kf[k] = [[0, mid]].concat(keys.filter(([kt]) => kt > local + 1e-6).map(([kt, v]) => [kt - local, v]));
  }
  c.dur = local;
  S.p.clips.push(c2);
  return c2;
}

/** Premiere-style overwrite: clear [s,e) on a track except the given clips. */
function overwrite(trackId, s, e, keep) {
  for (const c of [...S.p.clips]) {
    if (c.track !== trackId || keep.has(c.id)) continue;
    const cs = c.start, ce = c.start + c.dur;
    if (cs >= e - EPS || ce <= s + EPS) continue;
    if (cs >= s - EPS && ce <= e + EPS) {
      S.p.clips.splice(S.p.clips.indexOf(c), 1);
      S.sel.delete(c.id);
    } else if (cs < s && ce > e) {
      const right = splitClip(c, e);
      if (right) trimHead(right, e);
      c.dur = s - cs;
    } else if (cs < s) {
      c.dur = s - cs;
    } else {
      trimHead(c, e);
    }
  }
}
function trimHead(c, newStart) {
  const d = newStart - c.start;
  c.start = newStart;
  c.dur -= d;
  if (c.in !== undefined) c.in = (c.in || 0) + d * (c.speed || 1);
  shiftKeys(c, d);
}

function deleteClips(ids, ripple = false) {
  const removed = ids.map(clipById).filter(Boolean);
  if (!removed.length) return;
  commit(() => {
    S.p.clips = S.p.clips.filter(c => !ids.includes(c.id));
    if (ripple) {
      removed.sort((a, b) => b.start - a.start);
      for (const r of removed) {
        for (const c of S.p.clips) if (c.track === r.track && c.start >= r.start + r.dur - EPS) c.start = Math.max(0, c.start - r.dur);
      }
    }
    S.sel.clear();
  });
}

function splitAtPlayhead() {
  const t = snapFrame(S.t);
  let targets = selected().filter(c => t > c.start && t < c.start + c.dur);
  if (!targets.length) {
    targets = S.p.clips.filter(c => t > c.start && t < c.start + c.dur && !trackById(c.track)?.locked);
  }
  if (!targets.length) return toast('គ្មាន Clip នៅត្រង់ Playhead');
  commit(() => { for (const c of targets) splitClip(c, t); });
}

function addClipAt(c) {
  overwrite(c.track, c.start, c.start + c.dur, new Set([c.id]));
  S.p.clips.push(c);
}

function firstTrack(kind, filter = () => true) {
  const list = S.p.tracks.filter(t => t.kind === kind && !t.locked && filter(t));
  if (kind === 'video') return list[list.length - 1]; // V1 = bottom-most
  return list[0];
}

function addMediaAtPlayhead(m, trackId) {
  const kind = m.kind === 'audio' ? 'audio' : 'video';
  const tr = trackId ? trackById(trackId) : firstTrack(kind, t => kind !== 'audio' || t.role !== 'voice') || firstTrack(kind);
  if (!tr) return toast('គ្មាន Track សមស្រប', true);
  commit(() => {
    const c = newMediaClip(m, tr.id, S.t);
    addClipAt(c);
    S.sel = new Set([c.id]);
  });
}

function addTextAtPlayhead(preset, trackId) {
  const tr = trackId ? trackById(trackId) : (preset.subtitle ? firstTrack('text', t => t.subtitle) : firstTrack('text', t => !t.subtitle)) || firstTrack('text');
  if (!tr) return toast('គ្មាន Track អក្សរ', true);
  commit(() => {
    const { subtitle, label, desc, ...props } = preset;
    const c = newTextClip(tr.id, S.t, props);
    addClipAt(c);
    S.sel = new Set([c.id]);
  });
}

function subtitleProps(text) {
  return { ...TEXT_PRESETS.find(p => p.subtitle), text };
}

/** Subtitle clips from timed segments; `extra` overrides the style (e.g. capAnim, voice link). */
function addSubtitles(segs, offset, extra = {}, trackId = null) {
  const tr = (trackId && trackById(trackId)) || firstTrack('text', t => t.subtitle) || firstTrack('text');
  if (!tr) return;
  const { subtitle, label, desc, ...props } = TEXT_PRESETS.find(p => p.subtitle);
  for (const s of segs) {
    const c = newTextClip(tr.id, offset + s.start, { ...props, ...deep(extra), text: s.text });
    c.dur = Math.max(0.4, snapFrame(s.end - s.start));
    addClipAt(c);
  }
}

function copySel() {
  const cs = selected();
  if (!cs.length) return;
  S.clipboard = deep(cs);
  toast(`បាន Copy ${cs.length} Clip`);
}
function paste() {
  if (!S.clipboard?.length) return;
  const minStart = Math.min(...S.clipboard.map(c => c.start));
  commit(() => {
    S.sel.clear();
    for (const src of S.clipboard) {
      const c = deep(src);
      c.id = uid();
      c.start = snapFrame(S.t + (src.start - minStart));
      if (!trackById(c.track)) continue;
      addClipAt(c);
      S.sel.add(c.id);
    }
  });
}
function duplicateSel() {
  const cs = selected();
  if (!cs.length) return;
  const end = Math.max(...cs.map(c => c.start + c.dur));
  const minStart = Math.min(...cs.map(c => c.start));
  commit(() => {
    S.sel.clear();
    for (const src of cs) {
      const c = deep(src);
      c.id = uid();
      c.start = end + (src.start - minStart);
      addClipAt(c);
      S.sel.add(c.id);
    }
  });
}
function detachAudio(c) {
  const m = mediaOf(c);
  if (!m?.hasAudio || c.type !== 'video') return;
  const tr = firstTrack('audio', t => t.role === 'sfx') || firstTrack('audio');
  if (!tr) return toast('គ្មាន Audio track', true);
  commit(() => {
    const a = {
      id: uid(), track: tr.id, type: 'audio', media: c.media, start: c.start, in: c.in, dur: c.dur,
      speed: c.speed, enabled: true, volume: c.volume ?? 1, mute: false, fadeIn: 0, fadeOut: 0,
      trans: { type: 'none', dur: 0.5 },
    };
    addClipAt(a);
    c.mute = true;
  });
}

function editPoints() {
  const pts = new Set([0]);
  for (const c of S.p.clips) { pts.add(+c.start.toFixed(4)); pts.add(+(c.start + c.dur).toFixed(4)); }
  return [...pts].sort((a, b) => a - b);
}

/* ---------------------------------------------------------------- in / out */
function setInPoint() {
  const t = snapFrame(S.t);
  commit(() => {
    S.p.inPoint = t;
    if (S.p.outPoint != null && S.p.inPoint >= S.p.outPoint) delete S.p.outPoint;
  });
}
function setOutPoint() {
  const t = snapFrame(S.t);
  commit(() => {
    S.p.outPoint = t;
    if (S.p.inPoint != null && S.p.outPoint <= S.p.inPoint) delete S.p.inPoint;
  });
}
function clearInOut() {
  if (S.p.inPoint == null && S.p.outPoint == null) return;
  commit(() => { delete S.p.inPoint; delete S.p.outPoint; });
}

/* ---------------------------------------------------------------- presets */
const TEXT_PRESETS = [
  { label: 'ចំណងជើងធំ', desc: 'Title · កណ្តាល', text: 'ចំណងជើង', size: 120, bold: true, outline: 4, shadow: true, fadeIn: 0.5, fadeOut: 0.5 },
  { label: 'Subtitle', desc: 'ខាងក្រោម · ប្រអប់', subtitle: true, text: 'អត្ថបទ Subtitle', size: 52, bold: false, box: true, boxOpacity: 0.55, boxPad: 14, get y() { return S.p.height * 0.86; } },
  { label: 'Lower third', desc: 'ឈ្មោះ / តួនាទី', text: 'ឈ្មោះ\nតួនាទី', size: 50, box: true, boxColor: '#1f5fd6', boxOpacity: 0.92, get x() { return S.p.width * 0.28; }, get y() { return S.p.height * 0.8; }, trans: { type: 'slideright', dur: 0.6 }, fadeOut: 0.4 },
  { label: 'មូល (Muol)', desc: 'Khmer OS Muol Light', text: 'សួស្តីឆ្នាំថ្មី', font: 'Khmer OS Muol Light', size: 96, bold: false, color: '#ffd54a', outline: 3, outlineColor: '#5a2a00', shadow: true, fadeIn: 0.6, fadeOut: 0.6 },
  { label: 'Call to action', desc: 'Subscribe · ប្រអប់ក្រហម', text: '👉 ចុច Subscribe!', size: 64, box: true, boxColor: '#e5302f', boxOpacity: 1, trans: { type: 'zoom', dur: 0.5 }, get y() { return S.p.height * 0.78; } },
  { label: 'អក្សរធម្មតា', desc: 'Plain text', text: 'អត្ថបទ', size: 64, bold: false },
  { label: 'Quote', desc: 'Siemreap · ទន់', text: '“ពាក្យសម្រង់”', font: 'Khmer OS Siemreap', size: 64, bold: false, color: '#f3f3f3', shadow: true, fadeIn: 1, fadeOut: 1, kf: { scale: [[0, 1], [4, 1.08]] }, kfEase: true },
  { label: 'Watermark', desc: 'ជ្រុងខាងលើ', text: '@MyChannel', size: 36, bold: true, opacity: 0.6, get x() { return S.p.width * 0.88; }, get y() { return S.p.height * 0.06; } },
];

const TRANSITIONS = [
  { type: 'none', label: 'គ្មាន', desc: 'Cut' },
  { type: 'dissolve', label: 'Cross Dissolve', desc: 'លាយបញ្ចូលគ្នា' },
  { type: 'dip', label: 'Dip to Black', desc: 'ងងឹតបន្តិច' },
  { type: 'zoom', label: 'Zoom', desc: 'ពង្រីក + Fade' },
  { type: 'slideleft', label: 'Slide ←', desc: 'រុញពីស្តាំ' },
  { type: 'slideright', label: 'Slide →', desc: 'រុញពីឆ្វេង' },
  { type: 'slideup', label: 'Slide ↑', desc: 'រុញពីក្រោម' },
  { type: 'slidedown', label: 'Slide ↓', desc: 'រុញពីលើ' },
];

const LOOKS = [
  { label: 'Normal', fx: {} },
  { label: 'Vivid', fx: { saturate: 1.45, contrast: 1.12 } },
  { label: 'Cinematic', fx: { contrast: 1.18, saturate: 0.85, brightness: 0.95, vignette: 0.45 } },
  { label: 'ស-ខ្មៅ (B&W)', fx: { grayscale: 1, contrast: 1.15 } },
  { label: 'Sepia', fx: { sepia: 0.85 } },
  { label: 'Vintage', fx: { sepia: 0.35, contrast: 1.1, saturate: 0.8, vignette: 0.5 } },
  { label: 'Warm', fx: { sepia: 0.2, saturate: 1.2, brightness: 1.03 } },
  { label: 'Cool', fx: { hue: 12, saturate: 0.9, brightness: 1.02 } },
  { label: 'Faded', fx: { contrast: 0.82, brightness: 1.06, saturate: 0.8 } },
  { label: 'Dramatic', fx: { contrast: 1.35, saturate: 0.7, vignette: 0.6 } },
  { label: 'Bright', fx: { brightness: 1.15, contrast: 1.05 } },
  { label: 'Dreamy', fx: { brightness: 1.08, saturate: 1.1, blur: 1.5 } },
];

function cssFilter(fx, k) {
  if (!fx) return 'none';
  const f = [];
  if (fx.contrast !== undefined && fx.contrast !== 1) f.push(`contrast(${fx.contrast})`);
  if (fx.saturate !== undefined && fx.saturate !== 1) f.push(`saturate(${fx.saturate})`);
  if (fx.grayscale) f.push(`grayscale(${fx.grayscale})`);
  if (fx.hue) f.push(`hue-rotate(${fx.hue}deg)`);
  if (fx.sepia) f.push(`sepia(${fx.sepia})`);
  if (fx.brightness !== undefined && fx.brightness !== 1) f.push(`brightness(${fx.brightness})`);
  if (fx.blur > 0.05) f.push(`blur(${fx.blur * k}px)`);
  return f.length ? f.join(' ') : 'none';
}

/* ---------------------------------------------------------------- search in Khmer */
const KH_RE = /[\u1780-\u17ff]/;
const KH_EN = new Map();
/** English words for a Khmer query (dictionary on the server, cached); null while unknown. */
function khEnglishSync(q, onReady) {
  q = (q || '').trim();
  if (!KH_RE.test(q)) return q.toLowerCase();
  if (KH_EN.has(q)) return KH_EN.get(q);
  KH_EN.set(q, null);
  api('/api/kh2en', { method: 'POST', body: { q } }).then(r => { KH_EN.set(q, (r.en || '').toLowerCase()); onReady?.(); })
    .catch(() => KH_EN.set(q, ''));
  return null;
}
/** Does `hay` match the query, in Khmer (as typed) or through its English words? */
function khMatch(hay, q, onReady) {
  q = (q || '').trim().toLowerCase();
  if (!q) return true;
  hay = hay.toLowerCase();
  if (q.split(/\s+/).every(w => hay.includes(w))) return true;
  if (!KH_RE.test(q)) return false;
  const en = khEnglishSync(q, onReady);
  const words = (en || '').split(/\s+/).filter(w => w.length > 1 && !['music', 'sound', 'song'].includes(w));
  return !!words.length && words.every(w => hay.includes(w) || hay.includes(w.replace(/s$/, '')));
}
