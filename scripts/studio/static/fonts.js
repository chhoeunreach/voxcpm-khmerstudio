/* 🔤 Fonts: every installed Khmer font in the pickers, a browser with live preview, and free Google Khmer fonts. */
const FN = { q: '', filter: 'km', sample: 'សួស្តីឆ្នាំថ្មី ២០២៦ · Hello', sel: new Set(), loaded: new Set() };

const isKhmerFont = f => !!S.info.fonts?.[f]?.khmer;
const fontLabel = f => `${S.info.fonts?.[f] ? (isKhmerFont(f) ? 'ក · ' : 'Aa · ') : '⚠ '}${f}`;

/* a font installed while the page is open is not known to the browser yet: load it from the Studio */
async function fontLoad(f) {
  if (!f || FN.loaded.has(f) || !S.info.fonts?.[f]) return;
  FN.loaded.add(f);
  if (document.fonts.check(`16px "${f}"`, 'ក') && S.info.fonts[f].fresh !== true) return;
  try {
    const face = new FontFace(f, `url(/api/fonts/file/${encodeURIComponent(f)})`);
    document.fonts.add(await face.load());
  } catch { /* the system copy is used */ }
}

async function fontsRefresh() {
  const r = await api('/api/fonts');
  const before = new Set(Object.keys(S.info.fonts || {}));
  S.info.fonts = r.fonts;
  for (const f of Object.keys(r.fonts)) if (!before.has(f)) { r.fonts[f].fresh = true; FN.loaded.delete(f); fontLoad(f); }
  return r;
}

async function openFonts() {
  const body = modal(`<h3>🔤 Font ខ្មែរ</h3><div id="fnBody" class="hint">⏳</div>`);
  $('.modal-card').classList.add('tr-wide');
  let data;
  try { data = await fontsRefresh(); } catch (e) { body.querySelector('#fnBody').textContent = e.message; return; }
  const all = Object.keys(S.info.fonts);
  const nKm = all.filter(isKhmerFont).length;
  const targets = () => selected().filter(c => c.type === 'text');
  body.querySelector('#fnBody').outerHTML = `
    <div class="hint">Font ទាំងអស់ដែលមានក្នុងកុំព្យូទ័រ: <b>${all.length}</b> (ខ្មែរ Unicode <b>${nKm}</b>) — ប្រើបានក្នុង Caption · Title · Thumbnail · Template · Export។
      Font ខ្មែរចាស់ (Limon / ABC) មិនមែន Unicode ទេ ដូច្នេះមិនបង្ហាញ។</div>
    <div class="row fn-bar">
      <input id="fnSample" type="text" value="${esc(FN.sample)}" title="អក្សរគំរូ" style="flex:2">
      <input id="fnQ" type="text" placeholder="🔍 ឈ្មោះ Font (ឧ. Moul, Battambang, AKbalthom)" value="${esc(FN.q)}" style="flex:1.4">
      <select id="fnFilter"><option value="km">ក ខ្មែរ</option><option value="latin">Aa Latin</option><option value="all">ទាំងអស់</option><option value="google">⬇ Google (ឥតគិតថ្លៃ)</option></select>
      <input id="fnSize" type="range" min="18" max="64" value="30" title="ទំហំ">
    </div>
    <div id="fnInfo" class="hint"></div>
    <div id="fnList" class="fn-list"></div>
    <div class="modal-actions"><span id="fnState" class="hint" style="margin-right:auto"></span>
      <button id="fnInstall" class="primary hidden">⬇ ដំឡើង Font ដែលបានជ្រើស</button><button id="fnClose">បិទ</button></div>`;
  const q = s => body.querySelector(s);
  q('#fnFilter').value = FN.filter;
  q('#fnClose').onclick = closeModal;
  const card = (f, extra = '') => {
    const used = targets().some(c => c.font === f);
    return `<div class="fn-card${used ? ' on' : ''}" data-f="${esc(f)}">
      <div class="fn-sample" style="font-family:'${esc(f).replace(/'/g, '')}'">${esc(FN.sample)}</div>
      <div class="fn-meta"><span>${esc(fontLabel(f))}</span>${extra}</div></div>`;
  };
  const draw = () => {
    const list = q('#fnList');
    list.style.setProperty('--fn-size', `${q('#fnSize').value}px`);
    const needle = FN.q.toLowerCase();
    if (FN.filter === 'google') {
      const g = data.google.filter(x => !needle || x.family.toLowerCase().includes(needle));
      q('#fnInfo').innerHTML = `Font ខ្មែរឥតគិតថ្លៃពី Google Fonts (អាជ្ញាប័ណ្ណ SIL OFL — ប្រើក្នុងវីដេអូ និងពាណិជ្ជកម្មបាន)។ ជ្រើស ហើយចុច “ដំឡើង” → ដំឡើងសម្រាប់អ្នកប្រើនេះ (មិនត្រូវការ Admin)។ មើលគំរូបានតែ Font ដែលបានដំឡើងរួច។`;
      list.innerHTML = g.map(x => x.installed ? card(x.family, `<span class="hint">✓ មានរួច · ${esc(x.style)}</span>`)
        : `<label class="fn-card fn-missing"><div class="fn-sample hint">${esc(x.family)}</div>
            <div class="fn-meta"><span><input type="checkbox" data-gfont="${esc(x.family)}" ${FN.sel.has(x.family) ? 'checked' : ''}> ${esc(x.family)}</span><span class="hint">${esc(x.style)}</span></div></label>`).join('');
      list.querySelectorAll('[data-gfont]').forEach(cb => cb.onchange = () => { cb.checked ? FN.sel.add(cb.dataset.gfont) : FN.sel.delete(cb.dataset.gfont); inst(); });
      inst();
    } else {
      const fs = all.filter(f => (FN.filter === 'all' || (FN.filter === 'km') === isKhmerFont(f)) && (!needle || f.toLowerCase().includes(needle)));
      const n = targets().length;
      q('#fnInfo').textContent = `${fs.length} Font · ${n ? `ចុចលើ Font ដើម្បីប្រើលើ ${n} Clip ដែលបានជ្រើស` : 'ជ្រើស Title / Caption លើ Timeline ជាមុន ដើម្បីប្តូរ Font ដោយចុចលើវា'}`;
      list.innerHTML = fs.map(f => card(f)).join('');
      q('#fnInstall').classList.add('hidden');
    }
    list.querySelectorAll('.fn-card[data-f]').forEach(el => el.onclick = () => use(el.dataset.f));
  };
  const inst = () => {
    const b = q('#fnInstall');
    b.classList.toggle('hidden', FN.filter !== 'google');
    b.disabled = !FN.sel.size;
    b.textContent = `⬇ ដំឡើង ${FN.sel.size || ''} Font`;
  };
  const use = f => {
    const cs = targets();
    if (!cs.length) return toast('ជ្រើស Title ឬ Caption លើ Timeline ជាមុន', true);
    fontLoad(f);
    commit(() => cs.forEach(c => { c.font = f; }));
    toast(`✅ Font “${f}” → ${cs.length} Clip`);
    draw();
  };
  q('#fnInstall').onclick = async () => {
    const fams = [...FN.sel];
    const b = q('#fnInstall');
    b.disabled = true;
    let st;
    const started = performance.now();
    try {
      const job = (await api('/api/fonts/google', { method: 'POST', body: { families: fams } })).job;
      st = await pollJob(job, s => { q('#fnState').textContent = progressLine(s, (performance.now() - started) / 1000, s.message || '⬇ ...'); });
    } catch (e) { b.disabled = false; return toast(e.message, true, 6000); }
    q('#fnState').textContent = '';
    if (st.status !== 'done') { b.disabled = false; return toast(`❌ ${st.error || st.status}`, true, 8000); }
    FN.sel.clear();
    data = await fontsRefresh();
    all.splice(0, all.length, ...Object.keys(S.info.fonts));
    toast(`✅ បានដំឡើង: ${(st.result?.installed || []).join(', ')}`, false, 6000);
    draw();
  };
  q('#fnSample').oninput = e => { FN.sample = e.target.value || 'សួស្តី'; q('#fnList').querySelectorAll('.fn-card[data-f] .fn-sample').forEach(el => { el.textContent = FN.sample; }); };
  q('#fnQ').oninput = e => { FN.q = e.target.value.trim(); draw(); };
  q('#fnFilter').onchange = e => { FN.filter = e.target.value; draw(); };
  q('#fnSize').oninput = () => q('#fnList').style.setProperty('--fn-size', `${q('#fnSize').value}px`);
  draw();
}
