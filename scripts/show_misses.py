#!/usr/bin/env python3
"""Explain one simulator run: theory (RTA) next to what FreeRTOS actually measured.

Usage:
    python3 scripts/show_misses.py <run_id> [--dir results/cli_runs]

Reads <dir>/<run_id>_jobs.csv and <run_id>_summary.csv written by
build/freertos_sched_sim and prints:
  1. the parameters the run used,
  2. the ideal response-time analysis (same formula as app/analysis.py),
  3. the critical-instant explanation (who T_i waits for),
  4. every job that missed its deadline, with release/completion/deadline ticks.
"""

import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ("T1", "T2", "T3")


def load(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def rta(tasks: list[dict]) -> dict:
    """Classic fixed-priority RTA: R = C + sum(ceil(R/Tj) * Cj) over higher-priority j.

    Higher number = higher priority (FreeRTOS convention). Returns {name: R or None}.
    """
    prios = [t["prio"] for t in tasks]
    if len(set(prios)) != len(prios):
        return {t["name"]: None for t in tasks}
    out = {}
    for t in tasks:
        higher = [o for o in tasks if o["prio"] > t["prio"]]
        r = t["c"]
        for _ in range(1000):
            nxt = t["c"] + sum(math.ceil(r / o["period"]) * o["c"] for o in higher)
            if nxt == r:
                break
            r = nxt
            if r > 100 * t["period"]:
                break
        out[t["name"]] = r
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_id")
    ap.add_argument("--dir", type=Path, default=ROOT / "results" / "cli_runs")
    args = ap.parse_args()

    jobs_path = args.dir / f"{args.run_id}_jobs.csv"
    summary_path = args.dir / f"{args.run_id}_summary.csv"
    if not jobs_path.exists() or not summary_path.exists():
        print(f"No run '{args.run_id}' in {args.dir}", file=sys.stderr)
        return 1

    summary = {row["task_name"]: row for row in load(summary_path)}
    jobs = load(jobs_path)

    tasks = [
        {
            "name": name,
            "period": int(summary[name]["period_ticks"]),
            "c": int(summary[name]["target_exec_ticks"]),
            "prio": int(summary[name]["priority"]),
        }
        for name in TASKS
    ]

    print("\nParameters used (higher prio number runs first):")
    for t in tasks:
        print(f"  {t['name']}: period T={t['period']:>4}  exec C={t['c']:>4}  prio={t['prio']}  "
              f"U={t['c'] / t['period'] * 100:5.1f}%")
    total_u = sum(t["c"] / t["period"] for t in tasks) * 100
    print(f"  total utilization = {total_u:.1f}%  (RMS bound for 3 tasks = 77.98%)")

    print("\nTheory vs measured:")
    print(f"  {'Task':<4} {'R* (RTA)':>9} {'D':>5} {'RTA says':>9} | {'misses':>8} {'max R':>6}")
    predicted = rta(tasks)
    for t in tasks:
        r = predicted[t["name"]]
        row = summary[t["name"]]
        verdict = "n/a" if r is None else ("PASS" if r <= t["period"] else "MISS")
        r_text = "tied" if r is None else str(r)
        print(f"  {t['name']:<4} {r_text:>9} {t['period']:>5} {verdict:>9} | "
              f"{row['misses']:>3}/{row['releases']:<4} {row['max_resp_ticks']:>6}")

    print("\nCritical instant, first pass (one job of each higher-priority task; R* above adds their re-releases):")
    for t in tasks:
        higher = [o for o in tasks if o["prio"] > t["prio"]]
        wait = sum(o["c"] for o in higher)
        who = " + ".join(o["name"] for o in higher) or "nobody"
        finish = wait + t["c"]
        mark = "> D, misses" if finish > t["period"] else "<= D"
        print(f"  {t['name']} waits for {who} ({wait} t) then runs {t['c']} t -> {finish} t  {mark} (D={t['period']})")

    missed = [j for j in jobs if j["deadline_missed"] == "1"]
    print(f"\nMissed jobs: {len(missed)} of {len(jobs)}")
    if missed:
        print(f"  {'Task':<4} {'job':>4} {'release':>8} {'start':>6} {'done':>6} {'deadline':>9} {'late by':>8}")
        for j in sorted(missed, key=lambda r: int(r["nominal_release_tick"])):
            late = int(j["completion_tick"]) - int(j["deadline_tick"])
            print(f"  {j['task_name']:<4} {j['job_idx']:>4} {j['nominal_release_tick']:>8} "
                  f"{j['actual_start_tick']:>6} {j['completion_tick']:>6} {j['deadline_tick']:>9} {late:>8}")
    print("\nRule: deadline = release + period; missed if completion_tick > deadline_tick (src/main.c).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
