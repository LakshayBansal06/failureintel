"""Canonical relational schema (blueprint Section 6).

All datetimes are stored as naive UTC. JSON columns map to JSONB on PostgreSQL.
PostgreSQL (or SQLite in the lite profile) is the source of truth; vector, lexical and
graph stores are derived indexes keyed by the IDs defined here.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")

PROVENANCE = ("real_public", "synthetic", "manually_curated", "user_uploaded")
ACCESS_LEVELS = ("internal", "restricted", "confidential")
OUTCOME_LABELS = (
    "verified_successful",
    "temporary_improvement",
    "no_improvement",
    "recurrence",
    "worsened",
    "unknown",
)
CAUSE_STATUS = ("suspected", "confirmed", "ruled_out", "unknown")


def utcnow() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONType, list: JSONType}


# provenance given to incidents filed by the E2E UI tests (scripts/clean_e2e.py); hidden from listings and answers
E2E_PROVENANCE = "e2e_test"


class Site(Base):
    __tablename__ = "sites"
    site_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(120), default="")
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")


class Line(Base):
    __tablename__ = "lines"
    line_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.site_id"))
    name: Mapped[str] = mapped_column(String(120))
    process: Mapped[str] = mapped_column(String(120), default="")


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(24))  # engineer | reliability | manager | admin
    password_hash: Mapped[str] = mapped_column(String(200))
    site_ids: Mapped[list] = mapped_column(default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Asset(Base):
    __tablename__ = "assets"
    asset_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    asset_type: Mapped[str] = mapped_column(String(24), index=True)  # motor | pump | gearbox | fan
    model: Mapped[str] = mapped_column(String(80))
    manufacturer: Mapped[str] = mapped_column(String(80), default="")
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.site_id"))
    line_id: Mapped[str] = mapped_column(ForeignKey("lines.line_id"))
    commissioned_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(24), default="in_service")
    criticality: Mapped[str] = mapped_column(String(8), default="B")  # A/B/C
    rated_speed_rpm: Mapped[float] = mapped_column(Float, default=1480.0)
    rated_power_kw: Mapped[float] = mapped_column(Float, default=45.0)
    access_level: Mapped[str] = mapped_column(String(16), default="internal")
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")
    attributes: Mapped[dict] = mapped_column(default=dict)

    components: Mapped[list[Component]] = relationship(back_populates="asset", lazy="selectin")


class Component(Base):
    __tablename__ = "components"
    component_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.asset_id"), index=True)
    component_type: Mapped[str] = mapped_column(String(32))
    position: Mapped[str] = mapped_column(String(32), default="")  # DE / NDE / ...
    parent_component_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    part_number: Mapped[str] = mapped_column(String(60), default="")
    valid_from: Mapped[datetime] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    spec: Mapped[dict] = mapped_column(default=dict)
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")

    asset: Mapped[Asset] = relationship(back_populates="components")


class FailureMode(Base):
    __tablename__ = "failure_modes"
    failure_mode_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    component_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text, default="")
    signature: Mapped[dict] = mapped_column(default=dict)  # symptoms, sensor indicators, keywords


class Incident(Base):
    __tablename__ = "incidents"
    incident_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.asset_id"), index=True)
    component_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    component_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    reported_at: Mapped[datetime] = mapped_column(DateTime)
    symptoms: Mapped[list] = mapped_column(default=list)
    severity: Mapped[str] = mapped_column(String(12))  # low | medium | high | critical
    status: Mapped[str] = mapped_column(String(24), default="closed")
    operating_context: Mapped[dict] = mapped_column(default=dict)
    confirmed_failure_mode_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    recurrence_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_status: Mapped[str] = mapped_column(String(24), default="reviewed")  # pending | reviewed
    retrievable: Mapped[bool] = mapped_column(Boolean, default=True)
    access_level: Mapped[str] = mapped_column(String(16), default="internal")
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")
    downtime_hours: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class CauseHypothesis(Base):
    __tablename__ = "cause_hypotheses"
    hypothesis_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    failure_mode_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cause_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16))  # suspected | confirmed | ruled_out | unknown
    confidence: Mapped[dict] = mapped_column(default=dict)
    evidence_refs: Mapped[list] = mapped_column(default=list)
    source: Mapped[str] = mapped_column(String(40), default="casebook")
    reviewer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Intervention(Base):
    __tablename__ = "interventions"
    intervention_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.incident_id"), index=True, nullable=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.asset_id"), index=True)
    component_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action: Mapped[str] = mapped_column(Text)
    action_type: Mapped[str] = mapped_column(String(40))
    performed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    performed_by: Mapped[str] = mapped_column(String(60), default="maintenance technician")
    work_order_ref: Mapped[str] = mapped_column(String(32), default="")
    parts_used: Mapped[list] = mapped_column(default=list)
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")


class InterventionOutcome(Base):
    __tablename__ = "intervention_outcomes"
    outcome_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    intervention_id: Mapped[str] = mapped_column(ForeignKey("interventions.intervention_id"), index=True)
    outcome_label: Mapped[str] = mapped_column(String(32))
    observed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    recurrence_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observation_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observation_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verification_source: Mapped[str] = mapped_column(String(60), default="none")
    reviewer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_status: Mapped[str] = mapped_column(String(24), default="reviewed")
    notes: Mapped[str] = mapped_column(Text, default="")


class Document(Base):
    __tablename__ = "documents"
    document_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    file_hash: Mapped[str] = mapped_column(String(64), unique=True)
    filename: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(240), default="")
    source_type: Mapped[str] = mapped_column(String(24))  # pdf | docx | text | csv | image
    doc_type: Mapped[str] = mapped_column(String(40), default="unknown")
    mime_type: Mapped[str] = mapped_column(String(80), default="")
    provenance: Mapped[str] = mapped_column(String(24), default="user_uploaded")
    access_level: Mapped[str] = mapped_column(String(16), default="internal")
    authored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    author: Mapped[str] = mapped_column(String(120), default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(24), default="parsed")
    parser: Mapped[str] = mapped_column(String(60), default="")
    asset_ids: Mapped[list] = mapped_column(default=list)
    incident_refs: Mapped[list] = mapped_column(default=list)
    applicability: Mapped[dict] = mapped_column(default=dict)
    flags: Mapped[dict] = mapped_column(default=dict)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DocumentPage(Base):
    __tablename__ = "document_pages"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), primary_key=True)
    page_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(24), default="text")  # text | ocr | docx | table
    tables: Mapped[list] = mapped_column(default=list)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    chunk_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    span_start: Mapped[int] = mapped_column(Integer)
    span_end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column("metadata", default=dict)


class ExtractedEntity(Base):
    __tablename__ = "extracted_entities"
    entity_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    page_no: Mapped[int] = mapped_column(Integer, default=1)
    span_start: Mapped[int] = mapped_column(Integer, default=0)
    span_end: Mapped[int] = mapped_column(Integer, default=0)
    entity_type: Mapped[str] = mapped_column(String(32))
    value: Mapped[str] = mapped_column(String(240))
    normalized: Mapped[str] = mapped_column(String(240), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    method: Mapped[str] = mapped_column(String(32), default="rules")
    review_status: Mapped[str] = mapped_column(String(16), default="pending")
    corrected_value: Mapped[str | None] = mapped_column(String(240), nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class SensorFile(Base):
    __tablename__ = "sensor_files"
    sensor_file_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.asset_id"), index=True)
    source_id: Mapped[str] = mapped_column(String(80))
    time_start: Mapped[datetime] = mapped_column(DateTime)
    time_end: Mapped[datetime] = mapped_column(DateTime)
    sampling_rate: Mapped[float] = mapped_column(Float)
    units: Mapped[dict] = mapped_column(default=dict)
    channels: Mapped[list] = mapped_column(default=list)
    storage_path: Mapped[str] = mapped_column(String(400))
    n_windows: Mapped[int] = mapped_column(Integer, default=0)
    window_seconds: Mapped[float] = mapped_column(Float, default=0.5)
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")
    scenario: Mapped[dict] = mapped_column(default=dict)
    quality: Mapped[dict] = mapped_column(default=dict)


class SensorWindow(Base):
    __tablename__ = "sensor_windows"
    window_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    sensor_file_id: Mapped[str] = mapped_column(ForeignKey("sensor_files.sensor_file_id"), index=True)
    asset_id: Mapped[str] = mapped_column(String(32), index=True)
    window_index: Mapped[int] = mapped_column(Integer)
    t_start: Mapped[datetime] = mapped_column(DateTime, index=True)
    speed_rpm: Mapped[float] = mapped_column(Float)
    load_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # not recorded in some public datasets
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    features: Mapped[dict] = mapped_column(default=dict)
    label: Mapped[str | None] = mapped_column(String(32), nullable=True)  # ground truth (synthetic only)
    threshold_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    predicted_class: Mapped[str | None] = mapped_column(String(32), nullable=True)
    class_proba: Mapped[dict] = mapped_column(default=dict)
    model_version: Mapped[str | None] = mapped_column(String(60), nullable=True)


class SensorEvent(Base):
    __tablename__ = "sensor_events"
    event_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(32), index=True)
    sensor_file_id: Mapped[str] = mapped_column(String(40))
    t_start: Mapped[datetime] = mapped_column(DateTime)
    t_end: Mapped[datetime] = mapped_column(DateTime)
    event_type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(12))
    score: Mapped[float] = mapped_column(Float)
    detector: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(default=dict)


class Investigation(Base):
    __tablename__ = "investigations"
    investigation_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="queued")  # queued|running|awaiting_review|reviewed|failed
    current_state: Mapped[str] = mapped_column(String(32), default="START")
    llm_mode: Mapped[str] = mapped_column(String(40), default="offline")
    state: Mapped[dict] = mapped_column(default=dict)
    report: Mapped[dict] = mapped_column(default=dict)
    human_review_status: Mapped[str] = mapped_column(String(24), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.investigation_id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))  # entered | completed | failed | info
    message: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.investigation_id"), index=True)
    hypothesis_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    section: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(String(24))  # supported | unsupported | conflicting | human_verified
    support_score: Mapped[float] = mapped_column(Float, default=0.0)
    evidence_ids: Mapped[list] = mapped_column(default=list)


class EvidenceLink(Base):
    __tablename__ = "evidence_links"
    evidence_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(String(32), index=True)
    claim_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    source_type: Mapped[str] = mapped_column(String(24))  # document | structured_record | sensor_window | graph_fact
    source_id: Mapped[str] = mapped_column(String(48))
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("document_chunks.chunk_id"), nullable=True)
    locator: Mapped[dict] = mapped_column(default=dict)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    relation: Mapped[str] = mapped_column(String(24))  # supports | contradicts | contextualizes | does_not_address
    verification_status: Mapped[str] = mapped_column(String(24), default="unreviewed")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    provenance: Mapped[str] = mapped_column(String(24), default="synthetic")
    reviewer_status: Mapped[str] = mapped_column(String(24), default="unreviewed")


class Review(Base):
    __tablename__ = "reviews"
    review_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.investigation_id"), index=True)
    reviewer_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(16))  # accept | edit | reject
    actual_failure_mode_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actual_cause_text: Mapped[str] = mapped_column(Text, default="")
    intervention_action: Mapped[str] = mapped_column(Text, default="")
    outcome_label: Mapped[str | None] = mapped_column(String(32), nullable=True)
    observation_window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification_source: Mapped[str] = mapped_column(String(60), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Contradiction(Base):
    __tablename__ = "contradictions"
    contradiction_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(32), index=True)
    field: Mapped[str] = mapped_column(String(40))
    source_a: Mapped[str] = mapped_column(String(48))
    value_a: Mapped[str] = mapped_column(Text)
    source_b: Mapped[str] = mapped_column(String(48))
    value_b: Mapped[str] = mapped_column(Text)
    detected_by: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="open")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    event_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    payload: Mapped[dict] = mapped_column(default=dict)


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # document | sensor
    status: Mapped[str] = mapped_column(String(16), default="queued")
    filename: Mapped[str] = mapped_column(String(200))
    file_hash: Mapped[str] = mapped_column(String(64), index=True)
    document_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    stages: Mapped[list] = mapped_column(default=list)
    result: Mapped[dict] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(32), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class BenchmarkQuestion(Base):
    __tablename__ = "benchmark_questions"
    question_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    question: Mapped[str] = mapped_column(Text)
    as_of: Mapped[datetime] = mapped_column(DateTime)
    asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    split: Mapped[str] = mapped_column(String(8), index=True)  # dev | test
    expected_evidence: Mapped[list] = mapped_column(default=list)
    graded_relevance: Mapped[dict] = mapped_column(default=dict)
    answer_elements: Mapped[list] = mapped_column(default=list)
    should_abstain: Mapped[bool] = mapped_column(Boolean, default=False)
    abstention_condition: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column("metadata", default=dict)


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"
    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    config_name: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    split: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    params: Mapped[dict] = mapped_column(default=dict)
    metrics: Mapped[dict] = mapped_column(default=dict)
    per_category: Mapped[dict] = mapped_column(default=dict)
    latency: Mapped[dict] = mapped_column(default=dict)
    n_questions: Mapped[int] = mapped_column(Integer, default=0)
    group_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(32), default="system")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class BenchmarkResult(Base):
    __tablename__ = "benchmark_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("benchmark_runs.run_id"), index=True)
    question_id: Mapped[str] = mapped_column(String(24))
    retrieved: Mapped[list] = mapped_column(default=list)
    metrics: Mapped[dict] = mapped_column(default=dict)
    answer: Mapped[dict] = mapped_column(default=dict)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    model_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(40))  # anomaly | classifier | threshold | embedding | reranker | retrieval_weights
    version: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(default=dict)
    metrics: Mapped[dict] = mapped_column(default=dict)
    data_split: Mapped[dict] = mapped_column(default=dict)
    artifact_path: Mapped[str] = mapped_column(String(400), default="")
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


Index("ix_windows_asset_time", SensorWindow.asset_id, SensorWindow.t_start)
