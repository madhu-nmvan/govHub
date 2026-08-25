"""The versioned question bank: identity, per-team change detection.

Written before the implementation. Everything here is pure — a version id is
derived from content and a diff is computed from two banks — so the logic that
decides WHO gets told a question changed is testable without a database or a
model call.
"""
from __future__ import annotations

from govhub.engine import question_bank_version as qbv


def _team(team_id="privacy", questions=(("q1", "First?"), ("q2", "Second?"))):
    return {"teamId": team_id, "teamName": team_id.title(),
            "questions": [{"questionId": q, "text": t} for q, t in questions]}


# ----------------------------------------------------------------- identity

def test_version_id_is_derived_from_content_not_assigned():
    a = qbv.version_id([_team()], [{"questionId": "GI.1", "text": "Why?"}])
    b = qbv.version_id([_team()], [{"questionId": "GI.1", "text": "Why?"}])
    assert a == b, "identical content must produce the identical version"


def test_changing_one_question_changes_the_version():
    before = qbv.version_id([_team()], [])
    after = qbv.version_id([_team(questions=(("q1", "First?"), ("q2", "CHANGED")))], [])
    assert before != after


def test_changing_the_intake_bank_also_changes_the_version():
    before = qbv.version_id([_team()], [{"questionId": "GI.1", "text": "Why?"}])
    after = qbv.version_id([_team()], [{"questionId": "GI.1", "text": "Why now?"}])
    assert before != after, "routing questions are part of the same artifact"


def test_version_id_is_stable_under_key_order():
    t1 = {"teamId": "privacy", "teamName": "Privacy", "questions": [{"questionId": "q1", "text": "A"}]}
    t2 = {"questions": [{"text": "A", "questionId": "q1"}], "teamName": "Privacy", "teamId": "privacy"}
    assert qbv.version_id([t1], []) == qbv.version_id([t2], [])


def test_version_id_is_short_enough_to_read_in_an_audit_row():
    v = qbv.version_id([_team()], [])
    assert v.startswith("qb-") and len(v) <= 16


# ------------------------------------------------------- per-team change set

def test_a_changed_question_is_attributed_to_its_own_team_only():
    before = [_team("privacy"), _team("security")]
    after = [_team("privacy", (("q1", "First?"), ("q2", "REWORDED"))), _team("security")]
    changes = qbv.changes_by_team(before, after)
    assert set(changes) == {"privacy"}
    assert changes["privacy"].changed == ["q2"]


def test_added_and_removed_questions_are_reported_separately():
    before = [_team("privacy", (("q1", "A"), ("q2", "B")))]
    after = [_team("privacy", (("q1", "A"), ("q3", "C")))]
    changes = qbv.changes_by_team(before, after)
    assert changes["privacy"].added == ["q3"]
    assert changes["privacy"].removed == ["q2"]
    assert changes["privacy"].changed == []


def test_a_brand_new_team_reports_all_its_questions_as_added():
    changes = qbv.changes_by_team([], [_team("privacy")])
    assert changes["privacy"].added == ["q1", "q2"]


def test_a_team_whose_questions_did_not_move_is_not_notified():
    same = [_team("privacy"), _team("security")]
    assert qbv.changes_by_team(same, same) == {}


def test_publishing_identical_content_is_not_a_change():
    assert qbv.changes_by_team([_team()], [_team()]) == {}


def test_change_summary_reads_as_a_sentence_a_reviewer_can_act_on():
    before = [_team("privacy", (("q1", "A"), ("q2", "B")))]
    after = [_team("privacy", (("q1", "A"), ("q2", "B EDITED"), ("q4", "D")))]
    summary = qbv.changes_by_team(before, after)["privacy"].summary()
    assert "1 added" in summary and "1 reworded" in summary
