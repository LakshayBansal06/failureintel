from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from apps.api.deps import Principal, current_user, require
from apps.api.out import (
    AssetDetail,
    AssetListItem,
    AssetOut,
    ComponentOut,
    IncidentDetail,
    IncidentListItem,
    IncidentOut,
    IncidentPage,
)
from apps.api.schemas import AssetIn, IncidentIn, InterventionIn, OutcomeIn
from services.analytics import asset_risk, fleet_summary
from services.core import audit
from services.core.db import get_db
from services.core.domain import ACTION_TYPES, FAILURE_MODES, OUTCOME_DISPLAY, SYMPTOMS
from services.core.ids import next_seq_id
from services.core.models import E2E_PROVENANCE as E2E
from services.core.models import (
    Asset,
    CauseHypothesis,
    Component,
    Contradiction,
    Document,
    Incident,
    Intervention,
    InterventionOutcome,
    Investigation,
    Line,
    SensorEvent,
    SensorFile,
    utcnow,
)
from services.graph.store import get_graph
from services.retrieval.index import index_incident

router = APIRouter(tags=["fleet & assets"])


@router.get("/api/v1/fleet/summary")
def fleet(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return fleet_summary(db, user.clearance)


@router.get("/api/v1/catalog/vocabulary")
def vocabulary(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return {"symptoms": [{"code": k, "label": v["label"]} for k, v in SYMPTOMS.items()],
            "failure_modes": [{"failure_mode_id": f.failure_mode_id, "name": f.name, "component_type": f.component_type,
                               "asset_types": list(f.asset_types), "description": f.description} for f in FAILURE_MODES],
            "actions": [{"action_type": k, "label": v} for k, v in ACTION_TYPES.items()],
            "outcomes": [{"label": k, "display": v} for k, v in OUTCOME_DISPLAY.items()],
            "lines": [{"line_id": ln.line_id, "name": ln.name} for ln in db.scalars(select(Line)).all()]}


@router.get("/api/v1/assets", response_model=list[AssetListItem])
def list_assets(asset_type: str | None = None, line_id: str | None = None, q: str | None = None,
                user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Asset).where(Asset.access_level.in_(user.clearance))
    if asset_type:
        stmt = stmt.where(Asset.asset_type == asset_type)
    if line_id:
        stmt = stmt.where(Asset.line_id == line_id)
    if q:
        stmt = stmt.where(or_(Asset.asset_id.ilike(f"%{q}%"), Asset.name.ilike(f"%{q}%"), Asset.model.ilike(f"%{q}%")))
    risk = {r["asset_id"]: r for r in asset_risk(db, user.clearance)}
    counts = dict(db.execute(select(Incident.asset_id, func.count()).where(Incident.access_level.in_(user.clearance), Incident.provenance != E2E)
                             .group_by(Incident.asset_id)).all())
    out = []
    for a in db.scalars(stmt.order_by(Asset.asset_id)).all():
        r = risk.get(a.asset_id, {})
        out.append(AssetListItem(**AssetOut.model_validate(a).model_dump(), risk_index=r.get("risk_index", 0),
                                 health=r.get("status", "normal"), incidents=counts.get(a.asset_id, 0),
                                 sensor_monitored=r.get("sensor_monitored", False)))
    return out


@router.post("/api/v1/assets", response_model=AssetOut, status_code=201)
def create_asset(body: AssetIn, user: Principal = Depends(require("asset:create")), db: Session = Depends(get_db)):
    if db.get(Asset, body.asset_id):
        raise HTTPException(409, "Asset ID already exists")
    line = db.get(Line, body.line_id)
    if line is None:
        raise HTTPException(422, "Unknown line")
    a = Asset(**body.model_dump(), site_id=line.site_id, provenance="user_uploaded", attributes={})
    db.add(a)
    audit.record(db, user.user_id, "asset.created", "asset", a.asset_id)
    db.commit()
    get_graph(rebuild=True)
    return a


def _visible_asset(db: Session, asset_id: str, user: Principal) -> Asset:
    a = db.get(Asset, asset_id)
    if a is None or a.access_level not in user.clearance:
        raise HTTPException(404, "Asset not found")
    return a


@router.get("/api/v1/assets/{asset_id}", response_model=AssetDetail)
def get_asset(asset_id: str, at: datetime | None = None, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    a = _visible_asset(db, asset_id, user)
    t = at or utcnow()
    comps = db.scalars(select(Component).where(Component.asset_id == asset_id).order_by(Component.valid_from)).all()
    current = [c for c in comps if c.valid_from <= t and (c.valid_to is None or c.valid_to > t)]
    risk = next((r for r in asset_risk(db, user.clearance) if r["asset_id"] == asset_id), None)
    sfs = db.scalars(select(SensorFile).where(SensorFile.asset_id == asset_id)).all()
    stats: dict[str, dict] = {}
    for inc in db.scalars(select(Incident).where(Incident.asset_id == asset_id, Incident.access_level.in_(user.clearance), Incident.provenance != E2E)).all():
        key = inc.component_id or inc.component_type or "unknown"
        s = stats.setdefault(key, {"incidents": 0, "failure_modes": {}, "last": None, "incident_ids": []})
        s["incidents"] += 1
        s["incident_ids"].append(inc.incident_id)
        if inc.confirmed_failure_mode_id:
            s["failure_modes"][inc.confirmed_failure_mode_id] = s["failure_modes"].get(inc.confirmed_failure_mode_id, 0) + 1
        s["last"] = max(s["last"] or "", inc.observed_at.isoformat())
    return AssetDetail(asset=AssetOut.model_validate(a), configuration=[ComponentOut.model_validate(c) for c in current],
                       configuration_history=[ComponentOut.model_validate(c) for c in comps], risk=risk,
                       sensor_files=[{"sensor_file_id": f.sensor_file_id, "time_start": f.time_start.isoformat(),
                                      "time_end": f.time_end.isoformat(), "n_windows": f.n_windows, "provenance": f.provenance,
                                      "scenario": f.scenario, "quality": f.quality} for f in sfs],
                       component_stats=stats)


@router.get("/api/v1/assets/{asset_id}/history")
def asset_history(asset_id: str, as_of: datetime | None = None, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _visible_asset(db, asset_id, user)
    t = as_of or utcnow()
    incs = db.scalars(select(Incident).where(Incident.asset_id == asset_id, Incident.access_level.in_(user.clearance), Incident.provenance != E2E,
                                             Incident.reported_at <= t).order_by(Incident.observed_at)).all()
    events = []
    for i in incs:
        events.append({"type": "incident", "at": i.observed_at.isoformat(), "id": i.incident_id, "title": i.title,
                       "severity": i.severity, "component_id": i.component_id, "recurrence_of": i.recurrence_of,
                       "provenance": i.provenance})
        for iv in db.scalars(select(Intervention).where(Intervention.incident_id == i.incident_id)).all():
            o = db.scalar(select(InterventionOutcome).where(InterventionOutcome.intervention_id == iv.intervention_id))
            events.append({"type": "intervention", "at": iv.performed_at.isoformat(), "id": iv.intervention_id,
                           "incident_id": i.incident_id, "action": iv.action, "action_type": iv.action_type,
                           "work_order_ref": iv.work_order_ref, "parts_used": iv.parts_used,
                           "outcome": ({"label": o.outcome_label, "display": OUTCOME_DISPLAY[o.outcome_label],
                                        "window_days": o.recurrence_window_days, "verification_source": o.verification_source,
                                        "observation_end": o.observation_end.isoformat() if o.observation_end else None}
                                       if o and (o.observation_end is None or o.observation_end <= t) else None)})
    for c in db.scalars(select(Component).where(Component.asset_id == asset_id, Component.valid_to.is_not(None))).all():
        if c.valid_to <= t:
            events.append({"type": "component_swap", "at": c.valid_to.isoformat(), "id": c.component_id,
                           "replaced_by": c.replaced_by, "part_number": c.part_number, "component_type": c.component_type,
                           "position": c.position})
    for e in db.scalars(select(SensorEvent).where(SensorEvent.asset_id == asset_id, SensorEvent.t_end <= t)).all():
        events.append({"type": "sensor_event", "at": e.t_start.isoformat(), "id": e.event_id, "event_type": e.event_type,
                       "severity": e.severity, "t_end": e.t_end.isoformat(), "provenance": "synthetic"})
    events.sort(key=lambda e: e["at"])
    return {"asset_id": asset_id, "as_of": t.isoformat(), "events": events}


@router.get("/api/v1/incidents", response_model=IncidentPage)
def list_incidents(asset_id: str | None = None, status: str | None = None, severity: str | None = None,
                   outcome: str | None = None, q: str | None = None, date_from: datetime | None = None,
                   date_to: datetime | None = None, failure_mode_id: str | None = None, asset_type: str | None = None,
                   offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=500),
                   user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Incident).where(Incident.access_level.in_(user.clearance), Incident.provenance != E2E)
    if asset_id:
        stmt = stmt.where(Incident.asset_id == asset_id)
    if status:
        stmt = stmt.where(Incident.status == status)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    if failure_mode_id:
        stmt = stmt.where(Incident.confirmed_failure_mode_id == failure_mode_id)
    if asset_type:
        stmt = stmt.where(Incident.asset_id.in_(select(Asset.asset_id).where(Asset.asset_type == asset_type)))
    if q:
        stmt = stmt.where(or_(Incident.title.ilike(f"%{q}%"), Incident.description.ilike(f"%{q}%"), Incident.incident_id.ilike(f"%{q}%")))
    if date_from:
        stmt = stmt.where(Incident.observed_at >= date_from)
    if date_to:
        stmt = stmt.where(Incident.observed_at <= date_to)
    rows = db.scalars(stmt.order_by(Incident.observed_at.desc())).all()
    ivs = {iv.incident_id: iv for iv in db.scalars(select(Intervention)).all()}
    outs = {o.intervention_id: o for o in db.scalars(select(InterventionOutcome)).all()}
    items = []
    for i in rows:
        iv = ivs.get(i.incident_id)
        o = outs.get(iv.intervention_id) if iv else None
        if outcome and (o is None or o.outcome_label != outcome):
            continue
        items.append(IncidentListItem(**IncidentOut.model_validate(i).model_dump(), outcome_label=o.outcome_label if o else None,
                                      action_type=iv.action_type if iv else None))
    return IncidentPage(total=len(items), items=items[offset: offset + limit])


@router.post("/api/v1/incidents", response_model=IncidentOut, status_code=201)
def create_incident(body: IncidentIn, user: Principal = Depends(require("incident:create")), db: Session = Depends(get_db)):
    a = _visible_asset(db, body.asset_id, user)
    bad = [s for s in body.symptoms if s not in SYMPTOMS]
    if bad:
        raise HTTPException(422, f"Unknown symptom codes: {bad}")
    comp = db.get(Component, body.component_id) if body.component_id else None
    if body.component_id and (comp is None or comp.asset_id != a.asset_id):
        raise HTTPException(422, "Component does not belong to this asset")
    if body.observed_at > utcnow():
        raise HTTPException(422, "observed_at cannot be in the future")
    iid = next_seq_id(db, Incident, Incident.incident_id, "INC")
    inc = Incident(incident_id=iid, asset_id=a.asset_id, component_id=comp.component_id if comp else None,
                   component_type=comp.component_type if comp else None, title=body.title, description=body.description,
                   observed_at=body.observed_at, reported_at=utcnow(), symptoms=body.symptoms, severity=body.severity,
                   status="open", operating_context={"load_pct": body.load_pct, "speed_rpm": body.speed_rpm,
                                                     "ambient_c": body.ambient_c},
                   review_status="pending", retrievable=False, access_level="internal", provenance="user_uploaded",
                   created_by=user.user_id)
    db.add(inc)
    audit.record(db, user.user_id, "incident.created", "incident", iid, asset_id=a.asset_id)
    db.commit()
    index_incident(db, iid)  # indexed but not retrievable until reviewed
    get_graph().add_incident(db, iid)
    return inc


@router.get("/api/v1/incidents/{incident_id}", response_model=IncidentDetail)
def get_incident(incident_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    i = db.get(Incident, incident_id)
    if i is None or i.access_level not in user.clearance:
        raise HTTPException(404, "Incident not found")
    a = db.get(Asset, i.asset_id)
    hyps = db.scalars(select(CauseHypothesis).where(CauseHypothesis.incident_id == incident_id)).all()
    ivs = db.scalars(select(Intervention).where(Intervention.incident_id == incident_id)).all()
    iv_out = []
    for iv in ivs:
        o = db.scalar(select(InterventionOutcome).where(InterventionOutcome.intervention_id == iv.intervention_id))
        iv_out.append({"intervention_id": iv.intervention_id, "action": iv.action, "action_type": iv.action_type,
                       "performed_at": iv.performed_at.isoformat(), "performed_by": iv.performed_by,
                       "work_order_ref": iv.work_order_ref, "parts_used": iv.parts_used, "provenance": iv.provenance,
                       "outcome": ({"outcome_id": o.outcome_id, "label": o.outcome_label, "display": OUTCOME_DISPLAY[o.outcome_label],
                                    "window_days": o.recurrence_window_days, "verification_source": o.verification_source,
                                    "observation_start": o.observation_start.isoformat() if o.observation_start else None,
                                    "observation_end": o.observation_end.isoformat() if o.observation_end else None,
                                    "notes": o.notes} if o else None)})
    docs = [d for d in db.scalars(select(Document).where(Document.access_level.in_(user.clearance))).all()
            if incident_id in (d.incident_refs or [])]
    contra = db.scalars(select(Contradiction).where(Contradiction.incident_id == incident_id)).all()
    invs = db.scalars(select(Investigation).where(Investigation.incident_id == incident_id).order_by(Investigation.created_at.desc())).all()
    return IncidentDetail(
        incident=IncidentOut.model_validate(i), asset=AssetOut.model_validate(a),
        hypotheses=[{"hypothesis_id": h.hypothesis_id, "failure_mode_id": h.failure_mode_id, "cause_text": h.cause_text,
                     "status": h.status, "source": h.source, "confidence": h.confidence} for h in hyps],
        interventions=iv_out,
        documents=[{"document_id": d.document_id, "title": d.title, "doc_type": d.doc_type, "authored_at": d.authored_at.isoformat() if d.authored_at else None,
                    "provenance": d.provenance, "access_level": d.access_level} for d in docs],
        contradictions=[{"contradiction_id": c.contradiction_id, "field": c.field, "source_a": c.source_a, "value_a": c.value_a,
                         "source_b": c.source_b, "value_b": c.value_b, "status": c.status} for c in contra
                        if db.get(Document, c.source_a) and db.get(Document, c.source_a).access_level in user.clearance],
        investigations=[{"investigation_id": v.investigation_id, "status": v.status, "created_at": v.created_at.isoformat(),
                         "human_review_status": v.human_review_status} for v in invs])


@router.post("/api/v1/interventions", status_code=201)
def create_intervention(body: InterventionIn, user: Principal = Depends(require("intervention:record")), db: Session = Depends(get_db)):
    inc = db.get(Incident, body.incident_id)
    if inc is None or inc.access_level not in user.clearance:
        raise HTTPException(404, "Incident not found")
    if body.action_type not in ACTION_TYPES:
        raise HTTPException(422, "Unknown action type")
    ivid = next_seq_id(db, Intervention, Intervention.intervention_id, "IV")
    db.add(Intervention(intervention_id=ivid, incident_id=inc.incident_id, asset_id=inc.asset_id, component_id=inc.component_id,
                        action=ACTION_TYPES[body.action_type], action_type=body.action_type, performed_at=body.performed_at,
                        performed_by=body.performed_by, work_order_ref=body.work_order_ref, parts_used=body.parts_used,
                        provenance="user_uploaded"))
    inc.status = "investigating" if inc.status == "open" else inc.status
    audit.record(db, user.user_id, "intervention.recorded", "intervention", ivid, incident_id=inc.incident_id)
    db.commit()
    index_incident(db, inc.incident_id)
    get_graph().add_incident(db, inc.incident_id)
    return {"intervention_id": ivid}


@router.post("/api/v1/interventions/{intervention_id}/outcome", status_code=201)
def record_outcome(intervention_id: str, body: OutcomeIn, user: Principal = Depends(require("intervention:record")),
                   db: Session = Depends(get_db)):
    iv = db.get(Intervention, intervention_id)
    if iv is None:
        raise HTTPException(404, "Intervention not found")
    inc = db.get(Incident, iv.incident_id)
    if inc is None or inc.access_level not in user.clearance:
        raise HTTPException(404, "Intervention not found")
    if db.scalar(select(InterventionOutcome).where(InterventionOutcome.intervention_id == intervention_id)):
        raise HTTPException(409, "Outcome already recorded for this intervention")
    end = utcnow()
    oid = next_seq_id(db, InterventionOutcome, InterventionOutcome.outcome_id, "OUT")
    db.add(InterventionOutcome(outcome_id=oid, intervention_id=intervention_id, outcome_label=body.outcome_label,
                               observed_at=end if body.outcome_label != "unknown" else None,
                               recurrence_window_days=body.observation_window_days, observation_start=iv.performed_at,
                               observation_end=end, verification_source=body.verification_source, reviewer_id=user.user_id,
                               review_status="reviewed", notes=body.notes))
    audit.record(db, user.user_id, "outcome.recorded", "intervention", intervention_id, outcome=body.outcome_label)
    db.commit()
    index_incident(db, inc.incident_id)
    get_graph().add_incident(db, inc.incident_id)
    return {"outcome_id": oid}
