"""Sensor file storage, data-quality checks and windowed feature extraction."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from services.core.config import get_settings
from services.core.domain import BEARINGS
from services.core.models import Component, SensorFile, SensorWindow
from services.sensor_pipeline.features import window_features


def bearing_orders(db: Session, asset_id: str, when: datetime, position: str = "DE") -> tuple[str, dict]:
    comp = db.scalar(select(Component).where(
        Component.asset_id == asset_id, Component.component_type == "bearing", Component.position == position,
        Component.valid_from <= when, (Component.valid_to.is_(None)) | (Component.valid_to > when)))
    if comp is None:
        comp = db.scalar(select(Component).where(Component.asset_id == asset_id, Component.component_type == "bearing")
                         .order_by(Component.valid_from.desc()))
    part = comp.part_number if comp else "6312-C3"
    g = BEARINGS.get(part, BEARINGS["6312-C3"])
    return part, g.fault_orders()


def quality_report(times: list[datetime], waves: np.ndarray, fs: float) -> dict:
    deltas = np.diff([t.timestamp() for t in times]) if len(times) > 1 else np.array([])
    nan = int(np.isnan(waves).sum())
    flat = int(sum(1 for w in waves if float(np.nanstd(w)) < 1e-6))
    dup = len(times) - len(set(times))
    return {
        "n_windows": len(times), "sampling_rate_hz": fs, "samples_per_window": int(waves.shape[1]) if waves.ndim == 2 else 0,
        "monotonic_timestamps": bool((deltas > 0).all()) if len(deltas) else True,
        "median_interval_h": round(float(np.median(deltas)) / 3600, 3) if len(deltas) else None,
        "interval_cv": round(float(np.std(deltas) / np.mean(deltas)), 4) if len(deltas) else None,
        "missing_values": nan, "flatline_windows": flat, "duplicate_timestamps": dup,
        "units": {"acceleration": "g", "speed": "rpm", "load": "%", "temperature": "°C"},
    }


def store_sensor_file(db: Session, *, sensor_file_id: str, asset_id: str, source_id: str, fs: float,
                      times: list[datetime], waves: np.ndarray, rpm: list[float], load: list[float], temp: list[float],
                      labels: list[str | None] | None, provenance: str, scenario: dict,
                      bearing_part: str | None = None) -> SensorFile:
    s = get_settings()
    path: Path = s.sensor_dir / f"{sensor_file_id}.npz"
    np.savez_compressed(path, x=waves.astype(np.float16), t=np.array([t.isoformat() for t in times]),
                        rpm=np.array(rpm), load=np.array(load), temp=np.array(temp))
    db.execute(delete(SensorWindow).where(SensorWindow.sensor_file_id == sensor_file_id))
    existing = db.get(SensorFile, sensor_file_id)
    if existing:
        db.delete(existing)
        db.flush()
    sf = SensorFile(sensor_file_id=sensor_file_id, asset_id=asset_id, source_id=source_id, time_start=times[0],
                    time_end=times[-1], sampling_rate=fs, units={"acceleration": "g", "speed": "rpm", "load": "%",
                                                                   "temperature": "°C"},
                    channels=["accel_de_radial", "speed", "load", "temperature"], storage_path=str(path),
                    n_windows=len(times), window_seconds=waves.shape[1] / fs, provenance=provenance,
                    scenario=scenario, quality=quality_report(times, waves, fs))
    db.add(sf)
    db.flush()
    part, orders = bearing_orders(db, asset_id, times[-1])
    if bearing_part:
        part, orders = bearing_part, BEARINGS[bearing_part].fault_orders()
    env_band = tuple(scenario.get("env_band") or (2000.0, 3800.0))
    sf.scenario = {**scenario, "bearing": part, "fault_orders": {k: round(v, 4) for k, v in orders.items()}}
    for i, t in enumerate(times):
        feats = window_features(waves[i].astype(np.float64), fs, rpm[i], orders, env_band)
        db.add(SensorWindow(window_id=f"{sensor_file_id}-W{i:03d}", sensor_file_id=sensor_file_id, asset_id=asset_id,
                            window_index=i, t_start=t, speed_rpm=rpm[i], load_pct=load[i] if load else None, temperature_c=temp[i] if temp else None,
                            features=feats, label=labels[i] if labels else None))
    return sf


def load_waves(sf: SensorFile) -> dict:
    z = np.load(sf.storage_path, allow_pickle=False)
    return {"x": z["x"].astype(np.float32), "t": [str(v) for v in z["t"]], "rpm": z["rpm"], "load": z["load"], "temp": z["temp"]}
