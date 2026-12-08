from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session


def short_uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def stable_id(prefix: str, *parts: object, n: int = 10) -> str:
    h = hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:n].upper()
    return f"{prefix}-{h}"


def next_seq_id(db: Session, model, column, prefix: str, width: int = 4) -> str:
    """Next human-readable sequential ID such as INC-0161 (string sort is safe with fixed width)."""
    nums = [int(v.split("-")[-1]) for (v,) in db.execute(select(column).where(column.like(f"{prefix}-%"))).all()
            if v.split("-")[-1].isdigit()]  # ignore non-numeric IDs such as INC-IMS31 (imported real data)
    return f"{prefix}-{(max(nums) + 1 if nums else 1):0{width}d}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
