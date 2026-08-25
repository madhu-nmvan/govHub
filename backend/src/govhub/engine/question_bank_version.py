"""Identity and change detection for the published question bank.

WHY THIS EXISTS. `config.RULESET_VERSION` was the string "local-seed-v1",
with a comment saying it stands in for the Admin flow's published, versioned
rule set. That placeholder cannot answer the two questions this product
actually needs answered:

  * which wording did THIS submission's answers get filed against?
  * who needs to be told a question they own has moved?

A version is therefore DERIVED FROM CONTENT rather than assigned. Publish the
same bank twice and you get the same id; change one character of one question
and you get a different one. That makes a version immutable by construction —
there is no way to edit a version in place, because editing produces a
different version — which is what lets a submission pin to one and lets every
layer cache on it forever.

The intake bank and the team questions are hashed TOGETHER, deliberately.
Routing rules reference question ids; a version that captured the questions
but not the rules could publish a bank whose rules point at a question that no
longer exists, and strand a request mid-flight.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable


def _canonical(value: Any) -> str:
    """Key-order-independent JSON, so a reordered file is not a new version."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def version_id(teams: list[dict], intake_bank: list[dict]) -> str:
    """The content address of one published bank.

    Short on purpose: it lands in an audit row and in a notification body, and
    a 64-character digest there is noise. 10 hex characters over this corpus
    is far more collision headroom than a governance catalogue will ever use.
    """
    digest = hashlib.sha256(_canonical([teams, intake_bank]).encode("utf-8")).hexdigest()
    return f"qb-{digest[:10]}"


@dataclass
class TeamChange:
    """What moved for ONE governance team, in that team's own terms."""

    team_id: str
    team_name: str = ""
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def summary(self) -> str:
        """One sentence for the notification body.

        "reworded" rather than "changed": from the reviewer's side the question
        is the same question, asked differently, and that distinction decides
        whether they need to re-read anything.
        """
        parts = []
        if self.added:
            parts.append(f"{len(self.added)} added")
        if self.changed:
            parts.append(f"{len(self.changed)} reworded")
        if self.removed:
            parts.append(f"{len(self.removed)} removed")
        return ", ".join(parts)


def _questions_of(team: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for q in team.get("questions") or []:
        qid = q.get("questionId")
        if qid:
            # Hash the whole question, not just its text: options, type and
            # help text all change what is being asked.
            out[qid] = _canonical({k: v for k, v in q.items() if k != "questionId"})
    return out


def _by_id(teams: Iterable[dict]) -> dict[str, dict]:
    return {t["teamId"]: t for t in teams if t.get("teamId")}


def changes_by_team(before: list[dict], after: list[dict]) -> dict[str, TeamChange]:
    """Per-team change set between two banks.

    Only teams that actually moved are returned, so a publish that edits one
    team's questionnaire does not notify twenty-two other teams about nothing.
    A team notified about noise stops reading the notifications that matter.
    """
    old, new = _by_id(before), _by_id(after)
    out: dict[str, TeamChange] = {}

    for team_id, team in new.items():
        old_qs = _questions_of(old.get(team_id, {}))
        new_qs = _questions_of(team)
        change = TeamChange(
            team_id=team_id,
            team_name=team.get("teamName") or team_id,
            added=sorted(set(new_qs) - set(old_qs)),
            removed=sorted(set(old_qs) - set(new_qs)),
            changed=sorted(q for q in set(new_qs) & set(old_qs) if new_qs[q] != old_qs[q]),
        )
        if not change.is_empty():
            out[team_id] = change

    # A team deleted from the catalogue still owns answers already on record,
    # so its removal is a change its reviewers should see.
    for team_id, team in old.items():
        if team_id not in new:
            out[team_id] = TeamChange(
                team_id=team_id,
                team_name=team.get("teamName") or team_id,
                removed=sorted(_questions_of(team)),
            )
    return out
