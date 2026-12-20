'use strict';
/* 🎵 Music & SFX library: real recordings (Wikimedia Commons: CC0 / public domain / CC BY), kept offline,
   searchable by mood; own files can be added. Server: /api/audiolib*, /api/projects/{pid}/audiolib. */

const AL = { items: [], moods: {}, kinds: {}, tab: 'music', mood: '', kind: '', q: '', fav: false, online: [], audio: null, playing: null };

async function alLoad() {
  const d = await api('/api/audiolib');
  Object.assign(AL, { items: d.items, moods: d.moods, kinds: d.sfx_kinds });
}

function alStop() {
  AL.audio?.pause();
  AL.playing = null;
  $$('[data-alplay]').forEach(b => { b.textContent = '▶'; });
}

function alPlay(btn, src, key) {
  if (AL.playing === key) return alStop();
  alStop();
  AL.audio ||= new Audio();
  AL.audio.src = src;
  AL.audio.play().catch(e => toast(e.message, true));
  AL.audio.onended = alStop;
  AL.playing = key;
  btn.textContent = '⏸';
}

async function openAudioLib(tab = null) {
  try { await alLoad(); } catch (e) { return toast(e.message, true); }
  if (tab) AL.tab = tab;
  const body = modal('<div id="alBody"></div>');
  $('.modal-card').classList.add('tr-wide');
  // closing the dialog in any way stops the preview
  const mo = new MutationObserver(() => { if ($('#modal').classList.contains('hidden') || !$('#alBody')) { alStop(); mo.disconnect(); } });
  mo.observe($('#modal'), { attributes: true, attributeFilter: ['class'] });
  alRender(body.querySelector('#alBody'));
}

function alLicense(x) {
  if (x.user) return '<span class="al-lic own" title="ឯកសារផ្ទាល់ខ្លួន">ផ្ទាល់ខ្លួន</span>';
  return x.credit
    ? `<span class="al-lic by" title="${esc(x.credit)}">${esc(x.license)} · ត្រូវដាក់ Credit</span>`
    : `<span class="al-lic free" title="មិនចាំបាច់ដាក់ឈ្មោះ">${esc(x.license || 'CC0')} · ឥតលក្ខខណ្ឌ</span>`;
}

function alRender(box) {
  const music = AL.items.filter(x => x.kind === 'music'), sfx = AL.items.filter(x => x.kind === 'sfx');
  const tabs = [['music', `🎵 ភ្លេង (${music.length})`], ['sfx', `🔊 Sound Effect (${sfx.length})`], ['online', '🌐 ស្វែងរកបន្ថែម (Wikimedia)']];
  box.innerHTML = `<h3>🎵 បណ្ណាល័យភ្លេង & Sound Effect</h3>
    <div class="hint">ភ្លេង/SFX ពិតៗ ឥតគិតថ្លៃ (CC0 · Public domain · CC BY) រក្សាទុកក្នុងកុំព្យូទ័រ → ប្រើបានពេលគ្មានអ៊ីនធឺណិត · ស្វែងរកតាមអារម្មណ៍ · Template ជ្រើសឱ្យអូតូ</div>
    <div class="al-tabs">${tabs.map(([k, l]) => `<button data-tab="${k}" class="${AL.tab === k ? 'on' : ''}">${l}</button>`).join('')}</div>
    <div id="alPane"></div>
    <div id="alProgBox" class="hidden"><div class="progress"><div id="alBar"></div></div><div id="alProg" class="hint"></div></div>
    <div class="modal-actions">
      <label class="btn">⬆ បន្ថែមឯកសារផ្ទាល់ខ្លួន<input id="alUp" type="file" accept="audio/*,video/*" multiple hidden></label>
      <button id="alStarter" title="ភ្លេង ~៤៥ បទ + SFX ~៤៥ (~150MB) ពី Wikimedia Commons">⬇ ទាញយកកញ្ចប់ចាប់ផ្តើម</button>
      <button id="alClose">បិទ</button></div>`;
  const q = s => box.querySelector(s);
  box.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { alStop(); AL.tab = b.dataset.tab; alRender(box); });
  q('#alClose').onclick = () => { alStop(); closeModal(); };
  q('#alUp').onchange = e => alUpload(box, [...e.target.files]);
  q('#alStarter').onclick = () => alDownload(box, { starter: true });
  if (!AL.items.length && AL.tab !== 'online') {
    q('#alPane').innerHTML = `<div class="al-empty">📭 បណ្ណាល័យនៅទទេ<br><br>
      <button class="primary" id="alStarter2">⬇ ទាញយកកញ្ចប់ចាប់ផ្តើម (ភ្លេង + SFX ~150MB · ម្តងគត់)</button><br><br>
      <span class="hint">ឬ ⬆ បន្ថែមភ្លេងផ្ទាល់ខ្លួន · ឬ 🌐 ស្វែងរកបន្ថែម</span></div>`;
    q('#alStarter2').onclick = () => alDownload(box, { starter: true });
    return;
  }
  if (AL.tab === 'online') return alRenderOnline(box);
  alRenderList(box);
}

function alRenderList(box) {
  const pane = box.querySelector('#alPane');
  const isMusic = AL.tab === 'music';
  const chips = isMusic ? AL.moods : AL.kinds;
  const key = isMusic ? 'mood' : 'kind';
  const counts = {};
  for (const x of AL.items.filter(i => i.kind === AL.tab)) for (const k of isMusic ? (x.moods || []) : [x.sfx]) counts[k] = (counts[k] || 0) + 1;
  pane.innerHTML = `<div class="row al-filter">
      <input id="alQ" type="text" placeholder="🔍 ស្វែងរក (ខ្មែរ ឬ English: សប្បាយ, ទះដៃ, piano...)" value="${esc(AL.q)}">
      <label class="check"><input id="alFav" type="checkbox" ${AL.fav ? 'checked' : ''}> ★ ចូលចិត្ត</label></div>
    <div class="vchips al-moods"><button data-chip="" class="vchip ${AL[key] ? '' : 'on'}">ទាំងអស់</button>${Object.entries(chips).filter(([k]) => counts[k]).map(([k, l]) =>
      `<button data-chip="${k}" class="vchip ${AL[key] === k ? 'on' : ''}">${esc(l)} <small>${counts[k]}</small></button>`).join('')}</div>
    <div class="al-list" id="alList"></div>`;
  const draw = () => {
    const q = AL.q.toLowerCase();
    const list = AL.items.filter(x => x.kind === AL.tab
      && (!AL[key] || (isMusic ? (x.moods || []).includes(AL.mood) : x.sfx === AL.kind))
      && (!AL.fav || x.fav) && (!q || khMatch(`${x.title} ${x.artist} ${x.album || ''} ${(x.moods || []).map(m => `${m} ${AL.moods[m] || ''}`).join(' ')} ${x.sfx || ''} ${AL.kinds[x.sfx] || ''}`, q, draw)))
      .sort((a, b) => (b.fav ? 1 : 0) - (a.fav ? 1 : 0) || a.title.localeCompare(b.title));
    pane.querySelector('#alList').innerHTML = list.length ? list.map(x => `<div class="al-row" data-id="${x.id}">
        <button data-alplay="${x.id}" title="ស្ដាប់">▶</button>
        <div class="al-main"><div class="al-title">${esc(x.title)}</div>
          <div class="hint">${x.artist ? esc(x.artist) + ' · ' : ''}${fmtDur(x.duration || 0)}${x.bpm ? ` · ${x.bpm} BPM` : ''} ${alLicense(x)}</div>
          <div class="al-tags">${isMusic ? (x.moods || []).map(m => `<span class="chip">${esc(AL.moods[m] || m)}</span>`).join('') : `<span class="chip">${esc(AL.kinds[x.sfx] || x.sfx)}</span>`}
            <button class="al-edit" data-edit title="កែ Tag">✎</button></div></div>
        <button data-fav class="${x.fav ? 'favon' : ''}" title="ចូលចិត្ត">★</button>
        <button data-add class="primary" title="ដាក់លើ Timeline">＋ Timeline</button>
        <button data-del title="លុបចេញពីបណ្ណាល័យ">🗑</button></div>`).join('')
      : '<div class="hint" style="padding:16px">គ្មានលទ្ធផល — សាក 🌐 ស្វែងរកបន្ថែម</div>';
    pane.querySelectorAll('.al-row').forEach(row => {
      const x = AL.items.find(i => i.id === row.dataset.id);
      row.querySelector('[data-alplay]').onclick = e => alPlay(e.currentTarget, `/api/audiolib/file/${x.id}`, x.id);
      row.querySelector('[data-add]').onclick = () => alAddToTimeline(x);
      row.querySelector('[data-fav]').onclick = async e => {
        x.fav = !x.fav;
        e.currentTarget.classList.toggle('favon', x.fav);
        await api(`/api/audiolib/${x.id}`, { method: 'PATCH', body: { fav: x.fav } }).catch(err => toast(err.message, true));
      };
      row.querySelector('[data-del]').onclick = async () => {
        if (!confirm(`លុប "${x.title}" ចេញពីបណ្ណាល័យ?`)) return;
        await api(`/api/audiolib/${x.id}`, { method: 'DELETE' });
        AL.items = AL.items.filter(i => i.id !== x.id);
        draw();
      };
      row.querySelector('[data-edit]').onclick = () => alEditTags(x, draw);
    });
  };
  pane.querySelector('#alQ').oninput = e => { AL.q = e.target.value; draw(); };
  pane.querySelector('#alFav').onchange = e => { AL.fav = e.target.checked; draw(); };
  pane.querySelectorAll('[data-chip]').forEach(b => b.onclick = () => {
    AL[key] = b.dataset.chip;
    pane.querySelectorAll('[data-chip]').forEach(c => c.classList.toggle('on', c === b));
    draw();
  });
  draw();
}

function alEditTags(x, redraw) {
  const isMusic = x.kind === 'music';
  const opts = isMusic ? AL.moods : AL.kinds;
  const cur = new Set(isMusic ? x.moods || [] : [x.sfx]);
  const pop = h('div', { class: 'al-pop' });
  pop.innerHTML = `<b>${isMusic ? 'អារម្មណ៍ (ជ្រើសបានច្រើន)' : 'ប្រភេទ'}</b><div class="vchips">${Object.entries(opts).map(([k, l]) =>
    `<button data-k="${k}" class="vchip ${cur.has(k) ? 'on' : ''}">${esc(l)}</button>`).join('')}</div>
    <div class="modal-actions"><button data-x>បោះបង់</button><button data-ok class="primary">រក្សាទុក</button></div>`;
  pop.querySelectorAll('[data-k]').forEach(b => b.onclick = () => {
    if (!isMusic) { cur.clear(); pop.querySelectorAll('[data-k]').forEach(c => c.classList.remove('on')); }
    cur.has(b.dataset.k) ? cur.delete(b.dataset.k) : cur.add(b.dataset.k);
    b.classList.toggle('on', cur.has(b.dataset.k));
  });
  pop.querySelector('[data-x]').onclick = () => pop.remove();
  pop.querySelector('[data-ok]').onclick = async () => {
    const body = isMusic ? { moods: [...cur] } : { sfx: [...cur][0] || 'other' };
    try { Object.assign(x, await api(`/api/audiolib/${x.id}`, { method: 'PATCH', body })); } catch (e) { return toast(e.message, true); }
    pop.remove();
    redraw();
  };
  $('#alBody').appendChild(pop);
}

async function alAddToTimeline(x) {
  let res;
  try {
    await saveNow();
    res = await api(`/api/projects/${S.pid}/audiolib`, { method: 'POST', body: { id: x.id } });
  } catch (e) { return toast(e.message, true); }
  const m = res.media;
  commit(() => {
    S.p.media[m.id] = m;
    if (x.kind === 'music') {
      const tr = firstTrack('audio', t => t.role === 'music') || firstTrack('audio', t => t.role !== 'voice');
      const busy = S.p.clips.some(c => c.track === tr.id);
      const at = busy ? snapFrame(S.t) : 0;
      const c = newMediaClip(m, tr.id, at);
      const end = duration();
      if (end > at + 2 && c.dur > end - at) c.dur = snapFrame(end - at);  // music as long as the video
      c.volume = 0.35;
      c.fadeIn = 0.5;
      c.fadeOut = Math.min(2.5, c.dur / 4);
      addClipAt(c);
    } else {
      const tr = firstTrack('audio', t => t.role === 'sfx') || firstTrack('audio', t => t.role !== 'voice' && t.role !== 'music') || firstTrack('audio');
      addClipAt(newMediaClip(m, tr.id, snapFrame(S.t)));
    }
  }, { media: true });
  toast(`✅ បានដាក់ "${x.title}"${x.credit ? ` · ⚠ សូមដាក់ Credit ក្នុងការពិពណ៌នាវីដេអូ: ${x.credit}` : ''}`, false, x.credit ? 10000 : 4000);
}

function alRenderOnline(box) {
  const pane = box.querySelector('#alPane');
  pane.innerHTML = `<div class="hint">ស្វែងរកជា <b>ខ្មែរ</b> ឬ English (ឧ. <i>ភ្លេងសប្បាយ</i>, <i>ទះដៃ</i>, <i>ភ្លៀង</i>, <i>happy ukulele</i>, <i>whoosh</i>) · យកតែឯកសារដែលប្រើបានឥតគិតថ្លៃក្នុងវីដេអូ</div>
    <div class="row al-filter">
      <select id="alOK"><option value="music">🎵 ភ្លេង</option><option value="sfx" ${AL.onKind === 'sfx' ? 'selected' : ''}>🔊 Sound Effect</option></select>
      <input id="alOQ" type="text" placeholder="ខ្មែរ ឬ English: ភ្លេងសប្បាយ, ទះដៃ, ភ្លៀង, piano..." value="${esc(AL.oq || '')}" style="flex:1">
      <select id="alOM"><option value="">អារម្មណ៍ (ស្រេចចិត្ត)</option>${Object.entries(AL.moods).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select>
      <button id="alOGo" class="primary">🔍 ស្វែងរក</button></div>
    <div class="al-list" id="alOList">${AL.online.length ? '' : '<div class="hint" style="padding:16px">វាយពាក្យ ហើយចុចស្វែងរក</div>'}</div>
    <div class="row"><button id="alODl" class="primary" disabled>⬇ ទាញយកទៅបណ្ណាល័យ (<span id="alON">0</span>)</button></div>`;
  const q = s => pane.querySelector(s);
  const sel = new Set();
  const draw = () => {
    q('#alOList').innerHTML = AL.online.map((x, i) => `<div class="al-row">
        <button data-alplay="o${i}">▶</button>
        <div class="al-main"><div class="al-title">${esc(x.title)}</div>
          <div class="hint">${esc(x.artist || '')} · ${fmtDur(x.duration)} · ${(x.size / 1e6).toFixed(1)}MB ${alLicense({ ...x, credit: /^cc by/i.test(x.license) ? 'x' : '' })}</div></div>
        ${x.have ? '<span class="hint">✓ មានរួច</span>' : `<label class="check"><input type="checkbox" data-pick="${i}"> ជ្រើស</label>`}</div>`).join('');
    q('#alOList').querySelectorAll('[data-alplay]').forEach(b => b.onclick = () => alPlay(b, AL.online[+b.dataset.alplay.slice(1)].url, b.dataset.alplay));
    q('#alOList').querySelectorAll('[data-pick]').forEach(c => c.onchange = () => {
      c.checked ? sel.add(+c.dataset.pick) : sel.delete(+c.dataset.pick);
      q('#alON').textContent = sel.size;
      q('#alODl').disabled = !sel.size;
    });
  };
  q('#alOGo').onclick = async () => {
    AL.oq = q('#alOQ').value.trim();
    AL.onKind = q('#alOK').value;
    q('#alOGo').disabled = true;
    q('#alOList').innerHTML = '<div class="hint" style="padding:16px">⏳ កំពុងស្វែងរក...</div>';
    try {
      const r = await api('/api/audiolib/search', { method: 'POST', body: { q: AL.oq, kind: AL.onKind } });
      AL.online = r.results;
      if (r.query_en) toast(`🔎 ស្វែងរកជា: “${r.query_en}”${r.unknown?.length ? ` · មិនស្គាល់: ${r.unknown.join(', ')}` : ''}`, false, 5000);
    } catch (e) { AL.online = []; toast(e.message, true); }
    q('#alOGo').disabled = false;
    sel.clear();
    if (!AL.online.length) q('#alOList').innerHTML = '<div class="hint" style="padding:16px">រកមិនឃើញ — សាកពាក្យផ្សេង</div>';
    else draw();
  };
  q('#alOQ').onkeydown = e => { if (e.key === 'Enter') q('#alOGo').click(); };
  q('#alODl').onclick = () => {
    const mood = q('#alOM').value;
    alDownload(box, { items: [...sel].map(i => ({ ...AL.online[i], mood })) });
  };
  if (AL.online.length) draw();
}

async function alDownload(box, body) {
  const pb = box.querySelector('#alProgBox'), prog = box.querySelector('#alProg'), bar = box.querySelector('#alBar');
  pb.classList.remove('hidden');
  box.querySelectorAll('#alStarter, #alStarter2, #alODl').forEach(b => { b.disabled = true; });
  let job;
  try { job = (await api('/api/audiolib/download', { method: 'POST', body })).job; } catch (e) { pb.classList.add('hidden'); return toast(e.message, true); }
  const t0 = performance.now();
  const st = await pollJob(job, s => {
    prog.textContent = progressLine(s, (performance.now() - t0) / 1000, `⬇ ${s.stage === 'list' ? 'កំពុងរៀបចំបញ្ជី...' : `${(s.done || 0) + 1}/${s.total || '?'}${s.current ? ` · ${s.current}` : ''}`} (AI ស្ដាប់ និងដាក់ Tag អារម្មណ៍)`);
    bar.style.width = `${Math.round((s.progress || 0) * 100)}%`;
  });
  await alLoad();
  const r = st.result || {};
  toast(st.status === 'done' ? `✅ បានបន្ថែម ${r.added ?? (st.items || []).length} ឯកសារ${r.failed ? ` · បរាជ័យ ${r.failed}` : ''}` : `❌ ${st.error || st.status}`, st.status !== 'done', 6000);
  if (AL.tab === 'online') AL.tab = body.items?.[0]?.kind === 'sfx' ? 'sfx' : 'music';
  alRender(box);
}

async function alUpload(box, files) {
  if (!files.length) return;
  const kind = confirm('ចុច OK = ភ្លេង 🎵 · Cancel = Sound Effect 🔊') ? 'music' : 'sfx';
  const fd = new FormData();
  for (const f of files) fd.append('files', f);
  fd.append('kind', kind);
  const pb = box.querySelector('#alProgBox');
  pb.classList.remove('hidden');
  const prog = box.querySelector('#alProg'), bar = box.querySelector('#alBar');
  const label = '⬆ កំពុងបន្ថែម និងស្ដាប់ដាក់ Tag...';
  prog.textContent = label;
  bar.style.width = '0%';
  try {
    const started = performance.now();
    const r = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/audiolib/upload');
      xhr.upload.onprogress = e => {
        if (!e.lengthComputable || !e.total) return;
        const upload = { progress: e.loaded / e.total };
        prog.textContent = progressLine(upload, (performance.now() - started) / 1000, `${label} · Upload`);
        bar.style.width = `${jobPct(upload)}%`;
      };
      xhr.upload.onload = () => { prog.textContent = label; bar.style.width = '0%'; };
      xhr.responseType = 'json';
      xhr.onload = () => xhr.status >= 200 && xhr.status < 300 && xhr.response
        ? resolve(xhr.response) : reject(new Error(xhr.response?.detail || `HTTP ${xhr.status}`));
      xhr.onerror = () => reject(new Error('Upload failed'));
      xhr.send(fd);
    });
    if (r.errors?.length) toast(r.errors.join(' · '), true, 8000);
    else toast(`✅ បានបន្ថែម ${r.items.length} ឯកសារ`);
  } catch (e) { toast(e.message, true); }
  await alLoad();
  AL.tab = kind;
  alRender(box);
}
