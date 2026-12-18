/* Compare page: two runs side by side, scenarios matched by name. */
renderTopbar("compare");
$("#swap").innerHTML = ICONS.swap;

const Q = new URLSearchParams(location.search);
const S = { runs: [], a: null, b: null, ra: null, rb: null, sort: {} };

async function boot() {
  S.runs = (await api("/api/runs").catch(() => [])).filter((r) => r.status === "done" || r.status === "cancelled");
  if (S.runs.length < 2) return showEmpty();
  const opt = (r) => `<option value="${r.id}">${esc(r.title || r.id)} · ${when(r.created)} · ${r.scenarios} scenario(s)</option>`;
  $("#selA").innerHTML = $("#selB").innerHTML = S.runs.map(opt).join("");
  const pickA = [Q.get("a"), sessionStorage.lastRun, S.runs[0].id].find((id) => S.runs.some((r) => r.id === id));
  const pickB = [Q.get("b"), ...S.runs.map((r) => r.id)].find((id) => id && id !== pickA && S.runs.some((r) => r.id === id));
  $("#selA").value = pickA; $("#selB").value = pickB;
  $("#selA").onchange = $("#selB").onchange = load;
  $("#swap").onclick = () => { const a = $("#selA").value; $("#selA").value = $("#selB").value; $("#selB").value = a; load(); };
  addEventListener("themechange", () => S.ra && renderCharts());
  load();
}
function showEmpty() {
  $(".cmp-picks").classList.add("hidden");
  $("#empty").classList.remove("hidden");
  $("#empty").innerHTML = `<h2>You need at least two finished runs</h2><p>Run a simulation (or import results) twice, for example once with RMS and once with another configuration, then compare them here.</p><a class="btn primary" href="/">Go to the Run page</a>`;
}
async function load() {
  const a = $("#selA").value, b = $("#selB").value;
  if (a === b) { toast("Pick two different runs to compare.", "warn"); }
  history.replaceState(null, "", `/compare?a=${a}&b=${b}`);
  try { [S.ra, S.rb] = await Promise.all([api(`/api/runs/${a}`), api(`/api/runs/${b}`)]); }
  catch (e) { return toast(e.message, "error"); }
  S.a = a; S.b = b; $("#content").classList.remove("hidden");
  render();
}

/* ---------- helpers ---------- */
const eps = 1e-9;
function delta(a, b, { lowerBetter = true, fmt = (x) => x.toFixed(1), unit = "", neutral = false, tol = eps } = {}) {
  if (a == null || b == null) return `<span class="dl">–</span>`;
  const d = b - a;
  if (Math.abs(d) < tol) return `<span class="dl" title="within measurement noise">≈ same</span>`;
  const better = neutral ? null : lowerBetter ? d < 0 : d > 0;
  return `<span class="dl ${better == null ? "" : better ? "good" : "bad"}">${d > 0 ? "▲" : "▼"} ${d > 0 ? "+" : "−"}${fmt(Math.abs(d))}${unit}</span>`;
}
const pp = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");
const norm = (n) => String(n).toLowerCase().replace(/[^a-z0-9]+/g, "");
function matchScenarios() {
  const sa = S.ra.report.scenarios, sb = S.rb.report.scenarios, byName = new Map(sb.map((s) => [norm(s.name), s])), used = new Set();
  let pairs = sa.map((s) => { const m = byName.get(norm(s.name)); if (m) used.add(m.name); return [s, m || null]; });
  sb.forEach((s) => { if (!used.has(s.name)) pairs.push([null, s]); });
  let note = "";
  if (!pairs.some((p) => p[0] && p[1]) && sa.length === sb.length) { pairs = sa.map((s, i) => [s, sb[i]]); note = "The runs share no scenario names, so scenarios are matched by order."; }
  else if (!pairs.some((p) => p[0] && p[1])) note = "The runs share no scenario names, so nothing can be matched. Totals above still compare the two runs as a whole.";
  else if (pairs.some((p) => !p[0] || !p[1])) note = "Scenarios that exist in only one of the runs are shown with a dash on the other side.";
  return { pairs, label: (p) => (p[0] && p[1] && p[0].name !== p[1].name ? `${p[0].name} ⇄ ${p[1].name}` : (p[0] || p[1]).name), note };
}
const taskRow = (rep, scen, task) => rep.report.tasks.find((t) => t.scenario === scen && t.task === task);

/* ---------- render ---------- */
function render() {
  const A = S.ra, B = S.rb;
  $("#heads").innerHTML = [["a", A, S.a], ["b", B, S.b]].map(([k, r, id]) => `
    <div class="card cmp-head rise"><div class="top"><i class="ab ${k}">${k.toUpperCase()}</i><b class="t">${esc(r.meta.title || id)}</b><a class="btn sm" href="/analysis?run=${id}">Open analysis →</a></div>
    <div class="meta"><span class="pill">${when(r.meta.created)}</span><span class="pill">${r.report.kpis.scenarios} scenario(s) · ${r.report.kpis.runs} run(s)</span><span class="pill">${r.report.kpis.jobs} jobs</span>${r.meta.host?.compiler ? `<span class="pill">${esc(r.meta.host.compiler)}</span>` : ""}<span class="pill info">${esc({ manual: "manual", csv: "CSV", import: "imported" }[r.meta.source] || r.meta.source)}</span></div></div>`).join("");

  const ka = A.report.kpis, kb = B.report.kpis;
  const cards = [
    ["Deadline misses", `${ka.misses}`, `${kb.misses}`, delta(ka.misses, kb.misses, { fmt: (x) => x.toFixed(0) })],
    ["Miss rate", pp(ka.miss_rate), pp(kb.miss_rate), delta(ka.miss_rate, kb.miss_rate, { fmt: (x) => (x * 100).toFixed(2), unit: " pp", tol: 0.0005 })],
    ["Worst scenario miss rate", pp(ka.worst_miss_rate), pp(kb.worst_miss_rate), delta(ka.worst_miss_rate, kb.worst_miss_rate, { fmt: (x) => (x * 100).toFixed(1), unit: " pp", tol: 0.0005 })],
    ["Max response / deadline", fix(ka.max_r_over_d, 2) + "×", fix(kb.max_r_over_d, 2) + "×", delta(ka.max_r_over_d, kb.max_r_over_d, { fmt: (x) => x.toFixed(2), unit: "×", tol: 0.05 })],
    ["Clean scenarios", `${ka.scenarios_clean}/${ka.scenarios}`, `${kb.scenarios_clean}/${kb.scenarios}`, delta(ka.scenarios_clean / ka.scenarios, kb.scenarios_clean / kb.scenarios, { lowerBetter: false, fmt: (x) => (x * 100).toFixed(0), unit: " pp", tol: 0.005 })],
    ["Mean CPU busy", pp(ka.mean_busy), pp(kb.mean_busy), delta(ka.mean_busy, kb.mean_busy, { neutral: true, fmt: (x) => (x * 100).toFixed(1), unit: " pp", tol: 0.0005 })],
  ];
  $("#kpis").innerHTML = cards.map(([k, a, b, d]) => `<div class="kpi rise"><span class="k">${k}</span><span class="ab-vals"><span title="A">${a}</span><span class="arrow">→</span><span title="B">${b}</span></span><span class="s">${d}</span></div>`).join("");

  const m = matchScenarios();
  $("#matchNote").classList.toggle("hidden", !m.note); $("#matchNote").textContent = m.note;
  renderScenarioTable(m); renderTaskTable(m); renderInsights(); renderCharts(m);
}

function sortable(tbl, cols, rows, key) {
  const st = (S.sort[key] ||= { col: null, dir: 1 });
  if (st.col != null) rows = [...rows].sort((x, y) => { const a = cols[st.col].v(x), b = cols[st.col].v(y); return (a == null) - (b == null) || (a > b ? 1 : a < b ? -1 : 0) * st.dir; });
  tbl.innerHTML = `<thead><tr>${cols.map((c, i) => `<th class="sortable ${c.l ? "l" : ""} ${c.gap ? "gap" : ""}" data-i="${i}">${c.h}<span class="arr">${st.col === i ? (st.dir > 0 ? "▲" : "▼") : ""}</span></th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td class="${c.l ? "l txt" : ""} ${c.gap ? "gap" : ""}">${c.f ? c.f(r) : c.v(r)}</td>`).join("")}</tr>`).join("")}</tbody>`;
  tbl.querySelectorAll("th").forEach((th) => (th.onclick = () => { const i = +th.dataset.i; st.dir = st.col === i ? -st.dir : 1; st.col = i; sortable(tbl, cols, rows, key); }));
}

function renderScenarioTable(m) {
  const rows = m.pairs.map((p) => ({ label: m.label(p), a: p[0], b: p[1] }));
  const maxRD = (rep, s) => { const t = rep.report.tasks.filter((x) => x.scenario === s.name); return t.length ? Math.max(...t.map((x) => x.max_r_over_d)) : null; };
  const cols = [
    { h: "Scenario", l: 1, v: (r) => r.label, f: (r) => `<b>${esc(r.label)}</b>` },
    { h: "Priority A", v: (r) => r.a?.prio.join("/"), f: (r) => r.a?.prio.join(" / ") ?? "–", gap: 1 }, { h: "Priority B", v: (r) => r.b?.prio.join("/"), f: (r) => r.b?.prio.join(" / ") ?? "–" },
    { h: "Miss % A", v: (r) => r.a?.miss_rate, f: (r) => pp(r.a?.miss_rate), gap: 1 }, { h: "Miss % B", v: (r) => r.b?.miss_rate, f: (r) => pp(r.b?.miss_rate) },
    { h: "Δ miss", v: (r) => (r.a && r.b ? r.b.miss_rate - r.a.miss_rate : null), f: (r) => (r.a && r.b ? delta(r.a.miss_rate, r.b.miss_rate, { fmt: (x) => (x * 100).toFixed(1), unit: " pp", tol: 0.0005 }) : "–") },
    { h: "Max R/D A", v: (r) => (r.a ? maxRD(S.ra, r.a) : null), f: (r) => (r.a ? fix(maxRD(S.ra, r.a), 2) : "–"), gap: 1 }, { h: "Max R/D B", v: (r) => (r.b ? maxRD(S.rb, r.b) : null), f: (r) => (r.b ? fix(maxRD(S.rb, r.b), 2) : "–") },
    { h: "Δ max R/D", v: (r) => (r.a && r.b ? maxRD(S.rb, r.b) - maxRD(S.ra, r.a) : null), f: (r) => (r.a && r.b ? delta(maxRD(S.ra, r.a), maxRD(S.rb, r.b), { fmt: (x) => x.toFixed(2), unit: "×", tol: 0.05 }) : "–") },
    { h: "Verdict", l: 1, gap: 1, v: (r) => (r.a && r.b ? r.b.miss_rate - r.a.miss_rate : 0), f: (r) => { if (!r.a || !r.b) return `<span class="pill">only in ${r.a ? "A" : "B"}</span>`; const d = r.b.miss_rate - r.a.miss_rate; return Math.abs(d) < 0.0005 ? `<span class="pill">same</span>` : d < 0 ? `<span class="pill good">▼ B improves</span>` : `<span class="pill bad">▲ B is worse</span>`; } },
  ];
  sortable($("#scTbl"), cols, rows, "sc");
}

function renderTaskTable(m) {
  const rows = [];
  m.pairs.forEach((p) => ["T1", "T2", "T3"].forEach((t) => {
    const a = p[0] && taskRow(S.ra, p[0].name, t), b = p[1] && taskRow(S.rb, p[1].name, t);
    if (a || b) rows.push({ sc: m.label(p), t, a, b });
  }));
  const p95 = (x) => (x ? x.p95_r / x.period : null);
  const num = (f) => (r) => f(r);
  const pair = (h, fa, fmt, opts = {}) => [
    { h: h + " A", v: (r) => fa(r.a), f: (r) => (r.a ? fmt(fa(r.a)) : "–"), gap: 1 }, { h: h + " B", v: (r) => fa(r.b), f: (r) => (r.b ? fmt(fa(r.b)) : "–") },
    { h: "Δ", v: (r) => (r.a && r.b ? fa(r.b) - fa(r.a) : null), f: (r) => (r.a && r.b ? delta(fa(r.a), fa(r.b), opts) : "–") }];
  const cols = [{ h: "Scenario", l: 1, v: (r) => r.sc }, { h: "Task", l: 1, v: (r) => r.t, f: (r) => taskTag(r.t) },
    ...pair("Miss %", (x) => x?.miss_rate, pp, { fmt: (x) => (x * 100).toFixed(1), unit: " pp", tol: 0.0005 }),
    ...pair("P95 R/D", p95, (x) => fix(x, 2), { fmt: (x) => x.toFixed(2), unit: "×", tol: 0.05 }),
    ...pair("Max R/D", (x) => x?.max_r_over_d, (x) => fix(x, 2), { fmt: (x) => x.toFixed(2), unit: "×", tol: 0.05 }),
    ...pair("Jitter", (x) => x?.jitter_range, (x) => fix(x, 0), { fmt: (x) => x.toFixed(0), unit: " t", tol: 3 })];
  sortable($("#tkTbl"), cols, rows, "tk");
}

function renderInsights() {
  const L = { critical: "✕ critical", warning: "▲ warning", info: "● note", good: "✓ ok" };
  $("#ins").innerHTML = [["a", S.ra], ["b", S.rb]].map(([k, r]) => `<div><h3><i class="ab ${k}">${k.toUpperCase()}</i>${esc(r.meta.title || "")}</h3><div class="insights">${r.report.insights.slice(0, 6).map((i) => `<div class="ins ${i.level}"><span class="lv">${L[i.level]}</span><b>${esc(i.title)}</b><p>${esc(i.text)}</p></div>`).join("")}</div></div>`).join("");
}

function renderCharts(m = matchScenarios()) {
  if (typeof Plotly === "undefined" || window.PLOTLY_FAILED) { $$(".fig-plot").forEach((el) => (el.innerHTML = `<p class="dim" style="padding:30px;text-align:center">Interactive charts could not be loaded.</p>`)); return; }
  const outline = (name) => ({ color: "rgba(0,0,0,0)", line: { color: cssVar("--text"), width: 2 } }), filled = () => ({ color: cssVar("--accent-2") });
  const labels = m.pairs.map(m.label);
  // 1 · miss rate by scenario
  const val = (p, side) => (p[side] ? p[side].miss_rate * 100 : null);
  Plotly.react("chMiss", [
    { type: "bar", name: "A", x: labels, y: m.pairs.map((p) => val(p, 0)), marker: outline(), hovertemplate: "<b>%{x}</b><br>A: %{y:.1f}% missed<extra></extra>" },
    { type: "bar", name: "B", x: labels, y: m.pairs.map((p) => val(p, 1)), marker: filled(), hovertemplate: "<b>%{x}</b><br>B: %{y:.1f}% missed<extra></extra>" }],
    Charts.layout({ barmode: "group", bargap: 0.35, height: 340, xaxis: Charts.ax("", { type: "category" }), yaxis: Charts.ax("jobs missing their deadline (%)", { rangemode: "tozero" }) }), Charts.CFG);
  // 2 · delta per scenario x task
  const dl = [];
  m.pairs.forEach((p) => ["T1", "T2", "T3"].forEach((t) => { const a = p[0] && taskRow(S.ra, p[0].name, t), b = p[1] && taskRow(S.rb, p[1].name, t); if (a && b) dl.push({ k: `${m.label(p)} · ${t}`, d: (b.miss_rate - a.miss_rate) * 100, a, b }); }));
  dl.sort((x, y) => x.d - y.d);
  if (!dl.length) { Plotly.purge("chDelta"); $("#chDelta").innerHTML = `<p class="dim" style="padding:40px 20px;text-align:center">No scenario exists in both runs, so there is nothing to subtract.</p>`; }
  else {
  const flat = dl.every((x) => Math.abs(x.d) < 0.05);
  Plotly.react("chDelta", [{ type: "bar", orientation: "h", y: dl.map((x) => x.k), x: dl.map((x) => x.d),
    marker: { color: dl.map((x) => (x.d < -0.05 ? cssVar("--good") : x.d > 0.05 ? cssVar("--bad") : cssVar("--dim"))) },
    text: dl.map((x) => (Math.abs(x.d) < 0.05 ? "" : `${x.d > 0 ? "+" : "−"}${Math.abs(x.d).toFixed(1)} pp`)), textposition: "outside", cliponaxis: false, textfont: { color: cssVar("--text") },
    customdata: dl.map((x) => [(x.a.miss_rate * 100).toFixed(1), (x.b.miss_rate * 100).toFixed(1)]), hovertemplate: "<b>%{y}</b><br>A %{customdata[0]}% → B %{customdata[1]}%<br>Δ %{x:+.1f} pp<extra></extra>" }],
    Charts.layout({ height: Math.max(320, 60 + dl.length * 26), margin: { l: 190, r: 60, t: 20, b: 50 }, showlegend: false, xaxis: Charts.ax("B − A miss rate (percentage points)", { zeroline: true }), yaxis: Charts.ax("", { type: "category", autorange: "reversed" }), annotations: flat ? [{ xref: "paper", yref: "paper", x: 0.5, y: 0.5, showarrow: false, text: "No change in any miss rate", font: { size: 14, color: cssVar("--muted") } }] : [] }), Charts.CFG);
  }
  // 3 · p95 R/D
  const keys = [], pa = [], pb = [];
  m.pairs.forEach((p) => ["T1", "T2", "T3"].forEach((t) => { const a = p[0] && taskRow(S.ra, p[0].name, t), b = p[1] && taskRow(S.rb, p[1].name, t); if (a || b) { keys.push(`${m.label(p)} · ${t}`); pa.push(a ? a.p95_r / a.period : null); pb.push(b ? b.p95_r / b.period : null); } }));
  Plotly.react("chP95", [
    { type: "bar", name: "A", x: keys, y: pa, marker: outline(), hovertemplate: "<b>%{x}</b><br>A: %{y:.2f} × D<extra></extra>" },
    { type: "bar", name: "B", x: keys, y: pb, marker: filled(), hovertemplate: "<b>%{x}</b><br>B: %{y:.2f} × D<extra></extra>" }],
    Charts.layout({ barmode: "group", bargap: 0.3, height: Math.max(340, 340), ...Charts.hline(1, "deadline"), xaxis: Charts.ax("", { type: "category", tickangle: -35 }), yaxis: Charts.ax("P95 response time / deadline", { rangemode: "tozero" }), margin: { l: 58, r: 22, t: 34, b: 120 } }), Charts.CFG);
}

boot();
