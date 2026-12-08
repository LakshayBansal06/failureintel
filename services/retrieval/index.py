"""Builds derived index items from the canonical store and keeps all indexes in sync.

Item kinds and their visibility time (`available_at`, used for leakage control):
  chunk         document passage          → document authored_at (fallback: ingestion time)
  case          incident report           → incident reported_at
  intervention  action + cause assessment → intervention performed_at
  outcome       verified outcome record   → end of the observation window
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core.config import get_settings
from services.core.domain import FM_BY_ID, OUTCOME_DISPLAY, symptom_label
from services.core.models import (
    Asset,
    CauseHypothesis,
    Component,
    Document,
    DocumentChunk,
    Incident,
    Intervention,
    InterventionOutcome,
)
from services.retrieval.models import get_embedder
from services.retrieval.stores import IndexItem, ItemCatalog, LiteBM25Index, LiteVectorIndex

log = logging.getLogger(__name__)
_lock = threading.RLock()
_bundle = None


class IndexBundle:
    def __init__(self):
        s = get_settings()
        d = s.index_dir
        d.mkdir(parents=True, exist_ok=True)
        self.catalog = ItemCatalog(d / "catalog.json.gz")
        self.vector = LiteVectorIndex(d / "vectors.npz", self.catalog)
        self.bm25 = LiteBM25Index(d / "bm25.json.gz", self.catalog)
        self.profile = s.profile
        if s.profile == "full":  # pragma: no cover - requires docker services
            from services.retrieval.stores import OpenSearchBM25Index, QdrantVectorIndex

            self.vector_full = QdrantVectorIndex(s.qdrant_url, "failureintel_items", get_embedder().dim)
            self.bm25_full = OpenSearchBM25Index(s.opensearch_url, "failureintel_items")

    def vector_search(self, qvec, k, flt):
        if self.profile == "full":  # pragma: no cover
            return self.vector_full.search(qvec, k, flt)
        return self.vector.search(qvec, k, flt)

    def bm25_search(self, query, k, flt):
        if self.profile == "full":  # pragma: no cover
            return self.bm25_full.search(query, k, flt)
        return self.bm25.search(query, k, flt)

    def upsert(self, items: list[IndexItem]) -> None:
        if not items:
            return
        vecs = get_embedder().embed_documents([it.text for it in items])
        with _lock:
            self.catalog.upsert(items)
            self.vector.upsert([it.item_id for it in items], vecs)
            self.bm25.upsert(items)
            if self.profile == "full":  # pragma: no cover
                self.vector_full.upsert_items(items, vecs)
                self.bm25_full.upsert(items)

    def save(self) -> None:
        with _lock:
            self.catalog.save()
            self.vector.save()
            self.bm25.save()

    def stats(self) -> dict:
        kinds: dict[str, int] = {}
        for it in self.catalog.items.values():
            kinds[it.kind] = kinds.get(it.kind, 0) + 1
        return {"items": len(self.catalog.items), "by_kind": kinds, "vector_dim": self.vector.dim, "profile": self.profile}


def get_indexes() -> IndexBundle:
    global _bundle
    with _lock:
        if _bundle is None:
            _bundle = IndexBundle()
        return _bundle


def reset_indexes(delete_files: bool = False) -> None:
    global _bundle
    with _lock:
        _bundle = None
        if delete_files:
            for p in get_settings().index_dir.glob("*"):
                p.unlink()


def _iso(d: datetime | None) -> str:
    return (d or datetime(1970, 1, 1)).isoformat()


def chunk_items(db: Session, document_id: str) -> list[IndexItem]:
    doc = db.get(Document, document_id)
    if doc is None:
        return []
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id)).all()
    out = []
    for c in chunks:
        refs = sorted(set(c.meta.get("incident_refs", [])) | set(doc.incident_refs or []))
        assets = sorted(set(c.meta.get("asset_ids", [])) | set(doc.asset_ids or []))
        out.append(IndexItem(
            item_id=c.chunk_id, kind="chunk", text=f"{doc.title}\n{c.text}", access_level=doc.access_level,
            provenance=doc.provenance, available_at=_iso(doc.authored_at or doc.ingested_at),
            retrievable=doc.status == "parsed", asset_ids=assets, incident_refs=refs, document_id=doc.document_id,
            doc_type=doc.doc_type,
            meta={"page_no": c.page_no, "span": [c.span_start, c.span_end], "title": doc.title,
                  "applicability": doc.applicability or {}, "injection_suspect": bool(c.meta.get("injection_suspect")),
                  "method": c.meta.get("method", "text")}))
    return out


def incident_items(db: Session, incident_id: str) -> list[IndexItem]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        return []
    a = db.get(Asset, inc.asset_id)
    comp = db.get(Component, inc.component_id) if inc.component_id else None
    pos = comp.position if comp else ""
    comp_txt = f"{inc.component_type or ''}".replace("_", " ")
    base_meta = {"position": pos, "asset_type": a.asset_type, "asset_model": a.model, "component_type": inc.component_type,
                 "component_id": inc.component_id, "severity": inc.severity, "symptoms": inc.symptoms,
                 "operating_context": inc.operating_context, "observed_at": _iso(inc.observed_at)}
    items = [IndexItem(
        item_id=inc.incident_id, kind="case",
        text=(f"Incident {inc.incident_id} on {a.asset_id} {a.name} ({a.asset_type}, {a.model}). {inc.title}. "
              f"{inc.description} Symptoms: {', '.join(symptom_label(s) for s in inc.symptoms)}. "
              f"Severity {inc.severity}. Component: {comp_txt} {pos}".strip()),
        access_level=inc.access_level, provenance=inc.provenance, available_at=_iso(inc.reported_at),
        retrievable=inc.retrievable, asset_ids=[a.asset_id], incident_refs=[inc.incident_id], meta=dict(base_meta))]
    hyps = db.scalars(select(CauseHypothesis).where(CauseHypothesis.incident_id == incident_id)).all()
    cause_txt = "; ".join(f"{h.status} {FM_BY_ID[h.failure_mode_id].name if h.failure_mode_id in FM_BY_ID else h.cause_text}"
                          for h in hyps)
    for iv in db.scalars(select(Intervention).where(Intervention.incident_id == incident_id)).all():
        confirmed = next((h.failure_mode_id for h in hyps if h.status == "confirmed"), None)
        items.append(IndexItem(
            item_id=iv.intervention_id, kind="intervention",
            text=(f"Intervention {iv.intervention_id} ({iv.work_order_ref}) on {a.asset_id} {a.name} for incident "
                  f"{inc.incident_id}: {iv.action}. Performed by {iv.performed_by}. "
                  f"Parts used: {', '.join(iv.parts_used) or 'none'}. Cause assessment: {cause_txt or 'not recorded'}."),
            access_level=inc.access_level, provenance=iv.provenance, available_at=_iso(iv.performed_at),
            retrievable=inc.retrievable, asset_ids=[a.asset_id], incident_refs=[inc.incident_id],
            meta={**base_meta, "action_type": iv.action_type, "confirmed_failure_mode": confirmed}))
        for o in db.scalars(select(InterventionOutcome).where(InterventionOutcome.intervention_id == iv.intervention_id)).all():
            items.append(IndexItem(
                item_id=o.outcome_id, kind="outcome",
                text=(f"Outcome of intervention {iv.intervention_id} ({iv.action}) on {a.asset_id} {a.name}, incident "
                      f"{inc.incident_id}: {OUTCOME_DISPLAY.get(o.outcome_label, o.outcome_label)}. Observation window "
                      f"{o.recurrence_window_days or 'n/a'} days, verification source: {o.verification_source}. {o.notes}"),
                access_level=inc.access_level, provenance=iv.provenance,
                available_at=_iso(o.observation_end or o.observed_at or iv.performed_at),
                retrievable=inc.retrievable and o.review_status == "reviewed", asset_ids=[a.asset_id],
                incident_refs=[inc.incident_id],
                meta={**base_meta, "action_type": iv.action_type, "outcome_label": o.outcome_label,
                      "verification_source": o.verification_source, "window_days": o.recurrence_window_days}))
    return items


def index_document(db: Session, document_id: str, save: bool = True) -> int:
    items = chunk_items(db, document_id)
    b = get_indexes()
    b.upsert(items)
    if save:
        b.save()
    return len(items)


def index_incident(db: Session, incident_id: str, save: bool = True) -> int:
    items = incident_items(db, incident_id)
    b = get_indexes()
    b.upsert(items)
    if save:
        b.save()
    return len(items)


def rebuild_all(db: Session) -> dict:
    reset_indexes(delete_files=True)
    b = get_indexes()
    items: list[IndexItem] = []
    for (iid,) in db.execute(select(Incident.incident_id)).all():
        items += incident_items(db, iid)
    for (did,) in db.execute(select(Document.document_id)).all():
        items += chunk_items(db, did)
    for i in range(0, len(items), 256):
        b.upsert(items[i:i + 256])
    b.save()
    from services.graph.store import get_graph

    get_graph(rebuild=True)
    return b.stats()
