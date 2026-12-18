/* Analysis page: KPIs, findings, tables and matplotlib figures for one run. */
renderTopbar("analysis");
$("#exportBtn").innerHTML = `${ICONS.down} Export ▾`;
api("/api/runs").then((rs) => {
  const others = rs.filter((r) => r.id !== runId && (r.status === "done" || r.status === "cancelled"));
  if (!others.length) return;
  $("#cmpSel").innerHTML = `<option value="">⇄ Compare with…</option>` + others.map((r) => `<option value="${r.id}">${esc(r.title || r.id)} · ${when(r.created)}</option>`).join("");
  $("#cmpSel").classList.remove("hidden");
  $("#cmpSel").onchange = (e) => e.target.value && (location.href = `/compare?a=${runId}&b=${e.target.value}`);
}).catch(() => {});

const params = new URLSearchParams(location.search);
const runId = params.get("run") || sessionStorage.lastRun || "";
const A = { data: null, theme: "dark", jobOffset: 0, sort: {}, sel: null };
const FIG_WIDE = new Set(["timeline", "response_time", "heatmap"]);
const NEEDS_LABEL = { scenario: "scenario", rep: "repeat", compare: "compare", window: "window" };

async function boot() {
  if (!runId) return showEmpty();
  try { A.data = await api(`/api/runs/${runId}`); }
  catch (e) { return showEmpty(e.status === 404 ? "That run no longer exists." : e.message); }
  sessionStorage.lastRun = runId;
  $("#loading").classList.add("hidden"); $("#content").classList.remove("hidden");
  renderHero(); renderKpis(); renderInsights(); renderScenarios(); setupFigures(); setupTaskTable(); setupJobs();
}
async function showEmpty(msg) {
  $("#loading").classList.add("hidden");
  const runs = await api("/api/runs").catch(() => []);
  $("#empty").classList.remove("hidden");
  $("#empty").innerHTML = `<h2>${msg || "No run selected"}</h2><p>Run a simulation or import result CSVs first, then analyze them here.</p>
    <a class="btn primary" href="/">Go to the Run page</a>
    ${runs.length ? `<div class="card" style="width:min(520px,92vw);text-align:left;padding:8px;margin-top:14px">${runs.slice(0, 8).map((r) => `<a class="menu-item" href="/analysis?run=${r.id}"><div class="t"><b>${esc(r.title || r.id)}</b><span>${when(r.created)} · ${r.scenarios} scenario(s)</span></div></a>`).join("")}</div>` : ""}`;
}

/* ---------- hero / KPIs / findings ---------- */
function renderHero() {
  const { meta, report } = A.data, h = meta.host || {};
  $("#title").textContent = meta.title || runId;
  const chips = [
    { t: { manual: "simulated · manual input", csv: "simulated · CSV scenarios", import: "imported results" }[meta.source] || meta.source, c: "info" },
    { t: when(meta.created) }, { t: `${report.kpis.scenarios} scenario(s) · ${report.kpis.runs} run(s)` },
  ];
  if (meta.duration_s) chips.push({ t: `took ${dur(meta.duration_s)}` });
  if (h.compiler) chips.push({ t: `${h.compiler} · ${h.platform}` });
  if (h.tick_us) chips.push({ t: `tick ${Number(h.tick_us).toFixed(0)} µs` });
  $("#meta").innerHTML = chips.map((c) => `<span class="pill ${c.c || ""}">${esc(c.t)}</span>`).join("");
  const base = `/api/runs/${runId}/export/`;
  $("#exportPop").innerHTML = [["bundle.zip", "Everything (.zip)", "CSVs, report, all charts (light), raw files"], ["metrics.csv", "Metrics table (.csv)", "per scenario and task"], ["jobs.csv", "Job records (.csv)", "re-importable on the Run page"], ["report.md", "Report (.md)", "findings + tables"], ["report.json", "Report (.json)", "machine-readable"]]
    .map(([k, t, s]) => `<a class="menu-item" href="${base}${k}" download><div class="t"><b>${t}</b><span>${s}</span></div></a>`).join("");
  $("#exportBtn").onclick = (e) => { e.stopPropagation(); $("#exportPop").classList.toggle("hidden"); };
  document.addEventListener("click", () => $("#exportPop").classList.add("hidden"));
  $("#delBtn").onclick = async () => { if (confirm("Delete this run and its files?")) { await api(`/api/runs/${runId}`, { method: "DELETE" }); delete sessionStorage.lastRun; location.href = "/"; } };
  document.title = `RT·Lab · ${meta.title || runId}`;
}
function renderKpis() {
  const k = A.data.report.kpis;
  const rate = k.miss_rate || 0;
  const cards = [
    ["Deadline misses", `${k.misses}`, `${pct(rate, 2)} of ${k.jobs.toLocaleString()} jobs`, k.misses ? (rate >= 0.1 ? "bad" : "warn") : "good"],
    ["Clean scenarios", `${k.scenarios_clean}/${k.scenarios}`, k.scenarios_clean === k.scenarios ? "every deadline met" : "no misses at all", k.scenarios_clean === k.scenarios ? "good" : "info"],
    ["Worst scenario", esc(k.worst_scenario || "–"), `${pct(k.worst_miss_rate)} of its jobs missed`, k.worst_miss_rate ? "bad" : "good", "sm"],
    ["Max response / deadline", fix(k.max_r_over_d, 2) + "×", k.max_r_over_d > 1 ? "above 1 means a missed deadline" : "all within deadline", k.max_r_over_d > 1 ? "bad" : "good"],
    ["Mean CPU busy", k.mean_busy == null ? "–" : pct(k.mean_busy, 1), "measured from the trace", "info"],
    ["Jobs analysed", k.jobs.toLocaleString(), `${k.runs} simulation run(s)`, ""],
  ];
  $("#kpis").innerHTML = cards.map(([a, b, c, cls, sz]) => `<div class="kpi rise ${cls}"><span class="k">${a}</span><span class="v ${sz || ""}" title="${b}">${b}</span><span class="s">${c}</span></div>`).join("");
  $$("#kpis .v").forEach((el) => {
    const m = /^([\d,.]+)(%|×)?$/.exec(el.textContent.trim());
    if (m) { const to = parseFloat(m[1].replace(/,/g, "")), dec = (m[1].split(".")[1] || "").length; countUp(el, to, { dec, suffix: m[2] || "" }); }
  });
}
function renderInsights() {
  const L = { critical: "✕ critical", warning: "▲ warning", info: "● note", good: "✓ ok" };
  const items = A.data.report.insights;
  $("#insights").innerHTML = items.length ? items.map((i) => `<div class="ins ${i.level}"><span class="lv">${L[i.level]}</span><b>${esc(i.title)}</b><p>${esc(i.text)}</p></div>`).join("") : `<p class="dim">Nothing notable.</p>`;
}

/* ---------- sortable tables ---------- */
function sortable(tbl, cols, rows, key, onRow) {
  const st = (A.sort[key] ||= { col: null, dir: 1 });
  if (st.col != null) rows = [...rows].sort((a, b) => { const x = cols[st.col].v(a), y = cols[st.col].v(b); return (x == null) - (y == null) || (x > y ? 1 : x < y ? -1 : 0) * st.dir; });
  tbl.innerHTML = `<thead><tr>${cols.map((c, i) => `<th class="sortable ${c.l ? "l" : ""}" data-i="${i}" ${c.tip ? `title="${esc(c.tip)}"` : ""}>${c.h}<span class="arr">${st.col === i ? (st.dir > 0 ? "▲" : "▼") : ""}</span></th>`).join("")}</tr></thead>
    <tbody>${rows.map((r, ri) => `<tr data-r="${ri}" class="${onRow?.cls?.(r) || ""}">${cols.map((c) => `<td class="${c.l ? "l txt" : ""}">${c.f ? c.f(r) : c.v(r)}</td>`).join("")}</tr>`).join("")}</tbody>`;
  tbl.querySelectorAll("th").forEach((th) => (th.onclick = () => { const i = +th.dataset.i; st.dir = st.col === i ? -st.dir : 1; st.col = i; sortable(tbl, cols, rows, key, onRow); }));
  if (onRow?.click) tbl.querySelectorAll("tbody tr").forEach((tr) => (tr.onclick = () => onRow.click(rows[+tr.dataset.r])));
}
const verdict = (s) => s == null ? `<span class="pill">n/a</span>` : s ? `<span class="pill good">✓ schedulable</span>` : `<span class="pill bad">✕ not schedulable</span>`;

function renderScenarios() {
  const sc = A.data.report.scenarios;
  const cols = [
    { h: "Scenario", l: 1, v: (s) => s.name, f: (s) => `<b>${esc(s.name)}</b>` },
    { h: "Period T1/T2/T3", v: (s) => s.p.join(" / ") }, { h: "Exec C", v: (s) => s.c.join(" / ") }, { h: "Priority", v: (s) => s.prio.join(" / ") },
    { h: "ΣU theory", v: (s) => s.utilization, f: (s) => pct(s.utilization) }, { h: "CPU busy", tip: "measured from the trace", v: (s) => s.measured_busy, f: (s) => pct(s.measured_busy) },
    { h: "Jobs", v: (s) => s.jobs }, { h: "Misses", v: (s) => s.misses, f: (s) => (s.misses ? `<span class="miss">${s.misses}</span>` : `<span class="ok">0</span>`) },
    { h: "Miss %", v: (s) => s.miss_rate, f: (s) => (s.misses ? `<span class="miss">${pct(s.miss_rate)}</span>` : "0.0%") },
    { h: "Ideal RTA", l: 1, v: (s) => String(s.rta_schedulable), f: (s) => verdict(s.rta_schedulable) },
    { h: "Measured", l: 1, v: (s) => s.misses, f: (s) => (s.misses ? `<span class="pill bad">✕ ${s.misses} missed</span>` : `<span class="pill good">✓ all met</span>`) },
  ];
  sortable($("#scenTbl"), cols, sc, "scen", { click: (s) => selectScenario(s.name), cls: (s) => (s.name === A.sel ? "sel" : "") });
}
function selectScenario(name) { A.sel = name; $("#fcScenario").value = name; renderScenarios(); onScenarioChange(); $("#explore").scrollIntoView({ behavior: "smooth" }); }

/* ---------- figures: interactive (Plotly) or static (matplotlib PNG) ---------- */
const HAS_PLOTLY = typeof Plotly !== "undefined" && !window.PLOTLY_FAILED;
A.view = HAS_PLOTLY ? "interactive" : "static"; A.theme = getTheme(); A.chartData = null; A.token = 0;

function setupFigures() {
  const scen = A.data.meta.scenarios.map((s) => s.name);
  A.sel = scen[0];
  $("#fcScenario").innerHTML = scen.map((n) => `<option>${esc(n)}</option>`).join("");
  $("#fcCompare").innerHTML = `<option value="">– none –</option>` + scen.map((n) => `<option>${esc(n)}</option>`).join("");
  if (scen.length > 1) $("#fcCompare").value = scen[1];
  $("#fcScenario").onchange = (e) => { A.sel = e.target.value; renderScenarios(); onScenarioChange(); };
  $("#fcRep").onchange = () => { resetWindow(); refreshFigs(); loadPlayback(); };
  $("#fcCompare").onchange = () => { refreshFigs(); loadPlayback(); };
  $("#fcT0").oninput = $("#fcT1").oninput = debounce(refreshFigs, 500);
  $("#fcView").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.v === "interactive" && !HAS_PLOTLY) return toast("Interactive charts could not be loaded.", "warn"); A.view = b.dataset.v; refreshFigs(); };
  $("#fcTheme").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; A.theme = b.dataset.t; refreshFigs(); };
  addEventListener("themechange", (e) => { A.theme = e.detail; refreshFigs(); });
  const order = ["timeline", "misses", "response_dist", "response_time", "cdf", "theory", "utilization", "heatmap", "host"];
  const cat = Object.fromEntries(A.data.figures.map((f) => [f.name, f]));
  $("#figGrid").innerHTML = order.filter((n) => cat[n]).map((n) => {
    const f = cat[n];
    const tag = f.needs.length ? `<span class="pill" style="font-size:10.5px">${f.needs.map((x) => NEEDS_LABEL[x]).join(" · ")}</span>` : "";
    return `
    <article class="fig rise ${FIG_WIDE.has(n) ? "wide" : ""}" data-name="${n}">
      <div class="fig-head"><b>${esc(f.title)}</b>${tag}<span class="about" title="${esc(f.about)}">${esc(f.about)}</span>
        <button class="btn sm ghost" data-act="open">Enlarge</button><a class="btn sm ghost" data-act="dl" href="#" download title="Publication-quality matplotlib PNG">${ICONS.down} PNG</a></div>
      <div class="fig-plot hidden"></div><div class="fig-img loading hidden"><img alt="${esc(f.title)}"></div></article>`;
  }).join("");
  $$(".fig").forEach((el) => {
    const open = () => A.view === "static" && openLightbox(el.dataset.name);
    el.querySelector("[data-act=open]").onclick = open; el.querySelector(".fig-img").onclick = open;
  });
  Charts.setRun(runId); Playback.init();
  onScenarioChange();
}
function onScenarioChange() {
  const s = A.data.meta.scenarios.find((x) => x.name === A.sel);
  $("#fcRep").innerHTML = s.runs.map((r) => `<option value="${r.rep}">repeat ${r.rep}</option>`).join("");
  $$("#fcCompare option").forEach((o) => (o.disabled = o.value === A.sel));
  if ($("#fcCompare").value === A.sel) $("#fcCompare").value = "";
  resetWindow(); refreshFigs(); loadPlayback();
}
function resetWindow() {
  const s = A.data.meta.scenarios.find((x) => x.name === A.sel);
  $("#fcT0").value = 0; $("#fcT1").value = Math.min(Math.max(2 * s.p[2], 400), s.horizon);
}
const loadPlayback = () => Playback.load(runId, A.sel, +$("#fcRep").value, $("#fcCompare").value || null, +$("#fcRep").value)
  .catch((e) => toast("Playback: " + e.message, "error"));
function figUrl(name, extra = {}) {
  const q = new URLSearchParams({ theme: A.theme, scenario: A.sel, rep: $("#fcRep").value, compare: $("#fcCompare").value, t0: $("#fcT0").value, t1: $("#fcT1").value, ...extra });
  return `/api/runs/${runId}/figure/${name}.png?${q}`;
}
function plotCtx() {
  const sc = A.data.meta.scenarios.map((s) => s.name), cmp = $("#fcCompare").value;
  return { s: sc.indexOf(A.sel), rep: +$("#fcRep").value, cmp: cmp ? sc.indexOf(cmp) : -1, t0: +$("#fcT0").value, t1: +$("#fcT1").value };
}
async function refreshFigs() {
  const token = ++A.token, interactive = A.view === "interactive" && HAS_PLOTLY;
  $$("#fcView button").forEach((b) => b.classList.toggle("on", b.dataset.v === (interactive ? "interactive" : "static")));
  $$("#fcTheme button").forEach((b) => b.classList.toggle("on", b.dataset.t === A.theme));
  $("#pngThemeField").classList.toggle("off", interactive);
  $("#figSub").textContent = interactive ? "hover for exact values · drag to zoom · double-click to reset · click legend entries to hide series" : "matplotlib images rendered by the backend (publication quality)";
  const cat = Object.fromEntries(A.data.figures.map((f) => [f.name, f]));
  if (interactive && !A.chartData) {
    A.chartData = await api(`/api/runs/${runId}/data`).catch((e) => { toast("Chart data: " + e.message, "error"); return null; });
    if (A.chartData) Charts.init(runId, A.chartData, A.data.report); else { A.view = "static"; return refreshFigs(); }
  }
  if (token !== A.token) return;
  $$(".fig").forEach((el) => {
    const name = el.dataset.name, f = cat[name], plot = el.querySelector(".fig-plot"), box = el.querySelector(".fig-img");
    el.querySelector("[data-act=dl]").href = figUrl(name, { download: 1, theme: A.theme });
    el.querySelector("[data-act=open]").classList.toggle("hidden", interactive);
    plot.classList.toggle("hidden", !interactive); box.classList.toggle("hidden", interactive);
    if (!f.available) {
      (interactive ? plot : box).innerHTML = `<div style="padding:40px;text-align:center;color:var(--muted)">Not available for this run: the summary file with measured busy time was not provided.</div>`;
      return;
    }
    if (interactive) {
      plot.classList.add("loading");
      Charts.render(name, plot, plotCtx()).then(() => plot.classList.remove("loading"))
        .catch((e) => { plot.classList.remove("loading"); plot.innerHTML = `<div style="padding:30px;color:var(--bad-text);text-align:center">Could not draw this chart.<br><small>${esc(e.message || e)}</small></div>`; });
      return;
    }
    box.classList.toggle("light", A.theme === "light");
    const url = figUrl(name);
    let im = box.querySelector("img"); if (!im) { box.innerHTML = "<img>"; im = box.querySelector("img"); im.alt = f.title; }
    if (im.dataset.src === url) { box.classList.remove("loading"); return; }
    im.dataset.src = url; box.classList.add("loading");
    const probe = new Image();
    probe.onload = () => { im.src = url; box.classList.remove("loading"); };
    probe.onerror = async () => { box.classList.remove("loading"); const r = await fetch(url).catch(() => null); const j = r && (await r.json().catch(() => null)); box.innerHTML = `<div class="err">Could not draw this chart.<br><small>${esc(j?.error || "")}</small></div>`; };
    probe.src = url;
  });
}
function openLightbox(name) {
  const f = A.data.figures.find((x) => x.name === name);
  $("#lbTitle").textContent = f.title + " · " + A.sel; $("#lbImg").src = figUrl(name); $("#lbDl").href = figUrl(name, { download: 1 });
  $("#lightbox").classList.remove("hidden"); document.body.style.overflow = "hidden";
}
const closeLb = () => { $("#lightbox").classList.add("hidden"); document.body.style.overflow = ""; };
$("#lbClose").onclick = closeLb; $("#lightbox").onclick = (e) => { if (e.target.id === "lightbox" || e.target.classList.contains("lb-img")) closeLb(); };
addEventListener("keydown", (e) => e.key === "Escape" && closeLb());

/* ---------- per-task table ---------- */
function setupTaskTable() {
  const names = A.data.meta.scenarios.map((s) => s.name);
  $("#ptScenario").innerHTML = `<option value="">All scenarios</option>` + names.map((n) => `<option>${esc(n)}</option>`).join("");
  $("#ptScenario").onchange = renderTaskTable;
  $("#ptTask").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; $$("#ptTask button").forEach((x) => x.classList.toggle("on", x === b)); renderTaskTable(); };
  renderTaskTable();
}
function renderTaskTable() {
  const sc = $("#ptScenario").value, tk = $("#ptTask .on").dataset.t;
  const rows = A.data.report.tasks.filter((t) => (!sc || t.scenario === sc) && (!tk || t.task === tk));
  const cols = [
    { h: "Scenario", l: 1, v: (t) => t.scenario }, { h: "Task", l: 1, v: (t) => t.task, f: (t) => taskTag(t.task) },
    { h: "Prio", v: (t) => t.prio }, { h: "T", tip: "period = relative deadline (ticks)", v: (t) => t.period }, { h: "C", tip: "execution budget (ticks)", v: (t) => t.exec },
    { h: "Jobs", v: (t) => t.releases }, { h: "Miss", v: (t) => t.misses, f: (t) => (t.misses ? `<span class="miss">${t.misses}</span>` : `<span class="ok">0</span>`) },
    { h: "Miss %", v: (t) => t.miss_rate, f: (t) => (t.misses ? `<span class="miss">${pct(t.miss_rate)}</span>` : "0.0%") },
    { h: "Mean R", v: (t) => t.mean_r, f: (t) => fix(t.mean_r, 1) }, { h: "Median R", v: (t) => t.median_r, f: (t) => fix(t.median_r, 1) },
    { h: "P95 R", v: (t) => t.p95_r, f: (t) => fix(t.p95_r, 0) }, { h: "Max R", v: (t) => t.max_r, f: (t) => fix(t.max_r, 0) },
    { h: "Jitter", tip: "max R − min R", v: (t) => t.jitter_range, f: (t) => fix(t.jitter_range, 0) }, { h: "σ R", v: (t) => t.std_r, f: (t) => fix(t.std_r, 2) },
    { h: "Min slack", v: (t) => t.min_slack, f: (t) => (t.min_slack < 0 ? `<span class="miss">${fix(t.min_slack, 0)}</span>` : fix(t.min_slack, 0)) },
    { h: "R* (RTA)", tip: "ideal worst-case response", v: (t) => t.rta_R, f: (t) => (!t.rta_applicable ? "n/a" : t.rta_R == null ? "∞" : `<span class="${t.rta_ok ? "ok" : "miss"}">${t.rta_R}</span>`) },
    { h: "CPU/ideal", tip: "measured CPU time ÷ (C × tick)", v: (t) => t.cpu_ratio_mean, f: (t) => fix(t.cpu_ratio_mean, 3) },
  ];
  sortable($("#taskTbl"), cols, rows, "task:" + sc + tk);
}

/* ---------- job table ---------- */
function setupJobs() {
  const names = A.data.meta.scenarios.map((s) => s.name);
  $("#jbScenario").innerHTML = `<option value="">All scenarios</option>` + names.map((n) => `<option>${esc(n)}</option>`).join("");
  ["jbScenario", "jbTask", "jbMissed"].forEach((id) => ($("#" + id).onchange = () => { A.jobOffset = 0; loadJobs(); }));
  $("#jbPrev").onclick = () => { A.jobOffset = Math.max(0, A.jobOffset - 100); loadJobs(); };
  $("#jbNext").onclick = () => { A.jobOffset += 100; loadJobs(); };
  loadJobs();
}
async function loadJobs() {
  const q = new URLSearchParams({ limit: 100, offset: A.jobOffset, scenario: $("#jbScenario").value, task: $("#jbTask").value, missed: $("#jbMissed").checked ? 1 : 0 });
  const d = await api(`/api/runs/${runId}/jobs?${q}`);
  const H = ["Scenario", "Rep", "Task", "Job", "Prio", "Release", "Start", "Done", "Deadline", "R", "Slack", "R/D", "Result"];
  $("#jobTbl").innerHTML = `<thead><tr>${H.map((h, i) => `<th class="${i === 0 ? "l" : ""}">${h}</th>`).join("")}</tr></thead><tbody>${d.rows.map((r) => `<tr class="${r[12] ? "row-miss" : ""}"><td class="l txt">${esc(r[0])}</td><td>${r[1]}</td><td>${taskTag(r[2])}</td>${r.slice(3, 12).map((x) => `<td>${x}</td>`).join("")}<td>${r[12] ? `<span class="miss">✕ missed</span>` : `<span class="ok">✓ met</span>`}</td></tr>`).join("") || `<tr><td colspan="13" class="txt" style="text-align:center;padding:24px;color:var(--dim)">No jobs match.</td></tr>`}</tbody>`;
  $("#jbInfo").textContent = d.total ? `${d.offset + 1}–${Math.min(d.offset + 100, d.total)} of ${d.total.toLocaleString()}` : "0 jobs";
  $("#jbPrev").disabled = d.offset === 0; $("#jbNext").disabled = d.offset + 100 >= d.total;
}

boot();
