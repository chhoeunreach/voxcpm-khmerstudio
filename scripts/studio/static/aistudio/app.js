'use strict';
/* AI Video Studio hub — real API calls only, no mock data.
   Story → Video · Auto Editor · Chinese → Khmer dubbing, on the existing
   FastAPI/JSON-file backend under /api/video-studio. */

const API = '/api/video-studio';
const main = document.getElementById('main');
const S = {
  projects: [], project: null, voices: [], presets: {}, providers: null,
  section: 'dashboard', sid: null, job: null,
};

/* ------------------------------------------------------------------ utils */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

function toast(msg, error = false, ms = 4200) {
  const el = document.createElement('div');
  el.className = 'toast' + (error ? ' error' : '');
  el.textContent = msg;
  document.getElementById('toasts').appendChild(el);
  setTimeout(() => el.remove(), ms);
}

async function api(path, { method = 'GET', body, form } = {}) {
  const opt = { method, headers: {} };
  if (form) opt.body = form;
  else if (body !== undefined) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(API + path, opt);
  const data = await res.json().catch(() => ({ detail: res.statusText }));
  if (!res.ok) throw new Error(data.detail || res.detail || res.statusText || 'Request failed');
  return data;
}

async function rawApi(path) {
  const res = await fetch(path);
  const data = await res.json().catch(() => ({ detail: res.statusText }));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

const fmtDate = (ts) => ts ? new Date(ts * 1000).toLocaleString() : '—';
const fmtDur = (s) => {
  s = Math.max(0, Number(s) || 0);
  const m = Math.floor(s / 60);
  const x = Math.floor(s % 60);
  return m ? `${m}:${String(x).padStart(2, '0')}` : `${x}s`;
};
const bytes = (n) => {
  n = Number(n) || 0;
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
};
const statusBadge = (st) => {
  const k = String(st || 'draft');
  const cls = /error|failed/.test(k) ? 'error' : /done|completed/.test(k) ? 'done'
    : /running|processing|rendering|analyzing|generating/.test(k) ? 'running'
    : /cancel/.test(k) ? 'warn' : '';
  return `<span class="badge ${cls}">${esc(k)}</span>`;
};
const typeBadge = (t) => `<span class="badge ${esc(t)}">${esc(t)}</span>`;

function fileUrl(pid, file) {
  if (!file) return '';
  return `/files/${encodeURIComponent(pid)}/` + String(file).split('/').map(encodeURIComponent).join('/');
}

function projectGrid(list, sec) {
  if (!list || !list.length) return `<div class="empty"><span class="big">🗂</span>No projects yet.</div>`;
  return `<div class="plist">${list.map((p) => `
    <div class="pcard" data-open="${esc(p.id)}" data-sec="${esc(sec || '')}">
      <div class="t">${esc(p.title || 'Untitled')}</div>
      <div class="m">${typeBadge(p.type)} ${statusBadge(p.status)}</div>
      <div class="m" style="margin-top:6px">${esc((p.description || '').slice(0, 90) || '—')}</div>
      <div class="m" style="margin-top:4px">Updated ${esc(fmtDate(p.updated))}</div>
    </div>`).join('')}</div>`;
}

function stagesHtml(p) {
  const stages = p.stages || [];
  if (!stages.length) return '';
  return `<div class="steps">${stages.map((s) =>
    `<span class="step ${esc(s.status || 'pending')}" title="${esc(s.note || '')}">${esc(s.label || s.id)}</span>`).join('')}</div>`;
}

function voiceOptions(selected) {
  return `<option value="">— select voice —</option>` + S.voices.map((v) => {
    const label = [v.name || v.id, v.gender, v.age].filter(Boolean).join(' · ');
    return `<option value="${esc(v.id)}" ${v.id === selected ? 'selected' : ''}>${esc(label)}</option>`;
  }).join('');
}

function head(title, sub, actions = '') {
  return `<div class="page-head"><div><h1>${title}</h1><p>${sub || ''}</p></div><div class="spacer"></div><div class="row">${actions}</div></div>`;
}

function flowPicker(type, title, sub, help) {
  const list = S.projects.filter((p) => p.type === type);
  main.innerHTML = `
    ${head(title, sub)}
    <div class="two">
      <div class="card">
        <h3>Create a ${esc(type)} project</h3>
        <form data-create="${esc(type)}">
          <label>Project title</label>
          <input type="text" name="title" placeholder="e.g. Khmer folk tale — 60s" required>
          <div class="grid2">
            <div><label>Aspect</label><select name="aspect">
              <option value="16:9">16:9 (1920×1080)</option><option value="9:16">9:16 (1080×1920)</option>
              <option value="1:1">1:1 (1080×1080)</option><option value="4:5">4:5 (1080×1350)</option>
            </select></div>
            <div><label>Target language</label><select name="target_lang">
              <option value="km">Khmer</option><option value="en">English</option>
            </select></div>
          </div>
          <div class="grid2">
            <div><label>Narration / target duration (seconds)</label><input type="number" name="duration" value="60" min="15" max="3600"></div>
            <div><label>Visual style</label><select name="style">
              <option value="cinematic">Cinematic</option><option value="2d_cartoon">2D cartoon</option>
              <option value="watercolor">Watercolor</option><option value="documentary">Documentary</option>
              <option value="3d_render">3D render</option>
            </select></div>
          </div>
          <label>Description (optional)</label>
          <textarea name="description" rows="2" placeholder="Short brief for this project"></textarea>
          <div class="row" style="margin-top:12px"><button class="primary">Create project</button>
          <span class="hint">${esc(help || 'Files and progress are stored locally under studio_data/.')}</span></div>
        </form>
      </div>
      <div class="card">
        <h3>Open an existing ${esc(type)} project</h3>
        ${projectGrid(list, type)}
      </div>
    </div>`;
  wireCreate();
}

/* ------------------------------------------------------------------ data */
async function loadProjects() {
  const d = await api('/projects');
  S.projects = d.projects || [];
  renderProjectSelect();
}

async function loadVoices() {
  if (S.voices.length) return S.voices;
  try {
    const d = await api('/voices');
    S.voices = d.voices || [];
    S.presets = d.presets || {};
  } catch { S.voices = []; }
  return S.voices;
}

async function loadProviders() {
  try {
    S.providers = await api('/providers');
    const rows = S.providers.providers || [];
    const ready = rows.filter((p) => p.status === 'available').length;
    const chip = document.getElementById('providerChip');
    chip.textContent = `${ready}/${rows.length} providers ready`;
    chip.className = 'pill ' + (ready ? 'ok' : 'warn');
    chip.title = `${ready} available, ${rows.length - ready} unavailable / needs key / disabled`;
  } catch {
    const chip = document.getElementById('providerChip');
    chip.textContent = 'providers offline'; chip.className = 'pill warn';
  }
}

function renderProjectSelect() {
  const sel = document.getElementById('projectSelect');
  if (!sel) return;
  const cur = S.sid || '';
  sel.innerHTML = `<option value="">— choose project —</option>` + S.projects.map((p) =>
    `<option value="${esc(p.id)}" ${p.id === cur ? 'selected' : ''}>${esc(p.title || 'Untitled')} · ${esc(p.type)}</option>`).join('');
  sel.value = cur;
}

async function selectProject(sid, rerender = true) {
  S.sid = sid || null;
  if (sid) localStorage.setItem('aistudio.last', sid); else localStorage.removeItem('aistudio.last');
  S.project = sid ? await api('/projects/' + encodeURIComponent(sid)) : null;
  if (S.project && S.project._voices) S.voices = S.project._voices;
  renderProjectSelect();
  updateChrome();
  if (rerender) render();
}

async function refreshProject() {
  if (!S.sid) return;
  try { S.project = await api('/projects/' + encodeURIComponent(S.sid)); }
  catch { S.project = null; S.sid = null; }
  renderProjectSelect();
  updateChrome();
}

function updateChrome() {
  const link = document.getElementById('editorLink');
  const pid = S.project && S.project.editor_pid;
  if (pid) { link.href = `/?project=${encodeURIComponent(pid)}`; link.classList.remove('hidden'); link.removeAttribute('target'); }
  else link.classList.add('hidden');
}

/* ------------------------------------------------------------------ jobs */
function jobIdFrom(res) {
  if (!res) return null;
  if (typeof res === 'string') return res;
  if (typeof res.job === 'string') return res.job;
  if (res.job && typeof res.job.id === 'string') return res.job.id;
  return res.job_id || res.id || null;
}

function showJob(j) {
  const bar = document.getElementById('jobbar');
  const chip = document.getElementById('jobChip');
  if (!j) { bar.classList.remove('on'); chip.classList.add('hidden'); return; }
  bar.classList.add('on');
  const pct = Math.round((Number(j.progress) || 0) * 100);
  document.getElementById('jobText').textContent = `${j.stage || j.kind || 'job'} · ${j.status || 'running'}${j.error ? ' · ' + j.error : ''}`;
  document.getElementById('jobProgress').style.width = pct + '%';
  chip.classList.remove('hidden');
  chip.textContent = `⏳ ${pct}%`;
}

function watchJob(id, done) {
  if (!id) { toast('The server did not return a job id', true); return; }
  S.job = id;
  let misses = 0;
  const tick = async () => {
    let j;
    try { j = await api('/jobs/' + encodeURIComponent(id)); misses = 0; }
    catch (e) {
      if (++misses < 5) { setTimeout(tick, 2000); return; } // one lost request is not a failed job
      showJob(null); toast(e.message, true);
      if (done) { done({ id, status: 'error', error: e.message }); render(); }
      return;
    }
    showJob(j);
    if (['done', 'error', 'cancelled'].includes(j.status)) {
      showJob(null);
      if (j.status === 'done') toast('Job finished');
      else toast(j.error || ('Job ' + j.status), true, 8000);
      await loadProjects();
      await refreshProject();
      if (done) done(j);
      render();
      return;
    }
    setTimeout(tick, 1300);
  };
  tick();
}

/* ------------------------------------------------------------------ creation */
function wireCreate() {
  const form = $('form[data-create]');
  if (!form) return;
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const type = form.dataset.create;
    const body = {
      type, title: fd.get('title') || 'Untitled',
      aspect: fd.get('aspect') || '16:9', target_lang: fd.get('target_lang') || 'km',
      description: fd.get('description') || '',
    };
    const btn = form.querySelector('button'); btn.disabled = true;
    try {
      const p = await api('/projects', { method: 'POST', body });
      if (fd.get('duration')) {
        await api('/projects/' + p.id, { method: 'PATCH', body: { settings: { duration: Number(fd.get('duration')) || 60, style: fd.get('style') || 'cinematic' } } });
      }
      await loadProjects();
      await selectProject(p.id, false);
      toast('Project created');
      location.hash = '#' + type;
      render();
    } catch (err) { toast(err.message, true); btn.disabled = false; }
  });
}

function newProjectDialog() {
  const ov = document.createElement('div');
  ov.className = 'overlay';
  ov.innerHTML = `<div class="dialog"><div class="h"><h3>New project</h3><button data-x>✕</button></div>
    <div class="b"><form data-create="">
      <label>Workflow</label><select name="type">
        <option value="story">📖 Story → Video</option>
        <option value="website">🔗 Website → Video (paste a URL)</option>
        <option value="autoedit">✂️ Auto Editor (upload → captions → cut)</option>
        <option value="dubbing">🌐 Chinese/other → Khmer dubbing</option>
      </select>
      <label>Project title</label><input name="title" type="text" required placeholder="Project name">
      <label>Description</label><textarea name="description" rows="2"></textarea>
      <div class="row" style="margin-top:12px"><button class="primary">Create</button></div>
    </form></div></div>`;
  document.body.appendChild(ov);
  ov.addEventListener('click', (e) => { if (e.target === ov || e.target.closest('[data-x]')) ov.remove(); });
  const form = $('form', ov);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    try {
      const p = await api('/projects', { method: 'POST', body: { type: fd.get('type'), title: fd.get('title'), description: fd.get('description') } });
      ov.remove();
      await loadProjects();
      await selectProject(p.id, false);
      location.hash = '#' + fd.get('type');
      render();
    } catch (err) { toast(err.message, true); }
  });
}

/* ------------------------------------------------------------------ stock dialog */
function stockDialog(index) {
  const p = S.project;
  if (!p) return;
  const ov = document.createElement('div');
  ov.className = 'overlay';
  ov.innerHTML = `<div class="dialog"><div class="h"><h3>Free stock photo — frame ${index + 1}</h3><button data-x>✕</button></div>
    <div class="b">
      <div class="row"><input id="stockQ" type="text" placeholder="Search Wikimedia Commons (e.g. rice field Cambodia)" style="flex:1">
      <button id="stockGo" class="primary">Search</button></div>
      <div class="hint" style="margin-top:6px">Only CC0 / public domain / CC BY photos are returned, with credit stored for the export.</div>
      <div id="stockOut" class="stock-results"></div>
    </div></div>`;
  document.body.appendChild(ov);
  const out = $('#stockOut', ov);
  const close = () => ov.remove();
  ov.addEventListener('click', (e) => { if (e.target === ov || e.target.closest('[data-x]')) close(); });
  const search = async () => {
    const q = $('#stockQ', ov).value.trim();
    if (!q) return;
    out.innerHTML = '<span class="hint">Searching…</span>';
    try {
      const d = await api('/storyboard/search?q=' + encodeURIComponent(q));
      const items = d.results || [];
      out.innerHTML = items.length ? items.map((it, i) => `
        <div class="sr" data-i="${i}"><img loading="lazy" src="${esc(it.url)}" alt="">
        <div>${esc(it.title || '')}<br>${esc(it.license || '')}${it.width ? ` · ${it.width}×${it.height}` : ''}</div></div>`).join('')
        : '<span class="hint">No licence-safe photos found. Try different words.</span>';
      out.querySelectorAll('.sr').forEach((el) => el.addEventListener('click', async () => {
        el.style.opacity = .5;
        try {
          await api(`/projects/${p.id}/storyboard/${index}/stock`, { method: 'POST', body: items[Number(el.dataset.i)] });
          close(); await refreshProject(); toast('Photo added to storyboard'); render();
        } catch (e) { toast(e.message, true); el.style.opacity = 1; }
      }));
    } catch (e) { out.innerHTML = `<div class="alert error">${esc(e.message)}</div>`; }
  };
  $('#stockGo', ov).addEventListener('click', search);
  $('#stockQ', ov).addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); search(); } });
}

/* ================================================================== sections */
async function secDashboard() {
  const d = await api('/dashboard');
  const c = d.counts || {};
  const storage = d.storage || {};
  const outputs = (d.outputs || []).slice().reverse();
  main.innerHTML = `
    ${head('📊 Dashboard', 'Local AI production overview. Every number below comes from <span class="mono">studio_data/</span>.',
      `<button class="accent" data-goto="story">📖 Story → Video</button>
       <button class="accent" data-goto="website">🔗 Website → Video</button>
       <button data-goto="autoedit">✂️ Auto Editor</button>
       <button data-goto="dubbing">🌐 Translate &amp; Dub</button>`)}
    <div class="stat-grid">
      <div class="stat"><div class="k">Projects</div><div class="v">${c.projects || 0}</div><div class="s">${c.drafts || 0} drafts · ${c.completed || 0} completed</div></div>
      <div class="stat"><div class="k">Processing</div><div class="v">${c.processing || 0}</div><div class="s">${c.failed || 0} failed jobs</div></div>
      <div class="stat"><div class="k">Editor timelines</div><div class="v">${c.editor_projects || 0}</div><div class="s">existing /projects folders</div></div>
      <div class="stat"><div class="k">Render time</div><div class="v">${fmtDur(d.render_seconds)}</div><div class="s">recorded by the renderer</div></div>
      <div class="stat"><div class="k">Studio storage</div><div class="v">${bytes(storage.studio)}</div><div class="s">projects ${bytes(storage.projects)}</div></div>
    </div>
    <div class="two">
      <div class="card"><h3>Recent projects <span class="hint">click to open</span></h3>
        ${projectGrid(d.recent_projects || [], 'dashboard')}</div>
      <div class="card"><h3>Activity</h3>
        ${(d.activity || []).length ? (d.activity || []).map((a) => `<div style="padding:6px 0;border-bottom:1px solid #2a2a30">
          <div>${esc(a.message)}</div><div class="hint">${esc(fmtDate(a.at))}${a.project ? ' · ' + esc(a.project) : ''}</div></div>`).join('')
          : '<div class="hint">No activity yet.</div>'}
      </div>
    </div>
    <div class="two">
      <div class="card"><h3>Job queue</h3>
        ${(d.queue || []).length ? `<table class="tbl"><tr><th>Job</th><th>Project</th><th>Status</th><th>Stage</th><th>Progress</th></tr>
          ${(d.queue || []).map((j) => `<tr><td class="mono">${esc(j.id)}</td><td>${esc(j.project_title || j.project || '')}</td>
          <td>${statusBadge(j.status)}</td><td>${esc(j.stage || '')}</td><td>${Math.round((j.progress || 0) * 100)}%</td></tr>`).join('')}</table>`
          : '<div class="hint">No jobs yet.</div>'}
      </div>
      <div class="card"><h3>Latest renders</h3>
        ${outputs.length ? outputs.map((o) => `<div style="padding:6px 0;border-bottom:1px solid #2a2a30">
          <a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.project || 'render')}</a>
          <span class="hint">${esc(fmtDur(o.elapsed))} · ${bytes(o.size)}</span></div>`).join('')
          : '<div class="hint">No renders yet. Open a project and use Render.</div>'}
      </div>
    </div>`;
}

/* ---------------------------------------------------------------- projects / backup */
const PROJ = { q: '', tag: '', sort: 'updated' };

function projCard(p) {
  const tags = (p.tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join(' ');
  return `<div class="pcard" data-open="${esc(p.id)}" data-sec="dashboard">
    <div class="t">${esc(p.title || 'Untitled')}</div>
    <div class="m">${typeBadge(p.type)} ${statusBadge(p.status)}</div>
    <div class="m" style="margin-top:6px">${tags || '<span class="hint">no tags</span>'}</div>
    <div class="m" style="margin-top:4px">Updated ${esc(fmtDate(p.updated))}</div>
    <div class="row" style="margin-top:8px" onclick="event.stopPropagation()">
      <a href="${API}/projects/${encodeURIComponent(p.id)}/export" download title="Download a portable .zip"><button class="small">⬇ Export</button></a>
      <button class="small" data-ptags="${esc(p.id)}">Tags</button>
      <button class="small" data-pdup="${esc(p.id)}">Duplicate</button>
      <button class="small" data-parch="${esc(p.id)}">Archive</button>
    </div>
  </div>`;
}

async function fillProjects() {
  const box = $('#projGrid');
  if (!box) return;
  const qs = new URLSearchParams({ q: PROJ.q, tag: PROJ.tag, sort: PROJ.sort });
  const d = await api('/projects?' + qs.toString());
  const sel = $('#projTag');
  if (sel) sel.innerHTML = '<option value="">All tags</option>' +
    (d.tags || []).map((t) => `<option ${t === PROJ.tag ? 'selected' : ''}>${esc(t)}</option>`).join('');
  box.innerHTML = (d.projects || []).length
    ? `<div class="plist">${d.projects.map(projCard).join('')}</div>`
    : `<div class="empty"><span class="big">🗂</span>No matching projects.</div>`;
  bindProjectActions();
}

function bindProjectActions() {
  $$('[data-pdup]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation(); b.disabled = true;
    try { await api(`/projects/${b.dataset.pdup}/duplicate`, { method: 'POST' }); await loadProjects(); await fillProjects(); toast('Project duplicated'); }
    catch (err) { toast(err.message, true); b.disabled = false; }
  }));
  $$('[data-parch]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation();
    if (!confirm('Archive this project? It is hidden from the active list.')) return;
    try { await api(`/projects/${b.dataset.parch}/archive`, { method: 'POST' }); await loadProjects(); await fillProjects(); toast('Archived'); }
    catch (err) { toast(err.message, true); }
  }));
  $$('[data-ptags]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation();
    const cur = (S.projects.find((x) => x.id === b.dataset.ptags) || {}).tags || [];
    const raw = prompt('Tags (comma separated):', cur.join(', '));
    if (raw === null) return;
    const tags = raw.split(',').map((t) => t.trim()).filter(Boolean);
    try { await api(`/projects/${b.dataset.ptags}/tags`, { method: 'PUT', body: { tags } }); await loadProjects(); await fillProjects(); toast('Tags saved'); }
    catch (err) { toast(err.message, true); }
  }));
}

async function secProjects() {
  main.innerHTML = `
    ${head('🗂 Projects', 'Search, tag, sort, back up and restore. Export writes a portable <span class="mono">.zip</span> (project + media); import restores it as a new project.',
      `<button class="primary" id="projImportBtn">⬆ Import bundle</button>
       <input type="file" id="projImport" accept=".zip,application/zip" class="hidden">
       <button id="projNew">＋ New project</button>`)}
    <div class="card"><div class="row">
      <input id="projSearch" placeholder="Search title, description or tags…" style="flex:1" value="${esc(PROJ.q)}">
      <select id="projTag" style="width:170px"><option value="">All tags</option></select>
      <select id="projSort" style="width:170px">
        <option value="updated">Recently updated</option>
        <option value="created">Newest first</option>
        <option value="title">Title A–Z</option>
        <option value="status">Status</option>
      </select>
    </div></div>
    <div id="projGrid"><div class="hint">Loading…</div></div>`;
  $('#projSort').value = PROJ.sort;
  await fillProjects();
  let t;
  $('#projSearch').addEventListener('input', (e) => {
    clearTimeout(t);
    t = setTimeout(() => { PROJ.q = e.target.value.trim(); fillProjects(); }, 240);
  });
  $('#projTag').addEventListener('change', (e) => { PROJ.tag = e.target.value; fillProjects(); });
  $('#projSort').addEventListener('change', (e) => { PROJ.sort = e.target.value; fillProjects(); });
  $('#projNew').addEventListener('click', newProjectDialog);
  $('#projImportBtn').addEventListener('click', () => $('#projImport').click());
  $('#projImport').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    try {
      const p = await api('/import', { method: 'POST', form: fd });
      await loadProjects(); toast('Imported “' + (p.title || 'project') + '”');
      await selectProject(p.id, false); location.hash = '#dashboard';
    } catch (err) { toast(err.message, true); }
    e.target.value = '';
  });
}

/* ---------------------------------------------------------------- restore points */
async function versionsCardHtml(sid) {
  let vs = [];
  try { vs = (await api(`/projects/${encodeURIComponent(sid)}/versions`)).versions || []; } catch { vs = []; }
  return `<div class="card"><h3>Restore points <span class="hint">${vs.length}</span>
      <span class="spacer"></span><button class="small" data-vnew>＋ Create restore point</button></h3>
    ${vs.length ? `<div class="table-wrap"><table class="tbl">
      <tr><th>When</th><th>Label</th><th>Size</th><th></th></tr>
      ${vs.map((v) => `<tr><td>${esc(fmtDate(v.at))}</td><td>${esc(v.label || '')}</td><td>${bytes(v.bytes)}</td>
        <td><button class="small" data-vrestore="${esc(v.name)}">Restore</button>
        <button class="small danger" data-vdel="${esc(v.name)}">Delete</button></td></tr>`).join('')}
    </table></div>` : '<div class="hint">No restore points yet. One is created automatically before script, build and render changes.</div>'}
  </div>`;
}

function bindVersions(sid, redraw) {
  $$('[data-vnew]').forEach((b) => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await api(`/projects/${sid}/versions`, { method: 'POST', body: { label: 'manual' } }); toast('Restore point created'); await redraw(); }
    catch (e) { toast(e.message, true); b.disabled = false; }
  }));
  $$('[data-vrestore]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Restore this version? The current state is saved as a restore point first.')) return;
    b.disabled = true;
    try {
      await api(`/projects/${sid}/versions/${encodeURIComponent(b.dataset.vrestore)}/restore`, { method: 'POST' });
      toast('Version restored'); await redraw();
    } catch (e) { toast(e.message, true); b.disabled = false; }
  }));
  $$('[data-vdel]').forEach((b) => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await api(`/projects/${sid}/versions/${encodeURIComponent(b.dataset.vdel)}`, { method: 'DELETE' }); toast('Restore point deleted'); await redraw(); }
    catch (e) { toast(e.message, true); b.disabled = false; }
  }));
}

/* ---------------------------------------------------------------- render queue */
async function fillQueue(sel) {
  const box = $(sel || '#queueBody');
  if (!box) return;
  let d;
  try { d = await api('/queue'); } catch (e) { box.innerHTML = `<div class="hint">${esc(e.message)}</div>`; return; }
  const row = (it, done) => `<tr>
    <td>${esc(it.title || it.sid)}</td><td>${statusBadge(it.status)}</td>
    <td>${esc(it.stage || '')}</td><td>${Math.round((it.progress || 0) * 100)}%</td>
    <td>${esc(fmtDate(it.created))}</td>
    <td>${done
      ? `<button class="small danger" data-qrm="${esc(it.id)}">Remove</button>`
      : `<button class="small danger" data-qcancel="${esc(it.id)}">Cancel</button>`}</td></tr>`;
  const table = (rows, done) => `<div class="table-wrap"><table class="tbl">
    <tr><th>Project</th><th>Status</th><th>Stage</th><th>Progress</th><th>Queued</th><th></th></tr>
    ${rows.map((x) => row(x, done)).join('')}</table></div>`;
  const parts = [];
  if ((d.running || []).length) parts.push('<h4>Running</h4>' + table(d.running, false));
  if ((d.queued || []).length) parts.push('<h4>Queued</h4>' + table(d.queued, false));
  if ((d.history || []).length) parts.push('<h4>Recent</h4>' + table(d.history, true));
  box.innerHTML = parts.join('') || '<div class="hint">Queue is empty. Add a render from a project’s Render page.</div>';
  $$('[data-qcancel],[data-qrm]', box).forEach((b) => b.addEventListener('click', async () => {
    b.disabled = true;
    try {
      if (b.dataset.qcancel) await api(`/queue/${encodeURIComponent(b.dataset.qcancel)}/cancel`, { method: 'POST' });
      else await api(`/queue/${encodeURIComponent(b.dataset.qrm)}`, { method: 'DELETE' });
      await fillQueue(sel);
    } catch (e) { toast(e.message, true); b.disabled = false; }
  }));
}

/* ---------------------------------------------------------------- story */
async function secStory() {
  if (!S.project || S.project.type !== 'story') {
    return flowPicker('story', '📖 AI Story → Video',
      'Type a topic or import a document, let the local LLM write scenes, detect characters, plan a storyboard, then build a real timeline with Khmer narration and captions.',
      'The local Qwen model runs on this computer; no API key required.');
  }
  const p = S.project;
  const script = p.script || {};
  const scenes = script.scenes || [];
  const settings = p.settings || {};
  main.innerHTML = `
    ${head(`📖 ${esc(p.title)}`, `Story → Video · ${esc(p.type)} · ${statusBadge(p.status)} ${p.editor_pid ? '· timeline linked' : ''}`,
      `<button data-goto="script">✍️ Script</button>
       <button data-goto="characters">👥 Characters</button>
       <button data-goto="storyboard">🖼 Storyboard</button>
       ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}"><button class="primary">Open Editor ↗</button></a>` : ''}`)}
    ${stagesHtml(p)}
    <div class="two">
      <div class="card">
        <h3>1 · Source &amp; script</h3>
        <label>Import a document (.txt, .docx, .pptx, .pdf)</label>
        <input type="file" id="docFile" accept=".txt,.docx,.pptx,.pdf">
        <div class="hint" id="docHint">Text is extracted locally and kept as the project source.</div>
        <label>Topic</label>
        <input type="text" id="sTopic" value="${esc(script.topic || '')}" placeholder="e.g. The legend of Angkor Wat">
        <label>Source text (optional — used instead of the topic)</label>
        <textarea id="sSource" rows="4" placeholder="Paste an article, story or notes…">${esc((p.source && p.source.text) || '')}</textarea>
        <div class="grid2">
          <div><label>Duration (seconds)</label><input type="number" id="sSeconds" value="${Number(settings.duration) || 60}" min="15" max="3600"></div>
          <div><label>Tone</label><select id="sTone">
            <option value="story">Storytelling</option><option value="educational">Educational</option>
            <option value="news">News</option><option value="promo">Promo</option><option value="children">Children</option>
          </select></div>
        </div>
        <div class="row" style="margin-top:12px"><button class="primary" id="btnGenScript">✍️ Generate script</button>
        <span class="hint">${scenes.length ? scenes.length + ' scenes currently saved' : 'No script yet'}</span></div>
      </div>
      <div class="card">
        <h3>2 · Build timeline &amp; Khmer voice</h3>
        <label>Narrator voice</label>
        <select id="bVoice">${voiceOptions(settings.voice)}</select>
        <div class="grid2">
          <div><label>Voice preset</label><input type="text" id="bPreset" value="${esc(settings.preset || 'reading')}"></div>
          <div><label>Aspect</label><select id="bAspect">
            ${['16:9', '9:16', '1:1', '4:5'].map((a) => `<option ${a === settings.aspect ? 'selected' : ''}>${a}</option>`).join('')}
          </select></div>
        </div>
        <div class="grid2">
          <div><label>Caption style</label><select id="bCapStyle">
            <option value="outline" ${settings.cap_style === 'outline' ? 'selected' : ''}>Outline</option>
            <option value="box" ${settings.cap_style === 'box' ? 'selected' : ''}>Box</option>
          </select></div>
          <div><label>Ken Burns motion</label><label class="inline"><input type="checkbox" id="bKen" ${settings.ken_burns !== false ? 'checked' : ''}> Slow zoom on stills</label></div>
        </div>
        <div class="alert">Build uses approved storyboard images. Without approved images it can fall back to licence-safe stock photos. The original timeline is never overwritten.</div>
        <div class="row"><button class="primary" id="btnBuild">🎬 Build narration &amp; timeline</button>
        <label class="inline"><input type="checkbox" id="bStock" ${p.storyboard && (p.storyboard.frames || []).some((f) => f.file) ? '' : 'checked'}> Use stock when no image</label></div>
        <div class="alert ${p.editor_pid ? 'ok' : ''}">${p.editor_pid
          ? `Linked editor project: <span class="mono">${esc(p.editor_pid)}</span> · <a href="/?project=${encodeURIComponent(p.editor_pid)}">open editor</a>`
          : 'No editor timeline yet.'}</div>
      </div>
    </div>
    <div class="card flush"><h3>Scenes <span class="hint">${scenes.length}</span></h3>
      <div class="card-body">${scenes.length ? scenes.slice(0, 8).map((s) => `
        <div style="padding:6px 0;border-bottom:1px solid #2a2a30"><b>${esc(s.num || '')}. ${esc(s.title || '')}</b>
        <div class="hint">${esc((s.text || '').slice(0, 240))}${(s.text || '').length > 240 ? '…' : ''}</div></div>`).join('')
        + (scenes.length > 8 ? `<div class="hint">…and ${scenes.length - 8} more. Open Script.</div>` : '')
        : '<div class="hint">Generate a script to see scenes here.</div>'}</div>
    </div>`;
  const sid = p.id;
  $('#docFile').addEventListener('change', async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    $('#docHint').textContent = 'Extracting…';
    try {
      const d = await api(`/projects/${sid}/document`, { method: 'POST', form: fd });
      $('#sSource').value = d.text || '';
      $('#docHint').textContent = `${d.name} · ${d.chars} characters extracted`;
      if (!($('#sTopic').value || '').trim()) $('#sTopic').value = (d.name || '').replace(/\.[^.]+$/, '');
      toast('Document imported');
    } catch (err) { $('#docHint').textContent = 'Import failed'; toast(err.message, true); }
  });
  $('#btnGenScript').addEventListener('click', async () => {
    const body = {
      topic: $('#sTopic').value.trim(), source_text: $('#sSource').value.trim(),
      seconds: Number($('#sSeconds').value) || 60, tone: $('#sTone').value, lang: p.target_lang || 'km',
    };
    if (!body.topic && !body.source_text) return toast('Type a topic or import text first', true);
    const btn = $('#btnGenScript'); btn.disabled = true;
    try { const r = await api(`/projects/${sid}/script/generate`, { method: 'POST', body }); watchJob(jobIdFrom(r)); }
    catch (err) { toast(err.message, true); btn.disabled = false; }
  });
  $('#btnBuild').addEventListener('click', async () => {
    const body = {
      settings: {
        voice: $('#bVoice').value || settings.voice, preset: $('#bPreset').value || 'reading',
        aspect: $('#bAspect').value, cap_style: $('#bCapStyle').value, ken_burns: $('#bKen').checked,
      },
      stock: $('#bStock').checked,
    };
    const btn = $('#btnBuild'); btn.disabled = true;
    try { const r = await api(`/projects/${sid}/build`, { method: 'POST', body }); toast('Building timeline in the background…'); watchJob(jobIdFrom(r)); }
    catch (err) { toast(err.message, true); btn.disabled = false; }
  });
}

/* ---------------------------------------------------------------- script */
async function secScript() {
  if (!S.project || !['story', 'website'].includes(S.project.type)) {
    return flowPicker('story', '✍️ Script', 'Open a Story project to edit its scenes.', 'Script editing belongs to Story → Video.');
  }
  const p = S.project;
  const scenes = (p.script && p.script.scenes) || [];
  main.innerHTML = `
    ${head(`✍️ Script — ${esc(p.title)}`, 'Edit scene narration and visual prompts. Scene actions save first, so nothing is lost.',
      `<button data-goto="${esc(p.type)}">← ${p.type === 'website' ? 'Website' : 'Story'}</button><button data-goto="characters">Characters →</button>`)}
    ${stagesHtml(p)}
    <div class="card">
      <h3>AI script generation <span class="hint">local Qwen · no key</span></h3>
      <div class="row"><input id="gTopic" type="text" placeholder="Topic" style="flex:1" value="${esc((p.script && p.script.topic) || '')}">
      <input id="gSeconds" type="number" value="${Number((p.settings || {}).duration) || 60}" min="15" style="width:110px">
      <button class="primary" id="gGo">Generate</button></div>
      <div class="hint" style="margin-top:6px">Generating replaces the current scene list after the job completes. Export or duplicate the project first if you need the old draft.</div>
    </div>
    <div class="card flush"><h3>Scenes <span class="hint">${scenes.length}</span></h3>
      <div class="card-body">
        ${scenes.length ? scenes.map((s, i) => `
          <div class="scene" data-scene="${i}">
            <div class="head"><span class="n">#${i + 1}</span>
              <input data-f="title" type="text" value="${esc(s.title || '')}" placeholder="Scene title" style="flex:1">
              <button class="small" data-sc="split" data-i="${i}" title="Split this scene">Split</button>
              <button class="small" data-sc="merge" data-i="${i}" ${i >= scenes.length - 1 ? 'disabled' : ''}>Merge next</button>
              <button class="small" data-sc="dup" data-i="${i}">Duplicate</button>
              <button class="small danger" data-sc="del" data-i="${i}">Delete</button>
            </div>
            <label>Narration</label>
            <textarea data-f="text" rows="3">${esc(s.text || '')}</textarea>
            <label>Visual prompt</label>
            <input data-f="visual" type="text" value="${esc(s.visual || s.image_prompt || '')}" placeholder="What the viewer should see">
            <div class="hint">Estimated ${fmtDur(s.duration || 0)}</div>
          </div>`).join('')
          : '<div class="empty"><span class="big">✍️</span>No scenes yet. Generate a script above or in Story → Video.</div>'}
        ${scenes.length ? `<div class="row end"><span id="autosaveState" class="hint"></span><button class="primary" id="saveScript">Save script</button></div>` : ''}
      </div>
    </div>`;
  const sid = p.id;
  const collect = () => scenes.map((s, i) => {
    const row = $(`[data-scene="${i}"]`);
    return { ...s, title: $('[data-f=title]', row).value, text: $('[data-f=text]', row).value, visual: $('[data-f=visual]', row).value };
  });
  const save = async () => {
    const d = await api(`/projects/${sid}/script`, { method: 'PUT', body: { title: p.title, scenes: collect() } });
    S.project = d; return d;
  };
  let at;
  const autosave = () => {
    const el = $('#autosaveState');
    if (el) el.textContent = 'Saving…';
    clearTimeout(at);
    at = setTimeout(async () => {
      try {
        await save();
        if (el) el.textContent = 'Autosaved · ' + new Date().toLocaleTimeString();
      } catch (e) {
        if (el) el.textContent = 'Autosave failed';
        toast(e.message, true);
      }
    }, 1200);
  };
  $$('[data-f]').forEach((inp) => inp.addEventListener('input', autosave));
  $('#gGo').addEventListener('click', async () => {
    const body = { topic: $('#gTopic').value.trim(), seconds: Number($('#gSeconds').value) || 60, tone: 'story', lang: p.target_lang || 'km' };
    if (!body.topic) return toast('Type a topic', true);
    try { const r = await api(`/projects/${sid}/script/generate`, { method: 'POST', body }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); }
  });
  const saveBtn = $('#saveScript');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    try { await save(); toast('Script saved'); await refreshProject(); render(); } catch (e) { toast(e.message, true); }
  });
  $$('[data-sc]').forEach((btn) => btn.addEventListener('click', async () => {
    const i = Number(btn.dataset.i); const kind = btn.dataset.sc;
    btn.disabled = true;
    try {
      await save();
      if (kind === 'split') await api(`/projects/${sid}/scenes/${i}/split`, { method: 'POST', body: {} });
      else if (kind === 'merge') await api(`/projects/${sid}/scenes/${i}/merge`, { method: 'POST' });
      else if (kind === 'dup') await api(`/projects/${sid}/scenes/${i}/duplicate`, { method: 'POST' });
      else if (kind === 'del') await api(`/projects/${sid}/scenes/${i}`, { method: 'DELETE' });
      await refreshProject(); render();
    } catch (e) { toast(e.message, true); btn.disabled = false; }
  }));
  main.insertAdjacentHTML('beforeend', await versionsCardHtml(sid));
  bindVersions(sid, async () => { await refreshProject(); render(); });
}

/* ---------------------------------------------------------------- characters */
async function secCharacters() {
  if (!S.project || !['story', 'website'].includes(S.project.type)) {
    return flowPicker('story', '👥 Characters', 'Open a Story project to detect and edit characters.', 'Characters are detected from “Name: dialogue” lines and story text.');
  }
  const p = S.project;
  const chars = p.characters || [];
  await loadVoices();
  main.innerHTML = `
    ${head(`👥 Characters — ${esc(p.title)}`, 'Edit names, roles, appearance and voice casting. Detection is a transparent heuristic from the script — review it.',
      `<button data-goto="script">← Script</button><button data-goto="voices">Voices →</button>`)}
    ${stagesHtml(p)}
    <div class="row" style="margin-bottom:12px"><button class="primary" id="detectChars">🔍 Detect from script</button>
      <span class="hint">${chars.length} characters</span></div>
    <div class="card flush"><div class="card-body">
      ${chars.length ? chars.map((c, i) => `
        <div class="scene" data-char="${i}">
          <div class="head"><span class="n">#${i + 1}</span>
            <input data-cf="name" type="text" value="${esc(c.name || '')}" placeholder="Name" style="flex:1">
            <select data-cf="role" style="width:130px">${['narrator', 'main', 'supporting', 'extra', 'unspecified'].map((r) => `<option ${c.role === r ? 'selected' : ''}>${r}</option>`).join('')}</select>
          </div>
          <div class="grid3">
            <div><label>Gender</label><select data-cf="gender">${['female', 'male', 'neutral', 'unspecified'].map((g) => `<option ${c.gender === g ? 'selected' : ''}>${g}</option>`).join('')}</select></div>
            <div><label>Age</label><select data-cf="age">${['child', 'young_adult', 'adult', 'senior', 'unspecified'].map((a) => `<option ${c.age === a ? 'selected' : ''}>${a}</option>`).join('')}</select></div>
            <div><label>Voice</label><select data-cf="voice">${voiceOptions(c.voice)}</select></div>
          </div>
          <label>Personality</label><input data-cf="personality" type="text" value="${esc(c.personality || '')}">
          <label>Appearance</label><textarea data-cf="appearance" rows="2">${esc(c.appearance || '')}</textarea>
          <label>Clothing</label><input data-cf="clothing" type="text" value="${esc(c.clothing || '')}">
          <div class="hint">${c.lines || 0} line(s) · scenes: ${(c.scenes || []).join(', ') || '—'}</div>
        </div>`).join('')
        : '<div class="empty"><span class="big">👥</span>No characters detected yet.</div>'}
    </div></div>
    ${chars.length ? `<div class="row end"><button class="primary" id="saveChars">Save characters</button></div>` : ''}`;
  const sid = p.id;
  $('#detectChars').addEventListener('click', async () => {
    try { const d = await api(`/projects/${sid}/characters/detect`, { method: 'POST' }); S.project = d; toast('Characters detected'); render(); }
    catch (e) { toast(e.message, true); }
  });
  const save = $('#saveChars');
  if (save) save.addEventListener('click', async () => {
    const out = chars.map((c, i) => {
      const row = $(`[data-char="${i}"]`);
      const pick = (f) => $('[data-cf=' + f + ']', row).value;
      return { ...c, name: pick('name'), role: pick('role'), gender: pick('gender'), age: pick('age'),
        voice: pick('voice'), personality: pick('personality'), appearance: pick('appearance'), clothing: pick('clothing') };
    });
    try { const d = await api(`/projects/${sid}/characters`, { method: 'PUT', body: { characters: out } }); S.project = d; toast('Characters saved'); render(); }
    catch (e) { toast(e.message, true); }
  });
}

/* ---------------------------------------------------------------- voices */
async function secVoices() {
  const d = await api('/voices');
  S.voices = d.voices || []; S.presets = d.presets || {};
  const prov = d.provider || {};
  const presets = d.presets || {};
  const presetNames = Array.isArray(presets) ? presets.map((x) => x.name || x.id || x) : Object.keys(presets);
  main.innerHTML = `
    ${head('🎙 Voices', 'Real voices from the existing Khmer Studio library. Assignment is used by story narration and dubbing.',
      `<button data-goto="story">Story → Video</button><button data-goto="dubbing">Dubbing</button>`)}
    <div class="stat-grid">
      <div class="stat"><div class="k">Khmer TTS</div><div class="v" style="font-size:17px">${esc(prov.status || 'unknown')}</div><div class="s">${esc(prov.note || '')}</div></div>
      <div class="stat"><div class="k">Voices</div><div class="v">${(d.voices || []).length}</div><div class="s">built-in + cloned</div></div>
      <div class="stat"><div class="k">Presets</div><div class="v">${presetNames.length}</div><div class="s">${esc(presetNames.slice(0, 4).join(', '))}</div></div>
    </div>
    <div class="card flush"><h3>Voice library <span class="hint">preview and cloning live in the existing editor's Voice Studio</span></h3>
      <div class="card-body"><div class="plist">
        ${(d.voices || []).map((v) => `<div class="pcard" style="cursor:default">
          <div class="t">${esc(v.name || v.id)}</div>
          <div class="m">${[v.gender, v.age].filter(Boolean).map(esc).join(' · ') || '—'}</div>
          <div class="m" style="margin-top:4px">${esc(v.note || v.desc || '')}</div>
          <div class="m mono" style="margin-top:4px">${esc(v.id)}${v.locked ? ' · sample locked' : ''}${v.builtin === false ? ' · user' : ''}</div>
        </div>`).join('') || '<div class="hint">No voices found.</div>'}
      </div></div>
    </div>
    <div class="alert">If Khmer TTS shows <b>unavailable</b>, install the missing local modules. The studio will never pretend to generate audio.</div>`;
}

/* ---------------------------------------------------------------- storyboard */
async function secStoryboard() {
  if (!S.project || !['story', 'website'].includes(S.project.type)) {
    return flowPicker('story', '🖼 Storyboard', 'Open a Story project to plan its storyboard.', 'Storyboard images can come from AI generation, Wikimedia stock, or your own uploads.');
  }
  const p = S.project;
  const frames = (p.storyboard && p.storyboard.frames) || [];
  const approved = frames.filter((f) => f.approved).length;
  main.innerHTML = `
    ${head(`🖼 Storyboard — ${esc(p.title)}`, 'Plan one frame per scene. Approved frames are used by the timeline build; unapproved frames fall back to stock.',
      `<button data-goto="${esc(p.type)}">← ${p.type === 'website' ? 'Website' : 'Story'}</button><button data-goto="subtitles">Subtitles →</button>`)}
    ${stagesHtml(p)}
    <div class="row" style="margin-bottom:12px">
      <button class="primary" id="planSb">${frames.length ? '↻ Re-plan prompts' : '🧩 Plan storyboard'}</button>
      ${frames.length ? `<button id="approveAll">✓ Approve all</button><button id="unapproveAll">Unapprove all</button>
        <button class="accent" id="genAll">✨ Generate all with AI</button>` : ''}
      <span class="hint">${frames.length} frames · ${approved} approved</span>
    </div>
    <div class="alert warn">Batch AI image generation is expensive and requires confirmation. Without an image provider configured, use free Wikimedia photos or uploads — the build still works.</div>
    <div class="frame-grid">
      ${frames.map((f, i) => `
        <div class="frame ${f.approved ? 'approved' : ''}">
          <div class="img" style="${f.file ? `background-image:url('${API}/projects/${encodeURIComponent(p.id)}/storyboard/${i}/image?v=${encodeURIComponent(p.updated || '')}')` : ''}">${f.file ? '' : '🖼'}</div>
          <div class="body">
            <div class="t">#${i + 1} ${esc(f.title || '')}</div>
            <textarea data-fprompt="${i}" placeholder="Image prompt">${esc(f.prompt || '')}</textarea>
            <label class="inline"><input type="checkbox" data-approve="${i}" ${f.approved ? 'checked' : ''}> Approved</label>
            <div class="hint">${esc(f.source || 'no image')}${f.license ? ' · ' + esc(f.license) : ''}</div>
            <div class="acts">
              <label class="btn small ghost">Upload<input type="file" accept="image/*" data-upload="${i}" hidden></label>
              <button data-stock="${i}">Free photo</button>
              <button data-gen="${i}">AI image</button>
            </div>
          </div>
        </div>`).join('') || '<div class="empty"><span class="big">🖼</span>No frames yet. Plan the storyboard first.</div>'}
    </div>
    ${frames.length ? `<div class="row end" style="margin-top:12px"><button id="savePrompts">Save prompts</button></div>` : ''}`;
  const sid = p.id;
  $('#planSb').addEventListener('click', async () => {
    try { const d = await api(`/projects/${sid}/storyboard/plan`, { method: 'POST' }); S.project = d; toast('Storyboard planned'); render(); }
    catch (e) { toast(e.message, true); }
  });
  const aa = $('#approveAll'); if (aa) aa.addEventListener('click', async () => {
    try { const d = await api(`/projects/${sid}/storyboard/approve`, { method: 'POST', body: { approved: true } }); S.project = d; render(); }
    catch (e) { toast(e.message, true); }
  });
  const ua = $('#unapproveAll'); if (ua) ua.addEventListener('click', async () => {
    try { const d = await api(`/projects/${sid}/storyboard/approve`, { method: 'POST', body: { approved: false } }); S.project = d; render(); }
    catch (e) { toast(e.message, true); }
  });
  const ga = $('#genAll'); if (ga) ga.addEventListener('click', async () => {
    if (!confirm('Generate every unapproved frame with the configured AI image provider? This may cost money.')) return;
    ga.disabled = true;
    try { const r = await api(`/projects/${sid}/storyboard/generate-all`, { method: 'POST', body: { confirm: true } }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); ga.disabled = false; }
  });
  $$('[data-approve]').forEach((cb) => cb.addEventListener('change', async () => {
    try {
      const d = await api(`/projects/${sid}/storyboard/approve`, { method: 'POST', body: { index: Number(cb.dataset.approve), approved: cb.checked } });
      S.project = d; render();
    } catch (e) { toast(e.message, true); }
  }));
  $$('[data-stock]').forEach((b) => b.addEventListener('click', () => stockDialog(Number(b.dataset.stock))));
  $$('[data-gen]').forEach((b) => b.addEventListener('click', async () => {
    b.disabled = true;
    try { const r = await api(`/projects/${sid}/storyboard/${Number(b.dataset.gen)}/generate`, { method: 'POST' }); S.project = (r.id ? r : S.project); await refreshProject(); toast('Image generated'); render(); }
    catch (e) { toast(e.message, true, 8000); b.disabled = false; }
  }));
  $$('[data-upload]').forEach((inp) => inp.addEventListener('change', async () => {
    const f = inp.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    try { await api(`/projects/${sid}/storyboard/${Number(inp.dataset.upload)}/upload`, { method: 'POST', form: fd }); await refreshProject(); toast('Image uploaded'); render(); }
    catch (e) { toast(e.message, true); }
  }));
  const sp = $('#savePrompts'); if (sp) sp.addEventListener('click', async () => {
    const next = frames.map((f, i) => ({ ...f, prompt: $(`[data-fprompt="${i}"]`).value }));
    try { await api(`/projects/${sid}`, { method: 'PATCH', body: { storyboard: { frames: next, approved: p.storyboard && p.storyboard.approved } } }); await refreshProject(); toast('Prompts saved'); }
    catch (e) { toast(e.message, true); }
  });
}

/* ---------------------------------------------------------------- auto editor */
async function secAutoedit() {
  if (!S.project || S.project.type !== 'autoedit') {
    return flowPicker('autoedit', '✂️ AI Auto Editor',
      'Upload a finished video, transcribe speech, edit captions, then rebuild the timeline with clean captions and render. The original upload is never overwritten.',
      'Speech recognition runs locally with Whisper Khmer / multilingual models.');
  }
  const p = S.project;
  const segs = (p.transcript && p.transcript.segments) || [];
  const media = p.media || {};
  main.innerHTML = `
    ${head(`✂️ ${esc(p.title)}`, `Auto Editor · ${statusBadge(p.status)} ${p.editor_pid ? '· timeline linked' : ''}`,
      `<button data-goto="subtitles">Subtitles</button>
       ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}" target="_blank" rel="noopener"><button class="primary">Open Editor ↗</button></a>` : ''}`)}
    ${stagesHtml(p)}
    <div class="two">
      <div class="card">
        <h3>1 · Upload source video</h3>
        <input type="file" id="aeFile" accept="video/*">
        <div class="hint" id="aeHint">MP4/MOV/MKV/WebM. The file is copied into the project media folder; the original stays untouched.</div>
        ${media.id ? `<div class="alert ok">Loaded: <b>${esc(media.name || '')}</b> · ${fmtDur(media.duration)} · ${media.width || '?'}×${media.height || '?'} ${media.hasAudio ? '· audio' : '· NO AUDIO'}</div>` : ''}
      </div>
      <div class="card">
        <h3>2 · Speech → captions</h3>
        <div class="grid2">
          <div><label>Spoken language</label><select id="aeLang">
            <option value="km" ${p.source_lang === 'km' ? 'selected' : ''}>Khmer</option>
            <option value="zh" ${p.source_lang === 'zh' ? 'selected' : ''}>Chinese</option>
            <option value="en" ${p.source_lang === 'en' ? 'selected' : ''}>English</option>
            <option value="auto" ${p.source_lang === 'auto' ? 'selected' : ''}>Auto / other</option>
          </select></div>
          <div><label>Max characters per caption</label><input type="number" id="aeChars" value="45" min="10" max="120"></div>
        </div>
        <div class="row" style="margin-top:12px">
          <button class="primary" id="aeTranscribe" ${media.hasAudio ? '' : 'disabled'}>🎧 Transcribe</button>
          <button id="aeAssemble" ${segs.length ? '' : 'disabled'}>🎞 Apply captions to timeline</button>
        </div>
        <div class="alert">“Apply captions” replaces only the subtitle track clips created by this studio; other editor tracks stay.</div>
      </div>
    </div>
    <div class="card flush"><h3>Captions <span class="hint">${segs.length} segments · editable</span></h3>
      <div class="card-body">
        ${segs.length ? `<div class="table-wrap"><table class="tbl"><tr><th style="width:80px">Start</th><th style="width:80px">End</th><th>Text</th></tr>
          ${segs.map((s, i) => `<tr data-seg="${i}"><td><input data-sf="start" type="number" step="0.01" value="${esc(s.start)}"></td>
            <td><input data-sf="end" type="number" step="0.01" value="${esc(s.end)}"></td>
            <td><textarea data-sf="text" rows="2">${esc(s.text || '')}</textarea></td></tr>`).join('')}</table></div>
          <div class="row end" style="margin-top:10px"><button id="aeSaveCaps">Save captions</button></div>`
          : '<div class="empty"><span class="big">💬</span>Transcribe the uploaded video to get editable captions.</div>'}
      </div>
    </div>`;
  const sid = p.id;
  $('#aeFile').addEventListener('change', async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    $('#aeHint').textContent = 'Uploading and probing…';
    try { const d = await api(`/projects/${sid}/upload`, { method: 'POST', form: fd }); toast('Video uploaded'); await loadProjects(); await selectProject(sid, false); render(); }
    catch (err) { $('#aeHint').textContent = 'Upload failed'; toast(err.message, true, 8000); }
  });
  $('#aeTranscribe').addEventListener('click', async () => {
    const btn = $('#aeTranscribe'); btn.disabled = true;
    try {
      const r = await api(`/projects/${sid}/transcribe`, { method: 'POST', body: { language: $('#aeLang').value, max_chars: Number($('#aeChars').value) || 45 } });
      watchJob(jobIdFrom(r));
    } catch (e) { toast(e.message, true); btn.disabled = false; }
  });
  const sc = $('#aeSaveCaps');
  if (sc) sc.addEventListener('click', async () => {
    const rows = segs.map((s, i) => {
      const tr = $(`[data-seg="${i}"]`);
      return { ...s, start: Number($('[data-sf=start]', tr).value), end: Number($('[data-sf=end]', tr).value), text: $('[data-sf=text]', tr).value };
    });
    try { const d = await api(`/projects/${sid}/captions`, { method: 'PUT', body: { segments: rows } }); S.project = d; toast('Captions saved'); render(); }
    catch (e) { toast(e.message, true); }
  });
  $('#aeAssemble').addEventListener('click', async () => {
    const rows = segs.map((s, i) => {
      const tr = $(`[data-seg="${i}"]`);
      if (!tr) return s;
      return { ...s, start: Number($('[data-sf=start]', tr).value), end: Number($('[data-sf=end]', tr).value), text: $('[data-sf=text]', tr).value };
    });
    try {
      const d = await api(`/projects/${sid}/assemble`, { method: 'POST', body: { segments: rows, ken_burns: false } });
      toast(`Timeline updated: ${d.clips} clips`); await refreshProject(); render();
    } catch (e) { toast(e.message, true); }
  });
}

/* ---------------------------------------------------------------- dubbing */
async function secDubbing() {
  if (!S.project || S.project.type !== 'dubbing') {
    return flowPicker('dubbing', '🌐 Translate &amp; Dub',
      'Upload a Chinese (or other-language) video, transcribe and translate it to Khmer, review every line, separate the original dialogue from music/SFX, generate Khmer voices and mix.',
      'Stem separation is required before original dialogue is muted, so background music and effects survive.');
  }
  const p = S.project;
  const media = p.media || {};
  const rows = (p.translation && p.translation.rows) || [];
  const stems = (p.audio && p.audio.stems) || {};
  const dubs = (p.audio && p.audio.dubs) || [];
  await loadVoices();
  main.innerHTML = `
    ${head(`🌐 ${esc(p.title)}`, `Translate &amp; Dub · ${statusBadge(p.status)} · ${esc((p.translation && p.translation.source) || p.source_lang || 'auto')} → ${esc(p.target_lang || 'km')}`,
      `<button data-goto="subtitles">Subtitles</button><button data-goto="audio">Audio &amp; Mix</button>
       ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}" target="_blank" rel="noopener"><button class="primary">Open Editor ↗</button></a>` : ''}`)}
    ${stagesHtml(p)}
    <div class="two">
      <div class="card">
        <h3>1 · Source video</h3>
        <input type="file" id="dbFile" accept="video/*">
        <div class="hint" id="dbHint">Upload the original Chinese video. The upload is copied, never modified.</div>
        ${media.id ? `<div class="alert ok">Loaded: <b>${esc(media.name || '')}</b> · ${fmtDur(media.duration)} · ${media.hasAudio ? 'audio present' : 'NO AUDIO'}</div>` : ''}
      </div>
      <div class="card">
        <h3>2 · Transcribe &amp; translate</h3>
        <div class="grid2">
          <div><label>Source language</label><select id="dbSrc">
            <option value="auto" ${p.source_lang === 'auto' ? 'selected' : ''}>Auto detect</option>
            <option value="zh" ${p.source_lang === 'zh' ? 'selected' : ''}>Chinese</option>
            <option value="en" ${p.source_lang === 'en' ? 'selected' : ''}>English</option>
            <option value="th" ${p.source_lang === 'th' ? 'selected' : ''}>Thai</option>
            <option value="vi" ${p.source_lang === 'vi' ? 'selected' : ''}>Vietnamese</option>
          </select></div>
          <div><label>Target</label><input type="text" value="Khmer (km)" disabled></div>
        </div>
        <div class="grid2">
          <div><label>Translation model</label><select id="dbMt"><option value="1.3B">NLLB 1.3B (fast)</option><option value="3.3B">NLLB 3.3B (better)</option></select></div>
          <div><label>Speaker detection</label><select id="dbSpeakers"><option value="auto">Auto (diarization)</option><option value="off">Off</option></select></div>
        </div>
        <div class="row" style="margin-top:12px"><button class="primary" id="dbTranslate" ${media.hasAudio ? '' : 'disabled'}>🌐 Transcribe &amp; translate</button>
        <span class="hint">${rows.length} translated lines</span></div>
      </div>
    </div>
    <div class="card flush"><h3>3 · Review translation <span class="hint">edit any line before generating voice</span></h3>
      <div class="card-body">
        ${rows.length ? `<div class="table-wrap"><table class="tbl"><tr><th style="width:70px">Start</th><th style="width:70px">End</th><th>Original</th><th>Khmer</th><th style="width:150px">Voice</th></tr>
          ${rows.map((r, i) => `<tr data-row="${i}"><td><input data-rf="start" type="number" step="0.01" value="${esc(r.start)}"></td>
            <td><input data-rf="end" type="number" step="0.01" value="${esc(r.end)}"></td>
            <td><textarea data-rf="text" rows="2">${esc(r.text || '')}</textarea></td>
            <td><textarea data-rf="tr" rows="2">${esc((r.tr && r.tr[p.target_lang || 'km']) || '')}</textarea></td>
            <td><select data-rf="voice">${voiceOptions(r.voice || (p.settings || {}).voice)}</select></td></tr>`).join('')}</table></div>
          <div class="row end" style="margin-top:10px"><button id="dbSaveTr">Save translation</button></div>`
          : '<div class="empty"><span class="big">🌐</span>Translate the uploaded video to review lines here.</div>'}
      </div>
    </div>
    <div class="two">
      <div class="card">
        <h3>4 · Separate original dialogue / music</h3>
        <div class="kv">
          <span class="k">Background stem</span><span>${stems.background ? '✅ ready' : '— not separated'}</span>
          <span class="k">Original vocals</span><span>${stems.vocals ? '✅ kept' : '—'}</span>
          <span class="k">Separation</span><span>${esc((p.audio && p.audio.separation) || 'not run')}</span>
        </div>
        <div class="alert warn">Do not mute the original track before separation: the mix would lose music and sound effects.</div>
        <button class="primary" id="dbSeparate" ${media.hasAudio ? '' : 'disabled'}>🎚 Separate stems (HDemucs)</button>
      </div>
      <div class="card">
        <h3>5 · Khmer voice-over</h3>
        <div class="grid2">
          <div><label>Default voice</label><select id="dbVoice">${voiceOptions((p.settings || {}).voice)}</select></div>
          <div><label>Fit to original timing</label><label class="inline"><input type="checkbox" id="dbFit" checked> speed-fit each line</label></div>
        </div>
        <div class="hint" style="margin-top:6px">${dubs.length} generated clip(s) · ${rows.length} lines</div>
        <div class="row" style="margin-top:10px">
          <button class="primary" id="dbDub" ${rows.length ? '' : 'disabled'}>🎙 Generate Khmer voices</button>
        </div>
        <button class="primary" id="dbAssemble" style="margin-top:10px" ${dubs.length && (stems.background || false) ? '' : 'disabled'}>🎞 Mix &amp; apply timeline</button>
        <div class="grid2" style="margin-top:10px">
          <div><label>Original audio</label><select id="dbOrig">
            <option value="muted" ${(p.audio && p.audio.mix && p.audio.mix.original) === 'muted' ? 'selected' : ''}>Muted (needs stems)</option>
            <option value="low" ${(p.audio && p.audio.mix && p.audio.mix.original) === 'low' ? 'selected' : ''}>Low background</option>
            <option value="original">Keep original</option>
          </select></div>
          <div><label>Khmer subtitles</label><label class="inline"><input type="checkbox" id="dbSubs" checked> add subtitle track</label></div>
        </div>
      </div>
    </div>`;
  const sid = p.id;
  $('#dbFile').addEventListener('change', async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    $('#dbHint').textContent = 'Uploading and probing…';
    try { await api(`/projects/${sid}/upload`, { method: 'POST', form: fd }); toast('Video uploaded'); await loadProjects(); await selectProject(sid, false); render(); }
    catch (err) { $('#dbHint').textContent = 'Upload failed'; toast(err.message, true, 8000); }
  });
  $('#dbTranslate').addEventListener('click', async () => {
    const btn = $('#dbTranslate'); btn.disabled = true;
    try {
      const r = await api(`/projects/${sid}/translate`, { method: 'POST', body: {
        source: $('#dbSrc').value, target: 'km', mt_model: $('#dbMt').value, speakers: $('#dbSpeakers').value,
      } });
      watchJob(jobIdFrom(r));
    } catch (e) { toast(e.message, true); btn.disabled = false; }
  });
  const saveTr = $('#dbSaveTr');
  if (saveTr) saveTr.addEventListener('click', async () => {
    const target = p.target_lang || 'km';
    const next = rows.map((r, i) => {
      const tr = $(`[data-row="${i}"]`);
      return { ...r, start: Number($('[data-rf=start]', tr).value), end: Number($('[data-rf=end]', tr).value),
        text: $('[data-rf=text]', tr).value, tr: { [target]: $('[data-rf=tr]', tr).value }, voice: $('[data-rf=voice]', tr).value };
    });
    try { const d = await api(`/projects/${sid}/translation`, { method: 'PUT', body: { rows: next } }); S.project = d; toast('Translation saved'); render(); }
    catch (e) { toast(e.message, true); }
  });
  $('#dbSeparate').addEventListener('click', async () => {
    const btn = $('#dbSeparate'); btn.disabled = true;
    try { const r = await api(`/projects/${sid}/separate`, { method: 'POST' }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); btn.disabled = false; }
  });
  $('#dbDub').addEventListener('click', async () => {
    const target = p.target_lang || 'km';
    const next = rows.map((r, i) => {
      const tr = $(`[data-row="${i}"]`);
      if (!tr) return r;
      return { ...r, start: Number($('[data-rf=start]', tr).value), end: Number($('[data-rf=end]', tr).value),
        text: $('[data-rf=text]', tr).value, tr: { [target]: $('[data-rf=tr]', tr).value }, voice: $('[data-rf=voice]', tr).value };
    });
    const btn = $('#dbDub'); btn.disabled = true;
    try {
      await api(`/projects/${sid}/translation`, { method: 'PUT', body: { rows: next } });
      const r = await api(`/projects/${sid}/dub`, { method: 'POST', body: { rows: next, params: { voice: $('#dbVoice').value, speed: 1.0 } } });
      watchJob(jobIdFrom(r));
    } catch (e) { toast(e.message, true); btn.disabled = false; }
  });
  $('#dbAssemble').addEventListener('click', async () => {
    const btn = $('#dbAssemble'); btn.disabled = true;
    try {
      const d = await api(`/projects/${sid}/assemble-dub`, { method: 'POST', body: {
        keep_original: $('#dbOrig').value, subtitles: $('#dbSubs').checked, fit: $('#dbFit').checked,
      } });
      toast(`Mixed: ${d.dubs} voice clips, background ${d.background ? 'kept' : 'not found'}`); await refreshProject(); render();
    } catch (e) { toast(e.message, true, 8000); btn.disabled = false; }
  });
}

/* ---------------------------------------------------------------- media */
async function secMedia() {
  const d = await api('/media');
  const items = d.items || [];
  main.innerHTML = `
    ${head('📦 Media Library', 'Every image, video and audio file available to this studio: uploads, project media and downloaded stock.',
      `<button data-goto="story">Story</button><button data-goto="autoedit">Auto Editor</button>`)}
    <div class="card">
      <div class="row"><input id="mediaSearch" type="text" placeholder="Search name…" style="flex:1">
      <input type="file" id="mediaUpload">
      <button id="mediaUploadBtn">⬆ Upload media</button></div>
      <div class="hint" style="margin-top:6px">${items.length} items · project files stay in their project folder and are not duplicated.</div>
    </div>
    <div class="media-grid">
      ${items.map((m) => `<div class="media">
        <div class="thumb" style="${m.kind === 'image' && m.url ? `background-image:url('${esc(m.url)}')` : ''}">${m.kind === 'image' ? '' : m.kind === 'video' ? '🎬' : '🎵'}</div>
        <div class="m"><div class="n" title="${esc(m.name || '')}">${esc(m.name || m.id)}</div>
        <div class="hint">${esc(m.kind || '')}${m.duration ? ' · ' + fmtDur(m.duration) : ''}${m.scope ? ' · ' + esc(m.scope) : ''}</div>
        <div class="row" style="margin-top:5px">${m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener"><button class="small">Open</button></a>` : ''}
        ${m.scope === 'studio' ? `<button class="small danger" data-delmedia="${esc(m.id)}">Delete</button>` : ''}</div></div>
      </div>`).join('') || '<div class="empty"><span class="big">📦</span>No media yet.</div>'}
    </div>`;
  $('#mediaSearch').addEventListener('input', (e) => {
    const q = e.target.value.toLowerCase();
    $$('.media').forEach((el) => { el.style.display = el.textContent.toLowerCase().includes(q) ? '' : 'none'; });
  });
  $('#mediaUploadBtn').addEventListener('click', async () => {
    const f = $('#mediaUpload').files[0]; if (!f) return toast('Choose a file first', true);
    const fd = new FormData(); fd.append('file', f);
    try { await api('/media', { method: 'POST', form: fd }); toast('Uploaded'); render(); }
    catch (e) { toast(e.message, true); }
  });
  $$('[data-delmedia]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Delete this uploaded media file? Project media is not affected.')) return;
    try { await api('/media/' + encodeURIComponent(b.dataset.delmedia), { method: 'DELETE' }); toast('Deleted'); render(); }
    catch (e) { toast(e.message, true); }
  }));
}

/* ---------------------------------------------------------------- subtitles */
async function secSubtitles() {
  if (!S.project) {
    main.innerHTML = head('💬 Subtitles', 'Open a project to edit and export its subtitles.') +
      projectGrid(S.projects, 'subtitles');
    return;
  }
  const p = S.project;
  const lang = p.target_lang || 'km';
  const d = await api(`/projects/${p.id}/subtitles?lang=${encodeURIComponent(lang)}`);
  const segs = d.segments || [];
  main.innerHTML = `
    ${head(`💬 Subtitles — ${esc(p.title)}`, `Khmer Unicode subtitles, split for readability. Export SRT, VTT or ASS with a Khmer font.`,
      `<button data-goto="audio">Audio</button><button data-goto="render">Render →</button>`)}
    <div class="card">
      <div class="row"><span class="hint">${segs.length} segments · language ${esc(lang)}</span><span class="spacer"></span>
        <button data-export="srt">Export SRT</button><button data-export="vtt">Export VTT</button><button data-export="ass">Export ASS</button></div>
    </div>
    <div class="card flush"><div class="card-body">
      ${segs.length ? `<div class="table-wrap"><table class="tbl"><tr><th style="width:80px">Start</th><th style="width:80px">End</th><th>Subtitle</th></tr>
        ${segs.map((s, i) => `<tr data-sub="${i}"><td><input data-subf="start" type="number" step="0.01" value="${esc(s.start)}"></td>
          <td><input data-subf="end" type="number" step="0.01" value="${esc(s.end)}"></td>
          <td><textarea data-subf="text" rows="2">${esc(s.text || '')}</textarea></td></tr>`).join('')}</table></div>
        <div class="row end" style="margin-top:10px"><button class="primary" id="subSave">Save subtitles</button></div>`
        : '<div class="empty"><span class="big">💬</span>No subtitle segments yet. Translate a video or transcribe one first.</div>'}
    </div></div>`;
  const sid = p.id;
  const saveBtn = $('#subSave');
  if (saveBtn) saveBtn.addEventListener('click', async () => {
    const rows = segs.map((s, i) => {
      const tr = $(`[data-sub="${i}"]`);
      return { start: Number($('[data-subf=start]', tr).value), end: Number($('[data-subf=end]', tr).value), text: $('[data-subf=text]', tr).value };
    });
    try { const dd = await api(`/projects/${sid}/subtitles`, { method: 'PUT', body: { segments: rows, lang } }); S.project = dd; toast('Subtitles saved'); render(); }
    catch (e) { toast(e.message, true); }
  });
  $$('[data-export]').forEach((b) => b.addEventListener('click', async () => {
    try { const r = await api(`/projects/${sid}/subtitles/export`, { method: 'POST', body: { format: b.dataset.export, lang } }); window.open(r.url, '_blank'); toast('Exported ' + r.name); }
    catch (e) { toast(e.message, true); }
  }));
}

/* ---------------------------------------------------------------- timeline */
async function secTimeline() {
  if (!S.project) { main.innerHTML = head('🎞 Timeline', 'Open a project first.') + projectGrid(S.projects, 'timeline'); return; }
  const p = S.project;
  if (!p.editor_pid) {
    main.innerHTML = head(`🎞 Timeline — ${esc(p.title)}`, 'No editor timeline is linked yet.') +
      `<div class="alert">Build the project (Story build, Auto Editor “Apply captions”, or Dubbing “Mix &amp; apply timeline”) to create a real timeline.</div>
       <div class="row"><button data-goto="${esc(p.type)}">Go to ${esc(p.type)} workflow</button></div>`;
    return;
  }
  let proj = null, err = '';
  try { proj = await rawApi('/api/projects/' + encodeURIComponent(p.editor_pid)); } catch (e) { err = e.message; }
  const tracks = proj ? (proj.tracks || []) : [];
  const clips = proj ? (proj.clips || []) : [];
  const media = proj ? (proj.media || {}) : {};
  const byTrack = {};
  clips.forEach((c) => { byTrack[c.track] = (byTrack[c.track] || 0) + 1; });
  main.innerHTML = `
    ${head(`🎞 Timeline — ${esc(p.title)}`, `Linked editor project <span class="mono">${esc(p.editor_pid)}</span>. Complex editing continues in the full editor.`,
      `<a href="/?project=${encodeURIComponent(p.editor_pid)}"><button class="primary">Open in Editor ↗</button></a>
       <button id="tlReload">↻ Reload</button>`)}
    ${err ? `<div class="alert error">${esc(err)}</div>` : `
      <div class="stat-grid">
        <div class="stat"><div class="k">Resolution</div><div class="v" style="font-size:18px">${proj.width}×${proj.height}</div><div class="s">${proj.fps} fps</div></div>
        <div class="stat"><div class="k">Tracks</div><div class="v">${tracks.length}</div><div class="s">${tracks.map((t) => t.kind).join(' · ')}</div></div>
        <div class="stat"><div class="k">Clips</div><div class="v">${clips.length}</div><div class="s">video/images/audio/text</div></div>
        <div class="stat"><div class="k">Media</div><div class="v">${Object.keys(media).length}</div><div class="s">source files preserved</div></div>
      </div>
      <div class="two">
        <div class="card flush"><h3>Tracks &amp; clips</h3><div class="card-body"><table class="tbl">
          <tr><th>Track</th><th>Kind</th><th>Name</th><th>Clips</th></tr>
          ${tracks.map((t) => `<tr><td class="mono">${esc(t.id)}</td><td>${esc(t.kind)}</td><td>${esc(t.name || '')}</td><td>${byTrack[t.id] || 0}</td></tr>`).join('')}
        </table></div></div>
        <div class="card flush"><h3>Source media</h3><div class="card-body"><table class="tbl">
          <tr><th>Name</th><th>Kind</th><th>Duration</th></tr>
          ${Object.values(media).map((m) => `<tr><td>${esc(m.name || m.id)}</td><td>${esc(m.kind || '')}</td><td>${fmtDur(m.duration)}</td></tr>`).join('') || '<tr><td colspan="3" class="hint">No media</td></tr>'}
        </table></div></div>
      </div>
      <div class="alert">The studio only adds or replaces clips it created. Your manual edits remain in the editor project and a snapshot is saved before each automatic change.</div>`}`;
  const rl = $('#tlReload'); if (rl) rl.addEventListener('click', render);
}

/* ---------------------------------------------------------------- audio */
async function secAudio() {
  if (!S.project) { main.innerHTML = head('🎚 Audio & Mix', 'Open a dubbing project to inspect stems and voice clips.') + projectGrid(S.projects, 'audio'); return; }
  const p = S.project;
  const media = p.media || {};
  const audio = p.audio || {};
  const stems = audio.stems || {};
  const dubs = audio.dubs || [];
  const mix = audio.mix || {};
  const rowsof = (p.translation && p.translation.rows) || [];
  const pid = p.editor_pid;
  const fileLink = (m) => (m && m.file && pid) ? `<a href="${fileUrl(pid, m.file)}" target="_blank" rel="noopener">open</a>` : '';
  main.innerHTML = `
    ${head(`🎚 Audio &amp; Mix — ${esc(p.title)}`, 'Original dialogue is separated from music/SFX before it is muted. All stems stay in the editor media folder.',
      `<button data-goto="dubbing">← Dubbing</button><button data-goto="render">Render →</button>`)}
    <div class="stat-grid">
      <div class="stat"><div class="k">Source audio</div><div class="v" style="font-size:16px">${media.hasAudio ? 'present' : 'none'}</div><div class="s">${esc(media.name || '')} ${media.duration ? '· ' + fmtDur(media.duration) : ''}</div></div>
      <div class="stat"><div class="k">Dialogue stem</div><div class="v" style="font-size:16px">${stems.vocals ? 'kept' : '—'}</div><div class="s">${fileLink(stems.vocals)}</div></div>
      <div class="stat"><div class="k">Background stem</div><div class="v" style="font-size:16px">${stems.background ? 'ready' : '—'}</div><div class="s">${fileLink(stems.background)}</div></div>
      <div class="stat"><div class="k">Khmer voice clips</div><div class="v">${dubs.length}</div><div class="s">${rowsof.length} translated lines</div></div>
    </div>
    <div class="two">
      <div class="card"><h3>Mix state</h3><div class="kv">
        <span class="k">Original audio</span><span>${esc(mix.original || 'not mixed yet')}</span>
        <span class="k">Background kept</span><span>${mix.background ? 'yes' : 'no'}</span>
        <span class="k">Khmer dialogue</span><span>${mix.khmer_dialogue ? 'yes' : 'no'}</span>
        <span class="k">Subtitles</span><span>${mix.subtitles ? 'yes' : 'no'}</span>
      </div>
      <div class="row" style="margin-top:12px">
        <button class="primary" id="auSeparate">🎚 ${stems.background ? 'Re-separate' : 'Separate stems'}</button>
        <button id="auDub" ${rowsof.length ? '' : 'disabled'}>🎙 Generate voices</button>
      </div></div>
      <div class="card"><h3>Generated clips</h3>
        ${dubs.length ? `<table class="tbl"><tr><th>Start</th><th>Duration</th><th>File</th></tr>
          ${dubs.slice(0, 30).map((d) => `<tr><td>${fmtDur(d.start)}</td><td>${fmtDur((d.media || {}).duration)}</td><td>${esc(((d.media || {}).name) || ((d.media || {}).id) || '')}</td></tr>`).join('')}
        </table>` : '<div class="hint">No voice clips yet. Generate them from the Dubbing workflow.</div>'}
      </div>
    </div>
    <div class="alert warn">Muting the original is blocked until stem separation succeeds. This prevents Chinese dialogue from silently remaining under the Khmer mix.</div>`;
  const sid = p.id;
  $('#auSeparate').addEventListener('click', async () => {
    try { const r = await api(`/projects/${sid}/separate`, { method: 'POST' }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); }
  });
  $('#auDub').addEventListener('click', async () => {
    try { const r = await api(`/projects/${sid}/dub`, { method: 'POST', body: { rows: rowsof, params: { voice: (p.settings || {}).voice } } }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); }
  });
}

/* ---------------------------------------------------------------- render */
async function secRender() {
  if (!S.project) { main.innerHTML = head('⬆️ Render', 'Open a project to render its timeline.') + projectGrid(S.projects, 'render'); return; }
  const p = S.project;
  const outputs = (p.render && p.render.outputs) || [];
  main.innerHTML = `
    ${head(`⬆️ Render — ${esc(p.title)}`, 'Rendering runs in the existing FFmpeg pipeline as a background job. Outputs are written to the linked editor project exports folder.',
      `<button data-goto="timeline">Timeline</button>
       ${p.editor_pid ? `<a href="/?project=${encodeURIComponent(p.editor_pid)}" target="_blank" rel="noopener"><button>Open Editor ↗</button></a>` : ''}`)}
    ${p.editor_pid ? `<div class="two">
      <div class="card"><h3>Render settings</h3>
        <div class="grid2">
          <div><label>Format</label><select id="rFormat"><option value="mp4">MP4 (H.264)</option><option value="mov">MOV</option><option value="mkv">MKV</option></select></div>
          <div><label>Quality</label><select id="rQuality"><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></div>
        </div>
        <div class="grid2">
          <div><label>Encoder</label><select id="rEncoder"><option value="auto">Auto (GPU if available)</option><option value="libx264">CPU libx264</option><option value="h264_nvenc">NVIDIA NVENC</option></select></div>
          <div><label>Filename</label><input type="text" id="rName" value="${esc(p.title || 'ai-video')}"></div>
        </div>
        <div class="row" style="margin-top:12px"><button class="primary" id="rGo">⬆ Start render</button>
          <button id="rQueue" title="Add this render to the background queue">➕ Add to queue</button></div>
        <div class="alert">The renderer reads the linked editor timeline, so any manual edit you made in the editor is included. Queued renders run one at a time and survive a page reload.</div>
      </div>
      <div class="card"><h3>Previous outputs</h3>
        ${outputs.length ? `<table class="tbl"><tr><th>File</th><th>Format</th><th>Size</th><th>Date</th></tr>
          ${outputs.slice().reverse().map((o) => `<tr><td><a href="${esc(o.url)}" target="_blank" rel="noopener">${esc((o.file || '').split(/[\\\\/]/).pop() || 'output')}</a></td>
          <td>${esc(o.format || '')}</td><td>${bytes(o.size)}</td><td>${esc(fmtDate(o.at))}</td></tr>`).join('')}</table>`
          : '<div class="hint">No renders yet.</div>'}
      </div>
    </div>` : '<div class="alert">This project has no editor timeline yet. Build or assemble it first.</div>'}`;
  const go = $('#rGo'); if (go) go.addEventListener('click', async () => {
    go.disabled = true;
    try {
      const r = await api(`/projects/${p.id}/render`, { method: 'POST', body: {
        format: $('#rFormat').value, quality: $('#rQuality').value, encoder: $('#rEncoder').value, filename: $('#rName').value,
      } });
      watchJob(jobIdFrom(r));
    } catch (e) { toast(e.message, true); go.disabled = false; }
  });
  const q = $('#rQueue'); if (q) q.addEventListener('click', async () => {
    q.disabled = true;
    try {
      await api(`/projects/${p.id}/queue`, { method: 'POST', body: {
        format: $('#rFormat').value, quality: $('#rQuality').value, encoder: $('#rEncoder').value, filename: $('#rName').value,
      } });
      toast('Added to render queue');
    } catch (e) { toast(e.message, true); }
    finally { q.disabled = false; }
  });
  if (p.editor_pid) {
    main.insertAdjacentHTML('beforeend', await versionsCardHtml(p.id));
    bindVersions(p.id, async () => { await refreshProject(); render(); });
  }
}

/* ---------------------------------------------------------------- history */
async function secHistory() {
  const d = await api('/jobs');
  const jobs = d.jobs || [];
  main.innerHTML = `
    ${head('🕘 Job History', 'Persistent history of expensive work. Live progress comes from the same in-memory registry the editor uses.',
      `<button id="hRefresh">↻ Refresh</button>`)}
    <div class="card flush"><div class="card-body">
      ${jobs.length ? `<div class="table-wrap"><table class="tbl"><tr><th>Job</th><th>Project</th><th>Kind</th><th>Status</th><th>Progress</th><th>Created</th><th></th></tr>
        ${jobs.map((j) => `<tr><td class="mono">${esc(j.id)}</td><td>${esc(j.project || '—')}</td><td>${esc(j.kind || '')}</td>
          <td>${statusBadge(j.status)}${j.error ? `<div class="hint">${esc(j.error)}</div>` : ''}</td>
          <td>${Math.round((j.progress || 0) * 100)}%</td><td>${esc(fmtDate(j.created))}</td>
          <td>${['running', 'queued'].includes(j.status) ? `<button class="small danger" data-canceljob="${esc(j.id)}">Cancel</button>` : ''}</td></tr>`).join('')}
      </table></div>` : '<div class="empty"><span class="big">🕘</span>No jobs yet.</div>'}
    </div></div>`;
  $('#hRefresh').addEventListener('click', render);
  $$('[data-canceljob]').forEach((b) => b.addEventListener('click', async () => {
    try { await api('/jobs/' + encodeURIComponent(b.dataset.canceljob) + '/cancel', { method: 'POST' }); toast('Cancel requested'); render(); }
    catch (e) { toast(e.message, true); }
  }));
}

/* ---------------------------------------------------------------- providers */
async function secProviders() {
  const d = await api('/providers');
  S.providers = d;
  const cats = d.categories || [];
  const provs = d.providers || [];
  main.innerHTML = `
    ${head('🔌 AI Providers', 'Only adapters implemented in this repository are listed. Keys are encrypted on disk and never returned to the browser.',
      `<button data-goto="settings">Settings</button>`)}
    <div class="alert">A provider that is unavailable or needs a key is reported honestly. The studio will not fabricate a script, translation, voice or image.</div>
    ${cats.map((c) => {
      const rows = provs.filter((p) => p.category === c.id);
      if (!rows.length) return '';
      return `<div class="card"><h3>${esc(c.icon || '')} ${esc(c.name)} <span class="hint">${rows.length}</span></h3>
        <div class="prov">${rows.map((p) => `
          <div class="card" data-prov="${esc(p.id)}">
            <h4>${esc(p.name)} <span class="tag">${esc(p.kind)}</span> ${statusBadge(p.status)}</h4>
            <div class="desc">${esc(p.description || '')}</div>
            <div class="hint">${esc(p.note || '')}</div>
            <div class="row" style="margin-top:8px">
              <label class="inline"><input type="checkbox" data-prov-enabled ${p.enabled ? 'checked' : ''}> Enabled</label>
              <label class="inline"><input type="checkbox" data-prov-default ${p.default ? 'checked' : ''}> Default</label>
              <span class="spacer"></span><span class="hint">${esc((p.capabilities || []).join(', '))}</span>
            </div>
            <details ${p.requires_key ? 'open' : ''}><summary>Configuration</summary>
              ${Object.entries(p.config || {}).map(([k, v]) => `<label>${esc(k)}</label><input type="text" data-prov-cfg="${esc(k)}" value="${esc(v)}">`).join('')}
              ${p.requires_key ? `<label>API key ${p.has_key ? '(stored — leave blank to keep)' : '(required)'}</label>
                <input type="password" data-prov-key placeholder="${p.has_key ? '••••••••' : 'sk-…'}">` : ''}
            </details>
            <div class="row" style="margin-top:9px"><button class="primary small" data-prov-save>Save</button>
              <button class="small" data-prov-test>Test connection</button></div>
            <div class="hint" data-prov-out style="margin-top:6px"></div>
          </div>`).join('')}</div></div>`;
    }).join('')}`;
  $$('[data-prov]').forEach((card) => {
    const id = card.dataset.prov;
    card.querySelector('[data-prov-save]').addEventListener('click', async () => {
      const config = {};
      $$('[data-prov-cfg]', card).forEach((i) => { config[i.dataset.provCfg] = i.value; });
      const keyEl = card.querySelector('[data-prov-key]');
      const body = { enabled: card.querySelector('[data-prov-enabled]').checked, default: card.querySelector('[data-prov-default]').checked, config };
      if (keyEl && keyEl.value.trim()) body.api_key = keyEl.value.trim();
      try {
        await api('/providers/' + encodeURIComponent(id), { method: 'PATCH', body });
        toast('Provider saved'); await loadProviders(); render();
      } catch (e) { toast(e.message, true); }
    });
    card.querySelector('[data-prov-test]').addEventListener('click', async () => {
      const out = card.querySelector('[data-prov-out]');
      out.textContent = 'Testing…';
      try {
        const r = await api('/providers/' + encodeURIComponent(id) + '/test', { method: 'POST' });
        out.innerHTML = r.ok ? `<span style="color:var(--ok)">✅ ${esc(r.detail)} (${r.latency_ms} ms)</span>`
          : `<span style="color:var(--danger)">❌ ${esc(r.detail)}</span>`;
      } catch (e) { out.innerHTML = `<span style="color:var(--danger)">❌ ${esc(e.message)}</span>`; }
    });
  });
}

/* ---------------------------------------------------------------- settings */
async function secSettings() {
  const d = await api('/system');
  const st = d.settings || {};
  const usage = d.usage || {};
  main.innerHTML = `
    ${head('⚙️ Settings', 'Limits and defaults for AI Studio. Existing editor projects and resources are untouched.',
      `<button data-goto="providers">AI Providers</button>`)}
    <div class="two">
      <div class="card"><h3>Processing limits</h3>
        <div class="grid2">
          <div><label>Max upload (MB)</label><input type="number" id="stUpload" value="${esc(st.max_upload_mb)}" min="1"></div>
          <div><label>Max duration (seconds)</label><input type="number" id="stDuration" value="${esc(st.max_duration_s)}" min="60"></div>
        </div>
        <div class="grid2">
          <div><label>Max concurrent jobs</label><input type="number" id="stConcurrent" value="${esc(st.max_concurrent_jobs)}" min="1" max="8"></div>
          <div><label>Default resolution</label><select id="stResolution">
            ${['720p', '1080p', '1440p', '4k'].map((x) => `<option ${st.default_resolution === x ? 'selected' : ''}>${x}</option>`).join('')}
          </select></div>
        </div>
        <div class="grid2">
          <div><label>Render quality</label><select id="stQuality">
            ${['high', 'medium', 'low'].map((x) => `<option ${st.render_quality === x ? 'selected' : ''}>${x}</option>`).join('')}
          </select></div>
          <div><label>Allow 4K timelines</label><label class="inline"><input type="checkbox" id="st4k" ${st.allow_4k ? 'checked' : ''}> Enable</label></div>
        </div>
        <div class="row" style="margin-top:12px"><button class="primary" id="stSave">Save settings</button></div>
      </div>
      <div class="card"><h3>System</h3><div class="kv">
        <span class="k">Python</span><span>${esc(d.python)}</span>
        <span class="k">FFmpeg</span><span class="mono">${esc(d.ffmpeg || 'not found')}</span>
        <span class="k">Data root</span><span class="mono">${esc(d.root)}</span>
        <span class="k">Projects</span><span>${(d.counts || {}).projects || 0}</span>
        <span class="k">Editor projects</span><span>${(d.counts || {}).editor_projects || 0}</span>
        <span class="k">Live jobs</span><span>${d.jobs_live || 0}</span>
      </div>
      <h3 style="margin-top:16px">Storage</h3><div class="kv">
        ${Object.entries(d.storage || {}).map(([k, v]) => `<span class="k">${esc(k)}</span><span>${bytes(v)}</span>`).join('')}
      </div></div>
    </div>
    <div class="card"><h3>Usage counters</h3>
      ${Object.keys(usage).length ? `<div class="grid3">${Object.entries(usage).filter(([k]) => k !== 'updated').map(([k, v]) => `
        <div class="stat"><div class="k">${esc(k.replace(/_/g, ' '))}</div><div class="v" style="font-size:18px">${esc(typeof v === 'number' ? Math.round(v * 100) / 100 : v)}</div></div>`).join('')}</div>`
        : '<div class="hint">No usage recorded yet.</div>'}
    </div>
    <div class="card"><h3>Render queue <span class="spacer"></span><button class="small" id="qRefresh">↻ Refresh</button></h3>
      <div id="queueBody"><div class="hint">Loading…</div></div></div>
    <div class="alert warn">This is a local single-user studio: there is no authentication layer. Run it on 127.0.0.1 and do not expose the port to the internet.</div>`;
  await fillQueue('#queueBody');
  $('#qRefresh').addEventListener('click', () => fillQueue('#queueBody'));
  $('#stSave').addEventListener('click', async () => {
    try {
      await api('/system/settings', { method: 'PATCH', body: {
        max_upload_mb: Number($('#stUpload').value) || 2048,
        max_duration_s: Number($('#stDuration').value) || 7200,
        max_concurrent_jobs: Number($('#stConcurrent').value) || 2,
        default_resolution: $('#stResolution').value,
        render_quality: $('#stQuality').value,
        allow_4k: $('#st4k').checked,
      } });
      toast('Settings saved'); render();
    } catch (e) { toast(e.message, true); }
  });
}

/* ================================================================== router */
const SECTIONS = {
  dashboard: secDashboard,
  projects: secProjects,
  story: secStory,
  website: secWebsite,
  autoedit: secAutoedit,
  dubbing: secDubbing,
  script: secScript,
  characters: secCharacters,
  voices: secVoices,
  storyboard: secStoryboard,
  media: secMedia,
  subtitles: secSubtitles,
  timeline: secTimeline,
  audio: secAudio,
  render: secRender,
  history: secHistory,
  providers: secProviders,
  settings: secSettings,
};

async function render() {
  const sec = (location.hash || '#dashboard').replace(/^#/, '') || 'dashboard';
  S.section = SECTIONS[sec] ? sec : 'dashboard';
  $$('#nav a').forEach((a) => a.classList.toggle('on', a.dataset.sec === S.section));
  try {
    await SECTIONS[S.section]();
  } catch (e) {
    console.error(e);
    main.innerHTML = `<div class="alert error"><b>Could not load this section.</b><br>${esc(e.message)}</div>
      <button onclick="location.reload()">Reload</button>`;
  }
}

function openProject(sid, sec) {
  selectProject(sid, false).then(() => {
    const target = '#' + (sec && SECTIONS[sec] ? sec : S.section);
    if (location.hash !== target) location.hash = target; else render();
  }).catch((e) => toast(e.message, true));
}

function bindChrome() {
  document.getElementById('projectSelect').addEventListener('change', (e) => {
    const sid = e.target.value;
    if (!sid) { selectProject(null); return; }
    openProject(sid, S.section);
  });
  document.getElementById('btnNewProject').addEventListener('click', newProjectDialog);
  document.getElementById('btnRefresh').addEventListener('click', async () => {
    await loadProjects(); await refreshProject(); await loadProviders(); render(); toast('Refreshed');
  });
  document.getElementById('jobCancel').addEventListener('click', async () => {
    if (!S.job) return;
    try { await api('/jobs/' + encodeURIComponent(S.job) + '/cancel', { method: 'POST' }); toast('Cancel requested'); }
    catch (e) { toast(e.message, true); }
  });
  main.addEventListener('click', (e) => {
    const go = e.target.closest('[data-goto]');
    if (go) { location.hash = '#' + go.dataset.goto; return; }
    const op = e.target.closest('[data-open]');
    if (op) openProject(op.dataset.open, op.dataset.sec || S.section);
  });
  window.addEventListener('hashchange', () => render());
}

async function boot() {
  bindChrome();
  await Promise.all([loadProjects(), loadProviders()]);
  try { await loadVoices(); } catch { /* provider may be offline */ }
  const q = new URLSearchParams(location.search).get('project') || localStorage.getItem('aistudio.last');
  let sid = null;
  if (q) {
    const byId = S.projects.find((p) => p.id === q);
    const byEditor = S.projects.find((p) => p.editor_pid === q);
    sid = (byId || byEditor || {}).id || null;
  }
  if (!sid && S.projects.length) sid = S.projects[0].id;
  if (sid) { try { await selectProject(sid, false); } catch { /* ignore */ } }
  if (!location.hash) location.hash = '#dashboard';
  await render();
  if (sid && q && !new URLSearchParams(location.search).get('project')) {
    history.replaceState(null, '', '?project=' + encodeURIComponent(sid) + location.hash);
  }
}

boot().catch((e) => {
  console.error(e);
  main.innerHTML = `<div class="alert error"><b>AI Studio failed to start.</b><br>${esc(e.message)}</div>`;
});
