# Demo script (≈3 minutes)

Prereq: `python scripts/tasks.py dev` running; open http://localhost:5173.

1. **0:00 Login.** Click the *engineer* role card, type the demo password, Sign in. Point at the header chips:
   "synthetic data" and "Offline deterministic mode" — no LLM key, no local model.
2. **0:15 Overview.** The Living Bearing is the DE bearing of the selected monitored asset. Choose a *failed* asset
   (e.g. MTR-204). Drag the time scrubber back to the start: speed, RMS, kurtosis and the ISO velocity gauge are the real
   sensor windows; vermilion ticks are anomaly flags. Play forward: the rolling elements heat up as the envelope 2×BSF
   peak grows. Hover the races/elements to see failure modes and linked incidents; click one to open them.
3. **0:45 Asset Explorer.** Explode the assembly, switch to Section view, click the DE bearing: configuration history
   shows every bearing version with `valid_from/valid_to`, incident ticks per version — history is never overwritten.
4. **1:05 Sensor Intelligence.** Pick a degrading asset. Brush the trend slider to the last three weeks — the waterfall
   dims outside the range; BPFO/BPFI/BSF markers sit on the peaks. Open *Envelope*, then *For this window*: similar
   historical cases retrieved **as of that capture**, each with "why retrieved" contributions.
5. **1:30 Investigation.** *New* → asset FAN-310, DE bearing, "grinding", "impacting" → Create & investigate. Watch the
   ribbon stream START → … → EVIDENCE_CHECK (possibly NEED_MORE_DATA → RETRIEVAL) → REPORT. Show the constellation
   (cyan supports, vermilion contradicts, hollow = missing info), the uncalibrated scores and the abstention banner when
   evidence is thin. Click a citation → exact source span.
6. **2:10 Review & learning.** Review tab: actual cause, intervention, outcome, window, verification source → Submit.
   Failure Memory: search the same description — the new incident is now retrievable (it was not before review).
7. **2:30 Benchmark.** Compare B0–B5 and the ablations on dev and held-out test; read the "did outcome-aware ranking
   help?" line — it is reported even when the answer is no. Export the investigation report (PDF/JSON).
8. **2:50 Close** on Evidence & Audit (manager role): contradictions table and the audit log of every view, export and review.
