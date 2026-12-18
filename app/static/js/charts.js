/* Interactive charts (Plotly, vendored locally). Mirrors the nine matplotlib figures. */
const Charts = (() => {
  let D = null, R = null, runId = "";
  const byST = new Map(), bySRT = new Map();
  const push = (m, k, v) => { const a = m.get(k); a ? a.push(v) : m.set(k, [v]); };
  const pbCache = new Map();

  function init(id, data, report) {
    runId = id; D = data; R = report; byST.clear(); bySRT.clear();
    const J = D.jobs;
    for (let i = 0; i < J.s.length; i++) { push(byST, `${J.s[i]}|${J.t[i]}`, i); push(bySRT, `${J.s[i]}|${J.rep[i]}|${J.t[i]}`, i); }
  }

  /* ---------- theme helpers ---------- */
  const tc = () => [cssVar("--t1"), cssVar("--t2"), cssVar("--t3")];
  const ax = (title, extra = {}) => ({
    title: { text: title, font: { size: 12 }, standoff: 8 }, gridcolor: cssVar("--line"), zerolinecolor: cssVar("--line-2"),
    linecolor: cssVar("--line-2"), tickcolor: cssVar("--line-2"), automargin: true, ...extra });
  const layout = (o = {}) => ({
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", height: 380,
    font: { family: "Inter, system-ui, sans-serif", color: cssVar("--muted"), size: 12 },
    margin: { l: 58, r: 22, t: 46, b: 50 }, hovermode: "closest",
    hoverlabel: { bgcolor: cssVar("--panel-3"), bordercolor: cssVar("--line-3"), font: { color: cssVar("--text"), family: "JetBrains Mono, ui-monospace, monospace", size: 12 } },
    legend: { orientation: "h", x: 1, xanchor: "right", y: 1.02, yanchor: "bottom", font: { color: cssVar("--text") }, itemclick: "toggle", itemdoubleclick: "toggleothers" },
    ...o });
  const CFG = { responsive: true, displaylogo: false, scrollZoom: false, modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"], toImageButtonOptions: { format: "png", scale: 2 } };
  const hline = (y, label) => ({ shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y, line: { color: cssVar("--bad"), width: 1.4, dash: "dash" } }],
    annotations: label ? [{ xref: "paper", x: 1, y, xanchor: "right", yanchor: "bottom", text: label, showarrow: false, font: { color: cssVar("--bad"), size: 11 } }] : [] });
  const names = () => D.scenarios.map((s) => s.name);
  const ids = (s, t) => byST.get(`${s}|${t}`) || [];
  const pick = (a, idx) => idx.map((i) => a[i]);
  const mean = (a) => a.reduce((x, y) => x + y, 0) / (a.length || 1);
  const std = (a) => { const m = mean(a); return Math.sqrt(mean(a.map((x) => (x - m) ** 2))); };

  /* ---------- playback / gantt data ---------- */
  async function fetchPlayback(scenario, rep) {
    const k = `${runId}|${scenario}|${rep}`;
    if (!pbCache.has(k)) pbCache.set(k, api(`/api/runs/${runId}/playback?` + new URLSearchParams({ scenario, rep })));
    return pbCache.get(k);
  }

  /* ---------- builders: each returns [traces, layout] ---------- */
  const B = {
    async timeline(c) {
      const pb = await fetchPlayback(D.scenarios[c.s].name, c.rep), col = [...tc(), cssVar("--line-2")];
      const lanes = pb.p.map((p, i) => `T${i + 1}  T=${p}  prio ${pb.prio[i]}`).concat(["CPU idle"]);
      const data = [];
      [0, 1, 2, 3].forEach((t) => {
        const iv = pb.intervals.filter((x) => x[0] === t);
        data.push({ type: "bar", orientation: "h", name: t === 3 ? "idle" : `T${t + 1}`, y: iv.map(() => lanes[t]), x: iv.map((x) => x[2] - x[1]), base: iv.map((x) => x[1]),
          customdata: iv.map((x) => [x[1], x[2]]), width: 0.56, marker: { color: col[t], line: { color: cssVar("--panel"), width: 1 } },
          hovertemplate: `<b>${t === 3 ? "CPU idle" : "T" + (t + 1) + " on the CPU"}</b><br>ticks %{customdata[0]} → %{customdata[1]}  (%{x} ticks)<extra></extra>`, showlegend: t < 3 });
      });
      const rel = pb.jobs.map((j) => ({ x: j[2], y: lanes[j[0]], t: j[0], i: j[1] }));
      data.push({ type: "scatter", mode: "markers", name: "release", x: rel.map((r) => r.x), y: rel.map((r) => r.y), customdata: rel.map((r) => [r.t + 1, r.i]),
        marker: { symbol: "triangle-up", size: 7, color: cssVar("--dim") }, hovertemplate: "T%{customdata[0]} job #%{customdata[1]} released at %{x}<extra></extra>" });
      const miss = pb.jobs.filter((j) => j[6]);
      data.push({ type: "scatter", mode: "markers", name: "deadline missed", x: miss.map((j) => j[5]), y: miss.map((j) => lanes[j[0]]),
        customdata: miss.map((j) => [j[0] + 1, j[1], j[4], j[5]]), marker: { symbol: "x", size: 11, color: cssVar("--bad"), line: { color: cssVar("--bad"), width: 2 } },
        hovertemplate: "<b>T%{customdata[0]} job #%{customdata[1]} missed</b><br>deadline %{customdata[3]}, finished %{customdata[2]}<extra></extra>" });
      return [data, layout({ barmode: "overlay", height: 340, xaxis: ax("kernel tick", { range: [c.t0, c.t1] }),
        yaxis: ax("", { autorange: "reversed", categoryorder: "array", categoryarray: lanes, type: "category", showgrid: false }), margin: { l: 150, r: 22, t: 34, b: 50 }, dragmode: "pan" })];
    },

    misses() {
      const n = names(), st = n.map((_, s) => [0, 1, 2].map((t) => {
        const reps = D.scenarios[s].reps.map((r) => { const a = bySRT.get(`${s}|${r}|${t}`) || [], m = a.filter((i) => D.jobs.missed[i]).length; return [m, a.length]; });
        const rates = reps.map(([m, k]) => (k ? m / k : 0)), tot = reps.reduce((x, r) => x + r[0], 0), cnt = reps.reduce((x, r) => x + r[1], 0);
        return { rate: cnt ? tot / cnt : 0, sd: rates.length > 1 ? std(rates) : 0, m: tot, n: cnt };
      }));
      const data = [0, 1, 2].map((t) => ({ type: "bar", name: `T${t + 1}`, x: n, y: st.map((r) => r[t].rate * 100), customdata: st.map((r) => [r[t].m, r[t].n]),
        error_y: { type: "data", visible: st.some((r) => r[t].sd > 0), array: st.map((r) => r[t].sd * 100), color: cssVar("--muted"), thickness: 1.2, width: 3 },
        text: st.map((r) => (r[t].rate ? `${(r[t].rate * 100).toFixed(r[t].rate >= 0.1 ? 0 : 1)}%` : "")), textposition: "outside", cliponaxis: false, textfont: { color: cssVar("--text") },
        marker: { color: tc()[t], line: { color: cssVar("--panel"), width: 1.5 } }, hovertemplate: `<b>%{x}</b><br>T${t + 1}: %{y:.1f}% (%{customdata[0]} of %{customdata[1]} jobs missed)<extra></extra>` }));
      return [data, layout({ barmode: "group", bargap: 0.3, bargroupgap: 0.06, xaxis: ax("", { type: "category" }), yaxis: ax("jobs missing their deadline (%)", { rangemode: "tozero" }) })];
    },

    response_time(c) {
      const data = [], badx = [], bady = [], badc = [];
      [0, 1, 2].forEach((t) => {
        const a = bySRT.get(`${c.s}|${c.rep}|${t}`) || [], J = D.jobs;
        data.push({ type: "scatter", mode: "lines+markers", name: `T${t + 1}`, x: pick(J.rel, a), y: a.map((i) => J.resp[i] / J.period[i]),
          customdata: a.map((i) => [J.idx[i], J.resp[i], J.dl[i] - J.comp[i], J.period[i]]), line: { color: tc()[t], width: 2 }, marker: { size: 5 },
          hovertemplate: `<b>T${t + 1} job #%{customdata[0]}</b><br>R = %{customdata[1]} ticks  (%{y:.2f} × D=%{customdata[3]})<br>slack %{customdata[2]} ticks<extra></extra>` });
        a.filter((i) => J.missed[i]).forEach((i) => { badx.push(J.rel[i]); bady.push(J.resp[i] / J.period[i]); badc.push([t + 1, J.idx[i]]); });
      });
      data.push({ type: "scatter", mode: "markers", name: "deadline missed", x: badx, y: bady, customdata: badc, marker: { symbol: "x", size: 11, color: cssVar("--bad"), line: { color: cssVar("--bad"), width: 2 } },
        hovertemplate: "<b>T%{customdata[0]} job #%{customdata[1]} MISSED</b><br>R/D = %{y:.2f}<extra></extra>" });
      return [data, layout({ ...hline(1, "deadline  (R = D)"), xaxis: ax("release tick of the job"), yaxis: ax("response time / deadline", { rangemode: "tozero" }), margin: { l: 58, r: 22, t: 34, b: 50 } })];
    },

    response_dist() { return boxes((J, i) => J.resp[i] / J.period[i], "response time / deadline (R / D)", 1, "deadline"); },
    host() { return boxes((J, i) => J.cpu[i], "measured CPU time / ideal (C × tick)", 1, "ideal"); },

    cdf(c) {
      const data = [], pairs = [[c.s, "solid"]].concat(c.cmp >= 0 ? [[c.cmp, "dash"]] : []);
      pairs.forEach(([s, dash]) => [0, 1, 2].forEach((t) => {
        const v = pick(D.jobs.resp, ids(s, t)).map((r, k) => r / D.jobs.period[ids(s, t)[k]]).sort((a, b) => a - b), n = v.length;
        data.push({ type: "scatter", mode: "lines", name: pairs.length > 1 ? `T${t + 1} · ${D.scenarios[s].name}` : `T${t + 1}`, legendgroup: `T${t + 1}`, x: [v[0], ...v], y: [0, ...v.map((_, i) => ((i + 1) / n) * 100)],
          line: { color: tc()[t], width: 2.4, dash, shape: "hv" }, hovertemplate: `<b>T${t + 1}</b> · ${D.scenarios[s].name}<br>%{y:.0f}% of jobs finish within %{x:.2f} × D<extra></extra>` });
      }));
      const l = layout({ xaxis: ax("response time / deadline (R / D)", { rangemode: "tozero" }), yaxis: ax("% of jobs finished by then", { range: [0, 102] }),
        shapes: [{ type: "line", yref: "paper", x0: 1, x1: 1, y0: 0, y1: 1, line: { color: cssVar("--bad"), width: 1.4, dash: "dash" } }],
        annotations: [{ yref: "paper", x: 1, y: 0.04, xanchor: "left", text: " deadline →  missed", showarrow: false, font: { color: cssVar("--bad"), size: 11 } }] });
      return [data, l];
    },

    theory() {
      const n = names(), T = R.tasks, data = [];
      [0, 1, 2].forEach((t) => {
        const rows = n.map((nm) => T.find((r) => r.scenario === nm && r.task === `T${t + 1}`)), x = n.map((_, i) => i + (t - 1) * 0.24);
        data.push({ type: "scatter", mode: "markers", name: `T${t + 1} measured`, x, y: rows.map((r) => r.mean_r / r.period),
          error_y: { type: "data", symmetric: false, array: rows.map((r) => (r.max_r - r.mean_r) / r.period), arrayminus: rows.map((r) => (r.mean_r - r.min_r) / r.period), color: tc()[t], thickness: 5, width: 0 },
          marker: { color: tc()[t], size: 10, line: { color: cssVar("--panel"), width: 1.5 } }, customdata: rows.map((r) => [r.min_r, r.mean_r, r.max_r, r.period]),
          hovertemplate: `<b>T${t + 1}</b> · %{text}<br>measured R: min %{customdata[0]} · mean %{customdata[1]:.1f} · max %{customdata[2]}  (D=%{customdata[3]})<extra></extra>`, text: n });
        const ok = rows.map((r, i) => (r.rta_applicable && r.rta_R != null ? i : -1)).filter((i) => i >= 0);
        data.push({ type: "scatter", mode: "markers", name: `T${t + 1} RTA bound R*`, legendgroup: `T${t + 1}`, x: ok.map((i) => x[i]), y: ok.map((i) => rows[i].rta_R / rows[i].period), customdata: ok.map((i) => [rows[i].rta_R, rows[i].period]),
          marker: { symbol: "diamond-open", size: 13, color: cssVar("--text"), line: { width: 2, color: cssVar("--text") } }, hovertemplate: `<b>T${t + 1}</b> ideal RTA bound<br>R* = %{customdata[0]} ticks  (%{y:.2f} × D=%{customdata[1]})<extra></extra>` });
      });
      return [data, layout({ ...hline(1, "deadline"), xaxis: ax("", { tickvals: n.map((_, i) => i), ticktext: n, range: [-0.6, n.length - 0.4] }), yaxis: ax("response time / deadline", { rangemode: "tozero" }), height: 400 })];
    },

    utilization() {
      const sc = R.scenarios, n = sc.map((s) => s.name);
      const data = [{ type: "bar", name: "theoretical ΣC/T", x: n, y: sc.map((s) => s.utilization * 100), marker: { color: "rgba(0,0,0,0)", line: { color: cssVar("--text"), width: 2 } }, hovertemplate: "<b>%{x}</b><br>theory: %{y:.1f}%<extra></extra>" },
        { type: "bar", name: "measured busy", x: n, y: sc.map((s) => (s.measured_busy == null ? null : s.measured_busy * 100)), marker: { color: cssVar("--muted") }, opacity: 0.8,
          customdata: sc.map((s) => s.overhead_pp), hovertemplate: "<b>%{x}</b><br>measured: %{y:.1f}%  (overhead %{customdata:+.1f} pp)<extra></extra>" }];
      const bound = 77.98;
      return [data, layout({ barmode: "group", bargap: 0.35, xaxis: ax("", { type: "category" }), yaxis: ax("CPU utilization (%)", { range: [0, Math.max(110, ...sc.map((s) => s.utilization * 100 + 10))] }),
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: bound, y1: bound, line: { color: cssVar("--dim"), dash: "dash", width: 1.3 } }, { type: "line", xref: "paper", x0: 0, x1: 1, y0: 100, y1: 100, line: { color: cssVar("--line-3"), width: 1.3 } }],
        annotations: [{ xref: "paper", x: 0, y: bound, xanchor: "left", yanchor: "bottom", text: "RMS bound 77.98%", showarrow: false, font: { color: cssVar("--dim"), size: 11 } }] })];
    },

    heatmap(c) {
      const sm = D.scenarios[c.s], J = D.jobs, lanes = sm.p.map((p, i) => `T${i + 1}  T=${p}  prio ${sm.prio[i]}`), data = [];
      [0, 1, 2].forEach((t) => {
        const a = bySRT.get(`${c.s}|${c.rep}|${t}`) || [];
        data.push({ type: "bar", orientation: "h", name: `T${t + 1}`, y: a.map(() => lanes[t]), x: pick(J.period, a), base: pick(J.rel, a), width: 0.8, showlegend: false,
          customdata: a.map((i) => [t + 1, J.idx[i], J.comp[i], J.dl[i], J.dl[i] - J.comp[i], J.missed[i] ? "MISSED" : "met"]),
          marker: { color: a.map((i) => Math.max(-1, Math.min(1, (J.dl[i] - J.comp[i]) / J.period[i]))), coloraxis: "coloraxis", line: { color: cssVar("--panel"), width: 1.5 },
            pattern: { shape: a.map((i) => (J.missed[i] ? "/" : "")), fgcolor: cssVar("--text"), size: 7, solidity: 0.3 } },
          hovertemplate: "<b>T%{customdata[0]} job #%{customdata[1]}</b> · %{customdata[5]}<br>done %{customdata[2]} · deadline %{customdata[3]}<br>slack %{customdata[4]} ticks<extra></extra>" });
      });
      return [data, layout({ barmode: "overlay", height: 330, xaxis: ax("kernel tick  (each cell = one job, release → deadline)", { range: [0, sm.horizon] }), yaxis: ax("", { autorange: "reversed", type: "category", showgrid: false }),
        margin: { l: 150, r: 20, t: 20, b: 50 },
        coloraxis: { cmin: -1, cmax: 1, colorscale: [[0, cssVar("--bad")], [0.5, cssVar("--line-2")], [1, cssVar("--t1")]], colorbar: { title: { text: "slack / period", side: "right" }, thickness: 12, len: 0.9, tickfont: { color: cssVar("--muted") } } } })];
    },
  };

  function boxes(fn, ytitle, ref, refLabel) {
    const n = names(), J = D.jobs, data = [0, 1, 2].map((t) => {
      const x = [], y = [];
      n.forEach((nm, s) => ids(s, t).forEach((i) => { x.push(nm); y.push(fn(J, i)); }));
      return { type: "box", name: `T${t + 1}`, x, y, boxpoints: "outliers", marker: { color: tc()[t], size: 4, opacity: 0.7 }, line: { color: tc()[t], width: 1.6 }, fillcolor: tc()[t] + "55", hoverinfo: "y+name" };
    });
    return [data, layout({ boxmode: "group", ...hline(ref, refLabel), xaxis: ax("", { type: "category" }), yaxis: ax(ytitle, { rangemode: "tozero" }), height: 400 })];
  }

  async function render(name, el, ctx) {
    const [data, lay] = await B[name](ctx);
    await Plotly.react(el, data, lay, CFG);
  }
  return { init, setRun: (id) => { runId = id; }, render, fetchPlayback, layout, ax, hline, tc, CFG, names: () => names() };
})();
