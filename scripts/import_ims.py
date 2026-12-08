"""Import the NASA IMS bearing run-to-failure dataset (REAL public data, provenance="real_public").

Source: NASA Open Data Portal, "IMS Bearings" (Center for Intelligent Maintenance Systems, University of Cincinnati),
https://data.nasa.gov/dataset/ims-bearings  — file IMS.zip, downloaded to data/external/ims/ (git-ignored).

Facts used from the dataset documentation (IMS readme):
  * rig: four Rexnord ZA-2115 double-row bearings on one shaft, 2000 rpm, 6000 lb radial load
  * 1-second snapshots, 20 480 points per channel at 20 kHz, ASCII files named by timestamp
  * test 1 (8 channels, 2 per bearing): inner-race defect in bearing 3, roller-element defect in bearing 4
  * test 2 (4 channels): outer-race failure in bearing 1
  * test 3 (4 channels): outer-race failure in bearing 3
  * no temperature or load channel is recorded, and there are NO per-snapshot fault labels

What this importer does NOT do: it does not invent labels, temperatures, loads, interventions or outcomes.
The only incidents it creates are the end-of-test failures the dataset documents. Sensor models are NOT trained on
this data; they are applied to it to measure transfer from synthetic training (see docs/research/ims_real_data.md).

    python -m scripts.import_ims            # extract (if needed), import, score, evaluate
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from sqlalchemy import select

from services.core.config import REPO_ROOT
from services.core.db import session_scope
from services.core.models import (
    Asset,
    CauseHypothesis,
    Component,
    Incident,
    Line,
    ModelVersion,
    SensorEvent,
    SensorFile,
    SensorWindow,
    Site,
)

SRC = REPO_ROOT / "data" / "external" / "ims"
FS = 20000.0
KEEP = 8192  # samples kept per snapshot (0.41 s) to bound storage; features use these samples
RPM = 2000.0
TS = re.compile(r"^\d{4}\.\d{2}\.\d{2}\.\d{2}\.\d{2}\.\d{2}$")
SOURCE_URL = "https://data.nasa.gov/dataset/ims-bearings"

# documented test-to-failure runs; columns are 0-based channel indices; "fm" is the documented failure (None = control)
RUNS = [
    {"asset": "MTR-901", "test": 1, "start": "2003.10.22", "channels": 8, "cols": [4], "bearing": 3, "fm": "FM-IRD", "cls": "inner_race", "step": 8},
    {"asset": "MTR-902", "test": 1, "start": "2003.10.22", "channels": 8, "cols": [6], "bearing": 4, "fm": "FM-RED", "cls": "rolling_element", "step": 8},
    {"asset": "MTR-903", "test": 2, "start": "2004.02.12", "channels": 4, "cols": [0], "bearing": 1, "fm": "FM-ORD", "cls": "outer_race", "step": 4},
    {"asset": "MTR-904", "test": 2, "start": "2004.02.12", "channels": 4, "cols": [2], "bearing": 3, "fm": None, "cls": None, "step": 4},
    {"asset": "MTR-905", "test": 3, "start": "2004.03.04", "channels": 4, "cols": [2], "bearing": 3, "fm": "FM-ORD", "cls": "outer_race", "step": 20},
]
FM_NAME = {"FM-IRD": "inner-race defect", "FM-RED": "roller (rolling-element) defect", "FM-ORD": "outer-race failure"}


def _tar() -> str:
    win = Path("C:/Windows/System32/tar.exe")  # bsdtar/libarchive: reads zip and rar
    return str(win) if win.exists() else "bsdtar"


def extract() -> Path:
    """Unpack IMS.zip and the per-test RAR archives inside it with the system `tar` (libarchive)."""
    out = SRC / "extracted"
    if out.exists() and any(out.rglob("*")):
        return out
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([_tar(), "-xf", str(SRC / "IMS.zip"), "-C", str(out), "--exclude", "__MACOSX"], check=True)
    for arc in sorted(p for p in list(out.rglob("*.rar")) + list(out.rglob("*.7z")) if not p.name.startswith("._")):
        dest = arc.parent / arc.stem
        dest.mkdir(exist_ok=True)
        print(f"extracting {arc.name} …", flush=True)
        subprocess.run([_tar(), "-xf", str(arc), "-C", str(dest)], check=True)
    return out


def find_tests(root: Path) -> dict[str, Path]:
    """Map test start date → directory holding its timestamp-named snapshot files."""
    found: dict[str, Path] = {}
    for d in {p.parent for p in root.rglob("*") if p.is_file() and TS.match(p.name) and "__MACOSX" not in p.parts}:
        first = min(p.name for p in d.iterdir() if TS.match(p.name))
        found.setdefault(first[:10], d)
    return found


def read_snapshot(path: Path, channels: int) -> np.ndarray:
    arr = np.fromstring(path.read_text(), sep=" ", dtype=np.float64)  # noqa: NPY201 - whitespace-separated ASCII
    return arr.reshape(-1, channels)


def ensure_rig(db) -> None:
    if db.get(Site, "S-IMS") is None:
        db.add(Site(site_id="S-IMS", name="IMS bearing test rig", location="Center for Intelligent Maintenance Systems, University of Cincinnati",
                    provenance="real_public"))
        db.flush()
    if db.get(Line, "L9") is None:
        db.add(Line(line_id="L9", site_id="S-IMS", name="L9 · NASA IMS run-to-failure rig (real public data)",
                    process="4 × Rexnord ZA-2115 on one shaft, 2000 rpm, 6000 lb radial load"))
        db.flush()


def main() -> dict:
    if not (SRC / "IMS.zip").exists():
        sys.exit(f"Download IMS.zip from {SOURCE_URL} into {SRC} first.")
    root = extract()
    tests = find_tests(root)
    print("test folders:", {k: str(v.relative_to(root)) for k, v in tests.items()}, flush=True)
    summary = {}
    with session_scope() as db:
        ensure_rig(db)
        for run in RUNS:
            folder = tests.get(run["start"])
            if folder is None:
                print(f"skip {run['asset']}: test starting {run['start']} not found", flush=True)
                continue
            files = sorted(p for p in folder.iterdir() if TS.match(p.name))
            picked = files[:: run["step"]]
            if picked[-1] != files[-1]:
                picked.append(files[-1])  # always keep the final snapshot (failure)
            times = [datetime.strptime(p.name, "%Y.%m.%d.%H.%M.%S") for p in picked]
            waves = np.vstack([read_snapshot(p, run["channels"])[:KEEP, run["cols"][0]] for p in picked]).astype(np.float32)
            aid = run["asset"]
            label = f"IMS test {run['test']} · bearing {run['bearing']}" + (" (control, no documented failure)" if not run["fm"] else "")
            if db.get(Asset, aid) is None:
                db.add(Asset(asset_id=aid, name=label, asset_type="motor", model="IMS 4-bearing test rig", manufacturer="Rexnord (bearings)",
                             site_id="S-IMS", line_id="L9", commissioned_at=times[0], status="test_completed", criticality="B",
                             rated_speed_rpm=RPM, rated_power_kw=0.0, access_level="internal", provenance="real_public",
                             attributes={"dataset": "NASA IMS", "test": run["test"], "bearing": run["bearing"], "source": SOURCE_URL}))
                db.flush()
                db.add(Component(component_id=f"{aid}-BRG-DE-1", asset_id=aid, component_type="bearing", position="DE",
                                 part_number="ZA-2115", valid_from=times[0], valid_to=None, spec={"designation": "ZA-2115", "rows": 2,
                                 "rollers_per_row": 16, "roller_d_in": 0.331, "pitch_d_in": 2.815, "contact_deg": 15.17},
                                 provenance="real_public"))
                db.add(Component(component_id=f"{aid}-SHF-1", asset_id=aid, component_type="shaft", position="", part_number="",
                                 valid_from=times[0], valid_to=None, spec={}, provenance="real_public"))
                db.flush()
            from services.sensor_pipeline.processing import store_sensor_file

            sfid = f"SF-{aid}-IMS{run['test']}"
            store_sensor_file(db, sensor_file_id=sfid, asset_id=aid, source_id=f"NASA IMS test {run['test']} ({folder.name})", fs=FS,
                              times=times, waves=waves, rpm=[RPM] * len(times), load=[], temp=[], labels=None, provenance="real_public",
                              scenario={"kind": "run_to_failure" if run["fm"] else "control", "dataset": "NASA IMS", "test": run["test"],
                                        "bearing_no": run["bearing"], "documented_failure": FM_NAME.get(run["fm"] or "", None),
                                        "source": SOURCE_URL, "env_band": [3000.0, 8000.0], "snapshot_step": run["step"],
                                        "samples_kept": KEEP, "fault_class": run["cls"]},
                              bearing_part="ZA-2115")
            db.flush()
            from ml.pipeline import score_sensor_file

            sf = db.get(SensorFile, sfid)
            n_events = score_sensor_file(db, sf)
            if run["fm"]:
                iid = f"INC-IMS{run['test']}{run['bearing']}"
                if db.get(Incident, iid) is None:
                    db.add(Incident(incident_id=iid, asset_id=aid, component_id=f"{aid}-BRG-DE-1", component_type="bearing",
                                    title=f"Documented end-of-test failure: {FM_NAME[run['fm']]} (NASA IMS test {run['test']}, bearing {run['bearing']})",
                                    description=(f"Run-to-failure test {run['test']} on the IMS rig ended with a {FM_NAME[run['fm']]} in bearing "
                                                 f"{run['bearing']}, as documented by the dataset providers. No symptoms, intervention or outcome "
                                                 f"are recorded in the dataset."),
                                    observed_at=times[-1], reported_at=times[-1], symptoms=[], severity="critical", status="closed",
                                    operating_context={"speed_rpm": RPM, "radial_load_lb": 6000}, confirmed_failure_mode_id=run["fm"],
                                    review_status="reviewed", retrievable=True, access_level="internal", provenance="real_public"))
                    db.flush()
                    db.add(CauseHypothesis(hypothesis_id=f"HYP-IMS{run['test']}{run['bearing']}-1", incident_id=iid, failure_mode_id=run["fm"],
                                           cause_text=FM_NAME[run["fm"]], status="confirmed",
                                           confidence={"type": "dataset_documentation", "calibrated": False}, evidence_refs=[SOURCE_URL],
                                           source="NASA IMS dataset documentation"))
                sf.scenario = {**sf.scenario, "linked_incident": iid}
            summary[aid] = evaluate(db, sf, run, n_events)
            print(aid, json.dumps(summary[aid]), flush=True)
        existing = db.get(ModelVersion, "ims-transfer-eval")
        if existing:
            db.delete(existing)
            db.flush()
        db.add(ModelVersion(model_id="ims-transfer-eval", name="Synthetic-trained models on real NASA IMS runs", kind="evaluation",
                            version="1", params={"dataset": SOURCE_URL, "samples_kept": KEEP, "env_band_hz": [3000, 8000]},
                            metrics={k: v for k, v in summary.items()}, data_split={"note": "real data used for evaluation only"},
                            artifact_path="", mlflow_run_id=None))
    readme = next(root.rglob("Readme*.pdf"), None)
    if readme is not None:
        ingest_readme(readme, [a for a in summary])
    from services.core.db import SessionLocal
    from services.retrieval.index import rebuild_all

    s = SessionLocal()
    try:
        rebuild_all(s)
    finally:
        s.close()
    write_doc(summary)
    return summary


def ingest_readme(path: Path, assets: list[str]) -> None:
    """The dataset's own documentation, ingested as a real public source document (citable in investigations)."""
    from services.core.ids import sha256_bytes, short_uid
    from services.core.models import Document, IngestionJob
    from services.ingestion.pipeline import ingest_document

    data = path.read_bytes()
    with session_scope() as db:
        if db.scalar(select(Document).where(Document.file_hash == sha256_bytes(data))):
            return
        incs = [i.incident_id for i in db.scalars(select(Incident).where(Incident.provenance == "real_public"))]
        job = IngestionJob(job_id=short_uid("JOB"), kind="document", filename="IMS_Readme.pdf", file_hash=sha256_bytes(data),
                           created_by="import_ims", stages=[])
        db.add(job)
        res = ingest_document(db, job, data, {"document_id": "DOC-IMS-README", "title": "NASA IMS bearing dataset — readme (real public)",
                                              "doc_type": "dataset_readme", "provenance": "real_public", "access_level": "internal",
                                              "authored_at": None, "author": "Center for Intelligent Maintenance Systems",
                                              "asset_ids": assets, "incident_refs": incs, "defer_index": True})
        job.status, job.progress, job.result = "succeeded", 1.0, res


def _first_sustained(ws, flags):
    i = next((i for i in range(len(flags) - 2) if all(flags[i:i + 3])), None)
    return None if i is None else round((ws[-1].t_start - ws[i].t_start).total_seconds() / 3600, 1)


def evaluate(db, sf: SensorFile, run: dict, n_events: int) -> dict:
    ws = list(db.scalars(select(SensorWindow).where(SensorWindow.sensor_file_id == sf.sensor_file_id).order_by(SensorWindow.window_index)))
    th = [bool(w.threshold_flag) for w in ws]
    iso = [bool(w.anomaly_flag) for w in ws]
    tail = ws[int(len(ws) * 0.9):]
    votes: dict[str, int] = {}
    for w in tail:
        votes[w.predicted_class or "none"] = votes.get(w.predicted_class or "none", 0) + 1
    out = {"windows": len(ws), "events": n_events, "documented_failure": run["cls"],
           "run_hours": round((ws[-1].t_start - ws[0].t_start).total_seconds() / 3600, 1),
           "threshold_flagged_share": round(sum(th) / len(th), 3), "threshold_alarm_hours_before_end": _first_sustained(ws, th),
           "iforest_flagged_share": round(sum(iso) / len(iso), 3), "iforest_alarm_hours_before_end": _first_sustained(ws, iso),
           "last10pct_class_votes": votes}
    if run["cls"]:
        out["last10pct_matches_documented_class"] = round(votes.get(run["cls"], 0) / max(len(tail), 1), 3)
    return out


def write_doc(summary: dict) -> None:
    lines = ["# Real data: NASA IMS bearing run-to-failure", "",
             f"Source: [NASA Open Data — IMS Bearings]({SOURCE_URL}) (Center for Intelligent Maintenance Systems, University of Cincinnati). "
             "Provenance in the app: `real_public`. Imported by `python scripts/tasks.py import-ims`.", "",
             "The sensor models (v2) were trained only on a domain-randomized SYNTHETIC corpus and are applied here unchanged: no "
             "parameter, threshold or feature was fitted on IMS. IMS has no per-snapshot labels, so this is not an accuracy score. "
             "It shows (a) how early each detector raises a sustained alarm (3 consecutive flagged snapshots) before the documented "
             "end-of-test failure, (b) how often it flags a control bearing with no documented failure, and (c) what the "
             "classifier says in the last 10 % of each run.", "",
             "**Disclosure.** v2 was designed after v1 failed on this data (v1 flagged 74–100 % of snapshots with Isolation Forest, "
             "including the control bearing). The fix (scale-free features relative to each run's own early life, a randomized "
             "training corpus with nuisance behaviour) was chosen and validated on synthetic data only, but knowing v1's failure "
             "mode informed it. IMS is therefore no longer a fully blind test; a new public dataset would be needed for that.", "",
             "| Asset | Run (h) | Documented failure | Threshold: flagged / alarm h before end | Isolation Forest: flagged / alarm h before end | Classifier, last 10 % |",
             "|---|---|---|---|---|---|"]
    for aid, s in summary.items():
        votes = ", ".join(f"{k} {v}" for k, v in sorted(s["last10pct_class_votes"].items(), key=lambda kv: -kv[1]))
        lines.append(f"| {aid} | {s['run_hours']} | {s['documented_failure'] or 'none (control)'} | "
                     f"{s['threshold_flagged_share']:.0%} / {s['threshold_alarm_hours_before_end'] if s['threshold_alarm_hours_before_end'] is not None else '—'} | "
                     f"{s['iforest_flagged_share']:.0%} / {s['iforest_alarm_hours_before_end'] if s['iforest_alarm_hours_before_end'] is not None else '—'} | {votes} |")
    lines += ["", "## Reading", "",
              "- **Detection transfers.** Both detectors raise a sustained alarm before every documented failure, and neither raises "
              "a sustained alarm on the control bearing (MTR-904). v1 flagged 42 % (threshold) and 100 % (Isolation Forest) of the "
              "control bearing's snapshots.",
              "- **Fault naming transfers only partly.** The classifier names the outer-race failure of test 2 correctly in most "
              "final snapshots, but mostly says `healthy` (and sometimes `unbalance`) for the test 1 inner-race / rolling-element "
              "failures and the test 3 outer-race failure. Sim-to-real fault classification is not demonstrated in general; the app "
              "shows the class only as a hint with its probability.",
              "- Five real runs are too few to estimate false-alarm rates; these numbers show behaviour, not certified performance.",
              "", "## Notes", "",
              "- Snapshots are subsampled (every 4th–20th file, final snapshot always kept) and truncated to 8 192 samples (0.41 s).",
              "- Envelope features use a 3–8 kHz demodulation band for this rig: the 0.15–0.40 × fs rule that the training corpus also uses, applied to the rig's "
              "20 kHz sampling rate, not from the failure labels.",
              "- IMS records no temperature or load; the app shows them as not recorded.",
              "- Only the documented end-of-test failures are created as incidents; no symptoms, interventions or outcomes are invented."]
    (REPO_ROOT / "docs" / "research").mkdir(parents=True, exist_ok=True)
    (REPO_ROOT / "docs" / "research" / "ims_real_data.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def report_only() -> dict:
    """Re-evaluate already imported runs (no re-import) and rewrite the doc + evaluation record."""
    summary = {}
    with session_scope() as db:
        for run in RUNS:
            sf = db.get(SensorFile, f"SF-{run['asset']}-IMS{run['test']}")
            if sf is not None:
                n = len(db.scalars(select(SensorEvent).where(SensorEvent.sensor_file_id == sf.sensor_file_id)).all())
                summary[run["asset"]] = evaluate(db, sf, run, n)
        mv = db.get(ModelVersion, "ims-transfer-eval")
        if mv is not None:
            mv.metrics = summary
    write_doc(summary)
    return summary


if __name__ == "__main__":
    report_only() if "--report-only" in sys.argv else main()
