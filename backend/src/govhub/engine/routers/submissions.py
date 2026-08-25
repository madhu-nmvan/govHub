from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session as DBSession

from govhub.engine import schemas
from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import submission_service

router = APIRouter(tags=["Submissions"])


@router.post("/submissions/{submissionId}/dispatch", response_model=schemas.DispatchResult)
def dispatch(submissionId: str, db: DBSession = Depends(get_db), actor: str = Depends(get_actor)):
    """201 on the dispatch that actually fired, 200 on every idempotent replay."""
    status_code, result = submission_service.dispatch(db, submissionId, actor)
    return JSONResponse(status_code=status_code, content=jsonable_encoder(result))


@router.get("/submissions/{submissionId}/status", response_model=schemas.SubmissionStatus)
def get_submission_status(submissionId: str, db: DBSession = Depends(get_db)):
    return submission_service.get_submission_status(db, submissionId)


@router.patch("/submissions/{submissionId}", response_model=schemas.SubmissionStatus)
def rename_submission(
    submissionId: str,
    body: schemas.RenameSubmissionRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Rename a request.

    PATCH because it edits one attribute of the request rather than advancing
    the flow, and it is the only write that stays open after dispatch: a name
    is not part of the package a governance team decided on.
    """
    return submission_service.rename_submission(db, submissionId, body.title, actor)


@router.delete("/submissions/{submissionId}", status_code=204)
def discard_submission(submissionId: str, db: DBSession = Depends(get_db), actor: str = Depends(get_actor)):
    """Withdraw a request. Soft delete — nothing is erased, the checkpoint and
    every audit entry stay exactly where they were."""
    submission_service.discard_submission(db, submissionId, actor)
