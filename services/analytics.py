"""Fleet analytics for the executive overview and prevention intelligence.

The "risk index" is a transparent heuristic (documented weights) for ordering inspection attention.
It is NOT a failure probability. "Now" for analytics is the data horizon (latest incident in the casebook),
because the synthetic history ends before the current date.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.core.domain import NEGATIVE_OUTCOMES
from services.core.models import E2E_PROVENANCE as E2E
from services.core.models import (
    Asset,
    Document,
    Incident,
    Intervention,
    InterventionOutcome,
    Investigation,
    SensorEvent,
    SensorFile,
)

RISK_WEIGHTS = {"recent_incident": {"low": 4, "medium": 8, "high": 14, "critical": 22}, "open_incident": 15,
                "negative_outcome": 12, "sensor_event": {"medium": 6, "high": 10, "critical": 16},
                "criticality": {"A": 1.25, "B": 1.0, "C": 0.8}}


def horizon(db: Session) -> datetime:
    synthetic = db.scalar(select(func.max(Incident.observed_at)).where(Incident.provenance == "synthetic"))
    return synthetic or db.scalar(select(func.max(Incident.observed_at))) or datetime.utcnow()


def asset_risk(db: Session, clearance: tuple[str, ...]) -> list[dict]:
    now = horizon(db)
    assets = db.scalars(select(Asset).where(Asset.access_level.in_(clearance))).all()
    incs = db.scalars(select(Incident).where(Incident.access_level.in_(clearance), Incident.provenance != E2E)).all()
    outs = db.execute(select(Intervention.asset_id, InterventionOutcome.outcome_label, InterventionOutcome.observation_end)
                      .join(InterventionOutcome, InterventionOutcome.intervention_id == Intervention.intervention_id)).all()
    events = db.scalars(select(SensorEvent)).all()
    sensor_assets = set(db.scalars(select(SensorFile.asset_id)).all())
    by_asset: dict[str, dict] = defaultdict(lambda: {"score": 0.0, "factors": []})
    for i in incs:
        if i.observed_at >= now - timedelta(days=180):
            w = RISK_WEIGHTS["recent_incident"][i.severity]
            by_asset[i.asset_id]["score"] += w
            by_asset[i.asset_id]["factors"].append({"factor": f"{i.severity} incident {i.incident_id} in last 180 days", "points": w})
        if i.status in ("open", "investigating"):
            by_asset[i.asset_id]["score"] += RISK_WEIGHTS["open_incident"]
            by_asset[i.asset_id]["factors"].append({"factor": f"open incident {i.incident_id}", "points": RISK_WEIGHTS["open_incident"]})
    for aid, label, end in outs:
        if label in NEGATIVE_OUTCOMES and end and end >= now - timedelta(days=365):
            by_asset[aid]["score"] += RISK_WEIGHTS["negative_outcome"]
            by_asset[aid]["factors"].append({"factor": f"{label.replace('_', ' ')} outcome in last 12 months",
                                             "points": RISK_WEIGHTS["negative_outcome"]})
    latest_event: dict[str, SensorEvent] = {}
    for e in events:
        if e.asset_id not in latest_event or e.t_end > latest_event[e.asset_id].t_end:
            latest_event[e.asset_id] = e
    for aid, e in latest_event.items():
        w = RISK_WEIGHTS["sensor_event"][e.severity]
        by_asset[aid]["score"] += w
        by_asset[aid]["factors"].append({"factor": f"sensor event: {e.event_type} ({e.severity})", "points": w})
    out = []
    for a in assets:
        r = by_asset[a.asset_id]
        score = min(100.0, r["score"] * RISK_WEIGHTS["criticality"][a.criticality])
        open_hi = any(i.asset_id == a.asset_id and i.status != "closed" and i.severity in ("high", "critical") for i in incs)
        status = "alert" if (open_hi or score >= 45) else "watch" if score >= 18 else "normal"
        out.append({"asset_id": a.asset_id, "name": a.name, "asset_type": a.asset_type, "line_id": a.line_id,
                    "criticality": a.criticality, "risk_index": round(score, 1), "status": status,
                    "factors": sorted(r["factors"], key=lambda f: -f["points"])[:6],
                    "sensor_monitored": a.asset_id in sensor_assets, "provenance": a.provenance})
    return sorted(out, key=lambda x: -x["risk_index"])


def fleet_summary(db: Session, clearance: tuple[str, ...]) -> dict:
    now = horizon(db)
    incs = db.scalars(select(Incident).where(Incident.access_level.in_(clearance), Incident.provenance != E2E)).all()
    outs = db.execute(select(InterventionOutcome.outcome_label, InterventionOutcome.verification_source)
                      .join(Intervention, Intervention.intervention_id == InterventionOutcome.intervention_id)
                      .join(Incident, Incident.incident_id == Intervention.incident_id)
                      .where(Incident.access_level.in_(clearance), Incident.provenance != E2E)).all()
    risk = asset_risk(db, clearance)
    months: dict[str, Counter] = defaultdict(Counter)
    for i in incs:
        months[i.observed_at.strftime("%Y-%m")][i.severity] += 1
    start = datetime(now.year - 2, now.month, 1)
    series = []
    cur = start
    while cur <= now:
        k = cur.strftime("%Y-%m")
        c = months.get(k, Counter())
        series.append({"month": k, "low": c["low"], "medium": c["medium"], "high": c["high"], "critical": c["critical"],
                       "total": sum(c.values())})
        cur = datetime(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    oc = Counter(o[0] for o in outs)
    closed = [i for i in incs if i.status == "closed"]
    recurrences = sum(1 for i in incs if i.recurrence_of)
    docs_by_inc = set()
    for refs in db.scalars(select(Document.incident_refs).where(Document.access_level.in_(clearance))).all():
        docs_by_inc |= set(refs or [])
    inv_open = db.scalar(select(func.count()).select_from(Investigation).where(Investigation.status.in_(("queued", "running", "awaiting_review")))) or 0
    downtime = sum(i.downtime_hours for i in incs if i.observed_at >= now - timedelta(days=365))
    sensor_assets = len(set(db.scalars(select(SensorFile.asset_id)).all()))
    n_assets = db.scalar(select(func.count()).select_from(Asset)) or 0
    return {
        "data_horizon": now.isoformat(), "provenance": "synthetic",
        "kpis": {
            "assets": n_assets, "assets_alert": sum(r["status"] == "alert" for r in risk),
            "assets_watch": sum(r["status"] == "watch" for r in risk),
            "open_incidents": sum(1 for i in incs if i.status != "closed"),
            "open_investigations": inv_open,
            "incidents_12m": sum(1 for i in incs if i.observed_at >= now - timedelta(days=365)),
            "downtime_hours_12m": round(downtime, 1),
            "recurrence_share": round(recurrences / len(incs), 3) if incs else 0,
            "verified_outcome_share": round(sum(v for k, v in oc.items() if k != "unknown") / max(sum(oc.values()), 1), 3),
        },
        "incidents_by_month": series,
        "outcomes": [{"label": k, "count": oc.get(k, 0)} for k in ("verified_successful", "temporary_improvement", "no_improvement",
                                                                     "recurrence", "worsened", "unknown")],
        "coverage": {
            "assets_with_sensor_data": sensor_assets, "assets_total": n_assets,
            "incidents_with_documents": sum(1 for i in incs if i.incident_id in docs_by_inc), "incidents_total": len(incs),
            "outcomes_with_verification_source": sum(1 for o in outs if o[1] and o[1] != "none"), "outcomes_total": len(outs),
            "incidents_with_confirmed_cause": sum(1 for i in closed if i.confirmed_failure_mode_id), "closed_incidents": len(closed),
        },
        "risk": risk,
        "risk_method": {"weights": RISK_WEIGHTS, "note": "Heuristic attention index, not a failure probability."},
        "recent_incidents": [{"incident_id": i.incident_id, "asset_id": i.asset_id, "title": i.title, "severity": i.severity,
                              "status": i.status, "observed_at": i.observed_at.isoformat()}
                             for i in sorted(incs, key=lambda x: x.observed_at, reverse=True)[:8]],
    }
