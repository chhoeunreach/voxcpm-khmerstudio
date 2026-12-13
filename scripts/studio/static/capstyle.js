'use strict';
/* ✨ Caption Style: one click turns every caption on a text track into a social-video style
   (TikTok/Reels/Shorts): big bold words, the word being read pops / gets a coloured box,
   numbers stand out, and long captions are cut into short phrases (1–3 words) timed to the speech. */

const CAP_STYLES = [
  { id: 'tiktok', label: 'TikTok Pop', desc: 'ពាក្យកំពុងអានធំ + លឿង', size: 0.092,
    props: { bold: true, color: '#ffffff', outline: 0.09, outlineColor: '#000000', box: false, shadow: true, capAnim: 'pop', hlColor: '#ffd60a' } },
  { id: 'pill', label: 'ប្រអប់ពណ៌', desc: 'ប្រអប់ស្វាយលើពាក្យកំពុងអាន', size: 0.086,
    props: { bold: true, color: '#ffffff', outline: 0.07, outlineColor: '#000000', box: false, shadow: false, capAnim: 'pill', hlColor: '#7c3aed' } },
  { id: 'karaoke', label: 'Karaoke', desc: 'ពណ៌រត់តាមការអាន', size: 0.082,
    props: { bold: true, color: '#ffffff', outline: 0.07, outlineColor: '#000000', box: false, shadow: true, capAnim: 'karaoke', hlColor: '#22d3ee' } },
  { id: 'reveal', label: 'លេចម្តងមួយពាក្យ', desc: 'ពាក្យលេចតាមការនិយាយ', size: 0.086,
    props: { bold: true, color: '#ffffff', outline: 0.08, outlineColor: '#000000', box: false, shadow: true, capAnim: 'revealhl', hlColor: '#ff4d6d' } },
  { id: 'neon', label: 'Neon', desc: 'បៃតងភ្លឺ · ស្រមោល', size: 0.082,
    props: { bold: true, color: '#ffffff', outline: 0.07, outlineColor: '#06281d', box: false, shadow: true, capAnim: 'highlight', hlColor: '#39ff14' } },
  { id: 'classic', label: 'Subtitle ធម្មតា', desc: 'ប្រអប់ខ្មៅ · គ្មានចលនា', size: 0.046,
    props: { bold: false, color: '#ffffff', outline: 0, outlineColor: '#000000', box: true, boxColor: '#000000', boxOpacity: 0.55, shadow: false, capAnim: 'none', hlColor: '#ffd60a' } },
];
const CAP_CHUNKS = [['keep', 'ទុកដដែល'], ['short', 'ខ្លី (~៣–៤ ពាក្យ)'], ['tiny', 'ខ្លីបំផុត (១–២ ពាក្យ · TikTok)']];
const CAP_POS = [['bottom', 'ខាងក្រោម'], ['lower', 'ពាក់កណ្តាលក្រោម (TikTok)'], ['center', 'កណ្តាល']];
const CS = { style: 'tiktok', chunk: 'tiny', pos: 'lower', emph: true };

function csDefaultsFor(p) {
  const vertical = p.height > p.width;
  return { chunk: vertical ? 'tiny' : 'short', pos: vertical ? 'lower' : 'bottom' };
}

/** Text tracks that hold captions (most clips first). */
function csTracks(p) {
  return p.tracks.filter(t => t.kind === 'text')
    .map(t => ({ t, n: p.clips.filter(c => c.track === t.id && c.type === 'text').length }))
    .filter(x => x.n).sort((a, b) => (b.t.subtitle ? 1 : 0) - (a.t.subtitle ? 1 : 0) || b.n - a.n);
}

const CS_WORDS = new Map();  // text -> Set of word-end offsets from the server (khmer-nltk)

/** Ask the server for word boundaries of these texts (khmer-nltk, much better than the browser's). */
async function csPrefetchWords(texts) {
  const todo = [...new Set(texts.map(t => String(t || '').replace(/\n+/g, ' ')))].filter(t => t && !CS_WORDS.has(t));
  if (!todo.length) return;
  try {
    const r = await api('/api/word-ends', { method: 'POST', body: { texts: todo } });
    if (r.ends) todo.forEach((t, i) => CS_WORDS.set(t, new Set(r.ends[i])));
  } catch { /* the browser's segmenter is used instead */ }
}

/** Character offsets where a word ends (null = no word segmenter: any syllable may end a phrase). */
function csWordEnds(text) {
  if (CS_WORDS.has(text)) return CS_WORDS.get(text);
  if (typeof Intl === 'undefined' || !Intl.Segmenter) return null;
  const ends = new Set();
  for (const s of new Intl.Segmenter('km', { granularity: 'word' }).segment(text)) ends.add(s.index + s.segment.length);
  return ends;
}

/** Cut one caption into short phrases timed like its word animation. */
function csChunk(c, maxW) {
  const text = String(c.text || '').replace(/\n+/g, ' ');
  const units = captionUnits(text);
  if (units.length < 2) return [c];
  const times = captionTimes({ ...c, text }, units);
  // Khmer has no spaces between words: cut only where a word ends (khmer-nltk on the server, else the browser's ICU)
  const ends = csWordEnds(text);
  const groups = [];
  let cur = [], w = 0, off = 0;
  units.forEach((u, i) => {
    cur.push(i); w += u.w; off += u.text.length;
    if (ends && !ends.has(off) && !ends.has(off - (u.text.length - u.text.trimEnd().length))) return;
    const brk = /[.,!?;:។៕៖]\s*$/.test(u.text);
    const left = units.slice(i + 1).reduce((s, x) => s + x.w, 0);
    if ((w >= maxW || (brk && w >= maxW * 0.45)) && left > maxW * 0.3) { groups.push(cur); cur = []; w = 0; }
  });
  if (cur.length) groups.push(cur);
  if (groups.length < 2) return [c];
  const end = c.start + c.dur;
  return groups.map((g, k) => {
    const n = deep(c);
    n.id = uid();
    n.text = g.map(i => units[i].text).join('').trim();
    n.start = snapFrame(c.start + Math.max(0, times[g[0]]));
    const next = k + 1 < groups.length ? c.start + Math.max(0, times[groups[k + 1][0]]) : end;
    n.dur = Math.max(0.2, snapFrame(next - n.start));
    delete n.capT0; delete n.capLen; delete n.voice;
    if (k > 0) n.fadeIn = 0;
    if (k + 1 < groups.length) n.fadeOut = 0;
    return n;
  });
}

let csCtx = null;
/** Shrink a caption whose widest line would not fit `maxW` px (the popped word is drawn bigger). */
function csFit(c, maxW, pop) {
  csCtx = csCtx || document.createElement('canvas').getContext('2d');
  csCtx.font = `${c.bold ? 700 : 400} ${c.size}px "${c.font || 'Kantumruy Pro'}"`;  // as textMetrics() in preview.js
  const w = Math.max(...String(c.text).split('\n').map(l => csCtx.measureText(l).width)) * (pop > 1 ? 1 + (pop - 1) * 0.5 : 1);
  if (w > maxW) c.size = Math.max(24, Math.floor(c.size * maxW / w));
}

/** Restyle every caption on `trackId` of project p (in place). Returns the number of captions after. */
function capStyleApply(p, trackId, styleId, opts = {}) {
  const st = CAP_STYLES.find(s => s.id === styleId) || CAP_STYLES[0];
  const W = p.width, H = p.height, base = Math.min(W, H);
  const size = Math.round(base * st.size);
  const chunk = opts.chunk || 'keep', pos = opts.pos || 'bottom';
  const maxW = chunk === 'tiny' ? 7 : chunk === 'short' ? 15 : 0;
  const y = H * ({ bottom: H > W ? 0.8 : 0.86, lower: 0.68, center: 0.5 }[pos] ?? 0.82);
  const out = [];
  for (const c of p.clips) {
    if (c.type !== 'text' || c.track !== trackId) { out.push(c); continue; }
    const parts = maxW ? csChunk(c, maxW) : [c];
    for (const n of parts) {
      Object.assign(n, deep(st.props), { size, x: W / 2, y, capEmph: !!opts.emph && st.props.capAnim !== 'none' });
      csFit(n, W * 0.9, st.props.capAnim === 'pop' ? CAP_POP : 1);
      n.outline = Math.round(n.size * (st.props.outline || 0) * 10) / 10;
      n.boxPad = Math.round(n.size * 0.2);
      if (n.kf) { delete n.kf.x; delete n.kf.y; }
      if (n.scale && Math.abs(n.scale - 1) > 1e-3 && !n.kf?.scale) n.scale = 1;
      out.push(n);
    }
  }
  p.clips = out;
  return out.filter(c => c.type === 'text' && c.track === trackId).length;
}

function openCaptionStyle(trackId = null) {
  const tracks = csTracks(S.p);
  if (!tracks.length) return toast('គ្មាន Caption ទេ — បង្កើត Caption ជាមុន (🌐 បកប្រែវីដេអូ · 🎙 សំឡេង AI · .srt)', true, 6000);
  const sel = selected().find(c => c.type === 'text');
  const tid = trackId || sel?.track || tracks[0].t.id;
  Object.assign(CS, csDefaultsFor(S.p));
  const opt = (v, l, on) => `<option value="${esc(v)}" ${on ? 'selected' : ''}>${esc(l)}</option>`;
  const sample = st => {
    const p = st.props, hl = p.hlColor;
    const w = (t, on) => {
      if (!on) return `<span>${t}</span>`;
      if (p.capAnim === 'pill') return `<span style="background:${hl};padding:0 4px">${t}</span>`;
      if (p.capAnim === 'pop') return `<span style="color:${hl};font-size:1.25em">${t}</span>`;
      if (p.capAnim === 'none') return `<span>${t}</span>`;
      return `<span style="color:${hl}">${t}</span>`;
    };
    const stroke = p.outline ? `-webkit-text-stroke:${Math.max(1, p.outline * 22)}px ${p.outlineColor};paint-order:stroke fill;` : '';
    const box = p.box ? `background:rgba(0,0,0,${p.boxOpacity});padding:2px 8px;` : '';
    return `<div class="cs-sample" style="color:${p.color};font-weight:${p.bold ? 700 : 400};${stroke}${box}">${w('សួស្តី', p.capAnim === 'karaoke')} ${w('ខ្មែរ', true)} ${p.capAnim === 'reveal' || p.capAnim === 'revealhl' ? '' : w('២០២៦', false)}</div>`;
  };
  const body = modal(`<h3>✨ Caption Style — ស្ទីល Caption សម្រាប់ TikTok / Reels / Shorts</h3>
    <div class="hint">ប្តូរ Caption ទាំងអស់លើ Track មួយក្នុងពេលតែមួយ · ពាក្យកំពុងអាន Pop/ប្រអប់ពណ៌ · លេខលេចធ្លោ · កាត់ជាឃ្លាខ្លីៗតាមការនិយាយ · Undo បាន (Ctrl+Z)</div>
    <label>Track</label><select id="csTrack">${tracks.map(x => opt(x.t.id, `${x.t.name} · ${x.n} Caption`, x.t.id === tid)).join('')}</select>
    <div class="cs-grid">${CAP_STYLES.map(st => `<button class="cs-card ${st.id === CS.style ? 'on' : ''}" data-style="${st.id}">
      ${sample(st)}<b>${esc(st.label)}</b><small>${esc(st.desc)}</small></button>`).join('')}</div>
    <div class="grid2">
      <div><label>ប្រវែងឃ្លា</label><select id="csChunk">${CAP_CHUNKS.map(([v, l]) => opt(v, l, v === CS.chunk)).join('')}</select></div>
      <div><label>ទីតាំង</label><select id="csPos">${CAP_POS.map(([v, l]) => opt(v, l, v === CS.pos)).join('')}</select></div>
    </div>
    <label class="check"><input id="csEmph" type="checkbox" ${CS.emph ? 'checked' : ''}> 🔢 លេខលេចធ្លោ (ពណ៌ Highlight ជានិច្ច · ឧ. ២០២៦, 100%, $5)</label>
    <div class="modal-actions"><button id="csClose">បិទ</button><button id="csGo" class="primary">✨ ដាក់ស្ទីល</button></div>`);
  $('.modal-card').classList.add('tr-wide');
  const q = s => body.querySelector(s);
  body.querySelectorAll('[data-style]').forEach(b => b.onclick = () => {
    CS.style = b.dataset.style;
    body.querySelectorAll('[data-style]').forEach(x => x.classList.toggle('on', x === b));
  });
  q('#csClose').onclick = closeModal;
  q('#csGo').onclick = async () => {
    Object.assign(CS, { chunk: q('#csChunk').value, pos: q('#csPos').value, emph: q('#csEmph').checked });
    const track = q('#csTrack').value;
    q('#csGo').disabled = true;
    if (CS.chunk !== 'keep') await csPrefetchWords(S.p.clips.filter(c => c.track === track && c.type === 'text').map(c => c.text));
    const before = S.p.clips.filter(c => c.track === track && c.type === 'text').length;
    let n = 0;
    commit(() => { n = capStyleApply(S.p, track, CS.style, CS); S.sel.clear(); });
    closeModal();
    const st = CAP_STYLES.find(s => s.id === CS.style);
    toast(`✨ ${st.label}: ${n} Caption${n !== before ? ` (កាត់ពី ${before} ជាឃ្លាខ្លីៗ)` : ''} — ចុច ▶ មើល`, false, 6000);
  };
}
