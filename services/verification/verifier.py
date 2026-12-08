"""Claim-level evidence verification (blueprint Section 10).

For each claim the verifier resolves every cited evidence ID to its source text (document span,
structured record or sensor window) and decides:
  supported    — the claim's key facts appear in the cited evidence and are not negated there
  conflicting  — the cited evidence states the opposite (e.g. "ruled out", "not supported", a different confirmed cause)
  unsupported  — the evidence does not contain the claim's key facts
The check is deterministic and lexical (key-fact matching with the domain vocabulary + negation scope),
so its decisions are reproducible and explainable. It is not an NLI model; see KNOWN_LIMITATIONS.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from services.core.domain import ACTION_TYPES, FAILURE_MODES, OUTCOME_DISPLAY, OUTCOME_TERMS
from services.retrieval.models import tokenize

NEGATION = re.compile(r"\b(ruled out|not supported|no evidence|not determined|not confirmed|unconfirmed|not the cause|"
                      r"does not support|is not supported|was not|were not|neither)\b", re.I)
GENERIC = set("incident asset cause intervention outcome evidence record records reported observed performed "
              "component equipment similar prior earlier case cases found shows show showed recorded "
              "on of the for with by via was were".split())


@dataclass
class ClaimVerdict:
    claim: str
    evidence_ids: list[str]
    verdict: str
    support_score: float
    missing: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    per_evidence: dict[str, str] = field(default_factory=dict)


def key_facts(claim: str) -> list[str]:
    """Domain facts that must be present in the evidence for the claim to be supported."""
    low = claim.lower()
    facts: list[str] = []
    facts += re.findall(r"(?<!\d)inc-\d{4}(?!\d)|\b(?:mtr|pmp|gbx|fan)-\d{3}\b|\bwo-\d{4,6}\b", low)
    for fm in FAILURE_MODES:
        if fm.name.lower() in low:
            facts.append(fm.name.lower())
    for label, disp in OUTCOME_DISPLAY.items():
        if disp.lower() in low:
            facts.append("outcome:" + label)
    for a, disp in ACTION_TYPES.items():
        if disp.lower() in low:
            facts.append("action:" + a)
    if re.search(r"\bconfirmed\b", low) and not re.search(r"not confirmed|unconfirmed", low):
        facts.append("status:confirmed")
    return list(dict.fromkeys(facts))


def _fact_present(fact: str, text: str) -> bool:
    low = text.lower()
    if fact.startswith("outcome:"):
        label = fact.split(":", 1)[1]
        return OUTCOME_DISPLAY[label].lower() in low or any(t in low for t in OUTCOME_TERMS[label][:3])
    if fact.startswith("action:"):
        return ACTION_TYPES[fact.split(":", 1)[1]].lower() in low
    if fact == "status:confirmed":
        return bool(re.search(r"\bconfirmed\b", low))
    if fact in {f.name.lower() for f in FAILURE_MODES}:
        fm = next(f for f in FAILURE_MODES if f.name.lower() == fact)
        return fact in low or any(k in low for k in fm.keywords)
    return fact in low


def _negated(fact: str, text: str) -> bool:
    low = text.lower()
    term = fact.split(":", 1)[-1].replace("_", " ")
    for m in re.finditer(re.escape(term), low):
        window = low[max(0, m.start() - 60): m.end() + 60]
        if NEGATION.search(window):
            return True
    return False


def verify_claim(claim: str, evidence: dict[str, str]) -> ClaimVerdict:
    facts = key_facts(claim)
    ctoks = [t for t in tokenize(claim) if t not in GENERIC and len(t) > 2]
    per: dict[str, str] = {}
    present_any: set[str] = set()
    conflicts: list[str] = []
    best_cov = 0.0
    for eid, text in evidence.items():
        etoks = set(tokenize(text))
        cov = sum(1 for t in ctoks if t in etoks) / len(ctoks) if ctoks else 0.0
        best_cov = max(best_cov, cov)
        here = {f for f in facts if _fact_present(f, text)}
        present_any |= here
        neg = [f for f in here if not f.startswith(("inc-", "mtr-", "pmp-", "gbx-", "fan-")) and _negated(f, text)]
        # a claim that a cause is confirmed conflicts with evidence that only lists it as suspected/undetermined
        if "status:confirmed" in facts and re.search(r"not determined|cause was not|no inspection", text, re.I):
            neg.append("status:confirmed")
        if neg:
            conflicts += [f"{eid}: {f}" for f in neg]
            per[eid] = "contradicts"
        elif here and len(here) == len(facts):
            per[eid] = "supports"
        elif here or cov >= 0.5:
            per[eid] = "contextualizes"
        else:
            per[eid] = "does_not_address"
    missing = [f for f in facts if f not in present_any]
    if not evidence:
        verdict, score = "unsupported", 0.0
    elif conflicts and not any(v == "supports" for v in per.values()):
        verdict, score = "conflicting", round(best_cov * 0.5, 3)
    elif not missing and (best_cov >= 0.35 or facts):
        verdict = "conflicting" if conflicts else "supported"
        score = round(0.6 + 0.4 * best_cov, 3)
    else:
        verdict, score = "unsupported", round(best_cov * (1 - len(missing) / max(len(facts), 1)), 3)
    return ClaimVerdict(claim, list(evidence), verdict, score, missing, conflicts, per)
