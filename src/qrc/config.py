"""Settings from environment variables. Defaults run everything locally with SQLite and no Redis."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str  # empty -> jobs run inline in the API process
    max_attempts: int
    retry_intervals: list[int]
    anthropic_api_key: str
    copilot_model: str


def _database_url() -> str:
    """DATABASE_URL, or parts injected by ECS (password from the RDS-managed secret)."""
    if url := os.getenv("DATABASE_URL"):
        return url
    if host := os.getenv("DB_HOST"):
        from urllib.parse import quote

        user, pw = os.environ["DB_USER"], quote(os.environ["DB_PASSWORD"], safe="")
        return f"postgresql+psycopg://{user}:{pw}@{host}:5432/{os.getenv('DB_NAME', 'qrc')}"
    return "sqlite:///./qrc.db"


def load() -> Settings:
    intervals = os.getenv("QRC_RETRY_INTERVALS", "5,30")
    return Settings(
        database_url=_database_url(),
        redis_url=os.getenv("REDIS_URL", ""),
        max_attempts=int(os.getenv("QRC_MAX_ATTEMPTS", "3")),
        retry_intervals=[int(x) for x in intervals.split(",") if x.strip()],
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        copilot_model=os.getenv("QRC_COPILOT_MODEL", "claude-opus-5-6"),
    )
