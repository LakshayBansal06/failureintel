from __future__ import annotations

import time
from collections import Counter, deque

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from apps.api.deps import Principal, current_user, require
from apps.api.out import DemoUser, LoginOut, SystemInfo, UserOut
from apps.api.schemas import LoginIn
from services.core import audit
from services.core.config import get_settings
from services.core.db import get_db
from services.core.models import Document, Incident, IngestionJob, SensorWindow, User
from services.core.security import PERMISSIONS, allowed, clearance_for, create_token, verify_password

router = APIRouter()
REQUESTS: deque = deque(maxlen=5000)  # (ts, method, path_template, status, ms) — filled by middleware


def _user_out(u: User) -> UserOut:
    return UserOut(user_id=u.user_id, email=u.email, name=u.name, role=u.role, clearance=list(clearance_for(u.role)),
                   permissions=[p for p in PERMISSIONS if allowed(u.role, p)])


@router.post("/api/v1/auth/login", response_model=LoginOut, tags=["auth"])
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if u is None or not verify_password(body.password, u.password_hash):
        audit.record(db, "anonymous", "auth.failed", "user", body.email[:60])
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    audit.record(db, u.user_id, "auth.login", "user", u.user_id)
    db.commit()
    return LoginOut(access_token=create_token(u.user_id, u.role), user=_user_out(u))


@router.get("/api/v1/auth/me", response_model=UserOut, tags=["auth"])
def me(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return _user_out(db.get(User, user.user_id))


@router.get("/api/v1/auth/demo-users", response_model=list[DemoUser], tags=["auth"])
def demo_users(db: Session = Depends(get_db)):
    if get_settings().env == "prod":
        return []
    return [DemoUser(email=u.email, name=u.name, role=u.role) for u in db.scalars(select(User).order_by(User.user_id)).all()]


@router.get("/healthz", tags=["system"])
def healthz():
    return {"status": "ok"}


@router.get("/readyz", tags=["system"])
def readyz(db: Session = Depends(get_db)):
    s = get_settings()
    checks: dict[str, dict] = {}

    def check(name, fn):
        t0 = time.perf_counter()
        try:
            detail = fn()
            checks[name] = {"ok": True, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000, 1)}
        except Exception as exc:  # noqa: BLE001
            checks[name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}

    check("database", lambda: db.execute(text("select count(*) from incidents")).scalar())
    from services.graph.store import get_graph
    from services.ingestion.parsers import ocr_available
    from services.retrieval import models as rm
    from services.retrieval.index import get_indexes

    def idx():
        st = get_indexes().stats()
        if st["items"] == 0:
            raise RuntimeError("indexes empty — run `tasks.py seed`")
        return st

    check("indexes", idx)
    check("graph", lambda: get_graph().stats()["nodes"])
    check("embedder", lambda: rm.get_embedder().name)
    check("reranker", lambda: rm.get_reranker().name)
    check("ocr", lambda: "rapidocr" if ocr_available() else (_ for _ in ()).throw(RuntimeError("OCR engine missing")))
    if s.profile == "full":  # pragma: no cover - docker services
        import httpx

        check("qdrant", lambda: httpx.get(s.qdrant_url + "/readyz", timeout=3).status_code)
        check("opensearch", lambda: httpx.get(s.opensearch_url, timeout=3).status_code)

        def neo():
            from neo4j import GraphDatabase

            with GraphDatabase.driver(s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password)) as d:
                d.verify_connectivity()
            return "ok"

        check("neo4j", neo)

        def red():
            import redis

            return redis.from_url(s.redis_url).ping()

        check("redis", red)
    ok = all(c["ok"] for c in checks.values())
    return JSONResponse({"status": "ready" if ok else "degraded", "profile": s.profile, "checks": checks},
                        status_code=200 if ok else 503)


@router.get("/api/v1/system/info", response_model=SystemInfo, tags=["system"])
def system_info(user: Principal = Depends(current_user), db: Session = Depends(get_db)):
    from services.analytics import horizon
    from services.graph.store import get_graph
    from services.ingestion.parsers import ocr_available
    from services.llm.provider import mode
    from services.retrieval import models as rm
    from services.retrieval.index import get_indexes

    s = get_settings()
    prov = Counter()
    for model in (Incident, Document):
        for p, n in db.execute(select(model.provenance, func.count()).group_by(model.provenance)).all():
            prov[p] += n
    return SystemInfo(profile=s.profile, llm=mode(), models=rm.describe(), index=get_indexes().stats(), graph=get_graph().stats(),
                      ocr_available=ocr_available(), data_horizon=horizon(db).isoformat(), provenance_counts=dict(prov),
                      demo_password_hint=None)


@router.get("/api/v1/metrics", tags=["system"])
def metrics(user: Principal = Depends(require("metrics:read")), db: Session = Depends(get_db)):
    now = time.time()
    recent = [r for r in REQUESTS if now - r[0] < 3600]
    by_path: dict[str, list] = {}
    for r in recent:
        by_path.setdefault(f"{r[1]} {r[2]}", []).append(r)
    routes = []
    for k, rows in sorted(by_path.items(), key=lambda kv: -len(kv[1]))[:25]:
        ms = sorted(x[4] for x in rows)
        routes.append({"route": k, "count": len(rows), "errors": sum(1 for x in rows if x[3] >= 500),
                       "p50_ms": round(ms[len(ms) // 2], 1), "p95_ms": round(ms[int(len(ms) * 0.95) - 1 if len(ms) > 1 else 0], 1)})
    jobs = dict(db.execute(select(IngestionJob.status, func.count()).group_by(IngestionJob.status)).all())
    # drift: recent vs baseline sensor feature distributions (mean shift in baseline standard deviations)
    rows = db.execute(select(SensorWindow.window_index, SensorWindow.features)).all()
    early = [f for i, f in rows if i < 24]
    late = [f for i, f in rows if i >= 96]
    drift = {}
    for k in ("rms", "kurtosis", "velocity_rms_mm_s", "spectral_centroid"):
        a = [f[k] for f in early]
        b = [f[k] for f in late]
        if a and b:
            mu = sum(a) / len(a)
            sd = (sum((x - mu) ** 2 for x in a) / len(a)) ** 0.5 or 1e-9
            drift[k] = round((sum(b) / len(b) - mu) / sd, 2)
    return {"window_s": 3600, "requests": len(recent), "error_rate": round(sum(1 for r in recent if r[3] >= 500) / max(len(recent), 1), 4),
            "routes": routes, "ingestion_jobs": jobs, "queue_depth": jobs.get("queued", 0) + jobs.get("running", 0),
            "sensor_feature_drift_sd": drift}
