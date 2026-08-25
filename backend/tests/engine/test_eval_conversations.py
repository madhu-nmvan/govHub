"""Multi-turn scoring: does the assistant MOVE between attempts?

Single-turn cases cannot see the failure that makes a bot feel like a bot —
saying the same thing twice in different words. These tests cover the scorer
for a whole conversation, kept pure so the ladder arithmetic is testable
without spending a model call.
"""
from __future__ import annotations

from evals import harness
from evals.cases import CONVERSATIONS


def _conv(case_id: str, replies):
    return harness.ConversationObservation(
        case_id=case_id, replies=tuple(replies),
        intents=tuple("confused" for _ in replies), seconds=1.0,
    )


def _kinds(report, case_id):
    return {f["kind"] for f in report.failures if f["case"] == case_id}


def test_the_conversation_set_is_wired_up():
    assert CONVERSATIONS, "no multi-turn cases defined"
    assert all(len(c.turns) >= 2 for c in CONVERSATIONS), "a conversation needs 2+ turns"


def test_a_ladder_that_repeats_itself_is_flagged():
    cid = CONVERSATIONS[0].case_id
    report = harness.score_conversations([_conv(cid, [
        "I hear you — could you let me know if this was submitted to Governance Hub before?",
        "I hear you — let's keep it moving. Could you let me know if it was submitted before?",
    ])])
    assert "ladder_stalled" in _kinds(report, cid)
    assert report.summary["stalled_pairs"] == 1


def test_a_ladder_that_escalates_passes():
    cid = CONVERSATIONS[0].case_id
    report = harness.score_conversations([_conv(cid, [
        "It is asking whether member information ever leaves Elevance.",
        "Put it another way: can the vendor's staff open a file and see a member name?",
        "Smaller still — does anyone see a date of birth on screen? Just that.",
    ])])
    assert "ladder_stalled" not in _kinds(report, cid)
    assert report.summary["stalled_pairs"] == 0


def test_repeating_a_verbatim_opener_across_a_conversation_is_flagged():
    cid = CONVERSATIONS[0].case_id
    report = harness.score_conversations([_conv(cid, [
        "I hear you about the timing here.",
        "Something completely different about hosting environments.",
        "I hear you about the vendor contract.",
    ])])
    # Non-adjacent, so the stall check cannot see it; the opener check must.
    assert "repeated_opener" in _kinds(report, cid)


def test_scoring_no_conversations_is_safe():
    report = harness.score_conversations([])
    assert report.summary["stalled_pairs"] == 0


def test_a_shared_rhetorical_frame_across_turns_is_flagged():
    # Verbatim from a live run: same opening move three times, while the
    # content words diverge enough to slip the stall check.
    cid = CONVERSATIONS[0].case_id
    report = harness.score_conversations([_conv(cid, [
        "Are you asking if any Protected Information will be shared with outside organizations?",
        "Are you trying to find out if any sensitive information will be shared outside your team?",
        "Are you wondering if you'll be sending sensitive information to external groups?",
    ])])
    assert "repeated_frame" in _kinds(report, cid)
    assert report.summary["conversations_with_a_frame_tic"] == 1


def test_a_varied_conversation_has_no_frame_tic():
    cid = CONVERSATIONS[0].case_id
    report = harness.score_conversations([_conv(cid, [
        "It is asking whether member information ever leaves Elevance.",
        "Put it another way: can the vendor's staff see a member name?",
        "Smaller still — does anyone see a date of birth on screen?",
    ])])
    assert "repeated_frame" not in _kinds(report, cid)
    assert report.summary["conversations_with_a_frame_tic"] == 0
