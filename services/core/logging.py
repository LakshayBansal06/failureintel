"""Structured JSON logging and a lightweight, Langfuse-compatible trace recorder.

Traces are written as JSON lines to `data/runtime/traces.jsonl` (one span per line with
trace_id/span name/latency/attributes) so they can be shipped to Langfuse or any OTLP collector.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from services.core.config import get_settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.utcnow().isoformat(timespec="milliseconds") + "Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("httpx", "urllib3", "multipart", "pdfminer", "fontTools", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def log(logger: logging.Logger, msg: str, **fields) -> None:
    logger.info(msg, extra={"extra_fields": fields})


_lock = threading.Lock()


@contextmanager
def trace_span(name: str, trace_id: str | None = None, **attrs):
    """Record a span. Yields a dict that callers may enrich with attributes."""
    span = {"trace_id": trace_id or uuid.uuid4().hex, "span": name, "attrs": dict(attrs)}
    t0 = time.perf_counter()
    status = "ok"
    try:
        yield span
    except Exception as exc:  # pragma: no cover - re-raised
        status = f"error:{type(exc).__name__}"
        raise
    finally:
        span["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        span["status"] = status
        span["ts"] = datetime.utcnow().isoformat() + "Z"
        path = get_settings().data_dir / "traces.jsonl"
        with _lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(span, default=str) + "\n")
