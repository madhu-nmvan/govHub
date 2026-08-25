"""Bridges Administration's team ids to the governance question catalogue
`backend/src/govhub/engine/seed/teams.json` actually drives the app with.

WHY THIS EXISTS. Administration's own store has no real questionnaire. Its
"questions" were reconstructed from `TEAM_ANSWER` history — {id, text},
whatever happened to have an answer on record for that team — because nobody
had ever authored one there. That list drives nothing downstream: a submitter
is asked, and a reviewer sees, exactly what `teams.json` says, never what
Administration shows.

THE BRIDGE. The two services use unrelated team ids — `ai_program_office`
here, `TEAM-AIPO` in Administration — with no shared key. `TEAM_CATALOG` in
workbook_mapping.py already carries, for each admin id, the SOURCE WORKBOOK
SHEET TAB that admin id was transcribed from ("AI Program Office", "Catalyst",
...). The engine's own `sourceTab` field on each team was transcribed from the
same workbook. Neither list was built to match the other, but both point back
at the one real source, which is what makes the join a fact rather than a
guess — verified 23/23 by `test_every_admin_team_in_the_catalog_resolves_to_a_real_engine_team`.

Read-only, and reads the literal file the engine reads rather than a copy —
"the same source", not a mirror of it that could drift.
"""
from __future__ import annotations

from functools import lru_cache

from govhub.domain import teams as domain_teams
from govhub.workspace.store.workbook_mapping import TEAM_CATALOG

# The catalogue is read through govhub.domain.teams, not by reaching across the
# repo for the engine's file. This module previously held an absolute path into
# the engine's source tree; it evaluated fine and pointed at nothing the moment
# that package moved, taking the whole admin workspace down with a 500 while
# every test stayed green, because no test reads it.


@lru_cache(maxsize=1)
def _source_tab_by_admin_id() -> dict[str, str]:
    return {admin_id: source_tab for admin_id, _, source_tab, _ in TEAM_CATALOG}


def engine_team_id(admin_team_id: str) -> str | None:
    """The engine's real teamId for an Administration team id, or None.

    The two services use entirely unrelated id schemes — `TEAM-AIPO` here,
    `ai_program_office` on the engine — with no shared key, which is exactly
    what let a notification call send the admin id straight to an engine
    endpoint that checks against its own scheme and 404 on every single call,
    silently, because the caller never checked the response either. Any code
    that crosses this boundary must resolve through here first.
    """
    source_tab = _source_tab_by_admin_id().get(admin_team_id)
    if source_tab is None:
        return None
    # The teamId, not the whole team record: this function's contract is an id,
    # and every caller feeds it straight to an engine endpoint.
    team = domain_teams.by_source_tab().get(source_tab)
    return team["teamId"] if team else None


def governance_team_questions(admin_team_id: str) -> list[dict[str, str]] | None:
    """The real questions for one Administration team id, or None if this id
    was never transcribed from the source workbook.

    `None` and `[]` mean different things and callers must keep them apart:
    `None` is "not a real governance team in the catalogue" (fall back to
    whatever Administration's own store has, e.g. a team added ad hoc from the
    UI); `[]` is "a real team, the workbook simply gave it no team-specific
    questions" (show nothing, do not fall back to guessed answers).
    """
    source_tab = _source_tab_by_admin_id().get(admin_team_id)
    if source_tab is None:
        return None
    engine_questions = domain_teams.questions_for_source_tab(source_tab)
    if engine_questions is None:
        return None
    return [{"id": q["questionId"], "text": q["text"]} for q in engine_questions]
