from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.deps import Principal, current_user, require
from apps.api.out import BenchmarkRunOut
from apps.api.schemas import BenchmarkRunIn
from evaluation.runner import run_benchmark
from services.core import audit
from services.core.db import SessionLocal, get_db
from services.core.ids import short_uid
from services.core.models import BenchmarkQuestion, BenchmarkResult, BenchmarkRun
from services.retrieval.engine import experiments

router = APIRouter(tags=["benchmark"])
_lock = threading.Lock()


@router.get("/api/v1/benchmark/questions")
def questions(split: str | None = None, category: str | None = None, user: Principal = Depends(current_user),
              db: Session = Depends(get_db)):
    stmt = select(BenchmarkQuestion)
    if split:
        stmt = stmt.where(BenchmarkQuestion.split == split)
    if category:
        stmt = stmt.where(BenchmarkQuestion.category == category)
    rows = db.scalars(stmt.order_by(BenchmarkQuestion.question_id)).all()
    summary = dict(db.execute(select(BenchmarkQuestion.split, func.count()).group_by(BenchmarkQuestion.split)).all())
    return {"summary": summary, "items": [{"question_id": q.question_id, "category": q.category, "question": q.question,
                                           "as_of": q.as_of.isoformat(), "asset_id": q.asset_id, "split": q.split,
                                           "expected_evidence": q.expected_evidence, "answer_elements": q.answer_elements,
                                           "should_abstain": q.should_abstain, "abstention_condition": q.abstention_condition}
                                          for q in rows]}


@router.get("/api/v1/benchmark/configs")
def configs(user: Principal = Depends(current_user)):
    return experiments()


@router.get("/api/v1/benchmark/runs", response_model=list[BenchmarkRunOut])
def runs(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(BenchmarkRun).order_by(BenchmarkRun.started_at.desc()).limit(300)).all()


@router.post("/api/v1/benchmark/runs", response_model=list[BenchmarkRunOut], status_code=202)
def start_runs(body: BenchmarkRunIn, user: Principal = Depends(require("benchmark:run")), db: Session = Depends(get_db)):
    ex = experiments()
    known = set(ex["baselines"]) | set(ex["ablations"])
    bad = [c for c in body.configs if c not in known]
    if bad:
        raise HTTPException(422, f"Unknown configs: {bad}")
    if db.scalar(select(BenchmarkRun).where(BenchmarkRun.status.in_(("queued", "running")))):
        raise HTTPException(409, "A benchmark is already running")
    group = short_uid("GRP")
    created = []
    for c in body.configs:
        r = BenchmarkRun(run_id=short_uid("RUN"), config_name=c, label=c, split=body.split, status="queued",
                         created_by=user.user_id, group_id=group)
        db.add(r)
        created.append(r)
    audit.record(db, user.user_id, "benchmark.started", "benchmark_group", group, configs=body.configs, split=body.split)
    db.commit()
    ids = [(r.run_id, r.config_name) for r in created]

    def job():
        with _lock:
            for run_id, cfg in ids:
                s = SessionLocal()
                try:
                    run_benchmark(s, cfg, body.split, created_by=user.user_id, group_id=group, run_id=run_id, limit=body.limit)
                finally:
                    s.close()

    threading.Thread(target=job, daemon=True, name=f"bench-{group}").start()
    return created


@router.get("/api/v1/benchmark/runs/{run_id}")
def run_detail(run_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(BenchmarkRun, run_id)
    if r is None:
        raise HTTPException(404, "Run not found")
    res = db.scalars(select(BenchmarkResult).where(BenchmarkResult.run_id == run_id)).all()
    qs = {q.question_id: q for q in db.scalars(select(BenchmarkQuestion)).all()}
    return {"run": BenchmarkRunOut.model_validate(r).model_dump(mode="json"),
            "results": [{"question_id": x.question_id, "category": qs[x.question_id].category if x.question_id in qs else None,
                         "question": qs[x.question_id].question if x.question_id in qs else None,
                         "expected": qs[x.question_id].expected_evidence if x.question_id in qs else [],
                         "metrics": x.metrics, "answer": x.answer, "retrieved": x.retrieved, "latency_ms": x.latency_ms}
                        for x in res]}


@router.get("/api/v1/benchmark/compare")
def compare(run_ids: str = Query(..., description="comma-separated run IDs"), user: Principal = Depends(current_user),
            db: Session = Depends(get_db)):
    ids = [r for r in run_ids.split(",") if r]
    runs_ = [db.get(BenchmarkRun, i) for i in ids]
    if any(r is None for r in runs_):
        raise HTTPException(404, "Unknown run id")
    return {"runs": [BenchmarkRunOut.model_validate(r).model_dump(mode="json") for r in runs_]}
