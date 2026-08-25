from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DBSession

from govhub.engine import schemas
from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import clarification_service

router = APIRouter(tags=["Clarifications"])


@router.get("/submissions/{submissionId}/clarifications", response_model=list[schemas.Clarification])
def list_clarifications(submissionId: str, db: DBSession = Depends(get_db)):
    return clarification_service.list_clarifications(db, submissionId)


@router.post(
    "/submissions/{submissionId}/clarifications/{clarificationId}/answer",
    response_model=schemas.Clarification,
)
def answer_clarification(
    submissionId: str,
    clarificationId: str,
    body: schemas.AnswerClarificationRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return clarification_service.answer_clarification(db, submissionId, clarificationId, body.answer, actor)
