"""Run storage on disk: results/app_runs/<run_id>/{meta.json, raw/, figures/, report.json}."""
from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path

from . import config as C

RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,63}$")


def new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def valid_id(run_id: str) -> bool:
    return bool(RUN_ID_RE.fullmatch(run_id or ""))


def run_dir(run_id: str) -> Path:
    if not valid_id(run_id):
        raise ValueError("invalid run id")
    return C.RUNS_DIR / run_id


def exists(run_id: str) -> bool:
    return valid_id(run_id) and (run_dir(run_id) / "meta.json").exists()


def load_meta(run_id: str) -> dict:
    return json.loads((run_dir(run_id) / "meta.json").read_text())


def save_meta(run_id: str, meta: dict) -> None:
    d = run_dir(run_id)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, indent=1))
    tmp.replace(d / "meta.json")


def list_runs() -> list[dict]:
    out = []
    if not C.RUNS_DIR.exists():
        return out
    for d in C.RUNS_DIR.iterdir():
        f = d / "meta.json"
        if f.exists():
            try:
                m = json.loads(f.read_text())
            except Exception:
                continue
            out.append({k: m.get(k) for k in ("id", "title", "created", "source", "status",
                                               "duration_s", "total_runs")}
                       | {"scenarios": len(m.get("scenarios", []))})
    return sorted(out, key=lambda m: m.get("created") or 0, reverse=True)


def delete_run(run_id: str) -> None:
    shutil.rmtree(run_dir(run_id), ignore_errors=True)
