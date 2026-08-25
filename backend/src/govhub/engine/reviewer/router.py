"""
Reviewer HTTP surface. Mounted under /reviewer so it is obvious at a glance
which half of the product a call belongs to, and so the whole flow can be
removed by dropping one include.
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from govhub.engine.database import get_db
from govhub.engine.reviewer import accounts, notifications, service, states

router = APIRouter(tags=["Reviewer"])


def current_account(
    x_govhub_actor: Optional[str] = Header(default=None),
) -> accounts.Account:
    """Whoever the client says it is.

    No verification, deliberately — there is no login in this build. An
    unknown or stale id resolves to the submitter rather than 401, so a
    leftover localStorage value drops you somewhere usable instead of an
    error page. See app/reviewer/accounts.py on what replaces this.
    """
    return accounts.resolve(x_govhub_actor)


class DecisionRequest(BaseModel):
    decision: str = Field(description="approved | rejected")
    # Mandatory when rejecting; the service validates against the defined
    # list so the 422 can name the actual options.
    reason: Optional[str] = None
    note: Optional[str] = None


class ClarificationRequest(BaseModel):
    questionText: str = Field(min_length=1, max_length=2000)
    target: Literal["submitter", "tfl"] = "submitter"


class MeetingRequestRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class ResubmitRequest(BaseModel):
    note: Optional[str] = None


class ReadRequest(BaseModel):
    notificationIds: Optional[list[str]] = None


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


@router.get("/reviewer/accounts")
def list_accounts():
    """The demo directory: one submitter, one reviewer per governance team."""
    return {
        "accounts": [a.__dict__ for a in accounts.directory()],
        "rejectionReasons": [
            {"code": k, "label": v} for k, v in states.REJECTION_REASONS.items()
        ],
    }


@router.get("/reviewer/me")
def whoami(account: accounts.Account = Depends(current_account)):
    return account.__dict__


# ---------------------------------------------------------------------------
# Notifications — shared by both roles
# ---------------------------------------------------------------------------


@router.get("/reviewer/notifications")
def get_notifications(
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    rows = notifications.inbox(db, account.actorId)
    return {
        "unread": len([n for n in rows if n.read_at is None]),
        "items": [
            {
                "id": n.id,
                "kind": n.kind,
                "submissionId": n.submission_id,
                "teamId": n.team_id,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "createdAt": n.created_at,
                "readAt": n.read_at,
            }
            for n in rows
        ],
    }


@router.post("/reviewer/notifications/read")
def read_notifications(
    body: ReadRequest | None = None,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    n = notifications.mark_read(db, account.actorId, body.notificationIds if body else None)
    db.commit()
    return {"marked": n}


# ---------------------------------------------------------------------------
# Queue, package, actions
# ---------------------------------------------------------------------------


@router.get("/reviewer/requests/{submissionId}/rejections")
def get_rejections(
    submissionId: str,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    """What a submitter has to fix. Read by the SUBMITTER's screen — the
    reasons are reviewer-flow data and only one place should define what a
    rejection means."""
    return service.rejection_summary(db, submissionId)


@router.post("/reviewer/requests/{submissionId}/resubmit")
def post_resubmit(
    submissionId: str,
    body: ResubmitRequest | None = None,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    """The submitter returns a corrected request. Only the rejecting teams
    look again; approvals stand and their clocks are not restarted."""
    return service.resubmit(db, submissionId, account, (body.note if body else "") or "")


@router.get("/reviewer/requests/{submissionId}/outcome")
def get_outcome(
    submissionId: str,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    """The request-level answer for the submitter's status screen — every
    team's live state in the submitter's own wording, and whether the whole
    request has closed. Only "approved" ever comes back; nothing auto-rejects."""
    return service.outcome(db, submissionId)


@router.get("/reviewer/queue")
def get_queue(
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    return service.queue(db, account)


@router.get("/reviewer/requests/{submissionId}")
def get_package(
    submissionId: str,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    return service.package(db, submissionId, account)


@router.post("/reviewer/requests/{submissionId}/start")
def post_start(
    submissionId: str,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    return service.start_review(db, submissionId, account)


@router.post("/reviewer/requests/{submissionId}/decision")
def post_decision(
    submissionId: str,
    body: DecisionRequest,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    return service.decide(db, submissionId, account, body.decision, body.reason, body.note)


@router.post("/reviewer/requests/{submissionId}/clarifications")
def post_clarification(
    submissionId: str,
    body: ClarificationRequest,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    return service.raise_clarification(db, submissionId, account, body.questionText, body.target)


@router.post("/reviewer/requests/{submissionId}/meeting-request")
def post_meeting_request(
    submissionId: str,
    body: MeetingRequestRequest,
    db: DBSession = Depends(get_db),
    account: accounts.Account = Depends(current_account),
):
    """Ask the Task Force Lead for a live review.

    The handler lives on the reviewer surface because a reviewer is who calls
    it, but the work is `app.taskforce.service`'s — the meeting record, the
    notification to the assigned Lead, and the scheduling that follows all
    belong to that module, and splitting the first step out would leave the
    lifecycle written in two places."""
    from govhub.engine.taskforce import service as taskforce_service

    return taskforce_service.request_meeting(db, submissionId, account, body.reason)
