"""Minimal background job runner.

Long-running work (backtests, model training) runs on a small in-process thread pool and reports status through
``job_runs``. This avoids Redis/Celery for the MVP (brief §1); swap in a real queue when horizontal scaling or
durability across restarts is required. Jobs still queued/running at startup are marked failed with an explicit
"interrupted" reason rather than silently disappearing.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import JobRun

log = logging.getLogger("quantedge.jobs")

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="qe-job")
SYNC_MODE = False  # tests set this to run jobs inline


class JobContext:
    def __init__(self, job_id: int):
        self.job_id = job_id

    def progress(self, fraction: float, message: str | None = None) -> None:
        with SessionLocal() as db:
            job = db.get(JobRun, self.job_id)
            if job:
                job.progress = max(0.0, min(1.0, fraction))
                if message:
                    job.message = message[:300]
                db.commit()


def create_job(db: Session, user_id: int, kind: str, entity_type: str | None = None, entity_id: int | None = None) -> JobRun:
    job = JobRun(user_id=user_id, kind=kind, status="queued", entity_type=entity_type, entity_id=entity_id, progress=0.0)
    db.add(job)
    db.flush()
    return job


def _run(job_id: int, fn: Callable[[JobContext], None]) -> None:
    with SessionLocal() as db:
        job = db.get(JobRun, job_id)
        if job is None:
            return
        job.status, job.started_at = "running", datetime.now(UTC)
        db.commit()
    try:
        fn(JobContext(job_id))
        with SessionLocal() as db:
            job = db.get(JobRun, job_id)
            if job:
                job.status, job.progress, job.finished_at = "succeeded", 1.0, datetime.now(UTC)
                db.commit()
    except Exception as e:  # recorded, never swallowed silently
        log.error("job %s failed: %s\n%s", job_id, e, traceback.format_exc())
        with SessionLocal() as db:
            job = db.get(JobRun, job_id)
            if job:
                job.status, job.finished_at = "failed", datetime.now(UTC)
                job.error = getattr(e, "message", None) or str(e) or e.__class__.__name__
                db.commit()


def submit(job_id: int, fn: Callable[[JobContext], None]) -> None:
    if SYNC_MODE:
        _run(job_id, fn)
    else:
        _executor.submit(_run, job_id, fn)


def fail_interrupted_jobs(db: Session) -> int:
    res = db.execute(
        update(JobRun)
        .where(JobRun.status.in_(["queued", "running"]))
        .values(status="failed", error="Interrupted by API restart", finished_at=datetime.now(UTC))
    )
    db.commit()
    return res.rowcount or 0
