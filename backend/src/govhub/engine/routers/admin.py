"""
Demo controls: clearing the board.

Real endpoints rather than a script, because the person who needs them is
mid-demo with a browser open, not in a terminal. They are destructive and
unauthenticated, which is defensible for a local demo build and nothing else
— see the note on the router.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from govhub.engine import schemas
from govhub.engine.database import get_db
from govhub.engine.deps import get_actor
from govhub.engine.services import reset_service


class ResetConfirmation(BaseModel):
    """The word, typed out.

    Named for what it guards rather than the generic "confirm": there is an
    unrelated ConfirmRequest in schemas.py for accepting prefills, and while
    both were called the same thing FastAPI could not use either bare name in
    the OpenAPI document. It fell back to module-qualified names
    (`app__routers__admin__ConfirmRequest`), which leaked the package layout
    into the public contract and drifted from the hand-written api/openapi.yaml
    that had always called it plain `ConfirmRequest`.

    These endpoints wipe the database, the graph checkpoints and every
    uploaded file, and they are unauthenticated. During this build the
    submissions reset fired twice from a caller I could not identify — the
    signature was unmistakable (SQL rows, checkpoints AND upload directories
    all gone together, which only `reset_submissions` does).

    Rather than keep guessing, the door is now bolted: no confirm phrase, no
    deletion. A stray fetch, a replayed request, a mis-wired button or a
    curl from history cannot destroy the board, because none of them will be
    carrying `confirm: "DELETE"`.
    """

    confirm: str = ""


REQUIRED_CONFIRMATION = "DELETE"


def _guard(body: ResetConfirmation | None) -> None:
    if not body or body.confirm != REQUIRED_CONFIRMATION:
        raise schemas.ApiException(
            400,
            "CONFIRMATION_REQUIRED",
            'This permanently deletes data. Send {"confirm": "DELETE"} to proceed.',
        )

# NOT mounted in a deployed environment. In the real system this is an Admin
# capability behind an AD group, and the operations below are audited rather
# than silent. Here they exist so a demo can be run twice.
router = APIRouter(tags=["Admin"])


@router.get("/admin/data-summary")
def data_summary(db: DBSession = Depends(get_db)):
    """What exists right now, so a confirm dialog can name it instead of
    asking someone to delete on faith."""
    return reset_service.summary(db)


@router.post("/admin/reset/reviews")
def reset_reviews(
    body: ResetConfirmation | None = None,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Throw away every decision, clock and notification. Submissions and
    their dispatches survive, so the same request can be reviewed again
    without re-answering the interview."""
    _guard(body)
    return reset_service.reset_reviews(db)


@router.post("/admin/reset/submissions")
def reset_submissions(
    body: ResetConfirmation | None = None,
    db: DBSession = Depends(get_db),
    actor: str = Depends(get_actor),
):
    """Throw away every submission — and necessarily every review, since a
    review of a submission that no longer exists is unrenderable.

    Requires `{"confirm": "DELETE"}` — see ResetConfirmation."""
    _guard(body)
    return reset_service.reset_submissions(db)
