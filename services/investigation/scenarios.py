"""Cautious counterfactual / scenario analysis (blueprint Section 10).

Descriptive matched comparison of two historical interventions for one failure mode:
  * cases: incidents whose cause was confirmed as the failure mode, visible at `as_of`, treated with action A or B;
  * target outcome: "verified successful" within the recorded observation window;
  * matching: exact strata on severity band (low/medium vs high/critical) × bearing position;
    the stratified difference uses only strata where both actions occur (overlap);
  * sensitivity: bounds obtained by treating unknown outcomes as all-success / all-failure;
  * refusal: fewer than 5 known outcomes in either arm, or overlap < 50 %.
Output is labelled a scenario estimate, never a confirmed causal effect.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core.domain import ACTION_TYPES, FM_BY_ID, NEGATIVE_OUTCOMES
from services.core.models import (
    Asset,
    CauseHypothesis,
    Component,
    Incident,
    Intervention,
    InterventionOutcome,
)

MIN_KNOWN = 5
MIN_OVERLAP = 0.5
LABEL = "Scenario estimate from observational records — not a confirmed causal effect. Human review required."


def compare(db: Session, failure_mode_id: str, action_a: str, action_b: str, *, asset_type: str | None,
            as_of: datetime, clearance: tuple[str, ...]) -> dict:
    if failure_mode_id not in FM_BY_ID or action_a not in ACTION_TYPES or action_b not in ACTION_TYPES:
        return {"status": "refused", "reasons": ["Unknown failure mode or action type"], "label": LABEL}
    if action_a == action_b:
        return {"status": "refused", "reasons": ["Choose two different interventions"], "label": LABEL}
    rows = db.execute(
        select(Incident, Intervention, InterventionOutcome, Asset)
        .join(CauseHypothesis, (CauseHypothesis.incident_id == Incident.incident_id) & (CauseHypothesis.status == "confirmed")
              & (CauseHypothesis.failure_mode_id == failure_mode_id))
        .join(Intervention, Intervention.incident_id == Incident.incident_id)
        .join(InterventionOutcome, InterventionOutcome.intervention_id == Intervention.intervention_id)
        .join(Asset, Asset.asset_id == Incident.asset_id)
        .where(Intervention.action_type.in_([action_a, action_b]), Incident.access_level.in_(clearance),
               Incident.retrievable.is_(True), InterventionOutcome.observation_end <= as_of)
    ).all()
    if asset_type:
        rows = [r for r in rows if r[3].asset_type == asset_type]
    arms: dict[str, list] = {action_a: [], action_b: []}
    for inc, iv, out, asset in rows:
        comp = db.get(Component, inc.component_id) if inc.component_id else None
        arms[iv.action_type].append({
            "incident_id": inc.incident_id, "asset_id": asset.asset_id, "label": out.outcome_label,
            "severity_band": "high" if inc.severity in ("high", "critical") else "low",
            "position": comp.position if comp else "", "load_pct": (inc.operating_context or {}).get("load_pct"),
            "technician": iv.performed_by, "window_days": out.recurrence_window_days,
            "verification_source": out.verification_source})

    def stats(cases):
        known = [c for c in cases if c["label"] != "unknown"]
        succ = sum(1 for c in known if c["label"] == "verified_successful")
        neg = sum(1 for c in known if c["label"] in NEGATIVE_OUTCOMES)
        tmp = sum(1 for c in known if c["label"] == "temporary_improvement")
        unk = len(cases) - len(known)
        n = len(known)
        return {"n": len(cases), "n_known": n, "unknown": unk,
                "success_rate": round(succ / n, 3) if n else None, "negative_rate": round(neg / n, 3) if n else None,
                "temporary_rate": round(tmp / n, 3) if n else None,
                "success_bounds": [round(succ / len(cases), 3) if cases else None, round((succ + unk) / len(cases), 3) if cases else None],
                "high_severity_share": round(sum(c["severity_band"] == "high" for c in cases) / len(cases), 3) if cases else None,
                "mean_load_pct": round(sum(c["load_pct"] or 0 for c in cases) / len(cases), 1) if cases else None,
                "cases": [c["incident_id"] for c in cases]}

    sa, sb = stats(arms[action_a]), stats(arms[action_b])
    strata: dict[tuple, dict[str, list]] = defaultdict(lambda: {action_a: [], action_b: []})
    for act, cases in arms.items():
        for c in cases:
            if c["label"] != "unknown":
                strata[(c["severity_band"], c["position"])][act].append(c)
    both = {k: v for k, v in strata.items() if v[action_a] and v[action_b]}
    n_known_total = sa["n_known"] + sb["n_known"]
    overlap = sum(len(v[action_a]) + len(v[action_b]) for v in both.values()) / n_known_total if n_known_total else 0.0
    reasons = []
    if sa["n_known"] < MIN_KNOWN or sb["n_known"] < MIN_KNOWN:
        reasons.append(f"Too few cases with a known outcome (A: {sa['n_known']}, B: {sb['n_known']}; minimum {MIN_KNOWN} each)")
    if overlap < MIN_OVERLAP:
        reasons.append(f"Insufficient overlap between comparison groups after matching ({overlap:.0%} < {MIN_OVERLAP:.0%})")
    diff = None
    strata_out = []
    if both:
        tot, acc = 0, 0.0
        for k, v in both.items():
            ra = sum(c["label"] == "verified_successful" for c in v[action_a]) / len(v[action_a])
            rb = sum(c["label"] == "verified_successful" for c in v[action_b]) / len(v[action_b])
            w = len(v[action_a]) + len(v[action_b])
            acc += w * (ra - rb)
            tot += w
            strata_out.append({"severity_band": k[0], "position": k[1] or "n/a", "n_a": len(v[action_a]), "n_b": len(v[action_b]),
                               "success_a": round(ra, 3), "success_b": round(rb, 3)})
        diff = round(acc / tot, 3)
    result = {
        "status": "refused" if reasons else "estimate",
        "label": LABEL, "reasons": reasons,
        "failure_mode": {"id": failure_mode_id, "name": FM_BY_ID[failure_mode_id].name},
        "asset_type": asset_type, "as_of": as_of.isoformat(),
        "target_outcome": "Verified successful within the recorded observation window",
        "arms": {"A": {"action": action_a, "label": ACTION_TYPES[action_a], **sa},
                 "B": {"action": action_b, "label": ACTION_TYPES[action_b], **sb}},
        "matching": {"method": "exact strata: severity band × bearing position", "overlap": round(overlap, 3), "strata": strata_out},
        "confounders": ["Incident severity (technicians escalate actions on severe cases)", "Technician judgement and role",
                        "Operating load and speed", "Time since last lubrication", "Asset criticality and age",
                        "Unrecorded installation quality"],
        "sensitivity": {"unknown_outcomes_as_success_vs_failure": {"A": sa["success_bounds"], "B": sb["success_bounds"]},
                        "note": "Bounds show how the success rate moves if every unknown outcome was a success or a failure."},
    }
    if not reasons:
        result["stratified_success_difference_A_minus_B"] = diff
    return result
