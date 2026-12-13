'use strict';
/* Program monitor: canvas compositor, media element sync, playback, on-canvas transform. */

const canvas = $('#canvas');
const ctx = canvas.getContext('2d');
const pool = new Map();     // clipId -> {el, media, gain}
const images = new Map();   // mediaId -> HTMLImageElement
let audioCtx = null;
let drawPending = false;
let playStartT = 0, playStartClock = 0;
let previewScale = 0.5;

function ensureAudioCtx() {
  if (!audioCtx) {
    try { audioCtx = new AudioContext(); } catch { audioCtx = null; }
  }
  if (audioCtx?.state === 'suspended') audioCtx.resume();
  if (audioCtx) for (const e of pool.values()) connectGain(e);
}
let master = null, analysers = [];
const meterPeak = [-90, -90], meterHold = [-90, -90], meterHoldT = [0, 0];
function ensureMaster() {
  if (master || !audioCtx) return;
  master = audioCtx.createGain();
  master.connect(audioCtx.destination);
  const split = audioCtx.createChannelSplitter(2);
  master.connect(split);
  analysers = [0, 1].map(ch => {
    const an = audioCtx.createAnalyser();
    an.fftSize = 1024;
    split.connect(an, ch);
    return an;
  });
}
function connectGain(e) {
  if (!audioCtx || e.gain) return;
  ensureMaster();
  try {
    const src = audioCtx.createMediaElementSource(e.el);
    e.gain = audioCtx.createGain();
    src.connect(e.gain).connect(master);
  } catch { /* already connected */ }
}
const meterBuf = new Float32Array(1024);
function drawMeter() {
  const cv = $('#meter');
  if (!cv) return;
  const g = cv.getContext('2d');
  const W = cv.width, H = cv.height, now = performance.now();
  g.fillStyle = '#0b0b0d';
  g.fillRect(0, 0, W, H);
  const xOfDb = db => clamp((db + 60) / 60, 0, 1) * (W - 2);
  for (let ch = 0; ch < 2; ch++) {
    let peak = 0;
    if (analysers[ch] && S.playing) {
      analysers[ch].getFloatTimeDomainData(meterBuf);
      for (let i = 0; i < meterBuf.length; i++) peak = Math.max(peak, Math.abs(meterBuf[i]));
    }
    const db = peak > 0 ? 20 * Math.log10(peak) : -90;
    meterPeak[ch] = db > meterPeak[ch] ? db : meterPeak[ch] - 1.2;
    if (db > meterHold[ch] || now - meterHoldT[ch] > 1200) { meterHold[ch] = db; meterHoldT[ch] = now; }
    const y = 1 + ch * (H / 2), hh = H / 2 - 2, w = xOfDb(meterPeak[ch]);
    const grad = g.createLinearGradient(0, 0, W, 0);
    grad.addColorStop(0, '#2fbf71'); grad.addColorStop(0.75, '#2fbf71');
    grad.addColorStop(0.9, '#e8c547'); grad.addColorStop(1, '#e5484d');
    g.fillStyle = grad;
    g.fillRect(1, y, w, hh);
    if (meterHold[ch] > -60) { g.fillStyle = meterHold[ch] > -1 ? '#ff5b5b' : '#fff'; g.fillRect(1 + xOfDb(meterHold[ch]), y, 2, hh); }
  }
  g.fillStyle = '#ffffff40';
  for (const db of [-48, -36, -24, -12, -6]) g.fillRect(1 + xOfDb(db), 0, 1, H);
}

function mediaSrc(m) { return fileUrl(m.proxy || m.file); }

function getEl(c) {
  let e = pool.get(c.id);
  if (e && e.media === c.media) return e;
  if (e) disposeEl(c.id);
  const m = mediaOf(c);
  const el = document.createElement(m.kind === 'audio' ? 'audio' : 'video');
  el.preload = 'auto';
  el.playsInline = true;
  el.src = mediaSrc(m);
  el.addEventListener('seeked', requestDraw);
  el.addEventListener('loadeddata', requestDraw);
  e = { el, media: c.media, gain: null };
  pool.set(c.id, e);
  connectGain(e);
  return e;
}
function disposeEl(id) {
  const e = pool.get(id);
  if (!e) return;
  e.el.pause();
  e.el.removeAttribute('src');
  e.el.load();
  pool.delete(id);
}
function getImage(m) {
  let img = images.get(m.id);
  if (!img) {
    img = new Image();
    img.onload = requestDraw;
    img.src = fileUrl(m.file);
    images.set(m.id, img);
  }
  return img;
}

function requestDraw() {
  if (drawPending) return;
  drawPending = true;
  requestAnimationFrame(() => { drawPending = false; if (!S.playing) { syncMedia(S.t, false); drawFrame(); } });
}

/* ---------------------------------------------------------------- media sync */
function syncMedia(t, playing) {
  if (!S.p) return;
  const tracks = Object.fromEntries(S.p.tracks.map(tr => [tr.id, tr]));
  const keep = new Set();
  for (const c of S.p.clips) {
    if (c.enabled === false || (c.type !== 'video' && c.type !== 'audio')) continue;
    const m = mediaOf(c), tr = tracks[c.track];
    if (!m || !tr) continue;
    const e = S.ext[c.id] || 0;
    const active = t >= c.start && t < c.start + c.dur + e;
    const soon = !active && c.start > t && c.start - t < 2.5;
    if (!active && !soon) continue;
    const needVideo = c.type === 'video' && !tr.hidden;
    const needAudio = !(tr.muted || c.mute) && (c.type === 'audio' || m.hasAudio);
    if (!needVideo && !needAudio) continue;
    keep.add(c.id);
    const ent = getEl(c);
    const el = ent.el;
    const speed = c.speed || 1;
    if (!active) {
      if (!el.paused) el.pause();
      if (el.readyState >= 1 && Math.abs(el.currentTime - (c.in || 0)) > 0.1) el.currentTime = c.in || 0;
      continue;
    }
    const mdur = el.duration || m.duration || Infinity;
    const desired = (c.in || 0) + (t - c.start) * speed;
    const holding = desired >= mdur - 0.04;
    const gain = needAudio && !holding ? (c.volume ?? 1) * audioGain(c, t) : 0;
    if (ent.gain) { ent.gain.gain.value = gain; el.volume = 1; } else el.volume = clamp(gain, 0, 1);
    if (playing && !holding) {
      if (Math.abs(el.playbackRate - speed) > 1e-3) el.playbackRate = speed;
      if (el.paused) {
        if (el.readyState >= 1) el.currentTime = desired;
        el.play().catch(() => {});
      } else if (Math.abs(el.currentTime - desired) > 0.3) {
        el.currentTime = desired;
      }
    } else {
      if (!el.paused) el.pause();
      const target = holding ? Math.max(0, mdur - 0.05) : desired;
      if (el.readyState >= 1 && Math.abs(el.currentTime - target) > 0.5 / fps()) el.currentTime = target;
    }
  }
  for (const [id, ent] of pool) {
    if (keep.has(id)) continue;
    if (!ent.el.paused) ent.el.pause();
    if (pool.size > 14) disposeEl(id);
  }
}

/* ---------------------------------------------------------------- compositor */
function setPreviewScale(q) {
  previewScale = q;
  resizeStage();
}
function resizeStage() {
  if (!S.p) return;
  const wrap = $('#stageWrap');
  const W = S.p.width, H = S.p.height;
  const aw = wrap.clientWidth - 20, ah = wrap.clientHeight - 20;
  const k = Math.min(aw / W, ah / H);
  const stage = $('#stage');
  stage.style.width = `${Math.floor(W * k)}px`;
  stage.style.height = `${Math.floor(H * k)}px`;
  const q = Math.min(previewScale, (W * k * devicePixelRatio) / W, 1) || previewScale;
  canvas.width = Math.max(2, Math.round(W * q));
  canvas.height = Math.max(2, Math.round(H * q));
  requestDraw();
}
const cK = () => canvas.width / S.p.width;

function visualDims(c) {
  const m = mediaOf(c);
  const W = S.p.width, H = S.p.height;
  if (!m) return { bw: 0, bh: 0 };
  const cr = c.crop || {};
  const cw = (m.width || W) * Math.max(0.05, 1 - (cr.l || 0) - (cr.r || 0));
  const ch = (m.height || H) * Math.max(0.05, 1 - (cr.t || 0) - (cr.b || 0));
  if (c.fit === 'blur') return { bw: W, bh: H, cw, ch };
  const kf = c.fit === 'fill' ? Math.max(W / cw, H / ch) : Math.min(W / cw, H / ch);
  return { bw: cw * kf, bh: ch * kf, cw, ch };
}

function drawVisual(c, st, k) {
  const m = mediaOf(c);
  let src, sw0, sh0;
  if (c.type === 'image') {
    src = getImage(m);
    if (!src.complete || !src.naturalWidth) return;
    sw0 = src.naturalWidth; sh0 = src.naturalHeight;
  } else {
    const ent = pool.get(c.id);
    if (!ent || ent.el.readyState < 2) return;
    src = ent.el; sw0 = src.videoWidth; sh0 = src.videoHeight;
    if (!sw0) return;
  }
  const cr = c.crop || {};
  let sx = sw0 * (cr.l || 0), sy = sh0 * (cr.t || 0);
  let sw = sw0 * Math.max(0.05, 1 - (cr.l || 0) - (cr.r || 0));
  let sh = sh0 * Math.max(0.05, 1 - (cr.t || 0) - (cr.b || 0));
  const { bw, bh } = visualDims(c);
  if (c.key?.on) {
    // key a down-scaled copy of the source on an offscreen canvas (mirrors FFmpeg chromakey)
    const kc = keyFrame(c, src, sx, sy, sw, sh, bw * k * st.scale);
    if (kc) { src = kc; sx = 0; sy = 0; sw = kc.width; sh = kc.height; }
  }
  if (c.lut) {
    // 3D LUT via WebGL2 on an offscreen canvas (mirrors FFmpeg lut3d, before fx)
    const lc = lutFrame(c, src, sx, sy, sw, sh, bw * k * st.scale);
    if (lc) { src = lc; sx = 0; sy = 0; sw = lc.width; sh = lc.height; }
  }
  ctx.save();
  if (c.blend === 'screen') ctx.globalCompositeOperation = 'screen';
  ctx.globalAlpha = clamp(st.alpha, 0, 1);
  ctx.translate(st.x * k, st.y * k);
  ctx.rotate((st.rot * Math.PI) / 180);
  ctx.scale(st.scale * (c.flipH ? -1 : 1), st.scale * (c.flipV ? -1 : 1));
  const w = bw * k, h = bh * k;
  if (c.fit === 'blur') {
    const kc = Math.max(w / sw, h / sh);
    ctx.save();
    ctx.beginPath(); ctx.rect(-w / 2, -h / 2, w, h); ctx.clip();
    ctx.filter = `blur(${30 * k}px) brightness(0.9)`;
    ctx.drawImage(src, sx, sy, sw, sh, -sw * kc / 2, -sh * kc / 2, sw * kc, sh * kc);
    ctx.restore();
    const kfit = Math.min(w / sw, h / sh);
    ctx.filter = cssFilter(c.fx, k);
    ctx.drawImage(src, sx, sy, sw, sh, -sw * kfit / 2, -sh * kfit / 2, sw * kfit, sh * kfit);
  } else {
    ctx.filter = cssFilter(c.fx, k);
    ctx.drawImage(src, sx, sy, sw, sh, -w / 2, -h / 2, w, h);
  }
  ctx.filter = 'none';
  const v = c.fx?.vignette || 0;
  if (v > 0.01) {
    const r = Math.hypot(w, h) / 2;
    const g = ctx.createRadialGradient(0, 0, r * (0.75 - 0.4 * v), 0, 0, r);
    g.addColorStop(0, 'rgba(0,0,0,0)');
    g.addColorStop(1, `rgba(0,0,0,${0.85 * Math.min(1, v)})`);
    ctx.fillStyle = g;
    ctx.fillRect(-w / 2, -h / 2, w, h);
  }
  ctx.restore();
}

const keyCanvases = new Map();
function hexRgb(hx) {
  const h = (hx || '#00ff00').replace('#', '');
  return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
}
function keyFrame(c, src, sx, sy, sw, sh, drawW) {
  const ow = Math.max(2, Math.round(Math.min(sw, Math.max(64, Math.abs(drawW)), 1280)));
  const oh = Math.max(2, Math.round((ow * sh) / sw));
  let cv = keyCanvases.get(c.id);
  if (!cv) { cv = document.createElement('canvas'); keyCanvases.set(c.id, cv); }
  if (cv.width !== ow || cv.height !== oh) { cv.width = ow; cv.height = oh; }
  const g = cv.getContext('2d', { willReadFrequently: true });
  g.clearRect(0, 0, ow, oh);
  g.drawImage(src, sx, sy, sw, sh, 0, 0, ow, oh);
  let img;
  try { img = g.getImageData(0, 0, ow, oh); } catch { return null; }
  const d = img.data;
  const key = c.key;
  const [kr, kg, kb] = hexRgb(key.color);
  const SC = 224 / 255;
  const ku = (-0.169 * kr - 0.331 * kg + 0.5 * kb) * SC, kv = (0.5 * kr - 0.419 * kg - 0.081 * kb) * SC;
  const sim = +key.similarity || 0.01, bl = +key.blend || 0;
  const spill = key.spill !== false, blueKey = kb > kg;
  const norm = 1 / (255 * 255 * 2);
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i], gg = d[i + 1], b = d[i + 2];
    const du = (-0.169 * r - 0.331 * gg + 0.5 * b) * SC - ku;
    const dv = (0.5 * r - 0.419 * gg - 0.081 * b) * SC - kv;
    const diff = Math.sqrt((du * du + dv * dv) * norm);
    const a = bl > 0.0001 ? clamp((diff - sim) / bl, 0, 1) : (diff > sim ? 1 : 0);
    d[i + 3] = d[i + 3] * a;
    if (spill) {
      if (blueKey) { const lim = 0.5 * r + 0.5 * gg; if (b > lim) d[i + 2] = lim; }
      else { const lim = 0.5 * r + 0.5 * b; if (gg > lim) d[i + 1] = lim; }
    }
  }
  g.putImageData(img, 0, 0);
  return cv;
}

/* ---- 3D LUT (.cube) preview: WebGL2, one shared GL canvas, one texture per LUT path */
const lutCache = new Map();  // path -> {state: 'loading'|'ready'|'error', n, data, min, max, tex}
let lutGL = null;            // {cv, gl, prog, loc, srcTex, tmp} | false when WebGL2 is unavailable
function parseCube(text) {
  let n = 0, min = [0, 0, 0], max = [1, 1, 1];
  const vals = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line[0] === '#') continue;
    const p = line.split(/\s+/);
    const kw = p[0].toUpperCase();
    if (kw === 'LUT_3D_SIZE') n = parseInt(p[1], 10);
    else if (kw === 'DOMAIN_MIN') min = p.slice(1, 4).map(Number);
    else if (kw === 'DOMAIN_MAX') max = p.slice(1, 4).map(Number);
    else if (/^[-+.\d]/.test(p[0]) && p.length >= 3) vals.push(+p[0], +p[1], +p[2]);
  }
  if (!(n >= 2 && n <= 65) || vals.length < n * n * n * 3) throw new Error('bad .cube');
  const data = new Uint8Array(n * n * n * 3);
  for (let i = 0; i < data.length; i++) data[i] = Math.round(clamp(vals[i], 0, 1) * 255);
  return { n, data, min, max };
}
function lutLoad(path) {
  const url = fileUrl(path);  // keyed per project
  let e = lutCache.get(url);
  if (e) return e;
  e = { state: 'loading' };
  lutCache.set(url, e);
  fetch(url).then(r => { if (!r.ok) throw new Error(r.status); return r.text(); })
    .then(txt => { Object.assign(e, parseCube(txt), { state: 'ready' }); requestDraw(); })
    .catch(() => { e.state = 'error'; });
  return e;
}
function lutContext() {
  if (lutGL !== null) return lutGL;
  try {
    const cv = document.createElement('canvas');
    const gl = cv.getContext('webgl2', { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false });
    if (!gl) return (lutGL = false);
    const sh = (type, srcTxt) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, srcTxt); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, `#version 300 es
in vec2 p; out vec2 uv;
void main() { uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, `#version 300 es
precision highp float; precision highp sampler3D;
in vec2 uv; out vec4 o;
uniform sampler2D img; uniform sampler3D lut; uniform float n; uniform vec3 dmin, dmax;
void main() {
  vec4 c = texture(img, uv);
  vec3 q = clamp((c.rgb - dmin) / (dmax - dmin), 0., 1.);
  o = vec4(texture(lut, q * (n - 1.) / n + .5 / n).rgb, c.a);
}`));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const pl = gl.getAttribLocation(prog, 'p');
    gl.enableVertexAttribArray(pl);
    gl.vertexAttribPointer(pl, 2, gl.FLOAT, false, 0, 0);
    const srcTex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, srcTex);
    for (const [k2, v2] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k2, v2);
    gl.uniform1i(gl.getUniformLocation(prog, 'img'), 0);
    gl.uniform1i(gl.getUniformLocation(prog, 'lut'), 1);
    const loc = { n: gl.getUniformLocation(prog, 'n'), dmin: gl.getUniformLocation(prog, 'dmin'), dmax: gl.getUniformLocation(prog, 'dmax') };
    lutGL = { cv, gl, prog, loc, srcTex, tmp: document.createElement('canvas') };
  } catch (err) {
    console.warn('LUT preview unavailable', err);
    lutGL = false;
  }
  return lutGL;
}
function lutFrame(c, src, sx, sy, sw, sh, drawW) {
  const L = lutLoad(c.lut);
  if (L.state !== 'ready') return null;  // drawn without the LUT until it loads
  const G = lutContext();
  if (!G) return null;
  const { gl, cv, tmp } = G;
  const ow = Math.max(2, Math.round(Math.min(sw, Math.max(64, Math.abs(drawW)), 1920)));
  const oh = Math.max(2, Math.round((ow * sh) / sw));
  if (tmp.width !== ow || tmp.height !== oh) { tmp.width = ow; tmp.height = oh; }
  const t2 = tmp.getContext('2d');
  t2.clearRect(0, 0, ow, oh);
  t2.drawImage(src, sx, sy, sw, sh, 0, 0, ow, oh);
  if (cv.width !== ow || cv.height !== oh) { cv.width = ow; cv.height = oh; }
  gl.viewport(0, 0, ow, oh);
  if (!L.tex) {
    L.tex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_3D, L.tex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGB8, L.n, L.n, L.n, 0, gl.RGB, gl.UNSIGNED_BYTE, L.data);
    for (const p of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) gl.texParameteri(gl.TEXTURE_3D, p, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  }
  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_3D, L.tex);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, G.srcTex);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  try {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, tmp);
  } catch { return null; }
  gl.uniform1f(G.loc.n, L.n);
  gl.uniform3fv(G.loc.dmin, L.min);
  gl.uniform3fv(G.loc.dmax, L.max);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  return cv;
}

function textMetrics(c, scale, k) {
  const size = (c.size || 64) * scale * k;
  ctx.font = `${c.bold ? 700 : 400} ${size}px "${c.font || 'Kantumruy Pro'}"`;
  const lines = String(c.text ?? '').split('\n');
  const lineH = size * fontRatio(c.font);
  const widths = lines.map(l => ctx.measureText(l).width);
  return { size, lines, lineH, widths, w: Math.max(1, ...widths), h: lineH * lines.length };
}

/** Per-word animated caption (capAnim): same layout as drawText, one run per unit. */
function drawCaptionUnits(c, st, k, mt, units) {
  const mode = c.capAnim;
  const states = captionUnitStates(mode, captionTimes(c, units), st.u);
  const emph = captionEmph(c, units);
  const pad = (c.boxPad ?? 16) * st.scale * k;
  const perLine = mt.lines.map(() => []);
  units.forEach((u, i) => {
    const hl = states[i][1], pop = mode === 'pop' && hl ? CAP_POP : 1;
    const core = u.text.replace(/[ \t\u200B]+$/, '');
    perLine[u.line]?.push({ ...u, vis: states[i][0], hl, em: emph[i], pop, w: ctx.measureText(u.text).width * pop, cw: ctx.measureText(core).width, core });
  });
  ctx.textAlign = 'left';
  perLine.forEach((us, i) => {
    const yy = -mt.h / 2 + mt.lineH * (i + 0.5);
    const lw = us.reduce((s, u) => s + u.w, 0);
    if (c.box && lw > 0) {
      ctx.save();
      ctx.globalAlpha = clamp(st.alpha * (c.boxOpacity ?? 0.6), 0, 1);
      ctx.fillStyle = c.boxColor || '#000';
      ctx.fillRect(-lw / 2 - pad, yy - mt.lineH / 2 - pad * 0.6, lw + pad * 2, mt.lineH + pad * 1.2);
      ctx.restore();
    }
    let x = -lw / 2;
    for (const u of us) {
      if (u.vis && mode === 'pill' && u.hl) {  // the word's coloured box (under the text)
        const pp = mt.size * CAP_PILL_PAD;
        ctx.fillStyle = c.hlColor || '#ffd60a';
        ctx.fillRect(x - pp, yy - mt.size * 0.62 - pp, u.cw + pp * 2, mt.size * 1.24 + pp * 2);
      }
      if (u.vis) {
        ctx.save();
        if (u.pop !== 1) {  // grow around the baseline, as libass does
          const by = yy + mt.size * 0.3;
          ctx.translate(x, by); ctx.scale(u.pop, u.pop); ctx.translate(-x, -by);
        }
        if (c.shadow) {
          ctx.shadowColor = 'rgba(0,0,0,0.6)';
          ctx.shadowOffsetX = ctx.shadowOffsetY = Math.max(2, mt.size / 20);
        }
        if (!c.box && c.outline > 0) {
          ctx.lineJoin = 'round';
          ctx.lineWidth = c.outline * 2 * st.scale * k;
          ctx.strokeStyle = c.outlineColor || '#000';
          ctx.strokeText(u.text, x, yy);
        }
        const lit = (u.hl && mode !== 'pill') || (u.em && !(u.hl && mode === 'pill'));
        ctx.fillStyle = lit ? (c.hlColor || '#ffd60a') : (c.color || '#fff');
        ctx.fillText(u.text, x, yy);
        ctx.restore();
      }
      x += u.w;
    }
  });
}

function drawText(c, st, k) {
  const mt = textMetrics(c, st.scale, k);
  ctx.save();
  ctx.globalAlpha = clamp(st.alpha, 0, 1);
  ctx.translate(st.x * k, st.y * k);
  ctx.rotate((st.rot * Math.PI) / 180);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  const units = c.capAnim && c.capAnim !== 'none' ? captionUnits(c.text) : [];
  if (units.length) {
    drawCaptionUnits(c, st, k, mt, units);
    ctx.restore();
    return;
  }
  const pad = (c.boxPad ?? 16) * st.scale * k;
  mt.lines.forEach((line, i) => {
    const yy = -mt.h / 2 + mt.lineH * (i + 0.5);
    if (c.box && line.trim()) {
      ctx.save();
      ctx.globalAlpha = clamp(st.alpha * (c.boxOpacity ?? 0.6), 0, 1);
      ctx.fillStyle = c.boxColor || '#000';
      ctx.fillRect(-mt.widths[i] / 2 - pad, yy - mt.lineH / 2 - pad * 0.6, mt.widths[i] + pad * 2, mt.lineH + pad * 1.2);
      ctx.restore();
    }
    if (c.shadow) {
      ctx.shadowColor = 'rgba(0,0,0,0.6)';
      ctx.shadowOffsetX = ctx.shadowOffsetY = Math.max(2, mt.size / 20);
    }
    if (!c.box && c.outline > 0) {
      ctx.lineJoin = 'round';
      ctx.lineWidth = c.outline * 2 * st.scale * k;
      ctx.strokeStyle = c.outlineColor || '#000';
      ctx.strokeText(line, 0, yy);
    }
    ctx.fillStyle = c.color || '#fff';
    ctx.fillText(line, 0, yy);
    ctx.shadowColor = 'transparent';
  });
  ctx.restore();
}

function drawFrame() {
  if (!S.p) return;
  const t = S.t, k = cK();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.filter = 'none';
  ctx.fillStyle = S.p.bg || '#000';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  const order = S.p.tracks.map(tr => tr.id);
  const byTrack = id => S.p.clips.filter(c => c.track === id && c.enabled !== false).sort((a, b) => a.start - b.start);
  for (const tr of [...S.p.tracks].reverse()) {
    if (tr.kind !== 'video' || tr.hidden) continue;
    for (const c of byTrack(tr.id)) {
      if (!isVisual(c) || !mediaOf(c)) continue;
      const st = clipState(c, t);
      if (st) drawVisual(c, st, k);
    }
  }
  for (const tr of [...S.p.tracks].reverse()) {
    if (tr.kind !== 'text' || tr.hidden) continue;
    for (const c of byTrack(tr.id)) {
      const st = clipState(c, t);
      if (st) drawText(c, st, k);
    }
  }
  void order;
  updateSelBox();
  $('#tcCur').textContent = tc(t);
}

/* ---------------------------------------------------------------- playback */
function play() {
  if (S.playing) return;
  ensureAudioCtx();
  const end = duration();
  if (S.t >= end - 1 / fps()) S.t = 0;
  S.playing = true;
  playStartT = S.t;
  playStartClock = performance.now();
  $('#btnPlay').textContent = '⏸';
  requestAnimationFrame(tick);
}
function pause() {
  if (!S.playing) return;
  S.playing = false;
  $('#btnPlay').textContent = '▶';
  S.t = snapFrame(S.t);
  for (const e of pool.values()) e.el.pause();
  requestDraw();
  updatePlayhead();
  meterPeak[0] = meterPeak[1] = meterHold[0] = meterHold[1] = -90;
  drawMeter();
}
function togglePlay() { S.playing ? pause() : play(); }
function tick(now) {
  if (!S.playing) return;
  const end = duration();
  S.t = playStartT + (now - playStartClock) / 1000;
  if (S.t >= end) {
    if (S.loop && end > 0) { playStartT = 0; playStartClock = now; S.t = 0; for (const e of pool.values()) e.el.pause(); }
    else { S.t = end; pause(); return; }
  }
  syncMedia(S.t, true);
  drawFrame();
  drawMeter();
  updatePlayhead(true);
  refreshInspectorValues();
  requestAnimationFrame(tick);
}
function seek(t) {
  S.t = clamp(t, 0, Math.max(duration(), 0));
  if (S.playing) { playStartT = S.t; playStartClock = performance.now(); for (const e of pool.values()) e.el.pause(); }
  updatePlayhead();
  requestDraw();
  refreshInspectorValues();
}

/* ---------------------------------------------------------------- on-canvas transform */
function stageScale() { return $('#stage').clientWidth / S.p.width; }

function clipBox(c, st) {
  if (c.type === 'text') {
    const mt = textMetrics(c, st.scale, 1);
    const pad = c.box ? (c.boxPad ?? 16) * st.scale : 0;
    return { w: mt.w + pad * 2, h: mt.h + pad };
  }
  const { bw, bh } = visualDims(c);
  return { w: bw * st.scale, h: bh * st.scale };
}

function updateSelBox() {
  const box = $('#selBox');
  const cs = selected();
  const c = cs.length === 1 ? cs[0] : null;
  const st = c && (isVisual(c) || c.type === 'text') ? clipState(c, S.t) : null;
  if (!st || S.playing) { box.classList.add('hidden'); return; }
  const k = stageScale();
  const { w, h } = clipBox(c, st);
  box.classList.remove('hidden');
  box.style.width = `${w * k}px`;
  box.style.height = `${h * k}px`;
  box.style.left = `${st.x * k - (w * k) / 2}px`;
  box.style.top = `${st.y * k - (h * k) / 2}px`;
  box.style.transform = `rotate(${st.rot}deg)`;
}

function hitTest(px, py) {
  const order = [];
  for (const tr of S.p.tracks) {
    if (tr.hidden || tr.locked || tr.kind === 'audio') continue;
    const cs = S.p.clips.filter(c => c.track === tr.id && c.enabled !== false).sort((a, b) => b.start - a.start);
    order.push(...cs);
  }
  const textFirst = order.filter(c => c.type === 'text').concat(order.filter(c => c.type !== 'text'));
  for (const c of textFirst) {
    const st = clipState(c, S.t);
    if (!st || (c.type !== 'text' && !mediaOf(c))) continue;
    const { w, h } = clipBox(c, st);
    const a = (-st.rot * Math.PI) / 180;
    const dx = px - st.x, dy = py - st.y;
    const lx = dx * Math.cos(a) - dy * Math.sin(a), ly = dx * Math.sin(a) + dy * Math.cos(a);
    if (Math.abs(lx) <= w / 2 && Math.abs(ly) <= h / 2) return c;
  }
  return null;
}

/** Source pixel colour under a monitor point (before key/colour effects), as #rrggbb. */
function sampleSourceColor(c, px, py) {
  const st = clipState(c, S.t);
  if (!st) return null;
  let src, sw0, sh0;
  if (c.type === 'image') { src = getImage(mediaOf(c)); sw0 = src.naturalWidth; sh0 = src.naturalHeight; }
  else { const e = pool.get(c.id); if (!e) return null; src = e.el; sw0 = src.videoWidth; sh0 = src.videoHeight; }
  if (!sw0) return null;
  const { bw, bh } = visualDims(c);
  const a = (-st.rot * Math.PI) / 180;
  const dx = px - st.x, dy = py - st.y;
  let lx = (dx * Math.cos(a) - dy * Math.sin(a)) / st.scale, ly = (dx * Math.sin(a) + dy * Math.cos(a)) / st.scale;
  if (c.flipH) lx = -lx;
  if (c.flipV) ly = -ly;
  let fx = lx / bw + 0.5, fy = ly / bh + 0.5;
  if (c.fit === 'blur') {
    // the foreground is fitted inside the W×H box
    const cr0 = c.crop || {};
    const cw = sw0 * (1 - (cr0.l || 0) - (cr0.r || 0)), ch = sh0 * (1 - (cr0.t || 0) - (cr0.b || 0));
    const kf = Math.min(bw / cw, bh / ch);
    fx = lx / (cw * kf) + 0.5; fy = ly / (ch * kf) + 0.5;
  }
  if (fx < 0 || fx > 1 || fy < 0 || fy > 1) return null;
  const cr = c.crop || {};
  const sx = sw0 * ((cr.l || 0) + fx * (1 - (cr.l || 0) - (cr.r || 0)));
  const sy = sh0 * ((cr.t || 0) + fy * (1 - (cr.t || 0) - (cr.b || 0)));
  const cv = document.createElement('canvas');
  cv.width = cv.height = 1;
  const g = cv.getContext('2d', { willReadFrequently: true });
  g.drawImage(src, Math.floor(sx), Math.floor(sy), 1, 1, 0, 0, 1, 1);
  const [r, gg, b] = g.getImageData(0, 0, 1, 1).data;
  return '#' + [r, gg, b].map(v => v.toString(16).padStart(2, '0')).join('');
}

function startColorPick(c) {
  S.pickKey = c.id;
  $('#stage').classList.add('picking');
  toast('🎯 ចុចលើពណ៌ផ្ទៃក្រោយ (ពណ៌បៃតង/ខៀវ) ក្នុង Monitor');
}

function initCanvasInteraction() {
  const stage = $('#stage');
  let drag = null;
  const toProj = ev => {
    const r = stage.getBoundingClientRect();
    const k = stageScale();
    return { x: (ev.clientX - r.left) / k, y: (ev.clientY - r.top) / k };
  };
  stage.addEventListener('pointerdown', ev => {
    if (!S.p) return;
    const pt = toProj(ev);
    if (S.pickKey) {
      const c = clipById(S.pickKey);
      S.pickKey = null;
      stage.classList.remove('picking');
      const col = c && sampleSourceColor(c, pt.x, pt.y);
      if (col) commit(() => { c.key = { ...(c.key || {}), on: true, color: col }; });
      else toast('មិនអាចយកពណ៌បាន — ចុចលើរូបនៃ Clip នោះ', true);
      return;
    }
    const handle = ev.target.closest('.handle, .rot');
    let c = selected().length === 1 ? selected()[0] : null;
    if (!handle) {
      c = hitTest(pt.x, pt.y);
      if (!c) { S.sel.clear(); renderTimeline(); renderInspector(); requestDraw(); return; }
      if (!S.sel.has(c.id) || S.sel.size !== 1) { S.sel = new Set([c.id]); renderTimeline(); renderInspector(); }
    }
    if (!c) return;
    const st = clipState(c, S.t);
    if (!st) return;
    const u = localT(c);
    drag = {
      c, u, pt, snap: JSON.stringify(S.p), moved: false,
      kind: handle ? (handle.classList.contains('rot') ? 'rot' : 'scale') : 'move',
      x0: valAt(c, 'x', u), y0: valAt(c, 'y', u), s0: valAt(c, 'scale', u), r0: valAt(c, 'rot', u),
      cx: st.x, cy: st.y,
    };
    stage.setPointerCapture(ev.pointerId);
    ev.preventDefault();
  });
  stage.addEventListener('pointermove', ev => {
    if (!drag) return;
    const pt = toProj(ev);
    const { c, u } = drag;
    if (drag.kind === 'move') {
      let nx = drag.x0 + (pt.x - drag.pt.x), ny = drag.y0 + (pt.y - drag.pt.y);
      if (!ev.shiftKey) {
        const W = S.p.width, H = S.p.height, th = 12 / stageScale();
        if (Math.abs(nx - W / 2) < th) nx = W / 2;
        if (Math.abs(ny - H / 2) < th) ny = H / 2;
      }
      setProp(c, 'x', Math.round(nx), u);
      setProp(c, 'y', Math.round(ny), u);
    } else if (drag.kind === 'scale') {
      const d0 = Math.hypot(drag.pt.x - drag.cx, drag.pt.y - drag.cy) || 1;
      const d1 = Math.hypot(pt.x - drag.cx, pt.y - drag.cy);
      setProp(c, 'scale', +clamp(drag.s0 * (d1 / d0), 0.02, 20).toFixed(3), u);
    } else {
      const a = (Math.atan2(pt.y - drag.cy, pt.x - drag.cx) * 180) / Math.PI + 90;
      let r = Math.round(a);
      if (ev.shiftKey) r = Math.round(r / 15) * 15;
      setProp(c, 'rot', ((r + 540) % 360) - 180, u);
    }
    drag.moved = true;
    drawFrame();
    refreshInspectorValues();
  });
  const up = () => {
    if (!drag) return;
    if (drag.moved) { pushUndo(drag.snap); changed(); }
    drag = null;
  };
  stage.addEventListener('pointerup', up);
  stage.addEventListener('pointercancel', up);
  new ResizeObserver(() => { resizeStage(); }).observe($('#stageWrap'));
}
