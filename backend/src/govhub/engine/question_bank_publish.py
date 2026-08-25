"""Publishing a question bank version, and telling the teams it affects.

A publish does three things and nothing else:

  1. mints the content-derived version id (app/question_bank_version.py),
  2. records it — but only if the content actually moved,
  3. notifies each governance team whose OWN questions changed, or whose
     activation depends on a routing question that changed.

The notification rule is the part worth being strict about. Twenty-three teams
share this catalogue; a publish that edits one questionnaire and rings twenty-
three bells teaches everyone to ignore the bell, and then the one that mattered
is missed too. So a team hears about a publish only when something it owns, or
something that decides whether it is involved at all, has moved.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session as DBSession

from govhub.engine import routing_engine
from govhub.engine.models import QuestionBankVersion
from govhub.engine.question_bank_version import TeamChange, changes_by_team, version_id
from govhub.engine.reviewer import notifications

# Notifications hang off a submission, and a bank publish belongs to no single
# one. The column is a plain string rather than a foreign key, so a sentinel
# addresses the catalogue itself without a schema change or a fake submission.
CATALOGUE_SCOPE = "catalogue"


@dataclass
class PublishResult:
    version_id: str
    created: bool
    notified: list[str] = field(default_factory=list)
    changes: dict[str, TeamChange] = field(default_factory=dict)


def published_version(db: DBSession) -> str | None:
    row = _latest(db)
    return row.version_id if row else None


def version_count(db: DBSession) -> int:
    return db.query(QuestionBankVersion).count()


def _latest(db: DBSession) -> QuestionBankVersion | None:
    return (
        db.query(QuestionBankVersion)
        .order_by(QuestionBankVersion.published_at.desc(), QuestionBankVersion.rowid.desc())
        .first()
    )


def published_bank(db: DBSession) -> dict | None:
    """The bank of the last published version, exactly as it was released.

    None before anything has been published, which is a real state and not an
    error: a fresh database has no baseline to diff against.
    """
    row = _latest(db)
    if not row or not row.payload_json:
        return None
    try:
        return json.loads(row.payload_json)
    except (TypeError, ValueError):
        return None


def _routing_fields(teams: list[dict]) -> dict[str, set[str]]:
    """Which intake question ids each team's activation rules depend on.

    A routing question belongs to no team's questionnaire, so a change to one
    cannot be attributed by ownership. It is attributed by DEPENDENCE instead:
    the teams told are the ones whose involvement that question decides.
    """
    out: dict[str, set[str]] = {}
    for team in teams:
        # Reuses the routing engine's own walker rather than re-deriving the
        # grammar. Conditions live under `allOf`, not at the top of a rule; a
        # parser that read rule["field"] found nothing on real data and
        # notified nobody. One walker, one place to change.
        fields = routing_engine._routing_fields([team])
        if fields:
            out[team["teamId"]] = fields
    return out


def _changed_intake_ids(before: list[dict], after: list[dict]) -> set[str]:
    from govhub.engine.question_bank_version import _canonical

    def index(bank: list[dict]) -> dict[str, str]:
        return {q["questionId"]: _canonical({k: v for k, v in q.items() if k != "questionId"})
                for q in bank if q.get("questionId")}

    old, new = index(before), index(after)
    return {q for q in set(old) | set(new) if old.get(q) != new.get(q)}


def publish(
    db: DBSession,
    *,
    teams: list[dict],
    intake_bank: list[dict],
    previous_teams: list[dict] | None = None,
    previous_intake: list[dict] | None = None,
    actor: str = "admin",
) -> PublishResult:
    """Record a version and notify. Idempotent on content."""
    # The baseline is what was last PUBLISHED. Callers may pass one explicitly
    # (the tests do, and a migration might), but the default has to be storage:
    # diffing against the running seed would, once Administration owns the
    # catalogue, compare a new publish to a file nobody edits and report every
    # admin change as no change at all.
    # Captured BEFORE the defaulting below, which fills these in.
    caller_supplied_baseline = previous_teams is not None or previous_intake is not None

    if previous_teams is None or previous_intake is None:
        stored = published_bank(db) or {}
        previous_teams = previous_teams if previous_teams is not None else stored.get("teams", [])
        previous_intake = previous_intake if previous_intake is not None else stored.get("intake", [])

    new_version = version_id(teams, intake_bank)
    if published_version(db) == new_version:
        # Same content, same id: nothing moved, so nothing is recorded and
        # nobody is told. Republishing must be a safe, boring no-op.
        return PublishResult(version_id=new_version, created=False)

    # First publish on a fresh database: there is no baseline, so nothing has
    # "changed". Announcing the whole catalogue as new on first boot is noise,
    # and noise is what makes people stop reading the notifications that count.
    # Only when there is genuinely nothing to compare against: no stored
    # version AND no baseline handed in. A caller that supplies one means it.
    initial = _latest(db) is None and not caller_supplied_baseline

    owned = {} if initial else changes_by_team(previous_teams, teams)
    routing_changed = set() if initial else _changed_intake_ids(previous_intake, intake_bank)
    depends = _routing_fields(teams)

    # A team can be affected by both at once; merge into one notice per team
    # rather than ringing the same bell twice.
    routing_hits: dict[str, set[str]] = {
        team_id: fields & routing_changed
        for team_id, fields in depends.items()
        if fields & routing_changed
    }

    db.add(QuestionBankVersion(
        version_id=new_version, actor=actor,
        team_count=len(teams), question_count=len(intake_bank),
        payload_json=json.dumps({"teams": teams, "intake": intake_bank},
                                sort_keys=True, separators=(",", ":")),
    ))

    names = {t["teamId"]: (t.get("teamName") or t["teamId"]) for t in teams}
    notified: list[str] = []
    for team_id in sorted(set(owned) | set(routing_hits)):
        parts = []
        if team_id in owned:
            parts.append(f"Your questionnaire changed: {owned[team_id].summary()}.")
        if team_id in routing_hits:
            n = len(routing_hits[team_id])
            parts.append(
                f"{n} routing question{'s' if n != 1 else ''} that decide{'' if n != 1 else 's'} "
                "whether your team is involved also changed."
            )
        parts.append("Requests already in flight keep the wording they were answered against.")
        notifications.notify(
            db,
            recipient=f"reviewer:{team_id}",
            kind="question_bank_updated",
            submission_id=CATALOGUE_SCOPE,
            team_id=team_id,
            title=f"Governance questions updated ({new_version})",
            body=" ".join(parts),
            link="/home",
        )
        notified.append(team_id)

    return PublishResult(version_id=new_version, created=True, notified=notified, changes=owned)
