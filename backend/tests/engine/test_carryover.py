"""
Answer reuse — an answer already on record standing in for the same fact a
governance team re-asks in its own words.

The property under test is not "some questions get pre-filled". It is that
a pre-fill is a REAL ANSWER TO THE QUESTION IT LANDS ON, and that it stays a
function of what the submitter actually said: revise the source and the
pre-fill follows; edit the pre-fill and it is yours, never overwritten.
"""
from __future__ import annotations

import pytest

from govhub.engine import carryover, question_bank as qb
from tests.conftest import EDU_WALK, SVR_WALK, answer, drive_intake, start_session


# ---------------------------------------------------------------------------
# The seed itself
# ---------------------------------------------------------------------------


def test_every_carryover_id_exists():
    """A typo'd id silently pre-fills nothing, or worse, something else."""
    intake_ids = {q["questionId"] for q in qb.intake_bank()}
    team_ids = {q["questionId"] for t in qb.teams() for q in t.get("questions", [])}

    for entry in qb.intake_carryover():
        assert entry["intakeQuestionId"] in intake_ids, entry["intakeQuestionId"]
        for qid in entry["questionIds"]:
            assert qid in team_ids, qid
            assert qid not in intake_ids, f"{qid} is an intake question, not a target"


def test_no_team_question_is_claimed_by_two_intake_questions():
    """Two intake answers filling one team question is a contradiction the
    seed has to resolve, not something to discover at runtime."""
    seen: dict[str, str] = {}
    for entry in qb.intake_carryover():
        for qid in entry["questionIds"]:
            assert qid not in seen, f"{qid} claimed by {seen[qid]} and {entry['intakeQuestionId']}"
            seen[qid] = entry["intakeQuestionId"]


# ---------------------------------------------------------------------------
# Type adaptation — the reason this is not a dict copy
# ---------------------------------------------------------------------------


def test_multiselect_becomes_prose_for_a_text_question():
    value, ok = carryover.adapt_value(
        ["Protected Health Information (PHI)", "Personal Information (PI)"],
        "RBI.7",
        "privacy_q019_edu",
    )
    assert ok
    assert value == "Protected Health Information (PHI), Personal Information (PI)"


def test_an_option_backed_target_only_accepts_its_own_options():
    """`compliance_technology_q005_edu` restates D.3 and borrows its option
    list minus the one the trigger excludes. A value outside that list is not
    an answer to it, however close it reads."""
    hosted = "ElevanceHealth Hosted – Elevance Health Cloud Instance"
    assert carryover.adapt_value([hosted], "D.3", "compliance_technology_q005_edu") == (
        hosted,
        True,
    )
    assert carryover.adapt_value(
        ["No Data Center Deployment Location"], "D.3", "compliance_technology_q005_edu"
    ) == (None, False)


def test_a_single_choice_target_refuses_a_multi_choice_answer():
    """Two hosting environments cannot both be the one this row wants."""
    _, ok = carryover.adapt_value(
        ["Kyndryl Managed", "Subsidiary Hosted - Cloud"],
        "D.3",
        "compliance_technology_q005_edu",
    )
    assert not ok


def test_yes_no_never_answers_an_open_question():
    """"Yes" is true, and is not an answer to "what types of data"."""
    _, ok = carryover.adapt_value(True, "D.9", "privacy_q019_edu")
    assert not ok


def test_yes_no_never_answers_a_bare_field_label():
    """`procurement_q023_edu` is the single word "Supplier". It wants a name."""
    _, ok = carryover.adapt_value(True, "PI.1", "procurement_q023_edu")
    assert not ok


def test_yes_no_does_answer_a_closed_question():
    value, ok = carryover.adapt_value(True, "PI.1", "compliance_technology_q003_edu")
    assert (value, ok) == (True, True)


def test_a_select_maps_onto_a_boolean_question_only_when_it_is_yes_or_no():
    """GI.13 offers Yes / No / Unknown; the team asks a straight boolean."""
    assert carryover.adapt_value("Yes", "GI.13", "compliance_technology_q001_edu") == (True, True)
    assert carryover.adapt_value("No", "GI.13", "compliance_technology_q001_edu") == (False, True)
    assert carryover.adapt_value("Unknown", "GI.13", "compliance_technology_q001_edu") == (None, False)


def test_prose_is_never_coerced_into_a_boolean():
    _, ok = carryover.adapt_value(
        "PHI and claims data", "privacy_q019_edu", "compliance_technology_q007_edu"
    )
    assert not ok


def test_every_carried_value_fits_its_target_question_type():
    """Swept across the whole seed rather than spot-checked: a boolean target
    must end up with a bool, a text target with a str."""
    samples = {
        "boolean": True,
        "select": "Yes",
        "multiselect": ["Government - Medicare"],
        "text": "some prose",
    }
    for entry in qb.intake_carryover():
        source = entry["intakeQuestionId"]
        value = samples[qb.question_type(source)]
        for target in entry["questionIds"]:
            adapted, ok = carryover.adapt_value(value, source, target)
            if not ok:
                continue
            expected = {"boolean": bool, "text": str}[qb.question_type(target)]
            assert isinstance(adapted, expected), f"{source} -> {target}: {adapted!r}"


# ---------------------------------------------------------------------------
# End to end, through the API
# ---------------------------------------------------------------------------

# Carried by the ClearLedger SVR walk. These cover boolean-to-boolean and
# multiselect-to-text copies across both of its questionnaire-owning teams.
CARRIED_BY_SVR_WALK = {
    "procurement_q032_svr": False,  # <- AI.1
    "compliance_technology_q006_svr": "Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)",
    "procurement_q026_svr": False,  # <- D.9
    "compliance_technology_q004_svr": True,  # <- PI.1
    "procurement_q028_svr": "1. No offshore resources will be used",
}


def _by_id(state: dict) -> dict[str, dict]:
    return {a["questionId"]: a for a in state["answers"]}


@pytest.fixture(scope="module")
def routed(client):
    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    return session["sessionId"], state


def test_intake_answers_arrive_pre_filled_under_each_teams_own_wording(routed):
    _, state = routed
    answers = _by_id(state)
    for qid, expected in CARRIED_BY_SVR_WALK.items():
        assert qid in answers, f"{qid} was not carried over"
        assert answers[qid]["value"] == expected
        assert answers[qid]["source"] == "cascaded"
        assert answers[qid]["provenance"], "a prefill must say where it came from"


def test_a_carried_answer_is_not_asked_again(routed):
    _, state = routed
    carried = set(CARRIED_BY_SVR_WALK)
    outstanding = {q["questionId"] for q in state["teamQuestions"] if q["existingAnswer"] is None}
    assert not (carried & outstanding)
    # ...and still appears under its team, filled in. Nothing is suppressed.
    shown = {q["questionId"] for q in state["teamQuestions"]}
    assert carried <= shown


def test_a_carried_answer_counts_towards_its_teams_progress(routed):
    _, state = routed
    counts = {t["teamId"]: t["questionCounts"] for t in state["routing"]["triggered"]}
    assert counts["compliance_technology"]["answered"] >= 2


def test_editing_a_carried_answer_makes_it_yours(client, routed):
    session_id, _ = routed
    qid = "compliance_technology_q006_svr"
    state = answer(client, session_id, qid, "Kyndryl Managed, corrected by hand")

    edited = _by_id(state)[qid]
    assert edited["source"] == "typed"
    assert edited["value"] == "Kyndryl Managed, corrected by hand"

    # And it survives the next pass through `route`, which recomputes every
    # prefill from scratch. Overwriting a submitter's correction with the
    # thing they corrected is the one failure mode reuse cannot have.
    state = answer(client, session_id, "procurement_q002_svr", "ClearLedger owner")
    assert _by_id(state)[qid]["value"] == "Kyndryl Managed, corrected by hand"


def test_revising_the_intake_answer_re_derives_what_it_filled(client):
    session = start_session(client)
    session_id = session["sessionId"]
    state = drive_intake(client, session_id, SVR_WALK)
    assert _by_id(state)["procurement_q032_svr"]["value"] is False

    state = answer(client, session_id, "AI.1", True)

    revised = _by_id(state)["procurement_q032_svr"]
    assert revised["value"] is True, "a prefill must not outlive the answer it came from"
    assert revised["source"] == "cascaded"


# ---------------------------------------------------------------------------
# The workbook rows that were never questions
# ---------------------------------------------------------------------------


def test_a_conditional_is_not_asked_until_its_parent_says_so():
    """"If you selected 'yes,' list the previous OAGC ID" used to be asked
    even when the submitter said no."""
    gated = next(
        q
        for t in qb.teams()
        for q in t.get("questions", [])
        if q.get("askWhen") and q["questionId"].startswith("oagc")
    )
    parent = gated["askWhen"]["questionId"]
    assert not qb.ask_when_satisfied(gated, {})
    assert not qb.ask_when_satisfied(gated, {parent: False})
    assert qb.ask_when_satisfied(gated, {parent: True})


def test_every_gate_points_at_a_question_that_really_exists():
    """A gate on a missing id would hide the question forever.

    Two kinds of gate now, and they point at different banks: a same-tab
    conditional hangs off the row above it (a TEAM id), an intake trigger
    hangs off the published intake question its section code names (an INTAKE
    id). Both have to resolve — the whole failure this guards against is a
    gate that can never be satisfied because nothing will ever carry its key.
    """
    team_ids = {q["questionId"] for t in qb.teams() for q in t.get("questions", [])}
    intake_ids = {q["questionId"] for q in qb.intake_bank()}
    for team in qb.teams():
        for q in team.get("questions", []):
            gate = q.get("askWhen")
            if not gate:
                continue
            assert gate["questionId"] in team_ids | intake_ids, q["questionId"]


def test_intake_triggers_are_gated_on_the_intake_question_they_name():
    """The workbook marks some team questions with the intake answer that
    makes them relevant — "§ D.9 …? – YES". That marker was parsed and then
    dropped for every one of the 8 rows carrying it, so a submitter who
    answered D.9 = No was still asked D.9's follow-up and shown it pre-filled
    "No" under a heading ending "– YES"."""
    intake_ids = {q["questionId"] for q in qb.intake_bank()}
    gated = [
        q
        for t in qb.teams()
        for q in t.get("questions", [])
        if (q.get("askWhen") or {}).get("whenParentUnknown") == "ask"
    ]
    assert len(gated) == 8, [q["questionId"] for q in gated]
    for q in gated:
        gate = q["askWhen"]
        assert gate["questionId"] in intake_ids
        assert gate["questionId"] == q["section"], q["questionId"]
        assert "equals" in gate or "notEquals" in gate


def test_an_intake_trigger_suppresses_only_on_an_explicit_contradiction():
    """The two directions that matter, and they are not symmetric.

    Answered the other way -> do not ask. Never asked at all -> DO ask: the
    intake question may have been skipped as unable to change routing, and
    dropping a governance question because nobody established the fact is the
    failure mode worth avoiding in this product.
    """
    q = next(
        q
        for t in qb.teams()
        for q in t.get("questions", [])
        if q["questionId"] == "compliance_technology_q008_svr"
    )
    assert q["askWhen"] == {"questionId": "D.9", "equals": True, "whenParentUnknown": "ask"}

    assert qb.ask_when_satisfied(q, {"D.9": True}) is True
    assert qb.ask_when_satisfied(q, {"D.9": False}) is False
    assert qb.ask_when_satisfied(q, {}) is True

    # `= Any EXCEPT "X"`: only a selection of exactly X suppresses it.
    d3 = next(
        q
        for t in qb.teams()
        for q in t.get("questions", [])
        if q["questionId"] == "compliance_technology_q006_svr"
    )
    assert qb.ask_when_satisfied(d3, {"D.3": ["No Data Center Deployment Location"]}) is False
    assert qb.ask_when_satisfied(d3, {"D.3": ["Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"]}) is True
    assert qb.ask_when_satisfied(d3, {}) is True


def test_a_select_never_ships_without_options():
    """A `select` with an empty list scores a flat 0.95 with no model call, so
    an unanswerable question would read as a perfect answer."""
    for team in qb.teams():
        for q in team.get("questions", []):
            if q.get("type") == "select":
                assert q.get("options"), q["questionId"]


def test_every_askable_question_tells_the_submitter_how_to_answer():
    """The whole team bank shipped with zero help text, which is why rows like
    "Business Owner on old form" reached a submitter as-is."""
    missing = [
        q["questionId"]
        for t in qb.teams()
        for q in t.get("questions", [])
        if q.get("kind") != "note" and not q.get("helpText")
    ]
    assert not missing, missing[:10]


def test_reference_fields_are_grouped_not_asked_one_by_one():
    """Eleven contact fields in a row is a typing test, not an interview."""
    for team in qb.teams():
        for q in team.get("questions", []):
            if q.get("kind") == "field":
                assert q.get("group"), q["questionId"]


# ---------------------------------------------------------------------------
# A form block, saved in one request
# ---------------------------------------------------------------------------


def test_a_field_block_saves_in_one_request(client):
    """Eleven contact fields used to be eleven round trips. The batch path
    exists so a person's card is one save — and it has to survive the same
    NOT_ASKABLE gate a single answer does."""
    session = start_session(client)
    session_id = session["sessionId"]
    state = drive_intake(client, session_id, EDU_WALK)

    fields = [q for q in state["teamQuestions"] if q["kind"] == "field" and q["group"]]
    assert fields, "the EDU walk should trigger at least one team with reference fields"
    group = fields[0]["group"]
    block = [q for q in fields if q["group"] == group][:4]

    r = client.post(
        f"/sessions/{session_id}/answers",
        json={"answers": [{"questionId": q["questionId"], "value": "Rachel Torres"} for q in block]},
    )
    assert r.status_code == 200, r.text
    answers = _by_id(r.json()["state"])
    for q in block:
        assert answers[q["questionId"]]["value"] == "Rachel Torres"
        assert answers[q["questionId"]]["source"] == "typed"


def test_a_batch_is_refused_whole_if_any_id_is_not_being_asked(client):
    """A partial write would leave the submitter unable to tell what landed."""
    session = start_session(client)
    session_id = session["sessionId"]
    state = drive_intake(client, session_id, EDU_WALK)
    real = next(q for q in state["teamQuestions"] if q["existingAnswer"] is None)

    r = client.post(
        f"/sessions/{session_id}/answers",
        json={
            "answers": [
                {"questionId": real["questionId"], "value": "Rachel Torres"},
                {"questionId": "not_a_question_at_all", "value": "x"},
            ]
        },
    )
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == "NOT_ASKABLE"
    assert body["details"]["questionIds"] == ["not_a_question_at_all"]

    after = client.get(f"/sessions/{session_id}").json()["state"]
    assert real["questionId"] not in _by_id(after), "nothing may be written when the batch fails"
