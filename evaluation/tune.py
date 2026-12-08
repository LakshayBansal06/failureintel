"""Tune B5 ranking weights on the DEV split only (random search, fixed seed).

Objective: mean of nDCG@10 and MRR over dev questions. The best weights are written to
config/retrieval/weights.yaml as a new version and activated. The held-out test split is never read.
"""

from __future__ import annotations

import logging
import random
import statistics
import sys
from datetime import datetime

import yaml
from sqlalchemy import select

from evaluation.retrieval.metrics import mrr, ndcg_at_k
from services.core.config import get_settings
from services.core.db import SessionLocal
from services.core.models import BenchmarkQuestion
from services.core.security import clearance_for
from services.retrieval.engine import load_config, search, weights

KEYS = ("sem", "lex", "rerank", "asset", "comp", "time", "context", "graph", "outcome", "evidence")


def evaluate(db, qs, w: dict) -> float:
    cfg = load_config("B5", overrides=w)
    scores = []
    for q in qs:
        res = search(db, q.question, as_of=q.as_of, clearance=clearance_for("admin"), k=40, config=cfg)
        rel = {e for e in q.expected_evidence if e.startswith("INC-")}
        graded = {k: float(v) for k, v in (q.graded_relevance or {}).items()} or {e: 1.0 for e in rel}
        scores.append((ndcg_at_k(res["incident_ranking"], graded, 10) + mrr(res["incident_ranking"], rel)) / 2)
    return statistics.fmean(scores)


def main(trials: int = 14, seed: int = 7) -> dict:
    logging.disable(logging.WARNING)
    rng = random.Random(seed)
    db = SessionLocal()
    qs = list(db.scalars(select(BenchmarkQuestion).where(BenchmarkQuestion.split == "dev").order_by(BenchmarkQuestion.question_id)))
    base_v, base = weights("v1")
    best_w, best = dict(base), evaluate(db, qs, base)
    history = [{"trial": 0, "score": round(best, 4), "weights": base}]
    print(f"baseline v1 dev objective {best:.4f}", flush=True)
    for t in range(1, trials + 1):
        cand = {k: max(0.0, round(best_w[k] * rng.uniform(0.5, 1.6) + rng.uniform(-0.03, 0.03), 3)) for k in KEYS}
        s = evaluate(db, qs, cand)
        history.append({"trial": t, "score": round(s, 4), "weights": cand})
        print(f"trial {t:02d} objective {s:.4f}{'  *' if s > best else ''}", flush=True)
        if s > best:
            best, best_w = s, cand
    path = get_settings().retrieval_weights
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    wf["versions"]["v2-tuned"] = {
        "description": f"random search ({trials} trials, seed {seed}) on DEV split; objective mean(nDCG@10, MRR)",
        "tuned_on": "dev", "tuned_at": datetime.utcnow().isoformat(timespec="seconds"),
        "dev_objective": round(best, 4), "baseline_dev_objective": history[0]["score"], "weights": best_w,
    }
    wf["active"] = "v2-tuned"
    path.write_text(yaml.safe_dump(wf, sort_keys=False), encoding="utf-8")
    db.close()
    return {"best": best, "weights": best_w, "history": history}


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 14)
