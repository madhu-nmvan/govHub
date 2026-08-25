"""
SQLAlchemy ORM models — the **record** of what happened, and nothing else.

Where the graph position lives, and where it does not:

  The LangGraph checkpointer (app/graph/submission_graph.py, thread_id =
  submissionId) is the ONLY source of truth for where a submission is in its
  lifecycle. There is deliberately no `phase` column and no Session table
  here. Anything phase-shaped a client sees — `status` on GET /sessions — is
  a read-only projection of graph state computed at response time, never a
  stored value that could drift from the checkpoint.

  These tables hold what a checkpoint is a bad home for: the append-only
  audit trail, the durable dispatch artifacts other systems key off
  (ticketId, per-team recordId, SLA start), the answers-of-record, and the
  post-dispatch clarification lifecycle. They are written as a projection of
  graph state after each turn (app/records.py), so a rebuild from the
  checkpoint alone is always possible.

The published catalog (teams, trigger rules, question banks) is NOT modelled
here either — it is immutable reference data read straight from
app/seed/*.json by app/question_bank.py.

In production this is one DynamoDB table (PK=SUBMISSION#<id>); locally it is
plain SQLite — same guarantees (append-only audit, idempotent writes), zero
AWS.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from govhub.engine.database import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator):
    """
    SQLite has no native timezone-aware datetime type: SQLAlchemy's plain
    `DateTime(timezone=True)` writes an aware datetime fine, but a value read
    back through a *different* Session (e.g. a later HTTP request) comes back
    naive — silently dropping tzinfo. Every timestamp here is UTC by
    construction (`now_utc()` is the only producer), so we store naive-UTC on
    write and reattach `timezone.utc` on read, making every DateTime column
    round-trip as tz-aware UTC regardless of how many requests apart the
    write and the read are.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Submission(Base):
    """The submission of record. `session_id` is the client-facing handle for
    the same graph run — one session per submission, forever; it exists so
    POST /sessions can be idempotent on a sessionId the client already holds.
    `sealed_at` / `discarded_at` are recorded facts, not phase flags: phase
    itself is always read from the checkpointer."""

    __tablename__ = "submissions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    session_id: Mapped[str] = mapped_column(String, unique=True, nullable=False, default=new_uuid)
    # What the submitter calls this request. Server-side because it is the
    # only handle a REVIEWER has for telling two requests apart: it used to
    # live in the submitter's own localStorage, so every reviewer saw
    # "Software Vendor Renewals" for every SVR ticket and had nothing but the
    # ticket number to distinguish them. Nullable — naming stays optional, and
    # `_request_label` still falls back when it is absent.
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    last_resumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    sealed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    discarded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ruleset_version_used: Mapped[str | None] = mapped_column(String, nullable=True)

    # The last computed Quality/Risk scores, and the digest of the answers
    # they were computed FROM.
    #
    # Scoring is two rubric passes plus a summary — about 13 seconds of model
    # time. It was cached in process memory only, which meant every backend
    # restart and every reviewer opening a request someone else had already
    # scored paid that cost again, staring at "Loading…". The digest is what
    # makes persisting it safe: it is a hash of the answers, so an edit
    # invalidates the row automatically and a stale score can never be served
    # as a current one.
    scores_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    scores_digest: Mapped[str | None] = mapped_column(String, nullable=True)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    doc_type: Mapped[str] = mapped_column(String, nullable=False)  # docx/pptx/pdf
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    extraction_status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    stored_path: Mapped[str] = mapped_column(String, nullable=False)


class Answer(Base):
    """One answer of record per (submission, question). The old round-1 /
    round-2 split is gone: there is a single flat answer space now, because
    the interview is one adaptive pass over whichever questions the routing
    engine says still matter."""

    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("submission_id", "question_id", name="uq_answer_submission_qid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    question_id: Mapped[str] = mapped_column(String, nullable=False)
    text: Mapped[str] = mapped_column(String, nullable=False, default="")
    value: Mapped[object] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)  # typed/doc_extracted/ai_inferred
    provenance: Mapped[str | None] = mapped_column(String, nullable=True)
    relevance_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, onupdate=now_utc)


class TeamActivation(Base):
    """Routing result — one row per team the trigger rules fired for, with
    the rule ids and source text that justify it. `team_id` is a plain
    string, not a foreign key: the team catalog is published reference data
    in app/seed/teams.json, not a table."""

    __tablename__ = "team_activations"
    __table_args__ = (UniqueConstraint("submission_id", "team_id", name="uq_activation_submission_team"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    team_id: Mapped[str] = mapped_column(String, nullable=False)
    team_name: Mapped[str] = mapped_column(String, nullable=False, default="")
    engagement: Mapped[str] = mapped_column(String, nullable=False, default="approver")  # approver/informed
    risk_tier: Mapped[str] = mapped_column(String, nullable=False)  # LOW/MED/HIGH
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    matched_rule_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    rule_version: Mapped[str] = mapped_column(String, nullable=False)


class Ticket(Base):
    """The atomic dispatch artifact. One per submission, ever — the unique
    constraint on submission_id is what makes a retried dispatch impossible
    to double-fire even under a concurrent race."""

    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), unique=True, nullable=False)
    dispatched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class TeamRecord(Base):
    """Per-team review record created atomically at dispatch. Every one
    shares a single `sla_start_at` so no team's clock starts late."""

    __tablename__ = "team_records"
    __table_args__ = (UniqueConstraint("submission_id", "team_id", name="uq_record_submission_team"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    ticket_id: Mapped[str] = mapped_column(ForeignKey("tickets.id"), nullable=False)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    team_id: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="in_review")
    # in_review / clarification_requested / approved / rejected / conditions
    sla_start_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    decision_rationale: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Clarification(Base):
    """Post-dispatch reviewer question. The answer lives on this row rather
    than being folded back into `answers`: the package was sealed, and an
    addendum after the fact is a different thing from an answer given before
    it — keeping them apart is what stops a sealed record from silently
    changing under a reviewer's feet."""

    __tablename__ = "clarifications"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    canonical_question_id: Mapped[str] = mapped_column(String, nullable=False)  # dedupe key
    asked_by: Mapped[str] = mapped_column(String, nullable=False)
    # The holder expected to respond. Kept on the record so the reviewer UI,
    # submitter chat, SLA pause and future Task Force Lead workspace all read
    # the same fact instead of inferring an audience from copy.
    target: Mapped[str] = mapped_column(String, nullable=False, default="submitter")
    question_text: Mapped[str] = mapped_column(String, nullable=False)
    deduped_teams: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String, nullable=False, default="requested")  # requested/answered
    answer_value: Mapped[object] = mapped_column(JSON, nullable=True)
    answer_source: Mapped[str | None] = mapped_column(String, nullable=True)
    answer_provenance: Mapped[str | None] = mapped_column(String, nullable=True)
    answer_relevance: Mapped[float | None] = mapped_column(Float, nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class QuestionBankVersion(Base):
    """One published version of the governance question catalogue.

    The id is CONTENT-DERIVED (app/question_bank_version.py), so a row can
    never be edited into meaning something else — editing the content yields a
    different id and therefore a different row. That is what lets a submission
    pin to a version and every cache key on it.
    """

    __tablename__ = "question_bank_versions"

    rowid: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    actor: Mapped[str] = mapped_column(String, nullable=False, default="admin")
    team_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The bank exactly as published. Stored so the NEXT publish diffs against
    # what was actually released rather than against whatever the running
    # process happens to have seeded — those are the same thing today and stop
    # being the same the moment Administration becomes the source.
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditEntry(Base):
    """Append-only. Never updated, never deleted — every write path only INSERTs here."""

    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    actor: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    rule_version: Mapped[str | None] = mapped_column(String, nullable=True)
    details: Mapped[object] = mapped_column(JSON, nullable=True)
