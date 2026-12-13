/* ================================================================ Text/Document -> video: progress panel
 * A full progress view shown in place of the form while a video is built: a percentage ring and bar
 * that only move forward, the steps with their time, scene chips, the sentence being read, elapsed time and ETA.
 */
const DVP_STEPS = {
  upload: ['⬆', 'Upload ឯកសារ'],
  read: ['📖', 'អាន និងបំបែក Scene'],
  stock: ['🖼', 'រករូបថតតាម Scene'],
  tts: ['🎙', 'បង្កើតសំឡេង AI + Caption'],
  music: ['🎵', 'ដាក់ភ្លេងផ្ទៃក្រោយ'],
  save: ['💾', 'រៀបចំ Timeline និងរក្សាទុក'],
};
const DVP_STAGE = { read: 'read', slides: 'read', stock: 'stock', media: 'tts', tts: 'tts', music: 'music', save: 'save' };

function dvpTime(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}` : `${m}:${String(x).padStart(2, '0')}`;
}

/** Build the panel inside `host`. steps: keys of DVP_STEPS in order. Returns {update(job), done(), fail(msg, cancelled)}. */
function dvProgress(host, steps, { onCancel, onBack, title = '🎬 កំពុងបង្កើតវីដេអូ…', doneTitle = '✅ វីដេអូរួចរាល់!',
  doneSub = 'កំពុងបើក Timeline…', tab = 'បង្កើតវីដេអូ', defs = DVP_STEPS, stageOf = j => DVP_STAGE[j.stage],
  describe = null, stats = null } = {}) {
  const R = 52, C = 2 * Math.PI * R;
  host.innerHTML = `<div class="dvp">
    <div class="dvp-head">
      <div class="dvp-ring"><svg viewBox="0 0 120 120"><circle class="dvp-track" cx="60" cy="60" r="${R}"/>
        <circle class="dvp-arc" cx="60" cy="60" r="${R}" stroke-dasharray="${C}" stroke-dashoffset="${C}"/></svg>
        <div class="dvp-pct"><b>0</b><small>%</small></div></div>
      <div class="dvp-info">
        <div class="dvp-title">${title}</div>
        <div class="dvp-sub">កំពុងចាប់ផ្តើម…</div>
        <div class="dvp-stats">
          <span title="ពេលចំណាយ">⏱ <b class="dvp-el">0:00</b></span>
          <span title="ពេលនៅសល់ (ប៉ាន់ស្មាន)">⏳ នៅសល់ <b class="dvp-eta">—</b></span>
          <span class="dvp-sc hidden">🎞 Scene <b></b></span><span class="dvp-x"></span>
        </div>
      </div>
    </div>
    <div class="dvp-bar"><div class="dvp-fill"></div></div>
    <ol class="dvp-steps">${steps.map(k => `<li data-k="${k}" class="todo"><i>${defs[k][0]}</i><span>${defs[k][1]}</span><em></em></li>`).join('')}</ol>
    <div class="dvp-scenes"></div>
    <div class="dvp-now hidden"></div>
    <div class="modal-actions"><button class="dvp-cancel">⏹ បោះបង់</button></div>
  </div>`;
  const q = s => host.querySelector(s);
  const t0 = performance.now();
  const st = { target: 0, shown: 0, cur: null, started: {}, eta: null, etaAt: 0, base: null, over: false };
  const title0 = document.title;
  q('.dvp-cancel').onclick = () => {
    q('.dvp-cancel').disabled = true;
    q('.dvp-cancel').textContent = '⏳ កំពុងបោះបង់…';
    onCancel?.();
  };

  const setStep = key => {
    if (!key || key === st.cur) return;
    const now = performance.now();
    let passed = true;
    host.querySelectorAll('.dvp-steps li').forEach(li => {
      const k = li.dataset.k;
      if (k === key) {
        passed = false;
        li.className = 'active';
        st.started[k] = st.started[k] || now;
      } else if (!passed) {
        li.className = 'todo';
      } else if (li.className !== 'done') {
        li.className = 'done';
        if (st.started[k]) li.querySelector('em').textContent = dvpTime((now - st.started[k]) / 1000);
        else li.querySelector('em').textContent = '✓';
      }
    });
    st.cur = key;
  };
  setStep(steps[0]);

  // smooth number/ring/bar between polls; elapsed clock and ETA count down every frame
  const draw = () => {
    if (st.over === 'gone' || !host.isConnected) { document.title = title0; return; }
    st.shown += (st.target - st.shown) * 0.12;
    if (Math.abs(st.target - st.shown) < 0.0005) st.shown = st.target;
    const p = Math.min(1, st.shown);
    q('.dvp-pct b').textContent = Math.floor(p * 100);
    q('.dvp-arc').setAttribute('stroke-dashoffset', C * (1 - p));
    q('.dvp-fill').style.width = `${(p * 100).toFixed(2)}%`;
    const el = (performance.now() - t0) / 1000;
    if (!st.over) {
      q('.dvp-el').textContent = dvpTime(el);
      if (st.eta != null) q('.dvp-eta').textContent = `~${dvpTime(Math.max(1, st.eta - (performance.now() - st.etaAt) / 1000))}`;
      document.title = `${Math.floor(p * 100)}% · ${tab}`;
    }
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);

  const sceneChips = (n, cur, stage) => {
    const box = q('.dvp-scenes');
    if (box.childElementCount !== n) box.innerHTML = Array.from({ length: n }, (_, i) => `<span title="Scene ${i + 1}"></span>`).join('');
    [...box.children].forEach((c, i) => {
      const on = stage === 'tts' ? cur : 0;
      c.className = i + 1 < on ? 'done' : i + 1 === on ? 'active' : stage === 'music' || stage === 'save' ? 'done' : '';
    });
  };

  return {
    uploading(frac) {
      st.target = Math.max(st.target, 0.01 * frac);
      q('.dvp-sub').textContent = `⬆ កំពុង Upload… ${Math.round(frac * 100)}%`;
    },
    update(job) {
      const p = Math.max(st.target, Math.min(0.995, +job.progress || 0));
      st.target = p;
      setStep(stageOf(job));
      if (stats) q('.dvp-x').outerHTML = `<span class="dvp-x">${stats(job)}</span>`;
      if (describe) {  // a caller-defined job (Export): its own sub-line, ETA straight from the server
        q('.dvp-sub').textContent = describe(job) || '⏳';
        if (job.eta != null && isFinite(job.eta)) {
          const t = performance.now(), prev = st.eta == null ? job.eta : Math.max(0, st.eta - (t - st.etaAt) / 1000);
          st.eta = prev * 0.6 + job.eta * 0.4; st.etaAt = t;
        } else if (st.eta == null) q('.dvp-eta').textContent = 'កំពុងគណនា…';
        return;
      }
      const labels = job.scene_labels || [];
      const sc = job.scene && job.scenes ? `${job.scene}/${job.scenes}` : '';
      q('.dvp-sc').classList.toggle('hidden', !sc || !['tts', 'stock'].includes(job.stage));
      q('.dvp-sc b').textContent = sc;
      let sub = '';
      if (job.stage === 'slides') sub = '🖼 កំពុងបម្លែង Slide ជារូបភាព (PowerPoint)…';
      else if (job.stage === 'read') sub = '📖 កំពុងអានឯកសារ…';
      else if (job.stage === 'stock') sub = `🖼 កំពុងរករូបថតសម្រាប់ Scene ${sc}${labels[job.scene - 1] ? ` · ${labels[job.scene - 1]}` : ''}`;
      else if (job.stage === 'media') sub = '📦 កំពុងរៀបចំរូបភាព…';
      else if (job.stage === 'tts' && job.loading) sub = '⚙ កំពុងផ្ទុក Model សំឡេង AI ទៅ GPU (លើកដំបូង ១–៣ នាទី)…';
      else if (job.stage === 'tts') sub = `🎙 Scene ${sc}${job.units ? ` · ប្រយោគ ${job.unit}/${job.units}` : ''}${labels[job.scene - 1] ? ` · ${labels[job.scene - 1]}` : ''}`;
      else if (job.stage === 'music') sub = '🎵 កំពុងដាក់ភ្លេង និង Ducking…';
      else if (job.stage === 'save') sub = '💾 កំពុងរក្សាទុកគម្រោង…';
      if (job.stage === 'tts' && job.last_score != null) sub += ` · 🎯 ${Math.round(job.last_score * 100)}%`;
      if (job.retakes) sub += ` · 🔁 ថតឡើងវិញ ${job.retakes}`;
      q('.dvp-sub').textContent = sub || '⏳';
      const now = q('.dvp-now');
      const showNow = job.stage === 'tts' && job.unit_text && !job.loading;
      now.classList.toggle('hidden', !showNow);
      if (showNow) now.textContent = `“${job.unit_text}${job.unit_text.length >= 80 ? '…' : ''}”`;
      if (job.scenes) sceneChips(job.scenes, job.scene, job.stage);

      // ETA from the pace since narration started (model loading excluded); smoothed so it doesn't jump
      const t = performance.now();
      if (job.stage === 'tts' && !job.loading && !st.base) st.base = { t, p };
      if (st.base && p - st.base.p > 0.02 && t - st.base.t > 4000) {
        const rate = (p - st.base.p) / ((t - st.base.t) / 1000);
        const raw = (1 - p) / rate;
        const prev = st.eta == null ? raw : Math.max(0, st.eta - (t - st.etaAt) / 1000);
        st.eta = prev * 0.7 + raw * 0.3;
        st.etaAt = t;
      } else if (job.loading || !st.base) {
        q('.dvp-eta').textContent = job.loading ? 'កំពុងគណនា…' : '—';
      }
    },
    done() {
      st.target = 1; st.over = true;
      setStep('__end');
      host.querySelectorAll('.dvp-steps li').forEach(li => { li.className = 'done'; });
      q('.dvp-title').textContent = doneTitle;
      q('.dvp-sub').textContent = `ចំណាយពេល ${dvpTime((performance.now() - t0) / 1000)}${doneSub ? ` · ${doneSub}` : ''}`;
      q('.dvp-eta').textContent = '0:00';
      q('.dvp').classList.add('ok');
      q('.dvp-now').classList.add('hidden');
      q('.dvp-cancel').disabled = true;
      document.title = title0;
    },
    fail(msg, cancelled, detail) {
      st.over = true;
      host.querySelector('.dvp-steps li.active')?.classList.replace('active', 'err');
      q('.dvp').classList.add(cancelled ? 'cancel' : 'bad');
      q('.dvp-title').textContent = cancelled ? '⏹ បានបោះបង់' : '❌ មានបញ្ហា';
      q('.dvp-sub').textContent = cancelled ? (msg || 'គម្រោងដែលបង្កើតពាក់កណ្តាលត្រូវបានលុប') : msg;
      q('.dvp-eta').textContent = '—';
      q('.dvp-now').classList.toggle('hidden', !detail);
      if (detail) { q('.dvp-now').classList.add('dvp-log'); q('.dvp-now').textContent = detail; }
      document.title = title0;
      const btn = q('.dvp-cancel');
      btn.disabled = false;
      btn.textContent = '← ត្រឡប់ទៅកែ';
      btn.onclick = () => { st.over = 'gone'; onBack?.(); };
    },
    stop() { st.over = 'gone'; document.title = title0; },
  };
}
