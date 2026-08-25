"""
Agentic Governance Hub — Submitter Flow API (local-only build).

FastAPI + LangGraph + SQLite + local filesystem. No AWS services, no
no managed model gateway — see README.md for the full list of local stand-ins.

The lifecycle of a submission is a single LangGraph run
(app/graph/submission_graph.py) checkpointed to SQLite; every endpoint here
is a resume of that run. The SQLAlchemy tables alongside it hold records, not
position.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from govhub.engine import config
from govhub.engine.database import init_db
from govhub.engine.reviewer.router import router as reviewer_router
from govhub.engine.routers import admin, audit, clarifications, dev, reuse, sessions, settings, submissions, taskforce
from govhub.engine.routers import question_bank as question_bank_router
from fastapi.exceptions import RequestValidationError

from govhub.engine.schemas import ApiException, Error


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    # The graph's checkpoint tables are created lazily by the checkpointer on
    # first use.
    #
    # The seeded catalogue is recorded as the first published version if
    # nothing has been published yet. Without this the FIRST real edit from
    # Administration would have no baseline to diff against, so it would
    # notify nobody — the one change most worth announcing would be the one
    # change that stayed silent. Recording it notifies nobody by design; there
    # is no "before" to have changed from.
    _seed_published_bank()
    yield


def _seed_published_bank() -> None:
    from govhub.engine import question_bank as qb
    from govhub.engine import question_bank_publish as publisher
    from govhub.engine.database import SessionLocal

    db = SessionLocal()
    try:
        if publisher.published_version(db) is None:
            publisher.publish(db, teams=qb.teams(), intake_bank=qb.intake_bank(), actor="seed")
            db.commit()
    except Exception:
        # A catalogue baseline is a convenience, never a reason the API fails
        # to start. Everything downstream already tolerates its absence.
        db.rollback()
    finally:
        db.close()


app = FastAPI(
    title="Agentic Governance Hub — Submitter Flow API (local)",
    version="0.2.0",
    description=(
        "Local-only implementation of api/openapi.yaml — no AWS, no managed model gateway. "
        "One LangGraph run per submission, interrupt/resume checkpointed to SQLite. "
        "See backend/README.md."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ApiException)
def handle_api_exception(request: Request, exc: ApiException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=jsonable_encoder(exc.error))


@app.exception_handler(RequestValidationError)
def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Schema rejections in this API's own `Error` shape.

    FastAPI's default is a `{"detail": [...]}` dump that also ECHOES THE INPUT.
    Two problems with that here. A client written against this contract parses
    `{code, message}` and gets neither, so a routine mistake surfaces as an
    unrecognisable failure. And the echo is unbounded: posting 156 answers to
    a 40-item endpoint returned all 156 back inside the error body, which is
    both useless to read and a way to reflect submission content into a log.

    The first violation is named, in a sentence that says what to do. The rest
    are counted, not dumped.
    """
    errors = exc.errors()
    first = errors[0] if errors else {}
    # ("body", "answers") -> "answers"; ("body", "answers", 3, "value") -> "answers[3].value"
    parts = [str(p) for p in first.get("loc", ()) if p != "body"]
    field = ""
    for p in parts:
        field += f"[{p}]" if p.isdigit() else (f".{p}" if field else p)

    message = first.get("msg", "Request was not valid.")
    if field:
        message = f"{field}: {message}"
    if len(errors) > 1:
        message += f" ({len(errors) - 1} more problem{'s' if len(errors) > 2 else ''}.)"

    return JSONResponse(
        status_code=422,
        content=jsonable_encoder(
            Error(code="INVALID_REQUEST", message=message, details={"problems": len(errors)})
        ),
    )


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}


app.include_router(sessions.router)
# Before submissions on purpose. Starlette matches in registration order, and
# `/submissions/previous` is a literal that `/submissions/{submissionId}`
# would otherwise swallow — looking up a submission whose id is "previous".
app.include_router(reuse.router)
app.include_router(question_bank_router.router)
app.include_router(submissions.router)
app.include_router(clarifications.router)
app.include_router(audit.router)
app.include_router(reviewer_router)
app.include_router(settings.router)
app.include_router(admin.router)
app.include_router(dev.router)
app.include_router(taskforce.router)
