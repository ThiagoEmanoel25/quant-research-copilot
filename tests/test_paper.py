import pytest

from qrc import db, paper
from qrc.data import DataError, canonical_csv, sha256
from qrc.db import Dataset, Experiment
from qrc.experiment import ExperimentConfig


@pytest.fixture
def exp_id(sqlite_db, sample_csv):
    with db.session() as s:
        ds = Dataset(name="t", sha256=sha256(sample_csv), n_rows=900, start="", end="",
                     warnings=[], csv=sample_csv)
        s.add(ds)
        s.flush()
        e = Experiment(idempotency_key="k", dataset_id=ds.id, status="succeeded",
                       config=ExperimentConfig(dataset_id=ds.id, cost_bps=5).model_dump())
        s.add(e)
        s.commit()
        return e.id


def test_step_records_once_and_marks_to_market(exp_id, sample_df):
    first = paper.step(exp_id, canonical_csv(sample_df.iloc[:-1]))
    assert first["created"] and first["n_realized"] == 0
    assert first["position"] in (0.0, 1.0)
    again = paper.step(exp_id, canonical_csv(sample_df.iloc[:-1]))
    assert not again["created"] and len(again["trades"]) == 1

    nxt = paper.step(exp_id, canonical_csv(sample_df))
    assert nxt["created"] and len(nxt["trades"]) == 2 and nxt["n_realized"] == 1
    t0 = nxt["trades"][0]
    close = sample_df["close"]
    expected = t0["position"] * (close.iloc[-1] / close.iloc[-2] - 1) - t0["position"] * 5 / 1e4
    assert t0["realized_return"] == pytest.approx(expected)
    assert nxt["cumulative_return"] == pytest.approx(expected)


def test_step_needs_succeeded_experiment(sqlite_db, sample_csv):
    with pytest.raises(DataError):
        paper.step("nope", sample_csv)


def test_no_broker_code():
    import pathlib

    import qrc
    src = " ".join(p.read_text().lower() for p in pathlib.Path(qrc.__file__).parent.glob("*.py"))
    for word in ("alpaca", "ccxt", "ib_insync", "place_order", "submit_order"):
        assert word not in src
