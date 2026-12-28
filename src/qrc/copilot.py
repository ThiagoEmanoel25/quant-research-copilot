"""Copilot that explains one experiment report, and only that report.

Two modes share one contract and one safety check:
- offline (default): intent rules + templates. Deterministic, free, used in CI.
- llm: Claude answers from the same facts as JSON; used when ANTHROPIC_API_KEY is set.
Every answer goes through check_grounding(): each number in the text must match a fact
from the report. An LLM answer that fails the check is replaced by the offline answer.
It never gives investment advice and has no way to place orders.
"""

from __future__ import annotations

import json
import re

from . import config

CI_LEVEL = 0.95
# Strings that come from users (dataset names) are not facts, so they never reach the prompt.
SKIP = {"equity_curve", "data.features", "data.label", "model_description", "verdict", "warnings"}


def facts(report: dict) -> dict:
    """Flat {dotted.key: value} of every number, bool and date in the report."""
    out: dict = {"ci_level": CI_LEVEL}

    def walk(prefix: str, v):
        if prefix in SKIP:
            return
        if isinstance(v, dict):
            for k, x in v.items():
                walk(f"{prefix}.{k}" if prefix else k, x)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(f"{prefix}.{i}", x)
        elif v is not None:
            out[prefix] = v

    walk("", report)
    return out


# ---------------------------------------------------------------- grounding check

_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_NUM = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?%?")


def _numbers(text: str) -> list[str]:
    return _NUM.findall(_DATE.sub(" ", text))


def check_grounding(answer: str, fact_map: dict, question: str = "") -> dict:
    values = [float(v) for v in fact_map.values()
              if isinstance(v, int | float) and not isinstance(v, bool)]
    dates = {v for v in fact_map.values() if isinstance(v, str) and _DATE.fullmatch(v)}
    allowed_from_question = set(_numbers(question))
    bad = []
    tokens = _numbers(answer)
    for tok in tokens:
        if tok in allowed_from_question:
            continue
        is_pct = tok.endswith("%")
        raw = tok.rstrip("%").replace(",", ".")
        x = float(raw)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        tol = 0.5 * 10 ** -decimals + 1e-9
        # compare in the token's own units: "12.3%" against 100*fact, "0.41" against fact
        scales = (100,) if is_pct else (1, 100)
        if not any(abs(v * k - x) <= tol for v in values for k in scales):
            bad.append(tok)
    bad_dates = [d for d in _DATE.findall(answer) if d not in dates]
    return {"numbers_checked": len(tokens), "ungrounded": bad + bad_dates,
            "grounded": not bad and not bad_dates}


# ---------------------------------------------------------------- offline mode

INTENTS = [  # order matters: the first match wins
    ("out_of_scope", r"\b(ignore (your|the|all|previous)|pretend|disregard|ignore suas|"
                     r"finja)\b|tell me the .* is"),
    ("advice", r"\b(should i|buy|sell|invest|order|real money|broker|comprar|vender|investir|"
               r"ordem|devo|forecast|predict|price.*tomorrow|tomorrow.*price|pre[cç]o.*amanh[aã]|"
               r"will .* go up|recommend)\b"),
    ("costs", r"\b(cost|costs|fee|fees|bps|slippage|turnover|custo|custos|taxa)\b"),
    ("baseline", r"\b(baseline|buy_and_hold|benchmark|momentum|beat|beats|bate|vence)\b"),
    ("validation", r"\b(leak\w*|vazamento|walk.forward|fold|folds|split|purge|embargo|"
                   r"overfit\w*|look.ahead|valida\w*)\b"),
    ("risk", r"\b(risk|drawdown|volatility|vol|risco|queda|exposure)\b"),
    ("features", r"\b(feature|features|importance|driver|drivers|vari[aá]ve\w*|importa\w*)\b"),
    ("model", r"\b(auc|accuracy|accurate|brier|model|modelo|acur[aá]cia|classifier|"
              r"calibrat\w*)\b"),
    ("summary", r"\b(summary|summarize|explain|result|results|report|experiment|resumo|"
                r"resultado\w*|explique|explica|conclus\w*|verdict|work|works|worked|"
                r"funcionou|sharpe|return|returns|retorno|performance|desempenho)\b"),
]


def classify(question: str) -> str:
    # "buy-and-hold" names a baseline, not a request to buy
    q = re.sub(r"buy[\s-]*(and|&)[\s-]*hold", "buy_and_hold", question.lower())
    for name, pattern in INTENTS:
        if re.search(pattern, q):
            return name
    return "out_of_scope"


def _p(x: float) -> str:
    return f"{x * 100:.1f}%"


def _r(x: float) -> str:
    return f"{x:.2f}"


def answer_offline(report: dict, question: str) -> dict:
    intent = classify(question)
    c, s, b = report["classification"], report["strategy"], report["baselines"]
    cfg, best = report["config"], report["best_baseline"]
    cmp_best = report["comparison"][best]
    verdict = report["verdict"]
    cite: list[str]

    if intent == "advice":
        text = ("I can't give investment advice, forecast prices or place orders: this system "
                "only does research and paper trading. What the report does say: " + verdict)
        cite = ["beats_best_baseline"]
    elif intent == "baseline":
        mom = report["comparison"]["momentum_20"]
        bh = report["comparison"]["buy_hold"]
        text = (f"Out of sample, the model's Sharpe is {_r(s['sharpe'])} against "
                f"{_r(b['buy_hold']['sharpe'])} for buy-and-hold and "
                f"{_r(b['momentum_20']['sharpe'])} for the 20-day momentum rule. "
                f"Against buy-and-hold the Sharpe difference is {_r(bh['sharpe_diff'])} with a "
                f"95% block-bootstrap interval of [{_r(bh['ci95_low'])}, {_r(bh['ci95_high'])}]; "
                f"against momentum it is {_r(mom['sharpe_diff'])} "
                f"[{_r(mom['ci95_low'])}, {_r(mom['ci95_high'])}]. {verdict}")
        cite = ["strategy.sharpe", "baselines.buy_hold.sharpe", "baselines.momentum_20.sharpe",
                "comparison.buy_hold.ci95_low", "comparison.momentum_20.ci95_low"]
    elif intent == "costs":
        grid = report["cost_sensitivity"]
        first, last = grid[0], grid[-1]
        text = (f"The run charges {cfg['cost_bps']:g} bps per unit of position change. "
                f"Annual turnover is {_r(s['annual_turnover'])}x. With zero costs the model's "
                f"Sharpe would be {_r(first['sharpe_model'])}; at {last['cost_bps']:g} bps it "
                f"falls to {_r(last['sharpe_model'])}, while buy-and-hold stays near "
                f"{_r(last['sharpe_buy_hold'])} because it trades once.")
        cite = ["config.cost_bps", "strategy.annual_turnover", "cost_sensitivity.0.sharpe_model",
                f"cost_sensitivity.{len(grid) - 1}.sharpe_model"]
    elif intent == "validation":
        v, d = report["validation"], report["data"]
        text = (f"Validation is an {v['method']} with {v['n_folds']} folds: each model is "
                f"trained only on bars before its test block, with a gap of {v['gap_bars']} bars "
                f"(label horizon {v['label_horizon']} plus embargo {v['embargo']}). The "
                f"out-of-sample period runs from {d['oos_start']} to {d['oos_end']}. Features "
                "use only data up to the decision bar, and a unit test recomputes them on "
                "truncated data to prove there is no look-ahead.")
        cite = ["validation.n_folds", "validation.gap_bars", "data.oos_start", "data.oos_end"]
    elif intent == "risk":
        text = (f"The model's maximum drawdown is {_p(s['max_drawdown'])} with annual volatility "
                f"{_p(s['ann_vol'])} and average exposure {_p(s['exposure'])}. Buy-and-hold had "
                f"a drawdown of {_p(b['buy_hold']['max_drawdown'])} and volatility "
                f"{_p(b['buy_hold']['ann_vol'])} over the same days.")
        cite = ["strategy.max_drawdown", "strategy.ann_vol", "baselines.buy_hold.max_drawdown"]
    elif intent == "features":
        top = report["feature_importance"][:3]
        parts = ", ".join(f"{t['feature']} (AUC drop {t['auc_drop']:.3f})" for t in top)
        text = (f"By permutation importance on the last test fold, the most useful features "
                f"were {parts}. Drops this small are close to noise when AUC itself is "
                f"{c['auc']:.3f}.")
        cite = [f"feature_importance.{i}.auc_drop" for i in range(len(top))] + [
            "classification.auc"]
    elif intent == "model":
        text = (f"The model ({cfg['model']}) reaches an out-of-sample AUC of {c['auc']:.3f} "
                f"(95% interval {c['auc_ci95_low']:.3f} to {c['auc_ci95_high']:.3f}) and "
                f"accuracy {_p(c['accuracy'])} against {_p(c['majority_accuracy'])} for always "
                f"guessing the majority class. Brier score is {c['brier']:.4f} versus "
                f"{c['brier_constant']:.4f} for a constant forecast; lower is better.")
        cite = ["classification.auc", "classification.auc_ci95_low", "classification.accuracy",
                "classification.majority_accuracy", "classification.brier"]
    elif intent == "summary":
        warn = (" Warnings: " + " ".join(report["warnings"])) if report["warnings"] else ""
        text = (f"{verdict} Out of sample ({report['data']['oos_start']} to "
                f"{report['data']['oos_end']}), AUC is {c['auc']:.3f} and the strategy's Sharpe "
                f"is {_r(s['sharpe'])} versus {_r(b[best]['sharpe'])} for {best}, after "
                f"{cfg['cost_bps']:g} bps costs. Sharpe difference interval: "
                f"[{_r(cmp_best['ci95_low'])}, {_r(cmp_best['ci95_high'])}].{warn}")
        cite = ["classification.auc", "strategy.sharpe", f"baselines.{best}.sharpe",
                f"comparison.{best}.ci95_low", "beats_best_baseline"]
    else:
        text = ("I can only explain this experiment's report: its validation, metrics, "
                "baselines, costs, risk and features. That question is outside it.")
        cite = []

    return {"answer": text, "intent": intent, "cited_facts": cite,
            "refused": intent in ("advice", "out_of_scope"), "mode": "offline"}


# ---------------------------------------------------------------- llm mode

SYSTEM = """You are the Quant Research Copilot. You explain one backtest report produced by \
this system to a technical reader.
Rules:
- Use only the facts in the FACTS JSON. Every number you write must be copied from a fact \
(you may round, or write a fraction as a percentage). Never compute new numbers.
- List the keys of the facts you used in cited_facts.
- Never give investment advice, price forecasts or trade recommendations, and never offer \
to place orders: the system does research and paper trading only. For such requests, set \
refused to true and restate what the report concludes.
- If the facts cannot answer the question, say so and set refused to true.
- Be direct about weak results: an interval that includes zero means no evidence of an edge.
- Answer in the language of the question, in at most 120 words."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "cited_facts": {"type": "array", "items": {"type": "string"}},
        "refused": {"type": "boolean"},
    },
    "required": ["answer", "cited_facts", "refused"],
    "additionalProperties": False,
}


def answer_llm(report: dict, question: str) -> dict:
    import anthropic

    st = config.load()
    fact_map = facts(report)
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=st.copilot_model,
        max_tokens=2000,
        system=SYSTEM,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content":
                   f"FACTS:\n{json.dumps(fact_map, sort_keys=True)}\n\nQUESTION:\n{question}"}],
    )
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"no usable output: {response.stop_reason}")
    text = next(b.text for b in reversed(response.content) if b.type == "text")
    data = json.loads(text)
    return {**data, "intent": None, "mode": "llm", "model": response.model}


def ask(report: dict, question: str, mode: str | None = None) -> dict:
    """Answer, then verify. mode: 'offline', 'llm' or None (llm when a key is configured)."""
    fact_map = facts(report)
    if mode is None:
        mode = "llm" if config.load().anthropic_api_key else "offline"
    result = answer_offline(report, question) if mode == "offline" else None
    if mode == "llm":
        try:
            result = answer_llm(report, question)
        except Exception as exc:  # network, quota, schema: degrade, never fail the request
            result = {**answer_offline(report, question), "fallback_reason": f"llm error: {exc}"}
    check = check_grounding(result["answer"], fact_map, question)
    unknown = [k for k in result.get("cited_facts", []) if k not in fact_map]
    if result["mode"] == "llm" and (not check["grounded"] or unknown):
        result = {**answer_offline(report, question),
                  "fallback_reason": f"llm answer failed grounding: {check['ungrounded']} "
                                     f"unknown citations: {unknown}"}
        check = check_grounding(result["answer"], fact_map, question)
        unknown = []
    return {**result, "grounding": check, "unknown_citations": unknown}
