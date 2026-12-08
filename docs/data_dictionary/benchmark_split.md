# Benchmark and sensor-model splits

## Benchmark questions (services/casebook/benchmark.py)

152 questions, template-structured from the synthetic ground truth (not human-adjudicated):

| Category | Template | Expected evidence |
| --- | --- | --- |
| single_incident | symptoms / component / action of INC-x | INC-x |
| cross_incident | new case description without ID, query time just before it | prior incidents with same asset type, component and confirmed failure mode (graded: same asset 3, same type 2) |
| temporal | repair before a recurrence; what happened after an action | parent incident (3) and recurrence (1–2) |
| outcome_aware | unsuccessful / verified-successful interventions for failure mode X on asset type Y at time T | incidents whose outcome was known at T |
| contradiction | which records disagree about INC-x | INC-x, the work order and the inspection report |
| insufficiency | can the cause of INC-x be confirmed | 12 abstain cases + 6 answerable controls |
| sensor_document | do sensor anomalies align with findings | linked incident + vibration survey |

**Split:** a question is **TEST** if its asset is in the held-out asset set (every 4th asset ID in sorted order, 11 assets)
or its query time is on/after 2025-07-01; otherwise **DEV** (99 dev / 53 test). Retrieval weights are tuned only on DEV
(`evaluation/tune.py`). The as-of filter guarantees nothing recorded after the question's query time is retrievable.

## Reworded test questions (evaluation/datasets/paraphrase_test.py)

Split `reworded`: all 53 test questions rewritten by hand in plain technician language (synonyms, no template
sentences), keeping the gold evidence and as-of time. Comparing `test` with `reworded` shows how much a configuration
depends on the generator's phrasing. Written by the same AI that built the project, before any retrieval run on it.

## Sensor models (ml/pipeline.py, v2)

* **Train:** domain-randomized synthetic corpus (`ml/training_corpus.py`): 168 runs, 6 classes (healthy x2), each run
  with its own bearing (the NASA rig bearing ZA-2115 is excluded), speed, sampling rate, resonance, noise level and
  nuisance behaviour (noise drift, run-in, random knocks, speed steps). 80 % of runs (whole runs) fit the models.
* **Validation:** the other 20 % of corpus runs; used only to choose the alarm quantiles (IF q0.99, per-feature
  limits q0.999).
* **Test:** the 14 casebook sensor runs (different simulator configuration, never used for fitting or thresholds).
* **Real data:** NASA IMS runs are scored only (`docs/research/ims_real_data.md`).
* **Features:** each model feature as log(value / median of the run's first 20 %), so a machine is compared with its
  own early life rather than with absolute simulator levels.
* v1's "temporal hold-out" (fit first 70 %, test last 30 % of each run) was removed: the first 70 % contains only healthy
  windows, so it trained a one-class classifier and its 0.14 score measured nothing useful.
