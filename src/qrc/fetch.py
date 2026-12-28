"""Download daily OHLCV from Yahoo's public chart endpoint (no key). For research use only;
check the provider's terms before redistributing the data."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pandas as pd

from .data import canonical_csv, validate


def fetch_yahoo(symbol: str, start: str = "2005-01-01") -> str:
    p1 = int(datetime.fromisoformat(start).replace(tzinfo=UTC).timestamp())
    p2 = int(datetime.now(UTC).timestamp())
    r = httpx.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"period1": p1, "period2": p2, "interval": "1d", "events": "split"},
        headers={"User-Agent": "Mozilla/5.0 (research client)"}, timeout=30,
    )
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    # adjclose corrects splits/dividends; scale OHLC by the same factor
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
    df = pd.DataFrame({
        "date": pd.to_datetime(res["timestamp"], unit="s").normalize(),
        "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
        "volume": q["volume"],
    })
    if adj:
        factor = pd.Series(adj) / df["close"]
        for c in ("open", "high", "low", "close"):
            df[c] = df[c] * factor
    df = df.dropna()
    # today's bar is still forming: a decision on it would use a price that changes later
    df = df[df["date"] < pd.Timestamp(datetime.now(UTC).date())]
    clean, report = validate(df)
    if not report.ok:
        raise ValueError(f"downloaded data failed validation: {report.errors}")
    return canonical_csv(clean)
