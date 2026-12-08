"""Test fixtures.

Integration tests run against an isolated COPY of the seeded runtime data (`tasks.py seed` must have run once),
so they never mutate the developer database.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
SRC = REPO / "data" / "runtime"
_TMP = REPO / "data" / "test_runtime"


def pytest_configure(config):
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    if not (SRC / "failureintel.db").exists():
        return
    if _TMP.exists():
        shutil.rmtree(_TMP, ignore_errors=True)
    shutil.copytree(SRC, _TMP, ignore=shutil.ignore_patterns("mlflow.db", "traces.jsonl", "benchmark_log.txt", "*-wal", "*-shm"))
    os.environ["FI_DATA_DIR"] = str(_TMP)
    os.environ["FI_ENV"] = "test"


def pytest_unconfigure(config):
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def seeded():
    if not (SRC / "failureintel.db").exists():
        pytest.skip("run `python scripts/tasks.py seed` first")
    return True


@pytest.fixture(scope="session")
def client(seeded):
    from fastapi.testclient import TestClient

    from apps.api.main import app

    with TestClient(app) as c:
        yield c


def _login(client, role: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": f"{role}@failureintel.local", "password": "failureintel-demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def auth(client):
    cache: dict[str, dict] = {}

    def get(role: str) -> dict:
        if role not in cache:
            cache[role] = _login(client, role)
        return cache[role]

    return get


@pytest.fixture()
def db(seeded):
    from services.core.db import SessionLocal

    s = SessionLocal()
    yield s
    s.close()
