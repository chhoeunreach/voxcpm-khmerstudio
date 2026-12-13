/* ================================================================ Text/Document -> video: Khmer pre-check
 * Before the voice is made: per scene, typing-order (Unicode) fixes, words the dictionary does not know
 * (with suggestions), and what the voice will really read (grammar, 📖 dictionary, foreign words, numbers).
 * In the AI-script tab a fix edits the script; for a document the fix goes to the 📖 pronunciation
 * dictionary (the voice reads it right, the captions keep the document's spelling).
 */
function dvKhmer(body, ai, opts) {
  const q = s => body.querySelector(s);
  const box = q('#dvKhReport');
  const kc = { key: null, ackKey: null, data: null, scenes: null, busy: false };
  const isAi = () => ai.mode === 'ai';
  const blocks = () => q('#dvScript').value.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);
  const setBlocks = b => { q('#dvScript').value = b.join('\n\n'); q('#dvScript').dispatchEvent(new Event('input')); };

  const key = () => {
    if (isAi()) return `ai|${q('#dvScript').value}`;
    const f = q('#dvFile').files[0];
    return f ? `doc|${f.name}|${f.size}|${f.lastModified}|${q('#dvSource').value}|${q('#dvTitles').checked}` : 'none';
  };

  async function scenes() {
    if (isAi()) return blocks().map((t, i) => ({ label: `Scene ${i + 1}`, title: t.split('\n')[0].slice(0, 40), text: t }));
    const f = q('#dvFile').files[0];
    if (!f) throw new Error('សូមជ្រើសឯកសារជាមុនសិន');
    const fd = new FormData();
    fd.append('file', f, f.name);
    fd.append('options', JSON.stringify({ source: q('#dvSource').value, read_titles: q('#dvTitles').checked }));
    return (await api('/api/docvideo/scan', { method: 'POST', body: fd })).scenes;
  }

  async function run() {
    if (kc.busy) return null;
    kc.busy = true;
    box.classList.remove('hidden');
    box.innerHTML = '<div class="kc-head">🔍 កំពុងពិនិត្យភាសាខ្មែរ…</div>';
    try {
      const k = key();
      const sc = await scenes();
      if (!sc.length) { box.innerHTML = '<div class="kc-head">គ្មានអត្ថបទសម្រាប់ពិនិត្យ</div>'; return null; }
      const r = await api('/api/khcheck', { method: 'POST', body: { scenes: sc.map(s => s.text), speak_numbers: q('#dvNums').checked } });
      Object.assign(kc, { key: k, data: r, scenes: sc });
      draw();
      return r;
    } catch (e) {
      box.innerHTML = `<div class="kc-head">❌ ${esc(e.message)}</div>`;
      return null;
    } finally { kc.busy = false; }
  }

  function draw() {
    const { data: r, scenes: sc } = kc;
    const words = r.scenes.reduce((a, s) => a + s.words, 0), known = r.scenes.reduce((a, s) => a + s.known, 0);
    const ok = !r.issues;
    box.innerHTML = `<div class="kc-head ${ok ? 'ok' : 'warn'}">
        <b>${ok ? '✅ ភាសាខ្មែរល្អ' : `⚠ ពាក្យសង្ស័យ ${r.issues}`}</b>
        <span>📚 ស្គាល់ ${known}/${words} ពាក្យ</span>
        ${r.unicode ? `<span title="លំដាប់អក្សរខុស (វាយពី Keyboard/Word ផ្សេងៗ) — កែអូតូពេលបង្កើត">🔤 កែលំដាប់អក្សរ ${r.unicode}</span>` : ''}
        ${r.changes ? `<span title="វចនានុក្រមសំឡេង · ពាក្យបរទេស · អក្ខរាវិរុទ្ធ">🗣 ប្ដូរការអាន ${r.changes}</span>` : ''}
        <button class="kc-x" title="បិទ">✕</button></div>
      ${r.scenes.map((s, i) => {
        const bad = s.issues.length;
        return `<details class="kc-sc ${bad ? 'bad' : ''}" ${bad ? 'open' : ''}><summary>
          <b>${esc(sc[i].label)}</b> ${sc[i].title ? `· ${esc(sc[i].title)}` : ''}
          <span class="kc-st">${bad ? `⚠ ${bad}` : '✓'}${s.unicode ? ' · 🔤' : ''}${s.changes.length ? ` · 🗣 ${s.changes.length}` : ''}</span></summary>
          ${s.fixed ? `<div class="kc-row">🔤 លំដាប់អក្សរខុស ${s.unicode} កន្លែង — កែអូតូពេលបង្កើត${isAi() ? ` <button data-kfix="${i}">ប្រើក្នុង Script</button>` : ''}</div>` : ''}
          ${s.issues.map(it => `<div class="kc-row kc-issue">❓ <b class="kc-w">${esc(it.word)}</b> →
            ${it.suggestions.slice(0, 4).map(g => `<button data-ksug="${i}" data-w="${esc(it.word)}" data-s="${esc(g)}" title="${isAi() ? 'ប្ដូរក្នុង Script' : 'ឱ្យ AI អានបែបនេះ (📖)'}">${esc(g)}</button>`).join('') || '<span class="hint">(គ្មានយោបល់)</span>'}
            <button class="kc-ok" data-kok="${esc(it.word)}" title="ពាក្យនេះត្រឹមត្រូវ (ឈ្មោះ · ពាក្យថ្មី) — លែងសម្គាល់ទៀត">✓ ត្រឹមត្រូវ</button></div>`).join('')}
          ${s.changes.length ? `<div class="kc-chg">${s.changes.map(c => `<span class="kc-${c.kind === 'grammar' ? 'g' : 'l'}">${esc(c.from)} → ${esc(c.to)}</span>`).join('')}</div>` : ''}
          <div class="kc-spoken"><span>🗣 AI នឹងអាន:</span> ${esc(s.spoken.slice(0, 400))}${s.spoken.length > 400 ? '…' : ''}
            <button data-ksay="${i}" title="ស្ដាប់ ២០០ តួអក្សរដំបូង">🔊</button></div>
        </details>`;
      }).join('')}`;
    box.querySelector('.kc-x').onclick = () => box.classList.add('hidden');
    box.querySelectorAll('[data-kfix]').forEach(b => b.onclick = () => {
      const i = +b.dataset.kfix, bl = blocks();
      bl[i] = r.scenes[i].fixed;
      setBlocks(bl);
      run();
    });
    box.querySelectorAll('[data-ksug]').forEach(b => b.onclick = async () => {
      const i = +b.dataset.ksug, w = b.dataset.w, g = b.dataset.s;
      if (isAi()) {
        const bl = blocks();
        let t = r.scenes[i].fixed || bl[i];
        if (!t.includes(w)) return toast('រកពាក្យនេះក្នុង Script មិនឃើញ', true);
        bl[i] = t.replace(w, g);
        setBlocks(bl);
        toast(`✏ ${w} → ${g}`);
      } else {
        await addSpoken(w, g);
      }
      run();
    });
    box.querySelectorAll('[data-kok]').forEach(b => b.onclick = async () => {
      await api('/api/khdict/words', { method: 'POST', body: { words: [b.dataset.kok] } });
      toast(`✓ “${b.dataset.kok}” ជាពាក្យត្រឹមត្រូវ (ចងចាំសម្រាប់លើកក្រោយ)`);
      run();
    });
    box.querySelectorAll('[data-ksay]').forEach(b => b.onclick = async () => {
      const i = +b.dataset.ksay;
      b.disabled = true; b.textContent = '⏳';
      try {
        const res = await fetch('/api/lexicon/say', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: (r.scenes[i].fixed || sc[i].text).slice(0, 200), ...opts.voice() }) });
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
        const a = new Audio(URL.createObjectURL(await res.blob()));
        a.play();
      } catch (e) { toast(e.message, true, 6000); } finally { b.disabled = false; b.textContent = '🔊'; }
    });
  }

  // a document cannot be edited here: the voice is told how to read the word instead
  async function addSpoken(written, spoken) {
    const d = await api('/api/lexicon');
    const e = d.entries.find(x => x.written === written);
    if (e) Object.assign(e, { spoken, on: true });
    else d.entries.push({ written, spoken, note: 'Text → វីដេអូ · ពិនិត្យខ្មែរ', on: true });
    await api('/api/lexicon', { method: 'PUT', body: d });
    toast(`📖 AI នឹងអាន “${written}” ថា “${spoken}” (Caption នៅតែតាមឯកសារ)`, false, 5000);
  }

  return {
    run,
    /** Before 🎬: check once; words in doubt stop the first click, a second click goes on. */
    async gate() {
      if (!q('#dvKhAuto').checked) return true;
      const k = key();
      if (kc.ackKey === k) return true;
      const r = kc.key === k && kc.data ? kc.data : await run();
      kc.ackKey = k;
      if (r && r.issues) {
        box.scrollIntoView({ behavior: 'smooth', block: 'start' });
        toast(`⚠ ពាក្យសង្ស័យ ${r.issues} — កែខាងក្រោម ឬចុច 🎬 ម្តងទៀតដើម្បីបន្តដដែល`, true, 7000);
        return false;
      }
      return true;
    },
  };
}
