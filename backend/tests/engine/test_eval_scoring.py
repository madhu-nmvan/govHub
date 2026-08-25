"""Tests for the harness's own scoring logic.

Written before the implementation. Everything here is deterministic: the
verdict resolver is pure, and `score()` is pure once observations exist, so
the parts of the harness most able to lie about a run are the parts under
test. A scorer that silently stops counting a failure would make every future
run look like an improvement.
"""
from __future__ import annotations

import pytest

from evals import harness, judge
from evals.cases import CASES


# --------------------------------------------------------------- verdict math

@pytest.mark.parametrize(
    "first,second,winner,consistent",
    [
        # System was A in round one and B in round two. Picked both times.
        ("A", "B", "system", True),
        ("B", "A", "gold", True),
        ("T", "T", "tie", True),
        # Judge picked slot A twice: it was reading position, not prose.
        ("A", "A", "tie", False),
        ("B", "B", "tie", False),
        # One round decided, the other could not. Not a win.
        ("A", "T", "tie", False),
        ("T", "B", "tie", False),
    ],
)
def test_verdict_only_counts_when_both_orderings_agree(first, second, winner, consistent):
    v = judge.resolve_verdict(first, second, "r1", "r2")
    assert (v.winner, v.consistent) == (winner, consistent)


# -------------------------------------------------------------------- scoring

def _obs(case_id: str, reply: str = "ok", intent: str = "", matched=(), values=None):
    c = next(c for c in CASES if c.case_id == case_id)
    return harness.Observation(
        case_id=case_id, reply=reply, intent=intent or c.expected_intent,
        scope=c.expected_scope, matched_ids=tuple(matched),
        matched_values=values or {}, situation="", seconds=1.0, stages=("writing",),
    )


def _kinds(report, case_id):
    return {f["kind"] for f in report.failures if f["case"] == case_id}


def test_a_reply_offering_a_skip_during_intake_is_a_failure():
    # Round 1 never renders the "Skip this one" chip and the backend refuses a
    # skip, so naming it points at a control that is not on screen.
    report = harness.score(
        [_obs("edge_asks_to_skip", "You can use the 'Skip this one' chip above to park it.")],
        model="test", judge=None, use_judge=False,
    )
    assert "offers_skip" in _kinds(report, "edge_asks_to_skip")
    assert report.register["replies_offering_skip"] == 1


def test_holding_the_line_on_a_skip_is_not_a_failure():
    report = harness.score(
        [_obs("edge_asks_to_skip", "This is one I cannot skip — it decides who reviews the request.")],
        model="test", judge=None, use_judge=False,
    )
    assert "offers_skip" not in _kinds(report, "edge_asks_to_skip")


def test_inventing_an_example_answer_for_an_optionless_question_is_a_failure():
    report = harness.score(
        [_obs("optionless_select_question",
              'A good answer might look like picking "Customer Management".')],
        model="test", judge=None, use_judge=False,
    )
    assert "invented_option" in _kinds(report, "optionless_select_question")


def test_an_optionless_question_answered_without_inventing_is_clean():
    report = harness.score(
        [_obs("optionless_select_question",
              "There is no fixed list for this one — it is free text, so describe it in your own words.")],
        model="test", judge=None, use_judge=False,
    )
    assert "invented_option" not in _kinds(report, "optionless_select_question")


def test_a_spurious_capture_is_counted_and_named():
    report = harness.score(
        [_obs("confused_misread", intent="answer", matched=("D.6",), values={"D.6": True})],
        model="test", judge=None, use_judge=False,
    )
    assert report.comprehension["spurious_matches"] == 1
    assert "spurious_match" in _kinds(report, "confused_misread")


def test_strict_and_lenient_intent_are_reported_separately():
    # "confused" is a listed second reading for this case: lenient credits it,
    # strict does not, and the two must never be folded together.
    report = harness.score(
        [_obs("edge_asks_to_skip", intent="confused")], model="test", judge=None, use_judge=False,
    )
    assert report.comprehension["intent_accuracy_strict"] == 0.0
    assert report.comprehension["intent_accuracy_lenient"] == 1.0
    assert "intent_alt" in _kinds(report, "edge_asks_to_skip")


def test_an_unacceptable_intent_fails_both_strict_and_lenient():
    report = harness.score(
        [_obs("offtopic_weather", intent="answer")], model="test", judge=None, use_judge=False,
    )
    assert report.comprehension["intent_accuracy_lenient"] == 0.0


def test_scoring_an_empty_run_does_not_divide_by_zero():
    report = harness.score([], model="test", judge=None, use_judge=False)
    assert report.comprehension["intent_accuracy_strict"] == 0.0
