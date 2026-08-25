"""
The thin layer between HTTP and the graph.

Its whole job is: look up which graph thread this request belongs to, check
the request is legal *for the phase the checkpointer says we're in*, resume
that thread with a `Command`, then mirror the resulting state into the record
tables. It computes nothing about the flow itself — every "what happens next"
question is answered by the graph, and every phase check below is a read of
graph state, not of a column.

That is the difference from the flow this replaced: there is no service-side
state machine here to fall out of step with the graph, because there is no
service-side state machine.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import config, models, progress, records, schemas
from govhub.engine import question_bank as qb
from govhub.engine import workspace_identity
from govhub.engine.ai_provider import get_ai_provider
from govhub.engine.reviewer import models as reviewer_models
from govhub.engine.graph.state import (
    DISPATCHED,
    INTAKE,
    SEAL,
    answers_map,
    settled_blank_ids,
    to_agent_state,
)
from govhub.engine.graph.submission_graph import (
    PREFILL_SOURCES,
    Command,
    get_graph_app,
    initial_state,
    thread_config,
)


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------


def _submission_by_session(db: DBSession, session_id: str) -> models.Submission:
    row = db.execute(
        select(models.Submission).where(models.Submission.session_id == session_id)
    ).scalar_one_or_none()
    if row is None:
        raise schemas.ApiException(404, "NOT_FOUND", f"Session {session_id} does not exist.")
    return row


def get_submission_or_404(db: DBSession, submission_id: str) -> models.Submission:
    row = db.get(models.Submission, submission_id)
    if row is None:
        raise schemas.ApiException(404, "NOT_FOUND", f"Request {submission_id} does not exist.")
    return row


def read_graph_state(submission_id: str) -> dict:
    """The authoritative read: whatever the checkpointer has for this thread."""
    snapshot = get_graph_app().get_state(thread_config(submission_id))
    return dict(snapshot.values or {})


def _resume(submission_id: str, payload: dict) -> dict:
    app = get_graph_app()
    cfg = thread_config(submission_id)
    # The relational submission row is the durable identity boundary. Older
    # local checkpoints created before `submission_id` became part of
    # GraphState can still be resumed, but document ingest/dispatch need that
    # identity inside the graph. Carry it on every resume so await_input can
    # backfill the checkpoint before handing control to the requested node.
    app.invoke(Command(resume={**payload, "submissionId": submission_id}), cfg)
    return dict(app.get_state(cfg).values)


def _resume_reporting(submission_id: str, session_id: str, payload: dict) -> dict:
    """`_resume`, with the turn reported as in flight for its whole duration.

    Saving an answer used to publish nothing, so the chat's live status line —
    which only polls while a turn is open — stayed silent through the longest
    wait in the flow: the answer that completes intake, where routing settles,
    every triggered team's questionnaire is built and the uploads are swept
    against it. Silence there reads as a hang, not as work.

    Ended in a `finally` for the same reason the chat path is: a stage still
    showing after the work stopped teaches the submitter the status line means
    nothing, which is worse than the spinner it replaced.
    """
    progress.turn_begin(session_id)
    # `turn_begin` opens on "Reading what you wrote…", which is the chat's
    # opening beat and a lie about a chip click. Correct it before the first
    # poll can see it.
    progress.turn_stage(session_id, "saving")
    try:
        return _resume(submission_id, {**payload, "sessionId": session_id})
    finally:
        progress.turn_end(session_id)


def _phase(state: dict) -> str:
    return state.get("phase", INTAKE)


def _status_for(submission: models.Submission, state: dict) -> str:
    """`status` is a projection, computed here at response time. It is never
    stored, so it cannot disagree with the checkpoint."""
    if submission.discarded_at is not None:
        return "discarded"
    if state.get("ticket_id"):
        return "dispatched"
    if state.get("sealed_at"):
        return "sealed"
    return "active"


def _guard_writable(submission: models.Submission, state: dict) -> None:
    if submission.discarded_at is not None:
        raise schemas.ApiException(409, "SUBMISSION_DISCARDED", "This request was withdrawn.")
    if _phase(state) == DISPATCHED:
        raise schemas.ApiException(
            409, "ALREADY_DISPATCHED", "This request has been submitted and can no longer be edited."
        )
    if state.get("sealed_at"):
        raise schemas.ApiException(
            409, "ALREADY_SEALED", "This request is being submitted and can no longer be edited."
        )


def _envelope(state: dict) -> dict:
    return {"state": to_agent_state(state)}


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


def start_or_resume_session(
    db: DBSession, session_id: Optional[str], actor: str, title: Optional[str] = None
) -> dict:
    """Idempotent on sessionId: a retry resumes the one existing graph run,
    it never starts a second."""
    if session_id:
        submission = _submission_by_session(db, session_id)
        submission.last_resumed_at = models.now_utc()
        # A resume may carry a name the submitter has just typed. Only ever
        # sets one, never clears one: an empty title on a retry is 'nothing
        # to say', not 'remove what I called it'.
        if (title or '').strip():
            submission.title = title.strip()
        records.write_audit(db, submission.id, actor, "SESSION_RESUMED", details={"sessionId": session_id})
        db.commit()
        return {
            "sessionId": submission.session_id,
            "submissionId": submission.id,
            "workspace": workspace_identity.get(),
            "state": to_agent_state(read_graph_state(submission.id)),
        }

    # Pinned at CREATION. Previously the version was only stamped at seal, so
    # a request answered across a publish had no record of which wording its
    # earlier answers were given against — and the seal would then claim the
    # version that happened to be current at the end. The wording a submitter
    # actually read is the one that belongs on the record.
    submission = models.Submission(
        id=str(uuid.uuid4()),
        session_id=str(uuid.uuid4()),
        title=(title or '').strip() or None,
        ruleset_version_used=qb.current_version(),
    )
    db.add(submission)
    db.commit()

    app = get_graph_app()
    cfg = thread_config(submission.id)
    app.invoke(initial_state(submission.id), cfg)
    state = dict(app.get_state(cfg).values)

    records.sync(
        db,
        state,
        actor,
        "SESSION_STARTED",
        details={"sessionId": submission.session_id, "submissionId": submission.id},
    )
    return {
        "sessionId": submission.session_id,
        "submissionId": submission.id,
        "workspace": workspace_identity.get(),
        "state": to_agent_state(state),
    }


def get_session(db: DBSession, session_id: str) -> dict:
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    return {
        "sessionId": submission.session_id,
        "submissionId": submission.id,
        "workspace": workspace_identity.get(),
        "status": _status_for(submission, state),
        "state": to_agent_state(state),
    }


def submission_and_raw_state(db: DBSession, session_id: str) -> tuple[models.Submission, dict]:
    """Public pair-lookup for read-only side-consumers (currently:
    scoring_service) that need the RAW checkpointed state rather than the
    wire-projected AgentState `get_session` returns — `to_agent_state`
    deliberately drops each document's extracted `text` (see its own
    comment), and that text is exactly what a real rubric judgment needs to
    read."""
    submission = _submission_by_session(db, session_id)
    return submission, read_graph_state(submission.id)


# ---------------------------------------------------------------------------
# Answering
# ---------------------------------------------------------------------------


def _answerable_ids(state: dict) -> set[str]:
    """Every question the submitter may legitimately answer right now:

      * the live question(s) the engine would ask — at INTAKE that is the
        engine's pending list, afterwards the outstanding team questions; and
      * anything already answered, so a mistake can be corrected.

    Correcting an answer is safe precisely because nothing is stored twice:
    the `route` node re-derives routing, phase and the whole question set from
    `answers` alone, so revising `request_type` genuinely re-opens routing
    rather than leaving a stale decision behind.

    Everything else is refused — a question is either gated behind an
    `askWhen` that isn't satisfied, or provably incapable of changing the
    outcome, and answering it would be recording an irrelevance.
    """
    from govhub.engine import routing_engine as engine

    amap = answers_map(state)
    answerable = set(amap)  # already answered -> revisable
    if _phase(state) == INTAKE:
        answerable |= {
            q["questionId"]
            for q in engine.pending_questions(
                qb.intake_bank(), qb.teams(), amap, settled_blank_ids(state)
            )
        }
    else:
        answerable |= {
            q["questionId"] for q in state.get("team_questions") or [] if q["existingAnswer"] is None
        }
    return answerable


def _invalid_value_ids(items: list[tuple[str, Any]]) -> list[str]:
    """Which of these (questionId, value) pairs are not legal answers.

    A value must be one the question actually accepts — an option off its own
    published list, a real boolean, a real number. The AI paths have always
    enforced this (app/ai/matching.py); the submitter's own typed answers did
    not, so free text could be written into a fixed-option question, drive
    routing, and be presented to a reviewer at the 95% a closed type is scored
    by construction. Same rule for both now.

    A blank is deliberately legal: rejecting a prefill writes one, which the
    routing engine reads as still-unanswered. "Does not apply" never reaches
    here — it is recorded with its own source and a null value.
    """
    from govhub.engine.routing_engine import is_blank

    return [
        qid
        for qid, value in items
        if not is_blank(value) and not qb.accepts_value(qid, value)
    ]


def submit_answer(
    db: DBSession,
    session_id: str,
    question_id: str,
    value: Any,
    actor: str,
    not_applicable: bool = False,
    source: str | None = None,
) -> dict:
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    _guard_writable(submission, state)

    if question_id not in _answerable_ids(state):
        raise schemas.ApiException(
            422,
            "NOT_ASKABLE",
            f"'{question_id}' is not a question this request is currently asking.",
            details={"phase": _phase(state)},
        )

    if not not_applicable and _invalid_value_ids([(question_id, value)]):
        raise schemas.ApiException(
            422,
            "INVALID_VALUE",
            f"That is not a valid answer to '{question_id}'.",
            details={
                "questionId": question_id,
                "type": qb.question_type(question_id),
                "options": qb.question_options(question_id),
            },
        )

    state = _resume_reporting(
        submission.id,
        session_id,
        {
            "kind": "answer",
            "questionId": question_id,
            "value": None if not_applicable else value,
            "notApplicable": not_applicable,
            # Narrowed to the ai_suggested_* pair by schemas.AnswerRequest and
            # re-checked in the graph node — a client cannot assert a source
            # that describes how the system obtained a value.
            "source": source,
        },
    )
    records.sync(
        db,
        state,
        actor,
        "ANSWER_NOT_APPLICABLE" if not_applicable else "ANSWER_RECORDED",
        details={"questionId": question_id},
    )
    return _envelope(state)


def submit_answers(db: DBSession, session_id: str, items: list[dict], actor: str) -> dict:
    """One form block, one graph resume.

    Every id goes through the same `_answerable_ids` gate a single answer
    does, and the whole batch is refused if any one of them fails — a partial
    write here would leave the submitter unable to tell which half landed.
    """
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    _guard_writable(submission, state)

    answerable = _answerable_ids(state)
    rejected = [i["questionId"] for i in items if i["questionId"] not in answerable]
    if rejected:
        raise schemas.ApiException(
            422,
            "NOT_ASKABLE",
            f"{len(rejected)} of these are not questions this request is currently asking.",
            details={"phase": _phase(state), "questionIds": rejected},
        )

    # Same all-or-nothing rule as the gate above: a form block that half-lands
    # leaves the submitter unable to tell which half did.
    invalid = _invalid_value_ids(
        [(i["questionId"], i.get("value")) for i in items if not i.get("notApplicable")]
    )
    if invalid:
        raise schemas.ApiException(
            422,
            "INVALID_VALUE",
            f"{len(invalid)} of these are not valid answers to the question they were given for.",
            details={"questionIds": invalid},
        )

    state = _resume_reporting(submission.id, session_id, {"kind": "answers", "items": items})
    records.sync(
        db,
        state,
        actor,
        "ANSWER_RECORDED",
        details={"questionIds": [i["questionId"] for i in items]},
    )
    return _envelope(state)


def confirm_answers(db: DBSession, session_id: str, question_ids: list[str], actor: str) -> dict:
    """Accept prefills already on record, in one resume and with no model calls.

    Deliberately NOT gated on `_answerable_ids`. That gate asks "is this a
    question the submission is currently posing", which is exactly wrong here:
    a prefilled question has an answer, so it is no longer being asked, and
    every id would be refused. What matters is that the id currently holds an
    unconfirmed prefill, which `node_confirm_answers` checks against the
    checkpoint itself — the only place that can answer it without a race.

    Ids that are not confirmable are skipped rather than refused. A bulk
    accept is issued against a snapshot the client rendered a moment ago; by
    the time it lands the submitter may have accepted one by hand, and failing
    the whole batch over that would be hostile.
    """
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    _guard_writable(submission, state)

    prefilled = {
        a["questionId"]
        for a in (state.get("answers") or [])
        if a.get("source") in PREFILL_SOURCES
    }
    targets = [qid for qid in question_ids if qid in prefilled]
    if not targets:
        # Nothing to do is a success, not an error — the caller's intent
        # ("these should be confirmed") already holds.
        return _envelope(state)

    state = _resume(submission.id, {"kind": "confirm", "questionIds": targets})
    records.sync(
        db,
        state,
        actor,
        "ANSWER_CONFIRMED",
        details={"questionIds": targets, "count": len(targets)},
    )
    return _envelope(state)


def chat_turn(db: DBSession, session_id: str, message: str, history: list[dict], actor: str) -> dict:
    """One free-text turn. The AI runs inside the graph (`chat_turn` node),
    so anything it captures is checkpointed with everything else — the chat
    path and the typed path write to exactly the same place."""
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)

    # After dispatch the package is immutable, but the assistant is still
    # available to explain it. Run the same provider with an empty pending
    # bank and deliberately ignore matches: a follow-up can answer a question
    # without ever rewriting what reviewers received.
    if _phase(state) == DISPATCHED:
        answered_summary = [
            {"questionId": answer.get("questionId"), "text": answer.get("text") or "", "value": answer.get("value")}
            for answer in (state.get("answers") or [])[-40:]
            if answer.get("value") not in (None, "")
        ]
        result = get_ai_provider().interview_turn(
            message,
            history,
            [],
            None,
            memory={"answeredSummary": answered_summary, "probedQuestionIds": [], "digressions": 0},
        )
        records.write_audit(
            db,
            submission.id,
            actor,
            "POST_DISPATCH_CHAT",
            details={"message": message[:500]},
        )
        db.commit()
        return {
            "reply": result.get("reply") or "Your request is submitted. Check Status for live team SLAs and review progress.",
            "captured": [],
            "state": to_agent_state(state),
        }

    _guard_writable(submission, state)

    current = state.get("current_question") or {}
    state = _resume(
        submission.id,
        {
            "kind": "chat",
            "message": message,
            "history": history,
            "currentQuestionId": current.get("questionId"),
            # For live turn progress, and only for that. The graph is threaded
            # by submission id and has never carried the session id, but the
            # endpoint a waiting browser polls is
            # /sessions/{id}/turn-progress — and this function is the last
            # place that holds both. Passing it beats having the chat node
            # re-derive a session from a submission it was never given, which
            # would be a database round trip inside a node whose whole job is
            # to be answering the submitter.
            "sessionId": session_id,
        },
    )
    captured = list(state.get("last_captured") or [])
    records.sync(
        db,
        state,
        actor,
        "CHAT_TURN",
        details={"message": message[:500], "capturedQuestionIds": [c["questionId"] for c in captured]},
    )
    return {
        "reply": state.get("last_reply", ""),
        "captured": captured,
        # A proposed answer, if the assistant reached the point of offering
        # one. Deliberately a sibling of `reply` rather than part of the state:
        # it belongs to THIS turn only, and a client that reloads should not
        # find a stale draft card waiting for it.
        "draft": state.get("last_draft") or None,
        "state": to_agent_state(state),
    }


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def _doc_type_for(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in config.ALLOWED_DOC_EXTENSIONS:
        raise schemas.ApiException(
            422,
            "UNSUPPORTED_DOC_TYPE",
            f"Unsupported document type for '{filename}' (only docx/pptx/pdf accepted).",
        )
    return config.ALLOWED_DOC_EXTENSIONS[ext]


def upload_documents(db: DBSession, session_id: str, uploads: list, actor: str) -> dict:
    """Store the files, then hand their paths to the graph — extraction
    itself happens in the `ingest_documents` node, against the pending bank
    as it stands at that moment."""
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    _guard_writable(submission, state)

    # Validate the whole batch before writing any of it: all-or-nothing.
    staged: list[tuple[str, bytes, str]] = []
    for f in uploads:
        filename = os.path.basename(f.filename or "")
        doc_type = _doc_type_for(filename)
        data = f.file.read()
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise schemas.ApiException(
                413, "FILE_TOO_LARGE", f"'{filename}' exceeds the {config.MAX_UPLOAD_BYTES} byte limit."
            )
        staged.append((filename, data, doc_type))

    dest_dir = Path(config.UPLOAD_DIR) / submission.id
    dest_dir.mkdir(parents=True, exist_ok=True)

    files_payload = []
    stored_paths: dict[str, str] = {}
    for filename, data, doc_type in staged:
        document_id = str(uuid.uuid4())
        stored_path = dest_dir / f"{document_id}_{filename}"
        stored_path.write_bytes(data)
        stored_paths[document_id] = str(stored_path)
        files_payload.append(
            {
                "documentId": document_id,
                "filename": filename,
                "docType": doc_type,
                "storedPath": str(stored_path),
            }
        )

    # Published BEFORE the resume, not inside the graph: the client starts
    # polling the instant its POST is in flight, and a first poll that returns
    # nothing would leave the panel blank for the one second the user is most
    # likely to be looking at it. `finish` is in a finally because a run that
    # died still has to stop reporting itself as active — otherwise the panel
    # spins forever over a request that already failed.
    progress.begin(submission.id, session_id, files_payload)
    try:
        state = _resume(submission.id, {"kind": "documents", "files": files_payload})
    finally:
        progress.finish(submission.id)

    _autoname_from_documents(db, submission, state)

    records.sync(
        db,
        state,
        actor,
        "DOCUMENTS_UPLOADED",
        details={"filenames": [f["filename"] for f in files_payload]},
        stored_paths=stored_paths,
    )

    uploaded_ids = {f["documentId"] for f in files_payload}
    return {
        "documents": [d for d in state.get("documents") or [] if d["documentId"] in uploaded_ids],
        "state": to_agent_state(state),
    }


def rename_submission(db: DBSession, submission_id: str, title: str, actor: str) -> schemas.SubmissionStatus:
    """The submitter names their own request.

    Allowed at ANY point in the lifecycle, including after dispatch — unlike
    every other write, which `_guard_writable` closes at the seal. A name is
    not part of the package under review: renaming it changes nothing a
    governance team decided on, and someone looking at a submitted request in
    their list is exactly the person who needs to be able to tell it apart
    from the other four.

    A name set here is final until a person changes it again — document
    uploads will not overwrite it (see `_autoname_from_documents`).
    """
    submission = get_submission_or_404(db, submission_id)
    name = (title or "").strip()
    if not name:
        raise schemas.ApiException(422, "EMPTY_TITLE", "A request needs a name.")

    submission.title = name[:200]
    records.write_audit(db, submission_id, actor, "SUBMISSION_RENAMED", details={"title": submission.title})
    db.commit()
    return get_submission_status(db, submission_id)


def _autoname_from_documents(db: DBSession, submission: models.Submission, state: dict) -> None:
    """Name the request from what its documents are about.

    Runs on EVERY upload, so a second document that reveals what the request
    actually is can correct a name taken from a thinner first one — but never
    over a name the submitter chose. `auto_title` on the graph state records
    what this function last produced; if the stored title has since diverged
    from it, a person renamed it and their name stands.

    Silent on failure by design. A request keeping a dull name is a far smaller
    problem than one that renames itself mid-flow because a model hiccuped, so
    every failure path leaves the existing title exactly as it was.
    """
    current = (submission.title or "").strip()
    previous_auto = (state.get("auto_title") or "").strip()
    if current and current != previous_auto:
        return  # renamed by a person — theirs wins.

    # Newest document first: it is the one that just changed what we know.
    documents = list(state.get("documents") or [])
    source = next(
        (d for d in reversed(documents) if (d.get("text") or "").strip()),
        None,
    )
    if source is None:
        return

    try:
        title = get_ai_provider().suggest_request_title(source.get("text") or "", source.get("filename") or "")
    except Exception:
        title = None
    if not title or title == current:
        return

    submission.title = title
    db.flush()
    # Remembered so the NEXT upload can tell this name from a human's.
    try:
        get_graph_app().update_state(thread_config(submission.id), {"auto_title": title})
    except Exception:
        # The name is already saved; losing only the bookkeeping means a later
        # upload treats it as manual and leaves it alone, which is the safe
        # direction to fail in.
        pass


def discard_documents(db: DBSession, session_id: str, document_ids: list[str], actor: str) -> dict:
    """Take uploads back out of the request, with whatever they contributed.

    The submitter's own escape hatch from a wrong file: they replace it, and
    the values it produced go with it (see `node_discard_documents` for why
    only machine-derived answers are withdrawn). Idempotent — discarding an id
    that is already gone is a no-op returning the current state, because the
    client that retries a failed request should not get an error for a job
    that succeeded.
    """
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)
    _guard_writable(submission, state)

    known = {d["documentId"] for d in (state.get("documents") or [])}
    wanted = [d for d in document_ids if d in known]
    if not wanted:
        return _envelope(state)

    state = _resume_reporting(
        submission.id, session_id, {"kind": "discard_documents", "documentIds": wanted}
    )
    records.sync(db, state, actor, "DOCUMENTS_DISCARDED", details={"documentIds": wanted})
    return _envelope(state)


def reaction_for(
    db: DBSession,
    session_id: str,
    answered_question_id: str,
    previous_reaction: str | None = None,
) -> dict:
    """The assistant's one-line reaction to `answered_question_id`.

    Reads state and composes; writes nothing. The answer is already of record
    by the time this runs — this is the sentence said ABOUT it, and if it
    cannot be produced the client's deterministic line covers for it.
    """
    from govhub.engine.ai.reaction import compose_reaction

    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)

    answer = next(
        (a for a in (state.get("answers") or []) if a.get("questionId") == answered_question_id),
        None,
    )
    if answer is None:
        return {"text": ""}

    # The deliberate blanks say what happened far better than a model can, and
    # they are the cases where a warm line would be actively wrong — nothing
    # was learned, so there is nothing to react to. The client already renders
    # a specific sentence for each.
    if answer.get("source") in ("skipped_by_user", "not_available", "not_applicable"):
        return {"text": ""}

    value = answer.get("value")
    if isinstance(value, bool):
        spoken = "Yes" if value else "No"
    elif isinstance(value, list):
        spoken = ", ".join(str(v) for v in value)
    else:
        spoken = "" if value is None else str(value)

    current = state.get("current_question") or {}
    return {
        "text": compose_reaction(
            answered_question=answer.get("text") or "",
            answer_value=spoken,
            next_question=current.get("text"),
            # Passed by the client, which is the only thing that knows what it
            # actually rendered last turn — nothing about a reaction is stored.
            previous_reaction=previous_reaction,
        )
    }


# ---------------------------------------------------------------------------
# Seal / dispatch
# ---------------------------------------------------------------------------


def seal(db: DBSession, session_id: str, actor: str) -> dict:
    submission = _submission_by_session(db, session_id)
    state = read_graph_state(submission.id)

    if submission.discarded_at is not None:
        raise schemas.ApiException(409, "SUBMISSION_DISCARDED", "This request was withdrawn.")
    if state.get("sealed_at"):
        return _envelope(state)  # idempotent: sealing twice is not an error
    if _phase(state) != SEAL:
        raise schemas.ApiException(
            409,
            "SEAL_NOT_READY",
            "Answer the remaining questions before submitting this request.",
            details={"phase": _phase(state)},
        )

    state = _resume(submission.id, {"kind": "seal"})
    records.sync(db, state, actor, "SEALED", details={"sealedAt": state.get("sealed_at")})
    return _envelope(state)


def _dispatch_result(state: dict) -> dict:
    return {
        "ticketId": state["ticket_id"],
        "dispatchedAt": state["dispatched_at"],
        "teamRecords": list(state.get("team_records") or []),
        "state": to_agent_state(state),
    }


def dispatch(db: DBSession, submission_id: str, actor: str) -> tuple[int, dict]:
    """Idempotent on submissionId. A replay returns the SAME ticket and the
    SAME per-team records — the graph passes through the dispatch node once
    and then ends, so there is no second path that could fire it again."""
    submission = get_submission_or_404(db, submission_id)
    state = read_graph_state(submission_id)

    if state.get("ticket_id"):
        return 200, _dispatch_result(state)

    if submission.discarded_at is not None:
        raise schemas.ApiException(409, "SUBMISSION_DISCARDED", "This request was withdrawn.")
    if not state.get("sealed_at"):
        raise schemas.ApiException(
            409, "DISPATCH_NOT_READY", "This request is not ready to submit yet."
        )
    if not (state.get("routing") or {}).get("triggered"):
        raise schemas.ApiException(
            409, "DISPATCH_NOT_READY", "No review team has been activated for this request."
        )

    state = _resume(submission_id, {"kind": "dispatch"})
    # REV-01: every activated team is told the moment it is activated.
    # Called AFTER records.sync writes the activations and team records, so
    # the notification cannot arrive pointing at a request the reviewer's
    # queue cannot yet see.
    records.sync(
        db,
        state,
        actor,
        "DISPATCHED",
        details={
            "ticketId": state.get("ticket_id"),
            "teams": [r["teamId"] for r in state.get("team_records") or []],
        },
    )

    # Deliberately after the commit-visible sync above: a reviewer clicking
    # the notification must find the request already in their queue.
    from govhub.engine.reviewer import service as reviewer_service

    reviewer_service.announce_dispatch(db, submission_id)

    # Same reasoning as the reviewer announcement above: a Task Force Lead
    # needs an assignment to exist before the request can show up in their
    # portfolio, so this runs before the same commit rather than lazily on
    # first read.
    from govhub.engine.taskforce import service as taskforce_service

    taskforce_service.assign_on_dispatch(db, submission_id)
    db.commit()
    return 201, _dispatch_result(state)


# ---------------------------------------------------------------------------
# Status / discard
# ---------------------------------------------------------------------------

DECIDED_STATUSES = ("approved", "rejected", "conditions")


def _project_team_status(review, fallback: str, informed: bool = False) -> str:
    """Map a live ReviewState onto the status vocabulary this endpoint has
    always published.

    Two fields used to hold this one fact — `TeamRecord.status`, written at
    dispatch, and `ReviewState.state`, written by the reviewer — and nothing
    kept them in step. A reviewer could approve and the submitter would go on
    reading "In review" indefinitely, because the field the submitter's screen
    reads was never touched again after dispatch.

    So it is DERIVED, exactly as `phase` is derived from `answers`. TeamRecord
    keeps its column for records dispatched before the reviewer flow existed
    (and as the fallback here), but it is no longer a thing anyone maintains.
    """
    # An informed team is notified, never asked. Reporting it as "in review"
    # left it there forever — and because the overall status waited on every
    # row, a request where all nine approvers had signed off still read as
    # in review because four teams that were never going to decide had not.
    #
    # But `informed` must not MASK an outstanding question. A team that is only
    # cc'd can still have asked the submitter something, and while that is
    # unanswered it is the more useful truth about the row. It still does not
    # gate the outcome — informed teams are excluded from that count entirely
    # — so saying so costs nothing and hiding it would lose a real signal.
    pending_clarification = (
        review is not None and review.state == "waiting_on_submitter"
    ) or fallback == "clarification_requested"
    if informed:
        return "clarification_requested" if pending_clarification else "informed"
    if review is None:
        return fallback
    if review.state == "decided":
        return "approved" if review.decision == "approved" else "rejected"
    if review.state == "waiting_on_submitter":
        return "clarification_requested"
    # not_started / in_progress both read as "in review" to a submitter: a
    # reviewer not having opened it yet is not a distinction the submitter can
    # act on, and surfacing it invites reading idleness as neglect.
    return "in_review"


def _review_meeting(db: DBSession, submission_id: str) -> Optional[schemas.ReviewMeeting]:
    from govhub.engine.taskforce.service import meeting_view

    view = meeting_view(db, submission_id)
    return None if view is None else schemas.ReviewMeeting(**view)


def _assigned_lead(db: DBSession, submission_id: str) -> Optional[schemas.AssignedLead]:
    """Who is running this request's Task Force review, told the same
    ownership-scoped way `_review_meeting` tells the submitter about their
    meeting -- read straight from the assignment row, no role check needed,
    because the shape returned is already narrowed to what a submitter may
    see (see schemas.AssignedLead)."""
    from govhub.engine.taskforce.service import _assignment

    assignment = _assignment(db, submission_id)
    if assignment is None:
        return None
    return schemas.AssignedLead(
        leadName=assignment.lead_name,
        groupName=assignment.group_name,
        assignedAt=assignment.assigned_at,
    )


def get_submission_status(db: DBSession, submission_id: str) -> schemas.SubmissionStatus:
    submission = get_submission_or_404(db, submission_id)
    if submission.discarded_at is not None:
        return schemas.SubmissionStatus(
            submissionId=submission_id,
            title=submission.title,
            overallStatus="discarded",
            teams=[],
            createdAt=submission.created_at,
            updatedAt=records.last_activity_at(db, submission),
        )

    rows = (
        db.query(models.TeamRecord)
        .filter_by(submission_id=submission_id)
        .order_by(models.TeamRecord.team_id)
        .all()
    )
    activations = {
        a.team_id: a
        for a in db.query(models.TeamActivation).filter_by(submission_id=submission_id).all()
    }
    # Review state rows are bookkeeping for live clocks, not a user action.
    # Ensure they exist so the submitter status view is complete even before
    # any reviewer opens the request.
    from govhub.engine.reviewer import service as reviewer_service
    from govhub.engine.reviewer import states as reviewer_states

    for activation in activations.values():
        reviewer_service._ensure_state(db, submission_id, activation)
    reviews = {
        r.team_id: r
        for r in db.query(reviewer_models.ReviewState).filter_by(submission_id=submission_id).all()
    }
    informed_teams = {
        a.team_id
        for a in db.query(models.TeamActivation).filter_by(submission_id=submission_id).all()
        if (a.engagement or "approver") == "informed"
    }
    projected = {
        r.team_id: _project_team_status(
            reviews.get(r.team_id), r.status, informed=r.team_id in informed_teams
        )
        for r in rows
    }

    # Only the teams that actually DECIDE gate the outcome. Waiting on an
    # informed team is waiting on something that will never arrive.
    deciding = [r for r in rows if r.team_id not in informed_teams]

    if not rows:
        overall = "in_progress"
    elif deciding and all(projected[r.team_id] in DECIDED_STATUSES for r in deciding):
        overall = "decided"
    elif not deciding:
        # Every activated team is informed — nobody has to approve anything,
        # so there is nothing left to wait for.
        overall = "decided"
    else:
        overall = "in_review"

    ticket = db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()

    db.commit()
    return schemas.SubmissionStatus(
        submissionId=submission_id,
        title=submission.title,
        ticketId=ticket.id if ticket else None,
        overallStatus=overall,
        createdAt=submission.created_at,
        updatedAt=records.last_activity_at(db, submission),
        requestSla=reviewer_service.request_sla(db, submission_id),
        # Imported here for the same reason the reviewer service defers it:
        # app.taskforce.service reads this module, so the arrow only ever
        # points one way at import time.
        meeting=_review_meeting(db, submission_id),
        assignedLead=_assigned_lead(db, submission_id),
        teams=[
            schemas.TeamStatus(
                teamId=r.team_id,
                teamName=(
                    (activations[r.team_id].team_name if r.team_id in activations else None)
                    or qb.team_name(r.team_id)
                ),
                engagement=(
                    activations[r.team_id].engagement if r.team_id in activations else "approver"
                )
                or "approver",
                slaHours=int(
                    (activations[r.team_id].sla_hours if r.team_id in activations else 0) or 0
                ),
                status=projected[r.team_id],
                state=(reviews[r.team_id].state if r.team_id in reviews else None),
                stateLabel=(
                    reviewer_states.SUBMITTER_LABEL[reviews[r.team_id].state]
                    if r.team_id in reviews
                    else "In review"
                ),
                clockState=(
                    "off"
                    if r.team_id in informed_teams
                    else "paused"
                    if reviews[r.team_id].state in ("waiting_on_submitter", "on_hold_tfl")
                    else "stopped"
                    if reviews[r.team_id].state == "decided"
                    else "running"
                ) if r.team_id in reviews else "running",
                sla=(
                    reviewer_service._sla(
                        reviews[r.team_id], reviewer_service._clock(reviews[r.team_id])
                    )
                    if r.team_id in reviews
                    else None
                ),
                decisionRationale=(
                    reviews[r.team_id].decision_note
                    or reviews[r.team_id].decision_reason
                    or r.decision_rationale
                    if r.team_id in reviews
                    else r.decision_rationale
                ),
                decidedAt=(
                    reviews[r.team_id].decided_at if r.team_id in reviews else r.decided_at
                ),
            )
            for r in rows
        ],
    )


def discard_submission(db: DBSession, submission_id: str, actor: str) -> None:
    """Withdraw a request at any point before a final decision.

    This remains a SOFT delete: the sealed package, graph checkpoint, ticket,
    team records and audit trail are retained. `discarded_at` removes the
    request from active reviewer work and makes its public status Withdrawn.
    """
    submission = get_submission_or_404(db, submission_id)
    if submission.discarded_at is not None:
        return  # idempotent
    state = read_graph_state(submission_id)
    submission.discarded_at = models.now_utc()
    records.write_audit(
        db,
        submission_id,
        actor,
        "DISCARDED",
        details={"phaseAtDiscard": _phase(state), "ticketId": state.get("ticket_id")},
    )
    db.commit()
