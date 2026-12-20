'use strict';
/* Website -> Video, part 3: record real steps + privacy blur editor.
   Classic script loaded after website.js and before app.js.
   Calls app.js / website.js globals only inside functions; every top-level symbol is prefixed `wrec`. */

const wrecState = {
  busy: false,
  recJob: null,
  drafts: {},
  chain: {
    active: false,
    runId: 0,
    sid: null,
    phase: '',
    step: 0,
    failedStep: 0,
    error: '',
  },
  dialog: null,
};

const wrecASPECTS = [
  ['16:9', '16:9 (1920×1080)'],
  ['9:16', '9:16 (1080×1920)'],
  ['1:1', '1:1 (1080×1080)'],
  ['4:5', '4:5 (1080×1350)'],
];

const wrecLANGS = [
  ['km', 'ភាសាខ្មែរ (Khmer)'],
  ['en', 'ភាសាអង់គ្លេស (English)'],
];

const wrecCAPS = [
  ['outline', 'គែមអក្សរ (Outline)'],
  ['box', 'ប្រអប់ផ្ទៃក្រោយ (Box)'],
];

const wrecSEC_PER_STEP = [3, 4, 5, 6, 8];

const wrecKINDS = {
  click: 'ចុច',
  input: 'បំពេញ',
  select: 'ជ្រើស',
  check: 'ធីក',
  page: 'Page',
  key: 'ចុចគ្រាប់ចុច',
};

function wrecInjectCss() {
  if (document.getElementById('wrecCss')) return;
  const st = document.createElement('style');
  st.id = 'wrecCss';
  st.textContent = `
    .wrec-url { font-size: 15px !important; padding: 10px 12px !important; }
    .wrec-note {
      border: 1px solid #2b4d86; background: #141c2c; border-radius: 8px;
      padding: 10px 12px; margin: 10px 0 12px; font-size: 12.5px; line-height: 1.65;
    }
    .wrec-note div { margin: 2px 0; }
    .wrec-rec-box {
      border: 1px solid #7c2429; background: #261417; border-radius: 9px;
      padding: 12px 14px; margin-top: 12px;
    }
    .wrec-rec-box.preparing { border-color: #2b4d86; background: #152035; }
    .wrec-rec-dot {
      width: 14px; height: 14px; border-radius: 50%; background: #ff3b30;
      box-shadow: 0 0 10px rgba(255, 59, 48, 0.85); display: inline-block; flex: 0 0 auto;
      animation: wrecPulse 1s ease-in-out infinite;
    }
    @keyframes wrecPulse {
      0%, 100% { opacity: 1; transform: scale(1); }
      50% { opacity: .28; transform: scale(.82); }
    }
    .wrec-step-list { display: flex; flex-direction: column; gap: 10px; }
    .wrec-step-row {
      display: grid; grid-template-columns: 185px minmax(0, 1fr); gap: 12px; align-items: start;
      border: 1px solid var(--line); border-radius: 9px; padding: 10px 12px; background: #18181c;
    }
    .wrec-thumb-btn {
      display: block; width: 100%; padding: 0; border: 1px solid var(--line); border-radius: 7px;
      background: #0c0c0e; overflow: hidden; position: relative; cursor: pointer;
    }
    .wrec-thumb-btn:hover { border-color: var(--accent); background: #0c0c0e; }
    .wrec-thumb-btn img {
      width: 100%; aspect-ratio: 16/9; object-fit: contain; display: block; background: #0c0c0e;
    }
    .wrec-thumb-tag {
      position: absolute; right: 6px; bottom: 6px; font-size: 11px; padding: 2px 7px;
      border-radius: 12px; background: rgba(12, 12, 16, 0.82); border: 1px solid #3c3c48; color: #e7e7ec;
    }
    .wrec-thumb-empty {
      width: 100%; aspect-ratio: 16/9; display: flex; align-items: center; justify-content: center;
      color: var(--dim); font-size: 22px; background: #0c0c0e;
    }
    .wrec-kind {
      display: inline-block; padding: 2px 8px; border-radius: 14px; font-size: 11px; font-weight: 600;
      background: #1c2942; border: 1px solid #2e4c80; color: #bcd4ff; white-space: nowrap;
    }
    .wrec-step-meta {
      display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px;
    }
    .wrec-step-n { color: var(--dim); font-size: 11.5px; min-width: 24px; font-weight: 600; }
    .wrec-dialog { width: min(980px, 96vw); max-height: 92vh; }
    .wrec-ed-wrap {
      display: flex; justify-content: center; align-items: center;
      background: #0b0b0e; border: 1px solid var(--line); border-radius: 8px;
      padding: 8px; min-height: 200px; overflow: hidden;
    }
    .wrec-stage {
      position: relative; display: inline-block; max-width: 100%; line-height: 0;
      user-select: none; -webkit-user-select: none; touch-action: none;
    }
    .wrec-ed-img {
      display: block; max-width: 100%; max-height: 58vh; width: auto; height: auto;
      pointer-events: none; user-select: none;
    }
    .wrec-layer {
      position: absolute; inset: 0; cursor: crosshair; touch-action: none;
    }
    .wrec-mask {
      position: absolute; box-sizing: border-box; cursor: pointer;
      transition: border-color .1s, background-color .1s;
    }
    .wrec-mask.on {
      background: rgba(12, 14, 20, 0.56);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      border: 1.5px solid rgba(255, 255, 255, 0.45);
    }
    .wrec-mask.off {
      background: rgba(0, 0, 0, 0.08);
      border: 2px dashed rgba(255, 255, 255, 0.78);
    }
    .wrec-mask.pwd { border-color: rgba(245, 165, 36, 0.85); cursor: not-allowed; }
    .wrec-mask-tag {
      position: absolute; left: 2px; top: 2px; font-size: 10px; line-height: 1.25;
      padding: 1px 5px; border-radius: 4px; background: rgba(0, 0, 0, 0.72); color: #fff;
      pointer-events: none; white-space: nowrap; max-width: calc(100% - 22px); overflow: hidden; text-overflow: ellipsis;
    }
    .wrec-mask-rm {
      position: absolute; right: -7px; top: -7px; width: 20px; height: 20px; padding: 0;
      border-radius: 50%; background: #a8242a; border: 1px solid #ff8c90; color: #fff;
      font-size: 11px; line-height: 1; display: flex; align-items: center; justify-content: center;
      cursor: pointer; z-index: 3;
    }
    .wrec-mask-rm:hover { background: #d6323a; }
    .wrec-target {
      position: absolute; box-sizing: border-box; pointer-events: none;
      border: 2px solid #ff3b30; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.6); z-index: 2;
    }
    .wrec-draw-preview {
      position: absolute; box-sizing: border-box; pointer-events: none;
      border: 2px dashed #4f8cff; background: rgba(79, 140, 255, 0.22); z-index: 4;
    }
    .wrec-video { width: 100%; max-height: 440px; background: #000; border-radius: 8px; display: block; }
    .wrec-save-bar { font-size: 12px; color: var(--dim); }
    @media (max-width: 760px) { .wrec-step-row { grid-template-columns: 1fr; } }
  `;
  document.head.appendChild(st);
}

function wrecSafeHttpUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  try {
    const u = new URL(s);
    return (u.protocol === 'http:' || u.protocol === 'https:') ? u.href : '';
  } catch {
    return '';
  }
}

function wrecSafeAssetUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  if (s.startsWith('/') && !s.startsWith('//')) return s;
  return wrecSafeHttpUrl(s);
}

function wrecParseUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  const hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)/.test(s);
  if (hasScheme && !/^https?:/i.test(s)) return null;
  try {
    const local = /^(localhost|[^/:]+\.localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/i.test(s);
    const normalized = hasScheme ? s : (local ? 'http://' : 'https://') + s;
    const u = new URL(normalized);
    if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !u.hostname) return null;
    if (u.username || u.password) return null;
    return { raw: s, normalized, href: u.href, origin: u.origin, host: u.hostname };
  } catch {
    return null;
  }
}

function wrecReadableUrl(url) {
  try { return decodeURI(url); } catch { return url; }
}

function wrecClamp01(n) {
  const x = Number(n);
  if (!Number.isFinite(x)) return 0;
  return x < 0 ? 0 : x > 1 ? 1 : x;
}

function wrecRound4(n) {
  return Math.round(wrecClamp01(n) * 10000) / 10000;
}

function wrecValidRect(rect) {
  if (!Array.isArray(rect) || rect.length !== 4) return null;
  const nums = rect.map((v) => Number(v));
  if (nums.some((v) => !Number.isFinite(v))) return null;
  const x = wrecClamp01(nums[0]);
  const y = wrecClamp01(nums[1]);
  const w = Math.max(0, Math.min(1 - x, nums[2]));
  const h = Math.max(0, Math.min(1 - y, nums[3]));
  if (w <= 0 || h <= 0) return null;
  return [x, y, w, h];
}

function wrecCloneMask(m) {
  const rect = wrecValidRect(m && m.rect) || [0, 0, 0, 0];
  const why = String((m && m.why) || 'manual');
  return {
    rect: [...rect],
    why,
    on: why === 'password' ? true : !!(m && m.on),
  };
}

function wrecCloneSteps(steps) {
  if (!Array.isArray(steps)) return [];
  return steps.map((st) => ({
    id: String((st && st.id) || ''),
    kind: String((st && st.kind) || ''),
    label: String((st && st.label) || ''),
    role: String((st && st.role) || ''),
    title: String((st && st.title) || ''),
    url: String((st && st.url) || ''),
    rect: wrecValidRect(st && st.rect),
    masks: Array.isArray(st && st.masks) ? st.masks.map(wrecCloneMask) : [],
    raw: String((st && st.raw) || ''),
  }));
}

function wrecStepsSignature(steps) {
  return JSON.stringify(wrecCloneSteps(steps));
}

function wrecGetDraft(sid) {
  const k = sid || '__none__';
  if (!wrecState.drafts[k]) {
    wrecState.drafts[k] = {
      form: null,
      opts: null,
      steps: null,
      stepsSig: null,
      dirty: false,
      saving: false,
      saveError: '',
      lastSavedAt: '',
      editSeq: 0,
      saveTimer: null,
      savePromise: null,
      imgVer: 0,
    };
  }
  return wrecState.drafts[k];
}

function wrecSyncDraftFromProject(p) {
  if (!p || !p.id) return wrecGetDraft('__none__');
  const draft = wrecGetDraft(p.id);
  const src = p.source || {};
  const rec = src.recording || null;
  const sys = src.system || null;
  const web = src.website || null;
  const st = p.settings || {};

  if (!draft.form) {
    const defaultUrl = (rec && rec.url) || (sys && sys.url) || (web && web.url) || '';
    const defaultAspect = (rec && rec.aspect) || st.aspect || p.aspect || '16:9';
    draft.form = {
      url: defaultUrl,
      aspect: wrecASPECTS.some(([v]) => v === defaultAspect) ? defaultAspect : '16:9',
      touched: false,
    };
  } else if (!draft.form.touched && !draft.form.url) {
    draft.form.url = (rec && rec.url) || (sys && sys.url) || (web && web.url) || '';
  }

  if (!draft.opts) {
    const secRaw = Number(st.seconds_per_step);
    draft.opts = {
      voice: st.voice || '',
      lang: p.target_lang || st.lang || 'km',
      cap_style: st.cap_style || 'box',
      seconds_per_step: wrecSEC_PER_STEP.includes(secRaw) ? secRaw : 5,
      title: (rec && rec.name) || '',
    };
  }

  const serverSteps = (rec && Array.isArray(rec.steps)) ? rec.steps : [];
  const sig = wrecStepsSignature(serverSteps);
  if (!draft.steps || (!draft.dirty && !draft.saving && draft.stepsSig !== sig)) {
    draft.steps = wrecCloneSteps(serverSteps);
    draft.stepsSig = sig;
  }
  return draft;
}

function wrecSelectOpts(pairs, selected) {
  return pairs.map(([val, label]) =>
    `<option value="${esc(val)}" ${String(val) === String(selected) ? 'selected' : ''}>${esc(label)}</option>`
  ).join('');
}

function wrecKindLabel(kind) {
  const k = String(kind || '').toLowerCase();
  return wrecKINDS[k] || String(kind || 'Step');
}

function wrecStepThumbUrl(sid, stepId, hidden, ver) {
  return `${API}/projects/${encodeURIComponent(sid)}/recording/${encodeURIComponent(stepId)}/image?hidden=${hidden ? 1 : 0}&v=${encodeURIComponent(ver)}`;
}

function wrecBusy() {
  return !!(wrecState.busy || wrecState.recJob || wrecState.chain.active);
}

function wrecRecBoxHtml(rj) {
  if (!rj) return '';
  if (rj.recording) {
    return `
      <div class="wrec-rec-box">
        <div class="row">
          <span class="wrec-rec-dot" aria-hidden="true"></span>
          <b>កំពុងថតសកម្មភាព... (Recording live)</b>
          <span class="pill" style="border-color:#7c2429;color:#ffb4b7">${esc(rj.steps)} ជំហាន (steps)</span>
          ${rj.stage ? `<span class="hint">${esc(rj.stage)}</span>` : ''}
          <span class="spacer"></span>
          <button type="button" class="primary" id="wrecBtnStop" ${(rj.stopping || rj.cancelling) ? 'disabled' : ''}>
            ${rj.stopping ? '⏳ កំពុងបញ្ចប់...' : '⏹ ចប់ការថត'}
          </button>
          <button type="button" class="danger" id="wrecBtnCancel" ${rj.cancelling ? 'disabled' : ''}>បោះបង់ (Cancel)</button>
        </div>
      </div>`;
  }
  return `
    <div class="wrec-rec-box preparing">
      <div class="row">
        <span>⏳ កំពុងបើក Browser សម្រាប់ថត... ${rj.stage ? `(${esc(rj.stage)})` : ''}</span>
        <span class="spacer"></span>
        <button type="button" class="small danger" id="wrecBtnCancel" ${rj.cancelling ? 'disabled' : ''}>បោះបង់ (Cancel)</button>
      </div>
    </div>`;
}

function wrecChainBoxHtml(sid) {
  const c = wrecState.chain;
  if (c.sid !== sid) return '';
  if (!c.active && !c.step && !c.failedStep) return '';
  const labels = [
    [1, '1 រក្សាទុកជំហាន'],
    [2, '2 បង្កើត Script'],
    [3, '3 សំឡេង & Timeline'],
    [4, '4 Render MP4'],
  ];
  const pills = labels.map(([n, label]) => {
    let cls = 'pending';
    if (c.failedStep === n) cls = 'error';
    else if (c.failedStep && n < c.failedStep) cls = 'done';
    else if (c.active) cls = n < c.step ? 'done' : n === c.step ? 'running' : 'pending';
    else if (c.step >= 5) cls = 'done';
    return `<span class="step ${cls}" data-wrec-cstep="${n}">${esc(label)}</span>`;
  }).join('');
  return `
    <div class="card">
      <div class="row">
        <b>⚡ ដំណើរការបង្កើតវីដេអូណែនាំ (Tutorial video pipeline)</b>
        <span class="spacer"></span>
        ${c.active
          ? '<span class="hint">កំពុងដំណើរការ... (Running)</span>'
          : c.failedStep
            ? `<span class="hint" style="color:#ff9a9d">${esc(c.error || 'បរាជ័យ (Failed)')}</span>`
            : '<span class="hint" style="color:var(--ok)">រួចរាល់ (Completed)</span>'}
      </div>
      <div class="steps" id="wrecChainSteps">${pills}</div>
      ${c.failedStep && c.error ? `<div class="alert error" style="margin-top:8px;margin-bottom:0">${esc(c.error)}</div>` : ''}
    </div>`;
}

function wrecSaveStatusHtml(draft, disabled) {
  if (!draft) return '';
  if (draft.saveError) {
    return `
      <div class="alert error" style="margin:0 0 10px">
        <div class="row">
          <span>❌ រក្សាទុកមិនបានសម្រេច (Save failed): ${esc(draft.saveError)}</span>
          <span class="spacer"></span>
          <button type="button" class="small" id="wrecBtnRetrySave" ${disabled ? 'disabled' : ''}>ព្យាយាមម្តងទៀត (Retry)</button>
        </div>
      </div>`;
  }
  if (draft.saving) {
    return '<div class="wrec-save-bar" style="margin-bottom:8px">⏳ កំពុងរក្សាទុកការកែប្រែ... (Saving...)</div>';
  }
  if (draft.dirty) {
    return '<div class="wrec-save-bar" style="margin-bottom:8px">• មានការកែប្រែមិនទាន់រក្សាទុក (Unsaved edits)</div>';
  }
  if (draft.lastSavedAt) {
    return `<div class="wrec-save-bar" style="margin-bottom:8px;color:var(--ok)">✓ បានរក្សាទុក · ${esc(draft.lastSavedAt)}</div>`;
  }
  return '';
}

function wrecStepsListHtml(p, draft, disabled) {
  const sid = p.id;
  const steps = draft.steps || [];
  if (!steps.length) {
    return `<div class="empty"><span class="big">⏺</span>មិនទាន់មានជំហានថតនៅឡើយទេ។ សូមចុច "⏺ ចាប់ផ្តើមថត" ខាងលើ។ (No recorded steps yet.)</div>`;
  }
  const dis = disabled ? 'disabled' : '';
  const total = steps.length;
  const imgVer = `${p.updated || ''}-${draft.imgVer || 0}`;
  return `
    <div class="wrec-step-list">
      ${steps.map((st, idx) => {
        const masks = Array.isArray(st.masks) ? st.masks : [];
        const onCount = masks.filter((m) => m.on || m.why === 'password').length;
        const thumbUrl = st.id ? wrecStepThumbUrl(sid, st.id, true, imgVer) : '';
        return `
          <div class="wrec-step-row" data-wrec-step="${idx}">
            <div>
              ${thumbUrl
                ? `<button type="button" class="wrec-thumb-btn" data-wrec-open="${idx}" title="ចុចដើម្បីកែប្រែប្រអប់ព្រាល (Edit blur masks)">
                    <img data-wrec-thumb="${esc(st.id)}" loading="lazy" src="${esc(thumbUrl)}" alt="${esc(st.label || '')}">
                    <span class="wrec-thumb-tag">🔒 ${onCount}/${masks.length}</span>
                  </button>`
                : '<div class="wrec-thumb-empty">🖼</div>'}
            </div>
            <div>
              <div class="wrec-step-meta">
                <span class="wrec-step-n">#${idx + 1}</span>
                <span class="wrec-kind">${esc(wrecKindLabel(st.kind))}</span>
                ${st.title ? `<span class="hint">${esc(st.title)}</span>` : ''}
                <span class="spacer"></span>
                <button type="button" class="small" data-wrec-move="up" data-i="${idx}" ${(disabled || idx === 0) ? 'disabled' : ''} title="រំកិលឡើងលើ (Move up)">↑</button>
                <button type="button" class="small" data-wrec-move="down" data-i="${idx}" ${(disabled || idx >= total - 1) ? 'disabled' : ''} title="រំកិលចុះក្រោម (Move down)">↓</button>
                <button type="button" class="small danger" data-wrec-del="${idx}" ${dis} title="លុបជំហាន (Delete step)">✕</button>
              </div>
              <label style="margin-top:4px">ចំណងជើង / ការពិពណ៌នាជំហាន (Step label)</label>
              <input type="text" data-wrec-label="${idx}" value="${esc(st.label || '')}" placeholder="ពិពណ៌នាជំហាននេះ... (Step label)" ${dis}>
              ${st.url ? `<div class="hint" style="margin-top:5px;overflow-wrap:anywhere">${esc(wrecReadableUrl(st.url))}</div>` : ''}
            </div>
          </div>`;
      }).join('')}
    </div>`;
}

function wrecPanelHtml(p, disabled) {
  wrecInjectCss();
  if (!p || !p.id) return '';
  const sid = p.id;
  const draft = wrecSyncDraftFromProject(p);
  const busyHere = wrecBusy();
  const isDisabled = !!(disabled || busyHere);
  const dis = isDisabled ? 'disabled' : '';
  const rj = (wrecState.recJob && wrecState.recJob.sid === sid) ? wrecState.recJob : null;
  const rec = (p.source && p.source.recording) || null;
  const warnings = (rec && Array.isArray(rec.warnings)) ? rec.warnings : [];
  const steps = draft.steps || [];

  return `
    <div id="wrecPanel">
      <div class="card">
        <h3>⏺ ថតជំហានពិតជាមួយ Browser (Record real steps)</h3>
        <div class="grid2">
          <div>
            <label for="wrecUrl">តំណភ្ជាប់គេហទំព័រ / System (URL)</label>
            <input type="url" id="wrecUrl" class="wrec-url" value="${esc(draft.form.url)}" placeholder="https://my-system.example.com" ${dis}>
          </div>
          <div>
            <label for="wrecAspect">ទំហំវីដេអូ (Aspect)</label>
            <select id="wrecAspect" ${dis}>${wrecSelectOpts(wrecASPECTS, draft.form.aspect)}</select>
          </div>
        </div>
        <div class="wrec-note">
          <div>១. ផ្ទាំង Browser នឹងបើកឡើង — សូមធ្វើការងារយឺតៗ មួយជំហានម្តងៗ។</div>
          <div>២. សកម្មភាពទាំងអស់កើតឡើងពិតប្រាកដក្នុង System — សូមប្រើទិន្នន័យសាកល្បង (Test data)។</div>
          <div>៣. តម្លៃដែលអ្នកវាយបញ្ចូលមិនត្រូវបានថតទុកទេ (ថតតែឈ្មោះប្រអប់ប៉ុណ្ណោះ)។</div>
        </div>
        <div class="row">
          <button type="button" class="primary" id="wrecBtnStart" ${dis}>⏺ ចាប់ផ្តើមថត</button>
          ${rec && rec.url ? `<span class="hint">បានថតចុងក្រោយ: ${esc(wrecReadableUrl(rec.url))}${rec.aspect ? ` (${esc(rec.aspect)})` : ''}</span>` : ''}
        </div>
        <div id="wrecRecBox">${wrecRecBoxHtml(rj)}</div>
        ${warnings.length ? `<div class="alert warn" style="margin-top:10px">${warnings.map((w) => `• ${esc(w)}`).join('<br>')}</div>` : ''}
      </div>

      <div id="wrecChainBox">${wrecChainBoxHtml(sid)}</div>

      <div class="card">
        <h3>🪜 ជំហានដែលបានថត (Recorded steps) <span class="hint" id="wrecStepCount">${steps.length} ជំហាន</span></h3>
        <div id="wrecSaveBox">${wrecSaveStatusHtml(draft, isDisabled)}</div>
        <div id="wrecStepsWrap">${wrecStepsListHtml(p, draft, isDisabled)}</div>
      </div>

      <div class="card">
        <h3>🎙 ជម្រើស និងការបង្កើតវីដេអូ (Options &amp; generate)</h3>
        <label for="wrecTitle">វីដេអូនេះបង្រៀនអំពីអ្វី? (What does this video teach?)</label>
        <input type="text" id="wrecTitle" maxlength="100" value="${esc(draft.opts.title || '')}" placeholder="ឧ. របៀបបន្ថែមអតិថិជនថ្មី" ${dis}>
        <div class="grid2">
          <div>
            <label for="wrecVoice">សំឡេងអ្នកអាន (Voice)</label>
            <select id="wrecVoice" ${dis}>${voiceOptions(draft.opts.voice)}</select>
          </div>
          <div>
            <label for="wrecLang">ភាសា (Language)</label>
            <select id="wrecLang" ${dis}>${wrecSelectOpts(wrecLANGS, draft.opts.lang)}</select>
          </div>
        </div>
        <div class="grid2">
          <div>
            <label for="wrecCap">ម៉ូតអក្សររត់ (Caption style)</label>
            <select id="wrecCap" ${dis}>${wrecSelectOpts(wrecCAPS, draft.opts.cap_style)}</select>
          </div>
          <div>
            <label for="wrecSecPerStep">វិនាទីអប្បបរមាក្នុង ១ ជំហាន (Min seconds/step)</label>
            <select id="wrecSecPerStep" ${dis}>${wrecSelectOpts(wrecSEC_PER_STEP.map((n) => [n, `${n} វិនាទី (${n}s)`]), draft.opts.seconds_per_step)}</select>
          </div>
        </div>
        <div class="row" style="margin-top:14px">
          <button type="button" class="primary" id="wrecBtnScript" ${(isDisabled || !steps.length) ? 'disabled' : ''}>📝 បង្កើត Script</button>
          <button type="button" class="accent" id="wrecBtnBuildRender" ${(isDisabled || !steps.length) ? 'disabled' : ''}>🎬 បង្កើតវីដេអូណែនាំ</button>
        </div>
      </div>
    </div>`;
}

function wrecRefreshSaveBox(sid, disabled) {
  const box = $('#wrecSaveBox', main);
  if (!box || !S.project || S.project.id !== sid) return;
  const draft = wrecGetDraft(sid);
  box.innerHTML = wrecSaveStatusHtml(draft, disabled);
  const retry = $('#wrecBtnRetrySave', box);
  if (retry) {
    retry.addEventListener('click', () => {
      wrecFlushSave(sid).catch((err) => toast(err.message, true));
    });
  }
}

function wrecRefreshThumbUrls(sid) {
  if (!S.project || S.project.id !== sid) return;
  const draft = wrecGetDraft(sid);
  const imgVer = `${S.project.updated || ''}-${draft.imgVer || 0}`;
  $$('[data-wrec-thumb]', main).forEach((img) => {
    const stepId = img.dataset.wrecThumb;
    if (stepId) img.src = wrecStepThumbUrl(sid, stepId, true, imgVer);
  });
}

async function wrecSaveStepsNow(sid) {
  const draft = wrecGetDraft(sid);
  if (!draft.steps) return null;
  while (draft.savePromise) { // one save at a time
    try { await draft.savePromise; } catch { /* reported by its own caller */ }
  }
  const seqAtSend = draft.editSeq || 0;
  const payload = {
    steps: draft.steps.map((st) => ({
      id: st.id,
      label: String(st.label || ''),
      masks: (Array.isArray(st.masks) ? st.masks : []).map((m) => ({
        rect: (wrecValidRect(m && m.rect) || [0, 0, 0, 0]).map((n) => wrecRound4(n)),
        why: String((m && m.why) || 'manual'),
        on: (m && m.why === 'password') ? true : !!(m && m.on),
      })),
    })),
  };

  draft.saving = true;
  draft.saveError = '';
  if (S.sid === sid) wrecRefreshSaveBox(sid, wrecBusy());

  const run = (async () => {
    try {
      const updated = await api(`/projects/${encodeURIComponent(sid)}/recording`, {
        method: 'PUT',
        body: payload,
      });
      draft.saving = false;
      draft.imgVer = (draft.imgVer || 0) + 1;
      draft.lastSavedAt = new Date().toLocaleTimeString();
      draft.saveError = '';
      if (updated && updated.id && S.sid === sid) {
        S.project = updated;
      }
      if ((draft.editSeq || 0) === seqAtSend) {
        draft.dirty = false;
        const srvSteps = (updated && updated.source && updated.source.recording && Array.isArray(updated.source.recording.steps))
          ? updated.source.recording.steps
          : draft.steps;
        draft.stepsSig = wrecStepsSignature(srvSteps);
      } else {
        draft.dirty = true;
      }
      if (S.sid === sid) {
        wrecRefreshSaveBox(sid, wrecBusy());
        wrecRefreshThumbUrls(sid);
      }
      return updated;
    } catch (err) {
      draft.saving = false;
      draft.dirty = true;
      draft.saveError = err.message || 'Save failed';
      if (S.sid === sid) wrecRefreshSaveBox(sid, wrecBusy());
      throw err;
    } finally {
      if (draft.savePromise === run) draft.savePromise = null;
    }
  })();

  draft.savePromise = run;
  return run;
}

function wrecScheduleSave(sid) {
  const draft = wrecGetDraft(sid);
  draft.dirty = true;
  draft.editSeq = (draft.editSeq || 0) + 1;
  draft.saveError = '';
  clearTimeout(draft.saveTimer);
  if (S.sid === sid) wrecRefreshSaveBox(sid, wrecBusy());
  draft.saveTimer = setTimeout(() => {
    draft.saveTimer = null;
    wrecSaveStepsNow(sid).catch((err) => toast(err.message, true));
  }, 650);
}

async function wrecFlushSave(sid) {
  const draft = wrecGetDraft(sid);
  if (draft.saveTimer) {
    clearTimeout(draft.saveTimer);
    draft.saveTimer = null;
  }
  if (draft.savePromise) {
    await draft.savePromise;
  }
  if (draft.dirty) {
    await wrecSaveStepsNow(sid);
  }
}

function wrecBindRecBoxButtons() {
  const stopBtn = $('#wrecBtnStop', main);
  if (stopBtn) stopBtn.addEventListener('click', wrecStopRecording);
  const cancelBtn = $('#wrecBtnCancel', main);
  if (cancelBtn) cancelBtn.addEventListener('click', wrecCancelRecording);
}

function wrecRefreshRecBox() {
  const box = $('#wrecRecBox', main);
  if (!box) return;
  const rj = (wrecState.recJob && S.sid && wrecState.recJob.sid === S.sid) ? wrecState.recJob : null;
  box.innerHTML = wrecRecBoxHtml(rj);
  wrecBindRecBoxButtons();
}

async function wrecStopRecording() {
  const rj = wrecState.recJob;
  if (!rj || rj.stopping || rj.cancelling) return;
  rj.stopping = true;
  wrecRefreshRecBox();
  try {
    await api(`/projects/${encodeURIComponent(rj.sid)}/recording/stop`, {
      method: 'POST',
      body: { job: rj.jobId },
    });
  } catch (err) {
    if (wrecState.recJob && wrecState.recJob.jobId === rj.jobId) {
      rj.stopping = false;
      wrecRefreshRecBox();
    }
    toast(err.message, true);
  }
}

async function wrecCancelRecording() {
  const rj = wrecState.recJob;
  if (!rj || rj.cancelling) return;
  rj.cancelling = true;
  wrecRefreshRecBox();
  try {
    await api(`/jobs/${encodeURIComponent(rj.jobId)}/cancel`, { method: 'POST' });
    toast('បានស្នើសុំបោះបង់ (Cancel requested)');
  } catch (err) {
    if (wrecState.recJob && wrecState.recJob.jobId === rj.jobId) {
      rj.cancelling = false;
      wrecRefreshRecBox();
    }
    toast(err.message, true);
  }
}

async function wrecPollRecordingJob(jobId, sid, misses = 0) {
  const rj = wrecState.recJob;
  if (!rj || rj.jobId !== jobId) return;
  let j;
  try {
    j = await api('/jobs/' + encodeURIComponent(jobId));
  } catch (err) {
    if (!wrecState.recJob || wrecState.recJob.jobId !== jobId) return;
    if (misses + 1 < 5) {
      setTimeout(() => wrecPollRecordingJob(jobId, sid, misses + 1), 1500);
      return;
    }
    wrecState.recJob = null;
    toast(err.message, true);
    if (S.section === 'website') render(); // another project may be open: its buttons were locked too
    return;
  }
  if (!wrecState.recJob || wrecState.recJob.jobId !== jobId) return;

  if (['done', 'error', 'cancelled'].includes(j.status)) {
    wrecState.recJob = null;
    if (j.status === 'done') {
      const draft = wrecGetDraft(sid);
      clearTimeout(draft.saveTimer);
      draft.saveTimer = null;
      draft.steps = null;
      draft.stepsSig = null;
      draft.dirty = false;
      draft.saveError = '';
      draft.imgVer = (draft.imgVer || 0) + 1;
      toast('បានថតជំហានរួចរាល់ (Recording finished)');
    } else if (j.status === 'cancelled') {
      toast('បានបោះបង់ការថត (Recording cancelled)');
    } else {
      toast(j.error || ('Recording ' + j.status), true, 8000);
    }
    await loadProjects();
    await refreshProject();
    if (S.section === 'website') render(); // another project may be open: its buttons were locked too
    return;
  }

  const nextRec = !!j.recording;
  const nextSteps = Number(j.steps) || 0;
  const nextStage = String(j.stage || '');
  const changed = rj.recording !== nextRec || rj.steps !== nextSteps || rj.stage !== nextStage;
  rj.recording = nextRec;
  rj.steps = nextSteps;
  rj.stage = nextStage;
  rj.status = j.status || 'running';
  if (changed && S.section === 'website' && S.sid === sid) {
    wrecRefreshRecBox();
  }
  setTimeout(() => wrecPollRecordingJob(jobId, sid, 0), 900);
}

async function wrecStartRecording(p, disabled) {
  if (!p || !p.id || disabled || wrecBusy()) return;
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  const rawUrl = ($('#wrecUrl', main) && $('#wrecUrl', main).value.trim()) || (draft.form && draft.form.url) || '';
  const aspect = ($('#wrecAspect', main) && $('#wrecAspect', main).value) || (draft.form && draft.form.aspect) || '16:9';
  draft.form = { url: rawUrl, aspect };

  const parsed = wrecParseUrl(rawUrl);
  if (!parsed) {
    toast('សូមបញ្ចូលតំណភ្ជាប់ http(s) ត្រឹមត្រូវ (Enter a valid URL)', true);
    const inp = $('#wrecUrl', main);
    if (inp) inp.focus();
    return;
  }
  if (webLoginFirst(sid, false, p, (proj) => wrecStartRecording(proj, false))) return;

  wrecState.busy = true;
  render();
  try {
    await wrecFlushSave(sid);
    const res = await api(`/projects/${encodeURIComponent(sid)}/recording/start`, {
      method: 'POST',
      body: { url: parsed.normalized, aspect },
    });
    const jid = jobIdFrom(res);
    if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
    wrecState.recJob = {
      sid,
      jobId: jid,
      recording: !!(res.job && res.job.recording),
      steps: Number(res.job && res.job.steps) || 0,
      stage: String((res.job && res.job.stage) || ''),
      status: String((res.job && res.job.status) || 'running'),
      stopping: false,
      cancelling: false,
    };
    wrecState.busy = false;
    wrecPollRecordingJob(jid, sid, 0);
    render();
  } catch (err) {
    wrecState.busy = false;
    toast(err.message, true);
    render();
  }
}

function wrecRefreshStepsPanel(p, disabled) {
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  const countEl = $('#wrecStepCount', main);
  if (countEl) countEl.textContent = `${(draft.steps || []).length} ជំហាន`;
  const wrap = $('#wrecStepsWrap', main);
  if (wrap) {
    wrap.innerHTML = wrecStepsListHtml(p, draft, disabled);
    wrecBindStepsEvents(p, disabled);
  }
  const hasSteps = (draft.steps || []).length > 0;
  const btnScript = $('#wrecBtnScript', main);
  if (btnScript) btnScript.disabled = disabled || !hasSteps;
  const btnBuild = $('#wrecBtnBuildRender', main);
  if (btnBuild) btnBuild.disabled = disabled || !hasSteps;
}

function wrecOpenBlurEditor(p, startIdx, disabled) {
  if (!p || !p.id) return;
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  const steps = draft.steps || [];
  if (!steps.length) return;

  if (wrecState.dialog && wrecState.dialog.close) {
    wrecState.dialog.close();
  }

  let curIdx = Math.max(0, Math.min(steps.length - 1, Number(startIdx) || 0));
  const ov = document.createElement('div');
  ov.className = 'overlay';
  document.body.appendChild(ov);

  let drag = null;
  let loadedStepId = null;

  const close = () => {
    document.removeEventListener('keydown', onKey);
    if (wrecState.dialog && wrecState.dialog.ov === ov) wrecState.dialog = null;
    ov.remove();
  };
  const onKey = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      close();
    }
  };
  document.addEventListener('keydown', onKey);
  wrecState.dialog = { ov, sid, close };

  ov.addEventListener('click', (e) => {
    if (e.target === ov || e.target.closest('[data-x]')) close();
  });

  const stepAt = () => (draft.steps || [])[curIdx] || null;

  const markEdited = () => {
    wrecScheduleSave(sid);
    if (S.section === 'website' && S.sid === sid && S.project) {
      wrecRefreshStepsPanel(S.project, disabled || wrecBusy());
    }
  };

  const renderMasksOverlay = () => {
    const step = stepAt();
    const layer = $('#wrecEdLayer', ov);
    if (!step || !layer) return;
    const masks = Array.isArray(step.masks) ? step.masks : [];
    const targetRect = wrecValidRect(step.rect);

    const maskHtml = masks.map((m, mi) => {
      const r = wrecValidRect(m && m.rect);
      if (!r) return '';
      const isPwd = m.why === 'password';
      const isOn = isPwd ? true : !!m.on;
      const isManual = m.why === 'manual';
      const style = `left:${r[0] * 100}%;top:${r[1] * 100}%;width:${r[2] * 100}%;height:${r[3] * 100}%;`;
      return `
        <div class="wrec-mask ${isOn ? 'on' : 'off'} ${isPwd ? 'pwd' : ''}" data-wrec-mask="${mi}" style="${style}"
             title="${esc(isPwd ? 'password (មិនអាចបិទបាន)' : (m.why || 'mask'))}">
          <span class="wrec-mask-tag">${isPwd ? '🔒 ' : ''}${esc(m.why || 'mask')}</span>
          ${(isManual && !disabled) ? `<button type="button" class="wrec-mask-rm" data-wrec-rm-mask="${mi}" title="លុបប្រអប់ Manual (Remove)">✕</button>` : ''}
        </div>`;
    }).join('');

    const targetHtml = targetRect
      ? `<div class="wrec-target" style="left:${targetRect[0] * 100}%;top:${targetRect[1] * 100}%;width:${targetRect[2] * 100}%;height:${targetRect[3] * 100}%;"></div>`
      : '';

    layer.innerHTML = maskHtml + targetHtml;

    const infoEl = $('#wrecEdCount', ov);
    if (infoEl) {
      const onCount = masks.filter((m) => m.on || m.why === 'password').length;
      infoEl.textContent = `ព្រាល ${onCount}/${masks.length}`;
    }
  };

  const renderDialog = () => {
    drag = null;
    const list = draft.steps || [];
    if (!list.length) { close(); return; }
    if (curIdx >= list.length) curIdx = list.length - 1;
    const step = list[curIdx];
    const curProj = (S.project && S.project.id === sid) ? S.project : p;
    const dis = disabled ? 'disabled' : '';
    const imgUrl = step.id ? wrecStepThumbUrl(sid, step.id, false, `${curProj.updated || ''}-${draft.imgVer || 0}`) : '';
    const manualCount = (step.masks || []).filter((m) => m.why === 'manual').length;

    ov.innerHTML = `
      <div class="dialog wrec-dialog">
        <div class="h">
          <h3>🔒 កែប្រែប្រអប់ព្រាល — ជំហាន ${curIdx + 1}/${list.length} · <span class="wrec-kind">${esc(wrecKindLabel(step.kind))}</span> ${esc(step.label || '')}</h3>
          <span class="hint" id="wrecEdCount"></span>
          <button type="button" data-x title="បិទ (Esc)">✕</button>
        </div>
        <div class="b">
          <div class="row" style="margin-bottom:10px">
            <button type="button" class="small" id="wrecEdPrev" ${curIdx <= 0 ? 'disabled' : ''}>← ជំហានមុន</button>
            <button type="button" class="small" id="wrecEdNext" ${curIdx >= list.length - 1 ? 'disabled' : ''}>ជំហានបន្ទាប់ →</button>
            <span class="sep"></span>
            <button type="button" class="small" id="wrecEdBlurAll" ${dis}>ព្រាលទាំងអស់</button>
            <button type="button" class="small" id="wrecEdUnblurAll" ${dis}>ឈប់ព្រាលទាំងអស់</button>
            <button type="button" class="small" id="wrecEdCopyManual" ${(disabled || !manualCount) ? 'disabled' : ''}>ប្រើប្រអប់នេះលើគ្រប់ជំហាន</button>
          </div>
          <div class="wrec-ed-wrap">
            ${imgUrl
              ? `<div class="wrec-stage" id="wrecEdStage">
                  <img class="wrec-ed-img" id="wrecEdImg" src="${esc(imgUrl)}" alt="${esc(step.label || '')}" draggable="false">
                  <div class="wrec-layer" id="wrecEdLayer"></div>
                </div>`
              : '<div class="hint">គ្មានរូបភាពសម្រាប់ជំហាននេះទេ (No image for this step)</div>'}
          </div>
          <div class="hint" style="margin-top:8px">
            ចុចលើប្រអប់ដើម្បីបើក/បិទព្រាល • អូសលើផ្ទៃទំនេរដើម្បីគូរប្រអប់ព្រាលថ្មី (Manual) • ស៊ុមក្រហមគឺជាទីតាំងសកម្មភាព • ប្រអប់ពាក្យសម្ងាត់ (Password) មិនអាចបិទបានទេ។
          </div>
        </div>
      </div>`;

    loadedStepId = step.id;
    renderMasksOverlay();

    $('#wrecEdPrev', ov).addEventListener('click', () => {
      if (curIdx > 0) { curIdx--; renderDialog(); }
    });
    $('#wrecEdNext', ov).addEventListener('click', () => {
      if (curIdx < list.length - 1) { curIdx++; renderDialog(); }
    });
    $('#wrecEdBlurAll', ov).addEventListener('click', () => {
      if (disabled) return;
      (step.masks || []).forEach((m) => { m.on = true; });
      renderMasksOverlay();
      markEdited();
    });
    $('#wrecEdUnblurAll', ov).addEventListener('click', () => {
      if (disabled) return;
      (step.masks || []).forEach((m) => {
        m.on = (m.why === 'password');
      });
      renderMasksOverlay();
      markEdited();
    });
    $('#wrecEdCopyManual', ov).addEventListener('click', () => {
      if (disabled) return;
      const manuals = (step.masks || []).filter((m) => m.why === 'manual');
      if (!manuals.length) {
        toast('មិនមានប្រអប់ Manual នៅជំហាននេះទេ (No manual masks on this step)');
        return;
      }
      let added = 0;
      list.forEach((other, oi) => {
        if (oi === curIdx) return;
        if (!Array.isArray(other.masks)) other.masks = [];
        manuals.forEach((mm) => {
          const exists = other.masks.some((em) => em.why === 'manual' && em.rect && mm.rect
            && Math.abs(em.rect[0] - mm.rect[0]) < 0.001
            && Math.abs(em.rect[1] - mm.rect[1]) < 0.001
            && Math.abs(em.rect[2] - mm.rect[2]) < 0.001
            && Math.abs(em.rect[3] - mm.rect[3]) < 0.001);
          if (!exists) {
            other.masks.push(wrecCloneMask(mm));
            added++;
          }
        });
      });
      markEdited();
      toast(added
        ? `បានចម្លងប្រអប់ Manual ទៅគ្រប់ជំហានរួចរាល់ (+${added})`
        : 'ជំហានទាំងអស់មានប្រអប់ Manual នេះរួចហើយ (Already on all steps)');
    });

    const layer = $('#wrecEdLayer', ov);
    const img = $('#wrecEdImg', ov);
    if (!layer || !img) return;

    let previewEl = null;
    const clearPreview = () => {
      if (previewEl) { previewEl.remove(); previewEl = null; }
    };

    layer.addEventListener('pointerdown', (e) => {
      if (disabled) return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;

      const rmBtn = e.target.closest('[data-wrec-rm-mask]');
      if (rmBtn) {
        e.stopPropagation();
        const mi = Number(rmBtn.dataset.wrecRmMask);
        if (Array.isArray(step.masks) && mi >= 0 && mi < step.masks.length && step.masks[mi].why === 'manual') {
          step.masks.splice(mi, 1);
          renderMasksOverlay();
          const cpBtn = $('#wrecEdCopyManual', ov);
          if (cpBtn) cpBtn.disabled = !(step.masks || []).some((m) => m.why === 'manual');
          markEdited();
        }
        return;
      }

      const r = img.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return;

      const maskEl = e.target.closest('[data-wrec-mask]');
      if (maskEl) {
        drag = {
          mode: 'toggle',
          idx: Number(maskEl.dataset.wrecMask),
          pointerId: e.pointerId,
          sx: e.clientX,
          sy: e.clientY,
          stepId: step.id,
        };
        try { layer.setPointerCapture(e.pointerId); } catch { /* ignore */ }
        return;
      }

      const fx = wrecClamp01((e.clientX - r.left) / r.width);
      const fy = wrecClamp01((e.clientY - r.top) / r.height);
      drag = {
        mode: 'draw',
        pointerId: e.pointerId,
        fx,
        fy,
        stepId: step.id,
      };
      clearPreview();
      previewEl = document.createElement('div');
      previewEl.className = 'wrec-draw-preview';
      previewEl.style.left = `${fx * 100}%`;
      previewEl.style.top = `${fy * 100}%`;
      previewEl.style.width = '0%';
      previewEl.style.height = '0%';
      layer.appendChild(previewEl);
      try { layer.setPointerCapture(e.pointerId); } catch { /* ignore */ }
    });

    layer.addEventListener('pointermove', (e) => {
      if (!drag || drag.pointerId !== e.pointerId || drag.mode !== 'draw' || !previewEl) return;
      const r = img.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return;
      const cx = wrecClamp01((e.clientX - r.left) / r.width);
      const cy = wrecClamp01((e.clientY - r.top) / r.height);
      const x = Math.min(drag.fx, cx);
      const y = Math.min(drag.fy, cy);
      const w = Math.abs(cx - drag.fx);
      const h = Math.abs(cy - drag.fy);
      previewEl.style.left = `${x * 100}%`;
      previewEl.style.top = `${y * 100}%`;
      previewEl.style.width = `${w * 100}%`;
      previewEl.style.height = `${h * 100}%`;
    });

    const finishPointer = (e) => {
      if (!drag || drag.pointerId !== e.pointerId) return;
      try { layer.releasePointerCapture(e.pointerId); } catch { /* ignore */ }
      const d = drag;
      drag = null;
      clearPreview();
      if (e.type === 'pointercancel' || d.stepId !== loadedStepId) return;

      if (d.mode === 'toggle') {
        if (Math.hypot(e.clientX - d.sx, e.clientY - d.sy) >= 10) return;
        const m = (step.masks || [])[d.idx];
        if (!m) return;
        if (m.why === 'password') {
          m.on = true;
          toast('🔒 ប្រអប់ពាក្យសម្ងាត់មិនអាចបិទបានទេ (Password masks cannot be switched off)');
          return;
        }
        m.on = !m.on;
        renderMasksOverlay();
        markEdited();
        return;
      }

      if (d.mode === 'draw') {
        const r = img.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return;
        const ex = wrecClamp01((e.clientX - r.left) / r.width);
        const ey = wrecClamp01((e.clientY - r.top) / r.height);
        const x = Math.min(d.fx, ex);
        const y = Math.min(d.fy, ey);
        const w = Math.abs(ex - d.fx);
        const h = Math.abs(ey - d.fy);
        if (w * r.width < 6 || h * r.height < 6) return;
        if (!Array.isArray(step.masks)) step.masks = [];
        step.masks.push({
          rect: [wrecRound4(x), wrecRound4(y), wrecRound4(w), wrecRound4(h)],
          why: 'manual',
          on: true,
        });
        renderMasksOverlay();
        const cpBtn = $('#wrecEdCopyManual', ov);
        if (cpBtn) cpBtn.disabled = false;
        markEdited();
      }
    };

    layer.addEventListener('pointerup', finishPointer);
    layer.addEventListener('pointercancel', finishPointer);
  };

  renderDialog();
}

function wrecBindStepsEvents(p, disabled) {
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  const steps = draft.steps || [];

  $$('[data-wrec-label]', main).forEach((inp) => {
    inp.addEventListener('input', () => {
      const idx = Number(inp.dataset.wrecLabel);
      if (!steps[idx]) return;
      steps[idx].label = inp.value;
      wrecScheduleSave(sid);
    });
  });

  $$('[data-wrec-open]', main).forEach((btn) => {
    btn.addEventListener('click', () => {
      const idx = Number(btn.dataset.wrecOpen);
      wrecOpenBlurEditor(p, idx, disabled || wrecBusy());
    });
  });

  $$('[data-wrec-move]', main).forEach((btn) => {
    btn.addEventListener('click', () => {
      if (disabled || wrecBusy()) return;
      const i = Number(btn.dataset.i);
      const dir = btn.dataset.wrecMove === 'up' ? -1 : 1;
      const j = i + dir;
      if (j < 0 || j >= steps.length) return;
      const tmp = steps[i];
      steps[i] = steps[j];
      steps[j] = tmp;
      wrecRefreshStepsPanel(p, disabled || wrecBusy());
      wrecScheduleSave(sid);
    });
  });

  $$('[data-wrec-del]', main).forEach((btn) => {
    btn.addEventListener('click', () => {
      if (disabled || wrecBusy()) return;
      const idx = Number(btn.dataset.wrecDel);
      if (idx < 0 || idx >= steps.length) return;
      steps.splice(idx, 1);
      wrecRefreshStepsPanel(p, disabled || wrecBusy());
      wrecScheduleSave(sid);
    });
  });
}

function wrecReadOptions(p, draft) {
  const st = (p && p.settings) || {};
  const prev = (draft && draft.opts) || {};
  const vEl = $('#wrecVoice', main);
  const lEl = $('#wrecLang', main);
  const cEl = $('#wrecCap', main);
  const sEl = $('#wrecSecPerStep', main);
  const secVal = Number(sEl ? sEl.value : prev.seconds_per_step);
  return {
    voice: vEl ? vEl.value : (prev.voice ?? (st.voice || '')),
    lang: lEl ? lEl.value : (prev.lang ?? (p.target_lang || st.lang || 'km')),
    cap_style: cEl ? cEl.value : (prev.cap_style ?? (st.cap_style || 'box')),
    seconds_per_step: wrecSEC_PER_STEP.includes(secVal) ? secVal : 5,
    title: $('#wrecTitle', main) ? $('#wrecTitle', main).value.trim() : (prev.title || ''),
  };
}

function wrecStartRenderJob(sid, runId) {
  const c = wrecState.chain;
  c.phase = 'render';
  c.step = 4;
  api(`/projects/${encodeURIComponent(sid)}/render`, { method: 'POST', body: { format: 'mp4' } })
    .then((r) => {
      if (!c.active || c.runId !== runId) return;
      const jid = jobIdFrom(r);
      if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
      watchJob(jid, (j) => {
        if (!c.active || c.runId !== runId) return;
        c.active = false;
        if (j.status === 'done') {
          c.step = 5;
          c.failedStep = 0;
          c.error = '';
        } else {
          c.failedStep = 4;
          c.error = j.error || j.status;
        }
      });
    })
    .catch((err) => {
      if (!c.active || c.runId !== runId) return;
      c.active = false;
      c.failedStep = 4;
      c.error = err.message;
      toast(err.message, true);
      if (S.section === 'website') render(); // another project may be open: its buttons were locked too
    });
}

function wrecStartBuildJob(sid, runId, buildSettings) {
  const c = wrecState.chain;
  c.phase = 'build';
  c.step = 3;
  const body = { settings: buildSettings, stock: false };
  api(`/projects/${encodeURIComponent(sid)}/build`, { method: 'POST', body })
    .then((r) => {
      if (!c.active || c.runId !== runId) return;
      const jid = jobIdFrom(r);
      if (!jid) throw new Error('ម៉ាស៊ីនមេមិនបានផ្ញើ Job ID មកវិញទេ (Missing job id)');
      watchJob(jid, (j) => {
        if (!c.active || c.runId !== runId) return;
        if (j.status !== 'done') {
          c.active = false;
          c.failedStep = 3;
          c.error = j.error || j.status;
          return;
        }
        wrecStartRenderJob(sid, runId);
      });
    })
    .catch((err) => {
      if (!c.active || c.runId !== runId) return;
      c.active = false;
      c.failedStep = 3;
      c.error = err.message;
      toast(err.message, true);
      if (S.section === 'website') render(); // another project may be open: its buttons were locked too
    });
}

async function wrecHandleMakeScript(p, disabled) {
  if (!p || !p.id || disabled || wrecBusy()) return;
  if (((p.script && p.script.scenes) || []).length
    && !confirm('មាន Script រួចហើយ។ សរសេរឡើងវិញពីជំហានដែលបានថត និងជំនួស Script បច្ចុប្បន្ន?\n(Replace the current script?)')) return;
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  if (!(draft.steps || []).length) return;
  const opts = wrecReadOptions(p, draft);
  draft.opts = opts;

  wrecState.busy = true;
  render();
  try {
    await wrecFlushSave(sid);
    const updated = await api(`/projects/${encodeURIComponent(sid)}/recording/script`, {
      method: 'POST',
      body: { seconds_per_step: opts.seconds_per_step, lang: opts.lang, title: opts.title },
    });
    if (updated && updated.id && S.sid === sid) {
      S.project = updated;
    } else {
      await refreshProject();
    }
    wrecState.busy = false;
    toast('បានបង្កើត Script រួចរាល់ (Script generated)');
    if (S.sid !== sid) { if (S.section === 'website') render(); }
    else if (location.hash === '#script') render();
    else location.hash = '#script';
  } catch (err) {
    wrecState.busy = false;
    toast(err.message, true);
    if (S.section === 'website') render(); // another project may be open: its buttons were locked too
  }
}

async function wrecHandleBuildAndRender(p, disabled) {
  if (!p || !p.id || disabled || wrecBusy()) return;
  if (((p.script && p.script.scenes) || []).length
    && !confirm('មាន Script រួចហើយ។ សរសេរឡើងវិញពីជំហានដែលបានថត និងជំនួស Script បច្ចុប្បន្ន?\n(Replace the current script?)')) return;
  const sid = p.id;
  const draft = wrecGetDraft(sid);
  if (!(draft.steps || []).length) return;
  const opts = wrecReadOptions(p, draft);
  draft.opts = opts;

  const rec = (p.source && p.source.recording) || null;
  const st = p.settings || {};
  const aspect = (rec && rec.aspect) || (draft.form && draft.form.aspect) || st.aspect || p.aspect || '16:9';
  const buildSettings = {
    voice: opts.voice,
    aspect,
    cap_style: opts.cap_style,
    ken_burns: st.ken_burns !== false,
    preset: st.preset || 'reading',
  };

  const runId = ++wrecState.chain.runId;
  wrecState.chain = {
    active: true,
    runId,
    sid,
    phase: 'save',
    step: 1,
    failedStep: 0,
    error: '',
  };
  render();

  try {
    await wrecFlushSave(sid);
    if (!wrecState.chain.active || wrecState.chain.runId !== runId) return;

    wrecState.chain.phase = 'script';
    wrecState.chain.step = 2;
    const chainBox = $('#wrecChainBox', main);
    if (chainBox) chainBox.innerHTML = wrecChainBoxHtml(sid);

    const updated = await api(`/projects/${encodeURIComponent(sid)}/recording/script`, {
      method: 'POST',
      body: { seconds_per_step: opts.seconds_per_step, lang: opts.lang, title: opts.title },
    });
    if (!wrecState.chain.active || wrecState.chain.runId !== runId) return;
    if (updated && updated.id && S.sid === sid) S.project = updated;

    wrecStartBuildJob(sid, runId, buildSettings);
    if (S.section === 'website') render(); // another project may be open: its buttons were locked too
  } catch (err) {
    if (!wrecState.chain.active || wrecState.chain.runId !== runId) return;
    wrecState.chain.active = false;
    wrecState.chain.failedStep = wrecState.chain.step || 1;
    wrecState.chain.error = err.message;
    toast(err.message, true);
    if (S.section === 'website') render(); // another project may be open: its buttons were locked too
  }
}

function wrecBind(p, disabled) {
  if (!p || !p.id) return;
  const sid = p.id;
  if (wrecState.dialog && wrecState.dialog.sid !== sid && wrecState.dialog.close) {
    wrecState.dialog.close();
  }

  const draft = wrecSyncDraftFromProject(p);
  const isDisabled = !!(disabled || wrecBusy());

  const urlEl = $('#wrecUrl', main);
  const aspectEl = $('#wrecAspect', main);
  const syncForm = () => {
    draft.form = {
      url: urlEl ? urlEl.value : (draft.form && draft.form.url) || '',
      aspect: aspectEl ? aspectEl.value : (draft.form && draft.form.aspect) || '16:9',
      touched: true,
    };
  };
  if (urlEl) urlEl.addEventListener('input', syncForm);
  if (aspectEl) aspectEl.addEventListener('change', syncForm);

  const startBtn = $('#wrecBtnStart', main);
  if (startBtn) {
    startBtn.addEventListener('click', () => wrecStartRecording(p, disabled));
  }

  wrecBindRecBoxButtons();

  const retryBtn = $('#wrecBtnRetrySave', main);
  if (retryBtn) {
    retryBtn.addEventListener('click', () => {
      wrecFlushSave(sid).catch((err) => toast(err.message, true));
    });
  }

  wrecBindStepsEvents(p, isDisabled);

  ['#wrecTitle', '#wrecVoice', '#wrecLang', '#wrecCap', '#wrecSecPerStep'].forEach((sel) => {
    const el = $(sel, main);
    if (el) {
      el.addEventListener('change', () => {
        draft.opts = wrecReadOptions(p, draft);
      });
    }
  });

  const scriptBtn = $('#wrecBtnScript', main);
  if (scriptBtn) {
    scriptBtn.addEventListener('click', () => wrecHandleMakeScript(p, disabled));
  }

  const buildBtn = $('#wrecBtnBuildRender', main);
  if (buildBtn) {
    buildBtn.addEventListener('click', () => wrecHandleBuildAndRender(p, disabled));
  }
}
