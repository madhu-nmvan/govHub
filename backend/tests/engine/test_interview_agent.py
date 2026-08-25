"""The interview agent's routing — the part that decides how a turn is treated.

Every test here stubs the model and the judge. That is the point: what is
under test is OUR branching, not the model's mood on the day. A test that
called a live model would pass or fail for reasons that have nothing to do
with the code, which is the least useful kind of red build.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from govhub.engine.ai import interview_graph as ig
from govhub.engine.question_bank import BankQuestion


def _q(qid: str, text: str, type_: str, options=None) -> BankQuestion:
    return BankQuestion(
        question_id=qid, text=text, type=type_, required=True, evidence_hints=[], options=options or []
    )


BANK = [
    _q("v1", "Who is the vendor?", "text"),
    _q("h1", "Where is it hosted?", "select", ["Vendor Hosted", "Internal"]),
]


def _run(model_out: dict, **kwargs):
    with patch.object(ig, "chat_completion", return_value=json.dumps(model_out)):
        return ig.run_interview_turn("a message", [], BANK, "v1", **kwargs)


def _judge(on_topic: bool, score: float = 0.3):
    return patch(
        "govhub.engine.ai.matching.judge_batch", return_value={"v1": {"score": score, "onTopic": on_topic}}
    )


def _answer_v1(value: str = "Deloitte", reply: str = "Deloitte, noted.") -> dict:
    return {
        "scope": "on_task",
        "intent": "answer",
        "reply": reply,
        "matches": [{"questionId": "v1", "value": value, "confidence": 0.9, "evidence": "said so"}],
    }


def test_a_terse_answer_is_accepted_and_never_re_asked():
    """The whole point of splitting onTopic from score.

    "Deloitte" answers "who is the vendor?" completely. It scores badly for
    specificity and that must not matter — an assistant that asks again
    because the answer was short is a pedant, not a governance control.
    """
    with _judge(on_topic=True, score=0.3):
        result = _run(_answer_v1())

    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["v1"]
    assert result["probedQuestionIds"] == [], "a valid answer should never be marked as probed"


def test_an_off_topic_answer_is_probed_and_kept_out_of_the_record():
    with _judge(on_topic=False):
        result = _run(_answer_v1(value="sometime next quarter", reply="That's the timing — who's building it?"))

    assert result["matches"] == [], "an off-topic value became an answer of record"
    assert result["currentAnswered"] is False
    assert result["probedQuestionIds"] == ["v1"]


def test_the_second_attempt_is_accepted_however_it_reads():
    """One probe per question, ever.

    The submitter has now been asked twice. Asking a third time is not
    diligence, it is a loop they cannot leave — so the answer is taken, and
    its own low relevance score is what tells the reviewer to look closely.
    """
    with _judge(on_topic=False):
        result = _run(_answer_v1(value="still not sure"), probed_question_ids=["v1"])

    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["v1"]


def test_skip_reports_an_action_rather_than_editing_the_record_itself():
    result = _run({"scope": "on_task", "intent": "skip", "reply": "", "matches": []})
    assert result["action"] == "skip"
    assert result["actionQuestionId"] == "v1"


def test_dont_know_is_treated_as_a_skip_not_as_silence():
    result = _run({"scope": "on_task", "intent": "dont_know", "reply": "", "matches": []})
    assert result["action"] == "skip"


def test_off_topic_chat_is_redirected_without_engaging_it():
    result = _run({"scope": "off_topic", "intent": "other", "reply": "", "matches": []})
    assert "Who is the vendor?" in result["reply"]


def test_past_the_digression_budget_it_stops_offering_conversation():
    result = _run(
        {"scope": "off_topic", "intent": "other", "reply": "Sure, let's chat about that!", "matches": []},
        digressions=ig._DIGRESSION_BUDGET,
    )
    assert "Who is the vendor?" in result["reply"]
    assert "let's chat" not in result["reply"].lower(), "budget exhaustion still elaborated"


def test_the_side_capture_count_is_composed_in_python_not_by_the_model():
    """A claim about what is on record is a fact, not prose.

    The model writes the acknowledgment; the count of what else got filled in
    is computed here, because a model that miscounts is a model that lies to
    a submitter about their own submission.
    """
    with patch("govhub.engine.ai.matching.judge_batch", return_value={"v1": {"score": 0.9, "onTopic": True}}):
        result = _run(
            {
                "scope": "on_task",
                "intent": "answer",
                "reply": "Deloitte, got it.",
                "matches": [
                    {"questionId": "v1", "value": "Deloitte", "confidence": 0.9, "evidence": "x"},
                    {"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9, "evidence": "y"},
                ],
            }
        )
    assert "one more below" in result["reply"]


def test_a_model_failure_degrades_to_the_question_rather_than_crashing():
    with patch.object(ig, "chat_completion", side_effect=RuntimeError("provider down")):
        result = ig.run_interview_turn("hello", [], BANK, "v1")
    assert result["currentAnswered"] is False
    assert result["matches"] == []
    assert result["reply"], "a failed turn must still say something"


@pytest.mark.parametrize("bad", ["", "not json at all", '{"matches": "wrong type"}'])
def test_malformed_model_output_never_produces_an_answer(bad):
    with patch.object(ig, "chat_completion", return_value=bad):
        result = ig.run_interview_turn("hello", [], BANK, "v1")
    assert result["matches"] == []
    assert result["currentAnswered"] is False


# ---------------------------------------------------------------------------
# The skip, through the real graph node — not the agent in isolation
# ---------------------------------------------------------------------------


class _ConfusedProvider:
    """An agent that reports the submitter did not understand the question.

    Note what it CANNOT report: there is no `skip` intent and no `skip`
    action in the vocabulary any more, so no provider — real or fake — can
    ask the graph to pass over a question. That is the point.
    """

    def interview_turn(self, message, history, pending_bank, current_question_id, memory=None):
        return {
            "matches": [],
            "currentAnswered": False,
            "reply": "No problem — let me put that a different way.",
            "scope": "on_task",
            "intent": "confused",
            "probedQuestionIds": list((memory or {}).get("probedQuestionIds") or []),
            "clarifyRounds": {current_question_id: 1} if current_question_id else {},
            "situation": "clarify_explain",
            "draft": None,
            "action": "none",
            "actionQuestionId": None,
        }

    # `on_stage` is accepted and never called, the same as the real stub: this
    # double answers from a constant, and reporting a stage of thought for
    # work that is not happening is the one thing the progress feature must
    # never do.
    def intake_interview_turn(
        self,
        message,
        history,
        pending_bank,
        current_question_id,
        routing_context,
        memory=None,
        on_stage=None,
    ):
        return self.interview_turn(message, history, pending_bank, current_question_id, memory)

    def team_interview_turn(
        self,
        message,
        history,
        pending_bank,
        current_question_id,
        team_context,
        memory=None,
        # Keep these in step with AIProvider.team_interview_turn: the graph
        # passes them by keyword, so a double that omits one raises TypeError
        # from inside the graph node and the test fails for a reason that has
        # nothing to do with what it is asserting.
        current_requirements=None,
        current_answer=None,
        on_stage=None,
    ):
        return self.interview_turn(message, history, pending_bank, current_question_id, memory)


def test_the_skip_control_records_a_real_state_and_the_interview_moves_on(client, monkeypatch):
    """The escape hatch has to actually record something.

    A skip that wrote nothing would leave the question pending, so the
    interview would serve it again next turn and the submitter could never get
    past it — the exact trap this control exists to open.

    Note the provider is one that RAISES. That is the assertion: pressing Skip
    is a deterministic quick action handled before any model is consulted, so
    a skip always means precisely what the submitter pressed.
    """
    from govhub.engine.graph import submission_graph
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    assert state["phase"] == "TEAM_QUESTIONS", "test needs to reach a skippable question"
    target = state["currentQuestion"]["questionId"]

    def provider_must_not_run():
        raise AssertionError("pressing Skip must never be reinterpreted by a model")

    monkeypatch.setattr(submission_graph, "get_ai_provider", provider_must_not_run)
    body = client.post(
        f"/sessions/{session['sessionId']}/chat", json={"message": "Skip this one", "history": []}
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert target in answers, "the skip recorded nothing — the question would be re-served forever"
    assert answers[target]["source"] == "skipped_by_user"
    assert answers[target]["value"] is None

    assert body["state"]["currentQuestion"] is None or (
        body["state"]["currentQuestion"]["questionId"] != target
    ), "the interview stayed on a question the submitter skipped"


def test_typing_skip_is_treated_as_engagement_and_never_skips(client, monkeypatch):
    """The bug this whole design exists to prevent.

    Saying "skip", "i didn't get it" or "idk" into the box is someone talking
    to you, not pressing a button. It must leave the question exactly where it
    was and produce a reply — never quietly advance. Only the control skips.
    """
    from govhub.engine.graph import submission_graph
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    assert state["phase"] == "TEAM_QUESTIONS"
    target = state["currentQuestion"]["questionId"]

    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _ConfusedProvider())
    body = client.post(
        f"/sessions/{session['sessionId']}/chat", json={"message": "skip this", "history": []}
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert target not in answers, "typing 'skip' recorded an answer — the model skipped a question"
    assert body["state"]["currentQuestion"]["questionId"] == target, (
        "typing 'skip' advanced the interview; only the Skip control may do that"
    )
    assert body["reply"], "a confused submitter must get a reply, not silence"


def test_a_skip_is_distinguishable_from_not_applicable(client, monkeypatch):
    """Two deliberate blanks that mean opposite things.

    `not_applicable` is a claim about the REQUEST — this row does not apply to
    it. `skipped_by_user` is a claim about the SUBMITTER — they did not answer
    it. Collapsing them would tell a reviewing team that a question had been
    considered and ruled out when nobody looked at it.
    """
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    target = state["currentQuestion"]["questionId"]

    body = client.post(
        f"/sessions/{session['sessionId']}/chat", json={"message": "Skip this one", "history": []}
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert answers[target]["source"] != "not_applicable"


def test_an_intake_question_has_no_skip_path_at_all(client):
    """Round 1 questions decide which governance teams ever see the request.
    A skipped one is not a gap in the record — it is a team that never finds
    out this request existed. So the control does nothing here and says why.
    """
    from tests.conftest import start_session

    session = start_session(client)
    state = client.get(f"/sessions/{session['sessionId']}").json()["state"]
    assert state["phase"] == "INTAKE"
    target = state["currentQuestion"]["questionId"]

    body = client.post(
        f"/sessions/{session['sessionId']}/chat", json={"message": "Skip this one", "history": []}
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert target not in answers, "a routing question was skipped"
    assert body["state"]["currentQuestion"]["questionId"] == target
    assert "can't skip" in body["reply"].lower()


def test_not_available_is_a_literal_answer_not_a_skip(client, monkeypatch):
    """The canned response is content, not workflow navigation.

    It must remain paired with the question in the transcript and be stored
    distinctly from both a skipped question and a not-applicable claim.
    The deterministic canned path also must not depend on the model deciding
    whether the phrase sounds like an intent.
    """
    from govhub.engine.graph import submission_graph
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    assert state["phase"] == "TEAM_QUESTIONS"
    target = state["currentQuestion"]["questionId"]

    def provider_must_not_run():
        raise AssertionError("a canned literal answer must not be reclassified by the model")

    monkeypatch.setattr(submission_graph, "get_ai_provider", provider_must_not_run)
    response = client.post(
        f"/sessions/{session['sessionId']}/chat",
        json={"message": "This information is not available", "history": []},
    )

    assert response.status_code == 200
    body = response.json()
    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert answers[target]["source"] == "not_available"
    assert answers[target]["value"] == "Not available"
    assert body["captured"][0]["questionId"] == target
    assert body["state"]["currentQuestion"] is None or (
        body["state"]["currentQuestion"]["questionId"] != target
    )


def test_a_third_digression_names_the_real_way_out():
    """Repeating the same redirect forever is stonewalling.

    Someone still off-topic on a third turn needs something this interview
    cannot give them, so it says where to get it instead of deflecting again.
    """
    result = _run(
        {"scope": "off_topic", "intent": "other", "reply": "", "matches": []},
        digressions=ig._DIGRESSION_BUDGET + 1,
    )
    assert "governance contact" in result["reply"]
    assert "Who is the vendor?" in result["reply"], "it must still leave the question on the table"


def test_a_question_with_an_answer_of_record_is_never_served_again(client, monkeypatch):
    """The invariant the whole interview rests on.

    A submitter who answers something and is then asked it again has no reason
    to believe anything else they said was heard either — it is the single
    most corrosive bug this product can have. So it is asserted directly,
    across a long walk that mixes every way a question can leave the queue:
    a real answer, a deliberate skip, a canned "not available", and turns that
    record nothing at all (confusion, off-topic drift).

    Guarded here rather than trusted to `outstanding_team`'s filter, because
    the filter is one line in a 500-line derivation and several independent
    writers (the artifact sweep, carry-over, prune) mutate `answers` on every
    single resume.
    """
    from govhub.engine.graph import submission_graph
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    sid = session["sessionId"]
    state = drive_intake(client, sid, SVR_WALK)
    assert state["phase"] == "TEAM_QUESTIONS"

    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _ConfusedProvider())

    settled: dict[str, str] = {}
    served: list[str] = []

    # A mix chosen so the queue is left in every state it can be left in.
    script = [
        "Skip this one",
        "This information is not available",
        "i didn't get that",
        "Skip this one",
        "what's for lunch",
        "This information is not available",
    ]

    for message in script:
        current = (client.get(f"/sessions/{sid}").json()["state"].get("currentQuestion") or {})
        qid = current.get("questionId")
        if not qid:
            break

        assert qid not in settled, (
            f"{qid} was served again after being settled as {settled.get(qid)} — "
            f"already served: {served}"
        )
        served.append(qid)

        body = client.post(f"/sessions/{sid}/chat", json={"message": message, "history": []}).json()
        answers = {a["questionId"]: a["source"] for a in body["state"]["answers"]}
        if qid in answers:
            settled[qid] = answers[qid]

    assert settled, "the walk settled nothing, so it proved nothing"


def test_settled_answers_are_never_silently_dropped(client, monkeypatch):
    """The other half of the same guarantee.

    A question can also come back by having its ANSWER removed rather than by
    being re-queued, and that failure is quieter: the transcript still shows
    the answer while the interview asks for it again. `derive()` legitimately
    prunes answers whose question no longer applies, so this asserts the
    narrower thing — a team answer recorded during round two survives every
    later turn in round two.
    """
    from govhub.engine.graph import submission_graph
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    sid = session["sessionId"]
    drive_intake(client, sid, SVR_WALK)

    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _ConfusedProvider())

    recorded: set[str] = set()
    for message in ["Skip this one", "This information is not available", "Skip this one"]:
        body = client.post(f"/sessions/{sid}/chat", json={"message": message, "history": []}).json()
        now = {a["questionId"] for a in body["state"]["answers"]}
        lost = recorded - now
        assert not lost, f"answers vanished mid-interview: {sorted(lost)}"
        recorded |= now
