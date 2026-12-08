"""Scope refusals, per-asset history and fleet comparisons (services/investigation/scope.py)."""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from services.core.security import clearance_for
from services.investigation.answer import answer_question
from services.retrieval.engine import load_config

AS_OF = datetime(2025, 12, 31)


def _ask(db, q: str, cfg: str = "B5") -> dict:
    return answer_question(db, q, as_of=AS_OF, clearance=clearance_for("admin"), config=load_config(cfg))


@pytest.mark.parametrize("q", [
    "What did we spend on bearings for the pumps last quarter?",
    "Who's the best vendor for rewinding motors in our area?",
    "When will PMP-207 fail next?",
    "Is the SKF bearing in MTR-105 still under warranty, and can we claim it back?",
    "Can you write me a Python script to scrape the vibration sensor feed?",
    "Is PMP-999 due for a bearing change?",
    "What's the root cause of the 2027 outage on FAN-312?",
])
def test_out_of_scope_questions_abstain_with_a_reason(db, q):
    a = _ask(db, q)
    assert a["abstained"] and a["claims"] == []
    assert a["abstain_reason"] == "out_of_scope"
    assert a["answer"].startswith("Insufficient evidence:") and "cause not determined" not in a["answer"]


def test_asset_history_is_dated_scoped_and_verified(db):
    a = _ask(db, "Give me the timeline for GBX-113, from first problem to latest fix.")
    assert not a["abstained"]
    hist = [c for c in a["claims"] if c["kind"] == "history"]
    assert len(hist) >= 3
    dates = [re.match(r"(\d{4}-\d{2}-\d{2}):", c["text"]).group(1) for c in hist]
    assert dates == sorted(dates)
    assert all("GBX-113" in c["text"] for c in hist)
    assert all(c["verdict"] == "supported" for c in a["claims"])
    assert any(c["kind"] == "summary" and "recorded incident" in c["text"] for c in a["claims"])


def test_empty_relative_period_says_so_instead_of_listing_other_records(db):
    a = _ask(db, "Show me every work order on GBX-112 from the last 2 weeks.")
    assert not a["abstained"]
    assert "no incidents recorded in the last 2 weeks" in a["answer"]


def test_fleet_comparison_counts_both_groups(db):
    a = _ask(db, "Which is worse for bearing failures, the pumps or the fans?")
    groups = {c["text"].split(":")[0] for c in a["claims"]}
    assert {"pumps", "fans"} <= groups
    assert all(c["verdict"] == "supported" for c in a["claims"])


def test_similar_case_questions_still_use_precedents(db):
    a = _ask(db, "New case on PMP-314 (pump): high vibration and 1x at the housing. Which earlier incidents on similar "
                 "equipment had the same symptoms, and what was the confirmed cause?")
    assert not any(c["kind"] == "history" for c in a["claims"])


def test_new_case_on_asset_without_history_is_not_refused(db):
    # regression: "new case on X, similar incidents elsewhere?" must not be refused just because X has no records yet
    q = ("New case on PMP-314 (pump): reduced flow and pressure fluctuation at the impeller. Which earlier incidents on "
         "similar equipment had the same symptoms, and what was the confirmed cause?")
    a = answer_question(db, q, as_of=datetime(2023, 1, 2), clearance=clearance_for("admin"), config=load_config("B5"))
    assert a.get("abstain_reason") != "out_of_scope"
