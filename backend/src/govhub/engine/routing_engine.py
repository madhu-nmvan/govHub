"""
The routing completeness engine — the deterministic core of the "smart"
interview. Pure functions, no DB, no AI, no I/O.

The idea, and why it matters:

A naive intake form asks all N questions, then routes. This engine instead
treats routing as a constraint-satisfaction problem over PARTIAL knowledge,
which lets it answer three questions a naive form cannot:

  1. "Which teams are already decided?"  -- a team is TRIGGERED the moment
     any one of its rules has all conditions known-true, and RULED_OUT the
     moment every one of its rules has at least one condition known-false.
  2. "Can this question still change the outcome?" -- a question is RELEVANT
     only if some team is still UNKNOWN and that team has a rule whose
     pending conditions include this question's field. Everything else is
     dead weight and is never asked.
  3. "Are we done?" -- routing is COMPLETE when zero teams are UNKNOWN. At
     that instant the interview can stop, with a proof that no further
     answer could add or remove a team.

That last point is the safety property: stopping early is normally where an
intake tool risks missing a governance team. Here it is only ever done when
the remaining questions are provably incapable of changing the team set --
so "faster" and "no missed team" are not in tension, they are the same
computation.

Rule shape (see app/seed/teams.json, all transcribed from the source
workbook's per-team tabs):

    {"ruleId": str, "engagement": "approver"|"informed", "riskTier": str,
     "slaHours": int, "allOf": [ {field, op, value}, ... ], "sourceText": str}

A rule fires only when EVERY condition in `allOf` holds (conjunction). A team
fires when ANY of its rules fires (disjunction). Highest risk tier across
firing rules wins, and `engagement` escalates approver-over-informed.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Any, Optional

# Three-valued logic. UNKNOWN means "not enough information yet", and is
# deliberately distinct from False -- collapsing the two is exactly how an
# intake tool silently drops a governance team.
TRUE, FALSE, UNKNOWN = True, False, None

TRIGGERED, RULED_OUT, PENDING = "TRIGGERED", "RULED_OUT", "PENDING"

_TIER_RANK = {"LOW": 0, "MED": 1, "HIGH": 2}
_ENGAGEMENT_RANK = {"informed": 0, "approver": 1}

# A question is only considered answered for routing purposes if its value is
# a real submitted value. Explicitly-skipped/unknown answers stay UNKNOWN so a
# team never gets ruled out by a non-answer.
_UNANSWERED = (None, "", [])


def is_blank(value: Any) -> bool:
    """A stored value that carries no answer.

    Rejecting a pre-fill writes one of these — the submitter's way of saying
    "don't guess, ask me" — so a blank has to read as still-outstanding
    everywhere, not just here. `app/graph/state.py` uses it for team questions
    for exactly that reason."""
    return any(value == u for u in _UNANSWERED)


def _known(answers: dict[str, Any], field: str) -> bool:
    if field not in answers:
        return False
    return not is_blank(answers[field])


def _canonical_gate_state(gate: dict, answers: dict[str, Any]) -> Optional[bool]:
    """Three-valued read of an `askWhen` in its CANONICAL shape —
    `{"questionId", "equals"|"notEquals", "whenParentUnknown"}`.

    This shape is what every real gate in the seed uses (18 in teams.json, and
    now the conditional intake rows), and what `question_bank.ask_when_satisfied`
    reads. This module used to route every gate through `evaluate_condition`,
    which speaks the team-TRIGGER dialect (`{"field","op","value"}`) instead —
    so a canonical gate raised `KeyError: 'field'` here while working fine
    there. The two dialects now each have a reader, and the semantics below are
    kept deliberately identical to `ask_when_satisfied`'s so a question can
    never be askable according to one module and gated according to the other.

    The one intentional difference is the third value. Where the other module
    must answer yes/no, an unanswered parent here is UNKNOWN rather than FALSE:
    "we cannot say yet" is not "permanently not applicable", and conflating
    them is what would make the UI report a question as skipped before the
    answer that decides it has been given."""
    parent = gate["questionId"]
    if not _known(answers, parent):
        # `whenParentUnknown: "ask"` is the intake-trigger case: a compliance
        # question that stands on its own and must not be suppressed just
        # because nobody established the fact yet.
        return TRUE if gate.get("whenParentUnknown") == "ask" else UNKNOWN

    value = answers[parent]
    if "equals" in gate:
        return value == gate["equals"]
    if "notEquals" in gate:
        # Same rule as ask_when_satisfied: the exclusion only bites when the
        # selection is exactly that one thing; picking it alongside anything
        # else still triggers the question.
        excluded = str(gate["notEquals"]).strip().lower()
        chosen = value if isinstance(value, list) else [value]
        return [str(v).strip().lower() for v in chosen] != [excluded]
    return TRUE


def evaluate_condition(
    cond: dict, answers: dict[str, Any], blanks: set[str] | None = None
) -> Optional[bool]:
    """Three-valued: True / False / None(unknown-yet).

    `blanks` are the questions the submitter DELIBERATELY left empty -- "not
    applicable", "not available", a pressed Skip. Those are settled answers,
    not missing ones, so they resolve a condition to FALSE rather than leaving
    it UNKNOWN forever.

    That distinction is what keeps a deliberate blank from being a trap. Read
    as UNKNOWN, a blank on a trigger question leaves its team PENDING, so
    `is_routing_complete` never returns True and the interview dead-ends -- and
    the only escape was to keep re-serving the question, which is a wall, not a
    question. Read as FALSE, the team resolves and the question settles.

    Every operator the seed actually uses is positive (`exists` 49, `eq` 76,
    `includes_any` 11 -- no `ne`, no `excludes_all`), so "a non-answer cannot
    satisfy a condition" is unambiguous here: there is no negated rule for
    which a blank could argue its way to TRUE.
    """
    field = cond["field"]
    if blanks and field in blanks:
        return FALSE
    if not _known(answers, field):
        return UNKNOWN
    actual, op, expected = answers[field], cond["op"], cond.get("value")

    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "includes_any":
        if not isinstance(actual, (list, tuple, set)):
            return FALSE
        return any(v in actual for v in expected)
    if op == "excludes_all":
        if not isinstance(actual, (list, tuple, set)):
            return TRUE
        return not any(v in actual for v in expected)
    if op == "exists":
        return TRUE  # _known() already established it
    if op in ("gt", "gte", "lt", "lte"):
        try:
            a, e = float(actual), float(expected)
        except (TypeError, ValueError):
            return FALSE
        return {"gt": a > e, "gte": a >= e, "lt": a < e, "lte": a <= e}[op]
    raise ValueError(f"Unsupported condition op: {op!r}")


def rule_state(rule: dict, answers: dict[str, Any], blanks: set[str] | None = None) -> str:
    """TRIGGERED (all conditions true) / RULED_OUT (any condition false) /
    PENDING (nothing false, but something still unknown)."""
    saw_unknown = False
    for cond in rule["allOf"]:
        r = evaluate_condition(cond, answers, blanks)
        if r is FALSE:
            return RULED_OUT  # conjunction can never recover
        if r is UNKNOWN:
            saw_unknown = True
    return PENDING if saw_unknown else TRIGGERED


def pending_fields_for_rule(
    rule: dict, answers: dict[str, Any], blanks: set[str] | None = None
) -> list[str]:
    """Fields that are still unknown in a rule that is still PENDING. These
    are precisely the fields worth asking about for this rule."""
    if rule_state(rule, answers, blanks) != PENDING:
        return []
    return [
        c["field"] for c in rule["allOf"] if evaluate_condition(c, answers, blanks) is UNKNOWN
    ]


@dataclass
class TeamStatus:
    team_id: str
    team_name: str
    state: str  # TRIGGERED | RULED_OUT | PENDING
    risk_tier: Optional[str] = None
    engagement: Optional[str] = None
    sla_hours: Optional[int] = None
    matched_rule_ids: list[str] = dc_field(default_factory=list)
    source_texts: list[str] = dc_field(default_factory=list)
    pending_fields: list[str] = dc_field(default_factory=list)


def team_status(team: dict, answers: dict[str, Any], blanks: set[str] | None = None) -> TeamStatus:
    states = [(r, rule_state(r, answers, blanks)) for r in team["rules"]]
    fired = [r for r, s in states if s == TRIGGERED]

    if fired:
        best_tier = max((r["riskTier"] for r in fired), key=lambda t: _TIER_RANK[t])
        best_eng = max((r["engagement"] for r in fired), key=lambda e: _ENGAGEMENT_RANK[e])
        return TeamStatus(
            team_id=team["teamId"], team_name=team["teamName"], state=TRIGGERED,
            risk_tier=best_tier, engagement=best_eng,
            sla_hours=max(r["slaHours"] for r in fired),
            matched_rule_ids=[r["ruleId"] for r in fired],
            source_texts=[r.get("sourceText", "") for r in fired],
        )

    pending = [r for r, s in states if s == PENDING]
    if not pending:
        return TeamStatus(team_id=team["teamId"], team_name=team["teamName"], state=RULED_OUT)

    fields: list[str] = []
    for r in pending:
        for f in pending_fields_for_rule(r, answers, blanks):
            if f not in fields:
                fields.append(f)
    return TeamStatus(
        team_id=team["teamId"], team_name=team["teamName"], state=PENDING, pending_fields=fields,
    )


def routing_status(
    teams: list[dict], answers: dict[str, Any], blanks: set[str] | None = None
) -> list[TeamStatus]:
    return [team_status(t, answers, blanks) for t in teams]


def is_routing_complete(
    teams: list[dict], answers: dict[str, Any], blanks: set[str] | None = None
) -> bool:
    """True when no team's state can still change -- the safety property that
    licenses ending the interview."""
    return all(s.state != PENDING for s in routing_status(teams, answers, blanks))


# ---------------------------------------------------------------------------
# Question selection
# ---------------------------------------------------------------------------


def gate_state(question: dict, answers: dict[str, Any]) -> Optional[bool]:
    """Three-valued state of a question's own `askWhen` precondition:
    TRUE (askable now), FALSE (permanently not applicable to this submission),
    UNKNOWN (the gate's own field isn't answered yet, so we cannot say either
    way). Keeping UNKNOWN distinct from FALSE is what stops the UI claiming a
    question was "skipped as not applicable" before the answer that decides
    that has even been given."""
    gate = question.get("askWhen")
    if not gate:
        return TRUE
    if "questionId" in gate:
        return _canonical_gate_state(gate, answers)
    # A team TRIGGER rule reused as a gate: {"field","op","value"}.
    return evaluate_condition(gate, answers)


def question_is_askable(question: dict, answers: dict[str, Any]) -> bool:
    """Honours a question's own `askWhen` precondition (e.g. only ask the
    vendor-renewal-specific questions when the request type is a renewal).
    An askWhen whose field is still unknown means "not askable YET" — which is
    correctly False here, but is NOT the same as "will never be asked" (see
    gate_state / skipped_questions)."""
    return gate_state(question, answers) is TRUE


def relevant_fields(teams: list[dict], answers: dict[str, Any]) -> set[str]:
    """Every field that could still flip at least one PENDING team."""
    out: set[str] = set()
    for s in routing_status(teams, answers):
        if s.state == PENDING:
            out.update(s.pending_fields)
    return out


def teams_resolved_by(field: str, teams: list[dict], answers: dict[str, Any]) -> list[str]:
    """Which PENDING teams have this field among their pending conditions."""
    return [
        s.team_id for s in routing_status(teams, answers)
        if s.state == PENDING and field in s.pending_fields
    ]


def _routing_fields(teams: list[dict]) -> set[str]:
    """Every question id any trigger rule reads.

    Walked rather than hard-coded so a new rule in teams.json is covered the
    day it lands, without anyone remembering to update a list here.
    """
    fields: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            value = node.get("field")
            if isinstance(value, str):
                fields.add(value)
            for item in node.values():
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(teams)
    return fields


def pending_questions(
    bank: list[dict],
    teams: list[dict],
    answers: dict[str, Any],
    settled_blank_ids: set[str] | None = None,
) -> list[dict]:
    """The questions still worth asking, most-informative first.

    A question survives only if (a) it isn't already answered and (b) its
    askWhen precondition is satisfied. Routing-relevant questions — ones that
    could still flip a PENDING team's status — are ranked first, ordered
    greedily by how many pending teams each would help resolve, so the
    highest-leverage question is always asked first. Questions with no
    bearing on any team's routing decision (real fields the sheet defines
    that no team's rule reads — funding amount, business owner, and the
    like) are still worth asking; they just rank after every routing-
    relevant question is exhausted, in bank order. Ties among
    routing-relevant questions break toward the question that appears
    earliest in the bank, so ordering stays deterministic and testable.

    `routing_status(teams, answers)` is computed exactly ONCE here, not once
    per bank question. `relevant_fields()`/`teams_resolved_by()` each recompute
    it from scratch, so calling either of them inside this loop (as an earlier
    version did) turned a single O(teams x rules) pass into one for every
    candidate question — for a 75-question bank that is a ~75x cost multiplier
    on every call, on the same hot path an interview turn calls each time it
    asks what's next. Cheap in isolation; ruinous under the exhaustive
    routing-completeness test's branching, which calls this deep inside a
    recursive walk and only surfaced the growth once the bank was large
    enough to notice.
    """
    statuses = routing_status(teams, answers)
    weight_by_field: dict[str, int] = {}
    for s in statuses:
        if s.state != PENDING:
            continue
        for field in s.pending_fields:
            weight_by_field[field] = weight_by_field.get(field, 0) + 1
    # `settled` carries the questions whose answer of record is a DELIBERATE
    # blank — "not applicable", "not available", a pressed Skip. `answers` is
    # {questionId: value}, so all three arrive here as None and `_known` reads
    # them as never answered: the engine served the question again, the
    # submitter marked it not applicable again, and it came back again.
    # Deciding that from the value alone is not possible — only the answer
    # RECORD knows a blank was chosen — so the caller, which has the records,
    # passes the ids in.
    #
    # A blank settles a routing question too. It used to be excluded from
    # `settled` here — a deliberate blank on a trigger question was re-served,
    # on the reasoning that a blank reads as UNKNOWN, leaves its team PENDING,
    # and dead-ends the interview with routing still open.
    #
    # That reasoning was right about the dead-end and wrong about the remedy:
    # re-serving a question the submitter has already answered has no exit, so
    # "not applicable" on any of the 29 routing fields became a wall. The fix
    # belongs one level down, in `evaluate_condition`, which now resolves a
    # deliberate blank to FALSE instead of UNKNOWN. The team resolves, routing
    # completes, and the question can settle here like any other.
    settled = settled_blank_ids or set()
    out = []
    for idx, q in enumerate(bank):
        qid = q["questionId"]
        if qid in settled or _known(answers, qid) or not question_is_askable(q, answers):
            continue
        out.append((weight_by_field.get(qid, 0), -idx, q))
    out.sort(key=lambda t: (-t[0], -t[1]))
    return [q for _, _, q in out]


def next_question(
    bank: list[dict],
    teams: list[dict],
    answers: dict[str, Any],
    settled_blank_ids: set[str] | None = None,
) -> Optional[dict]:
    qs = pending_questions(bank, teams, answers, settled_blank_ids)
    return qs[0] if qs else None


def skipped_questions(
    bank: list[dict], teams: list[dict], answers: dict[str, Any]
) -> list[dict]:
    """Unanswered questions the engine will never ask, each with the reason —
    this is what the UI surfaces to show its work rather than just silently
    asking fewer questions.

    Only questions that are DEFINITIVELY out are listed. A question whose
    askWhen gate is still unknown is not reported here at all: it is simply
    not asked yet, and claiming it was "skipped as not applicable" before the
    deciding answer exists would be an outright false statement to the user.

    Not being routing-relevant is no longer a reason a question lands here —
    `pending_questions` still asks those, just at lower priority, so calling
    one "skipped" while it can still turn up in the interview would be a
    contradiction. The only way off this list is a permanently FALSE
    askWhen gate, or a parent that is itself off for that reason.

    That last clause is what makes the result TRANSITIVE, and it is load
    bearing: the bank has two-level chains (PI.2a hangs off PI.2, which hangs
    off PI.1). Answer PI.1 = No and PI.2 is definitively out — but PI.2a's own
    gate only sees that PI.2 is unanswered, which reads as UNKNOWN. Without
    the closure below, PI.2a is stranded: never asked, because its gate is not
    TRUE, and never reported as skipped, because its gate is not FALSE. It
    would simply vanish from the interview with nothing said about it, which
    is the one outcome this module exists to prevent.

    A gate carrying `whenParentUnknown: "ask"` is deliberately NOT propagated
    through. Those are intake triggers on compliance questions that stand on
    their own, and their whole point is that an unestablished parent means ask
    anyway — inheriting a skip would silently drop exactly the questions that
    flag says to keep.
    """
    out = []
    skipped_ids: set[str] = set()
    unresolved = [q for q in bank if not _known(answers, qid := q["questionId"])]

    # Fixpoint rather than one pass: a chain is only as resolved as its
    # longest link, and the bank does not guarantee parents precede children.
    while True:
        newly = []
        for q in unresolved:
            if q["questionId"] in skipped_ids:
                continue
            gate = q.get("askWhen")
            inherited = (
                bool(gate)
                and gate.get("questionId") in skipped_ids
                and gate.get("whenParentUnknown") != "ask"
            )
            if gate_state(q, answers) is FALSE or inherited:
                newly.append(q)
        if not newly:
            break
        for q in newly:
            skipped_ids.add(q["questionId"])
            out.append({**q, "skipReason": "not_applicable_to_request_type"})
    return out


def routing_progress(
    teams: list[dict], answers: dict[str, Any], blanks: set[str] | None = None
) -> dict:
    st = routing_status(teams, answers, blanks)
    return {
        "triggered": [s for s in st if s.state == TRIGGERED],
        "ruledOut": [s for s in st if s.state == RULED_OUT],
        "undecided": [s for s in st if s.state == PENDING],
        "complete": all(s.state != PENDING for s in st),
    }


def extractable_questions(
    bank: list[dict],
    answers: dict[str, Any],
    settled_blank_ids: set[str] | None = None,
    locked_ids: set[str] | None = None,
) -> list[dict]:
    """Questions a DOCUMENT may be read against — a wider net than the
    interview's.

    `pending_questions` answers "what may we ask a person right now", so a
    gate whose parent is unanswered reads UNKNOWN and the question is withheld:
    asking someone to name a Demand Management record before they have said
    one exists is nonsense. That is correct for a conversation.

    It is wrong for a document. Extraction runs ONCE, at upload, and the bank
    is fixed before a single word is read — so a follow-up whose parent is
    answered BY that same pass never gets a chance. GI.6 (the PPM project) is
    gated on GI.5, GI.5 is answered True by the extraction itself, and
    PRJ-90112 sits in the same table on the same slide. Nobody was looking for
    it. Twenty-two intake questions are withheld this way on a fresh upload.

    So this excludes only what is DEFINITIVELY out — a gate that evaluates
    FALSE, meaning the parent is answered and rules the child out — and keeps
    UNKNOWN. A document can answer a parent and its child in one sentence, and
    it should be allowed to.

    The corresponding prune lives in `node_ingest_documents`: anything
    extracted whose gate resolves FALSE once every file has been read is
    dropped, so widening the net here cannot leave AI.2 answered on a request
    whose AI.1 is No.

    `locked_ids` is what a document may NOT overwrite — answers a person gave.
    Note what is deliberately absent: a question already answered by an
    EARLIER DOCUMENT stays in the bank. It used to be excluded, which made the
    first file to mention a question the owner of it: the security doc was
    read first, answered "Request Submitted By" from "Prepared by | Daniel
    Osei", and the deck — whose slide 1 says "Submitted by Rachel Alvarez" —
    was never asked, because by then the question was gone from its bank. The
    result tracked upload ORDER rather than evidence quality. Every document
    now gets asked everything, and `_merge_doc_answers` keeps whichever answer
    the judge scored highest.
    """
    settled = settled_blank_ids or set()
    locked = locked_ids or set()
    return [
        q
        for q in bank
        if q["questionId"] not in settled
        and q["questionId"] not in locked
        and gate_state(q, answers) is not FALSE
    ]
