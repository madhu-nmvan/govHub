"""
The demo reset.

Worth real tests despite being a demo affordance: it is the one operation in
the build that destroys data, and the failure mode nobody notices in review is
a PARTIAL reset — SQL rows cleared, graph checkpoints left behind, so every
submission resurrects on the next read and the board looks haunted.
"""
from __future__ import annotations

from pathlib import Path

from tests.conftest import EDU_WALK, drive_to_seal, start_session


def _dispatched(client):
    session_id, submission_id, _ = drive_to_seal(client, EDU_WALK)
    client.post(f"/submissions/{submission_id}/dispatch")
    return session_id, submission_id


def test_summary_reports_what_a_reset_would_remove(client):
    _dispatched(client)
    body = client.get("/admin/data-summary").json()
    assert body["submissions"] > 0
    assert body["dispatched"] > 0
    assert body["answers"] > 0
    # Every key the confirm dialog renders must be present, or it silently
    # shows "undefined submissions".
    for key in ("submissions", "dispatched", "answers", "documents", "reviews", "decisions", "notifications"):
        assert key in body


def test_resetting_reviews_keeps_the_submissions(client):
    """The whole point of the narrower scope: review the same request again
    without re-answering a 240-question interview."""
    _, submission_id = _dispatched(client)
    accts = {a["teamId"]: a for a in client.get("/reviewer/accounts").json()["accounts"] if a.get("teamId")}
    teams = [t["teamId"] for t in client.get(f"/submissions/{submission_id}/status").json()["teams"]]
    team_id = next(t for t in teams if t in accts)
    who = {"X-GovHub-Actor": accts[team_id]["actorId"]}

    client.post(f"/reviewer/requests/{submission_id}/start", headers=who)
    client.post(
        f"/reviewer/requests/{submission_id}/decision",
        headers=who,
        json={"decision": "approved"},
    )
    assert client.get("/admin/data-summary").json()["decisions"] > 0

    r = client.post("/admin/reset/reviews", json={"confirm": "DELETE"})
    assert r.status_code == 200, r.text

    after = client.get("/admin/data-summary").json()
    assert after["decisions"] == 0
    assert after["notifications"] == 0
    assert after["clarifications"] == 0
    # Rewound, not removed. `reviews` counts TeamRecord — written at dispatch,
    # one per team, carrying the shared `sla_start_at`. Resetting reviews
    # deliberately keeps those, because re-running a review against the
    # ORIGINAL clock start is the point; deleting them would hand every team a
    # fresh allowance and quietly make the reset a favour.
    assert after["reviews"] > 0
    # What did go: every review that had been picked up.
    assert after["started"] == 0
    # Survived — this is the assertion that distinguishes the two scopes.
    assert after["submissions"] > 0
    assert after["answers"] > 0
    assert after["dispatched"] > 0

    # And the request is reviewable again from a clean slate.
    pkg = client.get(f"/reviewer/requests/{submission_id}", headers=who).json()
    assert pkg["myTeam"]["state"] == "not_started"
    assert pkg["myTeam"]["decision"] is None


def test_resetting_submissions_clears_everything_including_the_checkpoint(client):
    """A reset that clears SQL and leaves the checkpointer alone has not reset
    anything — the checkpoint IS the record, so every answer comes straight
    back on the next read."""
    session_id, submission_id = _dispatched(client)

    r = client.post("/admin/reset/submissions", json={"confirm": "DELETE"})
    assert r.status_code == 200, r.text
    deleted = r.json()["deleted"]
    assert deleted["submissions"] >= 1
    assert "graph_checkpoints" in deleted

    after = client.get("/admin/data-summary").json()
    assert after == {
        "submissions": 0,
        "dispatched": 0,
        "answers": 0,
        "documents": 0,
        "reviews": 0,
        "started": 0,
        "decisions": 0,
        "clarifications": 0,
        "notifications": 0,
        "taskforceAssignments": 0,
    }

    # The session is genuinely gone, not merely hidden.
    assert client.get(f"/sessions/{session_id}").status_code == 404
    assert client.get(f"/submissions/{submission_id}/status").status_code == 404

    # And the app still works afterwards — a reset that leaves the graph
    # unable to start a new run has traded one broken state for another.
    fresh = start_session(client)
    state = client.get(f"/sessions/{fresh['sessionId']}").json()["state"]
    assert state["phase"] == "INTAKE"
    assert state["answers"] == []
    assert state["currentQuestion"] is not None


def test_resetting_submissions_removes_the_stored_files(client):
    """Uploads live one directory per submission. A cleanup that only unlinked
    top-level files matched nothing and freed nothing, while still reporting
    success — the disk filling up is the exact thing this prevents."""
    from govhub.engine import config

    upload_dir = Path(config.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stray = upload_dir / "sub-1234"
    stray.mkdir(exist_ok=True)
    (stray / "charter.pptx").write_bytes(b"x" * 32)

    r = client.post("/admin/reset/submissions", json={"confirm": "DELETE"})
    assert r.status_code == 200
    assert r.json()["deleted"]["uploaded_files"] >= 1
    assert not stray.exists(), "the submission's upload directory survived the reset"


def test_a_reset_without_the_confirmation_is_refused(client):
    """The bolt on the door.

    These endpoints wipe the database, the checkpoints and every uploaded
    file, and they are unauthenticated. During the build the submissions reset
    fired twice from a caller that was never identified — so a bare POST is
    now a 400, and only a request carrying the word can destroy anything.
    """
    _dispatched(client)
    before = client.get("/admin/data-summary").json()["submissions"]
    assert before > 0

    for body in (None, {}, {"confirm": ""}, {"confirm": "delete"}, {"confirm": "yes"}):
        r = client.post("/admin/reset/submissions", json=body)
        assert r.status_code == 400, f"{body!r} was accepted"
        assert r.json()["code"] == "CONFIRMATION_REQUIRED"

    assert client.get("/admin/data-summary").json()["submissions"] == before


def test_reset_is_idempotent(client):
    """Clicking it twice — or on an already-empty board — must not error."""
    assert client.post("/admin/reset/submissions", json={"confirm": "DELETE"}).status_code == 200
    assert client.post("/admin/reset/submissions", json={"confirm": "DELETE"}).status_code == 200
    assert client.post("/admin/reset/reviews", json={"confirm": "DELETE"}).status_code == 200
    assert client.get("/admin/data-summary").json()["submissions"] == 0
