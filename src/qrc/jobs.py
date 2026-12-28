"""Idempotent experiment jobs.

Idempotency lives in the database, not in the queue:
- submit(): the same dataset + config maps to one row (unique idempotency_key), so a
  double click or a client retry never starts a second run.
- run_job(): a duplicate delivery of a finished or in-progress job is a no-op.
Retries: transient errors are re-raised so RQ retries them (or the inline loop does);
DataError is permanent and fails at once.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import config, db, experiment
from .data import DataError, load_clean
from .db import Dataset, Experiment

log = logging.getLogger("qrc.jobs")
LEASE = timedelta(minutes=15)


class NotFound(LookupError):
    pass


def _clean(obj):
    """JSON-safe copy: NaN and inf become null (Postgres JSON rejects NaN)."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_clean(v) for v in obj]
    return obj


def submit(cfg: experiment.ExperimentConfig) -> tuple[dict, bool]:
    """Return (experiment summary, created). created=False means an existing run was reused."""
    with db.session() as s:
        ds = s.get(Dataset, cfg.dataset_id)
        if ds is None:
            raise NotFound(f"dataset {cfg.dataset_id} not found")
        key = cfg.idempotency_key(ds.sha256)
        exp = s.scalar(select(Experiment).where(Experiment.idempotency_key == key))
        if exp is not None and exp.status != "failed":
            return exp.summary(), False
        if exp is None:
            exp = Experiment(idempotency_key=key, dataset_id=ds.id, config=cfg.model_dump())
            s.add(exp)
            try:
                s.commit()
            except IntegrityError:  # a concurrent submit won the race
                s.rollback()
                exp = s.scalar(select(Experiment).where(Experiment.idempotency_key == key))
                return exp.summary(), False
        else:  # explicit resubmit of a failed run
            exp.status, exp.attempts, exp.error = "queued", 0, None
            s.commit()
        exp_id = exp.id
    dispatch(exp_id)
    with db.session() as s:
        return s.get(Experiment, exp_id).summary(), True


def dispatch(exp_id: str) -> None:
    st = config.load()
    if st.redis_url:
        from redis import Redis
        from rq import Queue, Retry

        q = Queue("experiments", connection=Redis.from_url(st.redis_url))
        retry = Retry(max=st.max_attempts - 1, interval=st.retry_intervals or 0) \
            if st.max_attempts > 1 else None
        q.enqueue(run_job, exp_id, retry=retry, job_timeout=900)
        log.info("enqueued", extra={"experiment_id": exp_id})
        return
    for _ in range(st.max_attempts):  # inline mode: same retry semantics, no queue
        try:
            run_job(exp_id)
            return
        except Exception:
            log.warning("inline attempt failed", exc_info=True)


def run_job(exp_id: str) -> str:
    st = config.load()
    if db.engine() is None:  # RQ worker process
        db.configure(st.database_url)
    with db.session() as s:
        exp = s.get(Experiment, exp_id, with_for_update=True)
        if exp is None:
            return "missing"
        if exp.status in ("succeeded", "failed"):
            return exp.status
        if exp.status == "running" and exp.started_at and \
                db.now() - _aware(exp.started_at) < LEASE:
            return "running"  # another worker holds the lease
        exp.status, exp.started_at = "running", db.now()
        exp.attempts += 1
        attempt = exp.attempts
        csv_text = s.get(Dataset, exp.dataset_id).csv
        cfg = experiment.ExperimentConfig(**exp.config)
        s.commit()

    try:
        report = _clean(json.loads(json.dumps(
            experiment.run_experiment(load_clean(csv_text), cfg), default=float)))
    except DataError as exc:
        _finish(exp_id, "failed", error=f"data error (not retried): {exc}")
        return "failed"
    except Exception as exc:
        final = attempt >= st.max_attempts
        _finish(exp_id, "failed" if final else "retrying", error=f"attempt {attempt}: {exc!r}")
        raise
    _finish(exp_id, "succeeded", report=report)
    return "succeeded"


def _aware(dt):
    from datetime import UTC
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite drops tzinfo


def _finish(exp_id: str, status: str, error: str | None = None, report: dict | None = None):
    with db.session() as s:
        exp = s.get(Experiment, exp_id)
        exp.status, exp.error = status, error
        if report is not None:
            exp.report = report
        if status in ("succeeded", "failed"):
            exp.finished_at = db.now()
        s.commit()
    log.info("job finished", extra={"experiment_id": exp_id, "status": status})
