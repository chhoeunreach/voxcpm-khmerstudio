'use strict';
/* Panels (media, text, voice, transitions, looks), inspector, modals, keyboard, startup. */

/* ================================================================ inspector */
let inspEditing = false;
let refreshers = [];
function beginEdit() { if (!inspEditing) { pushUndo(); inspEditing = true; } }
function endEdit() { if (inspEditing) { inspEditing = false; changed({ inspector: false }); } }
function live() { computeTransitions(); S.dirty = true; scheduleSave(); requestDraw(); }
function refreshInspectorValues() { refreshers.forEach(f => f()); }

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el[k] = v;
    else if (v !== undefined && v !== null && v !== false) el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
}
function section(parent, title, extra) {
  const s = h('div', { class: 'insp-section' }, h('h4', {}, title, extra || ''));
  parent.append(s);
  return s;
}
function numProp(parent, label, get, set, o = {}) { // eslint-disable-line max-params
  const { min = 0, max = 1, step = 0.01, digits = 2 } = o;
  const range = h('input', { type: 'range', min, max, step });
  const num = h('input', { type: 'number', step });
  const fmt = v => {
    const s = (+v).toFixed(digits);
    return s.includes('.') ? s.replace(/\.?0+$/, '') : s;
  };
  const kc = o.kf?.clip, kk = o.kf?.key;
  if (kc) {
    // keyframe-able property: value at the playhead, edits write keyframes when the stopwatch is on
    get = () => valAt(kc, kk, localT(kc));
    set = v => setProp(kc, kk, v);
  }
  const row = h('div', { class: kc ? 'prop kf' : 'prop' });
  let sw, diamond, prevB, nextB;
  const refresh = () => {
    const v = get(); range.value = v; num.value = fmt(v);
    if (kc) {
      const keyed = !!keysOf(kc, kk);
      sw.classList.toggle('on', keyed);
      row.classList.toggle('keyed', keyed);
      diamond.classList.toggle('on', !!keyAt(kc, kk));
      diamond.textContent = keyAt(kc, kk) ? '◆' : '◇';
      const u = localT(kc), keys = keysOf(kc, kk) || [];
      prevB.disabled = !keys.some(([t]) => t < u - 1e-4);
      nextB.disabled = !keys.some(([t]) => t > u + 1e-4);
    }
  };
  range.oninput = () => { beginEdit(); set(+range.value); num.value = fmt(range.value); live(); if (kc) refresh(); };
  range.onchange = endEdit;
  num.onchange = () => { beginEdit(); set(+num.value); range.value = num.value; live(); endEdit(); };
  if (kc) {
    sw = h('button', { class: 'sw', title: 'Toggle animation (Stopwatch) — បើក/បិទ Keyframe', onclick: () => commit(() => toggleKeyframing(kc, kk)) }, '⏱');
    diamond = h('button', { title: 'Add/Remove keyframe នៅ Playhead', onclick: () => commit(() => toggleKeyAt(kc, kk)) }, '◇');
    const jump = dir => {
      const u = localT(kc), keys = keysOf(kc, kk) || [];
      const cand = dir < 0 ? keys.filter(([t]) => t < u - 1e-4).pop() : keys.find(([t]) => t > u + 1e-4);
      if (cand) seek(kc.start + cand[0]);
    };
    prevB = h('button', { title: 'Keyframe មុន', onclick: () => jump(-1) }, '◀');
    nextB = h('button', { title: 'Keyframe បន្ទាប់', onclick: () => jump(1) }, '▶');
    row.append(sw, h('span', {}, label), range, num, h('div', { class: 'kfnav' }, prevB, diamond, nextB));
  } else {
    row.append(h('span', {}, label), range, num);
  }
  refresh();
  refreshers.push(refresh);
  parent.append(row);
}
function selectProp(parent, label, get, set, options) {
  const sel = h('select', {}, options.map(([v, l]) => h('option', { value: v }, l)));
  sel.value = get();
  sel.onchange = () => { beginEdit(); set(sel.value); live(); endEdit(); renderInspector(); };
  refreshers.push(() => { sel.value = get(); });
  parent.append(h('div', { class: 'prop two' }, h('span', {}, label), sel));
}
function checkProp(parent, label, get, set) {
  const cb = h('input', { type: 'checkbox' });
  cb.checked = !!get();
  cb.onchange = () => { beginEdit(); set(cb.checked); live(); endEdit(); renderInspector(); };
  parent.append(h('label', { class: 'check' }, cb, label));
}
function colorProp(parent, label, get, set) {
  const inp = h('input', { type: 'color' });
  inp.value = get() || '#ffffff';
  inp.oninput = () => { beginEdit(); set(inp.value); live(); };
  inp.onchange = endEdit;
  parent.append(h('div', { class: 'prop two' }, h('span', {}, label), inp));
}
function timeProp(parent, label, get, set) {
  const num = h('input', { type: 'number', step: 1 / fps(), min: 0 });
  num.value = (+get()).toFixed(2);
  num.onchange = () => { commit(() => set(Math.max(0, snapFrame(+num.value)))); };
  refreshers.push(() => { num.value = (+get()).toFixed(2); });
  parent.append(h('div', { class: 'prop two' }, h('span', {}, label), num));
}

function renderInspector() {
  const root = $('#inspector');
  if (!root || !S.p) return;
  refreshers = [];
  root.innerHTML = '';
  const cs = selected();
  if (cs.length === 0) return renderProjectInspector(root);
  if (cs.length > 1) return renderMultiInspector(root, cs);
  const c = cs[0];
  const m = mediaOf(c);
  const W = S.p.width, H = S.p.height;

  const head = section(root, c.type === 'text' ? '🅣 អក្សរ' : `${c.type === 'audio' ? '♪' : c.type === 'image' ? '🖼' : '🎞'} ${m?.name || ''}`);
  timeProp(head, 'Start (s)', () => c.start, v => { c.start = v; overwrite(c.track, c.start, c.start + c.dur, new Set([c.id])); });
  timeProp(head, 'Duration (s)', () => c.dur, v => { c.dur = Math.min(Math.max(1 / fps(), v), maxDurFor(c)); overwrite(c.track, c.start, c.start + c.dur, new Set([c.id])); });
  if (c.type === 'video' || c.type === 'audio') {
    timeProp(head, 'In point (s)', () => c.in || 0, v => { c.in = Math.min(v, (m?.duration || 1e9) - 0.05); c.dur = Math.min(c.dur, maxDurFor(c)); });
    const sp = h('div', { class: 'kf-row' }, h('span', { class: 'hint' }, `Speed ${Math.round((c.speed || 1) * 100)}%`),
      ...[0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 4].map(v => h('button', {
        class: (c.speed || 1) === v ? 'primary' : '',
        onclick: () => commit(() => {
          const old = c.speed || 1;
          c.speed = v;
          c.dur = Math.min(snapFrame((c.dur * old) / v), maxDurFor(c));
        }),
      }, `${v}×`)));
    head.append(sp);
  }
  checkProp(head, 'Enabled (បើក Clip)', () => c.enabled !== false, v => { c.enabled = v; });

  if (c.type === 'text') {
    const ts = section(root, 'អត្ថបទ');
    const ta = h('textarea', { rows: 3 });
    ta.value = c.text || '';
    ta.oninput = () => { beginEdit(); c.text = ta.value; live(); };
    ta.onchange = endEdit;
    ts.append(ta);
    selectProp(ts, 'Font', () => c.font, v => { c.font = v; fontLoad(v); }, Object.keys(S.info.fonts || {}).map(f => [f, fontLabel(f)]).concat(S.info.fonts?.[c.font] ? [] : [[c.font, fontLabel(c.font)]]));
    ts.lastChild.firstChild.append(h('button', { class: 'fn-mini', title: 'មើល Font ទាំងអស់ជាមួយគំរូ / ទាញយក Font ខ្មែរ', onclick: () => openFonts() }, '🔤'));
    numProp(ts, 'ទំហំ', () => c.size, v => { c.size = v; }, { min: 10, max: 300, step: 1, digits: 0 });
    colorProp(ts, 'ពណ៌', () => c.color, v => { c.color = v; });
    checkProp(ts, 'Bold', () => c.bold, v => { c.bold = v; });
    checkProp(ts, 'ស្រមោល (Shadow)', () => c.shadow, v => { c.shadow = v; });
    checkProp(ts, 'ប្រអប់ផ្ទៃក្រោយ (Box)', () => c.box, v => { c.box = v; });
    if (c.box) {
      colorProp(ts, 'ពណ៌ប្រអប់', () => c.boxColor, v => { c.boxColor = v; });
      numProp(ts, 'Box opacity', () => c.boxOpacity ?? 0.6, v => { c.boxOpacity = v; });
      numProp(ts, 'Box padding', () => c.boxPad ?? 16, v => { c.boxPad = v; }, { min: 0, max: 60, step: 1, digits: 0 });
    } else {
      numProp(ts, 'Outline', () => c.outline || 0, v => { c.outline = v; }, { min: 0, max: 16, step: 0.5, digits: 1 });
      colorProp(ts, 'ពណ៌ Outline', () => c.outlineColor, v => { c.outlineColor = v; });
    }
    const linkedVoice = c.voice && clipById(c.voice);
    ts.append(h('button', {
      class: 'wide', title: 'បង្កើតសំឡេង AI ពីអក្សរនេះ ដាក់លើ Voice track ត្រង់ពេលចាប់ផ្តើមរបស់ Clip',
      onclick: () => narrateClips([c]),
    }, linkedVoice ? '🎙 បង្កើតសំឡេងពីអក្សរនេះម្តងទៀត' : '🎙 បង្កើតសំឡេងពីអក្សរនេះ'));
    const ca = section(root, '✨ ចលនា Caption (តាមពាក្យ)');
    selectProp(ca, 'ប្រភេទ', () => c.capAnim || 'none', v => { c.capAnim = v; }, CAP_ANIMS);
    if (c.capAnim && c.capAnim !== 'none') {
      colorProp(ca, 'ពណ៌ Highlight', () => c.hlColor || '#ffd60a', v => { c.hlColor = v; });
      ca.append(h('div', { class: 'hint' }, `${captionUnits(c.text).length} ពាក្យ · ចែកពេលតាមប្រវែងពាក្យ`));
    }
    ca.append(h('button', {
      class: 'wide', title: 'ចម្លង Font, ពណ៌, ប្រអប់, ចលនា ទៅ Caption ទាំងអស់លើ Track នេះ',
      onclick: () => commit(() => {
        const keys = ['font', 'size', 'color', 'bold', 'outline', 'outlineColor', 'box', 'boxColor', 'boxOpacity', 'boxPad', 'shadow', 'capAnim', 'hlColor', 'y', 'fadeIn', 'fadeOut'];
        let n = 0;
        for (const o of S.p.clips) {
          if (o === c || o.type !== 'text' || o.track !== c.track) continue;
          for (const key of keys) if (c[key] !== undefined) o[key] = deep(c[key]);
          n++;
        }
        toast(`✓ បានចម្លងស្ទីលទៅ ${n} Caption`);
      }),
    }, '⧉ ចម្លងស្ទីលទៅ Caption ទាំងអស់លើ Track នេះ'));
    ca.append(h('button', { class: 'wide accent', onclick: () => openCaptionStyle(c.track) }, '✨ Caption Style (TikTok / Reels) ...'));
    if (c.capAnim && c.capAnim !== 'none') {
      const em = h('input', { type: 'checkbox', checked: !!c.capEmph, onchange: e => commit(() => { c.capEmph = e.target.checked; }) });
      ca.append(h('label', { class: 'check' }, em, ' 🔢 លេខលេចធ្លោ'));
    }
  }

  if (c.type !== 'audio') {
    const mo = section(root, 'Motion', h('button', {
      title: 'Reset', onclick: () => commit(() => {
        Object.assign(c, { x: W / 2, y: H / 2, scale: 1, rot: 0 });
        for (const k of ['x', 'y', 'scale', 'rot']) if (c.kf) delete c.kf[k];
      }),
    }, '↺'));
    mo.append(h('div', { class: 'hint' }, '⏱ = បើក Keyframe · ◆ = បន្ថែម/លុប Keyframe នៅ Playhead · ◀ ▶ = លោតទៅ Keyframe'));
    const kfp = (l, k, o) => numProp(mo, l, null, null, { ...o, kf: { clip: c, key: k } });
    kfp('Position X', 'x', { min: -W, max: W * 2, step: 1, digits: 0 });
    kfp('Position Y', 'y', { min: -H, max: H * 2, step: 1, digits: 0 });
    kfp('Scale', 'scale', { min: 0.05, max: 4, step: 0.01 });
    kfp('Rotation°', 'rot', { min: -720, max: 720, step: 1, digits: 0 });
    checkProp(mo, 'Ease in/out (ចលនារលូន)', () => c.kfEase, v => { c.kfEase = v; });
    const presets = [
      ['Zoom in', { scale: [1, 1.18] }], ['Zoom out', { scale: [1.18, 1] }],
      ['Pan →', { scale: [1.15, 1.15], x: [W / 2 - W * 0.06, W / 2 + W * 0.06] }],
      ['Pan ←', { scale: [1.15, 1.15], x: [W / 2 + W * 0.06, W / 2 - W * 0.06] }],
      ['Pan ↑', { scale: [1.15, 1.15], y: [H / 2 + H * 0.06, H / 2 - H * 0.06] }],
    ];
    mo.append(h('div', { class: 'kf-row' }, h('span', { class: 'hint' }, 'Ken Burns:'), ...presets.map(([l, pr]) => h('button', {
      onclick: () => commit(() => {
        c.kf = {};
        Object.assign(c, { x: W / 2, y: H / 2, scale: 1 });
        for (const [k, [a0, b0]] of Object.entries(pr)) {
          if (a0 === b0) c[k] = a0;
          else c.kf[k] = [[0, a0], [c.dur, b0]];
        }
        c.kfEase = false;
      }),
    }, l))));
    if (c.type !== 'text') {
      selectProp(mo, 'Fit', () => c.fit || 'fit', v => { c.fit = v; }, [['fit', 'Fit (មានរបារ)'], ['fill', 'Fill (ពេញ/កាត់)'], ['blur', 'Blur fill (ព្រាលផ្ទៃក្រោយ)']]);
      checkProp(mo, 'Flip ផ្តេក', () => c.flipH, v => { c.flipH = v; });
      checkProp(mo, 'Flip បញ្ឈរ', () => c.flipV, v => { c.flipV = v; });
      const cr = section(root, 'Crop');
      c.crop ||= { l: 0, r: 0, t: 0, b: 0 };
      for (const [k, l] of [['l', 'ឆ្វេង'], ['r', 'ស្តាំ'], ['t', 'លើ'], ['b', 'ក្រោម']]) {
        numProp(cr, l, () => c.crop[k] || 0, v => { c.crop[k] = v; }, { min: 0, max: 0.45, step: 0.005, digits: 3 });
      }
    }

    const op = section(root, 'Opacity & Fade');
    numProp(op, 'Opacity', null, null, { min: 0, max: 1, step: 0.01, kf: { clip: c, key: 'opacity' } });
    numProp(op, 'Fade in (s)', () => c.fadeIn || 0, v => { c.fadeIn = v; }, { min: 0, max: Math.min(5, c.dur), step: 0.05 });
    numProp(op, 'Fade out (s)', () => c.fadeOut || 0, v => { c.fadeOut = v; }, { min: 0, max: Math.min(5, c.dur), step: 0.05 });
  }

  c.trans ||= { type: 'none', dur: 0.5 };
  const trs = section(root, '⇄ Transition (ចូល)');
  selectProp(trs, 'ប្រភេទ', () => c.trans.type, v => { c.trans.type = v; }, TRANSITIONS.map(t => [t.type, t.label]));
  if (c.trans.type !== 'none') numProp(trs, 'រយៈពេល (s)', () => c.trans.dur, v => { c.trans.dur = v; }, { min: 0.1, max: Math.max(0.2, Math.min(3, c.dur)), step: 0.05 });

  if (isVisual(c)) {
    c.fx ||= { ...FX_DEFAULT };
    const co = section(root, '🎨 Color', h('button', { title: 'Reset', onclick: () => commit(() => { c.fx = { ...FX_DEFAULT }; }) }, '↺'));
    const fxp = (l, k, o) => numProp(co, l, () => c.fx[k] ?? FX_DEFAULT[k], v => { c.fx[k] = v; }, o);
    fxp('Brightness', 'brightness', { min: 0, max: 2, step: 0.01 });
    fxp('Contrast', 'contrast', { min: 0, max: 2, step: 0.01 });
    fxp('Saturation', 'saturate', { min: 0, max: 3, step: 0.01 });
    fxp('Hue°', 'hue', { min: -180, max: 180, step: 1, digits: 0 });
    fxp('B&W', 'grayscale', { min: 0, max: 1, step: 0.01 });
    fxp('Sepia', 'sepia', { min: 0, max: 1, step: 0.01 });
    fxp('Blur', 'blur', { min: 0, max: 30, step: 0.5, digits: 1 });
    fxp('Vignette', 'vignette', { min: 0, max: 1, step: 0.01 });

    c.key ||= { on: false, color: '#00ff00', similarity: 0.3, blend: 0.1, spill: true };
    const ks = section(root, '🟩 Chroma Key (Green screen)');
    checkProp(ks, 'បើក Chroma Key (លុបពណ៌ផ្ទៃក្រោយ)', () => c.key.on, v => { c.key.on = v; });
    if (c.key.on) {
      ks.append(h('div', { class: 'kf-row' },
        h('button', { onclick: () => commit(() => { c.key.color = '#00ff00'; }) }, '🟩 បៃតង'),
        h('button', { onclick: () => commit(() => { c.key.color = '#0047bb'; }) }, '🟦 ខៀវ'),
        h('button', { class: 'primary', onclick: () => startColorPick(c) }, '🎯 យកពណ៌ពី Monitor')));
      colorProp(ks, 'ពណ៌ Key', () => c.key.color, v => { c.key.color = v; });
      numProp(ks, 'Similarity', () => c.key.similarity ?? 0.3, v => { c.key.similarity = v; }, { min: 0.01, max: 0.6, step: 0.005, digits: 3 });
      numProp(ks, 'Blend (គែមទន់)', () => c.key.blend ?? 0.1, v => { c.key.blend = v; }, { min: 0, max: 0.5, step: 0.005, digits: 3 });
      checkProp(ks, 'Spill suppression (លុបពណ៌បៃតងជាប់)', () => c.key.spill !== false, v => { c.key.spill = v; });
      if (c.fit === 'blur') ks.append(h('div', { class: 'hint' }, '⚠ Blur fill មិនដំណើរការជាមួយ Chroma Key (ប្រើ Fit ជំនួស)'));
    }
  }

  if (m?.tts) {
    const vs = section(root, '🎙 អត្ថបទសំឡេង AI');
    const ta = h('textarea', { rows: 4 });
    ta.value = m.tts.text || '';
    const linked = S.p.clips.filter(o => o.type === 'text' && o.voice === c.id).length;
    const btn = h('button', { class: 'primary wide', onclick: () => regenerateVoice(c, ta.value, btn) }, '🔄 កែអត្ថបទ → បង្កើតសំឡេងឡើងវិញ');
    vs.append(ta, btn, h('div', { class: 'hint' },
      `ប្រើសំឡេងដដែល (${S.info.presets?.[m.tts.preset]?.label || m.tts.preset || 'Custom'})${linked ? ` · Subtitle ${linked} បន្ទាត់នឹងបង្កើតឡើងវិញដែរ` : ''}`));
  }

  if (c.type === 'audio' || (c.type === 'video' && m?.hasAudio)) {
    const au = section(root, '🔊 Audio');
    const db = v => (v <= 0 ? '-∞' : (20 * Math.log10(v)).toFixed(1)) + ' dB';
    numProp(au, 'Volume', () => c.volume ?? 1, v => { c.volume = v; }, { min: 0, max: 3, step: 0.01 });
    au.append(h('div', { class: 'hint' }, `≈ ${db(c.volume ?? 1)}`));
    if (c.type === 'audio') {
      numProp(au, 'Fade in (s)', () => c.fadeIn || 0, v => { c.fadeIn = v; }, { min: 0, max: Math.min(10, c.dur), step: 0.05 });
      numProp(au, 'Fade out (s)', () => c.fadeOut || 0, v => { c.fadeOut = v; }, { min: 0, max: Math.min(10, c.dur), step: 0.05 });
    }
    checkProp(au, 'Mute', () => c.mute, v => { c.mute = v; });
    checkProp(au, 'Noise reduction (Export)', () => c.denoise, v => { c.denoise = v; });
    if (c.type === 'video') au.append(h('button', { class: 'wide', onclick: () => detachAudio(c) }, '🔊 Detach audio → Audio track'));
    au.append(h('button', { class: 'wide', onclick: () => autoCaption(c) }, '📝 បង្កើត Subtitle ពីសំឡេង (Speech-to-text)'));
  }
}

function renderMultiInspector(root, cs) {
  const s = section(root, `${cs.length} Clips បានជ្រើស`);
  const vis = cs.filter(c => c.type !== 'audio');
  s.append(h('div', { class: 'hint' }, 'ការកែខាងក្រោមអនុវត្តលើ Clip ទាំងអស់ដែលបានជ្រើស'));
  const sel = h('select', {}, TRANSITIONS.map(t => h('option', { value: t.type }, t.label)));
  sel.onchange = () => applyTransition(cs, sel.value);
  s.append(h('div', { class: 'prop two' }, h('span', {}, 'Transition'), sel));
  const fade = (k, label) => {
    const n = h('input', { type: 'number', step: 0.1, min: 0, value: 0 });
    n.onchange = () => commit(() => { for (const c of cs) c[k] = Math.min(+n.value, c.dur); });
    s.append(h('div', { class: 'prop two' }, h('span', {}, label), n));
  };
  fade('fadeIn', 'Fade in (s)');
  fade('fadeOut', 'Fade out (s)');
  if (vis.length) {
    const fit = h('select', {}, ['', 'fit', 'fill', 'blur'].map(v => h('option', { value: v }, v || '—')));
    fit.onchange = () => fit.value && commit(() => { for (const c of vis) if (isVisual(c)) c.fit = fit.value; });
    s.append(h('div', { class: 'prop two' }, h('span', {}, 'Fit'), fit));
  }
  const texts = cs.filter(c => c.type === 'text');
  if (texts.length) s.append(h('button', { class: 'wide', onclick: () => narrateClips(texts) }, `🎙 បង្កើតសំឡេងពីអក្សរ ${texts.length} Clip`));
  s.append(h('button', { class: 'wide danger', onclick: () => deleteClips([...S.sel]) }, '🗑 លុប Clip ទាំងនេះ'));
}

function renderProjectInspector(root) {
  const p = S.p;
  const s = section(root, '🎬 គម្រោង');
  const name = h('input', { type: 'text', value: p.name });
  name.onchange = () => commit(() => { p.name = name.value.trim() || 'Untitled'; $('#projName').textContent = p.name; });
  s.append(h('div', { class: 'prop two' }, h('span', {}, 'ឈ្មោះ'), name));
  s.append(h('div', { class: 'hint' }, `${p.width}×${p.height} · ${p.fps} fps · រយៈពេល ${tc(duration())} · ${p.clips.length} clips`));
  s.append(h('button', { class: 'wide', onclick: openSettings }, '⚙️ ប្តូរទំហំ / FPS'));
  colorProp(s, 'ពណ៌ផ្ទៃក្រោយ', () => p.bg, v => { p.bg = v; });

  p.audio ||= { loudnorm: true, lufs: -14, duck: true, duckAmount: 0.25 };
  const a = section(root, '🔊 Audio Master (Export)');
  checkProp(a, 'Loudness normalize (YouTube/TikTok)', () => p.audio.loudnorm, v => { p.audio.loudnorm = v; });
  if (p.audio.loudnorm) numProp(a, 'Target LUFS', () => p.audio.lufs ?? -14, v => { p.audio.lufs = v; }, { min: -24, max: -9, step: 1, digits: 0 });
  checkProp(a, 'Auto ducking (បន្ថយភ្លេងពេលនិយាយ)', () => p.audio.duck, v => { p.audio.duck = v; });
  if (p.audio.duck) numProp(a, 'ភ្លេងនៅសល់', () => p.audio.duckAmount ?? 0.25, v => { p.audio.duckAmount = v; }, { min: 0.05, max: 0.9, step: 0.05 });
  a.append(h('div', { class: 'hint' }, 'Ducking: Track role "music" ត្រូវបានបន្ថយពេល Track "voice" កំពុងនិយាយ (ចុចស្តាំលើ Track ដើម្បីប្តូរ role)'));

  const mk = section(root, '🔖 Markers');
  if (!(p.markers || []).length) mk.append(h('div', { class: 'hint' }, 'ចុច M ដើម្បីដាក់ Marker នៅ Playhead'));
  for (const m of p.markers || []) {
    const inp = h('input', { type: 'text', value: m.label || '' });
    inp.onchange = () => commit(() => { m.label = inp.value; });
    mk.append(h('div', { class: 'prop two' }, h('button', { onclick: () => seek(m.t) }, tc(m.t)), inp));
  }
  const tips = section(root, '💡 គន្លឹះ');
  tips.append(h('div', { class: 'hint', style: 'line-height:1.8' },
    '• ទាញ Media ទៅលើ Timeline · ចុចពីរដង = ដាក់នៅ Playhead', h('br'),
    '• អូសគែម Clip ដើម្បីកាត់ (Trim) · C = កាំបិត · S = Split', h('br'),
    '• ចុចលើរូបក្នុង Monitor ដើម្បីអូស / ពង្រីក / បង្វិល', h('br'),
    '• Ctrl + Scroll = Zoom timeline · Alt = បិទ Snap ពេលអូស'));
}

function openMediaPreview(m) {
  if (!S.p || !m) return;
  const isAudio = m.kind === 'audio';
  const isImage = m.kind === 'image';
  const isVideo = !isAudio && !isImage;
  const dur = Math.max(0, Number(m.duration) || 0);
  const safeEnd = isImage ? Math.max(0.1, Number(m.duration) || 5) : Math.max(0.1, dur || 0.1);
  const body = modal(`
    <h3>🎬 Preview / Trim មុនដាក់ Timeline</h3>
    <div class="hint" style="margin-bottom:8px;">${esc(m.name || 'Media')} · ${isImage ? 'Image' : (dur ? fmtDur(dur) + ` (${dur.toFixed(2)}s)` : 'Media')}</div>
    <div class="src-preview">
      <div>
        <div class="pv-wrap">
          ${isVideo ? `<video id="mpPlayer" controls playsinline src="${fileUrl(m.file)}"></video>`
            : isAudio ? `<div style="width:100%;padding:18px;"><div style="font-size:42px;text-align:center;margin-bottom:10px;">🎵</div><audio id="mpPlayer" controls src="${fileUrl(m.file)}" style="width:100%"></audio></div>`
            : `<img id="mpImage" src="${fileUrl(m.file || m.thumb || '')}" alt="preview">`}
        </div>
        ${!isImage ? `
        <div class="src-range" id="mpRange">
          <div class="sel" id="mpSel"></div>
          <div class="play" id="mpPlayhead"></div>
        </div>
        <div class="src-meta" id="mpMeta"></div>` : `<div class="src-meta" id="mpMeta"></div>`}
      </div>
      <div class="src-controls">
        ${!isImage ? `
          <label>In (ចាប់ផ្តើម) វិនាទី</label>
          <div class="row" style="gap:6px;">
            <input id="mpIn" type="number" min="0" step="0.01" value="0" style="flex:1;">
            <button id="mpSetIn" class="small" title="យកពេលវេលាឥឡូវជាចំណុច In">Set In</button>
          </div>
          <label>Out (បញ្ចប់) វិនាទី</label>
          <div class="row" style="gap:6px;">
            <input id="mpOut" type="number" min="0" step="0.01" value="${safeEnd.toFixed(2)}" style="flex:1;">
            <button id="mpSetOut" class="small" title="យកពេលវេលាឥឡូវជាចំណុច Out">Set Out</button>
          </div>
          <div class="row">
            <button id="mpPlayTrim" class="small">▶ លេងតាម Trim</button>
            <button id="mpReset" class="small">↺ Reset</button>
          </div>
          <div class="hint" style="margin-top:10px;">Tip: ដូច Premiere Pro — កំណត់ In/Out រួចចុច Insert ដើម្បីដាក់ចូល Timeline ត្រឹមផ្នែកដែលជ្រើស។</div>
        ` : `
          <label>Duration នៅលើ Timeline (វិនាទី)</label>
          <input id="mpDur" type="number" min="0.1" step="0.1" value="${safeEnd.toFixed(2)}">
          <div class="hint" style="margin-top:10px;">រូបភាពនឹងត្រូវដាក់ចូល Timeline តាមរយៈពេលនេះ។</div>
        `}
      </div>
    </div>
    <div class="src-actions">
      <div class="left">
        <span class="hint">ដាក់ចូល Track ស្វ័យប្រវត្តិត្រង់ Playhead</span>
      </div>
      <div class="right">
        <button id="mpCancel">បិទ</button>
        <button id="mpInsert" class="primary">＋ Insert ទៅ Timeline</button>
      </div>
    </div>
  `);
  $('.modal-card').classList.add('src-wide');

  const q = s => body.querySelector(s);
  const player = q('#mpPlayer');
  const inInp = q('#mpIn');
  const outInp = q('#mpOut');
  const meta = q('#mpMeta');
  const selBar = q('#mpSel');
  const playDot = q('#mpPlayhead');

  const mediaDur = () => {
    const d = Number(player?.duration);
    if (Number.isFinite(d) && d > 0) return d;
    return dur || 0;
  };

  const clampTrim = () => {
    const md = mediaDur();
    let s0 = Math.max(0, parseFloat(inInp?.value) || 0);
    let e0 = parseFloat(outInp?.value);
    if (!Number.isFinite(e0) || e0 <= 0) e0 = md || s0;
    if (md > 0) { s0 = Math.min(s0, md); e0 = Math.min(e0, md); }
    if (e0 <= s0) e0 = Math.min(md || (s0 + 0.1), s0 + Math.max(0.1, (md - s0) || 0.1));
    if (inInp) inInp.value = s0.toFixed(2);
    if (outInp) outInp.value = e0.toFixed(2);
    if (selBar && md > 0) {
      selBar.style.left = ((s0 / md) * 100) + '%';
      selBar.style.width = (Math.max(0, (e0 - s0) / md) * 100) + '%';
    }
    if (meta) {
      const len = Math.max(0, e0 - s0);
      meta.textContent = isImage
        ? `Duration: ${Number(q('#mpDur')?.value || 0).toFixed(2)}s`
        : `In ${s0.toFixed(2)}s · Out ${e0.toFixed(2)}s · Length ${len.toFixed(2)}s${md ? ` · Source ${md.toFixed(2)}s` : ''}`;
    }
    return { s0, e0 };
  };

  if (!isImage && player) {
    const syncPlayhead = () => {
      const md = mediaDur();
      if (playDot && md > 0) playDot.style.left = ((Math.max(0, player.currentTime || 0) / md) * 100) + '%';
    };
    player.addEventListener('loadedmetadata', () => {
      if (outInp && (!parseFloat(outInp.value) || parseFloat(outInp.value) <= 0)) outInp.value = mediaDur().toFixed(2);
      clampTrim();
      syncPlayhead();
    });
    player.addEventListener('timeupdate', () => { syncPlayhead(); if (player._mpStopAt && player.currentTime >= player._mpStopAt - 0.05) { player.pause(); player._mpStopAt = null; } });
    inInp?.addEventListener('change', clampTrim);
    outInp?.addEventListener('change', clampTrim);
    q('#mpSetIn').onclick = () => { if (inInp) inInp.value = (player.currentTime || 0).toFixed(2); clampTrim(); };
    q('#mpSetOut').onclick = () => { if (outInp) outInp.value = (player.currentTime || 0).toFixed(2); clampTrim(); };
    q('#mpReset').onclick = () => { if (inInp) inInp.value = '0.00'; if (outInp) outInp.value = mediaDur().toFixed(2); clampTrim(); };
    q('#mpPlayTrim').onclick = async () => {
      const { s0, e0 } = clampTrim();
      try { player.currentTime = s0; } catch {}
      player._mpStopAt = e0;
      await player.play().catch(() => {});
    };
    // click range to seek
    q('#mpRange').onclick = ev => {
      const md = mediaDur(); if (!md) return;
      const r = ev.currentTarget.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
      try { player.currentTime = ratio * md; } catch {}
      syncPlayhead();
    };
  } else if (isImage) {
    q('#mpDur')?.addEventListener('change', clampTrim);
  }

  q('#mpCancel').onclick = closeModal;
  q('#mpInsert').onclick = () => {
    const kind = m.kind === 'audio' ? 'audio' : 'video';
    const tr = firstTrack(kind, t => kind !== 'audio' || t.role !== 'voice') || firstTrack(kind);
    if (!tr) return toast('គ្មាន Track សមស្រប', true);
    if (isImage) {
      const d = Math.max(0.1, parseFloat(q('#mpDur')?.value) || 5);
      commit(() => {
        const c = newMediaClip(m, tr.id, S.t);
        c.dur = snapFrame(d);
        addClipAt(c);
        S.sel = new Set([c.id]);
      });
      closeModal();
      toast('✓ បានដាក់រូបភាពចូល Timeline');
      return;
    }
    const { s0, e0 } = clampTrim();
    const len = Math.max(1 / fps(), e0 - s0);
    commit(() => {
      const c = newMediaClip(m, tr.id, S.t);
      c.in = s0;
      c.dur = snapFrame(len);
      // keep within source bounds
      const md = mediaDur();
      if (md > 0) c.dur = snapFrame(Math.min(c.dur, Math.max(1 / fps(), md - c.in)));
      addClipAt(c);
      S.sel = new Set([c.id]);
    });
    closeModal();
    toast(`✓ បានដាក់ចូល Timeline (${(len).toFixed(2)}s)`);
  };

  // initial meta
  clampTrim();
}

/* ================================================================ media panel */
function renderMedia() {
  const grid = $('#mediaGrid');
  grid.innerHTML = '';
  const items = Object.values(S.p.media);
  if (!items.length) grid.append(h('div', { class: 'hint' }, 'មិនទាន់មាន Media — ចុច Import ឬទាញឯកសារមកទីនេះ'));
    for (const m of items) {
    const used = S.p.clips.some(c => c.media === m.id);
    const thumb = h('div', { class: 'thumb' });
    if (m.thumb) thumb.style.backgroundImage = `url('${fileUrl(m.thumb)}')`;
    else thumb.textContent = m.kind === 'audio' ? '🎵' : m.kind === 'image' ? '🖼' : '🎬';
    const selected = (S.mediaSel || new Set()).has(m.id);
    const item = h('div', { class: `media-item${selected ? ' selected' : ''}`, draggable: 'true', title: `${m.name}\nClick = ជ្រើស/ដកជ្រើស · Double-click = Preview/Trim មុនដាក់ Timeline` },
      thumb,
      h('span', { class: 'badge' }, `${m.kind === 'image' ? 'IMG' : fmtDur(m.duration)}${used ? ' ✓' : ''}`),
      h('div', { class: 'meta' }, m.name),
      h('button', {
        class: 'pv', title: 'Preview / Trim មុនដាក់ Timeline', onclick: ev => {
          ev.stopPropagation();
          openMediaPreview(m);
        },
      }, '▶'),
      h('button', {
        class: 'del', title: 'លុប', onclick: ev => {
          ev.stopPropagation();
          if (used && !confirm('Media នេះកំពុងប្រើលើ Timeline។ លុប Clip ទាំងនោះផង?')) return;
          commit(() => { S.p.clips = S.p.clips.filter(c => c.media !== m.id); delete S.p.media[m.id]; }, { media: true });
        },
      }, '×'));
    item.ondragstart = ev => { ev.dataTransfer.setData('x-media', m.id); ev.dataTransfer.effectAllowed = 'copy'; };
    item.onclick = ev => {
      if (ev.target.closest('.del') || ev.target.closest('.pv')) return;
      if (!S.mediaSel) S.mediaSel = new Set();
      if (S.mediaSel.has(m.id)) S.mediaSel.delete(m.id); else S.mediaSel.add(m.id);
      item.classList.toggle('selected', S.mediaSel.has(m.id));
    };
    item.ondblclick = () => openMediaPreview(m);
    grid.append(item);
  }
  const ref = $('#ttsRef');
  const cur = ref.value;
  ref.innerHTML = '<option value="">— គ្មាន —</option>' + items.filter(m => m.kind === 'audio' || m.hasAudio)
    .map(m => `<option value="${m.id}">${esc(m.name)}</option>`).join('');
  ref.value = cur;
}

function uploadFiles(files, onDone) {
  if (!files.length || !S.pid) return;
  const fd = new FormData();
  for (const f of files) fd.append('files', f, f.name);
  const state = $('#uploadState');
  const xhr = new XMLHttpRequest();
  xhr.open('POST', `/api/projects/${S.pid}/media`);
  xhr.upload.onprogress = e => { if (e.lengthComputable) state.textContent = `⬆ Upload ${Math.round((e.loaded / e.total) * 100)}%...`; };
  xhr.upload.onload = () => { state.textContent = '⏳ កំពុងវិភាគ (Thumbnail / Waveform / Proxy)...'; };
  xhr.onload = () => {
    state.textContent = '';
    let res;
    try { res = JSON.parse(xhr.responseText); } catch { return toast('Import បរាជ័យ', true); }
    if (xhr.status >= 400) return toast(res.detail || 'Import បរាជ័យ', true);
    commit(() => {
      for (const m of res.media) S.p.media[m.id] = m;
      if (res.subtitles?.length) addSubtitles(res.subtitles, 0);
    }, { media: true });
    if (res.media.length) toast(`✓ បាន Import ${res.media.length} ឯកសារ`);
    if (onDone && res.media.length) onDone(res.media);
    if (res.subtitles?.length) toast(`✓ បានដាក់ Subtitle ${res.subtitles.length} បន្ទាត់`);
    if (res.errors?.length) toast(res.errors.join('\n'), true, 7000);
  };
  xhr.onerror = () => { state.textContent = ''; toast('Upload បរាជ័យ', true); };
  xhr.send(fd);
  state.textContent = `⬆ កំពុង Upload ${files.length} ឯកសារ...`;
}

/* ================================================================ text / transitions / looks */
function renderPresetPanels() {
  const tp = $('#textPresets');
  tp.innerHTML = '';
  TEXT_PRESETS.forEach((p, i) => {
    const b = h('button', { draggable: 'true', style: `font-family:'${p.font || 'Kantumruy Pro'}'` }, p.label, h('small', {}, p.desc));
    b.onclick = () => addTextAtPlayhead(p);
    b.ondragstart = ev => ev.dataTransfer.setData('x-text', String(i));
    tp.append(b);
  });
  const tl = $('#transList');
  tl.innerHTML = '';
  for (const t of TRANSITIONS) {
    const b = h('button', { draggable: 'true' }, t.label, h('small', {}, t.desc));
    b.onclick = () => applyTransition(selected(), t.type);
    b.ondragstart = ev => ev.dataTransfer.setData('x-trans', t.type);
    tl.append(b);
  }
  const ll = $('#looksList');
  ll.innerHTML = '';
  for (const l of LOOKS) {
    const sw = h('div', { class: 'look-swatch', style: `filter:${cssFilter({ ...FX_DEFAULT, ...l.fx }, 1)}` });
    const b = h('button', {}, sw, l.label);
    b.onclick = () => {
      const vis = selected().filter(isVisual);
      if (!vis.length) return toast('សូមជ្រើស Clip វីដេអូ ឬរូបភាពជាមុនសិន');
      commit(() => { for (const c of vis) c.fx = { ...FX_DEFAULT, ...l.fx }; });
    };
    ll.append(b);
  }
}

/* ================================================================ voice (TTS) */

const VoiceProg = (() => {
  let timer = null;
  let startedAt = 0;
  let running = false;
  let hidden = false;
  let pct = 0;
  let msg = '';
  let step = '';
  let doneState = false;

  const els = () => ({
    box: $('#voiceProg'),
    chip: $('#voiceProgChip'),
    chipText: $('#voiceProgChipText'),
    msg: $('#voiceProgMsg'),
    fill: $('#voiceProgFill'),
    pct: $('#voiceProgPct'),
    step: $('#voiceProgStep'),
    title: document.querySelector('.voice-prog-title'),
  });

  function render() {
    const e = els();
    if (!e.box) return;
    e.msg.textContent = msg || '';
    e.fill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
    e.pct.textContent = `${Math.round(Math.max(0, Math.min(100, pct)))}%`;
    e.step.textContent = step || '';
    e.chipText.textContent = running ? `${Math.round(pct)}%` : (doneState ? '✓' : `${Math.round(pct)}%`);
    e.chip.classList.toggle('hidden', !(running || hidden || doneState));
    e.chip.classList.toggle('running', !!running);
    e.box.classList.toggle('hidden', !(!hidden && (running || doneState || msg)));
    if (e.title) e.title.textContent = doneState ? '✅ បង្កើតសំឡេងរួចរាល់' : '🎙 កំពុងបង្កើតសំឡេង';
  }

  function stopTimer() { if (timer) { clearInterval(timer); timer = null; } }

  function start(label, opts = {}) {
    running = true;
    doneState = false;
    hidden = false;
    startedAt = performance.now();
    pct = Math.max(0, opts.pct || 0);
    msg = label || 'កំពុងបង្កើតសំឡេង...';
    step = opts.step || '';
    stopTimer();
    if (opts.indeterminate) {
      timer = setInterval(() => {
        if (!running) return;
        const secs = (performance.now() - startedAt) / 1000;
        const target = 90 * (1 - Math.exp(-secs / 25)); // ease toward 90% while waiting
        if (pct < target) pct = target;
        step = `${Math.round(secs)}s`;
        render();
      }, 400);
    }
    render();
  }

  function update(label, nextPct, nextStep) {
    if (typeof label === 'string') msg = label;
    if (Number.isFinite(nextPct)) pct = Math.max(pct, Math.max(0, Math.min(100, nextPct)));
    if (typeof nextStep === 'string') step = nextStep;
    render();
  }

  function done(label) {
    running = false;
    doneState = true;
    pct = 100;
    if (label) msg = label;
    stopTimer();
    render();
  }

  function error(label) {
    running = false;
    doneState = false;
    if (label) msg = label;
    stopTimer();
    render();
  }

  function hide() { hidden = true; render(); }
  function show() { hidden = false; render(); }
  function toggle() { hidden = !hidden; render(); }
  function close() { running = false; doneState = false; hidden = true; msg = ''; step = ''; pct = 0; stopTimer(); render(); }

  function bind() {
    $('#voiceProgHide')?.addEventListener('click', hide);
    $('#voiceProgClose')?.addEventListener('click', close);
    $('#voiceProgChip')?.addEventListener('click', toggle);
  }

  return { start, update, done, error, hide, show, close, bind, get running() { return running; } };
})();

/** Current voice settings from the 🎙 panel (everything except the text). */
function ttsParams() {
  return {
    preset: $('#ttsPreset').value, style: $('#ttsStyle').value, model: $('#ttsModel').value, device: $('#ttsDevice').value,
    cfg: +$('#ttsCfg').value, steps: +$('#ttsSteps').value, pause_ms: +$('#ttsPause').value, max_chars: +$('#ttsMax').value,
    ref_media: $('#ttsRef').value || null, ref_text: $('#ttsRefText').value, speak_numbers: $('#ttsNums').checked,
    lang_mode: ($('#ttsLang') || {}).value || 'auto',
    lang_split: !!$('#ttsLangSplit')?.checked,
    prosody: $('#ttsProsody')?.checked !== false, verify: +($('#ttsVerify')?.value || 0),
    voice: TV.selV[0] || null,
  };
}
// Only Khmer, English and Chinese are read automatically. Any other language (Thai, Vietnamese, Korean,
// Japanese…) is asked first (once per page load). Yes -> "native" mode for that text; No -> skipped.
const ASK_LANGS = [
  ['ថៃ', /[\u0E00-\u0E7F]/], ['ឡាវ', /[\u0E80-\u0EFF]/], ['ភូមា', /[\u1000-\u109F]/],
  ['វៀតណាម', /[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]/i],
  ['កូរ៉េ', /[\u1100-\u11FF\u3130-\u318F\uAC00-\uD7AF]/], ['ជប៉ុន', /[\u3040-\u30FF]/],
  ['អារ៉ាប់', /[\u0600-\u06FF\u0750-\u077F]/], ['ហេប្រឺ', /[\u0590-\u05FF]/], ['ហិណ្ឌូ', /[\u0900-\u097F]/],
  ['ក្រិក', /[\u0370-\u03FF]/], ['រុស្ស៊ី', /[\u0400-\u04FF]/],
];
let otherLangAnswer = null;
function askOtherLang(text, params) {
  if (params.lang_mode === 'native') return params;
  const found = ASK_LANGS.filter(([, rx]) => rx.test(text || '')).map(([name]) => name);
  if (!found.length) return params;
  if (otherLangAnswer === null) otherLangAnswer = confirm(`អត្ថបទមានភាសា ${found.join(' · ')}។\nAI អានតែ ខ្មែរ អង់គ្លេស ចិន ដោយស្វ័យប្រវត្តិ។ អានភាសានេះដែរឬ?\n\nOK = អានតាមភាសាដើម · Cancel = រំលង (មិនអាន)`);
  return otherLangAnswer ? { ...params, lang_mode: 'native' } : params;
}
async function requestTTS(text, params = ttsParams()) {
  params = askOtherLang(text, params);
  await saveNow(); // the server reads the clone sample from the saved project (a fresh recording may not be saved yet)
  return api(`/api/projects/${S.pid}/tts`, { method: 'POST', body: { ...params, text } });
}
const voiceTrack = () => firstTrack('audio', t => t.role === 'voice') || firstTrack('audio');

/**
 * Voice for text clips already on the timeline (selected captions, or a whole subtitle track = dubbing).
 * Each voice starts where its text clip starts. With "fit", a voice longer than the room before the
 * next caption is sped up (max 1.6x) so it never runs into the next line.
 */
function narrateClips(textClips) {
  const list = textClips.filter(c => c.type === 'text' && c.text?.trim()).sort((a, b) => a.start - b.start);
  if (!list.length) return toast('គ្មានអក្សរសម្រាប់អាន', true);
  const tr = voiceTrack();
  if (!tr) return toast('គ្មាន Audio track', true);
  const body = modal(`<h3>🎙 បង្កើតសំឡេងពីអក្សរ (${list.length} Clip)</h3>
    <div class="hint">ប្រើការកំណត់សំឡេងពីផ្ទាំង 🎙 សំឡេង AI (${esc(S.info.presets?.[$('#ttsPreset').value]?.label || 'Custom')}) · ដាក់លើ Track "${esc(tr.name)}" ត្រង់ពេលចាប់ផ្តើមរបស់អក្សរនីមួយៗ</div>
    <label class="check"><input id="nrFit" type="checkbox" checked> បង្រួមល្បឿនសំឡេងឱ្យសមនឹងពេល Subtitle (អតិបរមា 1.6×)</label>
    <label class="check"><input id="nrDur" type="checkbox" checked> ពង្រីក Subtitle ឱ្យស្មើប្រវែងសំឡេង (បើមានកន្លែងទំនេរ)</label>
    <div class="hint">⚠ សំឡេងចាស់នៅលើ Track "${esc(tr.name)}" ក្នុងចន្លោះដដែលនឹងត្រូវជំនួស · Undo បាន (Ctrl+Z)</div>
    <div id="nrBox" class="hidden"><div class="progress"><div id="nrBar"></div></div><div id="nrProg" class="hint"></div></div>
    <div class="modal-actions"><button id="nrClose">បិទ</button><button id="nrGo" class="primary">🎙 ចាប់ផ្តើម</button></div>`);
  const q = s => body.querySelector(s);
  q('#nrClose').onclick = closeModal;
  q('#nrGo').onclick = async () => {
    const fit = q('#nrFit').checked, grow = q('#nrDur').checked, params = ttsParams();
    let stop = false;
    q('#nrGo').disabled = true;
    q('#nrBox').classList.remove('hidden');
    const cancel = h('button', { onclick: () => { stop = true; cancel.disabled = true; } }, '⏹ ឈប់');
    q('#nrClose').replaceWith(cancel);
    exportPoll = setInterval(() => {}, 1e6); // keeps the dialog open while working
    VoiceProg.start(`កំពុងបង្កើតសំឡេងពីអក្សរ (0/${list.length})`, { pct: 0 });
    const done = [], t0 = performance.now();
    for (let i = 0; i < list.length && !stop; i++) {
      const pct = Math.round((i / Math.max(1, list.length)) * 100);
      const secs = Math.round((performance.now() - t0) / 1000);
      q('#nrProg').textContent = `⏳ ${i + 1}/${list.length} · ${secs}s · ${list[i].text.slice(0, 40)}`;
      q('#nrBar').style.width = `${pct}%`;
      VoiceProg.update(`កំពុងបង្កើតសំឡេង ${i + 1}/${list.length}`, pct, `${i + 1}/${list.length} · ${secs}s`);
      try {
        done.push({ c: list[i], res: await requestTTS(list[i].text, params) });
      } catch (e) {
        VoiceProg.error(`បរាជ័យ: ${e.message}`);
        toast(`TTS បរាជ័យ: ${e.message}`, true, 8000);
        break;
      }
    }
    clearInterval(exportPoll); exportPoll = null;
    if (done.length) {
      commit(() => {
        const sel = new Set();
        const allOnTrack = id => S.p.clips.filter(o => o.type === 'text' && o.track === id).sort((a, b) => a.start - b.start);
        for (const { c, res } of done) {
          S.p.media[res.media.id] = res.media;
          const v = newMediaClip(res.media, tr.id, c.start);
          const next = allOnTrack(c.track).find(o => o.start > c.start + EPS);
          const room = next ? next.start - c.start : Infinity;
          if (fit && v.dur > room) {
            v.speed = Math.min(1.6, v.dur / room);
            v.dur = snapFrame(v.dur / v.speed);
          }
          if (grow && v.dur > c.dur) c.dur = snapFrame(Math.min(v.dur, room));
          c.voice = v.id;
          addClipAt(v);
          sel.add(v.id);
        }
        S.sel = sel;
      }, { media: true });
    }
    closeModal();
    const n = done.length;
    if (stop) VoiceProg.error(`បានឈប់ · បង្កើតបាន ${n} Clip`);
    else VoiceProg.done(`បានបង្កើតសំឡេង ${n} Clip`);
    toast(stop ? `⏹ បានឈប់ · បង្កើតបាន ${n} Clip` : `✅ បានបង្កើតសំឡេង ${n} Clip`, false, 5000);
  };
}

/** Change the text of an AI voice clip and generate it again with the same voice settings. */
async function regenerateVoice(c, text, btn) {
  const m = mediaOf(c);
  if (!m?.tts) return;
  text = text.trim();
  if (!text) return toast('សូមវាយអត្ថបទ', true);
  btn.disabled = true;
  const old = btn.textContent;
  btn.textContent = '⏳ កំពុងបង្កើត...';
  try {
    const res = await requestTTS(text, { ...m.tts });
    commit(() => {
      S.p.media[res.media.id] = res.media;
      const speed = c.speed || 1;
      c.media = res.media.id;
      c.in = 0;
      c.dur = snapFrame(res.media.duration / speed);
      overwrite(c.track, c.start, c.start + c.dur, new Set([c.id]));
      // captions that came with this voice are rebuilt from the new sentences
      const linked = S.p.clips.filter(o => o.type === 'text' && o.voice === c.id);
      if (linked.length) {
        const keep = deep(linked[0]);
        S.p.clips = S.p.clips.filter(o => !linked.includes(o));
        const style = {};
        for (const k of ['font', 'size', 'color', 'bold', 'outline', 'outlineColor', 'box', 'boxColor', 'boxOpacity', 'boxPad', 'shadow', 'capAnim', 'hlColor', 'x', 'y', 'kf', 'kfEase', 'fadeIn', 'fadeOut']) {
          if (keep[k] !== undefined) style[k] = keep[k];
        }
        addSubtitles(res.segments.map(s => ({ ...s, start: s.start / speed, end: s.end / speed })), c.start, { ...style, voice: c.id }, keep.track);
      }
    }, { media: true });
    toast('✅ បានបង្កើតសំឡេងថ្មី');
  } catch (e) {
    toast(`TTS បរាជ័យ: ${e.message}`, true, 8000);
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}

/** Text made ready to be read aloud: no links, markdown, doubled punctuation or stray symbols. */
function cleanForSpeech(t) {
  t = t.replace(/\uFEFF/g, '').replace(/[\u200B-\u200D\u2060\u00A0]/g, ' ');
  t = t.replace(/\r\n?/g, '\n').replace(/\t/g, ' ');
  // remove URLs / emails
  t = t.replace(/https?:\/\/\S+/gi, ' ');
  t = t.replace(/\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b/g, ' ');
  // remove markdown/code markers but keep readable text
  t = t.replace(/```[\s\S]*?```/g, m => m.replace(/```/g, ' '));
  t = t.replace(/`([^`]+)`/g, '$1');
  t = t.replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1');
  t = t.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '$1');
  t = t.replace(/[*_~#>]+/g, ' ');
  // clean bullets / numbering artifacts at line starts
  t = t.replace(/^\s*[-•·●▪◦]+\s*/gm, '');
  t = t.replace(/^\s*\d+[.)]\s+/gm, '');
  // normalize quotes/brackets for speech
  t = t.replace(/[“”«»]/g, '"').replace(/[‘’]/g, "'");
  t = t.replace(/[()\[\]{}<>]/g, ' ');
  // normalize punctuation for native Khmer speaking
  t = t.replace(/\.{3,}/g, '។');
  t = t.replace(/\.{2}/g, '។');
  t = t.replace(/([!?])\1+/g, '$1');
  t = t.replace(/([។៕])\1+/g, '$1');
  t = t.replace(/\s*:\s*/g, '៖ ');
  t = t.replace(/\s*;\s*/g, '។ ');
  // keep punctuation attached, remove extra spaces
  t = t.replace(/[ ]{2,}/g, ' ');
  t = t.replace(/ *\n */g, '\n');
  t = t.replace(/\n{3,}/g, '\n\n');
  t = t.replace(/\s+([,\.!?។៕៖])/g, '$1');
  t = t.replace(/([។៕!?])\s*(?=[^\s\n])/g, '$1 ');
  // remove stray symbols (keep Khmer, Latin, numbers, basic punctuation)
  t = t.replace(/[^\u1780-\u17FF\u19E0-\u19FF0-9A-Za-z\s,\.!?។៕៖ៗ'"%\-]/g, ' ');
  t = t.replace(/[ ]{2,}/g, ' ');
  t = t.split('\n').map(l => l.trim().replace(/\s{2,}/g, ' ')).filter((l, i, arr) => !(l === '' && arr[i - 1] === '')).join('\n').trim();
  return t;
}
function initVoicePanel() {
  const ps = $('#ttsPreset');
  const esc = v => String(v).replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
  ps.innerHTML = '<option value="">(គ្មាន)</option>' + Object.entries(S.info.presets || {})
    .map(([k, p]) => `<option value="${esc(k)}">${esc(p.label || k)}</option>`).join('');
  ps.value = S.info.presets?.reading ? 'reading' : (S.info.presets?.teacher ? 'teacher' : '');
  const apply = () => {
    const p = S.info.presets?.[ps.value] || {};
    $('#ttsStyle').value = p.style || '';
    $('#ttsCfg').value = p.cfg_value ?? 2; $('#ttsSteps').value = p.inference_timesteps ?? 10;
    $('#ttsPause').value = p.pause_ms ?? 250;
    $('#ttsSample').disabled = !p.sample;
    syncOutputs();
  };
  ps.onchange = apply;
  $('#ttsSample').onclick = () => {
    const p = S.info.presets?.[ps.value] || {};
    if (p.sample) $('#ttsText').value = p.sample;
  };
  const renderModelOptions = () => {
    const q = ($('#ttsModelSearch')?.value || '').trim().toLowerCase();
    const models = (S.info.models || []).filter(m => !q || String(m).toLowerCase().includes(q));
    const list = $('#ttsModelList');
    const inp = $('#ttsModel');
    const cur = inp.value;
    if (list) list.innerHTML = models.map(m => `<option value="${esc(String(m))}"></option>`).join('');
    if (!cur && (S.info.models || []).length) inp.value = S.info.models[0];
  };
  renderModelOptions();
  $('#ttsModelSearch')?.addEventListener('input', renderModelOptions);
  const syncOutputs = () => {
    $('#ttsCfgV').textContent = $('#ttsCfg').value;
    $('#ttsStepsV').textContent = $('#ttsSteps').value;
    $('#ttsPauseV').textContent = $('#ttsPause').value;
    $('#ttsMaxV').textContent = $('#ttsMax').value;
  };
  ['#ttsCfg', '#ttsSteps', '#ttsPause', '#ttsMax'].forEach(s => { $(s).oninput = syncOutputs; });
  apply();
  initVoices();
  $('#ttsCapAnim').innerHTML = CAP_ANIMS.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('');
  $('#ttsCapAnim').value = 'karaoke';
  $('#btnTTS').onclick = async () => {
    const text = $('#ttsText').value.trim();
    if (!text) return toast('សូមវាយអត្ថបទជាមុនសិន', true);
    if (ttsIsBatch()) return runTTSBatch(text);  // several voices/styles, or a multi-speaker story
    $('#ttsResults').innerHTML = '';
    const btn = $('#btnTTS'), state = $('#ttsState');
    btn.disabled = true;
    const t0 = performance.now();
    VoiceProg.start('កំពុងបង្កើតសំឡេង... (លើកដំបូងអាចយូរ ១–៣ នាទី)', { pct: 2, indeterminate: true });
    const timer = setInterval(() => {
      const secs = Math.round((performance.now() - t0) / 1000);
      state.textContent = `⏳ កំពុងបង្កើតសំឡេង... ${secs}s (លើកដំបូងត្រូវផ្ទុក Model ១–៣ នាទី)`;
    }, 500);
    try {
      const res = await requestTTS(text);
      const start = snapFrame(S.t);
      const place = $('#ttsPlace').checked && voiceTrack();
      commit(() => {
        S.p.media[res.media.id] = res.media; // always kept in Media (drag it onto the timeline later)
        if (!place) return;
        const c = newMediaClip(res.media, voiceTrack().id, start);
        addClipAt(c);
        if ($('#ttsSubs').checked) addSubtitles(res.segments, start, { voice: c.id, capAnim: $('#ttsCapAnim').value });
        S.sel = new Set([c.id]);
      }, { media: true });
      state.textContent = `✅ រួចរាល់ (${res.media.duration.toFixed(1)}s, ${res.segments.length} ប្រយោគ)${place ? '' : ' · នៅក្នុង Media'}`;
      VoiceProg.done(`រួចរាល់ (${res.media.duration.toFixed(1)}s, ${res.segments.length} ប្រយោគ)`);
      const url = fileUrl(res.media.file);
      $('#ttsAudio').src = url;
      $('#ttsDownload').href = url;
      $('#ttsDownload').setAttribute('download', `${text.replace(/\s+/g, ' ').slice(0, 30).trim() || 'voice'}.wav`);
      $('#ttsResult').classList.remove('hidden');
    } catch (e) {
      state.textContent = '';
      VoiceProg.error(`បរាជ័យ: ${e.message}`);
      toast(`TTS បរាជ័យ: ${e.message}`, true, 8000);
    } finally {
      clearInterval(timer);
      btn.disabled = false;
    }
  };

  // text from a .txt file (UTF-8; Windows Notepad UTF-16 also works)
  const count = () => { $('#ttsCount').textContent = `${$('#ttsText').value.length} តួអក្សរ`; };
  $('#ttsText').addEventListener('input', count);
  $('#ttsTxtFile').onchange = async e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    const buf = new Uint8Array(await f.arrayBuffer());
    const utf16 = buf[0] === 0xff && buf[1] === 0xfe;
    $('#ttsText').value = new TextDecoder(utf16 ? 'utf-16le' : 'utf-8').decode(buf).replace(/^﻿/, '');
    count();
    toast(`✓ បានបើក ${f.name}`);
  };
  $('#ttsOptimize').onclick = () => {
    const el = $('#ttsText');
    let t = el.value || '';
    if (!t.trim()) return toast('មិនមានអត្ថបទទេ', true);
    const before = t.length;
    t = cleanForSpeech(t);
    el.value = t;
    count();
    toast(`✓ Optimize រួច (សម្រាប់ការនិយាយធម្មជាតិ) (${before} → ${t.length} តួអក្សរ)`);
  };

  // voice-clone sample: upload a file, or record from the microphone; either is selected right away
  const useAsRef = media => {
    const m = media.find(x => x.kind === 'audio' || x.hasAudio);
    if (!m) return;
    $('#ttsRef').value = m.id;
    $('#ttsRecState').textContent = `✓ ${m.name} (${m.duration.toFixed(1)}s)${m.duration > 20 ? ' · ⚠ វែងពេក ល្អបំផុត ៥–១៥s' : ''}`;
  };
  $('#ttsRefFile').onchange = e => { uploadFiles([...e.target.files], useAsRef); e.target.value = ''; };
  let rec = null;
  $('#ttsRec').onclick = async () => {
    const b = $('#ttsRec'), st = $('#ttsRecState');
    if (rec) { rec.stop(); return; }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } });
    } catch (err) {
      return toast(`មិនអាចបើក Microphone: ${err.message}`, true, 6000);
    }
    const chunks = [];
    rec = new MediaRecorder(stream);
    rec.ondataavailable = ev => { if (ev.data.size) chunks.push(ev.data); };
    const t0 = performance.now();
    const tick = setInterval(() => {
      const s = (performance.now() - t0) / 1000;
      st.textContent = `🔴 កំពុងថត ${s.toFixed(0)}s — អានអត្ថបទឱ្យច្បាស់ ៥–១៥ វិនាទី`;
      if (s >= 30) rec?.stop();
    }, 250);
    rec.onstop = () => {
      clearInterval(tick);
      stream.getTracks().forEach(t => t.stop());
      rec = null;
      b.textContent = '🎤 ថតសំឡេង';
      b.classList.remove('danger');
      const blob = new Blob(chunks, { type: chunks[0]?.type || 'audio/webm' });
      if ((performance.now() - t0) < 2500) { st.textContent = 'ខ្លីពេក សូមថតម្តងទៀត'; return; }
      st.textContent = '⬆ កំពុងរក្សាទុក...';
      uploadFiles([new File([blob], `voice_sample_${Date.now()}.webm`, { type: blob.type })], useAsRef);
    };
    rec.start();
    b.textContent = '⏹ ឈប់ថត';
    b.classList.add('danger');
  };

  $('#ttsRefFromTimeline').onclick = () => {
    const c = selected().find(x => (x.type === 'audio' || x.type === 'video') && mediaOf(x)?.hasAudio)
      || (S.sel.size ? clipById([...S.sel][0]) : null);
    if (!c || !((c.type === 'audio' || c.type === 'video') && mediaOf(c)?.hasAudio)) {
      return toast('សូមជ្រើស Clip សំឡេង/វីដេអូ នៅលើ Timeline ជាមុន', true);
    }
    useClipAsVoiceModel(c);
  };
  $('#ttsRefSaveModel').onclick = async () => {
    const refId = $('#ttsRef').value;
    const m = S.p?.media?.[refId];
    if (!m || !(m.kind === 'audio' || m.hasAudio)) return toast('សូមជ្រើស/Upload សំណាកសំឡេង Clone ជាមុន', true);
    const name = (m.name || '').replace(/\.[^.]+$/, '').replace(/[_\-]+/g, ' ').trim() || `Voice ${m.id.slice(0,4)}`;
    const exists = (TV.voices || []).some(v => String(v.name || '').trim().toLowerCase() === name.toLowerCase());
    if (exists) return toast(`រំលង: មានឈ្មោះ "${name}" រួចហើយ`, true);
    const btn = $('#ttsRefSaveModel');
    btn.disabled = true; btn.textContent = '⏳...';
    try {
      let r = null;
      try {
        r = await api(`/api/projects/${S.pid}/media-to-voices`, { method: 'POST', body: { items: [{ id: m.id, start: 0, end: Math.min(m.duration || 20, 20), name }], media_ids: [m.id] } });
      } catch (err) {
        const msg = String(err.message || '');
        if (!(msg.includes('Not Found') || msg.includes('404'))) throw err;
        const v = await api('/api/voices', { method: 'POST', body: { name, gender: 'male', age: 'adult', desc: `Cloned from media: ${name}`, note: 'Auto-imported from Clone sample' } });
        const wavBlob = await trimAudioToWavBlob(fileUrl(m.file), 0, Math.min(m.duration || 20, 20));
        const fd = new FormData();
        fd.append('file', wavBlob, `${name}.wav`);
        const res = await fetch(`/api/voices/${encodeURIComponent(v.id)}/upload`, { method: 'POST', body: fd });
        const txt = await res.text();
        let data = {}; try { data = txt ? JSON.parse(txt) : {}; } catch {}
        if (!res.ok) throw new Error(data.detail || txt || `HTTP ${res.status}`);
        r = { created: [{ id: v.id, name, voice: data }], skipped: [] };
      }
      if ((r.created?.length || 0) > 0) {
        toast(`✓ បានបង្កើត Voice Model: ${name}`);
        await loadVoices();
        const newId = r.created[0]?.id;
        if (newId && !TV.selV.includes(newId)) { TV.selV = [newId, ...TV.selV].slice(0, 8); renderVoiceChips(); }
      } else {
        const reason = r.skipped?.[0]?.reason || 'skip';
        toast(`រំលង: ${reason === 'exists' ? 'មានឈ្មោះរួចហើយ' : reason}`, true);
      }
    } catch (e) {
      toast(`Save Voice Model មិនបាន: ${e.message}`, true, 7000);
    } finally {
      btn.disabled = false; btn.textContent = '💾 ដាក់ជា Model';
    }
  };
}

function useClipAsVoiceModel(clip) {
  const m = mediaOf(clip);
  if (!m || !(m.kind === 'audio' || m.hasAudio)) return toast('Clip នេះគ្មានសំឡេងទេ', true);
  renderMedia();
  const sel = $('#ttsRef');
  sel.value = m.id;
  if (sel.value !== m.id) {
    const opt = document.createElement('option');
    opt.value = m.id; opt.textContent = m.name;
    sel.append(opt);
    sel.value = m.id;
  }
  const st = $('#ttsRecState');
  if (st) st.textContent = `✓ បានយកពី Timeline: ${m.name} (${(m.duration || 0).toFixed(1)}s)${(m.duration || 0) > 20 ? ' · ⚠ វែងពេក ល្អបំផុត ៥–១៥s' : ''}`;
  const tab = document.querySelector('.tabs[data-tabs] button[data-tab="voice"]');
  if (tab) tab.click();
  const details = sel?.closest('details');
  if (details) details.open = true;
  toast(`🎤 បានដាក់ "${m.name}" ជា Voice Model (Clone)`);
}
window.useClipAsVoiceModel = useClipAsVoiceModel;

/* ================================================================ modals */
function modal(html) {
  $('#modalBody').innerHTML = html;
  $('#modal').classList.remove('hidden');
  return $('#modalBody');
}
function closeModal() {
  const a = document.querySelector('#modalBody audio');
  if (a) { try { a.pause(); a.src = ''; } catch {} }
  const v = document.querySelector('#modalBody video');
  if (v) { try { v.pause(); v.removeAttribute('src'); v.load(); } catch {} }
  $('#modal').classList.add('hidden');
  $('.modal-card').className = 'modal-card';
  if (exportPoll) { clearInterval(exportPoll); exportPoll = null; }
}

const RES_PRESETS = [
  ['1920x1080', '16:9 Full HD (YouTube)'], ['3840x2160', '16:9 4K'], ['1280x720', '16:9 HD 720p'],
  ['1080x1920', '9:16 TikTok / Reels / Shorts'], ['1080x1080', '1:1 Facebook / Instagram'], ['1080x1350', '4:5 Instagram Post'],
];

async function openProjects() {
  const list = await api('/api/projects');
  const body = modal(`<h3>📁 គម្រោង (Projects)</h3>
    <div class="grid2"><div><label>ឈ្មោះគម្រោងថ្មី</label><input id="npName" type="text" value="គម្រោងថ្មី"></div>
    <div><label>ទំហំ</label><select id="npRes">${RES_PRESETS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></div></div>
    <button id="npCreate" class="primary wide">＋ បង្កើតគម្រោងថ្មី</button>
    <label style="margin-top:14px">គម្រោងដែលមាន</label>
    <div class="proj-list">${list.map(p => `<div class="item" data-id="${p.id}"><span><b>${esc(p.name)}</b> <span class="hint">${p.width}×${p.height} · ${new Date(p.mtime * 1000).toLocaleString()}</span></span>
      <button data-del="${p.id}" title="លុប">🗑</button></div>`).join('') || '<div class="hint">គ្មាន</div>'}</div>
    <div class="modal-actions"><button id="mClose">បិទ</button></div>`);
  body.querySelector('#mClose').onclick = closeModal;
  body.querySelector('#npCreate').onclick = async () => {
    const [w, hh] = body.querySelector('#npRes').value.split('x').map(Number);
    await saveNow();
    const r = await api('/api/projects', { method: 'POST', body: { name: body.querySelector('#npName').value, width: w, height: hh } });
    closeModal();
    await openProject(r.id);
  };
  body.querySelector('.proj-list').onclick = async ev => {
    const del = ev.target.closest('[data-del]');
    if (del) {
      ev.stopPropagation();
      if (del.dataset.del === S.pid) return toast('មិនអាចលុបគម្រោងដែលកំពុងបើក', true);
      if (!confirm('លុបគម្រោងនេះ និង Media ទាំងអស់?')) return;
      await api(`/api/projects/${del.dataset.del}`, { method: 'DELETE' });
      return openProjects();
    }
    const it = ev.target.closest('.item');
    if (it) { await saveNow(); closeModal(); await openProject(it.dataset.id); }
  };
}

function openSettings() {
  const p = S.p;
  const cur = `${p.width}x${p.height}`;
  const body = modal(`<h3>⚙️ ការកំណត់គម្រោង</h3>
    <label>ទំហំវីដេអូ (Sequence)</label>
    <select id="stRes">${RES_PRESETS.map(([v, l]) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${l} (${v})</option>`).join('')}
      <option value="custom" ${RES_PRESETS.some(r => r[0] === cur) ? '' : 'selected'}>Custom...</option></select>
    <div class="grid2"><div><label>Width</label><input id="stW" type="number" value="${p.width}"></div><div><label>Height</label><input id="stH" type="number" value="${p.height}"></div></div>
    <label>Frame rate</label><select id="stFps">${[24, 25, 30, 50, 60].map(f => `<option ${f === p.fps ? 'selected' : ''}>${f}</option>`).join('')}</select>
    <label class="check"><input id="stScale" type="checkbox" checked> កែទីតាំង Clip តាមទំហំថ្មី</label>
    <div class="modal-actions"><button id="mCancel">បោះបង់</button><button id="mOk" class="primary">រក្សាទុក</button></div>`);
  const res = body.querySelector('#stRes');
  res.onchange = () => { if (res.value !== 'custom') { const [w, hh] = res.value.split('x'); body.querySelector('#stW').value = w; body.querySelector('#stH').value = hh; } };
  body.querySelector('#mCancel').onclick = closeModal;
  body.querySelector('#mOk').onclick = () => {
    const w = Math.round(+body.querySelector('#stW').value / 2) * 2, hh = Math.round(+body.querySelector('#stH').value / 2) * 2;
    if (w < 64 || hh < 64) return toast('ទំហំមិនត្រឹមត្រូវ', true);
    const rescale = body.querySelector('#stScale').checked;
    commit(() => {
      const sx = w / p.width, sy = hh / p.height, sm = Math.min(sx, sy);
      if (rescale) {
        for (const c of p.clips) {
          if (c.x !== undefined) c.x *= sx;
          if (c.y !== undefined) c.y *= sy;
          if (c.kf?.x) c.kf.x = c.kf.x.map(([t, v]) => [t, v * sx]);
          if (c.kf?.y) c.kf.y = c.kf.y.map(([t, v]) => [t, v * sy]);
          if (c.type === 'text') c.size = Math.round(c.size * sm);
        }
      }
      p.width = w; p.height = hh; p.fps = +body.querySelector('#stFps').value;
    });
    $('#projRes').textContent = `${w}×${hh}`;
    closeModal();
    resizeStage();
  };
}

let exportPoll = null;
function openExport() {
  if (!S.p.clips.length) return toast('Timeline នៅទទេ', true);
  pause();
  const nv = S.info.nvenc;
  const inP = S.p.inPoint, outP = S.p.outPoint;
  const hasRange = inP != null && outP != null && outP > inP;
  const infoLine = r => `${S.p.width}×${S.p.height} · ${S.p.fps} fps · ${tc(r ? outP - inP : duration())}`;
  const body = modal(`<h3>⬆ Export</h3>
    <div class="hint" id="exTop">${infoLine(hasRange)}</div>
    <div class="grid2">
      <div><label>ទម្រង់</label><select id="exFmt"><option value="mp4">MP4 វីដេអូ (H.264 + AAC)</option><option value="mp3">MP3 សំឡេងតែប៉ុណ្ណោះ</option><option value="wav">WAV សំឡេង</option><option value="srt">SRT Subtitle</option></select></div>
      <div><label>គុណភាព</label><select id="exQ"><option value="high">ខ្ពស់ (High)</option><option value="medium">មធ្យម</option><option value="small">ឯកសារតូច</option></select></div>
      <div><label>Encoder</label><select id="exEnc"><option value="auto">${nv ? 'GPU NVENC (លឿន)' : 'Auto'}</option><option value="libx264">CPU x264 (គុណភាពល្អបំផុត)</option></select></div>
      <div><label>ឈ្មោះឯកសារ</label><input id="exName" type="text" value="${esc(S.p.name)}"></div>
    </div>
    ${hasRange ? `<label class="check"><input id="exRange" type="checkbox" checked> Export តែចន្លោះ In → Out (${fmtDur(inP)}–${fmtDur(outP)})</label>` : ''}
    ${(() => {  // CC BY music/SFX used in this video: their authors must be credited
      const credits = [...new Set(S.p.clips.filter(c => c.enabled !== false).map(c => S.p.media[c.media]?.credit).filter(Boolean))];
      return credits.length ? `<div class="al-credits">⚠ <b>Credit</b> (ដាក់ក្នុងការពិពណ៌នាវីដេអូ — លក្ខខណ្ឌ CC BY):
        <pre id="exCredits" style="white-space:pre-wrap;margin:4px 0">${esc(credits.join('\n'))}</pre>
        <button id="exCopyCred">📋 Copy Credit</button></div>` : '';
    })()}
    <div class="modal-actions"><button id="exFolder">📂 Folder</button><button id="exClose">បិទ</button><button id="exGo" class="primary">⬆ ចាប់ផ្តើម Export</button></div>`);
  const exRange = body.querySelector('#exRange');
  if (exRange) exRange.onchange = () => { body.querySelector('#exTop').textContent = infoLine(exRange.checked); };
  body.querySelector('#exClose').onclick = closeModal;
  const cc = body.querySelector('#exCopyCred');
  if (cc) cc.onclick = () => navigator.clipboard.writeText(body.querySelector('#exCredits').textContent).then(() => toast('📋 បាន Copy Credit'));
  body.querySelector('#exFolder').onclick = () => api(`/api/projects/${S.pid}/open-folder`, { method: 'POST', body: {} });
  body.querySelector('#exGo').onclick = async () => {
    const options = {
      format: body.querySelector('#exFmt').value, quality: body.querySelector('#exQ').value,
      encoder: body.querySelector('#exEnc').value, filename: body.querySelector('#exName').value,
    };
    if (exRange?.checked) options.range = [inP, outP];
    const fmt = options.format, isAudio = fmt === 'mp3' || fmt === 'wav';
    // the settings make way for the same progress view as Text → video; ← brings them back
    const form = [...body.children];
    const run = h('div', { id: 'exRun' });
    form.forEach(el => el.classList.add('dv-away'));
    body.appendChild(run);
    const back = () => { prog.stop(); run.remove(); form.forEach(el => el.classList.remove('dv-away')); };
    const mb = n => (n >= 1 << 30 ? `${(n / (1 << 30)).toFixed(2)} GB` : `${(n / (1 << 20)).toFixed(1)} MB`);
    const encName = e => ({ h264_nvenc: 'GPU NVENC', libx264: 'CPU x264' }[e] || e || '');
    let job = null;
    const prog = dvProgress(run, ['prepare', 'encode', 'finish'], {
      title: `⬆ កំពុង Export ${fmt.toUpperCase()}…`, doneTitle: '✅ Export រួចរាល់!', doneSub: '', tab: 'Export',
      defs: {
        prepare: ['🧩', 'រៀបចំ Timeline · Caption · Effects'],
        encode: [isAudio ? '🎧' : '🎞', isAudio ? 'Mix និង Encode សំឡេង' : 'Render និង Encode វីដេអូ'],
        finish: ['📦', 'បញ្ចប់ និងរក្សាទុកឯកសារ'],
      },
      stageOf: j => (j.stage === 'encode' ? 'encode' : j.stage === 'finish' ? 'finish' : 'prepare'),
      describe: j => j.stage === 'encode'
        ? `${isAudio ? '🎧' : '🎞'} ${j.total ? `${tc(j.done_s || 0)} / ${tc(j.total)}` : ''}${j.encoder ? ` · ${encName(j.encoder)}` : ''}`
        : j.stage === 'finish' ? '📦 កំពុងបញ្ចប់ឯកសារ…' : '🧩 កំពុងរៀបចំ Timeline…',
      stats: j => [
        j.speed ? `<span title="ល្បឿនធៀបនឹងពេលពិត">⚡ <b>${j.speed.toFixed(1)}×</b></span>` : '',
        j.fps && !isAudio ? `<span>🎞 <b>${Math.round(j.fps)}</b> fps</span>` : '',
        j.size > 50000 ? `<span title="ទំហំឯកសារ">💾 <b>${mb(j.size)}</b></span>` : '',
      ].join(''),
      onCancel: () => { if (job) api(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {}); },
      onBack: back,
    });
    exportPoll = setInterval(() => {}, 1e6); // keeps the dialog open while working
    try {
      await saveNow();
      job = (await api(`/api/projects/${S.pid}/export`, {
        method: 'POST', body: { project: S.p, options },
      })).job;
    } catch (e) {
      clearInterval(exportPoll); exportPoll = null;
      return prog.fail(e.message, false);
    }
    clearInterval(exportPoll);
    exportPoll = setInterval(async () => {
      let st;
      try { st = await api(`/api/jobs/${job}`); } catch { return; }
      if (st.status === 'running') return prog.update(st);
      clearInterval(exportPoll); exportPoll = null;
      if (st.status === 'done') {
        prog.update({ ...st, stage: 'finish', eta: 0 });  // final size and speed
        prog.done();
        const isVid = st.url.endsWith('.mp4');
        const res = h('div', { class: 'dvp-result' });
        res.innerHTML = `${isVid ? `<video src="${st.url}" controls></video>` : /\.(mp3|wav)$/.test(st.url) ? `<audio src="${st.url}" controls></audio>` : ''}
          <div class="hint dvp-path">${esc(st.output)}${st.size ? ` · ${mb(st.size)}` : ''}</div>
          <div class="modal-actions"><a class="btn primary" href="${st.url}" download>⬇ ទាញយក</a><button data-x="folder">📂 Folder</button>
          <button data-x="again">← Export ម្តងទៀត</button><button data-x="close">បិទ</button></div>`;
        run.querySelector('.dvp > .modal-actions').remove();
        run.querySelector('.dvp').appendChild(res);
        res.querySelector('[data-x="folder"]').onclick = () => api(`/api/projects/${S.pid}/open-folder`, { method: 'POST', body: {} });
        res.querySelector('[data-x="again"]').onclick = back;
        res.querySelector('[data-x="close"]').onclick = () => { prog.stop(); closeModal(); };
        return;
      }
      if (st.status === 'error') {
        const tail = String(st.error || '').trim().split('\n').slice(-12).join('\n');
        return prog.fail('Export បរាជ័យ — សូមមើលព័ត៌មានខាងក្រោម', false, tail);
      }
      prog.fail('ឯកសារ Export ពាក់កណ្តាលត្រូវបានលុប', true);
    }, 500);
  };
}

function openHelp() {
  const keys = [
    ['Space / K', 'Play / Pause'], ['J / L', 'ថយ / ទៅមុខ ៥ វិនាទី'], ['← / →', '១ Frame (Shift = ១ វិនាទី)'],
    ['↑ / ↓', 'Edit point មុន / បន្ទាប់'], ['Home / End', 'ដើម / ចុង'], ['V', 'Selection tool'], ['C', 'Razor (កាំបិត)'],
    ['S / Ctrl+K', 'Split នៅ Playhead'], ['Delete', 'លុប Clip'], ['Shift+Delete', 'Ripple delete'],
    ['Ctrl+C / Ctrl+V', 'Copy / Paste នៅ Playhead'], ['Ctrl+D', 'Duplicate'], ['Alt+← / →', 'រំកិល Clip ១ Frame'],
    ['Ctrl+Z / Ctrl+Shift+Z', 'Undo / Redo'], ['M', 'Marker'], ['N', 'បើក/បិទ Snap'], ['+ / −', 'Zoom timeline'],
    ['I / O', 'In point / Out point'], ['Ctrl+Shift+X', 'លុប In / Out'],
    ['Drag លើកន្លែងទទេ', 'ជ្រើស Clip ច្រើន (Box select) · Shift = បន្ថែម'], ['Shift / Ctrl + Click', 'បន្ថែម / ដក Clip ពីការជ្រើស'],
    ['Alt + Drag Clip', '⧉ Clone (ចម្លង) — ច្បាប់ដើមនៅដដែល'], ['Drag Clip ច្រើន', 'ផ្លាស់ទីជាក្រុម · ឡើង/ចុះ Track'],
    ['\\', 'Fit timeline'], ['Ctrl+A', 'ជ្រើសទាំងអស់'], ['Ctrl+S', 'Save'], ['Ctrl+E', 'Export'], ['Esc', 'លែងជ្រើស'],
  ];
  const body = modal(`<h3>⌨️ Keyboard shortcuts</h3><div class="keys">${keys.map(([k, d]) => `<div><kbd>${esc(k)}</kbd></div><div>${d}</div>`).join('')}</div>
    <div class="modal-actions"><button id="mClose">បិទ</button></div>`);
  body.querySelector('#mClose').onclick = closeModal;
}

/* ================================================================ document -> video */
function openDocVideo(mode = 'doc') {
  const presets = S.info.presets || {};
  const opt = (v, l, sel) => `<option value="${esc(v)}" ${sel ? 'selected' : ''}>${esc(l)}</option>`;
  const ai = { result: null, mode };
  const body = modal(`<h3>🎬 បង្កើតវីដេអូពីអត្ថបទ</h3>
    <div class="dv-tabs"><button id="dvTabDoc" data-mode="doc">📄 ឯកសារ (Word / PowerPoint)</button><button id="dvTabAi" data-mode="ai">✍ AI សរសេរ Script ពីប្រធានបទ</button></div>
    <div id="dvDocBox">
    <div class="hint">ឯកសារ .pptx ឬ .docx → Slide/រូបភាព + សំឡេង AI ខ្មែរ + Caption មានចលនា → គម្រោងថ្មីដែលកែបាន</div>
    <label>ឯកសារ (.pptx / .docx / .txt — .txt: បន្ទាត់ទទេ = Scene ថ្មី)</label>
    <input id="dvFile" type="file" accept=".pptx,.docx,.txt">
    </div>
    <div id="dvAiBox">
      <div class="hint">វាយប្រធានបទ (ខ្មែរ ឬ English) → AI សរសេរ Script ជា Scene → អ្នកពិនិត្យ/កែ → សំឡេង AI + Caption + ភ្លេង → គម្រោងថ្មី</div>
      <label>ប្រធានបទ / គំនិត <span class="hint">— ឬចុចគំនិតខាងក្រោម</span></label>
      <textarea id="dvTopic" rows="2" placeholder="ឧ. អត្ថប្រយោជន៍នៃការផឹកទឹកឱ្យបានគ្រប់គ្រាន់ · គន្លឹះសន្សំលុយសម្រាប់និស្សិត · ប្រវត្តិប្រាសាទអង្គរវត្ត"></textarea>
      <div id="dvIdeas" class="dv-ideas">
        <div class="dv-idea-head"><span class="dv-idea-title">💡 គំនិតវីដេអូ</span><span id="dvIdeaHint" class="hint"></span></div>
        <div id="dvIdeaTabs" class="dv-idea-tabs"><span class="hint">⏳ កំពុងផ្ទុកគំនិត...</span></div>
        <div id="dvIdeaList" class="dv-idea-list"></div>
      </div>
      <div class="grid3">
        <div><label>រយៈពេល</label><select id="dvLen">${[[30, '30 វិនាទី'], [45, '45 វិនាទី'], [60, '1 នាទី'], [90, '1.5 នាទី'], [120, '2 នាទី'], [180, '3 នាទី'], [300, '5 នាទី']].map(([v, l]) => opt(v, l, v === 60)).join('')}</select></div>
        <div><label>ស្ទីល</label><select id="dvTone">${[['educational', '📚 អប់រំ / ពន្យល់'], ['tips', '💡 គន្លឹះ (List)'], ['news', '📰 ព័ត៌មាន'], ['story', '📖 រឿងនិទាន'], ['promo', '🛍 ផ្សព្វផ្សាយលក់'], ['motivation', '🔥 លើកទឹកចិត្ត'], ['funny', '😄 កំប្លែង']].map(([v, l]) => opt(v, l, v === 'educational')).join('')}</select></div>
        <div><label>ភាសា Script</label><select id="dvLang">${opt('km', 'ខ្មែរ', true)}${opt('en', 'English')}</select></div>
      </div>
      <div class="dv-ai-row"><button id="dvWrite" class="primary">✍ AI សរសេរ Script</button><button id="dvRewrite" class="hidden" title="សរសេរ Script ផ្សេង">🔄 សរសេរម្តងទៀត</button><span id="dvAiProg" class="hint"></span></div>
      <div id="dvTopicEnBox" class="hidden"><label>AI យល់ប្រធានបទថា (English · កែបាន ប្រសិនបើខុស រួចចុច 🔄)</label><input id="dvTopicEn" type="text"></div>
      <div id="dvScriptBox" class="hidden">
        <label>Script (កែបាន · បន្ទាត់ទី១ខ្លី = ចំណងជើង Scene · បន្ទាត់ទទេ = Scene ថ្មី)</label>
        <textarea id="dvScript" rows="12" class="dv-script"></textarea>
        <div id="dvScriptInfo" class="hint"></div>
        <div id="dvWarn" class="dv-warn"></div>
      </div>
      <label class="check"><input id="dvStock" type="checkbox" checked> 🖼 រូបថតពិតតាម Scene (Wikimedia Commons · ឥតគិតថ្លៃ · Credit អូតូ)</label>
      <details id="dvVisBox" class="hidden"><summary>🔍 ពាក្យស្វែងរករូបភាព (English · កែបាន)</summary><div id="dvVis" class="dv-vis"></div></details>
      <div><label>ភ្លេងផ្ទៃក្រោយ</label><select id="dvMusic">${opt('@auto', '🎵 AI ជ្រើសពីបណ្ណាល័យ (តាមស្ទីល)', true)}${opt('', '— គ្មាន —')}</select></div>
    </div>
    <div class="grid2">
      <div><label>ឈ្មោះគម្រោង</label><input id="dvName" type="text" placeholder="(ឈ្មោះឯកសារ)"></div>
      <div><label>ទំហំវីដេអូ</label><select id="dvRes">
        ${opt('1920x1080', '16:9 YouTube / Facebook', true)}${opt('1080x1920', '9:16 TikTok / Reels / Shorts')}
        ${opt('1080x1080', '1:1 Square')}${opt('1280x720', '16:9 HD 720p (លឿន)')}</select></div>
      <div id="dvSrcBox"><label>អត្ថបទសម្រាប់អាន (Slide)</label><select id="dvSource">
        ${opt('auto', 'Speaker Notes → បើគ្មាន អានអក្សរលើ Slide', true)}${opt('notes', 'Speaker Notes តែប៉ុណ្ណោះ')}${opt('slide', 'អក្សរលើ Slide តែប៉ុណ្ណោះ')}</select></div>
      <div><label>ប្រភេទសំឡេង</label><select id="dvPreset">${Object.entries(presets).map(([k, p]) => opt(k, p.label || k, k === (TV.selS[0] || 'reading'))).join('')}</select></div>
      <div><label>អ្នកអាន</label><select id="dvVoice">${opt('', '— តាមប្រភេទសំឡេង —')}${TV.voices.map(v => opt(v.id, `${G_ICON[v.gender] || ''} ${v.name} · ${AGE_KM[v.age] || ''}${v.locked ? ' 🔒' : ''}`, v.id === TV.selV[0])).join('')}</select></div>
    </div>
    <h4 style="margin:12px 0 4px">🗣 សំឡេងខ្មែរត្រឹមត្រូវ</h4>
    <div class="grid2">
      <div><label>🎯 Whisper ខ្មែរពិនិត្យការអានរាល់ប្រយោគ</label><select id="dvVerify">${opt('0', 'បិទ (លឿនបំផុត)')}${opt('2', 'ថត ២ ដង យកមួយច្បាស់ជាង (ណែនាំ · ~២×)', true)}${opt('3', 'ថត ៣ ដង ច្បាស់បំផុត (~៣×)')}</select></div>
      <div><label>&nbsp;</label><button id="dvKhBtn" class="wide" style="margin:0">🔍 ពិនិត្យខ្មែរ (អក្ខរាវិរុទ្ធ · AI នឹងអានអ្វី)</button></div>
    </div>
    <label class="check"><input id="dvKhAuto" type="checkbox" checked> ពិនិត្យអូតូមុនបង្កើត — ឈប់បើមានពាក្យសង្ស័យ</label>
    <div class="hint">✓ ធ្វើអូតូជានិច្ច: កែលំដាប់អក្សរ Unicode (ស្រ្ត→ស្ត្រ · េា→ោ) · 📖 វចនានុក្រមសំឡេង · ពាក្យបរទេស · លេខ/ថ្ងៃខែ · 🎼 សំនៀងតាមឃ្លា</div>
    <div id="dvKhReport" class="kc hidden"></div>
    <h4 style="margin:12px 0 4px">✨ Caption</h4>
    <div class="grid2">
      <div><label>ចលនាពាក្យ</label><select id="dvAnim">${CAP_ANIMS.map(([v, l]) => opt(v, l, v === 'karaoke')).join('')}</select></div>
      <div><label>ចលនាចូល</label><select id="dvEnt">${opt('pop', 'Pop (លោតចេញ)', true)}${opt('fade', 'Fade')}${opt('slide', 'រំកិលឡើង')}${opt('none', 'គ្មាន')}</select></div>
      <div><label>ស្ទីល</label><select id="dvCapStyle">${opt('outline', 'អក្សរមានគែម + ស្រមោល', true)}${opt('box', 'ប្រអប់ខ្មៅ')}</select></div>
      <div><label>ពណ៌ Highlight</label><input id="dvHl" type="color" value="#ffd60a"></div>
    </div>
    <label class="check"><input id="dvCaps" type="checkbox" checked> បង្ហាញ Caption</label>
    <details><summary>🎬 រូបភាព · Transition · ភ្លេង</summary>
      <div class="grid2">
        <div><label>Transition</label><select id="dvTrans">${TRANSITIONS.map(t => opt(t.type, t.label, t.type === 'dissolve')).join('')}</select></div>
        <div><label>ផ្ទៃក្រោយ (Word / គ្មានរូប)</label><select id="dvTheme">${opt('navy', 'ខៀវចាស់', true)}${opt('purple', 'ស្វាយ')}${opt('green', 'បៃតង')}${opt('red', 'ក្រហម')}${opt('light', 'ភ្លឺ')}</select></div>
        <div><label>ឈប់រវាង Scene (s)</label><input id="dvGap" type="number" value="0.6" min="0" max="5" step="0.1"></div>
        <div><label>Slide គ្មានអត្ថបទ (s)</label><input id="dvSilent" type="number" value="3" min="1" max="20" step="0.5"></div>
      </div>
      <label class="check"><input id="dvKen" type="checkbox" checked> Ken Burns (Zoom យឺតៗលើរូប)</label>
      <label class="check" title="ក្រោយបង្កើតរួច AI ជ្រើស Look · Overlay · Motion · Transition · Title ពី 🧩 Plugins ហើយដាក់ឲ្យអូតូ (Ctrl+Z ដើម្បីដកចេញ)"><input id="dvAiFx" type="checkbox" checked> ✨ AI ដាក់ Effect · Overlay · Title អូតូ</label>
      <label class="check"><input id="dvTitles" type="checkbox" checked> អានចំណងជើង (Heading) ក្នុង Word</label>
      <label>ភ្លេងផ្ទៃក្រោយ (ស្រេចចិត្ត · Loop + Ducking អូតូ)</label>
      <input id="dvBgm" type="file" accept="audio/*">
    </details>
    <details><summary>🎤 សំឡេង · Clone</summary>
      <label class="check"><input id="dvNums" type="checkbox" checked> អានលេខជាពាក្យខ្មែរ (2026 → ពីរពាន់ម្ភៃប្រាំមួយ)</label>
      <div class="grid2">
        <div><label>Model</label><select id="dvModel">${(S.info.models || []).map(m => opt(m, m)).join('')}</select></div>
        <div><label>Device</label><select id="dvDevice">${opt('auto', 'auto', true)}${opt('cuda', 'cuda')}${opt('cpu', 'cpu')}</select></div>
      </div>
      <label>សំណាកសំឡេងសម្រាប់ Clone (5–15s · ស្រេចចិត្ត)</label>
      <input id="dvRef" type="file" accept="audio/*">
      <label>អត្ថបទក្នុងសំណាក (ស្រេចចិត្ត)</label>
      <input id="dvRefText" type="text">
    </details>
    <div class="modal-actions"><button id="dvClose">បិទ</button><button id="dvGo" class="primary">🎬 បង្កើតវីដេអូ</button></div>`);
  const q = s => body.querySelector(s);
  // 💡 Topic / idea suggestions — resources/topic_ideas.json, Trending (sale + funny) first
  const ideas = { data: null, tab: 'trending', limit: 10, picked: '' };
  const renderIdeas = () => {
    const tabs = q('#dvIdeaTabs'), list = q('#dvIdeaList'), hint = q('#dvIdeaHint');
    if (!tabs || !list) return;
    const groups = ideas.data?.groups || [];
    if (!groups.length) {
      tabs.innerHTML = '';
      list.innerHTML = '<span class="hint">មិនមានគំនិតទេ — វាយប្រធានបទដោយខ្លួនឯងបាន</span>';
      return;
    }
    if (!groups.some(g => g.id === ideas.tab)) ideas.tab = groups[0].id;
    const on = Object.fromEntries(groups.map(g => [g.id, g.icon]));
    tabs.innerHTML = groups.map(g => `<button type="button" data-id="${esc(g.id)}" class="${g.id === ideas.tab ? 'on' : ''}">${esc(g.label)} <b>${g.count}</b></button>`).join('');
    const g = groups.find(x => x.id === ideas.tab);
    if (hint) hint.textContent = g.hint || '';
    const show = g.items.slice(0, ideas.limit);
    list.innerHTML = show.map((it, i) => `<button type="button" class="dv-idea${it.topic === ideas.picked ? ' on' : ''}" data-i="${i}" title="${esc(it.note || it.topic)}">${g.id === 'trending' ? `<span class="badge">${esc(on[it.cat] || '')}</span>` : ''}${esc(it.topic)}</button>`).join('')
      + (g.items.length > show.length ? `<button type="button" class="dv-idea more" data-more="1">＋ ទៀត ${g.items.length - show.length}</button>` : '');
  };
  q('#dvIdeaTabs').onclick = e => {
    const b = e.target.closest('button[data-id]');
    if (!b) return;
    ideas.tab = b.dataset.id; ideas.limit = 10;
    renderIdeas();
  };
  q('#dvIdeaList').onclick = e => {
    const more = e.target.closest('button[data-more]');
    if (more) { ideas.limit += 20; return renderIdeas(); }
    const b = e.target.closest('button.dv-idea[data-i]');
    if (!b) return;
    const g = (ideas.data?.groups || []).find(x => x.id === ideas.tab);
    const it = g?.items[+b.dataset.i];
    if (!it) return;
    ideas.picked = it.topic;
    q('#dvTopic').value = it.topic;
    if (it.tone) q('#dvTone').value = it.tone;
    q('#dvTopicEnBox').classList.add('hidden');  // topic changed: let the AI read it again
    q('#dvTopicEn').value = '';
    renderIdeas();
    q('#dvTopic').focus();
    q('#dvTopic').setSelectionRange(it.topic.length, it.topic.length);
  };
  api('/api/topics/ideas').then(d => { ideas.data = d; renderIdeas(); })
    .catch(() => { q('#dvIdeaTabs').innerHTML = ''; q('#dvIdeaList').innerHTML = '<span class="hint">មិនអាចផ្ទុកគំនិតបានទេ — វាយប្រធានបទដោយខ្លួនឯងបាន</span>'; });
  const setMode = m => {
    ai.mode = m;
    q('#dvDocBox').classList.toggle('hidden', m !== 'doc');
    q('#dvAiBox').classList.toggle('hidden', m !== 'ai');
    q('#dvTabDoc').classList.toggle('on', m === 'doc');
    q('#dvTabAi').classList.toggle('on', m === 'ai');
    q('#dvSrcBox').style.visibility = m === 'ai' ? 'hidden' : 'visible';
  };
  const kh = dvKhmer(body, ai, { voice: () => ({
    preset: q('#dvPreset').value, style: (presets[q('#dvPreset').value] || {}).style || '', voice: q('#dvVoice').value,
    speak_numbers: q('#dvNums').checked, model: q('#dvModel').value, device: q('#dvDevice').value }) });
  q('#dvKhBtn').onclick = () => kh.run();
  q('#dvTabDoc').onclick = () => setMode('doc');
  q('#dvTabAi').onclick = () => setMode('ai');
  setMode(mode);
  const scriptInfo = () => {
    const txt = q('#dvScript').value.trim();
    const scenes = txt ? txt.split(/\n\s*\n/).filter(x => x.trim()).length : 0;
    const chars = txt.replace(/\s/g, '').length;
    // ~13 Khmer characters (or ~15 Latin) per second of narration
    const km = /[\u1780-\u17ff]/.test(txt);
    const secs = Math.round(chars / (km ? 13 : 15) + scenes * 0.9);
    q('#dvScriptInfo').textContent = `${scenes} Scene · ប្រហែល ${secs >= 60 ? `${Math.floor(secs / 60)} នាទី ${secs % 60}` : secs} វិនាទី`;
  };
  q('#dvScript').oninput = scriptInfo;
  const write = async again => {
    const topic = q('#dvTopic').value.trim();
    if (!topic) return toast('សូមវាយប្រធានបទ', true);
    if (again && q('#dvScript').value.trim() && ai.result && q('#dvScript').value !== ai.result.text
        && !confirm('Script ដែលអ្នកបានកែនឹងត្រូវជំនួស។ បន្ត?')) return;
    const btns = [q('#dvWrite'), q('#dvRewrite'), q('#dvGo')];
    btns.forEach(b => { b.disabled = true; });
    const prog = q('#dvAiProg');
    const labels = { load: '⏳ កំពុងផ្ទុក AI...', translate: '🌐 កំពុងបកប្រែ...', ai: '✍ AI កំពុងសរសេរ...', fix: '🔧 កំពុងកែប្រយោគដែលបកប្រែមិនល្អ...', done: '✅' };
    // 🔄 keeps (or uses the corrected) English reading of the same topic; a new topic is read again
    const topicEn = again && ai.result && ai.topicFor === topic ? q('#dvTopicEn').value.trim() : '';
    let job;
    try {
      job = (await api('/api/ai-script', { method: 'POST', body: {
        topic, topic_en: topicEn, lang: q('#dvLang').value, seconds: +q('#dvLen').value, tone: q('#dvTone').value,
        variety: again ? 0.8 : 0 } })).job;
    } catch (e) { btns.forEach(b => { b.disabled = false; }); return toast(e.message, true, 6000); }
    const t0 = performance.now();
    const st = await new Promise(res => {
      const iv = setInterval(async () => {
        let j;
        try { j = await api(`/api/jobs/${job}`); } catch { return; }
        prog.textContent = progressLine(j, (performance.now() - t0) / 1000, labels[j.stage] || '⏳');
        if (j.status !== 'running') { clearInterval(iv); res(j); }
      }, 700);
    });
    btns.forEach(b => { b.disabled = false; });
    if (st.status !== 'done') { prog.textContent = ''; return toast(`❌ ${st.error || st.status}`, true, 8000); }
    const r = ai.result = st.result;
    ai.topicFor = topic;
    prog.textContent = `✅ ${Math.round((performance.now() - t0) / 1000)}s`;
    q('#dvRewrite').classList.remove('hidden');
    q('#dvScriptBox').classList.remove('hidden');
    q('#dvScript').value = r.text;
    q('#dvVis').innerHTML = (r.scenes || []).map((s, i) => `<label>Scene ${i + 1}${s.title ? ` · ${esc(s.title)}` : ''}</label><input type="text" data-vis="${i}" value="${esc(s.visual || '')}" placeholder="${esc(r.topic_en || '')}">`).join('');
    q('#dvVisBox').classList.toggle('hidden', !q('#dvStock').checked);
    if (!q('#dvName').value) q('#dvName').placeholder = r.title;
    const showEn = /[\u1780-\u17ff]/.test(topic);
    q('#dvTopicEnBox').classList.toggle('hidden', !showEn);
    q('#dvTopicEn').value = r.topic_en || '';
    const warns = (r.scenes || []).map((s, i) => [s, i]).filter(([s]) => s.warn);
    q('#dvWarn').innerHTML = [
      showEn && r.topic_check < 0.5 ? `<div>⚠ AI ប្រហែលជាយល់ប្រធានបទខុស (“${esc(r.topic_en)}”) — កែក្នុងប្រអប់ខាងលើ រួចចុច 🔄</div>` : '',
      ...warns.map(([s, i]) => `<div>⚠ Scene ${i + 1}: ការបកប្រែប្រហែលជាខុស — សូមពិនិត្យ។ <span class="dv-en">EN: ${esc(s.en || '')}</span></div>`),
    ].join('');
    scriptInfo();
  };
  q('#dvStock').onchange = () => q('#dvVisBox').classList.toggle('hidden', !q('#dvStock').checked || !ai.result);
  q('#dvWrite').onclick = () => write(false);
  q('#dvRewrite').onclick = () => write(true);
  q('#dvFile').onchange = () => {
    const f = q('#dvFile').files[0];
    q('#dvSrcBox').style.visibility = !f || f.name.toLowerCase().endsWith('.pptx') ? 'visible' : 'hidden';
    if (f && !q('#dvName').value) q('#dvName').placeholder = f.name.replace(/\.[^.]+$/, '');
  };
  q('#dvClose').onclick = closeModal;
  q('#dvGo').onclick = async () => {
    let f = q('#dvFile').files[0];
    if (ai.mode === 'ai') {
      const txt = q('#dvScript').value.trim();
      if (!txt) return toast('សូមចុច ✍ AI សរសេរ Script ជាមុនសិន (ឬបិទភ្ជាប់ Script របស់អ្នក)', true);
      f = new File([txt + '\n'], `${(ai.result?.title || q('#dvTopic').value.trim() || 'AI script').slice(0, 60)}.txt`, { type: 'text/plain' });
    }
    if (!f) return toast('សូមជ្រើសឯកសារ .pptx, .docx ឬ .txt', true);
    if (!(await kh.gate())) return;  // 🇰🇭 Khmer pre-check (a second click goes on)
    const [w, hh] = q('#dvRes').value.split('x').map(Number);
    const preset = presets[q('#dvPreset').value] || {};
    const options = {
      name: q('#dvName').value.trim() || f.name.replace(/\.[^.]+$/, ''), width: w, height: hh, fps: 30,
      source: q('#dvSource').value, preset: q('#dvPreset').value, style: preset.style || '',
      model: q('#dvModel').value, device: q('#dvDevice').value, ref_text: q('#dvRefText').value, voice: q('#dvVoice').value,
      speak_numbers: q('#dvNums').checked, captions: q('#dvCaps').checked,
      cap_anim: q('#dvAnim').value, cap_entrance: q('#dvEnt').value, cap_style: q('#dvCapStyle').value,
      hl_color: q('#dvHl').value, transition: q('#dvTrans').value, theme: q('#dvTheme').value,
      gap: +q('#dvGap').value, silent_dur: +q('#dvSilent').value, ken_burns: q('#dvKen').checked,
      read_titles: q('#dvTitles').checked, verify: +q('#dvVerify').value, prosody: true,
    };
    if (ai.mode === 'ai') {
      options.read_titles = true;
      if (!q('#dvBgm').files[0] && q('#dvMusic').value === '@auto') {
        options.music = '@auto';
        options.moods = ai.result?.moods || [];
      }
      if (q('#dvStock').checked) {
        options.stock = true;
        options.visuals = [...body.querySelectorAll('[data-vis]')].map(x => x.value.trim());
        options.stock_topic = ai.result?.topic_en || q('#dvTopic').value.trim();
      }
    }
    const fd = new FormData();
    fd.append('file', f, f.name);
    fd.append('options', JSON.stringify(options));
    if (q('#dvRef').files[0]) fd.append('ref', q('#dvRef').files[0]);
    if (q('#dvBgm').files[0]) fd.append('bgm', q('#dvBgm').files[0]);
    // the form makes way for a full progress view; ← brings it back unchanged after an error or cancel
    const form = [...body.children];
    const run = h('div', { id: 'dvRun' });
    form.forEach(el => el.classList.add('dv-away'));
    body.appendChild(run);
    let job = null;
    const steps = ['upload', 'read', ...(options.stock ? ['stock'] : []), 'tts',
      ...(q('#dvBgm').files[0] || options.music ? ['music'] : []), 'save'];
    const back = () => { prog.stop(); run.remove(); form.forEach(el => el.classList.remove('dv-away')); };
    const prog = dvProgress(run, steps, {
      onCancel: () => { if (job) api(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {}); },
      onBack: back,
    });
    exportPoll = setInterval(() => {}, 1e6); // keeps the dialog open while uploading
    prog.uploading(0);
    try {
      await saveNow();
      job = (await api('/api/docvideo', { method: 'POST', body: fd })).job;
    } catch (e) {
      clearInterval(exportPoll); exportPoll = null;
      return prog.fail(e.message, false);
    }
    clearInterval(exportPoll);
    exportPoll = setInterval(async () => {
      let st;
      try { st = await api(`/api/jobs/${job}`); } catch { return; }
      if (st.status === 'running') return prog.update(st);
      clearInterval(exportPoll); exportPoll = null;
      if (st.status === 'done') {
        prog.done();
        await new Promise(r => setTimeout(r, 900));
        prog.stop();
        const aiFx = !!q('#dvAiFx')?.checked;
        closeModal();
        await openProject(st.project);
        // 🎯 how well Whisper-Khmer understood each scene: weak ones are named so they can be listened to
        const sc = Object.entries(st.scene_scores || {}).map(([k, v]) => [+k, v]);
        const weak = sc.filter(([, v]) => v < 0.75).map(([k, v]) => `Scene ${k} (${Math.round(v * 100)}%)`);
        const avg = sc.length ? Math.round(sc.reduce((a, [, v]) => a + v, 0) / sc.length * 100) : null;
        const asr = avg == null ? '' : weak.length ? ` · ⚠ សូមស្ដាប់ពិនិត្យ: ${weak.join(', ')} — ចុចលើ Clip សំឡេង → 🎙 បង្កើតម្ដងទៀត` : ` · 🎯 Whisper ស្ដាប់យល់ ${avg}%`;
        toast(`✅ វីដេអូរួចរាល់ — ពិនិត្យលើ Timeline រួចចុច Export${st.music ? ` · 🎵 ${st.music.title}${st.music.credit ? ` (Credit: ${st.music.credit})` : ''}` : ''}${asr}`, !!weak.length, weak.length ? 15000 : 8000);
        if (aiFx && typeof aifxAuto === 'function') aifxAuto(st.project); // ✨ AI Effect, no review (one Ctrl+Z)
        return;
      }
      prog.fail(st.error || st.status, st.status === 'cancelled');
    }, 700);
  };
}

/* ================================================================ speech-to-text */
function autoCaption(c) {
  const m = mediaOf(c);
  if (!m?.hasAudio) return toast('Clip នេះគ្មានសំឡេង', true);
  const models = S.info.asr_models || ['openai/whisper-large-v3-turbo'];
  const body = modal(`<h3>📝 Subtitle អូតូពីសំឡេង</h3>
    <div class="hint">${esc(m.name)} · ${c.dur.toFixed(1)}s · ប្រើ Whisper ខ្មែរ (លើកដំបូងទាញយក Model ~1–3 GB)</div>
    <div class="grid2">
      <div><label>ភាសា</label><select id="acLang"><option value="km">ខ្មែរ (Khmer)</option><option value="en">English</option><option value="auto">Auto detect</option></select></div>
      <div><label>Model</label><select id="acModel">${models.map(x => `<option>${x}</option>`).join('')}</select></div>
      <div><label>ប្រវែង Subtitle (តួអក្សរ)</label><input id="acMax" type="number" value="45" min="15" max="150"></div>
    </div>
    <div class="hint" style="margin-top:8px">💡 khmer-v2 (small) = លឿន · medium-khmer = ត្រឹមត្រូវជាង · openai turbo = សម្រាប់ English · សូមពិនិត្យ និងកែ Subtitle ក្រោយបង្កើតរួច</div>
    <div id="acProg" class="hint hidden" style="margin-top:10px"></div>
    <div class="modal-actions"><button id="acClose">បិទ</button><button id="acGo" class="primary">📝 ចាប់ផ្តើម</button></div>`);
  body.querySelector('#acClose').onclick = closeModal;
  body.querySelector('#acGo').onclick = async () => {
    const go = body.querySelector('#acGo'), prog = body.querySelector('#acProg');
    go.disabled = true;
    prog.classList.remove('hidden');
    let job;
    try {
      await saveNow();
      job = (await api(`/api/projects/${S.pid}/transcribe`, {
        method: 'POST', body: {
          media: c.media, in: c.in || 0, dur: c.dur * (c.speed || 1),
          language: body.querySelector('#acLang').value, model: body.querySelector('#acModel').value,
          max_chars: +body.querySelector('#acMax').value,
        },
      })).job;
    } catch (e) { go.disabled = false; prog.textContent = ''; return toast(e.message, true); }
    const t0 = performance.now();
    const labels = { audio: 'កំពុងទាញសំឡេង...', load: 'កំពុងផ្ទុក Model (លើកដំបូងត្រូវទាញយក)...', transcribe: 'កំពុងស្តាប់ និងសរសេរ...' };
    exportPoll = setInterval(async () => {
      let st;
      try { st = await api(`/api/jobs/${job}`); } catch { return; }
      if (!st) return;
      prog.textContent = progressLine(st, (performance.now() - t0) / 1000, labels[st.stage] ? `⏳ ${labels[st.stage]}` : '⏳');
      if (st.status === 'running') return;
      clearInterval(exportPoll); exportPoll = null;
      go.disabled = false;
      if (st.status === 'error') { prog.textContent = `❌ ${st.error}`; return; }
      const speed = c.speed || 1;
      const segs = st.segments.map(sg => ({ start: sg.start / speed, end: sg.end / speed, text: sg.text }))
        .filter(sg => sg.start < c.dur);
      if (!segs.length) { prog.textContent = 'រកមិនឃើញការនិយាយ'; return; }
      commit(() => addSubtitles(segs, c.start));
      closeModal();
      toast(`✓ បានបង្កើត Subtitle ${segs.length} បន្ទាត់`);
    }, 700);
  };
}

/* ================================================================ keyboard */
function initKeyboard() {
  document.addEventListener('keydown', ev => {
    const tag = ev.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || ev.target.isContentEditable) {
      if (ev.key === 'Escape') ev.target.blur();
      return;
    }
    if (!$('#modal').classList.contains('hidden')) { if (ev.key === 'Escape') closeModal(); return; }
    const k = ev.key, ctrl = ev.ctrlKey || ev.metaKey, f = 1 / fps();
    let handled = true;
    if (k === ' ' || (k === 'k' && !ctrl)) togglePlay();
    else if (ctrl && k.toLowerCase() === 'z') ev.shiftKey ? redo() : undo();
    else if (ctrl && k.toLowerCase() === 'y') redo();
    else if (ctrl && k.toLowerCase() === 's') { S.dirty = true; saveNow(); }
    else if (ctrl && k.toLowerCase() === 'e') openExport();
    else if (ctrl && k.toLowerCase() === 'c') copySel();
    else if (ctrl && k.toLowerCase() === 'v') paste();
    else if (ctrl && k.toLowerCase() === 'd') duplicateSel();
    else if (ctrl && k.toLowerCase() === 'k') splitAtPlayhead();
    else if (ctrl && k.toLowerCase() === 'a') { S.sel = new Set(S.p.clips.map(c => c.id)); renderTimeline(); renderInspector(); }
    else if (ctrl && ev.shiftKey && k.toLowerCase() === 'x') clearInOut();
    else if (ctrl) handled = false;
    else if (k === 'Delete' || k === 'Backspace') deleteClips([...S.sel], ev.shiftKey);
    else if (ev.altKey && (k === 'ArrowLeft' || k === 'ArrowRight')) {
      const d = k === 'ArrowLeft' ? -f : f;
      const cs = selected();
      if (cs.length) commit(() => { for (const c of cs) c.start = Math.max(0, snapFrame(c.start + d)); });
    }
    else if (k === 'ArrowLeft') { pause(); seek(snapFrame(S.t - (ev.shiftKey ? 1 : f))); }
    else if (k === 'ArrowRight') { pause(); seek(snapFrame(S.t + (ev.shiftKey ? 1 : f))); }
    else if (k === 'ArrowUp') { const p = editPoints().filter(x => x < S.t - 1e-4); seek(p.length ? p[p.length - 1] : 0); }
    else if (k === 'ArrowDown') { const p = editPoints().find(x => x > S.t + 1e-4); if (p !== undefined) seek(p); }
    else if (k === 'Home') seek(0);
    else if (k === 'End') seek(duration());
    else if (k === 'j') seek(S.t - 5);
    else if (k === 'l') { if (!S.playing) play(); else seek(S.t + 5); }
    else if (k === 'v') setTool('select');
    else if (k === 'c') setTool('razor');
    else if (k === 's') splitAtPlayhead();
    else if (k === 'm') commit(() => { (S.p.markers ||= []).push({ t: snapFrame(S.t), label: '' }); });
    else if (k === 'i') setInPoint();
    else if (k === 'o') setOutPoint();
    else if (k === 'n') toggleSnap();
    else if (k === '+' || k === '=') setZoom(S.pxs * 1.3);
    else if (k === '-') setZoom(S.pxs / 1.3);
    else if (k === '\\') fitTimeline();
    else if (k === 'Escape') { S.sel.clear(); renderTimeline(); renderInspector(); requestDraw(); hideMenu(); }
    else handled = false;
    if (handled) ev.preventDefault();
  });
}
function setTool(t) {
  S.tool = t;
  $('#toolSelect').classList.toggle('active', t === 'select');
  $('#toolRazor').classList.toggle('active', t === 'razor');
  document.body.classList.toggle('razor', t === 'razor');
}
function toggleSnap() { S.snap = !S.snap; $('#btnSnap').classList.toggle('active', S.snap); }

/* ================================================================ startup */
async function openProject(pid) {
  pause();
  $('#tplBar')?.remove();
  for (const id of [...pool.keys()]) disposeEl(id);
  images.clear();
  waveCache.clear();
  S.pid = pid;
  S.p = await api(`/api/projects/${pid}`);
  S.p.markers ||= [];
  S.p.clips.forEach(migrateClip);
  S.undo = []; S.redo = []; S.sel.clear(); S.t = 0; S.dirty = false;
  localStorage.setItem('kvs.lastProject', pid);
  $('#projName').textContent = S.p.name;
  $('#projRes').textContent = `${S.p.width}×${S.p.height}`;
  $('#saveState').textContent = '';
  computeTransitions();
  renderMedia();
  renderTimeline();
  renderInspector();
  resizeStage();
  if (duration() > 0) fitTimeline();
}

function initChrome() {
  // tabs
  $$('.tabs[data-tabs] button').forEach(b => {
    b.onclick = () => {
      const bar = b.parentElement;
      $$('button', bar).forEach(x => x.classList.toggle('active', x === b));
      $$('[data-pane]', bar.parentElement).forEach(p => p.classList.toggle('hidden', p.dataset.pane !== b.dataset.tab));
    };
  });
  // buttons
  $('#btnProjects').onclick = openProjects;
  $('#btnSettings').onclick = openSettings;
  $('#btnDocVideo').onclick = () => openDocVideo('doc');
  $('#btnAiVideo').onclick = () => openDocVideo('ai');
  $('#btnTemplates').onclick = () => openTemplates();
  $('#btnTranslate').onclick = () => openTranslate();
  $('#btnReframe').onclick = () => openReframe();
  $('#btnAudioLib').onclick = () => openAudioLib();
  $('#btnPhotos').onclick = () => openStockPhotos();
  $('#btnHighlights').onclick = () => openHighlights();
  $('#projName').onclick = () => { S.sel.clear(); renderTimeline(); renderInspector(); };
  $('#btnUndo').onclick = undo;
  $('#btnRedo').onclick = redo;
  $('#btnExport').onclick = openExport;
  $('#btnBatch').onclick = () => openBatch();
  $('#btnThumb').onclick = () => openThumbnail();
  $('#btnFonts').onclick = () => openFonts();
  $('#btnPlugins').onclick = () => openPlugins();
  $('#btnAiFx').onclick = () => openAiFx();
  $('#btnLexicon').onclick = () => openLexicon($('#ttsText')?.value?.slice(0, 200) || '');
  $('#btnHelp').onclick = openHelp;
  $('#btnPlay').onclick = togglePlay;
  $('#btnStart').onclick = () => seek(0);
  $('#btnEnd').onclick = () => seek(duration());
  $('#btnFrameBack').onclick = () => { pause(); seek(snapFrame(S.t - 1 / fps())); };
  $('#btnFrameFwd').onclick = () => { pause(); seek(snapFrame(S.t + 1 / fps())); };
  $('#btnPrevEdit').onclick = () => { const p = editPoints().filter(x => x < S.t - 1e-4); seek(p.length ? p[p.length - 1] : 0); };
  $('#btnNextEdit').onclick = () => { const p = editPoints().find(x => x > S.t + 1e-4); if (p !== undefined) seek(p); };
  $('#btnLoop').onclick = () => { S.loop = !S.loop; $('#btnLoop').classList.toggle('active', S.loop); };
  $('#btnSafe').onclick = () => $('#safeArea').classList.toggle('hidden');
  $('#previewQ').onchange = e => setPreviewScale(+e.target.value);
  $('#toolSelect').onclick = () => setTool('select');
  $('#toolRazor').onclick = () => setTool('razor');
  $('#btnSnap').onclick = toggleSnap;
  $('#btnSplit').onclick = splitAtPlayhead;
  $('#btnDelete').onclick = () => deleteClips([...S.sel]);
  $('#btnRipple').onclick = () => deleteClips([...S.sel], true);
  $('#btnMarker').onclick = () => commit(() => { S.p.markers.push({ t: snapFrame(S.t), label: '' }); });
  $('#btnAddV').onclick = () => addTrack('video');
  $('#btnAddA').onclick = () => addTrack('audio');
  $('#btnAddT').onclick = () => addTrack('text');
  $('#zoom').oninput = e => zoomFromSlider(+e.target.value);
  $('#btnFit').onclick = fitTimeline;
  // ---- download by link (trim before import) ----
  let DL = { id: null, duration: 0 };
  const dlClamp = () => {
    const dur = DL.duration || 0;
    let s0 = Math.max(0, parseFloat($('#dlStart').value) || 0);
    let e0 = parseFloat($('#dlEnd').value);
    if (!Number.isFinite(e0) || e0 <= 0) e0 = dur;
    e0 = Math.min(dur || e0, e0);
    if (e0 <= s0) e0 = Math.min(dur || s0 + 1, s0 + Math.max(1, dur - s0));
    $('#dlStart').value = s0.toFixed(2);
    $('#dlEnd').value = e0.toFixed(2);
    return { s0, e0 };
  };
  $('#btnDlInfo').onclick = async () => {
    const url = ($('#dlUrl').value || '').trim();
    if (!url) return toast('សូមដាក់ link វីដេអូ', true);
    const onlyPart = !!$('#dlOnlyPart')?.checked;
    const reqStart = Math.max(0, parseFloat($('#dlStartPre')?.value) || 0);
    const reqEndRaw = parseFloat($('#dlEndPre')?.value);
    const reqEnd = (Number.isFinite(reqEndRaw) && reqEndRaw > 0) ? reqEndRaw : 0;
    if (onlyPart && reqEnd && reqEnd <= reqStart) return toast('End time must be greater than Start', true);
    const btn = $('#btnDlInfo'); btn.disabled = true; btn.textContent = '⏳ កំពុងដំណើរការ...';
    const t0 = performance.now();
    $('#dlStatus').innerHTML = '⏳ កំពុងចាប់ផ្តើម... <span id="dlPct">0%</span>';
    try {
      const start = await api('/api/download-info', { method: 'POST', body: { url, start: onlyPart ? reqStart : 0, end: onlyPart ? reqEnd : 0, only_part: onlyPart } });
      let info = null;
      if (start && start.job) {
        const jobId = start.job;
        modal(`<h3>⬇ កំពុង Download វីដេអូ</h3>
          <div id="dlmTitle" class="hint" style="margin:6px 0 8px 0;">กำลังចាប់ផ្តើម...</div>
          <div class="row" style="gap:12px;flex-wrap:wrap;font-size:13px;margin-bottom:8px;">
            <div>Duration: <b id="dlmDur">-</b></div>
            <div>Size: <b id="dlmSize">-</b></div>
            <div>Speed: <b id="dlmSpeed">-</b></div>
            <div>ETA: <b id="dlmEta">-</b></div>
          </div>
          <div id="dlmStatus" class="hint" style="margin-bottom:6px;">⏳ 0%</div>
          <div style="height:12px;background:#1a1a1a;border:1px solid #333;border-radius:8px;overflow:hidden;">
            <div id="dlmBar" style="height:100%;width:0%;background:linear-gradient(90deg,#2b8cff,#5ad);transition:width .25s;"></div>
          </div>
          <div class="row" style="margin-top:10px;"><button id="dlmHide" class="small">Hide (run in background)</button></div>`);
        $('#dlmHide').onclick = () => closeModal();
        for (;;) {
          await new Promise(r => setTimeout(r, 800));
          const st = await api(`/api/download-jobs/${encodeURIComponent(jobId)}`);
          const pct = Math.max(0, Math.min(100, Number(st.progress || 0)));
          const secs = Math.round((performance.now() - t0) / 1000);
          const sizeTxt = (st.downloaded ? st.downloaded + ' / ' : '') + (st.total || '-');
          const meta = [`Size: ${sizeTxt}`, `Speed: ${st.speed || '-'}`, `ETA: ${st.eta || '-'}`, `Time: ${secs}s`].join(' · ');
          const titleTxt = st.title || 'Video';
          if ($('#dlmTitle')) $('#dlmTitle').textContent = titleTxt;
          const dur = (st.result?.duration || st.duration); if ($('#dlmDur')) $('#dlmDur').textContent = dur ? `${Number(dur).toFixed(1)}s (${Math.floor(dur/60)}m${Math.round(dur%60)}s)` : ($('#dlmDur').textContent || '-');
          if ($('#dlmSize')) $('#dlmSize').textContent = sizeTxt;
          if ($('#dlmSpeed')) $('#dlmSpeed').textContent = st.speed || '-';
          if ($('#dlmEta')) $('#dlmEta').textContent = st.eta || '-';
          if ($('#dlmStatus')) $('#dlmStatus').textContent = `⏳ ${pct.toFixed(0)}% · ${st.stage || 'working'} · ${secs}s`;
          if ($('#dlmBar')) $('#dlmBar').style.width = pct + '%';
          $('#dlStatus').innerHTML = `<div class="hint" style="margin-bottom:4px;">${esc(titleTxt)}</div>⏳ កំពុងទាញយកវីដេអូ... <b>${pct.toFixed(0)}%</b> <span class="hint">(${st.stage || 'working'})</span><div style="height:10px;background:#1a1a1a;border:1px solid #333;border-radius:6px;margin-top:6px;overflow:hidden;"><div style="height:100%;width:${pct}%;background:linear-gradient(90deg,#2b8cff,#5ad);transition:width .3s;"></div></div><div class="hint" style="margin-top:4px;">${meta}</div>`;
          if (st.status === 'done') { info = st.result; if ($('#dlmBar')) $('#dlmBar').style.width = '100%'; if ($('#dlmStatus')) $('#dlmStatus').textContent = '✓ Download រួចរាល់ 100%'; break; }
          if (st.status === 'error') throw new Error(st.error || 'Download failed');
        }
      } else {
        info = start; // old server compat
      }
      DL = info;
      const partial = !!info.partial;
      $('#dlMeta').textContent = `${info.title || 'Video'} · ${(info.duration || 0).toFixed(1)}s` + (partial ? ` (បានទាញតែផ្នែកដែលជ្រើស ${Number(info.req_start||0).toFixed(1)}s-${Number(info.req_end||info.duration||0).toFixed(1)}s)` : '');
      $('#dlPreview').src = `/api/download-file/${encodeURIComponent(info.id)}`;
      $('#dlStart').value = '0.00';
      $('#dlEnd').value = (Math.min(info.duration || 0, info.duration || 0)).toFixed(2);
      $('#dlBox').classList.remove('hidden');
      const secs = Math.round((performance.now() - t0) / 1000);
      $('#dlStatus').innerHTML = `✓ រួចរាល់ 100% — ${esc(info.title||'Video')} · ${(info.duration||0).toFixed(1)}s ${partial ? '(partial download)' : ''} — កំណត់ Trim រួច Import (${secs}s)`;
      if ($('#dlmDur')) $('#dlmDur').textContent = `${(info.duration||0).toFixed(1)}s`;
      if ($('#dlmStatus')) $('#dlmStatus').textContent = `✓ Download រួចរាល់ 100% · ${(info.duration||0).toFixed(1)}s`;
      if ($('#dlmTitle')) $('#dlmTitle').textContent = info.title || 'Video';
    } catch (e) {
      $('#dlStatus').textContent = `កំហុស: ${e.message}`;
      toast(`Download មិនបាន: ${e.message}`, true, 8000);
      if (String(e.message||'').includes('Not Found') || String(e.message||'').includes('404')) {
        modal(`<h3>⚠ ត្រូវ Restart Server</h3><p>Endpoint download ថ្មីមិនទាន់មានក្នុង server ដែលកំពុងរត់។</p><ol><li>បិទ Studio server</li><li>រត់ <code>start_studio.bat</code> ម្តងទៀត</li><li>Reload page (Ctrl+F5)</li></ol><div class="row" style="margin-top:10px;"><button class="primary" onclick="closeModal()">យល់ព្រម</button></div>`);
      }
    } finally {
      btn.disabled = false; btn.textContent = '🔎 ពិនិត្យ';
    }
  };
  $('#dlPlayTrim').onclick = async () => {
    const v = $('#dlPreview'); const { s0, e0 } = dlClamp();
    try { v.currentTime = s0; } catch {}
    await v.play().catch(() => {});
    const stopAtEnd = () => { if (v.currentTime >= e0 - 0.05) { v.pause(); v.removeEventListener('timeupdate', stopAtEnd); } };
    v.removeEventListener('timeupdate', v._stopAtEnd); v._stopAtEnd = stopAtEnd; v.addEventListener('timeupdate', stopAtEnd);
  };
  async function doDownloadImport(after) {
    if (!DL.id) return toast('សូមពិនិត្យ link ជាមុន', true);
    const { s0, e0 } = dlClamp();
    const btn = $('#btnDlImport'); btn.disabled = true;
    const t0 = performance.now();
    const timer = setInterval(() => {
      const s = Math.round((performance.now() - t0) / 1000);
      $('#dlStatus').textContent = `⏳ កំពុង Trim & Import... (${s}s)`;
    }, 500);
    $('#dlStatus').textContent = '⏳ កំពុង Trim & Import... (0s)';
    try {
      const r = await api(`/api/projects/${S.pid}/download-import`, { method: 'POST', body: { download_id: DL.id, start: s0, end: e0 } });
      if (r.media) {
        commit(() => { S.p.media[r.media.id] = r.media; }, { media: true });
        toast(`✓ Imported: ${r.media.name}`);
        $('#dlStatus').textContent = `✓ Imported: ${r.media.name} (${Math.round((performance.now()-t0)/1000)}s)`;
        if (after) await after(r.media);
      }
    } catch (e) {
      $('#dlStatus').textContent = `កំហុស: ${e.message}`;
      toast(`Import មិនបាន: ${e.message}`, true, 8000);
    } finally {
      clearInterval(timer);
      btn.disabled = false;
    }
  }
  $('#btnDlImport').onclick = () => doDownloadImport();
  $('#btnDlImportCaption').onclick = () => doDownloadImport(async (media) => {
    // add to timeline then run speech-to-text caption if available
    addMediaAtPlayhead(media);
    const clip = [...S.p.clips].reverse().find(c => c.media === media.id);
    if (clip && typeof autoCaption === 'function') {
      toast('⏳ កំពុងបង្កើត Caption ពីសំឡេង...');
      try { await autoCaption(clip); } catch (e) { toast(`Caption មិនបាន: ${e.message}`, true, 7000); }
    } else {
      toast('Imported. សូមប្រើ Subtitle ពីសំឡេង (Speech-to-text) នៅលើ clip។', false, 5000);
    }
  });
  $('#btnDlImportDub').onclick = () => doDownloadImport(async (media) => {
    addMediaAtPlayhead(media);
    const tab = document.querySelector('.tabs[data-tabs] button[data-tab="voice"]');
    if (tab) tab.click();
    toast('✓ Imported. ប្រើ Translate/Dub tools ឬជ្រើស clip រួចបង្កើត caption/voice បកប្រែ។', false, 6000);
  });

  $('#fileInput').onchange = e => { uploadFiles([...e.target.files]); e.target.value = ''; };
  $('#btnMediaSelectAudio').onclick = () => {
    if (!S.mediaSel) S.mediaSel = new Set();
    Object.values(S.p.media).forEach(m => { if (m.kind === 'audio' || m.hasAudio) S.mediaSel.add(m.id); });
    renderMedia();
    toast(`បានជ្រើសសំឡេង ${[...S.mediaSel].length} ឯកសារ`);
  };
  $('#btnMediaClearSel').onclick = () => { S.mediaSel = new Set(); renderMedia(); };
  $('#btnMediaToVoices').onclick = async () => {
    const ids = [...(S.mediaSel || new Set())].filter(id => {
      const m = S.p.media[id];
      return m && (m.kind === 'audio' || m.hasAudio);
    });
    if (!ids.length) return toast('សូមជ្រើស Media សំឡេងជាមុន (ឬចុច "ជ្រើសសំឡេងទាំងអស់")', true);
    const queue = ids.map(id => S.p.media[id]).filter(Boolean);
    let i = 0, made = 0, skipped = 0, stopped = false;
    const body = $('#modalBody');
    const renderOne = () => {
      const m = queue[i];
      if (!m || stopped) return;
      const name = (m.name || '').replace(/\.[^.]+$/, '').replace(/[_\-]+/g, ' ').trim() || `Voice ${m.id.slice(0,4)}`;
      const dur = Math.max(0, m.duration || 0);
      const endDef = Math.min(dur || 20, 20);
      body.innerHTML = `
        <h3>🎤 Preview មុន Save ជា Voice Model</h3>
        <p class="hint">${i + 1} / ${queue.length} · ស្ដាប់សិន កាត់ (Trim) បើចាំបាច់ រួចចុច Apply បើមិនល្អចុច Skip</p>
        <div style="margin:8px 0;padding:10px;border:1px solid var(--line);border-radius:8px;">
          <div><b>ឈ្មោះស្វ័យប្រវត្តិ:</b> ${esc(name)}</div>
          <div class="hint" style="margin:4px 0;">${esc(m.name)} · ${dur.toFixed(1)}s</div>
          <audio id="mvPreviewAudio" controls src="${fileUrl(m.file)}" style="width:100%;margin-top:6px;"></audio>
          <div class="row" style="gap:8px;flex-wrap:wrap;margin-top:8px;align-items:end;">
            <label style="min-width:120px;">Start (s)<input id="mvStart" type="number" min="0" max="${dur.toFixed(2)}" step="0.1" value="0"></label>
            <label style="min-width:120px;">End (s)<input id="mvEnd" type="number" min="0" max="${dur.toFixed(2)}" step="0.1" value="${endDef.toFixed(2)}"></label>
            <button id="mvPlayTrim" class="small">▶ លេងតាម Trim</button>
            <span id="mvTrimInfo" class="hint"></span>
          </div>
          <div class="hint" style="margin-top:4px;">គន្លឹះ: ជ្រើសចន្លោះ 5–15 វិនាទី សំឡេងច្បាស់ គ្មានសំឡេងរំខាន (អតិបរមា 20s)</div>
        </div>
        <div class="row" style="gap:8px;flex-wrap:wrap;margin-top:10px;">
          <button id="mvApply" class="primary">✅ Apply / Save Model</button>
          <button id="mvSkip">⏭ Skip</button>
          <button id="mvStop" class="danger">⏹ Stop</button>
        </div>
        <div id="mvStatus" class="hint" style="margin-top:8px;">បានបង្កើត ${made} · រំលង ${skipped}</div>
      `;
      $('#modal').classList.remove('hidden');
      const audio = $('#mvPreviewAudio');
      const startInp = $('#mvStart');
      const endInp = $('#mvEnd');
      const info = $('#mvTrimInfo');
      const clampTrim = () => {
        let s0 = Math.max(0, parseFloat(startInp.value) || 0);
        let e0 = parseFloat(endInp.value);
        if (!Number.isFinite(e0) || e0 <= 0) e0 = dur || 0;
        e0 = Math.min(dur || e0, e0);
        if (e0 - s0 > 20) e0 = s0 + 20;
        if (e0 <= s0) e0 = Math.min(dur || (s0 + 1), s0 + Math.max(1, Math.min(20, dur - s0)));
        startInp.value = s0.toFixed(2);
        endInp.value = e0.toFixed(2);
        info.textContent = `Trim: ${(e0 - s0).toFixed(2)}s`;
        return { s0, e0 };
      };
      const playTrim = async () => {
        const { s0, e0 } = clampTrim();
        try { audio.currentTime = s0; } catch {}
        await audio.play().catch(() => {});
        const stopAtEnd = () => {
          if (audio.currentTime >= e0 - 0.05) { audio.pause(); audio.removeEventListener('timeupdate', stopAtEnd); }
        };
        audio.removeEventListener('timeupdate', audio._stopAtEnd);
        audio._stopAtEnd = stopAtEnd;
        audio.addEventListener('timeupdate', stopAtEnd);
      };
      startInp.onchange = clampTrim;
      endInp.onchange = clampTrim;
      $('#mvPlayTrim').onclick = playTrim;
      audio.onloadedmetadata = () => { if (!endInp.value || parseFloat(endInp.value) <= 0) endInp.value = Math.min(audio.duration || 20, 20).toFixed(2); clampTrim(); };
      // auto play trimmed preview
      audio.addEventListener('loadedmetadata', () => { clampTrim(); playTrim(); }, { once: true });
      clampTrim();

      $('#mvApply').onclick = async () => {
        const { s0, e0 } = clampTrim();
        const btn = $('#mvApply');
        btn.disabled = true; btn.textContent = '⏳ កំពុងរក្សាទុក...';
        try {
          let r = null;
          let usedFallback = false;
          try {
            r = await api(`/api/projects/${S.pid}/media-to-voices`, { method: 'POST', body: { items: [{ id: m.id, start: s0, end: e0, name }], media_ids: [m.id] } });
          } catch (err) {
            const msg = String(err.message || '');
            if (!(msg.includes('Not Found') || msg.includes('404'))) throw err;
            // Fallback for old running server: create voice + upload trimmed sample via existing APIs
            usedFallback = true;
            const exists = (TV.voices || []).some(v => String(v.name || '').trim().toLowerCase() === name.toLowerCase());
            if (exists) {
              r = { created: [], skipped: [{ id: m.id, name, reason: 'exists' }] };
            } else {
              $('#mvStatus').textContent = '⏳ Server ចាស់ (មិនទាន់ restart) — កំពុងបង្កើតតាម fallback...';
              const v = await api('/api/voices', { method: 'POST', body: { name, gender: 'male', age: 'adult', desc: `Cloned from media: ${name}`, note: 'Auto-imported from Media' } });
              const wavBlob = await trimAudioToWavBlob(fileUrl(m.file), s0, e0);
              const fd = new FormData();
              fd.append('file', wavBlob, `${name}.wav`);
              const res = await fetch(`/api/voices/${encodeURIComponent(v.id)}/upload`, { method: 'POST', body: fd });
              const txt = await res.text();
              let data = {}; try { data = txt ? JSON.parse(txt) : {}; } catch {}
              if (!res.ok) throw new Error(data.detail || txt || `HTTP ${res.status}`);
              r = { created: [{ id: v.id, name, voice: data }], skipped: [] };
            }
          }
          if ((r.created?.length || 0) > 0) {
            made++;
            $('#mvStatus').textContent = `✓ បានរក្សាទុក "${name}" (${(e0-s0).toFixed(1)}s)${usedFallback ? ' (fallback)' : ''}`;
            toast(`✓ បានបង្កើត Voice Model: ${name}`);
            await loadVoices();
            const newId = r.created[0]?.id;
            if (newId && !TV.selV.includes(newId)) { TV.selV = [newId, ...TV.selV].slice(0, 8); renderVoiceChips(); }
            await next();
          } else {
            skipped++;
            const reason = r.skipped?.[0]?.reason || 'skip';
            const msg = reason === 'exists' ? 'មានឈ្មោះរួចហើយ' : reason;
            $('#mvStatus').textContent = `រំលង (${msg})`;
            toast(`រំលង: ${msg}`, true);
            btn.disabled = false; btn.textContent = '✅ Apply / Save Model';
          }
        } catch (e) {
          $('#mvStatus').textContent = `កំហុស: ${e.message}`;
          toast(`Save Voice Model មិនបាន: ${e.message}`, true, 7000);
          btn.disabled = false; btn.textContent = '✅ Apply / Save Model';
          const msg = String(e.message || '');
          if (msg.includes('Not Found') || msg.includes('404')) {
            modal(`<h3>⚠ មិនអាចបង្កើត Voice Model បាន</h3>
              <p>Server មិនមាន endpoint ចាំបាច់ (server ចាស់ / មិនទាន់ restart) ហើយ fallback ក៏មិនអាចបញ្ចប់បាន។</p>
              <p><b>សូមធ្វើ:</b></p>
              <ol>
                <li>បិទ Studio server ដែលកំពុងរត់</li>
                <li>បើកម្តងទៀត៖ <code>start_studio.bat</code></li>
                <li>Reload ទំព័រនេះ (Ctrl+F5)</li>
              </ol>
              <div class="row" style="margin-top:10px;"><button class="primary" onclick="closeModal()">យល់ព្រម</button></div>`);
          }
        }
      };
      $('#mvSkip').onclick = async () => { skipped++; await next(); };
      $('#mvStop').onclick = async () => { stopped = true; await finish(); };
    };
    const next = async () => {
      const a = $('#mvPreviewAudio'); if (a) { a.pause(); a.src = ''; }
      i++;
      if (i >= queue.length) return finish();
      renderOne();
    };
    const finish = async () => {
      const a = $('#mvPreviewAudio'); if (a) { a.pause(); a.src = ''; }
      closeModal();
      await loadVoices();
      renderMedia();
      toast(`✓ Voice Model: បង្កើត ${made} · រំលង ${skipped}${stopped ? ' · បញ្ឈប់' : ''}`);
    };
    renderOne();
  };
  $('#modal').addEventListener('pointerdown', e => { if (e.target.id === 'modal' && !exportPoll) closeModal(); });
  document.addEventListener('pointerdown', e => { if (!e.target.closest('#ctxMenu')) hideMenu(); });
  // file drag & drop anywhere
  document.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); $('#leftPanel').classList.add('dragover'); } });
  document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('#leftPanel').classList.remove('dragover'); });
  document.addEventListener('drop', e => {
    $('#leftPanel').classList.remove('dragover');
    if (e.dataTransfer.files?.length) { e.preventDefault(); uploadFiles([...e.dataTransfer.files]); }
  });
  // timeline height splitter
  const sp = $('#splitter');
  sp.addEventListener('pointerdown', e => {
    sp.setPointerCapture(e.pointerId);
    sp.onpointermove = ev => {
      const hgt = clamp(innerHeight - ev.clientY, 140, innerHeight - 260);
      document.body.style.setProperty('--tl-h', `${hgt}px`);
    };
    sp.onpointerup = () => { sp.onpointermove = null; renderTimeline(); };
  });
  window.addEventListener('resize', () => renderTimeline());
  window.addEventListener('beforeunload', () => {
    if (S.dirty && S.pid) fetch(`/api/projects/${S.pid}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(S.p) });
  });
}


async function trimAudioToWavBlob(url, start, end) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Cannot load audio (${res.status})`);
  const buf = await res.arrayBuffer();
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  try {
    const audio = await ctx.decodeAudioData(buf.slice(0));
    const sr = audio.sampleRate;
    const s0 = Math.max(0, Math.min(start || 0, audio.duration));
    let e0 = Math.max(s0 + 0.1, Math.min(end || audio.duration, audio.duration));
    if (e0 - s0 > 20) e0 = s0 + 20;
    const off = Math.floor(s0 * sr);
    const len = Math.max(1, Math.floor((e0 - s0) * sr));
    const ch = audio.numberOfChannels;
    const pcm = new Int16Array(len * ch);
    for (let c = 0; c < ch; c++) {
      const data = audio.getChannelData(c);
      for (let i = 0; i < len; i++) {
        const v = Math.max(-1, Math.min(1, data[off + i] || 0));
        pcm[i * ch + c] = v < 0 ? v * 0x8000 : v * 0x7FFF;
      }
    }
    const blockAlign = ch * 2;
    const ab = new ArrayBuffer(44 + pcm.length * 2);
    const dv = new DataView(ab);
    const ws = (o, str) => { for (let i = 0; i < str.length; i++) dv.setUint8(o + i, str.charCodeAt(i)); };
    ws(0, 'RIFF'); dv.setUint32(4, 36 + pcm.length * 2, true); ws(8, 'WAVE');
    ws(12, 'fmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, ch, true);
    dv.setUint32(24, sr, true); dv.setUint32(28, sr * blockAlign, true); dv.setUint16(32, blockAlign, true); dv.setUint16(34, 16, true);
    ws(36, 'data'); dv.setUint32(40, pcm.length * 2, true);
    new Int16Array(ab, 44).set(pcm);
    return new Blob([ab], { type: 'audio/wav' });
  } finally {
    try { await ctx.close(); } catch {}
  }
}
async function boot() {
  initChrome();
  initTimeline();
  initCanvasInteraction();
  initKeyboard();
  VoiceProg.bind();
  try { S.info = await api('/api/info'); } catch { /* offline */ }
  renderPresetPanels();
  initVoicePanel();
  const list = await api('/api/projects');
  const last = localStorage.getItem('kvs.lastProject');
  const wanted = new URLSearchParams(location.search).get('project') || last;
  let pid = list.find(p => p.id === wanted)?.id || list[0]?.id;
  if (!pid) pid = (await api('/api/projects', { method: 'POST', body: { name: 'គម្រោងដំបូង' } })).id;
  await openProject(pid);
  setZoom(S.pxs);
}
boot().catch(e => { console.error(e); toast(`Error: ${e.message}`, true, 10000); });
