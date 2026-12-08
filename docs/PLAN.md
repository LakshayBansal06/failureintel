# FAILUREINTEL — Build plan

Source of truth: `docs/blueprint.pdf` (27 pages) and the master build prompt. Where they conflict on safety or honesty, the stricter rule wins.

## Environment constraints discovered at start (2026-12-08)

| Constraint | Consequence |
| --- | --- |
| Windows 11, 16 GB RAM, 8 cores, no GPU | Small CPU-only ONNX models only (BGE-small, MiniLM cross-encoder). No torch. |
| Docker CLI present, **Docker engine not running** | The Docker Compose "full" profile is written but the verified path is the **lite profile** (embedded stores). |
| No `make` on Windows | `Makefile` delegates to `scripts/tasks.py`; `fi.ps1` exposes the same targets on PowerShell. |
| Owner has **no paid LLM API key** and **does not want a local Ollama model** | Default LLM mode is **offline deterministic** (extractive + templates). An optional `openai_compatible` provider (works with free-tier OpenAI-compatible endpoints) exists but is off by default. Ollama is intentionally not wired. |

## Two runtime profiles behind one interface

| Concern | `lite` (default, verified here) | `full` (docker-compose) |
| --- | --- | --- |
| Canonical store | SQLite via SQLAlchemy 2 (same models, Alembic migrations) | PostgreSQL 16 |
| Dense vectors | NumPy matrix index (cosine, payload filters) persisted to disk | Qdrant |
| BM25 | In-process Okapi BM25 index persisted to disk | OpenSearch |
| Graph | NetworkX MultiDiGraph rebuilt from canonical store | Neo4j |
| Object storage | Filesystem volume `data/runtime/objects` | Filesystem volume (MinIO optional) |
| Jobs | In-process thread worker with persisted `ingestion_jobs` rows | Arq + Redis worker |

PostgreSQL/SQLite is always the source of truth; every other store is a derived index keyed by the same stable IDs (`INC-0001`, `DOC-…`, `CHK-…`). Indexes can be rebuilt with `tasks.py reindex`.

**Worker choice:** Arq (asyncio-native, small, Redis-backed) over Celery — the API is asyncio-first and jobs are I/O + light CPU. In lite mode the same job functions run in a bounded thread pool.

## Phases and gates

| Phase | Scope | Gate |
| --- | --- | --- |
| 0 Scaffold | monorepo, compose, tasks runner, CI, tokens, `/design` route | API `/readyz` green; web builds with 0 TS / 0 lint errors |
| 1 Data | schema, migrations, deterministic seed, ingestion with provenance, parsing + OCR fallback | idempotent re-upload test; seeded counts ≥ Section 3 targets |
| 2 Retrieval | B0–B5, explainability, benchmark runner | all configs stored on dev split; leakage test |
| 3 Graph/temporal | graph sync, config-validity, multi-hop | temporal + multi-hop tests |
| 4 Agents/verification | LangGraph workflow, SSE, verifier, abstention, injection safety | 10 benchmark cases end-to-end; abstention + injection tests |
| 5 Sensor ML / counterfactual | features, threshold, IsolationForest, RandomForest, MLflow, scenario refusal | reproducible training; split documented |
| 6 Frontend | design system, 8 pages + ingestion/settings/login, 3D scenes on real API | Section 10 checklist |
| 7 Hardening | RBAC across stores, upload validation, docs, held-out eval, ablations | Section 10 in full |

## Dependency choices

- Backend: FastAPI, Pydantic v2, SQLAlchemy 2 (sync sessions in FastAPI's threadpool; SSE endpoints are async), Alembic, PyJWT + bcrypt, LangGraph.
- Parsing: pypdf + pdfplumber (tables) + python-docx; OCR fallback: pypdfium2 render → RapidOCR (ONNX). Docling is supported as an optional parser but not installed by default (it pulls torch and ~1 GB of models).
- Retrieval models: `fastembed` (ONNX) with `BAAI/bge-small-en-v1.5` and `Xenova/ms-marco-MiniLM-L-6-v2`. Deterministic fallbacks (hashed n-gram embeddings, lexical-overlap reranker) are used when models are unavailable and in unit tests; the active backend is reported in every benchmark run.
- ML: scikit-learn (IsolationForest, RandomForest), MLflow file store.
- Frontend: React 18, TypeScript strict, Vite, Tailwind 3 with custom tokens, Radix primitives, TanStack Query/Table/Virtual, React Router, Zustand, RHF + Zod, ECharts, cmdk, Framer Motion, three + R3F + drei + postprocessing, openapi-typescript + openapi-fetch.

## Risks

1. Scope: eight 3D-heavy pages plus a full RAG stack. Mitigation: every page is built against real endpoints first, 3D second; anything not working is not rendered.
2. Synthetic data makes outcome-aware ranking easy to over-claim. Mitigation: held-out split by asset and time; report whatever B5 vs B4 shows, including no gain.
3. Full profile is not runnable on this machine today. Mitigation: adapters are written against the same interface and covered by `@pytest.mark.full` tests; documented in `KNOWN_LIMITATIONS.md`.
4. WebGL performance on integrated GPUs. Mitigation: instancing, adaptive DPR, performance mode, 2D alternatives.
