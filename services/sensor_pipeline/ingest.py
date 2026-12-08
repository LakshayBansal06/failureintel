"""User sensor upload (CSV).

Accepted format (one row per capture window):
    timestamp,sampling_rate_hz,speed_rpm,load_pct,temperature_c,samples
where `samples` is a space-separated list of acceleration values in g (≥ 256 values, equal length per row).
Required: ISO-8601 timestamps (strictly increasing), a positive constant sampling rate, numeric samples.
The CSV must also name its asset via upload metadata (asset_id).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime

import numpy as np
from sqlalchemy.orm import Session

from services.core.ids import sha256_bytes
from services.core.models import Asset, IngestionJob, utcnow
from services.sensor_pipeline.processing import store_sensor_file

REQUIRED = ["timestamp", "sampling_rate_hz", "speed_rpm", "load_pct", "temperature_c", "samples"]


class SensorFormatError(ValueError):
    pass


def parse_sensor_csv(data: bytes) -> dict:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")))
    if reader.fieldnames is None or [f.strip() for f in reader.fieldnames] != REQUIRED:
        raise SensorFormatError(f"Header must be exactly: {','.join(REQUIRED)}")
    times, fs_set, rpm, load, temp, waves = [], set(), [], [], [], []
    for n, row in enumerate(reader, 2):
        try:
            times.append(datetime.fromisoformat(row["timestamp"].strip().replace("Z", "")))
            fs_set.add(float(row["sampling_rate_hz"]))
            rpm.append(float(row["speed_rpm"]))
            load.append(float(row["load_pct"]))
            temp.append(float(row["temperature_c"]))
            waves.append(np.array([float(v) for v in row["samples"].split()], dtype=np.float32))
        except (ValueError, KeyError) as exc:
            raise SensorFormatError(f"Row {n}: {exc}") from exc
    if len(times) < 2:
        raise SensorFormatError("At least two capture windows are required")
    if len(fs_set) != 1 or min(fs_set) <= 0:
        raise SensorFormatError("sampling_rate_hz must be one positive constant across rows")
    lengths = {len(w) for w in waves}
    if len(lengths) != 1 or min(lengths) < 256:
        raise SensorFormatError("Each row needs the same number of samples (>= 256)")
    if any(b <= a for a, b in zip(times, times[1:], strict=False)):
        raise SensorFormatError("Timestamps must be strictly increasing (duplicates or disorder found)")
    if any(not np.isfinite(w).all() for w in waves):
        raise SensorFormatError("Samples contain NaN or infinite values")
    return {"times": times, "fs": fs_set.pop(), "rpm": rpm, "load": load, "temp": temp, "waves": np.vstack(waves)}


def ingest_sensor_csv(db: Session, job: IngestionJob, data: bytes, metadata: dict) -> dict:
    asset_id = metadata.get("asset_id")
    if not asset_id or db.get(Asset, asset_id) is None:
        raise SensorFormatError("Upload metadata must include a known asset_id")
    parsed = parse_sensor_csv(data)
    job.stages = [*job.stages, {"stage": "validate", "status": "done", "at": utcnow().isoformat(), "windows": len(parsed["times"])}]
    sfid = f"SF-{asset_id}-{sha256_bytes(data)[:6].upper()}"
    sf = store_sensor_file(db, sensor_file_id=sfid, asset_id=asset_id, source_id=job.filename, fs=parsed["fs"],
                           times=parsed["times"], waves=parsed["waves"], rpm=parsed["rpm"], load=parsed["load"],
                           temp=parsed["temp"], labels=None, provenance=metadata.get("provenance", "user_uploaded"),
                           scenario={"kind": "uploaded"})
    db.flush()
    from ml.pipeline import score_sensor_file

    n_events = score_sensor_file(db, sf)
    job.stages = [*job.stages, {"stage": "features", "status": "done", "at": utcnow().isoformat(), "events": n_events}]
    return {"sensor_file_id": sfid, "windows": sf.n_windows, "events": n_events, "quality": sf.quality}
