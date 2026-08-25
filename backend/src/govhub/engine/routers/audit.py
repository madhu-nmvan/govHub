from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session as DBSession

from govhub.engine import schemas
from govhub.engine.database import get_db
from govhub.engine.services import audit_service

router = APIRouter(tags=["Audit"])


@router.get("/submissions/{submissionId}/audit", response_model=list[schemas.AuditEntry])
def get_audit_trail(submissionId: str, since: Optional[datetime] = Query(default=None), db: DBSession = Depends(get_db)):
    return audit_service.get_audit_trail(db, submissionId, since)
