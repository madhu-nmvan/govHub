"""Artifact matching — deciding whether an uploaded document IS the artifact
a governance team asked for.

These tests pin the validation layer, not the model. Every rule here exists
because a real run got it wrong: the model echoed requirements back as
answers, claimed documents that were never uploaded, and marked a two-artifact
requirement complete on the strength of one file.
"""
from __future__ import annotations

import pytest

from govhub.engine.ai.artifact_graph import MIN_CONFIDENCE, _echoes, _validate

REQ_ID = "sec_infosec_office_artifacts_edu"
REQ_TEXT = "Please attach or describe the required artifact(s): Solution Summary PPT (Data Flow Diagram), APM Number"
DOC_ID = "doc-1"


def _state():
    return {
        "requirements": [{"questionId": REQ_ID, "text": REQ_TEXT, "teamNames": ["Security - InfoSec"]}],
        "documents": [{"documentId": DOC_ID, "filename": "Overview.pptx", "docType": "pptx", "text": "x"}],
    }


def _match(**over):
    base = {
        "questionId": REQ_ID,
        "documentIds": [DOC_ID],
        "confidence": 0.9,
        "satisfied": "full",
        "reason": "",
        "summary": "Solution Overview deck (attached) covering the data flow diagram.",
    }
    base.update(over)
    return base


# ---------------------------------------------------------------------------
# The echo guard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "summary",
    [
        "Solution Summary PPT (Data Flow Diagram), APM Number",  # verbatim
        "solution summary ppt data flow diagram apm number",  # reworded casing
        "The Solution Summary PPT, Data Flow Diagram and APM Number.",  # lightly padded
    ],
)
def test_a_summary_that_only_restates_the_requirement_is_rejected(summary):
    """Observed live: the model answered "what artifacts do you need?" with the
    list of artifacts needed. That asserts nothing, but would mark a
    governance requirement satisfied."""
    out = _validate([_match(summary=summary)], _state())
    assert out == []


def test_the_echo_guard_is_scoped_to_the_matching_requirement_only():
    """Echoing SOME OTHER team's requirement is not an echo of this one — it
    is a wrong answer, which is the relevance judge's job, not this guard's.
    Comparing against the whole requirement set would silently widen this
    into a general "sounds too governance-y" filter."""
    assert not _echoes("GOVHub Intake and the Solution PPT", REQ_TEXT)


def test_an_identifier_is_not_an_echo_even_though_the_requirement_names_it():
    """"APM Number" in the requirement, "APM-104276" in the answer — one word
    of overlap and one digit-bearing token that IS the answer. The echo guard
    must not eat this; it is exactly what rule 4 asks the model to find."""
    out = _validate([_match(summary="APM-104276")], _state())
    assert len(out) == 1
    assert out[0]["value"] == "APM-104276"


def test_echo_guard_ignores_the_boilerplate_prefix():
    # Every requirement shares "Please attach or describe the required
    # artifact(s):", so matching on it would make every summary look novel.
    assert _echoes("Solution Summary PPT (Data Flow Diagram), APM Number", REQ_TEXT)


# ---------------------------------------------------------------------------
# Not trusting the model's ids
# ---------------------------------------------------------------------------


def test_a_hallucinated_question_id_is_dropped():
    out = _validate([_match(questionId="no_such_question")], _state())
    assert out == []


def test_a_hallucinated_document_id_is_stripped_not_trusted():
    out = _validate([_match(documentIds=["ghost-doc"], reason="")], _state())
    # No real document behind a "full" claim, and no explanation either.
    assert out == []


def test_a_real_document_id_survives_alongside_a_hallucinated_one():
    out = _validate([_match(documentIds=[DOC_ID, "ghost-doc"])], _state())
    assert out[0]["documentIds"] == [DOC_ID]


# ---------------------------------------------------------------------------
# Confidence gating
# ---------------------------------------------------------------------------


def test_below_threshold_is_dropped_entirely():
    """A false "you already provided that" ships an incomplete package to a
    reviewer who bounces it days later; a false "please attach this" costs one
    upload. The gate leans hard toward asking."""
    out = _validate([_match(confidence=MIN_CONFIDENCE - 0.01)], _state())
    assert out == []


def test_non_numeric_confidence_is_dropped():
    out = _validate([_match(confidence="very sure")], _state())
    assert out == []


# ---------------------------------------------------------------------------
# Partial matches
# ---------------------------------------------------------------------------


def test_a_partial_match_is_scored_below_the_warning_threshold():
    """"GOV Intake and the PPT" met by a deck alone is real information, but
    if it lands as a confident answer nobody is ever asked for the other half.
    It is recorded, and deliberately scored so the ledger warns."""
    out = _validate(
        [_match(satisfied="partial", confidence=0.95, reason="GOV Intake form")], _state()
    )
    assert len(out) == 1
    assert out[0]["confidence"] <= 0.4
    assert "STILL NEEDED" in out[0]["value"]
    assert "GOV Intake form" in out[0]["value"]


def test_an_unknown_satisfied_value_degrades_to_partial():
    out = _validate([_match(satisfied="mostly", reason="something")], _state())
    assert out[0]["satisfied"] == "partial"


# ---------------------------------------------------------------------------
# Requirements that legitimately have no document behind them
# ---------------------------------------------------------------------------


def test_a_conditional_requirement_can_be_satisfied_with_no_document():
    """PCI's "if applicable" and EDOM's "only as needed" are satisfied by
    establishing they do not apply — there is no file to point at."""
    out = _validate(
        [
            _match(
                documentIds=[],
                summary="No payment card data is involved; only internal operational data.",
                reason="Requirement is conditional and does not apply.",
            )
        ],
        _state(),
    )
    assert len(out) == 1
    assert out[0]["documentIds"] == []


def test_a_full_claim_with_no_document_and_no_reason_is_incoherent_and_dropped():
    out = _validate([_match(documentIds=[], reason="", satisfied="full")], _state())
    assert out == []


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


def test_garbage_entries_never_crash_validation():
    out = _validate(["not a dict", None, 42, {}], _state())
    assert out == []
