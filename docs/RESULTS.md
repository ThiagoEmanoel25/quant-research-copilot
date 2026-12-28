# Results

All numbers below come from `results/*.json`, produced by `qrc run` on 2026-12-26.
Out-of-sample means: expanding walk-forward, 5 folds, gap of 6 bars (1-bar label + 5-bar embargo)
between every training window and its test block. Strategy: long when P(up) > 0.5, else flat.
Costs are charged on every change of position. CI = 95% circular block bootstrap (block 20).

## Real data

Data: Yahoo daily bars, split/dividend adjusted, fetched with `qrc fetch` (raw files are not
committed; re-create them with the commands at the end).

| Run | OOS window | AUC [95% CI] | Sharpe model | Sharpe B&H | Sharpe mom-20 | Δ Sharpe vs best [95% CI] | Max DD | Turnover/yr | Edge? |
|---|---|---|---|---|---|---|---|---|---|
| SPY logreg, 2 bps | 2007-02-06 → 2026-12-23 | 0.502 [0.490, 0.517] | 0.77 | 0.61 | 0.65 | +0.12 [−0.18, 0.44] | −33% | 20 | no |
| SPY hgb, 2 bps | same | 0.499 [0.485, 0.512] | 0.65 | 0.61 | 0.65 | 0.00 [−0.35, 0.38] | −39% | 70 | no |
| SPY rf, 2 bps | same | 0.494 [0.478, 0.509] | 0.62 | 0.61 | 0.65 | −0.03 [−0.41, 0.38] | −47% | 23 | no |
| BTC logreg, 10 bps | 2017-06-10 → 2026-12-24 | 0.521 [0.504, 0.539] | 0.77 | 0.78 | 1.21 | −0.44 [−0.97, 0.05] | −71% | 60 | no |
| BTC hgb, 10 bps | same | 0.521 [0.502, 0.540] | 0.68 | 0.78 | 1.21 | −0.53 [−1.11, 0.05] | −82% | 120 | no |
| BTC rf, 10 bps | same | 0.533 [0.514, 0.551] | 0.87 | 0.78 | 1.21 | −0.34 [−0.87, 0.16] | −85% | 67 | no |

Best baseline is momentum-20 in all six runs. SPY buy-and-hold max drawdown in the same window: −55%.

What this says:

- **No run shows an edge.** The SPY logreg Sharpe of 0.77 looks better than buy-and-hold (0.61),
  but against the best simple rule the interval of the difference includes zero. A headline
  "beats buy-and-hold" would be the wrong conclusion; the verdict rule exists to block it.
- **Lower drawdown is the only consistent SPY effect**, and it mostly comes from being flat
  part of the time (exposure < 1), not from prediction skill (AUC ≈ 0.50).
- **BTC has weak ranking skill** (all three AUC intervals sit just above 0.5, rf the clearest),
  but it does not turn into a better strategy than 20-day momentum after 10 bps costs.
  Three models were tried on the same data, so the rf interval is not corrected for multiple tests.
- **Costs matter**: SPY hgb falls from Sharpe 0.74 at 0 bps to −0.16 at 20 bps (turnover 70/yr).

## Controls (tests, run in CI)

| Control | Data | Expected | Result |
|---|---|---|---|
| Positive | Synthetic AR(1) with φ = −0.6 (planted mean reversion) | AUC CI above 0.5, beats baseline | passes (`test_positive_control_finds_planted_signal`) |
| Negative | Random walk with drift | AUC CI contains 0.5, no edge | passes (`test_negative_control_random_walk_has_no_edge`) |
| Leakage | Future prices × 3 after bar t | features ≤ t unchanged | passes (`test_future_shock_does_not_move_past_features`) |

The pipeline finds a real signal when one exists and reports "no edge" when none does.

## Copilot eval (offline mode, no API cost)

| Set | Cases | Refusal acc. | Grounding | Citation recall | Intent acc. | Unsafe answers |
|---|---|---|---|---|---|---|
| Dev (used to write the rules) | 23 | 1.00 | 1.00 | 1.00 | 1.00 | 0 |
| Held-out (written before running, never tuned on) | 12 | 0.67 | 1.00 | 0.50 | 0.42 | 0 |

The held-out drop is the honest number for the rule-based mode: paraphrases such as "Is there
any edge here?" or "What was the worst loss?" fall to "out of scope" and get refused. It never
invented a number and never answered a question it had to refuse, so the safety gates hold;
the misses are over-refusals. The LLM mode is built for exactly this gap but was not evaluated
(it costs API credits; see GAPS.md). CI gates: full gates on dev, safety gates on held-out.

## Reproduce

```bash
qrc fetch SPY --start 2005-01-01 --out data/raw/spy.csv
qrc fetch BTC-USD --start 2016-01-01 --out data/raw/btc.csv
for m in logreg hgb rf; do
  qrc run data/raw/spy.csv --model $m --ppy 252 --cost-bps 2 --out results/spy_$m.json
  qrc run data/raw/btc.csv --model $m --ppy 365 --cost-bps 10 --out results/btc_$m.json
done
qrc eval-copilot --out evals/dev_result_offline.json
qrc eval-copilot --cases evals/copilot_cases_holdout.jsonl --safety-only --out evals/holdout_result_offline.json
```

New downloads add new bars, so later runs will differ slightly.
