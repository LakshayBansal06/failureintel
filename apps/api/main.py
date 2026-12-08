"""FAILUREINTEL API — FastAPI application factory."""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apps.api.routers import assets, benchmark, investigations, knowledge, sensors, system
from services.core.config import get_settings
from services.core.logging import configure_logging, log

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
logger = logging.getLogger("api")


def _warm() -> None:
    """Load indexes, graph and models in the background so /readyz turns green quickly."""
    try:
        from services.graph.store import get_graph
        from services.retrieval.index import get_indexes
        from services.retrieval.models import get_embedder, get_reranker

        get_indexes()
        get_graph()
        get_embedder()
        get_reranker()
    except Exception:  # noqa: BLE001
        logger.exception("warm-up failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    threading.Thread(target=_warm, daemon=True).start()
    log(logger, "startup", profile=get_settings().profile)
    yield


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(lifespan=lifespan, title="FAILUREINTEL API", version="0.1.0",
                  description="Temporal, evidence-grounded failure intelligence for rotating machinery. Decision support only.")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"], allow_credentials=True)

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001
            logger.exception("unhandled error")
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
        ms = (time.perf_counter() - t0) * 1000
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        system.REQUESTS.append((time.time(), request.method, path, response.status_code, ms))
        if not path.endswith("/stream"):
            log(logger, "request", method=request.method, path=path, status=response.status_code, ms=round(ms, 1),
                user=getattr(request.state, "user_id", None))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    for r in (system.router, assets.router, investigations.router, knowledge.router, sensors.router, benchmark.router):
        app.include_router(r)

    return app


app = create_app()
