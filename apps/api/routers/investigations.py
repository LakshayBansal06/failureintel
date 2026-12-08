from __future__ import annotations

import asyncio
import io
import json
import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from apps.api.deps import Principal, current_user, require
from apps.api.out import EventOut, InvestigationDetail, InvestigationOut
from apps.api.schemas import InvestigationIn, ReviewIn, ScenarioIn
from services.core import audit
from services.core.db import SessionLocal, get_db
from services.core.ids import short_uid
from services.core.models import E2E_PROVENANCE as E2E
from services.core.models import (
    Claim,
    EvidenceLink,
    Incident,
    Investigation,
    InvestigationEvent,
    Review,
    utcnow,
)
from services.investigation.learning import ReviewError, apply_review
from services.investigation.scenarios import compare
from services.investigation.workflow import STATES, run_investigation

router = APIRouter(tags=["investigations"])


def _visible(db: Session, inv_id: str, user: Principal) -> Investigation:
    inv = db.get(Investigation, inv_id)
    if inv is None:
        raise HTTPException(404, "Investigation not found")
    inc = db.get(Incident, inv.incident_id)
    if inc is None or inc.access_level not in user.clearance:
        raise HTTPException(404, "Investigation not found")
    return inv


@router.get("/api/v1/investigations", response_model=list[InvestigationOut])
def list_investigations(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Investigation).join(Incident, Incident.incident_id == Investigation.incident_id)
                      .where(Incident.access_level.in_(user.clearance), Incident.provenance != E2E).order_by(Investigation.created_at.desc())).all()
    return rows


@router.post("/api/v1/investigations", response_model=InvestigationOut, status_code=202)
def start_investigation(body: InvestigationIn, user: Principal = Depends(require("investigation:run")), db: Session = Depends(get_db)):
    inc = db.get(Incident, body.incident_id)
    if inc is None or inc.access_level not in user.clearance:
        raise HTTPException(404, "Incident not found")
    running = db.scalar(select(Investigation).where(Investigation.incident_id == inc.incident_id,
                                                    Investigation.status.in_(("queued", "running"))))
    if running:
        raise HTTPException(409, f"Investigation {running.investigation_id} is already running for this incident")
    inv = Investigation(investigation_id=short_uid("INV"), incident_id=inc.incident_id, user_id=user.user_id, status="queued")
    db.add(inv)
    if inc.status == "open":
        inc.status = "investigating"
    audit.record(db, user.user_id, "investigation.started", "investigation", inv.investigation_id, incident_id=inc.incident_id)
    db.commit()
    threading.Thread(target=run_investigation, args=(inv.investigation_id,), daemon=True, name=f"inv-{inv.investigation_id}").start()
    return inv


@router.get("/api/v1/investigations/{inv_id}", response_model=InvestigationDetail)
def get_investigation(inv_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    inv = _visible(db, inv_id, user)
    reviews = db.scalars(select(Review).where(Review.investigation_id == inv_id).order_by(Review.created_at)).all()
    return InvestigationDetail(**InvestigationOut.model_validate(inv).model_dump(), report=inv.report or {}, state=inv.state or {},
                               reviews=[{"review_id": r.review_id, "decision": r.decision, "reviewer_id": r.reviewer_id,
                                         "actual_failure_mode_id": r.actual_failure_mode_id, "outcome_label": r.outcome_label,
                                         "notes": r.notes, "created_at": r.created_at.isoformat()} for r in reviews],
                               states=STATES)


@router.get("/api/v1/investigations/{inv_id}/events", response_model=list[EventOut])
def list_events(inv_id: str, after: int = 0, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _visible(db, inv_id, user)
    return db.scalars(select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv_id, InvestigationEvent.seq > after)
                      .order_by(InvestigationEvent.seq)).all()


@router.get("/api/v1/investigations/{inv_id}/stream", response_class=StreamingResponse)
async def stream(inv_id: str, request: Request, user: Principal = Depends(current_user)):
    """Server-Sent Events: one `state` event per workflow transition, then `done`."""

    def fetch(after: int):
        db = SessionLocal()
        try:
            inv = _visible(db, inv_id, user)
            evs = db.scalars(select(InvestigationEvent).where(InvestigationEvent.investigation_id == inv_id,
                                                              InvestigationEvent.seq > after).order_by(InvestigationEvent.seq)).all()
            return inv.status, [EventOut.model_validate(e).model_dump(mode="json") for e in evs]
        finally:
            db.close()

    async def gen():
        after = 0
        idle = 0
        while True:
            if await request.is_disconnected():
                return
            status, evs = await run_in_threadpool(fetch, after)
            for e in evs:
                after = e["seq"]
                yield f"id: {e['seq']}\nevent: state\ndata: {json.dumps(e)}\n\n"
            if status in ("awaiting_review", "reviewed", "failed") and not evs:
                idle += 1
                if idle > 2:
                    yield f"event: done\ndata: {json.dumps({'status': status})}\n\n"
                    return
            else:
                idle = 0
            yield ": keep-alive\n\n"
            await asyncio.sleep(0.35)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/v1/investigations/{inv_id}/evidence")
def evidence(inv_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    inv = _visible(db, inv_id, user)
    claims = db.scalars(select(Claim).where(Claim.investigation_id == inv_id)).all()
    links = db.scalars(select(EvidenceLink).where(EvidenceLink.investigation_id == inv_id)).all()
    ev = (inv.state or {}).get("evidence", {})
    return {"investigation_id": inv_id,
            "claims": [{"claim_id": c.claim_id, "hypothesis_id": c.hypothesis_id, "text": c.text, "verdict": c.verdict,
                        "support_score": c.support_score, "evidence_ids": c.evidence_ids} for c in claims],
            "links": [{"evidence_id": e.evidence_id, "claim_id": e.claim_id, "source_type": e.source_type, "source_id": e.source_id,
                       "chunk_id": e.chunk_id, "locator": e.locator, "excerpt": e.excerpt, "relation": e.relation,
                       "verification_status": e.verification_status, "score": e.score, "provenance": e.provenance} for e in links],
            "evidence": [{k: v for k, v in e.items() if k != "text"} | {"excerpt": (e.get("text") or "")[:500]} for e in ev.values()]}


@router.post("/api/v1/investigations/{inv_id}/review")
def review(inv_id: str, body: ReviewIn, user: Principal = Depends(require("investigation:review")), db: Session = Depends(get_db)):
    inv = _visible(db, inv_id, user)
    try:
        r = apply_review(db, inv, user.user_id, body)
    except ReviewError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"review_id": r.review_id, "decision": r.decision, "incident_id": inv.incident_id,
            "retrievable": db.get(Incident, inv.incident_id).retrievable}


@router.get("/api/v1/investigations/{inv_id}/report.json")
def report_json(inv_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    inv = _visible(db, inv_id, user)
    audit.record(db, user.user_id, "report.exported", "investigation", inv_id, format="json")
    db.commit()
    return Response(json.dumps({"investigation_id": inv_id, "report": inv.report, "exported_at": utcnow().isoformat()}, indent=2, default=str),
                    media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{inv_id}.json"'})


@router.get("/api/v1/investigations/{inv_id}/report.pdf")
def report_pdf(inv_id: str, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    inv = _visible(db, inv_id, user)
    if not inv.report:
        raise HTTPException(409, "Report not ready")
    audit.record(db, user.user_id, "report.exported", "investigation", inv_id, format="pdf")
    db.commit()
    return Response(render_pdf(inv.report), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{inv_id}.pdf"'})


def render_pdf(rep: dict) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    ss = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=rep.get("title", "Investigation report"))
    P = lambda t, s="BodyText": Paragraph(escape(str(t)), ss[s])  # noqa: E731
    st = [P(rep["title"], "Heading2"), P(rep["decision_support_notice"], "Italic"), Spacer(1, 4),
          P(f"LLM mode: {rep['llm_mode'].get('label')}. Generated {rep['generated_at']}. Data provenance: synthetic."), Spacer(1, 6)]
    inc = rep["incident_summary"]
    st += [P("Incident summary", "Heading4"),
           P(f"{inc['incident_id']} — {inc['title']} — severity {inc['severity']} — observed {inc['observed_at']}"),
           P("Symptoms: " + ", ".join(inc["symptoms"]))]
    st += [P("Summary", "Heading4"), P(rep.get("narrative") or "—")]
    rows = [["Hypothesis", "Score (uncalibrated)", "Status", "Verified support"]]
    for h in rep["hypotheses"]:
        rows.append([h["label"], f"{h['confidence']['value']:.2f}", h["status"], str(h.get("verified_support", 0))])
    t = Table(rows, colWidths=[75 * mm, 35 * mm, 30 * mm, 30 * mm])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
    st += [P("Ranked hypotheses", "Heading4"), t]
    st += [P("Missing information", "Heading4")] + [P("• " + m) for m in rep["missing_information"]]
    st += [P("Historical interventions", "Heading4")] + [P(f"• {h['incident_id']}: {h['action']} → {h['outcome_display']} "
                                                            f"({h['window_days']} d, {h['verification_source']})") for h in rep["historical_interventions"]]
    st += [P("Contradictions", "Heading4")] + ([P(f"• {c['incident_id']}: {c['source_a']} says {c['value_a']}; {c['source_b']} says {c['value_b']}")
                                                for c in rep["contradictions"]] or [P("None surfaced.")])
    st += [P("Suggested inspections (for qualified review — not approved procedures)", "Heading4")] + [P("• " + s) for s in rep["suggested_inspections"]]
    st += [P("Limitations", "Heading4")] + [P("• " + s) for s in rep["limitations"]]
    doc.build(st)
    return buf.getvalue()


@router.post("/api/v1/scenarios", tags=["scenarios"])
def scenarios(body: ScenarioIn, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return compare(db, body.failure_mode_id, body.action_a, body.action_b, asset_type=body.asset_type,
                   as_of=body.as_of or utcnow(), clearance=user.clearance)
