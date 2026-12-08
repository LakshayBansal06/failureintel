from __future__ import annotations

from sqlalchemy.orm import Session

from services.core.models import AuditEvent


def record(db: Session, actor_id: str, action: str, entity_type: str, entity_id: str, **payload) -> None:
    db.add(AuditEvent(actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id, payload=payload))
