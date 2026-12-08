"""Response models. These drive the OpenAPI schema from which the TypeScript client is generated."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class _M(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(_M):
    user_id: str
    email: str
    name: str
    role: str
    clearance: list[str] = []
    permissions: list[str] = []


class LoginOut(_M):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class DemoUser(_M):
    email: str
    name: str
    role: str


class SystemInfo(_M):
    profile: str
    llm: dict[str, Any]
    models: dict[str, Any]
    index: dict[str, Any]
    graph: dict[str, Any]
    ocr_available: bool
    data_horizon: str
    provenance_counts: dict[str, int]
    demo_password_hint: str | None = None


class ComponentOut(_M):
    component_id: str
    asset_id: str
    component_type: str
    position: str
    parent_component_id: str | None
    part_number: str
    valid_from: datetime
    valid_to: datetime | None
    replaced_by: str | None
    spec: dict[str, Any]
    provenance: str


class AssetOut(_M):
    asset_id: str
    name: str
    asset_type: str
    model: str
    manufacturer: str
    site_id: str
    line_id: str
    commissioned_at: datetime
    status: str
    criticality: str
    rated_speed_rpm: float
    rated_power_kw: float
    access_level: str
    provenance: str
    attributes: dict[str, Any]


class AssetListItem(AssetOut):
    risk_index: float = 0
    health: str = "normal"
    incidents: int = 0
    sensor_monitored: bool = False


class AssetDetail(_M):
    asset: AssetOut
    configuration: list[ComponentOut]
    configuration_history: list[ComponentOut]
    risk: dict[str, Any] | None
    sensor_files: list[dict[str, Any]]
    component_stats: dict[str, Any]


class IncidentOut(_M):
    incident_id: str
    asset_id: str
    component_id: str | None
    component_type: str | None
    title: str
    description: str
    observed_at: datetime
    reported_at: datetime
    symptoms: list[str]
    severity: str
    status: str
    operating_context: dict[str, Any]
    confirmed_failure_mode_id: str | None
    recurrence_of: str | None
    review_status: str
    retrievable: bool
    access_level: str
    provenance: str
    downtime_hours: float


class IncidentListItem(IncidentOut):
    outcome_label: str | None = None
    action_type: str | None = None


class Page(_M):
    total: int
    items: list[Any]


class IncidentPage(_M):
    total: int
    items: list[IncidentListItem]


class IncidentDetail(_M):
    incident: IncidentOut
    asset: AssetOut
    hypotheses: list[dict[str, Any]]
    interventions: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    contradictions: list[dict[str, Any]]
    investigations: list[dict[str, Any]]


class DocumentOut(_M):
    document_id: str
    filename: str
    title: str
    source_type: str
    doc_type: str
    provenance: str
    access_level: str
    authored_at: datetime | None
    author: str
    page_count: int
    status: str
    parser: str
    asset_ids: list[str]
    incident_refs: list[str]
    applicability: dict[str, Any]
    flags: dict[str, Any]
    ingested_at: datetime


class DocumentDetail(_M):
    document: DocumentOut
    pages: list[dict[str, Any]]


class SpanOut(_M):
    chunk_id: str
    page_no: int
    span_start: int
    span_end: int
    text: str
    metadata: dict[str, Any]


class EntityOut(_M):
    entity_id: str
    document_id: str
    page_no: int
    span_start: int
    span_end: int
    entity_type: str
    value: str
    normalized: str
    confidence: float
    method: str
    review_status: str
    corrected_value: str | None


class DocumentSpans(_M):
    document_id: str
    spans: list[SpanOut]
    entities: list[EntityOut]


class JobOut(_M):
    job_id: str
    kind: str
    status: str
    filename: str
    file_hash: str
    document_id: str | None
    progress: float
    stages: list[dict[str, Any]]
    result: dict[str, Any]
    error: str | None
    created_by: str
    created_at: datetime
    finished_at: datetime | None


class InvestigationOut(_M):
    investigation_id: str
    incident_id: str
    user_id: str
    status: str
    current_state: str
    llm_mode: str
    human_review_status: str
    error: str | None
    created_at: datetime
    updated_at: datetime


class InvestigationDetail(InvestigationOut):
    report: dict[str, Any]
    state: dict[str, Any]
    reviews: list[dict[str, Any]]
    states: list[str]


class EventOut(_M):
    seq: int
    state: str
    status: str
    message: str
    payload: dict[str, Any]
    created_at: datetime


class SearchOut(_M):
    query: str
    as_of: str
    config: dict[str, Any]
    parsed: dict[str, Any]
    results: list[dict[str, Any]]
    excluded: list[dict[str, Any]]
    n_candidates: int
    timings: dict[str, float]
    incident_ranking: list[str]


class AskOut(_M):
    answer: str
    abstained: bool
    intent: str
    claims: list[dict[str, Any]]
    dropped_claims: list[dict[str, Any]]
    llm_mode: dict[str, Any]
    search: SearchOut


class BenchmarkRunOut(_M):
    run_id: str
    config_name: str
    label: str
    split: str
    status: str
    params: dict[str, Any]
    metrics: dict[str, Any]
    per_category: dict[str, Any]
    latency: dict[str, Any]
    n_questions: int
    group_id: str | None
    mlflow_run_id: str | None
    created_by: str
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class AuditOut(_M):
    event_id: int
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    created_at: datetime
    payload: dict[str, Any]


class AuditPage(_M):
    total: int
    items: list[AuditOut]


class GraphOut(_M):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    stats: dict[str, Any] = {}


class ModelOut(_M):
    model_id: str
    name: str
    kind: str
    version: str
    params: dict[str, Any]
    metrics: dict[str, Any]
    data_split: dict[str, Any]
    artifact_path: str
    mlflow_run_id: str | None
    active: bool
    trained_at: datetime
