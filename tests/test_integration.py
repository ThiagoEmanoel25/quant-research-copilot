"""Real Postgres + Redis + RQ worker. Run with:
QRC_TEST_DATABASE_URL=postgresql+psycopg://qrc:qrc@localhost:5433/qrc \
QRC_TEST_REDIS_URL=redis://localhost:6391/0 pytest -m integration
"""

import os

import pytest
from redis import Redis
from rq import Queue, SimpleWorker

from qrc import db, jobs
from qrc.data import canonical_csv, sha256, synthetic
from qrc.db import Dataset, Experiment
from qrc.experiment import ExperimentConfig

DB = os.getenv("QRC_TEST_DATABASE_URL")
RED = os.getenv("QRC_TEST_REDIS_URL")
pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(not (DB and RED), reason="needs Postgres and Redis")]


def test_postgres_redis_worker(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB)
    monkeypatch.setenv("REDIS_URL", RED)
    monkeypatch.setenv("QRC_RETRY_INTERVALS", "")
    db.configure(DB)
    csv = canonical_csv(synthetic(n=900, seed=11))
    with db.session() as s:
        ds = s.query(Dataset).filter_by(sha256=sha256(csv)).one_or_none()
        if ds is None:
            ds = Dataset(name="it", sha256=sha256(csv), n_rows=900, start="", end="",
                         warnings=[], csv=csv)
            s.add(ds)
            s.commit()
        ds_id = ds.id
    cfg = ExperimentConfig(dataset_id=ds_id, seed=int.from_bytes(os.urandom(2), "big"))
    exp, created = jobs.submit(cfg)
    assert created
    conn = Redis.from_url(RED)
    SimpleWorker([Queue("experiments", connection=conn)], connection=conn).work(burst=True)
    with db.session() as s:
        e = s.get(Experiment, exp["id"])
        assert e.status == "succeeded" and e.report["schema"] == "qrc.report.v1"
    assert jobs.submit(cfg)[1] is False
