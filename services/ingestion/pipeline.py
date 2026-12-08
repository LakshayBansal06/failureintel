"""Idempotent ingestion pipeline: validate → hash → store original → parse/OCR → chunk → extract → index.

Re-uploading identical bytes (same SHA-256) never creates a second document: the job finishes with
status "duplicate" and points at the existing document.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core import audit
from services.core.config import get_settings
from services.core.db import session_scope
from services.core.ids import sha256_bytes, short_uid
from services.core.logging import trace_span
from services.core.models import (
    Asset,
    Document,
    DocumentChunk,
    DocumentPage,
    ExtractedEntity,
    Incident,
    IngestionJob,
    utcnow,
)
from services.ingestion import safety
from services.ingestion.extraction import chunk_page, extract_entities, review_status_for
from services.ingestion.parsers import parse
from services.ingestion.validation import ValidatedUpload, validate_upload

log = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ingest")


def _stage(job: IngestionJob, name: str, status: str = "done", **info) -> None:
    job.stages = [*job.stages, {"stage": name, "status": status, "at": utcnow().isoformat(), **info}]


def create_job(db: Session, filename: str, data: bytes, actor: str, kind: str = "document") -> IngestionJob:
    """Validate synchronously (so bad uploads fail fast with 4xx) and register a queued job."""
    validate_upload(filename, data)
    job = IngestionJob(job_id=short_uid("JOB"), kind=kind, status="queued", filename=filename,
                       file_hash=sha256_bytes(data), created_by=actor, stages=[])
    db.add(job)
    audit.record(db, actor, "ingestion.queued", "ingestion_job", job.job_id, filename=filename)
    db.commit()
    return job


def submit(job_id: str, data: bytes, metadata: dict | None = None) -> None:
    _executor.submit(run_job, job_id, data, metadata or {})


def run_job(job_id: str, data: bytes, metadata: dict) -> None:
    try:
        with session_scope() as db:
            job = db.get(IngestionJob, job_id)
            job.status = "running"
            db.commit()
            if job.kind == "sensor":
                from services.sensor_pipeline.ingest import ingest_sensor_csv

                result = ingest_sensor_csv(db, job, data, metadata)
            else:
                result = ingest_document(db, job, data, metadata)
            job.result = result
            job.progress = 1.0
            job.finished_at = utcnow()
            job.status = "duplicate" if result.get("duplicate") else "succeeded"
            audit.record(db, job.created_by, f"ingestion.{job.status}", "ingestion_job", job_id, **result)
    except Exception as exc:  # noqa: BLE001
        log.exception("ingestion job failed")
        with session_scope() as db:
            job = db.get(IngestionJob, job_id)
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"
            job.finished_at = utcnow()
            _stage(job, "failed", "error", error=job.error)


def ingest_document(db: Session, job: IngestionJob, data: bytes, metadata: dict) -> dict:
    s = get_settings()
    with trace_span("ingest_document", filename=job.filename) as span:
        up: ValidatedUpload = validate_upload(job.filename, data)
        _stage(job, "validate", mime=up.mime_type, bytes=len(data))
        file_hash = sha256_bytes(data)
        existing = db.scalar(select(Document).where(Document.file_hash == file_hash))
        if existing:
            job.document_id = existing.document_id
            _stage(job, "deduplicate", duplicate_of=existing.document_id)
            return {"duplicate": True, "document_id": existing.document_id}
        doc_id = metadata.get("document_id") or f"DOC-{file_hash[:10].upper()}"
        store_path = s.object_dir / f"{doc_id}{'.' + up.filename.rsplit('.', 1)[-1].lower()}"
        store_path.write_bytes(data)
        _stage(job, "store", path=store_path.name)
        job.progress = 0.2

        parsed = parse(up.source_type, data)
        _stage(job, "parse", parser=parsed.parser, pages=len(parsed.pages),
               ocr_pages=sum(1 for p in parsed.pages if p.method == "ocr"), warnings=parsed.warnings)
        job.progress = 0.5

        authored = metadata.get("authored_at")
        if isinstance(authored, str):
            authored = datetime.fromisoformat(authored)
        known_assets = set(db.scalars(select(Asset.asset_id)).all())
        known_incidents = set(db.scalars(select(Incident.incident_id)).all())

        doc = Document(
            document_id=doc_id, file_hash=file_hash, filename=up.filename,
            title=metadata.get("title") or parsed.title or up.filename, source_type=up.source_type,
            doc_type=metadata.get("doc_type", "uploaded"), mime_type=up.mime_type,
            provenance=metadata.get("provenance", "user_uploaded"), access_level=metadata.get("access_level", "internal"),
            authored_at=authored, author=metadata.get("author", ""), page_count=len(parsed.pages),
            storage_path=str(store_path), status="parsed", parser=parsed.parser,
            applicability=metadata.get("applicability") or {}, flags={})
        db.add(doc)
        db.flush()

        doc_assets: set[str] = set(metadata.get("asset_ids") or [])
        doc_incidents: set[str] = set(metadata.get("incident_refs") or [])
        n_chunks = n_ents = n_pending = 0
        injection_hits = []
        for page in parsed.pages:
            db.add(DocumentPage(document_id=doc_id, page_no=page.page_no, text=page.text, method=page.method, tables=page.tables))
            hits = safety.scan(page.text)
            for h in hits:
                injection_hits.append({**h, "page_no": page.page_no})
            ents = extract_entities(page.text, page.page_no, known_assets, known_incidents)
            ocr_penalty = 0.6 if page.method == "ocr" else 1.0
            for k, e in enumerate(ents):
                e.confidence = round(e.confidence * ocr_penalty, 3)
                if e.method == "rules" and ocr_penalty < 1:
                    e.method = "rules+ocr"
                db.add(ExtractedEntity(
                    entity_id=f"ENT-{doc_id[4:]}-{page.page_no}-{k:03d}", document_id=doc_id, page_no=page.page_no,
                    span_start=e.span_start, span_end=e.span_end, entity_type=e.entity_type, value=e.value[:240],
                    normalized=e.normalized[:240], confidence=e.confidence, method=e.method,
                    review_status=review_status_for(e)))
                n_ents += 1
                n_pending += review_status_for(e) == "pending"
                if e.entity_type == "asset" and e.normalized in known_assets and e.confidence >= 0.55:
                    doc_assets.add(e.normalized)
                if e.entity_type == "incident_ref" and e.normalized in known_incidents and e.confidence >= 0.55:
                    doc_incidents.add(e.normalized)
            for c in chunk_page(page.page_no, page.text):
                c_assets = sorted({m.group(0) for m in re.finditer(r"\b(?:MTR|PMP|GBX|FAN)-\d{3}\b", c.text)} & known_assets)
                c_incs = sorted({m.group(0) for m in re.finditer(r"(?<!\d)INC-\d{4}(?!\d)", c.text)} & known_incidents)
                suspect = any(h["start"] < c.span_end and h["end"] > c.span_start for h in hits)
                db.add(DocumentChunk(
                    chunk_id=f"CHK-{doc_id[4:]}-{n_chunks:03d}", document_id=doc_id, page_no=page.page_no,
                    span_start=c.span_start, span_end=c.span_end, text=c.text,
                    meta={"asset_ids": c_assets, "incident_refs": c_incs, "method": page.method,
                          "injection_suspect": suspect}))
                n_chunks += 1
        doc.asset_ids = sorted(doc_assets)
        doc.incident_refs = sorted(doc_incidents)
        doc.flags = {"injection_suspect": bool(injection_hits), "injection_hits": injection_hits[:10],
                     "untrusted_text": True, "warnings": parsed.warnings}
        _stage(job, "chunk", chunks=n_chunks)
        _stage(job, "extract", entities=n_ents, pending_review=n_pending)
        job.document_id = doc_id
        job.progress = 0.75
        db.flush()

        if not metadata.get("defer_index"):
            from services.retrieval.index import index_document

            n_items = index_document(db, doc_id)
            from services.graph.store import get_graph

            get_graph().add_document(db, doc_id)
            _stage(job, "index", items=n_items)
        span["attrs"].update(document_id=doc_id, chunks=n_chunks)
        return {"duplicate": False, "document_id": doc_id, "chunks": n_chunks, "entities": n_ents,
                "pages": len(parsed.pages), "parser": parsed.parser, "injection_suspect": bool(injection_hits)}
