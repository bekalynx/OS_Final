"""C toolchain detection, CMake build with streamed output, and CPU calibration.

Resolution order for the C compiler: $CC, gcc, cc, clang, then `zig cc` from the
`ziglang` pip package (no root needed). CMake/Ninja may likewise come from pip.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from . import config as C

LogFn = Callable[[str, str], None]          # (text, level)


def _which(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    cand = Path(sys.executable).parent / name      # venv bin, even if not on PATH
    return str(cand) if cand.exists() else None


def _version(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
        return out.strip().splitlines()[0] if out.strip() else ""
    except Exception:
        return ""


def _zig_wrappers() -> dict | None:
    """Create tiny shell wrappers so CMake can use `python -m ziglang cc` as a compiler."""
    try:
        import ziglang  # noqa: F401
    except Exception:
        return None
    C.TOOL_DIR.mkdir(parents=True, exist_ok=True)
    wrappers = {}
    for name, sub in (("zigcc", "cc"), ("zigar", "ar"), ("zigranlib", "ranlib")):
        p = C.TOOL_DIR / name
        p.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m ziglang {sub} "$@"\n')
        p.chmod(0o755)
        wrappers[name] = str(p)
    return wrappers


def detect() -> dict:
    cmake = _which("cmake")
    ninja = _which("ninja")
    make = _which("make")
    generator = "Ninja" if ninja else ("Unix Makefiles" if make else None)

    compiler = None
    for cand in [os.environ.get("CC"), "gcc", "cc", "clang"]:
        if cand and _which(cand.split()[0]):
            compiler = {"path": _which(cand.split()[0]), "label": cand.split()[0], "kind": "system"}
            break
    extra: dict = {}
    if compiler is None:
        z = _zig_wrappers()
        if z:
            compiler = {"path": z["zigcc"], "label": "zig cc", "kind": "zig"}
            extra = {"ar": z["zigar"], "ranlib": z["zigranlib"]}
    if compiler:
        compiler["version"] = _version([compiler["path"], "--version"])

    missing = []
    if not cmake:
        missing.append("cmake")
    if not generator:
        missing.append("make or ninja")
    if not compiler:
        missing.append("a C compiler (gcc/clang)")
    hint = ""
    if missing:
        hint = ("Run `make setup` (installs everything into .venv without root) "
                "or `sudo dnf install gcc cmake make`.")
    return {
        "ready": not missing,
        "missing": missing,
        "hint": hint,
        "cmake": {"path": cmake, "version": _version([cmake, "--version"]) if cmake else ""},
        "generator": generator,
        "compiler": compiler,
        "extra": extra,
        "platform": C.TAG,
        "python": sys.version.split()[0],
    }


def _newest_source_mtime() -> float:
    newest = 0.0
    for base in C.WATCHED_SOURCES:
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
        for f in files:
            newest = max(newest, f.stat().st_mtime)
    return newest


def binary_status() -> dict:
    if not C.BIN.exists():
        return {"exists": False, "stale": True, "built_at": None, "path": str(C.BIN)}
    built = C.BIN.stat().st_mtime
    return {"exists": True, "stale": _newest_source_mtime() > built + 1,
            "built_at": built, "path": str(C.BIN)}


def run_stream(cmd: list[str], cwd: Path, on_line: Callable[[str], None],
               env: dict | None = None, cancel=None) -> int:
    """Run a process and forward each output line as soon as it appears."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            on_line(line.rstrip("\n"))
            if cancel is not None and cancel.is_set():
                proc.terminate()
                break
    finally:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    return proc.returncode


def _env() -> dict:
    env = dict(os.environ)
    venv_bin = str(Path(sys.executable).parent)
    env["PATH"] = venv_bin + os.pathsep + env.get("PATH", "")
    return env


def build(log: LogFn, force: bool = False, cancel=None) -> bool:
    """Configure (if needed) and build the simulator. Streams every compiler line to `log`."""
    info = detect()
    if not info["ready"]:
        log(f"Toolchain incomplete: missing {', '.join(info['missing'])}. {info['hint']}", "error")
        return False
    comp = info["compiler"]
    log(f"Compiler  : {comp['label']}  {comp.get('version', '')}", "info")
    log(f"CMake     : {info['cmake']['version']}   generator: {info['generator']}", "info")
    log(f"Target dir: {C.BUILD_DIR.relative_to(C.ROOT)}", "info")

    env = _env()
    if comp["kind"] == "zig":
        env["CC"] = comp["path"]
    t0 = time.monotonic()

    cache = C.BUILD_DIR / "CMakeCache.txt"
    if force and C.BUILD_DIR.exists():
        shutil.rmtree(C.BUILD_DIR)
        log("Clean rebuild requested: removed old build directory.", "info")
    if cache.exists() and str(C.ROOT) not in cache.read_text(errors="ignore"):
        log("Build tree was created elsewhere; reconfiguring from scratch.", "warn")
        shutil.rmtree(C.BUILD_DIR)

    if not cache.exists():
        cfg = [info["cmake"]["path"], "-S", str(C.ROOT), "-B", str(C.BUILD_DIR),
               "-G", info["generator"], "-DCMAKE_BUILD_TYPE=Release",
               f"-DCMAKE_C_COMPILER={comp['path']}"]
        if info["extra"]:
            cfg += [f"-DCMAKE_AR={info['extra']['ar']}", f"-DCMAKE_RANLIB={info['extra']['ranlib']}"]
        log("$ " + " ".join(Path(c).name if os.sep in c and i == 0 else c for i, c in enumerate(cfg)), "cmd")
        rc = run_stream(cfg, C.ROOT, lambda l: log(l, "info"), env, cancel)
        if rc != 0:
            log(f"CMake configure failed (exit {rc}).", "error")
            return False

    cmd = [info["cmake"]["path"], "--build", str(C.BUILD_DIR), "-j4"]
    log("$ cmake --build " + str(C.BUILD_DIR.relative_to(C.ROOT)) + " -j4", "cmd")

    def on_line(line: str) -> None:
        low = line.lower()
        level = "error" if ("error" in low and "werror" not in low) else \
                "warn" if "warning" in low else "info"
        log(line, level)

    rc = run_stream(cmd, C.ROOT, on_line, env, cancel)
    if rc != 0 or not C.BIN.exists():
        log(f"Build FAILED (exit {rc}).", "error")
        return False
    log(f"Build OK in {time.monotonic() - t0:.1f}s → {C.BIN.relative_to(C.ROOT)}", "ok")
    return True


# -- calibration ----------------------------------------------------------
def load_calibration() -> dict | None:
    try:
        return json.loads(C.CALIB_FILE.read_text())
    except Exception:
        return None


def calibrate(log: LogFn, force: bool = False) -> dict | None:
    """Measure CPU iterations per FreeRTOS tick once; reuse it so every run does equal work."""
    cached = load_calibration()
    bin_mtime = C.BIN.stat().st_mtime if C.BIN.exists() else 0
    if cached and not force and cached.get("binary_mtime", 0) >= bin_mtime - 1:
        log(f"Calibration cached: {cached['iters_per_tick']:,} iterations/tick "
            f"(tick = {cached['measured_tick_us']:.0f} µs).", "info")
        return cached
    log("Calibrating CPU (warm-up ~0.2 s, then throughput + tick cadence)…", "info")
    out: list[str] = []
    rc = run_stream([str(C.BIN), "--calibrate-only"], C.ROOT, out.append)
    vals = dict(l.split("=", 1) for l in out if "=" in l)
    if rc != 0 or "iters_per_tick" not in vals:
        log("Calibration failed: " + " | ".join(out[-3:]), "error")
        return None
    data = {
        "iters_per_tick": int(vals["iters_per_tick"]),
        "iters_per_us": float(vals["iters_per_us"]),
        "measured_tick_us": float(vals["measured_tick_us"]),
        "binary_mtime": bin_mtime,
        "at": time.time(),
    }
    C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    C.CALIB_FILE.write_text(json.dumps(data, indent=2))
    log(f"iters_per_us={data['iters_per_us']:.1f}  tick={data['measured_tick_us']:.1f} µs  "
        f"→ {data['iters_per_tick']:,} iterations/tick", "ok")
    return data


# -- editable C sources -----------------------------------------------------
def ensure_source_backup() -> None:
    C.SOURCE_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for name, path in C.SOURCES.items():
        bak = C.SOURCE_BACKUP_DIR / name
        if not bak.exists():
            shutil.copy2(path, bak)


def restore_sources() -> None:
    ensure_source_backup()
    for name, path in C.SOURCES.items():
        shutil.copy2(C.SOURCE_BACKUP_DIR / name, path)
