"""Bridging Administration's team ids to the engine's real question catalogue.

Administration's own catalogue is derived from `TEAM_ANSWER` history — two
fields, {id, text}, reconstructed from whatever happened to have an answer on
record. That is not the catalogue that decides what a submitter is asked or a
reviewer sees; `backend/src/govhub/engine/seed/teams.json` is. These tests are for the
bridge that lets Administration show THAT list.

The two services use different team ids entirely — `ai_program_office` here,
`TEAM-AIPO` there — with no shared key. The bridge is `TEAM_CATALOG`'s source
sheet-tab name, which both sides were independently transcribed from, so it is
a real correspondence rather than an invented one.
"""
from __future__ import annotations

import govhub.workspace.services.governance_source as gts
from govhub.core.paths import PACKAGE_ROOT

# Resolved from the package, not from this file's position in the tree:
# the previous repo-relative chain broke the moment these tests moved.
ENGINE_TEAMS = PACKAGE_ROOT / "engine" / "seed" / "teams.json"


def test_a_mapped_admin_team_returns_the_real_engine_questions():
    questions = gts.governance_team_questions("TEAM-AIPO")
    assert questions is not None
    assert len(questions) > 0
    assert all({"id", "text"} <= set(q) for q in questions)


def test_the_ids_and_text_match_the_engine_catalogue_verbatim():
    import json
    from pathlib import Path

    engine = json.loads((ENGINE_TEAMS).read_text())
    team = next(t for t in engine if t["teamId"] == "ai_program_office")

    questions = gts.governance_team_questions("TEAM-AIPO")
    got = {q["id"]: q["text"] for q in questions}
    want = {q["questionId"]: q["text"] for q in team["questions"]}
    assert got == want


def test_every_engine_team_is_reachable_through_at_least_one_admin_id():
    # The direction that is actually guaranteed: 23/23 engine teams have a
    # TEAM_CATALOG row pointing at their sourceTab. The REVERSE does not
    # hold — TEAM_CATALOG lists ~34 workbook tabs (Legal-IP, EDAARB,
    # SecESA-Cloud, SecIAM among them) and the engine only carries 23 of
    # them, so some admin ids legitimately return None. That is real
    # information — those governance areas were never transcribed into the
    # engine's routing catalogue — not a bug in the bridge.
    import json
    from pathlib import Path

    engine = json.loads((ENGINE_TEAMS).read_text())
    catalog_tabs = {tab for _, _, tab, _ in gts.TEAM_CATALOG}
    for team in engine:
        assert team.get("sourceTab") in catalog_tabs, (
            f"{team['teamId']} (tab {team.get('sourceTab')!r}) has no TEAM_CATALOG row at all"
        )


def test_a_workbook_tab_the_engine_never_transcribed_returns_none_not_a_crash():
    # Legal-IP is a real TEAM_CATALOG entry with no matching engine team.
    assert gts.governance_team_questions("TEAM-LEGAL-IP") is None


def test_two_admin_subteams_sharing_one_workbook_tab_both_resolve():
    # TEAM-FGS and TEAM-NGS are distinct admin teams that were both
    # transcribed from the single "FGS-FEP-WellPoint" tab.
    fgs = gts.governance_team_questions("TEAM-FGS")
    ngs = gts.governance_team_questions("TEAM-NGS")
    assert fgs is not None and ngs is not None
    assert fgs == ngs


def test_an_admin_team_not_in_the_workbook_catalog_returns_none():
    # e.g. a team created ad hoc from the Admin UI's "Add team", never
    # transcribed from the source workbook. The caller decides the fallback;
    # this bridge only ever returns a REAL answer or an honest "I don't know".
    assert gts.governance_team_questions("TEAM-DOES-NOT-EXIST") is None


def test_a_mapped_team_with_zero_engine_questions_returns_an_empty_list_not_none():
    # Distinguishes "this team is real but the workbook gave it no team-
    # specific questions" from "this id is not a real team at all" — the
    # caller's fallback logic needs to tell those apart.
    import json
    from pathlib import Path

    engine = json.loads((ENGINE_TEAMS).read_text())
    empty_team = next(t for t in engine if not t.get("questions"))
    admin_id = next(
        (aid for aid, _, tab, _ in gts.TEAM_CATALOG if tab == empty_team["sourceTab"]), None
    )
    assert admin_id, "fixture assumption: at least one empty-question team must be mapped"
    assert gts.governance_team_questions(admin_id) == []


# ------------------------------------------------------- engine team id lookup

def test_engine_team_id_resolves_for_a_mapped_admin_team():
    assert gts.engine_team_id("TEAM-AIPO") == "ai_program_office"


def test_engine_team_id_is_none_for_a_workbook_tab_the_engine_never_transcribed():
    assert gts.engine_team_id("TEAM-LEGAL-IP") is None


def test_engine_team_id_is_none_for_an_unknown_admin_id():
    assert gts.engine_team_id("TEAM-DOES-NOT-EXIST") is None
