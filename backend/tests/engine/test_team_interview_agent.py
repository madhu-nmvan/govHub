"""The Round 2 conversational agent (app/ai/team_interview_graph.py).

Same discipline as test_interview_agent.py — the model and the judge are
always stubbed, because what is under test is OUR branching (situation
detection, the probe-once rule, the reflect/recompose loop, the degrade
paths), never a live model's mood on the day. `chat_completion` is patched
with a call-ORDERED side_effect list here, because unlike the Round 1 agent
this one makes more than one model call per turn (understand, compose, and
sometimes reflect + a recompose) — a single canned `return_value` cannot
stand in for a pipeline.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from govhub.engine.ai import team_interview_graph as tig
from govhub.engine.question_bank import BankQuestion


def _q(qid: str, text: str, type_: str, options=None) -> BankQuestion:
    return BankQuestion(
        question_id=qid, text=text, type=type_, required=True, evidence_hints=[], options=options or []
    )


BANK = [
    _q("h1", "Where is it hosted?", "select", ["Vendor Hosted", "Internal"]),
    _q("d1", "What data classes does it touch?", "text"),
]

TEAM_CONTEXT = {
    "byQuestion": {
        "h1": [
            {
                "teamId": "ai_program_office",
                "teamName": "AI Program Office",
                "engagement": "approver",
                "slaHours": 360,
                "riskTier": "MED",
                "remaining": 2,
            },
            {
                "teamId": "compliance_technology",
                "teamName": "Compliance - Technology",
                "engagement": "approver",
                "slaHours": 360,
                "riskTier": "MED",
                "remaining": 1,
            },
        ],
        "d1": [
            {
                "teamId": "compliance_technology",
                "teamName": "Compliance - Technology",
                "engagement": "approver",
                "slaHours": 360,
                "riskTier": "MED",
                "remaining": 1,
            }
        ],
    },
    "teams": [
        {
            "teamId": "ai_program_office",
            "teamName": "AI Program Office",
            "engagement": "approver",
            "slaHours": 360,
            "riskTier": "MED",
            "remaining": 2,
        },
        {
            "teamId": "compliance_technology",
            "teamName": "Compliance - Technology",
            "engagement": "approver",
            "slaHours": 360,
            "riskTier": "MED",
            "remaining": 1,
        },
    ],
}


def _understand(scope="on_task", intent="answer", matches=None) -> str:
    return json.dumps({"scope": scope, "intent": intent, "matches": matches or []})


def _run(calls: list, current_question_id: str = "h1", **kwargs):
    """`calls` is the raw text each successive `chat_completion` invocation
    should return, in order: [understand, compose, reflect, (recompose,
    reflect2), ...]. A reflect call that is never reached is simply never
    consumed."""
    with patch.object(tig, "chat_completion", side_effect=calls):
        return tig.run_team_interview_turn(
            "a message", [], BANK, current_question_id, TEAM_CONTEXT, **kwargs
        )


def _judge_for(question_id: str, on_topic: bool, score: float = 0.3):
    return patch(
        "govhub.engine.ai.matching.judge_batch", return_value={question_id: {"score": score, "onTopic": on_topic}}
    )


def _ok_reflect() -> str:
    return json.dumps({"ok": True, "issue": ""})


def test_a_captured_answer_is_validated_and_marks_progress():
    understand = _understand(matches=[{"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9}])
    result = _run([understand, "Vendor-hosted, got it — and that's the last thing AI Program Office needed.", _ok_reflect()])

    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["h1"]
    assert "AI Program Office" in result["reply"]


def test_a_capture_that_closes_out_every_pending_question_reads_as_done():
    """Both bank questions satisfied in one message — nothing left after.
    Verified from the compose prompt itself, not inferred: `progress_done`
    vs `progress_more` is exactly the distinction between "nice work, done"
    and "next up is —", and getting it wrong reads as either premature or
    like the assistant didn't notice the interview just finished."""
    understand = _understand(
        matches=[
            {"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9},
            {"questionId": "d1", "value": "PHI", "confidence": 0.9},
        ]
    )
    seen_prompts = []

    def fake_chat_completion(system, user, **kw):
        seen_prompts.append(user)
        return {1: understand, 2: "That's everything — nice work."}.get(len(seen_prompts), _ok_reflect())

    with patch.object(tig, "chat_completion", side_effect=fake_chat_completion):
        with patch("govhub.engine.ai.matching.judge_batch", return_value={"d1": {"score": 0.8, "onTopic": True}}):
            result = tig.run_team_interview_turn("a message", [], BANK, "h1", TEAM_CONTEXT)

    assert result["currentAnswered"] is True
    assert {m["questionId"] for m in result["matches"]} == {"h1", "d1"}
    # The SITUATION the graph computed, not the prompt's literal formatting.
    # This used to assert on the substring "SITUATION: progress_done" inside
    # the compose prompt, which pinned the prompt's LAYOUT rather than the
    # decision — so rewriting the prompt to read as a conversation (the whole
    # point of the rewrite) broke a test that had no opinion about behaviour.
    assert result["situation"] == "progress_done"


def test_an_off_topic_answer_is_probed_and_kept_out_of_the_record():
    # Must be the TEXT question — a select/boolean/number match is on-topic
    # by construction (matching.py) the instant it survives type validation,
    # so only text/date ever reach the judge and can come back off-topic.
    understand = _understand(
        matches=[{"questionId": "d1", "value": "sometime next quarter", "confidence": 0.6}]
    )
    with _judge_for("d1", on_topic=False):
        result = _run(
            [understand, "That's the timing — I still need the data classes.", _ok_reflect()],
            current_question_id="d1",
        )

    assert result["matches"] == [], "an off-topic value became an answer of record"
    assert result["currentAnswered"] is False
    assert result["probedQuestionIds"] == ["d1"]


def test_a_weak_answer_is_taken_at_face_value_once_the_ladder_is_spent():
    """The escape hatch from the clarify loop that is NOT the skip button.

    Two real attempts to explain, and then the submitter's own words are
    recorded exactly as written, carrying their own low relevance score. That
    score is what tells a reviewer to look closely — which is a far more
    honest outcome than an assistant that keeps asking until they give up.
    """
    understand = _understand(matches=[{"questionId": "d1", "value": "not sure honestly", "confidence": 0.4}])
    with _judge_for("d1", on_topic=False):
        result = _run(
            [understand, "Got it, thanks.", _ok_reflect()],
            current_question_id="d1",
            clarify_rounds={"d1": tig._CLARIFY_BEFORE_ACCEPT},
        )
    assert result["currentAnswered"] is True
    assert [m["questionId"] for m in result["matches"]] == ["d1"]


def test_the_model_can_never_ask_to_skip_a_question():
    """The single most important guarantee in this module.

    `skip` is not in the intent vocabulary, so there is nothing for the model
    to emit and nothing for the caller to act on. A submitter who types
    "skip" is engaging with the question, and gets helped rather than moved
    past — the only real skip is a deterministic UI action that never reaches
    this graph at all.
    """
    understand = _understand(intent="skip")  # a model that ignored the prompt
    result = _run([understand, "Let me put that differently.", _ok_reflect()])
    assert result["action"] == "none", "a skip action survived into the result"
    assert result["intent"] == "other", "an unknown intent must clamp to other, not pass through"
    assert result["situation"] == "clarify_explain", "a skip request must climb the ladder"


def test_dont_know_climbs_the_ladder_instead_of_ending_the_exchange():
    understand = _understand(intent="dont_know")
    result = _run([understand, "No problem — here's what it's really asking.", _ok_reflect()])
    assert result["action"] == "none"
    assert result["intent"] == "dont_know", "the intent still reaches the caller for tone"
    assert result["situation"] == "clarify_explain"
    assert result["clarifyRounds"] == {"h1": 1}


def test_confusion_escalates_through_a_new_rung_each_time():
    """Three attempts, three DIFFERENT strategies — rephrase, then a worked
    example, then resolve. An assistant that says the same thing three times
    is not being patient, it is stonewalling."""
    seen = []
    for expected in ("clarify_explain", "clarify_example", "clarify_resolve"):
        result = _run(
            [_understand(intent="confused"), "Different angle this time.", _ok_reflect()],
            clarify_rounds={"h1": len(seen)},
        )
        seen.append(result["situation"])
        assert result["situation"] == expected, f"rung {len(seen)} was {result['situation']}"
    assert len(set(seen)) == 3, "the ladder repeated a rung instead of escalating"


def test_being_confused_never_spends_the_off_topic_drift_budget():
    """Two different counters on purpose. Someone wrestling with a question is
    engaged with it; someone chatting about lunch is not. Collapsing them
    would let three honest 'I don't understand' turns exhaust the drift
    budget and get the submitter told to contact their governance lead."""
    result = _run(
        [_understand(intent="confused"), "Let me try that another way.", _ok_reflect()],
        digressions=tig._DIGRESSION_BUDGET + 1,
    )
    assert result["situation"] == "clarify_explain", "confusion was treated as drift"
    assert result["scope"] != "off_topic"


def test_answering_a_question_clears_its_own_clarify_counter():
    """Otherwise a submitter who struggled with one question would arrive at
    the next one already partway up the ladder, and get a worked example in
    reply to a perfectly ordinary first answer."""
    understand = _understand(matches=[{"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9}])
    result = _run([understand, "Vendor-hosted, got it.", _ok_reflect()], clarify_rounds={"h1": 2})
    assert result["currentAnswered"] is True
    assert "h1" not in result["clarifyRounds"]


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
        digressions=tig._DIGRESSION_BUDGET + 1,
    )
    assert "governance contact" in result["reply"]


def test_team_context_reaches_the_compose_prompt():
    """The whole point of this module: the model sees WHO is asking and WHY,
    not just question text. If the real team names and SLA never reach the
    compose prompt, nothing about the reply can be grounded in them."""
    understand = _understand(matches=[{"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9}])
    seen_prompts = []

    def fake_chat_completion(system, user, **kw):
        seen_prompts.append(user)
        if len(seen_prompts) == 1:
            return understand
        if len(seen_prompts) == 2:
            return "Vendor-hosted, got it."
        return _ok_reflect()

    with patch.object(tig, "chat_completion", side_effect=fake_chat_completion):
        tig.run_team_interview_turn("a message", [], BANK, "h1", TEAM_CONTEXT)

    compose_prompt = seen_prompts[1]
    assert "AI Program Office" in compose_prompt
    assert "Compliance - Technology" in compose_prompt
    assert "15 business day" in compose_prompt  # 360h / 24



# The reflect -> recompose loop (a second full model call checking compose's
# own reply, with one bounded retry) was removed: on a decomposed question a
# live turn ran understand -> judge_coverage -> judge_batch -> compose ->
# reflect(-> compose again) — 5-6 sequential model calls, 20-40 seconds, and
# the actual cause of turns that looked permanently stuck. `_node_decide`
# already re-validates every fact a reply is allowed to state before compose
# runs, so reflect was never the thing catching a WRONG claim — only
# phrasing, at a cost of a full extra round-trip on every single turn. The
# two tests that lived here (`..._gets_exactly_one_recompose`,
# `..._bounded_to_one_retry`) tested that mechanism directly and are gone
# with it, not fixed to pass — there is no recompose loop to bound any more.


def test_an_empty_composed_reply_falls_back_to_something_true():
    understand = _understand(matches=[{"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9}])
    calls = [understand, "", "", ""]
    result = _run(calls)
    assert result["reply"], "a turn must never end with nothing to say"


def test_an_understand_failure_degrades_without_crashing():
    with patch.object(tig, "chat_completion", side_effect=RuntimeError("provider down")):
        result = tig.run_team_interview_turn("hello", [], BANK, "h1", TEAM_CONTEXT)
    assert result["currentAnswered"] is False
    assert result["matches"] == []
    assert result["reply"], "a failed turn must still say something"


@pytest.mark.parametrize("bad", ["", "not json at all", '{"matches": "wrong type"}'])
def test_malformed_understand_output_never_produces_an_answer(bad):
    result = _run([bad, "Let's try that again.", _ok_reflect()])
    assert result["matches"] == []
    assert result["currentAnswered"] is False


def test_a_broken_reflect_pass_never_blocks_a_good_reply():
    """The safety net failing must not become a second point of failure."""
    understand = _understand(matches=[{"questionId": "h1", "value": "Vendor Hosted", "confidence": 0.9}])
    calls = [understand, "Vendor-hosted, got it.", "not json at all"]
    result = _run(calls)
    assert result["reply"] == "Vendor-hosted, got it."


def test_an_empty_bank_never_calls_the_model_at_all():
    """ModelProvider's own short-circuit — nothing left to ask about."""
    from govhub.engine.ai_provider import ModelProvider

    with patch.object(tig, "run_team_interview_turn") as mock:
        result = ModelProvider().team_interview_turn("hi", [], [], None, {})
    mock.assert_not_called()
    assert result["reply"] == ""
    assert result["matches"] == []


# ---------------------------------------------------------------------------
# The draft — an answer the assistant PROPOSES, never one it records
# ---------------------------------------------------------------------------


def _draft(can=True, value="Vendor Hosted", rationale="you said it runs on the vendor's cloud") -> str:
    return json.dumps({"canDraft": can, "value": value, "rationale": rationale})


def test_the_top_rung_offers_a_draft_the_submitter_can_edit():
    """Round 3 on a draftable question. The draft is returned as structured
    data, NOT applied — it becomes an answer only when they press send."""
    calls = [_understand(intent="confused"), _draft(), "Here's my best read — correct anything off.", _ok_reflect()]
    result = _run(calls, current_question_id="d1", clarify_rounds={"d1": 2})

    assert result["situation"] == "clarify_resolve"
    assert result["draft"] is not None
    assert result["draft"]["questionId"] == "d1"
    assert result["draft"]["value"] == "Vendor Hosted"
    assert result["draft"]["rationale"]
    assert result["matches"] == [], "a draft must never become an answer of record on its own"
    assert result["currentAnswered"] is False


def test_a_draft_the_model_refuses_to_make_is_not_invented():
    calls = [_understand(intent="confused"), _draft(can=False, value=None), "Let me ask this a different way.", _ok_reflect()]
    result = _run(calls, current_question_id="d1", clarify_rounds={"d1": 2})
    assert result["draft"] is None


def test_a_draft_that_fails_validation_is_dropped_rather_than_shown():
    """h1 is a select with a fixed option list. A card offering an option that
    is not on it would be worse than no card — the turn silently falls back to
    narrowing instead."""
    calls = [
        _understand(intent="confused"),
        _draft(value="Somewhere In The Middle"),  # not one of h1's options
        "Let me narrow this down for you.",
        _ok_reflect(),
    ]
    result = _run(calls, current_question_id="h1", clarify_rounds={"h1": 2})
    assert result["draft"] is None


def test_a_high_stakes_question_never_reaches_the_draft_node_at_all():
    """Not merely refused — never asked. The router checks eligibility before
    spending a model call, so the ONLY calls are understand/compose (no
    reflect hop any more — see the note above the removed recompose tests).
    If a draft call were attempted, side_effect would hand it the compose
    text and the sequence would desync."""
    phi_bank = [_q("p1", "Will PHI be collected, used, or disclosed?", "text")]
    calls = [_understand(intent="confused"), "Does the system ever show member names?"]
    with patch.object(tig, "chat_completion", side_effect=calls) as mock:
        result = tig.run_team_interview_turn(
            "not sure", [], phi_bank, "p1", {"byQuestion": {}, "teams": []}, clarify_rounds={"p1": 2}
        )
    assert result["draft"] is None
    assert mock.call_count == 2, "an extra model call means the draft node ran on a PHI question"


def test_the_draft_prompt_is_told_only_what_the_submitter_already_said():
    """The one guardrail that keeps a draft honest: it may reorganise what it
    was told and nothing else."""
    seen = []

    def capture(system, user, **kw):
        seen.append((system, user))
        return {1: _understand(intent="confused"), 2: _draft()}.get(len(seen), _ok_reflect())

    with patch.object(tig, "chat_completion", side_effect=capture):
        tig.run_team_interview_turn(
            "no idea", [], BANK, "d1", TEAM_CONTEXT,
            clarify_rounds={"d1": 2},
            answered_summary=[{"text": "Where is it hosted?", "value": "Vendor Hosted"}],
        )

    draft_system, draft_user = seen[1]
    assert "Never invent" in draft_system
    assert "Vendor Hosted" in draft_user, "the draft was not given what the submitter already said"
