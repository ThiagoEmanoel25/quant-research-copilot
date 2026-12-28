import numpy as np
import pandas as pd


def ohlc_from_returns(r: np.ndarray, seed: int = 0, start: str = "2010-01-04") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(r))
    open_ = close * (1 + rng.normal(0, 0.002, len(r)))
    high = np.maximum(open_, close) * 1.003
    low = np.minimum(open_, close) * 0.997
    vol = rng.lognormal(14, 0.2, len(r))
    idx = pd.Index(pd.bdate_range(start, periods=len(r)), name="date")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": vol}, index=idx)


def planted_signal(n: int = 1500, seed: int = 1) -> pd.DataFrame:
    """Strong mean reversion: tomorrow's return is predictable from today's (ret_1)."""
    rng = np.random.default_rng(seed)
    eps = rng.normal(0, 0.01, n)
    r = np.zeros(n)
    for i in range(1, n):
        r[i] = -0.6 * r[i - 1] + eps[i]
    return ohlc_from_returns(r, seed)
