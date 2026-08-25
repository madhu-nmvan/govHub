"""
Idempotency guarantees (PRD §8, CLAUDE.md "Idempotency is not optional"):

  * POST /sessions is idempotent on sessionId — a retry resumes the one
    existing graph run, it never starts a second.
  * dispatch is idempotent on submissionId — a retry never creates a second
    ticket or a duplicate per-team record.

Both are written against the observable contract AND the underlying rows,
because "returns the same JSON" and "wrote the row once" are different claims
and only the second one protects a downstream team's SLA.
"""
from __future__ import annotations

from govhub.engine import models
from govhub.engine.database import SessionLocal
from govhub.engine.graph.submission_graph import get_graph_app, thread_config
from tests.conftest import answer, drive_to_seal, start_session


def test_session_start_is_idempotent(client):
    first = start_session(client)
    session_id, submission_id = first["sessionId"], first["submissionId"]

    answer(client, session_id, "request_type", "Expansion of Data Use")

    for _ in range(3):
        r = client.post("/sessions", json={"sessionId": session_id})
        assert r.status_code == 200, r.text
        again = r.json()
        assert again["sessionId"] == session_id
        assert again["submissionId"] == submission_id
        # Resuming must not rewind the interview.
        assert [a["questionId"] for a in again["state"]["answers"]] == ["request_type"]

    db = SessionLocal()
    try:
        assert db.query(models.Submission).filter_by(session_id=session_id).count() == 1
        assert db.query(models.Submission).filter_by(id=submission_id).count() == 1
    finally:
        db.close()

    # One graph thread, still parked on one interrupt.
    snapshot = get_graph_app().get_state(thread_config(submission_id))
    assert snapshot.next == ("await_input",)
    assert len(snapshot.tasks[0].interrupts) == 1


def test_session_resume_unknown_id_is_404(client):
    r = client.post("/sessions", json={"sessionId": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "NOT_FOUND"


def test_dispatch_is_idempotent(client):
    _, submission_id, _ = drive_to_seal(client)

    first = client.post(f"/submissions/{submission_id}/dispatch")
    assert first.status_code == 201, first.text
    body1 = first.json()

    for _ in range(3):
        r = client.post(f"/submissions/{submission_id}/dispatch")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ticketId"] == body1["ticketId"]
        assert body["dispatchedAt"] == body1["dispatchedAt"]
        assert sorted(rec["recordId"] for rec in body["teamRecords"]) == sorted(
            rec["recordId"] for rec in body1["teamRecords"]
        )

    db = SessionLocal()
    try:
        assert db.query(models.Ticket).filter_by(submission_id=submission_id).count() == 1
        record_count = db.query(models.TeamRecord).filter_by(submission_id=submission_id).count()
        activation_count = db.query(models.TeamActivation).filter_by(submission_id=submission_id).count()
        assert record_count == activation_count == len(body1["teamRecords"])
    finally:
        db.close()


def test_dispatch_starts_every_sla_clock_at_the_same_instant(client):
    _, submission_id, _ = drive_to_seal(client)
    r = client.post(f"/submissions/{submission_id}/dispatch")
    assert r.status_code == 201, r.text
    body = r.json()

    assert len(body["teamRecords"]) > 1
    sla_starts = {rec["slaStartAt"] for rec in body["teamRecords"]}
    assert len(sla_starts) == 1, "every triggered team's slaStartAt must be identical"
    assert next(iter(sla_starts)) == body["dispatchedAt"]


def test_seal_is_idempotent(client):
    session_id, _, sealed_state = drive_to_seal(client)
    r = client.post(f"/sessions/{session_id}/seal")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == sealed_state


def test_discard_is_idempotent(client):
    session = start_session(client)
    submission_id = session["submissionId"]
    for _ in range(2):
        assert client.delete(f"/submissions/{submission_id}").status_code == 204
    assert client.get(f"/submissions/{submission_id}/status").json()["overallStatus"] == "discarded"
    assert client.get(f"/sessions/{session['sessionId']}").json()["status"] == "discarded"
