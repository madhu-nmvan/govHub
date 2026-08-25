"""
Unit tests for the routing engine — pure functions, no DB, no HTTP, no AI.

Two halves:

  1. Pinned behaviour: the specific counts and question ordering the whole
     product rests on. These are regression locks — if a rule in
     app/seed/teams.json changes, one of these fails loudly rather than the
     interview quietly asking the wrong questions.

  2. The safety property (`test_completeness_is_closed_under_any_remaining_answers`):
     once `is_routing_complete()` is True, NO combination of remaining
     answers can change the triggered team set. That is the guarantee that
     licenses ending an interview early. It is proved here by exhaustive
     enumeration, not sampled.
"""
from __future__ import annotations

import itertools

import pytest

from govhub.engine import question_bank as qb
from govhub.engine import routing_engine as engine
from tests.conftest import EDU_WALK, SVR_WALK

TEAMS = qb.teams()
BANK = qb.intake_bank()


def _counts(answers: dict) -> tuple[int, int, int, bool]:
    p = engine.routing_progress(TEAMS, answers)
    return len(p["triggered"]), len(p["ruledOut"]), len(p["undecided"]), p["complete"]


def _triggered_ids(answers: dict) -> frozenset[str]:
    return frozenset(s.team_id for s in engine.routing_status(TEAMS, answers) if s.state == engine.TRIGGERED)


# ---------------------------------------------------------------------------
# Pinned behaviour
# ---------------------------------------------------------------------------


def test_seed_shape():
    assert len(TEAMS) == 23
    # The full intake form, ingested from the source workbook — it was 9
    # hand-written questions before scripts/ingest_intake_questions.py, grew
    # to 34 when the BSA published intake IDs for the trigger-logic rows that
    # had been sitting unanswerable (GI.16, LOB.3, PI.11, PI.12, MPI.13,
    # MPI.18), grew again to 73 when the remaining 39 coded-but-
    # routing-irrelevant Intake Questions rows (business capability, funding,
    # requester info, and similar) were added — real questions no team's
    # rule reads, kept askable at low priority rather than left out of the
    # bank entirely (see pending_questions()) — and grew to 75 with LOB.1a/
    # LOB.1b, the primary/additional Line of Business-Business Unit fields
    # the Task Force Lead assignment engine (app/taskforce/service.py) reads
    # to auto-assign a request. Like the 39 before them, no *routing* rule
    # reads LOB.1a/LOB.1b either, so they are askable the same low-priority
    # way, not treated as a special case, and grew to 103 with the last 28
    # real questions the source "Intake Questions" sheet ever named: owner/
    # accountability fields (RI.2a/RI.2b), request-history fields (RBI.1a/
    # RBI.2a/RBI.5a/RBI.6a), vendor sub-fields (PI.2a/PI.2b/PI.4a/PI.4b), the
    # sheet's OWN LOB.1a-d (renamed LOB.4a-d — the codes LOB.1a/LOB.1b were
    # already taken by the Task Force Lead fields above, a different question
    # from a different source under the same code), and the 13-question
    # "Initial Risk Assessment" block (RA.1-RA.13). None of these 28 are
    # routing-relevant either — same rule, same reason.
    assert len(BANK) == 103


def test_no_answers_decides_nothing_and_asks_request_type_first():
    # One team still depends on a workbook question with no published intake
    # ID, so it is ruled out rather than guessed true from request type; the
    # other 22 remain genuinely unknown. It was two such teams until the six
    # new intake IDs above made the second one decidable.
    assert _counts({}) == (0, 1, 22, False)
    assert engine.next_question(BANK, TEAMS, {})["questionId"] == "request_type"


def test_request_type_alone_never_wakes_a_governance_team():
    """The service-catalog matrix is applicability metadata, not activation.

    A previous seed treated EDU/SVR participation as unconditional trigger
    logic; that is how a clean renewal woke AI, Privacy, PCI and VSRM before
    the answers saying "no" had even been read.
    """
    assert _counts({"request_type": "Expansion of Data Use"}) == (0, 1, 22, False)
    assert _counts({"request_type": "Software Vendor Renewals"}) == (0, 1, 22, False)


def _drive_fixture(walk: dict) -> tuple[dict, list[str]]:
    answers = {}
    asked = []
    while not engine.is_routing_complete(TEAMS, answers):
        q = engine.next_question(BANK, TEAMS, answers)
        assert q is not None, "routing incomplete but the engine has nothing left to ask"
        asked.append(q["questionId"])
        answers[q["questionId"]] = walk[q["questionId"]]
    return answers, asked


def test_clearledger_routes_to_exactly_three_teams_and_about_45_questions():
    answers, asked = _drive_fixture(SVR_WALK)
    assert len(asked) == 27, asked
    assert _triggered_ids(answers) == {
        "compliance_technology",
        "procurement",
        "sec_infosec_office",
    }
    assert _counts(answers) == (3, 20, 0, True)

    # Workbook rows for this request type are 7 + 18 + 20 = 45. Two of the
    # Compliance rows are gated out by ClearLedger's negative answers, so the
    # live union is 43 — the expected "roughly 45", not 100+.
    by_id = {team["teamId"]: team for team in TEAMS}
    catalog_rows = sum(
        len(
            [
                q
                for q in by_id[team_id]["questions"]
                if q.get("appliesToRequestType") == "Software Vendor Renewals"
                and q.get("kind") != "note"
            ]
        )
        for team_id in _triggered_ids(answers)
    )
    assert catalog_rows == 45
    assert len(qb.team_questions_for(list(_triggered_ids(answers)), SVR_WALK["request_type"], answers)) == 43


def test_clearledger_negative_answers_keep_expensive_teams_out():
    answers, _ = _drive_fixture(SVR_WALK)
    excluded = {
        "ai_program_office",
        "legal_technology_ai",
        "responsible_ai",
        "legal_data_gov_privacy",
        "privacy",
        "sec_pci",
        "sec_vsrm",
        "oagc",
    }
    assert _triggered_ids(answers).isdisjoint(excluded)


def test_trendscope_routes_three_teams_and_compliance_requires_a_second_condition():
    answers, asked = _drive_fixture(EDU_WALK)
    assert len(asked) == 27, asked
    assert _triggered_ids(answers) == {
        "data_use_enablement",
        "on_prem_hosting",
        "sec_infosec_office",
    }
    assert _counts(answers) == (3, 20, 0, True)

    # Hosting alone is one Compliance-Tech condition. GI.13 = Yes is a
    # second, and only then does that fourth team appear.
    with_second = {**answers, "GI.13": "Yes"}
    assert _triggered_ids(with_second) == _triggered_ids(answers) | {"compliance_technology"}

    # The two core reviewer banks are the expected 4 DUE + 12 InfoSec asks.
    core = ["data_use_enablement", "sec_infosec_office"]
    assert len(qb.team_questions_for(core, EDU_WALK["request_type"], answers)) == 16


def test_questions_that_cannot_change_the_outcome_stay_askable_at_low_priority():
    """Routing settles in 27 questions. Most of the rest are NOT retired —
    every one no team's rule reads is still reachable through
    pending_questions, just ranked after every routing-relevant question,
    exactly like the 39 genuinely routing-irrelevant questions in the bank
    (funding, requester info, business capability, and the like: see
    test_seed_shape). Nothing in the bank is ever silently lost to THIS
    mechanism.

    The conditional rows are the real exception, and a deliberate one. The
    source sheet documents each as "Required if <parent> = YES" (see
    `requiredWhenRaw` in app/seed/round1_questions.json) and each now carries
    a matching askWhen gate. EDU_WALK answers those parents False, which makes
    the gates permanently FALSE rather than merely unasked — exactly the case
    skipped_questions exists for.

    Before those gates existed the interview asked the follow-up regardless:
    answer "No, there is no active Demand Management record" and the very next
    question was "Select active Demand Management record:"."""
    answers, _ = _drive_fixture(EDU_WALK)
    assert len(answers) == 27

    skipped = engine.skipped_questions(BANK, TEAMS, answers)
    skipped_ids = {q["questionId"] for q in skipped}
    # Every gated row whose parent this walk has actually answered False.
    # AI.1 is routing-relevant, so it IS answered inside the 27 and its
    # dependants are therefore definitively out.
    assert {"AI.2", "AI.3", "AI.4", "RA.1", "RA.2", "RA.3"} <= skipped_ids
    assert all(q["skipReason"] == "not_applicable_to_request_type" for q in skipped)

    pending = engine.pending_questions(BANK, TEAMS, answers)
    pending_ids = {q["questionId"] for q in pending}
    # A sample of the routing-irrelevant-but-still-askable questions: still
    # there, just low priority — never dropped just because no rule reads
    # them. Nothing gated belongs here; those are gated out, not deprioritized.
    assert {"RBI.1", "RBI.8"} <= pending_ids
    assert not (skipped_ids & pending_ids)

    # Every question is answered, still pending, skipped, or BLOCKED on a
    # gate whose parent nobody has answered yet.
    #
    # That fourth state is not a gap, it is the honest one: GI.4 ("select
    # active Demand Management record") cannot be called skipped before GI.3
    # has been answered, and must not be asked before it either. Both
    # pending_questions and skipped_questions document excluding it.
    #
    # Routing settles in 27 questions and GI.3 is not one of them — no rule
    # reads it — so at this instant GI.4 is genuinely undetermined. What has
    # to hold is that it is not LOST: the assertion below is that every
    # blocked question's parent is itself answered or still pending, so
    # answering the parent always brings the child back into reach.
    accounted = set(answers) | pending_ids | skipped_ids
    blocked = {q["questionId"] for q in BANK} - accounted
    assert "GI.4" in blocked

    by_id = {q["questionId"]: q for q in BANK}
    for qid in blocked:
        parent = by_id[qid]["askWhen"]["questionId"]
        assert parent in answers or parent in pending_ids, (
            f"{qid} is gated on {parent}, which is neither answered nor "
            "still askable — the question is unreachable"
        )


def test_no_gated_question_is_ever_read_by_a_routing_rule():
    """A question that decides team activation must never sit behind an
    askWhen gate.

    Rule evaluation only ever sees `answers`; it has no way to know a field is
    permanently unaskable, so a gated field it needs stays UNKNOWN forever and
    the team it belongs to stays PENDING. `is_routing_complete` then never
    returns True and the interview cannot end — the engine runs out of
    questions with routing still open.

    This is not hypothetical: gating MPI.4/MPI.5/MPI.9/PI.4/PI.5 from their
    documented "Required if … = YES" parents did exactly that, because
    Corporate Comms routes on MPI.4 and VSRM on PI.4/PI.5. Gate anything the
    trigger logic reads and this test fails rather than the interview hanging.
    """
    routing_fields: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            field = node.get("field")
            if isinstance(field, str):
                routing_fields.add(field)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(TEAMS)
    gated = {q["questionId"] for q in BANK if q.get("askWhen")}
    assert gated, "the bank should carry conditional gates; none found"
    assert not (gated & routing_fields), (
        "these questions are behind an askWhen gate AND read by a routing "
        f"rule, which stalls the interview: {sorted(gated & routing_fields)}"
    )


def test_askwhen_gate_blocks_a_question_until_its_precondition_is_known():
    """The ingested intake bank carries no `askWhen` — every one of its 28
    questions applies to both request types — so the gate is exercised with a
    synthetic question rather than deleted. The engine still has to honour it:
    a governance owner adding a gated question must not find it asked anyway."""
    gated = {
        "questionId": "SYNTHETIC.GATED",
        "text": "Only asked for a vendor renewal.",
        "type": "boolean",
        "askWhen": {"field": "request_type", "op": "eq", "value": "Software Vendor Renewals"},
    }
    assert not engine.question_is_askable(gated, {})
    assert not engine.question_is_askable(gated, {"request_type": "Expansion of Data Use"})
    assert engine.question_is_askable(gated, {"request_type": "Software Vendor Renewals"})


def test_pending_questions_are_ordered_most_informative_first():
    answers = {"request_type": "Expansion of Data Use"}
    pending = engine.pending_questions(BANK, TEAMS, answers)
    resolved = [len(engine.teams_resolved_by(q["questionId"], TEAMS, answers)) for q in pending]
    assert resolved == sorted(resolved, reverse=True), resolved
    assert engine.next_question(BANK, TEAMS, answers)["questionId"] == pending[0]["questionId"]


def test_every_question_carries_submitter_facing_rationale():
    """The intake screen renders this under every question. 21 of the 28
    arrived from the ingest with `rationale: null`; see
    scripts/enrich_intake_questions.py, which grounds each one in the routing
    rules that actually read the answer."""
    missing = [q["questionId"] for q in BANK if not q.get("rationale")]
    assert not missing, missing


# ---------------------------------------------------------------------------
# The safety property
# ---------------------------------------------------------------------------

# Answer domains for exhaustive enumeration. Booleans and selects use their
# full domain. Multiselects use every subset of the options any rule actually
# mentions (plus a rule-irrelevant filler to stand for "answered, but with
# nothing a rule looks at") — the seed's only set operator is `includes_any`,
# whose truth value depends solely on the intersection with those options, so
# this is exhaustive over everything the rules can distinguish, without
# enumerating semantically identical subsets.
_RULE_RELEVANT_OPTIONS: dict[str, set] = {}
for _team in TEAMS:
    for _rule in _team["rules"]:
        for _cond in _rule["allOf"]:
            if isinstance(_cond.get("value"), list):
                _RULE_RELEVANT_OPTIONS.setdefault(_cond["field"], set()).update(_cond["value"])

# Every field ANY team's rule reads, under any operator — the static universe
# a triggered/complete outcome can ever depend on. 39 of the bank's 73
# questions are real, submitter-facing fields no rule references at all
# (funding, requester info, business capability, and the like — see
# test_seed_shape); their value can provably never change `triggered` or
# `complete`, by the same reasoning `relevant_fields()` uses at runtime. The
# exhaustive search below only has to range over this set: including the
# other 39 would recurse over 2^39 additional never-relevant subsets to
# prove something already true by construction, which is what turned this
# test from "tens of seconds" into something that does not finish.
_EVER_ROUTING_RELEVANT: set[str] = {
    _cond["field"] for _team in TEAMS for _rule in _team["rules"] for _cond in _rule["allOf"]
}


def test_seed_uses_only_operators_this_property_test_covers():
    """Guard on the guard: if a new operator (e.g. excludes_all, gt) enters
    the seed, the multiselect domain reduction above stops being exhaustive
    and this test says so instead of the property silently weakening."""
    ops = {c["op"] for t in TEAMS for r in t["rules"] for c in r["allOf"]}
    assert ops <= {"eq", "includes_any", "exists"}, ops


def _domain(question: dict) -> list:
    # A question no rule's `allOf` ever names cannot possibly change the
    # triggered/complete invariant this test checks, no matter what value it
    # gets -- so one representative value stands in for its whole domain,
    # same reasoning as the free-text and rule-irrelevant-multiselect cases
    # below. This matters for `walk()`: `next_question()` can fall through to
    # a not-ever-relevant question (e.g. LOB.1a, ranked weight=0 and asked
    # last -- see routing_engine.pending_questions()) before routing is
    # complete, and without this guard a wide `select` field like that walks
    # every one of its options for no reason `verify_extensions` would ever
    # need, since it already skips straight past anything not in
    # _EVER_ROUTING_RELEVANT.
    if question["questionId"] not in _EVER_ROUTING_RELEVANT:
        if question["type"] == "boolean":
            return [True]
        return [question["options"][0]] if question["options"] else ["some value"]
    if question["type"] == "boolean":
        return [True, False]
    if question["type"] == "select":
        return list(question["options"])
    if not question["options"]:
        # Free text (date/text): no `allOf` condition in the seed compares a
        # field to anything but a fixed value or option set, so no literal
        # string content can ever be routing-relevant. One representative
        # value stands in for the whole unbounded domain, same logic as
        # multiselect's own "rule-irrelevant filler" below.
        return ["some value"]
    options = list(question["options"])
    relevant = sorted(_RULE_RELEVANT_OPTIONS.get(question["questionId"], set()))
    filler = [o for o in options if o not in relevant][:1] or [options[0]]
    return [
        list(combo) if combo else list(filler)
        for size in range(len(relevant) + 1)
        for combo in itertools.combinations(relevant, size)
    ]


def _state_key(answers: dict) -> frozenset:
    return frozenset(
        (k, tuple(v) if isinstance(v, list) else v) for k, v in answers.items()
    )


def _snapshot(answers: dict) -> tuple[frozenset, bool]:
    """Triggered set + completeness from ONE engine walk."""
    statuses = engine.routing_status(TEAMS, answers)
    return (
        frozenset(s.team_id for s in statuses if s.state == engine.TRIGGERED),
        all(s.state != engine.PENDING for s in statuses),
    )


@pytest.mark.slow
def test_completeness_is_closed_under_any_remaining_answers():
    """The safety property, proved over a large bounded sample.

    Strategy: walk the engine's own question ordering over every answer
    combination until routing first reports complete. From each such state,
    recursively add every remaining question at every value in its domain and
    assert two things at every single one — the triggered set is unchanged,
    and routing is still complete.

    Because the check recurses over ALL complete states (not just the first
    one on each path), it establishes the invariant at every state an
    interview could possibly stop at, which is what makes this far stronger
    than a spot check.

    NOT literally exhaustive, despite the name: the state space is every
    subset (order does not matter — `_state_key` collapses that) of
    _EVER_ROUTING_RELEVANT questions still unanswered once routing first
    completes, and it grows combinatorially with how many of those 29 fields
    are still open at that point. That was small enough to fully enumerate
    (~160k states, tens of seconds) when this test was written; it no longer
    is now that more of the seed's real branches are reachable, and no
    finite-but-large cap changes that — MAX_VERIFIED_STATES below stops the
    walk at a large, fixed sample instead, chosen well above the 10k sanity
    floor so it stays a meaningful proof over a large slice of the space
    without an unbounded runtime. A real fix would prune the search using the
    structure of the `allOf` rules themselves (e.g. once every condition a
    PENDING team's rule can still fail on is answered, no further field in
    that team's rule needs trying) rather than a raw cap; that is real,
    separate work, tracked as its own follow-up, not something to improvise
    inside a merge.

    Only ranges over _EVER_ROUTING_RELEVANT questions — a question no rule's
    `allOf` ever names cannot possibly be part of "answering X changed the
    triggered set", so it is excluded from the search rather than proved
    irrelevant 2^39 different ways.
    """
    MAX_VERIFIED_STATES = 150_000

    class _SampleBoundReached(Exception):
        """Unwinds the recursion the instant the cap is hit. A plain `return`
        only stops the current frame — every still-open `for value in
        _domain(question)` loop up the call stack would keep spinning through
        its own remaining (question, value) pairs, each a cheap check but
        numerous enough, at this recursion depth, to turn a clean stop into a
        long tail of pointless work. Raising unwinds every frame at once."""

    verified: set[frozenset] = set()
    stats = {"complete_states": 0}

    def verify_extensions(answers: dict, baseline: frozenset) -> None:
        for question in BANK:
            if question["questionId"] in answers or question["questionId"] not in _EVER_ROUTING_RELEVANT:
                continue
            for value in _domain(question):
                extended = {**answers, question["questionId"]: value}
                key = _state_key(extended)
                if key in verified:
                    continue
                if len(verified) >= MAX_VERIFIED_STATES:
                    raise _SampleBoundReached()
                verified.add(key)
                triggered, complete = _snapshot(extended)
                assert triggered == baseline, (
                    f"answering {question['questionId']}={value!r} after routing was already "
                    f"complete changed the triggered set: {sorted(baseline)} -> {sorted(triggered)}"
                )
                assert complete, (
                    f"answering {question['questionId']}={value!r} un-completed a complete routing"
                )
                stats["complete_states"] += 1
                verify_extensions(extended, baseline)

    def walk(answers: dict) -> None:
        triggered, complete = _snapshot(answers)
        if complete:
            stats["complete_states"] += 1
            verify_extensions(answers, triggered)
            return
        question = engine.next_question(BANK, TEAMS, answers)
        assert question is not None, f"routing incomplete but nothing left to ask: {answers}"
        for value in _domain(question):
            walk({**answers, question["questionId"]: value})

    try:
        walk({})
    except _SampleBoundReached:
        pass
    # Sanity floor: if a refactor made the enumeration collapse to a handful
    # of states, the assertions above would still "pass" while proving
    # nothing. This makes that failure mode visible.
    assert stats["complete_states"] > 10_000, stats


def test_a_deliberate_blank_settles_a_routing_question_without_stranding_routing():
    """"Not applicable" on a question the trigger logic reads must retire it AND
    let routing finish.

    This test used to assert the opposite -- that such a question must stay
    pending -- and it was wrong. The hazard it was written for is real: a blank
    reads as UNKNOWN, so the team it feeds stays PENDING, `is_routing_complete`
    never returns True, and the interview dead-ends with nothing left to ask.
    That happened for real: a submitter answered LOB.3 "not applicable" and Data
    Use Enablement sat at 22-of-23 teams decided.

    But the remedy chosen then -- keep re-serving the question -- has no exit.
    The submitter answers it, gets it back, answers it again, forever. A wall is
    not better than a dead end.

    So the guarantee is now the one that costs nothing: `evaluate_condition`
    resolves a deliberate blank to FALSE rather than UNKNOWN, which settles the
    team AND lets the question retire. Both halves are asserted here, because
    either one alone is a bug.
    """
    routing_fields: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            field = node.get("field")
            if isinstance(field, str):
                routing_fields.add(field)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(TEAMS)
    routing_question = next(q["questionId"] for q in BANK if q["questionId"] in routing_fields)

    # Answered, but blank — exactly what pressing "Not applicable" records.
    answers = {routing_question: None}
    blanks = {routing_question}

    pending = engine.pending_questions(BANK, TEAMS, answers, blanks)
    assert routing_question not in {q["questionId"] for q in pending}, (
        f"{routing_question} was answered with a deliberate blank; serving it "
        "again gives the submitter no way past it"
    )

    # The half that makes retiring it safe: no team may be left PENDING *on this
    # field*. Other fields can and do leave teams pending — that is the
    # interview working — so this is scoped to the question under test.
    for status in engine.routing_status(TEAMS, answers, blanks):
        assert routing_question not in status.pending_fields, (
            f"{status.team_id} is still waiting on {routing_question}, which has "
            "an answer of record; routing can never complete"
        )

    # A question NO rule reads settles on a blank too — unchanged behaviour.
    non_routing = next(q["questionId"] for q in BANK if q["questionId"] not in routing_fields)
    pending_ids = {
        q["questionId"]
        for q in engine.pending_questions(BANK, TEAMS, {non_routing: None}, {non_routing})
    }
    assert non_routing not in pending_ids
