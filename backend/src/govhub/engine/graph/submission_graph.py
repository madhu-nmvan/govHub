"""
ONE LangGraph StateGraph for the whole submission lifecycle, checkpointed to
SQLite with `thread_id = submissionId`.

    START ──> route ──[dispatched]──> END
                │
                └──[still live]──> await_input ──(interrupt: human)
                                        │
        ┌───────────────────────────────┼───────────────────────────────┐
        │            │           │             │              │        │
    record_answer  chat_turn  ingest_docs     seal         dispatch     │
        │            │           │             │              │        │
        └────────────┴───────────┴─────────────┴──────────────┴──> route

Why this is a real state machine and not a re-derived form:

* `await_input` is a genuine `interrupt()`. The graph run for a submission
  is suspended mid-node, its position written to the checkpointer, and the
  next HTTP request resumes THAT SAME thread with `Command(resume=payload)`.
  Nothing reconstructs "where were we" from a status column — the process
  can be restarted, the app object thrown away and rebuilt, and the run
  picks up exactly where it paused (proved by tests/test_graph_resume.py).
* `route` is the deterministic RULE step: it re-derives routing, phase, the
  next question, skips and progress from `answers` alone (app/graph/state.py
  `derive`). It is the only writer of those fields, so there is exactly one
  place where "what happens next" is decided.
* The AI provider is called from INSIDE nodes (`chat_turn`,
  `ingest_documents`), never alongside the graph. A captured answer is
  therefore an ordinary state mutation checkpointed with everything else,
  indistinguishable downstream from a typed one apart from its `source`.

Resume payloads (`Command(resume=...)`) are tagged dicts:

    {"kind": "answer",    "questionId": str, "value": Any}
    {"kind": "answers",   "items": [{"questionId": str, "value": Any}]}
    {"kind": "chat",      "message": str, "history": [...], "currentQuestionId": str|None}
    {"kind": "documents", "files": [{"documentId","filename","docType","storedPath"}]}
    {"kind": "discard_documents", "documentIds": [str]}
    {"kind": "carry_forward", "items": [{"questionId","value","provenance","relevanceScore"}]}
    {"kind": "seal"}
    {"kind": "dispatch"}

`await_input` deliberately does nothing but call `interrupt()` and hand the
payload on: a node containing an interrupt re-executes from the top when it
resumes, so anything with a side effect must live in the nodes downstream of
it, never in it.
"""
from __future__ import annotations

import logging
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from govhub.engine import carryover, config, progress, question_bank as qb, routing_engine as engine
from govhub.engine.ai.extraction_graph import plan_batches
from govhub.engine.ai_provider import get_ai_provider
from govhub.engine.coverage import Coverage
from govhub.engine.graph.state import (
    DISPATCHED,
    NOT_AVAILABLE,
    PREFILL_SOURCES,
    SKIPPED_BY_USER,
    GraphState,
    derive,
    extraction_bank,
    make_answer,
    needs_more,
    pending_bank,
    to_agent_state,
    upsert_answers,
)

__all__ = [
    "get_graph_app",
    "build_graph_app",
    "reset_graph_app",
    "thread_config",
    "initial_state",
    "Command",
]


logger = logging.getLogger(__name__)

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def thread_config(submission_id: str) -> dict:
    """One graph thread per submission — the whole point of the checkpointer."""
    return {"configurable": {"thread_id": submission_id}}


def initial_state(submission_id: str) -> GraphState:
    return {
        "submission_id": submission_id,
        "answers": [],
        "documents": [],
        "sealed_at": None,
        "ticket_id": None,
        "dispatched_at": None,
        "team_records": [],
        "last_reply": "",
        "last_captured": [],
        "pending_input": None,
    }


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


def node_route(state: GraphState) -> dict:
    """RULE, deterministic, never a model. Recomputes every derived field
    from `answers`; the single decision point for what happens next."""
    return derive(state)


def node_await_input(state: GraphState) -> dict:
    """The human interrupt. The payload surfaced to the caller is the full
    AgentState, so a client resuming this thread sees exactly what the graph
    is waiting on. Kept side-effect-free on purpose: this node body re-runs
    from the top on resume."""
    payload = interrupt(to_agent_state(state))
    # `last_draft` is cleared here as well as in chat_turn, so that ANY action
    # — answering by chip, uploading a document, sealing — retires a pending
    # draft card. A proposed answer belongs to the moment it was offered in;
    # one that survives the submitter doing something else is an offer to
    # answer a question they have already moved past.
    update = {"pending_input": payload, "last_reply": "", "last_captured": [], "last_draft": None}
    # Compatibility migration for checkpoints written before submission_id
    # lived in GraphState. The service adds the relational submission ID to
    # every resume payload, letting the first resumed turn repair the state
    # before document ingest, record sync, sealing, or dispatch reads it.
    submission_id = state.get("submission_id") or payload.get("submissionId")
    if submission_id:
        update["submission_id"] = submission_id
    return update


# A reference field — a name, an email, a GOV number — used to be scored by a
# flat 0.9 constant on the argument that "Rachel Torres" is neither a vague nor
# a specific answer to "Business Owner Name", so there was nothing to weigh.
# That argument only holds once you already believe the value IS a name. It is
# not what the number claims to say, and a submitter typing "yo mama" into GOV
# Number got 90% MATCH back, which is worse than showing nothing: those 81
# field questions are exactly the ones nobody re-reads. Fields are judged like
# everything else now, and the batching below — not a constant — is what keeps
# a block of eleven to one round trip.


def _score_block(items: list[tuple[str, Any, Optional[str]]]) -> dict[str, Optional[float]]:
    """Relevance for a whole block of answers in ONE provider round trip.

    `(question_id, value, evidence)` in, `{question_id: score}` out.

    The evidence is what makes this worth doing on a closed question at all.
    Answering one that a document already pre-filled is the submitter either
    confirming or overruling that document, and judging the answer against the
    quote it came from says which — where a fixed 0.9-because-it-is-a-boolean
    said nothing, and said it confidently.
    """
    out: dict[str, Optional[float]] = {}
    needs: list[dict] = []
    for question_id, value, evidence in items:
        if value is None or value == "" or value == []:
            out[question_id] = None
        else:
            needs.append(
                {
                    "ref": question_id,
                    "value": value,
                    "questionText": qb.question_text(question_id),
                    "questionType": qb.question_type(question_id),
                    "evidence": evidence or "",
                }
            )
    if needs:
        out.update(get_ai_provider().score_relevance_batch(needs))
    return out


def node_record_answer(state: GraphState) -> dict:
    """Directly-typed answers to what was actually on screen — one question,
    or one block of reference fields saved together.

    Still worth a relevance score, same as anything else on record — a
    click on a Yes/No or an option chip is unambiguous by construction (a
    fixed score, no model call), but a typed free-text/date answer to this
    exact question can be just as vague as one picked up in chat, so that
    case genuinely goes through the same judge. See app/ai/relevance.py."""
    payload = state.get("pending_input") or {}
    # One shape, two payloads: `{questionId, value}` from a single answer,
    # `{items: [...]}` from a form block. Kept in one node because everything
    # downstream — provenance, upsert, audit — is identical, and a second node
    # would be the same code with a different name.
    items = payload.get("items") or [
        {
            "questionId": payload.get("questionId"),
            "value": payload.get("value"),
            "notApplicable": payload.get("notApplicable", False),
            "source": payload.get("source"),
        }
    ]

    # The only source a client is allowed to assert, and only these two. Every
    # other source describes how the SYSTEM obtained a value; letting a browser
    # claim one would let any answer launder itself as document-derived and
    # inherit the trust that carries.
    _CLIENT_ASSERTABLE = {"ai_suggested_accepted", "ai_suggested_edited"}

    def _source_for(item: dict) -> str:
        if item.get("notApplicable"):
            return "not_applicable"
        claimed = item.get("source")
        return claimed if claimed in _CLIENT_ASSERTABLE else "typed"
    # Carried on the resume payload rather than kept in state: a session id is
    # transient routing information, and the checkpoint is meant to be a
    # durable, self-describing snapshot of the submission.
    session_id = payload.get("sessionId")
    _turn_stage(session_id, "saving")

    # The evidence a machine already put on record for these questions. An
    # answer to a pre-filled question is judged against the very quote the
    # prefill came from, so confirming a document and contradicting it no
    # longer score the same.
    prior = {a["questionId"]: a for a in (state.get("answers") or [])}
    scores = _score_block(
        [
            (item["questionId"], item.get("value"), (prior.get(item["questionId"]) or {}).get("provenance"))
            for item in items
            if item.get("questionId") and not item.get("notApplicable")
        ]
    )
    # What happens after this node is the long part — routing settles, each
    # triggered team's questionnaire is built, and the uploads are swept
    # against it. Say so, instead of leaving "Saving your answer…" on screen
    # for the whole of it.
    _turn_stage(session_id, "routing")

    captured = [
        # "Does not apply to this submission" is an answer of record, not an
        # absence — the workbook marks these rows "if applicable" / "only as
        # needed" and a submitter they do not apply to has to be able to say
        # so. It carries its own source rather than a blank `typed` answer,
        # because a blank means the OPPOSITE elsewhere: rejecting a prefill
        # writes one so the question re-opens (see graph/state.py). Sharing
        # the representation made a skipped question come straight back, and
        # the interview could never move past it.
        #
        # Not scored. There is no value to judge the relevance of, and a
        # judge call on an empty string returns noise.
        make_answer(
            item["questionId"],
            None if item.get("notApplicable") else item.get("value"),
            source=_source_for(item),
            relevance_score=None
            if item.get("notApplicable")
            else scores.get(item["questionId"]),
        )
        for item in items
        if item.get("questionId")
    ]
    return {
        "answers": upsert_answers(state.get("answers") or [], captured),
        "last_captured": captured,
        "pending_input": None,
    }


def node_confirm_answers(state: GraphState) -> dict:
    """HUMAN gate, in bulk. Accept prefills that are already on record.

    A prefill accepted one at a time goes through `node_record_answer`, which
    re-scores it — a live judge call per free-text answer. Accepting the 52
    sitting on a real submission that way is 52 serial model calls, which is
    why "accept everything above 90%" could not exist as a feature.

    It is also the wrong thing to compute. The relevance score measures how
    well the VALUE answers the QUESTION; a human agreeing with it does not
    change either, so the score, the provenance and the evidence links are
    carried over untouched. Only `source` changes.

    That makes `confirmed` a source the backend actually emits, which it never
    did before: accepting a document extraction recorded it as `typed`, so the
    audit trail could not tell "the submitter typed this fact" from "the
    submitter confirmed what their charter already said". Those are different
    claims and a governance record should keep them apart.

    Silently skips anything that is not currently an unconfirmed prefill —
    a stale id, or one a concurrent edit already settled. Confirming is
    idempotent by construction: a second pass finds nothing left to confirm.
    """
    payload = state.get("pending_input") or {}
    wanted = set(payload.get("questionIds") or [])
    by_id = {a["questionId"]: a for a in (state.get("answers") or [])}

    captured = [
        make_answer(
            qid,
            existing.get("value"),
            source="confirmed",
            relevance_score=existing.get("relevanceScore"),
            provenance=existing.get("provenance"),
            document_ids=existing.get("documentIds"),
        )
        for qid in wanted
        if (existing := by_id.get(qid)) is not None
        and existing.get("source") in PREFILL_SOURCES
    ]
    return {
        "answers": upsert_answers(state.get("answers") or [], captured),
        "last_captured": captured,
        "pending_input": None,
    }


def node_carry_forward(state: GraphState) -> dict:
    """SUB-14. Bring answers over from a previous submission as PREFILLS.

    The values arrive already chosen by the submitter on the picker, so this
    node does no judging — it writes what it was handed. What it does enforce
    is that nothing lands as a fact of record: `cascaded`, never `typed` or
    `confirmed`, so every copied value goes through the same human gate as
    anything a model read out of a document.

    Never overwrites. A question already answered on THIS submission keeps its
    answer — the submitter reached it deliberately and a bulk copy must not
    reach back over it.
    """
    payload = state.get("pending_input") or {}
    have = {a["questionId"] for a in (state.get("answers") or [])}

    captured = [
        make_answer(
            item["questionId"],
            item.get("value"),
            source="cascaded",
            relevance_score=item.get("relevanceScore"),
            provenance=item.get("provenance"),
        )
        for item in (payload.get("items") or [])
        if item.get("questionId") and item["questionId"] not in have
    ]
    return {
        "answers": upsert_answers(state.get("answers") or [], captured),
        "last_captured": captured,
        "pending_input": None,
    }


def _answered_summary(state: GraphState) -> list[dict]:
    """What this submitter has already settled, compactly.

    Handed to the interview agent so it can reason ACROSS answers rather than
    treating each question in isolation — resolving "same as before" to a real
    value, and not re-asking something a document already established. Capped
    because the whole point is a small prompt addition, not a second copy of
    the record.
    """
    out = []
    for a in state.get("answers") or []:
        if a.get("source") in ("not_applicable", NOT_AVAILABLE, SKIPPED_BY_USER):
            continue
        if a.get("value") is None or str(a.get("value")).strip() == "":
            continue
        item = {"questionId": a["questionId"], "text": a.get("text") or "", "value": a["value"]}
        # Where it came from, when a machine derived it. The assistant has been
        # sitting on this the whole time and never said it — so it re-asked
        # things the submitter's own charter had already answered, which reads
        # as not having read the file they uploaded. With it, the same turn
        # becomes "your deck says Deloitte — still right?": a confirmation
        # instead of an interrogation.
        if a.get("source") in PREFILL_SOURCES and a.get("provenance"):
            item["source"] = str(a["provenance"])[:200]
        out.append(item)
    return out[-40:]


def _team_context(state: GraphState, bank: list) -> dict:
    """Real facts about who is asking and why — grounding for the Round 2
    conversational agent (app/ai/team_interview_graph.py), built entirely
    from data the routing engine already computed. Nothing here is invented:
    `routing.triggered` is written by `derive()` from `app.routing_engine`,
    and `team_questions[].appliesToTeams` is written by
    `qb.team_questions_for`. This function only reshapes what already exists
    into the compact form a prompt can use.

    `bank` is the CALLER's pending list (already `pending_bank(state)`,
    i.e. outstanding-right-now) rather than re-derived here, so "how many
    more does this team still need" always agrees with what is actually
    about to be asked — there is exactly one source of truth for that
    count, not two that could drift.
    """
    triggered = {t["teamId"]: t for t in (state.get("routing") or {}).get("triggered") or []}
    applies_by_id = {
        q["questionId"]: q.get("appliesToTeams") or [] for q in state.get("team_questions") or []
    }

    remaining_by_team: dict[str, int] = {}
    for q in bank:
        for team_id in applies_by_id.get(q.question_id, []):
            remaining_by_team[team_id] = remaining_by_team.get(team_id, 0) + 1

    def brief(team_id: str) -> dict:
        t = triggered.get(team_id) or {}
        return {
            "teamId": team_id,
            "teamName": t.get("teamName", team_id),
            "engagement": t.get("engagement", "approver"),
            "slaHours": t.get("slaHours"),
            "riskTier": t.get("riskTier"),
            "remaining": remaining_by_team.get(team_id, 0),
        }

    return {
        "byQuestion": {
            q.question_id: [brief(tid) for tid in applies_by_id.get(q.question_id, [])] for q in bank
        },
        "teams": [brief(tid) for tid in triggered],
    }


def _routing_context(state: GraphState, bank: list) -> dict:
    """Real facts about which UNDECIDED governance teams each pending intake
    question could still resolve — grounding for the Round 1 conversational
    agent (app/ai/intake_interview_graph.py), built entirely from data the
    routing engine already computed. Nothing here is invented:
    `routing.undecided` is written by `derive()` from `app.routing_engine`,
    each entry already carrying `pendingFields` — the fields still capable
    of resolving it. This function only reshapes what already exists into
    the compact form a prompt can use, the same discipline `_team_context`
    uses for Round 2.

    `bank` is the CALLER's pending list (already `pending_bank(state)`), so
    "which questions this covers" always agrees with what is actually about
    to be asked — one source of truth, not two that could drift.
    """
    undecided = (state.get("routing") or {}).get("undecided") or []
    progress = state.get("progress") or {}

    def brief(t: dict) -> dict:
        return {"teamId": t["teamId"], "teamName": t.get("teamName", t["teamId"])}

    by_question = {
        q.question_id: [brief(t) for t in undecided if q.question_id in (t.get("pendingFields") or [])]
        for q in bank
    }
    return {
        "byQuestion": by_question,
        "undecidedCount": len(undecided),
        "teamsDecided": int(progress.get("teamsDecided") or 0),
        "teamsTotal": int(progress.get("teamsTotal") or len(undecided)),
    }


def _skipped_answer(question_id: str) -> dict:
    """A question the submitter deliberately passed on.

    Recorded rather than left blank, and given its own source so it is three
    distinguishable things downstream: not the same as never-reached, not the
    same as `not_applicable` (which asserts the row does not apply), and not
    the same as an answer. The reviewer sees "the submitter skipped this",
    which is honest — silently omitting it would let a gap in the record read
    as a completed section.
    """
    return make_answer(question_id, None, source=SKIPPED_BY_USER)


def _without_question(rounds: dict | None, question_id: str | None) -> dict:
    """Clear one question's clarify counter, leaving every other one intact.

    A question that has just been answered, skipped or marked unavailable is
    finished with, and its counter must not be inherited by whatever is asked
    next — otherwise a submitter who struggled with one question would arrive
    at the following one already two rungs up the ladder, and get a worked
    example in response to a perfectly ordinary first reply.
    """
    out = dict(rounds or {})
    out.pop(question_id, None)
    return out


# ---------------------------------------------------------------------------
# Live turn progress — what the submitter is shown while a turn is in flight
# ---------------------------------------------------------------------------
#
# A chat turn is two to four sequential model calls, which is long enough for
# a submitter to wonder whether anything is happening at all. `app.progress`
# holds the record and `GET /sessions/{id}/turn-progress` reads it; the three
# helpers below are how this node publishes it.
#
# Every one of them swallows its own failures. The progress record is
# decoration on top of a turn, and losing it must never cost a submitter the
# answer they just waited for — including in the case where `app.progress` is
# a version behind this file and the call does not even match. The graphs
# guard their own callbacks too; neither module relies on the other having
# remembered.


def _turn_begin(session_id: Optional[str]) -> None:
    if not session_id:
        return
    try:
        progress.turn_begin(session_id)
    except Exception:
        pass


def _turn_end(session_id: Optional[str]) -> None:
    """Clear the record so nothing is reported as in flight any more.

    Called from a `finally`, so it runs on EVERY exit from the dispatch — a
    clean reply, a provider that raised, a degrade to the stub mid-way. A
    stage still showing after the work stopped is precisely the lie this
    feature exists to remove: it teaches a submitter that the status line
    means nothing, which is worse than the spinner it replaced.
    """
    if not session_id:
        return
    try:
        progress.turn_end(session_id)
    except Exception:
        pass


def _turn_stage(session_id: Optional[str], stage: str) -> None:
    """Publish one stage, never letting the reporting break the work."""
    if not session_id:
        return
    try:
        progress.turn_stage(session_id, stage)
    except Exception:
        pass


def _stage_reporter(session_id: Optional[str]) -> Optional[Callable[[str], None]]:
    """The `on_stage` callback handed to whichever interview graph runs.

    `None` when there is no session to report to, which is also what tells the
    graph not to bother: no session id, no reporting, and the turn behaves
    exactly as it did before this existed.
    """
    if not session_id:
        return None

    def report(stage: str) -> None:
        try:
            progress.turn_stage(session_id, stage)
        except Exception:
            pass

    return report


# ---------------------------------------------------------------------------
# Meta-questions: asking ABOUT the form rather than answering it
# ---------------------------------------------------------------------------

# Off switch. This is new behaviour on the busiest path in the app, and a
# one-line revert is cheaper insurance than a rollback the morning of a demo.
ENABLE_CHAT_META_INTENTS = True

# Whole-message matches, never substrings — the same discipline as the skip
# and not-available phrases above, and for the same reason. "What is the GOV
# number for this renewal?" is somebody ANSWERING a question about their
# renewal; treating it as a request for help because it contains the words
# would swallow a real answer and leave the field blank. A submitter who
# genuinely wants help types the short form, and the cost of missing one is a
# normal interview turn, which is what they would have got anyway.
_WHATS_LEFT = {
    "what is left",
    "whats left",
    "what's left",
    "what is remaining",
    "what are the remaining questions",
    "what questions are left",
    "what questions are remaining",
    "which questions are left",
    "which questions are remaining",
    "show me the remaining questions",
    "list the remaining questions",
}

# "Can you answer these for me?" is deliberately NOT here, and must not be
# added. Every machine-supplied answer in this system carries provenance, a
# relevance score and a human who accepted it; an assistant that answers "is
# PHI involved?" because it was asked politely has none of those, and a wrong
# answer there routes the request past a team that needed to see it. The
# honest response is the list below plus an offer to walk through them, which
# is what a submitter asking that actually needs.
_ANSWER_FOR_ME = {
    "can you answer these questions for me",
    "can you answer these for me",
    "answer these for me",
    "answer them for me",
    "fill these in for me",
}


def _describe_pending(bank: list) -> str:
    """The outstanding questions, as a numbered list a person can read."""
    if not bank:
        return "Nothing is outstanding — every question on this request has an answer."

    lines = []
    for index, question in enumerate(bank[:10], start=1):
        asked = question.conversational_text or question.text
        line = f"{index}. {asked}"
        if question.help_text:
            line += f"\n   {question.help_text}"
        lines.append(line)

    head = (
        "There is 1 question left:"
        if len(bank) == 1
        else f"There are {len(bank)} questions left:"
    )
    body = "\n".join(lines)
    tail = "" if len(bank) <= 10 else f"\n\n…and {len(bank) - 10} more in Form view."
    return f"{head}\n\n{body}{tail}"


def _meta_reply(state: GraphState, reply: str) -> dict:
    """A turn that answers a question ABOUT the form: no capture, no state
    change, no model call. Everything the graph tracks is passed through
    untouched, so asking what is left cannot cost a probe or a digression."""
    return {
        "answers": list(state.get("answers") or []),
        "last_captured": [],
        "last_reply": reply,
        "last_draft": None,
        "probed_question_ids": list(state.get("probed_question_ids") or []),
        "clarify_rounds": dict(state.get("clarify_rounds") or {}),
        "digressions": int(state.get("digressions") or 0),
        "pending_input": None,
    }


def node_chat_turn(state: GraphState) -> dict:
    """LLM. One free-text turn through `AIProvider.intake_interview_turn`
    (Round 1, intake) or `AIProvider.team_interview_turn` (Round 2, team
    questions), over the bank of questions that are still live RIGHT NOW.

    Which one runs is decided ONCE, here, on the same `routing.complete`
    flag `pending_bank`/`state.py` already fork on — Round 1 decides which
    teams get engaged at all, Round 2 is real named teams asking for what
    they need, and they are different conversations with different agents
    behind them (see app/ai/team_interview_graph.py's and
    app/ai/intake_interview_graph.py's own module docstrings for why each is
    a separate graph rather than a mode flag on one shared implementation).

    A single message may answer more than the question on screen. The one
    that was actually asked is recorded as `typed`; everything else the agent
    picked up is `ai_inferred` and keeps its provenance, so that distinction
    survives into the sealed record. Every match already carries a real
    relevance score by the time it gets here — `matching.py.validate_matches`
    (inside whichever graph ran) computed it uniformly for the whole batch —
    so unlike provenance, the score is kept for the current question too:
    an answer typed in chat is judged exactly like one typed anywhere else.

    This node is also where a turn's live progress is published, because this
    is where the wait actually is: whichever graph runs makes two to four
    sequential model calls and reports each node as it starts, and a stage is
    only ever on screen while that node is genuinely executing. The
    deterministic quick actions above return before any of this and publish
    nothing — correctly, since they answer instantly and there is no work to
    watch.
    """
    payload = state.get("pending_input") or {}
    bank = pending_bank(state)
    bank_ids = {q.question_id for q in bank}
    current_id = payload.get("currentQuestionId")
    if current_id is not None and current_id not in bank_ids:
        # A stale client view (a turn behind) degrades to "nothing focused"
        # rather than erroring — this is a UI hint, not a write.
        current_id = None

    # The message, flattened once for every whole-message match below.
    normalized_message = " ".join(str(payload.get("message", "")).lower().split()).rstrip(".!?")

    # ASKING ABOUT the form, rather than answering it. First, because every
    # branch below this reads the message as an answer to the question on
    # screen — "what's left?" arriving there is recorded as the submitter's
    # reply to "Is PHI involved?", which is both wrong and unrecoverable.
    #
    # Deterministic and pre-model on purpose, the same as the skip below: the
    # answer is a list this node already holds, so a model call would add
    # latency and a way to be wrong to a question with one correct answer.
    if ENABLE_CHAT_META_INTENTS and normalized_message in _WHATS_LEFT:
        return _meta_reply(state, _describe_pending(bank))

    if ENABLE_CHAT_META_INTENTS and normalized_message in _ANSWER_FOR_ME:
        # Say what it will not do, and why, before offering what it will.
        # "I can't" alone reads as a limitation; the reason is what makes this
        # a governance product rather than a broken assistant.
        return _meta_reply(
            state,
            "I can't answer these for you — every answer on this request is filed with who "
            "gave it, and a governance team acting on one I invented would have no way to "
            "know. What I can do is take them one at a time and help you work each one out."
            f"\n\n" + _describe_pending(bank),
        )

    # Quick-action copy is canned user text, not an instruction to navigate
    # the workflow. Treat "Not available" as the literal answer it claims to
    # be once routing is complete. During intake the value cannot safely be
    # invented or treated as false: those questions decide which governance
    # teams receive the request, so leave the same question active and explain
    # why a routing value is still needed.
    if current_id and normalized_message in {"not available", "this information is not available"}:
        routing_settled = bool((state.get("routing") or {}).get("complete"))
        if routing_settled:
            captured = [make_answer(current_id, "Not available", source=NOT_AVAILABLE)]
            return {
                "answers": upsert_answers(state.get("answers") or [], captured),
                "last_captured": captured,
                "last_reply": "Okay — I recorded that this information is not available.",
                "last_draft": None,
                "probed_question_ids": list(state.get("probed_question_ids") or []),
                "clarify_rounds": _without_question(state.get("clarify_rounds"), current_id),
                "digressions": 0,
                "pending_input": None,
            }
        return {
            "answers": list(state.get("answers") or []),
            "last_captured": [],
            "last_reply": (
                "I still need an answer to this one because it determines which review teams "
                "need to receive your request."
            ),
            "last_draft": None,
            "probed_question_ids": list(state.get("probed_question_ids") or []),
            "clarify_rounds": dict(state.get("clarify_rounds") or {}),
            "digressions": int(state.get("digressions") or 0),
            "pending_input": None,
        }

    # THE SKIP. Deliberately a canned phrase matched here rather than an intent
    # the model can classify, and for one specific reason: a skip has to mean
    # exactly what the submitter pressed. Neither interview graph can emit a
    # skip any more — "skip", "idk" and "whatever" typed into the box are all
    # treated as real engagement and get a real follow-up — so the ONLY way a
    # question gets passed over is this button, which never reaches a model at
    # all. That is what makes "the assistant will keep helping until you answer"
    # safe to promise: there is always a deterministic exit next to it.
    #
    # Round 1 has no such exit and no such button. Those questions decide which
    # governance teams ever see the request, so a skipped one is not a gap in
    # the record, it is a team that never finds out this request existed.
    if current_id and normalized_message in {"skip this one", "skip this question"}:
        routing_settled = bool((state.get("routing") or {}).get("complete"))
        if routing_settled:
            captured = [_skipped_answer(current_id)]
            return {
                "answers": upsert_answers(state.get("answers") or [], captured),
                "last_captured": captured,
                "last_reply": (
                    "Skipped — I've flagged it for the reviewing team to follow up on directly "
                    "if they need it."
                ),
                "last_draft": None,
                "probed_question_ids": list(state.get("probed_question_ids") or []),
                "clarify_rounds": _without_question(state.get("clarify_rounds"), current_id),
                "digressions": 0,
                "pending_input": None,
            }
        return {
            "answers": list(state.get("answers") or []),
            "last_captured": [],
            "last_reply": (
                "This one I can't skip — it decides which governance teams need to review your "
                "request, so leaving it blank would quietly leave a team out. Tell me whatever "
                "you do know and I'll help you work the rest out."
            ),
            "last_draft": None,
            "probed_question_ids": list(state.get("probed_question_ids") or []),
            "clarify_rounds": dict(state.get("clarify_rounds") or {}),
            "digressions": int(state.get("digressions") or 0),
            "pending_input": None,
        }

    # Cross-turn conversation memory. It lives in graph state — and therefore
    # in the checkpoint — because neither graph is stateful between turns: a
    # probe cap or digression count held inside either would reset on every
    # message and cap nothing at all.
    routing_settled = bool((state.get("routing") or {}).get("complete"))
    memory = {
        "probedQuestionIds": list(state.get("probed_question_ids") or []),
        "digressions": int(state.get("digressions") or 0),
        "answeredSummary": _answered_summary(state),
        "clarifyRounds": dict(state.get("clarify_rounds") or {}),
        "attemptHistory": dict(state.get("attempt_history") or {}),
    }

    # The SESSION id, put on the resume payload by
    # app.services.submission_service.chat_turn. It is not derivable here:
    # this graph is threaded by SUBMISSION id and has never held the session
    # id at all, while the endpoint a waiting browser polls is
    # /sessions/{id}/turn-progress — so the one caller that already knows both
    # hands it over explicitly rather than this node guessing at a mapping.
    # Absent (any caller that does not care, or a checkpoint written before
    # this existed) means the turn simply publishes nothing and behaves
    # exactly as it did before.
    session_id = payload.get("sessionId")
    on_stage = _stage_reporter(session_id)

    # The current question's declared parts, and whatever is already on
    # record for it (e.g. a partial doc-extraction result) — [] / None for
    # the ~465 questions never decomposed, in which case team_interview_turn
    # behaves exactly as it always has. See app/ai/team_interview_graph.py.
    current_requirements = qb.requirements_for(current_id) if current_id else []
    current_answer = (
        next((a for a in (state.get("answers") or []) if a.get("questionId") == current_id), None)
        if current_id
        else None
    )

    _turn_begin(session_id)
    try:
        if routing_settled:
            result = get_ai_provider().team_interview_turn(
                payload.get("message", ""),
                payload.get("history") or [],
                bank,
                current_id,
                _team_context(state, bank),
                memory=memory,
                current_requirements=current_requirements,
                current_answer=current_answer,
                on_stage=on_stage,
            )
        else:
            result = get_ai_provider().intake_interview_turn(
                payload.get("message", ""),
                payload.get("history") or [],
                bank,
                current_id,
                _routing_context(state, bank),
                memory=memory,
                on_stage=on_stage,
            )
    finally:
        # Everything below this point is deterministic bookkeeping over a
        # result already in hand — there is no model work left to report, so
        # the turn is over here, not at the end of the function. Ending it in
        # a `finally` also covers the paths that never reach the bookkeeping
        # at all: a provider that raised past its own degrade, an interpreter
        # unwinding. Nothing is left showing.
        _turn_end(session_id)

    captured: list[dict] = []
    for m in result.get("matches", []):
        # Never trust a provider to stay inside the bank it was handed. A
        # match for a question that isn't live cannot become an answer of
        # record, however confident the model was.
        if m.get("questionId") not in bank_ids:
            continue
        is_current = m["questionId"] == current_id
        captured.append(
            make_answer(
                m["questionId"],
                m.get("value"),
                source="typed" if is_current else "ai_inferred",
                relevance_score=m.get("relevanceScore"),
                provenance=None if is_current else m.get("provenance"),
                # Only ever present for a decomposed current question (see
                # team_interview_graph.py's coverage merge) — absent for
                # every other match, so this is a no-op everywhere else.
                coverage=m.get("coverage"),
            )
        )

    answers = upsert_answers(state.get("answers") or [], captured)

    # No skip is handled here any more, because neither graph can ask for one:
    # the model has no "skip" intent to emit and nothing synthesises the action.
    # A submitter who types "skip" gets the clarify ladder like any other reply;
    # a submitter who PRESSES Skip never reaches this code at all, having been
    # handled by the deterministic quick action far above. That split is the
    # whole design — see the comment on the skip block for why.
    reply = result.get("reply", "")

    # A turn that captured nothing and stayed off the task spends budget. Any
    # real capture resets it — someone answering questions is not digressing,
    # however chatty they are while doing it.
    #
    # Note this is the DRIFT budget, not the clarify ladder. Being stuck on a
    # question is engagement and must never spend it; the graphs enforce that
    # by only reporting scope="off_topic" for genuine drift.
    digressions = 0 if captured else int(state.get("digressions") or 0) + (
        1 if result.get("scope") == "off_topic" else 0
    )

    # The ladder position the graph just computed, minus any question this turn
    # actually answered. Persisted in graph state because neither graph is
    # stateful between turns — held anywhere else it would reset every message
    # and the escalation would never happen.
    clarify_rounds = dict(result.get("clarifyRounds") or {})
    for answer in captured:
        clarify_rounds.pop(answer.get("questionId"), None)

    # The real per-part attempt log `should_keep_asking` (app/coverage.py)
    # reasons over — see app/graph/state.py's field doc for why it lives
    # here and not on the Answer/coverage record itself. Cleared once a
    # question is genuinely settled (met or given up on every part, via
    # `needs_more`), same as `clarify_rounds` just above — a question that
    # reopens later starts its persistence judgment fresh rather than
    # inheriting a pattern from a completely different attempt at it.
    attempt_history = dict(result.get("attemptHistory") or {})
    for answer in captured:
        if not needs_more(answer):
            attempt_history.pop(answer.get("questionId"), None)

    # A proposed answer for the submitter to edit or send. Never applied here:
    # it becomes an answer of record only when they press send, through the
    # ordinary answer path, with its own source so the record shows they agreed
    # to it rather than wrote it.
    draft = result.get("draft") or None
    if draft and draft.get("questionId") not in bank_ids:
        draft = None

    return {
        "answers": answers,
        "last_captured": captured,
        "last_reply": reply,
        "last_draft": draft,
        "probed_question_ids": result.get("probedQuestionIds") or [],
        "clarify_rounds": clarify_rounds,
        "attempt_history": attempt_history,
        "digressions": digressions,
        "pending_input": None,
    }


# A document answer at or above this is taken as settled. Below it the
# document raised the subject without resolving it, and the submitter is
# asked directly rather than the half-answer being filed as done.
CONFIDENT_ENOUGH = 0.8


def _merge_doc_answers(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """Fold one document's matches into what earlier documents already found.

    `upsert_answers` overwrites unconditionally, which is right when a person
    re-answers a question and wrong across documents: it made the LAST file to
    mention a question the owner of it, and (with the old bank filter) the
    FIRST file the owner of it. Either way the winner was decided by upload
    order rather than by evidence.

    Here the better-evidenced answer wins — the judge's score is exactly
    "how well does the cited quote support this value", so it is the right
    first comparison. Scores tie constantly though (both quotes look fully
    supporting when judged alone), so `specificity` breaks the tie on how much
    of the question's own wording the quote echoes. A genuine tie on both
    keeps the incumbent, so a re-read that finds nothing new changes nothing.

    Only doc-derived rows are contested. A human answer is never in `existing`
    for a question a document was allowed to look at — `extraction_bank` locks
    those out of the bank entirely — but the guard is kept here too so this
    function is safe wherever it is called from.
    """
    def score(a: dict) -> float:
        v = a.get("relevanceScore")
        return float(v) if isinstance(v, (int, float)) else -1.0

    def specificity(a: dict) -> float:
        """How much of the QUESTION's wording the cited quote echoes.

        The tie-break, and it is load bearing: these answers routinely score
        1.0 on BOTH sides, because the judge sees one (question, answer,
        evidence) at a time and "Request Submitted By" / "Daniel Osei" /
        "Prepared by | Daniel Osei" is perfectly supported in isolation. It is
        wrong only relative to a better line in another file, which the judge
        never sees. Score alone cannot separate them, and keeping the
        incumbent on a tie just restores first-file-wins.

        Word overlap can: "Request Submitted By" shares `submitted` with
        "Submitted by Rachel Alvarez" and nothing with "Prepared by".
        Deliberately plain — any word over three letters, no curated stop
        list, no weighting, no model call. A tuned word list would be fitted
        to this workbook; this is just "does the quote talk about what was
        asked", which holds for any document and any question.
        """
        words = lambda t: {w for w in re.findall(r"[a-z]{4,}", (t or "").lower())}
        asked = words(a.get("text"))
        if not asked:
            return 0.0
        return len(asked & words(a.get("provenance"))) / len(asked)

    by_id = {a["questionId"]: a for a in existing or []}
    keep: list[dict] = []
    for ans in incoming:
        prior = by_id.get(ans["questionId"])
        if prior is None:
            keep.append(ans)
            continue
        if prior.get("source") not in PREFILL_SOURCES:
            continue  # a person's answer; never replaced by a document
        # Better evidence wins; on a tie, the quote that actually addresses
        # the question wins. Without the second test a 1.0-vs-1.0 comparison
        # falls back to whichever file was read first.
        if (score(ans), specificity(ans)) > (score(prior), specificity(prior)):
            keep.append(ans)
    return upsert_answers(existing, keep)


def node_ingest_documents(state: GraphState) -> dict:
    """LLM. Extraction pre-fill through `AIProvider.extract_prefills`, one
    file at a time against the CURRENT pending bank — recomputed between
    files so a second document is never asked to re-extract what the first
    one already filled.

    Every stage transition here is published to `app.progress`, because this
    node IS the wait: a submitter who uploads two decks sits in front of this
    loop for the better part of a minute, and the poll endpoint can only
    report what this code tells it.
    """
    payload = state.get("pending_input") or {}
    ai = get_ai_provider()
    sid = state["submission_id"]

    answers = list(state.get("answers") or [])
    documents = list(state.get("documents") or [])
    captured: list[dict] = []
    partials: dict[str, dict] = dict(state.get("doc_partials") or {})

    for index, f in enumerate(payload.get("files") or []):
        working: GraphState = {**state, "answers": answers}
        working.update(derive(working))
        # Intake only — see extraction_bank. Artifact questions are handled by
        # the match_artifacts node, which asks a different question of a
        # different agent.
        bank = extraction_bank(working)

        # Text is parsed ONCE, here, and used for both things that need it.
        # It used to be extracted twice per file — once inside the extraction
        # graph's load_text and again by _document_text for the checkpoint —
        # which meant every upload paid the parse cost of a large deck twice
        # for one copy of the result. Doing it here also makes the first
        # stage individually observable, which it cannot be while it is
        # buried inside the model call it precedes.
        progress.start_file(sid, index)
        status = "complete"
        try:
            full_text = _extract_text(f["storedPath"], f["docType"])
        except Exception:
            # An extension is not proof that the file is a valid Office/PDF
            # package. Keep the upload on the record, mark this document as
            # unreadable, and continue with the next file. Previously the
            # parser swallowed the exception into an empty string and the UI
            # reported a corrupt deck as successfully "read".
            full_text = ""
            status = "failed"
        progress.text_read(sid, index, len(full_text))

        prefills = []
        if bank and status == "complete":
            progress.extraction_planned(sid, index, plan_batches(bank))
            try:
                prefills = ai.extract_prefills(
                    f["storedPath"],
                    f["docType"],
                    bank,
                    document_text=full_text,
                    filename=f["filename"],
                    on_batch=lambda i=index: progress.pass_done(sid, i),
                )
            except Exception:
                # Never let one unreadable file fail the request. The real
                # provider already degrades internally; this catches anything
                # below it (e.g. a corrupt file the text extractor can't open).
                status = "failed"
                prefills = []

        # Same guard as the chat node: an extraction may only fill a question
        # that was actually in the bank it was given.
        bank_ids = {q.question_id for q in bank}
        usable = [p for p in prefills if p.get("questionId") in bank_ids]

        # THE 80% LINE. A document answer at or above this is recorded and
        # the question is done. Below it, the document clearly touched the
        # subject but did not settle it — recording that as an answer would
        # bury a half-answer in a 160-question package where nobody looks at
        # it again. Those are held back so the submitter is asked directly,
        # with what the document DID say offered as a starting point.
        confident = [p for p in usable if (p.get("relevanceScore") or 0) >= CONFIDENT_ENOUGH]
        thin = [p for p in usable if (p.get("relevanceScore") or 0) < CONFIDENT_ENOUGH]

        new_answers = [
            make_answer(
                p["questionId"],
                p.get("value"),
                source="doc_extracted",
                relevance_score=p.get("relevanceScore"),
                provenance=p.get("provenance") or f"document:{f['filename']}",
            )
            for p in confident
        ]

        # Reuse (this answer also answers another team's wording of the same
        # question) is NOT done here. `derive` recomputes it from the whole
        # answer set on the very next pass through `route`, which every node
        # returns to — one implementation, and one that stays correct when an
        # answer is later revised.
        answers = _merge_doc_answers(answers, new_answers)
        captured.extend(new_answers)
        partials.update(
            {
                p["questionId"]: {
                    "value": p.get("value"),
                    "score": p.get("relevanceScore"),
                    "provenance": p.get("provenance"),
                    "filename": f["filename"],
                }
                for p in thin
            }
        )

        # The extracted TEXT is retained on the checkpoint, not thrown away
        # after this one pass. Without it a deck uploaded during INTAKE could
        # never be reconsidered once team questions appear — which is the
        # single most common real behaviour ("I uploaded my deck at the
        # start") and was previously a dead end. `match_artifacts` reads this.
        # Advisory only, and asked of the text we already have in hand rather
        # than of the extraction result: a document that answers nothing NEW is
        # not the same as a document that does not belong here (see
        # app/ai/doc_relevance.py). None means the check could not run, which
        # is stored as-is so the UI can stay silent instead of guessing.
        relevance = None
        if status == "complete":
            try:
                relevance = ai.judge_document_relevance(full_text, f["filename"])
            except Exception:
                relevance = None

        documents.append(
            {
                "documentId": f["documentId"],
                "filename": f["filename"],
                "docType": f["docType"],
                "uploadedAt": _now_iso(),
                "extractionStatus": status,
                "relevance": relevance,
                "text": full_text[:_RETAINED_TEXT_CHARS],
            }
        )
        progress.file_done(sid, index, len(new_answers), failed=status == "failed")

    # THE PRUNE, and the reason `extraction_bank` is allowed to be wide.
    #
    # Documents are read against every question whose gate is not already
    # FALSE, including ones whose parent is simply unanswered — that is what
    # lets GI.6 (the PPM project) be found from the same table that answers
    # GI.5. Some of those parents are settled by this very pass, and once they
    # are, a few of the children turn out not to apply after all.
    #
    # Answer AI.1 = No and AI.2/AI.3/AI.4 are not merely unasked, they are
    # wrong to hold: a request with no AI carrying "Existing AI Solution" is
    # exactly the noise the gating work removed. So anything extracted whose
    # gate now reads FALSE against the FULL answer set is dropped here.
    #
    # Only doc-derived answers are eligible. A value a person typed is theirs
    # and is never removed by a machine, however the gate later resolves.
    settled = {**{a["questionId"]: a["value"] for a in answers}}
    bank_by_id = {q["questionId"]: q for q in qb.intake_bank()}
    ruled_out = {
        a["questionId"]
        for a in answers
        if a.get("source") in PREFILL_SOURCES
        and a["questionId"] in bank_by_id
        and engine.gate_state(bank_by_id[a["questionId"]], settled) is engine.FALSE
    }
    if ruled_out:
        logger.info(
            "Dropped %d extracted answer(s) whose condition resolved false: %s",
            len(ruled_out),
            sorted(ruled_out),
        )
        answers = [a for a in answers if a["questionId"] not in ruled_out]
        captured = [c for c in captured if c["questionId"] not in ruled_out]

    # THE SAME QUESTION, ASKED TWICE.
    #
    # The workbook carries five questions under two codes each (PI.6/PI.11,
    # PI.7/PI.12, MPI.7/MPI.13, MPI.8/MPI.18, PI.2b/PI.4b). Extraction treats
    # every id independently and batches are separate model calls, so one twin
    # routinely comes back answered and the other blank — PI.12 "No", PI.7
    # untouched, same sentence.
    #
    # Recorded as `cascaded`, not `doc_extracted`: the submitter did not supply
    # it and no document was read for it, so it arrives as an unconfirmed
    # prefill behind the accept/edit gate like any other carried answer.
    # `adapt_value` is the guard the team-to-team hop already uses — it refuses
    # a copy that would not be a real answer to the target.
    twins: list[dict] = []
    have = {a["questionId"] for a in answers}
    for source in list(answers):
        if source.get("source") == carryover.CASCADED:
            continue  # never re-cascade a cascaded value
        for target in qb.intake_duplicate_targets(source["questionId"]):
            if target in have:
                continue
            # A twin can be gated when its sibling is not — the workbook has
            # MPI.7 conditional on MPI.1 while MPI.13, the identical question,
            # is unconditional. Copying into a question whose condition has
            # already ruled it out would put an answer on a row the submitter
            # is correctly never shown, and quietly inflate the answered count
            # with something not applicable. Checked here rather than relying
            # on the prune above, which has already run by this point.
            target_q = bank_by_id.get(target)
            if target_q is not None and engine.gate_state(target_q, settled) is engine.FALSE:
                continue
            adapted, usable = carryover.adapt_value(
                source.get("value"), source["questionId"], target
            )
            if not usable:
                continue
            have.add(target)
            twins.append(
                make_answer(
                    target,
                    adapted,
                    source=carryover.CASCADED,
                    relevance_score=source.get("relevanceScore"),
                    provenance=f"Same question as {source['questionId']}, answered there.",
                )
            )
    if twins:
        logger.info(
            "Filled %d duplicate-question twin(s): %s",
            len(twins),
            sorted(t["questionId"] for t in twins),
        )
        answers = upsert_answers(answers, twins)
        captured.extend(twins)

    return {
        "answers": answers,
        "documents": documents,
        "last_captured": captured,
        # What the document raised but did not settle, keyed by questionId.
        # The composer uses it to ask a pointed follow-up instead of a cold
        # question the submitter has already half-answered by uploading.
        "doc_partials": partials,
        "pending_input": None,
    }


# Keep the same useful text window for the post-routing assessment sweep as
# the extraction graph gets on the first pass. 8k was enough to identify an
# artifact by its title, but it silently cut later solution-detail slides out
# before the newly activated teams ever saw them. This remains bounded (we do
# not checkpoint whole arbitrary files) while preserving the full 24k model
# extraction window for the second pass as well.
_RETAINED_TEXT_CHARS = 24_000


def _extract_text(stored_path: str, doc_type: str) -> str:
    """The WHOLE text, uncapped. The two consumers cap it differently — the
    extraction prompt at 24k chars, the checkpoint at _RETAINED_TEXT_CHARS —
    so truncating here would silently impose the smaller of the two on both.
    A valid document with no text yields "". A malformed Office/PDF package
    raises so the ingest node can distinguish "empty" from "could not be
    read" and publish the right per-file status."""
    from govhub.engine.ai.text_extraction import extract_text

    return extract_text(stored_path, doc_type) or ""


def _artifact_sweep_key(state: GraphState) -> str | None:
    """Identity of "which documents have been matched against which
    outstanding artifact questions". Returns None when a sweep is pointless
    (nothing uploaded, or nothing left to ask).

    This is what makes the sweep idempotent: `route` runs after every single
    resume, and without a key each pass would fire another paid model call
    and re-derive the same verdicts forever.
    """
    docs = [d for d in (state.get("documents") or []) if d.get("text")]
    if not docs:
        return None
    if not (state.get("routing") or {}).get("complete"):
        return None
    # Artifact questions AND assessment questions. Keying on artifacts alone
    # was the bug: a deck uploaded during INTAKE (the normal thing to do) is
    # ingested before team questions exist, then routing completes and 160
    # assessment questions appear with nothing ever re-examining the document
    # against them. The sweep has to fire for either kind.
    artifacts = _outstanding_artifacts(state)
    if not artifacts and not _outstanding_assessments(state):
        return None
    # The DOCUMENT SET, plus the ARTIFACT questions still open.
    #
    # Documents alone was the previous key, and it made the sweep permanently
    # one-shot: observed on a live submission, the matcher had a usable verdict
    # for the one artifact question ("FlowDesk deck attached — STILL NEEDED:
    # GOV Intake form", 0.4) and the submitter never saw it, because the key
    # was already stored so `_after_route` could not send the graph back here.
    #
    # Artifact ids only — never the assessment set. Including assessments is
    # what the original comment warned about: a sweep answers some of them,
    # which changes the set, which changes the key, which fires another sweep
    # of the same documents against the leftovers the first pass already
    # rejected (measured 34s vs 17s per upload). Artifact questions are a
    # handful and are resolved by a human accepting the match, so keying on
    # them converges after one pass while still allowing a retry once the
    # outstanding set genuinely changes.
    open_artifacts = ",".join(sorted(q["questionId"] for q in artifacts))
    return _document_key(state) + "#" + open_artifacts


def _document_key(state: GraphState) -> str:
    """The document set alone — what the ASSESSMENT half of the sweep is keyed
    on. Deliberately separate from the artifact key: recording an artifact
    match changes the artifact key (correctly, so a retry is possible), and if
    the two shared a key that alone would re-run fact extraction over every
    outstanding assessment question. That is the 34s-vs-17s double-run."""
    docs = [d for d in (state.get("documents") or []) if d.get("text")]
    return "|".join(sorted(d["documentId"] for d in docs))


def _outstanding_artifacts(state: GraphState) -> list[dict]:
    """Unanswered team questions that ASK FOR A DOCUMENT — nothing else.

    Scoped by `kind` rather than "every outstanding team question", which is
    what it used to be. Once the real questionnaires were seeded that meant
    handing the matcher 200 assessment questions as "requirements" in one
    prompt: ~110 seconds per upload, and answers like "deck attached but
    lacks specifics" recorded against "What guardrails exist to restrict
    agents?". Assessment questions are fact-extraction's job.
    """
    return [
        q
        for q in (state.get("team_questions") or [])
        if q["existingAnswer"] is None and q.get("kind", "artifact") == "artifact"
    ]


def _outstanding_assessments(state: GraphState) -> list[dict]:
    """Unanswered team questions that are real questions with real answers —
    the ones an uploaded document can genuinely fill.

    `needs_more`, not a bare `is None` check: a question already carrying a
    PARTIAL coverage answer (met one of two declared parts — see
    app/coverage.py) still needs re-examining when a new document lands, or
    the still-missing part could never be filled by anything but chat.
    """
    return [
        q
        for q in (state.get("team_questions") or [])
        if needs_more(q["existingAnswer"]) and q.get("kind", "artifact") != "artifact"
    ]


def _artifact_requirement_text(q: dict) -> str:
    """What the matcher is actually asked to judge an upload against.

    The stored `text` is the workbook cell verbatim — one run-on string that
    can name six artifacts, a conditional and an identifier at once. Handing
    that to the matcher is what produced the useless verdicts: asked whether a
    deck satisfies "GOV Intake and the PPT", the honest answer is "half", and
    half is not a thing a submitter can act on.

    Asking against the PARSED items instead makes each judgement answerable.
    Two items are dropped before it ever gets there:

      * `govhub_intake` — the governance intake form IS this submission. EA
        and three Legal-Tech teams say so outright in the workbook ("intake
        form … already in GovHub"). Asking someone to attach the form they are
        filling in is not a question anyone can answer.
      * `optional` — "Only as needed based on EDOM audit of GOV records" is
        not outstanding until someone says it is.

    Falls back to the verbatim text when a cell produced no parse, so a bank
    row that predates `artifactItems` still gets matched rather than silently
    becoming unmatchable.
    """
    items = q.get("artifactItems") or []
    wanted = [i for i in items if i.get("kind") != "govhub_intake" and not i.get("optional")]
    if not wanted:
        return q["text"]
    return "; ".join(i["label"] for i in wanted)


def _extract_decomposed_answers(
    decomposed: list[tuple[dict, list]],
    documents: list[dict],
) -> list[dict]:
    """Coverage-aware extraction for the questions that have been through the
    offline decomposition pass (app/ai/decompose.py, `qb.requirements_for`).
    Everything else keeps using `ai.extract_prefills` unchanged below — this
    only ever runs for questions that were deliberately given declared parts.

    Reads documents ONE AT A TIME, in upload order, over ONLY the parts still
    missing after the documents already looked at, and MERGES what each one
    contributes: a fact found in document 1 is never re-asked of document 2,
    a part still missing after document 1 is looked for again in document 2,
    and a submitter who uploads three files ends up with one merged answer
    per question instead of three documents competing to overwrite it. A
    part, once found, is never revisited — the first document to state a
    fact wins it, same as a person reading multiple sources would.

    Returns one `make_answer(...)` dict per question that has SOME found
    content (partial or complete) after all documents are read. A question
    nothing was found for produces no answer at all, so it is asked fresh in
    chat exactly like it always was — this never invents a value.
    """
    ai = get_ai_provider()
    reqs_by_qid = {q["questionId"]: reqs for q, reqs in decomposed}
    found_by_qid: dict[str, dict] = {}
    answers: list[dict] = []
    still_open = decomposed
    for d in documents:
        if not still_open:
            break
        round_results = ai.extract_document_coverage(still_open, d.get("text") or "")

        next_open: list[tuple[dict, list]] = []
        for q, reqs in still_open:
            qid = q["questionId"]
            result = round_results.get(qid)
            newly_found = result.found if result else []
            if not newly_found:
                # Nothing new from this document — carry the same open parts
                # forward to the next one rather than dropping the question.
                next_open.append((q, reqs))
                continue

            bucket = found_by_qid.setdefault(qid, {})
            for p in newly_found:
                bucket[p.requirement_id] = p
            all_reqs = reqs_by_qid[qid]
            still_missing = [r for r in all_reqs if r.id not in bucket]
            met_ids = [r.id for r in all_reqs if r.id in bucket]
            value = "; ".join(bucket[rid].value for rid in met_ids if bucket[rid].value)
            notes = {rid: (bucket[rid].evidence or "") for rid in met_ids}
            answers.append(
                make_answer(
                    qid, value, source="doc_extracted",
                    provenance=f"document:{d['filename']}",
                    # Earned through two independent model passes plus a
                    # deterministic shape check (app/ai/doc_extract.py), not
                    # one hopeful call — deliberately higher than the 0.9 the
                    # old bypass rule stamped on everything regardless of
                    # whether it was right. Partial answers score lower on
                    # purpose: real, but not the whole story yet.
                    relevance_score=0.95 if not still_missing else 0.55,
                    coverage=Coverage(met=met_ids, unmet=[r.id for r in still_missing], notes=notes).to_wire(),
                )
            )
            if still_missing:
                next_open.append((q, still_missing))
        still_open = next_open
    return answers


def node_discard_documents(state: GraphState) -> dict:
    """Take an upload back out of the request, and everything it put there.

    Used when a submitter replaces a document — most often one the relevance
    check flagged as not belonging (see app/ai/doc_relevance.py). Removing the
    file while leaving its answers behind would be the worst of both: the
    evidence a reviewer could check disappears, and the values it produced stay
    on the record with a citation pointing at nothing.

    Only MACHINE-derived answers are withdrawn. An answer the submitter typed
    stands on their say-so, not on the document, even if a document is what
    prompted the question — deleting a person's own answer because a file was
    swapped would be destroying work they did.

    Attribution is by structured `documentIds` where the answer carries them,
    and by the filename stamped into `provenance` otherwise, because that is
    the only link `doc_extracted` answers have.
    """
    payload = state.get("pending_input") or {}
    wanted = set(payload.get("documentIds") or [])
    documents = list(state.get("documents") or [])

    doomed = [d for d in documents if d.get("documentId") in wanted]
    if not doomed:
        return {"pending_input": None}

    doomed_ids = {d["documentId"] for d in doomed}
    doomed_names = {d.get("filename") for d in doomed if d.get("filename")}
    kept_names = {
        d.get("filename") for d in documents if d.get("documentId") not in doomed_ids
    }
    # A filename still in use by a surviving upload is not a safe signal, so
    # those answers stay rather than being cut on an ambiguous match.
    unambiguous = doomed_names - kept_names

    def from_doomed(answer: dict) -> bool:
        if answer.get("source") not in PREFILL_SOURCES:
            return False
        ids = set(answer.get("documentIds") or [])
        if ids:
            return bool(ids & doomed_ids) and not (ids - doomed_ids)
        provenance = answer.get("provenance") or ""
        return any(name in provenance for name in unambiguous)

    answers = [a for a in (state.get("answers") or []) if not from_doomed(a)]
    partials = {
        qid: p
        for qid, p in (state.get("doc_partials") or {}).items()
        if p.get("filename") not in unambiguous
    }

    return {
        "answers": answers,
        "documents": [d for d in documents if d.get("documentId") not in doomed_ids],
        "doc_partials": partials,
        "last_captured": [],
        # The artifact sweep is keyed on the document set; clearing it lets the
        # replacement be swept against the outstanding requirements rather than
        # being skipped as "already done".
        "artifact_sweep_key": None,
        "assessment_sweep_key": None,
        "pending_input": None,
    }


def node_match_artifacts(state: GraphState) -> dict:
    """LLM. Do the documents already uploaded satisfy the artifact questions
    the triggered teams are asking?

    Runs on the derived state, so it fires at exactly the right moment: the
    pass where routing has just completed and team questions have appeared,
    and again whenever a new document lands while some are still outstanding.
    Answers it produces are `doc_attached` — a distinct provenance from
    `doc_extracted`, because "this uploaded file IS the requested artifact"
    is a different claim from "this text says the answer is X".
    """
    key = _artifact_sweep_key(state)
    if key is None:
        return {"artifact_sweep_key": state.get("artifact_sweep_key")}

    extracted: list[dict] = []
    partials: dict[str, dict] = dict(state.get("doc_partials") or {})
    team_by_id = {t["teamId"]: t for t in (state.get("routing") or {}).get("triggered") or []}
    requirements = [
        {
            "questionId": q["questionId"],
            "text": _artifact_requirement_text(q),
            "teamNames": [team_by_id[t]["teamName"] for t in q["appliesToTeams"] if t in team_by_id],
        }
        for q in _outstanding_artifacts(state)
    ]
    documents = [
        {
            "documentId": d["documentId"],
            "filename": d["filename"],
            "docType": d.get("docType"),
            "text": d.get("text") or "",
        }
        for d in (state.get("documents") or [])
        if d.get("text")
    ]

    # Hoisted above the match call purely so the whole sweep can be sized
    # before any of it runs — both halves are what the submitter is waiting
    # on, and a stage that announces half its work has a bar that jumps.
    # `_outstanding_assessments` and `_document_key` are pure reads of state.
    document_key = _document_key(state)
    assessments = (
        _outstanding_assessments(state)
        if document_key != state.get("assessment_sweep_key")
        else []
    )
    sid = state["submission_id"]
    progress.start_matching(sid, len(documents), len(requirements) + len(assessments))

    try:
        matches = get_ai_provider().match_artifacts(requirements, documents)
    except Exception:
        matches = []

    # --- assessment questions: fact extraction over the retained text -----
    # This is the half that was missing. `extraction_bank` returns these, but
    # nothing called it after the upload, so a document uploaded during
    # intake never met the team questions that appeared later.
    #
    # Gated on the DOCUMENT key, not the sweep key. The sweep now re-fires when
    # an artifact question is resolved (so a missed match gets a second look);
    # without this guard that would drag a full re-extraction over every
    # outstanding assessment question along with it.
    if assessments and documents:
        ai = get_ai_provider()

        # Split into questions with declared parts (coverage-aware path,
        # below) and everything else (the original path, untouched). Gated
        # on `requirements_for()` rather than on team/OAGC specifically, so
        # this transparently picks up intake or any other governance team's
        # questions the moment their own requirements.json entries exist —
        # no code change needed here to extend past OAGC's 46.
        decomposed: list[tuple[dict, list]] = []
        plain: list[dict] = []
        for q in assessments:
            reqs = qb.requirements_for(q["questionId"])
            if reqs:
                decomposed.append((q, reqs))
            else:
                plain.append(q)

        confident: list[dict] = []
        if decomposed:
            confident.extend(_extract_decomposed_answers(decomposed, documents))

        if plain:
            bank = [qb.to_bank_question(q) for q in plain]
            wanted = {q["questionId"] for q in plain}
            for d in documents:
                try:
                    prefills = ai.extract_prefills(
                        "", d.get("docType") or "", bank,
                        document_text=d.get("text") or "", filename=d["filename"],
                    )
                except Exception:
                    prefills = []
                for p in prefills:
                    if p.get("questionId") not in wanted:
                        continue
                    # Team-question prefills are suggestions in an editable
                    # form, not routing decisions. Preserve every
                    # structurally valid, on-topic extraction and show its
                    # actual relevance/evidence instead of silently hiding
                    # everything below 80%. The 80% gate remains on
                    # intake/routing answers above, where a weak guess could
                    # activate the wrong governance team.
                    if p.get("onTopic") is not False:
                        confident.append(
                            make_answer(
                                p["questionId"], p.get("value"), source="doc_extracted",
                                relevance_score=p.get("relevanceScore"),
                                provenance=p.get("provenance") or f"document:{d['filename']}",
                            )
                        )
                    else:
                        partials[p["questionId"]] = {
                            "value": p.get("value"), "score": p.get("relevanceScore"),
                            "provenance": p.get("provenance"), "filename": d["filename"],
                        }

        # One tick per retained document regardless of which path(s) above
        # touched it — matches the original per-document progress signal
        # exactly, rather than tying it to whichever loop happens to still
        # have work left.
        for _ in documents:
            progress.matching_document_done(sid)
        extracted.extend(confident)

    valid_ids = {r["questionId"] for r in requirements}
    by_doc = {d["documentId"]: d["filename"] for d in documents}
    new_answers = []
    for m in matches:
        if m.get("questionId") not in valid_ids:
            continue
        names = ", ".join(by_doc[d] for d in m.get("documentIds") or [] if d in by_doc)
        provenance = f"document:{names}" if names else "document:(read from your uploads)"
        # A PARTIAL match is recorded, not dropped. "The deck covers this, but
        # the GOV intake form is still missing" is the single most useful thing
        # the matcher produces, and throwing it away because it is not a clean
        # yes leaves the submitter staring at a cold "attach the artifacts"
        # prompt with the answer sitting one function call away. It lands as a
        # `doc_attached` prefill — Accept / Edit / Reject — with what is still
        # needed named in the value and repeated here.
        if m.get("satisfied") == "partial" and m.get("reason"):
            provenance = f"{provenance} — still needed: {m['reason']}"
        elif m.get("reason"):
            provenance = f"{provenance} — {m['reason']}"
        new_answers.append(
            make_answer(
                m["questionId"],
                m["value"],
                source="doc_attached",
                relevance_score=m.get("confidence"),
                provenance=provenance,
                document_ids=m.get("documentIds") or [],
            )
        )

    return {
        "answers": upsert_answers(state.get("answers") or [], extracted + new_answers),
        "last_captured": extracted + new_answers,
        "doc_partials": partials,
        # Recorded even when nothing matched: a sweep that found nothing is
        # still a sweep, and repeating it every route pass would burn a model
        # call per keystroke for the same negative answer.
        "artifact_sweep_key": key,
        # Only advanced when the assessment half actually ran, so a document
        # arriving later still gets extracted against everything outstanding.
        "assessment_sweep_key": document_key if assessments else state.get("assessment_sweep_key"),
    }


def node_seal(state: GraphState) -> dict:
    """HUMAN gate. Sealing does not dispatch — dispatch is a separate,
    idempotent step, so the SLA clocks start when the submitter says so."""
    return {"sealed_at": state.get("sealed_at") or _now_iso(), "pending_input": None}


def _ticket_id(submission_id: str, dispatched_at: str) -> str:
    """A human-quotable governance ticket, e.g. GOV-2026-4F9C2A.

    Derived deterministically from the submission id rather than drawn from a
    counter or a fresh uuid4: the same submission always yields the same
    ticket, so a retried dispatch cannot mint a second identifier even if the
    idempotency guard above were ever bypassed. A counter would need its own
    persistence and locking to make the same promise.
    """
    year = (dispatched_at or "")[:4] or "0000"
    suffix = uuid.uuid5(uuid.NAMESPACE_URL, f"govhub:ticket:{submission_id}").hex[:6].upper()
    return f"GOV-{year}-{suffix}"


def node_dispatch(state: GraphState) -> dict:
    """RULE. Fires once for every triggered team together: one ticket, one
    timestamp, one record per team, all from a single instant so every SLA
    clock starts at the same moment. Idempotent by construction — the graph
    passes through here exactly once and then ends."""
    if state.get("ticket_id"):
        return {"pending_input": None}

    dispatched_at = _now_iso()
    triggered = (state.get("routing") or {}).get("triggered") or []
    return {
        "ticket_id": _ticket_id(state["submission_id"], dispatched_at),
        "dispatched_at": dispatched_at,
        "team_records": [
            {
                "teamId": t["teamId"],
                "recordId": str(uuid.uuid4()),
                "status": "in_review",
                "slaStartAt": dispatched_at,
            }
            for t in triggered
        ],
        "pending_input": None,
    }


# ---------------------------------------------------------------------------
# Edges
# ---------------------------------------------------------------------------


def _after_route(state: GraphState) -> str:
    if state.get("phase") == DISPATCHED:
        return END
    # Between deriving state and asking the human, take one look at whether
    # the documents already on file answer any of the outstanding artifact
    # questions. Guarded by a sweep key so this fires only when the (docs ×
    # questions) pair actually changed — otherwise every resume would pay for
    # the same model call. `match_artifacts` returns to `route`, which then
    # falls through to `await_input` because the key now matches.
    key = _artifact_sweep_key(state)
    if key is not None and key != state.get("artifact_sweep_key"):
        return "match_artifacts"
    return "await_input"


_KIND_TO_NODE = {
    "answer": "record_answer",
    # A form block of reference fields, saved together. Same node: one round
    # trip instead of one per field is the whole point.
    "answers": "record_answer",
    # Accepting prefills already on record — no re-scoring, no model call.
    "confirm": "confirm_answers",
    # SUB-14 — answers brought over from an earlier submission. Its own node
    # rather than reusing "answers": those are recorded as typed, and a value
    # the submitter gave to a DIFFERENT request has not been typed here.
    "carry_forward": "carry_forward",
    "chat": "chat_turn",
    "documents": "ingest_documents",
    "discard_documents": "discard_documents",
    "seal": "seal",
    "dispatch": "dispatch",
}


def _after_input(state: GraphState) -> str:
    kind = (state.get("pending_input") or {}).get("kind")
    node = _KIND_TO_NODE.get(kind)
    if node is None:
        raise ValueError(f"Unknown resume payload kind: {kind!r}")
    return node


def build_graph():
    graph = StateGraph(GraphState)
    graph.add_node("route", node_route)
    graph.add_node("await_input", node_await_input)
    graph.add_node("record_answer", node_record_answer)
    graph.add_node("confirm_answers", node_confirm_answers)
    graph.add_node("carry_forward", node_carry_forward)
    graph.add_node("chat_turn", node_chat_turn)
    graph.add_node("ingest_documents", node_ingest_documents)
    graph.add_node("discard_documents", node_discard_documents)
    graph.add_node("match_artifacts", node_match_artifacts)
    graph.add_node("seal", node_seal)
    graph.add_node("dispatch", node_dispatch)

    graph.add_edge(START, "route")
    graph.add_conditional_edges(
        "route",
        _after_route,
        {"await_input": "await_input", "match_artifacts": "match_artifacts", END: END},
    )
    graph.add_edge("match_artifacts", "route")
    graph.add_conditional_edges("await_input", _after_input, dict(zip(_KIND_TO_NODE.values(), _KIND_TO_NODE.values())))
    for node in _KIND_TO_NODE.values():
        graph.add_edge(node, "route")
    return graph


# ---------------------------------------------------------------------------
# Compiled app + checkpointer
# ---------------------------------------------------------------------------

_conn = None
_app = None


def _connection():
    """The checkpointer's own connection, held open for the process.

    SQLite gets a file; Postgres gets a connection to the same server the
    record store uses. Either way this stays a SEPARATE connection from
    SQLAlchemy's pool: the checkpointer is written to mid-node by LangGraph,
    inside work that a request's ORM session may still roll back, and sharing
    a transaction between the two would let a rolled-back request take the
    graph's position with it.
    """
    global _conn
    if _conn is None:
        if config.is_postgres():
            from psycopg import Connection

            # autocommit is required by langgraph's PostgresSaver: it manages
            # its own transaction boundaries per checkpoint write.
            _conn = Connection.connect(config.PSYCOPG_URL, autocommit=True)
        else:
            path = Path(config.GRAPH_DB_PATH)
            path.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(path), check_same_thread=False)
    return _conn


def _checkpointer():
    if config.is_postgres():
        from langgraph.checkpoint.postgres import PostgresSaver

        saver = PostgresSaver(_connection())
        # Creates the checkpointer's own tables if absent. Idempotent, and the
        # only place they are created — they are deliberately NOT part of the
        # record schema's metadata.
        saver.setup()
        return saver
    return SqliteSaver(_connection())


def build_graph_app():
    """A freshly compiled app over the SAME checkpointer. Building a
    second one and resuming a thread through it is exactly the "process
    restarted" case, which is why this is public."""
    return build_graph().compile(checkpointer=_checkpointer())


def get_graph_app():
    global _app
    if _app is None:
        _app = build_graph_app()
    return _app


def reset_graph_app() -> None:
    """Drop the cached compiled app AND close its connection, so the next
    call rebuilds both from disk. Nothing about a live submission may live in
    this process's memory — this is the lever that proves it."""
    global _app, _conn
    _app = None
    if _conn is not None:
        _conn.close()
        _conn = None
