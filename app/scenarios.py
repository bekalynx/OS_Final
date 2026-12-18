"""Scenario model: validation, CSV parsing (wide + long format), variants, ETA."""
from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field

from . import config as C

L = C.LIMITS
UTIL_PRESETS = {"low": (6, 12, 22), "medium": (12, 24, 40), "high": (16, 30, 60)}
POLICIES = ("rms", "inverted", "equal")

HEADER_ALIASES: dict[str, str] = {}
for _k in ("name", "scenario", "label", "id", "run", "run_id"):
    HEADER_ALIASES[_k] = "name"
for _i in (1, 2, 3):
    for _a in (f"p{_i}", f"period{_i}", f"t{_i}_period", f"period_t{_i}", f"t{_i}_p"):
        HEADER_ALIASES[_a] = f"p{_i}"
    for _a in (f"c{_i}", f"exec{_i}", f"t{_i}_exec", f"exec_t{_i}", f"wcet{_i}", f"t{_i}_c", f"t{_i}_wcet"):
        HEADER_ALIASES[_a] = f"c{_i}"
    for _a in (f"prio{_i}", f"priority{_i}", f"t{_i}_prio", f"t{_i}_priority", f"priority_t{_i}"):
        HEADER_ALIASES[_a] = f"prio{_i}"
for _k in ("horizon", "horizon_ticks", "ticks", "duration"):
    HEADER_ALIASES[_k] = "horizon"
for _k in ("repeats", "reps", "repeat", "runs", "repetitions"):
    HEADER_ALIASES[_k] = "repeats"
for _k in ("policy", "priority_order", "order"):
    HEADER_ALIASES[_k] = "policy"
for _k in ("util", "utilization", "load"):
    HEADER_ALIASES[_k] = "util"
for _k in ("task", "task_name"):
    HEADER_ALIASES[_k] = "task"
for _k in ("period", "period_ticks", "t"):
    HEADER_ALIASES[_k] = "period"
for _k in ("exec", "exec_ticks", "c", "wcet", "execution"):
    HEADER_ALIASES[_k] = "exec"
for _k in ("priority", "prio"):
    HEADER_ALIASES[_k] = "prio"

TEMPLATE_CSV = (
    "name,p1,p2,p3,c1,c2,c3,prio1,prio2,prio3,horizon,repeats\n"
    "medium-rms,50,100,200,12,24,40,4,3,2,1000,2\n"
    "medium-inverted,50,100,200,12,24,40,2,3,4,1000,2\n"
)


@dataclass
class Scenario:
    name: str
    p: list[int]
    c: list[int]
    prio: list[int]
    horizon: int = 1000
    repeats: int = 1
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        u = self.utilization
        return {"name": self.name, "p": self.p, "c": self.c, "prio": self.prio,
                "horizon": self.horizon, "repeats": self.repeats,
                "utilization": round(u, 4), "hyperperiod": self.hyperperiod,
                "warnings": self.warnings, "slug": self.slug}

    @property
    def utilization(self) -> float:
        return sum(c / p for c, p in zip(self.c, self.p))

    @property
    def hyperperiod(self) -> int:
        return math.lcm(*self.p)

    @property
    def releases(self) -> int:
        return sum(max(1, self.horizon // p) for p in self.p)

    @property
    def slug(self) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "-", self.name).strip("-").lower()[:40] or "scenario"


def policy_priorities(policy: str, periods: list[int]) -> list[int]:
    """RMS: shortest period -> highest priority. Inverted: the opposite."""
    if policy == "equal":
        return [3, 3, 3]
    order = sorted(range(len(periods)), key=lambda i: (periods[i], i))   # shortest period first
    levels = [4, 3, 2] if policy == "rms" else [2, 3, 4]
    prio = [0] * len(periods)
    for rank, idx in enumerate(order):
        prio[idx] = levels[rank]
    return prio


def _to_int(value, field_name: str, lo: int, hi: int) -> int:
    if value is None or str(value).strip() == "":
        raise ValueError(f"{field_name} is empty")
    try:
        f = float(str(value).strip())
    except ValueError:
        raise ValueError(f"{field_name} = '{value}' is not a number") from None
    if f != int(f):
        raise ValueError(f"{field_name} = {value} must be a whole number of ticks")
    v = int(f)
    if not lo <= v <= hi:
        raise ValueError(f"{field_name} = {v} is outside {lo}..{hi}")
    return v


def build_scenario(raw: dict, default_name: str = "scenario") -> Scenario:
    """Validate one scenario from a loose dict. Raises ValueError with a readable message."""
    name = str(raw.get("name") or default_name).strip()[:60] or default_name
    util = str(raw.get("util") or "").strip().lower()
    if util and util not in UTIL_PRESETS:
        raise ValueError(f"util = '{util}' must be low, medium or high")

    p = [_to_int(raw.get(f"p{i}", (50, 100, 200)[i - 1]), f"p{i}", *L["period"]) for i in (1, 2, 3)]
    c = []
    for i in (1, 2, 3):
        v = raw.get(f"c{i}")
        if (v is None or str(v).strip() == "") and util:
            v = UTIL_PRESETS[util][i - 1]
        if v is None or str(v).strip() == "":
            v = UTIL_PRESETS["medium"][i - 1]
        c.append(_to_int(v, f"c{i}", *L["exec"]))
    for i in range(3):
        if c[i] > p[i]:
            raise ValueError(f"c{i+1} = {c[i]} exceeds its period p{i+1} = {p[i]}")

    policy = str(raw.get("policy") or "").strip().lower()
    if policy and policy not in POLICIES + ("custom",):
        raise ValueError(f"policy = '{policy}' must be rms, inverted, equal or custom")
    explicit = [raw.get(f"prio{i}") for i in (1, 2, 3)]
    if all(v is None or str(v).strip() == "" for v in explicit):
        prio = policy_priorities(policy if policy in POLICIES else "rms", p)
    else:
        defaults = policy_priorities("rms", p)
        prio = [_to_int(v if (v is not None and str(v).strip() != "") else defaults[i],
                        f"prio{i+1}", *L["priority"]) for i, v in enumerate(explicit)]

    horizon = _to_int(raw.get("horizon", 1000) or 1000, "horizon", *L["horizon"])
    repeats = _to_int(raw.get("repeats", 1) or 1, "repeats", *L["repeats"])

    sc = Scenario(name, p, c, prio, horizon, repeats)
    if sc.releases > C.MAX_JOB_RECORDS:
        raise ValueError(f"{sc.releases} job releases exceed the simulator buffer of "
                         f"{C.MAX_JOB_RECORDS}; shorten the horizon or lengthen a period")
    if sc.utilization > 1.0:
        sc.warnings.append(f"Overload: utilization {sc.utilization:.0%} > 100%; misses are unavoidable")
    elif sc.utilization > 0.7798:
        sc.warnings.append(f"Utilization {sc.utilization:.1%} exceeds the RMS bound 77.98%; not guaranteed schedulable")
    if horizon < sc.hyperperiod:
        sc.warnings.append(f"Horizon {horizon} < hyperperiod {sc.hyperperiod}; not every release pattern is covered")
    if len(set(prio)) < 3:
        sc.warnings.append("Equal priorities: tasks share the CPU by time slicing; ideal RTA does not apply")
    return sc


# -- CSV -----------------------------------------------------------------
def _norm_header(h: str) -> str:
    key = re.sub(r"[\s\-]+", "_", (h or "").strip().lower().lstrip("﻿"))
    return HEADER_ALIASES.get(key, key)


def parse_scenario_csv(text: str) -> tuple[list[Scenario], list[dict]]:
    """Return (valid scenarios, row errors). Accepts wide (p1..c3..) or long (task rows) layouts."""
    errors: list[dict] = []
    text = text.lstrip("﻿")
    lines = [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    if not lines:
        return [], [{"row": 0, "message": "The file is empty"}]
    try:
        dialect = csv.Sniffer().sniff(lines[0], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO("\n".join(lines)), dialect=dialect)
    fields = [_norm_header(h) for h in (reader.fieldnames or [])]
    rows = [{_norm_header(k): v for k, v in r.items() if k is not None} for r in reader]
    if len(rows) > 200:
        return [], [{"row": 0, "message": "More than 200 rows; split the file"}]

    out: list[Scenario] = []
    long_format = "task" in fields and "period" in fields
    if long_format:
        groups: dict[str, dict[int, dict]] = {}
        for n, r in enumerate(rows, start=2):
            name = (r.get("name") or "scenario").strip() or "scenario"
            task = re.sub(r"\D", "", r.get("task") or "")
            if task not in ("1", "2", "3"):
                errors.append({"row": n, "message": f"task '{r.get('task')}' must be T1, T2 or T3"})
                continue
            g = groups.setdefault(name, {})
            g[int(task)] = {"p": r.get("period"), "c": r.get("exec"), "prio": r.get("prio"),
                            "horizon": r.get("horizon"), "repeats": r.get("repeats"),
                            "util": r.get("util"), "policy": r.get("policy"), "_row": n}
        for name, tasks in groups.items():
            row_no = min(t["_row"] for t in tasks.values())
            if sorted(tasks) != [1, 2, 3]:
                errors.append({"row": row_no, "message": f"'{name}' needs exactly tasks T1, T2 and T3"})
                continue
            raw = {"name": name}
            for i in (1, 2, 3):
                raw[f"p{i}"], raw[f"c{i}"], raw[f"prio{i}"] = tasks[i]["p"], tasks[i]["c"], tasks[i]["prio"]
            for key in ("horizon", "repeats", "util", "policy"):
                raw[key] = next((t[key] for t in tasks.values() if t.get(key)), None)
            try:
                out.append(build_scenario(raw))
            except ValueError as exc:
                errors.append({"row": row_no, "message": f"{name}: {exc}"})
    else:
        if not any(f in fields for f in ("p1", "c1", "util", "policy")):
            return [], [{"row": 1, "message": "No recognised columns. Expected: name,p1,p2,p3,c1,c2,c3,"
                                              "prio1,prio2,prio3,horizon,repeats (or long format: "
                                              "name,task,period,exec,priority). Use the template."}]
        for n, r in enumerate(rows, start=2):
            if not any((v or "").strip() for v in r.values()):
                continue
            try:
                out.append(build_scenario(r, default_name=f"row-{n - 1}"))
            except ValueError as exc:
                errors.append({"row": n, "message": str(exc)})
    return out, errors


def expand_variants(scenarios: list[Scenario], variants: list[str]) -> list[Scenario]:
    """'as_entered' keeps the priorities; rms/inverted/equal add re-prioritised copies."""
    variants = [v for v in variants if v in ("as_entered",) + POLICIES] or ["as_entered"]
    out: list[Scenario] = []
    used: set[str] = set()
    for sc in scenarios:
        for v in variants:
            if v == "as_entered":
                prio, name = sc.prio, sc.name
            else:
                prio = policy_priorities(v, sc.p)
                name = f"{sc.name} · {v}"
            if v != "as_entered" and prio == sc.prio and "as_entered" in variants:
                continue                                  # identical to the entered priorities
            base, k = name, 2
            while name in used:
                name, k = f"{base} ({k})", k + 1
            used.add(name)
            copy = Scenario(name, list(sc.p), list(sc.c), list(prio), sc.horizon, sc.repeats)
            copy.warnings = [w for w in build_scenario(
                {"name": name, **{f"p{i+1}": sc.p[i] for i in range(3)},
                 **{f"c{i+1}": sc.c[i] for i in range(3)},
                 **{f"prio{i+1}": prio[i] for i in range(3)},
                 "horizon": sc.horizon, "repeats": sc.repeats}).warnings]
            out.append(copy)
    return out


def estimate_seconds(scenarios: list[Scenario], tick_us: float = C.DEFAULT_TICK_US) -> float:
    """Wall-clock estimate: ~0.9 s start-up (warm-up + calibration) + horizon * tick per run."""
    return sum(sc.repeats * (0.9 + (sc.horizon + C.START_TICK) * tick_us / 1e6) for sc in scenarios)


def total_runs(scenarios: list[Scenario]) -> int:
    return sum(sc.repeats for sc in scenarios)


# -- ready-made CSVs -----------------------------------------------------
SAMPLES = {
    "rms_vs_inverted": {
        "title": "RMS vs inverted priorities",
        "desc": "Medium load (68%) under rate-monotonic and reversed priorities. The classic demo.",
        "csv": "name,p1,p2,p3,c1,c2,c3,prio1,prio2,prio3,horizon,repeats\n"
               "medium-rms,50,100,200,12,24,40,4,3,2,1000,2\n"
               "medium-inverted,50,100,200,12,24,40,2,3,4,1000,2\n",
    },
    "utilization_sweep": {
        "title": "Utilization sweep (35 / 68 / 92 %)",
        "desc": "Project grid: low, medium and high load x RMS and inverted, 2 repeats each.",
        "csv": "name,util,policy,p1,p2,p3,horizon,repeats\n"
               + "".join(f"{u}-{p},{u},{p},50,100,200,2000,2\n"
                         for u in ("low", "medium", "high") for p in ("rms", "inverted")),
    },
    "t1_period_45": {
        "title": "Screenshot case: T1 period 45",
        "desc": "Odd period (hyperperiod 1800). T1 gets the lowest priority and misses 3 of 8 deadlines.",
        "csv": "name,p1,p2,p3,c1,c2,c3,prio1,prio2,prio3,horizon,repeats\n"
               "t1-lowest-prio,45,100,200,12,24,40,1,4,3,400,3\n"
               "t1-rms,45,100,200,12,24,40,4,3,2,400,3\n"
               "t1-lighter,45,100,200,5,24,40,1,4,3,400,3\n",
    },
    "overload_stress": {
        "title": "Overload stress test",
        "desc": "Utilization above 100%: misses cannot be avoided. Shows which task suffers under RMS.",
        "csv": "name,p1,p2,p3,c1,c2,c3,policy,horizon,repeats\n"
               "overload-rms,30,60,100,15,25,40,rms,1200,2\n"
               "overload-inverted,30,60,100,15,25,40,inverted,1200,2\n",
    },
    "long_format_example": {
        "title": "Long format (one row per task)",
        "desc": "Same data as two scenarios, written as name,task,period,exec,priority rows.",
        "csv": "name,task,period,exec,priority,horizon,repeats\n"
               "demo-a,T1,50,12,4,800,1\ndemo-a,T2,100,24,3,800,1\ndemo-a,T3,200,40,2,800,1\n"
               "demo-b,T1,50,12,2,800,1\ndemo-b,T2,100,24,3,800,1\ndemo-b,T3,200,40,4,800,1\n",
    },
}
