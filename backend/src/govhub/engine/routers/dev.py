"""
*** NOT part of api/openapi.yaml. Local test-harness only. ***

The Submitter-flow contract (14 endpoints in api/openapi.yaml) has no "raise
a clarification" endpoint on purpose — raising one is the Reviewer flow's
action, and the Reviewer flow is a separate, out-of-scope PRD/flow (see
CLAUDE.md, PRD §3 non-goals). This backend only owns the Submitter-facing
half of the clarification lifecycle: `GET .../clarifications` and
`POST .../clarifications/{id}/answer`, both implemented in
app/routers/clarifications.py exactly as specified.

To exercise that Submitter-facing half end-to-end without a Reviewer flow to
drive it, this router provides a minimal, clearly-labeled stand-in for "a
reviewer raised a clarification" — every path here is prefixed `/dev` and is
routed under its own tag so it is impossible to mistake for the real
contract. Delete this file (and its one line of registration in main.py) any
time without touching the real API surface.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DBSession

from govhub.engine import schemas
from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import clarification_service

router = APIRouter(prefix="/dev", tags=["Dev-only (not in openapi.yaml)"])


@router.post("/submissions/{submissionId}/clarifications", response_model=schemas.Clarification)
def raise_clarification(
    submissionId: str,
    body: schemas.RaiseClarificationRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return clarification_service.raise_clarification(
        db, submissionId, body.questionId, body.question, body.askedBy, actor
    )
