/* Scene3D: a small dependency-free 3D renderer on a 2D canvas (boxes, planes, lines, labels).
 * Orbit by dragging, auto-rotate when idle, hover picking, staggered "grow" animation for boxes.
 * World: x right, y up, z toward the viewer. Painter's algorithm over faces (fine for non-intersecting boxes). */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hexRgb = (h) => { h = h.trim(); if (h.startsWith("rgb")) return h.match(/[\d.]+/g).slice(0, 3).map(Number); h = h.replace("#", ""); if (h.length === 3) h = h.replace(/./g, "$&$&"); const n = parseInt(h, 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const rgba = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
  const easeOut = (k) => 1 - Math.pow(1 - k, 3);
  const easeBack = (k) => { const s = 1.4; k -= 1; return k * k * ((s + 1) * k + s) + 1; };
  // light from upper-left-front
  const L = (() => { const v = [-0.45, 0.8, 0.4], n = Math.hypot(...v); return v.map((x) => x / n); })();
  const FACES = [ // vertex indices into the 8 corners, outward normal
    [[4, 5, 6, 7], [0, 0, 1]], [[1, 0, 3, 2], [0, 0, -1]], [[0, 4, 7, 3], [-1, 0, 0]],
    [[5, 1, 2, 6], [1, 0, 0]], [[3, 7, 6, 2], [0, 1, 0]], [[0, 1, 5, 4], [0, -1, 0]],
  ];

  class Scene3D {
    constructor(canvas, o = {}) {
      this.cv = canvas; this.ctx = canvas.getContext("2d");
      this.yaw = o.yaw ?? -0.6; this.pitch = o.pitch ?? 0.5; this.dist = o.dist ?? 26; this.fov = o.fov ?? 1.6;
      this.target = o.target || [0, 0, 0]; this.auto = o.autoRotate ?? 0.08; this.swing = o.swing ?? 0.35;
      this.minPitch = o.minPitch ?? 0.12; this.maxPitch = o.maxPitch ?? 1.25;
      this.onHover = o.onHover; this.onClick = o.onClick; this.onFrame = o.onFrame;
      this.items = []; this.hover = null; this.t0 = performance.now(); this.idleAt = 0; this.baseYaw = this.yaw;
      this.mouse = null; this.visible = true; this.alive = true;
      this._wire(); this.resize();
      new ResizeObserver(() => this.resize()).observe(canvas);
      new IntersectionObserver((es) => { this.visible = es[0].isIntersecting; }).observe(canvas);
      const loop = (now) => { if (!this.alive) return; if (this.visible && !document.hidden) this.render(now); requestAnimationFrame(loop); };
      requestAnimationFrame(loop);
    }
    resize() {
      const r = this.cv.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
      this.W = Math.max(1, r.width); this.H = Math.max(1, r.height);
      this.cv.width = Math.round(this.W * dpr); this.cv.height = Math.round(this.H * dpr); this.dpr = dpr;
    }
    _wire() {
      const cv = this.cv; let drag = null;
      cv.style.touchAction = "pan-y"; cv.style.cursor = "grab";
      cv.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, yaw: this.yaw, pitch: this.pitch, moved: false }; cv.setPointerCapture(e.pointerId); cv.style.cursor = "grabbing"; });
      cv.addEventListener("pointermove", (e) => {
        const r = cv.getBoundingClientRect(); this.mouse = [e.clientX - r.left, e.clientY - r.top, e.clientX, e.clientY];
        if (!drag) return;
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
        this.yaw = drag.yaw + dx * 0.008; this.pitch = Math.max(this.minPitch, Math.min(this.maxPitch, drag.pitch + dy * 0.006));
        this.baseYaw = this.yaw; this.idleAt = performance.now() + 2500;
      });
      const end = (e) => { if (!drag) return; const click = !drag.moved; drag = null; cv.style.cursor = "grab"; if (click && this.hover && this.onClick) this.onClick(this.hover.data, e); };
      cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", () => { drag = null; });
      cv.addEventListener("pointerleave", () => { this.mouse = null; });
      this._drag = () => !!drag;
    }
    clear() { this.items = []; this.hover = null; }
    replay() { this.t0 = performance.now(); }
    box(b) { this.items.push({ kind: "box", alpha: 1, delay: 0, grow: 600, ...b }); return this; }
    plane(p) { this.items.push({ kind: "plane", alpha: 0.18, ...p }); return this; }   // {y, x0,x1,z0,z1,color}
    line(a, b, color, width = 1, alpha = 1, dash) { this.items.push({ kind: "line", a, b, color, width, alpha, dash }); return this; }
    label(pos, text, o = {}) { this.items.push({ kind: "label", pos, text, ...o }); return this; }

    /* camera */
    _cam() {
      const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), cp = Math.cos(this.pitch), sp = Math.sin(this.pitch), t = this.target;
      const f = (Math.min(this.W, this.H * 1.5) / 2) * this.fov, cx = this.W / 2, cyy = this.H / 2;
      return (p) => {
        let x = p[0] - t[0], y = p[1] - t[1], z = p[2] - t[2];
        const x1 = x * cy - z * sy, z1 = x * sy + z * cy;               // yaw around Y
        const y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp;             // pitch around X
        const d = this.dist - z2;                                        // camera on +z looking at target
        const s = f / Math.max(0.5, d);
        return [cx + x1 * s, cyy - y2 * s, d];
      };
    }
    _viewDir(p) { // vector from point to camera, in world space (approx: camera position)
      const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), cp = Math.cos(this.pitch), sp = Math.sin(this.pitch), t = this.target;
      // camera position = target + R^-1 * (0,0,dist)
      const z2 = this.dist, y = z2 * sp, z1 = z2 * cp, x = z1 * sy, z = z1 * cy;
      return [t[0] + x - p[0], t[1] + y - p[1], t[2] + z - p[2]];
    }

    render(now = performance.now()) {
      const { ctx, W, H, dpr } = this;
      if (!this._drag() && this.auto && !reduce && now > this.idleAt) this.yaw = this.baseYaw + Math.sin((now - this.idleAt) / 1000 * this.auto) * this.swing;
      this.onFrame?.(now);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      const P = this._cam(), polys = [], overlay = [];
      const el = now - this.t0;
      for (const it of this.items) {
        if (it.kind === "box") {
          let k = reduce ? 1 : Math.min(1, Math.max(0, (el - it.delay) / it.grow));
          if (k <= 0) continue;
          k = it.bounce ? easeBack(k) : easeOut(k);
          const h = Math.max(0.001, it.h * k), x0 = it.x, x1 = it.x + it.w, y0 = it.y, y1 = it.y + h, z0 = it.z, z1 = it.z + it.d;
          const V = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]];
          const S = V.map(P), cen = [(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], vd = this._viewDir(cen);
          const base = it.rgb || (it.rgb = hexRgb(it.color)), hot = this.hover === it;
          for (const [idx, n] of FACES) {
            if (n[0] * vd[0] + n[1] * vd[1] + n[2] * vd[2] <= 0) continue;   // back face
            const lit = 0.42 + 0.58 * Math.max(0, n[0] * L[0] + n[1] * L[1] + n[2] * L[2]) + (hot ? 0.25 : 0);
            const pts = idx.map((i) => S[i]), depth = pts.reduce((s, q) => s + q[2], 0) / 4;
            polys.push({ it, pts, depth, fill: rgba(base.map((c) => Math.min(255, c * lit + (n[1] > 0 ? 18 : 0))), it.alpha * Math.min(1, k * 1.5)), stroke: hot ? "rgba(255,255,255,.9)" : rgba(base.map((c) => Math.min(255, c * 1.35 + 30)), 0.55 * it.alpha), glow: it.glow });
          }
        } else if (it.kind === "plane") {
          const pts = [[it.x0, it.y, it.z0], [it.x1, it.y, it.z0], [it.x1, it.y, it.z1], [it.x0, it.y, it.z1]].map(P);
          const base = it.rgb || (it.rgb = hexRgb(it.color));
          polys.push({ it, pts, depth: pts.reduce((s, q) => s + q[2], 0) / 4 + (it.bias || 0), fill: rgba(base, it.alpha), stroke: rgba(base, Math.min(1, it.alpha * 3)), plane: true });
        } else if (it.kind === "line") {
          const a = P(it.a), b = P(it.b);
          polys.push({ it, line: [a, b], depth: (a[2] + b[2]) / 2 + 0.01 });
        } else if (it.kind === "label") overlay.push(it);
      }
      polys.sort((a, b) => b.depth - a.depth);
      let hit = null;
      const m = this.mouse;
      for (const p of polys) {
        if (p.line) {
          ctx.save(); ctx.strokeStyle = p.it.color; ctx.globalAlpha = p.it.alpha; ctx.lineWidth = p.it.width; if (p.it.dash) ctx.setLineDash(p.it.dash);
          ctx.beginPath(); ctx.moveTo(p.line[0][0], p.line[0][1]); ctx.lineTo(p.line[1][0], p.line[1][1]); ctx.stroke(); ctx.restore(); continue;
        }
        ctx.beginPath(); p.pts.forEach((q, i) => (i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]))); ctx.closePath();
        if (p.glow) { ctx.save(); ctx.shadowColor = p.glow; ctx.shadowBlur = 14; ctx.fillStyle = p.fill; ctx.fill(); ctx.restore(); }
        else { ctx.fillStyle = p.fill; ctx.fill(); }
        ctx.lineWidth = p.plane ? 1 : 0.8; ctx.strokeStyle = p.stroke; ctx.stroke();
        if (m && !p.plane && p.it.data && ctx.isPointInPath(m[0] * dpr, m[1] * dpr)) hit = p.it;   // last (front-most) wins
      }
      // labels on top, projected
      ctx.textBaseline = "middle";
      for (const l of overlay) {
        const q = P(l.pos); if (q[2] < 0.5) continue;
        ctx.font = l.font || "600 11px ui-monospace, monospace"; ctx.textAlign = l.align || "center";
        ctx.fillStyle = l.color || "rgba(200,210,230,.8)"; ctx.fillText(l.text, q[0] + (l.dx || 0), q[1] + (l.dy || 0));
      }
      if (hit !== this.hover) { this.hover = hit; this.cv.style.cursor = hit ? "pointer" : "grab"; this.onHover?.(hit ? hit.data : null, m); }
      else if (hit && m) this.onHover?.(hit.data, m, true);
    }
    destroy() { this.alive = false; }
  }
  window.Scene3D = Scene3D;

  /* shared helper: floating tooltip that follows the pointer */
  window.tip3d = (() => {
    let el;
    return (html, m) => {
      if (!el) { el = document.createElement("div"); el.className = "tip3d"; document.body.append(el); }
      if (!html || !m) { el.classList.remove("on"); return; }
      el.innerHTML = html; el.classList.add("on");
      const w = el.offsetWidth, h = el.offsetHeight;
      el.style.left = Math.min(innerWidth - w - 8, m[2] + 14) + "px"; el.style.top = Math.max(8, m[3] - h - 12) + "px";
    };
  })();

  /* fixed-priority preemptive schedule, tick by tick (what the FreeRTOS kernel does), for live previews */
  window.simulateFP = (p, c, prio, horizon) => {
    const n = p.length, rem = Array(n).fill(0), queue = p.map(() => []), segs = [], jobs = [];
    let cur = -1, segStart = 0, rr = 0;
    const close = (t) => { if (cur >= 0 && t > segStart) segs.push([cur, segStart, t]); };
    for (let t = 0; t < horizon; t++) {
      for (let i = 0; i < n; i++) if (t % p[i] === 0) { const j = { task: i, idx: t / p[i], rel: t, dl: t + p[i], left: c[i], start: null, comp: null }; jobs.push(j); queue[i].push(j); }
      const ready = [...Array(n).keys()].filter((i) => queue[i].length);
      let pick = -1;
      if (ready.length) {
        const top = Math.max(...ready.map((i) => prio[i])), tied = ready.filter((i) => prio[i] === top);
        pick = tied.length === 1 ? tied[0] : tied[(rr++) % tied.length];          // equal priority: time-slice every tick
      }
      if (pick !== cur) { close(t); cur = pick; segStart = t; }
      if (pick >= 0) { const j = queue[pick][0]; if (j.start == null) j.start = t; if (--j.left === 0) { j.comp = t + 1; queue[pick].shift(); } }
    }
    close(horizon);
    jobs.forEach((j) => { j.missed = (j.comp ?? Infinity) > j.dl && j.dl <= horizon; });
    return { segs: segs.filter((s) => s[0] >= 0), jobs };
  };

  /* 3D schedule skyline: time runs along x, one lane per task along z, block height = priority.
   * segs: [[task, start, end]], jobs: [{task, rel, dl, missed, comp}], W: ticks shown. */
  window.skyline3d = (scene, { segs, jobs, p, prio, W, t0 = 0, idle = true, play = 1100 }) => {
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const col = [css("--t1"), css("--t2"), css("--t3")], bad = css("--bad") || "#f0524f", dim = css("--line-3") || "#3a4659";
    const LEN = 24, X = (t) => ((t - t0) / W) * LEN - LEN / 2, LZ = [3.3, 0, -3.3], D = 2.1;
    const maxPr = Math.max(...prio, 1), H = (i) => 0.5 + (prio[i] / maxPr) * 2.4;
    scene.clear();
    scene.plane({ y: 0, x0: -LEN / 2 - 0.6, x1: LEN / 2 + 0.6, z0: -4.8, z1: 4.8, color: col[0], alpha: 0.05, bias: 1000 });
    const step = W <= 120 ? 10 : W <= 300 ? 25 : W <= 700 ? 50 : 100;
    for (let t = Math.ceil(t0 / step) * step; t <= t0 + W; t += step) {
      scene.line([X(t), 0, -4.8], [X(t), 0, 4.8], dim, 1, 0.35);
      scene.label([X(t), 0, 5.5], String(t), { color: "rgba(150,160,180,.75)", font: "500 10px ui-monospace, monospace" });
    }
    [0, 1, 2].forEach((i) => {
      scene.line([-LEN / 2, 0.01, LZ[i]], [LEN / 2, 0.01, LZ[i]], col[i], 1, 0.35, [3, 4]);
      scene.label([-LEN / 2 - 0.4, 0.2, LZ[i]], `T${i + 1} · p${prio[i]}`, { color: col[i], font: "800 12px system-ui, sans-serif", align: "right" });
    });
    for (const [ti, s, e] of segs) {
      if (ti > 2 || e <= t0 || s >= t0 + W) continue;
      const a = Math.max(s, t0), b = Math.min(e, t0 + W);
      scene.box({ x: X(a) + 0.02, y: 0, z: LZ[ti] - D / 2, w: Math.max(0.04, X(b) - X(a) - 0.04), h: H(ti), d: D, color: col[ti],
        delay: ((a - t0) / W) * play, grow: 520, bounce: true, data: { kind: "seg", task: ti, s, e } });
    }
    for (const j of jobs) {
      if (j.rel >= t0 && j.rel <= t0 + W) scene.line([X(j.rel), 0, LZ[j.task] + D / 2 + 0.15], [X(j.rel), 0.9, LZ[j.task] + D / 2 + 0.15], col[j.task], 1.5, 0.8);
      if (j.missed && j.dl >= t0 && j.dl <= t0 + W)
        scene.box({ x: X(j.dl) - 0.07, y: 0, z: LZ[j.task] - D / 2 - 0.1, w: 0.14, h: 3.6, d: D + 0.2, color: bad, alpha: 0.9, glow: bad,
          delay: ((j.dl - t0) / W) * play + 250, grow: 400, data: { kind: "miss", task: j.task, rel: j.rel, dl: j.dl, comp: j.comp } });
    }
    scene.replay();
    return { X, LEN };
  };
  window.gcd = (a, b) => (b ? gcd(b, a % b) : a);
})();
