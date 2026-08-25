"""
Reuse across submissions — SUB-13 (am I duplicating something?) and SUB-14
(start from what I already answered).

Both exist for the same reason. A submitter raising their fourth request of
the quarter is answering the same twenty facts about the same product for the
fourth time — hosting model, offshore posture, business owner, data classes —
and the hub knows every one of them already. Not offering them back is the
single largest avoidable cost in the flow.

The discipline is that NOTHING copied is ever an answer of record. Copied
values arrive as `cascaded` prefills with provenance naming the ticket they
came from, so they land in the same confirm gate as anything a model read out
of a document. The submitter says yes; the system never says it for them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from govhub.engine import models, question_bank as qb, records, schemas

# How alike two submissions must be before it is worth interrupting someone.
# Deliberately high: a false "this looks like a duplicate" trains submitters to
# dismiss the warning, and a dismissed warning is worse than no warning.
DUPLICATE_THRESHOLD = 0.85

# Duplicate detection is gated on request type FIRST. An expansion of data use
# and a vendor renewal that happen to share a hosting model are not the same
# request in any sense a submitter cares about, and no amount of agreement on
# the remaining answers should be able to say otherwise.
GATE_QUESTION = "request_type"

# Below this many answers in common there is not enough evidence to accuse
# anyone of anything. Two submissions three questions deep into intake agree
# on almost everything by construction.
MIN_SHARED = 4


def _answers(db: DBSession, submission_id: str) -> dict[str, models.Answer]:
    rows = db.execute(
        select(models.Answer).where(models.Answer.submission_id == submission_id)
    ).scalars()
    return {a.question_id: a for a in rows}


def _norm(value: Any) -> str:
    """Compare what was MEANT, not how it was typed."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "|".join(sorted(_norm(v) for v in value))
    return " ".join(str(value).strip().lower().split())


def _ticket_for(db: DBSession, submission_id: str) -> Optional[models.Ticket]:
    return db.execute(
        select(models.Ticket).where(models.Ticket.submission_id == submission_id)
    ).scalar_one_or_none()


def _label(db: DBSession, submission_id: str, answers: dict[str, models.Answer]) -> str:
    """A name a human recognises. Falls back through progressively vaguer
    handles rather than ever showing a bare uuid."""
    for qid in ("GI.1", "GI.2", "request_type"):
        a = answers.get(qid)
        if a is not None and _norm(a.value):
            return str(a.value) if not isinstance(a.value, list) else ", ".join(map(str, a.value))
    ticket = _ticket_for(db, submission_id)
    return ticket.id if ticket else "Untitled request"


# ---------------------------------------------------------------------------
# SUB-14 — prior submissions, and copying forward
# ---------------------------------------------------------------------------


def previous_submissions(db: DBSession, exclude: str = "", limit: int = 10) -> list[dict]:
    """Sealed submissions the submitter could start from, newest first.

    Only SEALED ones. A half-finished draft has answers that were never
    confirmed and often never routed; offering it as a starting point would
    propagate exactly the uncertainty this flow exists to resolve.
    """
    rows = list(
        db.execute(
            select(models.Submission)
            .where(
                models.Submission.sealed_at.is_not(None),
                models.Submission.discarded_at.is_(None),
                models.Submission.id != exclude,
            )
            .order_by(models.Submission.sealed_at.desc())
            .limit(limit)
        ).scalars()
    )

    out = []
    for s in rows:
        answers = _answers(db, s.id)
        ticket = _ticket_for(db, s.id)
        rt = answers.get("request_type")
        out.append(
            {
                "submissionId": s.id,
                "ticketId": ticket.id if ticket else None,
                "label": _label(db, s.id, answers),
                "requestType": str(rt.value) if rt is not None else None,
                "sealedAt": s.sealed_at,
                "answerCount": len(answers),
                "teamCount": db.query(models.TeamActivation)
                .filter_by(submission_id=s.id)
                .count(),
            }
        )
    return out


def copyable_answers(db: DBSession, source_id: str, target_id: str) -> list[dict]:
    """What could be carried over, WITHOUT carrying it.

    Split into two lists on the client by `stale`: facts about the product
    (hosting, ownership, data classes) travel well, while anything the
    submitter is likely to be changing — dates, volumes, the description of
    what they are asking for this time — is offered but flagged.
    """
    src = _answers(db, source_id)
    tgt = _answers(db, target_id)
    bank = {**qb._team_questions_by_id(), **qb._intake_by_id()}

    out = []
    for qid, a in src.items():
        if qid in tgt:
            continue  # already answered here; never overwrite
        if a.source == "not_applicable":
            # "Does not apply" is a judgement about THAT request. It may well
            # not hold for this one, and silently carrying it forward would
            # skip a question nobody chose to skip.
            continue
        if not _norm(a.value):
            continue
        q = bank.get(qid, {})
        team_id = q.get("teamId")
        out.append(
            {
                "questionId": qid,
                "text": a.text or q.get("text", qid),
                "value": a.value,
                "stale": qid in _VOLATILE,
                # Intake answers always apply — they are asked of every
                # submission. A team answer only survives if THIS request
                # engages that team, and `derive` drops the rest the moment
                # routing resolves. Saying so up front is the difference
                # between "167 came over" and "167 came over, 11 stayed".
                "scope": "team" if team_id else "intake",
                "teamId": team_id,
                "sourceLabel": qb.team_name(team_id) if team_id else "Intake",
            }
        )
    out.sort(key=lambda r: (r["stale"], r["scope"] != "intake", r["questionId"]))
    return out


# Questions whose answer is about THIS request rather than about the product.
# Carrying these over is usually wrong, so they are offered pre-unticked.
_VOLATILE = frozenset(
    {
        "request_type",
        "GI.4",  # target date
        "GI.5",  # expected volume
        "GI.6",  # description of the change being requested
    }
)


def copy_forward(
    db: DBSession, session_id: str, source_id: str, question_ids: list[str], actor: str
) -> dict:
    """Bring the chosen answers over as UNCONFIRMED prefills.

    `cascaded`, not `typed` — the submitter answered this once, under another
    request's framing, and only they can say it still holds. That makes every
    copied value land in the existing confirm gate instead of quietly becoming
    a fact of record.

    Goes through the GRAPH, not straight into `models.Answer`. That table is a
    mirror, resynced from checkpoint state on every write; rows written behind
    the graph's back are deleted by the next `_sync_answers` and the submitter
    watches their copied answers disappear. The checkpoint is the record.
    """
    from govhub.engine.services import submission_service as svc

    submission = svc._submission_by_session(db, session_id)
    src = _answers(db, source_id)
    ticket = _ticket_for(db, source_id)
    origin = ticket.id if ticket else source_id[:8]

    items = [
        {
            "questionId": qid,
            "value": src[qid].value,
            # Relevance here is not a model's confidence — it is how far the
            # claim has travelled. A prior CONFIRMED answer is strong evidence;
            # a prior prefill that was itself never confirmed is not, and must
            # not launder itself into certainty by being copied.
            "relevanceScore": 0.9 if src[qid].source in ("typed", "confirmed") else 0.6,
            "provenance": f"Copied from {origin}, your earlier request.",
        }
        for qid in question_ids
        if qid in src
    ]
    if not items:
        return svc._envelope(svc.read_graph_state(submission.id))

    state = svc._resume(submission.id, {"kind": "carry_forward", "items": items})
    records.sync(
        db,
        state,
        actor,
        "ANSWERS_COPIED_FORWARD",
        details={"from": source_id, "questionIds": [i["questionId"] for i in items]},
    )
    return svc._envelope(state)


# ---------------------------------------------------------------------------
# SUB-13 — is this a duplicate?
# ---------------------------------------------------------------------------


def duplicate_check(db: DBSession, submission_id: str) -> dict:
    """Warn, never block.

    A genuine duplicate is common and cheap to resolve; a false positive that
    BLOCKED would strand someone raising a legitimately similar second request
    — a renewal for a second product line, say — with no way past it. So this
    reports and gets out of the way.
    """
    mine = _answers(db, submission_id)
    gate = mine.get(GATE_QUESTION)
    if not mine or gate is None:
        return {"submissionId": submission_id, "matches": []}

    candidates = db.execute(
        select(models.Submission).where(
            models.Submission.id != submission_id,
            models.Submission.discarded_at.is_(None),
            models.Submission.sealed_at.is_not(None),
        )
    ).scalars()

    matches = []
    for other in candidates:
        theirs = _answers(db, other.id)
        their_gate = theirs.get(GATE_QUESTION)
        if their_gate is None or _norm(their_gate.value) != _norm(gate.value):
            continue  # a different kind of ask is never a duplicate of this one

        # Agreement across everything the two have both answered. Skipped
        # questions are excluded on both sides: "does not apply" is a statement
        # about the request, and two requests both skipping something have not
        # thereby agreed about anything.
        shared = [
            q
            for q in mine
            if q in theirs
            and mine[q].source != "not_applicable"
            and theirs[q].source != "not_applicable"
        ]
        if len(shared) < MIN_SHARED:
            continue
        agree = [q for q in shared if _norm(mine[q].value) == _norm(theirs[q].value)]
        score = len(agree) / len(shared)
        if score < DUPLICATE_THRESHOLD:
            continue
        ticket = _ticket_for(db, other.id)
        matches.append(
            {
                "submissionId": other.id,
                "ticketId": ticket.id if ticket else None,
                "label": _label(db, other.id, theirs),
                "similarity": round(score, 2),
                "sealedAt": other.sealed_at,
                # Naming the fields is what makes this actionable — "85%
                # similar" is not something anyone can check.
                "matchedOn": [
                    {"questionId": q, "text": theirs[q].text, "value": theirs[q].value}
                    for q in agree[:6]
                ],
                "differsOn": [
                    {
                        "questionId": q,
                        "text": mine[q].text,
                        "yours": mine[q].value,
                        "theirs": theirs[q].value,
                    }
                    for q in shared
                    if q not in agree
                ][:6],
            }
        )

    # Strongest match first, then MOST RECENT. Sorting ties by label was
    # arbitrary — with several equally-similar prior requests it could push the
    # one the submitter actually just raised out of the truncated list.
    matches.sort(key=lambda m: (-m["similarity"], -(m["sealedAt"].timestamp() if m["sealedAt"] else 0)))
    return {
        "submissionId": submission_id,
        "matches": matches[:5],
        # Truncation is stated rather than silently applied — "5 matches" and
        # "5 of 23 matches" mean very different things to someone deciding
        # whether they are duplicating work.
        "totalMatches": len(matches),
    }


# ---------------------------------------------------------------------------
# SUB-03 — does the document match the request?
# ---------------------------------------------------------------------------


def document_mismatch(db: DBSession, submission_id: str) -> dict:
    """Flag a document that does not look like it belongs to this request.

    The signal is one the system can actually stand behind: extraction
    finished, and produced NOTHING. A charter for the right product answers
    something — hosting, ownership, data classes, anything. A file that was
    read successfully and yielded not one answer is either the wrong file or
    one with no text layer, and both are worth a sentence before the submitter
    goes on to answer forty questions by hand.

    Not attempted: inferring a request type from prose and comparing it to the
    declared one. Nothing stores a per-document request type, and guessing one
    to warn about would be a warning built on a guess.

    That whole argument rests on extraction having RUN. On the built-in
    provider it does not — `extract_prefills` returns `[]` without opening the
    file — so every upload looks identical to a wrong attachment. Blaming the
    document for that sends the submitter off to re-export a file that was
    never read. The cause is checked first, and named.
    """
    docs = list(
        db.execute(
            select(models.Document).where(models.Document.submission_id == submission_id)
        ).scalars()
    )
    if not docs:
        return {"submissionId": submission_id, "warnings": []}

    from govhub.engine.ai import settings as ai_settings

    provider = ai_settings.current().provider
    extraction_ran = provider != "stub" and ai_settings.is_configured(provider)

    # Which documents did any answer actually come from? Provenance is prose,
    # so match on the filename it names — the extractor writes it verbatim.
    answers = list(_answers(db, submission_id).values())
    productive = {
        d.id
        for d in docs
        for a in answers
        if a.provenance and d.filename in a.provenance
    }

    warnings = []
    for d in docs:
        if d.extraction_status != "complete" or d.id in productive:
            continue
        warnings.append(
            {
                "documentId": d.id,
                "filename": d.filename,
                "message": (
                    f"Nothing in {d.filename} answered any of these questions. "
                    "It may be the wrong file, or a scan with no selectable text — "
                    "worth checking before you answer everything by hand."
                )
                if extraction_ran
                else (
                    f"{d.filename} was never read — document extraction needs a "
                    "model, and none is connected. Add an Azure OpenAI or Gemini "
                    "key in Settings and re-upload. Nothing is wrong with the file."
                ),
            }
        )
    return {"submissionId": submission_id, "warnings": warnings}
