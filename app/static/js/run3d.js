/* Run console: live 3D schedule preview, calculator keys, run animations. Uses run.js globals (state, num) and Scene3D. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const screen = $("#screen"), dev = $("#device");

  /* ---------- calculator keys: − / + around every number field ---------- */
  const STEP = { p: 10, c: 1, prio: 1, horizon: 100, repeats: 1 };
  $$("#pane-manual input[type=number]").forEach((inp) => {
    const kind = (inp.id.match(/^m-(p|c|prio|horizon|repeats)/) || [])[1]; if (!kind) return;
    const wrap = document.createElement("span"); wrap.className = "stepper";
    inp.replaceWith(wrap);
    const mk = (d, lbl) => { const b = document.createElement("button"); b.type = "button"; b.className = "key"; b.textContent = lbl; b.tabIndex = -1; b.setAttribute("aria-label", (d > 0 ? "Increase " : "Decrease ") + inp.id); return b; };
    const minus = mk(-1, "−"), plus = mk(1, "+");
    wrap.append(minus, inp, plus);
    const bump = (d) => {
      const lo = +inp.min || 0, hi = +inp.max || 1e9, cur = Number(inp.value) || 0;
      inp.value = Math.max(lo, Math.min(hi, cur + d * STEP[kind]));
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      wrap.classList.remove("pulse"); void wrap.offsetWidth; wrap.classList.add("pulse");
    };
    [[minus, -1], [plus, 1]].forEach(([b, d]) => {
      let t1, t2;
      const stop = () => { clearTimeout(t1); clearInterval(t2); };
      b.addEventListener("pointerdown", (e) => { e.preventDefault(); bump(d); t1 = setTimeout(() => (t2 = setInterval(() => bump(d), 70)), 380); });
      ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => b.addEventListener(ev, stop));
    });
    inp.addEventListener("wheel", (e) => { if (document.activeElement !== inp) return; e.preventDefault(); bump(e.deltaY < 0 ? 1 : -1); }, { passive: false });
  });

  /* ---------- 3D preview ---------- */
  const scene = new Scene3D($("#sky"), {
    yaw: -0.38, pitch: 0.52, dist: 21, fov: 1.6, target: [0, 0.4, 0.6], autoRotate: 0.35, swing: 0.3,
    onHover: (d, m) => tip3d(d && tipHtml(d), m),
  });
  let cur = null;
  function tipHtml(d) {
    const T = `<b style="color:var(--t${d.task + 1})">T${d.task + 1}</b>`;
    if (d.kind === "seg") return `${T} owns the CPU<br><span class="num">tick ${d.s} → ${d.e}</span> <span class="dim">(${d.e - d.s} ticks)</span>`;
    return `${T} <b class="miss">missed its deadline</b><br><span class="num">released ${d.rel} · deadline ${d.dl} · done ${d.comp ?? "never (in window)"}</span>`;
  }
  function source() {
    if (state.tab === "manual") return { p: [1, 2, 3].map((i) => num("m-p" + i)), c: [1, 2, 3].map((i) => num("m-c" + i)), prio: [1, 2, 3].map((i) => num("m-prio" + i)), name: $("#m-name").value };
    const s = state.plan?.scenarios?.[0];
    return s ? { p: s.p, c: s.c, prio: s.prio, name: s.name + (state.plan.scenarios.length > 1 ? ` (1 of ${state.plan.scenarios.length})` : "") } : null;
  }
  function rebuild() {
    const s = source();
    if (!s || s.p.some((x) => !(x >= 1)) || s.c.some((x) => !(x >= 1))) { scene.clear(); $("#skyInfo").innerHTML = `<span class="dim">enter a valid task set</span>`; return; }
    let L = 1; for (const x of s.p) { L = (L / gcd(L, x)) * x; if (L > 100000) break; }
    const maxP = Math.max(...s.p), W = Math.max(Math.min(L, 400), Math.min(2 * maxP, 400));
    const sim = simulateFP(s.p, s.c, s.prio, W);
    cur = { ...s, W, sim };
    skyline3d(scene, { segs: sim.segs, jobs: sim.jobs, p: s.p, prio: s.prio, W });
    const miss = sim.jobs.filter((j) => j.missed), busy = sim.segs.reduce((a, g) => a + g[2] - g[1], 0) / W;
    $("#skyInfo").innerHTML = `<span class="eyebrow">${esc(s.name || "scenario")}</span>
      <span class="num">0 → ${W} ticks${W === L ? " · one hyperperiod" : ""}</span>
      <span class="num">CPU busy ${(busy * 100).toFixed(0)}%</span>
      <span class="pill ${miss.length ? "bad" : "good"}">${miss.length ? `${miss.length} deadline miss${miss.length > 1 ? "es" : ""} predicted` : "no misses predicted"}</span>`;
    screen.classList.toggle("alarm", miss.length > 0);
  }
  const rebuildSoon = debounce(rebuild, 140);
  addEventListener("rt:input", rebuildSoon);
  addEventListener("rt:tab", rebuildSoon);
  addEventListener("themechange", () => setTimeout(rebuild, 30));
  // csv mode: refresh when the validated plan changes
  const _renderPlan = renderPlan;
  renderPlan = function () { _renderPlan.apply(this, arguments); if (state.tab === "csv") rebuildSoon(); };   // eslint-disable-line no-global-assign
  setTimeout(rebuild, 60);

  /* ---------- screen tilt (parallax) ---------- */
  if (!reduce) {
    screen.addEventListener("pointermove", (e) => {
      const r = screen.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      screen.style.setProperty("--rx", (-y * 3).toFixed(2) + "deg"); screen.style.setProperty("--ry", (x * 4).toFixed(2) + "deg");
      screen.style.setProperty("--gx", ((x + 0.5) * 100).toFixed(1) + "%"); screen.style.setProperty("--gy", ((y + 0.5) * 100).toFixed(1) + "%");
    });
    screen.addEventListener("pointerleave", () => { screen.style.setProperty("--rx", "0deg"); screen.style.setProperty("--ry", "0deg"); });
  }

  /* ---------- run animations ---------- */
  const scan = $("#scan");
  addEventListener("rt:running", (e) => {
    const on = e.detail;
    dev.classList.toggle("running", on); screen.classList.toggle("running", on);
    scene.auto = on ? 0.9 : 0.35; scene.swing = on ? 0.6 : 0.3;
    if (on) { scene.replay(); dev.classList.remove("is-ok", "is-fail"); }
  });
  addEventListener("rt:progress", (e) => {
    const { frac, cls } = e.detail || {};
    scan.style.setProperty("--p", Math.max(0, Math.min(1, frac || 0)));
    if (cls === "fail") { dev.classList.add("is-fail"); burst("#f0524f"); }
  });
  addEventListener("rt:result", (e) => {
    const k = e.detail.kpis, clean = !k.misses;
    dev.classList.remove("running"); dev.classList.add(clean ? "is-ok" : "is-fail");
    burst(clean ? "#2fd070" : "#f0524f", clean ? "#8f94ff" : "#fbb315");
    $("#result").classList.add("pop");
  });

  /* particle burst over the screen when a run finishes */
  function burst(c1, c2 = c1) {
    if (reduce || localStorage.fx === "off") return;
    const cv = document.createElement("canvas"); cv.className = "burst"; screen.append(cv);
    const r = screen.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
    cv.width = r.width * dpr; cv.height = r.height * dpr; const ctx = cv.getContext("2d"); ctx.scale(dpr, dpr);
    const P = Array.from({ length: 140 }, (_, i) => { const a = Math.random() * Math.PI * 2, v = 2 + Math.random() * 7;
      return { x: r.width / 2, y: r.height / 2, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 2, s: 1.5 + Math.random() * 3, c: i % 3 ? c1 : c2, r: Math.random() * 6 }; });
    const t0 = performance.now();
    (function f(now) {
      const t = (now - t0) / 1000; ctx.clearRect(0, 0, r.width, r.height);
      ctx.globalAlpha = Math.max(0, 1 - t / 1.4);
      for (const p of P) { p.vy += 0.16; p.vx *= 0.985; p.x += p.vx; p.y += p.vy; p.r += 0.2;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c; ctx.shadowColor = p.c; ctx.shadowBlur = 8; ctx.fillRect(-p.s, -p.s / 2, p.s * 2, p.s); ctx.restore(); }
      // shock ring
      ctx.globalAlpha = Math.max(0, 0.7 - t); ctx.strokeStyle = c1; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(r.width / 2, r.height / 2, t * 520, 0, Math.PI * 2); ctx.stroke();
      if (t < 1.5) requestAnimationFrame(f); else cv.remove();
    })(t0);
  }
})();
