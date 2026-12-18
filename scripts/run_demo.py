#!/usr/bin/env python3
"""Single-command live demonstration for Wednesday presentation (~5-6 seconds)."""

import os
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl_cache")

import csv
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "build" / "freertos_sched_sim"
DEMO_DIR = ROOT / "results" / "demo"

sys.path.insert(0, str(ROOT / "scripts"))
from analyze_and_plot import extract_intervals, load_csv, setup_plot_style, COLORS, PERIODS

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def run_live_case(policy: str, util: str, horizon_ticks: int, iters_per_tick: int):
    run_id = f"demo_{util}_{policy}"
    cmd = [
        str(BIN),
        "--util", util,
        "--policy", policy,
        "--horizon-ticks", str(horizon_ticks),
        "--iters-per-tick", str(iters_per_tick),
        "--out-dir", str(DEMO_DIR),
        "--run-id", run_id,
    ]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    dt = time.monotonic() - t0
    print(proc.stdout.strip())
    print(f"[Wall-clock elapsed: {dt:.2f}s]\n")
    return run_id


def plot_live_comparison(rms_id: str, inv_id: str, out_path: Path):
    setup_plot_style()
    fig, axes = plt.subplots(2, 1, figsize=(12.5, 7.6), sharex=True)
    lane_y = {"T1": 3, "T2": 2, "T3": 1, "IDLE": 0}
    lane_labels = ["IDLE", "T3 (P=200)", "T2 (P=100)", "T1 (P=50)"]

    for ax, (rid, title) in zip(axes, [
        (rms_id, "Live Run A: Short-Period-First (RMS: T1 > T2 > T3)"),
        (inv_id, "Live Run B: Inverted Priorities (T3 > T2 > T1)"),
    ]):
        trace = load_csv(DEMO_DIR / f"{rid}_trace.csv")
        jobs = load_csv(DEMO_DIR / f"{rid}_jobs.csv")
        start_tick = min(int(j["nominal_release_tick"]) for j in jobs)
        intervals = extract_intervals(trace, start_tick, start_tick + 200)
        for tname, s, dur in intervals:
            ax.barh(lane_y[tname], dur, left=s, height=0.55, color=COLORS[tname], edgecolor="#F8FAFC", linewidth=0.5)
        miss_shown = False
        for j in jobs:
            rel_rel = int(j["nominal_release_tick"]) - start_tick
            if 0 <= rel_rel <= 200 and int(j["deadline_missed"]) == 1:
                dl_rel = int(j["deadline_tick"]) - start_tick
                ax.scatter([dl_rel], [lane_y[j["task_name"]] + 0.34], color="#B8745F", marker="X", s=60, zorder=6,
                           label="Deadline Miss" if not miss_shown else "")
                miss_shown = True
        ax.set_yticks([0, 1, 2, 3])
        ax.set_yticklabels(lane_labels)
        ax.set_ylim(-0.5, 3.6)
        ax.set_title(title)
        if miss_shown:
            ax.legend(loc="upper right", fontsize=8.5)

    axes[1].set_xlabel("Ticks Within First Hyperperiod [0, 200]")
    axes[1].set_xlim(0, 200)
    fig.suptitle("Wednesday Live Demo: FreeRTOS Preemption & Deadline Miss Comparison (Medium 68% Util)",
                 fontsize=12.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    if not BIN.exists():
        print("Building FreeRTOS simulator binary...")
        subprocess.run(["make", "build"], cwd=ROOT, check=True)

    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 72)
    print(" LIVE FREERTOS DEMO — Project 01: Real-Time Task Scheduling & Priority")
    print("=" * 72)

    calib_out = subprocess.check_output([str(BIN), "--calibrate-only"], text=True)
    calib = dict(line.split("=") for line in calib_out.strip().splitlines())
    iters_per_tick = int(calib["iters_per_tick"])
    print(f"Host calibration: {calib['iters_per_us']} iters/us | "
          f"tick={calib['measured_tick_us']} us | iters_per_tick={iters_per_tick}\n")

    # 2000 ticks (~2.5s each => ~5s total) gives 40/20/10 releases live
    rms_id = run_live_case("rms", "medium", 2000, iters_per_tick)
    inv_id = run_live_case("inverted", "medium", 2000, iters_per_tick)

    plot_path = DEMO_DIR / "live_demo_timeline.png"
    plot_live_comparison(rms_id, inv_id, plot_path)
    print(f"Refreshed live Gantt timeline plot: {plot_path}")

    # Open plot in macOS Preview if running interactively
    if sys.platform == "darwin" and os.environ.get("NO_OPEN") != "1":
        subprocess.run(["open", str(plot_path)], check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
