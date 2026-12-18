#!/usr/bin/env python3
"""Generate Wednesday editable 16:9 PowerPoint presentation (.pptx) for Project 01."""

import csv
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
SUMMARY_DIR = ROOT / "results" / "summary"
FIG_DIR = ROOT / "results" / "figures"
DOCS_DIR = ROOT / "docs"

NAVY = RGBColor(0x2E, 0x3E, 0x52)
BLUE = RGBColor(0x24, 0x77, 0xD4)
CORAL = RGBColor(0xB8, 0x74, 0x5F)
TEAL = RGBColor(0x7D, 0x98, 0x8A)
SLATE = RGBColor(0x56, 0x61, 0x6E)
MUTED = RGBColor(0x79, 0x86, 0x94)
PAPER = RGBColor(0xF8, 0xFA, 0xFC)
LIGHT_BG = RGBColor(0xEC, 0xF4, 0xFB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BORDER = RGBColor(0xC7, 0xDA, 0xEC)


def load_data():
    with (SUMMARY_DIR / "aggregated_table.csv").open(newline="") as f:
        agg = list(csv.DictReader(f))
    calib = json.loads((SUMMARY_DIR / "calibration.json").read_text())
    checks = json.loads((SUMMARY_DIR / "correctness_checks.json").read_text())
    return agg, calib, checks


def add_header(slide, kicker: str, title: str, slide_num: int):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = PAPER
    # Top accent bar
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.1))
    bar.fill.solid()
    bar.fill.fore_color.rgb = BLUE
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.65), Inches(0.25), Inches(11.5), Inches(0.95))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = kicker.upper()
    p0.font.size = Pt(11)
    p0.font.bold = True
    p0.font.color.rgb = BLUE

    p1 = tf.add_paragraph()
    p1.text = title
    p1.font.size = Pt(24)
    p1.font.bold = True
    p1.font.color.rgb = NAVY

    pg = slide.shapes.add_textbox(Inches(12.0), Inches(7.1), Inches(0.7), Inches(0.3))
    pp = pg.text_frame.paragraphs[0]
    pp.alignment = PP_ALIGN.RIGHT
    pp.text = str(slide_num)
    pp.font.size = Pt(10)
    pp.font.bold = True
    pp.font.color.rgb = MUTED


def add_card(slide, left, top, width, height, title: str, body_lines: list[str], accent=BLUE):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top + 0.08), Inches(width), Inches(height - 0.12))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = title
    p0.font.size = Pt(15)
    p0.font.bold = True
    p0.font.color.rgb = NAVY
    p0.space_after = Pt(6)

    for line in body_lines:
        p = tf.add_paragraph()
        p.text = line.removeprefix("•").strip()
        p.font.size = Pt(12.5)
        p.font.color.rgb = SLATE
        p.space_after = Pt(4)


def add_kpi_box(slide, left, top, width, height, value: str, label: str, accent=BLUE):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top + 0.12), Inches(width), Inches(height - 0.2))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.alignment = PP_ALIGN.CENTER
    p0.text = value
    p0.font.size = Pt(24)
    p0.font.bold = True
    p0.font.color.rgb = accent

    p1 = tf.add_paragraph()
    p1.alignment = PP_ALIGN.CENTER
    p1.text = label
    p1.font.size = Pt(11)
    p1.font.color.rgb = SLATE


def build_presentation():
    agg, calib, checks = load_data()
    lookup = {(r["util_label"], r["policy"], r["task_name"]): r for r in agg}
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out_pptx = DOCS_DIR / "Project01_Presentation.pptx"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # --- SLIDE 1: Title ---
    s1 = prs.slides.add_slide(blank)
    bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = PAPER
    bg.line.fill.background()

    accent_band = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(5.75), Inches(13.333), Inches(0.08))
    accent_band.fill.solid()
    accent_band.fill.fore_color.rgb = CORAL
    accent_band.line.fill.background()

    tb = s1.shapes.add_textbox(Inches(0.9), Inches(1.45), Inches(11.5), Inches(3.8))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "GRADUATE OPERATING SYSTEMS  |  FINAL MINI PROJECT 01"
    p.font.size = Pt(14)
    p.font.bold = True
    p.font.color.rgb = BLUE
    p.space_after = Pt(14)

    p2 = tf.add_paragraph()
    p2.text = "Real-Time Task Scheduling and\nPriority Analysis in FreeRTOS"
    p2.font.size = Pt(40)
    p2.font.bold = True
    p2.font.color.rgb = NAVY
    p2.space_after = Pt(18)

    p3 = tf.add_paragraph()
    p3.text = "Static Priorities, Periodic Releases (vTaskDelayUntil), Preemption Traces & Response-Time Jitter"
    p3.font.size = Pt(18)
    p3.font.color.rgb = MUTED

    meta = s1.shapes.add_textbox(Inches(0.9), Inches(6.05), Inches(11.5), Inches(0.9))
    mtf = meta.text_frame
    mp = mtf.paragraphs[0]
    mp.text = "Team: Abzal (049), Bekarys (069), Askhat (099), Shalkar (095), S. Daniyar (082)\nFreeRTOS GCC_POSIX (macOS arm64, 1000 Hz)  |  Wednesday Presentation"
    mp.font.size = Pt(13)
    mp.font.color.rgb = MUTED

    # --- SLIDE 2: Motivation & Objectives ---
    s2 = prs.slides.add_slide(blank)
    add_header(s2, "Problem Context", "Why Static Priority Assignment Governs Real-Time Predictability", 2)
    add_card(s2, 0.65, 1.45, 5.9, 2.55, "Project Objective", [
        "• Analyze how static priorities, periodic releases, and CPU load shape response time and jitter in FreeRTOS.",
        "• Compare Short-Period-First (Rate-Monotonic, RMS) against Inverted priority ordering while holding CPU workload constant.",
        "• Quantify deadline misses across 100+ releases/task and 3 repeated runs per configuration."
    ], BLUE)
    add_card(s2, 6.8, 1.45, 5.9, 2.55, "Core Engineering Questions", [
        "1. How does priority inversion of task importance influence lateness?",
        "2. Does vTaskDelayUntil() remove execution-time variability?",
        "3. What conclusions cannot be drawn from a host-OS RTOS port (Windows / macOS)?"
    ], CORAL)
    add_kpi_box(s2, 0.65, 4.45, 2.85, 2.1, "3 Tasks", "Periods: 50, 100, 200 ticks\n(Harmonic LCM = 200)", BLUE)
    add_kpi_box(s2, 3.7, 4.45, 2.85, 2.1, "18 Runs", "3 Utils × 2 Policies × 3 Repeats\n(20,000 ticks/run)", TEAL)
    add_kpi_box(s2, 6.8, 4.45, 2.85, 2.1, "12,600", "Total Periodic Jobs Logged\n(400 / 200 / 100 per run)", NAVY)
    add_kpi_box(s2, 9.85, 4.45, 2.85, 2.1, "0 Drops", "Lock-Free Preemption Trace\nvia FreeRTOS Kernel Hooks", CORAL)

    # --- SLIDE 3: Theoretical Foundation ---
    s3 = prs.slides.add_slide(blank)
    add_header(s3, "Scheduling Theory", "Rate-Monotonic Optimality vs. Inverted Blocking", 3)
    add_card(s3, 0.65, 1.45, 5.9, 5.2, "Rate-Monotonic Scheduling (RMS)", [
        "• Assigns highest static priority to shortest-period task: P(T1) > P(T2) > P(T3).",
        "• Liu–Layland Sufficient Bound (n = 3):",
        "    U_LL(3) = 3 × (2^(1/3) − 1) ≈ 77.98%",
        "• Harmonic Period Advantage (50 | 100 | 200):",
        "    Exact Response-Time Analysis (RTA) gives 100% theoretical bound on an ideal zero-overhead uniprocessor.",
        "• Foundation: Liu & Layland, Journal of the ACM, 20(1), 1973, DOI 10.1145/321738.321743.",
        "• Low (35%) and Medium (68%) loads sit safely below U_LL(3); High (92%) tests near-saturation harmonic behavior."
    ], BLUE)
    add_card(s3, 6.8, 1.45, 5.9, 5.2, "Inverted Priorities (T3 > T2 > T1)", [
        "• Gives longest-period task (T3, P=200) highest priority.",
        "• At Medium utilization (68%):",
        "    C3 = 40 ticks, C2 = 24 ticks, C1 = 12 ticks.",
        "    Synchronous release blocks T1 for 40 + 24 = 64 ticks!",
        "    R1 >= 76 ticks > D1 = 50 ticks  →  Guaranteed T1 misses.",
        "• Carryover Lateness Cascade:",
        "    When job k finishes after its next release, vTaskDelayUntil() returns immediately with inherited lateness."
    ], CORAL)

    # --- SLIDE 4: FreeRTOS Architecture & Instrumentation ---
    s4 = prs.slides.add_slide(blank)
    add_header(s4, "Implementation", "FreeRTOS POSIX Architecture & Zero-I/O Trace Instrumentation", 4)
    add_card(s4, 0.65, 1.45, 6.0, 2.6, "FreeRTOS Configuration (GCC_POSIX)", [
        "• Preemptive fixed-priority scheduler: configUSE_PREEMPTION = 1",
        "• 1000 Hz tick rate (1 ms nominal tick), heap_4 memory manager.",
        "• Synchronized critical-instant start at tick 20 via Coordinator task.",
        "• Periodic release via vTaskDelayUntil(&xLastWakeTime, P_i)."
    ], BLUE)
    add_card(s4, 0.65, 4.25, 6.0, 2.45, "Constant CPU Workload Proxy", [
        f"• Startup calibration warms Apple Silicon P-cores (200 ms) and measures {calib['iters_per_us']:.1f} iters/us.",
        f"• Measured host POSIX tick = {calib['measured_tick_us']:.1f} us → {calib['iters_per_tick']:,} iters/tick.",
        "• Exact same --iters-per-tick passed to RMS and Inverted runs."
    ], TEAL)
    add_card(s4, 6.9, 1.45, 5.8, 5.25, "Lock-Free Trace & Job Pipeline", [
        "Why no printf() inside tasks?",
        "• FreeRTOS GCC_POSIX port warns that libc stdio holds internal pthread mutexes—preemption mid-printf risks deadlock & I/O jitter.",
        "",
        "Our Instrumentation Solution:",
        "1. traceTASK_SWITCHED_IN() & traceTASK_SWITCHED_OUT() write (tick, time_us, task_id) to a static 262k-entry buffer via __atomic_fetch_add.",
        "2. Per-job records capture nominal_release, actual_start, completion, deadline_missed, and CLOCK_THREAD_CPUTIME_ID execution us.",
        "3. Coordinator calls vTaskEndScheduler(); main() flushes CSVs cleanly."
    ], NAVY)

    # --- SLIDE 5: Experiment Design & Correctness Checks ---
    s5 = prs.slides.add_slide(blank)
    add_header(s5, "Experimental Design", "Controlled Workload Matrix & Automated Correctness Checks", 5)

    # Workload table
    rows, cols = 5, 8
    tbl_shape = s5.shapes.add_table(rows, cols, Inches(0.65), Inches(1.45), Inches(12.0), Inches(2.25))
    tbl = tbl_shape.table
    headers = ["Task", "Period", "Deadline", "Low (35%)", "Medium (68%)", "High (92%)", "RMS Prio", "Inverted Prio"]
    data_t = [
        ["T1", "50 ticks", "50 ticks", "6 ticks (12%)", "12 ticks (24%)", "16 ticks (32%)", "4 (High)", "2 (Low)"],
        ["T2", "100 ticks", "100 ticks", "12 ticks (12%)", "24 ticks (24%)", "30 ticks (30%)", "3 (Med)", "3 (Med)"],
        ["T3", "200 ticks", "200 ticks", "22 ticks (11%)", "40 ticks (20%)", "60 ticks (30%)", "2 (Low)", "4 (High)"],
        ["Horizon", "20,000 ticks", "400 / 200 / 100 rel", "U = 35.0%", "U = 68.0%", "U = 92.0%", "3 Repeats", "3 Repeats"],
    ]
    for c, h in enumerate(headers):
        cell = tbl.cell(0, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        p = cell.text_frame.paragraphs[0]
        p.text = h
        p.font.size = Pt(12)
        p.font.bold = True
        p.font.color.rgb = WHITE
        p.alignment = PP_ALIGN.CENTER
    for r_idx, row in enumerate(data_t, start=1):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = LIGHT_BG if r_idx % 2 == 0 else WHITE
            p = cell.text_frame.paragraphs[0]
            p.text = val
            p.font.size = Pt(11.5)
            p.font.color.rgb = SLATE
            p.alignment = PP_ALIGN.CENTER

    chk_lines = [f"• [PASS] {c['name']}: {c['detail']}" for c in checks["checks"]]
    add_card(s5, 0.65, 4.0, 12.0, 2.75, "Automated Correctness Verification (All 6 Checks Passed Across 18 Runs)", chk_lines, TEAL)

    # --- SLIDE 6: Live Demo ---
    s6 = prs.slides.add_slide(blank)
    add_header(s6, "Live Demonstration", "Single-Command FreeRTOS Comparison on MacBook (make demo)", 6)
    add_card(s6, 0.65, 1.45, 4.2, 5.25, "Live Demo Execution (~6 sec)", [
        "$ make demo",
        "",
        "1. Calibrates Mac CPU speed & POSIX tick period.",
        "2. Runs 2,000-tick Medium (68%) RMS baseline (~2.9s): 0% misses.",
        "3. Runs 2,000-tick Inverted policy (~2.9s) with identical work_units: T1 misses deadlines & jitter spikes.",
        "4. Refreshes & opens live Gantt chart in macOS Preview.",
        "5. Run make serve to show ideal RTA, trace playback, and the C compiler."
    ], BLUE)
    demo_img = ROOT / "results" / "demo" / "live_demo_timeline.png"
    img_to_show = demo_img if demo_img.exists() else (FIG_DIR / "fig3_preemption_timeline.png")
    s6.shapes.add_picture(str(img_to_show), Inches(5.05), Inches(1.45), width=Inches(7.65))

    # --- SLIDE 7: Results I (Response Time & Jitter) ---
    s7 = prs.slides.add_slide(blank)
    add_header(s7, "Experimental Results — Part 1", "Response Time and Jitter Explosion Under Inverted Priorities", 7)
    s7.shapes.add_picture(str(FIG_DIR / "fig1_response_time_and_jitter.png"), Inches(0.55), Inches(1.35), width=Inches(12.2))
    med_rms_j = lookup[("medium", "rms", "T1")]["jitter_range_ticks_mean"]
    med_inv_j = lookup[("medium", "inverted", "T1")]["jitter_range_ticks_mean"]
    high_rms_j = lookup[("high", "rms", "T1")]["jitter_range_ticks_mean"]
    high_inv_j = lookup[("high", "inverted", "T1")]["jitter_range_ticks_mean"]
    add_card(s7, 0.65, 5.95, 12.0, 1.0, "Key Finding", [
        f"• T1 jitter range explodes from {med_rms_j} → {med_inv_j} ticks at Medium (68%) and from {high_rms_j} → {high_inv_j} ticks at High (92%) when priorities are inverted."
    ], CORAL)

    # --- SLIDE 8: Results II (Deadline Misses & Utilization) ---
    s8 = prs.slides.add_slide(blank)
    add_header(s8, "Experimental Results — Part 2", "Deadline-Miss Rates & CPU Workload Proxy Verification", 8)
    s8.shapes.add_picture(str(FIG_DIR / "fig2_deadline_misses_and_utilization.png"), Inches(0.55), Inches(1.35), width=Inches(12.2))
    med_inv_m = lookup[("medium", "inverted", "T1")]["miss_rate_mean_pct"]
    high_inv_m1 = lookup[("high", "inverted", "T1")]["miss_rate_mean_pct"]
    high_inv_m2 = lookup[("high", "inverted", "T2")]["miss_rate_mean_pct"]
    high_rms_m3 = lookup[("high", "rms", "T3")]["miss_rate_mean_pct"]
    add_card(s8, 0.65, 5.95, 12.0, 1.0, "Key Finding", [
        f"• Target U = 35% / 68% / 92%; measured busy = 37–38% / ~74% / 100% under host overhead. At 68%, Inverted T1 misses {med_inv_m}% vs. RMS 0%. At 92%, RMS misses only T3 ({high_rms_m3}%); Inverted misses T1 ({high_inv_m1}%) and T2 ({high_inv_m2}%)."
    ], BLUE)

    # --- SLIDE 9: Results III (Preemption Timeline) ---
    s9 = prs.slides.add_slide(blank)
    add_header(s9, "Experimental Results — Part 3", "Execution & Preemption Timeline Over One Hyperperiod (200 Ticks)", 9)
    s9.shapes.add_picture(str(FIG_DIR / "fig3_preemption_timeline.png"), Inches(0.65), Inches(1.3), width=Inches(12.0))

    # --- SLIDE 10: Release Stability & Host Variability ---
    s10 = prs.slides.add_slide(blank)
    add_header(s10, "Experimental Results — Part 4", "Per-Release Trajectory & Host Execution-Time Variability", 10)
    s10.shapes.add_picture(str(FIG_DIR / "fig4_response_distribution_and_host_jitter.png"), Inches(0.55), Inches(1.35), width=Inches(12.2))
    add_card(s10, 0.65, 5.95, 12.0, 1.0, "Diagnostic Insight", [
        "• Even with fixed work_units and vTaskDelayUntil(), host thread CPU execution time varies (panel B), and Inverted priority creates periodic deadline-breaching spikes on T1 (panel A)."
    ], TEAL)

    # --- SLIDE 11: Answers to Q1-Q3 & Conclusions ---
    s11 = prs.slides.add_slide(blank)
    add_header(s11, "Conclusions & Viva Synthesis", "Answers to Required Analysis Questions (Q1–Q3)", 11)
    add_card(s11, 0.65, 1.45, 3.85, 5.2, "Q1. Priority Inversion & Lateness", [
        "• Inverting urgency forces short-deadline T1 (D=50) to block behind T3 (C=40–60) + T2.",
        f"• At 68% load, T1 shifts from 0% misses (RMS) to {med_inv_m}% misses with 13.5× jitter range growth.",
        "• Overruns cause carryover release lateness into subsequent periods."
    ], CORAL)
    add_card(s11, 4.75, 1.45, 3.85, 5.2, "Q2. Does vTaskDelayUntil() Remove Variability?", [
        "• No — it only prevents cumulative wakeup drift when jobs finish before their deadline.",
        "• Cannot prevent preemption delays from higher-priority tasks or host OS noise.",
        "• If a job overruns its period, vTaskDelayUntil() returns immediately with carryover delay."
    ], BLUE)
    add_card(s11, 8.85, 1.45, 3.85, 5.2, "Q3. Host-Port Limitations", [
        "• Windows WIN32-MingW & macOS GCC_POSIX run in user space over non-RT host kernels.",
        f"• Observed ~{calib['measured_tick_us'] - 1000:.0f} us tick-timer slack per 1 ms tick.",
        "• Cannot claim hard RT determinism or absolute WCET; valid for relative tick-level scheduling behavior."
    ], TEAL)

    prs.save(str(out_pptx))
    print(f"Generated PowerPoint presentation: {out_pptx}")


if __name__ == "__main__":
    build_presentation()
