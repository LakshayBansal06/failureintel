"""Run the externally written question set through the full pipeline (B5) and save every answer for grading.

The 50 questions in questions.txt were written outside this codebase, by someone who saw only a short brief
(docs/independent_question_kit.md, part 1) and never the documents, code or benchmark. They have no gold answers:
grading is manual, against the cited records. The system is NOT tuned on them.

    python -m evaluation.independent.run        # writes evaluation/independent/answers.json
"""

from __future__ import annotations

import json
from pathlib import Path

from services.core.db import session_scope
from services.core.models import utcnow
from services.core.security import clearance_for
from services.investigation.answer import answer_question
from services.retrieval.engine import load_config
from services.retrieval.index import get_indexes

HERE = Path(__file__).parent


def main() -> None:
    qs = [q.strip() for q in (HERE / "questions.txt").read_text(encoding="utf-8").splitlines() if q.strip()]
    cfg = load_config("B5")
    cat = get_indexes().catalog
    now = utcnow()
    out = []
    with session_scope() as db:
        for i, q in enumerate(qs, 1):
            a = answer_question(db, q, as_of=now, clearance=clearance_for("admin"), config=cfg)
            pq = a["search"]["parsed"]
            out.append({
                "n": i, "question": q, "intent": a["intent"], "intent_source": pq.get("intent_source"),
                "asset_ids": pq.get("asset_ids"), "abstained": a["abstained"], "answer": a["answer"],
                "claims": [{"text": c["text"], "verdict": c["verdict"],
                            "evidence": [{"id": e, "text": (cat.get(e).text[:300] if cat.get(e) else None)}
                                         for e in c["evidence_ids"]]} for c in a["claims"]],
                "top_results": [{"id": r["item_id"], "assets": r.get("asset_ids"), "text": r.get("text", "")[:160]}
                                for r in a["search"]["results"][:5]],
            })
            print(f"{i:2d} [{'ABSTAIN' if a['abstained'] else a['intent']}] {q[:70]}")
    (HERE / "answers.json").write_text(json.dumps({"run_at": now.isoformat(), "config": "B5", "answers": out},
                                                  indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
