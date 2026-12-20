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
  // FastAPI's own words for an address it does not know: this page is newer than the running server
  if ((res.status === 404 && data.detail === 'Not Found') || (res.status === 405 && data.detail === 'Method Not Allowed')) {
    throw new Error('Studio កំពុងរត់កូដចាស់។ សូមបិទ Studio ទាំងស្រុង រួចបើក start_studio.bat ម្តងទៀត។ (Restart Studio: the running server is older than this page)');
  }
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

function fmtSecs(s) {
  s = Math.max(0, Math.round(s));
  return s >= 60 ? `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s` : `${s}s`;
}

/* the job bar can be folded into the ⏳ chip in the top bar (remembered), and shown again from it */
const jobBarHidden = {
  get() { try { return localStorage.getItem('aistudio.jobbar.hidden') === '1'; } catch { return false; } },
  set(v) { try { localStorage.setItem('aistudio.jobbar.hidden', v ? '1' : '0'); } catch { /* private window */ } },
};
document.addEventListener('DOMContentLoaded', () => {
  const bar = document.getElementById('jobbar');
  const chip = document.getElementById('jobChip');
  const hide = document.getElementById('jobHide');
  if (hide) hide.onclick = () => { jobBarHidden.set(true); bar.classList.remove('on'); chip.classList.add('folded'); };
  if (chip) {
    chip.style.cursor = 'pointer';
    chip.onclick = () => {
      if (!S.job) return;
      const show = !bar.classList.contains('on');
      jobBarHidden.set(!show);
      bar.classList.toggle('on', show);
      chip.classList.toggle('folded', !show);
    };
  }
});

function showJob(j) {
  const bar = document.getElementById('jobbar');
  const chip = document.getElementById('jobChip');
  if (!j) { bar.classList.remove('on'); chip.classList.add('hidden'); return; }
  bar.classList.toggle('on', !jobBarHidden.get());
  chip.classList.toggle('folded', jobBarHidden.get());
  chip.title = jobBarHidden.get() ? 'Click to show the progress bar' : 'Click to hide the progress bar';
  const pct = Math.round((Number(j.progress) || 0) * 100);
  if (S.jobT0 == null || S.jobT0.id !== j.id) S.jobT0 = { id: j.id, t: Date.now() };
  const secs = (Date.now() - S.jobT0.t) / 1000;
  const p = Number(j.progress) || 0;
  const left = p >= 0.08 && p < 1 && secs >= 4 ? ` · ~${fmtSecs(secs / p * (1 - p))} left` : '';
  document.getElementById('jobText').textContent =
    `${pct}% · ${j.stage || j.kind || 'job'}${j.detail ? ' · ' + j.detail : ''} · ${fmtSecs(secs)}${left}${j.error ? ' · ' + j.error : ''}`;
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
      'Bionic (LM Studio) on this computer writes the script — local Qwen when Bionic is off. No API key required.');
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

/* ---------------------------------------------------------------- P0 helpers: caption style · fonts · voice samples */
/* Caption style (Contract 3). Effective style of a scene = {...CAP_DEFAULTS, ...settings.caption, ...scene.style}. */
const CAP_DEFAULTS = {
  font: 'Kantumruy Pro', size: null, color: '#ffffff', bold: true, letterSpacing: 0,
  outline: 4, outlineColor: '#000000', shadow: true,
  box: false, boxColor: '#000000', boxOpacity: 0.6, boxPad: 14,
  position: 'bottom', anim: 'karaoke', hlColor: '#ffd60a',
};
const CAP_KEYS = Object.keys(CAP_DEFAULTS);
const CAP_AUTO_SIZE = 56; // what "auto" looks like at 1080p, for the preview only
const CAP_ANIMS = [
  ['none', 'None · គ្មាន'], ['karaoke', 'Karaoke (fill as spoken)'], ['highlight', 'Highlight current word'],
  ['reveal', 'Reveal word by word'], ['revealhl', 'Reveal + highlight'], ['pop', 'Pop current word'], ['pill', 'Pill behind current word'],
];
const CAP_PRESETS = [
  { id: 'outline', name: 'Outline white', style: { color: '#ffffff', bold: true, letterSpacing: 0, outline: 4, outlineColor: '#000000', shadow: true, box: false, anim: 'none', position: 'bottom' } },
  { id: 'karaoke', name: 'Yellow karaoke', style: { color: '#ffffff', bold: true, letterSpacing: 0, outline: 4, outlineColor: '#000000', shadow: true, box: false, anim: 'karaoke', hlColor: '#ffd60a', position: 'bottom' } },
  { id: 'blackbox', name: 'Black box', style: { color: '#ffffff', bold: true, letterSpacing: 0, outline: 0, shadow: false, box: true, boxColor: '#000000', boxOpacity: 0.7, boxPad: 16, anim: 'none', position: 'bottom' } },
  { id: 'news', name: 'News bar (blue box)', style: { color: '#ffffff', bold: true, letterSpacing: 0.5, outline: 0, shadow: false, box: true, boxColor: '#0b3d91', boxOpacity: 0.92, boxPad: 18, anim: 'none', position: 'bottom' } },
  { id: 'minimal', name: 'Minimal', style: { color: '#ffffff', bold: false, letterSpacing: 0.5, outline: 0, shadow: true, box: false, anim: 'none', position: 'bottom' } },
];
const P0_ASPECT = { '16:9': [1920, 1080], '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350] };
const P0_SAMPLE = 'Hello 你好 សួស្តី! តើអ្នកសុខសប្បាយជាទេ?';
let P0_FONTS = null;
const P0_FACES = new Set();
let P0_UID = 0;
let P0_AUDIO = null;
const p0uid = (pre) => `${pre}${++P0_UID}_`;
const p0Hex = (v, d = '#000000') => (/^#[0-9a-f]{6}$/i.test(String(v || '')) ? String(v).toLowerCase() : d);
function p0Rgba(hex, a) {
  const n = parseInt(p0Hex(hex).slice(1), 16);
  const al = Number.isFinite(Number(a)) ? Math.max(0, Math.min(1, Number(a))) : 0.6;
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${al})`;
}
const p0Lum = (hex) => { const n = parseInt(p0Hex(hex).slice(1), 16); return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255; };

/* Word / grapheme segmentation that understands Khmer (no spaces between words). */
function p0Segs(text, granularity = 'word') {
  const t = String(text || '');
  try {
    if (window.Intl && Intl.Segmenter) {
      return [...new Intl.Segmenter('km', { granularity }).segment(t)].map((s) => ({ t: s.segment, w: granularity === 'grapheme' || !!s.isWordLike }));
    }
  } catch { /* fall back below */ }
  return t.split(/(\s+)/).filter(Boolean).map((x) => ({ t: x, w: /\S/.test(x) }));
}
/* Spoken-duration estimate, like aistudio/content.py estimate_duration but also right for mixed-language text. */
function p0Est(text, lang) {
  const t = String(text || '').trim();
  if (!t) return 0;
  // mixed Khmer / English / Chinese text: Khmer by syllables (~3 code points), other words at 2.4/s
  const syl = Math.floor((t.match(/[\u1780-\u17FF]/g) || []).length / 3);
  const words = t.replace(/[\u1780-\u17FF]+/g, ' ').split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  return Math.round(Math.max(1, syl / 2.6 + words / 2.4) * 100) / 100;
}
function p0Snip(text, n = 80) {
  const t = String(text || '').replace(/\s+/g, ' ').trim();
  if (!t) return '';
  const first = t.split(/(?<=[។៕.!?])\s*/)[0] || t;
  const g = p0Segs(first, 'grapheme');
  return g.length > n ? g.slice(0, n).map((x) => x.t).join('') + '…' : first;
}

/* Fonts from the main server: Khmer fonts first. Each chosen family is loaded once via @font-face. */
async function p0Fonts() {
  if (P0_FONTS) return P0_FONTS;
  try {
    const f = (await rawApi('/api/fonts')).fonts || {};
    P0_FONTS = Object.keys(f).map((name) => ({ name, khmer: !!(f[name] && f[name].khmer) }))
      .sort((a, b) => (Number(b.khmer) - Number(a.khmer)) || a.name.localeCompare(b.name));
  } catch { P0_FONTS = []; }
  return P0_FONTS;
}
function p0FontStack(name) {
  const n = String(name || '').replace(/["\\<>]/g, '');
  if (!n) return 'var(--font)';
  if (!P0_FACES.has(n) && (P0_FONTS || []).some((f) => f.name === n)) {
    P0_FACES.add(n);
    const st = document.createElement('style');
    st.textContent = `@font-face{font-family:"p0 ${n}";src:url("/api/fonts/file/${encodeURIComponent(n)}");font-display:swap}`;
    document.head.appendChild(st);
  }
  return `"p0 ${n}", "${n}", var(--font)`;
}

/* Project default caption style: built-in defaults ← old cap_style/cap_color settings ← settings.caption. */
function capProject(settings) {
  const s = settings || {};
  const legacy = {};
  if (s.cap_style === 'box') Object.assign(legacy, { box: true, outline: 0, shadow: false });
  if (s.cap_color) legacy.color = s.cap_color;
  if (s.cap_anim) legacy.anim = s.cap_anim;
  if (s.hl_color) legacy.hlColor = s.hl_color;
  const cap = s.caption && typeof s.caption === 'object' ? s.caption : {};
  return { ...CAP_DEFAULTS, ...legacy, ...capClean(cap) };
}
function capClean(st) {
  const o = {};
  CAP_KEYS.forEach((k) => { if (st && st[k] !== undefined) o[k] = st[k]; });
  return o;
}
/* Only the keys of `full` that differ from `base` (what a scene override stores). */
function capDiff(full, base) {
  const o = {};
  CAP_KEYS.forEach((k) => {
    const a = full[k]; const b = base[k];
    const same = (typeof a === 'number' && typeof b === 'number') ? Math.abs(a - b) < 1e-6 : a === b;
    if (!same && a !== undefined) o[k] = a;
  });
  return o;
}

/* Live caption preview: renders `text` in a simulated video frame, scaled exactly like the renderer
   (size is px at 1080p, scaled by min(W,H)/1080, then by preview width / W). */
const P0_RO = ('ResizeObserver' in window) ? new ResizeObserver((ents) => ents.forEach((e) => p0Draw(e.target))) : null;
function capPreview(frame, st, text, aspect, zoom = 1) {
  if (!frame) return;
  frame._p0 = { st, text, aspect, zoom };
  if (P0_RO && !frame._p0obs) { P0_RO.observe(frame); frame._p0obs = true; }
  p0Draw(frame);
}
/* Match the video render: letter spacing would tear Khmer (and other joined scripts) apart, so
   for those it widens the gaps between words instead, and tighter spacing is ignored. */
const P0_JOINED = /[\u0600-\u06ff\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u19e0-\u19ff]/;
function p0Spacing(ls, text, px) {
  if (!ls) return '';
  if (!P0_JOINED.test(text)) return `letter-spacing:${px(ls)}`;
  return ls > 0 ? `word-spacing:${px(ls * 3)}` : '';
}
function p0Draw(frame) {
  const d = frame._p0;
  if (!d) return;
  const [W, H] = P0_ASPECT[d.aspect] || P0_ASPECT['16:9'];
  frame.style.aspectRatio = `${W} / ${H}`;
  frame.classList.toggle('tall', H > W);
  const k = (frame.clientWidth || 0) / W;
  if (!k) return;
  const st = { ...CAP_DEFAULTS, ...d.st };
  const u = k * (Math.min(W, H) / 1080) * (d.zoom || 1);
  const px = (v) => `${Math.round(v * u * 100) / 100}px`;
  const size = Number(st.size) > 0 ? Number(st.size) : CAP_AUTO_SIZE;
  const segs = p0Segs(d.text || P0_SAMPLE);
  const wl = segs.map((s, i) => (s.w ? i : -1)).filter((i) => i >= 0);
  const cur = wl.length ? wl[Math.min(wl.length - 1, Math.floor(wl.length * 0.4))] : -1;
  const hl = p0Hex(st.hlColor, CAP_DEFAULTS.hlColor);
  const words = segs.map((s, i) => {
    let css = '';
    let cls = 'p0-cap-w';
    if (st.anim === 'karaoke' && i <= cur) css = `color:${hl}`;
    else if ((st.anim === 'highlight' || st.anim === 'revealhl') && i === cur) css = `color:${hl}`;
    if ((st.anim === 'reveal' || st.anim === 'revealhl') && i > cur) css += ';opacity:0';
    if (st.anim === 'pop' && i === cur) cls += ' pop';
    if (st.anim === 'pill' && i === cur) css = `background:${hl};color:${p0Lum(hl) > 0.6 ? '#000' : '#fff'};border-radius:.35em;padding:0 .15em`;
    return `<span class="${cls}" style="${css}">${esc(s.t)}</span>`;
  }).join('');
  const ol = Number(st.outline) || 0;
  const txt = [
    `font-family:${p0FontStack(st.font)}`, `font-size:${px(size)}`, `font-weight:${st.bold ? 700 : 400}`,
    p0Spacing(Number(st.letterSpacing) || 0, d.text || P0_SAMPLE, px), `color:${p0Hex(st.color, '#ffffff')}`,
    ol > 0 ? `-webkit-text-stroke:${px(ol * 2)} ${p0Hex(st.outlineColor)};paint-order:stroke fill` : '',
    st.shadow ? `text-shadow:${px(2)} ${px(3)} ${px(5)} rgba(0,0,0,.8)` : '',
    st.box ? `background:${p0Rgba(st.boxColor, st.boxOpacity)};padding:${px(Number(st.boxPad) || 0)};border-radius:${px(6)}` : '',
  ].filter(Boolean).join(';');
  const pos = ['top', 'middle', 'bottom'].includes(st.position) ? st.position : 'bottom';
  frame.innerHTML = `<div class="p0-cap-pos ${pos}"><div class="p0-cap-line" style="line-height:${st.box ? 1.75 : 1.5}"><span class="p0-cap-txt" style="${esc(txt)}">${words}</span></div></div>`;
}

/* The reusable caption-style form (project default and per-scene override).
   onChange(fullStyle) fires on every edit; returns {get(), set(style)}. */
function captionStyleForm(container, value, onChange, opts = {}) {
  const u = p0uid('cf');
  let cur = { ...CAP_DEFAULTS, ...(value || {}) };
  const fonts = P0_FONTS || [];
  const kh = fonts.filter((f) => f.khmer);
  const other = fonts.filter((f) => !f.khmer);
  const fo = (list) => list.map((f) => `<option value="${esc(f.name)}">${esc(f.name)}</option>`).join('');
  const missing = cur.font && !fonts.some((f) => f.name === cur.font)
    ? `<option value="${esc(cur.font)}">${esc(cur.font)} (not installed)</option>` : '';
  const color = (k, label) => `<div class="p0-f"><label for="${u}${k}">${label}</label>
      <div class="p0-color"><input type="color" id="${u}${k}" data-k="${k}"><code data-hex="${k}"></code></div></div>`;
  const range = (k, label, min, max, step) => `<div class="p0-f"><label for="${u}${k}">${label}<output data-out="${k}"></output></label>
      <input type="range" id="${u}${k}" data-k="${k}" min="${min}" max="${max}" step="${step}"></div>`;
  container.innerHTML = `
    <div class="p0-capform ${opts.compact ? 'compact' : ''}">
      <div class="p0-presets" role="group" aria-label="Caption presets · គំរូរចនាប័ទ្ម">
        ${CAP_PRESETS.map((p) => `<button type="button" class="p0-swatch" data-preset="${p.id}" aria-pressed="false" title="Apply “${esc(p.name)}”">
          <span class="p0-cap-frame" data-swatch="${p.id}" aria-hidden="true"></span><span class="nm">${esc(p.name)}</span></button>`).join('')}
      </div>
      <div class="p0-fsets">
        <fieldset class="p0-fs"><legend>Text · អក្សរ</legend>
          <div class="p0-f"><label for="${u}font">Font · ពុម្ពអក្សរ</label>
            <select id="${u}font" data-k="font">${missing}${kh.length ? `<optgroup label="Khmer fonts · ពុម្ពខ្មែរ">${fo(kh)}</optgroup>` : ''}${other.length ? `<optgroup label="Other fonts">${fo(other)}</optgroup>` : ''}${!fonts.length && !missing ? `<option value="${esc(cur.font)}">${esc(cur.font)}</option>` : ''}</select>
            <div class="p0-fontsample" data-fontsample aria-hidden="true">Aa កខគឃង ស្រៈ 你好</div></div>
          <div class="p0-f"><label for="${u}size">Size · ទំហំ<output data-out="size"></output></label>
            <div class="p0-inline"><input type="range" id="${u}size" data-k="size" min="20" max="160" step="1">
            <label class="inline p0-chk"><input type="checkbox" data-auto="size"> Auto</label></div></div>
          ${range('letterSpacing', 'Letter spacing · គម្លាតអក្សរ', -4, 24, 0.5)}
          <div class="p0-pair">${color('color', 'Text color · ពណ៌អក្សរ')}
            <div class="p0-f"><span class="p0-lbl">Weight</span><label class="inline p0-chk"><input type="checkbox" data-k="bold"> <b>Bold</b> · ដិត</label></div></div>
        </fieldset>
        <fieldset class="p0-fs"><legend>Outline &amp; shadow · គែម</legend>
          ${range('outline', 'Outline width · កម្រាស់គែម', 0, 16, 0.5)}
          <div class="p0-pair">${color('outlineColor', 'Outline color')}
            <div class="p0-f"><span class="p0-lbl">Shadow · ស្រមោល</span><label class="inline p0-chk"><input type="checkbox" data-k="shadow"> Drop shadow</label></div></div>
        </fieldset>
        <fieldset class="p0-fs"><legend>Background box · ផ្ទៃខាងក្រោយ</legend>
          <label class="inline p0-chk" style="margin-top:8px"><input type="checkbox" data-k="box"> Show a box behind the text</label>
          <div class="p0-boxopts">
            ${color('boxColor', 'Box color · ពណ៌ផ្ទៃ')}
            ${range('boxOpacity', 'Opacity · ភាពស្រអាប់', 0, 1, 0.05)}
            ${range('boxPad', 'Padding · គម្លាតខាងក្នុង', 0, 60, 1)}
          </div>
        </fieldset>
        <fieldset class="p0-fs"><legend>Position &amp; motion · ទីតាំង</legend>
          <span class="p0-lbl" id="${u}posl">Position · ទីតាំង</span>
          <div class="p0-seg" role="radiogroup" aria-labelledby="${u}posl">
            ${[['top', 'Top · លើ'], ['middle', 'Middle · កណ្ដាល'], ['bottom', 'Bottom · ក្រោម']].map(([v, l]) =>
              `<label><input type="radio" name="${u}pos" value="${v}" data-k="position"><span>${l}</span></label>`).join('')}
          </div>
          <div class="p0-f"><label for="${u}anim">Animation · ចលនា</label>
            <select id="${u}anim" data-k="anim">${CAP_ANIMS.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}</select></div>
          ${color('hlColor', 'Highlight color · ពណ៌បន្លិច')}
        </fieldset>
      </div>
      <div class="p0-capfoot"><button type="button" class="small" data-capreset>↺ ${esc(opts.resetLabel || 'Reset to defaults')}</button></div>
    </div>`;
  const root = container.firstElementChild;
  const outFmt = {
    size: (v) => (v == null ? 'Auto' : `${v}px`), letterSpacing: (v) => `${v}px`, outline: (v) => `${v}px`,
    boxOpacity: (v) => `${Math.round(Number(v) * 100)}%`, boxPad: (v) => `${v}px`,
  };
  const fill = () => {
    $$('[data-k]', root).forEach((el) => {
      const k = el.dataset.k; const v = cur[k];
      if (el.type === 'checkbox') el.checked = !!v;
      else if (el.type === 'radio') el.checked = el.value === v;
      else if (k === 'size') { el.value = v == null ? CAP_AUTO_SIZE : v; el.disabled = v == null; }
      else if (el.type === 'color') el.value = p0Hex(v, CAP_DEFAULTS[k]);
      else el.value = v ?? '';
    });
    $('[data-auto=size]', root).checked = cur.size == null;
    $$('[data-out]', root).forEach((o) => { o.textContent = outFmt[o.dataset.out](cur[o.dataset.out]); });
    $$('[data-hex]', root).forEach((c) => { c.textContent = p0Hex(cur[c.dataset.hex], CAP_DEFAULTS[c.dataset.hex]); });
    const bx = $('.p0-boxopts', root);
    bx.classList.toggle('off', !cur.box);
    $$('input', bx).forEach((el) => { el.disabled = !cur.box; });
    $('[data-fontsample]', root).style.fontFamily = p0FontStack(cur.font);
    $('[data-fontsample]', root).style.fontWeight = cur.bold ? 700 : 400;
    $$('[data-preset]', root).forEach((b) => {
      const pr = CAP_PRESETS.find((x) => x.id === b.dataset.preset);
      b.setAttribute('aria-pressed', String(Object.keys(pr.style).every((k) => cur[k] === pr.style[k])));
    });
  };
  const emit = () => { fill(); onChange({ ...cur }); };
  const onEdit = (e) => {
    const el = e.target;
    if (el.dataset.auto === 'size') {
      const next = el.checked ? null : (Number($(`#${u}size`).value) || CAP_AUTO_SIZE);
      if (next === cur.size) return;
      cur.size = next; emit(); return;
    }
    const k = el.dataset.k;
    if (!k) return;
    let v;
    if (el.type === 'checkbox') v = el.checked;
    else if (el.type === 'radio') { if (!el.checked) return; v = el.value; }
    else if (el.type === 'range' || el.type === 'number') v = Number(el.value);
    else v = el.value;
    if (cur[k] === v) return;
    cur[k] = v; emit();
  };
  root.addEventListener('input', onEdit);
  root.addEventListener('change', onEdit);
  root.addEventListener('click', (e) => {
    const pb = e.target.closest('.p0-swatch[data-preset]');
    const pr = pb && root.contains(pb) && CAP_PRESETS.find((x) => x.id === pb.dataset.preset);
    if (pr) { cur = { ...cur, ...pr.style }; emit(); return; }
    if (e.target.closest('[data-capreset]')) { cur = { ...CAP_DEFAULTS, ...(opts.resetTo || {}) }; emit(); }
  });
  const drawSwatches = () => $$('[data-swatch]', root).forEach((fr) => {
    const pr = CAP_PRESETS.find((x) => x.id === fr.dataset.swatch);
    capPreview(fr, { ...CAP_DEFAULTS, font: cur.font, ...pr.style, size: 62 }, 'Aa ក 字', '16:9', 4.2);
  });
  fill();
  drawSwatches();
  return {
    get: () => ({ ...cur }),
    set: (v) => { const f = cur.font; cur = { ...CAP_DEFAULTS, ...(v || {}) }; fill(); if (f !== cur.font) drawSwatches(); },
  };
}

/* Voices: label, options and the one-at-a-time sample player (main server /api/voices/{id}/sample). */
const p0VoiceLabel = (v) => [v.name || v.id, v.gender, v.age].filter(Boolean).join(' · ');
function p0VoiceOptions(selected) {
  const known = S.voices.some((v) => v.id === selected);
  return `<option value="">— select voice · ជ្រើសសំឡេង —</option>`
    + (selected && !known ? `<option value="${esc(selected)}" selected>${esc(selected)} (not in library)</option>` : '')
    + S.voices.map((v) => `<option value="${esc(v.id)}" ${v.id === selected ? 'selected' : ''}>${esc(p0VoiceLabel(v))}${v.locked ? ' ♪' : ''}</option>`).join('');
}
function p0StopSample() {
  const a = P0_AUDIO;
  if (!a) return;
  P0_AUDIO = null;
  a.pause();
  if (a._btn) { a._btn.classList.remove('playing'); a._btn.textContent = a._btn.dataset.label || '▶ Preview'; a._btn.setAttribute('aria-pressed', 'false'); }
}
function p0PlaySample(vid, btn) {
  const same = P0_AUDIO && P0_AUDIO._vid === vid;
  p0StopSample();
  if (same) return;
  if (!vid) { toast('Choose a voice first · សូមជ្រើសសំឡេង', true); return; }
  const v = S.voices.find((x) => x.id === vid);
  if (v && v.locked === false) { toast(`“${v.name || vid}” has no sample yet — lock one in the Timeline Editor's Voice Studio. (មិនទាន់មានសំឡេងគំរូ)`, true); return; }
  const a = new Audio(`/api/voices/${encodeURIComponent(vid)}/sample?v=${(v && v.sample_v) || 0}`);
  a._vid = vid; a._btn = btn || null;
  P0_AUDIO = a;
  if (btn) { btn.dataset.label = btn.dataset.label || btn.textContent; btn.textContent = '■ Stop'; btn.classList.add('playing'); btn.setAttribute('aria-pressed', 'true'); }
  a.addEventListener('ended', () => { if (P0_AUDIO === a) p0StopSample(); });
  a.addEventListener('error', () => { if (P0_AUDIO === a) { p0StopSample(); toast('No sample for this voice yet (មិនទាន់មានសំឡេងគំរូ)', true); } });
  a.play().catch(() => { /* the error event reports it */ });
}

/* Initials avatar, tinted per name with hue-rotate of the theme accent (no fixed colours). */
function p0Avatar(name, cls = '') {
  const n = String(name || '').trim() || '?';
  const parts = n.split(/\s+/).filter(Boolean);
  const g = (s) => (p0Segs(s, 'grapheme')[0] || { t: '?' }).t;
  const ini = parts.length > 1 ? g(parts[0]) + g(parts[1]) : p0Segs(n, 'grapheme').slice(0, /[\u1780-\u17FF]/.test(n) ? 1 : 2).map((x) => x.t).join('');
  let h = 0;
  for (const ch of n) h = (h * 31 + ch.codePointAt(0)) % 360;
  return `<span class="p0-avatar ${cls}" style="--hue:${h}deg" aria-hidden="true">${esc(ini.toUpperCase())}</span>`;
}

/* ---------------------------------------------------------------- script */
async function secScript() {
  if (!S.project || !['story', 'website'].includes(S.project.type)) {
    return flowPicker('story', '✍️ Script', 'Open a Story project to edit its scenes.', 'Script editing belongs to Story → Video.');
  }
  const p = S.project;
  const sid = p.id;
  const settings = p.settings || {};
  const aspect = settings.aspect || '16:9';
  const lang = p.target_lang || 'km';
  const work = ((p.script && p.script.scenes) || []).map((s) => {
    const c = { ...s };
    if (s.style && typeof s.style === 'object') c.style = capClean(s.style); else delete c.style;
    return c;
  });
  await p0Fonts();
  let projCap = capProject(settings);
  // a scene is "custom" when it overrides at least one key (the server keeps style: {} on every scene)
  const customSet = new WeakSet(work.filter((s) => s.style && Object.keys(s.style).length));
  const isCustom = (s) => customSet.has(s);
  const totalDur = () => work.reduce((a, s) => a + (Number(s.duration) || 0), 0);
  const opts = (list, v) => (v && !list.includes(v) ? [v, ...list] : list)
    .map((x) => `<option value="${esc(x)}" ${x === v ? 'selected' : ''}>${esc(x)}</option>`).join('');
  const CAMS = ['wide shot', 'medium shot', 'close-up', 'extreme close-up', 'over the shoulder', 'aerial', 'low angle', 'high angle', 'point of view'];
  const MOVES = ['static', 'slow push in', 'slow pull out', 'pan left', 'pan right', 'tilt up', 'tilt down', 'tracking', 'handheld'];
  const EMOS = ['neutral', 'happy', 'joyful', 'calm', 'hopeful', 'sad', 'tense', 'dramatic', 'mysterious', 'exciting', 'romantic', 'angry', 'scary'];
  const TRANS = ['dissolve', 'cut', 'fade', 'fade to black', 'slide', 'wipe', 'zoom'];
  const counts = (t) => ({ chars: p0Segs(t, 'grapheme').length, words: p0Segs(t).filter((x) => x.w).length });
  const counterHtml = (s) => { const c = counts(s.text || ''); return `<b>${c.words}</b> words · <b>${c.chars}</b> chars · ≈ <b>${fmtDur(p0Est(s.text, lang))}</b>`; };
  const styleInfo = (s) => (isCustom(s)
    ? `<span class="p0-tag acc">${Object.keys(s.style).length} custom setting(s)</span>`
    : '<span class="hint">Uses the project caption style</span>');
  const sceneHtml = (s, i) => `
    <article class="p0-scene" id="p0sc${i}" data-scene="${i}" aria-label="Scene ${i + 1}">
      <header class="p0-scene-h">
        <span class="p0-num" aria-hidden="true">${i + 1}</span>
        <div class="p0-title-f"><label class="p0-sr" for="scT${i}">Scene ${i + 1} title</label>
          <input class="p0-title" id="scT${i}" data-f="title" type="text" value="${esc(s.title || '')}" placeholder="Scene title · ចំណងជើង"></div>
        <div class="p0-acts">
          <button class="small" data-sc="split" data-i="${i}" title="Split this scene at the middle sentence">✂ Split</button>
          <button class="small" data-sc="merge" data-i="${i}" ${i >= work.length - 1 ? 'disabled' : ''} title="Merge with the next scene">⤓ Merge next</button>
          <button class="small" data-sc="dup" data-i="${i}" title="Duplicate scene">⧉ Duplicate</button>
          <button class="small p0-x" data-sc="del" data-i="${i}" title="Delete scene" aria-label="Delete scene ${i + 1}">✕ Delete</button>
        </div>
      </header>
      <div class="p0-scene-b">
        <div class="p0-f"><label for="scN${i}">Narration · អត្ថបទអាន<span class="p0-counter" data-count="${i}">${counterHtml(s)}</span></label>
          <textarea class="p0-narr" id="scN${i}" data-f="text" rows="4" placeholder="What the narrator says in this scene…">${esc(s.text || '')}</textarea></div>
        <div class="p0-f"><label for="scV${i}">Visual prompt · ការពិពណ៌នារូបភាព</label>
          <textarea id="scV${i}" data-f="visual" rows="2" placeholder="What the viewer should see">${esc(s.visual || s.image_prompt || '')}</textarea></div>
        <div class="p0-grid4">
          <div class="p0-f"><label for="scC${i}">Camera · កាមេរ៉ា</label><select id="scC${i}" data-f="camera">${opts(CAMS, s.camera)}</select></div>
          <div class="p0-f"><label for="scM${i}">Movement · ចលនា</label><select id="scM${i}" data-f="movement">${opts(MOVES, s.movement)}</select></div>
          <div class="p0-f"><label for="scE${i}">Emotion · អារម្មណ៍</label><select id="scE${i}" data-f="emotion">${opts(EMOS, s.emotion)}</select></div>
          <div class="p0-f"><label for="scX${i}">Transition · ការផ្លាស់ប្ដូរ</label><select id="scX${i}" data-f="transition">${opts(TRANS, s.transition)}</select></div>
        </div>
      </div>
      <div class="p0-style-row">
        <span class="p0-lbl" id="scSL${i}">🎨 Caption style</span>
        <div class="p0-seg" role="radiogroup" aria-labelledby="scSL${i}">
          <label><input type="radio" name="scS${i}" value="project" data-stmode="${i}" ${isCustom(s) ? '' : 'checked'}><span>Use project style</span></label>
          <label><input type="radio" name="scS${i}" value="custom" data-stmode="${i}" ${isCustom(s) ? 'checked' : ''}><span>Custom for this scene</span></label>
        </div>
        <span data-stinfo="${i}">${styleInfo(s)}</span>
      </div>
      <div class="p0-scene-style" data-stbox="${i}" ${isCustom(s) ? '' : 'hidden'}></div>
    </article>`;
  const capOpen = (() => { try { return localStorage.getItem('aistudio.p0.capOpen') !== '0'; } catch { return true; } })();
  main.innerHTML = `
    ${head(`✍️ Script — ${esc(p.title)}`, 'Write the narration, plan each shot and style the captions burned into the video. Changes save automatically. · កែអត្ថបទ រូបភាព និងអក្សររត់',
      `<button data-goto="${esc(p.type)}">← ${p.type === 'website' ? 'Website' : 'Story'}</button><button data-goto="characters">Characters →</button>`)}
    ${stagesHtml(p)}
    <section class="card p0-gen" aria-labelledby="p0GenH">
      <div class="p0-gen-row">
        <div class="p0-gen-t"><h3 id="p0GenH">🤖 AI script generation</h3><span class="hint">Bionic (LM Studio) on this PC · no API key</span></div>
        <div class="p0-f grow"><label for="gTopic">Topic · ប្រធានបទ</label>
          <input id="gTopic" type="text" placeholder="e.g. The legend of Angkor Wat" value="${esc((p.script && p.script.topic) || '')}"></div>
        <div class="p0-f"><label for="gSeconds">Length (seconds)</label>
          <input id="gSeconds" type="number" value="${Number(settings.duration) || 60}" min="15" max="3600"></div>
        <button class="primary" id="gGo">✨ Generate</button>
      </div>
      <div class="hint">Generating replaces the current scene list after the job completes. Create a restore point first (below) if you need the old draft.</div>
    </section>
    <div class="p0-script" id="p0Script">
      <aside class="p0-nav" aria-label="Scene navigator">
        <div class="p0-nav-h"><b>Scenes · ឈុត</b><span class="hint" id="p0Tot"></span></div>
        <ol class="p0-nav-list" id="p0Nav"></ol>
        <div class="p0-nav-foot">
          <span id="autosaveState" class="hint" role="status" aria-live="polite">All changes saved</span>
          <div class="row"><button id="addScene" title="Add an empty scene at the end">＋ Scene</button>
            <button class="primary" id="saveScript" title="Save now (Ctrl+S)">💾 Save</button></div>
        </div>
      </aside>
      <div class="p0-main">
        <details class="card p0-capcard" id="p0Cap" ${capOpen ? 'open' : ''}>
          <summary><span class="p0-sum-t">🎨 Caption style · រចនាប័ទ្មអក្សររត់</span>
            <span class="hint">project default for every scene</span><span class="spacer"></span>
            <span class="hint" id="capState" role="status" aria-live="polite"></span></summary>
          <div class="p0-cap-layout">
            <div id="p0CapForm"></div>
            <div class="p0-cap-side">
              <div class="p0-cap-frame" id="p0CapPrev" role="img" aria-label="Live caption preview"></div>
              <label for="p0PrevScene">Preview text · អត្ថបទមើលជាមុន</label>
              <select id="p0PrevScene"></select>
              <div class="hint" style="margin-top:6px">Live preview, ${esc(aspect)}. Size is in px at 1080p and scales with the video.</div>
            </div>
          </div>
        </details>
        <div id="p0Scenes">${work.length ? work.map(sceneHtml).join('')
          : '<div class="p0-empty-sc"><span class="big">✍️</span>No scenes yet. Generate a script above, or add an empty scene with “＋ Scene”.</div>'}</div>
      </div>
    </div>
    <div id="p0Versions"></div>`;

  /* ---- navigator */
  const navItem = (s, i) => `
    <li class="p0-nav-it" data-nav="${i}">
      <button class="p0-nav-go" data-jump="${i}" aria-label="Go to scene ${i + 1}: ${esc(s.title || '')}">
        <span class="p0-num">${i + 1}</span>
        <span class="p0-nav-txt"><span class="t">${esc(s.title || 'Untitled scene')}</span>
          <span class="m">${fmtDur(s.duration)}${isCustom(s) ? ' <span class="p0-tag acc">custom style</span>' : ''}</span></span>
      </button>
      <span class="p0-nav-mv">
        <button data-mv="-1" data-i="${i}" ${i === 0 ? 'disabled' : ''} aria-label="Move scene ${i + 1} up" title="Move up">▲</button>
        <button data-mv="1" data-i="${i}" ${i >= work.length - 1 ? 'disabled' : ''} aria-label="Move scene ${i + 1} down" title="Move down">▼</button>
      </span>
    </li>`;
  const drawNav = () => {
    $('#p0Nav').innerHTML = work.map(navItem).join('') || '<li class="hint" style="padding:8px">No scenes</li>';
    $('#p0Tot').textContent = `${work.length} · ${fmtDur(totalDur())}`;
  };
  const updNav = (i) => {
    const li = $(`[data-nav="${i}"]`);
    if (!li) return;
    const s = work[i];
    $('.t', li).textContent = s.title || 'Untitled scene';
    $('.m', li).innerHTML = `${fmtDur(s.duration)}${isCustom(s) ? ' <span class="p0-tag acc">custom style</span>' : ''}`;
    $('#p0Tot').textContent = `${work.length} · ${fmtDur(totalDur())}`;
  };
  drawNav();

  /* ---- saving */
  const stateEl = $('#autosaveState');
  const setState = (t, err = false) => { stateEl.textContent = t; stateEl.classList.toggle('err', err); };
  let at;
  const save = async () => {
    clearTimeout(at);
    const d = await api(`/projects/${sid}/script`, { method: 'PUT', body: { title: p.title, scenes: work } });
    S.project = d;
    return d;
  };
  const autosave = () => {
    setState('● Unsaved — saving…');
    clearTimeout(at);
    at = setTimeout(async () => {
      try { await save(); setState('✓ Autosaved · ' + new Date().toLocaleTimeString()); }
      catch (e) { setState('Autosave failed', true); toast(e.message, true); }
    }, 1200);
  };
  const saveNow = async (msg = 'Script saved') => {
    setState('Saving…');
    try { await save(); setState('✓ Saved · ' + new Date().toLocaleTimeString()); toast(msg); return true; }
    catch (e) { setState('Save failed', true); toast(e.message, true); return false; }
  };

  /* ---- project caption style */
  const prevSel = $('#p0PrevScene');
  prevSel.innerHTML = `<option value="-1">Sample · ${esc(P0_SAMPLE)}</option>`
    + work.map((s, i) => `<option value="${i}" ${i === 0 ? 'selected' : ''}>Scene ${i + 1} · ${esc(p0Snip(s.title, 40))}</option>`).join('');
  const prevText = () => { const i = Number(prevSel.value); return i >= 0 && work[i] ? (p0Snip(work[i].text) || P0_SAMPLE) : P0_SAMPLE; };
  const drawCapPrev = () => capPreview($('#p0CapPrev'), projCap, prevText(), aspect);
  prevSel.addEventListener('change', drawCapPrev);
  const sceneForms = new Map();
  const drawScenePrev = (i) => {
    const box = $(`[data-stbox="${i}"]`);
    if (box) capPreview($('[data-stprev]', box), { ...projCap, ...(work[i].style || {}) }, p0Snip(work[i].text) || P0_SAMPLE, aspect);
  };
  let capT;
  const saveCap = async () => {
    try {
      const base = (S.project && S.project.id === sid ? S.project.settings : settings) || {};
      const d = await api(`/projects/${sid}`, { method: 'PATCH', body: { settings: { ...base, caption: capClean(projCap) } } });
      S.project = d;
      $('#capState').textContent = '✓ Saved · ' + new Date().toLocaleTimeString();
    } catch (e) { $('#capState').textContent = 'Save failed'; toast(e.message, true); }
  };
  captionStyleForm($('#p0CapForm'), projCap, (full) => {
    projCap = full;
    drawCapPrev();
    sceneForms.forEach((f, i) => { f.set({ ...projCap, ...(work[i].style || {}) }); drawScenePrev(i); });
    $('#capState').textContent = '● Saving…';
    clearTimeout(capT);
    capT = setTimeout(saveCap, 700);
  }, { resetTo: CAP_DEFAULTS, resetLabel: 'Reset to defaults' });
  drawCapPrev();
  $('#p0Cap').addEventListener('toggle', (e) => {
    try { localStorage.setItem('aistudio.p0.capOpen', e.target.open ? '1' : '0'); } catch { /* ignore */ }
    if (e.target.open) drawCapPrev();
  });

  /* ---- per-scene caption override */
  const openSceneStyle = (i) => {
    const box = $(`[data-stbox="${i}"]`);
    if (!box) return;
    box.hidden = false;
    if (sceneForms.has(i)) { drawScenePrev(i); return; }
    box.innerHTML = `<div class="p0-scene-style-in"><div><div class="p0-cap-frame" data-stprev role="img" aria-label="Scene ${i + 1} caption preview"></div>
      <div class="hint" style="margin-top:6px">Only the settings you change here are stored for this scene; everything else follows the project style.</div></div>
      <div data-stform></div></div>`;
    sceneForms.set(i, captionStyleForm($('[data-stform]', box), { ...projCap, ...(work[i].style || {}) }, (full) => {
      work[i].style = capDiff(full, projCap);
      drawScenePrev(i);
      $(`[data-stinfo="${i}"]`).innerHTML = styleInfo(work[i]);
      updNav(i);
      autosave();
    }, { compact: true, resetTo: projCap, resetLabel: 'Reset to project style' }));
    drawScenePrev(i);
  };
  work.forEach((s, i) => { if (isCustom(s)) openSceneStyle(i); });

  /* ---- scene field edits */
  const scenesEl = $('#p0Scenes');
  const onField = (e) => {
    const el = e.target;
    const f = el.dataset.f;
    const card = el.closest('[data-scene]');
    if (!f || !card) return;
    const i = Number(card.dataset.scene);
    if (work[i][f] === el.value) return;
    work[i][f] = el.value;
    if (f === 'text') {
      work[i].duration = p0Est(el.value, lang);
      $(`[data-count="${i}"]`).innerHTML = counterHtml(work[i]);
      if (Number(prevSel.value) === i) drawCapPrev();
      if (sceneForms.has(i)) drawScenePrev(i);
    }
    if (f === 'title' || f === 'text') updNav(i);
    autosave();
  };
  scenesEl.addEventListener('input', onField);
  scenesEl.addEventListener('change', (e) => {
    const r = e.target;
    if (r.dataset.stmode !== undefined) {
      const i = Number(r.dataset.stmode);
      if (r.value === 'custom') { work[i].style = work[i].style || {}; customSet.add(work[i]); openSceneStyle(i); }
      else {
        work[i].style = {};
        customSet.delete(work[i]);
        sceneForms.delete(i);
        const box = $(`[data-stbox="${i}"]`); box.hidden = true; box.innerHTML = '';
      }
      $(`[data-stinfo="${i}"]`).innerHTML = styleInfo(work[i]);
      updNav(i);
      autosave();
      return;
    }
    onField(e);
  });

  /* ---- scene actions (save first, so nothing is lost) */
  scenesEl.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-sc]');
    if (!btn) return;
    const i = Number(btn.dataset.i); const kind = btn.dataset.sc;
    if (kind === 'del' && !confirm(`Delete scene ${i + 1} “${work[i].title || ''}”? A restore point is kept.`)) return;
    btn.disabled = true;
    try {
      await save();
      if (kind === 'split') await api(`/projects/${sid}/scenes/${i}/split`, { method: 'POST', body: {} });
      else if (kind === 'merge') await api(`/projects/${sid}/scenes/${i}/merge`, { method: 'POST' });
      else if (kind === 'dup') await api(`/projects/${sid}/scenes/${i}/duplicate`, { method: 'POST' });
      else if (kind === 'del') await api(`/projects/${sid}/scenes/${i}`, { method: 'DELETE' });
      await refreshProject(); render();
    } catch (err) { toast(err.message, true); btn.disabled = false; }
  });

  /* ---- navigator: jump + reorder */
  const jump = (i) => {
    const card = $(`#p0sc${i}`);
    if (!card) return;
    card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    card.classList.remove('flash'); void card.offsetWidth; card.classList.add('flash');
    setTimeout(() => { const t = $(`#scN${i}`); if (t) t.focus({ preventScroll: true }); }, 350);
  };
  $('#p0Nav').addEventListener('click', async (e) => {
    const go = e.target.closest('[data-jump]');
    if (go) { jump(Number(go.dataset.jump)); return; }
    const mv = e.target.closest('[data-mv]');
    if (!mv) return;
    const i = Number(mv.dataset.i); const j = i + Number(mv.dataset.mv);
    if (j < 0 || j >= work.length) return;
    [work[i], work[j]] = [work[j], work[i]];
    work.forEach((s, k) => { s.num = k + 1; });
    if (await saveNow(`Scene moved to #${j + 1}`)) {
      await render();
      const b = $(`[data-mv="${mv.dataset.mv}"][data-i="${j}"]`);
      (b && !b.disabled ? b : $(`[data-jump="${j}"]`) || document.body).focus();
    }
  });
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((ents) => {
      ents.forEach((en) => {
        if (!en.isIntersecting) return;
        const i = en.target.dataset.scene;
        $$('.p0-nav-it').forEach((li) => li.classList.toggle('on', li.dataset.nav === i));
      });
    }, { root: main, rootMargin: '0px 0px -65% 0px' });
    $$('.p0-scene').forEach((c) => io.observe(c));
  }

  /* ---- toolbar buttons */
  $('#saveScript').addEventListener('click', async () => {
    if (await saveNow()) { await refreshProject(); render(); }
  });
  $('#addScene').addEventListener('click', async () => {
    work.push({ title: `Scene ${work.length + 1}`, text: '', visual: '' });
    if (await saveNow('Scene added')) {
      await refreshProject(); await render();
      const n = ((S.project && S.project.script && S.project.script.scenes) || []).length - 1;
      if (n >= 0) jump(n);
    }
  });
  $('#p0Script').addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveNow(); }
  });
  $('#gGo').addEventListener('click', async () => {
    const body = { topic: $('#gTopic').value.trim(), seconds: Number($('#gSeconds').value) || 60, tone: 'story', lang };
    if (!body.topic) { toast('Type a topic · សូមវាយប្រធានបទ', true); $('#gTopic').focus(); return; }
    try { const r = await api(`/projects/${sid}/script/generate`, { method: 'POST', body }); watchJob(jobIdFrom(r)); }
    catch (e) { toast(e.message, true); }
  });

  /* ---- restore points */
  const vbox = $('#p0Versions');
  const vhtml = await versionsCardHtml(sid);
  if (!vbox.isConnected) return;
  vbox.innerHTML = vhtml;
  bindVersions(sid, async () => { await refreshProject(); render(); });
}

/* ---------------------------------------------------------------- characters */
async function secCharacters() {
  if (!S.project || !['story', 'website'].includes(S.project.type)) {
    return flowPicker('story', '👥 Characters', 'Open a Story project to detect and edit characters.', 'Characters are detected from “Name: dialogue” lines and story text.');
  }
  const p = S.project;
  const sid = p.id;
  try { const vd = await api('/voices'); S.voices = vd.voices || []; S.presets = vd.presets || {}; }
  catch { await loadVoices(); }
  let work = (p.characters || []).map((c) => ({ ...c }));
  let dirty = false;
  const ROLES = ['narrator', 'main', 'supporting', 'extra', 'unspecified'];
  const GENDERS = ['female', 'male', 'neutral', 'unspecified'];
  const AGES = ['child', 'young_adult', 'adult', 'senior', 'unspecified'];
  const opts = (list, v) => (v && !list.includes(v) ? [v, ...list] : list)
    .map((x) => `<option value="${esc(x)}" ${x === v ? 'selected' : ''}>${esc(x.replace('_', ' '))}</option>`).join('');
  main.innerHTML = `
    ${head(`👥 Characters — ${esc(p.title)}`, 'Cast each character: name, role, look and the voice that reads their lines. Detection is a transparent heuristic from the script — review it. · តួអង្គ និងសំឡេង',
      `<button data-goto="script">← Script</button><button data-goto="voices">Voices →</button>`)}
    ${stagesHtml(p)}
    <div class="p0-toolbar" role="toolbar" aria-label="Character actions">
      <button id="detectChars">🔍 Detect from script</button>
      <button id="addChar">＋ Add character</button>
      <span class="hint" id="charCount"></span>
      <span class="spacer"></span>
      <span class="p0-dirty" id="charDirty" role="status" aria-live="polite"></span>
      <button class="primary" id="saveChars" title="Save (Ctrl+S)">💾 Save characters</button>
    </div>
    <div id="charGrid" class="p0-chars"></div>`;
  const grid = $('#charGrid');
  const setDirty = (v) => {
    dirty = v;
    const el = $('#charDirty');
    el.textContent = v ? '● Unsaved changes · មិនទាន់រក្សាទុក' : '✓ All changes saved';
    el.classList.toggle('on', v);
  };
  const voiceHint = (c) => {
    const v = S.voices.find((x) => x.id === c.voice);
    if (!c.voice) return { t: 'No voice — the narrator voice reads these lines.', warn: false };
    if (!v) return { t: 'This voice is not in the library.', warn: true };
    const mismatch = v.gender && ['female', 'male'].includes(c.gender) && v.gender !== c.gender;
    return { t: mismatch ? `Voice is ${v.gender}, character is ${c.gender}.` : (v.desc || v.note || (v.locked ? 'Sample available' : 'No sample yet')).slice(0, 90), warn: mismatch };
  };
  const card = (c, i) => {
    const vh = voiceHint(c);
    return `
    <article class="p0-char" data-char="${i}" aria-label="Character ${i + 1}">
      <header class="p0-char-h">
        <span data-av>${p0Avatar(c.name)}</span>
        <div class="p0-f grow"><label for="chN${i}">Name · ឈ្មោះ</label>
          <input id="chN${i}" data-cf="name" type="text" value="${esc(c.name || '')}" placeholder="Character name" maxlength="60"></div>
        <div class="p0-f"><label for="chR${i}">Role · តួនាទី</label><select class="p0-role" id="chR${i}" data-cf="role">${opts(ROLES, c.role || 'supporting')}</select></div>
        <button class="p0-x" data-rm="${i}" title="Remove character" aria-label="Remove character ${esc(c.name || i + 1)}">✕</button>
      </header>
      <div class="p0-grid3">
        <div class="p0-f"><label for="chG${i}">Gender · ភេទ</label><select id="chG${i}" data-cf="gender">${opts(GENDERS, c.gender || 'unspecified')}</select></div>
        <div class="p0-f"><label for="chA${i}">Age · អាយុ</label><select id="chA${i}" data-cf="age">${opts(AGES, c.age || 'adult')}</select></div>
        <div class="p0-f"><label for="chV${i}">Voice · សំឡេង</label>
          <div class="p0-voicepick"><select id="chV${i}" data-cf="voice">${p0VoiceOptions(c.voice)}</select>
            <button type="button" class="small" data-play="${i}" aria-pressed="false" title="Preview voice sample">▶ Preview</button></div>
          <div class="p0-vhint ${vh.warn ? 'warn' : ''}" data-vh="${i}">${esc(vh.t)}</div></div>
      </div>
      <div class="p0-f"><label for="chP${i}">Personality · បុគ្គលិកលក្ខណៈ</label>
        <input id="chP${i}" data-cf="personality" type="text" value="${esc(c.personality || '')}" placeholder="e.g. brave, curious, a little stubborn"></div>
      <div class="p0-f"><label for="chAp${i}">Appearance · រូបរាង</label>
        <textarea id="chAp${i}" data-cf="appearance" rows="2" placeholder="Face, hair, build — used for consistent storyboard images">${esc(c.appearance || '')}</textarea></div>
      <div class="p0-f"><label for="chC${i}">Clothing · សម្លៀកបំពាក់</label>
        <input id="chC${i}" data-cf="clothing" type="text" value="${esc(c.clothing || '')}" placeholder="e.g. white silk shirt, red krama"></div>
      <footer class="p0-char-foot"><span>💬 ${Number(c.lines) || 0} line(s)</span><span>🎬 scenes: ${esc((c.scenes || []).join(', ') || '—')}</span>
        ${c.id ? '' : '<span class="p0-tag acc">new</span>'}</footer>
    </article>`;
  };
  const draw = () => {
    grid.innerHTML = work.length ? work.map(card).join('')
      : '<div class="empty" style="grid-column:1/-1"><span class="big">👥</span>No characters yet. Detect them from the script or add one. · មិនទាន់មានតួអង្គ</div>';
    $('#charCount').textContent = `${work.length} character${work.length === 1 ? '' : 's'}`;
  };
  draw();
  setDirty(false);
  const onEdit = (e) => {
    const el = e.target; const f = el.dataset.cf;
    const row = el.closest('[data-char]');
    if (!f || !row) return;
    const i = Number(row.dataset.char);
    if (work[i][f] === el.value) return;
    work[i][f] = el.value;
    setDirty(true);
    if (f === 'name') $('[data-av]', row).innerHTML = p0Avatar(el.value);
    if (f === 'voice' || f === 'gender') {
      const vh = voiceHint(work[i]); const h = $(`[data-vh="${i}"]`);
      h.textContent = vh.t; h.classList.toggle('warn', vh.warn);
      if (f === 'voice') p0StopSample();
    }
  };
  grid.addEventListener('input', onEdit);
  grid.addEventListener('change', onEdit);
  grid.addEventListener('click', (e) => {
    const pl = e.target.closest('[data-play]');
    if (pl) { p0PlaySample(work[Number(pl.dataset.play)].voice, pl); return; }
    const rm = e.target.closest('[data-rm]');
    if (!rm) return;
    const i = Number(rm.dataset.rm);
    if (work[i].name && !confirm(`Remove “${work[i].name}”? It is deleted when you save.`)) return;
    p0StopSample();
    work.splice(i, 1);
    draw(); setDirty(true);
  });
  $('#addChar').addEventListener('click', () => {
    work.push({ name: '', role: 'supporting', gender: 'unspecified', age: 'adult', voice: '', personality: '', appearance: '', clothing: '', lines: 0, scenes: [] });
    draw(); setDirty(true);
    const i = work.length - 1;
    const row = $(`[data-char="${i}"]`);
    row.classList.add('new');
    row.scrollIntoView({ behavior: 'smooth', block: 'center' });
    $(`#chN${i}`).focus({ preventScroll: true });
  });
  const save = async () => {
    const unnamed = work.filter((c) => !String(c.name || '').trim()).length;
    if (unnamed && !confirm(`${unnamed} character(s) have no name and will not be saved. Continue?`)) return;
    const btn = $('#saveChars'); btn.disabled = true;
    try {
      const d = await api(`/projects/${sid}/characters`, { method: 'PUT', body: { characters: work } });
      S.project = d;
      work = (d.characters || []).map((c) => ({ ...c }));
      p0StopSample(); draw(); setDirty(false); toast('Characters saved · បានរក្សាទុក');
    } catch (e) { toast(e.message, true); }
    btn.disabled = false;
  };
  $('#saveChars').addEventListener('click', save);
  grid.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(); }
  });
  $('#detectChars').addEventListener('click', async () => {
    if (dirty && !confirm('Detect re-reads the script and replaces unsaved edits on this page. Continue?')) return;
    const btn = $('#detectChars'); btn.disabled = true;
    try { const d = await api(`/projects/${sid}/characters/detect`, { method: 'POST' }); S.project = d; toast('Characters detected'); render(); }
    catch (e) { toast(e.message, true); btn.disabled = false; }
  });
}

/* ---------------------------------------------------------------- voices */
const P0V = { q: '', gender: '', src: '', sample: false };
async function secVoices() {
  const d = await api('/voices');
  S.voices = d.voices || []; S.presets = d.presets || {};
  const prov = d.provider || {};
  const presets = d.presets || {};
  const presetNames = Array.isArray(presets) ? presets.map((x) => x.name || x.id || x) : Object.keys(presets);
  const voices = S.voices;
  const withSample = voices.filter((v) => v.locked).length;
  const mine = voices.filter((v) => v.builtin === false).length;
  const ok = prov.status === 'available';
  const chips = (key, list) => list.map(([v, l]) =>
    `<button type="button" class="p0-chip" data-chip="${key}" data-v="${v}" aria-pressed="${P0V[key] === v}">${l}</button>`).join('');
  main.innerHTML = `
    ${head('🎙 Voices', 'The Khmer voice library used for story narration, character lines and dubbing. Listen, filter and pick the project narrator. · បណ្ណាល័យសំឡេង',
      `<button data-goto="characters">👥 Characters</button><button data-goto="story">Story → Video</button><button data-goto="dubbing">Dubbing</button>`)}
    <div class="stat-grid">
      <div class="stat"><div class="k">Khmer TTS</div><div class="v" style="font-size:17px"><span class="p0-tag ${ok ? 'ok' : 'warn'}" style="font-size:13px;line-height:22px">${esc(prov.status || 'unknown')}</span></div><div class="s">${esc(prov.note || '')}</div></div>
      <div class="stat"><div class="k">Voices</div><div class="v">${voices.length}</div><div class="s">${voices.length - mine} built-in · ${mine} yours</div></div>
      <div class="stat"><div class="k">With sample ♪</div><div class="v">${withSample}</div><div class="s">locked samples sound the same every time</div></div>
      <div class="stat"><div class="k">Presets</div><div class="v">${presetNames.length}</div><div class="s">${esc(presetNames.slice(0, 4).join(', '))}</div></div>
    </div>
    <div id="p0Narr"></div>
    <div class="p0-vtools" role="search">
      <div class="p0-search"><label class="p0-sr" for="vq">Search voices</label>
        <input type="search" id="vq" placeholder="Search name, description or id… · ស្វែងរក" value="${esc(P0V.q)}"></div>
      <div class="p0-chips" role="group" aria-label="Gender filter"><span class="k">Gender</span>${chips('gender', [['', 'All'], ['female', '♀ Female'], ['male', '♂ Male']])}</div>
      <div class="p0-chips" role="group" aria-label="Source filter"><span class="k">Source</span>${chips('src', [['', 'All'], ['builtin', 'Built-in'], ['user', 'My voices']])}</div>
      <label class="inline p0-chk"><input type="checkbox" id="vSample" ${P0V.sample ? 'checked' : ''}> Has sample ♪</label>
      <span class="hint" id="vCount" role="status" aria-live="polite"></span>
    </div>
    <div id="vGrid" class="p0-voices"></div>
    ${ok ? '' : '<div class="alert warn" style="margin-top:14px">Khmer TTS is <b>unavailable</b>: install the missing local modules. The studio never pretends to generate audio.</div>'}
    <div class="hint" style="margin-top:12px">Create, clone or lock voice samples in the Timeline Editor's Voice Studio. ♪ = a locked sample is available to preview.</div>`;
  const narrator = () => (S.project && S.project.settings && S.project.settings.voice) || '';
  const drawNarr = () => {
    const box = $('#p0Narr');
    if (!S.project) {
      box.innerHTML = '<div class="p0-narrbar none">ℹ️ <span>Open a project (top bar) to choose its narrator voice from this library.</span></div>';
      return;
    }
    const v = voices.find((x) => x.id === narrator());
    box.innerHTML = `<div class="p0-narrbar ${v ? '' : 'none'}">${v ? p0Avatar(v.name, 'sm') : '🎙'}
      <div><div class="hint">Narrator of “${esc(S.project.title)}” · អ្នកអានគម្រោង</div>
      <b>${v ? esc(p0VoiceLabel(v)) : (narrator() ? esc(narrator()) + ' (not in library)' : 'not set')}</b></div>
      <span class="spacer"></span>${v ? `<button class="small" data-play-id="${esc(v.id)}" aria-pressed="false" ${v.locked ? '' : 'disabled'}>▶ Play</button>` : ''}</div>`;
  };
  const match = (v) => {
    const q = P0V.q.trim().toLowerCase();
    if (q && ![v.name, v.id, v.desc, v.note, v.gender, v.age].some((x) => String(x || '').toLowerCase().includes(q))) return false;
    if (P0V.gender && v.gender !== P0V.gender) return false;
    if (P0V.src === 'builtin' && v.builtin === false) return false;
    if (P0V.src === 'user' && v.builtin !== false) return false;
    if (P0V.sample && !v.locked) return false;
    return true;
  };
  const vcard = (v) => {
    const on = S.project && narrator() === v.id;
    return `<article class="p0-voice ${on ? 'on' : ''}" aria-label="${esc(v.name || v.id)}">
      <header>${p0Avatar(v.name || v.id)}<div><div class="t">${esc(v.name || v.id)}</div>
        <div class="p0-badges">${v.gender ? `<span class="p0-tag acc">${v.gender === 'female' ? '♀' : v.gender === 'male' ? '♂' : ''} ${esc(v.gender)}</span>` : ''}
          ${v.age ? `<span class="p0-tag">${esc(v.age)}</span>` : ''}
          <span class="p0-tag">${v.builtin === false ? 'mine' : 'built-in'}</span>
          ${v.locked ? '<span class="p0-tag ok">♪ sample</span>' : ''}</div></div></header>
      <p class="desc">${esc(v.desc || v.note || 'No description.')}</p>
      <code class="vid mono">${esc(v.id)}</code>
      <footer>
        <button class="small" data-play-id="${esc(v.id)}" aria-pressed="false" ${v.locked ? '' : 'disabled title="No sample yet — lock one in Voice Studio"'} aria-label="Play sample of ${esc(v.name || v.id)}">▶ Play</button>
        <span class="spacer"></span>
        ${S.project ? (on ? '<span class="p0-tag ok">✓ Project narrator</span>'
          : `<button class="small primary" data-narr="${esc(v.id)}">Use as project narrator</button>`) : ''}
      </footer>
    </article>`;
  };
  const draw = () => {
    const list = voices.filter(match);
    $('#vGrid').innerHTML = list.map(vcard).join('')
      || '<div class="empty" style="grid-column:1/-1"><span class="big">🔎</span>No voices match these filters.</div>';
    $('#vCount').textContent = `${list.length} of ${voices.length}`;
  };
  drawNarr(); draw();
  $('#vq').addEventListener('input', (e) => { P0V.q = e.target.value; draw(); });
  $('#vSample').addEventListener('change', (e) => { P0V.sample = e.target.checked; draw(); });
  main.querySelector('.p0-vtools').addEventListener('click', (e) => {
    const c = e.target.closest('[data-chip]');
    if (!c) return;
    P0V[c.dataset.chip] = c.dataset.v;
    $$(`[data-chip="${c.dataset.chip}"]`).forEach((b) => b.setAttribute('aria-pressed', String(b === c)));
    draw();
  });
  const onClick = async (e) => {
    const pl = e.target.closest('[data-play-id]');
    if (pl) { p0PlaySample(pl.dataset.playId, pl); return; }
    const nb = e.target.closest('[data-narr]');
    if (!nb || !S.project) return;
    nb.disabled = true;
    try {
      const dd = await api(`/projects/${encodeURIComponent(S.project.id)}`, { method: 'PATCH', body: { settings: { ...(S.project.settings || {}), voice: nb.dataset.narr } } });
      S.project = dd;
      const v = voices.find((x) => x.id === nb.dataset.narr);
      toast(`Narrator set to ${v ? v.name : nb.dataset.narr} · បានកំណត់អ្នកអាន`);
      p0StopSample(); drawNarr(); draw();
    } catch (err) { toast(err.message, true); nb.disabled = false; }
  };
  $('#vGrid').addEventListener('click', onClick);
  $('#p0Narr').addEventListener('click', onClick);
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
    ${head('⚙️ Settings', 'Appearance, limits and defaults for AI Studio. Existing editor projects and resources are untouched.',
      `<button data-goto="providers">AI Providers</button>`)}
    <div class="card" id="apCard"><div class="hint">Loading appearance…</div></div>
    <div class="two">
      <div class="card"><h3>Processing limits</h3>
        <div class="grid2">
          <div><label for="stUpload">Max upload (MB)</label><input type="number" id="stUpload" value="${esc(st.max_upload_mb)}" min="1"></div>
          <div><label for="stDuration">Max duration (seconds)</label><input type="number" id="stDuration" value="${esc(st.max_duration_s)}" min="60"></div>
        </div>
        <div class="grid2">
          <div><label for="stConcurrent">Max concurrent jobs</label><input type="number" id="stConcurrent" value="${esc(st.max_concurrent_jobs)}" min="1" max="8"></div>
          <div><label for="stResolution">Default resolution</label><select id="stResolution">
            ${['720p', '1080p', '1440p', '4k'].map((x) => `<option ${st.default_resolution === x ? 'selected' : ''}>${x}</option>`).join('')}
          </select></div>
        </div>
        <div class="grid2">
          <div><label for="stQuality">Render quality</label><select id="stQuality">
            ${['high', 'medium', 'low'].map((x) => `<option ${st.render_quality === x ? 'selected' : ''}>${x}</option>`).join('')}
          </select></div>
          <div><label id="st4kLbl">Allow 4K timelines</label><label class="inline"><input type="checkbox" id="st4k" aria-labelledby="st4kLbl st4kOn" ${st.allow_4k ? 'checked' : ''}> <span id="st4kOn">Enable</span></label></div>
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
  const apCard = $('#apCard');
  if (window.Appearance) {
    window.Appearance.renderPanel(apCard).catch((e) => {
      if (apCard.isConnected) apCard.innerHTML = `<div class="alert error">${esc(e.message)}</div>`;
    });
  } else apCard.remove();
  // bind before any await: the user may leave Settings while the queue loads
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
  await fillQueue('#queueBody');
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
