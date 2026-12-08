# Architecture

```
Browser (React 18 · TS · Vite · Tailwind · R3F/three · ECharts · TanStack)
   │  typed client generated from OpenAPI (src/api/schema.d.ts)        SSE: /investigations/{id}/stream
   ▼
FastAPI (apps/api) ── JWT + RBAC (clearance pushed into every store) ── structured JSON logs · /healthz · /readyz
   │
   ├── Canonical store: SQLite (lite) │ PostgreSQL (full) — SQLAlchemy 2 + Alembic   ← source of truth
   ├── Dense index:     NumPy cosine  │ Qdrant              (BAAI/bge-small-en-v1.5, ONNX/fastembed)
   ├── Lexical index:   in-proc BM25  │ OpenSearch
   ├── Temporal graph:  NetworkX      │ Neo4j (Neo4jSync, MERGE on stable IDs)
   ├── Object store:    data/runtime/objects (filesystem volume │ MinIO)
   └── Jobs:            thread pool    │ Arq + Redis
        │
        ├── services/ingestion   validate → SHA-256 dedupe → parse (pypdf/pdfplumber/python-docx) → OCR fallback (RapidOCR)
        │                        → chunk with exact spans → rule/gazetteer entity extraction + linking → review queue → index
        ├── services/retrieval   query parsing → pre-filtered dense + BM25 → SQL structured → graph expansion → temporal/config
        │                        compatibility → cross-encoder rerank (MiniLM) → outcome-aware ranking → explainability object
        ├── services/graph       Asset, Component(valid_from/to), Incident, Symptom, FailureMode, CauseHypothesis,
        │                        Intervention, Outcome, Document, SensorEvent, TechnicianRole, Location
        ├── services/investigation  LangGraph StateGraph: START→CONTEXT→SENSOR_ANALYSIS→RETRIEVAL→HYPOTHESIS→EVIDENCE_CHECK
        │                        →(NEED_MORE_DATA→RETRIEVAL ×1)→REPORT→HUMAN_REVIEW; LEARNING on review; scenarios (counterfactual)
        ├── services/verification claim key-fact matching with negation scope → supported / unsupported / conflicting
        ├── services/sensor_pipeline + ml/  features (time, FFT bands, envelope at BPFO/BPFI/BSF), threshold, IsolationForest,
        │                        RandomForest, MLflow (SQLite store), sensor events
        └── services/llm         offline deterministic (default) · Groq / Gemini free-tier presets · OpenAI-compatible — rephrases verified claims; output re-checked
```

## Decisions

| Decision | Choice | Why |
| --- | --- | --- |
| Profiles | `lite` default, `full` via docker-compose | The development machine had no running Docker engine and 16 GB RAM; every capability runs embedded, the full stack is optional. |
| Worker | Arq (full) / thread pool (lite) | Arq is asyncio-native and small; jobs are I/O-bound with light CPU. Same job functions in both. |
| DB sessions | sync SQLAlchemy in FastAPI's threadpool | Blocking DB calls never stall the event loop; streaming endpoints are async and poll through `run_in_threadpool`. |
| Models | fastembed ONNX (bge-small 384-d, MiniLM cross-encoder) | ~150 MB total, CPU only, no torch. Deterministic hash / lexical fallbacks are reported when used. |
| LLM | offline deterministic by default | Owner has no paid key and does not want a local LLM. Free hosted Groq / Gemini presets (key only) or any OpenAI-compatible endpoint are optional; they only rephrase verified claims, and a narrative that adds unverified IDs, numbers or failure modes is discarded. |
| Leakage control | `available_at` on every index item and graph node | Each fact is visible only after it was known (report time, action time, end of observation window). Applied in every config. |
| Access control | clearance filter inside each store | SQL `WHERE`, vector mask, BM25 posting filter and graph traversal filter — never a post-filter. |

## Retrieval score

`score = Σ w_f · f` over enabled features (`config/retrieval/experiments.yaml`):
`sem` (dense cosine, min-max), `lex` (BM25 / max), `rerank` (sigmoid of cross-encoder logit), `asset`, `comp`, `time`
(configuration validity + month match), `context` (symptom Jaccard + load similarity), `graph` (relation strength),
`outcome` (intent-dependent outcome relevance, only outcomes known at query time), `evidence` (verification source,
observation window, confirmed cause). Weights are versioned in `config/retrieval/weights.yaml` and tuned on the dev split.

## Bundle and performance budget

Route-level code splitting: every page is `React.lazy`; three/R3F/postprocessing/ECharts are separate chunks loaded
only by routes that use them. One canvas is mounted per route. Performance mode drops post-processing, shadows and flow
particles and renders at DPR 1. `PerformanceMonitor` lowers DPR automatically on sustained frame drops.
