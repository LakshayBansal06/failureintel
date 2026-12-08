"""Embedding and reranking models with deterministic offline fallbacks.

Primary: fastembed ONNX models (BAAI/bge-small-en-v1.5, 384-d; Xenova/ms-marco-MiniLM-L-6-v2 cross-encoder).
Fallback: feature-hashed sparse-to-dense embeddings and a lexical-overlap reranker. The backend actually
used is reported by `describe()` and stored with every benchmark run so results are never mislabelled.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from functools import lru_cache

import numpy as np

from services.core.config import get_settings

log = logging.getLogger(__name__)
TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
STOP = set("the a an of on in to for and or with is was were be by at as from this that it its are has had have "
           "which what did does do any can not no into after before over under".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


class HashEmbedder:
    name = "hash-ngram-768 (deterministic fallback)"
    dim = 768

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = tokenize(text)
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        for t in toks:
            p = f"#{t}#"
            feats += [p[i:i + 4] for i in range(max(1, len(p) - 3))]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


class FastEmbedder:
    def __init__(self, model: str):
        from fastembed import TextEmbedding

        s = get_settings()
        self._m = TextEmbedding(model, cache_dir=str(s.model_cache_dir), threads=2)
        self.name = model
        self.dim = len(next(iter(self._m.embed(["probe"]))))
        self._lock = threading.Lock()

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), np.float32)
        with self._lock:
            arr = np.vstack(list(self._m.passage_embed(texts, batch_size=32))).astype(np.float32)
        return arr / np.linalg.norm(arr, axis=1, keepdims=True)

    def embed_query(self, text: str) -> np.ndarray:
        with self._lock:
            v = np.asarray(next(iter(self._m.query_embed(text))), dtype=np.float32)
        return v / np.linalg.norm(v)


class LexicalReranker:
    name = "lexical-overlap (deterministic fallback)"

    def score(self, query: str, passages: list[str]) -> list[float]:
        q = set(tokenize(query))
        out = []
        for p in passages:
            pt = tokenize(p)
            if not pt or not q:
                out.append(0.0)
                continue
            overlap = sum(1 for t in pt if t in q)
            out.append(overlap / math.sqrt(len(pt)) + len(q & set(pt)) / len(q))
        return out


class CrossEncoderReranker:
    def __init__(self, model: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._m = TextCrossEncoder(model, cache_dir=str(get_settings().model_cache_dir), threads=2)
        self.name = model
        self._lock = threading.Lock()

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        with self._lock:
            return [float(x) for x in self._m.rerank(query, passages, batch_size=32)]


@lru_cache
def get_embedder():
    s = get_settings()
    if s.embedding_backend == "fastembed":
        try:
            return FastEmbedder(s.embedding_model)
        except Exception as exc:  # noqa: BLE001
            log.warning("fastembed unavailable (%s); using hash embedder", exc)
    return HashEmbedder()


@lru_cache
def get_reranker():
    s = get_settings()
    if s.reranker_backend == "fastembed":
        try:
            return CrossEncoderReranker(s.reranker_model)
        except Exception as exc:  # noqa: BLE001
            log.warning("cross-encoder unavailable (%s); using lexical reranker", exc)
    return LexicalReranker()


def describe() -> dict:
    return {"embedder": get_embedder().name, "embedding_dim": get_embedder().dim, "reranker": get_reranker().name}
