"""
The shared API contract, end to end: AgentState is what every state-changing
endpoint returns, and it is a projection of graph state.

Also covers the two AI seams — chat and document extraction — with fake
providers injected at the graph node. Injecting there rather than at the HTTP
layer is the point: it proves the AI genuinely runs inside the graph, and
that whatever it captures is checkpointed exactly like a typed answer.
"""
from __future__ import annotations

import io
from pathlib import Path

import pytest

from govhub.engine.ai_provider import StubAIProvider, get_ai_provider
from govhub.engine.graph import submission_graph
from govhub.engine.services import submission_service
from tests.conftest import SVR_WALK, answer, drive_intake, drive_to_seal, start_session, value_for
from govhub.core.paths import DOCS_DIR

AGENT_STATE_KEYS = {
    "phase",
    "currentQuestion",
    "answers",
    "routing",
    "skipped",
    "progress",
    "teamQuestions",
    "documents",
    "ticketId",
}


def _stub_document_text(monkeypatch, text: str = "Valid fixture text") -> None:
    """Keep extraction-agent tests about model/state behavior.

    Parser behavior has its own upload test below. The agent doubles use tiny
    byte strings rather than real Office packages, so they explicitly replace
    the parser instead of accidentally teaching production to call corrupt
    files readable.
    """
    monkeypatch.setattr(submission_graph, "_extract_text", lambda *_args: text)


def _assert_agent_state(state: dict) -> None:
    assert set(state) == AGENT_STATE_KEYS, set(state) ^ AGENT_STATE_KEYS
    assert state["phase"] in {
        "INTAKE",
        # PRD phase 4 — the HUMAN gate on machine-derived intake answers.
        "CONFIRM_INTAKE",
        "TEAM_QUESTIONS",
        "SEAL",
        "DISPATCHED",
    }
    assert set(state["routing"]) == {"triggered", "ruledOut", "undecided", "complete"}
    assert set(state["progress"]) == {"asked", "remaining", "skipped", "teamsDecided", "teamsTotal"}
    for a in state["answers"]:
        # `coverage` is optional — present only for a question that has been
        # through the offline decomposition pass (app/ai/decompose.py) AND
        # actually has a coverage-aware answer on it. Subtracted out rather
        # than added to the required set, so this still catches a genuinely
        # unexpected key on every other answer, which is the vast majority.
        assert set(a) - {"coverage"} == {
            "questionId",
            "text",
            "value",
            "source",
            "relevanceScore",
            "provenance",
            "documentIds",
        }
        assert a["source"] in {
            "typed",
            "doc_extracted",
            "ai_inferred",
            "cascaded",
            "doc_attached",
            # A prefill the submitter accepted as it stood, via /confirm.
            "confirmed",
            # The submitter said the question does not apply to them — a
            # settled answer with an empty value, and NOT the same as the
            # blank a rejected prefill writes to re-open a question.
            "not_applicable",
        }
        # Only an artifact answer may claim a document; anything else naming
        # one would mean provenance and the structured link had drifted apart.
        # `confirmed` is exempt because confirming a `doc_attached` answer
        # carries its evidence links over — losing them on acceptance would
        # mean a reviewer could no longer see which file satisfied the
        # requirement they approved.
        if a["source"] not in ("doc_attached", "confirmed"):
            assert a["documentIds"] == []
    if state["currentQuestion"] is not None:
        assert set(state["currentQuestion"]) == {
            "questionId",
            "text",
            "type",
            "required",
            "options",
            "evidenceHints",
            # Why I'm being asked this...
            "rationale",
            # ...and how I answer it. Team questions come out of a governance
            # workbook and a third of them are unanswerable without it.
            "helpText",
            # A suggestion for a question the submitter cannot answer yet —
            # the GOV Number is assigned by the hub, not held by them.
            "defaultValue",
            "editorialNote",
            # The readable rewrite. It ships WITH `text`, never instead of it:
            # a rewrite that drifted would have the submitter answering an
            # easier question than the published one, so the literal wording
            # stays on the wire for the ⓘ to reveal.
            "conversationalText",
        }


# ---------------------------------------------------------------------------
# Provider hermeticity
# ---------------------------------------------------------------------------


def test_tests_run_against_the_zero_network_stub():
    assert isinstance(get_ai_provider(), StubAIProvider)


# ---------------------------------------------------------------------------
# The happy path
# ---------------------------------------------------------------------------


def test_new_session_starts_at_intake_with_everything_undecided(client):
    session = start_session(client)
    assert set(session) == {"sessionId", "submissionId", "workspace", "state"}
    state = session["state"]
    _assert_agent_state(state)

    assert state["phase"] == "INTAKE"
    assert state["answers"] == []
    assert state["ticketId"] is None
    assert state["teamQuestions"] == []
    # 22 pending / 1 ruled out with nothing answered: only Catalyst-LPAC has
    # no trigger rule at all, so it is the one team that can be settled
    # before a single question is asked.
    assert len(state["routing"]["undecided"]) == 22
    assert len(state["routing"]["ruledOut"]) == 1
    assert state["routing"]["complete"] is False
    assert state["progress"]["teamsDecided"] == 1
    assert state["currentQuestion"]["questionId"] == "request_type"
    assert state["currentQuestion"]["rationale"], "the UI needs the 'why am I being asked this' copy"


def test_full_lifecycle_intake_to_dispatch(client):
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]

    state = answer(client, session_id, "request_type", "Expansion of Data Use")
    _assert_agent_state(state)
    assert (len(state["routing"]["triggered"]), len(state["routing"]["ruledOut"])) == (0, 1)

    state = drive_intake(client, session_id)
    assert state["phase"] == "TEAM_QUESTIONS"
    assert state["routing"]["complete"] is True
    assert {team["teamId"] for team in state["routing"]["triggered"]} == {
        "data_use_enablement",
        "on_prem_hosting",
        "sec_infosec_office",
    }
    assert state["progress"]["teamsDecided"] == state["progress"]["teamsTotal"] == 23

    # Skips are surfaced with a reason rather than silently not asked. Routing
    # settles without asking fields that can no longer affect this case, and
    # every retirement is reported.
    skipped = {s["questionId"]: s["skipReason"] for s in state["skipped"]}
    assert skipped
    assert set(skipped.values()) <= {"cannot_change_routing", "not_applicable_to_request_type"}

    # Team questions appear only once routing settled, tagged with their teams.
    assert state["teamQuestions"]
    for tq in state["teamQuestions"]:
        assert set(tq) == {
            "questionId",
            "text",
            "type",
            "required",
            "options",
            "appliesToTeams",
            "kind",
            "group",
            "helpText",
            # A suggestion for a value the submitter cannot have yet (the hub
            # assigns the GOV Number). Null on every other question.
            "defaultValue",
            "editorialNote",
            # Additive readable rewrite; `text` above stays the published
            # wording and is what the sealed answer is stamped with.
            "conversationalText",
            "existingAnswer",
        }
        # `kind` decides which agent may answer this question and how it is
        # asked. An assessment question reaching the artifact matcher gets the
        # requirement echoed back as its own answer; a `field` asked as a
        # conversational turn is a typing test; a `conditional` asked before
        # its parent is a question about nothing. Vocabulary pinned here.
        assert tq["kind"] in {"artifact", "question", "field", "conditional"}
        # A `note` is not an ask and must never be handed to a submitter.
        assert tq["kind"] != "note"
        # Grouping is what makes a form block possible, so a field without one
        # would silently fall back to being asked on its own.
        assert (tq["group"] is not None) == (tq["kind"] == "field")
        assert tq["helpText"], "every team question must say how to answer it"
        assert tq["appliesToTeams"]
        # Some arrive pre-filled: an intake answer that also answers this
        # team's wording of the same fact is carried over the moment routing
        # settles (app/carryover.py). Those are `cascaded` — an unconfirmed
        # prefill — and nothing else may be answered yet.
        if tq["existingAnswer"] is not None:
            assert tq["existingAnswer"]["source"] == "cascaded"
    # The question on screen is the first OUTSTANDING one, which is no longer
    # necessarily teamQuestions[0]: carry-over pre-fills some of them the
    # moment routing settles, and asking one that already has an answer is
    # the exact thing that mechanism exists to stop.
    outstanding = [q for q in state["teamQuestions"] if q["existingAnswer"] is None]
    assert state["currentQuestion"]["questionId"] == outstanding[0]["questionId"]

    first_team_question = outstanding[0]["questionId"]
    first_value = value_for(outstanding[0])
    state = answer(client, session_id, first_team_question, first_value)
    answered = next(q for q in state["teamQuestions"] if q["questionId"] == first_team_question)
    assert answered["existingAnswer"]["value"] == first_value

    while state["phase"] == "TEAM_QUESTIONS":
        state = answer(client, session_id, state["currentQuestion"]["questionId"], value_for(state["currentQuestion"]))

    assert state["phase"] == "SEAL"
    assert state["currentQuestion"] is None
    assert state["progress"]["remaining"] == 0

    r = client.post(f"/sessions/{session_id}/seal")
    assert r.status_code == 200, r.text
    assert client.get(f"/sessions/{session_id}").json()["status"] == "sealed"

    r = client.post(f"/submissions/{submission_id}/dispatch")
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == {"ticketId", "dispatchedAt", "teamRecords", "state"}
    _assert_agent_state(body["state"])
    assert body["state"]["phase"] == "DISPATCHED"
    assert body["state"]["ticketId"] == body["ticketId"]
    assert len(body["teamRecords"]) == 3
    assert all(rec["status"] == "in_review" for rec in body["teamRecords"])

    status = client.get(f"/submissions/{submission_id}/status").json()
    assert status["overallStatus"] == "in_review"
    assert len(status["teams"]) == 3
    assert client.get(f"/sessions/{session_id}").json()["status"] == "dispatched"


def test_vendor_renewal_walk_reaches_seal_too(client):
    """The other request type routes to a different team set and a different
    question path — the flow isn't hard-wired to one branch."""
    session = start_session(client)
    session_id = session["sessionId"]

    state = answer(client, session_id, "request_type", "Software Vendor Renewals")
    assert (len(state["routing"]["triggered"]), len(state["routing"]["ruledOut"])) == (0, 1)

    state = drive_intake(client, session_id, SVR_WALK)
    assert state["routing"]["complete"] is True
    assert {team["teamId"] for team in state["routing"]["triggered"]} == {
        "compliance_technology",
        "procurement",
        "sec_infosec_office",
    }
    assert state["skipped"], "the questions this walk never reached must be reported"
    # A different request type reaches a different team set, and therefore a
    # different questionnaire — the flow is not hard-wired to one branch.
    assert {q["questionId"] for q in state["teamQuestions"]}


def test_get_session_state_matches_the_last_write(client):
    session = start_session(client)
    session_id = session["sessionId"]
    written = answer(client, session_id, "request_type", "Expansion of Data Use")

    read = client.get(f"/sessions/{session_id}")
    assert read.status_code == 200
    body = read.json()
    assert set(body) == {"sessionId", "submissionId", "workspace", "status", "state"}
    assert body["status"] == "active"
    assert body["state"] == written


# ---------------------------------------------------------------------------
# AI seams — both run inside the graph
# ---------------------------------------------------------------------------


class _MultiCaptureProvider(StubAIProvider):
    """Captures the question on screen plus one other, exactly as the real
    interview agent can."""

    def intake_interview_turn(
        self,
        message,
        history,
        pending_bank,
        current_question_id,
        routing_context,
        memory=None,
        on_stage=None,
    ):
        assert pending_bank, "the node must hand the agent the live pending bank"
        assert routing_context is not None, "the node must hand the agent real routing facts"
        # The node owns cross-turn memory and must pass it in — a probe cap
        # that never reaches the agent is a cap that does nothing.
        assert memory is not None, "the node must hand the agent its conversation memory"
        assert "probedQuestionIds" in memory and "answeredSummary" in memory
        return {
            "matches": [
                {"questionId": "request_type", "value": "Expansion of Data Use", "relevanceScore": 0.9},
                {"questionId": "GI.9", "value": True, "relevanceScore": 0.7, "provenance": "said 'client-facing'"},
            ],
            "currentAnswered": True,
            "reply": "Got it.",
            "scope": "on_task",
            "intent": "answer",
            "probedQuestionIds": [],
            "action": "none",
            "actionQuestionId": None,
        }


def test_chat_captures_land_in_graph_state_with_the_right_provenance(client, monkeypatch):
    session = start_session(client)
    session_id = session["sessionId"]

    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _MultiCaptureProvider())
    r = client.post(
        f"/sessions/{session_id}/chat",
        json={"message": "Expanding data use, and it's client-facing.", "history": []},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"reply", "captured", "draft", "state"}
    assert body["reply"] == "Got it."
    _assert_agent_state(body["state"])

    by_id = {a["questionId"]: a for a in body["state"]["answers"]}
    # The question that was actually on screen is a typed answer, and it
    # still carries a relevance score — an answer typed in chat is judged
    # exactly like one typed anywhere else, unlike provenance (which only
    # makes sense for the side-captured ones).
    assert by_id["request_type"]["source"] == "typed"
    assert by_id["request_type"]["relevanceScore"] == 0.9
    # ...anything else the agent picked up is AI-inferred, with its evidence.
    assert by_id["GI.9"]["source"] == "ai_inferred"
    assert by_id["GI.9"]["relevanceScore"] == 0.7
    assert by_id["GI.9"]["provenance"] == "said 'client-facing'"

    # Both count for routing identically — that is the point of one answer
    # space. Request type alone triggers nobody; the side-captured GI.9=True
    # activates Legal-Tech-Commercialization, so an AI-inferred answer
    # demonstrably moves routing exactly like a typed one.
    triggered = {t["teamId"] for t in body["state"]["routing"]["triggered"]}
    assert triggered == {"legal_tech_commercialization"}
    assert body["state"]["answers"] == client.get(f"/sessions/{session_id}").json()["state"]["answers"]


def test_chat_with_the_stub_captures_nothing_and_makes_no_network_call(client):
    session = start_session(client)
    session_id = session["sessionId"]
    r = client.post(f"/sessions/{session_id}/chat", json={"message": "hello", "history": []})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["captured"] == []
    assert body["state"]["answers"] == []
    assert body["reply"]


class _ExtractingProvider(StubAIProvider):
    def __init__(self):
        self.banks_seen = []

    # Signature must match AIProvider.extract_prefills, keywords included. It
    # previously omitted the trailing keywords and passed anyway, because the
    # ingest node's `except Exception` turns ANY failure — including a
    # TypeError from a mismatched double — into `extractionStatus: failed`.
    # A double that has silently stopped being called is worse than one that
    # errors, so the batch counter it records is what pins that shut.
    def extract_prefills(
        self, file_path, doc_type, question_bank, document_text="", filename="", on_batch=None
    ):
        self.banks_seen.append([q.question_id for q in question_bank])
        if on_batch:
            on_batch()
        if any(q.question_id == "request_type" for q in question_bank):
            return [
                {
                    "questionId": "request_type",
                    "value": "Expansion of Data Use",
                    "relevanceScore": 0.82,
                    "provenance": "charter p.1",
                }
            ]
        return []


def test_document_upload_extracts_over_the_current_pending_bank(client, monkeypatch):
    session = start_session(client)
    session_id = session["sessionId"]

    provider = _ExtractingProvider()
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: provider)
    _stub_document_text(monkeypatch)

    r = client.post(
        f"/sessions/{session_id}/documents",
        files=[
            ("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream")),
            ("files", ("addendum.pdf", io.BytesIO(b"fake pdf"), "application/pdf")),
        ],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"documents", "state"}
    assert [d["filename"] for d in body["documents"]] == ["charter.docx", "addendum.pdf"]
    assert all(d["extractionStatus"] == "complete" for d in body["documents"])

    extracted = body["state"]["answers"]
    assert len(extracted) == 1
    assert extracted[0]["source"] == "doc_extracted"
    assert extracted[0]["relevanceScore"] == 0.82
    assert extracted[0]["provenance"] == "charter p.1"

    # EVERY file is offered EVERY question — the bank no longer shrinks as
    # files are read.
    #
    # It used to: the second file was never shown a question the first had
    # answered. That made the first file to mention a question its owner, so
    # the winner was decided by upload ORDER rather than by evidence. Live,
    # the security document was read first and answered "Request Submitted By"
    # from "Prepared by | Daniel Osei"; the deck, whose slide 1 says
    # "Submitted by Rachel Alvarez", was never asked, because by then the
    # question had been removed from its bank. Four RI.* fields collapsed onto
    # one name that way, including "Business Owner" recorded as "Daniel Osei,
    # Technical Owner".
    #
    # Now both files see it and `_merge_doc_answers` keeps whichever answer
    # the judge scored higher. Equal scores keep the incumbent, which is why
    # the single answer below is still the charter's.
    assert "request_type" in provider.banks_seen[0]
    assert "request_type" in provider.banks_seen[1]

    # Request type is context, not a routing shortcut. Extraction records it
    # exactly like a typed answer but no team wakes until a real trigger does.
    assert body["state"]["routing"]["triggered"] == []


class _ProgressWatchingProvider(StubAIProvider):
    """Records the progress snapshot from INSIDE the extraction call.

    The whole value of this endpoint is what it says while the upload is
    still running, and TestClient is synchronous — by the time a test could
    issue a second request the work is over. Sampling the store from within
    the provider is the only way to assert on the mid-flight states without
    threading a real concurrent client through the suite.
    """

    def __init__(self, session_id):
        self.session_id = session_id
        self.seen = []

    def extract_prefills(
        self, file_path, doc_type, question_bank, document_text="", filename="", on_batch=None
    ):
        from govhub.engine import progress

        self.seen.append(progress.snapshot_for_session(self.session_id))
        if on_batch:
            on_batch()
        return []


def test_ingest_progress_is_null_before_any_upload(client):
    session = start_session(client)
    session_id = session["sessionId"]
    r = client.get(f"/sessions/{session_id}/ingest-progress")
    assert r.status_code == 200, r.text
    assert r.json() is None


def test_ingest_progress_reports_each_stage_while_the_upload_runs(client, monkeypatch):
    session_id = start_session(client)["sessionId"]
    provider = _ProgressWatchingProvider(session_id)
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: provider)
    _stub_document_text(monkeypatch)

    r = client.post(
        f"/sessions/{session_id}/documents",
        files=[
            ("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream")),
            ("files", ("addendum.pdf", io.BytesIO(b"fake pdf"), "application/pdf")),
        ],
    )
    assert r.status_code == 200, r.text

    # One sample per file, taken mid-extraction.
    assert len(provider.seen) == 2
    first, second = provider.seen

    # Both files are named from the very first moment, before either is read —
    # that is what `begin` being called by the service (not the graph node)
    # buys, and it is why the panel is never blank.
    assert [f["filename"] for f in first["files"]] == ["charter.docx", "addendum.pdf"]

    assert first["active"] is True
    assert first["stage"] == "extracting"
    assert first["fileIndex"] == 0
    assert first["fileCount"] == 2
    assert first["files"][0]["stage"] == "extracting"
    # Text was parsed BEFORE extraction started, and its real length recorded.
    assert first["files"][0]["characters"] is not None
    # A denominator exists by the time the bar is asked to be determinate.
    assert first["files"][0]["passesTotal"] >= 1
    # The second file has not been touched yet.
    assert first["files"][1]["stage"] == "queued"
    assert first["files"][1]["characters"] is None

    # By the second file the first is finished and the index has advanced.
    assert second["fileIndex"] == 1
    assert second["files"][0]["stage"] == "done"
    assert second["files"][1]["stage"] == "extracting"

    # And once the request returns, nothing reports itself as still running —
    # this is what a polling client stops on, so it has to be true even
    # though no further work will ever touch the record.
    final = client.get(f"/sessions/{session_id}/ingest-progress").json()
    assert final["active"] is False
    assert final["stage"] == "done"
    assert [f["stage"] for f in final["files"]] == ["done", "done"]


def test_ingest_progress_goes_inactive_when_the_upload_fails(client, monkeypatch):
    """A run that dies must stop reporting itself as active. Otherwise the
    panel spins forever over a request that already failed — the exact
    ambiguity this endpoint exists to remove."""
    session_id = start_session(client)["sessionId"]

    def explode(*_a, **_kw):
        raise RuntimeError("checkpointer is down")

    # Patched on the service, not the graph module: the service imported
    # `get_graph_app` by name at import time, so rebinding it on
    # `submission_graph` would leave the live reference untouched and the
    # upload would quietly succeed — which is how this test first passed
    # while proving nothing.
    monkeypatch.setattr(submission_service, "_resume", explode)

    with pytest.raises(RuntimeError):
        client.post(
            f"/sessions/{session_id}/documents",
            files=[("files", ("charter.docx", io.BytesIO(b"x"), "application/octet-stream"))],
        )

    snapshot = client.get(f"/sessions/{session_id}/ingest-progress").json()
    assert snapshot["active"] is False


def test_document_upload_rejects_an_unsupported_type(client):
    session = start_session(client)
    r = client.post(
        f"/sessions/{session['sessionId']}/documents",
        files=[("files", ("notes.txt", io.BytesIO(b"nope"), "text/plain"))],
    )
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "UNSUPPORTED_DOC_TYPE"


def test_corrupt_supported_document_is_kept_but_marked_unreadable(client):
    """A .pptx suffix is not proof of a valid PowerPoint package.

    The request remains usable and the bad file stays visible for audit, but
    the UI must say "could not be read" rather than the former false "read".
    """
    session_id = start_session(client)["sessionId"]
    r = client.post(
        f"/sessions/{session_id}/documents",
        files=[("files", ("broken.pptx", io.BytesIO(b"not a zip package"), "application/vnd.openxmlformats-officedocument.presentationml.presentation"))],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["documents"][0]["filename"] == "broken.pptx"
    assert body["documents"][0]["extractionStatus"] == "failed"
    assert body["state"]["phase"] == "INTAKE"
    assert body["state"]["currentQuestion"]["questionId"] == "request_type"


def test_clearledger_solution_overview_uploads_and_parses_as_a_real_pptx(client):
    """Exercise the demo's actual solution-overview file, not synthetic bytes.

    The stub provider deliberately extracts no answers; this pins the upload,
    storage, and PowerPoint text parser while keeping the test offline.
    """
    fixture = (
        DOCS_DIR / "demo-fixtures" / "ClearLedger Solution Overview - SVR Demo-08132026.pptx"
    )
    assert fixture.is_file(), "the ClearLedger demo deck fixture is missing"

    session = start_session(client)
    session_id = session["sessionId"]
    with fixture.open("rb") as deck:
        r = client.post(
            f"/sessions/{session_id}/documents",
            files=[
                (
                    "files",
                    (fixture.name, deck, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
                )
            ],
        )

    assert r.status_code == 200, r.text
    document = r.json()["documents"][0]
    assert document["filename"] == fixture.name
    assert document["docType"] == "pptx"
    assert document["extractionStatus"] == "complete"
    from govhub.engine import config

    stored = list(
        (Path(config.UPLOAD_DIR) / session["submissionId"]).glob(
            f"{document['documentId']}_*"
        )
    )
    assert len(stored) == 1, "the uploaded deck was not retained"

    parsed = submission_graph._extract_text(str(stored[0]), "pptx")
    assert "ClearLedger" in parsed
    assert "no offshore involvement, no ai, no sensitive data" in parsed.lower()


# ---------------------------------------------------------------------------
# Guard rails
# ---------------------------------------------------------------------------


def test_answering_a_question_the_engine_is_not_asking_is_rejected(client):
    """A team question does not exist until routing settles, and an id that
    exists nowhere never does. Neither may be written."""
    session = start_session(client)
    session_id = session["sessionId"]

    r = client.post(
        f"/sessions/{session_id}/answer",
        json={"questionId": "sec_vsrm_q007_edu", "value": "Acme Corp"},
    )
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "NOT_ASKABLE"

    r = client.post(f"/sessions/{session_id}/answer", json={"questionId": "nope", "value": 1})
    assert r.status_code == 422, "an unknown id is never answerable"


def test_correcting_an_earlier_answer_re_derives_everything(client):
    """Revising an answer must genuinely re-open routing, not leave a stale
    decision behind. This is the payoff of deriving phase and routing from
    `answers` on every pass rather than storing them."""
    session = start_session(client)
    session_id = session["sessionId"]

    # Complete an Expansion of Data Use, including one team artifact answer.
    state = drive_intake(client, session_id)
    assert state["phase"] == "TEAM_QUESTIONS"
    assert len(state["routing"]["triggered"]) == 3
    edu_team = state["teamQuestions"][0]
    edu_team_question = edu_team["questionId"]
    state = answer(client, session_id, edu_team_question, value_for(edu_team))

    # Now switch request type. Every derived thing is recomputed: a different
    # team set, a different questionnaire, and the EDU team answer dropped.
    state = answer(client, session_id, "request_type", "Software Vendor Renewals")
    assert edu_team_question not in {q["questionId"] for q in state["teamQuestions"]}
    assert edu_team_question not in {a["questionId"] for a in state["answers"]}, (
        "a team answer must not outlive the request type that asked for it"
    )

    # The intake answers that still apply survive — nothing is thrown away
    # merely because something else changed.
    answered = {a["questionId"] for a in state["answers"]}
    assert {"request_type", "GI.9", "GI.11", "O.1", "D.3"} <= answered

    # Finish as a vendor renewal. Every surviving answer belongs to a question
    # that is actually part of this submission.
    state = drive_intake(client, session_id, SVR_WALK)
    while state["phase"] == "TEAM_QUESTIONS":
        state = answer(client, session_id, state["currentQuestion"]["questionId"], value_for(state["currentQuestion"]))

    intake_ids = {q["questionId"] for q in state["skipped"]} | {
        a["questionId"] for a in state["answers"]
    }
    applicable = {q["questionId"] for q in state["teamQuestions"]}
    assert edu_team_question not in {a["questionId"] for a in state["answers"]}, (
        "a team artifact answer must not outlive the request type that asked for it"
    )
    for a in state["answers"]:
        assert a["questionId"] in applicable or a["questionId"] in intake_ids

    # The record tables follow graph state rather than accumulating history:
    # the pruned answers and the activations for teams that no longer trigger
    # are gone from the database too.
    from govhub.engine import models
    from govhub.engine.database import SessionLocal

    db = SessionLocal()
    try:
        submission_id = client.get(f"/sessions/{session_id}").json()["submissionId"]
        rows = {r.question_id for r in db.query(models.Answer).filter_by(submission_id=submission_id)}
        assert rows == {a["questionId"] for a in state["answers"]}
        assert edu_team_question not in rows
        activations = {r.team_id for r in db.query(models.TeamActivation).filter_by(submission_id=submission_id)}
        assert activations == {t["teamId"] for t in state["routing"]["triggered"]}
    finally:
        db.close()


def test_a_question_the_engine_will_never_ask_stays_refused(client):
    """Correction is allowed; answering an irrelevance is not."""
    session = start_session(client)
    session_id = session["sessionId"]
    drive_intake(client, session_id)

    r = client.post(f"/sessions/{session_id}/answer", json={"questionId": "SVR.AI_NEW", "value": True})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "NOT_ASKABLE"


def test_seal_before_the_questions_are_done_is_rejected(client):
    session = start_session(client)
    r = client.post(f"/sessions/{session['sessionId']}/seal")
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "SEAL_NOT_READY"


def test_dispatch_before_seal_is_rejected(client):
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]
    drive_intake(client, session_id)

    r = client.post(f"/submissions/{submission_id}/dispatch")
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "DISPATCH_NOT_READY"
    assert client.get(f"/submissions/{submission_id}/status").json()["overallStatus"] == "in_progress"


def test_a_sealed_submission_cannot_be_edited(client):
    session_id, _, _ = drive_to_seal(client)
    r = client.post(f"/sessions/{session_id}/answer", json={"questionId": "GI.9", "value": False})
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "ALREADY_SEALED"


def test_a_dispatched_submission_stays_immutable_allows_chat_and_can_be_withdrawn(client):
    session_id, submission_id, _ = drive_to_seal(client)
    assert client.post(f"/submissions/{submission_id}/dispatch").status_code == 201

    before = client.get(f"/sessions/{session_id}").json()["state"]
    r = client.post(f"/sessions/{session_id}/chat", json={"message": "one more thing", "history": []})
    assert r.status_code == 200, r.text
    assert r.json()["captured"] == []
    assert r.json()["state"] == before

    r = client.delete(f"/submissions/{submission_id}")
    assert r.status_code == 204
    status = client.get(f"/submissions/{submission_id}/status").json()
    assert status["overallStatus"] == "discarded"
    assert status["teams"] == []


def test_unknown_ids_are_404(client):
    assert client.get("/sessions/nope").status_code == 404
    assert client.get("/submissions/nope/status").status_code == 404
    assert client.post("/submissions/nope/dispatch").status_code == 404


@pytest.mark.parametrize("path", ["/sessions/{s}/answer", "/sessions/{s}/chat", "/sessions/{s}/seal"])
def test_discarded_submission_is_closed_for_writes(client, path):
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]
    assert client.delete(f"/submissions/{submission_id}").status_code == 204

    r = client.post(path.format(s=session_id), json={"questionId": "request_type", "value": "x", "message": "x"})
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "SUBMISSION_DISCARDED"


# ---------------------------------------------------------------------------
# Audit + clarifications
# ---------------------------------------------------------------------------


def test_every_state_change_writes_an_audit_entry(client):
    session_id, submission_id, _ = drive_to_seal(client)
    client.post(f"/submissions/{submission_id}/dispatch")

    entries = client.get(f"/submissions/{submission_id}/audit").json()
    actions = [e["action"] for e in entries]
    assert actions[0] == "SESSION_STARTED"
    # Dispatch auto-assigns a Task Force Lead (TFL-01) as its own audited
    # step, so TASKFORCE_ASSIGNED legitimately lands right after DISPATCHED,
    # not the other way around -- see app/taskforce/service.py:assign_on_dispatch.
    assert actions[-2] == "DISPATCHED"
    assert actions[-1] == "TASKFORCE_ASSIGNED"
    assert "SEALED" in actions
    # One ANSWER_RECORDED per answer of record — 7 intake plus every team
    # question EDU_WALK's triggered teams ask. Asserted against the derived
    # state rather than a literal, because the team-question count is seeded
    # from the governance workbook (scripts/ingest_team_questions.py) and
    # legitimately moves when that workbook is re-ingested; a hard-coded
    # number here fails on a data refresh that broke nothing.
    final = client.get(f"/sessions/{session_id}").json()["state"]
    # One ANSWER_RECORDED per answer the SUBMITTER gave. Not per answer of
    # record: carry-over fills team questions inside the route pass that
    # another answer triggered (app/carryover.py), so those legitimately have
    # no event of their own — they are derived, not submitted.
    typed = [a for a in final["answers"] if a["source"] == "typed"]
    assert actions.count("ANSWER_RECORDED") == len(typed)
    assert all(q["existingAnswer"] is not None for q in final["teamQuestions"])


def test_clarification_dedupes_across_teams_and_releases_both(client):
    _, submission_id, _ = drive_to_seal(client)
    dispatched = client.post(f"/submissions/{submission_id}/dispatch").json()
    team_a, team_b = [rec["teamId"] for rec in dispatched["teamRecords"][:2]]

    for team in (team_a, team_b):
        r = client.post(
            f"/dev/submissions/{submission_id}/clarifications",
            json={"questionId": "GI.9", "question": "Which client accesses it?", "askedBy": team},
        )
        assert r.status_code == 200, r.text

    clarifications = client.get(f"/submissions/{submission_id}/clarifications").json()
    assert len(clarifications) == 1, "the same question from two teams is one ask"
    assert sorted(clarifications[0]["dedupedTeams"]) == sorted([team_a, team_b])

    status = {t["teamId"]: t["status"] for t in client.get(f"/submissions/{submission_id}/status").json()["teams"]}
    # Both teams are HELD, whichever engagement they have. Asserting a literal
    # here used to work only because every team reported `in_review`; an
    # informed team now reports `informed`, and the property under test is
    # that one question holds both askers — not what either is called.
    assert status[team_a] == "clarification_requested"
    assert status[team_b] == "clarification_requested"

    r = client.post(
        f"/submissions/{submission_id}/clarifications/{clarifications[0]['clarificationId']}/answer",
        json={"answer": {"value": "Acme Health, read-only."}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "answered"

    status = {t["teamId"]: t["status"] for t in client.get(f"/submissions/{submission_id}/status").json()["teams"]}
    # Released — neither is still waiting on the submitter. The exact status
    # each falls back to depends on its engagement (`in_review` for an
    # approver, `informed` for a team that is only cc'd), and pinning one
    # literal would be asserting the engagement rather than the release.
    assert status[team_a] != "clarification_requested"
    assert status[team_b] != "clarification_requested"


def test_confirm_accepts_prefills_without_rescoring_them(client, monkeypatch):
    """Bulk accept keeps the answer exactly as it stood.

    The value, the score and the evidence are what made the prefill worth
    accepting; re-deriving them on confirmation would both cost a model call
    per answer and lose the provenance. Only `source` moves.
    """
    session_id = start_session(client)["sessionId"]
    provider = _ExtractingProvider()
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: provider)
    _stub_document_text(monkeypatch)

    client.post(
        f"/sessions/{session_id}/documents",
        files=[("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    )
    before = client.get(f"/sessions/{session_id}").json()["state"]
    prefill = next(a for a in before["answers"] if a["questionId"] == "request_type")
    assert prefill["source"] == "doc_extracted"

    # A judge call here would be a bug, not a slow path — pin it shut.
    def explode(*_a, **_kw):
        raise AssertionError("confirming must not re-score")

    monkeypatch.setattr(submission_graph, "_score_block", explode)

    r = client.post(f"/sessions/{session_id}/confirm", json={"questionIds": ["request_type"]})
    assert r.status_code == 200, r.text
    after = next(
        a for a in r.json()["state"]["answers"] if a["questionId"] == "request_type"
    )
    assert after["source"] == "confirmed"
    assert after["value"] == prefill["value"]
    assert after["relevanceScore"] == prefill["relevanceScore"]
    assert after["provenance"] == prefill["provenance"]


def test_confirm_skips_ids_that_are_not_prefills_and_is_idempotent(client, monkeypatch):
    """Issued against a snapshot the client rendered a moment ago, so an id
    that has since been settled by hand must not fail the whole batch."""
    session_id = start_session(client)["sessionId"]
    provider = _ExtractingProvider()
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: provider)
    _stub_document_text(monkeypatch)
    client.post(
        f"/sessions/{session_id}/documents",
        files=[("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    )

    ok = client.post(
        f"/sessions/{session_id}/confirm",
        json={"questionIds": ["request_type", "does-not-exist", "AI.1"]},
    )
    assert ok.status_code == 200, ok.text
    confirmed = [a for a in ok.json()["state"]["answers"] if a["source"] == "confirmed"]
    assert [a["questionId"] for a in confirmed] == ["request_type"]

    # Second pass: nothing left to confirm, still a 200, state unchanged.
    again = client.post(f"/sessions/{session_id}/confirm", json={"questionIds": ["request_type"]})
    assert again.status_code == 200, again.text
    assert [a["questionId"] for a in again.json()["state"]["answers"] if a["source"] == "confirmed"] == [
        "request_type"
    ]


def test_not_applicable_closes_a_question_while_a_rejection_reopens_it(client):
    """The two blanks mean opposite things and must not share a shape.

    Rejecting a prefill writes an empty value precisely so the question comes
    BACK and is asked directly — nothing is ever routed off an unconfirmed
    guess. "This does not apply to my submission" writes an empty value too,
    but is a settled answer.

    Shipped sharing one representation, `graph/state.py` read the skip as a
    rejection and re-served the same question forever: the transcript showed
    the answer recorded, the composer showed "finding the next question…",
    and the interview never moved.
    """
    session_id = start_session(client)["sessionId"]
    state = drive_intake(client, session_id, SVR_WALK)
    assert state["phase"] == "TEAM_QUESTIONS"

    qid = state["currentQuestion"]["questionId"]
    r = client.post(
        f"/sessions/{session_id}/answer",
        json={"questionId": qid, "value": None, "notApplicable": True},
    )
    assert r.status_code == 200, r.text
    state = r.json()["state"]

    # Settled: recorded, and the interview has moved on.
    recorded = next(q for q in state["teamQuestions"] if q["questionId"] == qid)
    assert recorded["existingAnswer"] is not None
    assert recorded["existingAnswer"]["source"] == "not_applicable"
    assert recorded["existingAnswer"]["value"] is None
    # Not scored — there is no value to judge the relevance of.
    assert recorded["existingAnswer"]["relevanceScore"] is None
    assert state["currentQuestion"]["questionId"] != qid

    # A plain blank still re-opens, unchanged.
    nxt = state["currentQuestion"]["questionId"]
    state = client.post(
        f"/sessions/{session_id}/answer", json={"questionId": nxt, "value": None}
    ).json()["state"]
    reopened = next(q for q in state["teamQuestions"] if q["questionId"] == nxt)
    assert reopened["existingAnswer"] is None
    assert state["currentQuestion"]["questionId"] == nxt


class _RoutingProvider(StubAIProvider):
    """Answers the whole SVR routing walk from one document, which is the
    path this gate exists for: nothing is typed, and yet every team resolves."""

    def extract_prefills(
        self, file_path, doc_type, question_bank, document_text="", filename="", on_batch=None
    ):
        if on_batch:
            on_batch()
        wanted = {q.question_id for q in question_bank}
        return [
            {"questionId": qid, "value": val, "relevanceScore": 0.9, "provenance": "charter p.1"}
            for qid, val in SVR_WALK.items()
            if qid in wanted
        ]


def test_a_document_that_routes_everything_still_stops_at_the_confirm_gate(client, monkeypatch):
    """PRD phase 4: "none of it counts toward the record until I confirm it".

    The most useful path through this product was also the one that skipped
    the only HUMAN gate protecting it — upload a charter, extraction answers
    the intake bank, routing resolves all 23 teams, and the submitter lands in
    team questions having confirmed nothing. Thirteen governance teams engaged
    on a model's reading of a deck.
    """
    session_id = start_session(client)["sessionId"]
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _RoutingProvider())
    _stub_document_text(monkeypatch)

    state = client.post(
        f"/sessions/{session_id}/documents",
        files=[("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    ).json()["state"]
    _assert_agent_state(state)

    # Routing is settled off the document alone...
    assert state["routing"]["complete"] is True
    assert state["progress"]["teamsDecided"] == state["progress"]["teamsTotal"]
    # ...and the flow stops rather than walking into team questions.
    assert state["phase"] == "CONFIRM_INTAKE"
    # No single question is "current": the whole set needs one decision.
    assert state["currentQuestion"] is None

    from govhub.engine import question_bank as _qb

    intake_ids = {q["questionId"] for q in _qb.intake_bank()}
    pending = [
        a for a in state["answers"] if a["questionId"] in intake_ids and a["source"] == "doc_extracted"
    ]
    assert pending, "the gate must be holding something"

    # Confirming them releases the gate.
    state = client.post(
        f"/sessions/{session_id}/confirm",
        json={"questionIds": [a["questionId"] for a in pending]},
    ).json()["state"]
    assert state["phase"] == "TEAM_QUESTIONS"
    assert all(
        a["source"] == "confirmed" for a in state["answers"] if a["questionId"] in intake_ids
    )


def test_rejecting_a_pre_fill_at_the_gate_re_opens_routing(client, monkeypatch):
    """The gate has to be able to say no, or it is a speed bump. Blanking an
    answer that decided routing sends the phase back to INTAKE and asks that
    question directly."""
    session_id = start_session(client)["sessionId"]
    monkeypatch.setattr(submission_graph, "get_ai_provider", lambda: _RoutingProvider())
    _stub_document_text(monkeypatch)
    state = client.post(
        f"/sessions/{session_id}/documents",
        files=[("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    ).json()["state"]
    assert state["phase"] == "CONFIRM_INTAKE"

    state = client.post(
        f"/sessions/{session_id}/answer", json={"questionId": "request_type", "value": None}
    ).json()["state"]

    assert state["phase"] == "INTAKE"
    assert state["routing"]["complete"] is False
    assert state["currentQuestion"]["questionId"] == "request_type"


def test_a_schema_rejection_uses_this_apis_error_shape(client):
    """FastAPI's default 422 is a `{"detail": [...]}` dump that echoes the input.

    Two problems. Every client here parses `{code, message}` and would get
    neither, so a routine mistake surfaces as an unrecognisable failure. And
    the echo is unbounded — posting 156 answers to a 40-item endpoint returned
    all 156 back inside the error body.
    """
    session = start_session(client)
    over_cap = {"answers": [{"questionId": f"q{i}", "value": "x"} for i in range(156)]}

    r = client.post(f"/sessions/{session['sessionId']}/answers", json=over_cap)
    assert r.status_code == 422
    body = r.json()

    assert body["code"] == "INVALID_REQUEST"
    assert "answers" in body["message"]
    assert "detail" not in body, "the raw Pydantic dump leaked through"

    # The submitted values must not come back. Checking the serialised body so
    # this catches an echo anywhere in it, however nested.
    assert "q100" not in r.text, "the request payload was echoed into the error"


def test_a_client_cannot_declare_how_the_system_obtained_an_answer(client):
    """The source field on /answer is a narrow, deliberate hole.

    A submitter may say "I accepted the assistant's draft" or "I edited it",
    because only they know that. They may NOT say "this came from a document"
    or "this is confirmed" — those describe how the SYSTEM obtained a value,
    and a browser that could assert them could launder any typed answer into
    one that looks document-derived and inherits the trust that carries.
    """
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    target = state["currentQuestion"]["questionId"]

    for forged in ("doc_extracted", "confirmed", "cascaded", "typed", "doc_attached"):
        r = client.post(
            f"/sessions/{session['sessionId']}/answer",
            json={"questionId": target, "value": "x", "source": forged},
        )
        assert r.status_code == 422, f"'{forged}' was accepted as a client-declared source"


def test_an_accepted_draft_is_recorded_as_distinct_from_a_typed_answer(client):
    """Agreeing with a suggestion is weaker evidence than writing the same
    words, and the record has to be able to show a reviewer which happened."""
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    target = state["currentQuestion"]["questionId"]

    body = client.post(
        f"/sessions/{session['sessionId']}/answer",
        json={"questionId": target, "value": "offshore development only", "source": "ai_suggested_accepted"},
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert answers[target]["source"] == "ai_suggested_accepted"


def test_an_edited_draft_is_distinguishable_from_one_accepted_wholesale(client):
    from tests.conftest import SVR_WALK, drive_intake, start_session

    session = start_session(client)
    state = drive_intake(client, session["sessionId"], SVR_WALK)
    target = state["currentQuestion"]["questionId"]

    body = client.post(
        f"/sessions/{session['sessionId']}/answer",
        json={"questionId": target, "value": "dev only, plus UAT", "source": "ai_suggested_edited"},
    ).json()

    answers = {a["questionId"]: a for a in body["state"]["answers"]}
    assert answers[target]["source"] == "ai_suggested_edited"


# ---------------------------------------------------------------------------
# Document relevance — the advisory "is this even a governance document" check
# ---------------------------------------------------------------------------


def test_an_unrelated_document_is_flagged_without_blocking_the_upload(client, monkeypatch):
    """A grocery list uploads fine, is readable, and carries a warning.

    The three properties that matter together: the upload SUCCEEDS (a model
    does not get to refuse a submitter's file), the verdict reaches the wire so
    the UI can ask about it, and nothing about extraction or routing changed.
    """
    _stub_document_text(monkeypatch, "Milk, eggs, sourdough bread, coffee beans.")
    monkeypatch.setattr(
        StubAIProvider,
        "judge_document_relevance",
        lambda self, text, filename: {"relevant": False, "reason": "Looks like a grocery list."},
        raising=False,
    )

    session = start_session(client)
    r = client.post(
        f"/sessions/{session['sessionId']}/documents",
        files=[("files", ("groceries.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    )
    assert r.status_code == 200, r.text
    document = r.json()["documents"][0]
    assert document["extractionStatus"] == "complete"
    assert document["relevance"] == {"relevant": False, "reason": "Looks like a grocery list."}


def test_a_document_relevance_check_that_cannot_run_reports_nothing(client, monkeypatch):
    """No verdict is NOT a passing verdict.

    The stub has no model, so it returns None and the field stays null. A UI
    that treated absence as approval — or as a warning — would be inventing a
    judgement nobody made.
    """
    _stub_document_text(monkeypatch)
    session = start_session(client)
    r = client.post(
        f"/sessions/{session['sessionId']}/documents",
        files=[("files", ("charter.docx", io.BytesIO(b"fake docx"), "application/octet-stream"))],
    )
    assert r.status_code == 200, r.text
    assert r.json()["documents"][0]["relevance"] is None
