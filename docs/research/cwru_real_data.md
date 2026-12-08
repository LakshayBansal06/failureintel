# Real data, part 2: CWRU seeded bearing faults

**Provenance:** real public data from the Case Western Reserve University Bearing Data Center
(<https://engineering.case.edu/bearingdatacenter>). It is not synthetic, and nothing in it was relabelled.

**Script:** `python -m scripts.eval_cwru`. Raw results are in `evaluation/sensor_models/cwru_results.json`.

## Why a second dataset

NASA IMS (see [ims_real_data.md](ims_real_data.md)) tests whether the detectors notice a bearing wearing out over weeks, and how early. It has only 4 documented failures, and its per-snapshot labels are not known.

CWRU tests something different. Each bearing has one known, seeded fault: an inner-race, ball (rolling element) or outer-race defect of 0.007, 0.014 or 0.021 in, cut by EDM. So CWRU checks two things:

- whether the detectors flag a damaged bearing
- whether the classifier names the right fault type on a real rig it has never seen

## Data used

| Item | Value |
|---|---|
| Sensor | drive-end accelerometer, 12 kHz |
| Bearing | SKF 6205-2RS JEM |
| Motor loads | 0–3 hp (1797–1730 rpm) |
| Files | 40: 4 healthy baselines (97–100), plus 36 fault files (inner race, ball, outer race @6:00 × 3 sizes × 4 loads) |
| Download size | about 125 MB, into `data/external/cwru/` (git-ignored) |
| Defect multiples | from the site's Bearing Information page: BPFI 5.4152, BPFO 3.5848, FTF 0.39828, rolling element 4.7135. The rolling-element value is 2 × the ball-spin frequency (2.357) computed from the published ball and pitch diameters. |

## Protocol

The protocol was fixed before the results were seen, and nothing was tuned afterwards.

- **Models:**
  - learned-limit detector `threshold-v2`
  - Isolation Forest `isoforest-v2`
  - Random Forest `rf-fault-v2`

  All three were trained **only** on the domain-randomized simulator corpus. Nothing was fitted on CWRU: no thresholds, priors or scaling.
- **Windows:** 8192 samples (0.68 s), non-overlapping. The envelope band comes from the sampling-rate rule used everywhere (0.15–0.40 × fs = 1.8–4.8 kHz).
- **Baseline:** median features of the first half of the healthy recording at the same load. The second half of that recording is the healthy hold-out.

  This differs from IMS. In CWRU each fault is a separately installed bearing, so the baseline is the rig's healthy state at that load, not the same bearing's early life. That makes detection easier here than in the field.
- **Detection:** a window counts as detected if either detector flags it. This is the same rule the app uses for events.
- **Classification:** scored on fault windows only. Predicting "healthy" for a fault window counts as a miss.

## Results

| Metric | Value |
|---|---|
| False alarms on the healthy hold-out (105 windows) | **1.0 %** |
| Fault windows detected (36 files) | **100 %**, at every size and load |
| Window accuracy, fault type (inner race / outer race / ball) | **0.51** |
| Macro-F1 over the 3 fault types | **0.60** |
| F1: inner race / outer race / ball | **0.82 / 0.78 / 0.19** |
| Majority vote per file is the right type | 21 of 36 (0.58) |

**Confusion matrix (windows).** Rows are the true fault and columns are the predicted class.

| true \ predicted | outer race | inner race | ball | healthy |
|---|---|---|---|---|
| outer race | 110 | 2 | 0 | 56 |
| inner race | 0 | 128 | 0 | 41 |
| ball | 3 | 13 | 18 | 134 |

## What this means

- **Detection transfers.** The detectors flag every damaged bearing and almost never flag the healthy one, with no tuning on this rig. Treat this as an easy test, for the baseline reason given in the Protocol section.
- **Naming the fault transfers only partly.** Inner- and outer-race faults are usually named correctly. Ball faults mostly are not: the classifier calls them "healthy" while the detectors still flag them as abnormal. In the app that shows up as an "Unclassified anomaly" event, not a wrong fault name.

  Ball faults are also the hardest CWRU class in the published literature, for example Smith & Randall's 2015 benchmark study of this dataset. Our simulator's ball-fault model (impulses at 2 × ball spin, modulated by the cage frequency) is too idealised for this rig.
- **Outer race 0.014 in** is the weakest outer-race size: 3 of 4 files are voted "healthy" or "inner race". This file group is also reported as atypical in the literature. We report it as it is and do not drop it.

## What we did not do

- No training, threshold choice or feature selection on CWRU. If CWRU were used to improve the ball-fault simulator, these numbers could no longer be reported as transfer results.
- No fan-end or 48 kHz data, no 0.028 in faults, and no outer-race files at 3:00 or 12:00. These are possible next steps.
