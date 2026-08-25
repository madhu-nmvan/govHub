"""Removable demo adapter: assign every dispatched request to Demo Reviewer.

Why this exists
---------------
The real reviewer model is team-scoped: a reviewer sees work only when their
governance team was activated. This demo has one reviewer login, so without a
small adapter some valid requests would have nobody available to demonstrate
the review flow.

Removal boundary
----------------
This file owns every exception to team-scoped assignment. The normal reviewer
service calls four clearly labelled functions from it:

* ``queue_activations``
* ``selected_activation``
* ``suppresses_team_notification``
* ``link_dispatched_request``

To restore strict team-scoped behavior, remove those labelled adapter calls
from ``reviewer/service.py`` and delete this file. No database schema, graph,
routing rule, API contract, or frontend component depends on it.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import models
from govhub.engine.reviewer import accounts, notifications
from govhub.engine.reviewer.accounts import Account


DEMO_REVIEWER_ID = "reviewer:catalyst_lpac"


def is_demo_reviewer(account: Account) -> bool:
    return account.actorId == DEMO_REVIEWER_ID


def selected_activation(
    activations: list[models.TeamActivation], account: Account
) -> Optional[models.TeamActivation]:
    """Return the real activated team this account acts through.

    Normal accounts remain strictly team-scoped. Demo Reviewer prefers its
    own team when activated; otherwise it receives the first stable approver
    assignment (falling back to an informed team only when no approver exists).
    """
    if not activations or not account.teamId:
        return None
    own = next((item for item in activations if item.team_id == account.teamId), None)
    if own is not None or not is_demo_reviewer(account):
        return own
    ordered = sorted(activations, key=lambda item: item.team_id)
    return next(
        (item for item in ordered if (item.engagement or "approver") == "approver"),
        ordered[0],
    )


def queue_activations(db: DBSession, account: Account) -> list[models.TeamActivation]:
    """One assignment per request for Demo Reviewer; normal team scope otherwise."""
    if not account.teamId:
        return []
    if not is_demo_reviewer(account):
        return list(
            db.execute(
                select(models.TeamActivation).where(models.TeamActivation.team_id == account.teamId)
            ).scalars()
        )

    grouped: dict[str, list[models.TeamActivation]] = {}
    for activation in db.execute(select(models.TeamActivation)).scalars():
        grouped.setdefault(activation.submission_id, []).append(activation)
    return [
        assignment
        for request_activations in grouped.values()
        if (assignment := selected_activation(request_activations, account)) is not None
    ]


def suppresses_team_notification(recipient: str) -> bool:
    """Avoid a duplicate team notice; the adapter sends one portfolio notice."""
    return recipient == DEMO_REVIEWER_ID


def link_dispatched_request(
    db: DBSession,
    submission_id: str,
    activations: list[models.TeamActivation],
    ensure_state: Callable[[DBSession, str, models.TeamActivation], Any],
) -> None:
    """Persist ownership and one notification at the dispatch boundary."""
    demo_reviewer = accounts.resolve(DEMO_REVIEWER_ID)
    assignment = selected_activation(activations, demo_reviewer)
    if assignment is None:
        return

    row = ensure_state(db, submission_id, assignment)
    # Linking is automatic, but review state remains not_started until the
    # reviewer explicitly begins work.
    row.claimed_by = DEMO_REVIEWER_ID
    notifications.notify(
        db,
        recipient=DEMO_REVIEWER_ID,
        kind="team_activated",
        submission_id=submission_id,
        team_id=assignment.team_id,
        title="A new request was assigned to you",
        body=(
            f"Automatically assigned through {assignment.team_name or assignment.team_id}. "
            f"SLA {round((assignment.sla_hours or 0) / 24)} days."
        ),
        link=f"/review/{submission_id}",
    )
