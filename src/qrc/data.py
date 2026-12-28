"""Load and validate daily OHLCV data from CSV."""

from __future__ import annotations

import hashlib
import io
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

REQUIRED = ["date", "open", "high", "low", "close", "volume"]
PRICES = ["open", "high", "low", "close"]


class DataError(ValueError):
    """The data is wrong in a way a retry cannot fix."""


@dataclass
class ValidationReport:
    ok: bool
    n_rows: int = 0
    start: str | None = None
    end: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _count(mask: pd.Series) -> int:
    return int(mask.sum())


def validate(raw: pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Return a clean frame indexed by date, plus a report. Use the frame only if report.ok."""
    errors: list[str] = []
    warnings: list[str] = []
    df = raw.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "adj close" in df.columns:
        warnings.append("'adj close' column ignored; prices are used as given")

    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        return df, ValidationReport(ok=False, errors=[f"missing columns: {missing}"])

    df = df[REQUIRED]
    df["date"] = pd.to_datetime(df["date"], errors="coerce", utc=False)
    bad_dates = _count(df["date"].isna())
    if bad_dates:
        errors.append(f"{bad_dates} rows with unparseable date")
    for c in PRICES + ["volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    nan_rows = _count(df[PRICES + ["volume"]].isna().any(axis=1))
    if nan_rows:
        errors.append(f"{nan_rows} rows with missing or non-numeric values")
    df = df.dropna()

    dups = _count(df["date"].duplicated())
    if dups:
        errors.append(f"{dups} duplicated dates")
    if not df["date"].is_monotonic_increasing:
        warnings.append("dates were not sorted; sorted ascending")
        df = df.sort_values("date")

    nonpos = _count((df[PRICES] <= 0).any(axis=1))
    if nonpos:
        errors.append(f"{nonpos} rows with non-positive prices")
    bad_high = _count(df["high"] < df[["open", "close"]].max(axis=1) - 1e-9)
    bad_low = _count(df["low"] > df[["open", "close"]].min(axis=1) + 1e-9)
    if bad_high or bad_low:
        errors.append(f"OHLC inconsistent: {bad_high} rows high<max(open,close), "
                      f"{bad_low} rows low>min(open,close)")
    if _count(df["volume"] < 0):
        errors.append("negative volume")

    if len(df) < 300:
        errors.append(f"only {len(df)} rows; need at least 300 daily bars")

    df = df.set_index("date")
    if len(df) > 1:
        gaps = df.index.to_series().diff().dt.days
        big = _count(gaps > 7)
        if big:
            warnings.append(f"{big} gaps longer than 7 calendar days")
        rets = df["close"].pct_change().abs()
        jumps = _count(rets > 0.4)
        if jumps:
            warnings.append(f"{jumps} daily moves above 40%; check splits or bad ticks")
        if _count(df["volume"] == 0) > len(df) * 0.05:
            warnings.append("more than 5% of bars have zero volume")

    report = ValidationReport(
        ok=not errors,
        n_rows=len(df),
        start=df.index.min().date().isoformat() if len(df) else None,
        end=df.index.max().date().isoformat() if len(df) else None,
        errors=errors,
        warnings=warnings,
    )
    return df.astype(float), report


def read_csv_text(text: str) -> pd.DataFrame:
    try:
        return pd.read_csv(io.StringIO(text))
    except Exception as exc:  # pandas raises many types
        raise DataError(f"not a readable CSV: {exc}") from exc


def load_clean(text: str) -> pd.DataFrame:
    df, report = validate(read_csv_text(text))
    if not report.ok:
        raise DataError("; ".join(report.errors))
    return df


def canonical_csv(df: pd.DataFrame) -> str:
    """Stable text form of a clean frame: same data, same bytes, same hash."""
    out = df.reset_index()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out.to_csv(index=False, float_format="%.6f", lineterminator="\n")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def synthetic(n: int = 2000, seed: int = 7, start: str = "2015-01-02") -> pd.DataFrame:
    """Regime-switching random walk with a little momentum; used for the demo and tests.

    It is not market data. The point is a known, reproducible input.
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n)
    regime = np.zeros(n)
    state = 0
    for i in range(n):
        if rng.random() < 0.01:
            state = 1 - state
        regime[i] = state
    vol = np.where(regime == 1, 0.02, 0.009)
    eps = rng.standard_normal(n) * vol
    r = np.zeros(n)
    for i in range(1, n):
        r[i] = 0.05 * r[i - 1] + eps[i] + 0.0002
    close = 100 * np.exp(np.cumsum(r))
    open_ = close * np.exp(rng.standard_normal(n) * vol * 0.3)
    high = np.maximum(open_, close) * (1 + np.abs(rng.standard_normal(n)) * vol * 0.5)
    low = np.minimum(open_, close) * (1 - np.abs(rng.standard_normal(n)) * vol * 0.5)
    volume = rng.lognormal(14, 0.3, n) * (1 + regime)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=pd.Index(dates, name="date"),
    )
