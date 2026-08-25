"""`_default_admin_questions` is the one seam all three call sites share: the
team card's initial list, a brand-new team's starting questionnaire, and the
version-1 baseline written the first time a team is ever saved. Fixing it
there fixes Administration's real governance questions everywhere at once.

Unit-tested directly against the method rather than through a mocked Service,
because the payload builder pulls in SLA/version/people machinery this change
does not touch — that indirection would test the mock, not the sourcing rule.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import govhub.workspace.services.governance_source as gts
from govhub.workspace.services.admin import GovHubService


def _service(find_return=()):
    svc = GovHubService.__new__(GovHubService)  # no DB needed for this seam
    svc.table = MagicMock()
    svc.table.find.return_value = list(find_return)
    return svc


def test_a_team_in_the_workbook_catalog_gets_the_real_questions():
    svc = _service()
    got = svc._default_admin_questions("TEAM-AIPO")
    assert got == gts.governance_team_questions("TEAM-AIPO")
    assert len(got) > 0
    svc.table.find.assert_not_called(), "the real source answered; TEAM_ANSWER must not be read"


def test_a_team_not_in_the_workbook_catalog_still_falls_back_to_derived_answers():
    svc = _service(find_return=[
        {"team_id": "TEAM-ADHOC", "question_code": "Q1", "question_text": "Historical question"},
    ])
    got = svc._default_admin_questions("TEAM-ADHOC")
    assert got == [{"id": "Q1", "text": "Historical question"}]


def test_a_real_team_the_workbook_gave_zero_questions_shows_empty_not_guessed_history():
    # Confirms `[]` from the bridge is respected rather than treated as "try
    # the fallback" — a real team with no team-specific questions must not
    # start showing whatever stray TEAM_ANSWER rows happen to exist for it.
    # TEAM-RAI is a real, mapped team the workbook gave no team-specific
    # questions to (verified: `governance_team_questions("TEAM-RAI") == []`).
    empty_admin_id = "TEAM-RAI"
    assert gts.governance_team_questions(empty_admin_id) == [], (
        "fixture assumption broke — pick another zero-question mapped team"
    )
    svc = _service(find_return=[{"team_id": empty_admin_id, "question_code": "Q1", "question_text": "should not appear"}])
    assert svc._default_admin_questions(empty_admin_id) == []
