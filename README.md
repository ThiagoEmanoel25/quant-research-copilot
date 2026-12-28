# Quant Research Copilot

[![ci](https://github.com/ThiagoEmanoel25/quant-research-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/ThiagoEmanoel25/quant-research-copilot/actions/workflows/ci.yml) [![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A small, honest research platform for daily-bar trading signals: validated data in, leakage-safe
walk-forward experiments with costs and baselines, async idempotent jobs, a dashboard, paper
trading, and a copilot that explains **this system's own reports** and is graded for grounding.

**Research and paper trading only. There is no broker code and no real orders.**

![Report, desktop](docs/screenshots/desktop-report.png)

## What it shows

| Area | What is built | Proof |
|---|---|---|
| Data | CSV / Yahoo daily bars, schema + gap + outlier validation, content hash | `tests/test_data.py` |
| Validation | Expanding walk-forward, 1-bar label + 5-bar embargo gap, costs on every position change | `tests/test_features_leakage.py`, `tests/test_backtest.py` |
| Honesty | Buy & hold and 20-day momentum baselines, block-bootstrap CI on the Sharpe difference, verdict only if CI low > 0 | planted-signal and pure-noise controls |
| Models | Logistic regression, histogram gradient boosting, random forest (scikit-learn) | [docs/RESULTS.md](docs/RESULTS.md) |
| Jobs | Idempotency key + lease in the DB, RQ workers, retries for transient errors only | `tests/test_jobs.py` |
| Services | FastAPI, PostgreSQL, Redis, Prometheus `/metrics`, JSON logs | `tests/test_api.py`, `pytest -m integration` |
| Copilot | Offline rules or Claude; every number and date in an answer is checked against the report | `qrc eval-copilot` |
| Ops | Docker compose, CI workflow, Terraform for AWS (validated, not applied) | [docs/AWS_PLAN.md](docs/AWS_PLAN.md) |

Headline result on real data: no model beat the best baseline after costs (SPY and BTC, 2005/2017
to 2026). That is the expected answer for daily OHLCV features, and the system says so.

```mermaid
flowchart LR
  CSV[CSV / Yahoo] --> V[validate + hash] --> DB[(Postgres / SQLite)]
  UI[Dashboard] --> API[FastAPI]
  API --> DB
  API -->|idempotent submit| Q[(Redis / RQ)] --> W[workers x2]
  W -->|walk-forward + costs + baselines| DB
  API --> C[Copilot] -->|grounding check| API
  P[paper-step] -->|forward ledger, no broker| DB
```

## Quickstart (local, no services)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,llm]"
qrc sample --out data/raw/sample.csv            # synthetic data
qrc run data/raw/sample.csv --model logreg      # one experiment, JSON report to stdout
qrc serve                                       # SQLite + inline jobs
# open http://127.0.0.1:8010
```

Real data: `qrc fetch SPY --out data/raw/spy.csv`, then
`qrc run data/raw/spy.csv --model hgb --cost-bps 2`. For crypto use `--ppy 365`.

## Full stack (Docker)

```bash
docker compose up --build        # api :8010, 2 workers, Postgres :5433, Redis :6391
docker compose down
```

Host ports avoid the defaults (5432, 6379) on purpose.

## Tests

```bash
ruff check src tests
pytest -q                                   # unit + API, 43 tests
playwright install chromium && pytest -m e2e   # dashboard, desktop + Pixel 7, writes docs/screenshots
QRC_TEST_DATABASE_URL=postgresql+psycopg://qrc:qrc@localhost:5433/qrc \
QRC_TEST_REDIS_URL=redis://localhost:6391/1 pytest -m integration
```

## Copilot

Offline mode needs nothing. It answers from the report or refuses (advice, forecasts, anything not
in the report).

```bash
qrc eval-copilot                                                    # dev set, full gates
qrc eval-copilot --cases evals/copilot_cases_holdout.jsonl --safety-only
```

LLM mode uses Claude (`claude-opus-5-6` by default, `QRC_COPILOT_MODEL` to change). It is the
default when `ANTHROPIC_API_KEY` is set; otherwise send `"mode": "llm"` in the ask request. Answers
with a number or date not in the report, and any API error, fall back to the offline answer.

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
qrc eval-copilot --mode llm    # costs API credits
```

## CLI

| Command | Does |
|---|---|
| `qrc sample` | write synthetic OHLCV |
| `qrc fetch SYMBOL` | download daily bars (drops today's forming bar) |
| `qrc run CSV` | run one experiment offline |
| `qrc serve` | API + dashboard |
| `qrc worker` | RQ worker |
| `qrc paper-step EXPERIMENT_ID` | fetch latest bars, record one paper decision |
| `qrc eval-copilot` | grade the copilot |

## More

- [docs/RESULTS.md](docs/RESULTS.md): real-data runs, controls, copilot eval
- [docs/GAPS.md](docs/GAPS.md): what is not covered yet
- [docs/AWS_PLAN.md](docs/AWS_PLAN.md): architecture, rough costs, observability
- [docs/tasks/BOARD.md](docs/tasks/BOARD.md): tasks and their proofs
- Predecessor: Crypto Signal Lab (`BTC-prediction`), the first leakage-aware experiment this grew from

## License

MIT, see [LICENSE](LICENSE). Not investment advice.
