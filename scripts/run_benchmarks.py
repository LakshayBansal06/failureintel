"""Run every baseline and ablation on dev and held-out test, then write the report."""
import logging
import sys

from evaluation.report import main as report
from evaluation.runner import run_benchmark
from services.core.db import SessionLocal
from services.core.ids import short_uid

CONFIGS = ["B0", "B1", "B2", "B3", "B4", "B5", "B5-no-graph", "B5-no-temporal", "B5-no-outcome", "B5-no-rerank", "B5-no-verifier"]

if __name__ == "__main__":
    logging.disable(logging.WARNING)
    splits = sys.argv[1:] or ["dev", "test"]
    db = SessionLocal()
    for split in splits:
        group = short_uid("GRP")
        for c in CONFIGS:
            r = run_benchmark(db, c, split, created_by="cli", group_id=group)
            print(split, c, r.status, {k: r.metrics.get(k) for k in ("recall@10", "mrr", "ndcg@10", "answer_correctness", "abstention_correct")}, flush=True)
    db.close()
    report()
