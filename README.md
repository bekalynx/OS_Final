# Project 01 — Real-Time Task Scheduling and Priority Analysis (FreeRTOS)

**Course:** Graduate Operating Systems  
**Topic:** Project 01 — Real-Time Task Scheduling and Priority Analysis  
**Platform:** FreeRTOS Kernel (`GCC_POSIX` port on macOS Apple Silicon / Unix) + Python 3 Analysis Suite  

---

## 0. RT·Lab web app: compile, run and analyze in the browser

The project now ships a Flask backend and a two-page web UI that cover the whole workflow:
**enter numbers or upload a CSV → Run → watch the compiler/simulator log live → Analyze**.

```bash
git clone --recursive <repo-url> && cd <repo>   # --recursive also fetches third_party/FreeRTOS-Kernel
# (already cloned without it? run: git submodule update --init)
./rtlab.sh setup      # once; creates .venv, installs Flask/pandas/numpy/matplotlib (+ a C toolchain if none is installed, no root needed)
./rtlab.sh serve      # or: make serve        ->  http://127.0.0.1:8765
```

| Page | What it does |
|---|---|
| **Run** (`/`) | One **Scheduler console**. Input: *Enter numbers* (3 tasks with calculator-style −/+ keys; a live **3D screen** simulates the fixed-priority schedule as you type: time left→right, one lane per task, block height = priority, glowing red walls = predicted deadline misses; plus ΣU vs the RMS bound and ideal RTA chips), *CSV file* (drag and drop, ready-made samples, editable text, row-level validation), or *Import results* (analyse existing `*_jobs.csv` / `*_trace.csv` / `*_summary.csv`, no simulation). Press **Run**: the backend compiles the C simulator if needed, calibrates the CPU, runs every scenario × repeat and streams the real output into the **Live log** at the bottom (filter, follow, copy, save). Progress, a per-scenario queue with miss counts and a Stop button sit next to it. |
| **Analysis** (`/analysis?run=…`) | KPIs (animated), a **3D overview** (a *deadline landscape* of every scenario × task with a red glass plane at R/D = 1, so bars that pierce it missed deadlines; switchable to miss rate / mean R/D; click a bar to focus that scenario; next to it the measured schedule of the selected scenario in 3D), auto-generated findings, a scenario comparison table, then a **Schedule playback** and nine charts. *Playback* replays the recorded CPU schedule tick by tick on a canvas (Play/Pause/Step, 0.25–10× speed, jump to the next missed deadline, click-to-seek, optional second scenario in sync; keys: `Space`, `←`, `→`) with live per-task state (Running / Ready / Sleeping / Late) and a missed-deadline counter. The charts (execution timeline, miss rate, response-time distribution, per-job response, CDF with scenario-vs-scenario overlay, RTA vs measurement, utilization vs RMS bound, slack heatmap, host timing noise) are **interactive** (Plotly: hover values, zoom, pan, legend toggling) and each has a **PNG** button that downloads the publication-quality matplotlib version; the view can be switched to the static images. Also a sortable per-task table, a paginated job table, and **Export** (metrics CSV, jobs CSV (re-importable), report `.md`/`.json`, or one `.zip`). |
| **Compare** (`/compare?a=…&b=…`) | Pick two finished runs (also from the *Compare with…* menu on the Analysis page). KPI deltas, a scenario-by-scenario table (scenarios matched by name, ignoring case and punctuation; differences inside measurement noise show as "≈ same"), per-task deltas, three charts (miss rate A vs B, change in miss rate, P95 R/D) and both runs' findings side by side. |

The 3D scenes can be dragged to orbit and show tooltips on hover. They use a small dependency-free canvas renderer (`static/js/scene3d.js`), so everything still works offline. Page transitions, a subtle animated background, card spotlights and button ripples come from `static/js/fx.js`; the layers button in the top bar turns all effects off (they are also off when the OS asks for reduced motion).

A sun/moon button in the top bar switches the **light / dark theme** (remembered in the browser; the live log stays a dark terminal in both). `Ctrl+Enter` starts a run. The layout adapts down to phone width.

The **toolchain chip** (top right) opens the compiler panel: detected compiler/CMake, binary status, calibration, clean rebuild, and an editor for `FreeRTOSConfig.h` / `main.c` (save → rebuild → output streams into the log).

### Scenario CSV
```csv
name,p1,p2,p3,c1,c2,c3,prio1,prio2,prio3,horizon,repeats
medium-rms,50,100,200,12,24,40,4,3,2,1000,2
medium-inverted,50,100,200,12,24,40,2,3,4,1000,2
```
Optional columns `policy` (`rms|inverted|equal`, fills the priorities) and `util` (`low|medium|high`, fills C). A long format (`name,task,period,exec,priority`) is also accepted. Limits: periods 10–1000, priorities 1–6, horizon 100–20000 ticks, repeats 1–10, ≤ 4096 job releases per run. Ready-made files are in the *Ready-made scenario files* menu; `/api/template.csv` downloads a template.

### How it is built (`app/`)
| File | Role |
|---|---|
| `toolchain.py` | Finds gcc/clang/cc or falls back to `zig cc` + cmake + ninja from pip; builds into `build/<os>-<arch>/`; CPU calibration. |
| `scenarios.py` | Validation, CSV parsing, priority variants, ETA, sample CSVs. |
| `runner.py` | Build → calibrate → run all scenarios → analyse; streams every line through `jobs.py` (SSE); import of existing result CSVs. |
| `analysis.py` | pandas/numpy metrics (percentiles, jitter, slack, repeat statistics), ideal response-time analysis, findings, exports. |
| `plots.py` | matplotlib figures (PNG export and static view) (colour palette validated for colour-blind separation; misses also use a distinct ✕ marker). |
| `server.py` | Flask routes and the SSE stream; one job at a time, because two simultaneous simulations would corrupt each other's timing. |
| `static/` | `index.html`, `analysis.html`, `compare.html`, `css/`, `js/` (`charts.js` Plotly charts, `playback.js` canvas player, `compare.js`, `scene3d.js` 3D renderer + schedule preview, `run3d.js` console, `analysis3d.js` 3D overview, `fx.js` motion layer): plain HTML/JS, no build step. Plotly (cartesian bundle, MIT) is vendored in `vendor/`, so the app makes no external requests and works offline. |

Results of each run are stored in `results/app_runs/<run-id>/` (raw CSVs, `report.json`, cached figures). The batch scripts (`make experiments`, `make analyze`, `make report`, `make presentation`) are unchanged.

**Linux note.** `src/main.c` used `usleep()`, which is not declared under `_POSIX_C_SOURCE=200809L` on glibc; it now uses `nanosleep()` (identical behaviour), so the simulator builds on Linux as well as macOS. Build output is not committed: the app builds into `build/<os>-<arch>/` (e.g. `build/linux-x86_64/`), `make build` into `build/`.

---

## 1. Overview

This project empirically analyzes the relationship between **static priority assignments**, **periodic task releases** via `vTaskDelayUntil()`, **response-time jitter**, **deadline-miss rates**, and **execution/preemption timelines** in FreeRTOS.

Three periodic tasks run concurrently under preemptive fixed-priority scheduling (`configUSE_PREEMPTION = 1`, `configTICK_RATE_HZ = 1000`):

| Task | Period $T_i$ (ticks) | Relative Deadline $D_i$ | Low $U=35\%$ ($C_i$) | Medium $U=68\%$ ($C_i$) | High $U=92\%$ ($C_i$) | RMS Priority | Inverted Priority |
|---|---|---|---|---|---|---|---|
| `T1` | 50 | 50 | 6 | 12 | 16 | **4** (Highest) | **2** (Lowest) |
| `T2` | 100 | 100 | 12 | 24 | 30 | **3** (Medium) | **3** (Medium) |
| `T3` | 200 | 200 | 22 | 40 | 60 | **2** (Lowest) | **4** (Highest) |

A fixed 20,000-tick simulation horizon yields **400 releases for `T1`**, **200 releases for `T2`**, and **100 releases for `T3`** per run ($\ge 100$ releases per task), repeated **3 times** per configuration (`3 utilizations × 2 priority orders × 3 repeats = 18 controlled runs`).

---

## 2. Project Structure

```
OS_Final/
├── CMakeLists.txt                  # Builds FreeRTOS-Kernel (GCC_POSIX + heap_4) + sim binary
├── Makefile                        # Targets: build, calibrate, demo, experiments, analyze, report, presentation, serve
├── README.md
├── include/
│   ├── FreeRTOSConfig.h            # 1000 Hz tick, preemption enabled, traceTASK_SWITCHED_IN/OUT hooks
│   └── sim_config.h                # Shared job/trace structs and configuration types
├── src/
│   ├── main.c                      # Periodic tasks, startup CPU calibration, Coordinator, CSV export
│   └── trace_recorder.c            # Lock-free / atomic in-memory context-switch & job recorder
├── scripts/
│   ├── run_experiments.py          # Runs all 18 controlled runs with constant calibrated workload
│   ├── analyze_and_plot.py         # Correctness checks, summary tables, and 4 publication plots
│   ├── run_demo.py                 # ~6s Wednesday live demo (RMS vs Inverted + refreshed Gantt chart)
│   ├── generate_report_pdf.py      # Generates 5–8 page PDF report from Markdown + figures + tables
│   └── generate_presentation.py    # Generates editable Wednesday PowerPoint (.pptx) deck
├── results/                        # generated, not in git: created by `make experiments` / `make demo` / the web app
│   ├── raw/  summary/  figures/  demo/   # batch experiment outputs
│   └── app_runs/                   # RT·Lab web app runs
└── third_party/
    └── FreeRTOS-Kernel/            # Upstream FreeRTOS-Kernel source
```

---

## 3. Prerequisites & Build (macOS)

- Apple Clang / GCC (`xcode-select --install`)
- CMake ($\ge 3.15$, e.g., `brew install cmake`)
- Python 3.10+ with `matplotlib`, `numpy`, `pillow`, `python-pptx`, `reportlab`

Build the FreeRTOS simulator binary:

```bash
make build
```

Test host CPU workload calibration:

```bash
make calibrate
```

---

## 4. Reproducible Usage

### Interactive Browser App (RT·Lab)

```bash
make setup   # once: creates .venv and installs the dependencies
make serve   # build the simulator if needed and open http://127.0.0.1:8765
```

Change task periods, execution budgets and priorities (or upload a scenario CSV), press **Run**, watch the live compiler and simulator log, then open the **Analysis** page for the ideal response-time analysis, interactive charts, schedule playback and exports. The **toolchain** chip opens the C source editor for `include/FreeRTOSConfig.h` and `src/main.c`, with a Restore button. See section 0 for details. The server listens on `127.0.0.1` only; stop it with `Ctrl+C`.

### Quick Live Demo (~6 seconds)
Runs a 2,000-tick live comparison (`medium` utilization, `rms` vs `inverted`) and opens the refreshed Gantt preemption timeline:

```bash
make demo
```

### Full Controlled Experiment Suite (18 runs)
Runs `low` (35%), `medium` (68%), `high` (92%) × `rms`, `inverted` × `3` repeats at `20,000` ticks each (~7–8 minutes total), holding `iters_per_tick` strictly constant across all runs:

```bash
make experiments
```

### Analysis, Correctness Verification & Plots

```bash
make analyze
```

### Generate Report PDF & Presentation PPTX

```bash
make report
make presentation
```

### Custom Single Run Example

```bash
./build/freertos_sched_sim \
  --policy inverted \
  --util medium \
  --horizon-ticks 5000 \
  --out-dir results/custom \
  --run-id custom_med_inv
```

---

## 5. Instrumentation & Correctness Guarantees

- **No I/O inside FreeRTOS tasks:** To avoid `stdio` pthread-mutex deadlocks or I/O jitter in the `GCC_POSIX` port, periodic tasks and trace hooks log solely to pre-allocated in-memory arrays (`JobRecord_t` and `TraceEvent_t`) using atomic counters. CSV files are flushed cleanly in `main()` after `vTaskEndScheduler()`.
- **Constant CPU Workload Proxy:** Startup calibration warms up CPU frequency scaling (Apple Silicon P-cores) and measures both `iters_per_us` (`CLOCK_THREAD_CPUTIME_ID`) and actual POSIX tick duration (`usleep(1000)`). The resulting `iters_per_tick` is passed explicitly to all runs so `work_units = C_i * iters_per_tick` remains constant across priority policies.
- **Correctness Checks:** `scripts/analyze_and_plot.py` validates $\ge 100$ releases per task, period fidelity (`50/100/200`), workload constancy, non-early `vTaskDelayUntil()` wakeups, causal completion timestamps, deadline-miss flag accuracy, and zero dropped trace events.
