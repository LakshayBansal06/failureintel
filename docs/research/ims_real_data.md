# Real data: NASA IMS bearing run-to-failure

Source: [NASA Open Data — IMS Bearings](https://data.nasa.gov/dataset/ims-bearings) (Center for Intelligent Maintenance Systems, University of Cincinnati). Provenance in the app: `real_public`. Imported by `python scripts/tasks.py import-ims`.

The sensor models (v2) were trained only on a domain-randomized SYNTHETIC corpus and are applied here unchanged: no parameter, threshold or feature was fitted on IMS. IMS has no per-snapshot labels, so this is not an accuracy score. It shows (a) how early each detector raises a sustained alarm (3 consecutive flagged snapshots) before the documented end-of-test failure, (b) how often it flags a control bearing with no documented failure, and (c) what the classifier says in the last 10 % of each run.

**Disclosure.** v2 was designed after v1 failed on this data (v1 flagged 74–100 % of snapshots with Isolation Forest, including the control bearing). The fix (scale-free features relative to each run's own early life, a randomized training corpus with nuisance behaviour) was chosen and validated on synthetic data only, but knowing v1's failure mode informed it. IMS is therefore no longer a fully blind test; a new public dataset would be needed for that.

| Asset | Run (h) | Documented failure | Threshold: flagged / alarm h before end | Isolation Forest: flagged / alarm h before end | Classifier, last 10 % |
|---|---|---|---|---|---|
| MTR-901 | 827.6 | inner_race | 22% / 204.8 | 8% / 41.1 | healthy 18, unbalance 8, misalignment 2 |
| MTR-902 | 827.6 | rolling_element | 17% / 115.8 | 16% / 119.8 | healthy 24, unbalance 4 |
| MTR-903 | 163.8 | outer_race | 13% / 24.5 | 20% / 47.2 | outer_race 22, healthy 2, unbalance 1 |
| MTR-904 | 163.8 | none (control) | 5% / — | 0% / — | healthy 23, unbalance 2 |
| MTR-905 | 1073.3 | outer_race | 4% / 13.8 | 3% / 23.8 | healthy 21, outer_race 6, unbalance 5 |

## Reading

- **Detection transfers.** Both detectors raise a sustained alarm before every documented failure, and neither raises a sustained alarm on the control bearing (MTR-904). v1 flagged 42 % (threshold) and 100 % (Isolation Forest) of the control bearing's snapshots.
- **Fault naming transfers only partly.** The classifier names the outer-race failure of test 2 correctly in most final snapshots, but mostly says `healthy` (and sometimes `unbalance`) for the test 1 inner-race / rolling-element failures and the test 3 outer-race failure. Sim-to-real fault classification is not demonstrated in general; the app shows the class only as a hint with its probability.
- Five real runs are too few to estimate false-alarm rates; these numbers show behaviour, not certified performance.

## Notes

- Snapshots are subsampled (every 4th–20th file, final snapshot always kept) and truncated to 8 192 samples (0.41 s).
- Envelope features use a 3–8 kHz demodulation band for this rig: the 0.15–0.40 × fs rule that the training corpus also uses, applied to the rig's 20 kHz sampling rate, not from the failure labels.
- IMS records no temperature or load; the app shows them as not recorded.
- Only the documented end-of-test failures are created as incidents; no symptoms, interventions or outcomes are invented.
