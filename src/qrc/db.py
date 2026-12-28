"""Persistence: datasets, experiments (the job table) and the paper-trading ledger."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def _id() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    n_rows: Mapped[int] = mapped_column(Integer)
    start: Mapped[str] = mapped_column(String(10))
    end: Mapped[str] = mapped_column(String(10))
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    csv: Mapped[str] = mapped_column(Text)  # canonical CSV; datasets are immutable
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def summary(self) -> dict:
        return {"id": self.id, "name": self.name, "sha256": self.sha256, "n_rows": self.n_rows,
                "start": self.start, "end": self.end, "warnings": self.warnings,
                "created_at": self.created_at.isoformat()}


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"))
    config: Mapped[dict] = mapped_column(JSON)
    # queued -> running -> succeeded | retrying -> running ... | failed
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def summary(self, with_report: bool = False) -> dict:
        out = {"id": self.id, "dataset_id": self.dataset_id, "config": self.config,
               "status": self.status, "attempts": self.attempts, "error": self.error,
               "created_at": self.created_at.isoformat(),
               "finished_at": self.finished_at.isoformat() if self.finished_at else None}
        if self.report:
            out["headline"] = {
                "auc": self.report["classification"]["auc"],
                "sharpe": self.report["strategy"]["sharpe"],
                "sharpe_buy_hold": self.report["baselines"]["buy_hold"]["sharpe"],
                "beats_best_baseline": self.report["beats_best_baseline"],
            }
        if with_report:
            out["report"] = self.report
        return out


class PaperTrade(Base):
    """Simulated positions only. Nothing in this project sends orders to a broker."""

    __tablename__ = "paper_trades"
    __table_args__ = (UniqueConstraint("experiment_id", "date"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"))
    date: Mapped[str] = mapped_column(String(10))  # decision at this close
    prob_up: Mapped[float] = mapped_column(Float)
    position: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    realized_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def to_dict(self) -> dict:
        return {"date": self.date, "prob_up": self.prob_up, "position": self.position,
                "close": self.close, "realized_return": self.realized_return}


_engine = None
_Session: sessionmaker | None = None


def configure(url: str) -> None:
    global _engine, _Session
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {
        "pool_pre_ping": True}
    _engine = create_engine(url, **kwargs)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    with _engine.begin() as conn:
        if _engine.dialect.name == "postgresql":  # API and workers start together
            conn.execute(text("select pg_advisory_xact_lock(7243)"))
        Base.metadata.create_all(conn)


def engine():
    return _engine


@contextmanager
def session() -> Iterator[Session]:
    if _Session is None:
        raise RuntimeError("db.configure() was not called")
    with _Session() as s:
        yield s
