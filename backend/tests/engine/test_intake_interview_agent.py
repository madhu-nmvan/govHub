"""The Round 1 conversational agent (app/ai/intake_interview_graph.py).

Same discipline as test_team_interview_agent.py — the model and the judge
are always stubbed, because what is under test is OUR branching (situation
detection, the probe-once rule, the reflect/recompose loop, the degrade
paths), never a live model's mood on the day. `chat_completion` is patched
with a call-ORDERED side_effect list, because like the Round 2 agent this
one makes more than one model call per turn (understand, compose, and
sometimes reflect + a recompose).
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from govhub.engine.ai import intake_interview_graph as iig
from govhub.engine.question_bank import BankQuestion


def _q(qid: str, text: str, type_: str, options=None, rationale=None, help_text=None) -> BankQuestion:
    return BankQuestion(
        question_id=qid,
        text=text,
        type=type_,
        required=True,
        evidence_hints=[],
        options=options or [],
        rationale=rationale,
        help_text=help_text,
    )


BANK = [
    _q(
        "rt1",
        "What is the request type?",
        "select",
        ["Expansion of Data Use", "Software Vendor Renewals"],
        rationale="This single answer alone determines the majority of governance teams outright.",
    ),
    _q("h1", "Is this hosted on-prem?", "boolean"),
]

ROUTING_CONTEXT = {
    "byQuestion": {
        "rt1": [
            {"teamId": "compliance", "teamName": "Compliance"},
            {"teamId": "legal_tech", "teamName": "Legal-Tech"},
        ],
        "h1": [{"teamId": "on_prem_hosting", "teamName": "On-Prem/Private Hosting"}],
    },
    "undecidedCount": 5,
    "teamsDecided": 18,
    "teamsTotal": 23,
}


def _understand(scope="on_task", intent="answer", matches=None) -> str:
    return json.dumps({"scope": scope, "intent": intent, "matches": matches or []})


def _run(calls: list, current_question_id: str = "rt1", **kwargs):
    """`calls` is the raw text each successive `chat_completion` invocation
    should return, in order: [understand, compose, reflect, (recompose,
    reflect2), ...]."""
    with patch.object(iig, "chat_completion", side_effect=calls):
        return iig.run_intake_interview_turn(
            "a message", [], BANK, current_question_id, ROUTING_CONTEXT, **kwargs
        )


def _judge_for(question_id: str, on_topic: bool, score: float = 0.3):
    return patch(
        "govhub.engine.ai.matching.judge_batch", return_value={question_id: {"score": score, "onTopic": on_topic}}
    )


def _ok_reflect() -> str:
    return json.dumps({"ok": True, "issue": ""})


def test_a_captured_answer_is_validated_and_marks_progress():
    understand = _understand(
        matches=[{"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9}]
    )
    result = _run([understand, "Expansion of Data Use, got it — that rules a couple of teams in.", _ok_reflect()])

    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["rt1"]
    assert result["reply"]


def test_a_capture_that_closes_out_every_pending_question_reads_as_done():
    understand = _understand(
        matches=[
            {"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9},
            {"questionId": "h1", "value": True, "confidence": 0.9},
        ]
    )
    seen_prompts = []

    def fake_chat_completion(system, user, **kw):
        seen_prompts.append(user)
        return {1: understand, 2: "That's everything for this round."}.get(len(seen_prompts), _ok_reflect())

    with patch.object(iig, "chat_completion", side_effect=fake_chat_completion):
        result = iig.run_intake_interview_turn("a message", [], BANK, "rt1", ROUTING_CONTEXT)

    assert result["currentAnswered"] is True
    assert {m["questionId"] for m in result["matches"]} == {"rt1", "h1"}
    assert "SITUATION: progress_done" in seen_prompts[1]


def test_an_off_topic_answer_is_probed_and_kept_out_of_the_record():
    # A select match is on-topic by construction the instant it survives type
    # validation — matching.py only ever sends text/date to the judge. So the
    # only way to exercise the judge here is a text-type question; the bank
    # has none, so this reaches into a text question ad hoc via monkeypatch
    # of a new BankQuestion rather than mutate the module-level BANK.
    text_bank = BANK + [_q("v1", "Anything else we should know?", "text")]
    understand = _understand(matches=[{"questionId": "v1", "value": "not sure, ask my manager", "confidence": 0.5}])
    with _judge_for("v1", on_topic=False):
        with patch.object(iig, "chat_completion", side_effect=[understand, "Noted — still need on-prem hosting.", _ok_reflect()]):
            result = iig.run_intake_interview_turn("a message", [], text_bank, "v1", ROUTING_CONTEXT)

    assert result["matches"] == [], "an off-topic value became an answer of record"
    assert result["currentAnswered"] is False
    assert result["probedQuestionIds"] == ["v1"]


def test_a_weak_answer_is_taken_at_face_value_once_the_ladder_is_spent():
    """Round 1 is MORE patient than Round 2 — three rungs, not two — because
    there is no skip control here to fall back on. But it still terminates:
    eventually the submitter's own words go on record with their low score
    attached, rather than the interview refusing to move at all."""
    text_bank = BANK + [_q("v1", "Anything else we should know?", "text")]
    understand = _understand(matches=[{"questionId": "v1", "value": "not sure honestly", "confidence": 0.4}])
    with _judge_for("v1", on_topic=False):
        with patch.object(iig, "chat_completion", side_effect=[understand, "Got it, thanks.", _ok_reflect()]):
            result = iig.run_intake_interview_turn(
                "a message", [], text_bank, "v1", ROUTING_CONTEXT,
                clarify_rounds={"v1": iig._CLARIFY_BEFORE_ACCEPT},
            )
    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["v1"]


def test_round_one_is_more_patient_than_round_two():
    """A deliberate asymmetry, asserted so it cannot drift. A team question
    that goes unanswered becomes a follow-up; a ROUTING question that goes
    unanswered means a governance team is never engaged and nobody finds out.
    More is at stake, and there is no skip button, so the ladder runs longer."""
    from govhub.engine.ai import team_interview_graph as tig

    assert iig._CLARIFY_BEFORE_ACCEPT > tig._CLARIFY_BEFORE_ACCEPT


def test_the_model_can_never_ask_to_skip_a_routing_question():
    """The strongest form of the guarantee. These questions decide which teams
    see the request at all, so there is no skip intent, no skip action, and no
    skip control in the UI — the only way past one is to answer it."""
    understand = _understand(intent="skip")  # a model that ignored the prompt
    result = _run([understand, "Let me put that a different way.", _ok_reflect()])
    assert result["action"] == "none", "a skip action survived into the result"
    assert result["intent"] == "other", "an unknown intent must clamp to other"
    assert result["situation"] == "clarify_explain"


def test_dont_know_keeps_its_own_intent_while_still_climbing_the_ladder():
    """`intent` survives distinctly so the reply can sound different to
    someone who genuinely doesn't know versus someone who misread the
    question — but neither one ends the exchange."""
    understand = _understand(intent="dont_know")
    result = _run([understand, "That's okay — let's work it out together.", _ok_reflect()])
    assert result["action"] == "none"
    assert result["intent"] == "dont_know"
    assert result["situation"] == "clarify_explain"
    assert result["clarifyRounds"] == {"rt1": 1}


def test_a_routing_choice_question_is_never_drafted_for_the_submitter():
    """rt1 is a select. Even at the top of the ladder the assistant must not
    propose a value: a drafted routing answer is a drafted decision about who
    reviews this request, and people agree with plausible suggestions. It
    narrows instead — and never spends a model call trying."""
    calls = [_understand(intent="confused"), "Does this touch member data at all?", _ok_reflect()]
    with patch.object(iig, "chat_completion", side_effect=calls) as mock:
        result = iig.run_intake_interview_turn(
            "no idea", [], BANK, "rt1", ROUTING_CONTEXT, clarify_rounds={"rt1": 2}
        )
    assert result["situation"] == "clarify_resolve"
    assert result["draft"] is None
    assert mock.call_count == 3, "the draft node ran on a routing choice question"


def test_back_reopens_rather_than_editing_anything():
    understand = _understand(intent="back")
    result = _run([understand, "Sure — which one?", _ok_reflect()])
    assert result["action"] == "reopen"
    assert result["actionQuestionId"] is None


def test_off_topic_chat_is_redirected_without_engaging_it():
    understand = _understand(scope="off_topic", intent="other")
    result = _run([understand, "Let's get back to it.", _ok_reflect()])
    assert result["reply"]
    assert result["matches"] == []


def test_past_the_digression_budget_it_stops_offering_conversation():
    understand = _understand(scope="off_topic", intent="other")
    result = _run(
        [understand, "That's really one for your governance contact.", _ok_reflect()],
        digressions=iig._DIGRESSION_BUDGET + 1,
    )
    assert "governance contact" in result["reply"]


def test_routing_context_reaches_the_compose_prompt():
    """The whole point of this module: a "why" answer sees real undecided
    team names, not just the question's own static rationale text."""
    understand = _understand(intent="why")
    seen_prompts = []

    def fake_chat_completion(system, user, **kw):
        seen_prompts.append(user)
        if len(seen_prompts) == 1:
            return understand
        if len(seen_prompts) == 2:
            return "It decides whether Compliance and Legal-Tech get engaged."
        return _ok_reflect()

    with patch.object(iig, "chat_completion", side_effect=fake_chat_completion):
        iig.run_intake_interview_turn("why do you need this", [], BANK, "rt1", ROUTING_CONTEXT)

    compose_prompt = seen_prompts[1]
    assert "Compliance" in compose_prompt
    assert "Legal-Tech" in compose_prompt
    assert "5 team" in compose_prompt  # undecidedCount


def test_rationale_reaches_the_compose_prompt_but_is_marked_already_visible():
    understand = _understand(intent="why")
    seen_prompts = []

    def fake_chat_completion(system, user, **kw):
        seen_prompts.append(user)
        return understand if len(seen_prompts) == 1 else ("It shapes most of the routing." if len(seen_prompts) == 2 else _ok_reflect())

    with patch.object(iig, "chat_completion", side_effect=fake_chat_completion):
        iig.run_intake_interview_turn("why", [], BANK, "rt1", ROUTING_CONTEXT)

    compose_prompt = seen_prompts[1]
    assert "determines the majority of governance teams" in compose_prompt
    assert "already visible" in compose_prompt


def test_a_reply_that_fails_reflection_gets_exactly_one_recompose():
    understand = _understand(matches=[{"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9}])
    bad_reflect = json.dumps({"ok": False, "issue": "restated the next question"})
    calls = [
        understand,
        "What is the request type? Got it.",  # draft 1 — bad
        bad_reflect,
        "Got it, thanks.",  # draft 2 — after critique
        _ok_reflect(),
    ]
    result = _run(calls)
    assert result["reply"] == "Got it, thanks."


def test_the_recompose_loop_is_bounded_to_one_retry():
    understand = _understand(matches=[{"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9}])
    bad_reflect = json.dumps({"ok": False, "issue": "still not right"})
    calls = [understand, "draft one", bad_reflect, "draft two", bad_reflect]
    result = _run(calls)
    assert result["reply"] == "draft two"


def test_an_empty_composed_reply_falls_back_to_something_true():
    understand = _understand(matches=[{"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9}])
    calls = [understand, "", "", ""]
    result = _run(calls)
    assert result["reply"], "a turn must never end with nothing to say"


def test_an_understand_failure_degrades_without_crashing():
    with patch.object(iig, "chat_completion", side_effect=RuntimeError("provider down")):
        result = iig.run_intake_interview_turn("hello", [], BANK, "rt1", ROUTING_CONTEXT)
    assert result["currentAnswered"] is False
    assert result["matches"] == []
    assert result["reply"], "a failed turn must still say something"


@pytest.mark.parametrize("bad", ["", "not json at all", '{"matches": "wrong type"}'])
def test_malformed_understand_output_never_produces_an_answer(bad):
    result = _run([bad, "Let's try that again.", _ok_reflect()])
    assert result["matches"] == []
    assert result["currentAnswered"] is False


def test_a_broken_reflect_pass_never_blocks_a_good_reply():
    understand = _understand(matches=[{"questionId": "rt1", "value": "Expansion of Data Use", "confidence": 0.9}])
    calls = [understand, "Got it, thanks.", "not json at all"]
    result = _run(calls)
    assert result["reply"] == "Got it, thanks."


def test_an_empty_bank_never_calls_the_model_at_all():
    """ModelProvider's own short-circuit — nothing left to ask about."""
    from govhub.engine.ai_provider import ModelProvider

    with patch.object(iig, "run_intake_interview_turn") as mock:
        result = ModelProvider().intake_interview_turn("hi", [], [], None, {})
    mock.assert_not_called()
    assert result["reply"] == ""
    assert result["matches"] == []


def test_a_model_exception_degrades_to_the_stub_reply():
    from govhub.engine.ai_provider import ModelProvider

    with patch.object(iig, "run_intake_interview_turn", side_effect=RuntimeError("boom")):
        result = ModelProvider().intake_interview_turn("hi", [], BANK, "rt1", ROUTING_CONTEXT)
    assert "connected AI provider" in result["reply"]
