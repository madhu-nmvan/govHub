"""
What a reviewer can actually do: see their queue, open the whole package,
ask the submitter something, and decide.

Every write goes through `_recorded_action`, which is the spec's rule made
structural: "state changes only on a recorded action — viewing never changes
state". If a code path does not name the action it took, it cannot move the
state, so there is no way to accidentally start someone's clock by rendering
a page.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import models, question_bank as qb, records, schemas
from govhub.engine.reviewer import accounts, demo_auto_assignment, notifications, states, team_config
from govhub.engine.reviewer.accounts import SUBMITTER_ID, Account
from govhub.engine.reviewer.models import ReviewState


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _team_meta(team_id: str) -> dict:
    for t in qb.teams():
        if t["teamId"] == team_id:
            return t
    return {"teamId": team_id, "teamName": team_id, "slaHours": 0}


def _ensure_state(db: DBSession, submission_id: str, activation: models.TeamActivation) -> ReviewState:
    """The review row for one team on one request, created on first sight.

    Lazily rather than at dispatch on purpose: dispatch is the submitter
    flow's atomic step and must not need to know this package exists. The
    clock still starts at DISPATCH time, not at first read — it is taken from
    the TeamRecord's `sla_start_at`, so a team that never opens the request is
    not quietly given free days.
    """
    row = db.execute(
        select(ReviewState).where(
            ReviewState.submission_id == submission_id,
            ReviewState.team_id == activation.team_id,
        )
    ).scalar_one_or_none()
    if row is not None:
        return row

    record = db.execute(
        select(models.TeamRecord).where(
            models.TeamRecord.submission_id == submission_id,
            models.TeamRecord.team_id == activation.team_id,
        )
    ).scalar_one_or_none()

    informed = (activation.engagement or "approver") == "informed"
    row = ReviewState(
        submission_id=submission_id,
        team_id=activation.team_id,
        state="not_started",
        sla_hours=int(activation.sla_hours or 0),
        clock_applies=0 if informed else 1,
        started_at=record.sla_start_at if record else None,
    )
    db.add(row)
    db.flush()
    return row


def _clock(row: ReviewState) -> states.Clock:
    return states.Clock(
        sla_hours=row.sla_hours,
        started_at=row.started_at,
        paused_seconds=row.paused_seconds or 0.0,
        paused_calendar_seconds=row.paused_calendar_seconds or 0.0,
        paused_since=row.paused_since,
        stopped_at=row.stopped_at,
        applies=bool(row.clock_applies),
    )


def _sla(row: ReviewState, clock: states.Clock) -> dict:
    """Everything a timer needs, in one place.

    `elapsed` and `remaining` are BUSINESS time — the clock only ever ran in
    business hours, so reporting calendar time beside a business allowance
    would be comparing two different units and calling the difference progress.

    `paused` is surfaced separately rather than folded into elapsed: a team
    that has spent two days of its own and waited five on the submitter is in
    a very different position from one that has spent seven, and the SLA
    proposal's whole point is that those never get confused.
    """
    total = (row.sla_hours or 0) * 3600
    elapsed = clock.elapsed_seconds()
    remaining = clock.remaining_seconds()
    return {
        "applies": bool(row.clock_applies),
        "slaHours": row.sla_hours,
        "slaDays": round((row.sla_hours or 0) / 24),
        "startedAt": row.started_at,
        "dueAt": clock.due_at(),
        "status": clock.status(),
        "elapsedSeconds": elapsed,
        "elapsedDays": round(elapsed / 86400, 1),
        "remainingSeconds": remaining,
        "remainingDays": round(remaining / 86400, 1) if remaining is not None else None,
        # 0–100, clamped: a bar that runs past its track tells you nothing that
        # the overdue state has not already said louder.
        "usedPct": min(100, round((elapsed / total) * 100)) if total else 0,
        # Time the submitter held, in business terms — the clock was stopped
        # for it, so it is not the team's. Taken from the clock, not from the
        # stored column, so an OPEN pause counts: the column only gains its
        # seconds on resume, which meant this read 0 for the whole time
        # someone was actually waiting.
        "pausedSeconds": clock.paused_seconds_total(),
        "pausedDays": round(clock.paused_seconds_total() / 86400, 1),
        # The clock never stops once a request is dispatched (see
        # states.Clock), so this is now always False. Kept in the payload
        # rather than deleted because the UI branches on it in several places
        # -- they simply stop rendering "Clock paused" copy about a clock that
        # is, in fact, still running. `state` still says who is holding the
        # request, which is the part that was ever actually true.
        "isPaused": False,
        # Is the clock accruing RIGHT NOW? Elapsed is business time -- a full
        # 24h on weekdays, nothing on a weekend or holiday -- so a screen that
        # ticks this number locally has to know when not to. True on a business
        # day while the clock still runs; False on a weekend, a holiday, or
        # once the team has stopped. Without it a live counter would happily
        # invent a Saturday's worth of elapsed time and then snap backwards on
        # the next fetch.
        "accruing": (
            bool(row.clock_applies)
            and row.stopped_at is None
            and states.is_business_day(states.now())
        ),
        "stoppedAt": row.stopped_at,
    }


def request_sla(db: DBSession, submission_id: str) -> Optional[dict]:
    """Critical-path SLA for the request as a whole.

    Teams work in parallel, so adding their allowances would manufacture a
    deadline no one is actually working to. The request due date is the
    latest live due date among decision teams: the point by which every
    parallel review can reasonably be complete. Team clocks remain the source
    facts and are still shown individually.
    """
    activations = list(
        db.execute(
            select(models.TeamActivation).where(
                models.TeamActivation.submission_id == submission_id
            )
        ).scalars()
    )
    snapshots: list[tuple[dict, ReviewState, models.TeamActivation]] = []
    for activation in activations:
        row = _ensure_state(db, submission_id, activation)
        if not row.clock_applies:
            continue
        snapshots.append((_sla(row, _clock(row)), row, activation))

    if not snapshots:
        return None

    critical_sla, critical_row, critical_activation = max(
        snapshots,
        key=lambda entry: entry[0]["dueAt"] or states.now(),
    )
    complete = all(row.state == "decided" and row.decision == "approved" for _, row, _ in snapshots)
    paused = [
        row for _, row, _ in snapshots
        if row.state in ("waiting_on_submitter", "on_hold_tfl")
        or (row.state == "decided" and row.decision == "rejected")
    ]
    running = [row for _, row, _ in snapshots if row.state in states.RUNNING_STATES]

    return {
        "status": "complete" if complete else critical_sla["status"],
        "startedAt": min(
            (sla["startedAt"] for sla, _, _ in snapshots if sla["startedAt"] is not None),
            default=None,
        ),
        "dueAt": critical_sla["dueAt"],
        "elapsedDays": critical_sla["elapsedDays"],
        "totalDays": critical_sla["slaDays"],
        "remainingDays": critical_sla["remainingDays"],
        "usedPct": critical_sla["usedPct"],
        # Never paused, for the same reason the per-team clock never is: the
        # request-level promise runs from dispatch to decision regardless of
        # who is holding it. `pausedTeams` below still reports how many teams
        # are waiting on someone, which is the useful half of what this used
        # to convey.
        "isPaused": False,
        "totalTeams": len(snapshots),
        "activeTeams": len(running),
        "pausedTeams": len(paused),
        "decidedTeams": len([row for _, row, _ in snapshots if row.state == "decided"]),
        "criticalTeamId": critical_row.team_id,
        "criticalTeamName": critical_activation.team_name or _team_meta(critical_row.team_id)["teamName"],
    }


def _recorded_action(db: DBSession, row: ReviewState, target: str, actor: str) -> None:
    """The ONLY way a review state moves.

    Also where the clock is paused and resumed, because the spec is explicit
    that there is no separate hold action — sending a clarification IS the
    pause. Keeping both in one place is what makes it impossible to end up
    with a question outstanding and the clock still ticking.
    """
    current = row.state
    if not states.can_transition(current, target):
        raise schemas.ApiException(
            409,
            "ILLEGAL_TRANSITION",
            f"A review cannot go from {states.REVIEWER_LABEL[current]} to {states.REVIEWER_LABEL[target]}.",
            details={"from": current, "to": target},
        )

    leaving_pause = current in ("waiting_on_submitter", "on_hold_tfl")
    entering_pause = target in ("waiting_on_submitter", "on_hold_tfl")

    if entering_pause and not leaving_pause:
        row.paused_since = states.now()
    elif leaving_pause and not entering_pause:
        if row.paused_since:
            # Business seconds, not calendar: the clock only ever ran in
            # business time, so only business time can be handed back. A
            # clarification answered over a weekend must not refund the team
            # two days its clock was never spending.
            row.paused_seconds = (row.paused_seconds or 0.0) + states.business_seconds_between(
                row.paused_since, states.now()
            )
            row.paused_calendar_seconds = (row.paused_calendar_seconds or 0.0) + (
                states.now() - row.paused_since
            ).total_seconds()
        row.paused_since = None

    # A decision stops this round's clock; re-opening clears the stop so the
    # team resumes with the BALANCE of its allowance, not a fresh one.
    # "cancelled" stops it too and never reopens (states.can_transition has
    # no outbound edge from it) — a Task Force Lead cancel ends the request,
    # so there is no future round for this team's clock to resume into.
    row.stopped_at = states.now() if target in ("decided", "cancelled") else None
    row.state = target
    if row.claimed_by is None:
        row.claimed_by = actor


# ---------------------------------------------------------------------------
# Queue (REV-06)
# ---------------------------------------------------------------------------


def _request_label(db: DBSession, submission_id: str) -> tuple[str, Optional[str]]:
    """What this request IS, in the submitter's own words.

    A queue row showed nothing but a ticket number, which is unreadable as an
    identity: it cannot be told apart from any other ticket, and a submitter
    looking at their own draft beside it has no way to see they are different
    requests. Falls back through progressively vaguer handles rather than ever
    leaving the row anonymous.
    """
    answers = {
        a.question_id: a
        for a in db.execute(
            select(models.Answer).where(models.Answer.submission_id == submission_id)
        ).scalars()
    }
    rt = answers.get("request_type")
    request_type = str(rt.value) if rt is not None and rt.value else None

    # What the submitter actually called it wins over anything derived. They
    # named it precisely so it could be told apart from their other requests,
    # and every fallback below is a guess by comparison — the last of which,
    # `request_type`, is identical across every ticket of the same type and so
    # distinguishes nothing at all once there is more than one.
    submission = db.get(models.Submission, submission_id)
    if submission is not None and (submission.title or "").strip():
        return submission.title.strip(), request_type
    for qid in ("GI.1", "GI.2"):
        a = answers.get(qid)
        if a is not None and a.value and str(a.value).strip():
            text = str(a.value).strip()
            return (text[:70] + "…" if len(text) > 70 else text), request_type
    return request_type or "Untitled request", request_type


def queue(db: DBSession, account: Account) -> dict:
    """Every dispatched request assigned to this reviewer, due date first."""
    if not account.teamId:
        return {"teamId": None, "teamName": None, "items": [], "dueThisWeek": 0}

    # DEMO AUTO-ASSIGNMENT ADAPTER — removable; see demo_auto_assignment.py.
    activations = demo_auto_assignment.queue_activations(db, account)

    items = []
    for act in activations:
        submission = db.get(models.Submission, act.submission_id)
        if submission is None or submission.discarded_at is not None:
            continue
        ticket = db.execute(
            select(models.Ticket).where(models.Ticket.submission_id == act.submission_id)
        ).scalar_one_or_none()
        # Not dispatched yet is not this team's work — it is still being
        # written. A queue that showed drafts would be a queue nobody trusts.
        if ticket is None:
            continue

        row = _ensure_state(db, act.submission_id, act)
        clock = _clock(row)
        label, request_type = _request_label(db, act.submission_id)
        claimant = accounts.resolve_or_none(row.claimed_by) if row.claimed_by else None
        claimant_name = (
            claimant.personName or claimant.displayName
            if claimant is not None
            else row.claimed_by
        )
        items.append(
            {
                "submissionId": act.submission_id,
                "ticketId": ticket.id,
                "state": row.state,
                "stateLabel": states.REVIEWER_LABEL[row.state],
                "slaHours": row.sla_hours,
                "clockApplies": bool(row.clock_applies),
                "dueAt": clock.due_at(),
                "elapsedDays": round(clock.elapsed_seconds() / 86400, 1),
                "slaStatus": clock.status(),
                "sla": _sla(row, clock),
                "requestSla": request_sla(db, act.submission_id),
                "decision": row.decision,
                "engagement": act.engagement,
                "riskTier": act.risk_tier,
                "dispatchedAt": ticket.dispatched_at,
                # What the request is, so a row is identifiable as something
                # other than "a ticket number".
                "label": label,
                "requestType": request_type,
                "claimedBy": row.claimed_by,
                "claimedByName": claimant_name,
                "openClarifications": _open_clarifications(db, act.submission_id, act.team_id),
                # A decided row has to say WHAT was decided and why. A queue
                # that only says "Decided" makes a reviewer open the request to
                # remember their own conclusion.
                "decisionReason": row.decision_reason,
                "decisionReasonLabel": states.REJECTION_REASONS.get(row.decision_reason or ""),
                "decisionNote": row.decision_note,
                "decidedAt": row.decided_at,
                "rejectionCount": row.rejection_count,
                # And a paused row has to say what it is paused ON. "Waiting on
                # the submitter" without the question is an instruction to go
                # and look it up.
                "outstandingQuestion": next(
                    (
                        c.question_text
                        for c in _clarifications(db, act.submission_id)
                        if c.status == "requested" and act.team_id in (c.deduped_teams or [])
                    ),
                    None,
                ),
                "outstandingSince": next(
                    (
                        c.created_at
                        for c in _clarifications(db, act.submission_id)
                        if c.status == "requested" and act.team_id in (c.deduped_teams or [])
                    ),
                    None,
                ),
            }
        )

    # Due first; no-clock (informed) items sink to the bottom rather than
    # sorting as due-now, which is what a null date would do.
    items.sort(key=lambda i: (i["dueAt"] is None, i["dueAt"] or states.now()))
    week = states.now().timestamp() + 7 * 86400
    due_this_week = sum(
        1 for i in items if i["dueAt"] and i["dueAt"].timestamp() <= week and i["state"] != "decided"
    )
    db.commit()
    return {
        "teamId": account.teamId,
        "teamName": account.teamName,
        "items": items,
        "dueThisWeek": due_this_week,
    }


def _open_clarifications(db: DBSession, submission_id: str, team_id: Optional[str]) -> int:
    rows = list(
        db.execute(
            select(models.Clarification).where(
                models.Clarification.submission_id == submission_id,
                models.Clarification.status == "requested",
            )
        ).scalars()
    )
    if team_id is None:
        return len(rows)
    return len([r for r in rows if not r.deduped_teams or team_id in (r.deduped_teams or [])])


# ---------------------------------------------------------------------------
# The package (REV-04, REV-13)
# ---------------------------------------------------------------------------



def package(db: DBSession, submission_id: str, account: Account) -> dict:
    """The whole request in one view — deliberately including EVERY activated
    team's questionnaire, status and decision, not just the caller's.

    REV-13 asks for this explicitly and REV-04 repeats it ("the team
    questionnaires for ALL activated teams, not only my own"). The reason is
    that one team's answers routinely inform another's, and a reviewer who
    has to ask the submitter for something a neighbouring team already
    collected is the exact waste this hub exists to remove. Acting stays
    scoped to the caller's own team; only reading is wide.
    """
    submission = db.get(models.Submission, submission_id)
    if submission is None:
        raise schemas.ApiException(404, "NOT_FOUND", f"Request {submission_id} does not exist.")

    ticket = db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()
    if ticket is None:
        raise schemas.ApiException(
            409, "NOT_DISPATCHED", "This request has not been submitted, so no team is reviewing it."
        )

    activations = list(
        db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    )
    # DEMO AUTO-ASSIGNMENT ADAPTER — removable; see demo_auto_assignment.py.
    assigned = demo_auto_assignment.selected_activation(activations, account)
    assigned_team_id = assigned.team_id if assigned is not None else None

    teams = []
    mine = None
    for act in activations:
        row = _ensure_state(db, submission_id, act)
        clock = _clock(row)
        entry = {
            "teamId": act.team_id,
            "teamName": act.team_name or _team_meta(act.team_id)["teamName"],
            "engagement": act.engagement,
            "riskTier": act.risk_tier,
            "state": row.state,
            "stateLabel": states.REVIEWER_LABEL[row.state],
            "submitterLabel": states.SUBMITTER_LABEL[row.state],
            "slaHours": row.sla_hours,
            "clockApplies": bool(row.clock_applies),
            "dueAt": clock.due_at(),
            "elapsedDays": round(clock.elapsed_seconds() / 86400, 1),
            "slaStatus": clock.status(),
            "sla": _sla(row, clock),
            "decision": row.decision,
            "decisionReason": row.decision_reason,
            "decisionReasonLabel": states.REJECTION_REASONS.get(row.decision_reason or ""),
            "decisionNote": row.decision_note,
            "decidedBy": row.decided_by,
            "decidedAt": row.decided_at,
            "rejectionCount": row.rejection_count,
            "claimedBy": row.claimed_by,
            "isMine": act.team_id == assigned_team_id,
            # REV-02 / REV-05 — how this team is worked, and where its own
            # criteria live, so a reviewer checks them without leaving.
            "routingModel": team_config.for_team(act.team_id).routingModel,
            "controlsUrl": team_config.for_team(act.team_id).controlsUrl,
            "controlsLabel": team_config.for_team(act.team_id).controlsLabel,
            "questions": _team_questions(db, submission_id, act.team_id),
        }
        teams.append(entry)
        if entry["isMine"]:
            mine = entry

    # INTAKE answers only. Every team's questionnaire answers live on the same
    # submission, so an unfiltered read put them in this list too — and the
    # reviewer UI presents this list as "the intake", so a team's answers were
    # shown twice, once mislabelled. Filtering here rather than in the client
    # keeps the two presentations honest about which questions they are for.
    intake_ids = {q["questionId"] for q in qb.intake_bank()}
    answers = [
        a
        for a in db.execute(
            select(models.Answer).where(models.Answer.submission_id == submission_id)
        ).scalars()
        if a.question_id in intake_ids
    ]
    docs = list(
        db.execute(
            select(models.Document).where(models.Document.submission_id == submission_id)
        ).scalars()
    )

    db.commit()
    return {
        # Reviewer score dials are computed from the graph checkpoint, whose
        # public lookup key is the session id. Returning it with the package
        # makes scoring work for every reviewer request, not only requests
        # that happen to exist in this browser's submitter-side registry.
        "sessionId": submission.session_id,
        "submissionId": submission_id,
        "ticketId": ticket.id,
        "dispatchedAt": ticket.dispatched_at,
        # Actor ids remain in the audit log. The review package is a display
        # contract, so it carries the person's directory name instead of
        # leaking `submitter:demo` into the interface.
        "submittedBy": accounts.resolve(SUBMITTER_ID).displayName,
        "myTeam": mine,
        "requestSla": request_sla(db, submission_id),
        "teams": sorted(teams, key=lambda t: (not t["isMine"], t["teamName"])),
        # Provenance on every answer is a REV-04 requirement — a reviewer must
        # be able to tell a typed answer from one a model read out of a deck.
        "answers": [
            {
                "questionId": a.question_id,
                "text": a.text,
                "value": a.value,
                "source": a.source,
                "relevanceScore": a.relevance_score,
                "provenance": a.provenance,
            }
            for a in answers
        ],
        "documents": [
            {"documentId": d.id, "filename": d.filename, "docType": d.doc_type} for d in docs
        ],
        # YOUR team's clarifications only.
        #
        # These were the submission's, shown to every team: a question
        # Compliance asked appeared on Privacy's screen under a heading that
        # implied Privacy was waiting on it. `dedupedTeams` is the test rather
        # than `askedBy`, because the equivalence map deliberately collapses
        # one ask across several teams — everyone it was collapsed FOR is
        # genuinely waiting on that answer, and nobody else is.
        "clarifications": [
            _clarification_dto(c)
            for c in _clarifications(db, submission_id)
            if assigned_team_id is None
            or assigned_team_id in (c.deduped_teams or [])
            or c.asked_by in (assigned_team_id, account.actorId)
        ],
        # The live review meeting, if one has been asked for or scheduled.
        # NOT filtered to the asking team: one meeting covers the request, and
        # a team that shows up to it needs to know it is happening whoever
        # called it. Imported here rather than at module scope because
        # app.taskforce.service imports THIS module — the Task Force Lead
        # screen is a reader of reviewer state, and that direction is the one
        # that must not reverse.
        "meeting": _meeting_view(db, submission_id),
    }


def _meeting_view(db: DBSession, submission_id: str) -> Optional[dict]:
    from govhub.engine.taskforce.service import meeting_view

    return meeting_view(db, submission_id)


def _team_questions(db: DBSession, submission_id: str, team_id: str) -> list[dict]:
    """This team's questionnaire with the answers as sealed."""
    answers = {
        a.question_id: a
        for a in db.execute(
            select(models.Answer).where(models.Answer.submission_id == submission_id)
        ).scalars()
    }
    out = []
    for t in qb.teams():
        if t["teamId"] != team_id:
            continue
        for q in t.get("questions") or []:
            if q.get("kind") == "note":
                continue
            a = answers.get(q["questionId"])
            if a is None:
                continue
            out.append(
                {
                    "questionId": q["questionId"],
                    "text": q["text"],
                    "value": a.value,
                    "source": a.source,
                    "relevanceScore": a.relevance_score,
                    "provenance": a.provenance,
                }
            )
    return out


def _clarifications(db: DBSession, submission_id: str) -> list[models.Clarification]:
    return list(
        db.execute(
            select(models.Clarification)
            .where(models.Clarification.submission_id == submission_id)
            .order_by(models.Clarification.created_at)
        ).scalars()
    )


def _clarification_dto(c: models.Clarification) -> dict:
    asker = accounts.resolve_or_none(c.asked_by)
    asked_by_name = asker.personName or asker.displayName if asker else c.asked_by
    asked_by_team = asker.teamName if asker else None
    return {
        "clarificationId": c.id,
        # Field names match the existing /submissions/{id}/clarifications
        # contract exactly. Inventing `questionText`/`answerValue` here would
        # give one concept two names depending on which endpoint you asked.
        "question": c.question_text,
        "askedBy": c.asked_by,
        "askedByName": asked_by_name,
        "askedByTeam": asked_by_team,
        "target": c.target or "submitter",
        "status": c.status,
        "answer": c.answer_value,
        "answeredAt": c.answered_at,
        "createdAt": c.created_at,
        "dedupedTeams": c.deduped_teams or [],
    }


# ---------------------------------------------------------------------------
# Acting (REV-07, REV-08, REV-09, REV-14)
# ---------------------------------------------------------------------------


def _guard_claim(row: ReviewState, account: Account) -> None:
    """REV-03: first-in-wins.

    Several members of a team are notified in parallel, so two of them can
    genuinely be looking at the same request. Whoever acts first owns it; the
    others are told plainly rather than discovering it by having their
    decision silently overwrite someone else's.

    Deliberately not a lock on READING. Everyone on the team can still open
    and read the package — it is only acting that is exclusive.
    """
    # The demo portfolio reviewer is linked automatically at dispatch so one
    # login can always demonstrate the request. That link is a passive demo
    # convenience, not a real person's first action: when the activated
    # team's own reviewer starts work, ownership should move to them. Without
    # this hand-off, every non-Catalyst route was visible but impossible for
    # its actual team to review.
    if (
        row.claimed_by == demo_auto_assignment.DEMO_REVIEWER_ID
        and account.teamId == row.team_id
        and account.actorId != row.claimed_by
    ):
        row.claimed_by = account.actorId

    if row.claimed_by and row.claimed_by != account.actorId:
        # Name the PERSON. `claimed_by` stores an actorId because that is what
        # identity comparison needs, but splitting it on ":" yields the team
        # slug — "privacy on your team picked this up first" names the team the
        # reader is already on and tells them nothing. The point of this message
        # is knowing who to go and talk to.
        holder = accounts.resolve_or_none(row.claimed_by)
        who = holder.personName or holder.displayName if holder else row.claimed_by
        raise schemas.ApiException(
            409,
            "ALREADY_CLAIMED",
            f"{who} on your team picked this up first and is handling it. "
            "You can still read everything.",
            details={"claimedBy": row.claimed_by, "claimedByName": who},
        )


def _my_state(db: DBSession, submission_id: str, account: Account) -> tuple[ReviewState, models.TeamActivation]:
    """The caller's own review row, or 403. Reading is wide, acting is not."""
    if not account.teamId:
        raise schemas.ApiException(403, "NOT_A_REVIEWER", "Only a governance team reviewer can do that.")
    activations = list(
        db.execute(
            select(models.TeamActivation).where(
                models.TeamActivation.submission_id == submission_id,
            )
        ).scalars()
    )
    # DEMO AUTO-ASSIGNMENT ADAPTER — removable; see demo_auto_assignment.py.
    act = demo_auto_assignment.selected_activation(activations, account)
    if act is None:
        raise schemas.ApiException(
            403, "TEAM_NOT_ACTIVATED", "Your team is not activated on this request."
        )
    return _ensure_state(db, submission_id, act), act


def start_review(db: DBSession, submission_id: str, account: Account) -> dict:
    """First recorded action: someone on the team picked it up.

    REV-03's first-in-wins. Deliberately NOT called on open — the spec is
    explicit that viewing must not change state, so this is its own action a
    reviewer takes on purpose.
    """
    row, _ = _my_state(db, submission_id, account)
    _guard_claim(row, account)
    if row.state == "not_started":
        _recorded_action(db, row, "in_progress", account.actorId)
        records.write_audit(
            db, submission_id, account.actorId, "REVIEW_STARTED", details={"teamId": row.team_id}
        )
    db.commit()
    return package(db, submission_id, account)


def decide(
    db: DBSession,
    submission_id: str,
    account: Account,
    decision: str,
    reason: Optional[str],
    note: Optional[str],
) -> dict:
    """Approve or reject for ONE team. Teams decide in parallel; a rejection
    does not close the request (REV-07)."""
    if decision not in ("approved", "rejected"):
        raise schemas.ApiException(422, "BAD_DECISION", "Decision must be approved or rejected.")

    row, act = _my_state(db, submission_id, account)
    _guard_claim(row, account)
    if not row.clock_applies:
        # REV-11: an informed team is notified and can read everything, but no
        # decision from it gates the request.
        raise schemas.ApiException(
            409, "INFORMED_TEAM", "Your team is informed on this request and does not record a decision."
        )

    # REV-14: mandatory, from the defined list. Enforced here rather than in
    # the schema so the error names the actual list.
    if decision == "rejected":
        if not reason or reason not in states.REJECTION_REASONS:
            raise schemas.ApiException(
                422,
                "REASON_REQUIRED",
                "A rejection must carry a reason from the defined list.",
                details={"reasons": states.REJECTION_REASONS},
            )

    _recorded_action(db, row, "decided", account.actorId)
    row.decision = decision
    row.decision_reason = reason if decision == "rejected" else None
    row.decision_note = (note or "").strip() or None
    row.decided_by = account.actorId
    row.decided_at = states.now()
    if decision == "rejected":
        row.rejection_count = (row.rejection_count or 0) + 1

    records.write_audit(
        db,
        submission_id,
        account.actorId,
        "DECISION_RECORDED",
        details={
            "teamId": row.team_id,
            "decision": decision,
            "reason": reason,
            "rejectionCount": row.rejection_count,
        },
    )

    reason_text = states.REJECTION_REASONS.get(reason or "", "")
    notifications.notify(
        db,
        recipient=SUBMITTER_ID,
        kind="decision_recorded",
        submission_id=submission_id,
        team_id=row.team_id,
        title=f"{act.team_name or row.team_id} {decision} your request",
        # REV-14: the reason travels to the submitter WITH the notification,
        # not buried a click away — it is what tells them what to fix.
        body=(f"{reason_text}. {note}" if note else reason_text) if decision == "rejected" else "",
        link=f"/submissions/{submission_id}",
    )
    # SUB-19. Runs on EVERY decision, not only ones that look final: the last
    # approval is only recognisable by looking at all the others.
    _check_outcome(db, submission_id)
    db.commit()
    return package(db, submission_id, account)


def _check_outcome(db: DBSession, submission_id: str) -> Optional[str]:
    """Has the request as a whole finished?

    Only the APPROVER teams count. Informed teams never reach `decided` and
    gating on them would leave every request permanently open.

    Nothing here can reject a request. A rejection leaves it open, waiting on
    the submitter — the close is one-directional by design.
    """
    rows = [
        r
        for r in db.execute(
            select(ReviewState).where(ReviewState.submission_id == submission_id)
        ).scalars()
        if r.clock_applies
    ]
    if not rows:
        return None
    if any(r.state != "decided" or r.decision != "approved" for r in rows):
        return None

    notifications.notify(
        db,
        recipient=SUBMITTER_ID,
        kind="request_approved",
        submission_id=submission_id,
        title="Your request is approved",
        body=(
            f"All {len(rows)} approver teams have signed off. "
            "Nothing further is needed from you."
        ),
        link=f"/submissions/{submission_id}",
    )
    records.write_audit(
        db,
        submission_id,
        "system",
        "REQUEST_APPROVED",
        details={"teams": [r.team_id for r in rows]},
    )
    return "approved"


def outcome(db: DBSession, submission_id: str) -> dict:
    """The request-level answer, for the submitter's status screen."""
    rows = list(
        db.execute(select(ReviewState).where(ReviewState.submission_id == submission_id)).scalars()
    )
    approvers = [r for r in rows if r.clock_applies]
    decided = [r for r in approvers if r.state == "decided"]
    rejected = [r for r in decided if r.decision == "rejected"]
    return {
        "submissionId": submission_id,
        "approverCount": len(approvers),
        "decidedCount": len(decided),
        "approvedCount": len([r for r in decided if r.decision == "approved"]),
        "rejectedCount": len(rejected),
        # Only ever "approved" or None. Nothing auto-rejects.
        "outcome": "approved"
        if approvers and all(r.state == "decided" and r.decision == "approved" for r in approvers)
        else None,
        "waitingOnSubmitter": len([r for r in rows if r.state == "waiting_on_submitter"]) + len(rejected),
        "teams": [
            {
                "teamId": r.team_id,
                "teamName": _team_meta(r.team_id)["teamName"],
                "state": r.state,
                # The submitter's wording of the same stored value — the spec
                # is explicit that the two views cannot contradict.
                "label": states.SUBMITTER_LABEL[r.state],
                "decision": r.decision,
                "clockApplies": bool(r.clock_applies),
            }
            for r in rows
        ],
    }


def raise_clarification(
    db: DBSession,
    submission_id: str,
    account: Account,
    question_text: str,
    target: str = "submitter",
) -> dict:
    """Ask the submitter something, which IS the pause (REV-09).

    State and clock move in the same step on purpose. The SLA proposal is
    blunt about why: with a separate hold button you end up with a question
    outstanding and the clock still running, which is exactly what teams
    complain about today.
    """
    text = (question_text or "").strip()
    if not text:
        raise schemas.ApiException(422, "EMPTY_QUESTION", "A clarification needs a question.")
    if target not in ("submitter", "tfl"):
        raise schemas.ApiException(422, "BAD_CLARIFICATION_TARGET", "Send the note to the submitter or Task Force Lead.")

    row, act = _my_state(db, submission_id, account)
    _guard_claim(row, account)

    # One open question per team.
    #
    # Raising a clarification IS the pause (REV-09), and a team cannot pause
    # twice — the second ask changes nothing about the clock and simply lands
    # the submitter with two cards from the same person, both saying the same
    # team is waiting. The submitter-flow path already deduped, but only on a
    # shared canonical id; this path mints `clar::{team}::{n}` fresh each time,
    # so the dedupe could never fire here.
    #
    # Refused rather than merged: the reviewer wrote a second question because
    # they meant to ask it, and silently gluing it onto the first would put
    # words in their mouth. Answer the outstanding one and the team is free to
    # ask again.
    outstanding = [
        c
        for c in _clarifications(db, submission_id)
        if c.status == "requested" and row.team_id in (c.deduped_teams or [])
    ]
    if outstanding:
        raise schemas.ApiException(
            409,
            "CLARIFICATION_OUTSTANDING",
            "Your team already has a question with the submitter. "
            "It has to come back before you can ask another.",
            details={
                "clarificationId": outstanding[0].id,
                "question": outstanding[0].question_text,
            },
        )

    clar = models.Clarification(
        submission_id=submission_id,
        canonical_question_id=f"clar::{row.team_id}::{len(_clarifications(db, submission_id)) + 1}",
        asked_by=account.actorId,
        target=target,
        question_text=text,
        deduped_teams=[row.team_id],
        status="requested",
    )
    db.add(clar)

    hold_state = "waiting_on_submitter" if target == "submitter" else "on_hold_tfl"
    _recorded_action(db, row, hold_state, account.actorId)
    records.write_audit(
        db,
        submission_id,
        account.actorId,
        "CLARIFICATION_RAISED",
        details={"teamId": row.team_id, "question": text, "target": target},
    )
    if target == "submitter":
        notifications.notify(
            db,
            recipient=SUBMITTER_ID,
            kind="clarification_raised",
            submission_id=submission_id,
            team_id=row.team_id,
            title=f"{act.team_name or row.team_id} asked a question",
            body=text,
            link=f"/submissions/{submission_id}",
        )
    db.commit()
    return package(db, submission_id, account)


def on_clarification_raised(db: DBSession, submission_id: str, team_id: str, actor: str) -> None:
    """Called from the SUBMITTER-flow clarification service.

    That path predates the reviewer module and moved `TeamRecord.status` only.
    Now that the submitter's status screen DERIVES from ReviewState, a
    clarification raised through it would leave the request reading "In review"
    while a question was outstanding — and, worse, leave the team's clock
    running while the submitter was the one holding the work.

    So both paths converge here. Idempotent: a team already waiting stays
    waiting rather than re-pausing a clock that is already stopped.
    """
    row = db.execute(
        select(ReviewState).where(
            ReviewState.submission_id == submission_id, ReviewState.team_id == team_id
        )
    ).scalar_one_or_none()
    if row is None or row.state in ("waiting_on_submitter", "decided"):
        return
    # A team can be asked something before anyone formally opened the request;
    # the state machine has no edge from not_started, so take the one it does.
    if row.state == "not_started":
        _recorded_action(db, row, "in_progress", actor)
    _recorded_action(db, row, "waiting_on_submitter", actor)


def on_clarification_answered(db: DBSession, submission_id: str, clarification_id: str) -> None:
    """Called from the SUBMITTER's answer endpoint.

    Resumes every team that was waiting on this specific clarification, and
    only those — another team waiting on its own question is untouched, which
    is the "other teams are unaffected" half of REV-09.
    """
    clar = db.get(models.Clarification, clarification_id)
    if clar is None:
        return
    for team_id in clar.deduped_teams or []:
        row = db.execute(
            select(ReviewState).where(
                ReviewState.submission_id == submission_id, ReviewState.team_id == team_id
            )
        ).scalar_one_or_none()
        if row is None or row.state not in ("waiting_on_submitter", "on_hold_tfl"):
            continue
        _recorded_action(db, row, "in_progress", SUBMITTER_ID)
        notifications.notify(
            db,
            recipient=f"reviewer:{team_id}",
            kind="clarification_answered",
            submission_id=submission_id,
            team_id=team_id,
            title="The submitter answered your clarification",
            body=str(clar.answer_value or "")[:300],
            link=f"/review/{submission_id}",
        )


def announce_dispatch(db: DBSession, submission_id: str) -> int:
    """REV-01: every activated team is notified the moment it is activated.

    Called from the submitter's dispatch step. Returns how many were told, so
    dispatch can record it rather than assume it.
    """
    activations = list(
        db.execute(
            select(models.TeamActivation).where(models.TeamActivation.submission_id == submission_id)
        ).scalars()
    )
    for act in activations:
        _ensure_state(db, submission_id, act)
        informed = (act.engagement or "approver") == "informed"
        cfg = team_config.for_team(act.team_id)
        if informed:
            body = "Your team is informed on this request — no decision is needed from you."
        elif cfg.routingModel == "assignee":
            # REV-02: a designated assignee is notified FIRST and may reassign
            # within the team.
            body = (
                f"Assigned to you as {act.team_name or act.team_id}'s designated approver. "
                f"SLA {round((act.sla_hours or 0) / 24)} days — reassign within your team if needed."
            )
        else:
            body = (
                f"Sent to the whole {act.team_name or act.team_id} group — "
                f"any member may act. SLA {round((act.sla_hours or 0) / 24)} days."
            )
        for recipient in team_config.recipients(act.team_id):
            # The single demo reviewer receives one portfolio assignment
            # below, not one duplicate notification per routed team.
            if demo_auto_assignment.suppresses_team_notification(recipient):
                continue
            notifications.notify(
                db,
                recipient=recipient,
                kind="team_activated",
                submission_id=submission_id,
                team_id=act.team_id,
                title="A new request needs your team",
                body=body,
                link=f"/review/{submission_id}",
            )

    # DEMO AUTO-ASSIGNMENT ADAPTER — removable; see demo_auto_assignment.py.
    demo_auto_assignment.link_dispatched_request(
        db, submission_id, activations, _ensure_state
    )
    return len(activations)


# ---------------------------------------------------------------------------
# Remediation (REV-10 / SUB-17)
# ---------------------------------------------------------------------------


def rejection_summary(db: DBSession, submission_id: str) -> dict:
    """What the submitter has to fix, and who is waiting.

    Read by the submitter's own screen, which is why it lives here: the
    reasons are the reviewer flow's data and there should be exactly one
    place that knows what a rejection means.
    """
    rows = list(
        db.execute(select(ReviewState).where(ReviewState.submission_id == submission_id)).scalars()
    )
    rejected = [r for r in rows if r.state == "decided" and r.decision == "rejected"]
    approved = [r for r in rows if r.state == "decided" and r.decision == "approved"]
    return {
        "submissionId": submission_id,
        "canResubmit": bool(rejected),
        "rejectedBy": [
            {
                "teamId": r.team_id,
                "teamName": _team_meta(r.team_id)["teamName"],
                "reason": r.decision_reason,
                "reasonLabel": states.REJECTION_REASONS.get(r.decision_reason or ""),
                "note": r.decision_note,
                "decidedAt": r.decided_at,
                "rejectionCount": r.rejection_count,
            }
            for r in rejected
        ],
        # Named explicitly so a submitter can see that fixing one team's
        # objection does not put them back to the start.
        "alreadyApproved": [
            {"teamId": r.team_id, "teamName": _team_meta(r.team_id)["teamName"]} for r in approved
        ],
        "outstanding": len([r for r in rows if r.state != "decided" and r.clock_applies]),
    }


def resubmit(db: DBSession, submission_id: str, account: Account, note: str = "") -> dict:
    """The submitter returns a corrected request (SUB-17, REV-10).

    Only the REJECTING teams look again. Teams that already approved are not
    asked to repeat their review and their decisions stand — the spec is
    explicit, and re-opening them would be the single fastest way to make a
    remediation loop unusable.

    A re-opened team resumes with the BALANCE of its allowance, not a fresh
    one: `paused_seconds` already holds everything it did not hold the
    request for, and clearing `stopped_at` simply lets the same clock run on.
    Five days before rejecting and three after the fix is eight of ten used.
    """
    submission = db.get(models.Submission, submission_id)
    if submission is None:
        raise schemas.ApiException(404, "NOT_FOUND", f"Request {submission_id} does not exist.")

    rows = list(
        db.execute(select(ReviewState).where(ReviewState.submission_id == submission_id)).scalars()
    )
    rejected = [r for r in rows if r.state == "decided" and r.decision == "rejected"]
    if not rejected:
        raise schemas.ApiException(
            409, "NOTHING_TO_RESUBMIT", "No team has rejected this request."
        )

    for row in rejected:
        # The remediation window counted against the SUBMITTER, so it is
        # added to the team's pause totals before the clock restarts. Without
        # this the team would silently absorb the time the submitter took.
        if row.decided_at:
            row.paused_seconds = (row.paused_seconds or 0.0) + states.business_seconds_between(
                row.decided_at, states.now()
            )
            row.paused_calendar_seconds = (row.paused_calendar_seconds or 0.0) + (
                states.now() - row.decided_at
            ).total_seconds()

        _recorded_action(db, row, "in_progress", account.actorId)
        # The decision itself stays on the record — "earlier decisions stay on
        # the record" — but is cleared from the LIVE fields so the team is
        # genuinely undecided again. `rejection_count` deliberately survives.
        row.decision = None
        row.decision_reason = None
        row.decision_note = None
        row.decided_at = None
        # Whoever rejected it should get first refusal on looking again.
        notifications.notify(
            db,
            recipient=f"reviewer:{row.team_id}",
            kind="request_resubmitted",
            submission_id=submission_id,
            team_id=row.team_id,
            title="A request you rejected has been corrected",
            body=note.strip()
            or "The submitter has addressed what you raised and returned it for another look.",
            link=f"/review/{submission_id}",
        )

    records.write_audit(
        db,
        submission_id,
        account.actorId,
        "REQUEST_RESUBMITTED",
        details={"teams": [r.team_id for r in rejected], "note": note},
    )
    db.commit()
    return rejection_summary(db, submission_id)
