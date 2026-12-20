/* ================================================================ process boxes in dialogs
 * Every progress box inside a dialog gets:
 *   - sticky: it stays pinned at the top of the dialog while the form scrolls under it;
 *   - hide / show: "— hide" folds it into one slim line that still shows the % and the bar;
 *     "▸ show" opens it again. The choice is remembered per box.
 * Works by watching the dialog container, so every dialog (old and new) is covered without changing it.
 * The voice panel (VoiceProg) and the download dialog already have their own hide button: left alone.
 */
(() => {
  const SEL = [
    '#asMsg',      // AI Studio: generate script / detect
    '#asSugNote',  // AI Studio: ✨ suggest with AI
    '#alProgBox',  // audio library
    '#bxProgBox',  // batch export
    '#hlProgBox',  // highlights
    '#rfProgBox',  // reframe
    '#trProgBox',  // translate / dubbing
    '#nrBox',      // noise / voice clean-up
    '#afxProg',    // AI effects
    '#dvAiProg',   // Text -> video: AI script writer
    '#acProg',     // auto captions
    '#thProg',     // thumbnail
    '.dvp',        // the big video / export progress view
  ].join(',');
  const KEY = 'procbox.min.';
  const remember = {
    get(k) { try { return localStorage.getItem(KEY + k) === '1'; } catch { return false; } },
    set(k, v) { try { localStorage.setItem(KEY + k, v ? '1' : '0'); } catch { /* private window */ } },
  };

  const keyOf = el => el.id || (el.classList.contains('dvp') ? 'dvp' : 'box');

  // the box's own text, without our header
  function bodyText(el) {
    let t = '';
    for (const n of el.childNodes) {
      if (n.nodeType === 1 && n.classList.contains('proc-head')) continue;
      t += ' ' + (n.textContent || '');
    }
    return t.replace(/\s+/g, ' ').trim();
  }

  function isShown(el) {
    for (let x = el; x && x !== document.body; x = x.parentElement) {
      if (x.classList.contains('hidden')) return false;
    }
    return true;
  }

  function enhance(el) {
    // some screens set box.textContent / innerHTML, which removes the header: it is simply added again
    if (el.querySelector(':scope > .proc-head')) return;
    el.classList.add('proc-box');
    const head = document.createElement('div');
    head.className = 'proc-head';
    head.innerHTML = '<span class="proc-sum"></span><button type="button" class="proc-toggle" title="Hide or show this progress"></button>';
    el.prepend(head);
    head.querySelector('.proc-toggle').addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      const min = !el.classList.contains('proc-min');
      el.classList.toggle('proc-min', min);
      remember.set(keyOf(el), min);
      refresh(el);
    });
    el.classList.toggle('proc-min', remember.get(keyOf(el)));
    refresh(el);
  }

  function refresh(el) {
    const text = bodyText(el);
    const on = !!text && isShown(el);
    el.toggleAttribute('data-proc-on', on);
    const min = el.classList.contains('proc-min');
    const btn = el.querySelector(':scope > .proc-head .proc-toggle');
    const sum = el.querySelector(':scope > .proc-head .proc-sum');
    if (!btn || !sum) return;
    btn.textContent = min ? '▸ show' : '— hide';
    if (!min) { sum.textContent = ''; return; }
    // folded: one line with the percentage first, then the start of the current step
    const pct = (text.match(/(\d{1,3})\s*%/) || [])[1];
    const ring = el.querySelector('.dvp-pct b');
    const p = ring ? ring.textContent : pct;
    const rest = text.replace(/\d{1,3}\s*%/, '').replace(/^[\s·|-]+/, '');
    sum.textContent = `⏳ ${p != null && p !== '' ? p + '%' : ''}${rest ? ' · ' + rest.slice(0, 90) : ''}`;
  }

  let queued = false;
  function scan() {
    queued = false;
    const root = document.getElementById('modalBody');
    if (!root) return;
    root.querySelectorAll(SEL).forEach(enhance);
    root.querySelectorAll('.proc-box').forEach(refresh);
  }
  function later() {
    if (!queued) { queued = true; requestAnimationFrame(scan); }
  }

  function start() {
    const root = document.getElementById('modalBody');
    if (!root) return;
    // only the dialog area is watched (not the timeline), and at most once per frame
    new MutationObserver(muts => {
      for (const m of muts) {
        const t = m.target.nodeType === 1 ? m.target : m.target.parentElement;
        if (t && t.closest && t.closest('.proc-head')) continue;  // our own summary changing
        later();
        return;
      }
    }).observe(root, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class'] });
    later();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
