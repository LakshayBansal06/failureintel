# Independent question test

## What this is

There are 50 questions in `evaluation/independent/questions.txt`. They were written outside this codebase, from the short brief in [independent_question_kit.md](independent_question_kit.md) part 1. The writer saw machine IDs and failure-mode names only, never the documents, the code or the internal benchmark.

The questions are deliberately messy and practical, the way technicians and managers ask. About 8 of them should be refused.

- **No gold answers.** Every answer was graded by hand against the records it cites.
- **Grader:** the project author. That is a bias. A second grader would make the result stronger.
- **Rubric:**

  | Grade | Meaning |
  |---|---|
  | C | Correct |
  | P | Partly correct |
  | W | Wrong |
  | R | Correct refusal |
  | WR | Wrong refusal |
  | U | Refusal whose correctness can't be checked from the records |

## Results

| | C | R | P | W / WR | U | Fully right (C+R) |
|---|---|---|---|---|---|---|
| **First run (blind)** | 2 | 2 | 15 | 27 | 4 | **4 / 50** |
| After the fixes below (not blind) | 13 | 9 | 17 | 7 | 4 | 22 / 50 |

**The first row is the honest number.** The internal benchmark reported 0.88 answer correctness on its test split, but on independently written questions the system was fully right on only 8 %.

The internal benchmark's questions come from the same templates and vocabulary as the system. It measured "can the system answer questions shaped like ours", not "can it answer a technician".

The second row was measured after the failures had been seen, so it is an upper bound. A fresh, unseen question set is needed to measure the fixes properly.

Per-question grades are in `evaluation/independent/grades_before.json` and `grades_after.json`. The answers from the latest run are in `answers.json`.

## What the blind run exposed

1. **Every question got the same kind of answer.** Whatever was asked (a count, a date, a procedure, a comparison), the answer was a list of "INC-x on Y had confirmed cause Z", often mixing in other machines. The verifier passed these lists, because each sentence was true. It just didn't answer the question.
2. **No scope control.** Questions about costs, a vendor recommendation, failure-date forecasts, warranty status, Python code, a 2027 outage and a nonexistent asset (PMP-999) all got confident answers built from unrelated incidents. The claim verifier checks that a sentence is supported. It cannot tell that the sentence is irrelevant.
3. **No dates.** "When was the last time…", "how many times…", "last 12 months" and "timeline" could not be answered, because claims carried no dates.
4. **Test data leaked into answers.** Incidents created by the end-to-end UI tests showed up as FAN-310 plant history.

## Fixes

All fixes are generic, with no per-question rules. They are in `services/investigation/scope.py`.

- **Scope refusal before answering.** The system refuses, with a specific reason, for:
  - costs or spending
  - vendor or brand recommendations
  - failure-date forecasts
  - warranty status
  - code requests
  - an asset ID that does not exist
  - a year after the records' date
  - a known asset with no records
- **Per-asset history.** When a machine is named and the question isn't a "similar cases" question, the answer is a dated, oldest-first record list, with action, confirmed cause and outcome per incident, plus a count summary and repeated causes. Each line cites the incident, intervention and outcome items and passes the same verifier as before. Relative periods ("last 12 months", "past two weeks", "this year") are resolved against the as-of date, and an empty period is reported as empty.
- **Fleet comparisons.** Counts and top confirmed causes by asset type ("pumps or fans"), by series ("300-series vs 100-series"), by calendar year or by season, with a note when the current year is incomplete.
- **Analytics note.** For questions about sensor readings, trends, alarm limits or downtime, the answer states that these are not computed from the records.
- **E2E cleanup.** `scripts/clean_e2e.py` runs as Playwright's global teardown.

## Still wrong after the fixes

- **Procedures and recommendations** ("what should I do this week", "what checks after the misalignment fix", "what to tell the night shift"): the system has no procedure knowledge, and the manuals are not used for answers.
- **Sensor questions** ("which machines are above alert level now", "vibration before and after the balance job"): the Q&A path does not read sensor data, even though the Sensors page has it.
- **Some symptom-only questions** ("pump hot at DE with a whine", "knocking at startup") are refused. The records may contain similar cases, so these refusals may be too cautious.
- **Specs and people** (coupling bolt torque, who signed off): these should be refused but aren't caught.

## Internal benchmark after the fixes

The internal benchmark (B5) was re-run to check that the fixes didn't break what used to work. See the table in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md#independent-question-test).
