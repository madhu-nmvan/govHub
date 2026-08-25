"""
SUB-13 / SUB-14 / SUB-03 — reuse across submissions.

The property that matters most here is the one that is easiest to get wrong:
a copied answer must be a PROPOSAL, not a fact. If copy-forward ever produced
`typed` answers, a submitter could dispatch to thirteen teams on values they
never looked at, carried from a request they raised months earlier.
"""
from __future__ import annotations

from tests.conftest import EDU_WALK, SVR_WALK, drive_to_seal, start_session


def _seal_one(client, walk=EDU_WALK):
    session_id, submission_id, _ = drive_to_seal(client, walk)
    return session_id, submission_id


def test_previous_lists_only_sealed_submissions(client):
    _, sealed_id = _seal_one(client)
    draft = start_session(client)  # started, never sealed

    items = client.get("/submissions/previous").json()["items"]
    ids = {i["submissionId"] for i in items}
    assert sealed_id in ids
    assert draft["submissionId"] not in ids, "an unsealed draft was offered as a starting point"


def test_copyable_offers_prior_answers_without_applying_them(client):
    _, source_id = _seal_one(client)
    fresh = start_session(client)

    items = client.get(
        f"/submissions/{fresh['submissionId']}/copyable", params={"from_": source_id}
    ).json()["items"]
    assert items, "nothing was offered from a fully answered prior submission"

    # Offered, not applied — the new submission is still empty.
    state = client.get(f"/sessions/{fresh['sessionId']}").json()["state"]
    assert state["answers"] == []

    # `request_type` is about THIS request, so it is flagged rather than
    # silently carried.
    by_id = {i["questionId"]: i for i in items}
    if "request_type" in by_id:
        assert by_id["request_type"]["stale"] is True


def test_copied_answers_are_unconfirmed_prefills_not_facts(client):
    """The whole safety property of SUB-14 in one assertion."""
    _, source_id = _seal_one(client)
    fresh = start_session(client)

    offered = client.get(
        f"/submissions/{fresh['submissionId']}/copyable", params={"from_": source_id}
    ).json()["items"]
    # Take the durable ones, as the UI's default selection does.
    ids = [i["questionId"] for i in offered if not i["stale"]][:5]
    assert ids, "nothing durable was offered"

    r = client.post(
        f"/sessions/{fresh['sessionId']}/copy-forward",
        json={"sourceSubmissionId": source_id, "questionIds": ids},
    )
    assert r.status_code == 200, r.text
    answers = {a["questionId"]: a for a in r.json()["state"]["answers"]}

    for qid in ids:
        assert qid in answers, f"{qid} was not carried over"
        a = answers[qid]
        assert a["source"] == "cascaded", "a copied answer became a fact of record"
        assert a["relevanceScore"] is not None
        assert "earlier request" in (a["provenance"] or "")


def test_copied_answers_survive_the_next_graph_write(client):
    """`models.Answer` is a mirror, resynced from checkpoint state on every
    write. Anything written straight into it — as an earlier version of this
    did — is deleted by the next `_sync_answers`, and the submitter watches
    their copied answers vanish."""
    _, source_id = _seal_one(client)
    fresh = start_session(client)

    offered = client.get(
        f"/submissions/{fresh['submissionId']}/copyable", params={"from_": source_id}
    ).json()["items"]
    ids = [i["questionId"] for i in offered if not i["stale"]][:3]
    client.post(
        f"/sessions/{fresh['sessionId']}/copy-forward",
        json={"sourceSubmissionId": source_id, "questionIds": ids},
    )

    # Any other write at all — this is the resync that used to wipe them.
    state = client.get(f"/sessions/{fresh['sessionId']}").json()["state"]
    q = state.get("currentQuestion")
    if q is not None:
        client.post(
            f"/sessions/{fresh['sessionId']}/answer",
            json={"questionId": q["questionId"], "value": EDU_WALK.get(q["questionId"], "x")},
        )

    after = {a["questionId"] for a in client.get(f"/sessions/{fresh['sessionId']}").json()["state"]["answers"]}
    for qid in ids:
        assert qid in after, f"{qid} was wiped by the next graph write"


def test_copy_forward_never_overwrites_an_answer_given_here(client):
    _, source_id = _seal_one(client)
    fresh = start_session(client)
    sid = fresh["sessionId"]

    state = client.get(f"/sessions/{sid}").json()["state"]
    q = state["currentQuestion"]
    mine = SVR_WALK.get(q["questionId"], EDU_WALK.get(q["questionId"]))
    client.post(f"/sessions/{sid}/answer", json={"questionId": q["questionId"], "value": mine})

    client.post(
        f"/sessions/{sid}/copy-forward",
        json={"sourceSubmissionId": source_id, "questionIds": [q["questionId"]]},
    )

    answers = {a["questionId"]: a for a in client.get(f"/sessions/{sid}").json()["state"]["answers"]}
    assert answers[q["questionId"]]["source"] == "typed", "a copy reached back over a real answer"
    assert answers[q["questionId"]]["value"] == mine


def test_duplicate_check_warns_on_a_near_identical_request_and_never_blocks(client):
    _, first = _seal_one(client)
    session_id, second, _ = drive_to_seal(client, EDU_WALK)  # the same walk again

    body = client.get(f"/submissions/{second}/duplicate-check").json()
    assert body["matches"], "an identical walk was not flagged"
    # `first` is one of several identical sealed submissions this module
    # leaves behind, so assert on the PROPERTY rather than on which one
    # surfaced: an exact re-walk must score 1.0 and be reported.
    match = body["matches"][0]
    assert match["similarity"] == 1.0
    assert body["totalMatches"] >= 1
    assert first is not None
    # Actionable: it names the fields it matched on, not just a percentage.
    assert match["matchedOn"]

    # And it is a warning only — the duplicate still dispatches.
    assert client.post(f"/submissions/{second}/dispatch").status_code in (200, 201)


def test_a_different_request_type_is_not_flagged_as_a_duplicate(client):
    """The gate that stops the whole feature crying wolf. An expansion of data
    use and a vendor renewal share most of their intake answers by
    construction — hosting, offshore posture, PHI — and would score as near
    duplicates on raw agreement alone."""
    _, edu = _seal_one(client, EDU_WALK)
    _, other, _ = drive_to_seal(client, SVR_WALK)

    body = client.get(f"/submissions/{other}/duplicate-check").json()
    flagged = {m["submissionId"] for m in body["matches"]}
    assert edu not in flagged, "a different request type was flagged as a duplicate"


def test_document_warnings_are_empty_when_nothing_was_uploaded(client):
    fresh = start_session(client)
    body = client.get(f"/submissions/{fresh['submissionId']}/document-warnings").json()
    assert body["warnings"] == []


def _document_row(submission_id: str, filename: str = "charter.pptx"):
    """A document that extraction has finished with, having produced nothing.

    The state both branches of the warning describe — the difference between
    them is only WHY nothing came out, which the row itself cannot say.
    """
    import uuid

    from govhub.engine import models
    from govhub.engine.database import SessionLocal

    doc_id = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(
            models.Document(
                id=doc_id,
                submission_id=submission_id,
                filename=filename,
                doc_type="project_charter",
                extraction_status="complete",
                stored_path=f"/tmp/{filename}",
            )
        )
        db.commit()
    return doc_id


def test_an_unread_document_blames_the_missing_provider_not_the_file(client):
    """The built-in provider never opens the file.

    `extract_prefills` returns [] without reading anything, so an unread
    document is indistinguishable from a wrong attachment by its result alone.
    Telling the submitter to check the file sends them off to re-export
    something that was never read — the one thing the warning must not do.
    """
    fresh = start_session(client)
    _document_row(fresh["submissionId"])

    body = client.get(f"/submissions/{fresh['submissionId']}/document-warnings").json()
    assert len(body["warnings"]) == 1
    message = body["warnings"][0]["message"]

    assert "never read" in message
    assert "Settings" in message, "the message must say where to fix it"
    assert "wrong file" not in message, "blamed the document for a missing credential"
    assert "selectable text" not in message, "blamed the document for a missing credential"


def test_a_configured_provider_does_blame_the_file(client, monkeypatch):
    """With a model connected the original reasoning holds again.

    Extraction really did run and really did produce nothing, so the wrong
    attachment / no text layer advice is now the correct advice — this is the
    branch that must survive the fix above.
    """
    from govhub.engine.ai import settings as ai_settings

    monkeypatch.setattr(ai_settings.current(), "provider", "gemini")
    monkeypatch.setattr(ai_settings.current(), "gemini_api_key", "test-key")
    monkeypatch.setattr(ai_settings.current(), "gemini_model", "gemini-2.0-flash")

    fresh = start_session(client)
    _document_row(fresh["submissionId"], "wrong-deck.pptx")

    body = client.get(f"/submissions/{fresh['submissionId']}/document-warnings").json()
    message = body["warnings"][0]["message"]

    assert "wrong file" in message
    assert "never read" not in message


# ---------------------------------------------------------------------------
# A request has to be tellable apart from another request
# ---------------------------------------------------------------------------


def test_the_submitters_name_reaches_the_reviewer(client):
    """The name was browser-local, so reviewers never saw it.

    It lived in the submitter's own localStorage. A reviewer opening the queue
    has no access to that, so the label fell through to `request_type` — which
    is identical for every ticket of a type. With five Software Vendor Renewals
    open, nothing on the row distinguished them but the ticket number.
    """
    from govhub.engine.reviewer.service import _request_label
    from govhub.engine.database import SessionLocal

    created = client.post("/sessions", json={"title": "FlowDesk Vendor Renewal"}).json()

    with SessionLocal() as db:
        label, _ = _request_label(db, created["submissionId"])
    assert label == "FlowDesk Vendor Renewal"


def test_renaming_uses_the_same_idempotent_resume(client):
    """The session is created before the submitter has typed a name.

    So the title has to be settable on the resume that already happens, rather
    than needing an endpoint of its own.
    """
    from govhub.engine.reviewer.service import _request_label
    from govhub.engine.database import SessionLocal

    created = client.post("/sessions", json={}).json()
    client.post("/sessions", json={"sessionId": created["sessionId"], "title": "Named Later"})

    with SessionLocal() as db:
        label, _ = _request_label(db, created["submissionId"])
    assert label == "Named Later"


def test_an_empty_title_never_clears_an_existing_name(client):
    """A retry that carries no name means "nothing to say", not "erase it"."""
    from govhub.engine.reviewer.service import _request_label
    from govhub.engine.database import SessionLocal

    created = client.post("/sessions", json={"title": "Keep Me"}).json()
    client.post("/sessions", json={"sessionId": created["sessionId"]})
    client.post("/sessions", json={"sessionId": created["sessionId"], "title": "   "})

    with SessionLocal() as db:
        label, _ = _request_label(db, created["submissionId"])
    assert label == "Keep Me"


def test_without_a_title_the_old_fallbacks_still_apply(client):
    """Naming stays optional — the fallback chain must survive."""
    from govhub.engine.reviewer.service import _request_label
    from govhub.engine.database import SessionLocal

    created = client.post("/sessions", json={}).json()
    with SessionLocal() as db:
        label, _ = _request_label(db, created["submissionId"])
    assert label, "an unnamed request must still get a non-empty label"
