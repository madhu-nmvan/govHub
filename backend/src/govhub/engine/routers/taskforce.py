"""
Task Force Lead HTTP surface. Mounted under /taskforce, same "one include,
one drop" separability as /reviewer.

Identity follows the exact same trust model as reviewer/submitter — an
`X-GovHub-Actor` header, unverified, because there is no login in this
build (see app/reviewer/accounts.py's own docstring for why, and for what
replaces this in the deployed architecture). It is deliberately NOT folded
into `app.reviewer.accounts.Account` — that module's `Role` is explicitly
`submitter | reviewer` and changing it would touch reviewer code that has no
reason to know a third role exists. A malformed or absent header falls back
to the one seeded Task Force Lead rather than 401ing, matching
`accounts.resolve()`'s own "a stale value should still land you somewhere
usable" rule.
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import models
from govhub.engine.database import get_db
from govhub.engine.schemas import ApiException
from govhub.engine.taskforce import service

router = APIRouter(tags=["Task Force Lead"])

_DEFAULT_LEAD_USER_ID = "USER-TFL-001"


def current_lead_user_id(x_govhub_actor: Optional[str] = Header(default=None)) -> str:
    if x_govhub_actor and x_govhub_actor.startswith("taskforce:"):
        value = x_govhub_actor.split(":", 1)[1].strip()
        if value:
            return value
    return _DEFAULT_LEAD_USER_ID


def current_actor(x_govhub_actor: Optional[str] = Header(default=None)) -> str:
    """The audit-trail identity — `taskforce:<userId>`, matching the
    `submitter:demo` / `reviewer:<teamId>` shapes already written elsewhere
    (see app/reviewer/accounts.py's SUBMITTER_ID and its actorId convention)."""
    return f"taskforce:{current_lead_user_id(x_govhub_actor)}"


def resolve_submission_id(submissionId: str, db: DBSession = Depends(get_db)) -> str:
    """Every `service.*` function is keyed on the internal `Submission.id`,
    the same UUID the reviewer flow routes on (see app/reviewer/api.ts's own
    submissionId/ticketId split). But this router's payloads use a single
    `id` field for both display AND the URL a client round-trips back — see
    app/taskforce/service.py's `_portfolio_item`, which deliberately sets
    that field to the human-readable `Ticket.id` (e.g. "GOV-2026-4F9C2A")
    rather than the UUID, so the Task Force Lead sees the same governance
    ticket number everyone else does instead of an opaque id.

    So the path segment a request actually arrives with is the TICKET id,
    not the submission id. Resolve it here, once, before any service
    function runs — that keeps every service function's own contract (already
    tested against real submission ids) unchanged, and means a stray call
    passing the raw submission id directly still works too."""
    ticket = db.execute(select(models.Ticket).where(models.Ticket.id == submissionId)).scalar_one_or_none()
    return ticket.submission_id if ticket is not None else submissionId


class HoldRequest(BaseModel):
    reason: str
    note: Optional[str] = None


class ReleaseRequest(BaseModel):
    note: Optional[str] = None


class CancelRequest(BaseModel):
    reason: str
    note: Optional[str] = None


class MeetingRequest(BaseModel):
    # camelCase Python field names, matching this codebase's convention
    # (see app/schemas.py's own `questionId`/`submissionId` fields) rather
    # than a snake_case name plus a Field(alias=...) translation.
    scheduledAt: datetime
    meetingType: str
    summary: Optional[str] = None
    attachmentName: Optional[str] = None


class MinutesRequest(BaseModel):
    """Minutes as JSON, with the file base64-encoded beside the typed notes.

    Not multipart. The Task Force Lead's browser reaches this engine through
    task_admin_backend's allow-listed relay, which parses and re-serialises a
    JSON body — a multipart stream does not survive that trip, and teaching it
    to carry bytes would change the same relay every Submitter and Reviewer
    call goes through. One JSON field costs nothing here and leaves that path
    untouched. `service.record_minutes` enforces the 10 MB ceiling on the
    decoded bytes, which is the size that actually matters."""

    notes: Optional[str] = None
    attachmentName: Optional[str] = None
    attachmentBase64: Optional[str] = None


class TransferRequest(BaseModel):
    groupId: str
    reason: str


class InterventionRequest(BaseModel):
    type: Literal["NUDGE", "MESSAGE", "STATUS_REQUEST", "ESCALATE", "COMMENT"]
    team: Optional[str] = None
    message: str


@router.get("/taskforce/portfolio")
def get_portfolio(
    db: DBSession = Depends(get_db),
    lead_user_id: str = Depends(current_lead_user_id),
):
    return service.portfolio(db, lead_user_id)


@router.get("/taskforce/configuration")
def get_configuration(lead_user_id: str = Depends(current_lead_user_id)):
    return service.configuration(lead_user_id)


@router.get("/taskforce/leads")
def get_leads():
    return {"items": service.leads()}


@router.get("/taskforce/requests/{submissionId}")
def get_request(
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
):
    return service.request_detail(db, submissionId)


@router.post("/taskforce/requests/{submissionId}/hold")
def post_hold(
    body: HoldRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.hold(db, submissionId, actor, body.reason, body.note)


@router.post("/taskforce/requests/{submissionId}/release")
def post_release(
    body: ReleaseRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.release(db, submissionId, actor, body.note)


@router.post("/taskforce/requests/{submissionId}/cancel")
def post_cancel(
    body: CancelRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.cancel(db, submissionId, actor, body.reason, body.note)


@router.post("/taskforce/requests/{submissionId}/meeting")
def post_meeting(
    body: MeetingRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.meeting(
        db, submissionId, actor, body.scheduledAt, body.meetingType, body.summary, body.attachmentName
    )


@router.post("/taskforce/requests/{submissionId}/minutes")
def post_minutes(
    body: MinutesRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    raw: Optional[bytes] = None
    if body.attachmentBase64:
        try:
            raw = base64.b64decode(body.attachmentBase64, validate=True)
        except (binascii.Error, ValueError):
            raise ApiException(422, "BAD_ATTACHMENT", "The attached file did not arrive intact.")
    return service.record_minutes(db, submissionId, actor, body.notes, body.attachmentName, raw)


@router.get("/taskforce/requests/{submissionId}/minutes/file")
def get_minutes_file(
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
):
    """Readable by anyone the meeting concerns, not just the Lead.

    Every other route in this file is a Task Force Lead action. This one is a
    read of a shared record: the reviewing teams who sat in the meeting and
    the submitter whose request it was all reach it, each through their own
    relay, and gating it on a `taskforce:` actor would mean minutes only the
    author can open."""
    return service.minutes_file(db, submissionId)


@router.post("/taskforce/requests/{submissionId}/transfer")
def post_transfer(
    body: TransferRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.transfer(db, submissionId, actor, body.groupId, body.reason)


@router.post("/taskforce/requests/{submissionId}/interventions")
def post_intervention(
    body: InterventionRequest,
    submissionId: str = Depends(resolve_submission_id),
    db: DBSession = Depends(get_db),
    actor: str = Depends(current_actor),
):
    return service.intervene(db, submissionId, actor, body.type, body.team, body.message)
