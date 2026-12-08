"""Hand-written paraphrases of every TEST-split benchmark question (split name: `reworded`).

Why: the original questions come from the same generator that wrote the casebook, so they reuse its exact
wording ("New case on ...", "Which earlier incidents ...", "impacting", "1x"). A retrieval score on those
questions partly measures template matching. These rewrites keep each question's intent, as-of time and gold
evidence, but use the words a technician would type: synonyms, informal phrasing, no template sentences,
and no failure-mode names that the original did not contain.

Authoring rules (followed when writing them, before any retrieval run on this split):
  * written from the original question text only, without looking at retrieval results or the casebook;
  * IDs are kept only where a real user would have them (incident and asset numbers);
  * symptom words are replaced by everyday equivalents (impacting -> knocking, high temperature -> running hot,
    1x -> once-per-rev, crackling -> gravel noise, squeal -> screeching, discoloured grease -> dark grease).
Limitation: they were written by the same AI that built the project, not by an independent engineer.
"""

PARAPHRASES: dict[str, str] = {
    "Q-003": "What did the crew actually do to fix INC-0147?",
    "Q-006": "INC-0142 — what work was carried out on it?",
    "Q-007": "What were people noticing on the machine when INC-0145 was raised?",
    "Q-009": "What repair or work was done for INC-0153?",
    "Q-010": "When INC-0026 was opened, what was the machine doing wrong?",
    "Q-012": "Tell me what work the team did on INC-0154.",
    "Q-013": "What complaints came in with INC-0163?",
    "Q-015": "How was INC-0111 dealt with on site?",
    "Q-019": "What did operators report for INC-0027?",
    "Q-023": "Which part of PMP-314 was the problem in INC-0138?",
    "Q-025": "What signs of trouble were logged for INC-0128?",
    "Q-029": "FAN-308 is knocking and the drive-end bearing is running hot. Have we seen this before on other fans?",
    "Q-030": "PMP-314 is losing flow and the discharge pressure keeps swinging, looks like the impeller. Any past cases like this?",
    "Q-033": "FAN-313 fan wheel is shaking a lot with a strong once-per-rev peak. Has this happened on similar fans?",
    "Q-035": "Non-drive-end bearing on FAN-313 is shaking and knocking. Find me older cases like that.",
    "Q-036": "PMP-111 is vibrating and sounds like gravel going through the impeller. Seen it before?",
    "Q-039": "Housing on FAN-309 is shaking with a big once-per-rev component — similar history?",
    "Q-040": "FAN-309 shaking, and the grease from the NDE bearing came out dark. Any earlier jobs like this?",
    "Q-041": "PMP-210 pressure is unstable and the pump is shaking around the impeller. What similar cases do we have?",
    "Q-043": "PMP-314 housing vibration is up with a strong running-speed peak. Have other pumps done this?",
    "Q-044": "FAN-309 housing is knocking and shaking. Look for earlier incidents like it.",
    "Q-046": "Knocking and heavy vibration on the FAN-309 housing — what past cases match?",
    "Q-047": "PMP-314 is shaking at the housing, mostly at running speed. Similar cases in the history?",
    "Q-049": "MTR-304 non-drive-end bearing is screeching and running hot. Has any motor done this before?",
    "Q-053": "Drive-end bearing on PMP-314 is knocking and vibrating. Past events like this?",
    "Q-054": "FAN-212 housing shakes with a once-per-rev peak. Do we have older cases on fans like it?",
    "Q-059": "FAN-309 came back with the same problem on 12 June 2024 — what fix had been done before that?",
    "Q-061": "The issue on FAN-309 returned on 27 October 2023. What repair did we do before it came back?",
    "Q-065": "PMP-210 had a repeat problem on 16 August 2025; which repair preceded it?",
    "Q-072": "We changed the bearing on FAN-309 on 14 May 2024. How did the machine do afterwards?",
    "Q-073": "On 09 October 2025 the fault on PMP-314 came back. What had been repaired before?",
    "Q-074": "FAN-310 got a new bearing on 26 August 2025 — what happened after that?",
    "Q-075": "What earlier repair on PMP-314 came before the repeat failure on 01 August 2025?",
    "Q-077": "PMP-314 failed again on 26 August 2024. What was fixed on it before then?",
    "Q-108": "Do the reports on INC-0026 contradict each other on why it failed?",
    "Q-117": "Is there any conflict between documents about the root cause of INC-0147?",
    "Q-118": "For INC-0151, do different records give different causes?",
    "Q-122": "Do we actually know for sure what caused INC-0039 on FAN-212?",
    "Q-126": "Is the root cause of INC-0066 on FAN-309 proven by the records we have?",
    "Q-131": "Is there enough in the records to be certain why INC-0121 on FAN-309 happened?",
    "Q-133": "Has the cause of INC-0009 on FAN-212 been proven, or is it still a guess?",
    "Q-136": "INC-0033 on FAN-212 — is the cause established from the paperwork?",
    "Q-138": "Can we be sure about what caused INC-0064 on FAN-212?",
    "Q-139": "Before INC-0124, did the PMP-314 vibration data show the same thing the inspection found?",
    "Q-140": "Does what the sensors picked up on FAN-310 before INC-0146 match the inspection report?",
    "Q-143": "PMP-209 before INC-0162: do the sensor alarms agree with what the inspectors found?",
    "Q-144": "Did the FAN-313 sensor readings ahead of INC-0163 line up with the inspection?",
    "Q-145": "Were the PMP-111 vibration warnings before INC-0140 consistent with the inspection findings?",
    "Q-146": "Do the MTR-301 sensor alarms before INC-0117 match what was found when it was opened up?",
    "Q-147": "MTR-204 ahead of INC-0161 — do the sensor anomalies agree with the inspection?",
    "Q-148": "How was PMP-314 vibrating in the weeks leading up to 27 April 2025, and what did they find?",
    "Q-149": "What was the FAN-310 vibration doing in the run-up to 18 August 2025, and what was the finding?",
    "Q-152": "Leading up to 24 October 2025, how did the PMP-209 vibration look and what was found?",
}


def install(db) -> int:
    """Create/refresh the `reworded` split as copies of the test questions with the rewritten text."""
    from sqlalchemy import delete, select

    from services.core.models import BenchmarkQuestion

    db.execute(delete(BenchmarkQuestion).where(BenchmarkQuestion.split == "reworded"))
    n = 0
    for q in db.scalars(select(BenchmarkQuestion).where(BenchmarkQuestion.split == "test")).all():
        if q.question_id not in PARAPHRASES:
            raise KeyError(f"no paraphrase for {q.question_id}")
        db.add(BenchmarkQuestion(question_id=f"{q.question_id}-P", category=q.category, question=PARAPHRASES[q.question_id],
                                 as_of=q.as_of, asset_id=q.asset_id, split="reworded",
                                 expected_evidence=q.expected_evidence, graded_relevance=q.graded_relevance,
                                 answer_elements=q.answer_elements, should_abstain=q.should_abstain,
                                 abstention_condition=q.abstention_condition,
                                 meta={**(q.meta or {}), "paraphrase_of": q.question_id}))
        n += 1
    db.flush()
    return n
