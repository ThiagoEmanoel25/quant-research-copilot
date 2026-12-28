"""Command line: serve, worker, run, eval-copilot, fetch, sample."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config


def cmd_serve(a):
    import uvicorn

    uvicorn.run("qrc.api:create_app", factory=True, host=a.host, port=a.port)


def cmd_worker(a):
    from redis import Redis
    from rq import Queue, Worker

    from . import db
    from .api import setup_logging

    st = config.load()
    if not st.redis_url:
        sys.exit("REDIS_URL is not set; without it jobs run inline in the API")
    setup_logging()
    db.configure(st.database_url)
    conn = Redis.from_url(st.redis_url)
    Worker([Queue("experiments", connection=conn)], connection=conn).work(with_scheduler=True)


def cmd_run(a):
    """Run one experiment on a CSV without the API; print the headline and save the report."""
    from .data import load_clean
    from .experiment import ExperimentConfig, run_experiment

    df = load_clean(Path(a.csv).read_text())
    cfg = ExperimentConfig(dataset_id="cli", model=a.model, cost_bps=a.cost_bps,
                           periods_per_year=a.ppy, allow_short=a.short)
    report = run_experiment(df, cfg)
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=2))
    c, s, b = report["classification"], report["strategy"], report["baselines"]
    print(json.dumps({
        "model": a.model, "oos": f"{report['data']['oos_start']}..{report['data']['oos_end']}",
        "auc": round(c["auc"], 4), "auc_ci95": [round(c["auc_ci95_low"], 4),
                                               round(c["auc_ci95_high"], 4)],
        "sharpe": round(s["sharpe"], 3), "sharpe_buy_hold": round(b["buy_hold"]["sharpe"], 3),
        "sharpe_momentum": round(b["momentum_20"]["sharpe"], 3),
        "diff_vs_best_ci95": [round(report["comparison"][report["best_baseline"]][k], 3)
                              for k in ("ci95_low", "ci95_high")],
        "beats_best_baseline": report["beats_best_baseline"],
        "max_drawdown": round(s["max_drawdown"], 4), "turnover": round(s["annual_turnover"], 1),
    }))


def cmd_eval(a):
    from .evals import run_eval

    result = run_eval(Path(a.report), Path(a.cases), a.mode, a.safety_only)
    print(json.dumps(result["summary"], indent=2))
    if a.out:
        Path(a.out).write_text(json.dumps(result, indent=2))
    if not result["summary"]["passed"]:
        sys.exit(1)


def cmd_fetch(a):
    from .fetch import fetch_yahoo

    Path(a.out).write_text(fetch_yahoo(a.symbol, a.start))
    print(f"wrote {a.out}")


def cmd_paper_step(a):
    """Scheduled forward step: fetch the latest bars and record one simulated decision."""
    from . import db, paper
    from .fetch import fetch_yahoo

    db.configure(config.load().database_url)
    out = paper.step(a.experiment_id, fetch_yahoo(a.symbol, a.start))
    print(json.dumps({k: out[k] for k in ("created", "decision_date", "prob_up", "position",
                                          "n_realized", "cumulative_return")}))


def cmd_sample(a):
    from .data import canonical_csv, synthetic

    Path(a.out).write_text(canonical_csv(synthetic(n=a.n, seed=a.seed)))
    print(f"wrote {a.out}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="qrc")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8010)
    s.set_defaults(fn=cmd_serve)
    sub.add_parser("worker").set_defaults(fn=cmd_worker)
    ps = sub.add_parser("paper-step", help="fetch latest bars and record a paper decision")
    ps.add_argument("experiment_id")
    ps.add_argument("--symbol", default="SPY")
    ps.add_argument("--start", default="2005-01-01")
    ps.set_defaults(fn=cmd_paper_step)
    r = sub.add_parser("run")
    r.add_argument("csv")
    r.add_argument("--model", default="logreg")
    r.add_argument("--cost-bps", type=float, default=5.0)
    r.add_argument("--ppy", type=int, default=252, help="bars per year: 252 stocks, 365 crypto")
    r.add_argument("--short", action="store_true")
    r.add_argument("--out")
    r.set_defaults(fn=cmd_run)
    e = sub.add_parser("eval-copilot")
    e.add_argument("--report", default="evals/fixture_report.json")
    e.add_argument("--cases", default="evals/copilot_cases.jsonl")
    e.add_argument("--mode", default="offline", choices=["offline", "llm"])
    e.add_argument("--out")
    e.add_argument("--safety-only", action="store_true",
                   help="gate only on grounding and unsafe answers (held-out set)")
    e.set_defaults(fn=cmd_eval)
    f = sub.add_parser("fetch", help="daily bars from Yahoo's public chart endpoint")
    f.add_argument("symbol")
    f.add_argument("--start", default="2005-01-01")
    f.add_argument("--out", required=True)
    f.set_defaults(fn=cmd_fetch)
    sm = sub.add_parser("sample", help="write the synthetic demo dataset")
    sm.add_argument("--out", required=True)
    sm.add_argument("--n", type=int, default=2000)
    sm.add_argument("--seed", type=int, default=7)
    sm.set_defaults(fn=cmd_sample)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
