"""Flask application: pages + JSON/SSE API for the FreeRTOS scheduling lab."""
from __future__ import annotations

import io
import json
import time
import zipfile

from flask import Flask, Response, abort, jsonify, request, send_from_directory

from . import analysis, plots, runner, store, toolchain
from . import config as C
from . import scenarios as S
from .jobs import MANAGER

app = Flask(__name__, static_folder=str(C.STATIC_DIR), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
app.json.sort_keys = False


@app.after_request
def _headers(resp):
    if request.path.startswith("/api/") and "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    elif request.path.startswith("/static/") or request.path in ("/", "/analysis"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def _err(message: str, status: int = 400, **extra):
    return jsonify({"ok": False, "error": message, **extra}), status


# -- pages ----------------------------------------------------------------------------
@app.get("/")
def page_run():
    return send_from_directory(C.STATIC_DIR, "index.html")


@app.get("/analysis")
def page_analysis():
    return send_from_directory(C.STATIC_DIR, "analysis.html")


@app.get("/compare")
def page_compare():
    return send_from_directory(C.STATIC_DIR, "compare.html")


# -- status / toolchain -------------------------------------------------------------------
@app.get("/api/status")
def api_status():
    info = toolchain.detect()
    comp = info.get("compiler") or {}
    calib = toolchain.load_calibration()
    active = MANAGER.active
    return jsonify({
        "toolchain": {"ready": info["ready"], "missing": info["missing"], "hint": info["hint"],
                      "compiler": comp.get("label"), "compiler_version": comp.get("version"),
                      "cmake": info["cmake"]["version"], "generator": info["generator"]},
        "binary": toolchain.binary_status(),
        "calibration": calib,
        "platform": C.TAG, "python": info["python"],
        "limits": C.LIMITS | {"max_jobs": C.MAX_JOB_RECORDS},
        "tick_us": (calib or {}).get("measured_tick_us", C.DEFAULT_TICK_US),
        "active_job": active.id if active and not active.finished else None,
        "runs": len(store.list_runs()),
    })


@app.post("/api/build")
def api_build():
    body = request.get_json(silent=True) or {}
    try:
        job = MANAGER.start("build", runner.build_job(bool(body.get("force"))))
    except RuntimeError as exc:
        return _err(str(exc), 409)
    return jsonify({"ok": True, "job_id": job.id})


# -- editable C sources -------------------------------------------------------------------
@app.get("/api/source/<name>")
def api_source_get(name):
    if name not in C.SOURCES:
        abort(404)
    toolchain.ensure_source_backup()
    return jsonify({"name": name, "content": C.SOURCES[name].read_text(),
                    "original": (C.SOURCE_BACKUP_DIR / name).read_text()})


@app.put("/api/source/<name>")
def api_source_put(name):
    if name not in C.SOURCES:
        abort(404)
    content = (request.get_json(silent=True) or {}).get("content")
    if not isinstance(content, str) or not content.strip() or len(content) > 400_000:
        return _err("content must be a non-empty string")
    toolchain.ensure_source_backup()
    C.SOURCES[name].write_text(content)
    return jsonify({"ok": True})


@app.post("/api/source/restore")
def api_source_restore():
    toolchain.restore_sources()
    return jsonify({"ok": True})


# -- scenarios ---------------------------------------------------------------------------------------
def _scenarios_from_body(body: dict):
    """Return (scenarios, errors) for either manual or CSV input, with variants expanded."""
    mode = body.get("mode", "manual")
    errors: list[dict] = []
    if mode == "csv":
        base, errors = S.parse_scenario_csv(str(body.get("text", "")))
    else:
        try:
            base = [S.build_scenario(body.get("scenario") or {}, default_name="manual")]
        except ValueError as exc:
            base, errors = [], [{"row": 0, "message": str(exc)}]
    variants = body.get("variants") or ["as_entered"]
    scenarios = S.expand_variants(base, variants) if base else []
    return scenarios, errors


@app.post("/api/validate")
def api_validate():
    body = request.get_json(silent=True) or {}
    scenarios, errors = _scenarios_from_body(body)
    runs = S.total_runs(scenarios)
    tick = (toolchain.load_calibration() or {}).get("measured_tick_us", C.DEFAULT_TICK_US)
    eta = S.estimate_seconds(scenarios, tick)
    if runs > C.LIMITS["max_runs"]:
        errors.append({"row": 0, "message": f"{runs} runs exceed the limit of {C.LIMITS['max_runs']}"})
    if eta > C.LIMITS["max_seconds"]:
        errors.append({"row": 0, "message": f"Estimated {eta / 60:.0f} min exceeds the {C.LIMITS['max_seconds'] // 60} min limit"})
    return jsonify({"scenarios": [s.to_dict() for s in scenarios], "errors": errors,
                    "total_runs": runs, "eta_s": round(eta, 1)})


@app.get("/api/samples")
def api_samples():
    return jsonify([{"key": k, "title": v["title"], "desc": v["desc"]} for k, v in S.SAMPLES.items()])


@app.get("/api/samples/<key>.csv")
def api_sample_csv(key):
    if key not in S.SAMPLES:
        abort(404)
    return Response(S.SAMPLES[key]["csv"], mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{key}.csv"'})


@app.get("/api/template.csv")
def api_template():
    return Response(S.TEMPLATE_CSV, mimetype="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="scenarios_template.csv"'})


# -- runs --------------------------------------------------------------------------------------------------
@app.post("/api/runs")
def api_run_start():
    body = request.get_json(silent=True) or {}
    scenarios, errors = _scenarios_from_body(body)
    if errors or not scenarios:
        return _err("Fix the input errors first.", 422, errors=errors)
    runs = S.total_runs(scenarios)
    if runs > C.LIMITS["max_runs"]:
        return _err(f"{runs} runs exceed the limit of {C.LIMITS['max_runs']}", 422)
    title = (str(body.get("title") or "").strip() or scenarios[0].name)[:80]
    run_id = store.new_run_id()
    options = {"rebuild": bool(body.get("rebuild")), "recalibrate": bool(body.get("recalibrate"))}
    source = "csv" if body.get("mode") == "csv" else "manual"
    try:
        job = MANAGER.start("run", lambda j: runner.execute(j, run_id, title, source, scenarios, options))
    except RuntimeError as exc:
        return _err(str(exc), 409)
    return jsonify({"ok": True, "job_id": job.id, "run_id": run_id, "total_runs": runs})


@app.post("/api/import")
def api_import():
    files = {f.filename: f.read() for f in request.files.getlist("files") if f.filename}
    if not files:
        return _err("Choose at least one CSV file.")
    try:
        run_id = runner.import_results(files, request.form.get("title", ""))
    except (ValueError, KeyError) as exc:
        return _err(str(exc), 422)
    except Exception as exc:
        return _err(f"Could not read the files: {exc}", 422)
    return jsonify({"ok": True, "run_id": run_id})


@app.get("/api/jobs/<job_id>")
def api_job(job_id):
    job = MANAGER.get(job_id)
    return jsonify(job.public()) if job else _err("unknown job", 404)


@app.post("/api/jobs/<job_id>/cancel")
def api_job_cancel(job_id):
    job = MANAGER.get(job_id)
    if not job:
        return _err("unknown job", 404)
    job.cancel_event.set()
    job.log("Cancel requested…", "system", "warn")
    return jsonify({"ok": True})


@app.get("/api/jobs/<job_id>/stream")
def api_job_stream(job_id):
    job = MANAGER.get(job_id)
    if not job:
        abort(404)
    try:
        start = int(request.headers.get("Last-Event-ID") or request.args.get("from") or 0)
    except ValueError:
        start = 0

    def gen():
        i = start
        yield "retry: 1500\n\n"
        while True:
            events = job.wait_events(i, 10.0)
            for ev in events:
                i = ev["id"] + 1
                yield f"id: {i}\nevent: {ev['type']}\ndata: {json.dumps(ev)}\n\n"
            if not events:
                if job.finished and i >= len(job.events):
                    return
                yield ": keep-alive\n\n"

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/runs")
def api_runs():
    return jsonify(store.list_runs())


def _need_run(run_id: str):
    if not store.exists(run_id):
        abort(404)


@app.get("/api/runs/<run_id>")
def api_run(run_id):
    _need_run(run_id)
    refresh = request.args.get("refresh") == "1"
    try:
        report = analysis.compute_report(run_id, refresh=refresh)
        catalog = plots.figure_catalog(run_id)
    except Exception as exc:
        return _err(f"Analysis failed: {exc}", 500)
    meta = store.load_meta(run_id)
    return jsonify({"meta": meta, "report": report, "figures": catalog})


@app.delete("/api/runs/<run_id>")
def api_run_delete(run_id):
    _need_run(run_id)
    store.delete_run(run_id)
    return jsonify({"ok": True})


@app.get("/api/runs/<run_id>/figure/<name>.png")
def api_figure(run_id, name):
    _need_run(run_id)
    if name not in plots.BY_NAME:
        abort(404)
    theme = request.args.get("theme", "dark")
    try:
        data = plots.render(run_id, name, theme, request.args.to_dict())
    except Exception as exc:
        return _err(f"Could not draw {name}: {exc}", 500)
    headers = {"Cache-Control": "private, max-age=120"}
    if request.args.get("download"):
        headers["Content-Disposition"] = f'attachment; filename="{name}-{theme}.png"'
    return Response(data, mimetype="image/png", headers=headers)


@app.get("/api/runs/<run_id>/jobs")
def api_run_jobs(run_id):
    _need_run(run_id)
    run = analysis.load_run(run_id)
    df = run.jobs
    if request.args.get("scenario"):
        df = df[df["scenario"] == request.args["scenario"]]
    if request.args.get("task") in C.TASK_NAMES:
        df = df[df["task"] == request.args["task"]]
    if request.args.get("missed") == "1":
        df = df[df["missed"]]
    total = int(len(df))
    limit = max(1, min(int(request.args.get("limit", 200)), 1000))
    offset = max(0, int(request.args.get("offset", 0)))
    page = df.iloc[offset:offset + limit]
    cols = ["scenario", "rep", "task", "job_idx", "prio", "rel", "start", "comp", "deadline", "resp",
            "slack", "r_over_d", "missed"]
    rows = page[cols].copy()
    rows["r_over_d"] = rows["r_over_d"].round(3)
    return jsonify({"total": total, "offset": offset, "columns": cols,
                    "rows": json.loads(rows.to_json(orient="values"))})


@app.get("/api/runs/<run_id>/data")
def api_run_data(run_id):
    """Columnar job data for the interactive (Plotly) charts."""
    _need_run(run_id)
    run = analysis.load_run(run_id)
    j = run.jobs
    sidx = {n: i for i, n in enumerate(run.scenarios)}
    tick = float(run.summary["measured_tick_us"].median()) if not run.summary.empty else C.DEFAULT_TICK_US
    cpu = (j["cpu_exec_us"] / (j["exec"] * tick)).round(3)
    cols = {
        "s": j["scenario"].map(sidx).astype(int), "rep": j["rep"].astype(int),
        "t": j["task"].map({n: i for i, n in enumerate(C.TASK_NAMES)}).astype(int),
        "idx": j["job_idx"].astype(int), "rel": j["rel"].astype(int), "start": j["start"].astype(int),
        "comp": j["comp"].astype(int), "dl": j["deadline"].astype(int), "resp": j["resp"].astype(int),
        "period": j["period"].astype(int), "missed": j["missed"].astype(int), "cpu": cpu,
    }
    scen = [{"name": s["name"], "p": s["p"], "c": s["c"], "prio": s["prio"], "horizon": s["horizon"],
             "reps": [r["rep"] for r in s["runs"]]} for s in run.meta["scenarios"]]
    return jsonify({"scenarios": scen, "tasks": list(C.TASK_NAMES),
                    "jobs": {k: v.tolist() for k, v in cols.items()}})


@app.get("/api/runs/<run_id>/playback")
def api_run_playback(run_id):
    """Jobs + CPU intervals of one scenario/repeat, for the schedule player and the Gantt."""
    _need_run(run_id)
    run = analysis.load_run(run_id)
    scen = request.args.get("scenario")
    if scen not in run.scenarios:
        return _err("unknown scenario", 404)
    sm = run.scenario_meta(scen)
    reps = [r["rep"] for r in sm["runs"]]
    try:
        rep = int(request.args.get("rep", reps[0]))
    except ValueError:
        rep = reps[0]
    if rep not in reps:
        rep = reps[0]
    j = run.jobs[(run.jobs["scenario"] == scen) & (run.jobs["rep"] == rep)]
    tmap = {n: i for i, n in enumerate(C.TASK_NAMES)} | {"IDLE": 3}
    iv = analysis.intervals(run, scen, rep)
    intervals = []
    if iv is not None:
        intervals = [[tmap[t], int(s), int(e)] for t, s, e in zip(iv["task"], iv["start"], iv["end"])]
    jobs = [[tmap[t], int(i), int(r), int(s), int(c), int(d), int(m)] for t, i, r, s, c, d, m in
            zip(j["task"], j["job_idx"], j["rel"], j["start"], j["comp"], j["deadline"], j["missed"].astype(int))]
    return jsonify({"name": scen, "rep": rep, "reps": reps, "horizon": sm["horizon"], "p": sm["p"], "c": sm["c"],
                    "prio": sm["prio"], "has_trace": iv is not None, "jobs": jobs, "intervals": intervals})


@app.get("/api/runs/<run_id>/export/<kind>")
def api_export(run_id, kind):
    _need_run(run_id)
    report = analysis.compute_report(run_id)
    stamp = run_id

    def send(data, mime, fname):
        return Response(data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    if kind == "metrics.csv":
        return send(analysis.metrics_csv(report), "text/csv", f"{stamp}_metrics.csv")
    if kind == "jobs.csv":
        return send(analysis.jobs_csv(analysis.load_run(run_id)), "text/csv", f"{stamp}_jobs.csv")
    if kind == "report.json":
        return send(json.dumps(report, indent=1), "application/json", f"{stamp}_report.json")
    if kind == "report.md":
        return send(analysis.report_md(report), "text/markdown", f"{stamp}_report.md")
    if kind == "bundle.zip":
        run = analysis.load_run(run_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("metrics.csv", analysis.metrics_csv(report))
            z.writestr("jobs.csv", analysis.jobs_csv(run))
            z.writestr("report.json", json.dumps(report, indent=1))
            z.writestr("report.md", analysis.report_md(report))
            z.writestr("scenarios.csv", _scenarios_csv(run.meta))
            for f in plots.FIGURES:
                try:
                    z.writestr(f"figures/{f['name']}.png", plots.render(run_id, f["name"], "light", {}))
                except Exception as exc:    # a failed chart must not kill the export
                    z.writestr(f"figures/{f['name']}.error.txt", str(exc))
            for p in sorted((store.run_dir(run_id) / "raw").glob("*.csv")):
                z.write(p, f"raw/{p.name}")
        return send(buf.getvalue(), "application/zip", f"{stamp}_bundle.zip")
    abort(404)


def _scenarios_csv(meta: dict) -> str:
    lines = ["name,p1,p2,p3,c1,c2,c3,prio1,prio2,prio3,horizon,repeats"]
    for s in meta["scenarios"]:
        lines.append(",".join([f'"{s["name"]}"', *map(str, s["p"]), *map(str, s["c"]), *map(str, s["prio"]),
                               str(s["horizon"]), str(len(s["runs"]))]))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser(description="FreeRTOS scheduling lab")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    C.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    toolchain.ensure_source_backup()
    print(f"\n  FreeRTOS scheduling lab →  http://{args.host}:{args.port}\n", flush=True)
    app.run(host=args.host, port=args.port, threaded=True, debug=False)
