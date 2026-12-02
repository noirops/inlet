// Inlet app: small progressive enhancements. Every page also works without JavaScript.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const page = document.body.dataset.page;
  let tour = null;
  const typing = () => ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName);

  function toast(text) {
    $$('.flash').forEach((f) => f.remove());
    const t = document.createElement('div');
    t.className = 'flash'; t.setAttribute('role', 'status');
    t.innerHTML = '<span class="pulse green" aria-hidden="true"></span><span></span>'; t.lastChild.textContent = text;
    document.body.appendChild(t); setTimeout(() => t.remove(), 3000);
  }
  const flash = $('#flash'); if (flash) setTimeout(() => flash.remove(), 5000);

  // 1. Mobile drawer
  const drawerBtn = $('[data-drawer]');
  const setDrawer = (open) => { document.body.classList.toggle('drawer-open', open); drawerBtn?.setAttribute('aria-expanded', open); drawerBtn?.setAttribute('aria-label', open ? 'Close menu' : 'Open menu'); };
  drawerBtn?.addEventListener('click', () => setDrawer(!document.body.classList.contains('drawer-open')));
  $('[data-drawer-close]')?.addEventListener('click', () => setDrawer(false));
  $$('#sidebar a').forEach((a) => a.addEventListener('click', () => setDrawer(false)));
  addEventListener('keydown', (e) => { if (e.key === 'Escape') setDrawer(false); });

  // 2. Count-up numbers (Indian digit grouping), skipped for reduced motion
  const indian = (n) => { const s = String(Math.round(n)); if (s.length <= 3) return s; const t = s.slice(-3), h = s.slice(0, -3); return h.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + t; };
  function countUp(root = document) {
    $$('[data-count]', root).forEach((el) => {
      el.classList.add('tnum');
      const to = parseInt(el.textContent.replace(/[^\d]/g, ''), 10);
      if (!to || reduce) { if (to) el.textContent = indian(to); return; }
      const t0 = performance.now(), ms = 700 + Math.min(500, to);
      const tick = (now) => { const k = Math.max(0, Math.min(1, (now - t0) / ms)); el.textContent = indian(to * ease(k)); if (k < 1) requestAnimationFrame(tick); };
      el.textContent = '0'; requestAnimationFrame(tick);
    });
  }
  countUp();

  // 3. Run breakdown bar wipes in
  $$('[data-flow]').forEach((bar) => requestAnimationFrame(() => setTimeout(() => bar.classList.add('shown'), 60)));

  // 4. Column-matching wires (check page)
  const mapper = $('#mapper');
  const COLORS = { exact: '#eeeeee', remembered: '#a0ca92', synonym: '#a0ca92', 'similar spelling': '#b8b3b0', chosen: '#eeeeee' };
  let wiresDrawn = false;
  function drawWires() {
    if (!mapper) return;
    const svg = $('svg.wires', mapper), box = mapper.getBoundingClientRect();
    const srcs = $$('.mchip.src', mapper), used = new Map();
    let out = '';
    const dsts = $$('.mchip.dst', mapper);
    dsts.forEach((dst) => { const v = $('select', dst).value; if (v) used.set(v, (used.get(v) || 0) + 1); });
    let dup = false;
    dsts.forEach((dst) => {
      const sel = $('select', dst), v = sel.value;
      dst.classList.toggle('missing', !v && dst.classList.contains('req'));
      dst.classList.toggle('dup', !!v && used.get(v) > 1);
      if (v && used.get(v) > 1) dup = true;
      if (!v) return;
      const src = srcs.find((s) => s.dataset.h === v);
      if (!src) return;
      const a = src.getBoundingClientRect(), b = dst.getBoundingClientRect();
      const x1 = a.right - box.left, y1 = a.top + a.height / 2 - box.top, x2 = b.left - box.left, y2 = b.top + b.height / 2 - box.top;
      const method = v === sel.dataset.initial ? dst.dataset.method : 'chosen';
      const c = COLORS[method] || '#eeeeee', mx = (x1 + x2) / 2;
      out += `<path pathLength="1" class="${method === 'similar spelling' ? 'similar' : ''}" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" stroke="${c}" stroke-opacity=".8"/>` +
             `<circle cx="${x1}" cy="${y1}" r="3.5" fill="${c}"/><circle cx="${x2}" cy="${y2}" r="3.5" fill="${c}"/>`;
    });
    srcs.forEach((s) => s.classList.toggle('unused', !used.has(s.dataset.h)));
    svg.classList.toggle('animate', !wiresDrawn && !reduce);
    svg.innerHTML = out;
    wiresDrawn = true;
    $('#dup-warn')?.classList.toggle('show', dup);
    const load = $('#tour-load');
    if (load && !load.dataset.serverDisabled) load.disabled = dup;
  }
  if (mapper) {
    const load = $('#tour-load'); if (load?.disabled) load.dataset.serverDisabled = '1';
    $$('select[data-map]', mapper).forEach((s) => s.addEventListener('change', drawWires));
    let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(drawWires, 120); });
    document.fonts.ready.then(drawWires); drawWires();
  }

  // 5. Upload zones: drag & drop + keyboard (the file input stays focusable)
  $$('[data-drop]').forEach((zone) => {
    const input = $('input[type=file]', zone), label = $('[data-chosen]', zone), submit = $('[data-submit]', zone.closest('form'));
    const show = () => { const f = input.files[0]; label.textContent = f ? `✓ ${f.name} · ${(f.size / 1024).toFixed(1)} KB` : ''; if (submit) submit.disabled = !f; };
    input.addEventListener('change', show);
    ['dragenter', 'dragover'].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.remove('over'); }));
    zone.addEventListener('drop', (ev) => { if (ev.dataTransfer.files.length) { input.files = ev.dataTransfer.files; show(); } });
  });

  // 6. Prevent double submits — but never lock a button when a confirm() was cancelled
  $$('form').forEach((form) => form.addEventListener('submit', (ev) => {
    if (ev.defaultPrevented) return;
    const btn = ev.submitter;
    if (btn) setTimeout(() => { btn.disabled = true; btn.dataset.locked = '1'; }, 0);
  }));
  addEventListener('pageshow', () => $$('[data-locked]').forEach((b) => { b.disabled = false; delete b.dataset.locked; }));

  // 7. Review screen: unticked columns are disabled; a unique key is always required
  $$('[data-row]').forEach((row) => {
    const keep = $('[data-keep]', row), req = $('input[name^="req_"]', row), key = $('input[name^="key_"]', row);
    const controls = $$('input[type=text], select, input[name^="req_"], input[name^="key_"]', row);
    const sync = () => {
      row.classList.toggle('excluded', !keep.checked);
      controls.forEach((c) => { c.disabled = !keep.checked; });
      if (keep.checked && key && req) { if (key.checked) req.checked = true; req.disabled = key.checked; }
    };
    keep?.addEventListener('change', sync); key?.addEventListener('change', sync); sync();
  });

  // 8. Copy buttons (folder paths)
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const ta = Object.assign(document.createElement('textarea'), { value: text }); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); ta.remove(); return ok;
    }
  }
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-copy]'); if (!btn) return;
    const ok = await copyText(btn.dataset.copy);
    const ico = $('.ico', btn);
    if (ok) { btn.classList.add('copied'); if (ico) ico.textContent = 'Copied'; toast('Folder path copied'); setTimeout(() => { btn.classList.remove('copied'); if (ico) ico.textContent = 'Copy'; }, 1800); }
    else toast('Copy blocked by the browser — select the path instead');
  });

  // 9. Frosted inspector drawer: look inside a sample or a run without leaving the list
  const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  let insp = null;
  function buildInspector() {
    const wrap = document.createElement('div');
    wrap.innerHTML = `<div class="insp-scrim" data-insp-close></div>
      <aside class="inspector" role="dialog" aria-modal="true" aria-labelledby="insp-title">
        <div class="insp-head"><span class="eyebrow" id="insp-kicker"></span>
          <div class="insp-nav"><button type="button" data-insp-step="-1" aria-label="Previous">←</button><span class="insp-pos" id="insp-pos"></span>
          <button type="button" data-insp-step="1" aria-label="Next">→</button><button type="button" data-insp-close aria-label="Close">✕</button></div></div>
        <h2 class="insp-title" id="insp-title"></h2><div class="insp-sub" id="insp-sub"></div>
        <div class="insp-body" id="insp-body"></div><div class="insp-actions" id="insp-actions"></div>
      </aside>`;
    document.body.append(...wrap.children);
    $$('[data-insp-close]').forEach((b) => b.addEventListener('click', closeInspector));
    $$('[data-insp-step]').forEach((b) => b.addEventListener('click', () => stepInspector(+b.dataset.inspStep)));
  }
  function triggers(kind) { return [...new Set($$(`[data-inspect^="${kind}:"]`).map((el) => el.dataset.inspect))]; }
  async function openInspector(key, opener) {
    if (!$('.inspector')) buildInspector();
    const [kind, id] = key.split(':');
    const list = triggers(kind), idx = list.indexOf(key);
    insp = { key, kind, list, idx, opener: insp?.opener || opener };
    document.body.classList.add('insp-open');
    $('#insp-pos').textContent = `${idx + 1} / ${list.length}`;
    $('[data-insp-step="-1"]').disabled = idx <= 0; $('[data-insp-step="1"]').disabled = idx >= list.length - 1;
    $('#insp-body').innerHTML = '<div class="insp-loading">Reading…</div>'; $('#insp-actions').innerHTML = '';
    const url = kind === 'sample' ? `/api/samples/${encodeURIComponent(id)}/inspect` : `/api/runs/${encodeURIComponent(id)}/inspect`;
    let d;
    try { const r = await fetch(url); if (!r.ok) throw new Error(r.status); d = await r.json(); } catch (e) { $('#insp-body').innerHTML = '<div class="insp-loading">Couldn’t load this item.</div>'; return; }
    if (insp?.key !== key) return;
    const spec = `<div class="insp-spec"><dl>${d.spec.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></div>`;
    let main = '';
    if (kind === 'sample') {
      $('#insp-kicker').textContent = `${d.domain} · sample file`; $('#insp-title').textContent = d.title; $('#insp-sub').textContent = d.file;
      main += d.anomalies.length ? `<section><h3>What Inlet will fix or flag</h3><ul class="insp-list warn">${d.anomalies.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></section>` : '';
      main += d.notes.length ? `<section><h3>Cleaned while reading</h3><ul class="insp-list">${d.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul></section>` : '';
      main += `<section><h3>Detected types</h3><div class="insp-types">${d.types.map(([h, t, c]) => `<span>${esc(h)}</span><span>${esc(t)}${c < 100 ? ` · ${c}%` : ''}</span>`).join('')}</div></section>`;
      main += `<section><h3>First rows</h3><div class="insp-preview"><table><thead><tr>${d.headers.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${d.preview.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></section>`;
      $('#insp-actions').innerHTML = `<form method="post" action="/new" style="margin:0"><input type="hidden" name="sample" value="${esc(d.file)}"><button class="btn btn-light" type="submit">Use this file <span class="arrow" aria-hidden="true">→</span></button></form><a class="btn btn-ghost" href="/samples/${esc(d.file)}" download>Download</a>`;
    } else {
      $('#insp-kicker').innerHTML = `<span class="status ${esc(d.status)}"><span class="pulse ${d.status === 'success' ? 'green' : (['undone', 'skipped'].includes(d.status) ? 'grey' : '')}"></span>${esc(d.status_label)}</span>`;
      $('#insp-title').textContent = d.title; $('#insp-sub').textContent = d.message || '';
      main += `<section><h3>Where the rows went</h3><div class="insp-counts">${d.counts.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div></section>`;
      main += d.notes.length ? `<section><h3>Fixed automatically</h3><ul class="insp-list">${d.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul></section>` : '';
      main += d.aside.length ? `<section><h3>Set aside</h3><ul class="insp-list warn">${d.aside.map(([l, w]) => `<li><b>line ${esc(l)}</b>${esc(w)}</li>`).join('')}</ul></section>` : '';
      $('#insp-actions').innerHTML = `<a class="btn btn-light" href="/runs/${d.id}">Open full report <span class="arrow" aria-hidden="true">→</span></a>${['success', 'partial'].includes(d.status) ? `<a class="btn btn-ghost" href="/pipelines/${d.pipeline_id}/data?run=${d.id}">See rows</a>` : ''}`;
    }
    $('#insp-body').innerHTML = spec + `<div class="insp-main">${main}</div>`;
    $('.insp-head [data-insp-close]').focus({ preventScroll: true });
  }
  function stepInspector(d) { if (!insp) return; const n = insp.idx + d; if (n >= 0 && n < insp.list.length) openInspector(insp.list[n]); }
  function closeInspector() { if (!insp) return; document.body.classList.remove('insp-open'); insp.opener?.focus?.(); insp = null; }
  addEventListener('keydown', (e) => {
    if (!insp) return;
    if (e.key === 'Escape') closeInspector();
    else if (e.key === 'ArrowRight' && !typing()) stepInspector(1);
    else if (e.key === 'ArrowLeft' && !typing()) stepInspector(-1);
  });
  document.addEventListener('click', (e) => {
    const t = e.target.closest('button[data-inspect]');
    if (t) { e.preventDefault(); openInspector(t.dataset.inspect, t); }
  });

  // 10. Table rows: open the inspector (runs) or the run page; real links keep keyboard and Cmd-click
  document.addEventListener('click', (e) => {
    const tr = e.target.closest('tr[data-href]');
    if (!tr || e.target.closest('a, button, input, select') || getSelection().toString()) return;
    if (e.metaKey || e.ctrlKey) { window.open(tr.dataset.href, '_blank'); return; }
    if (tr.dataset.inspect) openInspector(tr.dataset.inspect, tr.querySelector('a') || tr); else location.href = tr.dataset.href;
  });

  // 10. Architecture page: the traveller runs the full height of the stage line
  const line = $('.stage-line'); if (line) line.style.setProperty('--travel', line.clientHeight + 'px');

  // 11. Live refresh: when an inbox file is processed, swap in the new content (no full reload)
  if (document.body.hasAttribute('data-live')) {
    let last = null;
    const poll = async () => {
      if (document.hidden) return;
      try {
        const { id } = await (await fetch('/api/latest-run')).json();
        if (last !== null && id > last && !typing() && !tour) {
          const html = await (await fetch(location.href)).text();
          const fresh = new DOMParser().parseFromString(html, 'text/html').querySelector('.content');
          if (fresh) { $('.content').replaceWith(fresh); countUp(fresh); toast(`New file processed — run #${id}`); }
        }
        last = id;
      } catch (e) { /* server restarting */ }
    };
    poll(); setInterval(poll, 4000);
  }

  // 12. Spotlight tour — only when asked for ("Show me around")
  const TOURS = {
    dashboard: [['#nav-new', 'Start here. Show Inlet one sample file.'], ['#journey-card', 'Your three steps. Each one ticks off as you finish it.'],
      ['#pipes', 'One card for each kind of file you receive.'], ['#recent', 'Every processed file appears here, live.']],
    new: [['#tour-drop', 'Drop a spreadsheet here…'], ['#tour-samples', '…or pick a ready-made messy one.']],
    review: [['#tour-types', 'Inlet guessed each column. Change a type if it looks wrong.'], ['#tour-key', 'Tick the column that identifies a row, like Order ID.'], ['#tour-create', 'Creates the table. Nothing is loaded yet.']],
    check: [['#tour-dry', 'A preview of what loading will do.'], ['#mapper', 'Lines connect this file to your pipeline. Fix any match on the right.'], ['#tour-load', 'Load it. Bad rows wait aside; nothing duplicates.']],
    run: [['#tour-flow', 'Where every row went.'], ['#tour-undo', 'Changed your mind? Undo the whole run.']],
    pipeline: [['#tour-inbox', 'Copy files into this folder. They load by themselves.']],
  };
  function endTour() {
    if (!tour) return;
    tour.els.forEach((e) => e.remove());
    removeEventListener('resize', tour.place); removeEventListener('scroll', tour.place); removeEventListener('keydown', tour.key);
    tour.opener?.focus(); tour = null;
  }
  function startTour(steps, opener) {
    steps = steps.filter(([sel]) => { const el = $(sel); return el && el.getClientRects().length; });
    if (!steps.length) { toast('Nothing to point out on this page'); return; }
    endTour();
    const hole = document.createElement('div'); hole.className = 'tour-hole';
    const tip = document.createElement('div'); tip.className = 'tour-tip'; tip.setAttribute('role', 'dialog'); tip.setAttribute('aria-live', 'polite');
    document.body.append(hole, tip);
    let i = 0;
    const place = () => {
      const r = $(steps[i][0]).getBoundingClientRect(), pad = 6;
      Object.assign(hole.style, { left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px' });
      const below = r.bottom + 16 + tip.offsetHeight < innerHeight;
      Object.assign(tip.style, { top: (below ? r.bottom + 14 : Math.max(12, r.top - 14 - tip.offsetHeight)) + 'px', left: Math.min(innerWidth - 312, Math.max(12, r.left)) + 'px' });
    };
    const show = () => {
      const el = $(steps[i][0]), r = el.getBoundingClientRect();
      if (r.top < 70 || r.bottom > innerHeight - 170) scrollTo({ top: scrollY + r.top - 120, behavior: reduce ? 'auto' : 'smooth' });
      tip.innerHTML = `<span class="tn">${i + 1} / ${steps.length}</span><p></p><div class="tb"><div class="tour-dots">${steps.map((_, j) => `<i class="${j === i ? 'on' : ''}"></i>`).join('')}</div>` +
        `<button class="skip" type="button">Close</button><button class="next" type="button">${i === steps.length - 1 ? 'Got it' : 'Next'}</button></div>`;
      $('p', tip).textContent = steps[i][1];
      $('.next', tip).onclick = () => { i++; i < steps.length ? show() : endTour(); };
      $('.skip', tip).onclick = endTour;
      $('.next', tip).focus({ preventScroll: true });
      requestAnimationFrame(place); setTimeout(place, 350);
    };
    const key = (e) => { if (e.key === 'Escape') endTour(); else if (e.key === 'ArrowRight' && !typing()) $('.next', tip)?.click(); };
    tour = { els: [hole, tip], place, key, opener };
    addEventListener('resize', place); addEventListener('scroll', place, { passive: true }); addEventListener('keydown', key);
    show();
    localStorage.setItem('inlet-tour-seen', '1');
    $('[data-tour-start]')?.classList.remove('fresh');
  }
  const helpBtn = $('[data-tour-start]');
  if (helpBtn) {
    if (!localStorage.getItem('inlet-tour-seen')) helpBtn.classList.add('fresh');   // a quiet beacon instead of auto-dimming
    helpBtn.addEventListener('click', () => { setDrawer(false); startTour(TOURS[page] || [['#nav-new', 'Start here. Show Inlet one sample file.'], ['#nav-samples', 'Messy sample files to try.']], helpBtn); });
  }
})();
