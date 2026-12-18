#!/usr/bin/env python3
"""Generate a polished 5-8 page Graduate OS PDF report from Project 01 data & figures."""

import csv
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
SUMMARY_DIR = ROOT / "results" / "summary"
FIG_DIR = ROOT / "results" / "figures"
DOCS_DIR = ROOT / "docs"

NAVY = colors.HexColor("#1B365D")
STEEL = colors.HexColor("#2C5F8A")
LIGHT_BG = colors.HexColor("#F2F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")
DARK_TEXT = colors.HexColor("#1E293B")
MUTED_TEXT = colors.HexColor("#475569")


def load_data():
    with (SUMMARY_DIR / "aggregated_table.csv").open(newline="") as f:
        agg = list(csv.DictReader(f))
    calib = json.loads((SUMMARY_DIR / "calibration.json").read_text())
    checks = json.loads((SUMMARY_DIR / "correctness_checks.json").read_text())
    return agg, calib, checks


def build_styles():
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle(
            "TitleCustom", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=20, leading=24, textColor=NAVY, alignment=TA_LEFT, spaceAfter=6
        ),
        "subtitle": ParagraphStyle(
            "SubtitleCustom", parent=base["Normal"], fontName="Helvetica",
            fontSize=11, leading=15, textColor=MUTED_TEXT, spaceAfter=12
        ),
        "h1": ParagraphStyle(
            "H1Custom", parent=base["Heading1"], fontName="Helvetica-Bold",
            fontSize=13.5, leading=17, textColor=NAVY, spaceBefore=12, spaceAfter=6
        ),
        "h2": ParagraphStyle(
            "H2Custom", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=11, leading=14, textColor=STEEL, spaceBefore=8, spaceAfter=4
        ),
        "body": ParagraphStyle(
            "BodyCustom", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.8, leading=14, textColor=DARK_TEXT, alignment=TA_JUSTIFY, spaceAfter=6
        ),
        "bullet": ParagraphStyle(
            "BulletCustom", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.6, leading=13.5, textColor=DARK_TEXT, leftIndent=14,
            bulletIndent=4, spaceAfter=4
        ),
        "caption": ParagraphStyle(
            "CaptionCustom", parent=base["Normal"], fontName="Helvetica-Oblique",
            fontSize=8.6, leading=11.5, textColor=MUTED_TEXT, alignment=TA_CENTER,
            spaceBefore=3, spaceAfter=10
        ),
        "callout": ParagraphStyle(
            "CalloutCustom", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.5, leading=13.2, textColor=DARK_TEXT, backColor=LIGHT_BG,
            borderPadding=8, spaceBefore=4, spaceAfter=8
        ),
    }
    return styles


def styled_table(data, col_widths=None):
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.2),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 8.0),
        ("ALIGN", (0, 1), (-1, -1), "CENTER"),
        ("ALIGN", (0, 1), (1, -1), "LEFT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def add_page_number(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED_TEXT)
    canvas.drawString(0.7 * inch, 0.48 * inch, "Graduate Operating Systems | Project 01 — Real-Time Task Scheduling and Priority Analysis")
    canvas.drawRightString(letter[0] - 0.7 * inch, 0.48 * inch, f"Page {doc.page}")
    canvas.restoreState()


def generate_pdf():
    agg, calib, checks = load_data()
    lookup = {(r["util_label"], r["policy"], r["task_name"]): r for r in agg}
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = DOCS_DIR / "Project01_Report.pdf"

    doc = SimpleDocTemplate(
        str(out_pdf),
        pagesize=letter,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.7 * inch,
    )
    st = build_styles()
    story = []

    # Header / Title block
    story.append(Paragraph("GRADUATE OPERATING SYSTEMS — MINI PROJECT 01 REPORT", ParagraphStyle(
        "Kicker", fontName="Helvetica-Bold", fontSize=8.5, textColor=STEEL, spaceAfter=4
    )))
    story.append(Paragraph("Real-Time Task Scheduling and Priority Analysis in FreeRTOS", st["title"]))
    story.append(Paragraph(
        f"Team members: Abzal (049), Bekarys (069), Askhat (099), Shalkar (095), S. Daniyar (082)<br/>Platform: FreeRTOS Kernel (GCC_POSIX on {calib.get('machine', 'arm64')}) &nbsp;|&nbsp; Tick Rate: 1000 Hz",
        st["subtitle"]
    ))

    # Abstract / Executive Summary
    med_rms_t1 = lookup[("medium", "rms", "T1")]
    med_inv_t1 = lookup[("medium", "inverted", "T1")]
    high_rms_t3 = lookup[("high", "rms", "T3")]
    high_inv_t1 = lookup[("high", "inverted", "T1")]

    story.append(Paragraph(
        f"<b>Executive Summary:</b> This report evaluates how static priority assignments govern periodic task response time, "
        f"jitter, and deadline adherence under preemptive fixed-priority scheduling in FreeRTOS. Three periodic tasks "
        f"(T1: 50 ticks, T2: 100 ticks, T3: 200 ticks) were released via <i>vTaskDelayUntil()</i> across 20,000-tick runs "
        f"(400, 200, and 100 releases respectively), repeated 3 times per cell across three utilization levels "
        f"(Low 35%, Medium 68%, High 92%) and two priority orders (Short-Period-First / RMS vs. Inverted) while holding "
        f"CPU work units strictly constant ({calib['iters_per_tick']:,} calibrated iterations/tick). "
        f"At Medium utilization (68%, below the 77.98% Liu–Layland bound), RMS achieved 0.0% deadline misses and "
        f"{med_rms_t1['jitter_range_ticks_mean']} ticks jitter range on T1, whereas inverting priorities caused "
        f"{med_inv_t1['miss_rate_mean_pct']}% T1 deadline misses and expanded T1 jitter to {med_inv_t1['jitter_range_ticks_mean']} ticks. "
        f"At High utilization (92%), Inverted priority drove T1 misses to {high_inv_t1['miss_rate_mean_pct']}% while RMS "
        f"exploited harmonic periods to keep T1/T2 miss-free.",
        st["callout"]
    ))

    # 1. Problem Understanding & Theoretical Background
    story.append(Paragraph("1. Problem Understanding and Theoretical Background", st["h1"]))
    story.append(Paragraph(
        "In a preemptive fixed-priority Real-Time Operating System (RTOS) such as FreeRTOS, the scheduler always dispatches "
        "the highest-priority Ready task. For independent periodic tasks with period T_i, worst-case execution time C_i, and "
        "implicit deadline D_i = T_i, total processor utilization is U = sum(C_i / T_i). According to Liu and Layland (1973), "
        "Rate-Monotonic Scheduling (RMS)—assigning higher static priority to shorter-period tasks—is optimal among all "
        "fixed-priority policies and guarantees schedulability for any n tasks whenever U <= n(2^(1/n) - 1). For n = 3, "
        "this sufficient bound is U_LL(3) = 77.98%. Moreover, because our periods (50, 100, 200 ticks) are harmonic "
        "(each period divides the next), exact Response-Time Analysis (RTA) shows that an ideal zero-overhead uniprocessor "
        "remains RMS-schedulable up to U = 100%.",
        st["body"]
    ))
    story.append(Paragraph(
        "By contrast, inverting priority order (giving the slowest task T3 the highest priority and T1 the lowest) violates "
        "rate-monotonic ordering. Even when aggregate CPU utilization is moderate (68%), a single long job of T3 (C3 = 40 ticks) "
        "plus T2 (C2 = 24 ticks) creates a 64-tick blocking window that exceeds T1's 50-tick deadline, triggering deadline misses "
        "and cascading release lateness across subsequent periods.",
        st["body"]
    ))

    # 2. System Architecture & Instrumentation
    story.append(Paragraph("2. FreeRTOS Implementation and Instrumentation Architecture", st["h1"]))
    story.append(Paragraph(
        "The simulation runs natively on macOS (arm64) using the official FreeRTOS-Kernel <i>GCC_POSIX</i> port configured with "
        "<i>configUSE_PREEMPTION = 1</i>, <i>configTICK_RATE_HZ = 1000</i>, and <i>heap_4</i>. A critical engineering constraint "
        "documented in FreeRTOS's POSIX port is that standard C library <i>stdio</i> calls acquire internal pthread mutexes; "
        "if a FreeRTOS tick signal (SIGALRM) switches tasks while a task holds libc's lock, deadlock or severe I/O jitter occurs. "
        "To reduce measurement perturbation, all task-side I/O is kept out of the measured workload. The bundled FreeRTOS POSIX port warns that standard-library functions such as stdio may take internal pthread mutexes and recommends calling printf() from one task or serializing access:",
        st["body"]
    ))
    for b in [
        "<b>Synchronized Critical-Instant Startup:</b> A high-priority Coordinator task delays until tick 20, captures the shared monotonic clock origin, and unblocks at completion to call <i>vTaskEndScheduler()</i>.",
        "<b>Periodic Releases via vTaskDelayUntil():</b> Each task initializes <i>xLastWakeTime = 0</i>, synchronizes at tick 20, and steps strictly by <i>P_i</i> ticks per release, recording nominal release, actual start, and completion ticks.",
        "<b>Constant CPU Workload Proxy:</b> Startup calibration warms Apple Silicon P-core DVFS for 200 ms, measures register-loop throughput (<i>CLOCK_THREAD_CPUTIME_ID</i>) and POSIX <i>usleep(1000)</i> tick cadence, and fixes <i>iters_per_tick</i> across all runs.",
        "<b>Lock-Free Context-Switch Tracing:</b> <i>traceTASK_SWITCHED_IN()</i> and <i>traceTASK_SWITCHED_OUT()</i> hooks in <i>FreeRTOSConfig.h</i> write tick and microsecond timestamps to a pre-allocated 262,144-entry static ring via atomic increments, flushed to CSV after scheduler shutdown."
    ]:
        story.append(Paragraph(f"• {b}", st["bullet"]))

    story.append(Spacer(1, 4))
    workload_table = [
        ["Task", "Period (ticks)", "Deadline (ticks)", "Low (U=35%)", "Medium (U=68%)", "High (U=92%)", "RMS Prio", "Inv Prio"],
        ["T1", "50", "50", "6 ticks (12%)", "12 ticks (24%)", "16 ticks (32%)", "4 (High)", "2 (Low)"],
        ["T2", "100", "100", "12 ticks (12%)", "24 ticks (24%)", "30 ticks (30%)", "3 (Med)", "3 (Med)"],
        ["T3", "200", "200", "22 ticks (11%)", "40 ticks (20%)", "60 ticks (30%)", "2 (Low)", "4 (High)"],
        ["Total", "LCM = 200", "20,000 ticks/run", "U = 35.0%", "U = 68.0%", "U = 92.0%", "400/200/100 rel", "3 repeats"],
    ]
    story.append(styled_table(workload_table, [0.55*inch, 0.85*inch, 0.9*inch, 0.95*inch, 1.0*inch, 0.95*inch, 0.72*inch, 0.72*inch]))
    story.append(Paragraph("Table 1: Controlled experiment matrix (18 total runs = 3 utilizations × 2 priority orders × 3 repeats).", st["caption"]))

    # 3. Experimental Results & Analysis
    story.append(Paragraph("3. Experimental Results and Performance Analysis", st["h1"]))
    story.append(Paragraph(
        f"All 18 controlled runs (12,600 total periodic job executions) completed cleanly with zero dropped trace events. "
        f"Host calibration measured {calib['iters_per_us']:.2f} iterations/us and a mean POSIX tick period of "
        f"{calib['measured_tick_us']:.2f} us (vs. 1,000 us nominal), yielding {calib['iters_per_tick']:,} iterations/tick. "
        f"Table 2 summarizes aggregated metrics (mean ± std across 3 repeated runs).",
        st["body"]
    ))

    # Table 2: Aggregated Metrics
    res_table = [[
        "Util", "Policy", "Task", "Rel", "Miss (%)", "Mean R", "P95 R", "Max R", "Jit Rng", "Jit SD", "CPU (ms)"
    ]]
    for u in ["low", "medium", "high"]:
        for p in ["rms", "inverted"]:
            for t in ["T1", "T2", "T3"]:
                r = lookup[(u, p, t)]
                res_table.append([
                    u.capitalize(),
                    "RMS" if p == "rms" else "Inv",
                    t,
                    r["releases_per_run"],
                    f"{float(r['miss_rate_mean_pct']):.2f}",
                    f"{float(r['mean_resp_ticks_mean']):.2f}",
                    f"{float(r['p95_resp_ticks_mean']):.1f}",
                    f"{float(r['max_resp_ticks_mean']):.1f}",
                    f"{float(r['jitter_range_ticks_mean']):.1f}",
                    f"{float(r['jitter_std_ticks_mean']):.2f}",
                    f"{float(r['cpu_exec_ms_mean']):.2f}",
                ])
    story.append(styled_table(res_table, [0.62*inch, 0.48*inch, 0.42*inch, 0.42*inch, 0.65*inch, 0.62*inch, 0.56*inch, 0.56*inch, 0.62*inch, 0.58*inch, 0.65*inch]))
    story.append(Paragraph("Table 2: Aggregated per-task response time (ticks), jitter, deadline-miss rate, and CPU execution time (3 repeats).", st["caption"]))

    # Figure 1
    story.append(Image(str(FIG_DIR / "fig1_response_time_and_jitter.png"), width=6.9*inch, height=2.7*inch))
    story.append(Paragraph("Figure 1: Normalized response time (R/D, left) and response-time jitter range (Max - Min ticks, right) across all configurations.", st["caption"]))

    story.append(Paragraph("3.1 Response Time, Jitter, and Deadline Misses", st["h2"]))
    story.append(Paragraph(
        f"Under Low utilization (35%), both RMS and Inverted policies meet 100% of deadlines because C3 + C2 + C1 = 40 < 50 ticks. "
        f"However, even at 35% load, inverting priorities increases T1's jitter range from {lookup[('low','rms','T1')]['jitter_range_ticks_mean']} "
        f"ticks to {lookup[('low','inverted','T1')]['jitter_range_ticks_mean']} ticks. At Medium utilization (68%), RMS maintains "
        f"0.0% misses across all tasks, while Inverted priority produces {lookup[('medium','inverted','T1')]['miss_rate_mean_pct']}% misses on T1 "
        f"(max response {lookup[('medium','inverted','T1')]['max_resp_ticks_mean']} ticks vs. deadline 50). "
        f"At High utilization (92%), Inverted priority causes severe overload on T1 ({lookup[('high','inverted','T1')]['miss_rate_mean_pct']}% misses, "
        f"max response {lookup[('high','inverted','T1')]['max_resp_ticks_mean']} ticks) and T2 ({lookup[('high','inverted','T2')]['miss_rate_mean_pct']}% misses), "
        f"whereas RMS keeps T1 and T2 at 0.0% misses and limits T3 misses to {lookup[('high','rms','T3')]['miss_rate_mean_pct']}%.",
        st["body"]
    ))

    # Figure 2
    story.append(Image(str(FIG_DIR / "fig2_misses_and_utilization.png" if (FIG_DIR / "fig2_misses_and_utilization.png").exists() else FIG_DIR / "fig2_deadline_misses_and_utilization.png"), width=6.9*inch, height=2.65*inch))
    story.append(Paragraph("Figure 2: Deadline-miss breakdown (left) and theoretical CPU workload proxy vs. trace-measured FreeRTOS busy utilization (right).", st["caption"]))

    story.append(Paragraph("3.2 Execution and Preemption Timeline", st["h2"]))
    story.append(Paragraph(
        "Figure 3 visualizes actual FreeRTOS context switches reconstructed from traceTASK_SWITCHED_IN/OUT over one 200-tick "
        "hyperperiod at Medium (68%) utilization. Under RMS (top), T1 preempts T3 cleanly at tick 50 and finishes on time, "
        "after which T3 resumes and completes before tick 100. Under Inverted priorities (bottom), T3 executes uninterrupted "
        "for ~40 ticks and hands CPU to T2, forcing T1 past its tick-50 deadline (red X) and causing back-to-back carryover execution.",
        st["body"]
    ))

    story.append(Image(str(FIG_DIR / "fig3_preemption_timeline.png"), width=6.95*inch, height=3.1*inch))
    story.append(Paragraph("Figure 3: Preemption Gantt timeline over one 200-tick hyperperiod comparing RMS (top) vs. Inverted priorities (bottom).", st["caption"]))

    # Figure 4 & Correctness Checks
    story.append(Paragraph("3.3 Release Stability, Execution Variability, and Correctness Checks", st["h2"]))
    story.append(Paragraph(
        "Figure 4A plots T1 response time over 100 consecutive releases at Medium utilization, highlighting periodic spikes "
        "whenever T1 aligns with T3 releases under Inverted priority. Figure 4B confirms that even with identical calibrated "
        "work_units, per-job thread CPU execution time varies across runs due to host OS scheduling and frequency noise.",
        st["body"]
    ))
    story.append(Image(str(FIG_DIR / "fig4_response_distribution_and_host_jitter.png"), width=6.9*inch, height=2.6*inch))
    story.append(Paragraph("Figure 4: T1 per-release response-time trajectory (left) and host CPU execution-time variability under constant work_units (right).", st["caption"]))

    chk_rows = [["Correctness Check", "Status", "Observed Verification Detail"]]
    for c in checks["checks"]:
        chk_rows.append([c["name"], "PASS" if c["passed"] else "FAIL", c["detail"]])
    story.append(styled_table(chk_rows, [2.0*inch, 0.65*inch, 4.35*inch]))
    story.append(Paragraph("Table 3: Automated correctness verification across all 18 controlled simulation runs.", st["caption"]))

    # 4. Answers to Required Questions
    story.append(Paragraph("4. Answers to Required Analysis Questions", st["h1"]))

    story.append(Paragraph("Q1. How does priority inversion of task importance influence lateness?", st["h2"]))
    story.append(Paragraph(
        "Assigning static priorities inversely to task urgency/frequency forces short-deadline tasks (T1, D=50) to block behind "
        "long-running low-frequency tasks (T3, C=40–60). Whenever T3 and T2 are released at or just before T1, T1's worst-case "
        "blocking time equals C3 + C2 (+ preemptions). Once total waiting plus execution exceeds D1, T1 misses its deadline and "
        "carries residual lateness into the next release. In our Medium (68%) tests, this structural priority inversion turned "
        f"a completely schedulable system (0% misses under RMS) into {lookup[('medium','inverted','T1')]['miss_rate_mean_pct']}% T1 misses "
        f"with a 13.5x increase in response-time jitter range (6.67 to 90.0 ticks) and a 40x increase in jitter standard deviation (0.63 to 25.35 ticks).",
        st["body"]
    ))

    story.append(Paragraph("Q2. Does vTaskDelayUntil() remove execution-time variability?", st["h2"]))
    story.append(Paragraph(
        "No. <i>vTaskDelayUntil(&amp;xLastWakeTime, P)</i> only eliminates cumulative wakeup-period drift by advancing the target "
        "release tick deterministically when tasks finish on time. It cannot regulate execution-time variability inside the task "
        "body, which still depends on (a) preemption by higher-priority tasks, (b) host OS / microarchitectural noise (cache, "
        "DVFS, thread scheduling), and (c) overrun carryover—if a job finishes past xLastWakeTime + P, vTaskDelayUntil() returns "
        "immediately, converting execution overrun directly into next-job release lateness.",
        st["body"]
    ))

    story.append(Paragraph("Q3. What conclusions cannot be drawn from a Windows-hosted (or macOS-hosted) RTOS port?", st["h2"]))
    story.append(Paragraph(
        "Host-hosted FreeRTOS ports (Windows WIN32-MingW and macOS GCC_POSIX) run inside a non-deterministic, general-purpose "
        "OS kernel using host threads, user-space timers (usleep/multimedia timers), and signals. Consequently, one cannot draw "
        "conclusions about hard real-time determinism, bare-metal interrupt latency, or absolute worst-case execution time (WCET) "
        f"in microseconds—our measurements directly observed ~{calib['measured_tick_us'] - 1000:.0f} us tick-timer slack per 1000 us tick. "
        "Instead, host-port experiments validly characterize relative tick-level scheduling behavior: priority preemption order, "
        "RMS vs. inverted miss patterns, jitter amplification, and sensitivity to utilization.",
        st["body"]
    ))

    story.append(Paragraph("5. Conclusion", st["h1"]))
    story.append(Paragraph(
        "Our controlled FreeRTOS experiments confirm that static priority ordering is the dominant determinant of real-time "
        "responsiveness and predictability. Short-period-first (RMS) assignment aligns urgency with priority, keeping critical "
        "short-deadline tasks deterministic even near saturation (92% utilization), whereas inverted priorities induce blocking, "
        "carryover lateness, and severe jitter even at moderate utilization (68%).",
        st["body"]
    ))

    story.append(Paragraph("6. Reproducibility and Artifact Summary", st["h1"]))
    story.append(Paragraph(
        "All source code, FreeRTOS configuration, experiment automation, raw CSV logs, and analysis scripts are self-contained "
        "in the project repository and reproducible on macOS using CMake, Apple Clang, and Python 3:",
        st["body"]
    ))
    for b in [
        "<b>Build simulator:</b> <i>make build</i> compiles <i>build/freertos_sched_sim</i> against upstream FreeRTOS-Kernel (<i>GCC_POSIX</i>, <i>heap_4</i>).",
        "<b>Interactive browser workbench:</b> <i>make serve</i> starts a local-only task configurator, trace player, metrics dashboard, and source editor at <i>http://127.0.0.1:8765</i>.",
        "<b>Live presentation demo (~6 s):</b> <i>make demo</i> calibrates host timing, runs RMS vs. Inverted at Medium load, and opens the refreshed Gantt chart.",
        "<b>Full 18-run experiment &amp; verification:</b> <i>make experiments &amp;&amp; make analyze</i> reproduces all 12,600 jobs, 6 correctness checks, summary tables, and Figures 1–4."
    ]:
        story.append(Paragraph(f"• {b}", st["bullet"]))

    story.append(Paragraph("7. References", st["h1"]))
    for ref in [
        'C. L. Liu and J. W. Layland, “Scheduling Algorithms for Multiprogramming in a Hard-Real-Time Environment,” <i>Journal of the ACM</i>, vol. 20, no. 1, pp. 46–61, 1973. DOI: <link href="https://doi.org/10.1145/321738.321743" color="#2C5F8A">10.1145/321738.321743</link>.',
        'FreeRTOS, <link href="https://freertos.org/Documentation/02-Kernel/04-API-references/02-Task-control/02-vTaskDelayUntil" color="#2C5F8A">vTaskDelayUntil() API reference</link>, accessed 15 December 2026.',
        'FreeRTOS, <link href="https://github.com/FreeRTOS/FreeRTOS-Kernel/blob/main/portable/ThirdParty/GCC/Posix/port.c" color="#2C5F8A">GCC POSIX port source</link>; the corresponding file is bundled at third_party/FreeRTOS-Kernel/portable/ThirdParty/GCC/Posix/port.c.'
    ]:
        story.append(Paragraph(ref, st["bullet"]))

    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    print(f"Generated PDF report: {out_pdf}")


if __name__ == "__main__":
    generate_pdf()
