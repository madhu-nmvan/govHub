"""
Answer reuse — one answer standing in for the same fact asked again.

Two hops, one rule, both deterministic (RULE, never a model):

  * **intake -> team**, from `seed/intake_carryover.json`. The 28 routing
    questions are answered before a single team question exists, and several
    triggered teams then re-ask facts those answers already established.
  * **team -> team**, from `seed/equivalence_map.json`. Teams wrote their
    questionnaires in isolation, so ~104 questions across 35 clusters are the
    same ask in different words.

NOTHING here suppresses a question. Every team's question is still asked, in
that team's own wording; reuse only means it arrives pre-filled as `cascaded`,
which the UI renders as an unconfirmed prefill the submitter accepts or edits.
Dropping a compliance team's question because someone else asked something
similar is not a call this codebase gets to make.

WHY THIS IS NOT A DICT COPY. The catalogs cluster questions by MEANING, and
meaning is indifferent to answer type: 9 of the 28 cascading clusters mix a
boolean member with a free-text one. Copying the value across verbatim — which
is what the first cut did — produces two distinct kinds of garbage:

    "What types of data will be involved?"        -> "Yes"
    "Is PHI collected, used, or maintained?"      -> "PHI, claims data, MCID"

Both then travel into a sealed governance package as answers of record. So
every copy goes through `adapt_value`, which either produces a value that is a
real answer to the TARGET question or refuses. A refusal costs the submitter
one question; a bad copy costs a reviewer their trust in the whole package.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from govhub.engine import question_bank as qb

__all__ = ["CASCADED", "Proposal", "adapt_value", "proposals"]

# The `source` every reused answer carries. Distinct from `typed` on purpose:
# the submitter never answered THIS question, and a reviewer reading the sealed
# package is entitled to know that.
CASCADED = "cascaded"

# An open question demands specifics, so "Yes" is not an answer to it however
# true it is. Scanned over the whole text, not just the opening word: "Is data
# encrypted at rest? If so, what encryption standards are used?" is an open
# question wearing a yes/no question's hat.
_OPEN_WORD = re.compile(
    r"\b(what|which|how|where|who|whom|why|when|describe|list|specify|"
    r"provide|explain|identify|detail|name)\b",
    re.IGNORECASE,
)

_TRUTHY = {"yes", "true", "y"}
_FALSY = {"no", "false", "n"}


def _is_open(text: str) -> bool:
    if _OPEN_WORD.search(text):
        return True
    # A choice question that opens like a yes/no one — "Is production data
    # maintained in a data center, cloud environment, or hybrid environment?"
    if ", or " in text:
        return True
    # No question mark at all means it is a form field label, not a question:
    # "Supplier", "Offshore Service Locations", "Types of Data in Scope". A
    # label wants a value, and "Yes" is never one.
    return "?" not in text


def _as_text(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(_as_text(v) for v in value)
    return str(value)


def _as_boolean(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in _TRUTHY:
            return True
        if v in _FALSY:
            return False
    return None


def adapt_value(value: Any, from_question_id: str, to_question_id: str) -> tuple[Any, bool]:
    """`(adapted_value, usable)` for copying an answer onto another question.

    The rules, in full:

      * same type            -> verbatim.
      * choice -> text       -> the selections ARE the prose answer, joined.
      * yes/no -> text       -> only when the target is a closed question.
        "Yes" answers "Do we have a signed BAA?"; it does not answer "Describe
        how the data has been limited to the minimum necessary."
      * anything -> boolean  -> only when the value is recognisably yes/no. A
        multiselect of data types is not a yes/no, and "Unknown" (a real GI.13
        option) is neither.
      * anything else        -> refused.

    Refusing is always safe: the question stays outstanding and gets asked.
    """
    if value is None or value == "" or value == []:
        return None, False

    from_type = qb.question_type(from_question_id)
    to_type = qb.question_type(to_question_id)

    if from_type == to_type:
        return value, True

    if to_type == "text":
        if from_type in ("select", "multiselect"):
            return _as_text(value), True
        if _is_open(qb.question_text(to_question_id)):
            return None, False
        return _as_text(value), True

    if to_type == "boolean":
        as_bool = _as_boolean(value)
        return (as_bool, True) if as_bool is not None else (None, False)

    if to_type in ("select", "multiselect"):
        # The target has a real option list — see `_derive_options` in
        # scripts/ingest_team_questions.py, which only ever borrows an
        # authored one. So the test is exact membership, not similarity: a
        # value the target does not offer is not an answer to it, however
        # close it reads.
        options = qb.question_options(to_question_id)
        if not options:
            return None, False
        chosen = list(value) if isinstance(value, (list, tuple)) else [value]
        if not all(c in options for c in chosen):
            return None, False
        if to_type == "multiselect":
            return chosen, True
        # A single-choice target can only take a single choice.
        return (chosen[0], True) if len(chosen) == 1 else (None, False)

    # number/date targets would need the value validated against that
    # question's own format. Nothing carries into one today, so rather than
    # write a coercion nothing exercises, this refuses and it gets asked.
    return None, False


def _short(text: str, limit: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass(frozen=True)
class Proposal:
    """One question this run can fill from an answer already on record."""

    question_id: str
    value: Any
    origin_question_id: str
    #: "intake" (a routing answer) or "team" (another team's equivalent question)
    hop: str
    relevance_score: Optional[float] = None

    @property
    def provenance(self) -> str:
        origin = _short(qb.question_text(self.origin_question_id))
        if self.hop == "intake":
            return f"you answered this during intake — {origin}"
        return f"answered once for {origin}"


def proposals(answers: list[dict], fillable_ids: set[str]) -> list[Proposal]:
    """Every question in `fillable_ids` that an answer already on record
    also answers, intake hop first.

    Pure, and a function of the GIVEN answers alone: existing `cascaded`
    answers are ignored as sources, so re-running over its own output
    reproduces it exactly rather than drifting. That is what lets the `route`
    node recompute this from scratch on every pass — a revised intake answer
    re-derives every prefill that came from it, and one the submitter has
    edited (making it `typed`) is never a source and never a target.

    One pass per hop. Clusters are flat, so a second round could only
    re-derive what the first already produced.
    """
    given = [a for a in answers if a.get("source") != CASCADED]
    out: list[Proposal] = []
    claimed: set[str] = set()

    def offer(target: str, value: Any, origin: str, hop: str, score: Optional[float]) -> None:
        if target not in fillable_ids or target in claimed:
            return
        adapted, usable = adapt_value(value, origin, target)
        if not usable:
            return
        claimed.add(target)
        out.append(Proposal(target, adapted, origin, hop, score))

    # Hop 1 — intake to team. First, because an intake answer is the
    # submitter's own words about their own request, and beats the same fact
    # arriving second-hand through another team's phrasing.
    for a in given:
        for target in qb.carryover_targets(a["questionId"]):
            offer(target, a.get("value"), a["questionId"], "intake", a.get("relevanceScore"))

    # Hop 2 — team to team, seeded by given team answers AND by what hop 1
    # just filled, so one intake answer reaches a whole cluster.
    seeds: list[tuple[str, Any, Optional[float]]] = [
        (a["questionId"], a.get("value"), a.get("relevanceScore")) for a in given
    ]
    seeds += [(p.question_id, p.value, p.relevance_score) for p in out]
    for question_id, value, score in seeds:
        for target in qb.cascade_targets(question_id):
            offer(target, value, question_id, "team", score)

    return out
