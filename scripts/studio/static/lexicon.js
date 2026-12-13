/* 📖 Pronunciation dictionary: written Khmer → what the AI voice reads (captions keep the written text). */

/* 🔤 consonant series of a syllable: first series (សំឡេងអ · អឃោសៈ) or second series (សំឡេងអូ · ឃោសៈ).
   Toggling rewrites the syllable with the paired consonant or the shifter ៉ / ៊ (ន ↔ ណ, ម ↔ ម៉, ព ↔ ប៉, ស ↔ ស៊). */
const KS1 = 'កខចឆដឋណតថបផសហឡអ', KS2 = 'គឃងជឈញឌឍទធនពភមយរលវ';
const KTO1 = { 'គ': 'ក', 'ឃ': 'ខ', 'ជ': 'ច', 'ឈ': 'ឆ', 'ទ': 'ត', 'ធ': 'ថ', 'ព': 'ប៉', 'ភ': 'ផ', 'ឌ': 'ដ', 'ឍ': 'ឋ', 'ន': 'ណ', 'ល': 'ឡ' };
const KTO2 = { 'ក': 'គ', 'ខ': 'ឃ', 'ច': 'ជ', 'ឆ': 'ឈ', 'ត': 'ទ', 'ថ': 'ធ', 'ផ': 'ភ', 'ដ': 'ឌ', 'ឋ': 'ឍ', 'ណ': 'ន', 'ឡ': 'ល' };
const KSYL = /[ក-ឳ](?:្[ក-ឳ])*[៉៊]?[឴-៑៓៝]*(?:[ក-អ](?![ា-ៅ៉៊្ិ-ួ])[់៌៍]?)?/g;
function khSeries(syl) {
  const b = syl[0];
  if (syl.includes('៉')) return 1;
  if (syl.includes('៊')) return 2;
  return KS1.includes(b) ? 1 : KS2.includes(b) ? 2 : 0;
}
function khToggleSeries(syl) {
  const m = syl.match(/^([ក-ឳ])((?:្[ក-ឳ])*)([៉៊]?)([\s\S]*)$/);
  if (!m) return syl;
  let [, b, subs, sh, rest] = m;
  if (khSeries(syl) === 2) {          // → first series (សំឡេងអ)
    if (sh === '៊') return b + subs + rest;
    if (b === 'ព' && subs) return 'ប' + subs + rest;  // ប in a cluster is already p (ប្រ)
    if (KTO1[b]) { const t = KTO1[b]; return t[0] + subs + (t[1] || '') + rest; }
    return b + subs + '៉' + rest;     // ង ញ ម យ រ វ → ង៉ ញ៉ ម៉ យ៉ រ៉ វ៉
  }
  if (sh === '៉') return (b === 'ប' ? 'ព' : b) + subs + rest; // ប៉ → ព
  if (KTO2[b]) return KTO2[b] + subs + rest;
  return b + subs + '៊' + rest;       // ស ហ អ ប → ស៊ ហ៊ អ៊ ប៊
}
const LX = { data: null, q: '', dirty: false, audio: null };

async function openLexicon(prefill = '') {
  try { LX.data = await api('/api/lexicon'); } catch (e) { return toast(e.message, true); }
  LX.dirty = false;
  LX.q = '';
  const body = modal(`<h3>📖 វចនានុក្រមសំឡេង (របៀបអាន)</h3>
    <div class="hint">ពាក្យខ្លះសរសេរមួយបែប តែអានមួយបែប (ពិសេសពាក្យបាលី/សំស្រ្កឹត)។ សរសេរ <b>របៀបអាន</b> ដែលត្រឹមត្រូវ → សំឡេង AI នឹងអានតាមនោះ។
      Caption/Subtitle នៅតែបង្ហាញអក្សរដើម។ ពាក្យអន្តរជាតិ (Facebook, WiFi, AI ...) និងកំហុសអក្ខរាវិរុទ្ធទូទៅ ត្រូវបានកែជាសំឡេងខ្មែរដោយស្វ័យប្រវត្តិ។ ប្រើបានគ្រប់កន្លែង (🎙 សំឡេង AI · ឯកសារ/Text → វីដេអូ · បកប្រែ/Dub)</div>
    <div class="lx-test">
      <label>សាកល្បង — វាយ ឬបិទភ្ជាប់អត្ថបទ</label>
      <textarea id="lxText" rows="2" placeholder="ឧ. អត្តាហិ អត្តនោនាថោ"></textarea>
      <div class="lx-said"><span class="hint">AI នឹងអាន:</span> <span id="lxSpoken">—</span></div>
      <div id="lxUnits" class="lx-units"></div>
      <div class="lx-row"><button id="lxSay">🔊 សាកស្តាប់</button><span id="lxSayState" class="hint"></span></div>
      <div id="lxCheck" class="lx-check"></div>
      <div id="lxPhon" class="lx-phon"></div>
    </div>
    <h4>＋ បន្ថែមពាក្យ</h4>
    <div class="lx-add">
      <input id="lxW" type="text" placeholder="សរសេរ (ឧ. អត្តនោ)">
      <span>→</span>
      <input id="lxS" type="text" placeholder="អានថា (ឧ. អត្តណោ)">
      <input id="lxN" type="text" placeholder="កំណត់ចំណាំ (ស្រេចចិត្ត)">
      <button id="lxAdd" class="primary">＋</button>
    </div>
    <div id="lxSyl" class="lx-syl"></div>
    <div class="lx-head"><input id="lxQ" type="text" placeholder="🔍 ស្វែងរក..."><span id="lxCount" class="hint"></span></div>
    <div id="lxList" class="lx-list"></div>
    <details><summary>📋 បញ្ចូលច្រើនក្នុងពេលតែមួយ</summary>
      <div class="hint">មួយបន្ទាត់មួយពាក្យ: <code>សរសេរ = អានថា</code> (ឬ <code>សរសេរ → អានថា</code> · <code># កំណត់ចំណាំ</code> នៅខាងចុង)</div>
      <textarea id="lxBulk" rows="5" placeholder="អត្តនោ = អត្តណោ&#10;នាថោ = នៀថោ # បាលី"></textarea>
      <button id="lxBulkGo">⬇ បញ្ចូល</button>
    </details>
    <details><summary>⚙ ច្បាប់វេយ្យាករណ៍ (កម្រិតខ្ពស់ · Regex)</summary>
      <div class="hint">ច្បាប់អនុវត្តលើគ្រប់ពាក្យ ក្រោយវចនានុក្រម។ ឧ. <code>នោ(?=\s|$)</code> → <code>ណោ</code> (នោ នៅចុងពាក្យ អានជា ណោ)។ សូមសាកល្បងនៅប្រអប់ខាងលើ — ច្បាប់ខុសអាចប្តូរពាក្យច្រើនពេក។</div>
      <div id="lxRules"></div>
      <button id="lxRuleAdd">＋ ច្បាប់ថ្មី</button>
    </details>
    <div class="modal-actions"><a id="lxExport" class="btn-link" download="pronunciation.json">⬇ Export</a><button id="lxClose">បិទ</button><button id="lxSave" class="primary">💾 រក្សាទុក</button></div>`);
  const q = s => body.querySelector(s);
  const mark = () => { LX.dirty = true; q('#lxSave').textContent = '💾 រក្សាទុក *'; };

  const renderList = () => {
    const ents = LX.data.entries;
    const f = LX.q.trim();
    const shown = ents.map((e, i) => [e, i]).filter(([e]) => !f || e.written.includes(f) || e.spoken.includes(f) || (e.note || '').includes(f));
    q('#lxCount').textContent = `${ents.length} ពាក្យ${f ? ` · បង្ហាញ ${shown.length}` : ''}`;
    const list = q('#lxList');
    list.innerHTML = shown.length ? '' : '<div class="hint">គ្មានពាក្យ</div>';
    for (const [e, i] of shown.sort((a, b) => a[0].written.localeCompare(b[0].written, 'km'))) {
      const row = h('div', { class: `lx-item${e.on === false ? ' off' : ''}` });
      const on = h('input', { type: 'checkbox', title: 'ប្រើ / មិនប្រើ' }); on.checked = e.on !== false;
      on.onchange = () => { e.on = on.checked; row.classList.toggle('off', !on.checked); mark(); refreshTest(); };
      const w = h('input', { type: 'text', value: e.written, class: 'lx-w' });
      const s = h('input', { type: 'text', value: e.spoken, class: 'lx-s' });
      const n = h('input', { type: 'text', value: e.note || '', class: 'lx-n', placeholder: 'កំណត់ចំណាំ' });
      w.onchange = () => { e.written = w.value.trim(); mark(); refreshTest(); };
      s.onchange = () => { e.spoken = s.value.trim(); mark(); refreshTest(); };
      n.onchange = () => { e.note = n.value.trim(); mark(); };
      const play = h('button', { title: 'ស្តាប់ របៀបអាន', onclick: () => say(e.written, play) }, '🔊');
      const del = h('button', { title: 'លុប', onclick: () => { LX.data.entries.splice(i, 1); mark(); renderList(); refreshTest(); } }, '🗑');
      row.append(on, w, h('span', {}, '→'), s, n, play, del);
      list.append(row);
    }
  };

  const renderRules = () => {
    const box = q('#lxRules');
    box.innerHTML = '';
    LX.data.rules.forEach((r, i) => {
      const on = h('input', { type: 'checkbox' }); on.checked = r.on !== false;
      const pat = h('input', { type: 'text', value: r.pattern, placeholder: 'Regex', class: 'lx-w' });
      const rep = h('input', { type: 'text', value: r.replace, placeholder: 'ជំនួសដោយ', class: 'lx-s' });
      const n = h('input', { type: 'text', value: r.note || '', placeholder: 'កំណត់ចំណាំ', class: 'lx-n' });
      on.onchange = () => { r.on = on.checked; mark(); refreshTest(); };
      pat.onchange = () => { r.pattern = pat.value; mark(); refreshTest(); };
      rep.onchange = () => { r.replace = rep.value; mark(); refreshTest(); };
      n.onchange = () => { r.note = n.value; mark(); };
      const del = h('button', { onclick: () => { LX.data.rules.splice(i, 1); mark(); renderRules(); refreshTest(); } }, '🗑');
      box.append(h('div', { class: 'lx-item' }, on, pat, h('span', {}, '→'), rep, n, del));
    });
  };

  // the preview applies the dictionary being edited (not yet saved) in the browser, like the server does
  const applyLocal = text => {
    text = text.replace(/[​‌‍﻿]/g, '');
    const ents = LX.data.entries.filter(e => e.on !== false && e.written && e.spoken);
    const map = new Map(ents.map(e => [e.written, e.spoken]));
    const hits = new Set();
    if (map.size) {
      const rx = new RegExp([...map.keys()].sort((a, b) => b.length - a.length).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), 'g');
      text = text.replace(rx, m => { hits.add(m); return `\u0001${map.get(m)}\u0002`; });
    }
    for (const r of LX.data.rules) {
      if (r.on === false || !r.pattern) continue;
      try { text = text.replace(new RegExp(r.pattern, 'gu'), r.replace.replace(/\\(\d)/g, '$$$1')); } catch { /* shown on save */ }
    }
    return { text, hits };
  };
  // 🎼 how the voice breathes: one line per piece read in one go, with the pause after it (saved dictionary)
  let unTimer = 0;
  const refreshUnits = () => {
    clearTimeout(unTimer);
    unTimer = setTimeout(async () => {
      const box = q('#lxUnits'), t = q('#lxText').value;
      if (!box) return;
      if (!t.trim() || $('#ttsProsody')?.checked === false) { box.innerHTML = ''; return; }
      let r;
      try { r = await api('/api/lexicon/preview', { method: 'POST', body: { text: t, prosody: true, speak_numbers: $('#ttsNums')?.checked, pause_ms: +($('#ttsPause')?.value || 250) } }); } catch { return; }
      const lab = { phrase: 'ឃ្លា', sentence: 'ប្រយោគ', para: 'កថាខណ្ឌ', end: '' };
      box.innerHTML = `<div class="hint">🎼 សំនៀងខ្មែរ — អាន ${r.units.length} ដង (មួយបន្ទាត់ = មួយដង្ហើម):</div>` + r.units.map(u =>
        `<div class="lx-unit"><span>${esc(u.spoken)}</span>${u.brk !== 'end' ? `<b class="lx-pause ${u.brk}">⏸ ${lab[u.brk]} ${(u.pause_ms / 1000).toFixed(2)}s</b>` : ''}</div>`).join('');
    }, 450);
  };
  const refreshTest = () => {
    const t = q('#lxText').value;
    refreshUnits();
    if (!t.trim()) { q('#lxSpoken').textContent = '—'; return; }
    const { text } = applyLocal(t);
    q('#lxSpoken').innerHTML = esc(text).replace(/\u0001/g, '<mark>').replace(/\u0002/g, '</mark>');
  };
  const spokenOf = t => applyLocal(t).text.replace(/[\u0001\u0002]/g, '');

  const say = async (text, btn) => {
    if (!text.trim()) return;
    const state = q('#lxSayState');
    btn.disabled = true;
    state.textContent = '⏳ កំពុងបង្កើតសំឡេង... (លើកដំបូងត្រូវផ្ទុក Model)';
    try {
      const p = { ...ttsParams() };
      delete p.ref_media;
      // speak the edited (unsaved) reading, then let the server add native Khmer sounds for
      // international words + grammar (the dictionary itself is already applied here)
      let spoken = spokenOf(text);
      try { spoken = (await api('/api/native/prepare', { method: 'POST', body: { text: spoken } })).spoken; } catch { /* keep local */ }
      const res = await fetch('/api/lexicon/say', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...p, text: spoken, lexicon: false }) });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
      const url = URL.createObjectURL(await res.blob());
      LX.audio?.pause();
      LX.audio = new Audio(url);
      LX.audio.play();
      state.textContent = `▶ “${spoken.slice(0, 60)}”`;
    } catch (e) { state.textContent = ''; toast(e.message, true, 6000); }
    btn.disabled = false;
  };

  // 📚 Khmer dictionary (81k words): words it does not know are typos, names, or Pali words worth a reading
  let ckTimer = 0, ckSeq = 0;
  const runCheck = () => {
    clearTimeout(ckTimer);
    ckTimer = setTimeout(async () => {
      const t = q('#lxText').value, box = q('#lxCheck');
      if (!box) return;
      if (!/[ក-៿]/.test(t)) { box.innerHTML = ''; return; }
      const my = ++ckSeq;
      let r;
      try { r = await api('/api/khdict/check', { method: 'POST', body: { text: t } }); } catch { return; }
      if (my !== ckSeq) return;
      const words = r.tokens.filter(x => x.w.trim()).map(x => `<span class="${x.known ? '' : 'lx-unk'}">${esc(x.w)}</span>`).join('<i>·</i>');
      box.innerHTML = `<div class="hint">📚 វចនានុក្រមខ្មែរ: ${r.known}/${r.words} ពាក្យស្គាល់${r.issues.length ? ` · <b class="lx-unk">${r.issues.length} មិនស្គាល់</b> (អក្ខរាវិរុទ្ធខុស? ឈ្មោះ? ពាក្យបាលី?)` : ' ✓'}</div>
        <div class="lx-words">${words}</div>
        ${r.issues.map((x, i) => `<div class="lx-issue"><b class="lx-unk">${esc(x.word)}</b>
          ${x.suggestions.length ? `<span class="hint">→</span> ${x.suggestions.map(s => `<button class="lx-sug" data-i="${i}" data-s="${esc(s)}" title="ជំនួស">${esc(s)}</button>`).join('')}` : '<span class="hint">គ្មានពាក្យស្រដៀង</span>'}
          <span style="flex:1"></span>
          <button data-read="${i}" title="បន្ថែមរបៀបអានសម្រាប់ពាក្យនេះ">＋ របៀបអាន</button>
          <button data-ok="${i}" title="ពាក្យនេះត្រឹមត្រូវ — ចងចាំក្នុងវចនានុក្រម">✓ ត្រឹមត្រូវ</button></div>`).join('')}`;
      box.querySelectorAll('.lx-sug').forEach(b => b.onclick = () => {
        const x = r.issues[+b.dataset.i], ta = q('#lxText');
        if (ta.value.slice(x.start, x.end) !== x.word) return runCheck();
        ta.value = ta.value.slice(0, x.start) + b.dataset.s + ta.value.slice(x.end);
        refreshTest(); runCheck();
      });
      box.querySelectorAll('[data-read]').forEach(b => b.onclick = () => {
        q('#lxW').value = r.issues[+b.dataset.read].word; q('#lxS').value = ''; q('#lxS').focus();
      });
      box.querySelectorAll('[data-ok]').forEach(b => b.onclick = async () => {
        const w = r.issues[+b.dataset.ok].word;
        try { await api('/api/khdict/words', { method: 'POST', body: { words: [w] } }); toast(`✓ “${w}” បានចូលវចនានុក្រម`); } catch (e) { toast(e.message, true); }
        runCheck();
      });
    }, 350);
  };
  // 📚 how the dictionary says each word (Google Khmer lexicon, 69k words): syllables with the right series
  let phTimer = 0, phSeq = 0;
  const runPhon = () => {
    clearTimeout(phTimer);
    phTimer = setTimeout(async () => {
      const t = q('#lxText').value, box = q('#lxPhon');
      if (!box) return;
      if (!/[ក-៿]/.test(t)) { box.innerHTML = ''; return; }
      const my = ++phSeq;
      let r;
      try { r = await api('/api/khphon', { method: 'POST', body: { text: t } }); } catch { return; }
      if (my !== phSeq) return;
      const mine = new Map(LX.data.entries.filter(e => e.on !== false).map(e => [e.written, e.spoken]));
      const ws = r.words.filter(w => w && w.word.length > 1);
      box.innerHTML = ws.length ? `<details ${ws.length <= 8 ? 'open' : ''}><summary>📚 សូរសំឡេងតាមវចនានុក្រម (${ws.length} ពាក្យ) — ព្យាង្គ <b class="lx-s1">អ</b> = សំឡេងអ · <b class="lx-s2">អូ</b> = សំឡេងអូ</summary>
        ${ws.map((w, i) => `<div class="lx-ph"><b>${esc(w.word)}</b> → ${w.syllables.map(s => `<span class="lx-s${khSeries(s) || 0}">${esc(s)}</span>`).join('<i>·</i>')}
          <code>${esc(w.phonemes)}</code><span style="flex:1"></span>
          ${mine.has(w.word) ? `<span class="hint">📖 ${esc(mine.get(w.word))}</span>` : ''}
          <button data-phsay="${i}" title="ស្តាប់តាមវចនានុក្រម">🔊</button>
          <button data-phuse="${i}" title="ប្រើការអាននេះ (អាចកែ អ/អូ មុនបន្ថែម)">＋ ប្រើ</button></div>`).join('')}
        <div class="hint">ប្រភព: Google Khmer lexicon (CC BY 4.0)។ ជាជំនួយ — សូមស្តាប់ 🔊 មុនប្រើ។</div></details>` : '';
      box.querySelectorAll('[data-phsay]').forEach(b => b.onclick = () => say(ws[+b.dataset.phsay].spoken, b));
      box.querySelectorAll('[data-phuse]').forEach(b => b.onclick = () => {
        const w = ws[+b.dataset.phuse];
        q('#lxW').value = w.word; q('#lxS').value = w.spoken; q('#lxN').value = 'វចនានុក្រម';
        drawSyl(); q('#lxS').focus();
      });
    }, 500);
  };
  // syllables of the reading being added: click one to switch it between សំឡេងអ and សំឡេងអូ
  let sugTimer = 0;
  const drawSyl = () => {
    const box = q('#lxSyl'), s = q('#lxS').value.trim();
    const syl = s.match(KSYL) || [];
    box.innerHTML = (syl.length ? `<span class="hint">ព្យាង្គ (ចុចដើម្បីប្តូរ អ ↔ អូ):</span> ` + syl.map((x, i) =>
      `<button class="lx-sb lx-s${khSeries(x)}" data-si="${i}" title="${khSeries(x) === 1 ? 'សំឡេងអ → ប្តូរទៅ សំឡេងអូ' : 'សំឡេងអូ → ប្តូរទៅ សំឡេងអ'}">${esc(x)} <small>${khSeries(x) === 1 ? 'អ' : khSeries(x) === 2 ? 'អូ' : ''}</small></button>`).join('') +
      ` <button data-sylsay title="ស្តាប់">🔊</button>` : '') + '<span id="lxDictSug"></span>';
    box.querySelectorAll('[data-si]').forEach(b => b.onclick = () => {
      const parts = q('#lxS').value.trim().match(KSYL) || [];
      let k = -1;
      q('#lxS').value = q('#lxS').value.replace(KSYL, m => (++k === +b.dataset.si ? khToggleSeries(m) : m));
      drawSyl();
    });
    const sb = box.querySelector('[data-sylsay]');
    if (sb) sb.onclick = () => say(q('#lxS').value, sb);
    clearTimeout(sugTimer);
    const w = q('#lxW').value.trim();
    if (!w) return;
    sugTimer = setTimeout(async () => {
      let r;
      try { r = await api('/api/khphon', { method: 'POST', body: { word: w } }); } catch { return; }
      const el = box.querySelector('#lxDictSug');
      if (!el || !r.word || q('#lxW').value.trim() !== w) return;
      el.innerHTML = ` <span class="hint">📚 វចនានុក្រម:</span> <b>${r.word.syllables.map(esc).join('·')}</b> <button data-sug>ប្រើ</button>`;
      el.querySelector('[data-sug]').onclick = () => { q('#lxS').value = r.word.spoken; drawSyl(); };
    }, 350);
  };
  q('#lxS').oninput = drawSyl;
  q('#lxW').oninput = drawSyl;
  q('#lxText').oninput = () => { refreshTest(); runCheck(); runPhon(); };
  q('#lxSay').onclick = () => say(q('#lxText').value, q('#lxSay'));
  q('#lxQ').oninput = () => { LX.q = q('#lxQ').value; renderList(); };
  const add = (w, s, n = '') => {
    w = w.trim(); s = s.trim();
    if (!w || !s) return false;
    const old = LX.data.entries.find(e => e.written === w);
    if (old) Object.assign(old, { spoken: s, note: n || old.note, on: true });
    else LX.data.entries.push({ written: w, spoken: s, note: n, on: true });
    return true;
  };
  q('#lxAdd').onclick = () => {
    const w = q('#lxW').value, s = q('#lxS').value;
    if (!add(w, s, q('#lxN').value.trim())) return toast('សូមវាយទាំង “សរសេរ” និង “អានថា”', true);
    if (w.trim().length < 3) toast('⚠ ពាក្យខ្លីពេក អាចប្តូរនៅក្នុងពាក្យផ្សេងទៀតដែរ — សូមសាកល្បង', true, 6000);
    q('#lxW').value = q('#lxS').value = q('#lxN').value = '';
    mark(); renderList(); refreshTest(); q('#lxW').focus();
  };
  q('#lxS').onkeydown = ev => { if (ev.key === 'Enter') q('#lxAdd').click(); };
  q('#lxBulkGo').onclick = () => {
    let n = 0;
    for (const line of q('#lxBulk').value.split('\n')) {
      const [main, note = ''] = line.split('#');
      const m = main.split(/\s*(?:=|→|->|\t)\s*/);
      if (m.length >= 2 && add(m[0], m.slice(1).join(' '), note.trim())) n++;
    }
    q('#lxBulk').value = '';
    mark(); renderList(); refreshTest();
    toast(`បានបញ្ចូល ${n} ពាក្យ`);
  };
  q('#lxRuleAdd').onclick = () => { LX.data.rules.push({ pattern: '', replace: '', note: '', on: true }); renderRules(); };
  q('#lxExport').onclick = () => {
    q('#lxExport').href = URL.createObjectURL(new Blob([JSON.stringify(LX.data, null, 1)], { type: 'application/json' }));
  };
  q('#lxSave').onclick = async () => {
    try {
      LX.data = await api('/api/lexicon', { method: 'PUT', body: LX.data });
      LX.dirty = false;
      q('#lxSave').textContent = '💾 រក្សាទុក';
      renderList(); renderRules(); refreshTest();
      toast(`✅ បានរក្សាទុក ${LX.data.entries.length} ពាក្យ — សំឡេងថ្មីនឹងអានតាមនេះ`);
    } catch (e) { toast(e.message, true, 8000); }
  };
  q('#lxClose').onclick = () => {
    if (LX.dirty && !confirm('មិនទាន់បានរក្សាទុក។ បិទដោយមិនរក្សាទុក?')) return;
    LX.audio?.pause();
    closeModal();
  };
  renderList(); renderRules();
  if (prefill) { q('#lxText').value = prefill; refreshTest(); runCheck(); runPhon(); }
}
