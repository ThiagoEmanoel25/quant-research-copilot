import numpy as np
import pytest

from qrc.backtest import (
    bootstrap_sharpe_diff,
    net_returns,
    positions_from_proba,
    walk_forward_folds,
)
from qrc.experiment import ExperimentConfig, run_experiment
from tests.helpers import ohlc_from_returns, planted_signal


def test_folds_keep_gap_and_expand():
    folds = walk_forward_folds(1000, 5, 500, 6)
    assert len(folds) == 5 and folds[0].test_start == 506 and folds[-1].test_end == 1000
    for a, b in zip(folds, folds[1:], strict=False):
        assert b.train_end > a.train_end and b.test_start == a.test_end
    for f in folds:
        assert f.test_start - f.train_end == 6
    with pytest.raises(ValueError):
        walk_forward_folds(100, 5, 95, 6)


def test_costs_charged_on_each_position_change():
    pos = np.array([1, 1, 0, 1.0])
    fwd = np.array([0.01, 0.01, 0.01, 0.01])
    r = net_returns(pos, fwd, cost_bps=10)
    assert np.allclose(r, [0.01 - 0.001, 0.01, -0.001, 0.01 - 0.001])


def test_positions_band_and_short():
    p = np.array([0.4, 0.5, 0.52, 0.7])
    assert positions_from_proba(p, 0.0, False).tolist() == [0, 0, 1, 1]
    assert positions_from_proba(p, 0.05, True).tolist() == [-1, 0, 0, 1]


def test_bootstrap_ci_contains_true_difference():
    rng = np.random.default_rng(0)
    a = rng.normal(0.001, 0.01, 2000)
    ci = bootstrap_sharpe_diff(a, a, 252)
    assert ci["ci95_low"] <= 0 <= ci["ci95_high"]


def test_positive_control_finds_planted_signal():
    rep = run_experiment(planted_signal(), ExperimentConfig(dataset_id="x", model="logreg",
                                                            allow_short=True))
    assert rep["classification"]["auc"] > 0.65
    assert rep["classification"]["auc_ci95_low"] > 0.5
    assert rep["beats_best_baseline"] is True


def test_negative_control_random_walk_has_no_edge():
    r = np.random.default_rng(5).normal(0.0003, 0.01, 1500)
    rep = run_experiment(ohlc_from_returns(r, 5), ExperimentConfig(dataset_id="x"))
    c = rep["classification"]
    lo, hi = c["auc_ci95_low"], c["auc_ci95_high"]
    assert lo < 0.5 < hi
    assert rep["beats_best_baseline"] is False


def test_report_shape_and_costs_monotonic(sample_df):
    rep = run_experiment(sample_df, ExperimentConfig(dataset_id="x"))
    assert rep["schema"] == "qrc.report.v1"
    assert rep["validation"]["gap_bars"] == 6
    sens = rep["cost_sensitivity"]
    totals = [row["total_return_model"] for row in sens]
    assert totals == sorted(totals, reverse=True)  # more cost, never more return
    assert {"buy_hold", "momentum_20"} <= set(rep["baselines"])
