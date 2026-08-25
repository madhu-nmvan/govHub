"""Publishing a question bank: recording the version, telling the right teams.

The point of these tests is WHO gets told and WHAT they are told. A publish
that notifies every team about every change trains people to ignore the bell,
so "only the teams that actually moved" is a behaviour worth pinning down.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from govhub.engine import question_bank_publish as pub
from govhub.engine.reviewer import notifications
from govhub.engine.reviewer.models import Notification


@pytest.fixture()
def db():
    """A throwaway in-memory database per test.

    Deliberately not the app's shared session: publishing writes rows that
    every other test would then have to ignore, and an isolated database is
    the cheaper guarantee.
    """
    from govhub.engine.database import Base
    import govhub.engine.models  # noqa: F401  (register the tables)
    import govhub.engine.reviewer.models  # noqa: F401

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


def _team(team_id, questions):
    return {"teamId": team_id, "teamName": team_id.title(),
            "questions": [{"questionId": q, "text": t} for q, t in questions]}


BEFORE = [_team("privacy", [("q1", "A"), ("q2", "B")]), _team("security", [("s1", "S")])]
AFTER = [_team("privacy", [("q1", "A"), ("q2", "B EDITED"), ("q3", "C")]), _team("security", [("s1", "S")])]


def test_publishing_records_a_version_row(db):
    result = pub.publish(db, teams=AFTER, intake_bank=[], previous_teams=BEFORE, previous_intake=[])
    db.commit()
    assert result.version_id.startswith("qb-")
    assert pub.published_version(db) == result.version_id


def test_only_the_team_whose_questions_moved_is_notified(db):
    pub.publish(db, teams=AFTER, intake_bank=[], previous_teams=BEFORE, previous_intake=[])
    db.commit()
    rows = db.query(Notification).all()
    assert [r.recipient for r in rows] == ["reviewer:privacy"], "security did not change; must not be told"


def test_the_notification_says_what_changed_in_that_team_s_terms(db):
    pub.publish(db, teams=AFTER, intake_bank=[], previous_teams=BEFORE, previous_intake=[])
    db.commit()
    row = db.query(Notification).one()
    assert row.kind == "question_bank_updated"
    assert row.team_id == "privacy"
    assert "1 added" in row.body and "1 reworded" in row.body


def test_republishing_identical_content_notifies_nobody(db):
    pub.publish(db, teams=BEFORE, intake_bank=[], previous_teams=BEFORE, previous_intake=[])
    db.commit()
    assert db.query(Notification).count() == 0


def test_republishing_identical_content_does_not_mint_a_second_version(db):
    first = pub.publish(db, teams=BEFORE, intake_bank=[], previous_teams=[], previous_intake=[])
    db.commit()
    second = pub.publish(db, teams=BEFORE, intake_bank=[], previous_teams=BEFORE, previous_intake=[])
    db.commit()
    assert first.version_id == second.version_id
    assert pub.version_count(db) == 1, "an unchanged publish must not grow the history"


def test_an_intake_question_change_notifies_the_teams_that_question_routes_to(db):
    # Routing questions belong to no single team, so the teams a change
    # affects are the ones whose activation depends on it.
    before_intake = [{"questionId": "D.9", "text": "PHI involved?"}]
    after_intake = [{"questionId": "D.9", "text": "Is PHI involved at all?"}]
    teams = [{"teamId": "privacy", "teamName": "Privacy", "questions": [],
              "rules": [{"field": "D.9", "op": "eq", "value": True}]}]
    pub.publish(db, teams=teams, intake_bank=after_intake,
                previous_teams=teams, previous_intake=before_intake)
    db.commit()
    rows = db.query(Notification).all()
    assert [r.recipient for r in rows] == ["reviewer:privacy"]
    assert "routing" in rows[0].body.lower()


# --------------------------------------------------- the REAL rule shape

REAL_SHAPED_TEAM = {
    "teamId": "ai_program_office",
    "teamName": "AI Program Office",
    "questions": [],
    # Verbatim shape from app/seed/teams.json: conditions are nested under
    # `allOf`, never at the top of the rule. A parser that only reads
    # rule["field"] finds nothing and silently notifies nobody.
    "rules": [{
        "ruleId": "r_aipo_ai",
        "engagement": "approver",
        "allOf": [{"field": "request_type", "op": "exists"},
                  {"field": "AI.1", "op": "eq", "value": True}],
    }],
}


def test_routing_dependence_is_read_from_the_real_nested_rule_shape(db):
    before = [{"questionId": "AI.1", "text": "Does this involve AI?"}]
    after = [{"questionId": "AI.1", "text": "Does this involve AI, ML or an LLM?"}]
    result = pub.publish(db, teams=[REAL_SHAPED_TEAM], intake_bank=after,
                         previous_teams=[REAL_SHAPED_TEAM], previous_intake=before)
    db.commit()
    assert result.notified == ["ai_program_office"]
    assert "routing" in db.query(Notification).one().body.lower()


def test_a_routing_question_no_rule_reads_notifies_nobody(db):
    before = [{"questionId": "ZZ.9", "text": "Unused"}]
    after = [{"questionId": "ZZ.9", "text": "Unused, reworded"}]
    result = pub.publish(db, teams=[REAL_SHAPED_TEAM], intake_bank=after,
                         previous_teams=[REAL_SHAPED_TEAM], previous_intake=before)
    db.commit()
    assert result.notified == []


# ------------------------------------------- the previous bank comes from storage

def test_the_published_payload_is_stored_so_the_next_diff_is_against_it(db):
    pub.publish(db, teams=BEFORE, intake_bank=[{"questionId": "GI.1", "text": "Why?"}],
                previous_teams=[], previous_intake=[])
    db.commit()
    stored = pub.published_bank(db)
    assert stored is not None
    assert [t["teamId"] for t in stored["teams"]] == ["privacy", "security"]
    assert stored["intake"][0]["questionId"] == "GI.1"


def test_publish_diffs_against_the_last_published_bank_when_none_is_supplied(db):
    # First publish establishes the baseline.
    pub.publish(db, teams=BEFORE, intake_bank=[], previous_teams=[], previous_intake=[])
    db.commit()
    db.query(Notification).delete(); db.commit()

    # Second publish supplies no `previous_*`: it must read the stored payload
    # rather than fall back to whatever the running seed happens to be.
    result = pub.publish(db, teams=AFTER, intake_bank=[])
    db.commit()
    assert result.notified == ["privacy"], "diffed against storage, not the seed"


def test_the_very_first_publish_has_no_stored_baseline_and_notifies_nobody(db):
    # Nothing was published before, so nothing "changed" — announcing the
    # entire catalogue as new on first boot would be noise, not news.
    result = pub.publish(db, teams=BEFORE, intake_bank=[])
    db.commit()
    assert result.created is True
    assert result.notified == []
