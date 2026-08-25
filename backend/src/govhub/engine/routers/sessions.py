"""
Everything that resumes a submission's graph thread.

One session == one submission == one graph thread, so every route here is a
`Command(resume=...)` against `thread_id = submissionId`. The old
round1/round2 split is gone: which question comes next is the routing
engine's call, not the URL's, so there is a single `/answer` and a single
`/chat` regardless of whether the question came from the intake bank or a
triggered team's bank.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session as DBSession

from govhub.engine import progress, schemas
from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import scoring_service, submission_service

router = APIRouter(tags=["Session"])


@router.post("/sessions", response_model=schemas.SessionCreated)
def start_or_resume_session(
    body: schemas.SessionCreateRequest | None = None,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return submission_service.start_or_resume_session(
        db,
        body.sessionId if body else None,
        actor,
        title=body.title if body else None,
    )


@router.get("/sessions/{sessionId}", response_model=schemas.SessionView)
def get_session(sessionId: str, db: DBSession = Depends(get_db)):
    return submission_service.get_session(db, sessionId)


@router.post("/sessions/{sessionId}/answer", response_model=schemas.StateEnvelope)
def submit_answer(
    sessionId: str,
    body: schemas.AnswerRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return submission_service.submit_answer(
        db, sessionId, body.questionId, body.value, actor, body.notApplicable, body.source
    )


@router.post("/sessions/{sessionId}/answers", response_model=schemas.StateEnvelope)
def submit_answers(
    sessionId: str,
    body: schemas.AnswerBatchRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """A block of reference fields, saved in one round trip. Same validation
    as `/answer`, same graph resume — just not once per field."""
    return submission_service.submit_answers(
        db, sessionId, [a.model_dump() for a in body.answers], actor
    )


@router.post("/sessions/{sessionId}/confirm", response_model=schemas.StateEnvelope)
def confirm_answers(
    sessionId: str,
    body: schemas.ConfirmRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Accept prefills already on record, in bulk.

    Distinct from `/answer` on purpose. Re-submitting a prefill's own value
    through `/answer` records it as freshly typed and re-runs the relevance
    judge on it — a live model call per free-text answer, which makes
    "accept everything above 90%" cost 50 of them and lose the provenance
    that made the answer trustworthy in the first place. This keeps the
    value, the score and the evidence, and changes only who stands behind it.
    """
    return submission_service.confirm_answers(db, sessionId, body.questionIds, actor)


@router.post("/sessions/{sessionId}/chat", response_model=schemas.ChatResult)
def chat(
    sessionId: str,
    body: schemas.ChatRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return submission_service.chat_turn(db, sessionId, body.message, [h.model_dump() for h in body.history], actor)


@router.post("/sessions/{sessionId}/documents", response_model=schemas.DocumentUploadResult)
def upload_documents(
    sessionId: str,
    files: list[UploadFile] = File(...),
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    return submission_service.upload_documents(db, sessionId, files, actor)


@router.post("/sessions/{sessionId}/documents/discard", response_model=schemas.StateEnvelope)
def discard_documents(
    sessionId: str,
    body: schemas.DiscardDocumentsRequest,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Take uploads back out of the request, with what they contributed.

    POST rather than DELETE because it takes a body of ids and returns the
    whole recomputed AgentState, exactly like every other state-changing call
    in this contract.
    """
    return submission_service.discard_documents(db, sessionId, body.documentIds, actor)


@router.get("/sessions/{sessionId}/ingest-progress", response_model=schemas.IngestProgress | None)
def ingest_progress(sessionId: str):
    """How far through the upload above is, polled while it is still running.

    Deliberately takes no `db` dependency. It is served on a different thread
    from the POST it reports on, and that POST holds a database session for
    its whole (long) life — resolving the session id through SQLAlchemy here
    would put the cheap read behind the expensive write, which is exactly the
    contention this endpoint exists to avoid. `app.progress` keeps its own
    session -> submission alias for that reason.

    `null` means "no upload has run on this session", which is the honest
    answer before the first one and after a restart.
    """
    return progress.snapshot_for_session(sessionId)


@router.get("/sessions/{sessionId}/turn-progress", response_model=schemas.TurnProgress | None)
def turn_progress(sessionId: str):
    """Which of the chat turn's four jobs is running right now.

    Same footing as `ingest-progress` above and for the same reason: no `db`
    dependency, because it is served on a different thread from the `/chat`
    POST it reports on and that POST holds a database session for its whole
    life. `app.progress` keeps its own session-keyed state so this read never
    contends with that write — a progress poll that has to wait on the work it
    is reporting is a progress poll that arrives after the work is done.

    `null` means no turn is in flight, which is the answer between turns, and
    the answer after one ends however it ended. The store never fabricates a
    sequence: a stage is published by the code standing next to the real call,
    so `reviewing` appears when reflect actually runs and never as scenery
    while something else is happening. Advisory, like ingest progress — the
    `/chat` response remains the only source of truth for what was captured.
    """
    return progress.turn_snapshot(sessionId)


@router.get("/sessions/{sessionId}/reaction", response_model=schemas.Reaction)
def reaction(
    sessionId: str,
    answeredQuestionId: str,
    previousReaction: str | None = None,
    db: DBSession = Depends(get_db),
):
    """One sentence reacting to the answer just recorded, for the chat to show
    above the next question.

    Deliberately its OWN request rather than a field on `/answer`. Answering a
    Yes/No is the fastest thing in the product — no model call, ~0.01s — and
    composing this inline would put a model round trip in front of every one
    of ~80 clicks in an interview. The question appears immediately as it
    always has; this arrives a beat later and slots in above it.

    Advisory in the strongest sense: `text: ""` is a perfectly good answer and
    the client already has a deterministic line (`reactionTo`) to fall back
    to. Nothing here is recorded, nothing is scored, and no state changes — a
    reaction is presentation, and the answer of record was settled by the
    POST that preceded this.
    """
    return submission_service.reaction_for(db, sessionId, answeredQuestionId, previousReaction)


@router.post("/sessions/{sessionId}/seal", response_model=schemas.StateEnvelope)
def seal(sessionId: str, db: DBSession = Depends(get_db), actor: str = Depends(get_actor)):
    return submission_service.seal(db, sessionId, actor)


@router.get("/sessions/{sessionId}/scores", response_model=schemas.SubmissionScores)
def get_scores(sessionId: str, force: bool = False, db: DBSession = Depends(get_db)):
    """Quality-of-Submission + Risk dials — see app/services/scoring_service.py.

    Not in api/openapi.yaml; internal to this build, same footing as /dev.
    `force=true` bypasses the in-memory cache and re-evaluates even if the
    answers haven't changed (a rubric or a config edit needs this to show up
    without waiting for an actual answer to change first).
    """
    submission, state = submission_service.submission_and_raw_state(db, sessionId)
    # `db` so the score is read from / written to the submissions row, not
    # just process memory — see scoring_service.score_submission.
    return scoring_service.score_submission(submission.id, state, force=force, db=db)
