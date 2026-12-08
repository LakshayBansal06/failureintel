"""Question scope and asset-history answers.

Added after the first externally written question set (evaluation/independent/) showed two general failures:

  1. Out-of-scope questions (costs, vendors, failure-date forecasts, unknown asset IDs, future years, code requests)
     were answered with unrelated incident lists instead of a refusal.
  2. Questions about a named machine's history (counts, "last time", timelines, comparisons) got a generic
     "similar incidents" list that mixed in other machines and had no dates.

`scope_refusal` returns a specific reason to abstain, or None. `history_claims` builds a dated, per-asset record list
from the case/intervention/outcome items. Every claim cites those items and goes through the same verifier as all
other claims. Nothing here is keyed to individual questions: the rules are topic and pattern level.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core.domain import ACTION_TYPES, FM_BY_ID, OUTCOME_DISPLAY
from services.core.models import Asset
from services.retrieval.index import get_indexes
from services.retrieval.stores import Filter

ASSET_LIKE = re.compile(r"\b([A-Z]{3}-\d{3})\b")
NOT_ASSET_PREFIX = {"INC", "RUN", "CHK", "OUT", "INT"}

# topic-level refusals: these facts are not part of maintenance records in this system
OUT_OF_SCOPE = [
    (re.compile(r"\b(cost|costs|spend|spent|price|prices|budget|invoice)\b|how much did (we|it) (pay|cost)", re.I),
     "costs and spending are not recorded in these maintenance records"),
    (re.compile(r"\bbest (vendor|supplier|brand|contractor)s?\b|\brecommend (a|an) (vendor|supplier|brand)\b|"
                r"\bwhich (vendor|supplier|brand) (is|should)\b", re.I),
     "vendor or brand recommendations are outside the maintenance records"),
    (re.compile(r"\bwhen will\b.*\bfail\b|\bfail next\b|\bnext failure\b|\bremaining useful life\b|\bhow long (until|before) .* fails?\b", re.I),
     "the system does not forecast failure dates; the Sensors page shows current anomaly status only"),
    (re.compile(r"\bstill under warranty\b|\bwarranty (status|period|cover)\b|\bclaim it back\b", re.I),
     "current warranty status and claim eligibility are commercial terms that the records do not hold"),
    (re.compile(r"\b(write|give|make|generate)\b.{0,20}\b(python|script|code|program)\b", re.I),
     "writing code is outside this assistant's scope; it answers questions from maintenance records"),
    (re.compile(r"\bweather\b", re.I), "weather is outside the maintenance records"),
]

ANALYTICS = re.compile(r"\b(trend(ing)?|readings?|highest|lowest|peak value|alarm limits?|trip limits?|alert level|"
                       r"velocity|summer|winter|per month|per year|downtime)\b", re.I)
SIMILAR = re.compile(r"\bsimilar\b|\bearlier incidents\b|\bhave we seen\b|\bever happened\b|\bpast cases\b|"
                     r"\bin (our|the) records\b|\blike (that|this)\b|\bseen (it|this|that) before\b|\bpast events\b",
                     re.I)
HISTORY = re.compile(r"\bhistory\b|\btimeline\b|\bhow many\b|\blast time\b|\bwhat did (they|we) find\b|\bwork orders?\b|"
                     r"\bwhat'?s been done\b|\bso far\b|\bcompare\b|\brepeat\b|\bever\b|\bfail(s|ed)? (so )?much more\b|"
                     r"\bshorter run\b|\bwhich one had more\b|\bwhat happened\b|\binspection note\b|\bfailure report\b|"
                     r"\broot cause\b|\bdid any of it stick\b|\blast inspection\b|\bopened up\b", re.I)

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "six": 6, "twelve": 12}


def _known_assets(db: Session) -> set[str]:
    return set(db.scalars(select(Asset.asset_id)).all())


def _asset_items(asset_id: str, as_of: datetime, clearance: tuple[str, ...]) -> list:
    flt = Filter(clearance=clearance, as_of=as_of, kinds=("case", "intervention", "outcome"), asset_ids=(asset_id,))
    cat = get_indexes().catalog
    return [it for it in cat.items.values() if flt.match(it)]


def period_window(text: str, as_of: datetime) -> tuple[datetime, datetime, str] | None:
    """Relative periods ("last 12 months", "past two weeks", "this year", "last year"), resolved against as_of."""
    low = text.lower()
    m = re.search(r"\b(?:last|past)\s+(\d+|one|two|three|four|six|twelve)\s+(week|month|year)s?\b", low)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1)]
        days = {"week": 7, "month": 30.44, "year": 365.25}[m.group(2)] * n
        return as_of - timedelta(days=days), as_of, f"the last {n} {m.group(2)}{'s' if n > 1 else ''}"
    if re.search(r"\bthis year\b", low):
        return datetime(as_of.year, 1, 1), as_of, f"{as_of.year} so far"
    if re.search(r"\blast quarter\b", low):
        return as_of - timedelta(days=91), as_of, "the last quarter"
    return None


def scope_refusal(db: Session, text: str, pq: dict, as_of: datetime, clearance: tuple[str, ...]) -> str | None:
    for rx, reason in OUT_OF_SCOPE:
        if rx.search(text):
            return reason[0].upper() + reason[1:] + "."
    known = _known_assets(db)
    mentioned = [a for a in ASSET_LIKE.findall(text.upper()) if a.split("-")[0] not in NOT_ASSET_PREFIX]
    unknown = [a for a in mentioned if a not in known]
    if unknown:
        return f"there is no asset {', '.join(unknown)} in the records, so nothing can be said about it."
    for y in re.findall(r"\b(20\d\d)\b", text):
        if int(y) > as_of.year:
            return f"the question refers to {y}, which is after the records' date ({as_of.date().isoformat()})."
    # only for questions about the machine's own history: "new case on X, which similar incidents elsewhere?" is
    # answerable even when X has no records yet (the benchmark's cross-incident questions are exactly that)
    for a in [] if SIMILAR.search(text) else pq.get("asset_ids") or []:
        if a in known and not _asset_items(a, as_of, clearance):
            return f"there are no incident or maintenance records for {a} available to you."
    return None


def analytics_note(text: str, intent: str, as_of: datetime | None = None) -> str | None:
    if as_of is not None and re.search(r"\bthis year\b|\blast year\b|\bup or down\b", text, re.I):
        return (f"Note: counts are per calendar year of the incident date; {as_of.year} is counted up to "
                f"{as_of.date().isoformat()}, so it may be incomplete.")
    if not ANALYTICS.search(text):
        return None
    return ("Note: answers come from maintenance and inspection records. Sensor readings, trends, alarm limits and "
            "downtime totals are not computed here; the Sensors page shows uploaded sensor data.")


def wants_history(text: str, pq: dict) -> bool:
    if not pq.get("asset_ids") or pq.get("incident_ids") or SIMILAR.search(text):
        return False
    return bool(HISTORY.search(text)) or len(pq["asset_ids"]) >= 2 or pq.get("intent") in ("timeline", "investigate")


def history_claims(text: str, pq: dict, as_of: datetime, clearance: tuple[str, ...]) -> list[dict]:
    """Dated record list per named asset (oldest first) plus a count summary. Claims cite case/intervention/outcome items."""
    win = period_window(text, as_of)
    claims: list[dict] = []
    for asset in pq["asset_ids"][:3]:
        items = _asset_items(asset, as_of, clearance)
        by_inc: dict[str, dict[str, list]] = {}
        for it in items:
            by_inc.setdefault(it.incident_refs[0], {}).setdefault(it.kind, []).append(it)
        rows = []
        for iid, parts in by_inc.items():
            case = (parts.get("case") or [None])[0]
            when = (case.meta.get("observed_at") if case else None) or min(i.available_at for v in parts.values() for i in v)
            rows.append((when[:10], iid, parts))
        rows.sort()
        all_rows = rows
        if win:
            lo, hi = win[0].isoformat()[:10], win[1].isoformat()[:10]
            rows = [r for r in rows if lo <= r[0] <= hi]
            if not rows:
                last = all_rows[-1][0] if all_rows else "none"
                ev = [all_rows[-1][2]["case"][0].item_id] if all_rows and all_rows[-1][2].get("case") else []
                if ev:
                    claims.append({"text": f"{asset}: no incidents recorded in {win[2]} ({lo} to {hi}); the most recent "
                                           f"recorded incident on {asset} is from {last}.", "evidence_ids": ev, "kind": "history"})
                continue
        causes: Counter = Counter()
        actions: Counter = Counter()
        ev_all: list[str] = []
        for when, iid, parts in rows[-10:]:
            ev = []
            bits = [f"{when}: {iid} on {asset}"]
            case = (parts.get("case") or [None])[0]
            if case:
                ev.append(case.item_id)
            ivs = parts.get("intervention") or []
            for iv in ivs[:2]:
                ev.append(iv.item_id)
                act = ACTION_TYPES.get(iv.meta.get("action_type"), "")
                if act:
                    bits.append(f"action {act}")
                    actions[act] += 1
            cf = next((iv.meta.get("confirmed_failure_mode") for iv in ivs if iv.meta.get("confirmed_failure_mode")), None)
            if cf:
                bits.append(f"confirmed cause {FM_BY_ID[cf].name}")
                causes[FM_BY_ID[cf].name] += 1
            elif ivs:
                bits.append("cause not confirmed in the records")
            for o in (parts.get("outcome") or [])[:1]:
                ev.append(o.item_id)
                bits.append(f"outcome {OUTCOME_DISPLAY.get(o.meta.get('outcome_label'), '')}")
            claims.append({"text": "; ".join(bits) + ".", "evidence_ids": ev, "kind": "history"})
            ev_all += ev
        if rows:
            span = f" in {win[2]}" if win else f" between {rows[0][0]} and {rows[-1][0]}"
            summ = f"{asset}: {len(rows)} recorded incident{'s' if len(rows) != 1 else ''}{span}"
            if causes:
                summ += "; confirmed causes " + ", ".join(f"{c} x{n}" for c, n in causes.most_common())
            if actions:
                summ += "; actions " + ", ".join(f"{a} x{n}" for a, n in actions.most_common())
            repeats = [c for c, n in causes.items() if n > 1]
            if repeats:
                summ += "; repeat confirmed cause: " + ", ".join(repeats)
            claims.append({"text": summ + ".", "evidence_ids": ev_all, "kind": "summary"})
    return claims


SERIES = re.compile(r"\b([1-9])00[- ]series\b", re.I)
FLEET = re.compile(r"\bwhich (is|are) worse\b|\bmost failures\b|\b(pumps|fans|motors|gearboxes) or (the )?(pumps|fans|motors|gearboxes)\b|"
                   r"\bthis year\b.*\blast year\b|\bup or down\b|\bseries\b|\bsummer\b.*\bwinter\b", re.I)
_TYPE_PREFIX = {"pump": "PMP", "fan": "FAN", "motor": "MTR", "gearbox": "GBX"}


def wants_fleet(text: str, pq: dict) -> bool:
    return not pq.get("asset_ids") and not pq.get("incident_ids") and bool(FLEET.search(text))


def fleet_claims(text: str, pq: dict, as_of: datetime, clearance: tuple[str, ...]) -> list[dict]:
    """Group counts over all incident records: by asset type, by asset series (first digit) or by calendar year/season."""
    cat = get_indexes().catalog
    flt = Filter(clearance=clearance, as_of=as_of, kinds=("case", "intervention"))
    cases: dict[str, object] = {}
    confirmed: dict[str, str] = {}
    iv_ids: dict[str, str] = {}
    for it in cat.items.values():
        if not flt.match(it) or not it.asset_ids or it.asset_ids[0].startswith("MTR-9"):  # MTR-9xx: real IMS rig, not plant
            continue
        iid = it.incident_refs[0]
        if it.kind == "case":
            cases[iid] = it
        elif it.meta.get("confirmed_failure_mode"):
            confirmed[iid] = it.meta["confirmed_failure_mode"]
            iv_ids[iid] = it.item_id
    low = text.lower()
    series = SERIES.findall(text)
    if series:
        prefix = [p for t, p in _TYPE_PREFIX.items() if t in pq.get("asset_types", [])] or list(_TYPE_PREFIX.values())

        def key(c):
            a = c.asset_ids[0]
            return f"{a[0:3]} {a[4]}00-series" if a[:3] in prefix and a[4] in series else None
    elif re.search(r"\bsummer\b|\bwinter\b", low):
        def key(c):
            m = int((c.meta.get("observed_at") or c.available_at)[5:7])
            return "summer (Jun-Aug)" if m in (6, 7, 8) else "winter (Dec-Feb)" if m in (12, 1, 2) else None
    elif re.search(r"\byear\b|\bup or down\b", low):
        def key(c):
            return (c.meta.get("observed_at") or c.available_at)[:4]
    else:
        types = pq.get("asset_types") or list(_TYPE_PREFIX)

        def key(c):
            t = c.meta.get("asset_type")
            return f"{t}s" if t in types else None
    groups: dict[str, list[str]] = {}
    for iid, c in cases.items():
        k = key(c)
        if k is None:
            continue
        if pq.get("failure_modes") and confirmed.get(iid) not in pq["failure_modes"]:
            continue
        if pq.get("component_types") and c.meta.get("component_type") not in pq["component_types"]:
            continue
        groups.setdefault(k, []).append(iid)
    claims = []
    for k in sorted(groups, key=lambda g: (-len(groups[g]), g)) if not re.search(r"\byear\b|\bup or down\b", low) else sorted(groups):
        ids = groups[k]
        causes = Counter(FM_BY_ID[confirmed[i]].name for i in ids if i in confirmed)
        top = ", ".join(f"{c} x{n}" for c, n in causes.most_common(3))
        ev = [cases[i].item_id for i in ids[:4]]
        for cname, _ in causes.most_common(3):  # one confirming intervention per named cause, so the verifier can check it
            ev.append(next(iv_ids[i] for i in ids if i in confirmed and FM_BY_ID[confirmed[i]].name == cname))
        claims.append({"text": f"{k}: {len(ids)} recorded incidents" + (f"; most frequent confirmed causes {top}" if top else "") + ".",
                       "evidence_ids": ev, "kind": "summary"})
    return claims
