"""Real NASA IMS data (only when imported): provenance, no fabricated channels or labels, documented failures linked."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from services.core.models import Incident, SensorFile, SensorWindow


@pytest.fixture()
def ims(db):
    files = db.scalars(select(SensorFile).where(SensorFile.provenance == "real_public")).all()
    if not files:
        pytest.skip("NASA IMS data not imported (python scripts/tasks.py import-ims)")
    return files


def test_real_files_are_labelled_and_unfabricated(db, ims):
    for sf in ims:
        assert sf.scenario["dataset"] == "NASA IMS" and sf.sampling_rate == 20000.0
        ws = db.scalars(select(SensorWindow).where(SensorWindow.sensor_file_id == sf.sensor_file_id)).all()
        assert ws and all(w.label is None for w in ws), "real data must not carry invented labels"
        assert all(w.temperature_c is None and w.load_pct is None for w in ws), "IMS records no temperature/load"


def test_documented_failures_are_linked(db, ims):
    failing = [sf for sf in ims if sf.scenario["kind"] == "run_to_failure"]
    assert failing
    for sf in failing:
        inc = db.get(Incident, sf.scenario["linked_incident"])
        assert inc is not None and inc.provenance == "real_public" and inc.confirmed_failure_mode_id
        assert inc.observed_at == sf.time_end


def test_real_data_visible_through_api(client, auth, ims):
    rows = client.get("/api/v1/sensors", headers=auth("engineer")).json()
    real = [r for r in rows if r["provenance"] == "real_public"]
    assert len(real) == len(ims)
    w = client.get(f"/api/v1/sensors/{real[0]['asset_id']}/windows", headers=auth("engineer")).json()
    assert w["fault_frequencies"]["bpfo"] == pytest.approx(236.4, abs=0.2)
