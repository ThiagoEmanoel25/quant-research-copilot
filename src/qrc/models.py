"""Small models only: they train in seconds on a laptop and are hard to overfit silently."""

from __future__ import annotations

from collections.abc import Callable

from sklearn.base import ClassifierMixin
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def _logreg(seed: int) -> ClassifierMixin:
    return make_pipeline(StandardScaler(), LogisticRegression(alpha=10.0, max_iter=1000))


def _hgb(seed: int) -> ClassifierMixin:
    return HistGradientBoostingClassifier(
        max_depth=3, max_iter=150, learning_rate=0.05, min_samples_leaf=50,
        l2_regularization=1.0, random_state=seed,
    )


def _rf(seed: int) -> ClassifierMixin:
    return RandomForestClassifier(
        n_estimators=200, max_depth=4, min_samples_leaf=50, n_jobs=1, random_state=seed,
    )


MODELS: dict[str, Callable[[int], ClassifierMixin]] = {
    "logreg": _logreg,
    "hgb": _hgb,
    "rf": _rf,
}

DESCRIPTIONS = {
    "logreg": "L2 logistic regression (alpha=10, i.e. C=0.1) on standardized features",
    "hgb": "Histogram gradient boosting, depth 3, 150 iterations, min 50 samples per leaf",
    "rf": "Random forest, 200 trees, depth 4, min 50 samples per leaf",
}


def make_model(name: str, seed: int) -> ClassifierMixin:
    if name not in MODELS:
        raise ValueError(f"unknown model {name!r}; choose from {sorted(MODELS)}")
    return MODELS[name](seed)
