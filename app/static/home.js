// Inlet home page. Plain JavaScript, no libraries.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const onView = (el, cb, opts = {}) => new IntersectionObserver((es) => es.forEach((e) => cb(e.isIntersecting, e)), opts).observe(el);

  function toast(text) {
    $$('.toast').forEach((t) => t.remove());
    const t = document.createElement('div');
    t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = text;
    Object.assign(t.style, { position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)', zIndex: 60, background: '#eeeeee', color: '#101010', padding: '10px 16px', borderRadius: '9999px', font: '500 13.5px/1 Geist, sans-serif' });
    document.body.appendChild(t); setTimeout(() => t.remove(), 2200);
  }

  // ── nav: background, mobile menu, scroll-spy ──
  const nav = $('#nav'), menuBtn = $('#menu-btn');
  const onScroll = () => nav.classList.toggle('scrolled', scrollY > 8);
  addEventListener('scroll', onScroll, { passive: true }); onScroll();
  const setMenu = (open) => { nav.classList.toggle('open', open); menuBtn.setAttribute('aria-expanded', open); menuBtn.setAttribute('aria-label', open ? 'Close menu' : 'Open menu'); };
  menuBtn.addEventListener('click', () => setMenu(!nav.classList.contains('open')));
  $$('#links a').forEach((a) => a.addEventListener('click', () => setMenu(false)));
  addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });
  const spy = new Map($$('#links a').map((a) => [a.getAttribute('href').slice(1), a]));
  spy.forEach((a, id) => { const sec = document.getElementById(id); if (sec) onView(sec, (vis) => { if (vis) { spy.forEach((x) => x.classList.remove('active')); a.classList.add('active'); } }, { rootMargin: '-45% 0px -50% 0px' }); });

  // ── HERO headline: a fixed-width slot reel (no layout shift) with a pinned caret ──
  const slot = $('#slot'), reel = $('#reel'), caret = $('#caret');
  const words = $$('span', reel);
  let wordI = 0, reelTimer = null, heroVisible = true;
  function measureSlot() {
    const widest = Math.max(...words.map((w) => w.scrollWidth));
    slot.style.setProperty('--slot-w', Math.ceil(widest + 8) + 'px');
    placeCaret();
  }
  function placeCaret() { caret.style.setProperty('--caret-x', words[wordI].scrollWidth + 'px'); }
  function spin() {
    wordI = (wordI + 1) % words.length;
    reel.style.transform = `translateY(${-wordI * 1.04}em)`;
    placeCaret();
  }
  function startReel() { if (reduce || reelTimer) return; reelTimer = setInterval(() => { if (heroVisible && !document.hidden) spin(); }, 2600); }
  document.fonts.ready.then(() => { measureSlot(); startReel(); });
  addEventListener('resize', measureSlot);

  // ── HERO 3D: a small perspective renderer on a 2D canvas ──
  const canvas = $('#flow'), ctx = canvas.getContext('2d'), stage = $('#stage');
  const DEG = Math.PI / 180, BASE_YAW = -18 * DEG, BASE_PITCH = 11 * DEG, OFFSET_Y = -24, FLOOR = 150;
  let W = 0, H = 0, S = 1;
  function resize() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    W = stage.clientWidth; H = stage.clientHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    S = Math.min(W / (W < 700 ? 1480 : 1220), H / 480);   // narrow screens: zoom out so the cylinder fits
    if (reduce) drawScene(6);
  }
  let yaw = BASE_YAW, pitch = BASE_PITCH, tYaw = BASE_YAW, tPitch = BASE_PITCH;
  let dragging = false, lastX = 0, lastY = 0, lastTouch = 0, dragYaw = 0, dragPitch = 0;
  stage.addEventListener('pointermove', (e) => {
    const r = stage.getBoundingClientRect();
    const mx = (e.clientX - r.left) / r.width - 0.5, my = (e.clientY - r.top) / r.height - 0.5;
    if (dragging) {
      dragYaw += (e.clientX - lastX) * 0.005; dragPitch += (e.clientY - lastY) * 0.003;
      lastX = e.clientX; lastY = e.clientY; lastTouch = performance.now();
    }
    tYaw = clamp(BASE_YAW + mx * 0.2 + dragYaw, -28 * DEG, 28 * DEG);
    tPitch = clamp(BASE_PITCH + my * 0.1 + dragPitch, -18 * DEG, 18 * DEG);
    if (reduce && dragging) { yaw = tYaw; pitch = tPitch; drawScene(6); }
  });
  canvas.addEventListener('pointerdown', (e) => { dragging = true; lastX = e.clientX; lastY = e.clientY; canvas.classList.add('dragging'); canvas.setPointerCapture(e.pointerId); });
  const endDrag = () => { dragging = false; lastTouch = performance.now(); canvas.classList.remove('dragging'); };
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach((t) => canvas.addEventListener(t, endDrag));
  canvas.addEventListener('dblclick', () => { dragYaw = dragPitch = 0; tYaw = BASE_YAW; tPitch = BASE_PITCH; if (reduce) { yaw = tYaw; pitch = tPitch; drawScene(6); } });
  stage.addEventListener('pointerleave', () => { if (!dragging) { tYaw = clamp(BASE_YAW + dragYaw, -28 * DEG, 28 * DEG); tPitch = clamp(BASE_PITCH + dragPitch, -18 * DEG, 18 * DEG); } });

  function project(x, y, z) {
    y += OFFSET_Y;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const X = x * cy - z * sy; let Z = x * sy + z * cy;
    const Y = y * cp - Z * sp; Z = y * sp + Z * cp;
    const k = 1000 / Math.max(120, 1000 + Z);          // near-plane guard
    return [W / 2 + X * k * S, H / 2 + Y * k * S, k, Z];
  }

  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const N = innerWidth < 700 ? 140 : 240;
  const parts = Array.from({ length: N }, (_, i) => ({
    off: i / N + rnd() * 0.01, a: rnd() * Math.PI * 2, b: rnd() * Math.PI * 2, r: 60 + rnd() * 110, spinv: (rnd() - 0.5) * 5,
    lane: i % 7, col: Math.floor(i / 7) % 4, bad: rnd() < 0.07, w: 12 + rnd() * 9,
  }));
  const sstep = (t) => t * t * (3 - 2 * t);
  const lerp = (a, b, t) => a + (b - a) * t;
  function particle(p, time) {
    const t = (time * 0.04 + p.off) % 1;
    const laneY = (p.lane - 3) * 22, laneZ = (p.col - 1.5) * 32;
    const chaosY = Math.sin(p.a + time * 0.6) * p.r * 0.7, chaosZ = Math.cos(p.b + time * 0.5) * p.r;
    if (t < 0.42) { const k = t / 0.42; return { x: lerp(-600, -150, k), y: chaosY, z: chaosZ, rot: p.spinv * time + p.a, c: 0, a: Math.min(1, k * 4) }; }
    if (t < 0.52) { const k = sstep((t - 0.42) / 0.1); return { x: lerp(-150, 0, k), y: lerp(chaosY, laneY, k), z: lerp(chaosZ, laneZ, k), rot: (p.spinv * time + p.a) * (1 - k), c: k, a: 1 }; }
    if (p.bad) { const k = Math.min(1, (t - 0.52) / 0.14); return { x: lerp(0, 30, k), y: lerp(laneY, FLOOR - 8, sstep(k)), z: laneZ * (1 - k), rot: k * 0.5, c: -1, a: 1 - clamp((t - 0.62) / 0.06, 0, 1) }; }
    if (t < 0.86) { const k = (t - 0.52) / 0.34; return { x: lerp(0, 380, k), y: laneY, z: laneZ, rot: 0, c: 1, a: 1 }; }
    const k = sstep((t - 0.86) / 0.14), ang = p.a + k * 3;
    return { x: lerp(380, 470 + Math.cos(ang) * 56 * (1 - k * 0.3), k), y: lerp(laneY, 70 - k * 20, k), z: lerp(laneZ, Math.sin(ang) * 56, k), rot: 0, c: 1, a: 1 - k };
  }

  const labels = $$('.stage-label');
  const anchors = { in: [-430, -170, 0], mid: [0, -168, 0], out: [470, -140, 0], q: [20, FLOOR + 30, 0] };
  const list = [];
  function addRing(cx, cy, cz, rad, axis, count, time, rgb, size, spec) {
    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2 + time * 0.25;
      const p = axis === 'x' ? [cx, cy + Math.cos(a) * rad, cz + Math.sin(a) * rad] : [cx + Math.cos(a) * rad, cy, cz + Math.sin(a) * rad];
      const [sx, sy, k, Z] = project(...p);
      const shine = spec ? 0.55 + 0.45 * Math.max(0, -Math.cos(a + 0.9)) : 1;   // specular rim on the glass ring
      const alpha = clamp(0.7 - Z / 520, 0.15, 1) * shine;
      list.push({ Z, kind: 0, sx, sy, r: size * k * S + 0.4, rgb, alpha });
      mirror(p[0], p[1], p[2], (rx, ry, rk, f) => mirrorList.push({ kind: 0, sx: rx, sy: ry, r: size * rk * S + 0.3, rgb, alpha: alpha * f }));
    }
  }
  // mirror floor: anything above the floor gets a faint reflection that fades with height
  const mirrorList = [];
  function mirror(x, y, z, push) {
    if (y >= FLOOR) return;
    const f = 0.16 * clamp(1 - (FLOOR - y) / 280, 0, 1);
    if (f <= 0.01) return;
    const [rx, ry, rk] = project(x, 2 * FLOOR - y, z);
    push(rx, ry, rk, f);
  }
  function drawChip(sx, sy, k, q, p, fade) {
    const w = p.w * k * S, h = 7 * k * S, rr = Math.min(h / 2, 2.5 * k);
    ctx.save(); ctx.translate(sx, sy); ctx.rotate(q.rot);
    if (q.c === -1) { ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = `rgba(238,96,24,${0.95 * q.a * fade})`; }
    else if (q.c > 0.5) { ctx.globalCompositeOperation = 'lighter'; ctx.fillStyle = `rgba(238,240,236,${0.6 * q.a * fade})`; }
    else { ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = p.bad ? `rgba(238,96,24,${0.8 * q.a * fade})` : `rgba(184,179,176,${(0.3 + 0.35 * k) * q.a * fade})`; }
    ctx.beginPath(); ctx.roundRect ? ctx.roundRect(-w / 2, -h / 2, w, h, rr) : ctx.rect(-w / 2, -h / 2, w, h); ctx.fill();
    ctx.restore();
  }
  function drawScene(time) {
    list.length = 0; mirrorList.length = 0;
    const fill = (time * 0.04) % 1;
    for (let j = 0; j < 8; j++) addRing(470, 110 - j * 26, 0, 76, 'y', 44, j % 2 ? time : -time, j / 8 < fill + 0.15 ? '160,202,146' : '238,234,229', j === 7 ? 1.6 : 1.1, false);
    addRing(0, 0, 0, 132, 'x', 96, time, '238,234,229', 1.7, true);
    addRing(0, 0, 0, 114, 'x', 64, -time * 1.3, '184,179,176', 1, true);
    for (const p of parts) {
      const q = particle(p, time);
      if (q.a <= 0.01) continue;
      const [sx, sy, k, Z] = project(q.x, q.y, q.z);
      list.push({ Z, kind: 1, sx, sy, k, q, p });
      mirror(q.x, q.y, q.z, (rx, ry, rk, f) => mirrorList.push({ kind: 1, sx: rx, sy: ry, k: rk, q, p, f }));
    }
    list.sort((a, b) => b.Z - a.Z);                    // painter's algorithm: far → near
    ctx.clearRect(0, 0, W, H);
    // the floor: a soft pool of light, then the reflections under it
    const [fx, fy] = project(60, FLOOR, 0);
    const pool = ctx.createRadialGradient(fx, fy, 0, fx, fy, W * 0.42);
    pool.addColorStop(0, 'rgba(238,234,229,.07)'); pool.addColorStop(1, 'rgba(238,234,229,0)');
    ctx.save(); ctx.translate(fx, fy); ctx.scale(1, 0.16); ctx.translate(-fx, -fy);
    ctx.fillStyle = pool; ctx.fillRect(fx - W * 0.45, fy - W * 0.45, W * 0.9, W * 0.9); ctx.restore();
    for (const m of mirrorList) {
      if (m.kind === 0) { ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = `rgba(${m.rgb},${m.alpha.toFixed(3)})`; ctx.beginPath(); ctx.arc(m.sx, m.sy, m.r, 0, Math.PI * 2); ctx.fill(); }
      else drawChip(m.sx, m.sy, m.k, m.q, m.p, m.f);
    }
    ctx.globalCompositeOperation = 'source-over';
    // set-aside tray, sitting on the floor
    ctx.strokeStyle = 'rgba(238,96,24,.5)'; ctx.setLineDash([3, 4]); ctx.beginPath();
    [[-40, FLOOR, -40], [100, FLOOR, -40], [100, FLOOR, 40], [-40, FLOOR, 40], [-40, FLOOR, -40]].forEach(([x, y, z], i) => { const [sx, sy] = project(x, y, z); i ? ctx.lineTo(sx, sy) : ctx.moveTo(sx, sy); });
    ctx.stroke(); ctx.setLineDash([]);
    for (const it of list) {
      if (it.kind === 0) {
        ctx.globalCompositeOperation = 'source-over';
        ctx.fillStyle = `rgba(${it.rgb},${it.alpha.toFixed(2)})`;
        ctx.beginPath(); ctx.arc(it.sx, it.sy, it.r, 0, Math.PI * 2); ctx.fill();
        continue;
      }
      drawChip(it.sx, it.sy, it.k, it.q, it.p, 1);
    }
    ctx.globalCompositeOperation = 'source-over';
    labels.forEach((el) => { const [sx, sy] = project(...anchors[el.dataset.anchor]); el.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -50%)`; });
  }

  let rafId = 0, last = 0, clock = 0, running = false;
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000 || 0.016); last = now;
    clock += dt;
    if (!dragging && now - lastTouch > 1800) {           // spring back after 1.8s idle
      dragYaw *= Math.exp(-2 * dt); dragPitch *= Math.exp(-2 * dt);
      tYaw = clamp(tYaw + (BASE_YAW + dragYaw - tYaw) * (1 - Math.exp(-2 * dt)), -28 * DEG, 28 * DEG);
      tPitch = clamp(tPitch + (BASE_PITCH + dragPitch - tPitch) * (1 - Math.exp(-2 * dt)), -18 * DEG, 18 * DEG);
    }
    const k = 1 - Math.exp(-5 * dt);                     // frame-rate independent smoothing
    yaw += (tYaw - yaw) * k; pitch += (tPitch - pitch) * k;
    drawScene(clock);
    rafId = requestAnimationFrame(frame);
  }
  const start = () => { if (running || reduce) return; running = true; last = performance.now(); rafId = requestAnimationFrame(frame); };
  const stop = () => { running = false; cancelAnimationFrame(rafId); };
  resize(); addEventListener('resize', resize);
  if (reduce) { canvas.style.cursor = 'default'; drawScene(6); }
  onView(stage, (vis) => { heroVisible = vis; vis && !document.hidden ? start() : stop(); });
  document.addEventListener('visibilitychange', () => (document.hidden || !heroVisible ? stop() : start()));

  // ── LIVE DEMO WORKBENCH (real engine via POST /api/demo) ──
  const base = [
    ['OD-2041', '2026-03-03', 'Ananya Sharma', '9876543210', 'Jalandhar', 1299],
    ['OD-2042', '2026-03-04', 'Rohan Verma', '9812345678', 'Pune', 124999],
    ['OD-2043', '2026-03-05', 'Kavya Iyer', '9988776655', 'Delhi', 449],
    ['OD-2044', '2026-03-07', 'Arjun Mehta', '9123456780', 'Mumbai', 2598],
    ['OD-2045', '2026-03-12', 'Priya Nair', '9001122334', 'Kochi', 899],
    ['OD-2046', '2026-03-15', 'Kabir Singh', '9090909090', 'Jaipur', 3499],
  ];
  const MESSES = [['extra spaces', 'trimmed'], ['₹ amounts', 'plain numbers'], ['phone formats', '10 digits'], ['mixed dates', 'one date format'],
    ['report title', 'skipped'], ['renamed columns', 'matched'], ['NA and blanks', 'empty values'], ['duplicate row', 'merged'],
    ['Excel-broken phone', 'set aside', 1], ['impossible date', 'set aside', 1]];
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const inr = (n) => { const s = String(Math.floor(n)), t = s.slice(-3), h = s.slice(0, -3); return (h ? h.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' : '') + t + '.00'; };
  const q = (v) => (/[",]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
  const dmy = (iso) => { const [y, m, d] = iso.split('-'); return `${d}/${m}/${y}`; };
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  function messyCSV(L) {
    const header = L >= 6 ? ['Order ID', 'Order Date', 'Cust. Name', 'Phone', 'City', 'Amount (₹)'] : ['Order ID', 'Order Date', 'Customer Name', 'Mobile No', 'City', 'Amount'];
    const lines = [];
    if (L >= 5) lines.push('ShopKart Seller Hub — Orders, March 2026', '');
    lines.push(header.join(','));
    const rows = base.map((r, i) => {
      let [id, date, name, phone, city, amt] = r;
      if (L >= 1 && i % 2 === 0) name = '  ' + name.replace(' ', '   ') + ' ';
      const amount = L >= 2 ? (i % 3 === 1 ? 'Rs. ' + inr(amt) : '₹' + inr(amt)) : amt.toFixed(2);
      if (L >= 3) phone = [`+91 ${phone.slice(0, 5)} ${phone.slice(5)}`, `0${phone.slice(0, 5)}-${phone.slice(5)}`, `91${phone}`][i % 3];
      let d = dmy(date);
      if (L >= 4) { const [y, m, dd] = date.split('-'); d = [dmy(date), date, `${dd}-${months[+m - 1]}-${y}`][i % 3]; }
      if (L >= 7 && (i === 2 || i === 4)) city = i === 2 ? 'NA' : '-';
      if (L >= 9 && i === 4) phone = '9.00112E+09';
      if (L >= 10 && i === 5) d = '31/02/2026';
      return [id, d, name, phone, city, amount].map(q).join(',');
    });
    lines.push(...rows);
    if (L >= 8) lines.splice(lines.length - 2, 0, rows[3]);
    if (L >= 5) lines.push(`,,,,Grand Total,"₹${inr(base.reduce((s, r) => s + r[5], 0))}"`);
    return lines.join('\n');
  }

  const raw = $('#raw'), out = $('#out'), fixes = $('#fixes'), badge = $('#mess-badge');
  let level = -1, view = 'table', data = null, prevLines = [], prevRows = new Map(), ctrl = null, timer = null;
  const heads = ['id', 'date', 'customer', 'phone', 'city', 'amount'];

  function renderRaw(lines, d) {
    const bad = new Set(d.bad.map((b) => b.line)), good = new Set(d.rows.map((r) => r.line));
    while (raw.children.length > lines.length) raw.lastChild.remove();
    lines.forEach((ln, i) => {
      let el = raw.children[i];
      if (!el) { el = document.createElement('span'); el.className = 'ln'; raw.appendChild(el); }
      const no = i + 1;
      if (prevLines[i] !== ln) {
        el.innerHTML = `<span class="no">${no}</span>${esc(ln) || ' '}`;
        el.classList.remove('new'); void el.offsetWidth; el.classList.add('new');
      }
      el.dataset.line = no;
      el.classList.toggle('badl', bad.has(no));
      el.classList.toggle('junk', !good.has(no) && !bad.has(no));
    });
    prevLines = lines;
  }
  function renderOut() {
    if (!data) return;
    $('#aside-n').textContent = data.bad.length;
    if (view === 'table') {
      $('#out-h').textContent = 'mysql · orders';
      // city sits under the customer name so all six columns fit without sideways scrolling
      out.innerHTML = `<table><thead><tr><th>id</th><th>date</th><th>customer · city</th><th>phone</th><th class="num">amount</th></tr></thead><tbody>${
        data.rows.map((r) => { const [id, d, name, ph, city, amt] = r.values;
          return `<tr data-line="${r.line}"><td>${esc(id)}</td><td>${esc(d)}</td><td><span class="nm">${esc(name)}</span><span class="ct">${esc(city)}</span></td><td>${esc(ph)}</td><td class="num">${esc(amt)}</td></tr>`; }).join('')}</tbody></table>`;
    } else if (view === 'sql') {
      $('#out-h').textContent = 'sql · what gets run';
      const cols = data.columns.join(', ');
      out.innerHTML = `<pre>${data.rows.map((r) => `<span data-line="${r.line}"><span class="k">INSERT INTO</span> orders (${cols})\n  <span class="k">VALUES</span> (${r.values.map((v) => (v === '—' ? 'NULL' : `'${esc(v)}'`)).join(', ')});\n</span>`).join('')}</pre>`;
    } else if (view === 'json') {
      $('#out-h').textContent = 'json · clean rows';
      out.innerHTML = `<pre>${esc(JSON.stringify(data.rows.map((r) => Object.fromEntries(data.columns.map((c, i) => [c, r.values[i] === '—' ? null : r.values[i]]))), null, 2))}</pre>`;
    } else {
      $('#out-h').textContent = 'set aside · with reasons';
      out.innerHTML = data.bad.length
        ? data.bad.map((b) => `<div class="aside-row" data-line="${b.line}"><span>line ${b.line}</span><span>${esc(b.errors.map((e) => e.replace(/^[a-z_]+: /, '')).join(' · '))}</span></div>`).join('')
        : '<div class="empty-out">Nothing set aside. Turn the dial past 8.</div>';
    }
    // only rows whose values changed get the entrance highlight
    $$('tr[data-line]', out).forEach((tr) => {
      const key = tr.firstChild.textContent, sig = tr.textContent;
      if (prevRows.get(key) !== sig) tr.animate([{ background: 'rgba(160,202,146,.18)' }, { background: 'transparent' }], { duration: 700, easing: 'ease-out' });
      prevRows.set(key, sig);
    });
  }
  async function renderDemo(L) {
    const text = messyCSV(L);
    ctrl?.abort(); ctrl = new AbortController();
    try {
      const r = await fetch('/api/demo', { method: 'POST', body: text, headers: { 'Content-Type': 'text/csv' }, signal: ctrl.signal });
      data = await r.json();
    } catch (e) { return; }
    renderRaw(text.split('\n'), data);
    renderOut();
    badge.textContent = L ? `${L} problem${L > 1 ? 's' : ''}` : 'tidy';
    badge.classList.toggle('hot', L > 0);
    fixes.innerHTML = L ? MESSES.slice(0, L).map(([m, f, b]) => `<span class="fix"><span class="dot ${b ? 'o' : 'g'}"></span>${m} → ${f}</span>`).join('')
      : '<span class="fix-empty">No problems yet. Turn the dial.</span>';
    fixes.scrollLeft = fixes.scrollWidth;
  }

  // provenance: hover (or tap) a clean row ↔ its original line
  function highlight(line, on) {
    $$(`[data-line="${line}"]`).forEach((el) => el.classList.toggle('hl', on));
    if (on) { const src = raw.querySelector(`.ln[data-line="${line}"]`), pane = raw.parentElement; if (src && (src.offsetTop < pane.scrollTop + 34 || src.offsetTop > pane.scrollTop + pane.clientHeight - 30)) pane.scrollTo({ top: src.offsetTop - 60, behavior: 'smooth' }); }
  }
  [raw, out].forEach((box) => {
    box.addEventListener('mouseover', (e) => { const el = e.target.closest('[data-line]'); if (el) highlight(el.dataset.line, true); });
    box.addEventListener('mouseout', (e) => { const el = e.target.closest('[data-line]'); if (el) highlight(el.dataset.line, false); });
    box.addEventListener('click', (e) => { const el = e.target.closest('[data-line]'); if (!el) return; $$('.hl').forEach((x) => x.classList.remove('hl')); highlight(el.dataset.line, true); });
  });

  // output tabs (ARIA tabs with arrow keys)
  const tabs = $$('.out-tabs [role=tab]');
  function selectView(btn, focus) {
    tabs.forEach((t) => { t.setAttribute('aria-selected', t === btn); t.tabIndex = t === btn ? 0 : -1; });
    view = btn.dataset.view; prevRows.clear(); renderOut(); if (focus) btn.focus();
  }
  tabs.forEach((t, i) => {
    t.tabIndex = i ? -1 : 0;
    t.addEventListener('click', () => selectView(t));
    t.addEventListener('keydown', (e) => {
      const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
      if (d) { e.preventDefault(); selectView(tabs[(i + d + tabs.length) % tabs.length], true); }
    });
  });
  $('#copy-out').addEventListener('click', async () => {
    const txt = view === 'table' ? [heads.join(','), ...data.rows.map((r) => r.values.join(','))].join('\n') : out.innerText;
    try { await navigator.clipboard.writeText(txt); toast('Copied'); } catch (e) { toast('Copy not allowed here'); }
  });

  // the ring dial
  const dial = $('#dial'), arc = $('#arc'), knob = $('#knobdot'), ticks = $('#ticks');
  const A0 = 135, SWEEP = 270, R = 84;
  for (let i = 0; i <= 10; i++) {
    const a = (A0 + SWEEP * i / 10) * DEG, l = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    l.setAttribute('x1', 100 + Math.cos(a) * 97); l.setAttribute('y1', 100 + Math.sin(a) * 97);
    l.setAttribute('x2', 100 + Math.cos(a) * 92); l.setAttribute('y2', 100 + Math.sin(a) * 92);
    ticks.appendChild(l);
  }
  [$('.ring-track'), arc].forEach((c) => c.setAttribute('transform', `rotate(${A0} 100 100)`));
  let touched = false;
  function setLevel(L, user) {
    L = clamp(Math.round(L), 0, 10);
    if (user) touched = true;
    if (L === level) return;
    level = L;
    arc.style.strokeDasharray = `${(0.75 * L / 10).toFixed(4)} 1`;
    const a = (A0 + SWEEP * L / 10) * DEG;
    knob.setAttribute('cx', (100 + Math.cos(a) * R).toFixed(2)); knob.setAttribute('cy', (100 + Math.sin(a) * R).toFixed(2));
    $$('line', ticks).forEach((t, i) => t.classList.toggle('on', i <= L && L > 0));
    $('#dial-val').textContent = L;
    dial.setAttribute('aria-valuenow', L);
    dial.setAttribute('aria-valuetext', L ? `${L} of 10: ${MESSES[L - 1][0]}` : '0 of 10, tidy');
    $('#dial-hint').textContent = L ? MESSES[L - 1][0] : 'drag the ring · or use ← →';
    $$('.presets button').forEach((b) => b.classList.toggle('on', +b.dataset.preset === L));
    clearTimeout(timer); timer = setTimeout(() => renderDemo(L), 80);
  }
  function angleLevel(e) {
    const r = dial.getBoundingClientRect();
    const a = Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2)) / DEG;
    let s = ((a - A0) % 360 + 360) % 360;
    if (s > SWEEP) s = s > SWEEP + 45 ? 0 : SWEEP;
    return s / (SWEEP / 10);
  }
  dial.addEventListener('pointerdown', (e) => { dial.setPointerCapture(e.pointerId); dial.classList.add('dragging'); setLevel(angleLevel(e), true); });
  dial.addEventListener('pointermove', (e) => { if (dial.classList.contains('dragging')) setLevel(angleLevel(e), true); });
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach((t) => dial.addEventListener(t, () => dial.classList.remove('dragging')));
  dial.addEventListener('keydown', (e) => {
    const map = { ArrowRight: 1, ArrowUp: 1, PageUp: 2, ArrowLeft: -1, ArrowDown: -1, PageDown: -2 };
    if (e.key in map) { e.preventDefault(); setLevel(level + map[e.key], true); }
    else if (e.key === 'Home') { e.preventDefault(); setLevel(0, true); }
    else if (e.key === 'End') { e.preventDefault(); setLevel(10, true); }
  });
  $$('.presets button').forEach((b) => b.addEventListener('click', () => setLevel(+b.dataset.preset, true)));
  setLevel(0);                                           // one initial fetch

  // first time the demo comes into view, turn the dial a little by itself
  let hinted = false;
  onView($('.bench'), async (vis) => {
    if (!vis || hinted || reduce) return; hinted = true;
    for (let L = 1; L <= 5 && !touched; L++) { await new Promise((r) => setTimeout(r, 700)); if (!touched) setLevel(L); }
  }, { threshold: 0.5 });

  // ── WORKFLOW: steps (ARIA tabs) + live stage ──
  const steps = $$('.step'), scenes = $$('.scene'), DUR = [5000, 6000, 6500];
  let cur = 0, advance = null, sceneTimers = [], userPicked = false, howVisible = false, hovering = false;
  const later = (fn, ms) => sceneTimers.push(setTimeout(fn, ms));
  function countTo(el, to, ms) {
    const from = +el.textContent, t0 = performance.now();
    const tick = (now) => { const k = Math.max(0, Math.min(1, (now - t0) / ms)); el.textContent = Math.round(from + (to - from) * ease(k)); if (k < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }
  const undoBtn = $('#undo-demo'), undoMsg = $('#undo-msg');
  function playScene3() {
    const sc = scenes[2], nums = $$('b[data-to]', sc);
    nums.forEach((b) => { b.textContent = '0'; }); sc.classList.remove('counted'); undoBtn.classList.remove('ready'); undoBtn.textContent = '↺ Undo run'; undoMsg.textContent = '';
    later(() => { nums.forEach((b) => countTo(b, +b.dataset.to, reduce ? 0 : 800)); sc.classList.add('counted'); }, 200);
    later(() => undoBtn.classList.add('ready'), 1300);
  }
  undoBtn.addEventListener('click', () => {
    const sc = scenes[2], nums = $$('b[data-to]', sc);
    userPicked = true; clearTimeout(advance); steps[2].classList.add('paused');
    if (undoBtn.textContent.includes('Undo')) {
      nums.forEach((b) => countTo(b, 0, 600)); sc.classList.remove('counted');
      undoBtn.classList.remove('ready'); undoBtn.textContent = '↻ Replay'; undoMsg.textContent = '✓ 56 rows reverted';
    } else playScene3();
  });
  function show(i, user) {
    if (user) { userPicked = true; }
    sceneTimers.forEach(clearTimeout); sceneTimers = []; clearTimeout(advance);
    cur = i;
    steps.forEach((s, j) => {
      s.setAttribute('aria-selected', j === i); s.tabIndex = j === i ? 0 : -1;
      s.classList.toggle('done', j < i); s.classList.toggle('paused', userPicked || hovering);
      s.style.setProperty('--dur', DUR[j] + 'ms');
      const rp = $('.rp', s); rp.style.animation = 'none'; void rp.offsetWidth; rp.style.animation = '';
    });
    scenes.forEach((s, j) => s.classList.toggle('on', j === i));
    if (i === 2) playScene3();
    if (!userPicked && !hovering && howVisible && !reduce) advance = setTimeout(() => show((cur + 1) % 3), DUR[i]);
  }
  steps.forEach((s, i) => {
    s.addEventListener('click', () => show(i, true));
    s.addEventListener('keydown', (e) => {
      const d = ['ArrowDown', 'ArrowRight'].includes(e.key) ? 1 : ['ArrowUp', 'ArrowLeft'].includes(e.key) ? -1 : 0;
      if (d) { e.preventDefault(); const n = (i + d + 3) % 3; show(n, true); steps[n].focus(); }
    });
  });
  const how = $('.how');
  how.addEventListener('mouseenter', () => { hovering = true; clearTimeout(advance); steps[cur].classList.add('paused'); });
  how.addEventListener('mouseleave', () => { hovering = false; if (!userPicked) { steps[cur].classList.remove('paused'); show(cur); } });
  let howStarted = false;
  onView(how, (vis) => {
    howVisible = vis;
    if (vis && !howStarted) { howStarted = true; show(0); }
    else if (!vis) clearTimeout(advance);
    else if (!userPicked && !hovering) show(cur);
  }, { threshold: 0.35 });

  // ── FEATURES: play once on view, replay on hover ──
  $$('[data-demo]').forEach((cell) => {
    if (reduce) return;
    onView(cell, (vis) => { if (vis && !cell.dataset.seen) { cell.dataset.seen = 1; cell.classList.add('play'); } }, { threshold: 0.5 });
    cell.addEventListener('mouseenter', () => { cell.classList.remove('play'); void cell.offsetWidth; cell.classList.add('play'); });
  });

  // ── STATEMENT: words light up, fully lit when the paragraph reaches the middle ──
  const wordsEl = $('#words');
  wordsEl.innerHTML = wordsEl.textContent.trim().split(/\s+/).map((w) => `<span>${w}</span>`).join(' ');
  const spans = $$('span', wordsEl);
  let ticking = false;
  function lightWords() {
    ticking = false;
    const r = wordsEl.getBoundingClientRect(), startY = innerHeight * 0.95, endY = innerHeight / 2 - r.height / 2;
    const k = reduce ? 1 : clamp((startY - r.top) / (startY - endY), 0, 1);
    const n = Math.round(k * spans.length);
    spans.forEach((s, i) => s.classList.toggle('lit', i < n));
  }
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(lightWords); } }, { passive: true });
  lightWords();
  const mq = $('.marquee'); onView(mq, (vis) => mq.classList.toggle('paused', !vis || reduce));

  // ── FAQ: smooth open/close, several can be open at once ──
  $$('.q').forEach((d) => {
    const sum = $('summary', d), qa = $('.qa', d);
    sum.addEventListener('click', (e) => {
      e.preventDefault();
      if (!d.open) { d.open = true; requestAnimationFrame(() => d.classList.add('expanded')); }
      else {
        d.classList.remove('expanded');
        const done = () => { d.open = false; qa.removeEventListener('transitionend', done); };
        if (reduce) done(); else qa.addEventListener('transitionend', done);
      }
    });
  });
})();
