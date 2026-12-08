"""Derived retrieval indexes.

Each index holds `IndexItem`s keyed by the canonical IDs (chunk_id, incident_id, intervention_id, outcome_id).
Access-control and time-visibility filters are evaluated *inside* the index before scoring/top-k
(pre-filtering), never on the returned list.

Lite profile: NumPy dense index + in-process BM25, persisted under data/runtime/indexes.
Full profile: Qdrant + OpenSearch adapters with the same interface.
"""

from __future__ import annotations

import gzip
import json
import math
import threading
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from services.retrieval.models import tokenize


@dataclass
class IndexItem:
    item_id: str
    kind: str  # chunk | case | intervention | outcome
    text: str
    access_level: str = "internal"
    provenance: str = "synthetic"
    available_at: str = "1970-01-01T00:00:00"  # ISO, naive UTC — leakage control
    retrievable: bool = True
    asset_ids: list[str] = field(default_factory=list)
    incident_refs: list[str] = field(default_factory=list)
    document_id: str | None = None
    doc_type: str | None = None
    meta: dict = field(default_factory=dict)


@dataclass
class Filter:
    clearance: tuple[str, ...] = ("internal",)
    as_of: datetime | None = None
    kinds: tuple[str, ...] | None = None
    asset_ids: tuple[str, ...] | None = None

    def match(self, it: IndexItem) -> bool:
        if it.access_level not in self.clearance or not it.retrievable:
            return False
        if self.as_of is not None and it.available_at > self.as_of.isoformat():
            return False
        if self.kinds and it.kind not in self.kinds:
            return False
        if self.asset_ids and not (set(it.asset_ids) & set(self.asset_ids)):
            return False
        return True


class ItemCatalog:
    """In-memory registry of index items (payloads), shared by lite indexes."""

    def __init__(self, path: Path):
        self.path = path
        self.items: dict[str, IndexItem] = {}
        self.order: list[str] = []
        self._lock = threading.RLock()
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for row in json.load(f):
                    it = IndexItem(**row)
                    self.items[it.item_id] = it
                    self.order.append(it.item_id)

    def upsert(self, items: list[IndexItem]) -> None:
        with self._lock:
            for it in items:
                if it.item_id not in self.items:
                    self.order.append(it.item_id)
                self.items[it.item_id] = it

    def get(self, item_id: str) -> IndexItem | None:
        return self.items.get(item_id)

    def save(self) -> None:
        with self._lock, gzip.open(self.path, "wt", encoding="utf-8") as f:
            json.dump([asdict(self.items[i]) for i in self.order], f)

    def mask(self, flt: Filter, ids: list[str]) -> np.ndarray:
        return np.array([flt.match(self.items[i]) for i in ids], dtype=bool)


class LiteVectorIndex:
    def __init__(self, path: Path, catalog: ItemCatalog):
        self.path = path
        self.catalog = catalog
        self.ids: list[str] = []
        self.vecs = np.zeros((0, 1), dtype=np.float32)
        self._lock = threading.RLock()
        if path.exists():
            z = np.load(path, allow_pickle=False)
            self.vecs = z["vecs"]
            self.ids = [str(x) for x in z["ids"]]
        self._pos = {i: n for n, i in enumerate(self.ids)}

    @property
    def dim(self) -> int:
        return self.vecs.shape[1] if len(self.ids) else 0

    def upsert(self, ids: list[str], vectors: np.ndarray) -> None:
        with self._lock:
            if len(self.ids) and vectors.shape[1] != self.vecs.shape[1]:
                raise ValueError("embedding dimension changed; run `tasks.py reindex`")
            new_rows = []
            new_ids = []
            for i, v in zip(ids, vectors, strict=True):
                if i in self._pos:
                    self.vecs[self._pos[i]] = v
                else:
                    new_ids.append(i)
                    new_rows.append(v)
            if new_rows:
                base = self.vecs if len(self.ids) else np.zeros((0, vectors.shape[1]), np.float32)
                self.vecs = np.vstack([base, np.asarray(new_rows, np.float32)])
                for i in new_ids:
                    self._pos[i] = len(self.ids)
                    self.ids.append(i)

    def save(self) -> None:
        with self._lock:
            np.savez(self.path, vecs=self.vecs, ids=np.array(self.ids))

    def search(self, qvec: np.ndarray, k: int, flt: Filter) -> list[tuple[str, float]]:
        with self._lock:
            if not self.ids:
                return []
            mask = self.catalog.mask(flt, self.ids)
            if not mask.any():
                return []
            scores = self.vecs @ qvec.astype(np.float32)
            scores = np.where(mask, scores, -np.inf)
            k = min(k, int(mask.sum()))
            top = np.argpartition(-scores, k - 1)[:k]
            top = top[np.argsort(-scores[top])]
            return [(self.ids[i], float(scores[i])) for i in top]


class LiteBM25Index:
    """Okapi BM25 (k1=1.2, b=0.75) with an inverted index."""

    def __init__(self, path: Path, catalog: ItemCatalog, k1: float = 1.2, b: float = 0.75):
        self.path = path
        self.catalog = catalog
        self.k1, self.b = k1, b
        self.doc_len: dict[str, int] = {}
        self.postings: dict[str, dict[str, int]] = defaultdict(dict)
        self._lock = threading.RLock()
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                raw = json.load(f)
            self.doc_len = raw["doc_len"]
            self.postings = defaultdict(dict, raw["postings"])

    def upsert(self, items: list[IndexItem]) -> None:
        with self._lock:
            for it in items:
                if it.item_id in self.doc_len:
                    for term in list(self.postings):
                        self.postings[term].pop(it.item_id, None)
                toks = tokenize(it.text)
                self.doc_len[it.item_id] = len(toks)
                for term, tf in Counter(toks).items():
                    self.postings[term][it.item_id] = tf

    def save(self) -> None:
        with self._lock, gzip.open(self.path, "wt", encoding="utf-8") as f:
            json.dump({"doc_len": self.doc_len, "postings": self.postings}, f)

    def search(self, query: str, k: int, flt: Filter) -> list[tuple[str, float]]:
        with self._lock:
            n = len(self.doc_len)
            if not n:
                return []
            avgdl = sum(self.doc_len.values()) / n
            scores: dict[str, float] = defaultdict(float)
            allowed_cache: dict[str, bool] = {}
            for term in set(tokenize(query)):
                post = self.postings.get(term)
                if not post:
                    continue
                idf = math.log(1 + (n - len(post) + 0.5) / (len(post) + 0.5))
                for doc, tf in post.items():
                    ok = allowed_cache.get(doc)
                    if ok is None:
                        it = self.catalog.get(doc)
                        ok = allowed_cache[doc] = bool(it and flt.match(it))
                    if not ok:
                        continue
                    dl = self.doc_len[doc]
                    scores[doc] += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * dl / avgdl))
            return sorted(scores.items(), key=lambda kv: -kv[1])[:k]


# --------------------------------------------------------------------------- full-profile adapters
class QdrantVectorIndex:  # pragma: no cover - requires docker-compose full profile
    def __init__(self, url: str, collection: str, dim: int):
        from qdrant_client import QdrantClient
        from qdrant_client.http import models as qm

        self.qm = qm
        self.client = QdrantClient(url=url)
        self.collection = collection
        if not self.client.collection_exists(collection):
            self.client.create_collection(collection, vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE))
            for fld, schema in (("access_level", "keyword"), ("available_ts", "float"), ("kind", "keyword"),
                                ("retrievable", "bool"), ("asset_ids", "keyword")):
                self.client.create_payload_index(collection, fld, field_schema=schema)

    def upsert_items(self, items: list[IndexItem], vectors: np.ndarray) -> None:
        import uuid

        pts = [self.qm.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, it.item_id)), vector=v.tolist(),
                                   payload={**asdict(it), "available_ts": datetime.fromisoformat(it.available_at).timestamp()})
               for it, v in zip(items, vectors, strict=True)]
        self.client.upsert(self.collection, pts)

    def _filter(self, flt: Filter):
        qm = self.qm
        must = [qm.FieldCondition(key="access_level", match=qm.MatchAny(any=list(flt.clearance))),
                qm.FieldCondition(key="retrievable", match=qm.MatchValue(value=True))]
        if flt.as_of:
            must.append(qm.FieldCondition(key="available_ts", range=qm.Range(lte=flt.as_of.timestamp())))
        if flt.kinds:
            must.append(qm.FieldCondition(key="kind", match=qm.MatchAny(any=list(flt.kinds))))
        if flt.asset_ids:
            must.append(qm.FieldCondition(key="asset_ids", match=qm.MatchAny(any=list(flt.asset_ids))))
        return qm.Filter(must=must)

    def search(self, qvec: np.ndarray, k: int, flt: Filter) -> list[tuple[str, float]]:
        res = self.client.query_points(self.collection, query=qvec.tolist(), limit=k, query_filter=self._filter(flt))
        return [(p.payload["item_id"], float(p.score)) for p in res.points]


class OpenSearchBM25Index:  # pragma: no cover - requires docker-compose full profile
    def __init__(self, url: str, index: str):
        from opensearchpy import OpenSearch, helpers

        self.client = OpenSearch(url)
        self.helpers = helpers
        self.index = index
        if not self.client.indices.exists(index=index):
            self.client.indices.create(index=index, body={"mappings": {"properties": {
                "text": {"type": "text"}, "access_level": {"type": "keyword"}, "available_at": {"type": "date"},
                "kind": {"type": "keyword"}, "retrievable": {"type": "boolean"}, "asset_ids": {"type": "keyword"},
                "item_id": {"type": "keyword"}}}})

    def upsert(self, items: list[IndexItem]) -> None:
        self.helpers.bulk(self.client, ({"_index": self.index, "_id": it.item_id, "_source": asdict(it)} for it in items))

    def search(self, query: str, k: int, flt: Filter) -> list[tuple[str, float]]:
        filters = [{"terms": {"access_level": list(flt.clearance)}}, {"term": {"retrievable": True}}]
        if flt.as_of:
            filters.append({"range": {"available_at": {"lte": flt.as_of.isoformat()}}})
        if flt.kinds:
            filters.append({"terms": {"kind": list(flt.kinds)}})
        if flt.asset_ids:
            filters.append({"terms": {"asset_ids": list(flt.asset_ids)}})
        body = {"size": k, "query": {"bool": {"must": {"match": {"text": query}}, "filter": filters}}}
        hits = self.client.search(index=self.index, body=body)["hits"]["hits"]
        return [(h["_id"], float(h["_score"])) for h in hits]
