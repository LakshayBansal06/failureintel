from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from services.core.db import get_db
from services.core.models import User
from services.core.security import allowed, clearance_for, decode_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user_id: str
    email: str
    name: str
    role: str
    clearance: tuple[str, ...]


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 token: str | None = Query(default=None, include_in_schema=False),
                 db: Session = Depends(get_db)) -> Principal:
    raw = creds.credentials if creds else token  # query token only used by EventSource/downloads
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_token(raw)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    user = db.get(User, payload.get("sub"))
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown user")
    p = Principal(user.user_id, user.email, user.name, user.role, clearance_for(user.role))
    request.state.user_id = p.user_id
    return p


def require(permission: str):
    def dep(user: Principal = Depends(current_user)) -> Principal:
        if not allowed(user.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{user.role}' lacks permission '{permission}'")
        return user

    return dep
