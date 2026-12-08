# Progress

| Phase | Status | Evidence |
| --- | --- | --- |
| 0 Scaffold | done | monorepo, tasks.py/Makefile/fi.ps1, compose, CI, tokens, /design route; /readyz green (lite) |
| 1 Data | done | deterministic seed meets all Section 3 targets; idempotent re-upload test passes |
| 2 Retrieval | done | B0–B5 + ablations run; leakage test passes (B0, B5) |
| 3 Graph/temporal | done | configuration-validity and multi-hop tests pass |
| 4 Agents/verification | done | 10 benchmark incidents end-to-end; abstention on all insufficiency questions; injection test passes |
| 5 Sensor ML / counterfactual | done | reproducible training in seed; split documented; scenario refusal test |
| 6 Frontend | done | 11 routes, 5 3D scenes; tsc/eslint/prettier clean; Vitest 6/6; Playwright pages + journey pass |
| 7 Hardening | in progress | full benchmark run and report generation; full Docker profile not executable here (see limitations) |
