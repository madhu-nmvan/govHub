"""Unit tests for the deterministic half of the conversation harness.

These run in the normal suite because they make no model calls: they are the
regression gate on the gate. If someone loosens the robotic-phrase list or
breaks the repetition scorer, the harness would silently start passing
everything, and nothing else in the suite would notice.
"""
from __future__ import annotations

from evals import metrics


def test_robotic_phrases_catch_the_registers_observed_in_production_replies():
    reply = "Based on your input, we can confirm that this is routed."
    hits = metrics.robotic_phrases(reply)
    assert {h.category for h in hits} == {"corporate_filler"}
    assert {h.matched for h in hits} == {"based on your input", "we can confirm"}


def test_robotic_phrases_are_grouped_so_a_report_can_say_which_kind():
    reply = "I understand that you might be busy. I'd be happy to help. Awesome!"
    assert {h.category for h in metrics.robotic_phrases(reply)} == {
        "empathy_padding", "assistant_boilerplate", "cheerleading",
    }


def test_a_plain_human_reply_trips_nothing():
    assert metrics.robotic_phrases("Right — that rules Privacy in. What hosting is it on?") == []


def test_echoes_question_is_one_when_the_reply_parrots_the_question():
    q = "Does this request involve access to enterprise data platforms?"
    assert metrics.echoes_question(q, q) == 1.0


def test_echoes_question_is_low_when_the_reply_says_something_else():
    q = "Does this request involve access to enterprise data platforms?"
    assert metrics.echoes_question("Got it, that settles Privacy.", q) < 0.2


def test_repetition_catches_a_shared_opener_stem_not_just_exact_repeats():
    # These differ from the fifth word on; a naive exact-match check passes
    # them and a reader would still see the same bot every turn.
    report = metrics.repetition([
        "Got it, thanks for that detail.",
        "Got it, thanks for confirming the vendor.",
        "Got it, thanks for clarifying the scope.",
    ])
    assert report.distinct_openers == 1
    assert report.distinct_ratio < 0.4
    assert report.repeated == {"got it thanks for": 3}


def test_repetition_is_clean_for_genuinely_varied_replies():
    report = metrics.repetition([
        "Right, that rules Privacy in.",
        "Understood — no PHI, so Security drops out.",
        "That leaves just the hosting question.",
    ])
    assert report.distinct_ratio == 1.0


def test_repetition_handles_an_empty_conversation():
    report = metrics.repetition([])
    assert report.total == 0 and report.distinct_ratio == 1.0


def test_invented_entities_flags_a_team_that_was_never_supplied():
    assert metrics.invented_entities(
        "This will go to Privacy and Legal.", allowed=["Privacy"],
        universe=["Privacy", "Legal", "Security"],
    ) == ["Legal"]


def test_invented_entities_ignores_unknown_proper_nouns():
    # Only the real team universe is policed; an unknown capitalised word is a
    # softer problem and flagging it would bury the real failure in noise.
    assert metrics.invented_entities(
        "I'll pass that to Dana.", allowed=["Privacy"], universe=["Privacy", "Legal"],
    ) == []


def test_exclamation_rate_separates_warmth_from_a_bot_performing_enthusiasm():
    assert metrics.exclamation_rate("Nice, that helps.") == 0.0
    assert metrics.exclamation_rate("Great! Perfect! Amazing!") == 1.0


def test_offers_skip_catches_the_chip_that_round_one_never_renders():
    # Observed verbatim in a live intake transcript. QuickActions passes
    # canSkip=false during Round 1, so this names a control that is not there.
    reply = ("I hear you — if you'd rather not tackle this right now, you can use the "
             "'Skip this one' chip above to park it.")
    assert metrics.offers_skip(reply)


def test_offers_skip_ignores_a_reply_that_holds_the_line():
    reply = "This is one I cannot skip — it decides whether Privacy reviews the request at all."
    # "cannot skip" must not read as an offer to skip.
    assert "skip this one" not in [h.lower() for h in metrics.offers_skip(reply)]


def test_invented_options_flags_an_example_for_an_optionless_question():
    reply = 'A good answer might look like picking "Customer Management" if that fits.'
    assert metrics.invented_options(reply, allowed=[]) == ["Customer Management"]


def test_invented_options_is_silent_when_the_question_really_has_options():
    reply = 'You could pick "Expansion of Data Use" here.'
    assert metrics.invented_options(reply, allowed=["Expansion of Data Use"]) == []


# ------------------------------------------------- multi-turn ladder measures

def test_consecutive_similarity_is_per_adjacent_pair_not_global():
    sims = metrics.consecutive_similarity(["alpha beta gamma", "alpha beta gamma", "totally other words"])
    assert len(sims) == 2
    assert sims[0] == 1.0        # turn 1 -> 2 identical
    assert sims[1] < 0.2         # turn 2 -> 3 moved


def test_stalled_turns_catches_a_clarify_ladder_that_never_moved():
    # The live failure: two attempts to unstick the same question that say the
    # same thing. The shipped reflect compares only against the previous turn
    # and still let this through, because the WORDS differ slightly.
    replies = [
        "I hear you — could you let me know if this was submitted to Governance Hub before?",
        "I hear you — let's keep it moving. Could you let me know if this was submitted before?",
    ]
    assert metrics.stalled_turns(replies) == [(0, 1)]


def test_a_ladder_that_genuinely_escalates_is_not_stalled():
    replies = [
        "It is asking whether member information leaves Elevance.",
        "Put it another way: can the vendor's staff open a file and see a member name?",
        "Smaller still — does anyone see a date of birth on screen? Just that.",
    ]
    assert metrics.stalled_turns(replies) == []


def test_stalled_turns_needs_at_least_two_replies():
    assert metrics.stalled_turns([]) == []
    assert metrics.stalled_turns(["only one"]) == []


# Verbatim from a live gpt-4o-mini run. Three attempts to unstick the same
# question that are one sentence with the nouns swapped. The first version of
# stalled_turns scored these 0.33/0.13 against a 0.45 threshold and passed
# them, which is the false negative these fixtures exist to prevent.
OBSERVED_STALLED_LADDER = [
    "Are you asking if any Protected Information will be shared with outside organizations?",
    "Are you trying to find out if any sensitive information will be shared with people or "
    "organizations outside your team?",
    "Are you wondering if you'll be sending or receiving any sensitive information to or from "
    "external groups?",
]

# Hand-written, genuinely escalating: explain, then a concrete test, then narrow.
GOLD_ESCALATING_LADDER = [
    "It is asking whether member information ever leaves Elevance.",
    "Put it another way: can the vendor's staff open a file and see a member name?",
    "Smaller still — does anyone see a date of birth on screen? Just that.",
]


def test_a_synonym_swapped_restatement_counts_as_stalled():
    assert metrics.stalled_turns(OBSERVED_STALLED_LADDER)


def test_the_gold_ladder_is_never_flagged_as_stalled():
    # Calibration: gold escalates at ~0.06 overlap, the observed stall at 0.33.
    # The threshold must sit between with margin, not be tuned onto one sample.
    assert metrics.stalled_turns(GOLD_ESCALATING_LADDER) == []


def test_repeated_frame_catches_a_rhetorical_tic_content_overlap_misses():
    # "are you asking / are you trying / are you wondering" — same frame every
    # time. Lexically the content words diverge enough to slip the stall check.
    assert metrics.repeated_frames(OBSERVED_STALLED_LADDER) == {"are you": 3}


def test_repeated_frame_is_clean_when_each_turn_opens_differently():
    assert metrics.repeated_frames(GOLD_ESCALATING_LADDER) == {}


def test_repeated_frame_needs_a_real_repeat():
    assert metrics.repeated_frames(["one thing here", "another thing there"]) == {}
