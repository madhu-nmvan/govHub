"""
Reviewer-flow tables.

New tables rather than columns on `TeamRecord`, for two reasons. The dispatch
record is the submitter flow's artifact — written once, atomically, at
dispatch — and reviewers write continuously afterwards; keeping them apart
means a review can never corrupt the thing that proves dispatch happened.
And it keeps this package genuinely separable: drop the folder and the
submitter flow is untouched.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from govhub.engine.models import Base, UTCDateTime, new_uuid, now_utc


class ReviewState(Base):
    """One team's live review of one request, across every round.

    Created lazily on first read of the reviewer queue rather than at
    dispatch: dispatch belongs to the submitter flow and should not need to
    know this package exists.
    """

    __tablename__ = "review_states"
    __table_args__ = (UniqueConstraint("submission_id", "team_id", name="uq_review_submission_team"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False, index=True)
    team_id: Mapped[str] = mapped_column(String, nullable=False, index=True)

    # not_started / in_progress / waiting_on_submitter / on_hold_tfl / decided
    state: Mapped[str] = mapped_column(String, nullable=False, default="not_started")

    # --- the clock (see states.Clock) --------------------------------------
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # False for informed teams: notified, can read everything, no clock and
    # never reaches `decided`.
    clock_applies: Mapped[bool] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Business seconds paused — subtracted from elapsed, because the clock
    # only ever ran in business time.
    paused_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # Calendar seconds paused — what the DUE DATE moves out by. A submitter
    # sitting on a question over a weekend still delays the date on screen,
    # even though it costs the team no allowance. Two numbers because they
    # genuinely answer two different questions.
    paused_calendar_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    paused_since: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    # --- decision ----------------------------------------------------------
    decision: Mapped[str | None] = mapped_column(String, nullable=True)  # approved / rejected
    # Mandatory on rejection (REV-14), one of states.REJECTION_REASONS.
    decision_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Counted so a repeat rejection by the same team can be surfaced to the
    # Task Force Lead. Each round does NOT get a fresh allowance.
    rejection_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # First-in-wins (REV-03): the member who took the first recorded action.
    claimed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, onupdate=now_utc)


class Notification(Base):
    """In-app only. The real thing is email/Teams via the team's configured
    routing model (REV-02); this is the same event, delivered where the demo
    can show it.

    `recipient` is an actorId — `submitter:demo` or `reviewer:<teamId>` — so
    a notification is addressed exactly the way an account is claimed, and
    nothing has to translate between two identity shapes.
    """

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    recipient: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # team_activated / clarification_raised / clarification_answered / decision_recorded
    kind: Mapped[str] = mapped_column(String, nullable=False)
    submission_id: Mapped[str] = mapped_column(String, nullable=False)
    team_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(String, nullable=False, default="")
    # Where clicking it goes. Stored rather than derived so the notification
    # survives a route change without becoming a dead end.
    link: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
