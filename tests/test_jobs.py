import json
from pathlib import Path

import fakeredis
import pytest
from rq import Queue, SimpleWorker

from qrc import db, experiment, jobs
from qrc.data import DataError, canonical_csv, sha256
from qrc.db import Dataset, Experiment

FAKE_REPORT = {**json.loads((Path(__file__).parents[1] / "evals/fixture_report.json").read_text()),
               "value": float("nan")}


def add_dataset(csv: str) -> str:
    with db.session() as s:
        ds = Dataset(name="t", sha256=sha256(csv), n_rows=1, start="", end="", warnings=[],
                     csv=csv)
        s.add(ds)
        s.commit()
        return ds.id


def status(exp_id):
    with db.session() as s:
        e = s.get(Experiment, exp_id)
        return e.status, e.attempts, e.error


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake(df, cfg):
        seen.append(cfg.model)
        return FAKE_REPORT
    monkeypatch.setattr(experiment, "run_experiment", fake)
    return seen


def test_submit_is_idempotent(sqlite_db, sample_csv, calls):
    ds = add_dataset(sample_csv)
    cfg = experiment.ExperimentConfig(dataset_id=ds)
    first, created = jobs.submit(cfg)
    again, created2 = jobs.submit(cfg)
    assert created and not created2 and first["id"] == again["id"]
    assert calls == ["logreg"]
    assert status(first["id"])[0] == "succeeded"
    with db.session() as s:
        assert s.get(Experiment, first["id"]).report["value"] is None  # NaN cleaned


def test_different_config_is_new_run(sqlite_db, sample_csv, calls):
    ds = add_dataset(sample_csv)
    a, _ = jobs.submit(experiment.ExperimentConfig(dataset_id=ds))
    b, _ = jobs.submit(experiment.ExperimentConfig(dataset_id=ds, cost_bps=10))
    assert a["id"] != b["id"] and len(calls) == 2


def test_duplicate_delivery_is_noop(sqlite_db, sample_csv, calls):
    ds = add_dataset(sample_csv)
    exp, _ = jobs.submit(experiment.ExperimentConfig(dataset_id=ds))
    assert jobs.run_job(exp["id"]) == "succeeded"
    assert jobs.run_job("missing-id") == "missing"
    assert len(calls) == 1 and status(exp["id"])[1] == 1


def test_transient_error_is_retried_then_succeeds(sqlite_db, sample_csv, monkeypatch):
    n = {"calls": 0}

    def flaky(df, cfg):
        n["calls"] += 1
        if n["calls"] < 3:
            raise ConnectionError("blip")
        return FAKE_REPORT
    monkeypatch.setattr(experiment, "run_experiment", flaky)
    exp, _ = jobs.submit(experiment.ExperimentConfig(dataset_id=add_dataset(sample_csv)))
    assert status(exp["id"])[:2] == ("succeeded", 3)


def test_retries_exhausted_marks_failed_and_resubmit_works(sqlite_db, sample_csv, monkeypatch):
    def broken(df, cfg):
        raise ConnectionError("down")
    monkeypatch.setattr(experiment, "run_experiment", broken)
    cfg = experiment.ExperimentConfig(dataset_id=add_dataset(sample_csv))
    exp, _ = jobs.submit(cfg)
    st, attempts, err = status(exp["id"])
    assert (st, attempts) == ("failed", 3) and "down" in err
    monkeypatch.setattr(experiment, "run_experiment", lambda df, c: FAKE_REPORT)
    again, created = jobs.submit(cfg)
    assert created and again["id"] == exp["id"] and status(exp["id"])[0] == "succeeded"


def test_data_error_is_not_retried(sqlite_db, sample_csv, monkeypatch):
    n = {"calls": 0}

    def bad(df, cfg):
        n["calls"] += 1
        raise DataError("too short")
    monkeypatch.setattr(experiment, "run_experiment", bad)
    exp, _ = jobs.submit(experiment.ExperimentConfig(dataset_id=add_dataset(sample_csv)))
    assert n["calls"] == 1 and status(exp["id"])[0] == "failed"


def test_unknown_dataset(sqlite_db):
    with pytest.raises(jobs.NotFound):
        jobs.submit(experiment.ExperimentConfig(dataset_id="nope"))


def test_rq_retry_with_fake_redis(sqlite_db, sample_csv, monkeypatch):
    conn = fakeredis.FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    import redis
    monkeypatch.setattr(redis.Redis, "from_url", classmethod(lambda cls, *a, **k: conn))
    n = {"calls": 0}

    def flaky(df, cfg):
        n["calls"] += 1
        if n["calls"] == 1:
            raise TimeoutError("first delivery fails")
        return FAKE_REPORT
    monkeypatch.setattr(experiment, "run_experiment", flaky)
    exp, created = jobs.submit(experiment.ExperimentConfig(dataset_id=add_dataset(sample_csv)))
    assert created and status(exp["id"])[0] == "queued"
    SimpleWorker([Queue("experiments", connection=conn)], connection=conn).work(burst=True)
    assert status(exp["id"])[:2] == ("succeeded", 2)
    # a stale duplicate message on the queue changes nothing
    Queue("experiments", connection=conn).enqueue(jobs.run_job, exp["id"])
    SimpleWorker([Queue("experiments", connection=conn)], connection=conn).work(burst=True)
    assert n["calls"] == 2


def test_canonical_csv_roundtrip_in_dataset(sample_df):
    assert canonical_csv(sample_df).splitlines()[0] == "date,open,high,low,close,volume"
