"""The published question catalogue, served to the client.

WHY. The browser reads `frontend/src/lib/questionBank.generated.ts`, a file
baked into the bundle at build time. That means an admin edit to a question
cannot reach a live user without regenerating that file and redeploying —
which is the single thing standing between Administration's editor and the
people answering the questions.

Serving the bank here removes that. The payload is addressed by its
content-derived version (app/question_bank_version.py), so it is immutable:
the same version always means the same bytes. That is what makes the ETag
honest rather than decorative — a client can cache forever and revalidate
with one 304, and a publish simply produces a different version.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from govhub.engine import question_bank as qb
from govhub.engine import question_bank_publish as publisher
from govhub.engine.database import get_db
from govhub.engine.reviewer import notifications

router = APIRouter(tags=["Question bank"])


@router.get("/question-bank")
def get_question_bank(if_none_match: str | None = Header(default=None)):
    version = qb.current_version()
    etag = f'"{version}"'

    # Immutable by construction, so a match means "byte-identical", not
    # "probably unchanged". Nothing needs re-sending.
    if if_none_match and if_none_match.strip() == etag:
        return Response(status_code=304, headers={"ETag": etag})

    return JSONResponse(
        {
            "version": version,
            "intake": qb.intake_bank(),
            "teams": qb.teams(),
        },
        headers={
            "ETag": etag,
            # Revalidate every time, but the revalidation is a 304 whenever the
            # version has not moved. `max-age` would let a stale bank linger
            # past a publish, which is exactly the failure this endpoint exists
            # to remove.
            "Cache-Control": "no-cache",
        },
    )


class PublishRequest(BaseModel):
    """The bank Administration is publishing.

    Both lists are required to be non-empty. An empty catalogue is never a
    legitimate publish — it would leave every in-flight request with no
    questions to ask and no rules to route by — so it is refused at the edge
    rather than written and then discovered.
    """

    teams: list[dict] = Field(min_length=1)
    intake: list[dict] = Field(min_length=1)
    actor: str = "admin"


@router.post("/admin/question-bank/publish")
def publish_question_bank(body: PublishRequest, db: DBSession = Depends(get_db)):
    """Record a new published version and notify the teams it affects.

    Idempotent on content: publishing the same bank twice mints no second
    version and rings no second bell, because the version IS the content.

    The baseline is the last published bank, read back from storage — not the
    running seed — so the diff stays honest once Administration, rather than
    a deploy, is what changes the catalogue.
    """
    # No baseline is passed: publish reads the last PUBLISHED bank from
    # storage. Diffing against the running seed would, once Administration
    # owns the catalogue, compare every edit to a file nobody edits and
    # conclude that nothing ever changed.
    result = publisher.publish(
        db,
        teams=body.teams,
        intake_bank=body.intake,
        actor=body.actor,
    )
    db.commit()
    return {
        "version": result.version_id,
        "created": result.created,
        "notified": result.notified,
        "changes": {
            team_id: {"added": c.added, "reworded": c.changed, "removed": c.removed}
            for team_id, c in result.changes.items()
        },
    }


class TeamPublishRequest(BaseModel):
    """One governance team's questionnaire, republished from Administration.

    Administration stores its questionnaires in the task-admin service, whose
    question schema is not the engine's `teams.json` shape. Rather than invent
    a mapping between two different models — and risk notifying people about a
    diff computed from a bad translation — Administration reports what IT
    changed, and the engine turns that into the notification. The counts come
    from the service that actually did the edit.
    """

    teamId: str
    teamName: str = ""
    version: int | None = None
    added: int = 0
    reworded: int = 0
    removed: int = 0


@router.post("/admin/question-bank/team-published")
def team_questionnaire_published(body: TeamPublishRequest, db: DBSession = Depends(get_db)):
    """Tell one governance team its questionnaire moved."""
    known = {t["teamId"] for t in qb.teams()}
    if body.teamId not in known:
        # Notifying an id nobody claims writes a row no one will ever read.
        raise HTTPException(status_code=404, detail=f"Unknown team: {body.teamId}")

    parts = []
    if body.added:
        parts.append(f"{body.added} added")
    if body.reworded:
        parts.append(f"{body.reworded} reworded")
    if body.removed:
        parts.append(f"{body.removed} removed")
    if not parts:
        # A save that changed nothing is not news.
        return {"notified": None, "reason": "no change"}

    version_label = f" (version {body.version})" if body.version is not None else ""
    notifications.notify(
        db,
        recipient=f"reviewer:{body.teamId}",
        kind="question_bank_updated",
        submission_id=publisher.CATALOGUE_SCOPE,
        team_id=body.teamId,
        title=f"Your questionnaire was updated{version_label}",
        body=(
            f"{', '.join(parts)}. "
            "Requests already in flight keep the wording they were answered against."
        ),
        link="/home",
    )
    db.commit()
    return {"notified": f"reviewer:{body.teamId}"}
