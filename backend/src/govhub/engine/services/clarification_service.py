"""
Post-dispatch clarification.

Two Submitter-facing endpoints (`GET .../clarifications`,
`POST .../clarifications/{id}/answer`); raising one is the Reviewer flow's
action and reaches this module only through the local dev harness
(app/routers/dev.py).

Two deliberate properties:

* **Dedupe on the question, not the asker.** Two teams asking the same thing
  fold into one clarification with both teams in `dedupedTeams`, so the
  submitter answers once and every waiting team is released together.
* **The answer does NOT rewrite the sealed package.** It lives on the
  Clarification row. Once dispatched, the answers a reviewer already read are
  history; an addendum after the fact is a different artifact from an answer
  given before the seal, and folding one into the other would let a sealed
  record change under a reviewer mid-review.
"""
from __future__ import annotations

from sqlalchemy.orm import Session as DBSession

from govhub.engine import models, schemas
from govhub.engine import question_bank as qb
from govhub.engine.ai_provider import get_ai_provider
from govhub.engine.models import now_utc
from govhub.engine.records import write_audit
from govhub.engine.services.submission_service import get_submission_or_404

CLOSED_TEAM_STATUSES = ("approved", "rejected", "conditions")


def _to_schema(c: models.Clarification) -> schemas.Clarification:
    answer = None
    if c.status == "answered":
        answer = schemas.Answer(
            questionId=c.canonical_question_id,
            text=c.question_text,
            value=c.answer_value,
            source="typed",
            provenance=c.answer_provenance,
            relevanceScore=c.answer_relevance,
        )
    # Resolve the asker to a person. `asked_by` holds either a reviewer's
    # actorId or a bare team id depending on which path raised it, so try the
    # account directory first and fall back to the team catalogue.
    from govhub.engine.reviewer import accounts as reviewer_accounts

    account = reviewer_accounts.resolve_or_none(c.asked_by)
    team_id = account.teamId if account else c.asked_by
    asked_by_name = account.personName or account.displayName if account else None
    asked_by_team = (account.teamName if account else None) or qb.team_name(team_id)

    return schemas.Clarification(
        clarificationId=c.id,
        askedBy=c.asked_by,
        askedByName=asked_by_name,
        askedByTeam=asked_by_team,
        askedAt=c.created_at,
        target=c.target or "submitter",
        question=c.question_text,
        dedupedTeams=list(c.deduped_teams or []),
        dedupedTeamNames=[qb.team_name(t) for t in (c.deduped_teams or [])],
        status=c.status,
        answer=answer,
        answeredAt=c.answered_at,
    )


def _team_record(db: DBSession, submission_id: str, team_id: str) -> models.TeamRecord:
    rec = db.query(models.TeamRecord).filter_by(submission_id=submission_id, team_id=team_id).one_or_none()
    if rec is None:
        raise schemas.ApiException(
            404, "TEAM_NOT_DISPATCHED", f"Team '{team_id}' has no review record for this request."
        )
    return rec


def list_clarifications(db: DBSession, submission_id: str) -> list[schemas.Clarification]:
    get_submission_or_404(db, submission_id)
    rows = (
        db.query(models.Clarification)
        .filter_by(submission_id=submission_id, target="submitter")
        .order_by(models.Clarification.created_at, models.Clarification.id)
        .all()
    )
    return [_to_schema(r) for r in rows]


def _pause_reviewer_clock(db: DBSession, submission_id: str, team_id: str, actor: str) -> None:
    """Keep the reviewer-side state in step with this one.

    Imported inside the function because the reviewer module imports this one:
    the dependency runs one way at module level and both ways at call time.
    """
    from govhub.engine.reviewer import service as reviewer_service

    reviewer_service.on_clarification_raised(db, submission_id, team_id, actor)


def raise_clarification(
    db: DBSession, submission_id: str, question_id: str, question_text: str, asked_by_team: str, actor: str
) -> schemas.Clarification:
    get_submission_or_404(db, submission_id)
    rec = _team_record(db, submission_id, asked_by_team)
    if rec.status in CLOSED_TEAM_STATUSES:
        raise schemas.ApiException(
            409, "TEAM_ALREADY_DECIDED", f"Team '{asked_by_team}' has already decided."
        )

    existing = (
        db.query(models.Clarification)
        .filter_by(submission_id=submission_id, canonical_question_id=question_id, status="requested")
        .one_or_none()
    )
    if existing is not None:
        if asked_by_team not in existing.deduped_teams:
            existing.deduped_teams = [*existing.deduped_teams, asked_by_team]
        rec.status = "clarification_requested"
        _pause_reviewer_clock(db, submission_id, asked_by_team, actor)
        write_audit(
            db,
            submission_id,
            actor,
            "CLARIFICATION_RAISED_DEDUPED",
            details={"clarificationId": existing.id, "team": asked_by_team, "questionId": question_id},
        )
        db.commit()
        return _to_schema(existing)

    clar = models.Clarification(
        submission_id=submission_id,
        canonical_question_id=question_id,
        asked_by=asked_by_team,
        question_text=get_ai_provider().frame_clarification(question_text),
        deduped_teams=[asked_by_team],
        status="requested",
    )
    db.add(clar)
    rec.status = "clarification_requested"
    _pause_reviewer_clock(db, submission_id, asked_by_team, actor)
    db.flush()
    write_audit(
        db,
        submission_id,
        actor,
        "CLARIFICATION_RAISED",
        details={"clarificationId": clar.id, "team": asked_by_team, "questionId": question_id},
    )
    db.commit()
    return _to_schema(clar)


def answer_clarification(
    db: DBSession,
    submission_id: str,
    clarification_id: str,
    answer: schemas.ClarificationAnswer,
    actor: str,
) -> schemas.Clarification:
    clar = db.get(models.Clarification, clarification_id)
    if clar is None or clar.submission_id != submission_id:
        raise schemas.ApiException(404, "NOT_FOUND", f"Clarification {clarification_id} does not exist.")
    if clar.status == "answered":
        raise schemas.ApiException(409, "ALREADY_ANSWERED", "Clarification was already answered.")

    # A clarification is always an open-ended ask by nature (there is no
    # closed option set for a reviewer's free-form follow-up), so it always
    # goes through the real judge, not a fixed score.
    relevance = get_ai_provider().score_relevance(answer.value, clar.question_text, "text")

    clar.status = "answered"
    clar.answer_value = answer.value
    clar.answer_source = "typed"
    clar.answer_provenance = answer.provenance or "clarification-answer"
    clar.answer_relevance = relevance
    clar.answered_at = now_utc()

    # Resume the reviewer-side clock for every team that was waiting on THIS
    # question, and tell them. Other teams waiting on their own clarification
    # are untouched — "other teams are unaffected" (REV-09).
    from govhub.engine.reviewer import service as reviewer_service

    reviewer_service.on_clarification_answered(db, submission_id, clarification_id)

    # Release every team that was waiting on this one question.
    for team_id in clar.deduped_teams:
        rec = db.query(models.TeamRecord).filter_by(submission_id=submission_id, team_id=team_id).one_or_none()
        if rec is not None and rec.status not in CLOSED_TEAM_STATUSES:
            rec.status = "in_review"
        write_audit(
            db,
            submission_id,
            actor,
            "CLARIFICATION_ANSWERED",
            details={"clarificationId": clarification_id, "team": team_id, "relevanceScore": relevance},
        )

    db.commit()
    db.refresh(clar)
    return _to_schema(clar)
