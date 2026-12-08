"""Semantic intent fallback for query understanding.

The phrase rules in `query.py` are precise but brittle to wording ("Can the cause of INC-0039 be confirmed?" is
recognised; "Do we know for sure what caused INC-0039?" is not). When the rules only produce a weak guess, the
question is compared (embedding cosine, k nearest neighbours) with example questions from the DEV benchmark split.
Each example's intent is the rule parse of its template wording (config/retrieval/intent_prototypes.json, built by
`scripts/build_intent_prototypes.py`). K, the similarity floor and the vote share were chosen on DEV only
(leave-one-out); the test and reworded splits were not used to choose them.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

import numpy as np

from services.core.config import REPO_ROOT

SEM_K = 5
SEM_MIN_SIM = 0.80
SEM_MIN_VOTE = 0.6
PROTOTYPES = REPO_ROOT / "config" / "retrieval" / "intent_prototypes.json"
_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
_MASKS = (
    (re.compile(r"(?<!\d)INC-\d{4}(?!\d)", re.I), "the incident"),
    (re.compile(r"\b(?:MTR|PMP|GBX|FAN)-\d{3}\b", re.I), "the machine"),
    (re.compile(r"\bWO-\d{4,6}\b", re.I), "the work order"),
    (re.compile(rf"\b\d{{1,2}}\s+(?:{_MONTHS})\s+20\d\d\b", re.I), "a date"),
)


def mask_ids(text: str) -> str:
    """IDs and dates carry no intent; masking them stops the nearest neighbour being 'the question about INC-0039'."""
    for rx, rep in _MASKS:
        text = rx.sub(rep, text)
    return text


@lru_cache(maxsize=1)
def _prototype_matrix():
    if not PROTOTYPES.exists():
        return None
    from services.retrieval.models import FastEmbedder, get_embedder

    emb = get_embedder()
    if not isinstance(emb, FastEmbedder):  # hash embeddings carry no meaning; keep rule-only behaviour
        return None
    rows = json.loads(PROTOTYPES.read_text(encoding="utf-8"))["prototypes"]
    M = np.vstack([emb.embed_query(r["text"]) for r in rows])
    return emb, M, [(r["intent"], r["outcome_intent"]) for r in rows]


def semantic_intent(text: str, exclude: int | None = None, k: int = SEM_K, min_sim: float = SEM_MIN_SIM,
                    min_vote: float = SEM_MIN_VOTE) -> tuple[str, str] | None:
    """(intent, outcome_intent) by similarity-weighted kNN vote, or None when not confident."""
    pm = _prototype_matrix()
    if pm is None:
        return None
    emb, M, labels = pm
    sims = M @ emb.embed_query(mask_ids(text))
    if exclude is not None:
        sims[exclude] = -1.0
    top = np.argsort(-sims)[:k]
    if sims[top[0]] < min_sim:
        return None
    votes: dict[tuple[str, str], float] = {}
    for i in top:
        votes[labels[i]] = votes.get(labels[i], 0.0) + float(sims[i])
    best, w = max(votes.items(), key=lambda kv: kv[1])
    return best if w / sum(votes.values()) >= min_vote else None
