/* RT·Lab FX layer: 3D page transitions.
 * Progressive enhancement: plain pages work without it. Cards fly in/out in 3D via the Web Animations API
 * (any browser). Toggle with the FX button in the top bar (saved in localStorage.fx). Honors prefers-reduced-motion. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const enabled = () => localStorage.fx !== "off" && !reduce;
  const ROUTES = new Set(["/", "/analysis", "/compare"]);
  const root = document.documentElement;

  /* top-level visible blocks of <main> (cards, hero, KPI strip, sections), not nested inside each other */
  function units() {
    const all = [...document.querySelectorAll("main :is(.card, .hero, .kpis, .block)")];
    return all.filter((el) => !all.some((o) => o !== el && o.contains(el))).filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight;
    }).slice(0, 12);
  }

  /* deterministic scatter so a card always flies from the same direction */
  function pose(i, n, k) {
    const a = (i * 2.399963) + 0.7, side = Math.cos(a), up = Math.sin(a);   // golden-angle spread
    return `perspective(1100px) translate3d(${(side * 120 * k).toFixed(0)}px, ${(up * 70 * k + 40 * k).toFixed(0)}px, ${(-340 * k).toFixed(0)}px) rotateX(${(up * 22 * k).toFixed(1)}deg) rotateY(${(-side * 28 * k).toFixed(1)}deg)`;
  }

  let live = [];
  const cancelAll = () => { live.forEach((a) => { try { a.cancel(); } catch { /* gone */ } }); live = []; root.classList.remove("fx-busy"); };

  function play(dir) {                               // dir: "in" | "out"
    const els = units().filter((el) => dir === "out" || !el.classList.contains("dev"));   // the console has its own entrance
    if (!els.length) return Promise.resolve();
    root.classList.add("fx-busy");
    const anims = els.map((el, i) => {
      const away = pose(i, els.length, 1), rest = "perspective(1100px) translate3d(0,0,0) rotateX(0) rotateY(0)";
      const frames = dir === "in"
        ? [{ opacity: 0, transform: away, filter: "blur(6px)" }, { opacity: 1, transform: rest, filter: "blur(0)" }]
        : [{ opacity: 1, transform: rest, filter: "blur(0)" }, { opacity: 0, transform: pose(i, els.length, -1), filter: "blur(6px)" }];
      return el.animate(frames, {
        duration: dir === "in" ? 620 : 340, delay: i * (dir === "in" ? 55 : 28),
        easing: dir === "in" ? "cubic-bezier(.16,.84,.24,1)" : "cubic-bezier(.5,0,.9,.4)",
        fill: dir === "in" ? "backwards" : "forwards",
      });
    });
    live.push(...anims);
    return Promise.all(anims.map((a) => a.finished.catch(() => {}))).then(() => { if (dir === "in") cancelAll(); });
  }

  /* ================= HTML-in-Canvas shatter (Chromium: drawElementImage) =================
   * The live <main> is moved into a <canvas layoutsubtree>. The browser keeps laying it out (charts keep
   * rendering, text stays real), and each paint we draw it as a grid of tiles flying through 3D space.
   * A placeholder keeps the page layout while <main> is inside the canvas. */
  const NATIVE = (() => {
    try { const c = document.createElement("canvas"); return typeof c.getContext("2d").drawElementImage === "function" && typeof c.requestPaint === "function"; }
    catch { return false; }
  })();
  const COLS = 11, ROWS = 7;
  function rng(seed) { return () => ((seed = (seed + 0x6d2b79f5) | 0), ((Math.imul(seed ^ (seed >>> 15), 1 | seed) >>> 0) / 4294967296)); }
  let restoreNative = null;

  function shatter(dir) {                            // dir "out": page breaks apart; "in": pieces assemble
    return new Promise((resolve, reject) => {
      const main = document.querySelector("main");
      if (!main) return reject(new Error("no main"));
      const top = Math.max(0, document.querySelector(".topbar")?.getBoundingClientRect().bottom || 0);
      const r = main.getBoundingClientRect(), W = innerWidth, H = innerHeight - top, dpr = devicePixelRatio || 1;
      const vy0 = Math.max(r.top, top), vy1 = Math.min(r.bottom, innerHeight);
      if (r.width < 50 || vy1 - vy0 < 50) return reject(new Error("main not visible"));

      const cs = getComputedStyle(main), selfScroll = /auto|scroll/.test(cs.overflowY), st = main.scrollTop, sx = scrollX, sy = scrollY;
      const ph = document.createElement("div");
      ph.style.cssText = `width:${r.width}px;height:${main.offsetHeight}px;flex:none;margin:${cs.margin}`;
      const cv = document.createElement("canvas");
      cv.setAttribute("layoutsubtree", ""); cv.setAttribute("content", "drawable");   // old + current opt-in names
      cv.className = "fx-canvas"; cv.setAttribute("aria-hidden", "true");
      cv.style.cssText = `position:fixed;left:0;top:${top}px;width:${W}px;height:${H}px;z-index:25;pointer-events:none`;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      const saved = main.getAttribute("style");
      const hadDrawable = main.hasAttribute("drawable");
      main.setAttribute("drawable", "");                                      // current Chromium: drawn children must opt in too
      main.replaceWith(ph); cv.append(main); document.body.append(cv);
      main.style.width = r.width + "px"; main.style.margin = "0";
      if (selfScroll) { main.style.height = r.height + "px"; main.scrollTop = st; }
      scrollTo(sx, sy);
      const ctx = cv.getContext("2d");

      // tiles cover the visible part of <main>; positions relative to the canvas
      const mx = r.left, my = r.top - top, ox = r.left, oy = vy0 - top, ow = r.width, oh = vy1 - vy0;
      const tw = ow / COLS, th = oh / ROWS, rand = rng(11), tiles = [];
      const ccx = ox + ow / 2, ccy = oy + oh / 2;
      for (let i = 0; i < COLS; i++) for (let j = 0; j < ROWS; j++) {
        const cx = ox + (i + 0.5) * tw, cy = oy + (j + 0.5) * th, dx = cx - ccx, dy = cy - ccy, len = Math.hypot(dx, dy) || 1;
        tiles.push({ cx, cy, dx, dy, ux: dx / len, uy: dy / len, push: 60 + rand() * 260, z: -(rand() * 0.8 + 0.2) * (dir === "out" ? 1400 : 900),
          spin: (rand() - 0.5) * 2.2, tx: (rand() - 0.5) * 1.6, lag: (Math.hypot(dx / ow, dy / oh) / 0.71) * 0.55 + rand() * 0.15 });
      }

      let done = false;
      function restore() {
        if (done) return; done = true; restoreNative = null;
        cv.onpaint = null;
        if (saved == null) main.removeAttribute("style"); else main.setAttribute("style", saved);
        if (!hadDrawable) main.removeAttribute("drawable");
        ph.replaceWith(main); cv.remove();
        if (selfScroll) main.scrollTop = st;
      }
      restoreNative = restore;

      const SLOW = Math.max(1, +localStorage.fxSlow || 1);             // dev knob: localStorage.fxSlow = 8 for slow motion
      const DUR = (dir === "out" ? 600 : 820) * SLOW, F = 1000;
      let t0 = 0, raf = 0;
      const ease = (k) => (dir === "out" ? k * k * k : 1 - Math.pow(1 - k, 3));
      function draw(now) {
        const g = Math.min(1, (now - t0) / DUR);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
        const out = [];
        for (const t of tiles) {
          let k = Math.min(1, Math.max(0, (g - t.lag * 0.45) / 0.55));          // per-tile stagger, centre first
          k = ease(k); const p = dir === "out" ? k : 1 - k;                      // p: 0 = assembled, 1 = scattered
          const x = t.dx + t.ux * t.push * p, y = t.dy + t.uy * t.push * p + 120 * p * p, z = t.z * p;
          const s = F / Math.max(120, F - z);
          out.push({ t, p, X: ccx + x * s, Y: ccy + y * s, s, z });
        }
        out.sort((a, b) => a.z - b.z);
        for (const o of out) {
          const t = o.t, p = o.p;
          if (p > 0.995) continue;
          ctx.save();
          ctx.globalAlpha = Math.max(0, 1 - p * p * 1.1);
          ctx.translate(o.X, o.Y); ctx.rotate(t.spin * p); ctx.transform(1, t.tx * p * 0.3, 0, 1 - p * 0.35, 0, 0); ctx.scale(o.s, o.s);
          ctx.beginPath(); ctx.rect(-tw / 2 - 0.5, -th / 2 - 0.5, tw + 1, th + 1); ctx.clip();
          ctx.drawElementImage(main, mx - t.cx, my - t.cy);                    // this tile's slice of the live page
          ctx.restore();
          if (p > 0.02) {                                                      // glowing tile edges while in flight
            ctx.save(); ctx.translate(o.X, o.Y); ctx.rotate(t.spin * p); ctx.transform(1, t.tx * p * 0.3, 0, 1 - p * 0.35, 0, 0); ctx.scale(o.s, o.s);
            ctx.strokeStyle = `rgba(143,148,255,${(0.7 * Math.sin(Math.PI * Math.min(1, p * 1.3))).toFixed(3)})`; ctx.lineWidth = 1 / o.s;
            ctx.strokeRect(-tw / 2, -th / 2, tw, th); ctx.restore();
          }
        }
        return g >= 1;
      }
      cv.onpaint = () => {
        try {
          const now = performance.now();
          if (!t0) t0 = now;
          if (draw(now)) { cancelAnimationFrame(raf); cv.onpaint = null; if (dir === "in") restore(); resolve(); }
        } catch (err) { cancelAnimationFrame(raf); restore(); reject(err); }
      };
      const loop = () => { if (done) return; try { cv.requestPaint(); } catch (err) { restore(); return reject(err); } raf = requestAnimationFrame(loop); };
      raf = requestAnimationFrame(loop);
      setTimeout(() => { if (!done && !t0) { cancelAnimationFrame(raf); restore(); reject(new Error("no paint event")); } }, 600);  // never got a paint
    });
  }

  /* pick the technique: real canvas shatter where available, card flight elsewhere */
  function transition(dir) {
    if (NATIVE && localStorage.fxNative === "on") {               // opt-in: localStorage.fxNative = "on"
      return shatter(dir).catch((err) => { console.warn("FX: canvas shatter failed, using card flight:", err); window.__fxErr = String(err); return play(dir); });
    }
    return play(dir);
  }

  /* ---- leave the page with a transition ---- */
  let leaving = false;
  function onClick(e) {
    if (!enabled() || leaving || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target === "_blank" || a.hasAttribute("download")) return;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin || !ROUTES.has(u.pathname)) return;
    if (u.pathname === location.pathname && u.search === location.search) return;
    e.preventDefault(); leaving = true;
    const go = () => { location.href = u.href; };
    const t = setTimeout(go, 900);                    // safety: never trap the user on this page
    transition("out").then(() => { clearTimeout(t); go(); });
  }
  document.addEventListener("click", onClick);
  addEventListener("pageshow", (e) => {                                       // Back/Forward cache: undo the exit state
    if (!e.persisted) return;
    leaving = false; restoreNative?.(); cancelAll(); if (enabled()) transition("in");
  });

  /* ---- enter ---- */
  function enter() { if (enabled()) requestAnimationFrame(() => transition("in")); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => setTimeout(enter, 30)); else setTimeout(enter, 30);

  /* ---- public API + toggle ---- */
  const api = {
    enabled,
    native: NATIVE,
    play,
    shatter,
    transition,
    toggle() { localStorage.fx = enabled() ? "off" : "on"; api.sync(); if (enabled()) transition("in"); },
    sync() {
      const b = document.getElementById("fxBtn"); if (!b) return;
      const on = enabled();
      b.classList.toggle("off", !on);
      b.title = reduce ? "Effects off: your system asks for reduced motion" : on ? `3D transitions on · ${NATIVE ? "HTML-in-Canvas shatter" : "card flight (no HTML-in-Canvas in this browser)"} · click to turn off` : "3D transitions off (click to turn on)";
      b.setAttribute("aria-pressed", String(on));
    },
  };
  window.FX = api;

  /* ================= ambient polish (all pages) ================= */
  // 1. background: slow perspective grid + drifting motes
  function bg() {
    if (reduce) return;
    const cv = document.createElement("canvas"); cv.id = "bgfx"; cv.setAttribute("aria-hidden", "true"); document.body.prepend(cv);
    const ctx = cv.getContext("2d"); let W = 0, H = 0, last = 0;
    const motes = Array.from({ length: 46 }, () => ({ x: Math.random(), y: Math.random(), z: 0.3 + Math.random() * 0.7, v: 0.2 + Math.random() * 0.6 }));
    const size = () => { const d = Math.min(2, devicePixelRatio || 1); W = innerWidth; H = innerHeight; cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0); };
    size(); addEventListener("resize", size);
    (function f(now) {
      requestAnimationFrame(f);
      if (document.hidden || now - last < 33) return; last = now;
      ctx.clearRect(0, 0, W, H);
      if (!enabled()) return;
      const light = root.dataset.theme === "light", acc = light ? "91,96,230" : "143,148,255", t = now / 1000;
      // floor grid in the lower part of the screen, scrolling toward the viewer
      const hy = H * 0.58, rows = 14;
      for (let i = 0; i < rows; i++) {
        const k = ((i + (t * 0.25) % 1) / rows), y = hy + (H - hy) * k * k;
        ctx.strokeStyle = `rgba(${acc},${(light ? 0.05 : 0.07) * k})`; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
      }
      for (let i = -12; i <= 12; i++) {
        ctx.strokeStyle = `rgba(${acc},${light ? 0.035 : 0.05})`; ctx.beginPath(); ctx.moveTo(W / 2 + i * 26, hy); ctx.lineTo(W / 2 + i * W * 0.16, H); ctx.stroke();
      }
      for (const m of motes) {
        m.y -= 0.0006 * m.v; if (m.y < -0.02) { m.y = 1.02; m.x = Math.random(); }
        const x = m.x * W + Math.sin(t * 0.4 + m.z * 9) * 18 * m.z, y = m.y * H;
        ctx.fillStyle = `rgba(${acc},${(light ? 0.18 : 0.28) * m.z})`; ctx.beginPath(); ctx.arc(x, y, 1.1 + m.z * 1.3, 0, 7); ctx.fill();
      }
    })(0);
  }
  // 2. pointer spotlight on cards
  document.addEventListener("pointermove", (e) => {
    const c = e.target.closest?.(".card, .kpi, .ins"); if (!c || !enabled()) return;
    if (!c.classList.contains("spot")) c.classList.add("spot");
    const r = c.getBoundingClientRect(); c.style.setProperty("--mx", (e.clientX - r.left) + "px"); c.style.setProperty("--my", (e.clientY - r.top) + "px");
  }, { passive: true });
  // 3. ripple on buttons and keys
  document.addEventListener("pointerdown", (e) => {
    const b = e.target.closest?.(".btn, .seg button, .stepper .key, .iconbtn"); if (!b || !enabled() || b.disabled) return;
    const cs = getComputedStyle(b); if (cs.position === "static") b.style.position = "relative"; if (cs.overflow !== "hidden") b.style.overflow = "hidden";
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2.2, s = document.createElement("span");
    s.className = "ripple"; s.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
    b.append(s); setTimeout(() => s.remove(), 650);
  });
  // 4. reveal sections as they scroll into view
  function reveal() {
    if (reduce || !("IntersectionObserver" in window)) return;
    const seen = new WeakSet();
    const io = new IntersectionObserver((es) => es.forEach((en) => {
      const el = en.target;
      if (!seen.has(el)) { seen.add(el); if (!en.isIntersecting && enabled()) el.classList.add("reveal"); else { io.unobserve(el); return; } }
      if (en.isIntersecting) { el.classList.add("in"); io.unobserve(el); }
    }), { rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll("main .block, main .land-wrap").forEach((el) => io.observe(el));
  }
  const boot = () => { bg(); reveal(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
