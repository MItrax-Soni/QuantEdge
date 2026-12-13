from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(db: Session, user_id: int | None, action: str, entity_type: str | None = None, entity_id: int | None = None, **meta) -> None:
    """Append an audit record (committed together with the caller's transaction)."""
    db.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id, meta=meta or None))
