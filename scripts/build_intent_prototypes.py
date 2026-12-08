"""Build config/retrieval/intent_prototypes.json from the DEV benchmark split only, and report leave-one-out accuracy.

Each prototype is a dev question (IDs and dates masked) labelled with the rule parse of its template wording.
Run: python scripts/build_intent_prototypes.py   (add --grid to print the dev leave-one-out grid used to pick k/thresholds)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from services.core.db import SessionLocal  # noqa: E402
from services.core.models import BenchmarkQuestion  # noqa: E402
from services.retrieval import intent  # noqa: E402
from services.retrieval.query import parse_query  # noqa: E402


def main() -> None:
    db = SessionLocal()
    dev = list(db.scalars(select(BenchmarkQuestion).where(BenchmarkQuestion.split == "dev")
                         .order_by(BenchmarkQuestion.question_id)).all())
    rows = []
    for q in dev:
        pq = parse_query(q.question, semantic=False)
        rows.append({"question_id": q.question_id, "category": q.category, "text": intent.mask_ids(q.question),
                     "intent": pq.intent, "outcome_intent": pq.outcome_intent})
    intent.PROTOTYPES.write_text(json.dumps({"source": "DEV benchmark split only (masked IDs and dates)",
                                             "prototypes": rows}, indent=1), encoding="utf-8")
    intent._prototype_matrix.cache_clear()
    labels = [(r["intent"], r["outcome_intent"]) for r in rows]
    grid = [(k, s, v) for k in (3, 5, 7) for s in (0.7, 0.75, 0.8, 0.85) for v in (0.5, 0.6, 0.7)] if "--grid" in sys.argv \
        else [(intent.SEM_K, intent.SEM_MIN_SIM, intent.SEM_MIN_VOTE)]
    for k, s, v in grid:
        correct = abstain = 0
        for i, q in enumerate(dev):
            pred = intent.semantic_intent(q.question, exclude=i, k=k, min_sim=s, min_vote=v)
            if pred is None:
                abstain += 1
            elif pred == labels[i]:
                correct += 1
        answered = len(dev) - abstain
        print(f"k={k} min_sim={s} min_vote={v}: dev leave-one-out accuracy {correct}/{answered} answered "
              f"({correct / max(answered, 1):.3f}), abstained {abstain}/{len(dev)}")
    db.close()


if __name__ == "__main__":
    main()
