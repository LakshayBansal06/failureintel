"""Request bodies (responses are typed through OpenAPI response models where stable)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OutcomeLabel = Literal["verified_successful", "temporary_improvement", "no_improvement", "recurrence", "worsened", "unknown"]


class LoginIn(BaseModel):
    email: str
    password: str


class AssetIn(BaseModel):
    asset_id: str = Field(pattern=r"^(MTR|PMP|GBX|FAN)-\d{3}$")
    name: str = Field(min_length=2, max_length=120)
    asset_type: Literal["motor", "pump", "gearbox", "fan"]
    model: str = Field(min_length=1, max_length=80)
    manufacturer: str = ""
    line_id: str
    commissioned_at: datetime
    criticality: Literal["A", "B", "C"] = "B"
    rated_speed_rpm: float = Field(gt=0, le=20000)
    rated_power_kw: float = Field(gt=0, le=50000)


class IncidentIn(BaseModel):
    asset_id: str
    component_id: str | None = None
    title: str = Field(min_length=4, max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    observed_at: datetime
    symptoms: list[str] = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"]
    load_pct: float | None = Field(default=None, ge=0, le=150)
    speed_rpm: float | None = Field(default=None, ge=0, le=20000)
    ambient_c: float | None = Field(default=None, ge=-40, le=80)


class InvestigationIn(BaseModel):
    incident_id: str


class ReviewIn(BaseModel):
    decision: Literal["accept", "edit", "reject"]
    actual_failure_mode_id: str | None = None
    actual_cause_text: str = Field(default="", max_length=2000)
    intervention_action: str | None = None
    performed_at: datetime | None = None
    outcome_label: OutcomeLabel | None = None
    observation_window_days: int | None = Field(default=None, ge=1, le=730)
    verification_source: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=4000)


class InterventionIn(BaseModel):
    incident_id: str
    action_type: str
    performed_at: datetime
    performed_by: str = "maintenance technician"
    work_order_ref: str = ""
    parts_used: list[str] = []


class OutcomeIn(BaseModel):
    outcome_label: OutcomeLabel
    observation_window_days: int = Field(ge=1, le=730)
    verification_source: str = Field(min_length=2, max_length=60)
    notes: str = ""


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    as_of: datetime | None = None
    config: str = "B5"
    k: int = Field(default=10, ge=1, le=50)
    asset_id: str | None = None
    component_type: str | None = None
    symptoms: list[str] = []
    kinds: list[Literal["chunk", "case", "intervention", "outcome"]] | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    as_of: datetime | None = None
    config: str = "B5"


class BenchmarkRunIn(BaseModel):
    configs: list[str] = Field(min_length=1, max_length=12)
    split: Literal["dev", "test"] = "dev"
    limit: int | None = Field(default=None, ge=1, le=500)


class EntityReviewIn(BaseModel):
    action: Literal["accept", "correct", "reject"]
    corrected_value: str | None = Field(default=None, max_length=240)


class ScenarioIn(BaseModel):
    asset_type: Literal["motor", "pump", "gearbox", "fan"] | None = None
    failure_mode_id: str
    action_a: str
    action_b: str
    as_of: datetime | None = None
