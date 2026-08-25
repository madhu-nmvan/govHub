"""
What a Task Force Lead can see and do — reading the SAME data Submitter and
Reviewer already write, plus the small amount of genuinely new state in
app/taskforce/models.py (who is assigned, hold history, and the one meeting
record a request can have).

Nothing here duplicates reviewer logic. Per-team clock math, state labels,
and the request-level SLA aggregate are `app.reviewer.service`'s own
functions, imported and called directly — a hold or a decision looks
identical whether it's read from the Reviewer screen or this one, because
it is the same row read the same way. See app/taskforce/models.py's
docstring for why the two new tables exist and don't reimplement anything
that already does.

Every mutating function here returns the SAME shape `request_detail()` (or
`portfolio()`'s per-item shape) does, matching the frontend's own contract:
it always re-renders a full request card from a fresh read, never a partial
diff. That contract was reverse-engineered from what
frontend/src/task-admin/TaskForceWorkspace.jsx actually dereferences, not
copied byte-for-byte from the legacy task_admin_backend service — fields
that component never reads (report/notification/assistant machinery,
request-level `flags`, `age`, synthesized `meeting` stand-ins) are
deliberately not reproduced here.
"""
from __future__ import annotations

import base64
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import config, models, question_bank as qb, records, schemas
from govhub.engine.reviewer import notifications as reviewer_notifications
from govhub.engine.reviewer import states
from govhub.engine.reviewer.accounts import SUBMITTER_ID
from govhub.engine.reviewer.models import ReviewState
from govhub.engine.reviewer.service import (
    _clarifications,
    _clock,
    _ensure_state,
    _my_state,
    _recorded_action,
    _request_label,
    _sla,
    _team_meta,
    _team_questions,
    request_sla,
)
from govhub.engine.services.submission_service import discard_submission
from govhub.engine.taskforce.models import Meeting, RequestHold, TaskForceAssignment

# ---------------------------------------------------------------------------
# Configured vocabulary — mirrors task_admin_backend's own defaults exactly,
# since these are the strings a Task Force Lead already knows from that
# system, not a fresh invention. Extendable the same way that system says
# its own list is: on request.
# ---------------------------------------------------------------------------

HOLD_REASONS: list[str] = [
    "Funding not approved",
    "Scope not locked down",
    "Significant scope change",
    "Project descoped",
]

CANCELLATION_REASONS: list[str] = [
    "Access Request Only",
    "Cannot Determine",
    "Deprioritized",
    "Duplicate",
    "EA Support Only",
    "Inactivity",
    "Incorrect Submission",
    "No Solution Required",
    "Not Architecturally Significant",
    "Replaced by Another Request",
    "Resubmit as AI Request",
    "Resubmit as Non-AI Request",
    "Test Ticket",
    "Other",
]

MEETING_TYPES: list[str] = ["Governance Task Force Deep Dive"]

TERMINOLOGY: dict[str, str] = {
    "request_clock": "Request-level clock",
    "team_clock": "Team clock",
    "submitter_time": "Time with submitter",
    "governance_time": "Time with governance team",
    "taskforce_time": "Time with Task Force Lead",
    "waiting_reviewer": "Waiting on the submitter",
    "waiting_submitter": "Action needed from you",
    "held": "On hold with the Task Force Lead",
}

# The three Task Force Lead groups this build seeds, matching the real
# people and AD-group identifiers from the Governance Task Force Leads
# Playbook (March 2026) / the "LOB-BU Assignment Mapping" sheet — not
# placeholders. Every real submission is auto-assigned by the rule in
# assign_on_dispatch() below, which is the same first-match-wins rule the
# playbook defines: any Carelon/CareBridge value anywhere (primary or
# additional) wins outright; otherwise the PRIMARY LOB/BU's own tag decides
# between the Commercial/Government lead and the catch-all. Group/user ids
# match the legacy demo backend's seeded values exactly (task_admin_backend/
# taskforce_service.py TFL_GROUPS, TFL_DEMO_USERS) so a request migrated
# from the demo data — and a real Task Force Lead logging in with the same
# demo account — land on the same identity either way.
_CARELON_GROUP_ID = "AD-GOVHUB-TFL-CARELON"
_CARELON_GROUP_NAME = "GovHub Task Force Leads - Carelon"
_CARELON_LEAD_USER_ID = "USER-TFL-002"
_CARELON_LEAD_NAME = "Jennifer Hartman"

_COMM_GOV_GROUP_ID = "AD-GOVHUB-TFL-COMM-GOV"
_COMM_GOV_GROUP_NAME = "GovHub Task Force Leads - Commercial and Government"
_COMM_GOV_LEAD_USER_ID = "USER-TFL-003"
_COMM_GOV_LEAD_NAME = "Lysa Rowe"

_CATCH_ALL_GROUP_ID = "AD-GOVHUB-TFL-CATCH-ALL"
_CATCH_ALL_GROUP_NAME = "GovHub Task Force Leads - Enterprise"
_CATCH_ALL_LEAD_USER_ID = "USER-TFL-001"
_CATCH_ALL_LEAD_NAME = "Carol Haupt"

ASSIGNMENT_CONFIG_VERSION = "TFL-ASSIGNMENT-2026-08-14-V2"

# The tag table TFL-01's build note requires -- "every LOB/BU option in
# configuration carries an assignment-group tag... validation refuses an
# option without a tag... the rule reads tags only" -- read from
# app/seed/lob_bu_assignment_groups.json via question_bank.py, the same
# module every other published-config bank (teams, intake questions) loads
# through. Nothing in this file hardcodes a value name: _resolve_assignment()
# below looks a value up in this dict and branches on the GROUP it gets back,
# never on the value's own string.
_KNOWN_ASSIGNMENT_GROUPS = {"CARELON", "COMMERCIAL_GOVERNMENT", "CATCH_ALL"}

# LOB.1b carries one option that is not an LOB/BU value at all -- the
# explicit "nothing additional" sentinel added so an optional multiselect
# left blank has a real answer to record (see app/routing_engine.py's
# is_blank / alwaysAsk notes). It is deliberately exempt from tag coverage:
# tagging it would mean inventing a 4th group for a value that can never
# reach _resolve_assignment's candidate list in the first place.
_LOB_BU_NON_VALUE_OPTIONS = {"None - only the primary LOB/BU applies"}


def _validate_lob_bu_tag_coverage(groups: dict[str, str]) -> None:
    """The "validation refuses an option without a tag" half of the build
    note, made real rather than asserted in a comment. Runs at import time
    (see the module-level call right below _LOB_BU_GROUPS's definition), so
    a config drift -- a new LOB.1a/LOB.1b option published without a
    matching entry in lob_bu_assignment_groups.json -- fails the process at
    startup. Without this, an untagged option would silently fall through
    _resolve_assignment's unconditional Rule 3 default and land on the
    catch-all lead with no error at all, exactly the failure mode the build
    note exists to rule out."""
    bad_tags = {value: tag for value, tag in groups.items() if tag not in _KNOWN_ASSIGNMENT_GROUPS}
    if bad_tags:
        raise RuntimeError(
            "app/seed/lob_bu_assignment_groups.json has entries with an unrecognized "
            f"assignment group: {bad_tags!r}. Expected one of {sorted(_KNOWN_ASSIGNMENT_GROUPS)}."
        )

    missing: dict[str, list[str]] = {}
    for question_id in ("LOB.1a", "LOB.1b"):
        for option in qb.question_options(question_id):
            if option in _LOB_BU_NON_VALUE_OPTIONS or option in groups:
                continue
            missing.setdefault(question_id, []).append(option)
    if missing:
        raise RuntimeError(
            "LOB/BU option(s) reachable at intake have no assignment-group tag: "
            f"{missing!r}. Add each to app/seed/lob_bu_assignment_groups.json before "
            "it reaches a submitter -- an untagged option would otherwise assign "
            "silently to the catch-all lead with no record of why."
        )


_LOB_BU_GROUPS: dict[str, str] = qb.lob_bu_assignment_groups()
_validate_lob_bu_tag_coverage(_LOB_BU_GROUPS)


# ---------------------------------------------------------------------------
# Assignment
# ---------------------------------------------------------------------------


def _lob_bu_answers(db: DBSession, submission_id: str) -> tuple[Optional[str], list[str]]:
    """The submitter's primary (LOB.1a) and additional (LOB.1b) answers, if
    intake collected them. Missing entirely — e.g. a submission sealed
    before these questions existed — degrades to (None, []), which
    _resolve_assignment treats as catch-all rather than raising: a request
    is never left unassigned for want of an answer."""
    rows = db.execute(
        select(models.Answer).where(
            models.Answer.submission_id == submission_id,
            models.Answer.question_id.in_(("LOB.1a", "LOB.1b")),
        )
    ).scalars()
    primary: Optional[str] = None
    additional: list[str] = []
    for a in rows:
        if a.question_id == "LOB.1a" and isinstance(a.value, str):
            primary = a.value
        elif a.question_id == "LOB.1b":
            if isinstance(a.value, list):
                additional = [v for v in a.value if isinstance(v, str)]
            elif isinstance(a.value, str):
                additional = [a.value]
    return primary, additional


def _resolve_assignment(primary: Optional[str], additional: list[str]) -> tuple[str, str, str, str, str]:
    """The playbook's first-match-wins rule, read off the tag table above —
    never the value names. Rule order matches TFL-01 exactly: (1) Carelon
    anywhere, primary or additional; (2) else the primary's own tag; (3)
    else catch-all, which is also where an untagged or missing primary
    lands."""
    candidates = ([primary] if primary else []) + list(additional)
    if any(_LOB_BU_GROUPS.get(value) == "CARELON" for value in candidates):
        return (
            _CARELON_GROUP_ID, _CARELON_GROUP_NAME, _CARELON_LEAD_USER_ID, _CARELON_LEAD_NAME,
            "RULE_1_CARELON_ANYWHERE",
        )
    if primary is not None and _LOB_BU_GROUPS.get(primary) == "COMMERCIAL_GOVERNMENT":
        return (
            _COMM_GOV_GROUP_ID, _COMM_GOV_GROUP_NAME, _COMM_GOV_LEAD_USER_ID, _COMM_GOV_LEAD_NAME,
            "RULE_2_PRIMARY_COMMERCIAL_GOVERNMENT",
        )
    return (
        _CATCH_ALL_GROUP_ID, _CATCH_ALL_GROUP_NAME, _CATCH_ALL_LEAD_USER_ID, _CATCH_ALL_LEAD_NAME,
        "RULE_3_PRIMARY_CATCH_ALL",
    )


def assign_on_dispatch(db: DBSession, submission_id: str) -> TaskForceAssignment:
    """Give a freshly-dispatched request a Task Force Lead, if it doesn't
    already have one. Called from the dispatch path, alongside the existing
    reviewer TeamActivation/ReviewState bootstrap — additive, not a rewrite
    of dispatch itself. Idempotent: a request dispatched more than once
    (resubmission) keeps its original assignment rather than resetting it,
    the same "reassignment is Transfer, not a second row" rule the table's
    own docstring holds itself to.

    Notifies the assigned lead directly (TFL-03) — the one thing every
    other write action in this file already does via reviewer_notifications
    that the original version of this function did not."""
    existing = _assignment(db, submission_id)
    if existing is not None:
        return existing

    primary, additional = _lob_bu_answers(db, submission_id)
    group_id, group_name, lead_user_id, lead_name, rule = _resolve_assignment(primary, additional)

    row = TaskForceAssignment(
        submission_id=submission_id,
        group_id=group_id,
        group_name=group_name,
        lead_user_id=lead_user_id,
        lead_name=lead_name,
        assignment_rule=rule,
        assignment_config_version=ASSIGNMENT_CONFIG_VERSION,
        business_unit=primary,
    )
    db.add(row)
    db.flush()
    records.write_audit(
        db,
        submission_id,
        "system:dispatch",
        "TASKFORCE_ASSIGNED",
        details={"detail": f"{group_name} assigned by {rule}." + (f" Primary LOB/BU: {primary}." if primary else " No primary LOB/BU on record.")},
    )
    reviewer_notifications.notify(
        db,
        recipient=f"taskforce:{lead_user_id}",
        kind="taskforce_assigned",
        submission_id=submission_id,
        title="A new request was assigned to you",
        body=(f"Primary LOB/BU: {primary}" if primary else "No primary LOB/BU on record") + f" · {rule.replace('_', ' ').title()}",
        link=f"/submissions/{submission_id}",
    )
    return row


# ---------------------------------------------------------------------------
# Shared lookups
# ---------------------------------------------------------------------------


def _assignment(db: DBSession, submission_id: str) -> Optional[TaskForceAssignment]:
    return db.execute(
        select(TaskForceAssignment).where(TaskForceAssignment.submission_id == submission_id)
    ).scalar_one_or_none()


def _require_assignment(db: DBSession, submission_id: str) -> TaskForceAssignment:
    assignment = _assignment(db, submission_id)
    if assignment is None:
        raise schemas.ApiException(404, "NOT_ASSIGNED", "This request has no Task Force Lead assignment.")
    return assignment


def _require_open(db: DBSession, submission_id: str, verb: str) -> None:
    """This backend's only "closed" concept is the soft-delete `cancel()`
    itself uses (see its own docstring) — a discarded/withdrawn submission
    is exactly what the source system calls CLOSED_INCOMPLETE."""
    submission = db.get(models.Submission, submission_id)
    if submission is None:
        raise schemas.ApiException(404, "REQUEST_NOT_FOUND", "Request not found.")
    if submission.discarded_at is not None:
        raise schemas.ApiException(409, "REQUEST_CLOSED", f"Closed requests cannot {verb}.")


def _active_hold(db: DBSession, submission_id: str) -> Optional[RequestHold]:
    return db.execute(
        select(RequestHold).where(
            RequestHold.submission_id == submission_id,
            RequestHold.active == 1,
        )
    ).scalar_one_or_none()


def _meeting(db: DBSession, submission_id: str) -> Optional[Meeting]:
    return db.execute(
        select(Meeting).where(Meeting.submission_id == submission_id)
    ).scalar_one_or_none()


def _team_rows(db: DBSession, submission_id: str) -> list[tuple[ReviewState, models.TeamActivation]]:
    """Every activated team's live review row, creating one on first sight —
    same lazy-create discipline as the reviewer package itself."""
    activations = list(
        db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    )
    return [(_ensure_state(db, submission_id, act), act) for act in activations]


def _rejection_count(rows: list[tuple[ReviewState, models.TeamActivation]]) -> int:
    return sum(1 for row, _ in rows if row.rejection_count)


def _repeat_rejections(rows: list[tuple[ReviewState, models.TeamActivation]]) -> list[dict]:
    return [
        {
            "team": act.team_name or _team_meta(row.team_id)["teamName"],
            "count": row.rejection_count,
            "reason": states.REJECTION_REASONS.get(row.decision_reason or "", row.decision_reason),
        }
        for row, act in rows
        if row.rejection_count and row.rejection_count >= 2
    ]


_RISK_RANK = {"LOW": 0, "MED": 1, "MEDIUM": 1, "HIGH": 2}


def _risk_tier(rows: list[tuple[ReviewState, models.TeamActivation]]) -> Optional[str]:
    """The request's own risk tier isn't a fact this backend stores anywhere
    — but every activated team already carries its own (`TeamActivation.risk_tier`,
    set by the same routing engine that activated it), so the request-level
    figure is the highest of those rather than a second, driftable copy."""
    tiers = [act.risk_tier for _, act in rows if act.risk_tier]
    if not tiers:
        return None
    return max(tiers, key=lambda t: _RISK_RANK.get((t or "").upper(), -1))


def _overall_clock(sla: Optional[dict]) -> dict:
    if not sla:
        return {"label": "No configured clock", "dueAt": None, "overdue": False, "totalDays": None, "elapsedDays": None}
    overdue = sla["status"] == "overdue"
    remaining = sla["remainingDays"]
    if sla["status"] == "complete":
        label = f"Completed in {sla['elapsedDays']} business day(s)"
    elif overdue:
        label = f"Overdue by {abs(remaining)} business day(s)"
    elif remaining == 0:
        label = "Due today"
    else:
        label = f"{remaining} business days left"
    return {
        "label": label,
        "dueAt": sla["dueAt"],
        "overdue": overdue,
        "totalDays": sla["totalDays"],
        "elapsedDays": sla["elapsedDays"],
    }


def _clock_detail(row: ReviewState, clock: states.Clock) -> dict:
    sla = _sla(row, clock)
    if not row.clock_applies:
        clock_state = "NO_CLOCK"
    elif row.stopped_at is not None:
        clock_state = "STOPPED"
    elif sla["isPaused"]:
        clock_state = "PAUSED"
    else:
        clock_state = "RUNNING"
    return {
        "state": clock_state,
        "totalDays": sla["slaDays"],
        "elapsedDays": sla["elapsedDays"],
        "remainingDays": sla["remainingDays"],
        "dueAt": sla["dueAt"],
        "overdue": sla["status"] == "overdue",
        # Precise elapsed, so a screen can show days/hours/minutes/seconds
        # rather than a figure rounded to a tenth of a day. Same number
        # elapsedDays is derived from -- the clock never pauses now, so this
        # is what makes it visibly moving instead of apparently stuck.
        "elapsedSeconds": sla["elapsedSeconds"],
        "pausedSeconds": sla["pausedSeconds"],
        # Whether a live counter on screen should be ticking -- see _sla.
        "accruing": sla["accruing"],
    }


def _team_summary(row: ReviewState, act: models.TeamActivation) -> dict:
    clock = _clock(row)
    return {
        "id": act.team_id,
        "name": act.team_name or _team_meta(row.team_id)["teamName"],
        "role": "Informed" if not row.clock_applies else "Approver",
        "status": states.REVIEWER_LABEL[row.state],
        "state": row.state,
        "clockDetail": _clock_detail(row, clock),
        "decision": row.decision,
        "decidedBy": row.decided_by,
        "decidedAt": row.decided_at,
        "rationale": row.decision_note,
        "rejectionCount": row.rejection_count,
    }


def _team_detail(db: DBSession, submission_id: str, row: ReviewState, act: models.TeamActivation) -> dict:
    """The richer per-team object the request-detail screen needs: the
    team's own questionnaire, its clarifications, and the submission's
    documents as its evidence. Documents are shared across every team here
    the same way `app.reviewer.service.package()` already shares them — the
    Submitter flow doesn't scope an upload to one team, so pretending one
    team's evidence tab differs from another's would invent a distinction
    that isn't in the data."""
    base = _team_summary(row, act)
    questions = [
        {
            "code": q["questionId"],
            "question": q["text"],
            "answer": q["value"],
            "source": q["source"],
            "relevanceScore": q["relevanceScore"],
        }
        for q in _team_questions(db, submission_id, act.team_id)
    ]
    clarifications = [
        {
            "id": c.id,
            "question": c.question_text,
            "answer": c.answer_value,
            "status": c.status,
            "askedAt": c.created_at,
        }
        for c in _clarifications(db, submission_id)
        if act.team_id in (c.deduped_teams or [])
    ]
    docs = list(
        db.execute(select(models.Document).where(models.Document.submission_id == submission_id)).scalars()
    )
    evidence = [
        {
            "id": d.id,
            "name": d.filename,
            "category": (d.doc_type or "document").upper(),
            "summary": f"Uploaded at intake · {d.extraction_status.replace('_', ' ')}",
            "status": "Reviewed" if d.extraction_status == "complete" else d.extraction_status.replace("_", " ").title(),
            "required": False,
        }
        for d in docs
    ]
    rule_ids = ", ".join(act.matched_rule_ids or []) or "the routing plan"
    return {
        **base,
        "activationReason": f"Activated by {rule_ids}",
        "lastRejectionReason": states.REJECTION_REASONS.get(row.decision_reason or "") if row.decision == "rejected" else None,
        "questions": questions,
        "clarifications": clarifications,
        "evidence": evidence,
    }


def _current_attribution(
    db: DBSession, submission_id: str, rows: list[tuple[ReviewState, models.TeamActivation]]
) -> dict:
    """Who has the request right now, and since when — the same fact
    `_holding_point` used to answer, folded in here with a `since` so the
    request summary can say how long, not just who."""
    hold = _active_hold(db, submission_id)
    if hold is not None:
        return {"holder": "Task Force Lead", "holders": ["Task Force Lead"], "reason": hold.reason, "since": hold.started_at}

    open_rows = [(row, act) for row, act in rows if row.clock_applies and row.state != "decided"]
    if not open_rows:
        return {"holder": "Complete", "holders": ["Complete"], "reason": "Every decision team has decided.", "since": None}

    waiting = [(row, act) for row, act in open_rows if row.state == "waiting_on_submitter"]
    if waiting and len(waiting) == len(open_rows):
        asker = waiting[0][1].team_name or _team_meta(waiting[0][0].team_id)["teamName"]
        since = next((row.paused_since for row, _ in waiting if row.paused_since), None)
        return {
            "holder": "Submitter",
            "holders": ["Submitter"],
            "reason": f"Waiting for an answer requested by {asker}",
            "since": since,
        }

    active = [(row, act) for row, act in open_rows if row.state in states.RUNNING_STATES]
    holders = active or open_rows
    names = [act.team_name or _team_meta(row.team_id)["teamName"] for row, act in holders]
    reason = "Parallel governance review" if len(names) > 1 else states.REVIEWER_LABEL[holders[0][0].state]
    since = min((row.started_at for row, _ in holders if row.started_at is not None), default=None)
    return {"holder": ", ".join(names), "holders": names, "reason": reason, "since": since}


def _portfolio_item(db: DBSession, assignment: TaskForceAssignment) -> Optional[dict]:
    submission_id = assignment.submission_id
    submission = db.get(models.Submission, submission_id)
    if submission is None or submission.discarded_at is not None:
        return None
    ticket = db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()
    if ticket is None:
        # Not dispatched — same "not this workspace's business yet" rule the
        # reviewer queue holds itself to.
        return None

    rows = _team_rows(db, submission_id)
    label, request_type = _request_label(db, submission_id)
    sla = request_sla(db, submission_id)
    hold = _active_hold(db, submission_id)
    attribution = _current_attribution(db, submission_id, rows)

    return {
        "id": ticket.id,
        "submissionId": submission_id,
        "title": label,
        "requestType": request_type,
        "riskTier": _risk_tier(rows),
        "complexity": assignment.complexity_tier,
        "businessUnit": assignment.business_unit,
        "lob": assignment.business_unit,
        "status": "On hold" if hold is not None else ("Decided" if sla and sla["status"] == "complete" else "In review"),
        "holding": {"label": attribution["holder"]},
        "overallClock": _overall_clock(sla),
        "rejectionCount": _rejection_count(rows),
        "repeatRejections": _repeat_rejections(rows),
        "leadUserId": assignment.lead_user_id,
        "leadName": assignment.lead_name,
        "leadGroupId": assignment.group_id,
        "groupName": assignment.group_name,
        "assignedAt": assignment.assigned_at,
        "dispatchedAt": ticket.dispatched_at,
        "teams": [{"id": act.team_id, "name": act.team_name or _team_meta(row.team_id)["teamName"]} for row, act in rows],
        "hold": None
        if hold is None
        else {"reason": hold.reason, "note": hold.note, "startedAt": hold.started_at, "startedBy": hold.started_by},
    }


def portfolio(db: DBSession, lead_user_id: str) -> dict:
    """Every dispatched request assigned to this Task Force Lead, due date
    first — same shape of query as the reviewer queue, scoped by assignment
    instead of by team."""
    assignments = list(
        db.execute(
            select(TaskForceAssignment).where(TaskForceAssignment.lead_user_id == lead_user_id)
        ).scalars()
    )
    items = [item for a in assignments if (item := _portfolio_item(db, a)) is not None]
    items.sort(
        key=lambda i: (
            i["overallClock"]["dueAt"] is None,
            i["overallClock"]["dueAt"] or states.now(),
        )
    )
    db.commit()
    return {
        "leadUserId": lead_user_id,
        "items": items,
        "activeCount": len([i for i in items if i["status"] != "Decided"]),
        "needsAttentionCount": len([i for i in items if i["repeatRejections"] or i["hold"]]),
    }


def request_detail(db: DBSession, submission_id: str) -> dict:
    """The whole request in one view — every activated team, the request-
    level clock, current holder, and hold history. Raises 404 the same way
    the reviewer package does when there's nothing dispatched to show."""
    assignment = _require_assignment(db, submission_id)

    submission = db.get(models.Submission, submission_id)
    if submission is None or submission.discarded_at is not None:
        raise schemas.ApiException(404, "REQUEST_NOT_FOUND", "Request not found.")
    ticket = db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()
    if ticket is None:
        raise schemas.ApiException(404, "NOT_DISPATCHED", "This request has not been dispatched yet.")

    rows = _team_rows(db, submission_id)
    label, request_type = _request_label(db, submission_id)
    sla = request_sla(db, submission_id)
    hold = _active_hold(db, submission_id)
    attribution = _current_attribution(db, submission_id, rows)
    approved_teams = [act.team_name or _team_meta(row.team_id)["teamName"] for row, act in rows if row.decision == "approved"]

    audit = list(
        db.execute(
            select(models.AuditEntry)
            .where(models.AuditEntry.submission_id == submission_id)
            .order_by(models.AuditEntry.timestamp.desc())
            .limit(50)
        ).scalars()
    )

    return {
        "id": ticket.id,
        "submissionId": submission_id,
        "title": label,
        "requestType": request_type,
        "riskTier": _risk_tier(rows),
        "complexity": assignment.complexity_tier,
        "businessUnit": assignment.business_unit,
        "status": "On hold" if hold is not None else ("Decided" if sla and sla["status"] == "complete" else "In review"),
        "leadUserId": assignment.lead_user_id,
        "leadName": assignment.lead_name,
        "leadGroupId": assignment.group_id,
        "groupName": assignment.group_name,
        "assignmentRule": assignment.assignment_rule,
        "assignmentConfigVersion": assignment.assignment_config_version,
        "assignedAt": assignment.assigned_at,
        "dispatchedAt": ticket.dispatched_at,
        "overallClock": _overall_clock(sla),
        "currentAttribution": attribution,
        "teamSummary": {
            "total": len(rows),
            "approved": len(approved_teams),
            "approvedTeams": approved_teams,
            "inReview": len([1 for row, _ in rows if row.state in ("not_started", "in_progress")]),
            "waiting": len([1 for row, _ in rows if row.state == "waiting_on_submitter"]),
            "informed": len([1 for row, _ in rows if not row.clock_applies]),
        },
        # Prior-approval / scope-delta context only exists for requests the
        # demo-data port script seeds — nothing in today's intake captures a
        # linked prior request. Genuinely absent rather than guessed at.
        "caseContext": None,
        "teams": [_team_detail(db, submission_id, row, act) for row, act in rows],
        "rejectionCount": _rejection_count(rows),
        "repeatRejections": _repeat_rejections(rows),
        "meeting": _meeting_dto(_meeting(db, submission_id)),
        "hold": None
        if hold is None
        else {
            "id": hold.id,
            "reason": hold.reason,
            "note": hold.note,
            "startedAt": hold.started_at,
            "startedBy": hold.started_by,
        },
        "holdHistory": [
            {
                "id": h.id,
                "reason": h.reason,
                "note": h.note,
                "startedAt": h.started_at,
                "startedBy": h.started_by,
                "endedAt": h.ended_at,
                "endedBy": h.ended_by,
                "releaseNote": h.release_note,
            }
            for h in db.execute(
                select(RequestHold)
                .where(RequestHold.submission_id == submission_id, RequestHold.active == 0)
                .order_by(RequestHold.started_at.desc())
            ).scalars()
        ],
        "history": [
            {
                "action": a.action,
                "actor": a.actor,
                "event": ((a.details or {}).get("detail") if isinstance(a.details, dict) else None)
                or a.action.replace("_", " ").title(),
                "time": a.timestamp,
            }
            for a in audit
        ],
    }


def _meeting_dto(meeting: Optional[Meeting]) -> Optional[dict]:
    """One shape, read by all three roles.

    Task Force Lead, reviewer and submitter each see the SAME dict — a
    meeting is one shared appointment, and three views of it that could
    disagree about the date is the exact problem a tracked meeting exists to
    solve. Who may CHANGE it still differs, and that is enforced in the
    action functions, not by hiding fields here."""
    if meeting is None:
        return None
    return {
        "meetingId": meeting.id,
        "type": meeting.meeting_type,
        "scheduledAt": meeting.scheduled_at,
        # `date` is what the Task Force Lead workspace has always read; kept
        # so this dto stays a superset of the one it replaces.
        "date": meeting.scheduled_at,
        "status": meeting.status,
        "requestedBy": meeting.requested_by_team or meeting.requested_by,
        "requestReason": meeting.request_reason,
        "requestedAt": meeting.requested_at,
        "outcomeSummary": meeting.summary,
        "attachmentName": meeting.attachment_name,
        # Whether the file is actually retrievable, rather than whether a
        # name was typed. A minutes row ported from the legacy demo data has
        # a name and no bytes behind it, and the screen must not offer a
        # download that can only 404.
        "attachmentAvailable": bool(meeting.minutes_stored_path),
        "minutesRecordedAt": meeting.minutes_recorded_at,
        "minutesRecordedBy": meeting.minutes_recorded_by,
        "attendeeTeams": meeting.attendee_teams or [],
    }


def meeting_view(db: DBSession, submission_id: str) -> Optional[dict]:
    """The meeting as reviewer and submitter screens read it.

    A thin public name over `_meeting_dto` so those two modules never reach
    for a leading-underscore helper across a package boundary."""
    return _meeting_dto(_meeting(db, submission_id))


# ---------------------------------------------------------------------------
# Actions — every one below returns request_detail(), matching the frontend's
# own "always re-render the full card from a fresh read" contract.
# ---------------------------------------------------------------------------


def configuration(lead_user_id: str) -> dict:
    return {
        "holdReasons": HOLD_REASONS,
        "cancellationReasons": CANCELLATION_REASONS,
        "meetingTypes": MEETING_TYPES,
        "terminology": TERMINOLOGY,
        "leads": leads(),
        "readOnly": False,
    }


def leads() -> list[dict]:
    all_leads = [
        {
            "groupId": _CARELON_GROUP_ID,
            "groupName": _CARELON_GROUP_NAME,
            "leadUserId": _CARELON_LEAD_USER_ID,
            "leadName": _CARELON_LEAD_NAME,
        },
        {
            "groupId": _COMM_GOV_GROUP_ID,
            "groupName": _COMM_GOV_GROUP_NAME,
            "leadUserId": _COMM_GOV_LEAD_USER_ID,
            "leadName": _COMM_GOV_LEAD_NAME,
        },
        {
            "groupId": _CATCH_ALL_GROUP_ID,
            "groupName": _CATCH_ALL_GROUP_NAME,
            "leadUserId": _CATCH_ALL_LEAD_USER_ID,
            "leadName": _CATCH_ALL_LEAD_NAME,
        },
    ]
    return sorted(all_leads, key=lambda g: g["leadName"])


def hold(db: DBSession, submission_id: str, actor: str, reason: str, note: Optional[str]) -> dict:
    assignment = _require_assignment(db, submission_id)
    if reason not in HOLD_REASONS:
        raise schemas.ApiException(422, "INVALID_REASON", "Hold reason is not in the configured material-blocker list.")
    _require_open(db, submission_id, "be placed on hold")
    ticket = db.execute(select(models.Ticket).where(models.Ticket.submission_id == submission_id)).scalar_one_or_none()
    if ticket is None:
        raise schemas.ApiException(404, "NOT_DISPATCHED", "This request has not been dispatched yet.")
    if _active_hold(db, submission_id) is not None:
        raise schemas.ApiException(409, "ALREADY_ON_HOLD", "Request is already on hold.")

    rows = _team_rows(db, submission_id)
    pre_hold_states = []
    for row, act in rows:
        if not row.clock_applies or row.state in ("decided", "cancelled"):
            continue
        pre_hold_states.append({"teamId": act.team_id, "state": row.state})
        _recorded_action(db, row, "on_hold_tfl", actor)

    hold_row = RequestHold(
        submission_id=submission_id,
        reason=reason,
        note=(note or "").strip() or None,
        started_by=actor,
        pre_hold_states=pre_hold_states,
    )
    db.add(hold_row)
    records.write_audit(
        db,
        submission_id,
        actor,
        "REQUEST_HOLD_STARTED",
        details={"detail": f"Request placed on hold: {reason}. Every unfinished decision-team clock paused."},
    )
    reviewer_notifications.notify(
        db,
        recipient=SUBMITTER_ID,
        kind="taskforce_hold",
        submission_id=submission_id,
        title=f"{assignment.lead_name} placed this request on hold",
        body=reason,
        link=f"/submissions/{submission_id}",
    )
    db.commit()
    return request_detail(db, submission_id)


def release(db: DBSession, submission_id: str, actor: str, note: Optional[str]) -> dict:
    _require_assignment(db, submission_id)
    hold_row = _active_hold(db, submission_id)
    if hold_row is None:
        raise schemas.ApiException(409, "NOT_ON_HOLD", "Request does not have an active Task Force Lead hold.")

    prior = {entry["teamId"]: entry["state"] for entry in (hold_row.pre_hold_states or [])}
    for row, act in _team_rows(db, submission_id):
        target = prior.get(act.team_id)
        if target is None or row.state != "on_hold_tfl":
            # Not part of this hold (activated after it started, or already
            # moved on its own) — leave it untouched, same as release() does
            # for a package missing from its own pre-hold snapshot.
            continue
        if target == "not_started":
            # states.can_transition has no on_hold_tfl -> not_started edge —
            # "not started" only ever means "nobody has touched this yet",
            # which is no longer true once it's been through a hold. The
            # clock treats the two identically (states.RUNNING_STATES covers
            # both), so resuming into in_progress changes nothing about the
            # SLA math, only the label.
            target = "in_progress"
        _recorded_action(db, row, target, actor)

    hold_row.active = 0
    hold_row.ended_at = states.now()
    hold_row.ended_by = actor
    hold_row.release_note = (note or "").strip() or None
    records.write_audit(
        db,
        submission_id,
        actor,
        "REQUEST_HOLD_RELEASED",
        details={"detail": "Request-level hold released; unfinished team clocks resumed with their remaining balances."},
    )
    reviewer_notifications.notify(
        db,
        recipient=SUBMITTER_ID,
        kind="taskforce_release",
        submission_id=submission_id,
        title="The Task Force Lead hold was released",
        body="Team clocks continue with their remaining balances.",
        link=f"/submissions/{submission_id}",
    )
    db.commit()
    return request_detail(db, submission_id)


def cancel(db: DBSession, submission_id: str, actor: str, reason: str, note: Optional[str]) -> dict:
    _require_assignment(db, submission_id)
    if reason not in CANCELLATION_REASONS:
        raise schemas.ApiException(422, "INVALID_REASON", "Cancellation reason is not in the canonical list.")
    _require_open(db, submission_id, "be cancelled")

    hold_row = _active_hold(db, submission_id)
    if hold_row is not None:
        hold_row.active = 0
        hold_row.ended_at = states.now()
        hold_row.ended_by = actor
        hold_row.release_note = "Request cancelled while held"

    # Force every non-decided team review to a terminal state, regardless of
    # what it was doing — cancel does not restore pre-hold state the way
    # release does; the request is over, not resumed.
    for row, act in _team_rows(db, submission_id):
        if row.state not in ("decided", "cancelled"):
            _recorded_action(db, row, "cancelled", actor)

    records.write_audit(
        db,
        submission_id,
        actor,
        "REQUEST_CANCELLED_BY_TASKFORCE",
        details={"detail": f"Request closed incomplete: {reason}. {(note or '').strip()}".strip()},
    )
    reviewer_notifications.notify(
        db,
        recipient=SUBMITTER_ID,
        kind="taskforce_cancel",
        submission_id=submission_id,
        title="This request was cancelled by the Task Force Lead",
        body=f"Reason: {reason}",
        link=f"/submissions/{submission_id}",
    )
    # Captured BEFORE the soft-delete below — request_detail() 404s on a
    # discarded submission (same as portfolio() silently drops it), which is
    # correct for every read AFTER this one but would turn this call's own
    # response into a false-looking failure for a cancel that fully
    # succeeded. The caller gets the final state as it stood the instant
    # before closing, not a re-read that no longer has anything to show.
    result = request_detail(db, submission_id)
    # The soft-delete mechanism submitter-initiated withdrawal already uses:
    # removes the request from active reviewer work, marks it Withdrawn,
    # keeps everything else (audit trail, team records, ticket) intact.
    discard_submission(db, submission_id, actor)
    return result


def _attendee_team_names(db: DBSession, submission_id: str) -> list[str]:
    return [
        act.team_name or _team_meta(act.team_id)["teamName"]
        for act in db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    ]


def _require_dispatched(db: DBSession, submission_id: str) -> models.Ticket:
    ticket = db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()
    if ticket is None:
        raise schemas.ApiException(404, "NOT_DISPATCHED", "This request has not been dispatched yet.")
    return ticket


def request_meeting(db: DBSession, submission_id: str, account, reason: str) -> Optional[dict]:
    """A reviewing team asks the Task Force Lead for a live review.

    The team says WHY and stops there. It does not pick a date, because the
    date is the one part of this that needs to know the whole picture — who
    else is activated, what else is in the Lead's week — and a reviewer has
    none of that. So this writes an appointment with a reason and no time,
    and hands it to the person who can fill that in.

    Deliberately NOT a clarification with `target="tfl"`. That channel is a
    question and its answer, and it closes when the answer arrives; a meeting
    outlives its own request — it gets scheduled, held, and minuted, and each
    of those is a thing the submitter and every other team need to see.
    """
    text = (reason or "").strip()
    if not text:
        raise schemas.ApiException(422, "EMPTY_REASON", "Say why the request needs a live review.")

    assignment = _require_assignment(db, submission_id)
    _require_open(db, submission_id, "have a review meeting requested")
    _require_dispatched(db, submission_id)
    # The reviewer's own row, or 403 — the same "reading is wide, acting is
    # not" guard every other reviewer write goes through.
    _row, act = _my_state(db, submission_id, account)
    team_name = act.team_name or _team_meta(act.team_id)["teamName"]

    row = _meeting(db, submission_id)
    if row is not None:
        # One meeting per request. Asking again while one is already open
        # would silently overwrite whoever asked first, and their reason with
        # it — so it is refused and the screen shows what is already there.
        raise schemas.ApiException(
            409,
            "MEETING_ALREADY_REQUESTED",
            "A review meeting is already on this request."
            if row.status == "requested"
            else "This request already has a review meeting.",
            details={"meeting": _meeting_dto(row)},
        )

    row = Meeting(
        submission_id=submission_id,
        attendee_teams=_attendee_team_names(db, submission_id),
        requested_by=account.actorId,
        requested_by_team=team_name,
        request_reason=text,
        requested_at=states.now(),
        status="requested",
        created_by=account.actorId,
        updated_by=account.actorId,
    )
    db.add(row)

    records.write_audit(
        db,
        submission_id,
        account.actorId,
        "REVIEW_MEETING_REQUESTED",
        details={"detail": f"{team_name} asked for a live review meeting: {text}"},
    )
    reviewer_notifications.notify(
        db,
        recipient=f"taskforce:{assignment.lead_user_id}",
        kind="taskforce_meeting_requested",
        submission_id=submission_id,
        title=f"{team_name} asked for a review meeting",
        body=text,
        link=f"/taskforce/?request={submission_id}",
    )
    db.commit()
    return _meeting_dto(row)


def meeting(
    db: DBSession,
    submission_id: str,
    actor: str,
    scheduled_at: datetime,
    meeting_type: str,
    summary: Optional[str],
    attachment_name: Optional[str],
) -> dict:
    """The Task Force Lead puts a date on it.

    Works whether or not a team asked first — the Lead can call a review off
    their own bat, which is why this does not require a `requested` row. When
    there IS one, the reason the team wrote survives: only the scheduling
    fields are touched.
    """
    _require_assignment(db, submission_id)
    _require_open(db, submission_id, "schedule a review meeting")
    _require_dispatched(db, submission_id)

    row = _meeting(db, submission_id)
    action = "REVIEW_MEETING_UPDATED"
    if row is None:
        row = Meeting(submission_id=submission_id, created_by=actor)
        db.add(row)
        action = "REVIEW_MEETING_SCHEDULED"
    elif row.status == "requested":
        action = "REVIEW_MEETING_SCHEDULED"

    row.meeting_type = meeting_type
    row.scheduled_at = scheduled_at
    row.attendee_teams = _attendee_team_names(db, submission_id)
    # Set, never cleared. Moving a meeting sends a date and nothing else, and
    # assigning `summary or None` unconditionally erased minutes that were
    # already recorded — leaving a row that still claimed an outcome with
    # nothing left to show for it. `record_minutes()` owns these two columns;
    # this only honours them because the meeting form has always been able to
    # carry an outcome alongside the date.
    if summary:
        row.summary = summary
    if attachment_name:
        row.attachment_name = attachment_name
    row.status = "outcome_recorded" if (row.summary or row.attachment_name) else "scheduled"
    row.updated_by = actor

    records.write_audit(
        db,
        submission_id,
        actor,
        action,
        details={"detail": f"{meeting_type} set for {scheduled_at.isoformat()}. Outcome status: {row.status}."},
    )
    _announce_meeting(
        db,
        submission_id,
        title="A governance review meeting is scheduled",
        body=f"{meeting_type} — {scheduled_at.isoformat()}",
        kind="taskforce_meeting_scheduled",
    )
    db.commit()
    return request_detail(db, submission_id)


def record_minutes(
    db: DBSession,
    submission_id: str,
    actor: str,
    notes: Optional[str],
    attachment_name: Optional[str] = None,
    attachment_bytes: Optional[bytes] = None,
) -> dict:
    """What actually happened in the meeting — typed, attached, or both.

    At least one of the two is required. A minutes entry with neither is an
    empty record that still marks the meeting as minuted, which is worse than
    no record at all: the portfolio would show a closed loop over nothing.

    The file is written to the same evidence store submitted documents use
    (`config.UPLOAD_DIR/<submission_id>/`), so minutes live beside the deck
    they were discussed against rather than in a second, parallel place.
    """
    text = (notes or "").strip()
    filename = os.path.basename((attachment_name or "").strip())
    if not text and not filename:
        raise schemas.ApiException(422, "EMPTY_MINUTES", "Type the minutes or attach the file.")
    if filename and attachment_bytes is None:
        raise schemas.ApiException(422, "MISSING_FILE", "The attachment name arrived without the file.")
    if attachment_bytes is not None and len(attachment_bytes) > config.MAX_UPLOAD_BYTES:
        raise schemas.ApiException(
            413,
            "FILE_TOO_LARGE",
            f"Minutes files are limited to {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    _require_assignment(db, submission_id)
    _require_open(db, submission_id, "have minutes recorded")

    row = _meeting(db, submission_id)
    if row is None:
        raise schemas.ApiException(
            404, "NO_MEETING", "There is no review meeting on this request to record minutes against."
        )

    if filename:
        # Written before the row is updated, so a failed write leaves the
        # meeting exactly as it was rather than pointing at a path that has
        # nothing at the end of it.
        dest_dir = Path(config.UPLOAD_DIR) / submission_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        stored = dest_dir / f"minutes_{row.id}_{filename}"
        stored.write_bytes(attachment_bytes or b"")
        row.attachment_name = filename
        row.minutes_stored_path = str(stored)

    row.summary = text or row.summary
    row.status = "outcome_recorded"
    row.minutes_recorded_at = states.now()
    row.minutes_recorded_by = actor
    row.updated_by = actor

    records.write_audit(
        db,
        submission_id,
        actor,
        "REVIEW_MEETING_MINUTES_RECORDED",
        details={
            "detail": "Meeting minutes recorded"
            + (f" with {filename}" if filename else "")
            + (" (typed)" if text else "")
            + "."
        },
    )
    _announce_meeting(
        db,
        submission_id,
        title="Minutes from the governance review meeting are available",
        body=text[:280] or filename,
        kind="taskforce_meeting_minutes",
    )
    db.commit()
    return request_detail(db, submission_id)


def minutes_file(db: DBSession, submission_id: str) -> dict:
    """The attached minutes, as JSON with the bytes base64-encoded.

    Not a binary download, on purpose. Every screen that needs this file
    reaches the engine through a relay that carries JSON — the Task Force
    Lead's through an allow-listed one in task_admin_backend, the reviewer's
    and submitter's through the pass-through — and one JSON shape works for
    all three, where a binary stream would need the relay taught to carry
    bytes for this single file. The browser rebuilds it into a real file with
    a Blob; minutes are a document, not a dataset, and the 10 MB upload
    ceiling caps what this can ever return.
    """
    row = _meeting(db, submission_id)
    if row is None or not row.minutes_stored_path:
        raise schemas.ApiException(404, "NO_MINUTES_FILE", "No minutes file has been attached.")
    path = Path(row.minutes_stored_path)
    if not path.is_file():
        raise schemas.ApiException(410, "MINUTES_FILE_MISSING", "The minutes file is no longer in storage.")
    return {
        "filename": row.attachment_name or path.name,
        "contentBase64": base64.b64encode(path.read_bytes()).decode("ascii"),
    }


def _announce_meeting(db: DBSession, submission_id: str, *, title: str, body: str, kind: str) -> None:
    """Tell everyone the meeting concerns: the submitter, and every activated
    team — including the one that asked, which is how they learn their request
    was acted on. Deduplicated by recipient, because a team appearing twice in
    someone's inbox for one meeting reads as two meetings."""
    link = f"/submissions/{submission_id}"
    recipients = [SUBMITTER_ID] + [
        f"reviewer:{act.team_id}"
        for act in db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    ]
    seen: set[str] = set()
    for recipient in recipients:
        if recipient in seen:
            continue
        seen.add(recipient)
        reviewer_notifications.notify(
            db,
            recipient=recipient,
            kind=kind,
            submission_id=submission_id,
            title=title,
            body=body,
            link=link,
        )


def transfer(db: DBSession, submission_id: str, actor: str, group_id: str, reason: str) -> dict:
    assignment = _require_assignment(db, submission_id)
    target = next((g for g in leads() if g["groupId"] == group_id), None)
    if target is None:
        raise schemas.ApiException(422, "UNKNOWN_GROUP", "Target Task Force Lead group is not configured.")
    if assignment.group_id == target["groupId"]:
        raise schemas.ApiException(409, "ALREADY_ASSIGNED", "Request is already assigned to that Task Force Lead group.")

    prior_name = assignment.lead_name
    assignment.group_id = target["groupId"]
    assignment.group_name = target["groupName"]
    assignment.lead_user_id = target["leadUserId"]
    assignment.lead_name = target["leadName"]

    records.write_audit(
        db,
        submission_id,
        actor,
        "TASKFORCE_TRANSFERRED",
        details={"detail": f"Task Force Lead transferred from {prior_name} to {target['leadName']}. Reason: {reason}"},
    )
    # TFL-02: "the new lead is recorded and notified" -- recorded above via
    # the reassignment + audit entry; this is the notified half, the same
    # helper assign_on_dispatch/hold/release/cancel/intervene already use so
    # a transferred-to lead sees it the same way an initial assignment does.
    reviewer_notifications.notify(
        db,
        recipient=f"taskforce:{target['leadUserId']}",
        kind="taskforce_transferred",
        submission_id=submission_id,
        title="A request was transferred to you",
        body=f"Transferred from {prior_name}. Reason: {reason}",
        link=f"/submissions/{submission_id}",
    )
    db.commit()
    return request_detail(db, submission_id)


_INTERVENTION_TYPES = {"NUDGE", "MESSAGE", "STATUS_REQUEST", "ESCALATE", "COMMENT"}


def intervene(
    db: DBSession, submission_id: str, actor: str, intervention_type: str, team: Optional[str], message: str
) -> dict:
    _require_assignment(db, submission_id)
    if intervention_type not in _INTERVENTION_TYPES:
        raise schemas.ApiException(422, "UNSUPPORTED_TYPE", "Unsupported intervention type.")

    row_pair = None
    if team:
        row_pair = next(
            ((row, act) for row, act in _team_rows(db, submission_id) if act.team_id == team or act.team_name == team),
            None,
        )
        if row_pair is None:
            raise schemas.ApiException(422, "UNKNOWN_TEAM", "Governance team is not activated on this request.")

    if intervention_type == "ESCALATE":
        overdue = row_pair is not None and _clock_detail(row_pair[0], _clock(row_pair[0]))["overdue"]
        if not overdue:
            raise schemas.ApiException(409, "NOT_ESCALATABLE", "Only an overdue team review can be escalated.")

    target_name = row_pair[1].team_name or _team_meta(row_pair[0].team_id)["teamName"] if row_pair else "request followers"
    records.write_audit(
        db,
        submission_id,
        actor,
        f"TASKFORCE_{intervention_type}",
        details={"detail": f"{target_name}: {message}"},
    )
    if intervention_type != "COMMENT":
        recipient = f"reviewer:{row_pair[1].team_id}" if row_pair else SUBMITTER_ID
        reviewer_notifications.notify(
            db,
            recipient=recipient,
            kind=f"taskforce_{intervention_type.lower()}",
            submission_id=submission_id,
            team_id=row_pair[1].team_id if row_pair else None,
            title=f"Task Force Lead: {intervention_type.replace('_', ' ').title()}",
            body=message,
            link=f"/submissions/{submission_id}",
        )
    db.commit()
    return request_detail(db, submission_id)
