# UI inventory (maintained; drives `apps/web/e2e/*.spec.ts`)

Every interactive element below is exercised by Playwright. Every test fails on any console error, console warning,
failed network request (except navigation aborts), HTTP 5xx or unhandled promise rejection.

| Route | Element | Expected result | Test |
| --- | --- | --- | --- |
| /login | role card buttons | fills email | journey |
| | email / password / Sign in | JWT session, Overview loads | journey |
| shell | Ctrl+K palette, search, asset option | navigates to /assets?asset=… | shell |
| | `?` help overlay, Esc | dialog opens / closes | shell |
| | theme button, `t` | `data-theme` toggles dark ↔ light | shell |
| | performance button, `p` | perf mode toggles | shell |
| | rail collapse / expand, `[` | rail width changes | shell |
| | `g m` sequence | navigates to /memory | shell |
| | account menu → Sign out | menu item visible | shell |
| / | KPI strip | numbers from /fleet/summary | overview |
| | hero time scrubber (Home/End), Play/Pause | window changes, readouts update | overview |
| | monitored-asset select | hero switches asset | overview |
| | attention ranking row | asset inspector opens; Esc closes | overview |
| | chart Export PNG | PNG download | overview |
| | 3D bearing hover/click part | tooltip with failure modes & incidents; part card | manual + fps probe |
| /assets | tree filter, tree item | URL ?asset= changes | assets |
| | Iso / Front / Section presets | camera transitions, section clip | assets |
| | Explode / Collapse, explode slider | parts separate | assets |
| | tabs: configuration history / asset history / component table | panels switch | assets |
| | component row | component card with versions and incidents | assets |
| | timeline incident tick | incident inspector | assets |
| | table CSV export | download | assets |
| /graph | node-type checkboxes, provenance segmented | visible node count changes | graph |
| | find & fly to | node selected, camera flies | graph |
| | shift-click two nodes → Compute path | path list (API verified) | graph |
| | 3D / 2D / Table | view switches; table row → inspector | graph |
| | as-of scrubber | graph grows over time | graph |
| /sensors | monitored asset list | waterfall + charts reload | sensors |
| | 0–1 kHz / 0–4 kHz | waterfall band changes | sensors |
| | tabs spectrum / envelope / model / events | panels switch | sensors |
| | trend slider brush, click point | range + selected capture change everywhere | sensors (manual brush) |
| | For this window | similar cases with "why retrieved" | sensors |
| /investigations | New → incident form (asset, component, title, observation, symptoms, severity) | incident + investigation created | journey |
| | queue Run | investigation starts | journey (via form) |
| | live state ribbon + event log (SSE) | states stream to REPORT | journey |
| | report tab hypotheses, evidence chips | inspector opens at cited source | journey |
| | Evidence tab citation | inspector | journey |
| | Review tab (cause, intervention, outcome, window, source) | review stored, memory updated | journey |
| | Scenario tab compare | estimate or refusal | API test |
| | Export PDF / JSON | downloads | journey |
| /memory | outcome / severity / asset type / cause filters | timeline + ledger filter | memory |
| | Search / Ask modes, sample questions, config, as-of | results / verified answer or abstention | memory |
| | why retrieved | contribution bars | sensors, memory |
| | ledger row | incident inspector | memory |
| /evidence | document list row, Citable spans / Entities | viewer highlights | evidence |
| | Claims, Contradictions tabs | tables | evidence |
| | Audit log filters (manager+) | filtered events | evidence |
| /benchmark | config chips, split, Run | runs queued → finished | benchmark journey |
| | Compare / Per category / Latency / All runs / Questions / Model versions | charts and tables | benchmark, journey |
| /ingestion | drop zone / file chooser, kind, access level, doc type, asset | job runs; duplicate detected | ingestion |
| | entity queue accept / correct / reject, status filter | entity reviewed | ingestion |
| /settings | theme, performance switch, shortcuts | applied | settings |
| /design | component library controls | toasts etc. | settings |
| RBAC | engineer: no audit tab, no benchmark Run | elements absent | rbac |
