"""
The claim this rebuild rests on: the LangGraph checkpointer, not any table or
in-process object, is where a submission's position lives.

These tests attack that directly — they throw away the compiled graph and its
database connection mid-submission and then carry on through a *rebuilt* one.
If any part of the flow were being reconstructed from process memory or from
a `phase` column, that is where it would show.
"""
from __future__ import annotations

from govhub.engine.graph import submission_graph
from govhub.engine.graph.state import to_agent_state
from govhub.engine.graph.submission_graph import build_graph_app, reset_graph_app, thread_config
from tests.conftest import EDU_WALK, answer, drive_intake, start_session, value_for


def test_state_survives_dropping_and_rebuilding_the_graph_app(client):
    """Answer two questions, destroy the compiled app AND its connection,
    rebuild, and resume the same thread_id. The interview must continue from
    exactly where it paused, with every answer intact."""
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]

    first = answer(client, session_id, "request_type", "Expansion of Data Use")
    second_id = first["currentQuestion"]["questionId"]
    state_before = answer(client, session_id, second_id, EDU_WALK[second_id])
    next_before = state_before["currentQuestion"]["questionId"]
    assert len(state_before["answers"]) == 2

    # Nothing about this submission may survive in this process.
    reset_graph_app()
    assert submission_graph._app is None
    assert submission_graph._conn is None

    rebuilt = build_graph_app()
    resumed = dict(rebuilt.get_state(thread_config(submission_id)).values)

    assert resumed["submission_id"] == submission_id
    assert [a["questionId"] for a in resumed["answers"]] == ["request_type", second_id]
    # `coverage` is optional and absent-vs-null carries no meaning of its own
    # (make_answer omits the key entirely; FastAPI's JSON response fills it
    # in as `null` for every Answer regardless) — the in-process dict this
    # test builds by hand never goes through that response layer, so it
    # never gets the key added. Strip it from both sides so the comparison
    # is testing what it says it is testing: did the checkpoint round-trip
    # preserve the DATA, not "does an HTTP response shape a dict differently
    # from a live Python one".
    def _without_null_coverage(agent_state: dict) -> dict:
        out = dict(agent_state)
        out["answers"] = [
            {k: v for k, v in a.items() if not (k == "coverage" and v is None)}
            for a in agent_state["answers"]
        ]
        return out

    assert _without_null_coverage(to_agent_state(resumed)) == _without_null_coverage(state_before)

    # And it is still genuinely interrupted, waiting on the same question.
    snapshot = rebuilt.get_state(thread_config(submission_id))
    assert snapshot.next == ("await_input",), snapshot.next
    assert snapshot.tasks[0].interrupts, "the thread must still be parked on a real interrupt"

    # Carrying on through the rebuilt app picks up mid-interview.
    state_after = answer(client, session_id, next_before, EDU_WALK[next_before])
    assert len(state_after["answers"]) == 3
    assert state_after["currentQuestion"]["questionId"] != next_before


def test_interrupt_payload_is_the_agent_state(client):
    """Every human input point is a real interrupt whose payload is the state
    the submitter is looking at — not a sentinel the service has to decode."""
    session = start_session(client)
    submission_id = session["submissionId"]

    snapshot = submission_graph.get_graph_app().get_state(thread_config(submission_id))
    assert snapshot.next == ("await_input",)
    interrupts = snapshot.tasks[0].interrupts
    assert len(interrupts) == 1
    payload = interrupts[0].value
    assert payload["phase"] == "INTAKE"
    assert payload["currentQuestion"]["questionId"] == "request_type"
    assert payload["progress"]["teamsTotal"] == 23


def test_each_request_resumes_the_same_thread_not_a_new_one(client):
    """One graph thread per submission, for the life of the submission."""
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]
    app = submission_graph.get_graph_app()
    cfg = thread_config(submission_id)

    checkpoint_ids = []
    state = session["state"]
    for _ in range(3):
        qid = state["currentQuestion"]["questionId"]
        state = answer(client, session_id, qid, EDU_WALK[qid])
        snapshot = app.get_state(cfg)
        checkpoint_ids.append(snapshot.config["configurable"]["checkpoint_id"])
        assert snapshot.config["configurable"]["thread_id"] == submission_id

    # A fresh checkpoint per turn, all on one thread — i.e. the run advanced,
    # it was not restarted.
    assert len(set(checkpoint_ids)) == 3
    history = list(app.get_state_history(cfg))
    assert len(history) > 3
    assert {h.config["configurable"]["thread_id"] for h in history} == {submission_id}


def test_resuming_legacy_checkpoint_backfills_submission_identity(client):
    """A pre-identity checkpoint upgrades on its next normal turn.

    Local demo databases survive code updates. A request created before
    ``submission_id`` was stored in GraphState must not crash document
    ingest, record sync, sealing, or dispatch with a KeyError.
    """
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]
    app = submission_graph.get_graph_app()
    cfg = thread_config(submission_id)

    app.update_state(cfg, {"submission_id": None})
    assert not app.get_state(cfg).values.get("submission_id")

    state = answer(client, session_id, "request_type", "Expansion of Data Use")
    assert state["currentQuestion"] is not None
    assert app.get_state(cfg).values["submission_id"] == submission_id


def test_two_submissions_are_two_independent_threads(client):
    a = start_session(client)
    b = start_session(client)
    assert a["submissionId"] != b["submissionId"]

    answer(client, a["sessionId"], "request_type", "Expansion of Data Use")

    state_b = client.get(f"/sessions/{b['sessionId']}").json()["state"]
    assert state_b["answers"] == []
    assert state_b["currentQuestion"]["questionId"] == "request_type"
    assert len(state_b["routing"]["undecided"]) == 22


def test_seal_and_dispatch_survive_a_rebuild(client):
    """The far end of the lifecycle checkpoints too: a sealed package
    dispatches correctly through a graph app that never saw it sealed."""
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]

    state = drive_intake(client, session_id)
    while state["phase"] == "TEAM_QUESTIONS":
        state = answer(client, session_id, state["currentQuestion"]["questionId"], value_for(state["currentQuestion"]))
    assert client.post(f"/sessions/{session_id}/seal").status_code == 200

    reset_graph_app()

    r = client.post(f"/submissions/{submission_id}/dispatch")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["state"]["phase"] == "DISPATCHED"
    assert body["state"]["ticketId"] == body["ticketId"]
    assert len(body["teamRecords"]) == 3
