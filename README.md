# FAILUREINTEL

**Remember failures. Understand causes. Prevent recurrence.**

A temporal, evidence-grounded failure-intelligence system for rotating machinery and bearings: hybrid retrieval over
maintenance history with outcome-aware ranking, a temporal knowledge graph, sensor analytics, a controlled LangGraph
investigation workflow with claim-level verification and abstention, and a 3D "forensic control room" interface.

> Decision support only. No procedure is approved by the system; qualified engineers review every finding.
> Maintenance history is **synthetic**. Vibration models are tested on **two real public datasets**: NASA IMS run-to-failure data and CWRU seeded bearing faults. Provenance is labelled throughout the UI.

![Overview](docs/screenshots/overview-dark.png)

**Demo video (2 min, silent with captions):** [docs/media/failureintel-demo.webm](docs/media/failureintel-demo.webm).
It is recorded from the running app by `npx playwright test -c playwright.demo.config.ts` in `apps/web` and is read-only.

## The problem

Repeated failures happen because prior incidents and — crucially — the *outcomes* of past repairs are hard to find.
Similarity search treats "bearing replaced → recurred in 3 weeks" the same as "bearing replaced → verified successful".
Equipment configuration changes over time, so old guidance may no longer apply, and conclusions need traceable evidence.

## What it does

| Capability | Where |
| --- | --- |
| Ingestion with SHA-256 idempotency, PDF/DOCX/TXT parsing, OCR fallback, exact citable spans, entity extraction + review queue, prompt-injection screening | `services/ingestion`, Ingestion page |
| Retrieval B0–B5: BM25, dense (BGE-small), hybrid, cross-encoder rerank, structured + graph + temporal/configuration filters, outcome-aware ranking, per-feature explainability | `services/retrieval`, Failure Memory |
| Temporal knowledge graph (assets, component versions, incidents, interventions, outcomes, documents, sensor events) with as-of visibility | `services/graph`, Knowledge Graph (3D) |
| LangGraph investigation: START → CONTEXT → SENSOR_ANALYSIS → RETRIEVAL → HYPOTHESIS → EVIDENCE_CHECK → NEED_MORE_DATA → REPORT → HUMAN_REVIEW → LEARNING, streamed over SSE | `services/investigation`, Investigations |
| Claim verifier (supported / unsupported / conflicting), contradiction surfacing, abstention | `services/verification` |
| Sensor ML: time/frequency/envelope features, scale-free per-run baselines, learned-limit detector, Isolation Forest, Random Forest trained on a domain-randomized simulator corpus, tested on real NASA IMS runs and CWRU seeded faults, MLflow | `services/sensor_pipeline`, `ml/`, Sensor Intelligence |
| Cautious counterfactual (matched comparison, sensitivity bounds, refusal rules) | `services/investigation/scenarios.py` |
| JWT + RBAC with clearance pushed into SQL, vector, BM25 and graph stores; full audit log | `apps/api`, Evidence & Audit |
| Benchmark runner with stored metrics, ablations, dev/test split, hand-reworded test split, weight tuning on dev only | `evaluation/`, Benchmark page |

## Architecture

See [docs/architecture/README.md](docs/architecture/README.md). In short: FastAPI + SQLAlchemy (SQLite in the default
`lite` profile, PostgreSQL in `full`), NumPy/Qdrant vectors, in-process/OpenSearch BM25, NetworkX/Neo4j graph, React 18
+ TypeScript + Three.js/R3F front end with a typed client generated from the OpenAPI schema.

## Setup

Prerequisites: Python 3.12 (via [uv](https://docs.astral.sh/uv/) or python.org), Node 20+, ~1 GB disk. No GPU, no API
key, no Docker and no local LLM are required for the default profile. The first `setup` downloads two small ONNX models
(~150 MB).

```powershell
.\fi.ps1 setup
```
```powershell
.\fi.ps1 up
```
```powershell
.\fi.ps1 seed
```
```powershell
.\fi.ps1 dev
```

On macOS/Linux use `make setup && make up && make seed && make dev`. Then open http://localhost:5173 and sign in with a
role card (demo password `failureintel-demo`, set via `FI_DEMO_PASSWORD`). API docs: http://127.0.0.1:8000/docs.

Other targets: `test` (pytest, ruff, tsc, eslint, prettier, vitest), `e2e` (Playwright, needs `dev` running),
`benchmark` (tune on dev → run B0–B5 + ablations on dev and test → `docs/BENCHMARK_REPORT.md`), `mlflow`, `reindex`, `gen-api`.

### Real sensor data (NASA IMS)

Download `IMS.zip` (1.06 GB) from [NASA Open Data — IMS Bearings](https://data.nasa.gov/dataset/ims-bearings) into
`data/external/ims/`, then run `.i.ps1 import-ims` (also runs automatically after `seed`). Results of applying the
synthetic-trained models to the real runs: [docs/research/ims_real_data.md](docs/research/ims_real_data.md).

### Real sensor data (CWRU seeded faults)

Download the 40 files listed in `scripts/eval_cwru.py` (12 kHz drive end, about 125 MB) from the
[CWRU Bearing Data Center](https://engineering.case.edu/bearingdatacenter) into `data/external/cwru/`, then run
`.\.venv\Scripts\python.exe -m scripts.eval_cwru`. Results, with nothing fitted on CWRU:
[docs/research/cwru_real_data.md](docs/research/cwru_real_data.md). Detection 100 % of fault windows at 1 % false alarms;
naming the fault works for inner/outer race (F1 0.82 / 0.78) and mostly fails for ball faults (F1 0.19).

### Independent question test

50 questions written outside the codebase (brief: [docs/independent_question_kit.md](docs/independent_question_kit.md))
are in `evaluation/independent/`. Run `.\.venv\Scripts\python.exe -m evaluation.independent.run`. Results before and
after the fixes they prompted: [docs/INDEPENDENT_EVAL.md](docs/INDEPENDENT_EVAL.md).

### LLM options (all optional)

The default **offline deterministic mode** builds every answer and report from verified evidence with templates — no key,
no model download. To let a free hosted model write the report narrative (nothing runs on your PC):

1. Get a free key at [console.groq.com/keys](https://console.groq.com/keys) or [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
2. In `.env`: `FI_LLM_PROVIDER=groq` (or `gemini`) and `FI_LLM_API_KEY=<key>`. `FI_LLM_MODEL` is optional.
3. Check it: `python scripts/tasks.py llm-check`, then restart the API.

The model only rewrites claims that already passed verification. If its text adds any incident/asset/work-order ID,
number or failure mode that is not in those claims, it is discarded and the offline text is used. Any other
OpenAI-compatible endpoint (`FI_LLM_PROVIDER=openai_compatible` + `FI_LLM_BASE_URL`, `FI_LLM_MODEL`) also
works. Free-tier limits and model names change; check the
provider's current terms.

### Full profile (Docker)

`FI_PROFILE=full` in `.env`, then `make up` starts PostgreSQL, Qdrant, OpenSearch, Neo4j, Redis and MinIO from
`docker-compose.yml`. This profile was **not executed** on the development machine — see the limitations.

## Evaluation

Real results from stored runs are in [docs/BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md) and the Benchmark page.
Verification evidence (tests, E2E, accessibility, frame rates, screenshots) is in
[docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md). Blueprint targets are proposals, not achieved results.

## Limitations

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) — notably: synthetic data, template-generated benchmark,
lexical claim verifier, unexecuted full profile, no LLM used in reported results.

## Repository layout

`apps/api` FastAPI · `apps/web` React app · `services/*` ingestion, retrieval, graph, investigation, verification, sensor
pipeline, casebook generator · `ml/` sensor models · `evaluation/` metrics, runner, tuning, report · `config/` retrieval
weights and experiments · `infrastructure/` migrations, Dockerfiles · `tests/` unit + integration · `docs/` everything else.

Demo walkthrough: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).
