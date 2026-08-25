"""
Notifications. One writer, so every event that should reach someone does,
in the same shape.

In the deployed system this is email or Teams through each team's configured
routing model (REV-02: a designated approver is notified first and may
reassign; otherwise the whole assignment group is notified and any one may
act). Here it is a row and a bell — the same event, the same recipients,
delivered where a demo can show it. Swapping the transport is one function.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine.reviewer.models import Notification


def notify(
    db: DBSession,
    *,
    recipient: str,
    kind: str,
    submission_id: str,
    title: str,
    body: str = "",
    link: str = "",
    team_id: Optional[str] = None,
) -> Notification:
    row = Notification(
        recipient=recipient,
        kind=kind,
        submission_id=submission_id,
        team_id=team_id,
        title=title,
        body=body,
        link=link,
    )
    db.add(row)
    return row


def inbox(db: DBSession, recipient: str, limit: int = 50) -> list[Notification]:
    return list(
        db.execute(
            select(Notification)
            .where(Notification.recipient == recipient)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        ).scalars()
    )


def unread_count(db: DBSession, recipient: str) -> int:
    return len(
        [n for n in inbox(db, recipient, limit=200) if n.read_at is None]
    )


def mark_read(db: DBSession, recipient: str, notification_ids: Optional[list[str]] = None) -> int:
    """Marks read. Scoped to the recipient so a client cannot clear someone
    else's bell by guessing ids."""
    from govhub.engine.models import now_utc

    rows = [n for n in inbox(db, recipient, limit=200) if n.read_at is None]
    if notification_ids is not None:
        wanted = set(notification_ids)
        rows = [n for n in rows if n.id in wanted]
    for n in rows:
        n.read_at = now_utc()
    return len(rows)
