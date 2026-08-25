"""
Clearing the board between demo runs.

Two scopes, because they answer two different questions:

  * `reviews` — throw away every decision, clock and notification, but keep the
    submissions and their dispatches. Run the same request through review
    again without spending twenty minutes re-answering the interview.

  * `submissions` — throw away everything a submitter ever raised. Necessarily
    takes the reviews with it: a ReviewState whose submission no longer exists
    is a row nothing can render.

There is no "reviews only, keep notifications" variant and no soft delete.
A demo reset that half-works is worse than none — the failure mode is a stale
row surfacing mid-presentation, which is exactly what this exists to prevent.

The graph checkpointer is wiped alongside the tables. It is the actual source
of truth for every answer; clearing SQL rows and leaving checkpoints behind
would resurrect every submission on the next read.
"""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from sqlalchemy.orm import Session as DBSession

from govhub.engine import config, models
from govhub.engine.reviewer import models as reviewer_models
from govhub.engine.taskforce import models as taskforce_models

# Order matters: children before parents, so a FK-enforcing backend (Postgres
# in the deployed system) deletes cleanly rather than erroring halfway and
# leaving the board in a state no screen was designed for.
SUBMISSION_TABLES = [
    reviewer_models.Notification,
    reviewer_models.ReviewState,
    models.AuditEntry,
    models.Clarification,
    models.TeamRecord,
    # Task Force Lead's own tables (app/taskforce/models.py) -- added after
    # this reset predates the TFL build, all three FK submission_id with no
    # ON DELETE CASCADE, and SQLite here runs with foreign_keys off by
    # default (see app/database.py), so deleting Submission first would not
    # even error -- it would silently leave these pointing at a row that no
    # longer exists. That is precisely the "half-works reset" this module's
    # own docstring says is worse than none.
    taskforce_models.RequestHold,
    taskforce_models.Meeting,
    taskforce_models.TaskForceAssignment,
    models.Ticket,
    models.TeamActivation,
    models.Answer,
    models.Document,
    models.Submission,
]

REVIEW_TABLES = [
    reviewer_models.Notification,
    reviewer_models.ReviewState,
    # Clarifications are review data too. Leaving them behind produced a
    # request whose review said "not started" while an unanswered question was
    # still pausing its clock and still showing on the submitter's screen —
    # a state no screen was written for, and one you could only get out of by
    # answering a question nobody had asked in this round.
    models.Clarification,
]


def _wipe(db: DBSession, tables: list) -> dict[str, int]:
    counts: dict[str, int] = {}
    for model in tables:
        n = db.query(model).delete(synchronize_session=False)
        counts[model.__tablename__] = n
    db.commit()
    return counts


def _clear_checkpoints() -> int:
    """Drop every LangGraph thread.

    Deletes rows rather than the file: the checkpointer holds an open
    connection for the life of the process, and unlinking the file underneath
    it leaves the running app writing to an inode nothing can read.
    """
    path = Path(config.GRAPH_DB_PATH)
    if not path.exists():
        return 0
    conn = sqlite3.connect(str(path))
    try:
        names = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        total = 0
        for name in names:
            if name.startswith("sqlite_"):
                continue
            total += conn.execute(f"DELETE FROM {name}").rowcount
        conn.commit()
        return total
    finally:
        conn.close()


def _clear_uploads() -> int:
    """Remove stored files. Their rows are gone, so they are unreachable
    bytes — and on a laptop running demos they are the thing that fills the
    disk.

    Uploads are stored one DIRECTORY per submission, not as flat files. An
    earlier version only unlinked top-level files, which meant it matched
    nothing at all and left every uploaded document on disk — a cleanup that
    reported success while freeing zero bytes.
    """
    directory = Path(config.UPLOAD_DIR)
    if not directory.exists():
        return 0
    removed = 0
    for child in directory.iterdir():
        if child.is_file():
            child.unlink()
            removed += 1
        elif child.is_dir():
            removed += sum(1 for f in child.rglob("*") if f.is_file())
            shutil.rmtree(child, ignore_errors=True)
    return removed


def reset_reviews(db: DBSession) -> dict:
    """Every review starts over; every submission survives.

    Deliberately does NOT touch `TeamRecord`. Those rows carry `sla_start_at`,
    which is the dispatch instant — re-running a review against the original
    clock start is the point, and re-deriving it would quietly hand every team
    a fresh allowance.
    """
    counts = _wipe(db, REVIEW_TABLES)
    return {"scope": "reviews", "deleted": counts}


def reset_submissions(db: DBSession) -> dict:
    """Everything a submitter raised, and therefore everything downstream."""
    counts = _wipe(db, SUBMISSION_TABLES)
    counts["graph_checkpoints"] = _clear_checkpoints()
    counts["uploaded_files"] = _clear_uploads()
    return {"scope": "submissions", "deleted": counts}


def summary(db: DBSession) -> dict:
    """What a reset would remove, so the confirm dialog can say it rather than
    ask someone to take it on faith."""
    submissions = db.query(models.Submission).count()
    return {
        "submissions": submissions,
        "dispatched": db.query(models.Ticket).count(),
        "answers": db.query(models.Answer).count(),
        "documents": db.query(models.Document).count(),
        # TeamRecord, not ReviewState. A ReviewState row is created the first
        # time somebody OPENS a request, so counting those told a reviewer
        # there were "0 reviews" while thirteen teams sat waiting on two
        # dispatched requests — the dialog reported on who had looked, not on
        # what existed. TeamRecord is written at dispatch, one per team, and
        # is the thing a queue is actually built from.
        "reviews": db.query(models.TeamRecord).count(),
        # What a review reset actually changes: work already begun.
        "started": db.query(reviewer_models.ReviewState)
        .filter(reviewer_models.ReviewState.state != "not_started")
        .count(),
        "decisions": db.query(reviewer_models.ReviewState)
        .filter(reviewer_models.ReviewState.state == "decided")
        .count(),
        "clarifications": db.query(models.Clarification).count(),
        "notifications": db.query(reviewer_models.Notification).count(),
        "taskforceAssignments": db.query(taskforce_models.TaskForceAssignment).count(),
    }
