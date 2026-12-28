import pytest

from qrc.data import DataError, canonical_csv, load_clean, read_csv_text, sha256, validate


def test_clean_sample_passes(sample_df):
    df, rep = validate(sample_df.reset_index())
    assert rep.ok and rep.n_rows == 900 and not rep.errors


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: d.drop(columns=["volume"]), "missing columns"),
    (lambda d: d.assign(close=d["close"].where(d.index != 10)), "missing"),
    (lambda d: d.assign(close=d["close"].where(d.index != 5, -1.0)), "positive"),
    (lambda d: d.assign(high=d["low"] * 0.9), "OHLC"),
    (lambda d: d.head(100), "rows"),
])
def test_validation_errors(sample_df, mutate, needle):
    raw = mutate(sample_df.reset_index())
    _, rep = validate(raw)
    assert not rep.ok
    assert any(needle.lower() in e.lower() for e in rep.errors), rep.errors


def test_duplicate_dates_rejected(sample_df):
    raw = sample_df.reset_index()
    raw.loc[3, "date"] = raw.loc[2, "date"]
    _, rep = validate(raw)
    assert not rep.ok and any("duplicate" in e.lower() for e in rep.errors)


def test_unsorted_is_warning_and_sorted(sample_df):
    raw = sample_df.reset_index().sample(frac=1, random_state=0)
    df, rep = validate(raw)
    assert rep.ok and rep.warnings
    assert df.index.is_monotonic_increasing


def test_canonical_hash_is_stable(sample_csv):
    df = load_clean(sample_csv)
    assert sha256(canonical_csv(df)) == sha256(sample_csv)
    with pytest.raises(DataError):
        load_clean("date,close\n2020-01-01,1\n")
    assert len(read_csv_text(sample_csv)) == 900


def test_database_url_from_parts(monkeypatch):
    from qrc import config
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "db.internal")
    monkeypatch.setenv("DB_USER", "qrc")
    monkeypatch.setenv("DB_PASSWORD", "p@ss/w:rd")
    assert config.load().database_url == "postgresql+psycopg://qrc:p%40ss%2Fw%3Ard@db.internal:5432/qrc"
