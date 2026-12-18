window.__errs = [];
addEventListener('error', (e) => window.__errs.push(e.message + ' @' + (e.filename||'').split('/').pop() + ':' + e.lineno));
addEventListener('unhandledrejection', (e) => window.__errs.push('rej: ' + (e.reason && e.reason.message || e.reason)));
/* Shared helpers: DOM, API, formatting, toasts, top bar, SSE. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const TASKS = ["T1", "T2", "T3"];

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  let data = null;
  try { data = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) throw Object.assign(new Error(data?.error || r.statusText), { data, status: r.status });
  return data;
}
const post = (url, body) => api(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
const debounce = (fn, ms = 250) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

const pct = (x, d = 1) => (x == null ? "–" : (x * 100).toFixed(d) + "%");
const fix = (x, d = 1) => (x == null ? "–" : Number(x).toFixed(d));
function dur(s) {
  if (s == null) return "–";
  s = Math.round(s);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}
function when(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}
function taskTag(t) { return `<span class="tag ${t.toLowerCase()}"><i></i>${t}</span>`; }

function toast(msg, kind = "info", ms = 4200) {
  let box = $("#toasts");
  if (!box) { box = document.createElement("div"); box.id = "toasts"; document.body.append(box); }
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  box.append(el);
  setTimeout(() => el.remove(), ms);
}

function download(url) { const a = document.createElement("a"); a.href = url; a.download = ""; document.body.append(a); a.click(); a.remove(); }

const ICONS = {
  logo: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none"><rect x="2" y="4" width="9" height="4" rx="1" fill="#338ced"/><rect x="8" y="10" width="9" height="4" rx="1" fill="#e76624"/><rect x="14" y="16" width="8" height="4" rx="1" fill="#00a888"/></svg>`,
  play: `<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5z"/></svg>`,
  stop: `<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><rect x="5" y="5" width="14" height="14" rx="2"/></svg>`,
  chart: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>`,
  down: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>`,
  hammer: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 7 5 16l3 3 9-9M14 7l3-3 4 4-3 3M14 7l3 3"/></svg>`,
  upload: `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4m0 0-4 4m4-4 4 4M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>`,
  sun: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>`,
  moon: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/></svg>`,
  swap: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4m4 4H7"/></svg>`,
  fx: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M12 3 3 7.5 12 12l9-4.5L12 3zM3 12l9 4.5 9-4.5M3 16.5 12 21l9-4.5"/></svg>`,
  x: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>`,
};

/* ---- theme ---- */
const getTheme = () => document.documentElement.dataset.theme || "dark";
function setTheme(t) {
  document.documentElement.dataset.theme = t; localStorage.theme = t;
  const b = $("#themeBtn"); if (b) { b.innerHTML = t === "dark" ? ICONS.sun : ICONS.moon; b.title = t === "dark" ? "Switch to light theme" : "Switch to dark theme"; }
  window.dispatchEvent(new CustomEvent("themechange", { detail: t }));
}
const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function countUp(el, to, { dec = 0, suffix = "", ms = 700 } = {}) {
  if (!isFinite(to)) { el.textContent = "–"; return; }
  const t0 = performance.now();
  const tick = (now) => { const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3); el.textContent = (to * e).toFixed(dec) + suffix; if (k < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}

/* ---- top bar ---- */
function renderTopbar(active) {
  const bar = $("#topbar");
  bar.innerHTML = `
    <a class="brand" href="/"><span class="brand-mark">${ICONS.logo}</span><span><b>RT·Lab</b><small>FreeRTOS scheduling lab</small></span></a>
    <nav class="nav"><a href="/" class="${active === "run" ? "active" : ""}">Run</a>
      <a href="${sessionStorage.lastRun ? "/analysis?run=" + sessionStorage.lastRun : "/analysis"}" class="${active === "analysis" ? "active" : ""}">Analysis</a>
      <a href="${sessionStorage.lastRun ? "/compare?a=" + sessionStorage.lastRun : "/compare"}" class="${active === "compare" ? "active" : ""}">Compare</a></nav>
    <span class="spacer"></span>
    <span class="chip" id="toolchainChip" title="Compiler and build status"><span class="dot"></span><span id="toolchainText">checking toolchain…</span></span>
    <button class="iconbtn" id="fxBtn" type="button" aria-label="Toggle 3D transitions">${ICONS.fx}</button>
    <button class="iconbtn" id="themeBtn" type="button" aria-label="Toggle theme"></button>
    <div class="menu"><button class="btn sm" id="historyBtn" type="button">Past runs ▾</button><div class="menu-pop hidden" id="historyPop"></div></div>`;
  $("#fxBtn").onclick = () => window.FX?.toggle();
  window.FX?.sync();
  $("#themeBtn").onclick = () => setTheme(getTheme() === "dark" ? "light" : "dark");
  setTheme(getTheme());
  const pop = $("#historyPop");
  $("#historyBtn").onclick = async (e) => {
    e.stopPropagation();
    if (!pop.classList.toggle("hidden")) await fillHistory();
  };
  document.addEventListener("click", (e) => { if (!pop.contains(e.target)) pop.classList.add("hidden"); });
  $("#toolchainChip").onclick = () => (window.openToolchain ? window.openToolchain() : (location.href = "/#toolchain"));
  refreshToolchainChip();
}
async function fillHistory() {
  const pop = $("#historyPop");
  pop.innerHTML = `<div class="menu-empty">Loading…</div>`;
  const runs = await api("/api/runs").catch(() => []);
  if (!runs.length) { pop.innerHTML = `<div class="menu-empty">No runs yet. Run a simulation or import a CSV.</div>`; return; }
  pop.innerHTML = runs.slice(0, 40).map((r) => `
    <a class="menu-item" href="/analysis?run=${r.id}">
      <div class="t"><b>${esc(r.title || r.id)}</b><span>${when(r.created)} · ${r.scenarios} scenario(s) · ${esc(r.source)}</span></div>
      <span class="pill ${r.status === "done" ? "good" : r.status === "running" ? "info" : "warn"}">${esc(r.status)}</span>
    </a>`).join("") + `<div class="menu-empty" style="padding:10px"><a href="/compare">⇄ Compare two runs</a></div>`;
}
async function refreshToolchainChip() {
  try {
    const s = await api("/api/status");
    window.__status = s;
    const dot = $("#toolchainChip .dot"), txt = $("#toolchainText");
    if (!s.toolchain.ready) { dot.className = "dot bad"; txt.textContent = "toolchain missing: " + s.toolchain.missing.join(", "); }
    else if (!s.binary.exists) { dot.className = "dot warn"; txt.textContent = `${s.toolchain.compiler} · not built yet`; }
    else if (s.binary.stale) { dot.className = "dot warn"; txt.textContent = `${s.toolchain.compiler} · rebuild needed`; }
    else { dot.className = "dot ok"; txt.textContent = `${s.toolchain.compiler} · simulator ready`; }
    return s;
  } catch { $("#toolchainText").textContent = "server unreachable"; $("#toolchainChip .dot").className = "dot bad"; }
}

/* ---- SSE ---- */
function streamJob(jobId, h, from = 0) {
  const es = new EventSource(`/api/jobs/${jobId}/stream?from=${from}`);
  ["log", "state", "phase", "progress", "sub_progress", "run_start", "run_done", "done", "end"].forEach((t) =>
    es.addEventListener(t, (e) => {
      const d = JSON.parse(e.data);
      h[t]?.(d);
      if (t === "end") es.close();
    }));
  es.onerror = () => h.disconnect?.();
  return es;
}
