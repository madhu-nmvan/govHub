"""The governance team catalogue — one reader for one file.

`engine/seed/teams.json` decides what a submitter is asked, which teams a
request routes to, and what a reviewer sees. Both services need it, and before
this module each reached it differently: the engine imported the seed as its
own package data, while the workspace built an absolute filesystem path across
the repo into the engine's source tree. That path silently pointed at nothing
the moment the engine package moved, and took the whole admin workspace down
with a 500 while every test stayed green, because no test read it.

The file itself stays where it is — it is the engine's seed data and the engine
owns it. What is shared is the reading of it, so that is what lives here.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from govhub.core.paths import PACKAGE_ROOT

TEAMS_PATH = PACKAGE_ROOT / "engine" / "seed" / "teams.json"


@lru_cache(maxsize=1)
def all_teams() -> tuple[dict[str, Any], ...]:
    """Every team, in file order. A tuple because it is cached and shared."""
    return tuple(json.loads(TEAMS_PATH.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def by_team_id() -> dict[str, dict[str, Any]]:
    return {t["teamId"]: t for t in all_teams()}


@lru_cache(maxsize=1)
def by_source_tab() -> dict[str, dict[str, Any]]:
    """Keyed by the workbook sheet tab both sides were transcribed from.

    This is the join between the admin service's own team ids (TEAM-AIPO) and
    the engine's (ai_program_office): neither derives from the other, but both
    were written down from the same workbook tab.
    """
    return {t["sourceTab"]: t for t in all_teams() if t.get("sourceTab")}


def questions_for_source_tab(source_tab: str) -> list[dict[str, str]] | None:
    """Questions for a workbook tab, or None if the tab is not in the catalogue.

    The None/[] distinction is load-bearing for the admin workspace: None means
    "this team was never in the workbook at all", while [] means "a real team
    that the workbook gives no team-specific questions". Collapsing them makes
    an empty questionnaire indistinguishable from an unknown team, and the
    caller falls back to guessing one from stray answer history.
    """
    team = by_source_tab().get(source_tab)
    return None if team is None else (team.get("questions") or [])


def display_name(team_id: str) -> str | None:
    team = by_team_id().get(team_id)
    return team.get("teamName") if team else None
