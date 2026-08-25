"""
SUB-13 / SUB-14 / SUB-03 — reuse and sanity checks across submissions.

Read endpoints hang off `/submissions/{id}`; the one WRITE hangs off
`/sessions/{id}` like every other write in this flow, because it resumes the
graph and the session id is the graph handle. Splitting them that way is not
cosmetic — it is what stops someone adding a write path that bypasses the
checkpoint.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import reuse_service

router = APIRouter(tags=["Reuse"])


class CopyForwardRequest(BaseModel):
    sourceSubmissionId: str
    questionIds: list[str] = Field(default_factory=list)


@router.get("/submissions/previous")
def previous(exclude: str = "", limit: int = 10, db: DBSession = Depends(get_db)):
    """Sealed submissions worth starting from, newest first."""
    return {"items": reuse_service.previous_submissions(db, exclude=exclude, limit=limit)}


@router.get("/submissions/{submissionId}/copyable")
def copyable(submissionId: str, from_: str = "", db: DBSession = Depends(get_db)):
    """What COULD be carried over from `from_`, without carrying any of it.

    Returned rather than applied so the submitter picks. `stale` marks the
    answers that describe this request rather than the product, which the UI
    offers pre-unticked.
    """
    return {"items": reuse_service.copyable_answers(db, from_, submissionId)}


@router.post("/sessions/{sessionId}/copy-forward")
def copy_forward(
    sessionId: str,
    body: CopyForwardRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Bring chosen answers over as unconfirmed prefills. Returns the same
    AgentState envelope as every other write, so the client needs no special
    case to render the result."""
    return reuse_service.copy_forward(
        db, sessionId, body.sourceSubmissionId, body.questionIds, actor
    )


@router.get("/submissions/{submissionId}/duplicate-check")
def duplicate_check(submissionId: str, db: DBSession = Depends(get_db)):
    """SUB-13. Warns, never blocks — a legitimately similar second request
    must always be able to proceed."""
    return reuse_service.duplicate_check(db, submissionId)


@router.get("/submissions/{submissionId}/document-warnings")
def document_warnings(submissionId: str, db: DBSession = Depends(get_db)):
    """SUB-03. Documents that were read successfully and answered nothing."""
    return reuse_service.document_mismatch(db, submissionId)
