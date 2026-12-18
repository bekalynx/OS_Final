"""Batch execution: build -> calibrate -> run every scenario x repeat -> analyse. Streams a live log."""
from __future__ import annotations

import io
import json
import re
import shutil
import threading
import time
from pathlib import Path

import pandas as pd

from . import analysis, store, toolchain
from . import config as C
from .jobs import Job
from .scenarios import Scenario, estimate_seconds, total_runs


def _log_fn(job: Job, source: str):
    return lambda text, level="info": job.log(text, source, level)


def ensure_binary(job: Job, force: bool = False) -> bool:
    st = toolchain.binary_status()
    if st["exists"] and not st["stale"] and not force:
        job.log(f"Binary up to date: {C.BIN.relative_to(C.ROOT)}", "build", "ok")
        return True
    if st["exists"] and st["stale"]:
        job.log("Sources changed since the last build, rebuilding…", "build", "warn")
    elif not st["exists"]:
        job.log("No simulator binary for this platform yet, compiling FreeRTOS + simulator…", "build")
    return toolchain.build(_log_fn(job, "build"), force=force, cancel=job.cancel_event)


def build_job(force: bool):
    def fn(job: Job) -> None:
        job.log("Build job started", "build")
        ok = toolchain.build(_log_fn(job, "build"), force=force, cancel=job.cancel_event)
        if ok:
            toolchain.calibrate(_log_fn(job, "sim"), force=True)
        job.result = {"ok": ok}
        job.set_state("done" if ok else "failed")
    return fn


def _heartbeat(job: Job, expected_s: float, stop: threading.Event, label: str) -> None:
    t0 = time.monotonic()
    last = 0
    while not stop.wait(0.25):
        el = time.monotonic() - t0
        job.emit("sub_progress", fraction=min(0.98, el / max(expected_s, 0.1)))
        if int(el) // 3 > last:
            last = int(el) // 3
            job.log(f"  … {label} running, {el:0.0f}s elapsed (~{expected_s:0.0f}s expected)", "sim", "dim")


def execute(job: Job, run_id: str, title: str, source: str, scenarios: list[Scenario],
            options: dict) -> None:
    """Job body for a real simulation batch."""
    t_start = time.monotonic()
    d = store.run_dir(run_id)
    raw = d / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    n_total = total_runs(scenarios)
    job.result = {"run_id": run_id}
    meta = {"id": run_id, "title": title, "created": time.time(), "source": source,
            "status": "running", "total_runs": n_total, "scenarios": [], "host": {}}
    store.save_meta(run_id, meta)

    job.log(f"Run {run_id}: {len(scenarios)} scenario(s), {n_total} simulation run(s)", "system")
    job.log(f"Estimated duration ≈ {estimate_seconds(scenarios):0.0f}s", "system")
    job.emit("phase", name="build", index=0, total=n_total)

    # 1 -- compile -------------------------------------------------------------------------
    if not ensure_binary(job, force=bool(options.get("rebuild"))):
        if job.cancel_event.is_set():
            job.log("Cancelled during the build.", "system", "warn")
            meta["status"] = "cancelled"
            store.save_meta(run_id, meta)
            return
        raise RuntimeError("Build failed; see the log above.")
    if job.cancel_event.is_set():
        return

    # 2 -- calibrate -----------------------------------------------------------------------
    job.emit("phase", name="calibrate", index=0, total=n_total)
    calib = toolchain.calibrate(_log_fn(job, "sim"), force=bool(options.get("recalibrate")))
    if not calib:
        raise RuntimeError("Calibration failed.")
    tick_us = calib["measured_tick_us"]
    meta["iters_per_tick"] = calib["iters_per_tick"]
    meta["tick_us"] = tick_us
    info = toolchain.detect()
    meta["host"] = {"platform": C.TAG, "compiler": (info["compiler"] or {}).get("label"),
                    "compiler_version": (info["compiler"] or {}).get("version"),
                    "iters_per_tick": calib["iters_per_tick"], "tick_us": tick_us}

    # 3 -- simulate -------------------------------------------------------------------------
    done = 0
    for si, sc in enumerate(scenarios, start=1):
        entry = {**sc.to_dict(), "runs": []}
        meta["scenarios"].append(entry)
        job.log("", "sim", "dim")
        job.log(f"━━ Scenario {si}/{len(scenarios)}: {sc.name}   "
                f"T={sc.p}  C={sc.c}  prio={sc.prio}  horizon={sc.horizon}  U={sc.utilization:.1%}", "sim", "head")
        for w in sc.warnings:
            job.log(f"⚠ {w}", "sim", "warn")
        for rep in range(1, sc.repeats + 1):
            if job.cancel_event.is_set():
                job.log("Cancelled by user.", "system", "warn")
                meta["status"] = "cancelled"
                _finalize(job, run_id, meta, t_start, partial=True)
                return
            file_id = f"s{si:02d}_{sc.slug}_r{rep}"
            cmd = [str(C.BIN), "--policy", "custom",
                   "--p1", str(sc.p[0]), "--p2", str(sc.p[1]), "--p3", str(sc.p[2]),
                   "--c1", str(sc.c[0]), "--c2", str(sc.c[1]), "--c3", str(sc.c[2]),
                   "--prio1", str(sc.prio[0]), "--prio2", str(sc.prio[1]), "--prio3", str(sc.prio[2]),
                   "--horizon-ticks", str(sc.horizon), "--iters-per-tick", str(calib["iters_per_tick"]),
                   "--out-dir", str(raw), "--run-id", file_id]
            job.emit("run_start", index=done + 1, total=n_total, scenario=sc.name, rep=rep, reps=sc.repeats)
            job.log(f"▶ run {done + 1}/{n_total}  {sc.name}  (repeat {rep}/{sc.repeats})", "sim", "cmd")
            expected = 0.9 + (sc.horizon + C.START_TICK) * tick_us / 1e6
            stop = threading.Event()
            hb = threading.Thread(target=_heartbeat, args=(job, expected, stop, sc.name), daemon=True)
            hb.start()
            t0 = time.monotonic()
            try:
                rc = toolchain.run_stream(cmd, C.ROOT, lambda l: job.log(l, "sim", "out") if l.strip() else None,
                                          cancel=job.cancel_event)
            finally:
                stop.set()
                hb.join()
            if job.cancel_event.is_set():
                continue
            if rc != 0 or not (raw / f"{file_id}_jobs.csv").exists():
                raise RuntimeError(f"Simulator exited with code {rc} for {file_id}")
            done += 1
            entry["runs"].append({"file_id": file_id, "rep": rep, "seconds": round(time.monotonic() - t0, 2)})
            jobs = pd.read_csv(raw / f"{file_id}_jobs.csv")
            miss = jobs.groupby("task_name")["deadline_missed"].agg(["sum", "count"])
            txt = "  ".join(f"{t}:{int(r['sum'])}/{int(r['count'])}" for t, r in miss.iterrows())
            job.log(f"✓ run {done}/{n_total} done in {time.monotonic() - t0:0.1f}s   misses {txt}",
                    "sim", "ok" if miss["sum"].sum() == 0 else "warn")
            job.emit("run_done", index=done, total=n_total, scenario=sc.name, rep=rep,
                     misses={t: [int(r["sum"]), int(r["count"])] for t, r in miss.iterrows()})
            job.emit("progress", done=done, total=n_total, fraction=done / n_total)

    meta["status"] = "done"
    _finalize(job, run_id, meta, t_start)


def _finalize(job: Job, run_id: str, meta: dict, t_start: float, partial: bool = False) -> None:
    meta["duration_s"] = round(time.monotonic() - t_start, 1)
    meta["scenarios"] = [s for s in meta["scenarios"] if s["runs"]]
    store.save_meta(run_id, meta)
    if not meta["scenarios"]:
        job.log("No completed runs to analyse.", "system", "warn")
        return
    job.emit("phase", name="analyze", index=0, total=0)
    job.log("Analysing results with pandas/numpy…", "analysis")
    t0 = time.monotonic()
    rep = analysis.compute_report(run_id, refresh=True)
    k = rep["kpis"]
    job.log(f"Report ready in {time.monotonic() - t0:0.1f}s: {k['jobs']} jobs, {k['misses']} deadline misses "
            f"({(k['miss_rate'] or 0) * 100:.1f}%), {len(rep['insights'])} findings.", "analysis", "ok")
    job.result = {"run_id": run_id, "partial": partial, "kpis": k}
    job.emit("done", run_id=run_id, kpis=k, partial=partial)


# -- importing existing result CSVs ------------------------------------------------------
_REP_RE = re.compile(r"[_\-\s]*(?:rep|r)(\d+)$", re.I)


def import_results(files: dict[str, bytes], title: str) -> str:
    """Create a run from uploaded *_jobs.csv (+ optional *_summary.csv / *_trace.csv)."""
    jobs_blobs = {n: b for n, b in files.items() if "jobs" in n.lower() or _looks_like_jobs(b)}
    if not jobs_blobs:
        raise ValueError("No jobs CSV found. Upload the simulator's *_jobs.csv "
                         "(columns: run_id, task_name, nominal_release_tick, deadline_tick, ...).")
    run_id = store.new_run_id()
    raw = store.run_dir(run_id) / "raw"
    raw.mkdir(parents=True, exist_ok=True)

    required = {"run_id", "task_name", "period_ticks", "priority", "target_exec_ticks", "job_idx",
                "nominal_release_tick", "actual_start_tick", "completion_tick", "deadline_tick",
                "response_ticks", "release_lateness_ticks", "deadline_missed", "cpu_exec_us"}
    frames = []
    for name, blob in jobs_blobs.items():
        df = pd.read_csv(io.BytesIO(blob))
        miss = required - set(df.columns)
        if miss:
            raise ValueError(f"{name}: missing column(s) {', '.join(sorted(miss))}")
        frames.append(df)
    jobs = pd.concat(frames, ignore_index=True)
    jobs["run_id"] = jobs["run_id"].astype(str).str.replace(r"[^A-Za-z0-9_-]", "-", regex=True)
    jobs.to_csv(raw / "imported_jobs.csv", index=False)

    for name, blob in files.items():
        low = name.lower()
        if name in jobs_blobs:
            continue
        df = pd.read_csv(io.BytesIO(blob))
        if "run_id" in df.columns:
            df["run_id"] = df["run_id"].astype(str).str.replace(r"[^A-Za-z0-9_-]", "-", regex=True)
        if "trace" in low or "event" in df.columns:
            df.to_csv(raw / "imported_trace.csv", index=False)
        elif "summary" in low or "measured_busy_util" in df.columns:
            df.to_csv(raw / "imported_summary.csv", index=False)

    groups: dict[str, list[tuple[int, str]]] = {}
    for rid in jobs["run_id"].unique():
        rows = jobs[jobs["run_id"] == rid]
        if "scenario" in jobs.columns and "rep" in jobs.columns and rows["scenario"].notna().all():
            base, rep = str(rows["scenario"].iloc[0]), int(rows["rep"].iloc[0])      # our own export
        else:
            m = _REP_RE.search(rid)
            base, rep = (rid[:m.start()] or rid, int(m.group(1))) if m else (rid, 1)
        groups.setdefault(base, []).append((rep, rid))
    scenarios = []
    for base, reps in groups.items():
        first = jobs[jobs["run_id"] == reps[0][1]]
        per_task = first.groupby("task_name").first().reindex(list(C.TASK_NAMES))
        if per_task["period_ticks"].isna().any():
            raise ValueError(f"{base}: expected tasks T1, T2 and T3 in the jobs file")
        p = [int(x) for x in per_task["period_ticks"]]
        c = [int(x) for x in per_task["target_exec_ticks"]]
        pr = [int(x) for x in per_task["priority"]]
        horizon = int((first["deadline_tick"] - first["nominal_release_tick"].min()).max())
        scenarios.append({"name": base, "p": p, "c": c, "prio": pr, "horizon": horizon,
                          "repeats": len(reps), "utilization": sum(a / b for a, b in zip(c, p)),
                          "hyperperiod": int(__import__("math").lcm(*p)), "warnings": [], "slug": base,
                          "runs": [{"file_id": rid, "rep": rep} for rep, rid in sorted(reps)]})
    store.save_meta(run_id, {"id": run_id, "title": title or "Imported results", "created": time.time(),
                             "source": "import", "status": "done", "total_runs": sum(len(s["runs"]) for s in scenarios),
                             "scenarios": scenarios, "host": {"platform": "imported"}})
    analysis.compute_report(run_id, refresh=True)
    return run_id


def _looks_like_jobs(blob: bytes) -> bool:
    head = blob[:600].decode("utf-8", "ignore")
    return "nominal_release_tick" in head and "deadline_missed" in head
