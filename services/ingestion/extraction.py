"""Chunking and rule-based entity extraction with entity linking.

Every extracted entity keeps document/page/span, the extraction method and a review status.
High-confidence exact-ID matches that link to an existing canonical record are auto-accepted;
fuzzy or unlinked mentions go to the human review queue (status=pending).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from services.core.domain import (
    ACTION_TERMS,
    BEARINGS,
    COMPONENT_TYPES,
    FAILURE_MODES,
    OUTCOME_TERMS,
    SYMPTOMS,
)

ASSET_RX = re.compile(r"\b(MTR|PMP|GBX|FAN)-(\d{3})\b")
ASSET_FUZZY_RX = re.compile(r"\b(MTR|PMP|GBX|FAN)[ _/](\d{3})\b")
COMPONENT_RX = re.compile(r"\b(?:MTR|PMP|GBX|FAN)-\d{3}-[A-Z]{3}(?:-(?:DE|NDE))?-\d+\b")
INCIDENT_RX = re.compile(r"(?<!\d)INC-(\d{4})(?!\d)")
WO_RX = re.compile(r"\bWO-\d{4,6}\b")
DATE_RX = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])-([0-2]\d|3[01])\b")
MEAS_RX = re.compile(r"(\d+(?:\.\d+)?)\s?(mm/s|°C|rpm|gE|Hz|kW|mm/100 mm|g)\b")


@dataclass
class Chunk:
    page_no: int
    span_start: int
    span_end: int
    text: str
    meta: dict = field(default_factory=dict)


@dataclass
class Entity:
    entity_type: str
    value: str
    normalized: str
    page_no: int
    span_start: int
    span_end: int
    confidence: float
    method: str = "rules"


def chunk_page(page_no: int, text: str, target: int = 480) -> list[Chunk]:
    """Line-aware chunking. Lines are packed into chunks of ~`target` characters; a heading-like short
    line starts a new chunk when the current one is already substantial. Spans are character offsets
    into the page text, so every chunk can be highlighted exactly in the source viewer."""
    chunks: list[Chunk] = []
    lines = [(m.start(), m.end()) for m in re.finditer(r"[^\n]+", text) if m.group(0).strip()]
    cur_s = cur_e = None
    for s, e in lines:
        line = text[s:e].strip()
        is_heading = len(line) < 40 and not line.endswith(".") and ":" not in line
        if cur_s is None:
            cur_s, cur_e = s, e
            continue
        if e - cur_s > target or (is_heading and cur_e - cur_s > target * 0.4):
            chunks.append(Chunk(page_no, cur_s, cur_e, text[cur_s:cur_e]))
            cur_s, cur_e = s, e
        else:
            cur_e = e
        while cur_e - cur_s > target * 1.8:  # one very long line: split on sentence boundary
            cut = text.rfind(". ", cur_s, cur_s + target)
            cut = cut + 1 if cut > cur_s else cur_s + target
            chunks.append(Chunk(page_no, cur_s, cut, text[cur_s:cut]))
            cur_s = cut + 1 if text[cut:cut + 1] == " " else cut
    if cur_s is not None and text[cur_s:cur_e].strip():
        chunks.append(Chunk(page_no, cur_s, cur_e, text[cur_s:cur_e]))
    return chunks


def _term_entities(text: str, page_no: int, etype: str, vocab: dict[str, list[str]], conf: float) -> list[Entity]:
    out = []
    low = text.lower()
    for code, terms in vocab.items():
        for t in terms:
            for m in re.finditer(r"(?<![a-z])" + re.escape(t.lower()) + r"(?![a-z])", low):
                out.append(Entity(etype, text[m.start():m.end()], code, page_no, m.start(), m.end(), conf, "gazetteer"))
    return out


def extract_entities(text: str, page_no: int, known_assets: set[str], known_incidents: set[str]) -> list[Entity]:
    ents: list[Entity] = []
    for m in ASSET_RX.finditer(text):
        aid = m.group(0)
        ents.append(Entity("asset", aid, aid, page_no, m.start(), m.end(), 0.98 if aid in known_assets else 0.55))
    for m in ASSET_FUZZY_RX.finditer(text):
        aid = f"{m.group(1)}-{m.group(2)}"
        ents.append(Entity("asset", m.group(0), aid, page_no, m.start(), m.end(), 0.7 if aid in known_assets else 0.4, "fuzzy"))
    for m in COMPONENT_RX.finditer(text):
        ents.append(Entity("component", m.group(0), m.group(0), page_no, m.start(), m.end(), 0.95))
    for m in INCIDENT_RX.finditer(text):
        iid = m.group(0)
        ents.append(Entity("incident_ref", iid, iid, page_no, m.start(), m.end(), 0.98 if iid in known_incidents else 0.5))
    for m in WO_RX.finditer(text):
        ents.append(Entity("work_order", m.group(0), m.group(0), page_no, m.start(), m.end(), 0.95))
    for m in DATE_RX.finditer(text):
        ents.append(Entity("date", m.group(0), m.group(0), page_no, m.start(), m.end(), 0.9))
    for m in MEAS_RX.finditer(text):
        ents.append(Entity("measurement", m.group(0), f"{m.group(1)} {m.group(2)}", page_no, m.start(), m.end(), 0.85))
    for d in BEARINGS:
        for m in re.finditer(re.escape(d), text):
            ents.append(Entity("bearing_designation", d, d, page_no, m.start(), m.end(), 0.95))
    ents += _term_entities(text, page_no, "symptom", {k: v["terms"] for k, v in SYMPTOMS.items()}, 0.75)
    ents += _term_entities(text, page_no, "failure_mode", {f.failure_mode_id: list(f.keywords) + [f.name] for f in FAILURE_MODES}, 0.8)
    ents += _term_entities(text, page_no, "component_type", COMPONENT_TYPES, 0.8)
    ents += _term_entities(text, page_no, "action", ACTION_TERMS, 0.75)
    ents += _term_entities(text, page_no, "outcome", OUTCOME_TERMS, 0.7)
    # de-duplicate identical spans, keep highest confidence
    best: dict[tuple, Entity] = {}
    for e in ents:
        key = (e.entity_type, e.span_start, e.span_end)
        if key not in best or best[key].confidence < e.confidence:
            best[key] = e
    return sorted(best.values(), key=lambda e: (e.span_start, e.entity_type))


def review_status_for(e: Entity) -> str:
    """Linked exact IDs and gazetteer terms are auto-accepted; fuzzy, unlinked or OCR-derived mentions need review."""
    return "pending" if (e.confidence < 0.6 or e.method == "fuzzy") else "accepted"
