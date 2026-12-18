"""matplotlib figures. Palette validated with the dataviz validator (3 task hues, dark + light).

Task identity = colour (fixed T1 blue, T2 orange, T3 aqua). Misses = status red + a distinct
marker shape (✕) so colour is never the only channel. Slack uses a blue↔gray↔red diverging scale.
"""
from __future__ import annotations

import hashlib
import io
import json
import threading
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import PatchCollection  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from . import analysis, store
from . import config as C

THEMES = {
    "dark": dict(bg="#14181f", fg="#e8ecf2", muted="#9aa5b4", grid="#232b36", axis="#3a4452",
                 tasks=["#338ced", "#e76624", "#00a888"], idle="#2a3340", miss="#f0524f",
                 mid="#2f3742", neg="#ec4647", pos="#338ced", neutral="#aeb8c6"),
    "light": dict(bg="#ffffff", fg="#191919", muted="#666666", grid="#e9e9e9", axis="#bdbdbd",
                  tasks=["#257de0", "#f47230", "#00b894"], idle="#dedede", miss="#dc3c3d",
                  mid="#efefef", neg="#dc3c3d", pos="#257de0", neutral="#5b6572"),
}
_LOCK = threading.Lock()


# -- shared helpers --------------------------------------------------------------------
def _theme(name: str) -> dict:
    return THEMES.get(name, THEMES["dark"])


def _new(th: dict, w: float = 10.5, h: float = 4.6):
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor(th["bg"])
    _style(ax, th)
    return fig, ax


def _style(ax, th: dict, grid_axis: str = "y") -> None:
    ax.set_facecolor(th["bg"])
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(th["axis"])
        ax.spines[s].set_linewidth(0.8)
    ax.tick_params(colors=th["muted"], labelsize=8.5, length=3, width=0.8, color=th["axis"])
    ax.xaxis.label.set_color(th["muted"])
    ax.yaxis.label.set_color(th["muted"])
    ax.xaxis.label.set_size(9)
    ax.yaxis.label.set_size(9)
    if grid_axis:
        ax.grid(axis=grid_axis, color=th["grid"], linewidth=0.7)
    ax.set_axisbelow(True)


def _head(fig, th: dict, title: str, sub: str = "", right: float = 1.0) -> None:
    """Title + wrapped subtitle positioned in inches; reserves exactly the space they need."""
    h = fig.get_figheight()
    lines = textwrap.wrap(sub, int(fig.get_figwidth() * 11.5)) if sub else []
    fig.text(0.012, 1 - 0.12 / h, title, color=th["fg"], fontsize=12.5, fontweight="bold", va="top", ha="left")
    if lines:
        fig.text(0.012, 1 - 0.46 / h, "\n".join(lines), color=th["muted"], fontsize=8.6,
                 va="top", ha="left", linespacing=1.4)
    header_in = 0.5 + 0.17 * len(lines) + 0.05
    fig._layout = (right, 1 - header_in / h)


def _legend(fig, th: dict, handles, ncol: int | None = None) -> None:
    y = 1 - 0.07 / fig.get_figheight()
    leg = fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.992, y), frameon=False,
                     ncol=ncol or len(handles), fontsize=8.5, handlelength=2.4, columnspacing=1.4)
    for t in leg.get_texts():
        t.set_color(th["fg"])


def _png(fig, th: dict) -> bytes:
    right, top = getattr(fig, "_layout", (1.0, 0.86))
    fig.tight_layout(rect=(0, 0, float(right), float(top)))
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=th["bg"], dpi=150)
    plt.close(fig)
    return buf.getvalue()


def _task_handles(th: dict):
    return [Patch(facecolor=th["tasks"][i], edgecolor="none", label=C.TASK_NAMES[i]) for i in range(3)]


def _empty(th: dict, title: str, msg: str) -> bytes:
    fig, ax = _new(th, 10.5, 3.2)
    ax.axis("off")
    _head(fig, th, title)
    ax.text(0.5, 0.45, msg, ha="center", va="center", color=th["muted"], fontsize=10.5, transform=ax.transAxes)
    return _png(fig, th)


def _width_for(n: int) -> float:
    return float(np.clip(3.0 + 1.55 * n, 8.0, 19.0))


def _wrap_label(name: str, n: int) -> str:
    return "\n".join(textwrap.wrap(name, 14 if n > 4 else 22)) or name


# -- figures -----------------------------------------------------------------------------
def fig_timeline(run, rep_, th, p) -> bytes:
    scen, rep = p["scenario"], p["rep"]
    sm = run.scenario_meta(scen)
    jobs = run.jobs[(run.jobs["scenario"] == scen) & (run.jobs["rep"] == rep)]
    t0, t1 = p["t0"], p["t1"]
    iv = analysis.intervals(run, scen, rep)
    fig, ax = _new(th, 11.5, 4.3)
    lanes = {"T1": 3, "T2": 2, "T3": 1, "IDLE": 0}
    if iv is not None:
        for name, y in lanes.items():
            seg = iv[(iv["task"] == name) & (iv["end"] > t0) & (iv["start"] < t1)]
            col = th["idle"] if name == "IDLE" else th["tasks"][C.TASK_NAMES.index(name)]
            ax.broken_barh([(max(s, t0), min(e, t1) - max(s, t0)) for s, e in zip(seg["start"], seg["end"])],
                           (y - 0.3, 0.6), facecolors=col, edgecolors=th["bg"], linewidth=0.7)
    for i, name in enumerate(C.TASK_NAMES):
        y = lanes[name]
        tj = jobs[(jobs["task"] == name) & (jobs["rel"] < t1) & (jobs["deadline"] > t0)]
        if iv is None:  # no trace: show release -> completion windows instead
            ax.broken_barh([(max(a, t0), min(b, t1) - max(a, t0)) for a, b in zip(tj["start"], tj["comp"])],
                           (y - 0.3, 0.6), facecolors=th["tasks"][i], alpha=0.85, edgecolors=th["bg"])
        ax.scatter(tj["rel"], [y - 0.42] * len(tj), marker="^", s=16, color=th["muted"], zorder=3, linewidths=0)
        ok, bad = tj[~tj["missed"]], tj[tj["missed"]]
        ax.scatter(ok["deadline"], [y + 0.42] * len(ok), marker="v", s=16, color=th["muted"], zorder=3, linewidths=0)
        ax.scatter(bad["deadline"], [y + 0.42] * len(bad), marker="X", s=48, color=th["miss"], zorder=4,
                   edgecolors=th["bg"], linewidths=0.8)
        for _, j in bad.iterrows():       # overrun bracket: deadline -> completion
            ax.plot([j["deadline"], j["comp"]], [y + 0.42] * 2, color=th["miss"], lw=1.6, zorder=3,
                    solid_capstyle="butt")
    ax.set_xlim(t0, t1)
    ax.set_ylim(-0.7, 3.75)
    names = []
    for i, n in enumerate(C.TASK_NAMES):
        names.append((lanes[n], f"{n}   T={sm['p'][i]}  C={sm['c'][i]}  prio {sm['prio'][i]}"))
    names.append((0, "CPU idle"))
    ax.set_yticks([y for y, _ in sorted(names)])
    ax.set_yticklabels([t for _, t in sorted(names)], fontsize=8.5, color=th["fg"])
    ax.set_xlabel("kernel tick")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=th["grid"], linewidth=0.7)
    nmiss = int(jobs["missed"].sum())
    sub = (f"{scen} · repeat {rep} · ticks {t0:g}–{t1:g}. Bars = task owns the CPU (context-switch trace). "
           f"{'No deadline missed in this run.' if nmiss == 0 else f'{nmiss} missed deadline(s) in the full run.'}"
           + ("" if iv is not None else " (no trace file: showing job start→completion)"))
    _head(fig, th, "Execution timeline", sub)
    _legend(fig, th, [Line2D([], [], marker="^", ls="", color=th["muted"], ms=5, label="release"),
                      Line2D([], [], marker="v", ls="", color=th["muted"], ms=5, label="deadline met"),
                      Line2D([], [], marker="X", ls="", color=th["miss"], ms=8, label="deadline missed")])
    return _png(fig, th)


def fig_response_time(run, rep_, th, p) -> bytes:
    scen, rep = p["scenario"], p["rep"]
    jobs = run.jobs[(run.jobs["scenario"] == scen) & (run.jobs["rep"] == rep)]
    fig, ax = _new(th)
    for i, name in enumerate(C.TASK_NAMES):
        tj = jobs[jobs["task"] == name]
        ax.plot(tj["rel"], tj["r_over_d"], color=th["tasks"][i], lw=1.8, marker="o", ms=3.2, zorder=2)
        bad = tj[tj["missed"]]
        ax.scatter(bad["rel"], bad["r_over_d"], marker="X", s=52, color=th["miss"], zorder=4,
                   edgecolors=th["bg"], linewidths=0.8)
        if len(tj):
            ax.annotate(name, (tj["rel"].iloc[-1], tj["r_over_d"].iloc[-1]), xytext=(6, 0),
                        textcoords="offset points", color=th["fg"], fontsize=8.5, va="center")
    ax.axhline(1.0, color=th["miss"], lw=1.1, ls=(0, (4, 3)), zorder=1)
    ax.text(0.003, 1.0, " deadline  (R = D)", transform=ax.get_yaxis_transform(), color=th["miss"],
            fontsize=8, va="bottom")
    ax.set_xlabel("release tick of the job")
    ax.set_ylabel("response time / deadline  (R / D)")
    ax.set_ylim(bottom=0)
    ax.margins(x=0.02)
    nmiss = int(jobs["missed"].sum())
    _head(fig, th, "Response time of every job",
          f"{scen} · repeat {rep}. Each point is one job; above the dashed line the deadline was missed"
          f"{'' if nmiss == 0 else f' ({nmiss} ✕)'}. The wobble of a flat line is response-time jitter.")
    _legend(fig, th, _task_handles(th) + [Line2D([], [], marker="X", ls="", color=th["miss"], ms=8, label="missed")])
    fig._layout = (0.97, fig._layout[1])
    return _png(fig, th)


def _box_by_scenario(run, th, values, ylabel, title, sub, ref=None, ref_label=None, yfmt=None):
    names = run.scenarios
    n = len(names)
    fig, ax = _new(th, _width_for(n), 4.7)
    for si, scen in enumerate(names):
        sj = run.jobs[run.jobs["scenario"] == scen]
        for ti, task in enumerate(C.TASK_NAMES):
            v = values(sj[sj["task"] == task])
            if len(v) == 0:
                continue
            pos = si + (ti - 1) * 0.27
            bp = ax.boxplot([v], positions=[pos], widths=0.22, patch_artist=True, showfliers=True,
                            manage_ticks=False, whis=1.5,
                            flierprops=dict(marker="o", ms=2.2, mfc=th["tasks"][ti], mec="none", alpha=0.6),
                            medianprops=dict(color=th["fg"], lw=1.4),
                            whiskerprops=dict(color=th["muted"], lw=1), capprops=dict(color=th["muted"], lw=1))
            bp["boxes"][0].set(facecolor=th["tasks"][ti], edgecolor=th["bg"], linewidth=0.6, alpha=0.95)
    ax.set_xticks(range(n))
    ax.set_xticklabels([_wrap_label(s, n) for s in names], fontsize=8.5, color=th["fg"])
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_ylabel(ylabel)
    if ref is not None:
        ax.axhline(ref, color=th["miss"], lw=1.1, ls=(0, (4, 3)), zorder=1)
        ax.text(1.0, ref, f" {ref_label}", transform=ax.get_yaxis_transform(), color=th["miss"], fontsize=8, va="bottom", ha="right")
    ax.grid(axis="x", visible=False)
    _head(fig, th, title, sub)
    _legend(fig, th, _task_handles(th))
    return _png(fig, th)


def fig_response_dist(run, rep_, th, p) -> bytes:
    return _box_by_scenario(
        run, th, lambda d: d["r_over_d"].to_numpy(), "response time / deadline  (R / D)",
        "Response-time distribution per task",
        "Box = middle 50% of jobs, line = median, whiskers = 1.5×IQR; all repeats pooled. "
        "Anything above the dashed line missed its deadline. Wide boxes = high jitter.",
        ref=1.0, ref_label="deadline")


def fig_host(run, rep_, th, p) -> bytes:
    tick = float(run.summary["measured_tick_us"].median()) if not run.summary.empty else C.DEFAULT_TICK_US
    return _box_by_scenario(
        run, th, lambda d: (d["cpu_exec_us"] / (d["exec"] * tick)).to_numpy(),
        "measured CPU time / ideal  (C × tick)",
        "Host timing noise: CPU time per job vs ideal",
        f"Each job burns a fixed amount of work calibrated to C × tick ({tick:.0f} µs). Spread around 1.0 is OS/CPU "
        f"noise the theory ignores; it explains misses that ideal RTA does not predict.",
        ref=1.0, ref_label="ideal")


def fig_misses(run, rep_, th, p, report=None) -> bytes:
    rep = analysis.compute_report(run.id)
    names = run.scenarios
    n = len(names)
    fig, ax = _new(th, _width_for(n), 4.6)
    w = 0.24
    anymiss = False
    for ti, task in enumerate(C.TASK_NAMES):
        xs, ys, es = [], [], []
        for si, scen in enumerate(names):
            t = next((t for t in rep["tasks"] if t["scenario"] == scen and t["task"] == task), None)
            if t:
                xs.append(si + (ti - 1) * (w + 0.03))
                ys.append(t["miss_rate"] * 100)
                es.append(t["miss_rate_std"] * 100)
        bars = ax.bar(xs, ys, width=w, color=th["tasks"][ti], edgecolor=th["bg"], linewidth=1.2, zorder=2)
        if any(e > 0 for e in es):
            ax.errorbar(xs, ys, yerr=es, fmt="none", ecolor=th["muted"], elinewidth=1, capsize=2.5, zorder=3)
        for x, y in zip(xs, ys):
            if y == 0:
                ax.text(x, 0.6, "0", ha="center", va="bottom", fontsize=8, color=th["muted"])
            if y > 0:
                anymiss = True
                ax.text(x, y + 1.2, f"{y:.0f}%" if y >= 10 else f"{y:.1f}%", ha="center", va="bottom",
                        fontsize=8, color=th["fg"])
    ax.set_xticks(range(n))
    ax.set_xticklabels([_wrap_label(s, n) for s in names], fontsize=8.5, color=th["fg"])
    ax.set_ylabel("jobs that missed their deadline (%)")
    ax.set_ylim(0, max(10, ax.get_ylim()[1] * 1.12))
    ax.set_xlim(-0.6, n - 0.4)
    ax.grid(axis="x", visible=False)
    if not anymiss:
        ax.text(0.5, 0.5, "No deadline was missed in any scenario", transform=ax.transAxes, ha="center",
                color=th["muted"], fontsize=11)
    has_reps = any(len(s["runs"]) > 1 for s in run.meta["scenarios"])
    _head(fig, th, "Deadline-miss rate per task",
          "Share of released jobs that finished after release + period." +
          (" Whiskers = standard deviation across repeats." if has_reps else ""))
    _legend(fig, th, _task_handles(th))
    return _png(fig, th)


def fig_cdf(run, rep_, th, p) -> bytes:
    fig, ax = _new(th, 10.5, 4.6)
    ax.grid(axis="x", color=th["grid"], linewidth=0.7)
    pairs = [(p["scenario"], "-")] + ([(p["compare"], (0, (5, 2.5)))] if p.get("compare") else [])
    for scen, ls in pairs:
        sj = run.jobs[run.jobs["scenario"] == scen]
        for ti, task in enumerate(C.TASK_NAMES):
            v = np.sort(sj[sj["task"] == task]["r_over_d"].to_numpy())
            if len(v) == 0:
                continue
            y = np.arange(1, len(v) + 1) / len(v) * 100
            ax.step(np.r_[v[0], v], np.r_[0, y], where="post", color=th["tasks"][ti], lw=2.0, ls=ls)
    ax.axvline(1.0, color=th["miss"], lw=1.1, ls=(0, (4, 3)))
    ax.text(1.0, 1.0, "  deadline → missed", transform=ax.get_xaxis_transform(), color=th["miss"], fontsize=8, va="top")
    ax.set_xlabel("response time / deadline  (R / D)")
    ax.set_ylabel("% of jobs finished by then")
    ax.set_ylim(0, 102)
    ax.set_xlim(left=0)
    handles = _task_handles(th)
    sub = "Cumulative share of jobs whose response time is at most x × deadline. A curve reaching 100% left of the dashed line means no misses."
    if p.get("compare"):
        handles += [Line2D([], [], color=th["fg"], lw=2, label=p["scenario"][:24]),
                    Line2D([], [], color=th["fg"], lw=2, ls=(0, (5, 2.5)), label=p["compare"][:24])]
        sub = f"Solid: {p['scenario']}.  Dashed: {p['compare']}.  " + sub
    else:
        sub = f"{p['scenario']}. " + sub
    _head(fig, th, "Response-time CDF", sub)
    _legend(fig, th, handles)
    return _png(fig, th)


def fig_theory(run, rep_, th, p) -> bytes:
    rep = analysis.compute_report(run.id)
    names = run.scenarios
    n = len(names)
    fig, ax = _new(th, _width_for(n), 4.7)
    for si, scen in enumerate(names):
        for ti, task in enumerate(C.TASK_NAMES):
            t = next((t for t in rep["tasks"] if t["scenario"] == scen and t["task"] == task), None)
            if not t:
                continue
            x = si + (ti - 1) * 0.27
            d = t["period"]
            lo, hi = t["min_r"] / d, t["max_r"] / d
            ax.plot([x, x], [lo, hi], color=th["tasks"][ti], lw=6, alpha=0.45, solid_capstyle="round", zorder=2)
            ax.scatter([x], [t["mean_r"] / d], s=46, color=th["tasks"][ti], edgecolors=th["bg"], linewidths=1, zorder=4)
            if t["rta_applicable"] and t["rta_R"] is not None:
                ax.scatter([x], [t["rta_R"] / d], s=62, marker="D", facecolors="none",
                           edgecolors=th["fg"], linewidths=1.4, zorder=5)
    ax.axhline(1.0, color=th["miss"], lw=1.1, ls=(0, (4, 3)), zorder=1)
    ax.text(1.0, 1.0, " deadline", transform=ax.get_yaxis_transform(), color=th["miss"], fontsize=8, va="bottom", ha="right")
    ax.set_xticks(range(n))
    ax.set_xticklabels([_wrap_label(s, n) for s in names], fontsize=8.5, color=th["fg"])
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_ylim(bottom=0)
    ax.set_ylabel("response time / deadline  (R / D)")
    ax.grid(axis="x", visible=False)
    _head(fig, th, "Theory vs measurement",
          "◇ = worst-case response R* from ideal fixed-priority RTA (needs distinct priorities). "
          "Bar = measured min–max, dot = measured mean. A bar poking above ◇ means the real system is slower than the model.")
    _legend(fig, th, _task_handles(th) + [Line2D([], [], marker="D", ls="", mfc="none", mec=th["fg"], ms=7, label="RTA bound R*")])
    return _png(fig, th)


def fig_utilization(run, rep_, th, p) -> bytes:
    rep = analysis.compute_report(run.id)
    sc = rep["scenarios"]
    if not any(s["measured_busy"] is not None for s in sc):
        return _empty(th, "CPU utilization", "No summary file with measured busy time was provided for this run.")
    n = len(sc)
    fig, ax = _new(th, _width_for(n), 4.6)
    w = 0.34
    for i, s in enumerate(sc):
        ax.bar(i - w / 2 - 0.015, s["utilization"] * 100, w, facecolor="none", edgecolor=th["neutral"], linewidth=1.6, zorder=2)
        if s["measured_busy"] is not None:
            ax.bar(i + w / 2 + 0.015, s["measured_busy"] * 100, w, color=th["neutral"], alpha=0.75, edgecolor=th["bg"], zorder=2)
            ax.text(i + w / 2 + 0.015, s["measured_busy"] * 100 + 1.5, f"{s['measured_busy'] * 100:.0f}%", ha="center",
                    fontsize=8, color=th["fg"])
        ax.text(i - w / 2 - 0.015, s["utilization"] * 100 + 1.5, f"{s['utilization'] * 100:.0f}%", ha="center",
                fontsize=8, color=th["muted"])
    ax.axhline(100, color=th["axis"], lw=1)
    ax.axhline(analysis.RMS_BOUND * 100, color=th["muted"], lw=1, ls=(0, (4, 3)))
    ax.text(1.0, analysis.RMS_BOUND * 100, f" RMS bound {analysis.RMS_BOUND * 100:.1f}%", transform=ax.get_yaxis_transform(),
            color=th["muted"], fontsize=8, va="bottom", ha="right")
    ax.set_xticks(range(n))
    ax.set_xticklabels([_wrap_label(s["name"], n) for s in sc], fontsize=8.5, color=th["fg"])
    ax.set_xlim(-0.6, n - 0.4)
    ax.set_ylim(0, max(110, max(s["utilization"] for s in sc) * 100 + 12))
    ax.set_ylabel("CPU utilization (%)")
    ax.grid(axis="x", visible=False)
    _head(fig, th, "CPU utilization: model vs measured",
          "Outline = Σ C/T from the task set. Filled = CPU time actually spent in T1–T3 (from the trace). "
          "The gap is scheduler/tick overhead and calibration error.")
    _legend(fig, th, [Patch(facecolor="none", edgecolor=th["neutral"], linewidth=1.6, label="theoretical Σ C/T"),
                      Patch(facecolor=th["neutral"], alpha=0.75, label="measured busy")])
    return _png(fig, th)


def fig_heatmap(run, rep_, th, p) -> bytes:
    scen, rep = p["scenario"], p["rep"]
    jobs = run.jobs[(run.jobs["scenario"] == scen) & (run.jobs["rep"] == rep)]
    cmap = LinearSegmentedColormap.from_list("slack", [th["neg"], th["mid"], th["pos"]])
    norm = TwoSlopeNorm(vmin=-1, vcenter=0, vmax=1)
    fig, ax = _new(th, 11.5, 3.9)
    for ti, task in enumerate(C.TASK_NAMES):
        tj = jobs[jobs["task"] == task]
        y = 2 - ti
        rects = [Rectangle((r, y - 0.38), d, 0.76) for r, d in zip(tj["rel"], tj["period"])]
        pc = PatchCollection(rects, cmap=cmap, norm=norm, edgecolors=th["bg"], linewidths=0.9)
        pc.set_array(np.clip(tj["slack_ratio"].to_numpy(), -1, 1))
        ax.add_collection(pc)
        miss = tj[tj["missed"]]
        miss_rects = [Rectangle((r, y - 0.38), d, 0.76) for r, d in zip(miss["rel"], miss["period"])]
        ax.add_collection(PatchCollection(miss_rects, facecolor="none", edgecolor=th["fg"], hatch="////", linewidths=0))
    ax.set_xlim(0, max(jobs["deadline"].max(), 1))
    ax.set_ylim(-0.6, 2.6)
    sm = run.scenario_meta(scen)
    ax.set_yticks([2, 1, 0])
    ax.set_yticklabels([f"{n}  T={sm['p'][i]}  prio {sm['prio'][i]}" for i, n in enumerate(C.TASK_NAMES)], fontsize=8.5, color=th["fg"])
    ax.set_xlabel("kernel tick (each cell = one job, from release to deadline)")
    ax.grid(False)
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=ax, orientation="horizontal",
                      fraction=0.07, pad=0.22, aspect=50)
    cb.set_label("slack / period   (deadline − completion;  negative = missed)", color=th["muted"], fontsize=8.5)
    cb.ax.tick_params(colors=th["muted"], labelsize=8)
    cb.outline.set_edgecolor(th["axis"])
    _head(fig, th, "Slack of every job",
          f"{scen} · repeat {rep}. Blue = finished early, gray = just in time, red + hatching = deadline missed. "
          "Reading across a row shows when in the schedule a task runs out of slack.")
    return _png(fig, th)


FIGURES = [
    {"name": "timeline", "title": "Execution timeline", "needs": ["scenario", "rep", "window"], "fn": fig_timeline,
     "about": "Who owned the CPU, when each job was released, and which deadlines were missed."},
    {"name": "misses", "title": "Deadline-miss rate", "needs": [], "fn": fig_misses,
     "about": "Share of jobs that missed their deadline, per scenario and task."},
    {"name": "response_time", "title": "Response time per job", "needs": ["scenario", "rep"], "fn": fig_response_time,
     "about": "R/D of every job over time; points above 1 are deadline misses."},
    {"name": "response_dist", "title": "Response distribution", "needs": [], "fn": fig_response_dist,
     "about": "Box plots of R/D per task: median, spread and outliers (jitter)."},
    {"name": "cdf", "title": "Response-time CDF", "needs": ["scenario", "compare"], "fn": fig_cdf,
     "about": "Cumulative distribution of R/D. Compare two scenarios, e.g. RMS vs inverted."},
    {"name": "theory", "title": "Theory vs measurement", "needs": [], "fn": fig_theory,
     "about": "Ideal response-time analysis (R*) against the measured response range."},
    {"name": "utilization", "title": "CPU utilization", "needs": [], "fn": fig_utilization,
     "about": "Theoretical Σ C/T against the measured busy fraction and the RMS bound."},
    {"name": "heatmap", "title": "Slack heatmap", "needs": ["scenario", "rep"], "fn": fig_heatmap,
     "about": "Slack of each job as a coloured cell; hatched cells missed the deadline."},
    {"name": "host", "title": "Host timing noise", "needs": [], "fn": fig_host,
     "about": "Measured CPU time per job against the ideal; shows OS noise."},
]
BY_NAME = {f["name"]: f for f in FIGURES}


def normalise_params(run, fig_def: dict, raw: dict) -> dict:
    names = run.scenarios
    p: dict = {}
    needs = fig_def["needs"]
    sc = raw.get("scenario") if raw.get("scenario") in names else names[0]
    p["scenario"] = sc
    reps = [r["rep"] for r in run.scenario_meta(sc)["runs"]]
    try:
        rep = int(raw.get("rep", reps[0]))
    except (TypeError, ValueError):
        rep = reps[0]
    p["rep"] = rep if rep in reps else reps[0]
    cmp_ = raw.get("compare")
    p["compare"] = cmp_ if cmp_ in names and cmp_ != sc else None
    if "window" in needs:
        sj = run.jobs[(run.jobs["scenario"] == sc) & (run.jobs["rep"] == p["rep"])]
        maxt = float(sj["deadline"].max())
        try:
            t0 = float(raw.get("t0", 0))
            t1 = float(raw.get("t1", min(maxt, 2 * run.scenario_meta(sc)["p"][2] if run.scenario_meta(sc)["p"][2] else maxt)))
        except (TypeError, ValueError):
            t0, t1 = 0.0, min(maxt, 400.0)
        t0 = max(0.0, min(t0, maxt - 10))
        t1 = max(t0 + 10, min(t1, maxt))
        p["t0"], p["t1"] = round(t0, 1), round(t1, 1)
    return {k: v for k, v in p.items() if k in ("scenario", "rep", "compare", "t0", "t1")}


def render(run_id: str, name: str, theme: str, raw_params: dict) -> bytes:
    fig_def = BY_NAME[name]
    th = _theme(theme)
    run = analysis.load_run(run_id)
    params = normalise_params(run, fig_def, raw_params)
    key = hashlib.md5(json.dumps([name, params], sort_keys=True).encode()).hexdigest()[:12]
    cache = store.run_dir(run_id) / "figures" / theme / f"{name}-{key}.png"
    if cache.exists():
        return cache.read_bytes()
    with _LOCK:
        with plt.rc_context({"font.family": "DejaVu Sans", "axes.unicode_minus": True}):
            data = fig_def["fn"](run, None, th, params)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return data


def figure_catalog(run_id: str) -> list[dict]:
    run = analysis.load_run(run_id)
    reps = {s["name"]: [r["rep"] for r in s["runs"]] for s in run.meta["scenarios"]}
    has_trace = any(run.trace(r["file_id"]) is not None for s in run.meta["scenarios"][:1] for r in s["runs"][:1])
    has_summary = not run.summary.empty
    out = []
    for f in FIGURES:
        out.append({"name": f["name"], "title": f["title"], "about": f["about"], "needs": f["needs"],
                    "available": not (f["name"] == "utilization" and not has_summary)})
    return out
