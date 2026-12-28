"""Paper trading: a forward test on bars the experiment never saw.

Each step takes a fresh data snapshot (CSV), retrains the experiment's model on every
labeled bar, records the position for the next bar and marks earlier positions to market.
It writes rows to a ledger table. There is no broker client in this project.
"""

from __future__ import annotations

import numpy as np
from sqlalchemy import select

from . import db
from .backtest import positions_from_proba
from .data import DataError, load_clean
from .db import Experiment, PaperTrade
from .experiment import ExperimentConfig
from .features import build_features, make_dataset
from .models import make_model


def step(exp_id: str, csv_text: str) -> dict:
    df = load_clean(csv_text)
    with db.session() as s:
        exp = s.get(Experiment, exp_id)
        if exp is None or exp.status != "succeeded":
            raise DataError("paper trading needs a succeeded experiment")
        cfg = ExperimentConfig(**exp.config)

        X, y, _ = make_dataset(df)
        model = make_model(cfg.model, cfg.seed).fit(X, y)
        feats = build_features(df)
        last = df.index[-1]
        x_last = feats.loc[[last]]
        if x_last.isna().any(axis=None):
            raise DataError("latest bar has incomplete features")
        p = float(model.predict_proba(x_last)[:, 1][0])
        pos = float(positions_from_proba(np.array([p]), cfg.band, cfg.allow_short)[0])

        day = last.date().isoformat()
        created = False
        if s.scalar(select(PaperTrade).where(PaperTrade.experiment_id == exp_id,
                                             PaperTrade.date == day)) is None:
            s.add(PaperTrade(experiment_id=exp_id, date=day, prob_up=p, position=pos,
                             close=float(df["close"].iloc[-1])))
            created = True
        s.flush()

        rows = s.scalars(select(PaperTrade).where(PaperTrade.experiment_id == exp_id)
                         .order_by(PaperTrade.date)).all()
        closes = df["close"]
        dates = [d.date().isoformat() for d in df.index]
        pos_of = {d: i for i, d in enumerate(dates)}
        prev_pos = 0.0
        for row in rows:
            i = pos_of.get(row.date)
            if row.realized_return is None and i is not None and i + 1 < len(dates):
                gross = row.position * (closes.iloc[i + 1] / closes.iloc[i] - 1)
                cost = abs(row.position - prev_pos) * cfg.cost_bps / 1e4
                row.realized_return = float(gross - cost)
            prev_pos = row.position
        s.commit()
        return {"created": created, "decision_date": day, "prob_up": p, "position": pos,
                **ledger(exp_id)}


def ledger(exp_id: str) -> dict:
    with db.session() as s:
        rows = s.scalars(select(PaperTrade).where(PaperTrade.experiment_id == exp_id)
                         .order_by(PaperTrade.date)).all()
        realized = [r.realized_return for r in rows if r.realized_return is not None]
        return {"trades": [r.to_dict() for r in rows],
                "cumulative_return": float(np.prod([1 + r for r in realized]) - 1),
                "n_realized": len(realized)}
