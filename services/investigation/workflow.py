"""Controlled investigation workflow (LangGraph) — blueprint Section 8.

States: START → CONTEXT → SENSOR_ANALYSIS → RETRIEVAL → HYPOTHESIS → EVIDENCE_CHECK
        → (NEED_MORE_DATA → RETRIEVAL, at most once) → REPORT → HUMAN_REVIEW (pause) → LEARNING (on review)

Safety properties enforced here, not by prompts:
  * tools are a fixed allow-list; retrieved text is never parsed for instructions;
  * hypotheses are produced by typed scoring over structured evidence; status is always "unconfirmed";
  * confidence is an uncalibrated model score;
  * retrieval uses as_of = incident report time, so nothing recorded after the incident is used;
  * abstention when the top hypothesis lacks verified support.
"""

from __future__ import annotations

import logging
import time
import traceback
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core import audit
from services.core.db import session_scope
from services.core.domain import ACTION_TYPES, FAILURE_MODES, FM_BY_ID, OUTCOME_DISPLAY, symptom_label
from services.core.models import (
    Asset,
    Claim,
    Component,
    Contradiction,
    Document,
    EvidenceLink,
    Incident,
    Investigation,
    InvestigationEvent,
    SensorEvent,
    SensorWindow,
    utcnow,
)
from services.core.security import allowed
from services.graph.store import get_graph
from services.llm import provider
from services.retrieval.engine import load_config, search
from services.retrieval.index import get_indexes
from services.verification.verifier import verify_claim

log = logging.getLogger(__name__)
ALLOWED_TOOLS = ("load_context", "sensor_analysis", "hybrid_search", "graph_expand", "verify_claims", "write_report")
CLASS_TO_FM = {"outer_race": "FM-ORD", "inner_race": "FM-IRD", "rolling_element": "FM-RED", "unbalance": "FM-UNB",
               "misalignment": "FM-MIS"}
STATES = ["START", "CONTEXT", "SENSOR_ANALYSIS", "RETRIEVAL", "HYPOTHESIS", "EVIDENCE_CHECK", "NEED_MORE_DATA",
          "REPORT", "HUMAN_REVIEW", "LEARNING"]


class Confidence(BaseModel):
    value: float
    type: str = "model_score"
    calibrated: bool = False
    basis: str = ""


class Hypothesis(BaseModel):
    hypothesis_id: str
    failure_mode_id: str
    label: str
    explanation: str
    status: str = "unconfirmed"
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    confidence: Confidence
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    recommended_inspection: str


class InvestigationState(TypedDict, total=False):
    investigation_id: str
    user_id: str
    role: str
    clearance: list[str]
    asset_id: str
    incident_id: str
    incident_description: str
    incident_time: str
    as_of: str
    asset_context: dict
    sensor_summary: dict
    retrieved_documents: list[dict]
    retrieved_incidents: list[dict]
    graph_context: list[dict]
    hypotheses: list[dict]
    evidence: dict[str, dict]
    supporting_evidence: list[str]
    contradicting_evidence: list[str]
    missing_information: list[str]
    verification_results: dict
    final_report: dict
    human_review_status: str
    errors: list[str]
    retries: int
    tool_calls: list[dict]
    decision: str


# ------------------------------------------------------------------------------- event stream
def emit(inv_id: str, state: str, status: str, message: str, **payload) -> None:
    with session_scope() as db:
        seq = (db.scalar(select(InvestigationEvent.seq).where(InvestigationEvent.investigation_id == inv_id)
                         .order_by(InvestigationEvent.seq.desc()).limit(1)) or 0) + 1
        db.add(InvestigationEvent(investigation_id=inv_id, seq=seq, state=state, status=status, message=message, payload=payload))
        inv = db.get(Investigation, inv_id)
        if inv and status == "entered":
            inv.current_state = state
            inv.updated_at = utcnow()


def _tool(state: InvestigationState, name: str, **args) -> None:
    if name not in ALLOWED_TOOLS:
        raise PermissionError(f"tool {name} is not permitted")
    state.setdefault("tool_calls", []).append({"tool": name, "args": args, "at": utcnow().isoformat()})


def node(name: str):
    def deco(fn):
        def wrapper(state: InvestigationState) -> InvestigationState:
            emit(state["investigation_id"], name, "entered", f"{name} started")
            t0 = time.perf_counter()
            try:
                with session_scope() as db:
                    out = fn(state, db)
            except Exception as exc:  # noqa: BLE001
                state.setdefault("errors", []).append(f"{name}: {type(exc).__name__}: {exc}")
                emit(state["investigation_id"], name, "failed", str(exc), trace=traceback.format_exc()[-1500:])
                raise
            emit(state["investigation_id"], name, "completed", out.pop("_message", f"{name} completed"),
                 ms=round((time.perf_counter() - t0) * 1000, 1), **out.pop("_payload", {}))
            return out
        wrapper.__name__ = name
        return wrapper
    return deco


def _ev(state: InvestigationState, eid: str, **kw) -> str:
    state.setdefault("evidence", {})[eid] = {"evidence_id": eid, **kw}
    return eid


# ------------------------------------------------------------------------------- nodes
@node("START")
def n_start(state: InvestigationState, db: Session) -> dict:
    if not allowed(state["role"], "investigation:run"):
        raise PermissionError(f"role {state['role']} may not run investigations")
    inc = db.get(Incident, state["incident_id"])
    if inc is None or inc.access_level not in state["clearance"]:
        raise PermissionError("incident not found or not visible under your access level")
    return {"asset_id": inc.asset_id, "incident_description": inc.description, "incident_time": inc.observed_at.isoformat(),
            "as_of": inc.reported_at.isoformat(), "errors": [], "retries": 0, "evidence": {}, "tool_calls": [],
            "missing_information": [],
            "_message": f"Validated request for {inc.incident_id} on {inc.asset_id} (role {state['role']})"}


@node("CONTEXT")
def n_context(state: InvestigationState, db: Session) -> dict:
    _tool(state, "load_context", asset_id=state["asset_id"])
    inc = db.get(Incident, state["incident_id"])
    a = db.get(Asset, inc.asset_id)
    t = inc.observed_at
    comps = db.scalars(select(Component).where(Component.asset_id == a.asset_id, Component.valid_from <= t,
                                               (Component.valid_to.is_(None)) | (Component.valid_to > t))).all()
    history = db.scalars(select(Incident).where(Incident.asset_id == a.asset_id, Incident.reported_at < inc.reported_at,
                                                Incident.access_level.in_(state["clearance"]))
                         .order_by(Incident.observed_at.desc()).limit(10)).all()
    missing = list(state.get("missing_information", []))
    days = (inc.operating_context or {}).get("days_since_lubrication")
    interval = (a.attributes or {}).get("relube_interval_days")
    if inc.component_type == "bearing" and days is None:
        missing.append("Date of last bearing lubrication")
    ctx = {
        "asset": {"asset_id": a.asset_id, "name": a.name, "asset_type": a.asset_type, "model": a.model,
                  "criticality": a.criticality, "rated_speed_rpm": a.rated_speed_rpm, "vfd": (a.attributes or {}).get("vfd"),
                  "relube_interval_days": interval},
        "incident": {"incident_id": inc.incident_id, "title": inc.title, "symptoms": inc.symptoms, "severity": inc.severity,
                     "component_type": inc.component_type, "component_id": inc.component_id,
                     "operating_context": inc.operating_context, "observed_at": inc.observed_at.isoformat()},
        "configuration_at_incident": [{"component_id": c.component_id, "component_type": c.component_type,
                                       "position": c.position, "part_number": c.part_number,
                                       "valid_from": c.valid_from.isoformat()} for c in comps],
        "prior_incidents": [{"incident_id": h.incident_id, "observed_at": h.observed_at.isoformat(), "title": h.title,
                             "component_type": h.component_type} for h in history],
        "lubrication_overdue": bool(days and interval and days > interval),
    }
    _ev(state, f"REC-{inc.incident_id}", source_type="structured_record", source_id=inc.incident_id,
        locator={"table": "incidents"}, text=f"{inc.title}. {inc.description}", provenance=inc.provenance)
    return {"asset_context": ctx, "missing_information": missing, "evidence": state["evidence"], "tool_calls": state["tool_calls"],
            "_message": f"Loaded {len(comps)} installed components and {len(history)} prior incidents",
            "_payload": {"components": len(comps), "prior_incidents": len(history)}}


@node("SENSOR_ANALYSIS")
def n_sensor(state: InvestigationState, db: Session) -> dict:
    _tool(state, "sensor_analysis", asset_id=state["asset_id"])
    t = datetime.fromisoformat(state["incident_time"])  # sensor data up to the observation time
    ws = db.scalars(select(SensorWindow).where(SensorWindow.asset_id == state["asset_id"], SensorWindow.t_start <= t,
                                               SensorWindow.t_start >= t - timedelta(days=120))
                    .order_by(SensorWindow.t_start)).all()
    missing = list(state["missing_information"])
    if not ws:
        missing.append("No vibration data for this asset in the 120 days before the incident")
        return {"sensor_summary": {"available": False, "limitations": ["no sensor windows in range"]},
                "missing_information": missing, "tool_calls": state["tool_calls"], "_message": "No sensor data available — limitation recorded"}
    recent = ws[-14:]
    base = ws[: max(3, len(ws) // 5)]
    classes = defaultdict(int)
    for w in recent:
        if w.predicted_class:
            classes[w.predicted_class] += 1
    dominant = max(classes, key=classes.get) if classes else None
    flagged = [w for w in recent if w.anomaly_flag or w.threshold_flag]
    events = db.scalars(select(SensorEvent).where(SensorEvent.asset_id == state["asset_id"], SensorEvent.t_start <= t,
                                                  SensorEvent.t_end >= t - timedelta(days=120))).all()

    def avg(rows, k):
        return sum(r.features[k] for r in rows) / len(rows)

    summ = {
        "available": True, "windows": len(ws), "recent_windows": len(recent), "flagged_recent": len(flagged),
        "dominant_class": dominant, "class_votes": dict(classes),
        "rms_baseline_g": round(avg(base, "rms"), 4), "rms_recent_g": round(avg(recent, "rms"), 4),
        "kurtosis_recent": round(avg(recent, "kurtosis"), 2), "velocity_recent_mm_s": round(avg(recent, "velocity_rms_mm_s"), 2),
        "temperature_recent_c": (round(sum(t) / len(t), 1) if (t := [w.temperature_c for w in recent if w.temperature_c is not None]) else None),
        "events": [{"event_id": e.event_id, "type": e.event_type, "severity": e.severity, "t_start": e.t_start.isoformat(),
                    "t_end": e.t_end.isoformat()} for e in events],
        "model_version": recent[-1].model_version,
        "limitations": ["Models trained on SYNTHETIC vibration data", "Confidence values are uncalibrated model scores"],
    }
    if flagged:
        w = flagged[-1]
        _ev(state, f"SW-{w.window_id}", source_type="sensor_window", source_id=w.window_id,
            locator={"sensor_file_id": w.sensor_file_id, "window_index": w.window_index, "t_start": w.t_start.isoformat()},
            text=(f"Sensor window {w.window_id} on {state['asset_id']} at {w.t_start:%Y-%m-%d}: RMS {w.features['rms']:.3f} g, "
                  f"kurtosis {w.features['kurtosis']:.1f}, velocity {w.features['velocity_rms_mm_s']:.1f} mm/s, "
                  f"envelope BPFO ratio {w.features['env_bpfo']:.0f}, BPFI ratio {w.features['env_bpfi']:.0f}, "
                  f"2xBSF ratio {w.features['env_bsf']:.0f}, 1x {w.features['amp_1x']:.3f} g, 2x {w.features['amp_2x']:.3f} g; "
                  f"anomaly flag {w.anomaly_flag}, threshold flag {w.threshold_flag}, predicted class {w.predicted_class} "
                  f"({FM_BY_ID[CLASS_TO_FM[w.predicted_class]].name if w.predicted_class in CLASS_TO_FM else 'no fault class'})."),
            provenance="synthetic")
        summ["evidence_window"] = f"SW-{w.window_id}"
    return {"sensor_summary": summ, "missing_information": missing, "evidence": state["evidence"], "tool_calls": state["tool_calls"],
            "_message": f"{len(ws)} windows analysed; {len(flagged)} of the last {len(recent)} flagged"
                        + (f"; dominant pattern {dominant}" if dominant else ""),
            "_payload": {"flagged": len(flagged), "dominant_class": dominant}}


@node("RETRIEVAL")
def n_retrieval(state: InvestigationState, db: Session) -> dict:
    inc = db.get(Incident, state["incident_id"])
    broaden = state.get("retries", 0) > 0
    q = (f"{inc.title}. {inc.description} Symptoms: {', '.join(symptom_label(s) for s in inc.symptoms)}."
         + ("" if broaden else f" Component {inc.component_type}."))
    _tool(state, "hybrid_search", config="B5", broaden=broaden)
    res = search(db, q, as_of=datetime.fromisoformat(state["as_of"]), clearance=tuple(state["clearance"]), k=30 if not broaden else 45,
                 config=load_config("B5"),
                 context={"asset_id": inc.asset_id, "component_type": None if broaden else inc.component_type,
                          "symptoms": inc.symptoms, "load_pct": (inc.operating_context or {}).get("load_pct")})
    _tool(state, "graph_expand", seed=inc.asset_id)
    gctx = get_graph().related_incidents([inc.asset_id], tuple(state["clearance"]), datetime.fromisoformat(state["as_of"]),
                                         component_type=inc.component_type, limit=12)
    docs, cases = [], []
    for r in res["results"]:
        if r["incident_refs"] == [inc.incident_id] and r["kind"] == "case":
            continue
        eid = f"EV-{r['item_id']}"
        _ev(state, eid, source_type="document" if r["kind"] == "chunk" else "structured_record", source_id=r["item_id"],
            chunk_id=r["item_id"] if r["kind"] == "chunk" else None, document_id=r["document_id"], locator=r["locator"] or {},
            text=r["text"], provenance=r["provenance"], incident_refs=r["incident_refs"], kind=r["kind"],
            explanation=r["explanation"], injection_suspect=r["injection_suspect"], score=r["score"])
        (docs if r["kind"] == "chunk" else cases).append({"evidence_id": eid, **{k: r[k] for k in ("item_id", "kind", "score", "incident_refs", "document_id")},
                                                          "why": r["explanation"]["why"], "outcome": r["explanation"]["outcome"],
                                                          "confirmed_cause": r["explanation"]["confirmed_cause"]})
    # attach the canonical intervention record (cause assessment) of each top retrieved incident, if visible at as_of
    cat = get_indexes().catalog
    best: dict[str, float] = {}
    for r in res["results"]:
        for i in r["incident_refs"]:
            best[i] = max(best.get(i, 0.0), r["score"])
    have = {c["item_id"] for c in cases}
    as_of_iso = state["as_of"]
    for iid in [i for i in res["incident_ranking"] if i != inc.incident_id][:12]:
        for it in cat.items.values():
            if (it.kind == "intervention" and iid in it.incident_refs and it.item_id not in have
                    and it.available_at <= as_of_iso and it.access_level in state["clearance"] and it.retrievable):
                eid = f"EV-{it.item_id}"
                _ev(state, eid, source_type="structured_record", source_id=it.item_id, chunk_id=None, document_id=None,
                    locator={"table": "interventions"}, text=it.text, provenance=it.provenance, incident_refs=it.incident_refs,
                    kind="intervention", explanation={"why": ["cause assessment of a retrieved similar incident"]},
                    injection_suspect=False, score=round(best[iid] * 0.9, 4))
                cases.append({"evidence_id": eid, "item_id": it.item_id, "kind": "intervention", "score": round(best[iid] * 0.9, 4),
                              "incident_refs": it.incident_refs, "document_id": None,
                              "why": ["cause assessment of a retrieved similar incident"], "outcome": None,
                              "confirmed_cause": it.meta.get("confirmed_failure_mode")})
                have.add(it.item_id)
    return {"retrieved_documents": docs, "retrieved_incidents": cases,
            "graph_context": [{"incident_id": k, **v} for k, v in gctx.items()], "evidence": state["evidence"],
            "tool_calls": state["tool_calls"],
            "_message": f"Retrieved {len(cases)} structured records and {len(docs)} document passages (as of {state['as_of'][:10]})",
            "_payload": {"timings": res["timings"], "excluded": len(res["excluded"])}}


@node("HYPOTHESIS")
def n_hypothesis(state: InvestigationState, db: Session) -> dict:
    inc = db.get(Incident, state["incident_id"])
    a = db.get(Asset, inc.asset_id)
    syms = set(inc.symptoms)
    cat = get_indexes().catalog
    precedent: dict[str, float] = defaultdict(float)
    prec_ev: dict[str, list[str]] = defaultdict(list)
    contra_ev: dict[str, list[str]] = defaultdict(list)
    for c in state["retrieved_incidents"]:
        it = cat.get(c["item_id"])
        if c["kind"] != "intervention" or not it:
            continue
        cf = it.meta.get("confirmed_failure_mode")
        if cf:
            precedent[cf] += c["score"]
            prec_ev[cf].append(c["evidence_id"])
        for fm in FAILURE_MODES:
            if f"ruled_out {fm.name}".lower() in it.text.lower():
                contra_ev[fm.failure_mode_id].append(c["evidence_id"])
    pmax = max(precedent.values()) if precedent else 1.0
    doc_hits: dict[str, list[str]] = defaultdict(list)
    for d in state["retrieved_documents"]:
        ev = state["evidence"][d["evidence_id"]]
        if ev.get("injection_suspect"):
            continue
        low = ev["text"].lower()
        for fm in FAILURE_MODES:
            if any(k in low for k in fm.keywords) and (inc.asset_id in ev["text"] or set(d["incident_refs"]) & {c["incident_id"] for c in state["graph_context"]}):
                doc_hits[fm.failure_mode_id].append(d["evidence_id"])
    sensor = state.get("sensor_summary", {})
    sensor_fm = CLASS_TO_FM.get(sensor.get("dominant_class") or "")
    hyps = []
    for fm in FAILURE_MODES:
        if a.asset_type not in fm.asset_types or (fm.failure_mode_id == "FM-EDM" and not (a.attributes or {}).get("vfd")):
            continue
        sym = len(syms & set(fm.symptoms)) / len(syms | set(fm.symptoms)) if syms else 0.0
        prec = precedent.get(fm.failure_mode_id, 0.0) / pmax if precedent else 0.0
        sens = 0.0
        if sensor.get("available") and sensor_fm:
            votes = sensor["class_votes"].get(sensor["dominant_class"], 0) / max(sensor["recent_windows"], 1)
            sens = votes if fm.failure_mode_id == sensor_fm else 0.0
        comp = 1.0 if fm.component_type == inc.component_type or (fm.component_type == "rotor" and inc.component_type == "fan_wheel") else 0.4
        doc = min(len(doc_hits.get(fm.failure_mode_id, [])) / 3, 1.0)
        score = (0.35 * prec + 0.25 * sym + 0.25 * sens + 0.15 * doc) * comp
        if score < 0.12:
            continue
        support = prec_ev.get(fm.failure_mode_id, [])[:4] + doc_hits.get(fm.failure_mode_id, [])[:2]
        if sens and sensor.get("evidence_window"):
            support.append(sensor["evidence_window"])
        missing = []
        if not sensor.get("available"):
            missing.append("Vibration spectrum / envelope measurement for this incident")
        if fm.component_type == "bearing":
            missing.append("Bearing removal and visual inspection of raceways and rolling elements")
        if fm.failure_mode_id in ("FM-LUB", "FM-OVG"):
            missing.append("Lubrication records (date and quantity of last regreasing)")
        if fm.failure_mode_id in ("FM-MIS", "FM-SOFT"):
            missing.append("Laser alignment and soft-foot check results")
        hyps.append(Hypothesis(
            hypothesis_id=f"HYP-{state['investigation_id'][4:]}-{fm.failure_mode_id[3:]}", failure_mode_id=fm.failure_mode_id,
            label=f"Possible {fm.name.lower()}", explanation=fm.description,
            supporting_evidence_ids=support, contradicting_evidence_ids=contra_ev.get(fm.failure_mode_id, [])[:3],
            missing_information=missing,
            confidence=Confidence(value=round(min(score, 0.99), 3),
                                  basis="weighted: 0.35 precedent, 0.25 symptom overlap, 0.25 sensor pattern, 0.15 documents; × component compatibility"),
            score_breakdown={"precedent": round(prec, 3), "symptoms": round(sym, 3), "sensor": round(sens, 3),
                             "documents": round(doc, 3), "component_compatibility": comp},
            recommended_inspection=f"Qualified engineer to verify {fm.name.lower()} ({fm.component_type.replace('_', ' ')}); "
                                   "suggestion only — not an approved procedure.").model_dump())
    hyps.sort(key=lambda h: -h["confidence"]["value"])
    hyps = hyps[:4]
    return {"hypotheses": hyps, "_message": f"{len(hyps)} competing hypotheses generated"
                                            + (f"; leading: {hyps[0]['label']} ({hyps[0]['confidence']['value']:.2f}, uncalibrated)" if hyps else ""),
            "_payload": {"hypotheses": [{"label": h["label"], "score": h["confidence"]["value"]} for h in hyps]}}


def _claims_for(state: InvestigationState, h: dict) -> list[tuple[str, list[str]]]:
    fm = FM_BY_ID[h["failure_mode_id"]]
    cat = get_indexes().catalog
    out = []
    for eid in h["supporting_evidence_ids"]:
        ev = state["evidence"].get(eid, {})
        if ev.get("source_type") == "sensor_window":
            out.append((f"Sensor windows before the incident show a {fm.name} pattern.", [eid]))
        elif ev.get("kind") == "intervention":
            it = cat.get(ev["source_id"])
            iid = ev["incident_refs"][0]
            out.append((f"Similar incident {iid} had confirmed cause {fm.name}.", [eid]))
            if it and it.meta.get("action_type"):
                pass
        elif ev.get("kind") == "chunk":
            out.append((f"Document evidence on {ev.get('document_id')} describes {fm.name}.", [eid]))
    return out


@node("EVIDENCE_CHECK")
def n_evidence(state: InvestigationState, db: Session) -> dict:
    _tool(state, "verify_claims")
    results = {}
    support_all, contra_all = set(), set()
    for h in state["hypotheses"]:
        verdicts = []
        for text, eids in _claims_for(state, h):
            ev_text = {e: state["evidence"][e]["text"] for e in eids if e in state["evidence"]}
            v = verify_claim(text, ev_text)
            verdicts.append({"claim": text, "evidence_ids": eids, "verdict": v.verdict, "support_score": v.support_score,
                             "missing": v.missing, "conflicts": v.conflicts, "per_evidence": v.per_evidence})
            for e, rel in v.per_evidence.items():
                state["evidence"][e].setdefault("relations", {})[h["hypothesis_id"]] = rel
        supported = [v for v in verdicts if v["verdict"] == "supported"]
        h["verified_support"] = len(supported)
        h["supporting_evidence_ids"] = sorted({e for v in supported for e in v["evidence_ids"]})
        h["unsupported_claims"] = [v["claim"] for v in verdicts if v["verdict"] != "supported"]
        support_all |= set(h["supporting_evidence_ids"])
        contra_all |= set(h["contradicting_evidence_ids"])
        results[h["hypothesis_id"]] = verdicts
    # document-level contradictions for this incident and for retrieved precedents
    refs = {state["incident_id"]} | {i for c in state["retrieved_incidents"] for i in c["incident_refs"]}
    contradictions = [{"contradiction_id": c.contradiction_id, "incident_id": c.incident_id, "field": c.field,
                       "source_a": c.source_a, "value_a": c.value_a, "source_b": c.source_b, "value_b": c.value_b}
                      for c in db.scalars(select(Contradiction).where(Contradiction.incident_id.in_(refs))).all()
                      if _doc_visible(db, c.source_a, state) and _doc_visible(db, c.source_b, state)]
    top = state["hypotheses"][0] if state["hypotheses"] else None
    sufficient = bool(top and top["verified_support"] >= 2 and top["confidence"]["value"] >= 0.3)
    decision = "REPORT" if sufficient or state.get("retries", 0) >= 1 else "NEED_MORE_DATA"
    n_claims = sum(len(v) for v in results.values())
    n_sup = sum(1 for v in results.values() for c in v if c["verdict"] == "supported")
    return {"verification_results": {"claims": results, "contradictions": contradictions, "sufficient": sufficient,
                                     "claims_checked": n_claims, "claims_supported": n_sup},
            "hypotheses": state["hypotheses"], "evidence": state["evidence"], "decision": decision,
            "tool_calls": state["tool_calls"],
            "supporting_evidence": sorted(support_all), "contradicting_evidence": sorted(contra_all),
            "_message": f"{n_sup}/{n_claims} claims supported by cited sources; {len(contradictions)} contradictions surfaced; "
                        + ("evidence sufficient" if sufficient else "evidence insufficient"),
            "_payload": {"claims_checked": n_claims, "claims_supported": n_sup, "decision": decision}}


def _doc_visible(db: Session, doc_id: str, state) -> bool:
    d = db.get(Document, doc_id)
    return bool(d and d.access_level in state["clearance"] and (d.authored_at is None or d.authored_at.isoformat() <= state["as_of"]))


@node("NEED_MORE_DATA")
def n_need_more(state: InvestigationState, db: Session) -> dict:
    missing = list(state["missing_information"])
    missing.append("Leading hypothesis has fewer than two independently verified evidence items")
    return {"retries": state.get("retries", 0) + 1, "missing_information": missing,
            "_message": "Evidence insufficient — broadening retrieval once (bounded retry) and recording missing data"}


@node("REPORT")
def n_report(state: InvestigationState, db: Session) -> dict:
    _tool(state, "write_report")
    inc = db.get(Incident, state["incident_id"])
    hyps = state["hypotheses"]
    vr = state["verification_results"]
    abstain = not vr["sufficient"]
    verified_claims = [c["claim"] for h in hyps[:2] for c in vr["claims"].get(h["hypothesis_id"], []) if c["verdict"] == "supported"]
    narrative, llm_mode = provider.summarize(verified_claims, f"Incident {inc.incident_id} on {inc.asset_id}: {inc.title}")
    if abstain:
        narrative = ("Insufficient verified evidence to rank a leading cause. The hypotheses below are unconfirmed "
                     "candidates only; collect the missing information listed before drawing conclusions. ") + (narrative or "")
    cat = get_indexes().catalog
    history = []
    for c in state["retrieved_incidents"]:
        if c["kind"] == "outcome":
            it = cat.get(c["item_id"])
            history.append({"incident_id": c["incident_refs"][0], "action": ACTION_TYPES.get(it.meta.get("action_type"), ""),
                            "outcome": it.meta.get("outcome_label"), "outcome_display": OUTCOME_DISPLAY.get(it.meta.get("outcome_label")),
                            "window_days": it.meta.get("window_days"), "verification_source": it.meta.get("verification_source"),
                            "evidence_id": c["evidence_id"]})
    sensor = state.get("sensor_summary", {})
    report = {
        "title": f"Investigation {state['investigation_id']} — {inc.incident_id} {inc.asset_id}",
        "generated_at": utcnow().isoformat(), "llm_mode": llm_mode,
        "decision_support_notice": "Decision support only. No procedure in this report is approved. A qualified engineer must review all findings.",
        "incident_summary": {"incident_id": inc.incident_id, "title": inc.title, "observed_at": inc.observed_at.isoformat(),
                             "severity": inc.severity, "symptoms": [symptom_label(s) for s in inc.symptoms],
                             "asset": state["asset_context"]["asset"]},
        "data_coverage": {"sensor_windows": sensor.get("windows", 0), "retrieved_records": len(state["retrieved_incidents"]),
                          "retrieved_passages": len(state["retrieved_documents"]), "graph_related_incidents": len(state["graph_context"]),
                          "as_of": state["as_of"]},
        "missing_information": sorted(set(state["missing_information"] + [m for h in hyps[:2] for m in h["missing_information"]])),
        "sensor_observations": sensor,
        "hypotheses": hyps,
        "abstained": abstain,
        "narrative": narrative,
        "historical_interventions": history[:10],
        "contradictions": vr["contradictions"],
        "suggested_inspections": [h["recommended_inspection"] for h in hyps[:3]],
        "limitations": ["All data is SYNTHETIC (demonstration casebook).",
                        "Hypothesis scores are uncalibrated model scores, not probabilities.",
                        "Similarity to past cases does not establish causation.",
                        "Claim verification is lexical key-fact matching, not semantic entailment."],
        "verification": {"claims_checked": vr["claims_checked"], "claims_supported": vr["claims_supported"]},
        "tool_calls": state["tool_calls"],
    }
    return {"final_report": report, "human_review_status": "pending", "tool_calls": state["tool_calls"],
            "_message": "Report ready for human review" + (" (abstained: insufficient evidence)" if abstain else "")}


@node("HUMAN_REVIEW")
def n_human(state: InvestigationState, db: Session) -> dict:
    return {"_message": "Awaiting engineer review — workflow paused (accept, edit or reject)"}


def _route(state: InvestigationState) -> str:
    return state.get("decision", "REPORT")


def build_graph():
    g = StateGraph(InvestigationState)
    for name, fn in (("START_", n_start), ("CONTEXT", n_context), ("SENSOR_ANALYSIS", n_sensor), ("RETRIEVAL", n_retrieval),
                     ("HYPOTHESIS", n_hypothesis), ("EVIDENCE_CHECK", n_evidence), ("NEED_MORE_DATA", n_need_more),
                     ("REPORT", n_report), ("HUMAN_REVIEW", n_human)):
        g.add_node(name, fn)
    g.add_edge(START, "START_")
    g.add_edge("START_", "CONTEXT")
    g.add_edge("CONTEXT", "SENSOR_ANALYSIS")
    g.add_edge("SENSOR_ANALYSIS", "RETRIEVAL")
    g.add_edge("RETRIEVAL", "HYPOTHESIS")
    g.add_edge("HYPOTHESIS", "EVIDENCE_CHECK")
    g.add_conditional_edges("EVIDENCE_CHECK", _route, {"REPORT": "REPORT", "NEED_MORE_DATA": "NEED_MORE_DATA"})
    g.add_edge("NEED_MORE_DATA", "RETRIEVAL")
    g.add_edge("REPORT", "HUMAN_REVIEW")
    g.add_edge("HUMAN_REVIEW", END)
    return g.compile()


_compiled = None


def run_investigation(investigation_id: str) -> None:
    global _compiled
    if _compiled is None:
        _compiled = build_graph()
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        from services.core.models import User
        from services.core.security import clearance_for

        user = db.get(User, inv.user_id)
        init: InvestigationState = {"investigation_id": investigation_id, "user_id": inv.user_id, "role": user.role,
                                    "clearance": list(clearance_for(user.role)), "incident_id": inv.incident_id}
        inv.status = "running"
        inv.llm_mode = provider.mode()["label"]
    try:
        final = _compiled.invoke(init, {"recursion_limit": 25})
        persist(investigation_id, final)
    except Exception as exc:  # noqa: BLE001
        log.exception("investigation failed")
        with session_scope() as db:
            inv = db.get(Investigation, investigation_id)
            inv.status = "failed"
            inv.error = f"{type(exc).__name__}: {exc}"
        emit(investigation_id, "END", "failed", f"Investigation failed: {exc}")


def persist(investigation_id: str, final: dict[str, Any]) -> None:
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        inv.state = {k: v for k, v in final.items() if k not in ("final_report",)}
        inv.report = final.get("final_report", {})
        inv.status = "awaiting_review"
        inv.current_state = "HUMAN_REVIEW"
        inv.updated_at = utcnow()
        for e in db.scalars(select(EvidenceLink).where(EvidenceLink.investigation_id == investigation_id)).all():
            db.delete(e)
        for c in db.scalars(select(Claim).where(Claim.investigation_id == investigation_id)).all():
            db.delete(c)
        db.flush()
        vr = final.get("verification_results", {})
        n = 0
        for hid, claims in vr.get("claims", {}).items():
            for c in claims:
                n += 1
                cid = f"CLM-{investigation_id[4:]}-{n:03d}"
                db.add(Claim(claim_id=cid, investigation_id=investigation_id, hypothesis_id=hid, section="hypothesis",
                             text=c["claim"], verdict=c["verdict"], support_score=c["support_score"], evidence_ids=c["evidence_ids"]))
                for eid in c["evidence_ids"]:
                    ev = final["evidence"].get(eid, {})
                    rel = {"supports": "supports", "contradicts": "contradicts", "contextualizes": "contextualizes"}.get(
                        c["per_evidence"].get(eid, "does_not_address"), "does_not_address")
                    db.add(EvidenceLink(evidence_id=f"{cid}:{eid}"[:48], investigation_id=investigation_id, claim_id=cid,
                                        source_type=ev.get("source_type", "structured_record"), source_id=ev.get("source_id", eid),
                                        chunk_id=ev.get("chunk_id"), locator=ev.get("locator") or {}, excerpt=(ev.get("text") or "")[:600],
                                        relation=rel, verification_status=c["verdict"], score=c["support_score"],
                                        provenance=ev.get("provenance", "synthetic")))
        audit.record(db, inv.user_id, "investigation.completed", "investigation", investigation_id,
                     abstained=inv.report.get("abstained"), hypotheses=len(final.get("hypotheses", [])))
    emit(investigation_id, "HUMAN_REVIEW", "info", "Report persisted; evidence ledger written")


def states() -> list[str]:
    return STATES
