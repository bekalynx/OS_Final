/* Run page: input -> validate -> run (SSE) -> live console -> hand over to analysis. */
renderTopbar("run");
$("#runBtn").innerHTML = `${ICONS.play} Run simulation <span class="kbd on-accent">Ctrl ↵</span>`;
$("#cancelBtn").innerHTML = `${ICONS.stop} Stop`;
$("#csvIco").innerHTML = ICONS.upload; $("#impIco").innerHTML = ICONS.upload;

const state = { tab: "manual", plan: null, valid: false, job: null, es: null, runId: null, running: false,
  done: 0, total: 0, started: 0, timer: null, csvName: "", impFiles: [], queue: [] };

/* ================= console ================= */
const Log = (() => {
  const body = $("#logBody"), lines = [];
  let filter = "all";
  const MAX = 4000;
  const fmtTs = (ts) => { const d = new Date(ts * 1000); return d.toTimeString().slice(0, 8) + "." + String(d.getMilliseconds()).padStart(3, "0"); };
  function node(e) {
    const el = document.createElement("div");
    el.className = `ln ${e.level}`;
    let tx = esc(e.text);
    if (e.source === "sim" && e.level === "out") tx = tx.replace(/^(T[123])\b/, (m) => `<b style="color:var(--${m.toLowerCase()})">${m}</b>`);
    el.innerHTML = `<span class="ts">${fmtTs(e.ts)}</span><span class="src ${e.source}">${e.source}</span><span class="tx">${tx || " "}</span>`;
    return el;
  }
  const visible = (e) => filter === "all" || e.source === filter;
  function updateCount() { $("#consoleCount").textContent = `${lines.length} line${lines.length === 1 ? "" : "s"}`; }
  function scroll() { if ($("#autoScroll").checked) body.scrollTop = body.scrollHeight; }
  return {
    add(e) {
      lines.push(e);
      if (lines.length > MAX) { lines.shift(); body.firstChild?.remove(); }
      if (visible(e)) { body.querySelector(".log-empty")?.remove(); body.append(node(e)); scroll(); }
      updateCount();
    },
    sys(text, level = "info", source = "system") { this.add({ ts: Date.now() / 1000, source, level, text }); },
    render() { body.innerHTML = ""; const vis = lines.filter(visible); if (!vis.length) body.innerHTML = `<div class="log-empty">No output yet. Press <b>Run simulation</b> and the compiler and simulator output will stream here in real time.</div>`; vis.forEach((e) => body.append(node(e))); scroll(); },
    clear() { lines.length = 0; this.render(); updateCount(); },
    setFilter(f) { filter = f; this.render(); },
    text: () => lines.map((e) => `${fmtTs(e.ts)} [${e.source}] ${e.text}`).join("\n"),
    count: () => lines.length,
  };
})();
Log.render();
$("#logFilter").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; $$("#logFilter button").forEach((x) => x.classList.toggle("on", x === b)); Log.setFilter(b.dataset.f); };
$("#logClear").onclick = () => Log.clear();
$("#logCopy").onclick = async () => { await navigator.clipboard.writeText(Log.text()); toast("Log copied to clipboard", "ok", 1800); };
$("#logSave").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([Log.text()], { type: "text/plain" })); a.download = `rtlab-log-${Date.now()}.txt`; a.click(); };
$("#logToggle").onclick = () => { const c = $("#console").classList.toggle("collapsed"); $("#logToggle").textContent = c ? "▴" : "▾"; };
(() => { const c = $("#console"); $("#consoleResize").onpointerdown = (e) => { e.preventDefault(); const y0 = e.clientY, h0 = c.offsetHeight;
  const mv = (m) => { c.style.height = Math.max(120, Math.min(innerHeight * .8, h0 + (y0 - m.clientY))) + "px"; c.classList.remove("collapsed"); };
  const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); };
  addEventListener("pointermove", mv); addEventListener("pointerup", up); }; })();

/* ================= helpers ================= */
const emit = (name, detail) => window.dispatchEvent(new CustomEvent("rt:" + name, { detail }));
const val = (id) => $("#" + id).value;
const num = (id) => Number(val(id));
function rtaJS(p, c, pr) {
  return p.map((_, i) => {
    if (pr.some((q, j) => j !== i && q === pr[i])) return { applicable: false };
    const hp = p.map((_, j) => j).filter((j) => pr[j] > pr[i]);
    let r = c[i];
    for (let k = 0; k < 1000; k++) { const nx = c[i] + hp.reduce((s, j) => s + Math.ceil(r / p[j]) * c[j], 0); if (nx === r || nx > 20 * p[i]) { r = nx; break; } r = nx; }
    return { applicable: true, R: r > 20 * p[i] ? null : r, ok: r <= p[i] };
  });
}
const PRESET_C = { low: [6, 12, 22], medium: [12, 24, 40], high: [16, 30, 60] };

function readManual() {
  const sc = { name: val("m-name").trim() || "scenario", horizon: num("m-horizon"), repeats: num("m-repeats") };
  [1, 2, 3].forEach((i) => { sc["p" + i] = num("m-p" + i); sc["c" + i] = num("m-c" + i); sc["prio" + i] = num("m-prio" + i); });
  return sc;
}
const variants = () => ["as_entered", ...$$("#variantsBox input:checked").map((i) => i.value)];

/* ================= manual panel: live theory ================= */
function updateTheory() {
  const p = [1, 2, 3].map((i) => num("m-p" + i)), c = [1, 2, 3].map((i) => num("m-c" + i)), pr = [1, 2, 3].map((i) => num("m-prio" + i));
  const u = c.map((x, i) => (p[i] > 0 ? x / p[i] : 0)), tot = u.reduce((a, b) => a + b, 0);
  u.forEach((x, i) => { $("#u" + (i + 1)).textContent = (x * 100).toFixed(1) + "%"; $(`tr[data-i="${i + 1}"] .ubar b`).style.width = Math.min(100, x * 100) + "%"; $("#mu" + (i + 1)).style.width = (x / 1.2) * 100 + "%"; });
  $("#uTotal").textContent = `Σ U = ${(tot * 100).toFixed(1)}%`;
  const v = $("#uVerdict");
  if (tot > 1) { v.className = "pill bad"; v.textContent = "overload (>100%)"; }
  else if (tot > 0.7798) { v.className = "pill warn"; v.textContent = "above RMS bound: check RTA"; }
  else { v.className = "pill good"; v.textContent = "below RMS bound"; }
  const r = rtaJS(p, c, pr);
  $("#rtaChips").innerHTML = r.map((x, i) => !x.applicable ? `<span class="rta-chip">${TASKS[i]} tied priority · RTA n/a</span>`
    : `<span class="rta-chip ${x.ok ? "ok" : "bad"}">${TASKS[i]} R* = ${x.R ?? "∞"} ${x.ok ? "≤" : ">"} D = ${p[i]} ${x.ok ? "✓" : "✕"}</span>`).join("");
  // which priority preset (if any) matches?
  const rank = (a) => { const o = [...a.keys()].sort((x, y) => a[x] - a[y] || x - y); const pri = Array(3); o.forEach((k, n) => (pri[k] = n)); return pri; };
  const rmsP = rank(p).map((n) => [4, 3, 2][n]), invP = rank(p).map((n) => [2, 3, 4][n]);
  let cur = "custom";
  if (pr.join() === rmsP.join()) cur = "rms"; else if (pr.join() === invP.join()) cur = "inverted"; else if (pr.every((x) => x === 3)) cur = "equal";
  $$("#prioPresets button").forEach((b) => b.classList.toggle("on", b.dataset.prio === cur));
  const cm = Object.entries(PRESET_C).find(([, a]) => a.join() === c.join());
  $$("#loadPresets button").forEach((b) => b.classList.toggle("on", !!cm && b.dataset.load === cm[0]));
}
function setPriorities(kind) {
  const p = [1, 2, 3].map((i) => num("m-p" + i));
  const order = [...p.keys()].sort((a, b) => p[a] - p[b] || a - b);
  const lv = kind === "rms" ? [4, 3, 2] : [2, 3, 4], out = [3, 3, 3];
  if (kind !== "equal") order.forEach((k, n) => (out[k] = lv[n]));
  out.forEach((v, i) => ($("#m-prio" + (i + 1)).value = v));
}
$("#loadPresets").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; PRESET_C[b.dataset.load].forEach((v, i) => ($("#m-c" + (i + 1)).value = v)); changed(); };
$("#prioPresets").onclick = (e) => { const b = e.target.closest("button"); if (!b || b.dataset.prio === "custom") return; setPriorities(b.dataset.prio); changed(); };
$("#horizonChips").onclick = (e) => { const b = e.target.closest("button"); if (b) { $("#m-horizon").value = b.dataset.v; changed(); } };

/* ================= validation / plan ================= */
const validateNow = async () => {
  if (state.tab === "import") return;
  const body = state.tab === "csv" ? { mode: "csv", text: val("csvText"), variants: variants() } : { mode: "manual", scenario: readManual(), variants: variants() };
  if (state.tab === "csv" && !val("csvText").trim()) { state.plan = null; state.valid = false; renderPlan(); renderCsvPreview(null); return; }
  try { const r = await post("/api/validate", body); state.plan = r; state.valid = !r.errors.length && r.scenarios.length > 0; }
  catch (e) { state.plan = { scenarios: [], errors: [{ row: 0, message: e.message }], total_runs: 0, eta_s: 0 }; state.valid = false; }
  renderPlan(); if (state.tab === "csv") renderCsvPreview(state.plan); else markInvalid(state.plan.errors);
};
const changed = () => { if (state.tab === "manual") updateTheory(); setPlanPending(); validate(); emit("input"); };
const validate = debounce(validateNow, 220);
function setPlanPending() { $("#runBtn").disabled = true; }
function markInvalid(errs) {
  $$("#pane-manual input").forEach((i) => i.classList.remove("invalid"));
  errs.forEach((e) => { const m = /^(\w+) =|^(\w+) is empty/.exec(e.message); const f = m && (m[1] || m[2]); if (f && $("#m-" + f)) $("#m-" + f).classList.add("invalid"); });
}
function renderPlan() {
  const p = state.plan || { scenarios: [], errors: [], total_runs: 0, eta_s: 0 };
  $("#planScen").textContent = p.scenarios.length; $("#planScen").nextElementSibling.textContent = p.scenarios.length === 1 ? "scenario" : "scenarios"; $("#planRuns").textContent = p.total_runs; $("#planRuns").nextElementSibling.textContent = p.total_runs === 1 ? "simulation run" : "simulation runs"; $("#planEta").textContent = p.scenarios.length ? "≈ " + dur(p.eta_s) : "–";
  const notes = [];
  p.errors.forEach((e) => notes.push(`<li class="bad">✕ ${e.row ? `row ${e.row}: ` : ""}${esc(e.message)}</li>`));
  const grouped = new Map();   // identical warning text -> scenario names
  p.scenarios.forEach((s) => s.warnings.forEach((w) => grouped.set(w, [...(grouped.get(w) || []), s.name])));
  grouped.forEach((names, w) => notes.push(`<li class="warn">⚠ <span><b>${esc(names.length > 2 ? names.slice(0, 2).join(", ") + ` +${names.length - 2} more` : names.join(", "))}</b>: ${esc(w)}</span></li>`));
  $("#planNotes").innerHTML = notes.slice(0, 8).join("");
  if (!state.running) $("#runBtn").disabled = !state.valid || !!(window.__status && !window.__status.toolchain.ready);
  if (!state.running && !state.job) { $("#progText").textContent = state.valid ? "Ready to run" : "Waiting for valid input"; }
}

/* ================= CSV panel ================= */
function renderCsvPreview(plan) {
  const box = $("#csvPreview");
  if (!plan) { box.innerHTML = ""; return; }
  const errs = plan.errors.length ? `<ul class="errs">${plan.errors.map((e) => `<li><b>${e.row ? "row " + e.row : "file"}</b>${esc(e.message)}</li>`).join("")}</ul>` : "";
  const rows = plan.scenarios.map((s) => `<tr><td class="txt l">${esc(s.name)}</td><td>${s.p.join(" / ")}</td><td>${s.c.join(" / ")}</td><td>${s.prio.join(" / ")}</td><td>${s.horizon}</td><td>${s.repeats}</td><td class="${s.utilization > 1 ? "miss" : ""}">${(s.utilization * 100).toFixed(1)}%</td></tr>`).join("");
  box.innerHTML = (rows ? `<div class="tbl-wrap" style="max-height:240px;margin-top:14px"><table class="tbl"><thead><tr><th class="l">Scenario</th><th>Period T1/T2/T3</th><th>Exec C</th><th>Priority</th><th>Horizon</th><th>Reps</th><th>ΣU</th></tr></thead><tbody>${rows}</tbody></table></div>` : "") + errs;
}
function loadCsvText(text, name) {
  state.csvName = name; $("#csvName").textContent = name; $("#csvText").value = text; $("#csvEditorWrap").classList.remove("hidden"); validateNow();
}
function wireDrop(zone, input, onFiles) {
  zone.onclick = () => input.click();
  zone.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } };
  ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
  zone.addEventListener("drop", (e) => onFiles([...e.dataTransfer.files]));
  input.onchange = () => { onFiles([...input.files]); input.value = ""; };
}
wireDrop($("#csvDrop"), $("#csvFile"), async ([f]) => { if (f) loadCsvText(await f.text(), f.name); });
$("#csvText").oninput = validate;
$("#csvClear").onclick = () => { $("#csvText").value = ""; $("#csvEditorWrap").classList.add("hidden"); $("#sampleSel").value = ""; validateNow(); };
api("/api/samples").then((list) => { $("#sampleSel").innerHTML += list.map((s) => `<option value="${s.key}">${esc(s.title)}: ${esc(s.desc)}</option>`).join(""); });
$("#sampleSel").onchange = async (e) => { if (!e.target.value) return; const t = await (await fetch(`/api/samples/${e.target.value}.csv`)).text(); loadCsvText(t, e.target.value + ".csv"); };

/* ================= import panel ================= */
function renderImp() {
  $("#impList").innerHTML = state.impFiles.map((f, i) => {
    const n = f.name.toLowerCase(), kind = n.includes("jobs") ? "jobs" : n.includes("trace") ? "trace" : n.includes("summary") ? "summary" : "csv";
    return `<li><span class="pill ${kind === "jobs" ? "good" : "info"}">${kind}</span><span class="nm">${esc(f.name)}</span><span class="dim num">${(f.size / 1024).toFixed(1)} KB</span><button data-i="${i}" title="Remove">${ICONS.x}</button></li>`;
  }).join("");
  $("#impGo").disabled = !state.impFiles.length;
}
wireDrop($("#impDrop"), $("#impFile"), (fs) => { state.impFiles.push(...fs.filter((f) => /\.csv$/i.test(f.name))); renderImp(); });
$("#impList").onclick = (e) => { const b = e.target.closest("button"); if (b) { state.impFiles.splice(+b.dataset.i, 1); renderImp(); } };
$("#impGo").onclick = async () => {
  const fd = new FormData(); state.impFiles.forEach((f) => fd.append("files", f)); fd.append("title", val("impTitle"));
  $("#impGo").disabled = true; Log.sys(`Importing ${state.impFiles.length} file(s)…`, "info", "analysis");
  try {
    const r = await api("/api/import", { method: "POST", body: fd });
    Log.sys(`Imported as run ${r.run_id}`, "ok", "analysis"); sessionStorage.lastRun = r.run_id; location.href = `/analysis?run=${r.run_id}`;
  } catch (e) { Log.sys("Import failed: " + e.message, "error", "analysis"); toast(e.message, "error", 7000); $("#impGo").disabled = false; }
};

/* ================= tabs ================= */
$("#tabs").onclick = (e) => {
  const b = e.target.closest("button"); if (!b) return;
  state.tab = b.dataset.tab; $$("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
  ["manual", "csv", "import"].forEach((t) => $("#pane-" + t).classList.toggle("hidden", t !== state.tab));
  $("#variantsBox").classList.toggle("hidden", state.tab === "import");
  $("#runSide").classList.toggle("dimmed", state.tab === "import"); emit("tab", state.tab);
  if (state.tab === "import") { $("#runBtn").disabled = true; $("#progText").textContent = "Import mode: use the button on the left"; } else { if (state.tab === "manual") updateTheory(); validateNow(); }
};
$$("#pane-manual input").forEach((i) => i.addEventListener("input", changed));
$$("#variantsBox input").forEach((i) => i.addEventListener("change", changed));

/* ================= run control ================= */
function setPhase(name) {
  const order = ["build", "calibrate", "simulate", "analyze"], idx = order.indexOf(name);
  $$("#phases li").forEach((li, i) => { li.classList.toggle("active", i === idx); li.classList.toggle("done", i < idx); });
}
function setBar(frac, cls = "") { const b = $("#bar"); b.style.width = Math.round(frac * 100) + "%"; b.className = "bar " + cls; emit("progress", { frac, cls }); }
function setRunning(on) {
  state.running = on; emit("running", on);
  $("#runBtn").classList.toggle("hidden", on); $("#cancelBtn").classList.toggle("hidden", !on);
  $("#runState").className = "pill " + (on ? "info" : ""); $("#runState").textContent = on ? "running" : "idle";
  $("#consoleDot").className = "dot" + (on ? " live" : "");
  $("#logBody").classList.toggle("cursor", on);
  if (on) { state.started = Date.now(); clearInterval(state.timer); state.timer = setInterval(() => ($("#elapsed").textContent = "elapsed " + dur((Date.now() - state.started) / 1000)), 500); }
  else { clearInterval(state.timer); renderPlan(); }
}
function renderQueue() {
  $("#queue").innerHTML = state.queue.map((q) => `
    <li class="q-item ${q.status}"><div class="q-top"><span class="q-ico">${q.status === "done" ? "✓" : ""}</span><b>${esc(q.name)}</b><span class="meta">${q.runs.length}/${q.reps} runs</span></div>
    ${q.runs.length ? `<div class="q-runs">${q.runs.map((r) => `<span class="q-run ${r.total ? "bad" : "clean"}">#${r.rep} ${r.total ? Object.entries(r.misses).filter(([, v]) => v[0]).map(([t, v]) => `${t} ${v[0]}/${v[1]}`).join(" ") : "0 misses ✓"}</span>`).join("")}</div>` : ""}</li>`).join("");
}
function attach(jobId, from = 0) {
  state.job = jobId; sessionStorage.lastJob = jobId; setRunning(true);
  state.es = streamJob(jobId, {
    log: (e) => Log.add(e),
    phase: (e) => { if (e.name !== "build") refreshToolchainChip(); setPhase(e.name === "analyze" ? "analyze" : e.name); $("#progText").textContent = { build: "Compiling FreeRTOS + simulator…", calibrate: "Calibrating CPU…", analyze: "Analysing results…" }[e.name] || ""; if (e.total) state.total = e.total; },
    run_start: (e) => { setPhase("simulate"); state.total = e.total; const q = state.queue.find((x) => x.name === e.scenario); if (q) { q.status = "running"; renderQueue(); } $("#progText").textContent = `Run ${e.index}/${e.total} · ${e.scenario} · repeat ${e.rep}/${e.reps}`; },
    sub_progress: (e) => state.total && setBar((state.done + e.fraction) / state.total),
    progress: (e) => { state.done = e.done; setBar(e.fraction); },
    run_done: (e) => { const q = state.queue.find((x) => x.name === e.scenario); if (!q) return; q.runs.push({ rep: e.rep, misses: e.misses, total: Object.values(e.misses).reduce((a, v) => a + v[0], 0) }); if (q.runs.length >= q.reps) q.status = "done"; renderQueue(); },
    done: (e) => { state.runId = e.run_id; sessionStorage.lastRun = e.run_id; showResult(e); },
    state: (e) => { if (e.state === "failed") { setBar(parseFloat($("#bar").style.width) / 100 || 0, "fail"); $("#progText").textContent = "Failed. See the log below."; toast("Run failed. Check the live log.", "error", 6000); } if (e.state === "cancelled") { $("#progText").textContent = "Cancelled"; } },
    end: (e) => { setRunning(false); state.es = null; if (e.state === "done") setPhase("done"); refreshToolchainChip(); },
    disconnect: () => { if (state.running) Log.sys("Stream interrupted, reconnecting…", "warn"); },
  }, from);
}
function showResult(e) {
  const k = e.kpis; setBar(1, "done"); $("#progText").textContent = e.partial ? "Stopped early, partial results ready" : "Done, results ready";
  $("#resultKpis").innerHTML = `<div><b>${k.jobs}</b><span>jobs analysed</span></div><div><b class="${k.misses ? "miss" : "ok"}">${k.misses}</b><span>deadline misses</span></div><div><b>${pct(k.miss_rate)}</b><span>miss rate</span></div><div><b>${k.scenarios_clean}/${k.scenarios}</b><span>clean scenarios</span></div>`;
  $("#goAnalyze").href = `/analysis?run=${e.run_id}`; $("#expCsv").href = `/api/runs/${e.run_id}/export/jobs.csv`; $("#expZip").href = `/api/runs/${e.run_id}/export/bundle.zip`;
  $("#result").classList.remove("hidden"); emit("result", e);
}
async function start() {
  if (!state.valid) return;
  const rebuild = $("#optRebuild").checked, recal = $("#optRecal").checked;
  const body = { ...(state.tab === "csv" ? { mode: "csv", text: val("csvText") } : { mode: "manual", scenario: readManual() }), variants: variants(), rebuild, recalibrate: recal,
    title: state.tab === "csv" ? state.csvName.replace(/\.csv$/i, "") : val("m-name") };
  state.done = 0; state.total = state.plan.total_runs; $("#result").classList.add("hidden"); setBar(0); setPhase("");
  state.queue = state.plan.scenarios.map((s) => ({ name: s.name, reps: s.repeats, runs: [], status: "pending" })); renderQueue();
  Log.sys("─".repeat(60), "dim"); Log.sys(`Starting run: ${state.plan.scenarios.length} scenario(s), ${state.plan.total_runs} run(s)`, "head");
  try { const r = await post("/api/runs", body); state.runId = r.run_id; attach(r.job_id); }
  catch (e) { toast(e.message, "error", 7000); Log.sys(e.message, "error"); (e.data?.errors || []).forEach((x) => Log.sys(`row ${x.row}: ${x.message}`, "error")); }
}
$("#runBtn").onclick = start;
addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !$("#runBtn").disabled && !$("#runBtn").classList.contains("hidden")) { e.preventDefault(); start(); } });
$("#cancelBtn").onclick = async () => { if (state.job) { await post(`/api/jobs/${state.job}/cancel`); $("#cancelBtn").disabled = true; setTimeout(() => ($("#cancelBtn").disabled = false), 2500); } };

/* ================= toolchain drawer ================= */
async function openToolchain() {
  const s = await refreshToolchainChip(); if (!s) return;
  const scrim = document.createElement("div"); scrim.className = "scrim";
  const dr = document.createElement("aside"); dr.className = "drawer";
  const tc = s.toolchain, cal = s.calibration;
  dr.innerHTML = `<div class="drawer-head"><h2 style="flex:1">Compiler &amp; kernel configuration</h2><button class="x" aria-label="Close">✕</button></div>
  <div class="drawer-body">
    <dl class="kv"><dt>Platform</dt><dd>${esc(s.platform)} · Python ${esc(s.python)}</dd>
      <dt>C compiler</dt><dd>${tc.compiler ? esc(tc.compiler) + " · " + esc(tc.compiler_version || "") : '<span class="miss">not found</span>'}</dd>
      <dt>CMake</dt><dd>${esc(tc.cmake || "not found")} · ${esc(tc.generator || "no generator")}</dd>
      <dt>Simulator binary</dt><dd>${s.binary.exists ? (s.binary.stale ? '<span style="color:var(--warn)">built, but sources changed → rebuild</span>' : '<span class="ok">up to date</span> · ' + when(s.binary.built_at)) : '<span class="miss">not built</span>'}</dd>
      <dt>Calibration</dt><dd>${cal ? `${cal.iters_per_tick.toLocaleString()} iterations/tick · tick ${cal.measured_tick_us.toFixed(0)} µs` : "not measured yet"}</dd></dl>
    ${tc.ready ? "" : `<div class="notes"><li class="bad">Missing: ${esc(tc.missing.join(", "))}. ${esc(tc.hint)}</li></div>`}
    <div class="build-actions"><button class="btn primary" id="bBuild">${ICONS.hammer} Build</button><button class="btn" id="bClean">Clean rebuild</button><button class="btn ghost" id="bCal">Recalibrate CPU</button></div>
    <div class="srcbox"><div class="row between" style="margin:0 0 8px"><div class="seg sm" id="srcTabs"><button class="on" data-f="FreeRTOSConfig.h">FreeRTOSConfig.h</button><button data-f="main.c">main.c</button></div>
      <div style="display:flex;gap:8px"><button class="btn sm" id="srcRestore">Restore original</button><button class="btn sm primary" id="srcSave">Save &amp; rebuild</button></div></div>
      <textarea id="srcText" spellcheck="false" aria-label="C source"></textarea>
      <p class="dim" style="font-size:12px;margin:8px 0 0">Edits are written to the real project files, then compiled; output streams into the live log. Use <b>Restore original</b> to undo.</p></div>
  </div>`;
  const close = () => { scrim.remove(); dr.remove(); };
  scrim.onclick = close; dr.querySelector(".x").onclick = close; document.body.append(scrim, dr);
  let cur = "FreeRTOSConfig.h";
  const loadSrc = async (f) => { cur = f; $("#srcText").value = "Loading…"; $("#srcText").value = (await api("/api/source/" + f)).content; };
  loadSrc(cur);
  $("#srcTabs").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; $$("#srcTabs button").forEach((x) => x.classList.toggle("on", x === b)); loadSrc(b.dataset.f); };
  const build = async (force) => { if (state.running) return toast("A job is already running", "warn"); close(); Log.sys("─".repeat(60), "dim"); Log.sys(force ? "Clean rebuild requested" : "Build requested", "head"); try { const r = await post("/api/build", { force }); attach(r.job_id); } catch (e) { toast(e.message, "error"); } };
  $("#bBuild").onclick = () => build(false); $("#bClean").onclick = () => build(true);
  $("#bCal").onclick = () => { close(); $("#optRecal").checked = true; toast("Calibration will run with the next simulation", "info"); };
  $("#srcSave").onclick = async () => { await api("/api/source/" + cur, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ content: $("#srcText").value }) }); build(false); };
  $("#srcRestore").onclick = async () => { await post("/api/source/restore"); await loadSrc(cur); toast("Original sources restored. Press Build to recompile.", "ok"); };
}
window.openToolchain = openToolchain;

/* ================= boot ================= */
(async () => {
  updateTheory(); const s = await refreshToolchainChip();
  await validateNow();
  if (!s?.toolchain.ready) Log.sys(`Toolchain incomplete (missing ${s?.toolchain.missing.join(", ")}). ${s?.toolchain.hint}`, "warn");
  else if (!s.binary.exists || s.binary.stale) Log.sys("The simulator will be compiled automatically on your first run.", "info");
  const active = s?.active_job || (sessionStorage.lastJob && (await api(`/api/jobs/${sessionStorage.lastJob}`).catch(() => null))?.state === "running" ? sessionStorage.lastJob : null);
  if (active) { Log.sys("Re-attaching to the running job…", "info"); attach(active); }
  if (location.hash === "#toolchain") openToolchain();
})();
