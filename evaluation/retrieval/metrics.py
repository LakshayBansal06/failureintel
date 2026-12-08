"""Ranking metrics (blueprint Section 12)."""

from __future__ import annotations

import math


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return len(set(ranked[:k]) & relevant) / len(relevant) if relevant else 0.0


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    top = ranked[:k]
    return len(set(top) & relevant) / k if top else 0.0


def mrr(ranked: list[str], relevant: set[str]) -> float:
    for i, r in enumerate(ranked, 1):
        if r in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: list[str], graded: dict[str, float], k: int) -> float:
    dcg = sum((2 ** graded.get(r, 0) - 1) / math.log2(i + 1) for i, r in enumerate(ranked[:k], 1))
    ideal = sorted(graded.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(ideal, 1))
    return dcg / idcg if idcg else 0.0


def evidence_coverage(items: list[dict], expected: list[str], k: int) -> float:
    """Fraction of expected evidence IDs (incidents and documents) present in the top-k evidence items."""
    if not expected:
        return 0.0
    top = items[:k]
    incs = {i for r in top for i in r["incident_refs"]}
    docs = {r["document_id"] for r in top if r.get("document_id")}
    found = sum(1 for e in expected if (e in incs if e.startswith("INC-") else e in docs))
    return found / len(expected)


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    idx = min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))
    return v[idx]
