"""Query understanding: extract asset, component, symptoms, failure modes, time and investigation intent."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from services.core.domain import ACTION_TERMS, COMPONENT_TYPES, FAILURE_MODES, SYMPTOMS

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
ASSET_TYPE_TERMS = {"motor": ["motor", "motors"], "pump": ["pump", "pumps"], "gearbox": ["gearbox", "gearboxes"],
                    "fan": ["fan", "fans"]}


@dataclass
class ParsedQuery:
    text: str
    asset_ids: list[str] = field(default_factory=list)
    incident_ids: list[str] = field(default_factory=list)
    asset_types: list[str] = field(default_factory=list)
    component_types: list[str] = field(default_factory=list)
    positions: list[str] = field(default_factory=list)
    symptoms: list[str] = field(default_factory=list)
    failure_modes: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    months: list[tuple[int, int]] = field(default_factory=list)
    intent: str = "investigate"  # investigate | outcome_failure | outcome_success | lookup | timeline | contradiction | confirm | sensor
    outcome_intent: str = "any"  # any | failure | success
    intent_source: str = "rule"  # rule | weak_rule | default | semantic (see services/retrieval/intent.py)

    def to_dict(self) -> dict:
        return asdict(self)


def _has(text: str, term: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None


def parse_query(text: str, semantic: bool = True) -> ParsedQuery:
    low = text.lower()
    q = ParsedQuery(text=text)
    q.asset_ids = sorted(set(re.findall(r"\b(?:MTR|PMP|GBX|FAN)-\d{3}\b", text.upper())))
    q.incident_ids = sorted(set(re.findall(r"(?<!\d)INC-\d{4}(?!\d)", text.upper())))
    q.asset_types = [t for t, terms in ASSET_TYPE_TERMS.items() if any(_has(low, x) for x in terms)]
    q.component_types = [c for c, terms in COMPONENT_TYPES.items() if any(_has(low, x) for x in terms)]
    if "mechanical_seal" in q.component_types and "seal" in q.component_types:
        q.component_types.remove("seal")
    q.positions = [p for p in ("DE", "NDE") if re.search(rf"\b{p}\b", text)]
    q.symptoms = [s for s, d in SYMPTOMS.items() if any(_has(low, t) for t in d["terms"])]
    q.failure_modes = [f.failure_mode_id for f in FAILURE_MODES if any(_has(low, k) for k in f.keywords) or _has(low, f.name.lower())]
    q.actions = [a for a, terms in ACTION_TERMS.items() if any(_has(low, t) for t in terms)]
    for m, mi in MONTHS.items():
        for y in re.findall(rf"{m}\s+(20\d\d)", low):
            q.months.append((int(y), mi))
    if re.search(r"disagree|conflict|contradict|inconsistent", low):
        q.intent = "contradiction"
    elif re.search(r"can the cause|be confirmed|confirm the cause|is the cause known", low):
        q.intent = "confirm"
    elif re.search(r"\bbefore the\b|\bafter the\b|what happened|sequence|timeline", low):
        q.intent = "timeline"
    elif re.search(r"unsuccessful|did not work|didn't work|failed (repair|fix|intervention)|ineffective|recurr|temporary|no improvement|worsened", low):
        q.intent, q.outcome_intent = "outcome_failure", "failure"
    elif re.search(r"verified successful|successful|what worked|effective|resolved", low):
        q.intent, q.outcome_intent = "outcome_success", "success"
    elif re.search(r"sensor|vibration trend|anomal|spectrum|envelope", low):
        q.intent = "sensor"
    elif re.search(r"\bbefore\b|\bafter\b|\bwhen\b", low):
        q.intent, q.intent_source = "timeline", "weak_rule"
    elif q.incident_ids:
        q.intent, q.intent_source = "lookup", "weak_rule"
    else:
        q.intent_source = "default"
    if semantic and q.intent_source in ("weak_rule", "default"):
        from services.retrieval.intent import semantic_intent

        sem = semantic_intent(text)
        if sem is not None:
            q.intent, q.outcome_intent = sem
            q.intent_source = "semantic"
    return q


def month_window(q: ParsedQuery) -> tuple[datetime, datetime] | None:
    if not q.months:
        return None
    y, m = q.months[0]
    start = datetime(y, m, 1)
    end = datetime(y + (m == 12), m % 12 + 1, 1)
    return start, end
