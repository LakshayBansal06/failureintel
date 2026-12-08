"""Benchmark runner: executes a retrieval configuration over a benchmark split and stores real metrics.

Benchmark runs use the admin clearance (all access levels) so every expected evidence item is
reachable; RBAC is tested separately. The as-of visibility filter is always applied.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from evaluation.retrieval.metrics import (
    evidence_coverage,
    mrr,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
)
from services.core.config import get_settings
from services.core.ids import short_uid
from services.core.models import BenchmarkQuestion, BenchmarkResult, BenchmarkRun, utcnow
from services.core.security import clearance_for
from services.investigation.answer import answer_question
from services.retrieval import models as rmodels
from services.retrieval.engine import load_config, search
from services.retrieval.index import get_indexes

log = logging.getLogger(__name__)
K = 10
RETRIEVE_ITEMS = 40


def _answer_metrics(q: BenchmarkQuestion, ans: dict) -> dict:
    text = ans["answer"].lower()
    elems = [e.lower() for e in q.answer_elements]
    if q.should_abstain:
        correct = 1.0 if ans["abstained"] else 0.0
    elif ans["abstained"]:
        correct = 0.0
    else:
        correct = sum(1 for e in elems if e in text) / len(elems) if elems else 0.0
    cat = get_indexes().catalog
    expected = set(q.expected_evidence)
    cited, rel = 0, 0
    for c in ans["claims"]:
        for e in c["evidence_ids"]:
            it = cat.get(e)
            if not it:
                continue
            cited += 1
            if set(it.incident_refs) & expected or (it.document_id and it.document_id in expected):
                rel += 1
    final_supported = sum(1 for c in ans["claims"] if c["verdict"] == "supported")
    return {
        "answer_correctness": correct,
        "abstained": ans["abstained"],
        "abstention_correct": ans["abstained"] == q.should_abstain,
        "citation_precision_gt": rel / cited if cited else None,
        "claim_support_rate": final_supported / len(ans["claims"]) if ans["claims"] else None,
        "n_claims": len(ans["claims"]),
    }


def run_benchmark(db: Session, config_name: str, split: str = "dev", *, created_by: str = "system",
                  group_id: str | None = None, run_id: str | None = None, weights_version: str | None = None,
                  limit: int | None = None) -> BenchmarkRun:
    cfg = load_config(config_name, weights_version)
    run = db.get(BenchmarkRun, run_id) if run_id else None
    if run is None:
        run = BenchmarkRun(run_id=run_id or short_uid("RUN"), config_name=config_name, label=cfg.label, split=split,
                           status="running", created_by=created_by, group_id=group_id)
        db.add(run)
    run.status = "running"
    run.params = {"config": cfg.__dict__ | {"weights": cfg.weights}, "k": K, **rmodels.describe(),
                  "profile": get_settings().profile, "clearance": "admin"}
    db.commit()
    try:
        qs = list(db.scalars(select(BenchmarkQuestion).where(BenchmarkQuestion.split == split)
                             .order_by(BenchmarkQuestion.question_id)).all())
        if limit:
            qs = qs[:limit]
        clearance = clearance_for("admin")
        per_q = []
        lat = []
        for q in qs:
            t0 = time.perf_counter()
            res = search(db, q.question, as_of=q.as_of, clearance=clearance, k=RETRIEVE_ITEMS, config=cfg)
            ms = (time.perf_counter() - t0) * 1000
            lat.append(ms)
            ranked = res["incident_ranking"]
            rel = {e for e in q.expected_evidence if e.startswith("INC-")}
            graded = {k2: float(v) for k2, v in (q.graded_relevance or {}).items()} or {e: 1.0 for e in rel}
            m = {
                "recall@5": recall_at_k(ranked, rel, 5), "recall@10": recall_at_k(ranked, rel, K),
                "precision@5": precision_at_k(ranked, rel, 5), "mrr": mrr(ranked, rel),
                "ndcg@10": ndcg_at_k(ranked, graded, K),
                "evidence_coverage@20": evidence_coverage(res["results"], q.expected_evidence, 20),
                "leakage_violations": sum(1 for r in res["results"] if r["available_at"] > q.as_of.isoformat()),
            }
            ans = answer_question(db, q.question, as_of=q.as_of, clearance=clearance, config=cfg,
                                  use_verifier=cfg.verifier, search_result=res)
            m.update(_answer_metrics(q, ans))
            per_q.append((q, m))
            db.add(BenchmarkResult(run_id=run.run_id, question_id=q.question_id,
                                   retrieved=[{"item_id": r["item_id"], "score": r["score"], "incident_refs": r["incident_refs"]}
                                              for r in res["results"][:15]],
                                   metrics=m, answer={"text": ans["answer"], "abstained": ans["abstained"],
                                                      "claims": [{"text": c["text"], "verdict": c["verdict"], "evidence_ids": c["evidence_ids"]}
                                                                 for c in ans["claims"]]},
                                   latency_ms=round(ms, 2)))
            # commit per question: a run takes minutes, and one long write transaction would lock SQLite for every
            # other writer (API requests, audit log) for that whole time
            db.commit()
        run.metrics = aggregate([m for _, m in per_q])
        cats: dict[str, list[dict]] = defaultdict(list)
        for q, m in per_q:
            cats[q.category].append(m)
        run.per_category = {c: aggregate(v) for c, v in sorted(cats.items())}
        run.latency = {"p50_ms": round(percentile(lat, 0.5), 1), "p95_ms": round(percentile(lat, 0.95), 1),
                       "mean_ms": round(statistics.fmean(lat), 1) if lat else 0.0}
        run.n_questions = len(qs)
        run.status = "succeeded"
        run.finished_at = utcnow()
        run.mlflow_run_id = _log_mlflow(run)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        log.exception("benchmark failed")
        db.rollback()
        run = db.get(BenchmarkRun, run.run_id)
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        run.finished_at = utcnow()
        db.commit()
    return run


def aggregate(rows: list[dict]) -> dict:
    out: dict[str, float] = {}
    if not rows:
        return out
    keys = [k for k in rows[0] if k not in ("abstained", "n_claims")]
    for k in keys:
        vals = [float(r[k]) for r in rows if r.get(k) is not None]
        out[k] = round(statistics.fmean(vals), 4) if vals else None
    out["abstention_rate"] = round(sum(1 for r in rows if r["abstained"]) / len(rows), 4)
    out["n"] = len(rows)
    return out


def _log_mlflow(run: BenchmarkRun) -> str | None:
    try:
        import os

        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        import mlflow

        mlflow.set_tracking_uri(get_settings().mlflow_uri)
        mlflow.set_experiment("failureintel-retrieval-benchmark")
        with mlflow.start_run(run_name=f"{run.config_name}-{run.split}") as mr:
            mlflow.log_params({"config": run.config_name, "split": run.split, "embedder": run.params.get("embedder"),
                               "reranker": run.params.get("reranker"),
                               "weights_version": run.params["config"].get("weights_version")})
            mlflow.log_metrics({k: v for k, v in run.metrics.items() if isinstance(v, (int, float))})
            return mr.info.run_id
    except Exception as exc:  # noqa: BLE001
        log.warning("MLflow logging skipped: %s", exc)
        return None
