"""Re-run B5 on the internal splits and compare with the previous stored run (regression check after scope.py)."""

import json

from sqlalchemy import select

from evaluation.runner import run_benchmark
from services.core.db import session_scope
from services.core.models import BenchmarkRun

KEYS = ["recall@10", "answer_correctness", "abstention_correct", "citation_precision_gt", "claim_support_rate"]

if __name__ == "__main__":
    with session_scope() as db:
        for split in ["test", "reworded", "dev"]:
            prev = db.scalars(select(BenchmarkRun).where(BenchmarkRun.config_name == "B5", BenchmarkRun.split == split,
                                                         BenchmarkRun.status == "succeeded")
                              .order_by(BenchmarkRun.finished_at.desc())).first()
            prev_m = dict(prev.metrics) if prev else {}
            prev_c = dict(prev.per_category or {}) if prev else {}
            r = run_benchmark(db, "B5", split, created_by="regression-check")
            print(split, r.status, r.error, json.dumps({k: (prev_m.get(k), r.metrics.get(k)) for k in KEYS}), flush=True)
            print("  per-cat", json.dumps({c: (prev_c.get(c, {}).get("answer_correctness"), v.get("answer_correctness"))
                                           for c, v in r.per_category.items()}), flush=True)
