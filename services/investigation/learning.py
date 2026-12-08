"""HUMAN_REVIEW → LEARNING: store the engineer's decision and, after review, make the verified outcome retrievable."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.core import audit
from services.core.domain import ACTION_TYPES, FM_BY_ID
from services.core.ids import next_seq_id, short_uid
from services.core.models import (
    CauseHypothesis,
    Incident,
    Intervention,
    InterventionOutcome,
    Investigation,
    Review,
    utcnow,
)
from services.graph.store import get_graph
from services.investigation.workflow import emit
from services.retrieval.index import index_incident


class ReviewError(ValueError):
    pass


def apply_review(db: Session, inv: Investigation, reviewer_id: str, body) -> Review:
    if inv.status not in ("awaiting_review", "reviewed"):
        raise ReviewError(f"Investigation is {inv.status}; only completed investigations can be reviewed")
    if body.actual_failure_mode_id and body.actual_failure_mode_id not in FM_BY_ID:
        raise ReviewError("Unknown failure mode")
    if body.intervention_action and body.intervention_action not in ACTION_TYPES:
        raise ReviewError("Unknown intervention action type")
    if body.outcome_label and not body.intervention_action:
        raise ReviewError("An outcome needs the intervention it belongs to")
    if body.outcome_label and body.outcome_label != "unknown" and not (body.verification_source and body.observation_window_days):
        raise ReviewError("A known outcome needs a verification source and observation window (blueprint §7 safeguard)")
    review = Review(review_id=short_uid("REV"), investigation_id=inv.investigation_id, reviewer_id=reviewer_id,
                    decision=body.decision, actual_failure_mode_id=body.actual_failure_mode_id,
                    actual_cause_text=body.actual_cause_text, intervention_action=body.intervention_action or "",
                    outcome_label=body.outcome_label, observation_window_days=body.observation_window_days,
                    verification_source=body.verification_source, notes=body.notes)
    db.add(review)
    inv.human_review_status = {"accept": "accepted", "edit": "edited", "reject": "rejected"}[body.decision]
    inv.status = "reviewed"
    inv.updated_at = utcnow()
    audit.record(db, reviewer_id, f"review.{body.decision}", "investigation", inv.investigation_id,
                 actual_failure_mode_id=body.actual_failure_mode_id, outcome_label=body.outcome_label)
    emit(inv.investigation_id, "HUMAN_REVIEW", "completed", f"Engineer decision: {body.decision}")
    if body.decision == "reject":
        db.commit()
        emit(inv.investigation_id, "LEARNING", "info", "Findings rejected — nothing written to failure memory")
        return review

    emit(inv.investigation_id, "LEARNING", "entered", "Writing reviewed facts to failure memory")
    inc = db.get(Incident, inv.incident_id)
    if body.actual_failure_mode_id:
        n = db.scalar(select(func.count()).select_from(CauseHypothesis).where(CauseHypothesis.incident_id == inc.incident_id)) or 0
        db.add(CauseHypothesis(hypothesis_id=f"HYP-{inc.incident_id[4:]}-R{n + 1}", incident_id=inc.incident_id,
                               failure_mode_id=body.actual_failure_mode_id,
                               cause_text=body.actual_cause_text or FM_BY_ID[body.actual_failure_mode_id].name,
                               status="confirmed", confidence={"type": "human_review", "calibrated": False},
                               evidence_refs=[inv.investigation_id], source="human_review", reviewer_id=reviewer_id))
        inc.confirmed_failure_mode_id = body.actual_failure_mode_id
    if body.intervention_action:
        now = utcnow()
        window = body.observation_window_days or 30
        performed = body.performed_at or (now - timedelta(days=window))
        ivid = next_seq_id(db, Intervention, Intervention.intervention_id, "IV")
        db.add(Intervention(intervention_id=ivid, incident_id=inc.incident_id, asset_id=inc.asset_id,
                            component_id=inc.component_id, action=ACTION_TYPES[body.intervention_action],
                            action_type=body.intervention_action, performed_at=performed, performed_by="recorded at review",
                            work_order_ref="", parts_used=[], provenance="user_uploaded"))
        db.flush()
        if body.outcome_label:
            db.add(InterventionOutcome(
                outcome_id=next_seq_id(db, InterventionOutcome, InterventionOutcome.outcome_id, "OUT"), intervention_id=ivid,
                outcome_label=body.outcome_label, observed_at=now if body.outcome_label != "unknown" else None,
                recurrence_window_days=window, observation_start=performed, observation_end=max(now, performed),
                verification_source=body.verification_source or "none", reviewer_id=reviewer_id,
                review_status="reviewed", notes=body.notes))
        inc.status = "closed" if body.outcome_label else "investigating"
    inc.review_status = "reviewed"
    inc.retrievable = True  # becomes retrievable only after human review
    db.commit()
    n_items = index_incident(db, inc.incident_id)
    get_graph().add_incident(db, inc.incident_id)
    audit.record(db, reviewer_id, "memory.updated", "incident", inc.incident_id, indexed_items=n_items)
    db.commit()
    emit(inv.investigation_id, "LEARNING", "completed", f"Failure memory updated: {n_items} records indexed for {inc.incident_id}",
         indexed_items=n_items, at=datetime.utcnow().isoformat())
    return review
