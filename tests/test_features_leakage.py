"""No look-ahead: features at bar t must not change when the future changes."""

import numpy as np
import pandas as pd

from qrc.features import FEATURES, build_features, make_dataset


def test_features_use_only_past(sample_df):
    full = build_features(sample_df)
    for t in [60, 200, 451, 899]:
        partial = build_features(sample_df.iloc[: t + 1])
        pd.testing.assert_series_equal(partial.iloc[-1], full.iloc[t], check_names=False)


def test_future_shock_does_not_move_past_features(sample_df):
    t = 500
    shocked = sample_df.copy()
    shocked.iloc[t + 1:, :4] *= 3.0
    shocked.iloc[t + 1:, 4] *= 10.0
    a, b = build_features(sample_df).iloc[: t + 1], build_features(shocked).iloc[: t + 1]
    pd.testing.assert_frame_equal(a, b)


def test_label_is_next_bar(sample_df):
    X, y, fwd = make_dataset(sample_df)
    assert list(X.columns) == FEATURES
    close = sample_df["close"]
    d = X.index[100]
    nxt = close.index[close.index.get_loc(d) + 1]
    assert np.isclose(fwd.loc[d], close[nxt] / close[d] - 1)
    assert y.loc[d] == (close[nxt] > close[d])
    assert X.index[-1] < sample_df.index[-1]  # the last bar has no label
