"""Authentication (JWT), password hashing and role-based access rules.

Access control is expressed as a *clearance*: the set of document/record access levels a role may read.
The same clearance filter is pushed down into every store (SQL WHERE, vector payload filter,
BM25 filter, graph node filter) *before* retrieval, never applied as a post-filter on results.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import bcrypt
import jwt

from services.core.config import get_settings

ROLES = ("engineer", "reliability", "manager", "admin")

CLEARANCE: dict[str, tuple[str, ...]] = {
    "engineer": ("internal",),
    "reliability": ("internal", "restricted"),
    "manager": ("internal", "restricted"),
    "admin": ("internal", "restricted", "confidential"),
}

# permission -> roles allowed
PERMISSIONS: dict[str, tuple[str, ...]] = {
    "read": ROLES,
    "incident:create": ("engineer", "reliability", "admin"),
    "investigation:run": ("engineer", "reliability", "admin"),
    "investigation:review": ("engineer", "reliability", "admin"),
    "ingestion:upload": ("engineer", "reliability", "admin"),
    "entity:review": ("reliability", "admin"),
    "asset:create": ("reliability", "admin"),
    "intervention:record": ("engineer", "reliability", "admin"),
    "benchmark:run": ("reliability", "admin"),
    "audit:read": ("reliability", "manager", "admin"),
    "metrics:read": ("reliability", "manager", "admin"),
    "model:train": ("reliability", "admin"),
}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: str, role: str) -> str:
    s = get_settings()
    now = datetime.utcnow()
    payload = {"sub": user_id, "role": role, "iat": now, "exp": now + timedelta(minutes=s.jwt_ttl_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])


def clearance_for(role: str) -> tuple[str, ...]:
    return CLEARANCE.get(role, ("internal",))


def allowed(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, ())
