#!/usr/bin/env python3
"""Run all controlled FreeRTOS Project 01 scheduling experiments (18 runs)."""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "build" / "freertos_sched_sim"
RAW_DIR = ROOT / "results" / "raw"
SUMMARY_DIR = ROOT / "results" / "summary"

UTILS = ["low", "medium", "high"]
POLICIES = ["rms", "inverted"]
REPEATS = 3


def calibrate() -> dict:
    proc = subprocess.run(
        [str(BIN), "--calibrate-only"],
        check=True,
        capture_output=True,
        text=True,
    )
    info = {}
    for line in proc.stdout.strip().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k.strip()] = float(v.strip())
    info["iters_per_tick"] = int(round(info["iters_per_tick"]))
    info["platform"] = platform.platform()
    info["machine"] = platform.machine()
    info["processor"] = platform.processor()
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description="Run FreeRTOS Project 01 experiment matrix.")
    parser.add_argument("--horizon-ticks", type=int, default=20000,
                        help="Ticks per run (20000 => 400/200/100 releases for T1/T2/T3)")
    parser.add_argument("--repeats", type=int, default=REPEATS,
                        help="Repeated runs per (util, policy) cell")
    parser.add_argument("--out-dir", type=Path, default=RAW_DIR)
    args = parser.parse_args()

    if not BIN.exists():
        print(f"Binary not found at {BIN}. Run 'make build' first.", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)

    print("Calibrating CPU work units on host...")
    calib = calibrate()
    calib["horizon_ticks"] = args.horizon_ticks
    calib["repeats"] = args.repeats
    print(f"  iters_per_us={calib['iters_per_us']:.2f}, "
          f"measured_tick_us={calib['measured_tick_us']:.2f}, "
          f"iters_per_tick={calib['iters_per_tick']}")

    calib_path = SUMMARY_DIR / "calibration.json"
    calib_path.write_text(json.dumps(calib, indent=2) + "\n")

    total = len(UTILS) * len(POLICIES) * args.repeats
    idx = 0
    t_all = time.monotonic()

    for util in UTILS:
        for policy in POLICIES:
            for rep in range(1, args.repeats + 1):
                idx += 1
                run_id = f"{util}_{policy}_rep{rep}"
                print(f"[{idx}/{total}] Running {run_id} (horizon={args.horizon_ticks} ticks)...",
                      flush=True)
                t0 = time.monotonic()
                cmd = [
                    str(BIN),
                    "--util", util,
                    "--policy", policy,
                    "--horizon-ticks", str(args.horizon_ticks),
                    "--iters-per-tick", str(calib["iters_per_tick"]),
                    "--out-dir", str(args.out_dir),
                    "--run-id", run_id,
                ]
                proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
                dt = time.monotonic() - t0
                # Print summary lines from binary stdout
                for line in proc.stdout.strip().splitlines():
                    if line.startswith("===") or line.startswith("T"):
                        print(f"    {line}")
                print(f"    Completed in {dt:.2f}s", flush=True)

    print(f"\nAll {total} runs finished in {time.monotonic() - t_all:.1f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
