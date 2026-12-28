# Board

Status is "done" only after the proof was run by me on 2026-12-26.

| # | Task | Priority | Proof | Status |
|---|---|---|---|---|
| 1 | Ingest and validate OHLCV CSV, canonical hash | P0 | `pytest tests/test_data.py` | done |
| 2 | Leakage-safe features and label | P0 | `test_features_use_only_past`, `test_future_shock_does_not_move_past_features` | done |
| 3 | Walk-forward with gap, costs, baselines, bootstrap CI, verdict | P0 | `pytest tests/test_backtest.py` (positive + negative control) | done |
| 4 | Small models: logreg, hgb, rf | P0 | 6 real-data runs in `results/`, docs/RESULTS.md | done |
| 5 | Idempotent jobs with retries (inline + RQ) | P0 | `pytest tests/test_jobs.py`; worker stopped/restarted in compose | done |
| 6 | API: datasets, experiments, ask, paper, health, metrics | P0 | `pytest tests/test_api.py`; curl flow on compose stack | done |
| 7 | Postgres + Redis integration | P1 | `pytest -m integration` against compose (1 passed) | done |
| 8 | Dashboard | P1 | `pytest -m e2e`, screenshots in docs/screenshots checked (desktop 1440×1000, Pixel 7) | done |
| 9 | Copilot with grounding check + eval gates | P1 | `qrc eval-copilot` (dev passes full gates, held-out passes safety gates) | done |
| 10 | LLM copilot evaluated live | P2 | `qrc eval-copilot --mode llm` | pending (needs approval: API cost) |
| 11 | Paper trading forward test (no broker) | P1 | `pytest tests/test_paper.py`; `qrc paper-step` | done |
| 12 | Docker + compose (api, 2 workers, Postgres, Redis) | P1 | `docker compose up`, full curl flow, `docker compose down` | done |
| 13 | CI workflow | P1 | `.github/workflows/ci.yml`; each step run locally | done locally, never run on GitHub |
| 14 | Terraform AWS + observability plan | P2 | `terraform fmt -check` + `validate` (Docker image) | done, not applied |
| 15 | Copilot held-out quality (new rules or LLM) | P2 | new held-out set ≥ 0.9 intent accuracy | pending |
| 16 | Auth, migrations (Alembic), HTTPS | P2 | tests + Terraform validate | pending |
