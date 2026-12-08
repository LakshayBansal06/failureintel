"""Evidence-only question answering (offline deterministic mode).

The answerer drafts claims exclusively from retrieved evidence items, citing them by ID. The verifier then
checks each claim against its citations; unsupported claims are removed and, if nothing verifiable remains
(or the question asks to confirm a cause that no evidence confirms), the system abstains.
When an LLM provider is configured, `llm_narrative` may rephrase the *verified* claims; it never adds facts.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from sqlalchemy.orm import Session

from services.core.domain import ACTION_TYPES, FM_BY_ID, NEGATIVE_OUTCOMES, OUTCOME_DISPLAY, symptom_label
from services.core.models import Incident
from services.investigation.scope import (
    analytics_note,
    fleet_claims,
    history_claims,
    scope_refusal,
    wants_fleet,
    wants_history,
)
from services.retrieval.engine import RetrievalConfig, search
from services.retrieval.index import get_indexes
from services.verification.verifier import verify_claim

CAUSE_RX = re.compile(r"(Suspected|Confirmed) cause:\s*([A-Za-z \-()/]+?)\.", re.I)


def _fm_by_name(name: str) -> str | None:
    n = name.strip().lower()
    return next((f.failure_mode_id for f in FM_BY_ID.values() if f.name.lower() == n), None)


def draft_claims(db: Session, pq: dict, results: list[dict]) -> list[dict]:
    cat = get_indexes().catalog
    intent = pq["intent"]
    claims: list[dict] = []

    def add(text: str, ev: list[str], kind: str = "fact"):
        if text not in {c["text"] for c in claims}:
            claims.append({"text": text, "evidence_ids": ev, "kind": kind})

    by_inc: dict[str, list[dict]] = {}
    for r in results:
        for i in r["incident_refs"]:
            by_inc.setdefault(i, []).append(r)
    targets = pq["incident_ids"] or []

    if intent in ("lookup",) or (targets and intent == "investigate"):
        for iid in targets:
            for r in by_inc.get(iid, []):
                it = cat.get(r["item_id"])
                if r["kind"] == "case":
                    syms = it.meta.get("symptoms") or []
                    add(f"Incident {iid} reported: {', '.join(symptom_label(s) for s in syms)}.", [r["item_id"]])
                    pos = it.meta.get("position") or ""
                    add(f"Incident {iid} affected the {pos + ' ' if pos else ''}{(it.meta.get('component_type') or '').replace('_', ' ')}.",
                        [r["item_id"]])
                elif r["kind"] == "intervention":
                    add(f"Action taken for incident {iid}: {ACTION_TYPES.get(it.meta.get('action_type'), '')}.", [r["item_id"]])

    elif intent in ("outcome_failure", "outcome_success"):
        want = NEGATIVE_OUTCOMES | {"temporary_improvement"} if intent == "outcome_failure" else {"verified_successful"}
        for r in results:
            if r["kind"] != "outcome":
                continue
            it = cat.get(r["item_id"])
            label = it.meta.get("outcome_label")
            if label not in want:
                continue
            iid = r["incident_refs"][0]
            fm_ok = True
            if pq["failure_modes"]:
                ivs = [cat.get(x["item_id"]) for x in by_inc.get(iid, []) if x["kind"] == "intervention"]
                confirmed = {i.meta.get("confirmed_failure_mode") for i in ivs if i}
                fm_ok = bool(confirmed & set(pq["failure_modes"])) or not ivs
            if pq["asset_types"] and it.meta.get("asset_type") not in pq["asset_types"]:
                continue
            if not fm_ok:
                continue
            add(f"{iid} on {', '.join(it.asset_ids)}: {ACTION_TYPES.get(it.meta.get('action_type'), '')} — outcome "
                f"{OUTCOME_DISPLAY[label]} (observation window {it.meta.get('window_days')} days, verification: "
                f"{it.meta.get('verification_source')}).", [r["item_id"]])
            if len(claims) >= 10:
                break

    elif intent == "timeline":
        asset = pq["asset_ids"][0] if pq["asset_ids"] else None
        ivs = sorted([r for r in results if r["kind"] == "intervention" and (not asset or asset in r["asset_ids"])],
                     key=lambda r: r["available_at"])
        child = None
        for r in results:
            if r["kind"] == "case" and (not asset or asset in r["asset_ids"]):
                inc = db.get(Incident, r["incident_refs"][0])
                if inc and inc.recurrence_of:
                    child = inc
                    break
        if child is not None:
            piv = next((r for r in ivs if child.recurrence_of in r["incident_refs"]), None)
            if piv:
                it = cat.get(piv["item_id"])
                add(f"Before {child.incident_id}, incident {child.recurrence_of} on {child.asset_id} was addressed by: "
                    f"{ACTION_TYPES.get(it.meta.get('action_type'), '')}.", [piv["item_id"]])
                out = next((r for r in results if r["kind"] == "outcome" and child.recurrence_of in r["incident_refs"]), None)
                if out:
                    o = cat.get(out["item_id"])
                    add(f"Outcome of that intervention: {OUTCOME_DISPLAY[o.meta['outcome_label']]}.", [out["item_id"]])
        for r in [r for r in results if r["kind"] == "outcome" and (not asset or asset in r["asset_ids"])][:2]:
            o = cat.get(r["item_id"])
            add(f"{r['incident_refs'][0]}: {ACTION_TYPES.get(o.meta.get('action_type'), '')} had outcome "
                f"{OUTCOME_DISPLAY[o.meta['outcome_label']]}.", [r["item_id"]])
        for r in ivs[:2]:
            it = cat.get(r["item_id"])
            add(f"{r['incident_refs'][0]} on {', '.join(r['asset_ids'])}: {ACTION_TYPES.get(it.meta.get('action_type'), '')}.",
                [r["item_id"]])

    elif intent == "contradiction":
        tgt = targets[0] if targets else (results[0]["incident_refs"][0] if results and results[0]["incident_refs"] else None)
        found: dict[str, tuple[str, str]] = {}
        for r in by_inc.get(tgt, []):
            if r["kind"] != "chunk":
                continue
            for m in CAUSE_RX.finditer(cat.get(r["item_id"]).text):
                fm = _fm_by_name(m.group(2))
                if fm:
                    found.setdefault(m.group(1).lower(), (FM_BY_ID[fm].name, r["item_id"]))
        for status, (name, eid) in found.items():
            src = cat.get(eid)
            add(f"{src.meta.get('title', src.document_id)} records the {status} cause of {tgt} as {name}.", [eid], "conflict")
        if len({v[0] for v in found.values()}) > 1:
            add(f"The records disagree about the cause of {tgt}: " + " vs ".join(sorted({v[0] for v in found.values()})) + ".",
                [v[1] for v in found.values()], "conflict")

    elif intent == "confirm":
        tgt = targets[0] if targets else None
        for r in by_inc.get(tgt, []):
            it = cat.get(r["item_id"])
            if r["kind"] == "chunk":
                for m in CAUSE_RX.finditer(it.text):
                    fm = _fm_by_name(m.group(2))
                    if fm and m.group(1).lower() == "confirmed":
                        add(f"The cause of {tgt} is confirmed as {FM_BY_ID[fm].name}.", [r["item_id"]], "cause")
            elif r["kind"] == "intervention":
                cf = it.meta.get("confirmed_failure_mode")
                if cf:
                    add(f"The cause of {tgt} is confirmed as {FM_BY_ID[cf].name}.", [r["item_id"]], "cause")
                else:  # greedy draft from the leading suspected cause; the verifier must reject it
                    m = re.search(r"suspected ([A-Za-z \-()/]+?)(;|\.)", it.text)
                    if m and _fm_by_name(m.group(1)):
                        add(f"The cause of {tgt} is confirmed as {m.group(1).strip()}.", [r["item_id"]], "cause")
            elif r["kind"] == "case":
                add(f"Incident {tgt} was reported on {', '.join(r['asset_ids'])}.", [r["item_id"]])

    elif intent == "sensor":
        tgt = targets[0] if targets else None
        pool = by_inc.get(tgt, []) if tgt else results
        for r in pool:
            if r["kind"] == "chunk" and r["doc_type"] == "vibration_survey":
                txt = cat.get(r["item_id"]).text
                m = re.search(r"([^.\n]*(?:Consistent with|consistent with)[^.]*\.)", txt)
                if m:
                    add(m.group(1).strip(), [r["item_id"]], "sensor")
        for r in pool:
            if r["kind"] == "intervention":
                cf = cat.get(r["item_id"]).meta.get("confirmed_failure_mode")
                if cf:
                    add(f"The documented confirmed cause of {r['incident_refs'][0]} is {FM_BY_ID[cf].name}.", [r["item_id"]], "cause")

    if not claims:  # investigate / cross-incident default: similar cases with confirmed causes
        causes: Counter = Counter()
        ev_for: dict[str, list[str]] = {}
        for r in results:
            if r["kind"] != "intervention":
                continue
            cf = cat.get(r["item_id"]).meta.get("confirmed_failure_mode")
            if not cf:
                continue
            iid = r["incident_refs"][0]
            add(f"{iid} on {', '.join(r['asset_ids'])} had confirmed cause {FM_BY_ID[cf].name}.", [r["item_id"]], "precedent")
            causes[cf] += 1
            ev_for.setdefault(cf, []).append(r["item_id"])
            if len(causes) and sum(causes.values()) >= 8:
                break
        if causes:
            top, n = causes.most_common(1)[0]
            add(f"Most frequent confirmed cause among the retrieved similar incidents: {FM_BY_ID[top].name} "
                f"({n} of {sum(causes.values())}).", ev_for[top][:3], "summary")
    return claims


def answer_question(db: Session, question: str, *, as_of: datetime, clearance: tuple[str, ...],
                    config: RetrievalConfig, use_verifier: bool = True, k: int = 30, search_result: dict | None = None) -> dict:
    res = search_result or search(db, question, as_of=as_of, clearance=clearance, k=k, config=config)
    pq = res["parsed"]
    refusal = scope_refusal(db, question, pq, as_of, clearance) if config.verifier else None
    if refusal:
        return {"answer": f"Insufficient evidence: {refusal}", "abstained": True, "abstain_reason": "out_of_scope",
                "intent": pq["intent"], "claims": [], "dropped_claims": [], "n_drafted": 0, "verifier": use_verifier,
                "search": res}
    drafts = history_claims(question, pq, as_of, clearance) if config.structured and wants_history(question, pq) else []
    if not drafts and config.structured and wants_fleet(question, pq):
        drafts = fleet_claims(question, pq, as_of, clearance)
    if not drafts:
        drafts = draft_claims(db, pq, res["results"])
    cat = get_indexes().catalog
    verdicts = []
    for c in drafts:
        ev = {e: cat.get(e).text for e in c["evidence_ids"] if cat.get(e)}
        verdicts.append(verify_claim(c["text"], ev))
    if use_verifier:
        kept = [(c, v) for c, v in zip(drafts, verdicts, strict=True)
                if v.verdict == "supported" or (v.verdict == "conflicting" and c["kind"] == "conflict")]
    else:
        kept = list(zip(drafts, verdicts, strict=True))
    abstained = not kept
    if pq["intent"] == "confirm" and not any(c["kind"] == "cause" for c, _ in kept):
        abstained = True
    if abstained and pq["incident_ids"] or abstained and pq["intent"] == "confirm":
        tgt = (pq["incident_ids"] or ["this incident"])[0]
        text = (f"Insufficient evidence: the available records do not confirm a cause for {tgt}; cause not determined. "
                f"Additional inspection data is required before a cause can be stated.")
    elif abstained:
        text = ("Insufficient evidence: no retrieved record supports an answer to this question. "
                "Try naming the machine, the symptom or the time period.")
    else:
        text = " ".join(c["text"] for c, _ in kept)
        note = analytics_note(question, pq["intent"], as_of) if config.verifier else None
        if note:
            text = f"{note} {text}"
    return {
        "answer": text, "abstained": abstained, "abstain_reason": "no_supported_claim" if abstained else None,
        "intent": pq["intent"],
        "claims": [{"text": c["text"], "evidence_ids": c["evidence_ids"], "kind": c["kind"], "verdict": v.verdict,
                    "support_score": v.support_score, "missing": v.missing, "conflicts": v.conflicts,
                    "per_evidence": v.per_evidence} for c, v in kept],
        "dropped_claims": [{"text": c["text"], "verdict": v.verdict, "missing": v.missing, "conflicts": v.conflicts}
                           for c, v in zip(drafts, verdicts, strict=True) if (c, v) not in kept],
        "n_drafted": len(drafts), "verifier": use_verifier, "search": res,
    }
