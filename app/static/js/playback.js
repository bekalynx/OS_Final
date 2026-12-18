/* Schedule playback: replays the recorded CPU schedule tick by tick on a canvas. */
const Playback = (() => {
  const TPS = 60;                      // ticks per second at 1x
  const LANE = 34, GAP = 9, TOP = 26, LEFT = 124, RIGHT = 14;
  let runId = "", views = [], tick = 0, horizon = 0, playing = false, last = 0, raf = 0, win = 200;

  class View {
    constructor(host, label, pb) {
      this.pb = pb; this.label = label;
      this.byTask = [0, 1, 2].map((t) => pb.jobs.filter((j) => j[0] === t).sort((a, b) => a[2] - b[2]));
      this.misses = pb.jobs.filter((j) => j[6]).sort((a, b) => a[5] - b[5]);
      this.el = document.createElement("div"); this.el.className = "pb-view";
      this.el.innerHTML = `<div class="pb-head"><span class="pill info">${label}</span><b>${esc(pb.name)}</b><span class="dim">repeat ${pb.rep} · U = ${(pb.c.reduce((s, c, i) => s + c / pb.p[i], 0) * 100).toFixed(0)}%</span><div class="pb-state"></div></div><canvas></canvas>`;
      host.append(this.el); this.cv = this.el.querySelector("canvas"); this.state = this.el.querySelector(".pb-state");
      this.cv.onpointerdown = (e) => { const r = this.cv.getBoundingClientRect(), x = e.clientX - r.left; if (x > LEFT) { seek(this.x0 + ((x - LEFT) / (r.width - LEFT - RIGHT)) * this.span); } };
    }
    size() {
      const dpr = devicePixelRatio || 1, w = this.cv.clientWidth, h = TOP + 4 * (LANE + GAP) + 6;
      this.cv.style.height = h + "px"; this.cv.width = Math.round(w * dpr); this.cv.height = Math.round(h * dpr); this.w = w; this.h = h; this.dpr = dpr;
    }
    /* what each task is doing at tick t */
    stateAt(t) {
      const pb = this.pb, onCpu = (ti) => pb.intervals.some((x) => x[0] === ti && x[1] <= t && t < x[2]);
      const cpu = [0, 1, 2, 3].find(onCpu);
      const tasks = [0, 1, 2].map((ti) => {
        let job = null; for (const j of this.byTask[ti]) { if (j[2] <= t) job = j; else break; }
        if (!job) return { s: "Waiting", c: "idle" };
        if (t >= job[4]) return { s: "Sleeping", c: "idle" };
        if (cpu === ti) return { s: t > job[5] ? "Running · LATE" : "Running", c: "run" };
        return { s: t > job[5] ? "Ready · LATE" : "Ready (preempted)", c: t > job[5] ? "late" : "ready" };
      });
      const missed = this.misses.filter((j) => j[5] <= t).length;
      return { cpu, tasks, missed };
    }
    drawState(t) {
      const s = this.stateAt(t), col = [cssVar("--t1"), cssVar("--t2"), cssVar("--t3")];
      this.state.innerHTML = `<span class="pb-cpu">CPU <b style="color:${s.cpu === 3 || s.cpu == null ? "var(--dim)" : col[s.cpu]}">${s.cpu === 3 || s.cpu == null ? "idle" : "T" + (s.cpu + 1)}</b></span>` +
        s.tasks.map((x, i) => `<span class="pb-t ${x.c}"><i style="background:${col[i]}"></i>T${i + 1} <em>${x.s}</em></span>`).join("") +
        `<span class="pb-miss ${s.missed ? "bad" : ""}">${s.missed ? "✕ " : ""}${s.missed} missed</span>`;
    }
    draw(t) {
      const ctx = this.cv.getContext("2d"), { w, h, dpr } = this, pb = this.pb;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
      const span = win >= horizon ? horizon : win; this.span = span;
      const x0 = win >= horizon ? 0 : Math.max(0, Math.min(horizon - span, t - span * 0.3)); this.x0 = x0;
      const px = (v) => LEFT + ((v - x0) / span) * (w - LEFT - RIGHT), cols = [cssVar("--t1"), cssVar("--t2"), cssVar("--t3"), cssVar("--line-3")];
      const text = cssVar("--text"), muted = cssVar("--muted"), line = cssVar("--line"), bad = cssVar("--bad"), accent = cssVar("--accent");
      const laneY = (i) => TOP + i * (LANE + GAP);
      // grid + axis
      const steps = [5, 10, 20, 25, 50, 100, 200, 250, 500, 1000], step = steps.find((s) => span / s <= 10) || 1000;
      ctx.font = "11px JetBrains Mono, ui-monospace, monospace"; ctx.textBaseline = "middle";
      for (let v = Math.ceil(x0 / step) * step; v <= x0 + span; v += step) { ctx.strokeStyle = line; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(px(v) + .5, TOP - 6); ctx.lineTo(px(v) + .5, h - 4); ctx.stroke(); ctx.fillStyle = muted; ctx.textAlign = "center"; ctx.fillText(v, px(v), 10); }
      // lanes
      const labels = pb.p.map((p, i) => [`T${i + 1}`, `T=${p} · prio ${pb.prio[i]}`]).concat([["CPU", "idle"]]);
      for (let i = 0; i < 4; i++) {
        const y = laneY(i); ctx.fillStyle = i % 2 ? "rgba(128,140,165,.05)" : "rgba(128,140,165,.09)"; ctx.fillRect(LEFT, y, w - LEFT - RIGHT, LANE);
        if (i < 3) { ctx.fillStyle = cols[i]; ctx.fillRect(10, y + 8, 4, LANE - 16); }
        ctx.textAlign = "left"; ctx.fillStyle = text; ctx.font = "600 12px Inter, system-ui, sans-serif"; ctx.fillText(labels[i][0], 20, y + LANE / 2 - 6);
        ctx.fillStyle = muted; ctx.font = "10.5px JetBrains Mono, monospace"; ctx.fillText(labels[i][1], 20, y + LANE / 2 + 8);
      }
      // executed + upcoming CPU intervals
      for (const [ti, s, e] of pb.intervals) {
        if (e < x0 || s > x0 + span) continue; const y = laneY(ti) + 4, hh = LANE - 8, a = Math.max(s, x0), b = Math.min(e, x0 + span);
        ctx.fillStyle = cols[ti];
        if (e <= t) { ctx.globalAlpha = 1; ctx.fillRect(px(a), y, Math.max(1.5, px(b) - px(a) - 1), hh); }
        else if (s >= t) { ctx.globalAlpha = 0.17; ctx.fillRect(px(a), y, Math.max(1.5, px(b) - px(a) - 1), hh); }
        else { ctx.globalAlpha = 1; ctx.fillRect(px(a), y, Math.max(1.5, px(t) - px(a)), hh); ctx.globalAlpha = 0.17; ctx.fillRect(px(t), y, Math.max(0, px(b) - px(t) - 1), hh); }
        ctx.globalAlpha = 1;
      }
      // releases, deadlines, misses
      for (const j of pb.jobs) {
        const [ti, , rel, , comp, dl, missed] = j, y = laneY(ti);
        if (rel >= x0 && rel <= x0 + span) { ctx.globalAlpha = rel <= t ? 1 : 0.3; ctx.fillStyle = muted; tri(ctx, px(rel), y + LANE - 1, 4, -1); }
        if (dl >= x0 && dl <= x0 + span && !(missed && dl <= t)) { ctx.globalAlpha = dl <= t ? 1 : 0.3; ctx.fillStyle = muted; tri(ctx, px(dl), y + 1, 4, 1); }
        ctx.globalAlpha = 1;
        if (missed && dl <= t) {
          if (dl <= x0 + span && comp >= x0) { ctx.strokeStyle = bad; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.moveTo(px(Math.max(dl, x0)), y + 4); ctx.lineTo(px(Math.min(comp, t, x0 + span)), y + 4); ctx.stroke(); }
          if (dl >= x0 && dl <= x0 + span) { ctx.strokeStyle = bad; ctx.lineWidth = 2.6; const cx = px(dl), cy = y + 4; ctx.beginPath(); ctx.moveTo(cx - 5, cy - 5); ctx.lineTo(cx + 5, cy + 5); ctx.moveTo(cx + 5, cy - 5); ctx.lineTo(cx - 5, cy + 5); ctx.stroke(); }
        }
      }
      // playhead
      const hx = px(t); ctx.strokeStyle = accent; ctx.lineWidth = 2; ctx.shadowColor = accent; ctx.shadowBlur = 8; ctx.beginPath(); ctx.moveTo(hx, TOP - 8); ctx.lineTo(hx, h - 2); ctx.stroke(); ctx.shadowBlur = 0;
      ctx.fillStyle = accent; ctx.beginPath(); ctx.moveTo(hx - 5, TOP - 12); ctx.lineTo(hx + 5, TOP - 12); ctx.lineTo(hx, TOP - 5); ctx.fill();
      this.drawState(t);
    }
  }
  function tri(ctx, x, y, r, dir) {   // dir < 0: apex up (release); dir > 0: apex down (deadline); base sits at y
    ctx.beginPath(); ctx.moveTo(x - r, y); ctx.lineTo(x + r, y); ctx.lineTo(x, y + (dir > 0 ? r * 1.6 : -r * 1.6)); ctx.closePath(); ctx.fill();
  }

  /* ---------- control ---------- */
  const redraw = () => { views.forEach((v) => v.draw(tick)); $("#pbTick").textContent = tick.toFixed(tick % 1 ? 1 : 0); $("#pbScrub").value = tick; };
  function seek(t) { tick = Math.max(0, Math.min(horizon, t)); redraw(); }
  function frame(now) {
    if (!playing) return;
    tick += ((now - last) / 1000) * TPS * parseFloat($("#pbSpeed").value); last = now;
    if (tick >= horizon) { if ($("#pbLoop").checked) tick = 0; else { tick = horizon; setPlaying(false); } }
    redraw(); if (playing) raf = requestAnimationFrame(frame);
  }
  function setPlaying(on) {
    playing = on; $("#pbPlay").innerHTML = on ? "❚❚ Pause" : `${ICONS.play} Play`;
    if (on) { if (tick >= horizon) tick = 0; last = performance.now(); raf = requestAnimationFrame(frame); } else cancelAnimationFrame(raf);
  }
  function nextMiss() {
    const next = views.flatMap((v) => v.misses.map((j) => j[5])).filter((d) => d > tick + 0.6).sort((a, b) => a - b)[0];
    if (next == null) return toast("No further missed deadlines in this run.", "info", 2400);
    seek(next - 0.5);   // just before the miss becomes visible
    setPlaying(false);
  }

  async function load(id, scenario, rep, compare, compareRep) {
    runId = id; const host = $("#pbViews"); setPlaying(false);
    const [a, b] = await Promise.all([Charts.fetchPlayback(scenario, rep), compare ? Charts.fetchPlayback(compare, compareRep || 1) : null]);
    host.innerHTML = ""; views = [new View(host, "A", a)]; if (b) views.push(new View(host, "B", b));
    horizon = Math.max(a.horizon, b ? b.horizon : 0); tick = Math.min(tick, horizon);
    $("#pbMax").textContent = horizon; $("#pbScrub").max = horizon;
    if (!a.has_trace) host.insertAdjacentHTML("afterbegin", `<p class="dim" style="padding:0 4px">This run has no trace file, so the CPU bars are unavailable (only releases and deadlines are shown).</p>`);
    views.forEach((v) => v.size()); redraw();
  }
  function init() {
    $("#pbPlay").onclick = () => setPlaying(!playing);
    $("#pbReset").onclick = () => { setPlaying(false); seek(0); };
    $("#pbStep").onclick = () => { setPlaying(false); seek(Math.floor(tick) + 1); };
    $("#pbMiss").onclick = nextMiss;
    $("#pbScrub").oninput = (e) => seek(parseFloat(e.target.value));
    $("#pbWin").onchange = (e) => { win = e.target.value === "full" ? Infinity : parseInt(e.target.value, 10); redraw(); };
    addEventListener("resize", debounce(() => { views.forEach((v) => v.size()); redraw(); }, 120));
    addEventListener("themechange", () => requestAnimationFrame(redraw));
    addEventListener("keydown", (e) => {
      if (/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) && document.activeElement.type !== "range") return;
      if (e.code === "Space" && views.length) { e.preventDefault(); setPlaying(!playing); }
      else if (e.key === "ArrowRight" && views.length) { setPlaying(false); seek(Math.floor(tick) + 1); }
      else if (e.key === "ArrowLeft" && views.length) { setPlaying(false); seek(Math.ceil(tick) - 1); }
    });
  }
  return { init, load, redraw };
})();
