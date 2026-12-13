'use strict';
/* Timeline: tracks, clips, ruler, playhead, drag/trim/razor, snapping, drop targets. */

const waveCache = new Map(); // mediaId -> Promise<number[]>
function loadWave(m) {
  if (!m.wave) return Promise.resolve(null);
  if (!waveCache.has(m.id)) waveCache.set(m.id, fetch(fileUrl(m.wave)).then(r => r.json()).catch(() => null));
  return waveCache.get(m.id);
}

const scroller = () => $('#tlScroll');
const xOf = t => t * S.pxs;
const tOf = x => Math.max(0, x / S.pxs);

function laneTop(trackId) {
  let y = 0;
  for (const tr of S.p.tracks) { if (tr.id === trackId) return y; y += TRACK_H[tr.kind]; }
  return y;
}
function trackAtY(y) {
  let acc = 0;
  for (const tr of S.p.tracks) { const h = TRACK_H[tr.kind]; if (y >= acc && y < acc + h) return tr; acc += h; }
  return null;
}

/* ---------------------------------------------------------------- render */
function renderTimeline() {
  if (!S.p) return;
  const lanes = $('#lanes'), heads = $('#trackHeads');
  const total = Math.max(duration() + 30, scroller().clientWidth / S.pxs);
  $('#tlContent').style.width = `${xOf(total)}px`;
  lanes.innerHTML = '';
  heads.innerHTML = '';
  for (const tr of S.p.tracks) {
    const h = TRACK_H[tr.kind];
    const head = document.createElement('div');
    head.className = `track-head ${tr.kind}`;
    head.style.height = `${h}px`;
    head.dataset.track = tr.id;
    const tag = tr.kind === 'video' ? 'V' : tr.kind === 'audio' ? 'A' : 'T';
    const btn = (key, label, title, on) => `<button data-act="${key}" class="${on ? 'on' : ''}" title="${title}">${label}</button>`;
    head.innerHTML = `<span class="tag">${tag}</span><span class="name" title="Double-click ដើម្បីប្តូរឈ្មោះ">${esc(tr.name)}${tr.role ? ` <small class="hint">${tr.role}</small>` : ''}</span>` +
      (tr.kind !== 'audio' ? btn('hidden', '👁', 'លាក់ Track', tr.hidden) : '') +
      (tr.kind !== 'text' ? btn('muted', 'M', 'Mute', tr.muted) : '') +
      btn('locked', '🔒', 'Lock', tr.locked);
    heads.appendChild(head);

    const lane = document.createElement('div');
    lane.className = `lane ${tr.kind}`;
    lane.style.height = `${h}px`;
    lane.dataset.track = tr.id;
    for (const c of S.p.clips.filter(c => c.track === tr.id)) lane.appendChild(clipEl(c, h));
    lanes.appendChild(lane);
  }
  $('#playhead').style.height = `${lanes.offsetHeight + 24}px`;
  renderRuler();
  updatePlayhead();
  $('#tcDur').textContent = tc(duration());
}

function clipEl(c, h) {
  const m = mediaOf(c);
  const el = document.createElement('div');
  el.className = `clip ${c.type}${S.sel.has(c.id) ? ' selected' : ''}${c.enabled === false ? ' disabled' : ''}`;
  el.dataset.id = c.id;
  el.style.left = `${xOf(c.start)}px`;
  el.style.width = `${Math.max(3, xOf(c.dur))}px`;
  const icon = { video: '🎞', image: '🖼', audio: '♪', text: '🅣' }[c.type];
  let label = c.type === 'text' ? (c.text || '').replace(/\n/g, ' ') : (m?.name || '?');
  if ((c.speed || 1) !== 1) label += ` (${Math.round(c.speed * 100)}%)`;
  if (c.mute) label = '🔇 ' + label;
  let inner = '';
  if ((c.type === 'video' || c.type === 'image') && m?.strip) {
    inner += `<div class="strip" style="background-image:url('${fileUrl(m.strip)}')"></div>`;
  }
  const tr = c.trans || {};
  if (tr.type && tr.type !== 'none') inner += `<div class="tr-badge" style="width:${Math.max(4, xOf(Math.min(tr.dur, c.dur)))}px" title="${tr.type}"></div>`;
  const fx = c.fx && Object.entries(c.fx).some(([k, v]) => v !== FX_DEFAULT[k]);
  const badges = `${fx ? '🎨' : ''}${c.key?.on ? '🟩' : ''}${c.fadeIn || c.fadeOut ? '◢' : ''}`;
  if (S.sel.has(c.id)) {
    for (const t of allKeyTimes(c)) {
      if (t < 0 || t > c.dur) continue;
      inner += `<div class="kfd" data-kt="${t}" style="left:${xOf(t)}px" title="Keyframe ${t.toFixed(2)}s"></div>`;
    }
  } else if (isKeyed(c)) inner += '<div class="fx kfmark">◆</div>';
  inner += `<div class="label">${icon} ${esc(label)}</div>${badges ? `<div class="fx">${badges}</div>` : ''}`;
  inner += `<div class="trim l"></div><div class="trim r"></div>`;
  el.innerHTML = inner;
  if (c.type === 'audio' && m) drawWave(el, c, m, h);
  return el;
}

async function drawWave(el, c, m, h) {
  const peaks = await loadWave(m);
  if (!peaks?.length || !el.isConnected) return;
  const w = Math.min(Math.max(3, Math.round(xOf(c.dur))), 8000);
  const cv = document.createElement('canvas');
  cv.className = 'wave';
  const ch = h - 20;
  cv.width = w; cv.height = ch;
  cv.style.height = `${ch}px`;
  cv.style.width = `${w}px`;
  const g = cv.getContext('2d');
  g.fillStyle = 'rgba(210,255,230,0.75)';
  const speed = c.speed || 1, vol = Math.min(2, c.volume ?? 1);
  const secPerPx = speed / S.pxs;
  for (let x = 0; x < w; x++) {
    const a = Math.floor(((c.in || 0) + x * secPerPx) * 100);
    const b = Math.max(a + 1, Math.floor(((c.in || 0) + (x + 1) * secPerPx) * 100));
    let pk = 0;
    for (let i = a; i < b && i < peaks.length; i++) pk = Math.max(pk, peaks[i]);
    const hh = Math.max(1, (pk / 255) * ch * 0.95 * Math.min(1.4, vol));
    g.fillRect(x, (ch - hh) / 2, 1, hh);
  }
  el.appendChild(cv);
}

function renderRuler() {
  const ruler = $('#ruler');
  const sc = scroller();
  const steps = [1 / fps(), 5 / fps(), 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
  const step = steps.find(s => s * S.pxs >= 80) || 600;
  const t0 = Math.max(0, Math.floor(tOf(sc.scrollLeft) / step) * step - step);
  const t1 = tOf(sc.scrollLeft + sc.clientWidth) + step;
  let html = '';
  const inP = S.p.inPoint, outP = S.p.outPoint;
  if (inP != null && outP != null && outP > inP) {
    html += `<div class="inout" style="left:${xOf(inP)}px;width:${xOf(outP - inP)}px"></div>`;
  }
  for (let t = t0; t <= t1; t += step) {
    html += `<div class="tick" style="left:${xOf(t)}px">${step < 1 ? tc(t).slice(3) : fmtDur(t)}</div>`;
    for (let i = 1; i < 5; i++) html += `<div class="tick minor" style="left:${xOf(t + (step * i) / 5)}px"></div>`;
  }
  for (const mk of S.p.markers || []) {
    html += `<div class="marker" data-t="${mk.t}" style="left:${xOf(mk.t)}px" title="${esc(mk.label || 'Marker')} — double-click ដើម្បីលុប"></div>`;
  }
  ruler.innerHTML = html;
}

function updatePlayhead(follow = false) {
  const x = xOf(S.t);
  $('#playhead').style.left = `${x}px`;
  $('#tcCur').textContent = tc(S.t);
  if (follow) {
    const sc = scroller();
    if (x > sc.scrollLeft + sc.clientWidth - 40) sc.scrollLeft = x - 60;
    else if (x < sc.scrollLeft) sc.scrollLeft = Math.max(0, x - 60);
  }
}

/* ---------------------------------------------------------------- snapping */
function snapCandidates(excl) {
  const pts = [0, S.t];
  for (const c of S.p.clips) if (!excl.has(c.id)) pts.push(c.start, c.start + c.dur);
  for (const mk of S.p.markers || []) pts.push(mk.t);
  return pts;
}
function snapTime(times, excl, ev) {
  if (!S.snap || ev?.altKey) return { delta: 0, at: null };
  const th = 8 / S.pxs;
  let best = { delta: 0, at: null, d: th };
  for (const p of snapCandidates(excl)) {
    for (const t of times) {
      const d = Math.abs(p - t);
      if (d < best.d) best = { delta: p - t, at: p, d };
    }
  }
  return best;
}
function showSnap(at) {
  const ln = $('#snapLine');
  if (at === null || at === undefined) { ln.classList.add('hidden'); return; }
  ln.classList.remove('hidden');
  ln.style.left = `${xOf(at)}px`;
}

/* ---------------------------------------------------------------- interaction */
function contentX(ev) {
  const r = $('#tlContent').getBoundingClientRect();
  return ev.clientX - r.left;
}
function lanesY(ev) {
  const r = $('#lanes').getBoundingClientRect();
  return ev.clientY - r.top;
}

function initTimeline() {
  const lanes = $('#lanes');
  const sc = scroller();
  // Alt+drag clones: releasing Alt must not send focus to the browser menu (Windows)
  window.addEventListener('keyup', e => { if (e.key === 'Alt') e.preventDefault(); });
  sc.addEventListener('scroll', () => {
    $('#tlHeaders').scrollTop = sc.scrollTop;
    renderRuler();
  });
  $('#trackHeads').parentElement.addEventListener('wheel', ev => { sc.scrollTop += ev.deltaY; ev.preventDefault(); }, { passive: false });
  sc.addEventListener('wheel', ev => {
    if (ev.ctrlKey || ev.altKey) {
      ev.preventDefault();
      const mouseT = tOf(contentX(ev));
      const before = ev.clientX - sc.getBoundingClientRect().left;
      setZoom(S.pxs * (ev.deltaY < 0 ? 1.15 : 1 / 1.15));
      sc.scrollLeft = xOf(mouseT) - before;
    } else if (!ev.shiftKey && Math.abs(ev.deltaY) > Math.abs(ev.deltaX) && sc.scrollHeight <= sc.clientHeight + 2) {
      sc.scrollLeft += ev.deltaY;
      ev.preventDefault();
    }
  }, { passive: false });

  // ruler scrub + markers
  const ruler = $('#ruler');
  ruler.addEventListener('pointerdown', ev => {
    const mk = ev.target.closest('.marker');
    if (mk) { seek(+mk.dataset.t); return; }
    ruler.setPointerCapture(ev.pointerId);
    const move = e => seek(snapFrame(tOf(contentX(e))));
    move(ev);
    ruler.onpointermove = move;
    ruler.onpointerup = () => { ruler.onpointermove = null; };
  });
  ruler.addEventListener('dblclick', ev => {
    const mk = ev.target.closest('.marker');
    if (mk) commit(() => { S.p.markers = S.p.markers.filter(m => Math.abs(m.t - +mk.dataset.t) > 1e-6); });
  });

  // track header buttons
  $('#trackHeads').addEventListener('click', ev => {
    const b = ev.target.closest('button[data-act]');
    if (!b) return;
    const tr = trackById(b.closest('.track-head').dataset.track);
    commit(() => { tr[b.dataset.act] = !tr[b.dataset.act]; }, { inspector: false });
  });
  $('#trackHeads').addEventListener('dblclick', ev => {
    const h = ev.target.closest('.track-head');
    if (!h) return;
    const tr = trackById(h.dataset.track);
    const name = prompt('ឈ្មោះ Track', tr.name);
    if (name) commit(() => { tr.name = name.trim(); });
  });
  $('#trackHeads').addEventListener('contextmenu', ev => {
    const h = ev.target.closest('.track-head');
    if (!h) return;
    ev.preventDefault();
    const tr = trackById(h.dataset.track);
    const items = [];
    if (tr.kind === 'audio') {
      for (const role of ['voice', 'music', 'sfx']) {
        items.push({ label: `${tr.role === role ? '✓ ' : ''}Role: ${role}${role === 'music' ? ' (ducking)' : ''}`, fn: () => commit(() => { tr.role = role; }) });
      }
    }
    if (tr.kind === 'text') items.push({ label: `${tr.subtitle ? '✓ ' : ''}Subtitle track (export .srt)`, fn: () => commit(() => { tr.subtitle = !tr.subtitle; }) });
    if (tr.kind === 'text') items.push({ label: '✨ Caption Style (TikTok / Reels)', fn: () => openCaptionStyle(tr.id) });
    if (tr.kind === 'text') items.push({ label: '🌐 បកប្រែ Track ទាំងមូល', fn: () => openTranslateTrack(tr) });
    if (tr.kind === 'text') items.push({ label: '🎙 Dub Track ទាំងមូល (បង្កើតសំឡេងពីអក្សរទាំងអស់)', fn: () => narrateClips(S.p.clips.filter(c => c.track === tr.id && c.enabled !== false)) });
    items.push({ sep: true });
    items.push({ label: '↑ ផ្លាស់ទីឡើង', fn: () => moveTrack(tr, -1) });
    items.push({ label: '↓ ផ្លាស់ទីចុះ', fn: () => moveTrack(tr, 1) });
    items.push({ label: '🗑 លុប Track', fn: () => deleteTrack(tr) });
    showMenu(ev.clientX, ev.clientY, items);
  });

  // clip / lane pointer handling
  lanes.addEventListener('pointerdown', ev => {
    if (ev.button !== 0) return;
    const clipDiv = ev.target.closest('.clip');
    const t = tOf(contentX(ev));
    if (!clipDiv) return startMarquee(ev); // drag = box select · click = seek
    const c = clipById(clipDiv.dataset.id);
    const tr = trackById(c.track);
    const kd = ev.target.closest('.kfd');
    if (kd) { seek(c.start + +kd.dataset.kt); renderInspector(); return; }
    if (S.tool === 'razor') {
      if (tr.locked) return;
      let at = snapFrame(t);
      if (Math.abs(xOf(at) - xOf(S.t)) < 8) at = snapFrame(S.t);
      commit(() => splitClip(c, at));
      return;
    }
    if (ev.shiftKey || ev.ctrlKey) {
      S.sel.has(c.id) ? S.sel.delete(c.id) : S.sel.add(c.id);
    } else if (!S.sel.has(c.id)) {
      S.sel = new Set([c.id]);
    }
    renderInspector();
    $$('.clip', lanes).forEach(d => d.classList.toggle('selected', S.sel.has(d.dataset.id)));
    requestDraw();
    if (tr.locked) return;
    const trim = ev.target.closest('.trim');
    startClipDrag(ev, c, trim ? (trim.classList.contains('l') ? 'trimL' : 'trimR') : 'move');
  });

  lanes.addEventListener('contextmenu', ev => {
    ev.preventDefault();
    const clipDiv = ev.target.closest('.clip');
    const t = snapFrame(tOf(contentX(ev)));
    if (clipDiv) {
      const c = clipById(clipDiv.dataset.id);
      if (!S.sel.has(c.id)) { S.sel = new Set([c.id]); renderTimeline(); renderInspector(); }
      const items = [
        { label: '✂ Split ត្រង់ Playhead (S)', fn: splitAtPlayhead },
        { label: '⧉ Duplicate (Ctrl+D)', fn: duplicateSel },
        { label: '⎘ Copy (Ctrl+C)', fn: copySel },
        { sep: true },
        { label: c.enabled === false ? '✓ Enable clip' : '⦸ Disable clip', fn: () => commit(() => { for (const x of selected()) x.enabled = x.enabled === false; }) },
      ];
      const selTexts = selected().filter(x => x.type === 'text');
      if (selTexts.length) items.push({ label: `🎙 បង្កើតសំឡេងពីអក្សរ${selTexts.length > 1 ? ` (${selTexts.length} Clip)` : ''}`, fn: () => narrateClips(selTexts) });
      if (c.type === 'video' && mediaOf(c)?.hasAudio) items.push({ label: '🔊 Detach audio (បំបែកសំឡេង)', fn: () => detachAudio(c) });
      if (c.type !== 'text') items.push({ label: c.mute ? '🔊 Unmute' : '🔇 Mute clip', fn: () => commit(() => { c.mute = !c.mute; }) });
      if ((c.type === 'audio' || c.type === 'video') && mediaOf(c)?.hasAudio) items.push({ label: '📝 Subtitle ពីសំឡេង (Speech-to-text)', fn: () => autoCaption(c) });
      if ((c.type === 'audio' || c.type === 'video') && mediaOf(c)?.hasAudio) items.push({ label: '🎤 ប្រើជា Voice Model (Clone)', fn: () => window.useClipAsVoiceModel?.(c) });
      if ((c.type === 'audio' || c.type === 'video') && mediaOf(c)?.hasAudio) items.push({ label: '🌐 បកប្រែវីដេអូនេះ (Caption + សំឡេង AI)', fn: () => { S.sel = new Set([c.id]); openTranslate(c.media); } });
      if (rfVisual(c)) items.push({ label: '📐 Auto Reframe (9:16 / 1:1 តាមមុខមនុស្ស)', fn: () => { S.sel = new Set([c.id]); openReframe(c); } });
      items.push({ label: '🧩 Effect / Plugin…', fn: () => openPlugins('installed') });
      if (isKeyed(c)) items.push({ label: '◇ លុប Keyframe ទាំងអស់', fn: () => commit(() => { for (const k of KF_PROPS) if (c.kf?.[k]) { c[k] = valAt(c, k, localT(c)); delete c.kf[k]; } }) });
      items.push({ sep: true });
      items.push({ label: '🗑 Delete (Del)', fn: () => deleteClips([...S.sel]) });
      items.push({ label: '⇠ Ripple delete (Shift+Del)', fn: () => deleteClips([...S.sel], true) });
      showMenu(ev.clientX, ev.clientY, items);
    } else {
      const tr = trackAtY(lanesY(ev));
      const items = [{ label: '📋 Paste នៅទីនេះ', fn: () => { seek(t); paste(); } }];
      if (tr) {
        const before = S.p.clips.filter(c => c.track === tr.id && c.start + c.dur <= t + EPS);
        const after = S.p.clips.filter(c => c.track === tr.id && c.start >= t - EPS);
        if (after.length) {
          const gapStart = before.length ? Math.max(...before.map(c => c.start + c.dur)) : 0;
          const gapEnd = Math.min(...after.map(c => c.start));
          if (gapEnd - gapStart > EPS) items.push({
            label: `⇠ Ripple delete gap (${(gapEnd - gapStart).toFixed(2)}s)`,
            fn: () => commit(() => { for (const c of after) c.start -= gapEnd - gapStart; }),
          });
        }
      }
      showMenu(ev.clientX, ev.clientY, items);
    }
  });

  // drop targets: media, text presets, transitions
  lanes.addEventListener('dragover', ev => {
    const types = ev.dataTransfer.types;
    if (!types.includes('x-media') && !types.includes('x-text') && !types.includes('x-trans')) return;
    ev.preventDefault();
    $$('.lane.drop').forEach(l => l.classList.remove('drop'));
    if (!types.includes('x-trans')) trackAtY(lanesY(ev)) && $(`.lane[data-track="${trackAtY(lanesY(ev)).id}"]`)?.classList.add('drop');
  });
  lanes.addEventListener('dragleave', () => $$('.lane.drop').forEach(l => l.classList.remove('drop')));
  lanes.addEventListener('drop', ev => {
    ev.preventDefault();
    $$('.lane.drop').forEach(l => l.classList.remove('drop'));
    const dt = ev.dataTransfer;
    const t = snapFrame(tOf(contentX(ev)));
    const tr = trackAtY(lanesY(ev));
    if (dt.getData('x-trans')) {
      const clipDiv = ev.target.closest('.clip');
      if (clipDiv) applyTransition([clipById(clipDiv.dataset.id)], dt.getData('x-trans'));
      return;
    }
    if (dt.getData('x-media')) {
      const m = S.p.media[dt.getData('x-media')];
      if (!m) return;
      const kind = m.kind === 'audio' ? 'audio' : 'video';
      let target = tr && tr.kind === kind && !tr.locked ? tr : firstTrack(kind);
      if (!target) return toast('គ្មាន Track សមស្រប', true);
      const c = newMediaClip(m, target.id, t);
      const sn = snapTime([c.start, c.start + c.dur], new Set());
      c.start = Math.max(0, snapFrame(c.start + sn.delta));
      commit(() => { addClipAt(c); S.sel = new Set([c.id]); });
      return;
    }
    if (dt.getData('x-text')) {
      const preset = TEXT_PRESETS[+dt.getData('x-text')];
      const target = tr && tr.kind === 'text' && !tr.locked ? tr : null;
      seek(t);
      addTextAtPlayhead(preset, target?.id);
    }
  });
}

/* ---------------------------------------------------------------- Premiere-style selection and drag */
const kindOfType = type => (type === 'audio' ? 'audio' : type === 'text' ? 'text' : 'video');

/** Floating hint next to the pointer while dragging (offset, clone, clips). */
function tlTip(ev, html) {
  let tip = $('#tlTip');
  if (!html) { if (tip) tip.style.display = 'none'; return; }
  if (!tip) { tip = document.createElement('div'); tip.id = 'tlTip'; document.body.appendChild(tip); }
  tip.style.display = 'block';
  tip.innerHTML = html;
  tip.style.left = `${ev.clientX + 14}px`;
  tip.style.top = `${ev.clientY + 16}px`;
}
const signed = s => `${s < 0 ? '−' : '+'}${tc(Math.abs(s))}`;

/** Keep the pointer in view while dragging near the left/right edge of the timeline. */
function tlEdgeScroll(e) {
  const sc = scroller(), r = sc.getBoundingClientRect();
  if (e.clientX > r.right - 30) sc.scrollLeft += 18;
  else if (e.clientX < r.left + 30) sc.scrollLeft -= 18;
}

/** Drag on empty lanes: rubber-band (marquee) selection; a plain click still seeks and clears the selection. */
function startMarquee(ev) {
  const lanes = $('#lanes');
  const add = ev.shiftKey || ev.ctrlKey || ev.metaKey;
  const base = add ? new Set(S.sel) : new Set();
  const x0 = contentX(ev), y0 = lanesY(ev);
  let box = null;
  lanes.setPointerCapture(ev.pointerId);
  lanes.onpointermove = e => {
    const x1 = contentX(e), y1 = lanesY(e);
    if (!box && Math.hypot(x1 - x0, y1 - y0) < 5) return;
    if (!box) {
      box = document.createElement('div');
      box.id = 'tlMarquee';
      $('#tlContent').appendChild(box);
    }
    tlEdgeScroll(e);
    const l = Math.min(x0, x1), r = Math.max(x0, x1), t = Math.min(y0, y1), b = Math.max(y0, y1);
    Object.assign(box.style, { left: `${l}px`, width: `${r - l}px`, top: `${lanes.offsetTop + t}px`, height: `${b - t}px` });
    const t0 = tOf(l), t1 = tOf(r);
    const hit = new Set(base);
    for (const c of S.p.clips) {
      const tr = trackById(c.track);
      if (!tr || tr.locked) continue;
      const top = laneTop(tr.id), h = TRACK_H[tr.kind];
      if (top + h > t && top < b && c.start + c.dur > t0 && c.start < t1) hit.add(c.id);
    }
    S.sel = hit;
    $$('.clip', lanes).forEach(d => d.classList.toggle('selected', S.sel.has(d.dataset.id)));
    tlTip(e, `⬚ ${hit.size} Clip`);
  };
  lanes.onpointerup = () => {
    lanes.onpointermove = lanes.onpointerup = null;
    tlTip(null);
    if (box) { box.parentNode.removeChild(box); renderTimeline(); renderInspector(); requestDraw(); return; }
    if (!add) S.sel.clear();
    seek(snapFrame(tOf(x0)));
    renderTimeline(); renderInspector();
  };
}

/**
 * Move / trim clips. Moving takes the whole selection, across tracks too (each clip stays on a track of
 * its kind). Alt (at the start or during the drag) clones: copies move, the originals stay — like Premiere.
 */
function startClipDrag(ev, c, mode) {
  const lanes = $('#lanes');
  const snap = JSON.stringify(S.p);
  const x0 = contentX(ev);
  let group = mode === 'move' ? selected().filter(x => !trackById(x.track)?.locked) : [c];
  const orig = new Map(group.map(x => [x.id, { start: x.start, dur: x.dur, in: x.in, track: x.track, kf: x.kf ? deep(x.kf) : x.kf }]));
  const o = orig.get(c.id);
  let moved = false, clones = null, lastDt = 0, lastDy = 0;
  lanes.setPointerCapture(ev.pointerId);
  const fit = type => S.p.tracks.filter(t => t.kind === kindOfType(type));

  const makeClones = () => {
    for (const x of group) Object.assign(x, orig.get(x.id)); // originals go back where they were
    const ids = new Map();
    clones = group.map(x => { const y = deep(x); y.id = uid(); ids.set(x.id, y.id); return y; });
    for (const y of clones) if (y.voice && ids.has(y.voice)) y.voice = ids.get(y.voice); // captions follow their copied voice
    for (const [from, to] of ids) orig.set(to, orig.get(from));
    S.p.clips.push(...clones);
    c = clones[group.indexOf(c)];
    group = clones;
    S.sel = new Set(clones.map(y => y.id));
    document.body.classList.add('tl-cloning');
    renderTimeline();
  };
  if (mode === 'move' && ev.altKey) makeClones();

  lanes.onpointermove = e => {
    const dx = contentX(e) - x0;
    if (!moved && Math.abs(dx) < 3 && mode === 'move' && Math.abs(lanesY(e) - lanesY(ev)) < 6) return;
    moved = true;
    if (mode === 'move' && e.altKey && !clones) makeClones();
    tlEdgeScroll(e);
    let dt = dx / S.pxs;
    const excl = new Set(group.map(x => x.id));
    const snapEv = clones ? null : e; // Alt clones here, so it does not also turn snapping off
    if (mode === 'move') {
      const minStart = Math.min(...group.map(x => orig.get(x.id).start));
      dt = Math.max(dt, -minStart);
      const sn = snapTime([o.start + dt, o.start + o.dur + dt], excl, snapEv);
      dt = Math.max(dt + sn.delta, -minStart);
      showSnap(sn.at);
      for (const x of group) x.start = snapFrame(orig.get(x.id).start + dt);
      lastDt = c.start - o.start;
      // vertical: the grabbed clip's track step, applied to every selected clip of the same kind
      const tr = trackAtY(lanesY(e));
      const kind = kindOfType(c.type);
      if (tr && tr.kind === kind) {
        const list = fit(c.type);
        const dy = list.indexOf(tr) - list.findIndex(t => t.id === o.track);
        const same = group.filter(x => kindOfType(x.type) === kind);
        const ok = same.every(x => {
          const l = fit(x.type), t2 = l[l.findIndex(t => t.id === orig.get(x.id).track) + dy];
          return t2 && !t2.locked;
        });
        if (ok) lastDy = dy;
        for (const x of same) {
          const l = fit(x.type);
          x.track = l[l.findIndex(t => t.id === orig.get(x.id).track) + lastDy].id;
        }
      }
      tlTip(e, `${clones ? '⧉ Clone' : '↔'} ${group.length > 1 ? `${group.length} Clip · ` : ''}<b>${signed(lastDt)}</b>${lastDy ? ` · ${lastDy > 0 ? '↓' : '↑'}${Math.abs(lastDy)} Track` : ''}`);
    } else if (mode === 'trimL') {
      let ns = o.start + dt;
      const sn = snapTime([ns], excl, e);
      ns += sn.delta;
      showSnap(sn.at);
      const minStart = c.type === 'video' || c.type === 'audio' ? o.start - (o.in || 0) / (c.speed || 1) : 0;
      ns = clamp(ns, Math.max(0, minStart), o.start + o.dur - 1 / fps());
      ns = snapFrame(ns);
      c.start = ns;
      c.dur = o.start + o.dur - ns;
      if (c.in !== undefined) c.in = Math.max(0, (o.in || 0) + (ns - o.start) * (c.speed || 1));
      if (o.kf) { c.kf = deep(o.kf); shiftKeys(c, ns - o.start); }
      tlTip(e, `⇤ ${signed(c.start - o.start)} · ${tc(c.dur)}`);
    } else {
      let ne = o.start + o.dur + dt;
      const sn = snapTime([ne], excl, e);
      ne += sn.delta;
      showSnap(sn.at);
      c.dur = snapFrame(clamp(ne - o.start, 1 / fps(), Math.min(maxDurFor(c), 36000)));
      tlTip(e, `⇥ ${signed(c.dur - o.dur)} · ${tc(c.dur)}`);
    }
    // live DOM update
    for (const x of group) {
      const d = $(`.clip[data-id="${x.id}"]`);
      if (!d) continue;
      d.style.left = `${xOf(x.start)}px`;
      d.style.width = `${Math.max(3, xOf(x.dur))}px`;
      const lane = $(`.lane[data-track="${x.track}"]`);
      if (lane && d.parentElement !== lane) lane.appendChild(d);
    }
    if (mode !== 'move') { S.t = mode === 'trimL' ? c.start : c.start + c.dur - 1 / fps(); updatePlayhead(); requestDraw(); }
  };
  lanes.onpointerup = () => {
    lanes.onpointermove = lanes.onpointerup = null;
    showSnap(null);
    tlTip(null);
    document.body.classList.remove('tl-cloning');
    if (!moved) {
      if (clones) { S.p.clips = S.p.clips.filter(x => !clones.includes(x)); S.sel = new Set(orig.keys()); renderTimeline(); }
      for (const x of group) Object.assign(x, orig.get(x.id));
      return;
    }
    pushUndo(snap);
    const keep = new Set(group.map(x => x.id));
    for (const x of group) overwrite(x.track, x.start, x.start + x.dur, keep);
    if (clones) toast(`⧉ បាន Clone ${clones.length} Clip`);
    changed();
  };
}

function setZoom(pxs) {
  S.pxs = clamp(pxs, 2, 600);
  $('#zoom').value = Math.round(Math.sqrt(S.pxs) * 20);
  renderTimeline();
}
function zoomFromSlider(v) { setZoom((v / 20) ** 2); }
function fitTimeline() {
  setZoom((scroller().clientWidth - 40) / Math.max(10, duration()));
  scroller().scrollLeft = 0;
}

function applyTransition(clips, type) {
  const vis = clips.filter(Boolean);
  if (!vis.length) return toast('សូមជ្រើស Clip ជាមុនសិន');
  commit(() => { for (const c of vis) c.trans = { type, dur: c.trans?.dur || 0.6 }; });
  toast(`Transition: ${type}`);
}

function moveTrack(tr, dir) {
  const i = S.p.tracks.indexOf(tr), j = i + dir;
  if (j < 0 || j >= S.p.tracks.length || S.p.tracks[j].kind !== tr.kind) return toast('អាចផ្លាស់ទីបានតែក្នុងប្រភេទដូចគ្នា');
  commit(() => { [S.p.tracks[i], S.p.tracks[j]] = [S.p.tracks[j], S.p.tracks[i]]; });
}
function deleteTrack(tr) {
  const n = S.p.clips.filter(c => c.track === tr.id).length;
  if (S.p.tracks.filter(t => t.kind === tr.kind).length <= 1) return toast('ត្រូវទុកយ៉ាងហោចណាស់ ១ Track', true);
  if (n && !confirm(`Track នេះមាន ${n} Clip។ លុបទាំងអស់?`)) return;
  commit(() => {
    S.p.clips = S.p.clips.filter(c => c.track !== tr.id);
    S.p.tracks = S.p.tracks.filter(t => t !== tr);
  });
}
function addTrack(kind) {
  commit(() => {
    const prefix = kind === 'video' ? 'V' : kind === 'audio' ? 'A' : 'T';
    let n = 1;
    while (S.p.tracks.some(t => t.id === `${prefix}${n}`)) n++;
    const tr = { id: `${prefix}${n}`, kind, name: `${prefix}${n}` };
    if (kind === 'audio') tr.role = 'sfx';
    const idx = S.p.tracks.findIndex(t => t.kind === kind);
    if (kind === 'audio') {
      const last = S.p.tracks.map(t => t.kind).lastIndexOf('audio');
      S.p.tracks.splice(last + 1, 0, tr);
    } else {
      S.p.tracks.splice(Math.max(0, idx), 0, tr);
    }
  });
}

/* ---------------------------------------------------------------- context menu */
function showMenu(x, y, items) {
  const m = $('#ctxMenu');
  m.innerHTML = '';
  for (const it of items) {
    if (it.sep) { m.appendChild(document.createElement('hr')); continue; }
    const b = document.createElement('button');
    b.textContent = it.label;
    b.onclick = () => { hideMenu(); it.fn(); };
    m.appendChild(b);
  }
  m.classList.remove('hidden');
  m.style.left = `${Math.min(x, innerWidth - m.offsetWidth - 8)}px`;
  m.style.top = `${Math.min(y, innerHeight - m.offsetHeight - 8)}px`;
}
function hideMenu() { $('#ctxMenu').classList.add('hidden'); }
