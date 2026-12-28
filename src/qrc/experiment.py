"""One experiment = one dataset + one config -> one JSON report."""

from __future__ import annotations

import hashlib
import json
import time

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sklearn.inspection import permutation_importance

from . import __version__
from .backtest import (
    bootstrap_sharpe_diff,
    classification_metrics,
    downsample_curve,
    net_returns,
    positions_from_proba,
    strategy_metrics,
    walk_forward_folds,
)
from .data import DataError
from .features import FEATURES, LABEL_HORIZON, make_dataset
from .models import DESCRIPTIONS, MODELS, make_model

COST_GRID = [0.0, 2.0, 5.0, 10.0, 20.0]


class ExperimentConfig(BaseModel):
    dataset_id: str
    model: str = Field("logreg", pattern="^(" + "|".join(MODELS) + ")$")
    n_splits: int = Field(5, ge=2, le=20)
    min_train: int = Field(500, ge=100)
    embargo: int = Field(5, ge=0, le=60)
    cost_bps: float = Field(5.0, ge=0, le=100)
    band: float = Field(0.0, ge=0, le=0.2, description="no-trade band around p=0.5")
    allow_short: bool = False
    periods_per_year: int = Field(252, ge=12, le=366)
    seed: int = 42

    def idempotency_key(self, dataset_sha: str) -> str:
        payload = self.model_dump(exclude={"dataset_id"})
        payload["dataset_sha"] = dataset_sha
        payload["code"] = __version__
        blob = json.dumps(payload, sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()


def run_experiment(df: pd.DataFrame, cfg: ExperimentConfig) -> dict:
    t0 = time.perf_counter()
    X, y, fwd = make_dataset(df)
    gap = LABEL_HORIZON + cfg.embargo
    if len(X) < cfg.min_train + gap + 100:
        raise DataError(f"{len(X)} usable rows; need at least {cfg.min_train + gap + 100}")
    folds = walk_forward_folds(len(X), cfg.n_splits, cfg.min_train, gap)

    proba = np.full(len(X), np.nan)
    fold_rows = []
    model = None
    for k, f in enumerate(folds):
        model = make_model(cfg.model, cfg.seed)
        model.fit(X.iloc[: f.train_end], y.iloc[: f.train_end])
        test = slice(f.test_start, f.test_end)
        proba[test] = model.predict_proba(X.iloc[test])[:, 1]
        fold_rows.append({
            "fold": k,
            "train_start": X.index[0].date().isoformat(),
            "train_end": X.index[f.train_end - 1].date().isoformat(),
            "test_start": X.index[f.test_start].date().isoformat(),
            "test_end": X.index[f.test_end - 1].date().isoformat(),
            "n_train": f.train_end,
            "n_test": f.test_end - f.test_start,
        })

    oos = ~np.isnan(proba)
    idx = X.index[oos]
    p, yy, r = proba[oos], y.values[oos], fwd.values[oos]
    ppy = cfg.periods_per_year

    pos = positions_from_proba(p, cfg.band, cfg.allow_short)
    pos_bh = np.ones_like(r)
    mom = X["ret_20"].values[oos]
    pos_mom = np.where(mom > 0, 1.0, -1.0 if cfg.allow_short else 0.0)

    def run(position, bps):
        return net_returns(position, r, bps)

    net, net_bh, net_mom = (run(x, cfg.cost_bps) for x in (pos, pos_bh, pos_mom))

    for row, f in zip(fold_rows, folds, strict=True):
        sl = slice(f.test_start - folds[0].test_start, f.test_end - folds[0].test_start)
        fm = classification_metrics(yy[sl], p[sl], cfg.seed) if len(np.unique(yy[sl])) == 2 else {}
        row.update({
            "auc": fm.get("auc"),
            "accuracy": fm.get("accuracy"),
            "sharpe_model": strategy_metrics(net[sl], pos[sl], ppy)["sharpe"],
            "sharpe_buy_hold": strategy_metrics(net_bh[sl], pos_bh[sl], ppy)["sharpe"],
        })

    baselines = {
        "buy_hold": strategy_metrics(net_bh, pos_bh, ppy),
        "momentum_20": strategy_metrics(net_mom, pos_mom, ppy),
    }
    comparison = {
        name: bootstrap_sharpe_diff(net, b, ppy, seed=cfg.seed)
        for name, b in (("buy_hold", net_bh), ("momentum_20", net_mom))
    }
    best = max(baselines, key=lambda k: baselines[k]["sharpe"])
    beats = comparison[best]["ci95_low"] > 0

    last = folds[-1]
    imp = permutation_importance(
        model, X.iloc[last.test_start: last.test_end], y.iloc[last.test_start: last.test_end],
        scoring="roc_auc", n_repeats=5, random_state=cfg.seed,
    )
    importance = sorted(
        ({"feature": f, "auc_drop": float(m)} for f, m in zip(FEATURES, imp.importances_mean,
                                                               strict=True)),
        key=lambda d: -d["auc_drop"],
    )

    cost_sens = []
    for bps in COST_GRID:
        cost_sens.append({
            "cost_bps": bps,
            "sharpe_model": strategy_metrics(run(pos, bps), pos, ppy)["sharpe"],
            "sharpe_buy_hold": strategy_metrics(run(pos_bh, bps), pos_bh, ppy)["sharpe"],
            "total_return_model": strategy_metrics(run(pos, bps), pos, ppy)["total_return"],
        })

    curve = downsample_curve(idx, {
        "model": np.cumprod(1 + net), "buy_hold": np.cumprod(1 + net_bh),
        "momentum_20": np.cumprod(1 + net_mom),
    })

    cls = classification_metrics(yy, p, cfg.seed)
    verdict = (
        f"The model beats the best baseline ({best}) after {cfg.cost_bps:g} bps costs: "
        "the 95% interval of the Sharpe difference is above zero."
        if beats else
        f"No evidence that the model beats the best baseline ({best}) after {cfg.cost_bps:g} bps "
        "costs: the 95% interval of the Sharpe difference includes or is below zero."
    )
    warnings = []
    if cls["auc_ci95_low"] <= 0.5:
        warnings.append("AUC interval includes 0.5: the ranking skill may be noise.")
    if baselines["buy_hold"]["n_days"] < 2 * ppy:
        warnings.append("Less than two years out of sample: intervals are wide.")

    return {
        "schema": "qrc.report.v1",
        "code_version": __version__,
        "config": cfg.model_dump(),
        "model_description": DESCRIPTIONS[cfg.model],
        "data": {
            "n_rows_usable": int(len(X)),
            "start": X.index[0].date().isoformat(),
            "end": X.index[-1].date().isoformat(),
            "oos_start": idx[0].date().isoformat(),
            "oos_end": idx[-1].date().isoformat(),
            "features": FEATURES,
            "label": "1 if close[t+1] > close[t] else 0",
        },
        "validation": {
            "method": "expanding walk-forward",
            "n_folds": len(folds),
            "gap_bars": gap,
            "label_horizon": LABEL_HORIZON,
            "embargo": cfg.embargo,
            "folds": fold_rows,
        },
        "classification": cls,
        "strategy": strategy_metrics(net, pos, ppy),
        "baselines": baselines,
        "best_baseline": best,
        "comparison": comparison,
        "beats_best_baseline": bool(beats),
        "verdict": verdict,
        "warnings": warnings,
        "feature_importance": importance,
        "cost_sensitivity": cost_sens,
        "equity_curve": curve,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
