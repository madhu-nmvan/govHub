"""
Task Force Lead tables.

Two new tables, additive only — nothing here touches `Submission`, `Answer`,
`TeamActivation`, `ReviewState`, or `Clarification`. Task Force Lead is a
new READER of that existing data (see app/taskforce/service.py), plus these
two facts that genuinely do not exist anywhere else in the schema:

  1. Who the assigned Task Force Lead for a request is — there is no such
     concept on `Submission` or anywhere else (confirmed by reading every
     model in app/models.py before writing this).
  2. That a request-level hold happened, why, and what to restore when it's
     released.

The hold ITSELF — the actual clock pause — is not reimplemented here. It
reuses `app.reviewer.states`'s existing `on_hold_tfl` state and
`app.reviewer.service._recorded_action`'s pause math, which is already the
real mechanism a reviewer's own clarification-driven pause uses. This table
only records that a Task Force Lead specifically caused it, why, and — since
`on_hold_tfl` can resume to either `in_progress` or `waiting_on_submitter`,
not always the former — which state each team's clock was actually in right
before the hold, so release restores it precisely rather than guessing.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from govhub.engine.models import Base, UTCDateTime, new_uuid, now_utc


class TaskForceAssignment(Base):
    """Which Task Force Lead owns a request. One row per submission, ever —
    reassignment (Transfer) updates this row rather than appending a new one;
    history of a transfer belongs in the audit trail, not in a second row
    here that `portfolio()` would then have to know how to pick between.

    `complexity_tier`/`business_unit` live here, not on `Submission`, because
    nothing in the intake questionnaire captures either today — there is no
    LOB/BU or complexity question in app/seed/*.json to answer them from.
    They are display-only metadata, nullable, and simply absent (None) for a
    submission that came through the real intake flow; the demo-data port
    script is what gives the four seeded requests their real captured
    values. `riskTier` is deliberately NOT stored here: `TeamActivation.risk_tier`
    already exists per team for every real submission, so the request-level
    figure is derived live (highest tier across activated teams) instead of
    being a second, driftable copy of the same fact."""

    __tablename__ = "taskforce_assignments"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), unique=True, nullable=False)
    group_id: Mapped[str] = mapped_column(String, nullable=False)
    group_name: Mapped[str] = mapped_column(String, nullable=False)
    lead_user_id: Mapped[str] = mapped_column(String, nullable=False)
    lead_name: Mapped[str] = mapped_column(String, nullable=False)
    assignment_rule: Mapped[str] = mapped_column(String, nullable=False)
    assignment_config_version: Mapped[str] = mapped_column(String, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    complexity_tier: Mapped[str | None] = mapped_column(String, nullable=True)
    business_unit: Mapped[str | None] = mapped_column(String, nullable=True)


class RequestHold(Base):
    """One request-level hold, active or historical. `active=True` on at most
    one row per submission at a time — `hold()` refuses to create a second
    one while an active hold already exists, the same "one open thing at a
    time" discipline `raise_clarification` already holds itself to."""

    __tablename__ = "request_holds"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    started_by: Mapped[str] = mapped_column(String, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ended_by: Mapped[str | None] = mapped_column(String, nullable=True)
    release_note: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # [{"teamId": str, "state": str}, ...] — each team's ReviewState.state at
    # the moment the hold was placed, so release() knows whether to resume a
    # team to in_progress or back into waiting_on_submitter, instead of
    # assuming every team was doing the same thing when the hold landed.
    pre_hold_states: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class Meeting(Base):
    """The one governance review meeting for a request, if any. At most one
    row per submission — asking again, rescheduling, or recording minutes all
    UPDATE this row rather than creating another, the same rule the source
    system holds itself to (a request has one meeting, revised, not many).

    It carries the whole lifecycle, which is why the columns arrive in three
    groups:

      requested   a REVIEWER asked for a meeting and said why. No date yet,
                  which is the entire reason `scheduled_at` is nullable.
      scheduled   the TASK FORCE LEAD gave it a date. Only they can.
      outcome_recorded
                  minutes exist — typed, uploaded, or both.

    There is deliberately no meeting-platform integration here (TFL-10's own
    dependency note: "Live review outcomes entered manually"). This table is
    the record of the conversation, not a calendar client.
    """

    __tablename__ = "taskforce_meetings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_uuid)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), unique=True, nullable=False)
    meeting_type: Mapped[str | None] = mapped_column(String, nullable=True)
    # Nullable: a requested meeting has no date until the Task Force Lead
    # sets one. It was NOT NULL when scheduling was the only way a row could
    # be born.
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attendee_teams: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # --- requested (by a reviewing team) ------------------------------------
    requested_by: Mapped[str | None] = mapped_column(String, nullable=True)
    requested_by_team: Mapped[str | None] = mapped_column(String, nullable=True)
    request_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    # --- minutes ------------------------------------------------------------
    # `summary` is minutes TYPED into the box. The file is separate and real:
    # `minutes_stored_path` is where the bytes actually live, and
    # `attachment_name` is only what to call it on screen. Before this the
    # column pair did not exist and `attachment_name` was recorded on its own
    # -- a filename with no file behind it, which looks like an upload feature
    # right up until someone tries to open the document.
    summary: Mapped[str | None] = mapped_column(String, nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String, nullable=True)
    minutes_stored_path: Mapped[str | None] = mapped_column(String, nullable=True)
    minutes_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    minutes_recorded_by: Mapped[str | None] = mapped_column(String, nullable=True)

    # requested / scheduled / outcome_recorded
    status: Mapped[str] = mapped_column(String, nullable=False, default="requested")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, onupdate=now_utc)
    updated_by: Mapped[str] = mapped_column(String, nullable=False)
