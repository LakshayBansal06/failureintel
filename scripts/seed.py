"""Deterministic seed pipeline (`tasks.py seed`).

Order: reset runtime data → migrate → casebook → canonical rows → sensor runs + features → sensor models
→ documents (rendered, then ingested through the real ingestion pipeline) → contradictions → benchmark
questions → derived indexes (vector, BM25, graph). Same seed ⇒ same data.
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
import time
from datetime import datetime, timedelta

import numpy as np

from services.core.config import REPO_ROOT, get_settings
from services.core.logging import configure_logging

log = logging.getLogger("seed")
TARGETS = {"assets": 40, "incidents": 150, "documents": 60, "sensor_assets": 12, "benchmark_questions": 150, "swaps": 6}


def _reset_runtime() -> None:
    s = get_settings()
    from services.core.db import get_engine, reset_caches

    try:
        get_engine().dispose()
    except Exception:  # noqa: BLE001
        pass
    reset_caches()
    for p in ("failureintel.db", "failureintel.db-wal", "failureintel.db-shm", "traces.jsonl"):
        f = s.data_dir / p
        if f.exists():
            f.unlink()
    for d in (s.index_dir, s.object_dir, s.sensor_dir, s.data_dir / "models"):
        if d.exists():
            shutil.rmtree(d)
    s.ensure_dirs()


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "infrastructure" / "migrations"))
    command.upgrade(cfg, "head")


def main(skip_reset: bool = False) -> dict:
    configure_logging("WARNING")
    t0 = time.time()
    s = get_settings()
    if not skip_reset:
        _reset_runtime()
    migrate()

    from services.casebook.benchmark import build_questions
    from services.casebook.documents import build_document_specs, contradictions_from_specs, render_documents
    from services.casebook.generator import generate_casebook
    from services.core.db import session_scope
    from services.core.domain import BEARINGS
    from services.core.ids import sha256_bytes
    from services.core.models import (
        Asset,
        BenchmarkQuestion,
        CauseHypothesis,
        Component,
        Contradiction,
        FailureMode,
        Incident,
        IngestionJob,
        Intervention,
        InterventionOutcome,
        Line,
        SensorFile,
        SensorWindow,
        Site,
        User,
    )
    from services.core.security import hash_password
    from services.sensor_pipeline.processing import store_sensor_file
    from services.sensor_pipeline.simulator import FS, simulate_run

    cb = generate_casebook(s.seed)
    log.info("casebook generated", extra={"extra_fields": cb.counts()})
    with session_scope() as db:
        db.add(Site(**cb.site))
        db.flush()
        for ln in cb.lines:
            db.add(Line(**ln))
        db.flush()
        for a in cb.assets:
            db.add(Asset(**a))
        db.flush()
        for c in cb.components:
            db.add(Component(**c))
        for fm in cb.failure_modes:
            db.add(FailureMode(**fm))
        inc_cols = {c.key for c in Incident.__table__.columns}
        for i in cb.incidents:
            db.add(Incident(**{k: v for k, v in i.items() if k in inc_cols}))
        db.flush()
        for h in cb.hypotheses:
            db.add(CauseHypothesis(**h))
        for iv in cb.interventions:
            db.add(Intervention(**iv))
        db.flush()
        for o in cb.outcomes:
            db.add(InterventionOutcome(**o))
        pw = hash_password(s.demo_password)
        for uid, email, name, role in (("U-ENG-1", "engineer@failureintel.local", "Asha Raman", "engineer"),
                                       ("U-REL-1", "reliability@failureintel.local", "Tomas Lindqvist", "reliability"),
                                       ("U-MGR-1", "manager@failureintel.local", "Priya Nair", "manager"),
                                       ("U-ADM-1", "admin@failureintel.local", "Sam Okafor", "admin")):
            db.add(User(user_id=uid, email=email, name=name, role=role, password_hash=pw, site_ids=["S-KW"]))

    # ---------------------------------------------------------------- sensors
    assets = {a["asset_id"]: a for a in cb.assets}
    summaries: dict[str, dict] = {}
    with session_scope() as db:
        for k, scen in enumerate(cb.sensor_scenarios):
            a = assets[scen["asset_id"]]
            sfid = f"SF-{a['asset_id']}-RUN1"
            comp = db.query(Component).filter(Component.asset_id == a["asset_id"], Component.component_type == "bearing",
                                              Component.position == "DE", Component.valid_from <= scen["end"]).order_by(
                Component.valid_from.desc()).first()
            part = comp.part_number if comp else "6312-C3"
            orders = BEARINGS[part].fault_orders()
            ws = simulate_run(scen, orders, a["rated_speed_rpm"], a["attributes"]["vfd"], seed=s.seed + 101 * k)
            meta = {"kind": scen["kind"], "fault_class": scen["fault_class"], "linked_incident": scen["linked_incident"],
                    "onset": scen.get("onset").isoformat() if scen.get("onset") else None,
                    "generator": "services/sensor_pipeline/simulator.py", "seed": s.seed + 101 * k}
            store_sensor_file(db, sensor_file_id=sfid, asset_id=a["asset_id"], source_id="synthetic-generator",
                              fs=FS, times=[w.t_start for w in ws], waves=np.vstack([w.signal for w in ws]),
                              rpm=[w.rpm for w in ws], load=[w.load_pct for w in ws], temp=[w.temperature_c for w in ws],
                              labels=[w.label for w in ws], provenance="synthetic", scenario=meta)
        db.flush()
        from ml.pipeline import train_all

        ml_result = train_all(db)
        # vibration survey summaries for documents (weekly rows over last 8 weeks)
        for scen in cb.sensor_scenarios:
            if not scen["linked_incident"]:
                continue
            sf = db.get(SensorFile, f"SF-{scen['asset_id']}-RUN1")
            wins = db.query(SensorWindow).filter(SensorWindow.sensor_file_id == sf.sensor_file_id).order_by(SensorWindow.window_index).all()
            key = {"outer_race": "env_bpfo", "inner_race": "env_bpfi", "rolling_element": "env_bsf"}.get(scen["fault_class"], "env_bpfo")
            rows = []
            for w in wins[-57::7]:
                rows.append({"date": w.t_start.strftime("%Y-%m-%d"), "rms": w.features["rms"], "velocity": w.features["velocity_rms_mm_s"],
                             "kurtosis": w.features["kurtosis"], "env": w.features[key], "temp": w.temperature_c})
            orders = sf.scenario["fault_orders"]
            rpm = wins[-1].speed_rpm
            ff = {k2: v * rpm / 60 for k2, v in orders.items()}
            text_by_class = {
                "outer_race": f"Envelope spectrum shows a peak at {ff['bpfo']:.1f} Hz and harmonics, matching BPFO of the {sf.scenario['bearing']} DE bearing at {rpm:.0f} rpm. Kurtosis rose above 4. Consistent with an outer race defect.",
                "inner_race": f"Envelope spectrum peak at {ff['bpfi']:.1f} Hz (BPFI) with running-speed sidebands. Consistent with an inner race defect.",
                "rolling_element": f"Envelope peak at {2 * ff['bsf']:.1f} Hz (2x BSF) with cage-frequency sidebands at {ff['ftf']:.1f} Hz. Consistent with a rolling element defect.",
                "unbalance": f"Velocity spectrum dominated by 1x running speed ({rpm / 60:.1f} Hz); radial 1x amplitude increased over the survey period. Consistent with unbalance.",
                "misalignment": f"Elevated 2x running speed ({2 * rpm / 60:.1f} Hz) and axial vibration; consistent with misalignment.",
            }
            summaries[scen["linked_incident"]] = {
                "designation": sf.scenario["bearing"], "sensor_file_id": sf.sensor_file_id, "rows": rows,
                "freq_text": ", ".join(f"{k2.upper()} {v:.1f} Hz" for k2, v in ff.items()),
                "analysis": [text_by_class[scen["fault_class"]],
                             "Trend data are SYNTHETIC (generated run); see sensor file for raw windows."]}

    # ---------------------------------------------------------------- documents
    specs = build_document_specs(cb, summaries, s.seed)
    out_dir = REPO_ROOT / "data" / "synthetic_casebook" / "documents"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    render_documents(specs, out_dir, s.seed)
    (out_dir.parent / "documents_manifest.json").write_text(json.dumps(
        [{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in sp.items() if k not in ("sections", "table", "fields", "lines", "text")}
         for sp in specs], indent=1), encoding="utf-8")
    from services.ingestion.pipeline import ingest_document

    with session_scope() as db:
        for sp in specs:
            data = (out_dir / sp["filename"]).read_bytes()
            job = IngestionJob(job_id=f"JOB-SEED-{sp['document_id'][4:]}", kind="document", filename=sp["filename"],
                               file_hash=sha256_bytes(data), created_by="seed", stages=[])
            db.add(job)
            res = ingest_document(db, job, data, {**sp, "defer_index": True})
            job.status, job.progress, job.result = "succeeded", 1.0, res
            job.finished_at = datetime.utcnow()
            db.flush()
    contradictions = contradictions_from_specs(cb, specs)
    questions = build_questions(cb, specs, contradictions, s.seed)
    with session_scope() as db:
        for c in contradictions:
            db.add(Contradiction(**c))
        for q in questions:
            db.add(BenchmarkQuestion(**q))

    # ---------------------------------------------------------------- indexes
    from services.core.db import SessionLocal
    from services.retrieval.index import rebuild_all

    db = SessionLocal()
    try:
        idx = rebuild_all(db)
    finally:
        db.close()

    # casebook JSON snapshot (data/synthetic_casebook) for transparency
    snap = REPO_ROOT / "data" / "synthetic_casebook" / "casebook.json"
    snap.write_text(json.dumps({"provenance": "synthetic", "seed": s.seed, "counts": cb.counts(),
                                "incidents": cb.incidents}, default=lambda o: o.isoformat() if isinstance(o, datetime) else str(o),
                               indent=1), encoding="utf-8")
    counts = verify_counts()
    counts["ml"] = ml_result["metrics"]
    counts["index"] = idx
    counts["seconds"] = round(time.time() - t0, 1)
    print(json.dumps(counts, indent=2, default=str))
    return counts


def verify_counts() -> dict:
    from sqlalchemy import func, select

    from services.core.db import session_scope
    from services.core.models import (
        Asset,
        BenchmarkQuestion,
        Component,
        Contradiction,
        Document,
        Incident,
        InterventionOutcome,
        SensorFile,
    )

    with session_scope() as db:
        c = {
            "assets": db.scalar(select(func.count()).select_from(Asset)),
            "components": db.scalar(select(func.count()).select_from(Component)),
            "swaps": db.scalar(select(func.count()).select_from(Component).where(Component.valid_to.is_not(None))),
            "incidents": db.scalar(select(func.count()).select_from(Incident)),
            "documents": db.scalar(select(func.count()).select_from(Document)),
            "sensor_assets": db.scalar(select(func.count(func.distinct(SensorFile.asset_id)))),
            "benchmark_questions": db.scalar(select(func.count()).select_from(BenchmarkQuestion)),
            "contradictions": db.scalar(select(func.count()).select_from(Contradiction)),
            "outcome_labels": dict(db.execute(select(InterventionOutcome.outcome_label, func.count()).group_by(InterventionOutcome.outcome_label)).all()),
            "questions_by_category": dict(db.execute(select(BenchmarkQuestion.category, func.count()).group_by(BenchmarkQuestion.category)).all()),
            "questions_by_split": dict(db.execute(select(BenchmarkQuestion.split, func.count()).group_by(BenchmarkQuestion.split)).all()),
        }
    c["targets_met"] = {k: c[k] >= v for k, v in TARGETS.items()}
    return c


if __name__ == "__main__":
    main(skip_reset="--no-reset" in sys.argv)
    _ = timedelta
