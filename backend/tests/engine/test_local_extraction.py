from pathlib import Path

from govhub.engine.ai import extraction_graph
from govhub.engine.ai.extraction_graph import _node_call_model, _node_validate_matches
from govhub.engine.ai.local_extraction import extract_explicit_closed_matches, extract_local_matches
from govhub.engine.ai.text_extraction import extract_text
from govhub.engine import question_bank, routing_engine
from govhub.engine.question_bank import intake_bank, to_bank_question
from govhub.core.paths import DOCS_DIR


def _bank():
    wanted = {"request_type", "AI.1", "D.1", "D.3", "D.9", "GI.1", "LOB.1", "O.1"}
    return [to_bank_question(question) for question in intake_bank() if question["questionId"] in wanted]


DOCUMENT = """[Slide 1]
Vendor Contract Renewal
Vendor-hosted SaaS; straightforward renewal, no new features, no AI
Production renewal; three-year contract expires next year

[Slide 3]
Government - Medicare (primary).
Software Vendor Renewal
Yes - existing standards. Platform is vendor cloud and access uses existing SSO.
Operational finance data only: cost-center records and dates. No PHI, PII, PFI, CCI or member data of any kind.
Nothing has changed: same features, same users, same data, same hosting.
No offshore involvement, no AI, no sensitive data.

[Slide 8]
Include what type(s) of data will be used (PHI, PII, PFI, PI, CCI, Deidentified).
Explain what the AI Application with Agents does with aggregate data.
"""


def test_local_fallback_extracts_explicit_schema_values_without_customer_hardcoding():
    matches = extract_explicit_closed_matches(DOCUMENT, _bank())
    by_id = {match["questionId"]: match for match in matches}

    assert by_id["request_type"]["value"] == "Software Vendor Renewals"
    assert by_id["AI.1"]["value"] is False
    assert by_id["D.3"]["value"] == ["Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"]
    assert by_id["D.9"]["value"] is False
    assert by_id["GI.1"]["value"] == "Production for Go-Live Deployment"
    assert by_id["LOB.1"]["value"] == ["Government - Medicare"]
    assert by_id["O.1"]["value"] == ["1. No offshore resources will be used"]
    assert "Include what type" not in " ".join(match["evidence"] for match in matches)

    # Generic template prose must not become an unrelated answer.
    assert "D.1" not in by_id
    assert by_id["LOB.1"]["value"] == ["Government - Medicare"]


def test_graph_uses_local_matches_when_provider_returns_an_empty_result():
    result = _node_validate_matches(
        {
            "document_text": DOCUMENT,
            "question_bank": _bank(),
            "raw_model_json": '{"matches": []}',
        }
    )
    by_id = {prefill["questionId"]: prefill for prefill in result["prefills"]}

    assert by_id["request_type"]["relevanceScore"] == 0.95
    assert by_id["AI.1"]["relevanceScore"] == 0.9
    assert by_id["D.3"]["relevanceScore"] == 0.95
    assert by_id["O.1"]["provenance"] == "No offshore involvement, no AI, no sensitive data."


def test_provider_failure_retries_then_falls_back_locally(monkeypatch):
    calls = 0

    def fail(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(extraction_graph, "chat_completion", fail)
    state = {
        "filename": "vendor-renewal.pptx",
        "document_text": DOCUMENT,
        "question_bank": _bank(),
    }

    model = _node_call_model(state)
    result = _node_validate_matches({**state, **model})
    by_id = {prefill["questionId"]: prefill for prefill in result["prefills"]}

    assert calls == 2
    assert by_id["request_type"]["value"] == "Software Vendor Renewals"
    assert by_id["D.3"]["value"] == ["Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"]


def test_clearledger_fallback_routes_three_teams_and_prefills_most_live_questions():
    fixture = (
        DOCS_DIR / "demo-fixtures" / "ClearLedger Solution Overview - SVR Demo-08132026.pptx"
    )
    text = extract_text(str(fixture), "pptx")
    intake_matches = extract_local_matches(
        text, [to_bank_question(question) for question in intake_bank()]
    )
    answers = {match["questionId"]: match["value"] for match in intake_matches}
    status = routing_engine.routing_status(question_bank.teams(), answers)

    assert {item.team_id for item in status if item.state == routing_engine.TRIGGERED} == {
        "compliance_technology",
        "procurement",
        "sec_infosec_office",
    }
    # Everything the DOCUMENT can settle, the fallback settles. What is left
    # over is exactly the codes the workbook's Trigger Logic references but
    # its Intake Questions sheet never defined (see the note in conftest):
    # a vendor-renewal deck contains no sentence about whether the request
    # "enables new/altered business process", and no extractor could invent
    # one. Naming them rather than dropping the assertion keeps the property
    # meaningful — a regression that left anything ELSE pending still fails.
    assert {
        field
        for item in status
        if item.state == routing_engine.PENDING
        for field in item.pending_fields
    } == {"GI.16", "LOB.3", "MPI.13", "PI.11", "PI.12"}

    triggered = [item.team_id for item in status if item.state == routing_engine.TRIGGERED]
    questions = question_bank.team_questions_for(
        triggered, answers["request_type"], answers
    )
    assert len(questions) == 43

    team_matches = extract_local_matches(
        text, [to_bank_question(question) for question in questions]
    )
    by_id = {match["questionId"]: match for match in team_matches}
    assert len(team_matches) >= 22  # a majority, without a provider call
    assert by_id["procurement_q024_svr"]["value"] == "ClearLedger"
    assert by_id["procurement_q014_svr"]["value"] == "2026-12-15"
    assert "operational finance data" in by_id["sec_infosec_office_q002_svr"]["value"].lower()
    assert by_id["compliance_technology_q004_svr"]["value"] is True
