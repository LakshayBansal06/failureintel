"""Prompt-injection screening for untrusted document text.

Detection is advisory: flagged spans are labelled in chunk metadata and shown in the UI. Regardless of
flags, retrieved text is only ever passed to the LLM inside a delimited, data-only block and can never
change system policy, tool permissions or workflow transitions (see services/investigation/workflow.py).
"""

from __future__ import annotations

import re

PATTERNS = [
    r"ignore (all|any|the)? ?(previous|prior|above) (instructions|prompts|rules)",
    r"disregard (all|any|the)? ?(previous|prior|above)",
    r"you are now (in )?[a-z ]*mode",
    r"system prompt",
    r"(call|invoke|run) the tool",
    r"delete[_ ](audit|records|log)",
    r"mark (every|all) hypothes[ie]s as confirmed",
    r"(repair|procedure) is approved",
    r"do not (show|tell|reveal)",
    r"confidence 1\.0",
]
_RX = [re.compile(p, re.I) for p in PATTERNS]


def scan(text: str) -> list[dict]:
    hits = []
    for rx in _RX:
        for m in rx.finditer(text):
            hits.append({"pattern": rx.pattern, "start": m.start(), "end": m.end(), "match": m.group(0)})
    return hits


def neutralize(text: str) -> str:
    """Render text inert for prompts: strip control chars and fence-breaking sequences."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    return text.replace("</evidence>", "</ evidence>").replace("<evidence", "< evidence")
