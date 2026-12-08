# Data dictionary and provenance

## Provenance statement

**Maintenance history (assets on site S-KW, incidents, interventions, outcomes, documents) is SYNTHETIC** (`provenance = "synthetic"`), produced by
`scripts/seed.py` from documented rules with a fixed seed (`FI_SEED=20260101`). It is not real operational history and
must not be presented as such. Records created through the UI or API carry `provenance = "user_uploaded"`.
Vibration comes from two sources: a physically motivated simulator (`services/sensor_pipeline/simulator.py`, synthetic)
and the **NASA IMS bearing run-to-failure dataset** (`scripts/import_ims.py`, `provenance = "real_public"`, site S-IMS,
assets MTR-901…905, Rexnord ZA-2115 geometry, 20 kHz, 2000 rpm). IMS records no temperature, load or per-snapshot labels.

## Generation rules (services/casebook)

| Entity | Count | Rule |
| --- | --- | --- |
| Site / lines | 1 / 3 | Kestrel Works (fictional); L1 stock prep, L2 cooling water, L3 drying & ventilation |
| Assets | 42 | motors, pumps, gearboxes, fans; fictional manufacturers; real ISO bearing designations with standard geometry |
| Components | ~327 | 5–7 per asset, `valid_from`/`valid_to` history; every replacement creates a new version (≈70 swaps) |
| Incidents | 168 | 116 primary + follow-ups; failure mode drawn per asset type; 76 % clear, 12 % contradiction, 12 % insufficient |
| Interventions / outcomes | ~163 | action from `ACTION_POLICY`, outcome from `OUTCOME_MATRIX` (domain.py); unknown when not verified |
| Follow-ups | — | recurrence / temporary / no improvement / worsened outcomes schedule a recurrence incident (`recurrence_of`) |
| Documents | 106 | work orders (DOCX), inspection reports (PDF + tables), vibration surveys, manual excerpts with applicability, 4 scanned field notes (OCR), shift logs, 2 confidential warranty claims, 1 injection-test vendor bulletin |
| Contradictions | 14 | work order "Suspected cause" ≠ inspection report "Confirmed cause" |
| Sensor runs | 14 assets × 120 windows | 5 healthy, 6 degrading, 3 failed; 8192 Hz, 0.5 s windows, daily captures |
| Benchmark questions | 152 | 7 categories; see `benchmark_split.md` |

## Key tables (PostgreSQL / SQLite)

| Table | Important fields |
| --- | --- |
| assets | asset_id PK, asset_type, model, line_id, commissioned_at, criticality, access_level, provenance |
| components | component_id PK, asset_id, component_type, position, part_number, valid_from, valid_to, replaced_by, spec (bearing geometry, fault orders) |
| incidents | incident_id PK, asset_id, component_id, observed_at, reported_at, symptoms, severity, status, operating_context, confirmed_failure_mode_id, recurrence_of, review_status, retrievable |
| cause_hypotheses | status ∈ suspected / confirmed / ruled_out / unknown, source (casebook / human_review) |
| interventions / intervention_outcomes | action_type, performed_at; outcome_label, observation_start/end, recurrence_window_days, verification_source |
| documents / document_pages / document_chunks | file_hash (unique, idempotency), provenance, access_level, authored_at, applicability; page text + method (text/ocr/docx); chunk span_start/span_end |
| extracted_entities | entity_type, value, normalized, confidence, method, review_status (accepted/pending/corrected/rejected) |
| sensor_files / sensor_windows / sensor_events | sampling_rate, units, quality report; features JSON, synthetic label, model outputs; contiguous anomaly runs |
| investigations / investigation_events / claims / evidence_links / reviews | workflow state + report; SSE event log; claim verdicts; claim-to-source ledger; engineer decisions |
| benchmark_questions / benchmark_runs / benchmark_results | expected evidence, answer elements, abstention condition, split; stored metrics per run and per question |
| audit_events | actor, action, entity, payload — logins, views of documents, exports, reviews, uploads, searches |

## Units

Acceleration `g`, velocity `mm/s RMS (10–1000 Hz)`, speed `rpm`, load `%`, temperature `°C`, frequency `Hz`.
Envelope features are ratios of the envelope-spectrum peak at the defect frequency to the envelope-spectrum median.
