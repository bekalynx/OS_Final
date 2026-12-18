"""pandas/numpy analysis of simulation runs: metrics, ideal RTA, repeat statistics, insights."""
from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import store

RMS_BOUND = 3 * (2 ** (1 / 3) - 1)          # 0.7798 for n = 3 tasks


# -- loading ---------------------------------------------------------------
@dataclass
class RunData:
    id: str
    meta: dict
    jobs: pd.DataFrame
    summary: pd.DataFrame
    dir: Path
    _trace_cache: dict = field(default_factory=dict)

    @property
    def scenarios(self) -> list[str]:
        return [s["name"] for s in self.meta["scenarios"]]

    def trace(self, file_id: str) -> pd.DataFrame | None:
        if file_id not in self._trace_cache:
            hits = list((self.dir / "raw").glob(f"*_trace.csv"))
            frames = []
            for f in hits:
                df = pd.read_csv(f)
                if "run_id" in df and (df["run_id"] == file_id).any():
                    frames.append(df[df["run_id"] == file_id])
            self._trace_cache[file_id] = pd.concat(frames, ignore_index=True) if frames else None
        return self._trace_cache[file_id]

    def file_id(self, scenario: str, rep: int) -> str | None:
        for s in self.meta["scenarios"]:
            if s["name"] == scenario:
                for r in s["runs"]:
                    if r["rep"] == rep:
                        return r["file_id"]
        return None

    def scenario_meta(self, name: str) -> dict:
        return next(s for s in self.meta["scenarios"] if s["name"] == name)


def _read_all(raw: Path, suffix: str) -> pd.DataFrame:
    frames = [pd.read_csv(f) for f in sorted(raw.glob(f"*_{suffix}.csv"))]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load_run(run_id: str) -> RunData:
    d = store.run_dir(run_id)
    meta = store.load_meta(run_id)
    raw = d / "raw"
    jobs = _read_all(raw, "jobs")
    summary = _read_all(raw, "summary")
    if jobs.empty:
        raise ValueError("This run has no job records")

    lookup = {r["file_id"]: (s["name"], r["rep"]) for s in meta["scenarios"] for r in s["runs"]}
    jobs = jobs[jobs["run_id"].isin(lookup)].copy()
    jobs["scenario"] = jobs["run_id"].map(lambda r: lookup[r][0])
    jobs["rep"] = jobs["run_id"].map(lambda r: lookup[r][1])
    start = jobs.groupby("run_id")["nominal_release_tick"].transform("min")
    jobs["task"] = jobs["task_name"]
    jobs["period"] = jobs["period_ticks"]
    jobs["prio"] = jobs["priority"]
    jobs["exec"] = jobs["target_exec_ticks"]
    jobs["rel"] = jobs["nominal_release_tick"] - start
    jobs["start"] = jobs["actual_start_tick"] - start
    jobs["comp"] = jobs["completion_tick"] - start
    jobs["deadline"] = jobs["deadline_tick"] - start
    jobs["resp"] = jobs["response_ticks"]
    jobs["missed"] = jobs["deadline_missed"].astype(int) == 1
    jobs["slack"] = jobs["deadline"] - jobs["comp"]
    jobs["slack_ratio"] = jobs["slack"] / jobs["period"]
    jobs["r_over_d"] = jobs["resp"] / jobs["period"]
    jobs["cpu_ms"] = jobs["cpu_exec_us"] / 1000.0
    jobs["start_tick0"] = start
    order = {n: i for i, n in enumerate(C.TASK_NAMES)}
    jobs = jobs.sort_values(["scenario", "rep", "rel", "task"],
                            key=lambda s: s.map(order) if s.name == "task" else s).reset_index(drop=True)
    if not summary.empty:
        summary = summary[summary["run_id"].isin(lookup)].copy()
        summary["scenario"] = summary["run_id"].map(lambda r: lookup[r][0])
        summary["rep"] = summary["run_id"].map(lambda r: lookup[r][1])
    return RunData(run_id, meta, jobs, summary, d)


# -- theory ------------------------------------------------------------------
def rta(periods: list[int], execs: list[int], prios: list[int]) -> list[dict]:
    """Ideal fixed-priority response-time analysis (implicit deadlines, no overhead).

    R_i = C_i + sum_{j in hp(i)} ceil(R_i / T_j) * C_j.  Equal priorities share the CPU by
    time slicing, which the recurrence does not model, so those tasks return applicable=False.
    """
    out = []
    for i in range(len(periods)):
        tie = sum(1 for j in range(len(periods)) if j != i and prios[j] == prios[i]) > 0
        if tie:
            out.append({"R": None, "ok": None, "applicable": False})
            continue
        hp = [j for j in range(len(periods)) if prios[j] > prios[i]]
        r = execs[i]
        for _ in range(1000):
            nxt = execs[i] + sum(math.ceil(r / periods[j]) * execs[j] for j in hp)
            if nxt == r or nxt > 20 * periods[i]:
                r = nxt
                break
            r = nxt
        diverged = r > 20 * periods[i]
        out.append({"R": None if diverged else r, "ok": (not diverged) and r <= periods[i],
                    "applicable": True})
    return out


def _pct(a: np.ndarray, q: float) -> float:
    return float(np.percentile(a, q, method="inverted_cdf")) if len(a) else float("nan")


def _f(x, nd=3):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


# -- metrics --------------------------------------------------------------------
def task_metrics(run: RunData) -> list[dict]:
    rows = []
    jobs = run.jobs
    for scen in run.meta["scenarios"]:
        sj = jobs[jobs["scenario"] == scen["name"]]
        th = rta(scen["p"], scen["c"], scen["prio"])
        for ti, tname in enumerate(C.TASK_NAMES):
            tj = sj[sj["task"] == tname]
            if tj.empty:
                continue
            resp = tj["resp"].to_numpy(dtype=float)
            per_rep = tj.groupby("rep")["missed"].agg(["sum", "count"])
            rates = (per_rep["sum"] / per_rep["count"]).to_numpy()
            cpu_ratio = None
            if not run.summary.empty and "measured_tick_us" in run.summary:
                tick_us = float(run.summary["measured_tick_us"].median())
                cpu_ratio = (tj["cpu_exec_us"] / (tj["exec"] * tick_us)).to_numpy()
            rows.append({
                "scenario": scen["name"], "task": tname,
                "period": int(tj["period"].iloc[0]), "exec": int(tj["exec"].iloc[0]),
                "prio": int(tj["prio"].iloc[0]),
                "releases": int(len(tj)), "misses": int(tj["missed"].sum()),
                "miss_rate": _f(tj["missed"].mean(), 4),
                "miss_rate_std": _f(rates.std(), 4) if len(rates) > 1 else 0.0,
                "miss_count_per_rep": [int(x) for x in per_rep["sum"].tolist()],
                "min_r": _f(resp.min(), 2), "mean_r": _f(resp.mean(), 2),
                "median_r": _f(np.median(resp), 2), "p95_r": _f(_pct(resp, 95), 2),
                "p99_r": _f(_pct(resp, 99), 2), "max_r": _f(resp.max(), 2),
                "std_r": _f(resp.std(), 2), "jitter_range": _f(resp.max() - resp.min(), 2),
                "mean_slack": _f(tj["slack"].mean(), 2), "min_slack": _f(tj["slack"].min(), 2),
                "mean_r_over_d": _f(tj["r_over_d"].mean(), 3), "max_r_over_d": _f(tj["r_over_d"].max(), 3),
                "mean_lateness": _f(tj["release_lateness_ticks"].mean(), 2),
                "cpu_ms_mean": _f(tj["cpu_ms"].mean(), 2), "cpu_ms_std": _f(tj["cpu_ms"].std(ddof=0), 2),
                "cpu_ratio_mean": _f(cpu_ratio.mean(), 3) if cpu_ratio is not None else None,
                "cpu_ratio_std": _f(cpu_ratio.std(), 3) if cpu_ratio is not None else None,
                "rta_R": th[ti]["R"], "rta_ok": th[ti]["ok"], "rta_applicable": th[ti]["applicable"],
            })
    return rows


def scenario_metrics(run: RunData, tasks: list[dict]) -> list[dict]:
    out = []
    for scen in run.meta["scenarios"]:
        sj = run.jobs[run.jobs["scenario"] == scen["name"]]
        ss = run.summary[run.summary["scenario"] == scen["name"]] if not run.summary.empty else run.summary
        busy = None
        if not ss.empty and "measured_busy_util" in ss:
            busy = float(ss.groupby("run_id")["measured_busy_util"].first().mean())
        dropped = int(ss.groupby("run_id")["dropped_trace_events"].first().sum()) \
            if not ss.empty and "dropped_trace_events" in ss else 0
        tk = [t for t in tasks if t["scenario"] == scen["name"]]
        rta_apps = [t for t in tk if t["rta_applicable"]]
        sched = None
        if rta_apps and len(rta_apps) == len(tk):
            sched = all(t["rta_ok"] for t in rta_apps)
        util = sum(c / p for c, p in zip(scen["c"], scen["p"]))
        out.append({
            "name": scen["name"], "p": scen["p"], "c": scen["c"], "prio": scen["prio"],
            "horizon": scen["horizon"], "repeats": len(scen["runs"]),
            "utilization": _f(util, 4), "bound": _f(RMS_BOUND, 4),
            "hyperperiod": math.lcm(*scen["p"]),
            "measured_busy": _f(busy, 4), "overhead_pp": _f((busy - util) * 100, 2) if busy is not None else None,
            "jobs": int(len(sj)), "misses": int(sj["missed"].sum()),
            "miss_rate": _f(sj["missed"].mean(), 4) if len(sj) else 0.0,
            "rta_schedulable": sched, "dropped_events": dropped,
        })
    return out


def _ratio_pct(x) -> str:
    return f"{x * 100:.1f}%"


def make_insights(run: RunData, scen: list[dict], tasks: list[dict]) -> list[dict]:
    ins: list[dict] = []
    for s in scen:
        tk = [t for t in tasks if t["scenario"] == s["name"]]
        missing = [t for t in tk if t["misses"] > 0]
        if missing:
            worst = max(missing, key=lambda t: t["miss_rate"])
            parts = ", ".join(f"{t['task']} {t['misses']}/{t['releases']}" for t in missing)
            text = (f"Missed deadlines: {parts} ({_ratio_pct(s['miss_rate'])} of {s['jobs']} jobs). "
                    f"Worst task {worst['task']} (prio {worst['prio']}) reached R/D up to {worst['max_r_over_d']:.2f}.")
            if worst["rta_applicable"]:
                if worst["rta_ok"] is False:
                    r = worst["rta_R"]
                    text += (f" Ideal RTA agrees: R*({worst['task']}) = {r if r is not None else '∞'} "
                             f"> D = {worst['period']}.")
                else:
                    text += (f" Ideal RTA predicts it is schedulable (R* = {worst['rta_R']} ≤ D = {worst['period']}), "
                             f"so the miss comes from host overhead/jitter, not from the priority assignment.")
            elif not worst["rta_applicable"]:
                text += " Priorities are tied, so time slicing decides who runs; ideal RTA does not apply."
            level = "critical" if s["miss_rate"] >= 0.1 else "warning"
            ins.append({"level": level, "scenario": s["name"], "title": f"{s['name']}: deadlines missed", "text": text})
        else:
            tight = min(tk, key=lambda t: t["min_slack"]) if tk else None
            extra = f" Tightest slack: {tight['task']} with {tight['min_slack']:.0f} ticks." if tight else ""
            ins.append({"level": "good", "scenario": s["name"],
                        "title": f"{s['name']}: all deadlines met",
                        "text": f"All {s['jobs']} jobs finished before their deadline.{extra}"})
            for t in tk:
                if t["rta_applicable"] and t["rta_ok"] is False:
                    ins.append({"level": "info", "scenario": s["name"],
                                "title": f"{s['name']}: RTA pessimistic for {t['task']}",
                                "text": f"RTA bounds {t['task']} at R* = {t['rta_R']} > D = {t['period']}, but no miss "
                                        f"appeared in {t['releases']} jobs. The critical instant may not recur within "
                                        f"the horizon ({s['horizon']} < hyperperiod {s['hyperperiod']})."
                                        if s["horizon"] < s["hyperperiod"] else
                                        f"RTA bounds {t['task']} at R* = {t['rta_R']} > D = {t['period']}, but no miss was observed."})
        if s["overhead_pp"] is not None and abs(s["overhead_pp"]) >= 5:
            ins.append({"level": "info", "scenario": s["name"], "title": f"{s['name']}: host overhead",
                        "text": f"Measured CPU busy time is {_ratio_pct(s['measured_busy'])} against "
                                f"{_ratio_pct(s['utilization'])} theoretical ({s['overhead_pp']:+.1f} pp). Scheduler ticks, "
                                f"context switches and calibration error consume time RTA does not model."})
        if s["dropped_events"]:
            ins.append({"level": "warning", "scenario": s["name"], "title": f"{s['name']}: trace buffer overflow",
                        "text": f"{s['dropped_events']} context-switch events were dropped; the timeline may have gaps."})
        noisy = [t for t in tk if len(t["miss_count_per_rep"]) > 1 and len(set(t["miss_count_per_rep"])) > 1]
        if noisy:
            parts = "; ".join(f"{t['task']}: {t['miss_count_per_rep']}" for t in noisy)
            ins.append({"level": "info", "scenario": s["name"], "title": f"{s['name']}: repeats disagree",
                        "text": f"Miss counts differ between repeats ({parts}). The system sits near its "
                                f"schedulability boundary, where host timing noise flips outcomes."})

    # compare scenarios that differ only in priorities
    seen = 0
    for i, a in enumerate(scen):
        for b in scen[i + 1:]:
            if a["p"] == b["p"] and a["c"] == b["c"] and a["horizon"] == b["horizon"] and a["prio"] != b["prio"] and seen < 6:
                seen += 1
                d = b["miss_rate"] - a["miss_rate"]
                if abs(d) < 1e-9:
                    txt = f"Both give the same miss rate ({_ratio_pct(a['miss_rate'])})."
                    lvl = "info"
                else:
                    lo, hi = (a, b) if d > 0 else (b, a)
                    txt = (f"Priorities {lo['prio']} → {hi['prio']} change the miss rate from "
                           f"{_ratio_pct(lo['miss_rate'])} to {_ratio_pct(hi['miss_rate'])} "
                           f"({lo['misses']} → {hi['misses']} misses) with identical workload.")
                    lvl = "warning"
                ins.append({"level": lvl, "scenario": None, "title": f"Priority effect: {a['name']} vs {b['name']}", "text": txt})
    order = {"critical": 0, "warning": 1, "info": 2, "good": 3}
    return sorted(ins, key=lambda x: order[x["level"]])


def compute_report(run_id: str, refresh: bool = False) -> dict:
    cache = store.run_dir(run_id) / "report.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    run = load_run(run_id)
    tasks = task_metrics(run)
    scen = scenario_metrics(run, tasks)
    jobs = run.jobs
    worst = max(scen, key=lambda s: s["miss_rate"]) if scen else None
    busy = [s["measured_busy"] for s in scen if s["measured_busy"] is not None]
    report = {
        "run_id": run_id, "title": run.meta.get("title"), "created": run.meta.get("created"),
        "source": run.meta.get("source"),
        "kpis": {
            "scenarios": len(scen), "runs": int(jobs["run_id"].nunique()), "jobs": int(len(jobs)),
            "misses": int(jobs["missed"].sum()), "miss_rate": _f(jobs["missed"].mean(), 4),
            "worst_scenario": worst["name"] if worst else None,
            "worst_miss_rate": worst["miss_rate"] if worst else None,
            "max_r_over_d": _f(jobs["r_over_d"].max(), 3),
            "mean_busy": _f(float(np.mean(busy)), 4) if busy else None,
            "scenarios_clean": sum(1 for s in scen if s["misses"] == 0),
        },
        "scenarios": scen, "tasks": tasks, "insights": make_insights(run, scen, tasks),
        "host": run.meta.get("host", {}),
    }
    cache.write_text(json.dumps(report))
    return report


# -- trace -> CPU intervals -------------------------------------------------------
def intervals(run: RunData, scenario: str, rep: int) -> pd.DataFrame | None:
    fid = run.file_id(scenario, rep)
    tr = run.trace(fid) if fid else None
    if tr is None or tr.empty:
        return None
    start = int(run.jobs.loc[run.jobs["run_id"] == fid, "start_tick0"].iloc[0])
    rows, cur, t0 = [], None, None
    for tick, name, ev in zip(tr["tick"], tr["task_name"], tr["event"]):
        t = int(tick) - start
        if ev == "SWITCH_IN":
            cur, t0 = name, t
        elif ev == "SWITCH_OUT" and cur == name and t0 is not None:
            if t > t0 and name in ("T1", "T2", "T3", "IDLE"):
                rows.append((name, t0, t))
            cur, t0 = None, None
    return pd.DataFrame(rows, columns=["task", "start", "end"])


# -- exports ----------------------------------------------------------------------------
JOB_EXPORT_COLS = ["scenario", "rep", "run_id", "task", "job_idx", "period", "prio", "exec", "rel", "start",
                   "comp", "deadline", "resp", "slack", "r_over_d", "missed", "release_lateness_ticks", "cpu_ms"]


def metrics_csv(report: dict) -> str:
    df = pd.DataFrame(report["tasks"]).drop(columns=["miss_count_per_rep"])
    return df.to_csv(index=False)


RAW_JOB_COLS = ["run_id", "policy", "util_label", "task_name", "task_id", "period_ticks", "priority",
                "target_exec_ticks", "work_units", "job_idx", "nominal_release_tick", "actual_start_tick",
                "completion_tick", "deadline_tick", "response_ticks", "release_lateness_ticks", "deadline_missed",
                "actual_start_us", "completion_us", "response_us", "cpu_exec_us"]


def jobs_csv(run: RunData) -> str:
    """Original simulator schema + scenario/rep/slack/R-over-D, so the file can be re-imported."""
    df = run.jobs[[c for c in RAW_JOB_COLS if c in run.jobs.columns] + ["scenario", "rep"]].copy()
    df["slack_ticks"] = run.jobs["slack"]
    df["r_over_d"] = run.jobs["r_over_d"].round(4)
    return df.to_csv(index=False)


def report_md(report: dict) -> str:
    k = report["kpis"]
    out = [f"# {report.get('title') or report['run_id']}", "",
           f"- Scenarios: {k['scenarios']}  ·  runs: {k['runs']}  ·  jobs: {k['jobs']}",
           f"- Deadline misses: {k['misses']} ({(k['miss_rate'] or 0) * 100:.2f}%)",
           f"- Worst scenario: {k['worst_scenario']} ({(k['worst_miss_rate'] or 0) * 100:.1f}% missed)", "",
           "## Findings", ""]
    out += [f"- **{i['title']}**: {i['text']}" for i in report["insights"]]
    out += ["", "## Per-task metrics", "",
            "| Scenario | Task | Prio | Rel. | Miss | Miss % | Mean R | P95 R | Max R | Jitter | R* (RTA) |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in report["tasks"]:
        out.append(f"| {t['scenario']} | {t['task']} | {t['prio']} | {t['releases']} | {t['misses']} | "
                   f"{(t['miss_rate'] or 0) * 100:.1f} | {t['mean_r']} | {t['p95_r']} | {t['max_r']} | "
                   f"{t['jitter_range']} | {t['rta_R'] if t['rta_applicable'] else 'n/a'} |")
    return "\n".join(out) + "\n"
