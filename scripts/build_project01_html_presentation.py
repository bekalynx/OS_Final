#!/usr/bin/env python3
"""Build the Project 01 presentation from the report, PPTX facts, and recorded traces."""

from __future__ import annotations

import base64
import csv
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path.home() / ".codex" / "skills" / "guizang-ppt-skill"
TEMPLATE = SKILL_ROOT / "assets" / "template-swiss.html"
OUTPUT = ROOT / "docs" / "Project01_Presentation.html"
ASSET_DIR = ROOT / "docs" / "presentation_assets"
TRACE_CHART = ASSET_DIR / "11-medium-schedule-timeline-21x9.png"
RESPONSE_CHART = ASSET_DIR / "09-response-jitter-21x9.png"
VARIABILITY_CHART = ASSET_DIR / "12-release-host-variability-21x9.png"
MPL_CACHE = Path("/private/tmp/os-final-presentation-mplconfig")
MPL_CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MPL_CACHE))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

ACCENT = "#002FA7"
INK = "#0a0a0a"
PAPER = "#fafaf8"
GREY_1 = "#f0f0ee"
GREY_2 = "#d4d4d2"
GREY_3 = "#737373"
TASK_GREY = "#a3a3a1"


def csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def trace_intervals(path: Path, origin_tick: int = 20, span_ticks: int = 200):
    intervals = []
    current_task = None
    current_tick = None
    visible_tasks = {"T1", "T2", "T3", "IDLE"}
    for row in csv_rows(path):
        tick = int(row["tick"])
        task = row["task_name"]
        if row["event"] == "SWITCH_IN":
            current_task, current_tick = task, tick
        elif row["event"] == "SWITCH_OUT" and current_task == task and current_tick is not None:
            if task in visible_tasks:
                left = max(0, current_tick - origin_tick)
                right = min(span_ticks, tick - origin_tick)
                if right > left:
                    intervals.append((task, left, right - left))
            current_task, current_tick = None, None
    return intervals


def setup_plot_style():
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 17,
        "axes.titleweight": "bold",
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.edgecolor": GREY_2,
        "savefig.facecolor": PAPER,
        "figure.facecolor": PAPER,
    })


def make_trace_chart():
    TRACE_CHART.parent.mkdir(parents=True, exist_ok=True)
    setup_plot_style()
    fig = plt.figure(figsize=(21, 9), dpi=126, facecolor=PAPER)
    panels = [
        ("RMS · T1 > T2 > T3", ROOT / "results/raw/medium_rms_rep1_trace.csv"),
        ("INVERTED · T3 > T2 > T1", ROOT / "results/raw/medium_inverted_rep1_trace.csv"),
    ]
    positions = [[0.09, 0.54, 0.87, 0.22], [0.09, 0.22, 0.87, 0.22]]
    y_map = {"T1": 3, "T2": 2, "T3": 1, "IDLE": 0}
    colors = {"T1": ACCENT, "T2": GREY_3, "T3": TASK_GREY, "IDLE": GREY_1}
    for index, ((title, path), position) in enumerate(zip(panels, positions)):
        ax = fig.add_axes(position)
        ax.set_facecolor(PAPER)
        ax.set_title(title, loc="left", fontsize=19, pad=10, color=INK)
        ax.set_xlim(0, 200)
        ax.set_ylim(-0.5, 3.5)
        ax.set_yticks([3, 2, 1, 0])
        ax.set_yticklabels(["T1", "T2", "T3", "IDLE"], fontsize=17, fontweight="medium")
        ax.set_xticks([0, 50, 100, 150, 200])
        ax.tick_params(axis="x", labelsize=16, length=0, pad=7)
        ax.tick_params(axis="y", length=0, pad=12)
        ax.grid(axis="x", color=GREY_2, linewidth=0.9, zorder=0)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color(GREY_2)
        for task, left, width in trace_intervals(path):
            ax.broken_barh(
                [(left, width)],
                (y_map[task] - 0.29, 0.58),
                facecolors=colors[task],
                edgecolors="none",
                zorder=3,
            )
        for deadline in [50, 100, 150, 200]:
            ax.vlines(
                deadline,
                2.58,
                3.42,
                colors=INK,
                linewidth=1.3,
                linestyles=(0, (3, 4)),
                alpha=0.72,
                zorder=4,
            )
        if index == 0:
            ax.tick_params(axis="x", labelbottom=False)
            ax.spines["bottom"].set_visible(False)
        else:
            ax.set_xlabel("ticks since synchronized release", fontsize=15, labelpad=8)
    legend = [
        Patch(facecolor=ACCENT, label="T1"),
        Patch(facecolor=GREY_3, label="T2"),
        Patch(facecolor=TASK_GREY, label="T3"),
        Patch(facecolor=GREY_1, edgecolor=GREY_2, label="Idle"),
        Line2D([0], [0], color=INK, linestyle=(0, (3, 4)), linewidth=1.3, label="T1 deadline"),
    ]
    fig.legend(
        handles=legend, loc="lower center", bbox_to_anchor=(0.53, 0.018), ncol=5,
        frameon=False, fontsize=14, handlelength=1.6, columnspacing=1.4,
    )
    fig.savefig(TRACE_CHART, dpi=126, bbox_inches=None, pad_inches=0)
    plt.close(fig)
    return TRACE_CHART.read_bytes()


def make_response_jitter_chart():
    RESPONSE_CHART.parent.mkdir(parents=True, exist_ok=True)
    setup_plot_style()
    table = csv_rows(ROOT / "results/summary/aggregated_table.csv")
    rows = {
        (r["util_label"], r["policy"]): r
        for r in table
        if r["task_name"] == "T1"
    }
    loads = [("low", "35%"), ("medium", "68%"), ("high", "92%")]
    fig = plt.figure(figsize=(21, 9), dpi=126, facecolor=PAPER)
    ax_p95 = fig.add_axes([0.07, 0.22, 0.40, 0.62])
    ax_jitter = fig.add_axes([0.55, 0.22, 0.40, 0.62])
    positions = []
    labels = []
    values_p95 = []
    values_jitter = []
    colors = []
    group_centers = []
    for load_index, (load, _) in enumerate(loads):
        center = load_index * 3.0
        group_centers.append(center + 0.5)
        for offset, policy in [(0, "rms"), (1, "inverted")]:
            row = rows[(load, policy)]
            pos = center + offset
            positions.append(pos)
            labels.append("RMS" if policy == "rms" else "Inverted")
            values_p95.append(float(row["p95_resp_ticks_mean"]))
            values_jitter.append(float(row["jitter_range_ticks_mean"]))
            colors.append(GREY_3 if policy == "rms" else ACCENT)

    ax_p95.bar(positions, values_p95, width=0.72, color=colors)
    ax_p95.axhline(50, color=INK, linestyle=(0, (5, 4)), linewidth=1.5)
    ax_p95.set_title("T1 · P95 RESPONSE (TICKS)", loc="left", fontsize=19, pad=14)
    ax_p95.set_ylim(0, 560)
    ax_p95.set_xticks(positions)
    ax_p95.set_xticklabels(labels, fontsize=14)
    ax_p95.set_yticks([0, 50, 100, 250, 500])
    ax_p95.grid(axis="y", color=GREY_2, linewidth=0.8)
    ax_p95.set_axisbelow(True)
    ax_p95.spines["top"].set_visible(False)
    ax_p95.spines["right"].set_visible(False)
    for center, (_, load_label) in zip(group_centers, loads):
        ax_p95.text(center, -74, f"{load_label} target", ha="center", va="top", fontsize=14)
    for pos, value in zip(positions, values_p95):
        ax_p95.text(pos, value + 9, f"{value:.0f}", ha="center", va="bottom", fontsize=13, fontweight="medium")
    ax_p95.text(0.02, 0.96, "T1 deadline = 50 ticks", transform=ax_p95.transAxes, ha="left", va="top", fontsize=13)

    ax_jitter.bar(positions, values_jitter, width=0.72, color=colors)
    ax_jitter.set_yscale("log")
    ax_jitter.set_ylim(1, 1000)
    ax_jitter.set_title("T1 · JITTER RANGE (MAX − MIN)", loc="left", fontsize=19, pad=14)
    ax_jitter.set_xticks(positions)
    ax_jitter.set_xticklabels(labels, fontsize=14)
    ax_jitter.set_yticks([1, 10, 100, 500])
    ax_jitter.set_yticklabels(["1", "10", "100", "500"])
    ax_jitter.grid(axis="y", which="major", color=GREY_2, linewidth=0.8)
    ax_jitter.set_axisbelow(True)
    ax_jitter.spines["top"].set_visible(False)
    ax_jitter.spines["right"].set_visible(False)
    for center, (_, load_label) in zip(group_centers, loads):
        ax_jitter.text(center, 0.62, f"{load_label} target", ha="center", va="top", fontsize=14)
    for pos, value in zip(positions, values_jitter):
        ax_jitter.text(pos, value * 1.18, f"{value:.1f}", ha="center", va="bottom", fontsize=13, fontweight="medium")

    legend = [
        Patch(facecolor=GREY_3, label="RMS"),
        Patch(facecolor=ACCENT, label="Inverted priorities"),
        Line2D([0], [0], color=INK, linestyle=(0, (5, 4)), linewidth=1.5, label="T1 deadline"),
    ]
    fig.legend(handles=legend, loc="lower center", bbox_to_anchor=(0.5, 0.035), ncol=3, frameon=False, fontsize=15)
    fig.savefig(RESPONSE_CHART, dpi=126, bbox_inches=None, pad_inches=0)
    plt.close(fig)
    return RESPONSE_CHART.read_bytes()


def make_variability_chart():
    VARIABILITY_CHART.parent.mkdir(parents=True, exist_ok=True)
    setup_plot_style()
    fig = plt.figure(figsize=(21, 9), dpi=126, facecolor=PAPER)
    ax_resp = fig.add_axes([0.07, 0.23, 0.41, 0.57])
    ax_cpu = fig.add_axes([0.56, 0.23, 0.39, 0.57])

    series = {}
    for policy in ("rms", "inverted"):
        path = ROOT / f"results/raw/medium_{policy}_rep1_jobs.csv"
        jobs = [r for r in csv_rows(path) if r["task_name"] == "T1"]
        jobs.sort(key=lambda r: int(r["job_idx"]))
        series[policy] = jobs[:100]
    for policy, label, color in [("rms", "RMS", GREY_3), ("inverted", "Inverted", ACCENT)]:
        jobs = series[policy]
        x = [int(row["job_idx"]) for row in jobs]
        y = [int(row["response_ticks"]) for row in jobs]
        ax_resp.plot(x, y, color=color, linewidth=1.8, marker="o", markersize=2.8, label=label)
    ax_resp.axhline(50, color=INK, linestyle=(0, (5, 4)), linewidth=1.5, label="T1 deadline = 50")
    ax_resp.set_xlim(0, 99)
    ax_resp.set_ylim(0, 110)
    ax_resp.set_title("T1 RESPONSE · FIRST 100 MEDIUM RELEASES", loc="left", fontsize=18, pad=12)
    ax_resp.set_xlabel("release index", fontsize=15)
    ax_resp.set_ylabel("response (ticks)", fontsize=15)
    ax_resp.set_xticks([0, 20, 40, 60, 80, 99])
    ax_resp.set_yticks([0, 25, 50, 75, 100])
    ax_resp.grid(axis="y", color=GREY_2, linewidth=0.8)
    ax_resp.set_axisbelow(True)
    ax_resp.spines["top"].set_visible(False)
    ax_resp.spines["right"].set_visible(False)
    ax_resp.legend(loc="upper left", frameon=False, fontsize=13)

    groups = []
    labels = []
    fill_colors = []
    for util in ("low", "medium", "high"):
        for policy in ("rms", "inverted"):
            values = []
            for repeat in (1, 2, 3):
                path = ROOT / f"results/raw/{util}_{policy}_rep{repeat}_jobs.csv"
                values.extend(
                    float(row["cpu_exec_us"]) / 1000.0
                    for row in csv_rows(path)
                    if row["task_name"] == "T1"
                )
            groups.append(values)
            labels.append(f"{util.title()}\n{'RMS' if policy == 'rms' else 'Inverted'}")
            fill_colors.append(GREY_3 if policy == "rms" else ACCENT)
    bp = ax_cpu.boxplot(
        groups, patch_artist=True, widths=0.58, showfliers=True,
        medianprops={"color": PAPER, "linewidth": 2.0},
        whiskerprops={"color": INK, "linewidth": 1.2},
        capprops={"color": INK, "linewidth": 1.2},
        flierprops={"marker": ".", "markersize": 2.5, "markerfacecolor": GREY_3, "markeredgecolor": GREY_3, "alpha": 0.5},
    )
    for box, color in zip(bp["boxes"], fill_colors):
        box.set_facecolor(color)
        box.set_edgecolor(INK)
        box.set_linewidth(1.0)
    ax_cpu.set_title("T1 CPU EXECUTION TIME · ALL 18 RUNS", loc="left", fontsize=18, pad=12)
    ax_cpu.set_ylabel("thread CPU time (ms)", fontsize=15)
    ax_cpu.set_xticks(range(1, 7))
    ax_cpu.set_xticklabels(labels, fontsize=13)
    ax_cpu.set_ylim(bottom=0)
    ax_cpu.grid(axis="y", color=GREY_2, linewidth=0.8)
    ax_cpu.set_axisbelow(True)
    ax_cpu.spines["top"].set_visible(False)
    ax_cpu.spines["right"].set_visible(False)
    fig.savefig(VARIABILITY_CHART, dpi=126, bbox_inches=None, pad_inches=0)
    plt.close(fig)
    return VARIABILITY_CHART.read_bytes()


def build_slides(images: dict[str, str]) -> str:
    slides = r"""
<section class="slide accent" data-layout="SWISS-COVER-ASCII" data-animate="hero" data-slide-id="cover">
  <div class="canvas-card">
    <canvas class="ascii-bg" aria-hidden="true"></canvas>
    <div class="chrome-min">
      <div class="l">GRADUATE OPERATING SYSTEMS · FINAL MINI PROJECT 01</div>
      <div class="r">FREERTOS · 01 / 13</div>
    </div>
    <div style="flex:1;padding:0;display:grid;grid-template-rows:auto 1fr auto;gap:2.6vh">
      <div data-anim="kicker" class="t-meta" style="color:rgba(var(--accent-on-rgb),.78);letter-spacing:.22em">STATIC PRIORITIES · PERIODIC RELEASES · PREEMPTION TRACES</div>
      <h1 data-anim="title" style="align-self:center;font-family:var(--sans),var(--sans-zh);font-weight:200;font-size:min(10.5vw,18vh);line-height:.94;letter-spacing:-.025em;color:var(--accent-on)">Real-Time Task<br>Scheduling &amp;<br>Priority Analysis</h1>
      <div data-anim="bottom" style="display:grid;grid-template-rows:auto auto;gap:1.6vh;border-top:1px solid rgba(var(--accent-on-rgb),.22);padding-top:2vh">
        <div data-anim="lead" class="lead" style="max-width:58ch;color:rgba(var(--accent-on-rgb),.88);font-weight:300">FreeRTOS · vTaskDelayUntil · response-time jitter · deadline-miss analysis</div>
        <div style="display:flex;justify-content:space-between;align-items:end;gap:2vw">
          <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.72);letter-spacing:.04em">Abzal (049) · Bekarys (069) · Askhat (099) · Shalkar (095) · S. Daniyar (082)</div>
          <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.6)">GCC_POSIX · MACOS ARM64 · 1000 HZ</div>
        </div>
      </div>
    </div>
  </div>
</section>

<section class="slide light split" data-layout="S03" data-animate="split-statement" data-slide-id="study-objective">
  <div class="canvas-card">
    <div class="split-half">
      <div class="half b-accent" style="justify-content:space-between">
        <div class="chrome-min"><div class="l">01 · PROJECT OBJECTIVE</div><div class="r">02 / 13</div></div>
        <div style="display:flex;flex-direction:column;gap:2vh">
          <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.72);letter-spacing:.18em">THE CONTROLLED QUESTION</div>
          <h1 style="font-family:var(--sans),var(--sans-zh);font-weight:200;font-size:min(7.6vw,13.5vh);line-height:.97;letter-spacing:-.035em;color:var(--accent-on)">Same CPU work.<br>Different priority.<br>Different outcome.</h1>
          <p class="t-body" style="color:rgba(var(--accent-on-rgb),.9)">Measure how static priorities, periodic releases, and processor load shape response time, jitter, and deadlines.</p>
        </div>
        <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.65)">RMS VS INVERTED · 3 UTILIZATION LEVELS · 3 REPEATS</div>
      </div>
      <div class="half" style="justify-content:space-between">
        <div class="chrome-min"><div class="l">STUDY SCALE</div><div class="r">18 CONTROLLED RUNS</div></div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:2.3vh 2vw;align-content:center">
          <div style="border-top:1px solid var(--grey-2);padding-top:1.2vh"><div class="t-cat">WORKLOAD</div><div class="num-mega" style="font-size:min(5.2vw,9.2vh);margin-top:.5vh">3 tasks</div><div class="t-body-sm">50 / 100 / 200 tick periods<br>Harmonic · LCM = 200</div></div>
          <div style="border-top:1px solid var(--grey-2);padding-top:1.2vh"><div class="t-cat">MATRIX</div><div class="num-mega" style="font-size:min(5.2vw,9.2vh);margin-top:.5vh">18</div><div class="t-body-sm">3 loads × 2 policies × 3 repeats</div></div>
          <div style="border-top:1px solid var(--grey-2);padding-top:1.2vh"><div class="t-cat">EVIDENCE</div><div class="num-mega" style="font-size:min(5.2vw,9.2vh);margin-top:.5vh">12,600</div><div class="t-body-sm">Logged periodic jobs<br>400 / 200 / 100 releases per run</div></div>
          <div style="border-top:1px solid var(--grey-2);padding-top:1.2vh"><div class="t-cat">TRACE INTEGRITY</div><div class="num-mega" style="font-size:min(5.2vw,9.2vh);margin-top:.5vh">0</div><div class="t-body-sm">Dropped kernel-switch events</div></div>
        </div>
        <div style="border-top:1px solid var(--accent);padding-top:1.2vh" class="t-body-sm">Questions: priority vs lateness · vTaskDelayUntil vs variability · host port vs real-time claims</div>
      </div>
    </div>
  </div>
</section>

<section class="slide hero dark" data-layout="S08" data-animate="duo-mirror" data-slide-id="scheduling-theory">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">SCHEDULING THEORY · IDEAL UNIPROCESSOR MODEL</div><div class="r">03 / 13</div></div>
    <div data-anim="line"><h1 class="h-xl">RMS protects the shortest period first.</h1></div>
    <div class="duo-compare">
      <div class="col">
        <div class="col-tag" style="color:rgba(var(--paper-rgb),.68)"><span class="num" style="color:var(--paper);border-color:var(--paper)">RMS</span> RATE-MONOTONIC</div>
        <h2 class="col-ttl">Shortest period<br>gets highest priority.</h2>
        <p class="col-desc">For independent periodic tasks, RMS is optimal among static fixed-priority assignments.</p>
        <ul class="col-list">
          <li>U<sub>LL</sub>(n) = n(2<sup>1/n</sup> − 1)</li>
          <li>For n = 3: U<sub>LL</sub> ≈ 77.98%.</li>
          <li>Periods 50 | 100 | 200 are harmonic; ideal zero-overhead RTA reaches U = 100%.</li>
        </ul>
      </div>
      <span class="vrule" aria-hidden="true"></span>
      <div class="col">
        <div class="col-tag" style="color:rgba(var(--paper-rgb),.68)"><span class="num" style="color:var(--paper);border-color:var(--paper)">INV</span> INVERTED ORDER</div>
        <h2 class="col-ttl">Longest period<br>runs first.</h2>
        <p class="col-desc">At medium load, T3 and T2 can run before the short-deadline T1 at a synchronous release.</p>
        <ul class="col-list">
          <li>C3 + C2 = 40 + 24 = 64 ticks.</li>
          <li>R1 ≥ C3 + C2 + C1 = 76 &gt; D1 = 50.</li>
          <li>This order guarantees T1 misses in the idealized critical instant.</li>
        </ul>
      </div>
    </div>
    <div class="t-meta" style="margin-top:1.6vh">THE 77.98% LIMIT IS A SUFFICIENT RMS BOUND · LOW 35% AND MEDIUM 68% ARE BELOW IT · HIGH 92% TESTS NEAR SATURATION</div>
    <div class="t-helper" style="margin-top:.5vh">Liu &amp; Layland, JACM 20(1), 1973 · DOI: 10.1145/321738.321743. Here, “inverted” means urgency is reversed; it is not mutex-based priority inversion.</div>
  </div>
</section>

<section class="slide light" data-layout="S05" data-animate="stack-build" data-slide-id="task-matrix">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">EXPERIMENTAL DESIGN · TASK MATRIX</div><div class="r">04 / 13</div></div>
    <div data-anim="line" style="display:flex;justify-content:space-between;align-items:end;gap:2vw">
      <h1 class="h-xl">One harmonic workload. Two policies.</h1>
      <div class="t-cat" style="text-align:right;white-space:nowrap">ALL DEADLINES Dᵢ = PERIOD Tᵢ</div>
    </div>
    <div class="stack-row">
      <article class="stack-block b-accent">
        <div class="layer-nb" style="color:rgba(var(--accent-on-rgb),.78)">01 / SHORTEST PERIOD</div>
        <div class="layer-ttl">T1 · 50 ticks</div>
        <div class="layer-desc">Deadline: 50 ticks.<br><br>C: 6 / 12 / 16 ticks at low / medium / high utilization.</div>
        <div class="layer-tag" style="color:rgba(var(--accent-on-rgb),.82)">RMS PRIORITY 4 · INV 2</div>
      </article>
      <article class="stack-block b-grey">
        <div class="layer-nb">02 / MEDIUM PERIOD</div>
        <div class="layer-ttl">T2 · 100 ticks</div>
        <div class="layer-desc">Deadline: 100 ticks.<br><br>C: 12 / 24 / 30 ticks at low / medium / high utilization.</div>
        <div class="layer-tag">RMS PRIORITY 3 · INV 3</div>
      </article>
      <article class="stack-block b-ink">
        <div class="layer-nb" style="color:rgba(var(--paper-rgb),.7)">03 / LONGEST PERIOD</div>
        <div class="layer-ttl">T3 · 200 ticks</div>
        <div class="layer-desc">Deadline: 200 ticks.<br><br>C: 22 / 40 / 60 ticks at low / medium / high utilization.</div>
        <div class="layer-tag" style="color:rgba(var(--paper-rgb),.78)">RMS PRIORITY 2 · INV 4</div>
      </article>
    </div>
    <div class="t-meta" style="margin-top:2.2vh">TARGET TOTAL UTILIZATION: LOW 35% · MEDIUM 68% · HIGH 92% · EACH POLICY PAIR USES IDENTICAL WORK UNITS</div>
  </div>
</section>

<section class="slide hero dark" data-layout="S08" data-animate="duo-mirror" data-slide-id="implementation">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">IMPLEMENTATION · FREERTOS GCC_POSIX ON MACOS</div><div class="r">05 / 13</div></div>
    <div data-anim="line"><h1 class="h-xl">Measure scheduling without adding task-side I/O.</h1></div>
    <div class="duo-compare" style="margin-top:5vh">
      <div class="col">
        <div class="col-tag" style="color:rgba(var(--paper-rgb),.68)"><span class="num" style="color:var(--paper);border-color:var(--paper)">KERNEL</span> CONFIGURATION &amp; RELEASES</div>
        <h2 class="col-ttl">Preemptive, periodic, synchronized.</h2>
        <p class="col-desc">A coordinator creates a shared critical-instant start at tick 20. T1, T2, and T3 then release with vTaskDelayUntil().</p>
        <ul class="col-list">
          <li>configUSE_PREEMPTION = 1 · configTICK_RATE_HZ = 1000.</li>
          <li>heap_4 allocator · GCC_POSIX port · Apple Silicon macOS.</li>
          <li>No printf() inside measured tasks: POSIX stdio can hold pthread mutexes across a FreeRTOS signal preemption, causing deadlock and I/O jitter.</li>
        </ul>
      </div>
      <span class="vrule" aria-hidden="true"></span>
      <div class="col">
        <div class="col-tag" style="color:rgba(var(--paper-rgb),.68)"><span class="num" style="color:var(--paper);border-color:var(--paper)">TRACE</span> CALIBRATION &amp; RECORDING</div>
        <h2 class="col-ttl">Calibrate once.<br>Record in memory.</h2>
        <p class="col-desc">A 200 ms warm-up stabilizes Apple Silicon P-cores before measuring loop throughput and host tick timing.</p>
        <ul class="col-list">
          <li>1,389.6 iterations/μs; measured POSIX tick 1,261.85 μs vs 1,000 μs nominal.</li>
          <li>Fixed 1,753,521 iterations/tick; same --iters-per-tick for RMS and inverted runs.</li>
          <li>262,144-entry switch buffer; per-job release/start/completion/deadline flags and CLOCK_THREAD_CPUTIME_ID; CSV flush after vTaskEndScheduler().</li>
        </ul>
      </div>
    </div>
  </div>
</section>

<section class="slide light" data-layout="S04" data-animate="grid-reveal" data-slide-id="correctness">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">CONTROLLED PROTOCOL · AUTOMATED CORRECTNESS</div><div class="r">06 / 13</div></div>
    <div data-anim="line" style="display:flex;justify-content:space-between;align-items:end;gap:2vw">
      <h1 class="h-xl">All six checks passed across 18 runs.</h1>
      <div class="t-cat">20,000 TICKS / RUN · 3 REPEATS</div>
    </div>
    <div class="sub-grid-3-2" style="margin-top:3vh">
      <article class="sub-card"><div class="nb-corner">01</div><div class="ttl">Release coverage</div><div class="desc">PASS · At least 100 releases/task/run; minimum observed = 100.</div></article>
      <article class="sub-card"><div class="nb-corner">02</div><div class="ttl">Configured periods</div><div class="desc">PASS · All 12,600 jobs match T1=50, T2=100, T3=200.</div></article>
      <article class="sub-card accent"><div class="nb-corner">03</div><div class="ttl">Constant workload</div><div class="desc">PASS · Identical work_units across policies for each task/load.</div></article>
      <article class="sub-card"><div class="nb-corner">04</div><div class="ttl">No early wakeups</div><div class="desc">PASS · vTaskDelayUntil() early-release violations = 0.</div></article>
      <article class="sub-card"><div class="nb-corner">05</div><div class="ttl">Causal job records</div><div class="desc">PASS · Causal and deadline-flag mismatches = 0.</div></article>
      <article class="sub-card"><div class="nb-corner">06</div><div class="ttl">Trace capacity</div><div class="desc">PASS · Dropped FreeRTOS context-switch events = 0.</div></article>
    </div>
    <div class="t-meta" style="margin-top:1.5vh">3 UTILIZATION TARGETS × 2 PRIORITY ORDERS × 3 REPEATS · 400 / 200 / 100 JOBS PER RUN</div>
  </div>
</section>

<section class="slide hero grey" data-layout="S08" data-animate="duo-mirror" data-slide-id="live-workbench">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">LIVE DEMONSTRATION · NATIVE C COMPILER + FREERTOS SIMULATOR</div><div class="r">07 / 13</div></div>
    <div data-anim="line"><h1 class="h-xl">Run the comparison. Open the source.</h1></div>
    <div class="duo-compare" style="margin-top:4vh">
      <div class="col">
        <div class="col-tag"><span class="num">01</span> LIVE DEMO · ABOUT 6 SECONDS</div>
        <h2 class="col-ttl">make demo</h2>
        <p class="col-desc">Calibrates the host, runs a 2,000-tick medium-load RMS/inverted comparison with identical work_units, then refreshes the Gantt timeline.</p>
        <ul class="col-list" style="margin-top:1.5vh">
          <li>RMS baseline: 0% misses in the live comparison.</li>
          <li>Inverted: T1 misses and jitter spikes past its 50-tick deadline.</li>
          <li>Exact live timing varies with host load; the 18-run summary is reported on the next slides.</li>
        </ul>
        <div class="col-tag" style="margin-top:2vh"><span class="num">02</span> INTERACTIVE SIMULATOR + COMPILER</div>
        <p class="col-desc">Run make build, then make serve in the project folder. The local workbench edits task parameters, runs/compares schedules, steps the trace, reports metrics, and compiles FreeRTOSConfig.h or src/main.c.</p>
        <div style="display:flex;gap:1vw;flex-wrap:wrap;margin-top:1.2vh">
          <button id="loadWorkbenchFrame" type="button" style="border:0;background:var(--accent);color:var(--accent-on);padding:1.2vh 1.4vw;font-family:var(--sans),var(--sans-zh);font-size:16px;font-weight:600;cursor:pointer">LOAD WORKBENCH HERE</button>
          <a href="http://127.0.0.1:8765/" target="_blank" rel="noopener" style="display:inline-flex;align-items:center;border:1px solid var(--ink);color:var(--ink);padding:1.2vh 1.4vw;font-family:var(--sans),var(--sans-zh);font-size:16px;font-weight:600;text-decoration:none">OPEN FULL SCREEN</a>
        </div>
        <div class="t-helper" style="margin-top:.8vh">The workbench is local-only at 127.0.0.1:8765. Its Restore control returns the backed-up C sources.</div>
      </div>
      <span class="vrule" aria-hidden="true"></span>
      <div class="col">
        <div class="col-tag"><span class="num">WORKBENCH</span> TASK CONFIGURATOR · TRACE PLAYBACK · C COMPILER</div>
        <div id="workbenchFrameWrap" style="position:relative;flex:1;min-height:38vh;border:1px solid var(--grey-2);background:var(--grey-1);overflow:hidden">
          <div id="workbenchPlaceholder" style="position:absolute;inset:0;z-index:2;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;padding:3vh 2vw;background:var(--grey-1)">
            <div class="num-mega" style="font-size:min(5vw,8.9vh)">Ready when you are.</div>
            <p class="t-body" style="margin-top:1.5vh;max-width:34ch">Start make serve in Terminal, then load the live simulator in this frame. Compare RMS and inverted priorities or open the C Code &amp; Compiler tab.</p>
          </div>
          <iframe id="workbenchFrame" title="Local FreeRTOS simulator and C compiler" src="about:blank" loading="lazy" style="position:absolute;inset:0;width:100%;height:100%;border:0;background:var(--paper)"></iframe>
        </div>
      </div>
    </div>
  </div>
</section>

<section class="slide hero dark" data-layout="S06" data-animate="measure-up" data-slide-id="medium-response">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">RESULTS · MEDIUM TARGET U = 68% · T1 · 3 REPEATS</div><div class="r">08 / 13</div></div>
    <div data-anim="line" style="display:flex;align-items:end;justify-content:space-between;gap:2vw">
      <div><h1 class="h-xl">The deadline is 50 ticks.</h1><div class="t-body-sm" style="margin-top:1vh">Mean and P95 response are in ticks; each tower uses the same T1 deadline scale.</div></div>
      <div class="t-cat" style="white-space:nowrap">MEDIUM · 400 RELEASES / RUN</div>
    </div>
    <div class="bar-towers">
      <div class="bar-tower"><div class="cap"><span class="t-meta">RMS</span></div><div class="body-block h-1"><div class="lbl">Mean response</div><div class="nb">12.40<span class="unit">ticks</span></div><div class="sub">24.8% of D1</div></div></div>
      <div class="bar-tower"><div class="cap"><span class="t-meta">RMS</span></div><div class="body-block h-2"><div class="lbl">P95 response</div><div class="nb">13.0<span class="unit">ticks</span></div><div class="sub">26.0% of D1</div></div></div>
      <div class="bar-tower"><div class="cap"><span class="t-meta">INVERTED</span></div><div class="body-block h-3"><div class="lbl">Mean response</div><div class="nb">45.05<span class="unit">ticks</span></div><div class="sub">90.1% of D1</div></div></div>
      <div class="bar-tower"><div class="cap"><span class="t-meta">INVERTED</span></div><div class="body-block h-4 b-accent"><div class="lbl">P95 response</div><div class="nb">83.0<span class="unit">ticks</span></div><div class="sub">166.0% of D1</div></div></div>
    </div>
    <div class="t-meta" style="margin-top:1.5vh">T1 JITTER RANGE: 6.67 TICKS (RMS) → 90.0 TICKS (INVERTED) · 13.5× HIGHER</div>
  </div>
</section>

<section class="slide hero light" data-layout="S22" data-animate="image-hero" data-slide-id="load-sweep">
  <div class="canvas-card" style="padding:0;display:flex;flex-direction:column;overflow:hidden">
    <div data-anim="img" style="position:relative;flex:0 0 60%;overflow:hidden;background:var(--grey-1)">
      <img data-image-slot="s22-hero-21x9" src="data:image/png;base64,RESPONSE_IMAGE" alt="Project data chart comparing T1 P95 response time and response-time jitter range under RMS and inverted priorities at low, medium, and high utilization targets." loading="eager" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 35%">
      <div class="chrome-min" style="position:absolute;top:0;left:0;right:0;color:var(--ink);padding:1.1vh 5vw 0"><div class="l">18-RUN AGGREGATE · TARGET UTILIZATION</div><div class="r">09 / 13</div></div>
      <div data-anim="title-block" style="position:absolute;left:5vw;top:2vh;background:var(--paper);padding:1vh 1.2vw;max-width:38vw">
        <div style="font-family:var(--sans),var(--sans-zh);font-weight:300;font-size:min(2.7vw,4.8vh);line-height:.98;letter-spacing:-.025em;color:var(--text-primary);white-space:nowrap">Inverted priority amplifies the tail.</div>
      </div>
    </div>
    <div data-anim="kpi" class="image-hero-body">
      <div style="max-width:48ch;font-family:var(--sans),var(--sans-zh);font-size:max(16px,1.1vw);line-height:1.48;font-weight:400;color:var(--text-primary)">
        Across three repeats, the Inverted T1 jitter range grows from 44.67 ticks at 35% target to 90.0 at 68% and 478.67 at 92%. At high load, T1 P95 reaches 501 ticks against D1 = 50. The chart uses a logarithmic jitter axis so the low and medium cases remain visible.
      </div>
      <div class="image-hero-stats" style="gap:2vw">
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">35% TARGET · INVERTED</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em">44.67</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">T1 jitter range · ticks</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">68% TARGET · INVERTED</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em">90.0</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">T1 jitter range · ticks</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">92% TARGET · INVERTED</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em;color:var(--accent)">478.67</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">T1 jitter range · ticks</p></div>
      </div>
    </div>
  </div>
</section>

<section class="slide hero dark" data-layout="S05" data-animate="stack-build" data-slide-id="misses-and-busy">
  <div class="canvas-card">
    <div class="chrome-min"><div class="l">RESULTS · MISSES BY TASK + MEASURED HOST BUSY</div><div class="r">10 / 13</div></div>
    <div data-anim="line" style="display:flex;justify-content:space-between;align-items:end;gap:2vw">
      <h1 class="h-xl">Under overload, priority decides who is protected.</h1>
      <div class="t-cat">CELL VALUES: RMS / INVERTED MISS %</div>
    </div>
    <div class="stack-row" style="margin-top:3.2vh">
      <article class="stack-block b-grey" style="padding-top:2.4vh">
        <div class="layer-nb" style="color:var(--grey-3)">LOW TARGET · 35%</div>
        <div class="layer-ttl">Host busy 37.40 / 38.39%</div>
        <div class="layer-desc" style="font-size:max(min(16px,2.222vh),.86vw);line-height:1.8;margin-top:2vh">
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw;border-bottom:1px solid var(--grey-2);padding-bottom:.5vh"><span>TASK</span><span>RMS</span><span>INV</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T1</span><span>0.00</span><span>0.08</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T2</span><span>0.00</span><span>0.00</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T3</span><span>0.00</span><span>0.00</span></div>
        </div>
        <div class="layer-tag">ALL TASKS ON TIME UNDER RMS</div>
      </article>
      <article class="stack-block b-accent" style="padding-top:2.4vh">
        <div class="layer-nb" style="color:rgba(var(--accent-on-rgb),.76)">MEDIUM TARGET · 68%</div>
        <div class="layer-ttl">Host busy 74.32 / 74.38%</div>
        <div class="layer-desc" style="font-size:max(min(16px,2.222vh),.86vw);line-height:1.8;margin-top:2vh">
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw;border-bottom:1px solid rgba(var(--accent-on-rgb),.35);padding-bottom:.5vh"><span>TASK</span><span>RMS</span><span>INV</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T1</span><span>0.00</span><span>25.67</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T2</span><span>0.00</span><span>0.00</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T3</span><span>0.00</span><span>0.00</span></div>
        </div>
        <div class="layer-tag" style="color:rgba(var(--accent-on-rgb),.82)">INVERTED ORDER FAILS T1</div>
      </article>
      <article class="stack-block b-ink" style="padding-top:2.4vh;border:1px solid var(--grey-3)">
        <div class="layer-nb" style="color:rgba(var(--paper-rgb),.7)">HIGH TARGET · 92%</div>
        <div class="layer-ttl">Host busy 100 / 100%</div>
        <div class="layer-desc" style="font-size:max(min(16px,2.222vh),.86vw);line-height:1.8;margin-top:2vh">
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw;border-bottom:1px solid rgba(var(--paper-rgb),.3);padding-bottom:.5vh"><span>TASK</span><span>RMS</span><span>INV</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T1</span><span>0.00</span><span>99.75</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T2</span><span>0.00</span><span>2.17</span></div>
          <div style="display:grid;grid-template-columns:1fr auto auto;gap:.4vh .9vw"><span>T3</span><span>99.33</span><span>0.00</span></div>
        </div>
        <div class="layer-tag" style="color:rgba(var(--paper-rgb),.78)">RMS SHIELDS T1/T2 · T3 TAKES OVERLOAD</div>
      </article>
    </div>
    <div class="t-body-sm" style="margin-top:1.4vh;border-top:1px solid var(--grey-2);padding-top:1vh">At 92% target, the POSIX host reaches 100% busy. RMS protects T1 and T2 while T3 absorbs overload; inverted priorities protect T3 while T1 collapses.</div>
  </div>
</section>

<section class="slide hero light" data-layout="S22" data-animate="image-hero" data-slide-id="preemption-trace">
  <div class="canvas-card" style="padding:0;display:flex;flex-direction:column;overflow:hidden">
    <div data-anim="img" style="position:relative;flex:0 0 60%;overflow:hidden;background:var(--grey-1)">
      <img data-image-slot="s22-hero-21x9" src="data:image/png;base64,TRACE_IMAGE" alt="Medium-load FreeRTOS scheduler trace over one 200-tick hyperperiod, comparing RMS and inverted task lanes; blue marks T1 and dashed vertical marks are its 50-tick deadlines." loading="eager" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 35%">
      <div class="chrome-min" style="position:absolute;top:0;left:0;right:0;color:var(--ink);padding:1.1vh 5vw 0"><div class="l">MEDIUM RUN · FIRST 200 TICKS AFTER SYNC</div><div class="r">11 / 13</div></div>
      <div data-anim="title-block" style="position:absolute;left:5vw;top:2vh;background:var(--paper);padding:1vh 1.2vw;max-width:38vw">
        <div style="font-family:var(--sans),var(--sans-zh);font-weight:300;font-size:min(2.7vw,4.8vh);line-height:.98;letter-spacing:-.025em;color:var(--text-primary);white-space:nowrap">See the blocking happen.</div>
      </div>
    </div>
    <div data-anim="kpi" class="image-hero-body">
      <div style="max-width:48ch;font-family:var(--sans),var(--sans-zh);font-size:max(16px,1.1vw);line-height:1.48;font-weight:400;color:var(--text-primary)">
        This is a representative run, not an average. RMS finishes T1's first job at +15 ticks. In the inverted trace, T3 then T2 run first; T1 first executes at +71 and completes at +97, after its +50 deadline.
      </div>
      <div class="image-hero-stats" style="gap:2vw">
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">T1 DEADLINE</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em">+50</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">ticks after release</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">RMS · T1 COMPLETE</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em">+15</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">within deadline</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">INVERTED · T1 COMPLETE</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.6vw,7.6vh);line-height:.95;letter-spacing:-.04em;color:var(--accent)">+97</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">47 ticks late</p></div>
      </div>
    </div>
  </div>
</section>

<section class="slide hero light" data-layout="S22" data-animate="image-hero" data-slide-id="release-variability">
  <div class="canvas-card" style="padding:0;display:flex;flex-direction:column;overflow:hidden">
    <div data-anim="img" style="position:relative;flex:0 0 60%;overflow:hidden;background:var(--grey-1)">
      <img data-image-slot="s22-hero-21x9" src="data:image/png;base64,VARIABILITY_IMAGE" alt="Medium T1 response times across 100 releases, plus FreeRTOS task CPU execution-time boxplots for T1 under constant work units across all 18 runs." loading="eager" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 35%">
      <div class="chrome-min" style="position:absolute;top:0;left:0;right:0;color:var(--ink);padding:1.1vh 5vw 0"><div class="l">RESPONSE TRAJECTORY + HOST CPU TIME</div><div class="r">12 / 13</div></div>
      <div data-anim="title-block" style="position:absolute;left:5vw;top:2vh;background:var(--paper);padding:1vh 1.2vw;max-width:38vw">
        <div style="font-family:var(--sans),var(--sans-zh);font-weight:300;font-size:min(2.7vw,4.8vh);line-height:.98;letter-spacing:-.025em;color:var(--text-primary);white-space:nowrap">Fixed work does not erase timing noise.</div>
      </div>
    </div>
    <div data-anim="kpi" class="image-hero-body">
      <div style="max-width:48ch;font-family:var(--sans),var(--sans-zh);font-size:max(16px,1.1vw);line-height:1.48;font-weight:400;color:var(--text-primary)">
        vTaskDelayUntil() prevents cumulative wakeup drift when a job finishes on time. It does not prevent preemption delay or host scheduling noise. If a job finishes after the next release, the call returns immediately and lateness carries forward.
      </div>
      <div class="image-hero-stats" style="gap:2vw">
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">WORKLOAD PROXY</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.2vw,7vh);line-height:.95;letter-spacing:-.04em">1.75M</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">iterations per tick · fixed across policies</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">TICK MEASURED</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.2vw,7vh);line-height:.95;letter-spacing:-.04em">1,261.85</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">μs vs 1,000 μs nominal</p></div>
        <div style="display:flex;flex-direction:column;gap:.45vh"><div style="height:1px;background:var(--ink)"></div><div class="t-meta">CPU TIME</div><div class="kpi-hero" style="font-family:var(--sans);font-weight:200;font-size:min(4.2vw,7vh);line-height:.95;letter-spacing:-.04em">VARIABLE</div><div style="height:1px;background:var(--border-subtle);margin-top:auto"></div><p class="t-body-sm">CLOCK_THREAD_CPUTIME_ID still varies</p></div>
      </div>
    </div>
  </div>
</section>

<section class="slide split" data-layout="SWISS-CLOSING-ASCII" data-animate="split-statement" data-slide-id="conclusions">
  <div class="canvas-card">
    <div class="split-half">
      <div class="half b-accent" style="padding:5.6vh 3.6vw 4.4vh;justify-content:space-between;position:relative;overflow:hidden">
        <canvas class="ascii-bg" aria-hidden="true"></canvas>
        <div class="chrome-min" style="margin-bottom:0;position:relative;z-index:1"><div class="l">13 / 13</div><div class="r">VIVA SYNTHESIS</div></div>
        <div data-anim="manifesto" style="display:flex;flex-direction:column;gap:2vh;position:relative;z-index:1">
          <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.78);letter-spacing:.22em;margin-bottom:1.6vh">THE CONCLUSION</div>
          <h2 style="font-family:var(--sans),var(--sans-zh);font-size:min(7.4vw,13vh);line-height:.95;letter-spacing:-.025em;font-weight:200;color:var(--accent-on)">Priority is<br>part of the<br>real-time design.</h2>
          <div style="font-family:var(--sans),var(--sans-zh);font-size:max(min(16px,2.222vh),.94vw);line-height:1.55;color:rgba(var(--accent-on-rgb),.84);font-weight:400;max-width:36ch;margin-top:1.4vh">The task set is fixed; the priority assignment determines which deadlines receive protection.</div>
        </div>
        <div data-anim="signature" style="display:flex;justify-content:space-between;align-items:end;border-top:1px solid rgba(var(--accent-on-rgb),.22);padding-top:2vh;position:relative;z-index:1">
          <div class="t-meta" style="color:rgba(var(--accent-on-rgb),.68)">18 RUNS · 12,600 JOBS · 6/6 CHECKS</div><div class="t-meta" style="color:rgba(var(--accent-on-rgb),.62)">QUESTIONS</div>
        </div>
      </div>
      <div class="half" style="padding:5.1vh 3.2vw 4.2vh;justify-content:space-between">
        <div class="chrome-min"><div class="l">ANSWERS TO Q1–Q3</div><div class="r">DISCUSSION</div></div>
        <div data-anim="rules" style="display:flex;flex-direction:column;gap:0">
          <div style="display:grid;grid-template-columns:auto 1fr;gap:1.2vw 1.4vw;align-items:start;padding:1.7vh 0;border-top:1px solid var(--border-subtle)">
            <div style="font-family:var(--sans);font-weight:200;font-size:min(3.7vw,6.6vh);line-height:.9;color:var(--text-primary)">Q1</div>
            <div><h3 style="font-family:var(--sans),var(--sans-zh);font-weight:500;font-size:max(min(17px,2.36vh),min(1.65vw,2.94vh));line-height:1.2;color:var(--text-primary);margin-bottom:.5vh">Reversed priority order delays T1.</h3><p class="t-body-sm">At 68%, T1 goes from 0% RMS misses to 25.67% inverted; overruns carry lateness forward.</p></div>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr;gap:1.2vw 1.4vw;align-items:start;padding:1.7vh 0;border-top:1px solid var(--border-subtle)">
            <div style="font-family:var(--sans);font-weight:200;font-size:min(3.7vw,6.6vh);line-height:.9;color:var(--text-primary)">Q2</div>
            <div><h3 style="font-family:var(--sans),var(--sans-zh);font-weight:500;font-size:max(min(17px,2.36vh),min(1.65vw,2.94vh));line-height:1.2;color:var(--text-primary);margin-bottom:.5vh">vTaskDelayUntil() does not remove variability.</h3><p class="t-body-sm">It maintains periodic wake targets if jobs finish on time; it cannot bound preemption or host execution time.</p></div>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr;gap:1.2vw 1.4vw;align-items:start;padding:1.7vh 0;border-top:1px solid var(--border-subtle);border-bottom:2px solid var(--accent)">
            <div style="font-family:var(--sans);font-weight:200;font-size:min(3.7vw,6.6vh);line-height:.9;color:var(--accent-ink)">Q3</div>
            <div><h3 style="font-family:var(--sans),var(--sans-zh);font-weight:500;font-size:max(min(17px,2.36vh),min(1.65vw,2.94vh));line-height:1.2;color:var(--accent-ink);margin-bottom:.5vh">Hosted results cannot prove hard real time.</h3><p class="t-body-sm">No bare-metal interrupt latency or absolute WCET claim; relative tick-level scheduling behavior is supported.</p></div>
          </div>
        </div>
        <div data-anim="foot" class="t-meta" style="color:var(--text-helper);text-align:right"><a href="Project01_Report.pdf" style="color:inherit">PROJECT REPORT PDF</a> · LIU &amp; LAYLAND (1973) · QUESTIONS</div>
      </div>
    </div>
  </div>
</section>
"""
    for key, value in images.items():
        slides = slides.replace(key, value)
    return slides


SPEAKER_NOTES = [
    {
        "id": "cover", "title": "Real-Time Task Scheduling and Priority Analysis",
        "section": "Opening", "minutes": 0.3,
        "purpose": "Introduce the exact project and its experimental focus.",
        "talk": [
            "Name the three mechanisms in scope: fixed priorities, periodic releases, and preemption.",
            "Frame the project as a FreeRTOS scheduling study, not a hardware WCET certification.",
            "Set up the main question: what changes when only the static priority order changes?",
        ],
        "transition": "State the workload and the questions the study was designed to answer.",
    },
    {
        "id": "study-objective", "title": "Same CPU work. Different priority. Different outcome.",
        "section": "Problem context", "minutes": 0.55,
        "purpose": "Explain the controlled comparison and the size of the evidence base.",
        "talk": [
            "The objective is to measure priority, periodic release, and load effects on response time, jitter, and misses.",
            "Compare RMS with reversed urgency while using identical work units for each task and utilization case.",
            "The run matrix has 18 cases, 12,600 periodic jobs, three tasks, and no dropped switch events.",
        ],
        "transition": "Before showing measurements, establish the theoretical comparison.",
    },
    {
        "id": "scheduling-theory", "title": "RMS protects the shortest period first",
        "section": "Scheduling theory", "minutes": 0.8,
        "purpose": "Contrast RMS guarantees with blocking under the inverted order.",
        "talk": [
            "The three-task Liu–Layland sufficient bound is 77.98%; the 35% and 68% targets are below it.",
            "The periods are harmonic, so ideal zero-overhead response-time analysis reaches 100% utilization.",
            "At medium load, C3 plus C2 is 64 ticks; adding T1's 12 ticks gives response at least 76, exceeding D1=50.",
            "The inverted experiment reverses urgency; no mutex is involved.",
        ],
        "transition": "Now define every task budget and priority used in the experiment.",
    },
    {
        "id": "task-matrix", "title": "One harmonic workload. Two policies.",
        "section": "Experimental design", "minutes": 0.65,
        "purpose": "Make periods, deadlines, execution budgets, and priorities explicit.",
        "talk": [
            "T1, T2, and T3 use periods and deadlines of 50, 100, and 200 ticks.",
            "Read each low/medium/high C budget from the task blocks.",
            "RMS priorities are 4, 3, 2; inverted priorities are 2, 3, 4, with T2 unchanged.",
        ],
        "transition": "The matrix is controlled by calibration and low-perturbation instrumentation.",
    },
    {
        "id": "implementation", "title": "Measure scheduling without task-side I/O",
        "section": "Implementation", "minutes": 0.9,
        "purpose": "Explain the FreeRTOS configuration, calibration, and lock-free tracing design.",
        "talk": [
            "The preemptive GCC_POSIX kernel runs at a configured 1,000 Hz with heap_4; a coordinator aligns releases at tick 20.",
            "A 200 ms warm-up and one calibration produce 1,753,521 iterations per measured tick.",
            "Identical --iters-per-tick settings preserve work_units across priority policies.",
            "Tasks record switches/jobs into atomic in-memory buffers; the program flushes CSV after vTaskEndScheduler().",
            "Avoiding printf() inside tasks prevents libc mutex deadlocks and measurement jitter.",
        ],
        "transition": "The next slide shows how the 18-run dataset was checked.",
    },
    {
        "id": "correctness", "title": "All six checks passed across 18 runs",
        "section": "Validation", "minutes": 0.5,
        "purpose": "Show that releases, workload constancy, timestamps, miss flags, and traces were verified.",
        "talk": [
            "Every run includes at least 100 releases of each task.",
            "All 12,600 jobs match configured periods and identical policy-pair work units.",
            "There are zero early wakeups, causal/deadline-flag mismatches, or dropped trace events.",
        ],
        "transition": "The project also includes a live run and an interactive compiler/simulator.",
    },
    {
        "id": "live-workbench", "title": "Run the comparison. Open the source.",
        "section": "Live demonstration", "minutes": 0.7,
        "purpose": "Show the existing local native workbench and how to start it.",
        "talk": [
            "make demo calibrates the Mac, runs a 2,000-tick medium RMS/inverted comparison, and refreshes the Gantt chart.",
            "For interactive controls, run make build and make serve in the project folder.",
            "The embedded workbench edits task parameters, plays the trace, reports metrics, and offers FreeRTOSConfig.h/src/main.c compile and restore controls.",
        ],
        "transition": "Return to the aggregate results: first the response tail and jitter.",
    },
    {
        "id": "medium-response", "title": "The deadline is 50 ticks",
        "section": "Results · medium load", "minutes": 0.7,
        "purpose": "Show the medium-load T1 mean/P95 response shift.",
        "talk": [
            "These are three-repeat aggregate values for T1 at the 68% target.",
            "RMS mean/P95 response is 12.40/13.0 ticks; inverted is 45.05/83.0.",
            "The inverted P95 is 166% of D1; its average miss rate is 25.67%.",
        ],
        "transition": "The same tail amplification becomes more severe across utilization targets.",
    },
    {
        "id": "load-sweep", "title": "Inverted priority amplifies the response tail",
        "section": "Results · utilization sweep", "minutes": 0.75,
        "purpose": "Compare T1 P95 response and jitter range across all target loads.",
        "talk": [
            "The chart summarizes T1 P95 response and jitter range at 35%, 68%, and 92% targets.",
            "Inverted T1 jitter range is 44.67, 90.0, and 478.67 ticks; RMS remains at 2.67, 6.67, and 5.67.",
            "At high load, inverted T1 P95 reaches 501 ticks, about ten times its 50-tick deadline.",
        ],
        "transition": "Next compare deadline misses for all tasks and verify measured host busy time.",
    },
    {
        "id": "misses-and-busy", "title": "Under overload, priority decides who is protected",
        "section": "Results · misses and utilization", "minutes": 0.75,
        "purpose": "Show all task miss rates and host busy utilization across load targets.",
        "talk": [
            "Each cell gives mean deadline-miss percentage across three repeats, RMS first and inverted second.",
            "At medium load, only inverted T1 misses, at 25.67%.",
            "At high load, RMS protects T1/T2 but T3 misses 99.33%; inverted protects T3 while T1 misses 99.75% and T2 2.17%.",
            "Measured host busy time is close across policy pairs and saturates at 100% for the 92% target.",
        ],
        "transition": "The per-tick trace shows how an inverted run gets T1 past its first deadline.",
    },
    {
        "id": "preemption-trace", "title": "See the blocking happen",
        "section": "Scheduler trace", "minutes": 0.7,
        "purpose": "Link the aggregate miss rate to one representative medium-load hyperperiod.",
        "talk": [
            "The plot is one representative run over the first 200 ticks after synchronized release.",
            "RMS preempts T3 and completes T1's first job at +15 ticks.",
            "Inverted priority lets T3 then T2 execute first; T1 starts at +71 and completes at +97, after D1=+50.",
            "The dashed markers are T1 deadlines, 50 ticks apart.",
        ],
        "transition": "The final diagnostic connects release lateness to host execution-time variability.",
    },
    {
        "id": "release-variability", "title": "Fixed work does not erase timing noise",
        "section": "Release variability", "minutes": 0.65,
        "purpose": "Explain the per-release response pattern, host CPU-time variation, and vTaskDelayUntil limits.",
        "talk": [
            "The left plot shows the first 100 T1 releases in one medium-load run; inverted priorities produce repeating late-response spikes.",
            "The right plot shows T1 thread CPU time from all 18 runs even though policy pairs hold work_units constant.",
            "vTaskDelayUntil prevents cumulative wakeup drift only when jobs finish on time; it cannot remove preemption or host noise.",
            "An overrun returns immediately and carries lateness into later releases.",
        ],
        "transition": "Close by answering the three required analysis questions and defining the host-port boundary.",
    },
    {
        "id": "conclusions", "title": "Answers to Q1–Q3",
        "section": "Viva synthesis", "minutes": 0.6,
        "purpose": "Summarize priority effects, periodic-release behavior, and claims the host port cannot support.",
        "talk": [
            "Q1: reversed urgency makes short-deadline T1 wait behind longer tasks and amplifies lateness/jitter.",
            "Q2: vTaskDelayUntil controls periodic wake targets; it does not bound execution time or prevent overrun carryover.",
            "Q3: the macOS POSIX host supports relative tick-level comparisons, not bare-metal interrupt latency, hard real-time determinism, or absolute WCET.",
        ],
        "transition": "Open the floor for questions.",
    },
]


def main():
    if not TEMPLATE.is_file():
        raise SystemExit(f"Swiss template not found: {TEMPLATE}")
    trace_bytes = make_trace_chart()
    response_bytes = make_response_jitter_chart()
    variability_bytes = make_variability_chart()
    images = {
        "TRACE_IMAGE": base64.b64encode(trace_bytes).decode("ascii"),
        "RESPONSE_IMAGE": base64.b64encode(response_bytes).decode("ascii"),
        "VARIABILITY_IMAGE": base64.b64encode(variability_bytes).decode("ascii"),
    }

    html_doc = TEMPLATE.read_text(encoding="utf-8")
    html_doc = re.sub(
        r"<title>.*?</title>",
        "<title>Real-Time Task Scheduling and Priority Analysis · Project 01</title>",
        html_doc,
        count=1,
        flags=re.DOTALL,
    )
    slides = build_slides(images)
    start = html_doc.index("<!-- SLIDES_HERE")
    end = html_doc.index("\n</div>\n\n<div id=\"nav\"></div>", start)
    html_doc = html_doc[:start] + slides + html_doc[end:]

    notes_start = html_doc.index("const SPEAKER_NOTES = [")
    notes_end_marker = "window.__SPEAKER_NOTES__ = SPEAKER_NOTES;"
    notes_end = html_doc.index(notes_end_marker, notes_start) + len(notes_end_marker)
    notes_js = (
        "const SPEAKER_NOTES = "
        + json.dumps(SPEAKER_NOTES, ensure_ascii=False, indent=2)
        + ";\nwindow.__SPEAKER_NOTES__ = SPEAKER_NOTES;"
    )
    html_doc = html_doc[:notes_start] + notes_js + html_doc[notes_end:]

    integration = r"""
<script>
(() => {
  const loadButton = document.getElementById('loadWorkbenchFrame');
  const frame = document.getElementById('workbenchFrame');
  const placeholder = document.getElementById('workbenchPlaceholder');
  if (!loadButton || !frame || !placeholder) return;
  loadButton.addEventListener('click', () => {
    frame.src = 'http://127.0.0.1:8765/';
    placeholder.style.display = 'none';
  });
})();
</script>
"""
    html_doc = html_doc.replace("</body>", integration + "\n</body>", 1)

    if "[必填]" in html_doc:
        raise SystemExit("Template placeholder remains in the generated deck.")
    slides_in_deck = re.findall(r'<section class="slide\b', slides)
    ids_in_deck = re.findall(r'data-slide-id="([^"]+)"', slides)
    ids_in_notes = [item["id"] for item in SPEAKER_NOTES]
    if len(slides_in_deck) != 13:
        raise SystemExit(f"Expected 13 slides, found {len(slides_in_deck)}.")
    if ids_in_deck != ids_in_notes:
        raise SystemExit(f"Speaker notes IDs do not match slide order: {ids_in_deck} != {ids_in_notes}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(html_doc, encoding="utf-8")
    total_minutes = sum(item["minutes"] for item in SPEAKER_NOTES)
    print(f"Created {OUTPUT}")
    print(f"Slides: {len(slides_in_deck)} · talk plan: {total_minutes:.2f} minutes")
    print(f"Charts: {TRACE_CHART.name}, {RESPONSE_CHART.name}, {VARIABILITY_CHART.name}")


if __name__ == "__main__":
    main()
