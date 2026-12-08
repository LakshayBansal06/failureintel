from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.deps import Principal, current_user, require
from apps.api.out import (
    AskOut,
    AuditOut,
    AuditPage,
    DocumentDetail,
    DocumentOut,
    DocumentSpans,
    EntityOut,
    GraphOut,
    JobOut,
    SearchOut,
    SpanOut,
)
from apps.api.schemas import AskIn, EntityReviewIn, SearchIn
from services.core import audit
from services.core.config import get_settings
from services.core.db import get_db
from services.core.models import (
    AuditEvent,
    Claim,
    Contradiction,
    Document,
    DocumentChunk,
    DocumentPage,
    ExtractedEntity,
    IngestionJob,
    Investigation,
    utcnow,
)
from services.graph.store import get_graph
from services.ingestion.pipeline import create_job, submit
from services.ingestion.validation import UploadRejected
from services.investigation.answer import answer_question
from services.llm.provider import mode as llm_mode
from services.llm.provider import summarize
from services.retrieval.engine import experiments, load_config, search

router = APIRouter()


# ------------------------------------------------------------------------------------ retrieval
@router.post("/api/v1/search", response_model=SearchOut, tags=["retrieval"])
def do_search(body: SearchIn, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        cfg = load_config(body.config)
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc
    res = search(db, body.query, as_of=body.as_of or utcnow(), clearance=user.clearance, k=body.k, config=cfg,
                 context={"asset_id": body.asset_id, "component_type": body.component_type, "symptoms": body.symptoms},
                 kinds=tuple(body.kinds) if body.kinds else None)
    audit.record(db, user.user_id, "search", "query", body.query[:60], config=body.config, n=len(res["results"]))
    db.commit()
    return res


@router.post("/api/v1/ask", response_model=AskOut, tags=["retrieval"])
def ask(body: AskIn, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        cfg = load_config(body.config)
    except KeyError as exc:
        raise HTTPException(422, str(exc)) from exc
    res = answer_question(db, body.question, as_of=body.as_of or utcnow(), clearance=user.clearance, config=cfg)
    if not res["abstained"]:
        text, m = summarize([c["text"] for c in res["claims"]], body.question)
        res["answer"] = text
    else:
        m = llm_mode()
    res["llm_mode"] = m
    audit.record(db, user.user_id, "ask", "query", body.question[:60], abstained=res["abstained"])
    db.commit()
    return res


@router.get("/api/v1/retrieval/configs", tags=["retrieval"])
def retrieval_configs(user: Principal = Depends(current_user)):
    import yaml

    return {"experiments": experiments(), "weights": yaml.safe_load(get_settings().retrieval_weights.read_text(encoding="utf-8"))}


# ------------------------------------------------------------------------------------ graph
def _as_of(v: datetime | None) -> datetime | None:
    return v


@router.get("/api/v1/graph/assets/{asset_id}", response_model=GraphOut, tags=["graph"])
def graph_asset(asset_id: str, depth: int = Query(2, ge=1, le=4), as_of: datetime | None = None,
                user: Principal = Depends(current_user)):
    g = get_graph()
    out = g.neighborhood(asset_id, user.clearance, as_of, depth=depth)
    if not out["nodes"]:
        raise HTTPException(404, "Asset not found in graph")
    return {**out, "stats": {"nodes": len(out["nodes"]), "edges": len(out["edges"])}}


@router.get("/api/v1/graph/full", response_model=GraphOut, tags=["graph"])
def graph_full(as_of: datetime | None = None, types: str | None = None, user: Principal = Depends(current_user)):
    g = get_graph()
    out = g.export(user.clearance, as_of, set(types.split(",")) if types else None)
    return {**out, "stats": g.stats()}


@router.get("/api/v1/graph/path", tags=["graph"])
def graph_path(a: str, b: str, as_of: datetime | None = None, user: Principal = Depends(current_user)):
    return {"path": get_graph().shortest_path(a, b, user.clearance, as_of)}


@router.get("/api/v1/graph/configuration/{asset_id}", tags=["graph"])
def graph_config(asset_id: str, at: datetime, user: Principal = Depends(current_user)):
    return {"asset_id": asset_id, "at": at.isoformat(), "components": get_graph().configuration_at(asset_id, at)}


# ------------------------------------------------------------------------------------ documents
def _doc(db: Session, document_id: str, user: Principal) -> Document:
    d = db.get(Document, document_id)
    if d is None or d.access_level not in user.clearance:
        raise HTTPException(404, "Document not found")
    return d


@router.get("/api/v1/documents", response_model=list[DocumentOut], tags=["documents"])
def list_documents(doc_type: str | None = None, q: str | None = None, incident_id: str | None = None,
                   user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Document).where(Document.access_level.in_(user.clearance))
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q}%") | Document.filename.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(Document.authored_at.desc())).all()
    if incident_id:
        rows = [d for d in rows if incident_id in (d.incident_refs or [])]
    return rows


@router.get("/api/v1/documents/{document_id}", response_model=DocumentDetail, tags=["documents"])
def get_document(document_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    d = _doc(db, document_id, user)
    pages = db.scalars(select(DocumentPage).where(DocumentPage.document_id == document_id).order_by(DocumentPage.page_no)).all()
    audit.record(db, user.user_id, "document.viewed", "document", document_id, access_level=d.access_level)
    db.commit()
    return DocumentDetail(document=DocumentOut.model_validate(d),
                          pages=[{"page_no": p.page_no, "text": p.text, "method": p.method, "tables": p.tables} for p in pages])


@router.get("/api/v1/documents/{document_id}/spans", response_model=DocumentSpans, tags=["documents"])
def document_spans(document_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _doc(db, document_id, user)
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id)
                        .order_by(DocumentChunk.page_no, DocumentChunk.span_start)).all()
    ents = db.scalars(select(ExtractedEntity).where(ExtractedEntity.document_id == document_id)).all()
    return DocumentSpans(document_id=document_id,
                         spans=[SpanOut(chunk_id=c.chunk_id, page_no=c.page_no, span_start=c.span_start, span_end=c.span_end,
                                        text=c.text, metadata=c.meta) for c in chunks],
                         entities=[EntityOut.model_validate(e) for e in ents])


@router.get("/api/v1/documents/{document_id}/file", tags=["documents"])
def document_file(document_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    d = _doc(db, document_id, user)
    p = Path(d.storage_path)
    if not p.exists() or get_settings().object_dir.resolve() not in p.resolve().parents:
        raise HTTPException(404, "Original file not available")
    audit.record(db, user.user_id, "document.downloaded", "document", document_id)
    db.commit()
    return FileResponse(p, media_type=d.mime_type or "application/octet-stream", filename=d.filename)


@router.get("/api/v1/entities/review", response_model=list[EntityOut], tags=["documents"])
def entity_queue(status: str = "pending", user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ExtractedEntity).join(Document, Document.document_id == ExtractedEntity.document_id)
                      .where(ExtractedEntity.review_status == status, Document.access_level.in_(user.clearance))
                      .order_by(ExtractedEntity.confidence).limit(500)).all()
    return rows


@router.post("/api/v1/entities/{entity_id}/review", response_model=EntityOut, tags=["documents"])
def review_entity(entity_id: str, body: EntityReviewIn, user: Principal = Depends(require("entity:review")),
                  db: Session = Depends(get_db)):
    e = db.get(ExtractedEntity, entity_id)
    if e is None:
        raise HTTPException(404, "Entity not found")
    _doc(db, e.document_id, user)
    if body.action == "correct" and not body.corrected_value:
        raise HTTPException(422, "corrected_value is required to correct an entity")
    e.review_status = {"accept": "accepted", "correct": "corrected", "reject": "rejected"}[body.action]
    e.corrected_value = body.corrected_value if body.action == "correct" else None
    e.reviewer_id = user.user_id
    audit.record(db, user.user_id, f"entity.{body.action}", "entity", entity_id, value=e.value, corrected=e.corrected_value)
    db.commit()
    return e


# ------------------------------------------------------------------------------------ ingestion
@router.post("/api/v1/ingestion/jobs", response_model=JobOut, status_code=202, tags=["ingestion"])
async def upload(file: UploadFile = File(...), kind: str = Form("document"), access_level: str = Form("internal"),
                 doc_type: str = Form("uploaded"), asset_id: str | None = Form(None),
                 user: Principal = Depends(require("ingestion:upload")), db: Session = Depends(get_db)):
    if kind not in ("document", "sensor"):
        raise HTTPException(422, "kind must be 'document' or 'sensor'")
    if access_level not in user.clearance:
        raise HTTPException(403, "You cannot upload above your own access level")
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        job = create_job(db, file.filename or "", data, user.user_id, kind=kind)
    except UploadRejected as exc:
        audit.record(db, user.user_id, "ingestion.rejected", "upload", (file.filename or "")[:60], reason=str(exc))
        db.commit()
        raise HTTPException(415 if "type" in str(exc).lower() or "magic" in str(exc).lower() else 422, str(exc)) from exc
    if kind == "sensor" and not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(415, "Sensor uploads must be CSV")
    submit(job.job_id, data, {"access_level": access_level, "doc_type": doc_type, "asset_id": asset_id,
                              "provenance": "user_uploaded", "authored_at": utcnow().isoformat()})
    return job


@router.get("/api/v1/ingestion/jobs", response_model=list[JobOut], tags=["ingestion"])
def list_jobs(include_seed: bool = False, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(IngestionJob)
    if not include_seed:
        stmt = stmt.where(IngestionJob.created_by != "seed")
    return db.scalars(stmt.order_by(IngestionJob.created_at.desc()).limit(200)).all()


@router.get("/api/v1/ingestion/jobs/{job_id}", response_model=JobOut, tags=["ingestion"])
def get_job(job_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(IngestionJob, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    return j


# ------------------------------------------------------------------------------------ audit & evidence
@router.get("/api/v1/audit/events", response_model=AuditPage, tags=["audit"])
def audit_events(actor_id: str | None = None, action: str | None = None, entity_type: str | None = None,
                 date_from: datetime | None = None, date_to: datetime | None = None,
                 offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000),
                 user: Principal = Depends(require("audit:read")), db: Session = Depends(get_db)):
    stmt = select(AuditEvent)
    if actor_id:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditEvent.action.like(f"{action}%"))
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if date_from:
        stmt = stmt.where(AuditEvent.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditEvent.created_at <= date_to)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(AuditEvent.event_id.desc()).offset(offset).limit(limit)).all()
    return AuditPage(total=total or 0, items=[AuditOut.model_validate(r) for r in rows])


@router.get("/api/v1/claims", tags=["audit"])
def list_claims(investigation_id: str | None = None, verdict: str | None = None,
                user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Claim, Investigation).join(Investigation, Investigation.investigation_id == Claim.investigation_id)
    if investigation_id:
        stmt = stmt.where(Claim.investigation_id == investigation_id)
    if verdict:
        stmt = stmt.where(Claim.verdict == verdict)
    out = []
    from services.core.models import Incident

    for c, inv in db.execute(stmt.limit(1000)).all():
        inc = db.get(Incident, inv.incident_id)
        if inc is None or inc.access_level not in user.clearance:
            continue
        out.append({"claim_id": c.claim_id, "investigation_id": c.investigation_id, "incident_id": inv.incident_id,
                    "hypothesis_id": c.hypothesis_id, "text": c.text, "verdict": c.verdict, "support_score": c.support_score,
                    "evidence_ids": c.evidence_ids})
    return out


@router.get("/api/v1/contradictions", tags=["audit"])
def list_contradictions(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(Contradiction).order_by(Contradiction.incident_id)).all():
        a, b = db.get(Document, c.source_a), db.get(Document, c.source_b)
        if not (a and b and a.access_level in user.clearance and b.access_level in user.clearance):
            continue
        out.append({"contradiction_id": c.contradiction_id, "incident_id": c.incident_id, "field": c.field,
                    "source_a": c.source_a, "title_a": a.title, "value_a": c.value_a,
                    "source_b": c.source_b, "title_b": b.title, "value_b": c.value_b, "detected_by": c.detected_by,
                    "status": c.status})
    return out


@router.get("/api/v1/llm/mode", tags=["system"])
def get_llm_mode(user: Principal = Depends(current_user)):
    return llm_mode()


_ = json
