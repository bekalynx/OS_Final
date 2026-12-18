"""Paths, limits and constants shared by every backend module."""
from __future__ import annotations

import platform
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
SAMPLES_DIR = APP_DIR / "samples"
RUNS_DIR = ROOT / "results" / "app_runs"

# Build output is per platform so a macOS-built tree (build/) never collides with Linux.
TAG = f"{platform.system().lower()}-{platform.machine().lower()}"
BUILD_DIR = ROOT / "build" / TAG
BIN = BUILD_DIR / "freertos_sched_sim"

CACHE_DIR = ROOT / ".cache"
TOOL_DIR = CACHE_DIR / "toolchain"
CALIB_FILE = CACHE_DIR / f"calibration-{TAG}.json"
SOURCE_BACKUP_DIR = CACHE_DIR / "app_originals"

SOURCES = {
    "FreeRTOSConfig.h": ROOT / "include" / "FreeRTOSConfig.h",
    "main.c": ROOT / "src" / "main.c",
}
WATCHED_SOURCES = [ROOT / "src", ROOT / "include", ROOT / "CMakeLists.txt"]

NUM_TASKS = 3
TASK_NAMES = ("T1", "T2", "T3")
MAX_JOB_RECORDS = 4096          # compiled into the C simulator (sim_config.h)
DEFAULT_TICK_US = 1070.0        # POSIX port tick is slower than 1 ms; refined by calibration
START_TICK = 20                 # first release tick used by the simulator

LIMITS = {
    "period": (10, 1000),
    "exec": (1, 1000),
    "priority": (1, 6),         # configMAX_PRIORITIES = 8, coordinator uses 7
    "horizon": (100, 20000),
    "repeats": (1, 10),
    "max_runs": 60,
    "max_seconds": 1800,
}
