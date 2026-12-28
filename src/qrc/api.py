"""HTTP API and dashboard."""

from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, text
from starlette.concurrency import run_in_threadpool

from . import __version__, config, copilot, db, jobs, paper
from .data import DataError, canonical_csv, read_csv_text, sha256, validate
from .db import Dataset, Experiment
from .experiment import ExperimentConfig

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("qrc.api")

HTTP_REQUESTS = Counter("qrc_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram("qrc_http_request_seconds", "HTTP latency", ["route"])
COPILOT_ANSWERS = Counter("qrc_copilot_answers_total", "Copilot answers",
                          ["mode", "grounded", "refused"])


class JsonFormatter(logging.Formatter):
    def format(self, record):
        out = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name,
               "msg": record.getMessage()}
        for k in ("request_id", "experiment_id", "status", "route", "duration_ms", "mode",
                  "grounded", "refused", "fallback"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def setup_logging():
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root = logging.getLogger("qrc")
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    mode: str | None = Field(None, pattern="^(offline|llm)$")


def create_app() -> FastAPI:
    setup_logging()
    db.configure(config.load().database_url)
    app = FastAPI(title="Quant Research Copilot", version=__version__,
                  description="Research and paper trading only. No real orders.")

    @app.middleware("http")
    async def observe(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        t0 = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        dt = time.perf_counter() - t0
        HTTP_REQUESTS.labels(request.method, path, response.status_code).inc()
        HTTP_LATENCY.labels(path).observe(dt)
        response.headers["x-request-id"] = rid
        if path not in ("/metrics", "/health"):
            log.info("request", extra={"request_id": rid, "route": f"{request.method} {path}",
                                       "status": response.status_code,
                                       "duration_ms": round(dt * 1000, 1)})
        return response

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health():
        out = {"version": __version__, "db": "ok", "queue": "inline"}
        with db.session() as s:
            s.execute(text("select 1"))
        st = config.load()
        if st.redis_url:
            from redis import Redis
            try:
                Redis.from_url(st.redis_url, socket_timeout=1).ping()
                out["queue"] = "redis ok"
            except Exception:
                out["queue"] = "redis down"
                return JSONResponse(out, status_code=503)
        return out

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        lines = []
        with db.session() as s:
            rows = s.execute(select(Experiment.status, func.count()).group_by(Experiment.status))
            lines.append("# TYPE qrc_experiments gauge")
            for status, n in rows:
                lines.append(f'qrc_experiments{{status="{status}"}} {n}')
            retried = s.scalar(select(func.count()).where(Experiment.attempts > 1)) or 0
            lines.append("# TYPE qrc_experiments_retried gauge")
            lines.append(f"qrc_experiments_retried {retried}")
        body = generate_latest().decode() + "\n".join(lines) + "\n"
        return Response(body, media_type=CONTENT_TYPE_LATEST)

    @app.post("/datasets", status_code=201)
    async def upload_dataset(request: Request, response: Response,
                             name: str = Query(..., min_length=1, max_length=200)):
        """Body is the raw CSV (date,open,high,low,close,volume). Same content -> same dataset."""
        body = await request.body()
        if len(body) > 20_000_000:
            raise HTTPException(413, "CSV larger than 20 MB")
        return await run_in_threadpool(_store_dataset, body.decode("utf-8", "replace"), name,
                                       response)

    def _store_dataset(csv_text: str, name: str, response: Response):
        try:
            df, report = validate(read_csv_text(csv_text))
        except DataError as exc:
            raise HTTPException(422, {"ok": False, "errors": [str(exc)]}) from exc
        if not report.ok:
            raise HTTPException(422, report.to_dict())
        canon = canonical_csv(df)
        digest = sha256(canon)
        with db.session() as s:
            existing = s.scalar(select(Dataset).where(Dataset.sha256 == digest))
            if existing:
                response.status_code = 200
                return {**existing.summary(), "created": False, "validation": report.to_dict()}
            ds = Dataset(name=name, sha256=digest, n_rows=report.n_rows, start=report.start,
                         end=report.end, warnings=report.warnings, csv=canon)
            s.add(ds)
            s.commit()
            return {**ds.summary(), "created": True, "validation": report.to_dict()}

    @app.get("/datasets")
    def list_datasets():
        with db.session() as s:
            return [d.summary() for d in s.scalars(select(Dataset).order_by(Dataset.created_at))]

    @app.post("/experiments", status_code=202)
    def create_experiment(payload: dict, response: Response):
        try:
            cfg = ExperimentConfig(**payload)
        except ValidationError as exc:
            raise HTTPException(422, json.loads(exc.json())) from exc
        try:
            summary, created = jobs.submit(cfg)
        except jobs.NotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        if not created:
            response.status_code = 200
        return {**summary, "created": created}

    @app.get("/experiments")
    def list_experiments():
        with db.session() as s:
            q = select(Experiment).order_by(Experiment.created_at.desc()).limit(100)
            return [e.summary() for e in s.scalars(q)]

    def _get(exp_id: str) -> Experiment:
        with db.session() as s:
            exp = s.get(Experiment, exp_id)
            if exp is None:
                raise HTTPException(404, "experiment not found")
            return exp

    @app.get("/experiments/{exp_id}")
    def get_experiment(exp_id: str):
        return _get(exp_id).summary(with_report=True)

    @app.post("/experiments/{exp_id}/ask")
    def ask(exp_id: str, body: AskBody):
        exp = _get(exp_id)
        if exp.status != "succeeded":
            raise HTTPException(409, f"experiment is {exp.status}")
        out = copilot.ask(exp.report, body.question, body.mode)
        COPILOT_ANSWERS.labels(out["mode"], out["grounding"]["grounded"], out["refused"]).inc()
        log.info("copilot answer", extra={"experiment_id": exp_id, "mode": out["mode"],
                                          "grounded": out["grounding"]["grounded"],
                                          "refused": out["refused"],
                                          "fallback": bool(out.get("fallback_reason"))})
        return out

    @app.post("/experiments/{exp_id}/paper/step")
    async def paper_step(exp_id: str, request: Request):
        """Forward test on a fresh CSV snapshot in the body. Simulated positions only."""
        csv_text = (await request.body()).decode("utf-8", "replace")

        def run():
            _get(exp_id)
            try:
                return paper.step(exp_id, csv_text)
            except DataError as exc:
                raise HTTPException(422, str(exc)) from exc
        return await run_in_threadpool(run)

    @app.get("/experiments/{exp_id}/paper")
    def paper_ledger(exp_id: str):
        _get(exp_id)
        return paper.ledger(exp_id)

    return app
