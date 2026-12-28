"""Features built only from data up to and including day t.

The label is the sign of the return from close t to close t+1, so a position decided
at the close of t earns that return. tests/test_features.py checks the no-look-ahead
property by recomputing features on truncated data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES = [
    "ret_1", "ret_5", "ret_20", "vol_20", "mom_20_risk_adj",
    "close_z_20", "volume_z_20", "rsi_14", "range_1",
]
LABEL_HORIZON = 1  # bars between decision and label resolution


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    logret = np.log(c).diff()
    out = pd.DataFrame(index=df.index)
    out["ret_1"] = logret
    out["ret_5"] = np.log(c / c.shift(5))
    out["ret_20"] = np.log(c / c.shift(20))
    out["vol_20"] = logret.rolling(20).std()
    out["mom_20_risk_adj"] = out["ret_20"] / (out["vol_20"] * np.sqrt(20))
    out["close_z_20"] = (c - c.rolling(20).mean()) / c.rolling(20).std()
    lv = np.log1p(df["volume"])
    out["volume_z_20"] = (lv - lv.rolling(20).mean()) / lv.rolling(20).std()
    gain = logret.clip(lower=0).rolling(14).mean()
    loss = (-logret.clip(upper=0)).rolling(14).mean()
    out["rsi_14"] = gain / (gain + loss)
    out["range_1"] = np.log(df["high"] / df["low"])
    return out.replace([np.inf, -np.inf], np.nan)


def forward_return(df: pd.DataFrame) -> pd.Series:
    """Simple return from close t to close t+1; NaN on the last bar."""
    return df["close"].shift(-1) / df["close"] - 1


def make_dataset(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Rows with complete features and a known next-day return."""
    X = build_features(df)
    fwd = forward_return(df)
    ok = X.notna().all(axis=1) & fwd.notna()
    y = (fwd > 0).astype(int)
    return X[ok], y[ok], fwd[ok]
