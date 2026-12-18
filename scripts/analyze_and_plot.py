#!/usr/bin/env python3
"""Aggregate FreeRTOS Project 01 CSV outputs, run correctness checks, and generate plots."""

import os
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl_cache")

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "results" / "raw"
SUMMARY_DIR = ROOT / "results" / "summary"
FIG_DIR = ROOT / "results" / "figures"

UTILS = ["low", "medium", "high"]
POLICIES = ["rms", "inverted"]
TASKS = ["T1", "T2", "T3"]
PERIODS = {"T1": 50, "T2": 100, "T3": 200}

COLORS = {
    "rms": "#2477D4",
    "inverted": "#B8745F",
    "T1": "#2477D4",
    "T2": "#55A3D4",
    "T3": "#7D988A",
    "IDLE": "#D8E6F2",
}


def load_csv(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def run_correctness_checks(raw_dir: Path, run_ids: list[str]) -> dict:
    checks = {
        "total_runs_checked": len(run_ids),
        "all_passed": True,
        "checks": [],
    }

    def add_check(name: str, passed: bool, detail: str):
        checks["checks"].append({"name": name, "passed": bool(passed), "detail": detail})
        if not passed:
            checks["all_passed"] = False

    min_releases_seen = float("inf")
    early_wakeups = 0
    causal_violations = 0
    miss_flag_mismatches = 0
    dropped_total = 0
    work_units_by_util_task = defaultdict(set)
    period_set_ok = True

    for rid in run_ids:
        jobs = load_csv(raw_dir / f"{rid}_jobs.csv")
        summary = load_csv(raw_dir / f"{rid}_summary.csv")

        counts = defaultdict(int)
        for row in jobs:
            tname = row["task_name"]
            counts[tname] += 1
            if int(row["period_ticks"]) != PERIODS[tname]:
                period_set_ok = False

            nom_rel = int(row["nominal_release_tick"])
            start_t = int(row["actual_start_tick"])
            comp_t = int(row["completion_tick"])
            dl_t = int(row["deadline_tick"])
            missed = int(row["deadline_missed"])
            cpu_us = int(row["cpu_exec_us"])

            if start_t < nom_rel:
                early_wakeups += 1
            if comp_t < start_t or cpu_us <= 0:
                causal_violations += 1
            if missed != (1 if comp_t > dl_t else 0):
                miss_flag_mismatches += 1

            work_units_by_util_task[(row["util_label"], tname)].add(int(row["work_units"]))

        for tname in TASKS:
            min_releases_seen = min(min_releases_seen, counts[tname])

        if summary:
            dropped_total += int(summary[0]["dropped_trace_events"])

    add_check(
        "minimum_releases_per_task",
        min_releases_seen >= 100,
        f"Minimum releases observed for any task in a run = {min_releases_seen} (required >= 100).",
    )
    add_check(
        "configured_periods_50_100_200",
        period_set_ok,
        "All jobs match periods T1=50, T2=100, T3=200 ticks.",
    )
    add_check(
        "constant_workload_across_policies",
        all(len(v) == 1 for v in work_units_by_util_task.values()),
        "Identical work_units maintained between RMS and Inverted policies for every (util, task).",
    )
    add_check(
        "vTaskDelayUntil_non_early_release",
        early_wakeups == 0,
        f"Early wakeup violations = {early_wakeups} across all jobs.",
    )
    add_check(
        "causal_completion_and_miss_flags",
        causal_violations == 0 and miss_flag_mismatches == 0,
        f"Causal violations = {causal_violations}, deadline flag mismatches = {miss_flag_mismatches}.",
    )
    add_check(
        "zero_dropped_trace_events",
        dropped_total == 0,
        f"Dropped FreeRTOS trace switch events = {dropped_total}.",
    )
    return checks


def aggregate_runs(raw_dir: Path, run_ids: list[str]) -> tuple[list[dict], list[dict]]:
    run_rows = []
    grouped = defaultdict(list)

    for rid in run_ids:
        for row in load_csv(raw_dir / f"{rid}_summary.csv"):
            run_rows.append(row)
            key = (row["util_label"], row["policy"], row["task_name"])
            grouped[key].append(row)

    agg_rows = []
    for util in UTILS:
        for policy in POLICIES:
            for tname in TASKS:
                rows = grouped.get((util, policy, tname), [])
                if not rows:
                    continue

                def vals(col: str) -> list[float]:
                    return [float(r[col]) for r in rows]

                def mean_std(xs: list[float]) -> tuple[float, float]:
                    m = statistics.mean(xs)
                    s = statistics.stdev(xs) if len(xs) > 1 else 0.0
                    return m, s

                mr_m, mr_s = mean_std([x * 100.0 for x in vals("miss_rate")])
                resp_m, resp_s = mean_std(vals("mean_resp_ticks"))
                p95_m, p95_s = mean_std(vals("p95_resp_ticks"))
                max_m, max_s = mean_std(vals("max_resp_ticks"))
                jitr_m, jitr_s = mean_std(vals("jitter_range_ticks"))
                jits_m, jits_s = mean_std(vals("jitter_std_ticks"))
                cpu_m, cpu_s = mean_std([x / 1000.0 for x in vals("mean_cpu_exec_us")])
                util_m, util_s = mean_std([x * 100.0 for x in vals("measured_busy_util")])
                theo_u = float(rows[0]["theoretical_util"]) * 100.0

                agg_rows.append({
                    "util_label": util,
                    "policy": policy,
                    "task_name": tname,
                    "period_ticks": int(rows[0]["period_ticks"]),
                    "priority": int(rows[0]["priority"]),
                    "target_exec_ticks": int(rows[0]["target_exec_ticks"]),
                    "releases_per_run": int(rows[0]["releases"]),
                    "repeats": len(rows),
                    "theoretical_util_pct": round(theo_u, 2),
                    "measured_busy_util_mean_pct": round(util_m, 2),
                    "measured_busy_util_std_pct": round(util_s, 2),
                    "miss_rate_mean_pct": round(mr_m, 2),
                    "miss_rate_std_pct": round(mr_s, 2),
                    "mean_resp_ticks_mean": round(resp_m, 2),
                    "mean_resp_ticks_std": round(resp_s, 2),
                    "p95_resp_ticks_mean": round(p95_m, 2),
                    "p95_resp_ticks_std": round(p95_s, 2),
                    "max_resp_ticks_mean": round(max_m, 2),
                    "max_resp_ticks_std": round(max_s, 2),
                    "jitter_range_ticks_mean": round(jitr_m, 2),
                    "jitter_range_ticks_std": round(jitr_s, 2),
                    "jitter_std_ticks_mean": round(jits_m, 2),
                    "jitter_std_ticks_std": round(jits_s, 2),
                    "cpu_exec_ms_mean": round(cpu_m, 2),
                    "cpu_exec_ms_std": round(cpu_s, 2),
                })
    return run_rows, agg_rows


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        return
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def setup_plot_style():
    plt.rcParams.update({
        "font.size": 10,
        "font.family": "DejaVu Sans",
        "text.color": "#4C5967",
        "axes.labelcolor": "#667483",
        "axes.titlecolor": "#245D96",
        "xtick.color": "#687786",
        "ytick.color": "#687786",
        "axes.edgecolor": "#C8D7E6",
        "axes.facecolor": "#FFFFFF",
        "figure.facecolor": "#F8FAFC",
        "savefig.facecolor": "#F8FAFC",
        "legend.facecolor": "#FFFFFF",
        "legend.edgecolor": "#D4E0EB",
        "legend.labelcolor": "#586675",
        "legend.framealpha": 0.96,
        "axes.titlesize": 11.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#DCE7F1",
        "grid.alpha": 0.58,
        "grid.linestyle": "--",
        "figure.dpi": 180,
    })


def plot_fig1_response_and_jitter(agg: list[dict], out_path: Path):
    lookup = {(r["util_label"], r["policy"], r["task_name"]): r for r in agg}
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8))

    x = np.arange(len(UTILS))
    width = 0.13
    offsets = {
        ("T1", "rms"): -2.5 * width,
        ("T1", "inverted"): -1.5 * width,
        ("T2", "rms"): -0.5 * width,
        ("T2", "inverted"): 0.5 * width,
        ("T3", "rms"): 1.5 * width,
        ("T3", "inverted"): 2.5 * width,
    }

    # Panel A: Normalized Response Time (Mean R / Period) so all tasks fit one clear scale
    ax = axes[0]
    for tname in TASKS:
        for policy in POLICIES:
            means = [lookup[(u, policy, tname)]["mean_resp_ticks_mean"] / PERIODS[tname] for u in UTILS]
            p95s = [lookup[(u, policy, tname)]["p95_resp_ticks_mean"] / PERIODS[tname] for u in UTILS]
            hatch = "//" if policy == "inverted" else ""
            alpha = 0.72 if policy == "inverted" else 0.95
            lbl = f"{tname} ({'RMS' if policy=='rms' else 'Inv'})"
            bars = ax.bar(
                x + offsets[(tname, policy)],
                means,
                width,
                color=COLORS[tname],
                alpha=alpha,
                hatch=hatch,
                edgecolor="#F8FAFC" if policy == "rms" else "#8CA0B4",
                linewidth=0.6,
                label=lbl,
            )
            ax.scatter(
                x + offsets[(tname, policy)],
                p95s,
                color="#4C5967",
                s=18,
                zorder=5,
                marker="^",
            )
    ax.axhline(1.0, color="#B8745F", linestyle="--", linewidth=1.2, label="Deadline (R/D = 1.0)")
    ax.set_xticks(x)
    ax.set_xticklabels(["Low (35%)", "Medium (68%)", "High (92%)"])
    ax.set_ylabel("Normalized Response Time (Response / Deadline)")
    ax.set_title("A. Mean (Bars) & P95 (Triangles) Response Ratio")
    ax.legend(ncol=2, fontsize=8, loc="upper left", frameon=True)

    # Panel B: Response-Time Jitter (Max - Min in ticks)
    ax = axes[1]
    for tname in TASKS:
        for policy in POLICIES:
            jit = [lookup[(u, policy, tname)]["jitter_range_ticks_mean"] for u in UTILS]
            jit_err = [lookup[(u, policy, tname)]["jitter_range_ticks_std"] for u in UTILS]
            hatch = "//" if policy == "inverted" else ""
            alpha = 0.72 if policy == "inverted" else 0.95
            lbl = f"{tname} ({'RMS' if policy=='rms' else 'Inv'})"
            ax.bar(
                x + offsets[(tname, policy)],
                jit,
                width,
                yerr=jit_err,
                capsize=2,
                color=COLORS[tname],
                alpha=alpha,
                hatch=hatch,
                edgecolor="#F8FAFC" if policy == "rms" else "#8CA0B4",
                linewidth=0.6,
                label=lbl,
            )
    ax.set_xticks(x)
    ax.set_xticklabels(["Low (35%)", "Medium (68%)", "High (92%)"])
    ax.set_ylabel("Response-Time Jitter Range (Max - Min, ticks)")
    ax.set_title("B. Response-Time Jitter Range Across Priority Orders")
    ax.legend(ncol=2, fontsize=8, loc="upper left", frameon=True)

    fig.suptitle("Project 01: Static Priority Impact on Normalized Response Time and Jitter (100+ Releases × 3 Runs)",
                 fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_fig2_misses_and_utilization(agg: list[dict], out_path: Path):
    lookup = {(r["util_label"], r["policy"], r["task_name"]): r for r in agg}
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.6))

    x = np.arange(len(UTILS))
    w = 0.34

    # Panel A: Deadline Miss Rate (%)
    ax = axes[0]
    for idx_p, policy in enumerate(POLICIES):
        shift = -w / 2 if policy == "rms" else w / 2
        bottoms = np.zeros(len(UTILS))
        for tname in TASKS:
            # Average miss rate weighted or per-task side-by-side: show stacked average or T1/T2/T3 breakdown
            vals = np.array([lookup[(u, policy, tname)]["miss_rate_mean_pct"] for u in UTILS])
            lbl = f"{tname} ({'RMS' if policy=='rms' else 'Inverted'})"
            hatch = "//" if policy == "inverted" else ""
            ax.bar(
                x + shift,
                vals,
                w,
                bottom=bottoms,
                color=COLORS[tname],
                alpha=0.92 if policy == "rms" else 0.78,
                hatch=hatch,
                edgecolor="#8CA0B4" if policy == "inverted" else "#F8FAFC",
                linewidth=0.6,
                label=lbl,
            )
            bottoms += vals
        for i, total in enumerate(bottoms):
            ax.text(x[i] + shift, total + 1.5, f"{'RMS' if policy=='rms' else 'Inv'}\n{total:.1f}%",
                    ha="center", va="bottom", fontsize=7.5, fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(["Low (35%)", "Medium (68%)", "High (92%)"])
    ax.set_ylabel("Cumulative Per-Task Deadline Miss Rate (%)")
    ax.set_title("A. Deadline Misses: Short-Period-First vs Inverted")
    ax.set_ylim(0, max(120, ax.get_ylim()[1] + 15))
    ax.legend(ncol=2, fontsize=8, loc="upper left", frameon=True)

    # Panel B: Theoretical Utilization vs Measured Busy CPU Utilization
    ax = axes[1]
    theo = [lookup[(u, "rms", "T1")]["theoretical_util_pct"] for u in UTILS]
    rms_busy = [lookup[(u, "rms", "T1")]["measured_busy_util_mean_pct"] for u in UTILS]
    rms_err = [lookup[(u, "rms", "T1")]["measured_busy_util_std_pct"] for u in UTILS]
    inv_busy = [lookup[(u, "inverted", "T1")]["measured_busy_util_mean_pct"] for u in UTILS]
    inv_err = [lookup[(u, "inverted", "T1")]["measured_busy_util_std_pct"] for u in UTILS]

    bw = 0.25
    ax.bar(x - bw, theo, bw, color="#B9CDE1", label="Theoretical Target U (%)")
    ax.bar(x, rms_busy, bw, yerr=rms_err, capsize=3, color=COLORS["rms"], label="Measured Busy U - RMS (%)")
    ax.bar(x + bw, inv_busy, bw, yerr=inv_err, capsize=3, color=COLORS["inverted"], label="Measured Busy U - Inverted (%)")
    ax.axhline(77.98, color="#5B7896", linestyle=":", linewidth=1.3, label="Liu-Layland RMS Bound (77.98%)")

    for i in range(len(UTILS)):
        ax.text(x[i] - bw, theo[i] + 1.2, f"{theo[i]:.0f}%", ha="center", fontsize=8)
        ax.text(x[i], rms_busy[i] + 1.2, f"{rms_busy[i]:.1f}%", ha="center", fontsize=8)
        ax.text(x[i] + bw, inv_busy[i] + 1.2, f"{inv_busy[i]:.1f}%", ha="center", fontsize=8)

    ax.set_xticks(x)
    ax.set_xticklabels(["Low", "Medium", "High"])
    ax.set_ylabel("CPU Utilization (%)")
    ax.set_title("B. CPU Workload Proxy vs Measured FreeRTOS Busy Time")
    ax.set_ylim(0, 108)
    ax.legend(fontsize=8, loc="upper left", frameon=True)

    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def extract_intervals(trace_rows: list[dict], start_tick: int, end_tick: int) -> list[tuple[str, float, float]]:
    """Build (task_name, start_rel_tick, duration_ticks) intervals using time_us mapped to ticks."""
    if not trace_rows:
        return []
    # Estimate ms per tick from trace
    tick_vals = [int(r["tick"]) for r in trace_rows if int(r["tick"]) >= start_tick]
    us_vals = [int(r["time_us"]) for r in trace_rows if int(r["tick"]) >= start_tick]
    us_per_tick = 1000.0
    if len(tick_vals) >= 2 and tick_vals[-1] > tick_vals[0]:
        us_per_tick = (us_vals[-1] - us_vals[0]) / (tick_vals[-1] - tick_vals[0])

    intervals = []
    cur_task = None
    cur_t0 = None
    for r in trace_rows:
        t_tick = int(r["time_us"]) / us_per_tick
        ev = r["event"]
        tname = r["task_name"]
        if ev == "SWITCH_IN":
            cur_task = tname
            cur_t0 = t_tick
        elif ev == "SWITCH_OUT" and cur_task == tname and cur_t0 is not None:
            t1 = t_tick
            win_start = 0.0
            win_end = float(end_tick - start_tick)
            s = max(cur_t0, win_start)
            e = min(t1, win_end)
            if e > s and cur_task in ("T1", "T2", "T3", "IDLE"):
                intervals.append((cur_task, s, e - s))
            cur_task = None
            cur_t0 = None
    return intervals


def plot_fig3_preemption_timeline(raw_dir: Path, out_path: Path):
    fig, axes = plt.subplots(2, 1, figsize=(13.0, 5.8), sharex=True)
    lane_y = {"T1": 3, "T2": 2, "T3": 1, "IDLE": 0}
    lane_labels = ["IDLE", "T3 (P=200)", "T2 (P=100)", "T1 (P=50)"]

    configs = [
        ("medium_rms_rep1", "A. Short-Period-First (RMS): T1 > T2 > T3 — Zero Deadline Misses (Medium 68% Util)"),
        ("medium_inverted_rep1", "B. Inverted Priorities: T3 > T2 > T1 — T1/T2 Blocked & Missing Deadlines (Medium 68% Util)"),
    ]

    for ax, (rid, title) in zip(axes, configs):
        trace = load_csv(raw_dir / f"{rid}_trace.csv")
        jobs = load_csv(raw_dir / f"{rid}_jobs.csv")
        start_tick = min(int(j["nominal_release_tick"]) for j in jobs)
        intervals = extract_intervals(trace, start_tick, start_tick + 200)

        for tname, s, dur in intervals:
            y = lane_y[tname]
            ax.barh(y, dur, left=s, height=0.56, color=COLORS[tname], edgecolor="#F8FAFC", linewidth=0.5)

        # Overlay release arrows and deadline miss markers within [0, 200]
        for tname, period in PERIODS.items():
            for k in range(0, 200 // period + 1):
                rel = k * period
                if rel <= 200:
                    ax.axvline(rel, color="#91A6BC", linestyle=":", linewidth=0.7, alpha=0.7)

        miss_plotted = False
        for j in jobs:
            rel_rel = int(j["nominal_release_tick"]) - start_tick
            if 0 <= rel_rel <= 200:
                y = lane_y[j["task_name"]]
                if int(j["deadline_missed"]) == 1:
                    dl_rel = int(j["deadline_tick"]) - start_tick
                    if dl_rel <= 205:
                        ax.scatter([dl_rel], [y + 0.34], color="#B8745F", marker="X", s=55, zorder=6,
                                   label="Deadline Miss" if not miss_plotted else "")
                        miss_plotted = True

        ax.set_yticks([0, 1, 2, 3])
        ax.set_yticklabels(lane_labels, fontsize=9.5)
        ax.set_ylim(-0.5, 3.6)
        ax.set_title(title)
        if miss_plotted:
            ax.legend(loc="upper right", fontsize=8.5, frameon=True)

    axes[1].set_xlabel("Elapsed Simulation Time Within Hyperperiod (ticks, 1 tick ≈ 1 ms nominal)")
    axes[1].set_xlim(0, 200)
    fig.suptitle("Execution and Preemption Timeline Over One Hyperperiod (200 Ticks)",
                 fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_fig4_distribution_and_variability(raw_dir: Path, out_path: Path):
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.6))

    # Panel A: T1 Response time over first 100 releases (Medium RMS vs Inverted)
    ax = axes[0]
    for policy, label in [("rms", "T1 under RMS (Prio 4)"), ("inverted", "T1 under Inverted (Prio 2)")]:
        jobs = [r for r in load_csv(raw_dir / f"medium_{policy}_rep1_jobs.csv") if r["task_name"] == "T1"][:100]
        xs = [int(r["job_idx"]) for r in jobs]
        ys = [int(r["response_ticks"]) for r in jobs]
        ax.plot(xs, ys, linewidth=1.3, marker="o", markersize=2.5, color=COLORS[policy], label=label, alpha=0.9)
    ax.axhline(50, color="#B8745F", linestyle="--", linewidth=1.2, label="T1 Deadline = 50 ticks")
    ax.set_xlabel("Release Index (k)")
    ax.set_ylabel("Response Time (ticks)")
    ax.set_title("A. T1 Response Time Across 100 Releases (Medium 68% Util)")
    ax.legend(fontsize=8.5, loc="upper right", frameon=True)

    # Panel B: Host CPU execution-time variability (cpu_exec_us) for constant work_units
    ax = axes[1]
    data_ms = []
    labels = []
    box_colors = []
    for util in UTILS:
        for policy in POLICIES:
            jobs = [r for r in load_csv(raw_dir / f"{util}_{policy}_rep1_jobs.csv") if r["task_name"] == "T1"]
            vals = [float(r["cpu_exec_us"]) / 1000.0 for r in jobs]
            data_ms.append(vals)
            labels.append(f"{util.title()}\n{'RMS' if policy=='rms' else 'Inv'}")
            box_colors.append(COLORS[policy])

    bp = ax.boxplot(data_ms, tick_labels=labels, patch_artist=True, showfliers=True,
                    flierprops={"marker": ".", "markersize": 3, "alpha": 0.4})
    for patch, c in zip(bp["boxes"], box_colors):
        patch.set_facecolor(c)
        patch.set_alpha(0.65)
    ax.set_ylabel("Measured Thread CPU Execution Time (ms)")
    ax.set_title("B. T1 Execution-Time Variability Under Constant Work Units")

    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    args = parser.parse_args()

    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    run_ids = []
    for u in UTILS:
        for p in POLICIES:
            for rep in range(1, 4):
                rid = f"{u}_{p}_rep{rep}"
                if (args.raw_dir / f"{rid}_summary.csv").exists():
                    run_ids.append(rid)

    if not run_ids:
        raise RuntimeError(f"No experiment outputs found in {args.raw_dir}")

    checks = run_correctness_checks(args.raw_dir, run_ids)
    (SUMMARY_DIR / "correctness_checks.json").write_text(json.dumps(checks, indent=2) + "\n")

    run_rows, agg_rows = aggregate_runs(args.raw_dir, run_ids)
    write_csv(SUMMARY_DIR / "run_level_table.csv", run_rows)
    write_csv(SUMMARY_DIR / "aggregated_table.csv", agg_rows)

    setup_plot_style()
    plot_fig1_response_and_jitter(agg_rows, FIG_DIR / "fig1_response_time_and_jitter.png")
    plot_fig2_misses_and_utilization(agg_rows, FIG_DIR / "fig2_deadline_misses_and_utilization.png")
    plot_fig3_preemption_timeline(args.raw_dir, FIG_DIR / "fig3_preemption_timeline.png")
    plot_fig4_distribution_and_variability(args.raw_dir, FIG_DIR / "fig4_response_distribution_and_host_jitter.png")

    print("Correctness Checks:")
    for c in checks["checks"]:
        status = "PASS" if c["passed"] else "FAIL"
        print(f"  [{status}] {c['name']}: {c['detail']}")

    print(f"\nGenerated tables in {SUMMARY_DIR} and 4 figures in {FIG_DIR}.")
    return 0 if checks["all_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
