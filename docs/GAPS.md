# Known gaps

What this project does not do yet, so nobody reads more into it than is there.

## Research
- **One asset at a time, daily bars, long/flat (optional short).** No cross-sectional or portfolio
  model, no intraday data.
- **Costs are a flat bps per position change.** No spread model, slippage, market impact,
  borrow cost for shorts or funding for crypto.
- **No multiple-testing correction.** Trying many models or configs on one dataset raises the
  chance of a false "edge". A deflated Sharpe or a final untouched period would fix this.
- **Fixed hyperparameters.** No nested tuning inside the walk-forward (on purpose: fewer ways to leak).
- **Survivorship and data quality** depend on the provider. Yahoo's public endpoint is unofficial;
  check its terms before redistributing data. Raw data is not committed.

## Copilot
- **Rule-based mode generalizes poorly**: held-out intent accuracy 0.42, refusal accuracy 0.67
  (over-refusal only; see RESULTS.md). Rules must not be tuned on that held-out set; a new
  held-out set is needed to measure any rule change.
- **LLM mode was not run live or evaluated.** It calls Claude (`claude-opus-5-6` by default,
  `QRC_COPILOT_MODEL` to change) with structured output, then the same grounding check, with
  offline fallback. Running `qrc eval-copilot --mode llm` spends API credits and needs the
  owner's approval and key.
- **Grounding checks numbers and dates, not meaning.** A sentence can cite true numbers and still
  draw a wrong conclusion. An LLM-judge or human review of answers would cover that.

## Engineering
- **No authentication or rate limiting** on the API. Do not expose it publicly as is.
- **No database migrations** (tables are created at start). Alembic is the next step before
  any schema change on a live database.
- **Jobs**: idempotency and retries are tested (inline, fakeredis + RQ, real Postgres + Redis,
  worker stopped and restarted). Not tested: a worker killed in the middle of a job (RQ marks it
  abandoned; the 15-minute lease lets a new delivery take over, but no test proves it).
- **Paper trading is a forward test only.** No broker code exists. Decisions use the close of the
  last complete bar; the fetcher drops the bar of the current UTC day.
- **CI has not run on GitHub** (no remote, nothing pushed). Every step was run locally instead.
- **Terraform is validated, never applied.** No AWS account was used; costs in AWS_PLAN.md are
  estimates. HTTPS needs a domain and ACM certificate; ElastiCache has no in-transit encryption yet.
- **Observability** is logs + Prometheus metrics + CloudWatch alarms. No tracing, no dashboard as code.
