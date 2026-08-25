"""The published question bank, served over HTTP.

This endpoint is what removes the rebuild between an admin edit and a live
user: today the browser reads a bundled `questionBank.generated.ts`, so a
change to a question cannot reach anyone without a deploy.

The ETag matters as much as the payload. A version is content-derived and
therefore immutable, so the response can be cached forever and revalidated
with one cheap 304 — which is the whole reason for addressing a bank by
content rather than by a timestamp.
"""
from __future__ import annotations


def test_the_bank_is_served_with_its_version(client):
    r = client.get("/question-bank")
    assert r.status_code == 200
    body = r.json()
    assert body["version"].startswith("qb-")
    assert len(body["intake"]) > 0
    assert len(body["teams"]) > 0


def test_every_question_carries_the_fields_the_client_renders(client):
    q = client.get("/question-bank").json()["intake"][0]
    for field in ("questionId", "text", "type"):
        assert field in q, f"{field} missing — the client renders it"


def test_the_version_is_the_one_submissions_pin_to(client):
    from govhub.engine import question_bank

    assert client.get("/question-bank").json()["version"] == question_bank.current_version()


def test_the_response_is_etagged_with_the_version(client):
    r = client.get("/question-bank")
    assert r.headers.get("etag"), "an immutable payload must be revalidatable"
    assert r.json()["version"] in r.headers["etag"]


def test_a_matching_etag_revalidates_instead_of_resending(client):
    etag = client.get("/question-bank").headers["etag"]
    r = client.get("/question-bank", headers={"If-None-Match": etag})
    assert r.status_code == 304
    assert not r.content, "304 must carry no body"


def test_a_stale_etag_gets_the_full_payload(client):
    r = client.get("/question-bank", headers={"If-None-Match": '"qb-outdated"'})
    assert r.status_code == 200
    assert r.json()["intake"]


# ------------------------------------------------------------- publishing

def _team(tid, questions):
    return {"teamId": tid, "teamName": tid.title(),
            "questions": [{"questionId": q, "text": t} for q, t in questions]}


def test_publishing_returns_the_new_version_and_who_was_told(client):
    from govhub.engine import question_bank as qb

    teams = [dict(t) for t in qb.teams()]
    edited = dict(teams[0])
    edited["questions"] = [dict(q) for q in (edited.get("questions") or [])]
    if edited["questions"]:
        edited["questions"][0] = {**edited["questions"][0], "text": "Reworded by admin"}
    teams[0] = edited

    r = client.post("/admin/question-bank/publish",
                    json={"teams": teams, "intake": qb.intake_bank()})
    assert r.status_code == 200
    body = r.json()
    assert body["version"].startswith("qb-")
    assert body["created"] is True
    assert edited["teamId"] in body["notified"]


def test_publishing_an_unchanged_bank_is_a_no_op(client):
    from govhub.engine import question_bank as qb

    payload = {"teams": qb.teams(), "intake": qb.intake_bank()}
    client.post("/admin/question-bank/publish", json=payload)
    r = client.post("/admin/question-bank/publish", json=payload)
    assert r.json()["created"] is False
    assert r.json()["notified"] == []


def test_publishing_an_empty_bank_is_refused(client):
    r = client.post("/admin/question-bank/publish", json={"teams": [], "intake": []})
    assert r.status_code == 422, "an empty catalogue would strand every request"


# --------------------------------- Administration publishing ONE team's questionnaire

def test_a_team_questionnaire_publish_notifies_that_team(client):
    from govhub.engine.database import SessionLocal
    from govhub.engine.reviewer.models import Notification

    r = client.post("/admin/question-bank/team-published", json={
        "teamId": "privacy", "teamName": "Privacy",
        "version": 7, "added": 1, "reworded": 2, "removed": 0,
    })
    assert r.status_code == 200
    assert r.json()["notified"] == "reviewer:privacy"

    db = SessionLocal()
    try:
        row = (db.query(Notification)
                 .filter(Notification.team_id == "privacy",
                         Notification.kind == "question_bank_updated")
                 .order_by(Notification.created_at.desc()).first())
        assert row is not None
        assert "1 added" in row.body and "2 reworded" in row.body
        assert "version 7" in row.title.lower()
    finally:
        db.close()


def test_a_publish_that_changed_nothing_notifies_nobody(client):
    r = client.post("/admin/question-bank/team-published", json={
        "teamId": "privacy", "teamName": "Privacy",
        "version": 8, "added": 0, "reworded": 0, "removed": 0,
    })
    assert r.status_code == 200
    assert r.json()["notified"] is None, "an empty change set must not ring a bell"


def test_an_unknown_team_is_refused_rather_than_notified_into_the_void(client):
    r = client.post("/admin/question-bank/team-published", json={
        "teamId": "not-a-real-team", "teamName": "Nope",
        "version": 1, "added": 1, "reworded": 0, "removed": 0,
    })
    assert r.status_code == 404
