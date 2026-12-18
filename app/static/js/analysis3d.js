/* Analysis page: 3D deadline landscape (every scenario × task) + 3D measured schedule of the selected scenario.
 * Uses analysis.js globals (A, runId, selectScenario, Playback) and Scene3D / skyline3d from scene3d.js. */
(() => {
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const METRIC = {
    maxrd: { key: "max_r_over_d", label: "max response / deadline", fmt: (v) => v.toFixed(2) + "×", scale: 2.6, plane: 1, note: "The red glass plane is the deadline (R / D = 1). Every bar that pierces it missed a deadline." },
    meanrd: { key: "mean_r_over_d", label: "mean response / deadline", fmt: (v) => v.toFixed(2) + "×", scale: 2.6, plane: 1, note: "Mean response time as a share of the deadline. The red plane marks R = D." },
    miss: { key: "miss_rate", label: "deadline-miss rate", fmt: (v) => (v * 100).toFixed(1) + "%", scale: 6.5, plane: null, note: "Height = share of jobs that missed their deadline. Flat floor = every deadline met." },
  };
  let metric = "maxrd", land, sky;

  function buildLand() {
    const rep = A.data.report, names = rep.scenarios.map((s) => s.name), n = names.length, M = METRIC[metric];
    const SX = 2.6, SZ = 2.1, BW = 1.35, x0 = -((n - 1) * SX) / 2, col = [css("--t1"), css("--t2"), css("--t3")], bad = css("--bad");
    land.clear();
    land.plane({ y: 0, x0: x0 - 1.6, x1: -x0 + 1.6, z0: -3.4, z1: 3.4, color: col[0], alpha: 0.05, bias: 1000 });
    if (M.plane != null) {
      const y = M.plane * M.scale;
      land.plane({ y, x0: x0 - 1.6, x1: -x0 + 1.6, z0: -3.4, z1: 3.4, color: bad, alpha: 0.13, bias: -0.5 });
      land.label([x0 - 1.7, y, 3.4], "deadline", { color: "rgba(255,139,136,.9)", align: "right", font: "700 10.5px ui-monospace, monospace" });
    }
    names.forEach((nm, i) => {
      const x = x0 + i * SX;
      land.label([x, 0, 3.9], nm.length > 15 ? nm.slice(0, 14) + "…" : nm, { color: nm === A.sel ? "#c9ccff" : "rgba(160,170,190,.85)", font: (nm === A.sel ? "800" : "600") + " 10.5px system-ui, sans-serif" });
      [0, 1, 2].forEach((t) => {
        const row = rep.tasks.find((r) => r.scenario === nm && r.task === TASKS[t]); if (!row) return;
        const v = row[M.key] ?? 0, missed = row.misses > 0, z = (1 - t) * SZ;
        land.box({ x: x - BW / 2, y: 0, z: z - BW / 2, w: BW, h: Math.max(0.04, v * M.scale), d: BW, color: col[t], alpha: nm === A.sel || !A.sel ? 1 : 0.85,
          glow: missed ? bad : null, delay: i * 90 + t * 60, grow: 700, bounce: true,
          data: { nm, t, v, row } });
      });
    });
    [0, 1, 2].forEach((t) => land.label([x0 - 1.4, 0.1, (1 - t) * SZ], TASKS[t], { color: col[t], font: "800 11px system-ui, sans-serif", align: "right" }));
    land.dist = Math.max(12.5, 7 + n * 2.2); land.target = [0, 1.4, 0.3];
    $("#landNote").textContent = M.note;
    land.replay();
  }
  function landTip(d) {
    const r = d.row, M = METRIC[metric];
    return `<b>${esc(d.nm)}</b> · <b style="color:var(--t${d.t + 1})">${TASKS[d.t]}</b><br>${M.label}: <b class="num">${M.fmt(d.v)}</b><br>
      <span class="dim">misses</span> <span class="num ${r.misses ? "miss" : ""}">${r.misses}/${r.releases}</span> · <span class="dim">max R</span> <span class="num">${r.max_r ?? "–"}</span> · <span class="dim">R* (RTA)</span> <span class="num">${r.rta_R ?? "n/a"}</span><br><span class="dim">click to focus this scenario</span>`;
  }

  let skyReq = 0;
  async function buildSky(scen, rep) {
    if (!scen) return;
    const my = ++skyReq;
    const d = await api(`/api/runs/${runId}/playback?scenario=${encodeURIComponent(scen)}&rep=${rep || ""}`).catch(() => null);
    if (!d || my !== skyReq) return;
    const maxP = Math.max(...d.p); let L = 1; for (const x of d.p) { L = (L / gcd(L, x)) * x; if (L > 1e5) break; }
    const W = Math.min(d.horizon, Math.max(Math.min(L, 400), Math.min(2 * maxP, 400)));
    const jobs = d.jobs.map(([task, , rel, start, comp, dl, missed]) => ({ task, rel, dl, comp, start, missed: !!missed }));
    const segs = d.intervals.length ? d.intervals.filter((s) => s[0] < 3) : jobs.filter((j) => j.start != null && j.comp != null).map((j) => [j.task, j.start, j.comp]);
    skyline3d(sky, { segs, jobs, p: d.p, prio: d.prio, W, play: 1400 });
    const miss = jobs.filter((j) => j.missed && j.dl <= W).length;
    $("#sky2Title").textContent = `${d.name} · repeat ${d.rep}`;
    $("#sky2Info").innerHTML = `<span class="num">ticks 0 → ${W}${d.has_trace ? "" : " · from job records"}</span>
      <span class="num">prio ${d.prio.join(" / ")}</span>
      <span class="pill ${miss ? "bad" : "good"}">${miss ? `${miss} miss${miss > 1 ? "es" : ""} in this window` : "no misses in this window"}</span>`;
    $("#skyScreen").classList.toggle("alarm", miss > 0);
  }
  function skyTip(d) {
    const T = `<b style="color:var(--t${d.task + 1})">T${d.task + 1}</b>`;
    if (d.kind === "seg") return `${T} ran on the CPU<br><span class="num">tick ${d.s} → ${d.e}</span> <span class="dim">(${d.e - d.s} ticks)</span>`;
    return `${T} <b class="miss">missed its deadline</b><br><span class="num">released ${d.rel} · deadline ${d.dl} · finished ${d.comp ?? "–"}</span>`;
  }

  function init() {
    land = new Scene3D($("#landCv"), { yaw: -0.5, pitch: 0.42, dist: 20, fov: 1.5, autoRotate: 0.3, swing: 0.32,
      onHover: (d, m) => tip3d(d && landTip(d), m), onClick: (d) => { tip3d(null); selectScenario(d.nm); } });
    sky = new Scene3D($("#sky2"), { yaw: -0.38, pitch: 0.5, dist: 21, fov: 1.55, target: [0, 0.4, 0.6], autoRotate: 0.3, swing: 0.3,
      onHover: (d, m) => tip3d(d && skyTip(d), m) });
    $("#landMetric").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; metric = b.dataset.m; $$("#landMetric button").forEach((x) => x.classList.toggle("on", x === b)); buildLand(); };
    buildLand(); buildSky(A.sel, $("#fcRep").value);
    // follow the scenario / repeat selection used by the rest of the page
    const orig = Playback.load;
    Playback.load = function (rid, scen, rep) { buildSky(scen, rep); buildLand(); return orig.apply(this, arguments); };
    addEventListener("themechange", () => setTimeout(() => { buildLand(); buildSky(A.sel, $("#fcRep").value); }, 40));
  }
  const wait = setInterval(() => { if (A.data && A.sel && $("#fcRep").value) { clearInterval(wait); init(); } }, 120);
  setTimeout(() => clearInterval(wait), 30000);
})();
