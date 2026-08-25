"""
The graph's state shape, and the pure derivation that turns it into the wire
`AgentState`.

The design rule this file exists to enforce: **the graph state IS the API
response**. Every state-changing endpoint returns `AgentState`, and
`AgentState` is a straight read of the checkpointed graph state — no second
computation path, no service-layer re-derivation, and therefore no way for
"what the graph thinks" and "what the client sees" to drift apart.

Everything routing-related is recomputed from `answers` alone by
`derive()`, which the `route` node calls after every mutation. That keeps
`answers` (plus the four lifecycle facts: sealed / ticket / dispatch time /
documents) the ONLY state that is genuinely stored; phase, current question,
routing, skips, progress and team questions are all functions of it.
"""
from __future__ import annotations

from typing import Any, Optional, TypedDict

from govhub.engine import carryover
from govhub.engine import question_bank as qb
from govhub.engine import routing_engine as engine

# Phases, exactly as they appear on the wire.
# An answer the machine proposed and a human has not yet accepted. Lives
# here rather than in submission_graph because `derive` needs it and the
# import only runs one way (submission_graph -> state). Mirrors `isPrefill`
# in frontend/src/api/types.ts; the two must agree on what still awaits
# confirmation, since one decides the phase and the other decides whether a
# row is rendered with an accept/reject gate.
PREFILL_SOURCES = frozenset({"doc_extracted", "ai_inferred", "cascaded", "doc_attached"})

INTAKE = "INTAKE"
# PRD phase 4, the gate that was missing. "Nothing counts unconfirmed" —
# see docs/PRD.md §"Gate — Confirm pre-fills" and the acceptance criterion
# "none of it counts toward the record until I confirm it".
#
# It exists because of the most useful path through this product: upload a
# charter, extraction answers eight intake questions, routing resolves all 23
# teams, and the submitter lands in team questions having confirmed NOTHING.
# Thirteen governance teams were engaged on the strength of a model reading a
# deck. The gate makes that a human decision, which is what the whole
# provenance/relevance apparatus is for.
CONFIRM_INTAKE = "CONFIRM_INTAKE"
TEAM_QUESTIONS = "TEAM_QUESTIONS"
SEAL = "SEAL"
DISPATCHED = "DISPATCHED"


class GraphState(TypedDict, total=False):
    """Checkpointed per submission (thread_id = submissionId).

    Stored facts: submission_id, answers, documents, sealed_at, ticket_id,
    dispatched_at, team_records. Everything else below is derived by
    `derive()` and re-written on every pass through the `route` node — kept
    in state (rather than computed at read time) so a checkpoint is a
    complete, self-describing snapshot of what the submitter was looking at.
    """

    submission_id: str
    answers: list[dict]
    documents: list[dict]
    # The last name this request gave ITSELF from its documents. Declared as a
    # real channel because LangGraph silently drops any key that is not one —
    # and without it the service cannot tell an auto-generated name from one a
    # person typed, so every upload after the first would treat its own earlier
    # name as a human's and never refresh it.
    auto_title: Optional[str]

    # Lifecycle facts
    sealed_at: Optional[str]
    ticket_id: Optional[str]
    dispatched_at: Optional[str]
    team_records: list[dict]

    # Derived (route node)
    phase: str
    current_question: Optional[dict]
    routing: dict
    skipped: list[dict]
    progress: dict
    team_questions: list[dict]

    # Conversation memory. Stored, not derived: the interview graph is
    # stateless between turns, so a per-question probe cap or a digression
    # count held inside it would reset on every message and bound nothing.
    # Living here means they survive a reload the same as an answer does.
    probed_question_ids: list[str]
    digressions: int

    # questionId -> how many times the assistant has now tried to explain that
    # specific question. Drives the clarify ladder: rephrase, then a worked
    # example, then either a drafted answer or a narrowing question. Held apart
    # from `digressions` on purpose — being stuck on a question is engagement,
    # drifting off it is not, and neither may spend the other's budget.
    clarify_rounds: dict

    # questionId -> {requirementId: [raw attempt, raw attempt, ...]} for a
    # decomposed question's still-outstanding parts (see app/coverage.py).
    # What `should_keep_asking` (app/ai/team_interview_graph.py) actually
    # reasons over — the real pattern of what the submitter has tried,
    # across turns. Deliberately NOT stored on the Answer/coverage record
    # itself: an attempt that satisfied nothing yet is not an answer of any
    # kind, and a turn that recorded one anyway (even with an empty value)
    # showed up in the chat transcript as a phantom "Not answered yet" turn.
    # This is pure conversational bookkeeping, same shape and same reason as
    # `clarify_rounds` just above.
    attempt_history: dict

    # Identity of the last (documents x outstanding artifact questions) pair
    # swept by `match_artifacts`. Stored so the sweep runs once per genuine
    # change instead of once per resume. See _artifact_sweep_key.
    artifact_sweep_key: Optional[str]

    # The document set the assessment half of that sweep last ran over. Kept
    # apart from `artifact_sweep_key` so resolving an artifact question can
    # re-trigger the matcher without dragging a full re-extraction over every
    # outstanding assessment question with it.
    assessment_sweep_key: Optional[str]

    # questionId -> what a document said about it that fell BELOW the 0.8
    # confidence line. Not an answer: material for a pointed follow-up, so
    # the submitter is asked "the deck says X — is that the whole picture?"
    # rather than the question cold.
    doc_partials: dict

    # Last-turn outputs, surfaced by the endpoint that caused them
    last_reply: str
    last_captured: list[dict]

    # An answer the assistant PROPOSED on the last turn, for the submitter to
    # edit or send. Never an answer of record — it becomes one only when they
    # press send, and then with its own source so the file shows they agreed to
    # it rather than wrote it. Cleared by any turn that does not produce one,
    # so a card can never outlive the question it belongs to.
    last_draft: Optional[dict]

    # The resume payload currently being processed (set by `await_input`)
    pending_input: Optional[dict]


def answers_map(state: GraphState) -> dict[str, Any]:
    """{questionId: value} — the `answers` argument every routing_engine
    function takes."""
    return {a["questionId"]: a["value"] for a in state.get("answers") or []}


#: Sources that mean "the submitter dealt with this and the answer is empty".
#: Distinct from a blank value, which means nobody has answered yet.
DELIBERATE_BLANK_SOURCES = ("not_applicable", "not_available", "skipped_by_user")


def settled_blank_ids(state: GraphState) -> set[str]:
    """Questions whose answer of record is a deliberate blank.

    `answers_map` flattens each answer to its VALUE, and all three of these
    carry None — indistinguishable there from never having been asked. The
    routing engine needs the difference or it re-serves a question the
    submitter has already marked not applicable, forever.
    """
    return {
        a["questionId"]
        for a in state.get("answers") or []
        if a.get("source") in DELIBERATE_BLANK_SOURCES
    }


def find_answer(state: GraphState, question_id: str) -> Optional[dict]:
    for a in state.get("answers") or []:
        if a["questionId"] == question_id:
            return a
    return None


def needs_more(answer: Optional[dict]) -> bool:
    """True when this question is still worth asking about — no answer at
    all, OR a real one that a declared part (see app/coverage.py) is still
    missing from.

    THE BUG THIS EXISTS TO FIX: every "is this outstanding" check in this
    file and in submission_graph.py used to be `existingAnswer is None` /
    `questionId not in amap` — true the instant ANY value lands, coverage or
    not. The moment a chat turn recorded a genuinely partial answer (met one
    of two declared parts), that single non-null value made the question
    look completely finished everywhere else: `pending_bank()` dropped it
    from the very next chat turn's bank, so the follow-up the assistant had
    just promised ("could you also tell me...") could never actually be
    asked — the graph had already silently moved on to a different
    question entirely. A partial answer is real progress, not completion;
    every caller that decides "does this still need asking" must go through
    here so that distinction can never be dropped again in one call site
    while getting fixed in another.
    """
    if answer is None:
        return True
    coverage = answer.get("coverage") or {}
    # `givenUp` is per-PART, not per-question: an AI judgment call
    # (`should_keep_asking`, app/coverage.py) that continuing to press for
    # THAT specific fact is unproductive — the submitter has shown, over
    # real attempts, that they cannot or will not provide it. `unmet` stays
    # honest for the reviewer either way; only the ids ALSO in `givenUp` stop
    # being actively pursued. A part nobody has given up on yet still needs
    # asking even if a sibling part on the same question has been.
    still_pursuing = set(coverage.get("unmet") or []) - set(coverage.get("givenUp") or [])
    return bool(still_pursuing)


def upsert_answers(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """Replace-in-place by questionId, preserving first-answered order. A
    question has exactly one answer of record; re-answering overwrites it
    rather than accumulating duplicates."""
    out = [dict(a) for a in existing or []]
    index = {a["questionId"]: i for i, a in enumerate(out)}
    for ans in incoming:
        qid = ans["questionId"]
        if qid in index:
            out[index[qid]] = dict(ans)
        else:
            index[qid] = len(out)
            out.append(dict(ans))
    return out


# The submitter deliberately passed on a question. Its own source, because it
# is not `not_applicable` (which asserts the row does not apply to this
# request) and not an unanswered gap (which means nobody has been asked yet).
# A reviewer needs to be able to tell those three apart.
SKIPPED_BY_USER = "skipped_by_user"

# The submitter answered the question, but the requested information is not
# available to them. This is deliberately not a skip: it is a visible answer
# of record and the question/answer pair remains part of the conversation.
NOT_AVAILABLE = "not_available"


def make_answer(
    question_id: str,
    value: Any,
    source: str,
    relevance_score: Optional[float] = None,
    provenance: Optional[str] = None,
    document_ids: Optional[list[str]] = None,
    coverage: Optional[dict] = None,
) -> dict:
    answer = {
        "questionId": question_id,
        "text": qb.question_text(question_id),
        "value": value,
        "source": source,
        "relevanceScore": relevance_score,
        "provenance": provenance,
        # Structured, unlike `provenance` — which is prose a UI can only
        # regex at, and which breaks on any filename containing the em-dash
        # separator. An artifact answer needs a real link back to the file so
        # a reviewer can open what was actually supplied.
        "documentIds": list(document_ids or []),
    }
    # Which of the question's declared PARTS this answer actually covers —
    # see app/coverage.py for what a part is and why an answer needs to say.
    # {"met": [requirementId, ...], "unmet": [requirementId, ...],
    #  "notes": {requirementId: "short clause naming what's still missing"}}.
    #
    # Absent (None) for the large majority of questions that have no declared
    # requirements yet — every existing caller of make_answer is unaffected,
    # and `existingAnswer is None` still means exactly what it always has.
    # Present and non-empty `unmet` is what turns "answered" into "answered,
    # but still needs X" instead of hiding a partial answer as either done or
    # not started.
    if coverage is not None:
        answer["coverage"] = coverage
    return answer


# ---------------------------------------------------------------------------
# Derivation
# ---------------------------------------------------------------------------


def _team_status_triggered(s: engine.TeamStatus, counts: Optional[dict] = None) -> dict:
    c = (counts or {}).get(s.team_id) or {}
    return {
        "teamId": s.team_id,
        "teamName": s.team_name,
        "engagement": s.engagement,
        "riskTier": s.risk_tier,
        "slaHours": s.sla_hours,
        "matchedRuleIds": list(s.matched_rule_ids),
        "sourceTexts": list(s.source_texts),
        # See qb.team_question_counts. `catalog` is the number that stops a
        # submitter concluding questions were dropped when a 56-question team
        # shows one row.
        "questionCounts": {
            "catalog": int(c.get("catalog", 0)),
            "relevant": int(c.get("relevant", 0)),
            "answered": int(c.get("answered", 0)),
        },
    }


def unanswered_team_questions(state: GraphState) -> list[dict]:
    return [q for q in state.get("team_questions") or [] if needs_more(q["existingAnswer"])]


def _prune_inapplicable(answers: list[dict], amap: dict) -> list[dict]:
    """Drop intake answers whose question no longer applies.

    Answers are revisable, so a submitter can change `request_type` after
    answering questions that only existed because of the old one. Those
    answers must not survive into the sealed package — a reviewer seeing
    "Will PHI be collected? Yes" on a vendor renewal that never asked the
    question is worse than not seeing it at all.

    Only `askWhen`-gated intake questions can become inapplicable this way;
    ungated ones and team questions are handled by the caller.
    """
    by_id = {q["questionId"]: q for q in qb.intake_bank()}
    kept = []
    for a in answers:
        question = by_id.get(a["questionId"])
        if question is not None and not engine.question_is_askable(question, amap):
            continue
        kept.append(a)
    return kept


def _apply_carryover(answers: list[dict], team_question_ids: set[str]) -> list[dict]:
    """Fill every team question an answer already on record also answers.

    Lives in `derive` — a RULE step, no model — rather than in the node that
    captured the answer, because this is the only place that knows the team
    question set, and because recomputing it from scratch on every pass is
    what keeps it honest: revise the intake answer and every prefill it
    produced is re-derived, not left stale next to the fact that contradicts
    it.

    Two things are never touched. An answer the submitter typed or edited (any
    source other than `cascaded`) is theirs, so it is neither overwritten nor
    used as a source. And a carried answer that no longer follows from the
    given answers is DROPPED rather than left behind — a prefill outliving its
    origin is exactly the stale-record problem this flow exists to avoid.
    """
    by_id = {a["questionId"]: a for a in answers}
    fillable = {
        qid
        for qid in team_question_ids
        if qid not in by_id or by_id[qid].get("source") == carryover.CASCADED
    }
    proposals = carryover.proposals(answers, fillable) if fillable else []
    filled = {p.question_id for p in proposals}

    kept = [
        a
        for a in answers
        if not (
            a.get("source") == carryover.CASCADED
            and a["questionId"] in team_question_ids
            and a["questionId"] not in filled
        )
    ]
    if not proposals:
        return kept
    return upsert_answers(
        kept,
        [
            make_answer(
                p.question_id,
                p.value,
                source=carryover.CASCADED,
                relevance_score=p.relevance_score,
                provenance=p.provenance,
            )
            for p in proposals
        ],
    )


def derive(state: GraphState) -> dict:
    """Recompute every derived field from `answers` + the lifecycle facts.
    Pure: same state in, same fields out. Called by the `route` node.

    Also returns `answers`, because this is where the answer set is made
    consistent with the questions actually being asked: a revision can
    invalidate an answer (`_prune_inapplicable`, and the `valid_ids` filter),
    and an answer already given can fill a team question that re-asks it
    (`_apply_carryover`). All three run before anything is rendered, so
    routing, phase and every question list see the settled set.
    """
    teams = qb.teams()
    bank = qb.intake_bank()

    answers = _prune_inapplicable(list(state.get("answers") or []), answers_map(state))
    state = {**state, "answers": answers}
    amap = answers_map(state)

    # Deliberate blanks go in with the answers: a "not applicable" on a trigger
    # question is a settled answer, and routing has to read it as one or the
    # team it belongs to stays PENDING forever.
    progress = engine.routing_progress(teams, amap, settled_blank_ids(state))
    routing_complete = progress["complete"]
    triggered_ids = [s.team_id for s in progress["triggered"]]

    # Team questions only exist once routing is settled — before that the
    # triggered set can still grow, and asking a team's artifact question for
    # a team that might yet be ruled out is exactly the waste this flow avoids.
    team_questions = (
        qb.team_questions_for(triggered_ids, amap.get("request_type"), amap)
        if routing_complete
        else []
    )

    if routing_complete:
        # A revision can change which teams trigger, and therefore which
        # artifact questions apply. Drop answers to team questions that are no
        # longer asked. Guarded on `complete` so a transient re-opening of
        # routing mid-revision never discards team answers that are about to
        # become valid again.
        valid_ids = {q["questionId"] for q in bank} | {q["questionId"] for q in team_questions}
        answers = [a for a in answers if a["questionId"] in valid_ids]
        if team_questions:
            answers = _apply_carryover(answers, {q["questionId"] for q in team_questions})
        state = {**state, "answers": answers}
        amap = answers_map(state)

    # Counted AFTER carry-over, so a team whose questions were answered by the
    # intake round reads as answered instead of as work still to do. Blanks are
    # excluded: rejecting a pre-fill writes one, and it means "ask me", not
    # "done".
    answered_ids = {qid for qid, value in amap.items() if not engine.is_blank(value)}
    team_counts = qb.team_question_counts(
        triggered_ids, amap.get("request_type"), answered_ids, amap
    )
    routing = {
        "triggered": [_team_status_triggered(s, team_counts) for s in progress["triggered"]],
        "ruledOut": [{"teamId": s.team_id, "teamName": s.team_name} for s in progress["ruledOut"]],
        "undecided": [
            {"teamId": s.team_id, "teamName": s.team_name, "pendingFields": list(s.pending_fields)}
            for s in progress["undecided"]
        ],
        "complete": routing_complete,
    }

    skipped = [
        {"questionId": q["questionId"], "text": q["text"], "skipReason": q["skipReason"]}
        for q in engine.skipped_questions(bank, teams, amap)
    ]

    pending_intake = engine.pending_questions(bank, teams, amap, settled_blank_ids(state))

    rendered_team_questions = []
    for q in team_questions:
        existing = find_answer(state, q["questionId"])
        # Rejecting a pre-fill ("don't guess — ask me") stores a blank against
        # the question. Reporting that as an answer of record would retire the
        # question the submitter just asked to be asked, and ship an empty
        # field to the reviewing team.
        #
        # `not_applicable` is the one blank that IS an answer, and is exempt.
        # A submitter saying "this row does not apply to my request" has
        # settled the question deliberately; treating that as a rejection put
        # the question straight back on screen, so the interview sat on it
        # forever with the answer visibly recorded next to it.
        #
        # `skipped_by_user` is exempt for the same reason and no other: "I'm
        # passing on this" is also a deliberate act. It differs from
        # not_applicable in what it CLAIMS — nothing about the request, only
        # about the submitter — which is why it is a separate source rather
        # than reusing that one.
        if (
            existing is not None
            and existing.get("source") not in ("not_applicable", SKIPPED_BY_USER)
            and engine.is_blank(existing["value"])
        ):
            existing = None
        rendered_team_questions.append(
            {
                "questionId": q["questionId"],
                "text": q["text"],
                "type": q.get("type", "text"),
                "required": bool(q.get("required", True)),
                "options": list(q.get("options") or []),
                "appliesToTeams": list(q["appliesToTeams"]),
                # "artifact" = attach this document; "question" = a real
                # assessment question; "field" = a reference value that
                # belongs in a form block, not a conversational turn;
                # "conditional" = a gated follow-up. They route to different
                # agents and must never be confused: handing an assessment
                # question to the artifact matcher produced "deck attached but
                # lacks specifics" as the answer to "What guardrails exist?".
                "kind": q.get("kind", "artifact"),
                # Which form block a `field` belongs to — "Business Owner",
                # "Information Security Contact". Null for everything else.
                "group": q.get("group"),
                "helpText": q.get("helpText"),
                # A suggested answer for a value the submitter cannot have
                # yet. The GOV Number is why: the hub assigns it, so a
                # required field asking for it up front had submitters
                # inventing one or stalling on an otherwise finished form.
                "defaultValue": q.get("defaultValue"),
                "editorialNote": q.get("editorialNote"),
                # The question rewritten so a person can read it, without
                # changing what it asks. Sits BESIDE `text` above and never
                # replaces it: the rewrite is the readable surface, `text`
                # stays the literal governance-sheet wording the ⓘ reveals and
                # the sealed answer is stamped with. A rewrite that drifted
                # ("outside the continental US" becoming "abroad") would have
                # a submitter answering an easier question than the one their
                # reviewing team actually asked, and nothing downstream would
                # catch it — keeping both on the wire means the real ask is
                # always one click away instead of gone.
                "conversationalText": q.get("conversationalText"),
                "existingAnswer": existing,
            }
        )
    # Highest fan-out first: a question eight teams are all asking, in eight
    # different wordings, is worth answering before one that clears a single
    # team, because answering it cascades to the other seven. Ties keep the
    # team-file order so a submitter still moves through a team's questions
    # together rather than pinballing between sections.
    #
    # Sorted on the RENDERED list, not just the outstanding slice, so the
    # order the client is shown and the order the engine asks in are the same
    # list. Sorting only the slice made `currentQuestion` the highest-fanout
    # question while `teamQuestions[0]` stayed in file order — two different
    # answers to "what is next".
    rendered_team_questions.sort(key=lambda q: -qb.cluster_fanout(q["questionId"]))
    outstanding_team = [q for q in rendered_team_questions if needs_more(q["existingAnswer"])]

    # Intake answers the machine proposed and no human has stood behind yet.
    # Scoped to the INTAKE bank on purpose: these are the answers that decided
    # the routing, so they are the ones a submitter must own before thirteen
    # teams are engaged on them. Unconfirmed TEAM answers are a different
    # thing — they gate nothing, and are accepted in the round-two column at
    # whatever pace suits.
    bank_ids = {q["questionId"] for q in bank}
    unconfirmed_intake = [
        a
        for a in answers
        if a["questionId"] in bank_ids and a["source"] in PREFILL_SOURCES
    ]

    # Phase is a strict function of progress, never a stored flag.
    if state.get("ticket_id"):
        phase = DISPATCHED
        current = None
    elif not routing["complete"] or pending_intake:
        # `pending_intake` covers two different reasons a question is still
        # owed: routing itself is unresolved, or an `alwaysAsk` question
        # (LOB.1a/LOB.1b — Task Force Lead assignment, not team routing) is
        # still unanswered. Routing alone used to gate this because every
        # round1 question existed FOR routing, so the two were the same set;
        # they no longer are, and gating on routing completeness alone would
        # let intake declare itself done with alwaysAsk questions still blank.
        phase = INTAKE
        nxt = engine.next_question(bank, teams, amap, settled_blank_ids(state))
        current = qb.render_question(nxt) if nxt else None
    elif unconfirmed_intake:
        # Routing has resolved, but off answers the submitter never stood
        # behind. No question is "current": the whole SET is what needs a
        # decision, and asking them one at a time would be re-running the
        # interview a document already answered. The client renders the
        # accept / edit / reject gate over all of them at once.
        #
        # Rejecting one blanks it, which re-opens routing, which drops the
        # phase back to INTAKE and asks that question directly — the gate is
        # genuinely load-bearing, not a speed bump.
        phase = CONFIRM_INTAKE
        current = None
    elif outstanding_team:
        phase = TEAM_QUESTIONS
        by_id = {q["questionId"]: q for q in team_questions}
        current = qb.render_question(by_id[outstanding_team[0]["questionId"]])
    else:
        phase = SEAL
        current = None

    # Both banks are summed because BOTH can be non-empty at once: routing
    # settles as soon as no answer can change a team's status, while intake
    # keeps asking the questions no rule reads (funding, requestor info) and
    # the `alwaysAsk` rows. The phase branch above says exactly that — `not
    # routing["complete"] or pending_intake`.
    #
    # This comment used to claim pending_intake could only be non-empty while
    # routing was incomplete. It was true when every round-one question
    # existed for routing, and stopped being true when the bank grew ones
    # that do not. `pending_bank()` was left resting on the same stale
    # assumption and fed the chat an empty question bank in that window.
    remaining = len(pending_intake) + len(outstanding_team)

    return {
        "answers": answers,
        "phase": phase,
        "current_question": current,
        "routing": routing,
        "skipped": skipped,
        "team_questions": rendered_team_questions,
        "progress": {
            "asked": len(answers),
            "remaining": remaining,
            "skipped": len(skipped),
            "teamsDecided": len(routing["triggered"]) + len(routing["ruledOut"]),
            "teamsTotal": len(teams),
        },
    }


def to_agent_state(state: GraphState) -> dict:
    """The wire `AgentState`. A projection, not a computation — every field
    is read straight out of the checkpointed graph state."""
    return {
        "phase": state.get("phase", INTAKE),
        "currentQuestion": state.get("current_question"),
        "answers": list(state.get("answers") or []),
        "routing": state.get("routing")
        or {"triggered": [], "ruledOut": [], "undecided": [], "complete": False},
        "skipped": list(state.get("skipped") or []),
        "progress": state.get("progress")
        or {"asked": 0, "remaining": 0, "skipped": 0, "teamsDecided": 0, "teamsTotal": len(qb.teams())},
        "teamQuestions": list(state.get("team_questions") or []),
        # Projected WITHOUT `text`: the retained excerpt exists so the graph
        # can re-reason over uploads, not to be shipped to a browser on every
        # poll. The client needs identity and status, never the body.
        "documents": [
            {k: v for k, v in d.items() if k != "text"} for d in (state.get("documents") or [])
        ],
        "ticketId": state.get("ticket_id"),
    }


def extraction_bank(state: GraphState) -> list:
    """The questions document FACT-extraction may target.

    While routing is open: the pending intake bank.

    Once routing settles: the outstanding team ASSESSMENT questions. These
    are real questions with real answers ("Is PHI encrypted at rest?", "Who
    is the business owner?") and a solution deck frequently answers dozens of
    them — which is the whole point of uploading it.

    ARTIFACT questions are still excluded, and that exclusion is the reason
    this function exists. They ask "do you have this document?", so pointing
    fact-extraction at one produces the requirement echoed back as its own
    answer — observed live: `"Solution Summary PPT (Data Flow Diagram), APM
    Number"` recorded as the ANSWER to the question asking for exactly that,
    then scored 0.0 by the prose judge. Those belong to `match_artifacts`;
    see app/ai/artifact_graph.py on why the two need different agents.
    """
    if not (state.get("routing") or {}).get("complete"):
        # NOT `pending_bank`. That answers "what may we ask a PERSON now", so a
        # follow-up whose parent is unanswered is withheld — right for a
        # conversation, wrong for a document, which can answer a parent and its
        # child in one sentence. Extraction runs once with the bank fixed before
        # anything is read, so sharing the interview's list meant 22 questions
        # were never looked for at all. See engine.extractable_questions, and
        # the prune in node_ingest_documents that keeps this safe.
        amap = answers_map(state)
        # `locked` = answers a person gave. A document may re-answer anything a
        # DOCUMENT answered (the best evidence should win, not the first file
        # read) but must never overwrite a human.
        locked = {
            a["questionId"]
            for a in state.get("answers") or []
            if a.get("source") not in PREFILL_SOURCES
        }
        return [
            qb.to_bank_question(q)
            for q in engine.extractable_questions(
                qb.intake_bank(), amap, settled_blank_ids(state), locked
            )
        ]
    amap = answers_map(state)
    return [
        qb.to_bank_question(q)
        for q in state.get("team_questions") or []
        if q["questionId"] not in amap and q.get("kind", "artifact") != "artifact"
    ]


def pending_bank(state: GraphState) -> list:
    """Every question still worth asking right now, as `BankQuestion`s — the
    bank handed to `interview_turn` (chat) and `extract_prefills` (documents).

    Deliberately the SAME bank for both: a document and a chat message are
    two ways of supplying the same missing facts, so they get scored against
    the same set. While the interview is still on intake that's the engine's
    live pending intake list; once intake is genuinely done it's the
    outstanding team questions.

    "Still on intake" is `not routing.complete OR intake questions remain` —
    deliberately the SAME condition `derive()` uses to decide `phase ==
    INTAKE`, because the two must never disagree about which set is live.

    This used to branch on `routing.complete` alone, from when the two were
    the same thing: every round-one question existed FOR routing, so routing
    settling meant intake was over. That stopped being true once the bank
    grew questions no rule reads (requestor info, funding, business
    capability) and `alwaysAsk` rows. `derive()` was updated for it; this was
    not — so in the window where routing has settled but intake questions are
    still being asked, the bank went to the TEAM list, which by then is
    usually fully answered. That handed the chat model an EMPTY bank, and
    `AIProvider.intake_interview_turn` short-circuits an empty bank to
    `reply: ""`. The submitter typed an answer and got total silence back,
    with the same question asked again underneath it.
    """
    routing_complete = bool((state.get("routing") or {}).get("complete"))
    amap = answers_map(state)
    intake_pending = engine.pending_questions(
        qb.intake_bank(), qb.teams(), amap, settled_blank_ids(state)
    )
    if not routing_complete or intake_pending:
        return [qb.to_bank_question(q) for q in intake_pending]
    # `existingAnswer` is already on each rendered question (derive() put it
    # there) — reusing it instead of re-deriving from `amap` is what lets
    # `needs_more` see a partial answer's `coverage`, which a value-only
    # `{questionId: value}` map cannot represent at all.
    return [
        qb.to_bank_question(q)
        for q in state.get("team_questions") or []
        if needs_more(q["existingAnswer"])
    ]
