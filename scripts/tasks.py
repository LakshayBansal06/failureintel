"""Cross-platform task runner (the Makefile and fi.ps1 both delegate here).

    python scripts/tasks.py setup      # venv + Python deps + web deps + model download
    python scripts/tasks.py up         # lite: migrate DB; full: docker compose up (Postgres, Qdrant, OpenSearch, Neo4j, Redis, MinIO)
    python scripts/tasks.py seed       # deterministic synthetic casebook, documents, sensors, models, benchmark, indexes
    python scripts/tasks.py dev        # API on :8000 + web on :5173
    python scripts/tasks.py test       # pytest + tsc + eslint + prettier + vitest
    python scripts/tasks.py e2e        # Playwright end-to-end (needs `dev` running)
    python scripts/tasks.py benchmark  # tune on dev, run B0–B5 + ablations on dev and test, write docs/BENCHMARK_REPORT.md
    python scripts/tasks.py import-ims # real NASA IMS bearing run-to-failure data (data/external/ims/IMS.zip)
    python scripts/tasks.py report | reindex | mlflow | gen-api
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"
WIN = os.name == "nt"
PY = ROOT / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")
NPM = "npm.cmd" if WIN else "npm"
NPX = "npx.cmd" if WIN else "npx"
ENV = {**os.environ, "MLFLOW_DISABLE_AGENT_HINT": "1", "PYTHONUTF8": "1"}


def run(cmd: list, cwd: Path = ROOT, check: bool = True) -> int:
    print("»", " ".join(str(c) for c in cmd), flush=True)
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env=ENV)
    if check and r.returncode:
        sys.exit(r.returncode)
    return r.returncode


def profile() -> str:
    envf = ROOT / ".env"
    if "FI_PROFILE" in os.environ:
        return os.environ["FI_PROFILE"]
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith("FI_PROFILE="):
                return line.split("=", 1)[1].strip()
    return "lite"


def setup():
    if not PY.exists():
        if shutil.which("uv"):
            run(["uv", "venv", "-p", "3.12", ".venv"])
        else:
            run([sys.executable, "-m", "venv", ".venv"])
    extras = "models,ocr,mlops,dev" + (",full" if profile() == "full" else "")
    if shutil.which("uv"):
        run(["uv", "pip", "install", "-p", PY, "-e", f".[{extras}]"])
    else:
        run([PY, "-m", "pip", "install", "-e", f".[{extras}]"])
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
    run([NPM, "install", "--no-audit", "--no-fund"], cwd=WEB)
    run([PY, "-c", "from services.retrieval.models import get_embedder, get_reranker, describe; get_embedder(); get_reranker(); print(describe())"])


def up():
    if profile() == "full":
        run(["docker", "compose", "up", "-d", "--wait"])
    run([PY, "-c", "from scripts.seed import migrate; migrate(); print('database migrated')"])


def seed():
    run([PY, "-m", "scripts.seed"])
    if (ROOT / "data" / "external" / "ims" / "IMS.zip").exists():
        import_ims()


def import_ims():
    """Import real NASA IMS run-to-failure data (requires data/external/ims/IMS.zip, see README)."""
    run([PY, "-m", "scripts.import_ims"])


def dev():
    api = subprocess.Popen([str(PY), "-m", "uvicorn", "apps.api.main:app", "--port", "8000"], cwd=ROOT, env=ENV)
    web = subprocess.Popen([NPM, "run", "dev"], cwd=WEB, env=ENV)
    print("API http://127.0.0.1:8000/docs · Web http://localhost:5173 · Ctrl+C to stop", flush=True)
    try:
        api.wait()
        web.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in (api, web):
            p.terminate()


def test():
    run([PY, "-m", "pytest", "--cov=services", "--cov=apps", "--cov=evaluation", "--cov-report=term", "-W", "ignore::DeprecationWarning"])
    run([PY, "-m", "ruff", "check", "apps", "services", "ml", "evaluation", "scripts", "tests"])
    run([NPX, "tsc", "-b", "--noEmit"], cwd=WEB)
    run([NPM, "run", "lint"], cwd=WEB)
    run([NPM, "run", "format:check"], cwd=WEB)
    run([NPM, "test"], cwd=WEB)


def e2e():
    run([NPX, "playwright", "test"], cwd=WEB)


def benchmark():
    run([PY, "-m", "evaluation.tune", "14"])
    run([PY, "-m", "scripts.run_benchmarks"])


def report():
    run([PY, "-m", "evaluation.report"])


def reindex():
    run([PY, "-c", "from services.core.db import SessionLocal; from services.retrieval.index import rebuild_all; print(rebuild_all(SessionLocal()))"])


def mlflow():
    from services.core.config import get_settings

    run([PY, "-m", "mlflow", "ui", "--backend-store-uri", get_settings().mlflow_uri, "--port", "5000"])


def llm_check():
    run([PY, "-c", "import json; from services.llm.provider import check_connection; print(json.dumps(check_connection(), indent=2))"])


def train():
    run([PY, "-c", "from services.core.db import session_scope; from ml.pipeline import train_all\n"
                   "with session_scope() as db: train_all(db)"])
    run([PY, "scripts/import_ims.py", "--report-only"])


def gen_api():
    run([NPM, "run", "gen:api"], cwd=WEB)


TASKS = {"import-ims": import_ims, "setup": setup, "up": up, "seed": seed, "dev": dev, "test": test, "e2e": e2e, "benchmark": benchmark,
         "report": report, "reindex": reindex, "mlflow": mlflow, "gen-api": gen_api,
         "llm-check": llm_check, "train": train}

if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    if len(sys.argv) < 2 or sys.argv[1] not in TASKS:
        print(__doc__)
        sys.exit(1)
    TASKS[sys.argv[1]]()
