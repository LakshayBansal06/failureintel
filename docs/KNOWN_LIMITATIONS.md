# Known limitations

Honest list of what is synthetic, simplified, substituted or not tested. Read this before quoting any result.

## Data
- **Maintenance history is synthetic.** Assets on the Kestrel Works site, incidents, interventions, outcomes and documents
  come from `scripts/seed.py` with a fixed seed; no real public maintenance-history dataset exists.
- **Real sensor data: NASA IMS bearing run-to-failure** (`python scripts/tasks.py import-ims`, provenance `real_public`):
  5 bearing runs from 3 tests on the IMS rig (assets MTR-901…905, line L9), subsampled and truncated to 0.41 s per
  snapshot. IMS has no temperature, load or per-snapshot labels; the app shows them as not recorded. Only the documented
  end-of-test failures are created as incidents.
- **Sensor models (v2) are trained on synthetic data only**: a domain-randomized simulator corpus
  (`ml/training_corpus.py`, 168 runs with varied bearings, speeds, sampling rates, resonances, noise and nuisance
  behaviour). On real IMS runs both detectors raise sustained alarms before all four documented failures and none on
  the control bearing, but the classifier names the documented fault type only for IMS test 2. No parameter was fitted
  on IMS, but v2 was designed after seeing v1 fail there, so IMS is no longer a fully blind test. Five real runs are too
  few to estimate false-alarm rates. See `docs/research/ims_real_data.md`.
- **Benchmark questions are template-generated** from the synthetic ground truth. They are not human-adjudicated and
  share vocabulary with the documents, which favours lexical retrieval. The `reworded` split (hand-rewritten test
  questions) measures how much scores depend on that wording, but it was written by the same AI that built the project.
  Results measure the pipeline on this casebook, not field performance.
- **Independent question test: the blind result is poor.** On 50 questions written outside the codebase, the first
  run was fully right on 4 of 50, against 0.88 internal answer correctness. Generic fixes raised it to 22 of 50, but
  that was measured after seeing the questions, so it is not blind. Procedures, sensor readings and spec questions still
  fail, and the grading was done by the project author. See `docs/INDEPENDENT_EVAL.md`.
- **Second real dataset: CWRU seeded faults** (`python -m scripts.eval_cwru`, evaluation only, not imported into the
  app). Fault windows detected 100 % at 1 % false alarms, but CWRU's baseline is the rig's healthy state at the same
  load, which makes detection easier than in the field. The classifier names inner- and outer-race faults well
  (F1 0.82 / 0.78) and mostly misses ball faults (F1 0.19). See `docs/research/cwru_real_data.md`.
- **E2E tests write to the dev database.** The incidents they file are hidden afterwards (provenance `e2e_test`,
  `scripts/clean_e2e.py`), not deleted.
- Synthetic sensor labels (`label_synthetic`) exist only because the data is generated; real data would not have them.

## Infrastructure
- **Verified profile is `lite`** (SQLite, NumPy vector index, in-process BM25, NetworkX graph, thread-pool jobs).
  The machine used for development had the Docker CLI but no running engine, so the **`full` profile** (PostgreSQL,
  Qdrant, OpenSearch, Neo4j, Redis/Arq, MinIO; `docker-compose.yml`, adapters in `services/retrieval/stores.py`,
  `services/graph/store.py::Neo4jSync`) **was written but not executed here**. Its tests are not part of the passing suite.
- MinIO is in the compose file; the object store used by the code is the filesystem volume in both profiles.
- Docling is not installed (it pulls torch and large models). Parsing uses pypdf + pdfplumber + python-docx with a
  RapidOCR (ONNX) fallback for image-only pages; layout understanding is basic.
- `make` is not available on Windows; `fi.ps1` and `scripts/tasks.py` provide the same targets.

## Models and reasoning
- **LLM:** default is the offline deterministic mode (extractive + templates). No LLM was called in any reported result.
  Free hosted providers (Groq, Google Gemini presets) and any OpenAI-compatible endpoint are implemented, and
  `python scripts/tasks.py llm-check` tests a configured key, but no live call was made here (no key available). The
  LLM only rewrites verified claims; a narrative adding any ID, number or failure mode not in those claims is
  discarded (`services/llm/provider.py::grounded`). Local Ollama is intentionally not wired in, at the owner's request.
- **Claim verification is lexical**: key-fact matching (IDs, failure modes, actions, outcomes, "confirmed") with a
  negation window. It is not semantic entailment and can be fooled by paraphrase. The answer-quality metric
  `claim_support_rate` uses the same verifier, so it is not independent; `citation_precision_gt` uses ground-truth IDs.
- Hypothesis scores are an uncalibrated weighted sum (precedent, symptoms, sensor pattern, documents); calibration was not
  measured and the UI says so.
- **Question-type detection** is phrase rules plus a semantic fallback (nearest dev-split example questions, embedding
  similarity; `services/retrieval/intent.py`). On the reworded test questions it recognises 47 of 53 types (rules
  alone: 34). The fallback was added after the reworded benchmark exposed the gap; its settings were chosen on dev only.
  Answers are still assembled from templates per question type, so a misread question type gives a wrongly shaped answer.
- Entity extraction is rule/gazetteer based; there is no learned NER. Fuzzy/unlinked/OCR mentions go to a review queue.
- The counterfactual module is descriptive matched comparison on two strata variables; no propensity model. It refuses
  below 5 known outcomes per arm or 50 % overlap.
- The v1 "temporal hold-out" score (macro-F1 0.14) was a broken test: the first 70 % of every run contains only
  healthy windows, so that classifier was trained on one class. v2 replaces it with a held-out test on runs from a
  different simulator configuration. Synthetic scores remain optimistic because the generator makes classes separable.
- Detectors alarm a few windows *after* the first window labelled faulty (synthetic labels start at severity 0.15,
  before the signal is clearly visible); see `test_median_lead_windows` in the benchmark report.
- The "risk index" on the overview is a documented heuristic, not a failure probability.

## Product
- RBAC is role → clearance (internal / restricted / confidential); site-level scoping is modelled (`users.site_ids`) but
  there is only one site.
- Secrets in `.env.example` are placeholders; the demo password is for local demonstration only.
- The time "now" for analytics is the data horizon (latest incident), because the synthetic history ends in Dec 2025.
- Frame-rate numbers in the verification report were sampled on this development machine (integrated GPU, headed
  Chrome) and will differ elsewhere. The 5,000-node graph target was not load-tested; the seeded graph has ~1,300 nodes.
- Responsive layouts target desktop first; tablet widths stack panels, phones are not supported.
- Not tested: multi-user concurrency, large uploads near the 20 MB limit, PostgreSQL migrations, Arq worker, Neo4j sync.
