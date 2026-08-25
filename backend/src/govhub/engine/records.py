"""
Projection of graph state into the record tables, plus the audit trail.

The direction of travel is one-way and never reversed: the checkpointer says
what is true, this module writes that down. Nothing here is ever read back to
decide what the graph should do next — if it were, it would be a second
source of truth for graph position, which is exactly what this rebuild set
out to remove.

`sync()` is a whole-state upsert, not a diff, so it is idempotent: running it
twice for the same graph state leaves the database in the same place. That
matters because an HTTP retry can and does replay a turn.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from govhub.engine import config, question_bank, models
from govhub.engine.models import now_utc


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def write_audit(
    db: DBSession,
    submission_id: str,
    actor: str,
    action: str,
    rule_version: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> models.AuditEntry:
    """Append-only. Every state-changing path calls this — if a change
    doesn't produce an audit entry, it isn't done."""
    entry = models.AuditEntry(
        submission_id=submission_id,
        actor=actor,
        action=action,
        rule_version=rule_version,
        details=details,
    )
    db.add(entry)
    return entry


def last_activity_at(db: DBSession, submission: models.Submission) -> datetime:
    """When anything last HAPPENED to this request.

    There is no `updated_at` column on `submissions`, so this is derived from
    the three places a change actually lands:

      * `answers.updated_at` -- carries `onupdate`, so it moves when an answer
        is written OR rewritten. This is the submitter's own work, and it is
        the one source that cannot be dropped: answering a question writes no
        audit entry (only resume, rename, post-dispatch chat and discard do),
        so audit alone would show a request as untouched through the whole
        interview.
      * `audit_entries.timestamp` -- append-only, and covers everything the
        reviewer and Task Force sides do: dispatch, decisions, assignment.
      * `submission.created_at` -- the floor, for a request nothing has yet
        happened to.

    Deliberately NOT `last_resumed_at`. Re-opening a request to look at it is
    not a change to it, and a list ordered or labelled by "last updated" that
    jumps every time somebody merely reads a row tells the reader nothing.

    It lives here rather than in either service because both sides need it and
    the import arrow between them already points one way (submission_service
    reads reviewer.service, never the reverse).
    """
    newest_answer = db.execute(
        select(func.max(models.Answer.updated_at)).where(
            models.Answer.submission_id == submission.id
        )
    ).scalar_one_or_none()
    newest_audit = db.execute(
        select(func.max(models.AuditEntry.timestamp)).where(
            models.AuditEntry.submission_id == submission.id
        )
    ).scalar_one_or_none()
    return max(t for t in (submission.created_at, newest_answer, newest_audit) if t is not None)


def _sync_answers(db: DBSession, submission_id: str, answers: list[dict]) -> None:
    existing = {
        row.question_id: row
        for row in db.execute(
            select(models.Answer).where(models.Answer.submission_id == submission_id)
        ).scalars()
    }
    seen: set[str] = set()
    for a in answers:
        qid = a["questionId"]
        seen.add(qid)
        row = existing.get(qid)
        if row is None:
            db.add(
                models.Answer(
                    submission_id=submission_id,
                    question_id=qid,
                    text=a.get("text") or "",
                    value=a.get("value"),
                    source=a.get("source", "typed"),
                    provenance=a.get("provenance"),
                    relevance_score=a.get("relevanceScore"),
                )
            )
        else:
            row.text = a.get("text") or ""
            row.value = a.get("value")
            row.source = a.get("source", "typed")
            row.provenance = a.get("provenance")
            row.relevance_score = a.get("relevanceScore")

    # An answer can leave graph state only if a question stopped being
    # askable; the record follows so the two never disagree.
    for qid, row in existing.items():
        if qid not in seen:
            db.delete(row)


def _sync_activations(db: DBSession, submission_id: str, triggered: list[dict]) -> None:
    existing = {
        row.team_id: row
        for row in db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    }
    seen: set[str] = set()
    for t in triggered:
        seen.add(t["teamId"])
        row = existing.get(t["teamId"])
        if row is None:
            db.add(
                models.TeamActivation(
                    submission_id=submission_id,
                    team_id=t["teamId"],
                    team_name=t["teamName"],
                    engagement=t["engagement"],
                    risk_tier=t["riskTier"],
                    sla_hours=t["slaHours"],
                    matched_rule_ids=list(t.get("matchedRuleIds") or []),
                    rule_version=config.RULESET_VERSION,
                )
            )
        else:
            row.team_name = t["teamName"]
            row.engagement = t["engagement"]
            row.risk_tier = t["riskTier"]
            row.sla_hours = t["slaHours"]
            row.matched_rule_ids = list(t.get("matchedRuleIds") or [])
            row.rule_version = config.RULESET_VERSION

    # A team can go from TRIGGERED back to PENDING/RULED_OUT if an answer is
    # revised before dispatch — the activation record must not outlive it.
    for team_id, row in existing.items():
        if team_id not in seen:
            db.delete(row)


def _sync_documents(db: DBSession, submission_id: str, documents: list[dict], stored_paths: dict[str, str]) -> None:
    existing = {
        row.id: row
        for row in db.execute(
            select(models.Document).where(models.Document.submission_id == submission_id)
        ).scalars()
    }
    seen: set[str] = set()

    for d in documents:
        seen.add(d["documentId"])
        row = db.get(models.Document, d["documentId"])
        if row is None:
            db.add(
                models.Document(
                    id=d["documentId"],
                    submission_id=submission_id,
                    filename=d["filename"],
                    doc_type=d["docType"],
                    uploaded_at=_parse_iso(d.get("uploadedAt")) or now_utc(),
                    extraction_status=d.get("extractionStatus", "pending"),
                    stored_path=stored_paths.get(d["documentId"], ""),
                )
            )
        else:
            row.extraction_status = d.get("extractionStatus", row.extraction_status)

    # A discarded upload leaves the graph state, and its record must leave with
    # it — same rule as a de-activated team above. Without this the reviewer
    # package still listed the file the submitter had already replaced, which
    # is worse than never having shown it: it reads as evidence they stand by.
    # The stored file itself is left on disk deliberately; the audit log names
    # the discard, and a request under governance review should not be able to
    # destroy its own history.
    for document_id, row in existing.items():
        if document_id not in seen:
            db.delete(row)


def _sync_dispatch(db: DBSession, submission_id: str, state: dict) -> None:
    ticket_id = state.get("ticket_id")
    if not ticket_id:
        return
    dispatched_at = _parse_iso(state.get("dispatched_at")) or now_utc()

    if db.get(models.Ticket, ticket_id) is None:
        db.add(models.Ticket(id=ticket_id, submission_id=submission_id, dispatched_at=dispatched_at))

    existing = {
        row.team_id
        for row in db.execute(
            select(models.TeamRecord).where(models.TeamRecord.submission_id == submission_id)
        ).scalars()
    }
    for rec in state.get("team_records") or []:
        if rec["teamId"] in existing:
            continue
        db.add(
            models.TeamRecord(
                id=rec["recordId"],
                ticket_id=ticket_id,
                submission_id=submission_id,
                team_id=rec["teamId"],
                status="in_review",
                sla_start_at=_parse_iso(rec.get("slaStartAt")) or dispatched_at,
            )
        )


def sync(
    db: DBSession,
    state: dict,
    actor: str,
    action: str,
    details: Optional[dict] = None,
    stored_paths: Optional[dict[str, str]] = None,
) -> None:
    """Mirror one checkpointed graph state into the record tables and append
    one audit entry for the turn that produced it. Commits.

    Idempotent: replaying the same state is a no-op apart from the audit
    entry, which is append-only by design (a retry genuinely did happen, and
    the trail should say so).
    """
    submission_id = state["submission_id"]
    submission = db.get(models.Submission, submission_id)
    if submission is None:
        return

    _sync_answers(db, submission_id, state.get("answers") or [])
    _sync_activations(db, submission_id, (state.get("routing") or {}).get("triggered") or [])
    _sync_documents(db, submission_id, state.get("documents") or [], stored_paths or {})
    _sync_dispatch(db, submission_id, state)

    submission.sealed_at = _parse_iso(state.get("sealed_at"))
    # Only ever FILLS a blank. Overwriting here would relabel a request with
    # whatever version happened to be current at seal time, which is not the
    # wording its answers were actually given against.
    if (state.get("routing") or {}).get("complete") and not submission.ruleset_version_used:
        submission.ruleset_version_used = question_bank.current_version()

    write_audit(
        db,
        submission_id,
        actor,
        action,
        rule_version=config.RULESET_VERSION if (state.get("routing") or {}).get("complete") else None,
        details=details,
    )

    try:
        db.commit()
    except IntegrityError:
        # A concurrent turn for the same submission already wrote these rows.
        # The unique constraints (one ticket per submission, one record per
        # team, one answer per question) are what make that safe to swallow:
        # the winner wrote exactly what we were about to write.
        db.rollback()
