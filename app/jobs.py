"""Background jobs with a replayable event log (consumed through Server-Sent Events)."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from typing import Callable


class Job:
    def __init__(self, kind: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.state = "queued"          # queued | running | done | failed | cancelled
        self.created = time.time()
        self.events: list[dict] = []
        self.cancel_event = threading.Event()
        self.result: dict = {}
        self._cond = threading.Condition()

    # -- producer side -------------------------------------------------
    def emit(self, type_: str, **data) -> None:
        with self._cond:
            ev = {"id": len(self.events), "type": type_, "ts": time.time(), **data}
            self.events.append(ev)
            self._cond.notify_all()

    def log(self, text: str, source: str = "system", level: str = "info") -> None:
        self.emit("log", source=source, level=level, text=text)

    def set_state(self, state: str) -> None:
        self.state = state
        self.emit("state", state=state)

    @property
    def finished(self) -> bool:
        return self.state in ("done", "failed", "cancelled")

    # -- consumer side -------------------------------------------------
    def wait_events(self, start: int, timeout: float = 15.0) -> list[dict]:
        with self._cond:
            if len(self.events) <= start and not self.finished:
                self._cond.wait(timeout)
            return self.events[start:]

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state,
                "created": self.created, "events": len(self.events), "result": self.result}


class JobManager:
    """Simulations are timing-sensitive, so only one job may run at a time."""

    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self.active: Job | None = None

    def start(self, kind: str, fn: Callable[[Job], None]) -> Job:
        with self._lock:
            if self.active and not self.active.finished:
                raise RuntimeError(f"Another job is running ({self.active.kind}). "
                                   "Wait for it to finish or cancel it: timing results "
                                   "are only valid when the CPU is not shared by two runs.")
            job = Job(kind)
            self._jobs[job.id] = job
            self.active = job
            # keep memory bounded
            for old in sorted(self._jobs.values(), key=lambda j: j.created)[:-30]:
                if old.finished:
                    self._jobs.pop(old.id, None)

        def target():
            job.set_state("running")
            try:
                fn(job)
                if not job.finished:
                    job.set_state("cancelled" if job.cancel_event.is_set() else "done")
            except Exception as exc:  # surfaced to the live log
                job.log(f"{type(exc).__name__}: {exc}", "system", "error")
                job.log(traceback.format_exc(limit=4), "system", "debug")
                job.result.setdefault("error", str(exc))
                job.set_state("failed")
            finally:
                job.emit("end", state=job.state)

        threading.Thread(target=target, name=f"job-{job.id}", daemon=True).start()
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)


MANAGER = JobManager()
