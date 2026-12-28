import pytest

from qrc import db
from qrc.data import canonical_csv, synthetic


@pytest.fixture
def sample_df():
    return synthetic(n=900, seed=3)


@pytest.fixture
def sample_csv(sample_df):
    return canonical_csv(sample_df)


@pytest.fixture
def sqlite_db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("QRC_RETRY_INTERVALS", "")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    db.configure(url)
    return url
