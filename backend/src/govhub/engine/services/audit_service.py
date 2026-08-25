"""Read-only, append-only audit trail."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from govhub.engine import models, schemas
from govhub.engine.services.submission_service import get_submission_or_404


def get_audit_trail(db: DBSession, submission_id: str, since: Optional[datetime] = None) -> list[schemas.AuditEntry]:
    get_submission_or_404(db, submission_id)
    q = db.query(models.AuditEntry).filter_by(submission_id=submission_id)
    if since is not None:
        q = q.filter(models.AuditEntry.timestamp >= since)
    rows = q.order_by(models.AuditEntry.timestamp, models.AuditEntry.id).all()
    return [
        schemas.AuditEntry(
            timestamp=r.timestamp, actor=r.actor, action=r.action, ruleVersion=r.rule_version, details=r.details
        )
        for r in rows
    ]
