"""Walk-forward evaluation, trading costs and baseline comparison."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score


@dataclass(frozen=True)
class Fold:
    train_end: int  # exclusive
    test_start: int
    test_end: int  # exclusive


def walk_forward_folds(n: int, n_splits: int, min_train: int, gap: int) -> list[Fold]:
    """Expanding window. Train rows always end `gap` bars before the test block starts."""
    if min_train + gap >= n:
        raise ValueError(f"not enough rows ({n}) for min_train={min_train} and gap={gap}")
    edges = np.linspace(min_train + gap, n, n_splits + 1).astype(int)
    folds = []
    for s, e in zip(edges[:-1], edges[1:], strict=True):
        if e > s:
            folds.append(Fold(train_end=int(s - gap), test_start=int(s), test_end=int(e)))
    return folds


def positions_from_proba(p: np.ndarray, band: float, allow_short: bool) -> np.ndarray:
    pos = np.where(p > 0.5 + band, 1.0, 0.0)
    if allow_short:
        pos = np.where(p < 0.5 - band, -1.0, pos)
    return pos


def net_returns(pos: np.ndarray, fwd: np.ndarray, cost_bps: float) -> np.ndarray:
    """Return of holding pos[t] from close t to t+1, minus cost on every change of position."""
    turnover = np.abs(np.diff(np.concatenate([[0.0], pos])))
    return pos * fwd - turnover * cost_bps / 1e4


def sharpe(r: np.ndarray, ppy: int) -> float:
    sd = r.std(ddof=1)
    return float(r.mean() / sd * np.sqrt(ppy)) if sd > 0 else 0.0


def strategy_metrics(r: np.ndarray, pos: np.ndarray, ppy: int) -> dict:
    equity = np.cumprod(1 + r)
    years = len(r) / ppy
    peak = np.maximum.accumulate(equity)
    active = pos != 0
    return {
        "total_return": float(equity[-1] - 1),
        "cagr": float(equity[-1] ** (1 / years) - 1) if years > 0 else 0.0,
        "ann_vol": float(r.std(ddof=1) * np.sqrt(ppy)),
        "sharpe": sharpe(r, ppy),
        "max_drawdown": float((equity / peak - 1).min()),
        "annual_turnover": float(np.abs(np.diff(np.concatenate([[0.0], pos]))).mean() * ppy),
        "exposure": float(np.abs(pos).mean()),
        "hit_rate": float((r[active] > 0).mean()) if active.any() else 0.0,
        "n_days": int(len(r)),
    }


def _block_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    starts = rng.integers(0, n, size=int(np.ceil(n / block)))
    idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n]
    return idx % n  # circular


def bootstrap_sharpe_diff(a: np.ndarray, b: np.ndarray, ppy: int, block: int = 20,
                          reps: int = 1000, seed: int = 0) -> dict:
    """Circular block bootstrap of Sharpe(a) - Sharpe(b) on the same days."""
    rng = np.random.default_rng(seed)
    diffs = np.empty(reps)
    for i in range(reps):
        idx = _block_indices(len(a), block, rng)
        diffs[i] = sharpe(a[idx], ppy) - sharpe(b[idx], ppy)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {
        "sharpe_diff": sharpe(a, ppy) - sharpe(b, ppy),
        "ci95_low": float(lo),
        "ci95_high": float(hi),
        "share_resamples_le_0": float((diffs <= 0).mean()),
        "block": block,
        "reps": reps,
    }


def bootstrap_auc(y: np.ndarray, p: np.ndarray, block: int = 20, reps: int = 500,
                  seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(reps):
        idx = _block_indices(len(y), block, rng)
        if len(np.unique(y[idx])) == 2:
            vals.append(roc_auc_score(y[idx], p[idx]))
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return float(lo), float(hi)


def classification_metrics(y: np.ndarray, p: np.ndarray, seed: int) -> dict:
    base = float(y.mean())
    lo, hi = bootstrap_auc(y, p, seed=seed)
    return {
        "auc": float(roc_auc_score(y, p)),
        "auc_ci95_low": lo,
        "auc_ci95_high": hi,
        "accuracy": float(accuracy_score(y, p > 0.5)),
        "majority_accuracy": max(base, 1 - base),
        "brier": float(brier_score_loss(y, p)),
        "brier_constant": float(base * (1 - base)),
        "up_day_rate": base,
    }


def downsample_curve(index: pd.Index, curves: dict[str, np.ndarray], max_points: int = 300):
    step = max(1, len(index) // max_points)
    keep = list(range(0, len(index), step))
    if keep[-1] != len(index) - 1:
        keep.append(len(index) - 1)
    return [
        {"date": index[i].date().isoformat(),
         **{k: round(float(v[i]), 5) for k, v in curves.items()}}
        for i in keep
    ]
