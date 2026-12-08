from __future__ import annotations

import threading
from datetime import datetime

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import Principal, current_user, require
from apps.api.out import ModelOut
from services.core import audit
from services.core.db import get_db, session_scope
from services.core.models import Asset, ModelVersion, SensorEvent, SensorFile, SensorWindow
from services.sensor_pipeline.features import downsampled_spectrum, envelope_spectrum
from services.sensor_pipeline.processing import load_waves

router = APIRouter(tags=["sensors"])
_train_state = {"running": False, "last": None, "error": None}


def _asset(db: Session, asset_id: str, user: Principal) -> Asset:
    a = db.get(Asset, asset_id)
    if a is None or a.access_level not in user.clearance:
        raise HTTPException(404, "Asset not found")
    return a


def _file(db: Session, asset_id: str, sensor_file_id: str | None) -> SensorFile:
    stmt = select(SensorFile).where(SensorFile.asset_id == asset_id)
    if sensor_file_id:
        stmt = stmt.where(SensorFile.sensor_file_id == sensor_file_id)
    sf = db.scalars(stmt.order_by(SensorFile.time_end.desc())).first()
    if sf is None:
        raise HTTPException(404, "No sensor data for this asset")
    return sf


def _fault_freqs(sf: SensorFile, rpm: float) -> dict:
    orders = sf.scenario.get("fault_orders") or {}
    fr = rpm / 60
    return {"shaft_hz": round(fr, 3), **{k: round(v * fr, 3) for k, v in orders.items()}}


@router.get("/api/v1/sensors")
def list_sensor_files(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    out = []
    for sf in db.scalars(select(SensorFile).order_by(SensorFile.asset_id)).all():
        a = db.get(Asset, sf.asset_id)
        if a is None or a.access_level not in user.clearance:
            continue
        n_ev = len(db.scalars(select(SensorEvent.event_id).where(SensorEvent.sensor_file_id == sf.sensor_file_id)).all())
        tail = db.scalars(select(SensorWindow).where(SensorWindow.sensor_file_id == sf.sensor_file_id)
                          .order_by(SensorWindow.window_index.desc()).limit(2)).all()
        last = tail[0] if tail else None
        # "active" alarm = the last two captures are both flagged (same persistence rule as events); one isolated flag is not an alarm
        active = len(tail) == 2 and all(w.anomaly_flag or w.threshold_flag for w in tail)
        out.append({"sensor_file_id": sf.sensor_file_id, "asset_id": sf.asset_id, "asset_name": a.name, "asset_type": a.asset_type,
                    "time_start": sf.time_start.isoformat(), "time_end": sf.time_end.isoformat(), "n_windows": sf.n_windows,
                    "sampling_rate": sf.sampling_rate, "window_seconds": sf.window_seconds, "provenance": sf.provenance,
                    "scenario_kind": sf.scenario.get("kind"), "bearing": sf.scenario.get("bearing"),
                    "linked_incident": sf.scenario.get("linked_incident"), "events": n_ev, "quality": sf.quality,
                    "latest": {"rms": last.features["rms"], "kurtosis": last.features["kurtosis"],
                               "velocity_rms_mm_s": last.features["velocity_rms_mm_s"], "temperature_c": last.temperature_c,
                               "anomaly": active,
                               "latest_capture_flagged": bool(last.anomaly_flag or last.threshold_flag), "predicted_class": last.predicted_class}
                    if last else None})
    return out


@router.get("/api/v1/sensors/{asset_id}/windows")
def windows(asset_id: str, sensor_file_id: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
            user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _asset(db, asset_id, user)
    sf = _file(db, asset_id, sensor_file_id)
    stmt = select(SensorWindow).where(SensorWindow.sensor_file_id == sf.sensor_file_id)
    if date_from:
        stmt = stmt.where(SensorWindow.t_start >= date_from)
    if date_to:
        stmt = stmt.where(SensorWindow.t_start <= date_to)
    ws = db.scalars(stmt.order_by(SensorWindow.window_index)).all()
    rms = [w.features["rms"] for w in ws]
    roll = [float(np.mean(rms[max(0, i - 6): i + 1])) for i in range(len(rms))]
    return {"asset_id": asset_id, "sensor_file": {"sensor_file_id": sf.sensor_file_id, "provenance": sf.provenance,
                                                  "scenario": sf.scenario, "quality": sf.quality, "sampling_rate": sf.sampling_rate,
                                                  "units": sf.units},
            "fault_frequencies": _fault_freqs(sf, ws[-1].speed_rpm if ws else 0),
            "windows": [{"window_id": w.window_id, "index": w.window_index, "t": w.t_start.isoformat(), "speed_rpm": w.speed_rpm,
                         "load_pct": w.load_pct, "temperature_c": w.temperature_c, "features": w.features,
                         "rms_rolling7": round(roll[i], 5), "threshold_flag": w.threshold_flag, "anomaly_score": w.anomaly_score,
                         "anomaly_flag": w.anomaly_flag, "predicted_class": w.predicted_class, "class_proba": w.class_proba,
                         "label_synthetic": w.label} for i, w in enumerate(ws)],
            "events": [{"event_id": e.event_id, "t_start": e.t_start.isoformat(), "t_end": e.t_end.isoformat(),
                        "event_type": e.event_type, "severity": e.severity, "score": e.score, "detector": e.detector,
                        "details": e.details}
                       for e in db.scalars(select(SensorEvent).where(SensorEvent.sensor_file_id == sf.sensor_file_id)
                                           .order_by(SensorEvent.t_start)).all()]}


@router.get("/api/v1/sensors/{asset_id}/spectrum")
def spectrum(asset_id: str, window_index: int = Query(-1), sensor_file_id: str | None = None, bins: int = Query(512, ge=64, le=2048),
             user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _asset(db, asset_id, user)
    sf = _file(db, asset_id, sensor_file_id)
    w = load_waves(sf)
    idx = window_index if window_index >= 0 else len(w["x"]) - 1
    if idx >= len(w["x"]):
        raise HTTPException(404, "Window index out of range")
    x = w["x"][idx].astype(np.float64)
    f, a = downsampled_spectrum(x, sf.sampling_rate, n_bins=bins)
    ef, es = envelope_spectrum(x, sf.sampling_rate, tuple(sf.scenario.get("env_band") or (2000.0, 3800.0)))
    m = ef <= 600
    return {"asset_id": asset_id, "window_index": idx, "t": w["t"][idx], "speed_rpm": float(w["rpm"][idx]),
            "fault_frequencies": _fault_freqs(sf, float(w["rpm"][idx])), "units": {"amplitude": "g", "frequency": "Hz"},
            "spectrum": {"f": f, "a": a},
            "envelope": {"f": [round(float(v), 2) for v in ef[m]], "a": [round(float(v), 6) for v in es[m]]},
            "provenance": sf.provenance}


@router.get("/api/v1/sensors/{asset_id}/waveform")
def waveform(asset_id: str, window_index: int = Query(-1), points: int = Query(1024, ge=128, le=4096),
             sensor_file_id: str | None = None, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _asset(db, asset_id, user)
    sf = _file(db, asset_id, sensor_file_id)
    w = load_waves(sf)
    idx = window_index if window_index >= 0 else len(w["x"]) - 1
    if idx >= len(w["x"]):
        raise HTTPException(404, "Window index out of range")
    x = w["x"][idx][:points].astype(np.float64)
    return {"asset_id": asset_id, "window_index": idx, "t": w["t"][idx], "fs": sf.sampling_rate,
            "samples": [round(float(v), 5) for v in x], "units": "g", "provenance": sf.provenance}


@router.get("/api/v1/sensors/{asset_id}/waterfall")
def waterfall(asset_id: str, bins: int = Query(128, ge=32, le=512), f_max: float = Query(4096, gt=100, le=4096),
              sensor_file_id: str | None = None, user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _asset(db, asset_id, user)
    sf = _file(db, asset_id, sensor_file_id)
    w = load_waves(sf)
    rows = []
    freqs = None
    for x in w["x"]:
        f, a = downsampled_spectrum(x.astype(np.float64), sf.sampling_rate, n_bins=bins, f_max=f_max)
        freqs = f
        rows.append([round(float(np.log10(v + 1e-5)), 4) for v in a])
    return {"asset_id": asset_id, "freqs": freqs, "times": w["t"], "log10_amplitude": rows,
            "fault_frequencies": _fault_freqs(sf, float(np.median(w["rpm"]))), "units": {"amplitude": "log10 g", "frequency": "Hz"},
            "provenance": sf.provenance}


@router.get("/api/v1/models", response_model=list[ModelOut], tags=["models"])
def models(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(ModelVersion).order_by(ModelVersion.kind)).all()


@router.get("/api/v1/models/training", tags=["models"])
def training_status(user: Principal = Depends(current_user)):
    return _train_state


@router.post("/api/v1/models/train", status_code=202, tags=["models"])
def train(user: Principal = Depends(require("model:train"))):
    if _train_state["running"]:
        raise HTTPException(409, "Training already running")

    def job():
        _train_state.update(running=True, error=None)
        try:
            from ml.pipeline import train_all

            with session_scope() as db:
                res = train_all(db)
                audit.record(db, user.user_id, "models.trained", "model", "sensor-models", metrics=str(res["metrics"])[:500])
            _train_state["last"] = datetime.utcnow().isoformat()
        except Exception as exc:  # noqa: BLE001
            _train_state["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            _train_state["running"] = False

    threading.Thread(target=job, daemon=True).start()
    return {"status": "started"}
