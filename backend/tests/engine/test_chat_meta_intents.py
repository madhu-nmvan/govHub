"""Asking ABOUT the form, rather than answering it.

"2 questions left" is a dead end without a way to ask which two, and the
answer is a list `node_chat_turn` already holds — so these intents are
deterministic and run BEFORE any model call, exactly like the skip and
not-available quick actions beside them.

The test that matters most here is the last one. Every branch after these
reads the message as an answer to the question on screen, so a phrase matched
too eagerly does not merely misfire — it files somebody's sentence as their
answer to "Is PHI involved?" and moves on. Whole-message matching is what
prevents that, and `test_a_real_answer_containing_those_words_is_still_an_answer`
is the assertion that keeps it honest.
"""
from __future__ import annotations

from unittest.mock import patch

from govhub.engine.graph import submission_graph as sg
from govhub.engine.question_bank import BankQuestion


def _q(qid: str, text: str, **kw) -> BankQuestion:
    return BankQuestion(
        question_id=qid,
        text=text,
        type=kw.get("type", "text"),
        required=True,
        evidence_hints=[],
        options=kw.get("options", []),
        help_text=kw.get("help_text"),
        conversational_text=kw.get("conversational_text"),
    )


BANK = [
    _q("gov", "GOV Number", help_text="The governance hub assigns this."),
    _q("phi", "Does it involve PHI?", conversational_text="Does this touch patient data?"),
]


def _state(**over) -> dict:
    base = {
        "answers": [{"questionId": "x", "value": "v"}],
        "routing": {"complete": True},
        "probed_question_ids": ["already"],
        "digressions": 2,
        "clarify_rounds": {"phi": 1},
        "pending_input": {"message": "", "currentQuestionId": "phi"},
        "team_questions": [],
    }
    base.update(over)
    return base


def _turn(message: str, bank=BANK, state=None):
    """One chat turn with the pending bank stubbed.

    No provider is stubbed here deliberately: these intents return before any
    model is reached, so if one of them ever stopped short-circuiting, this
    would try to make a real call and fail loudly rather than quietly passing.
    """
    st = state or _state()
    st["pending_input"] = {**st["pending_input"], "message": message}
    with patch.object(sg, "pending_bank", return_value=bank):
        return sg.node_chat_turn(st)


# ---------------------------------------------------------------------------
# What is left
# ---------------------------------------------------------------------------


def test_asking_what_is_left_lists_the_questions_by_name():
    out = _turn("what's left")
    assert "2 questions left" in out["last_reply"]
    # The readable rewrite wins where there is one; the raw field name where
    # there is not. Both must actually appear — a count was the whole problem.
    assert "GOV Number" in out["last_reply"]
    assert "Does this touch patient data?" in out["last_reply"]


def test_the_help_text_rides_along_so_gov_number_answers_itself():
    """The question Adnan asked out loud twice. The hub assigns the number, so
    the answer is on screen rather than something to go and find."""
    assert "The governance hub assigns this." in _turn("what is left")["last_reply"]


def test_one_question_left_is_not_described_in_the_plural():
    out = _turn("what questions are left", bank=[BANK[0]])
    assert "There is 1 question left:" in out["last_reply"]


def test_nothing_outstanding_says_so_rather_than_listing_nothing():
    assert "Nothing is outstanding" in _turn("what's left", bank=[])["last_reply"]


def test_a_long_bank_is_capped_and_says_it_was_capped():
    """Silent truncation reads as "that is all of them"."""
    big = [_q(f"q{i}", f"Question {i}") for i in range(14)]
    reply = _turn("list the remaining questions", bank=big)["last_reply"]
    assert "Question 9" in reply
    assert "Question 13" not in reply
    assert "and 4 more in Form view" in reply


# ---------------------------------------------------------------------------
# What it will not do
# ---------------------------------------------------------------------------


def test_it_refuses_to_invent_answers_and_says_why():
    out = _turn("can you answer these for me")
    assert "can't answer these for you" in out["last_reply"]
    # The reason is the point: an invented answer has no author, and a team
    # acting on one cannot tell. Refusing without saying so reads as a bug.
    assert "filed with who gave it" in out["last_reply"]
    # It still helps — the list follows the refusal.
    assert "GOV Number" in out["last_reply"]


def test_no_meta_intent_ever_records_an_answer_or_spends_a_probe():
    """A question about the form must cost nothing. These counters gate the
    interview agent's behaviour, so a meta turn that touched them would change
    how the NEXT real answer is handled."""
    before = _state()
    for message in ("what's left", "can you answer these for me"):
        out = _turn(message, state=_state())
        assert out["last_captured"] == []
        assert out["answers"] == before["answers"]
        assert out["probed_question_ids"] == before["probed_question_ids"]
        assert out["digressions"] == before["digressions"]
        assert out["clarify_rounds"] == before["clarify_rounds"]
        assert out["last_draft"] is None
        assert out["pending_input"] is None


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------


def test_a_real_answer_containing_those_words_is_still_an_answer():
    """Whole-message matching, never substrings.

    "What is the GOV number for this renewal?" is somebody talking about their
    renewal. Swallowing it as a request for help would leave the field blank
    and tell them their question had been answered. If this ever fails, the
    matching has been loosened and real answers are being eaten.
    """
    sentences = [
        "What is the GOV number for this renewal?",
        "I asked procurement what is left to do and they said nothing",
        "Can you answer these for me is what my manager asked, but I have the data",
    ]
    for sentence in sentences:
        with patch.object(sg, "pending_bank", return_value=BANK):
            st = _state()
            st["pending_input"] = {**st["pending_input"], "message": sentence}
            # A real answer must reach the interview agent. Patching it to
            # raise proves the message got past the deterministic branches
            # rather than being handled by them.
            with patch.object(sg, "get_ai_provider") as get_provider:
                get_provider.return_value.team_interview_turn.side_effect = RuntimeError("reached the agent")
                get_provider.return_value.intake_interview_turn.side_effect = RuntimeError("reached the agent")
                try:
                    sg.node_chat_turn(st)
                except RuntimeError as exc:
                    assert "reached the agent" in str(exc)
                else:
                    raise AssertionError(f"{sentence!r} was swallowed by a meta intent")


def test_the_intents_can_be_switched_off_in_one_line():
    """Insurance for demo week: a flag, not a rollback."""
    with patch.object(sg, "ENABLE_CHAT_META_INTENTS", False):
        with patch.object(sg, "pending_bank", return_value=BANK):
            st = _state()
            st["pending_input"] = {**st["pending_input"], "message": "what's left"}
            with patch.object(sg, "get_ai_provider") as get_provider:
                get_provider.return_value.team_interview_turn.side_effect = RuntimeError("reached the agent")
                get_provider.return_value.intake_interview_turn.side_effect = RuntimeError("reached the agent")
                try:
                    sg.node_chat_turn(st)
                except RuntimeError as exc:
                    assert "reached the agent" in str(exc)
                else:
                    raise AssertionError("the flag did not switch the intents off")
