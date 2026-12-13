/* 🖼 Free photo library: real photos from Wikimedia Commons (CC0 / public domain / CC BY), search in Khmer. */
const PH = { tab: 'search', q: '', results: [], local: null, busy: false };
const PH_CHIPS = [
  'ប្រាសាទអង្គរវត្ត', 'បាយ័ន', 'ម្ហូបខ្មែរ', 'ទេសភាពកម្ពុជា', 'ភ្នំពេញ', 'វាលស្រែកម្ពុជា', 'ផ្សារកម្ពុជា', 'វត្តកម្ពុជា',
  'ចូលឆ្នាំខ្មែរ', 'អុំទូក', 'រាំអប្សរា', 'ឆ្នេរកម្ពុជា', 'ទឹកធ្លាក់កម្ពុជា', 'ផ្កាឈូក', 'ថ្ងៃលិច', 'ដើមត្នោត',
  'កុមារ', 'គ្រួសារ', 'និស្សិត', 'ការិយាល័យ', 'កុំព្យូទ័រ', 'សុខភាព', 'ហាត់ប្រាណ', 'កាហ្វេ',
];

function openStockPhotos() {
  const body = modal(`<h3>🖼 បណ្ណាល័យរូបថត (ឥតគិតថ្លៃ)</h3>
    <div class="hint">រូបថតពិតពី Wikimedia Commons — តែ CC0 / Public domain / CC BY (ប្រើក្នុងវីដេអូបាន · Credit បង្ហាញក្នុង Export អូតូ)។ ស្វែងរកជា <b>ខ្មែរ</b> ឬ English។</div>
    <div class="ph-tabs"><button data-phtab="search">🔍 ស្វែងរក</button><button data-phtab="local">📁 បានទាញយក</button></div>
    <div id="phPane"></div>
    <div class="modal-actions"><span id="phState" class="hint" style="margin-right:auto"></span><button id="phClose">បិទ</button></div>`);
  $('.modal-card').classList.add('tr-wide');
  const q = s => body.querySelector(s);
  q('#phClose').onclick = closeModal;
  const tabs = () => body.querySelectorAll('[data-phtab]').forEach(b => {
    b.classList.toggle('on', b.dataset.phtab === PH.tab);
    b.onclick = () => { PH.tab = b.dataset.phtab; tabs(); draw(); };
  });
  const card = (x, i, local) => `<div class="ph-card${x.have ? ' have' : ''}">
      <img loading="lazy" src="${esc(local ? `/api/stock/file/${encodeURIComponent(x.file)}` : x.thumb)}" alt="">
      <div class="ph-info"><div class="ph-title" title="${esc(x.title || '')}">${esc(x.title || '')}</div>
        <div class="hint">${esc(x.license || '')}${x.width ? ` · ${x.width}×${x.height}` : ''}${x.have ? ' · ✓ មានរួច' : ''}</div></div>
      <div class="ph-btns"><button data-phadd="${i}" title="ដាក់ចូល Media របស់គម្រោង">＋ Media</button>
        <button data-phtl="${i}" class="primary" title="ដាក់លើ Timeline ត្រង់ Playhead">＋ Timeline</button></div>
      ${x.page ? `<a class="ph-src" href="${esc(x.page)}" target="_blank" rel="noopener" title="ប្រភព / អាជ្ញាប័ណ្ណ">ⓘ</a>` : ''}
    </div>`;
  const add = async (x, local, toTimeline, btn) => {
    btn.disabled = true;
    q('#phState').textContent = '⬇ កំពុងទាញយក...';
    let res;
    try {
      await saveNow();
      res = await api(`/api/projects/${S.pid}/stock`, { method: 'POST', body: local ? { file: x.file } : x });
    } catch (e) { btn.disabled = false; q('#phState').textContent = ''; return toast(e.message, true, 6000); }
    const m = res.media;
    commit(() => {
      S.p.media[m.id] = m;
      if (toTimeline) {
        const tr = firstTrack('video');
        const c = newMediaClip(m, tr.id, snapFrame(S.t));
        c.fit = Math.abs(m.width / m.height - S.p.width / S.p.height) < 0.05 ? 'fit' : 'fill';
        c.kf = { scale: [[0, 1], [c.dur, 1.06]] };  // gentle Ken Burns
        addClipAt(c);
      }
    }, { media: true });
    x.have = true;
    btn.disabled = false;
    btn.textContent = '✓';
    q('#phState').textContent = '';
    toast(`✅ ${m.name}${m.credit ? ` · ⚠ Credit: ${m.credit}` : ' · CC0 / Public domain'}`, false, m.credit ? 8000 : 4000);
  };
  const bind = (list, local) => {
    q('#phGrid').querySelectorAll('[data-phadd]').forEach(b => b.onclick = () => add(list[+b.dataset.phadd], local, false, b));
    q('#phGrid').querySelectorAll('[data-phtl]').forEach(b => b.onclick = () => add(list[+b.dataset.phtl], local, true, b));
  };
  const search = async query => {
    PH.q = query.trim();
    if (!PH.q) return;
    q('#phQ').value = PH.q;
    q('#phGrid').innerHTML = '<div class="hint" style="padding:20px">⏳ កំពុងស្វែងរក...</div>';
    q('#phInfo').textContent = '';
    try {
      const r = await api('/api/stock/search', { method: 'POST', body: { q: PH.q } });
      PH.results = r.results;
      q('#phInfo').textContent = r.query_en ? `🔎 ស្វែងរកជា: “${r.query_en}”${r.unknown?.length ? ` · មិនស្គាល់ពាក្យ: ${r.unknown.join(', ')}` : ''}` : '';
    } catch (e) { PH.results = []; toast(e.message, true, 6000); }
    drawResults();
  };
  const drawResults = () => {
    const g = q('#phGrid');
    if (!g) return;
    g.innerHTML = PH.results.length ? PH.results.map((x, i) => card(x, i, false)).join('')
      : `<div class="hint" style="padding:20px">${PH.q ? 'រកមិនឃើញ — សាកពាក្យផ្សេង ឬខ្លីជាងនេះ' : 'វាយពាក្យ ឬចុចប្រភេទខាងលើ'}</div>`;
    bind(PH.results, false);
  };
  const draw = async () => {
    const pane = q('#phPane');
    if (PH.tab === 'search') {
      pane.innerHTML = `<div class="row ph-search"><input id="phQ" type="text" placeholder="ឧ. ប្រាសាទ, ម្ហូបខ្មែរ, កសិករធ្វើស្រែ, glass of water" value="${esc(PH.q)}">
          <button id="phGo" class="primary">🔍 ស្វែងរក</button></div>
        <div class="vchips">${PH_CHIPS.map(c => `<button class="vchip" data-chip="${esc(c)}">${esc(c)}</button>`).join('')}</div>
        <div id="phInfo" class="hint"></div><div id="phGrid" class="ph-grid"></div>`;
      q('#phGo').onclick = () => search(q('#phQ').value);
      q('#phQ').onkeydown = e => { if (e.key === 'Enter') search(q('#phQ').value); };
      pane.querySelectorAll('[data-chip]').forEach(b => b.onclick = () => search(b.dataset.chip));
      drawResults();
      q('#phQ').focus();
    } else {
      pane.innerHTML = '<div id="phGrid" class="ph-grid"><div class="hint" style="padding:20px">⏳</div></div>';
      try { PH.local = (await api('/api/stock')).items; } catch (e) { PH.local = []; toast(e.message, true); }
      q('#phGrid').innerHTML = PH.local.length ? PH.local.map((x, i) => card(x, i, true)).join('')
        : '<div class="hint" style="padding:20px">មិនទាន់មានរូប — ស្វែងរក ហើយដាក់ចូលគម្រោង (រូបដែលបានទាញយកប្រើក្រៅបណ្ដាញបាន)</div>';
      bind(PH.local, true);
    }
  };
  tabs();
  draw();
}
