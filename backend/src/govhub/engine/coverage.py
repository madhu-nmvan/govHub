"""What a question actually ASKS FOR, and how much of that an answer supplies.

The problem this exists to solve, in one real example. The deck said

    "Submitted by Rachel Torres, Operations Manager, Health Benefit Operations"

and the extractor put that identical string into three different questions —
Secondary Business Owner NAME, EMAIL and DEPARTMENT — each of which was then
reported at 90% relevance and "safe to accept as-is". Two of the three were
plainly wrong, and the department was sitting inside the evidence string
un-extracted. Nothing downstream could object, because a `kind: field` question
is scored by a hardcoded constant and an answer is otherwise a binary: a
question either has one or it does not.

So this module replaces "does this question have an answer?" with "which of the
things this question asks for are actually satisfied?".

    question  ──requires──>  [requirement, requirement, ...]
    answer    ──covers───>   some subset of them

Three things fall out of that one change, and they are the three things the
product was missing:

  * A wrong autofill is CATCHABLE. "Rachel Torres, Operations Manager" does not
    satisfy "an email address", so the requirement is unmet and the answer is
    not silently banked as complete.
  * A partial answer is REPRESENTABLE. A question whose requirements are half
    met is neither finished nor unasked — it is asked again for the remainder
    only, which is what a person would do.
  * Overlap DEDUPLICATES ITSELF. Requirement ids are shared across questions,
    so an answer that satisfies `vendor_contracts` satisfies it everywhere that
    fact is needed, without anyone hand-authoring a relationship between the
    two questions. That is the part that scales: N decompositions to author
    rather than N-squared pairings, and the pairings are then computed.

WHERE THE MODEL IS USED, AND WHERE IT DELIBERATELY IS NOT
---------------------------------------------------------
Deterministic first, model second, and never the model alone.

`shape_verdict` answers the questions that have a right answer: an email
address contains an "@" and a dot; a date parses; a number parses. These are
free, instant, and cannot be wrong — so they run first and, when they fire, the
model is not consulted at all. They would have caught the exact defect above.

`judge_coverage` handles everything they cannot: whether "only development
work, non-prod only" satisfies "distinguish pre-production from production
activities" is a reading-comprehension question and a regex has no business
guessing at it.

The order matters for honesty as much as cost. A shape failure is a FACT — an
email field without an "@" is wrong, full stop — and letting a model overrule
that would make the system's confidence unpredictable in exactly the cases
where it is easiest to be certain.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable, Optional


# ---------------------------------------------------------------------------
# The requirement itself
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Requirement:
    """One thing a question asks for.

    `id` is the unit of sharing and therefore the unit of deduplication. Two
    questions on different teams that both need the vendor's contract position
    must use the SAME id, or the whole mechanism degrades back into a pile of
    unrelated questions. That is why ids come from a reviewed vocabulary
    (app/seed/requirements.json) rather than being invented per question.

    `label` is submitter-facing and gets spoken out loud in a follow-up — "I
    still need the contract position" — so it is written as a noun phrase that
    completes "I still need ___".
    """

    id: str
    label: str
    # What KIND of value satisfies this, when that is knowable. Drives the
    # deterministic pre-check. None means "prose — only a reading can tell".
    shape: Optional[str] = None


# The shapes a deterministic check can actually settle. Deliberately short:
# every entry here is a claim that we can be CERTAIN, and certainty is rarer
# than it looks. "name" is not on this list — plenty of real names look like
# nothing in particular — but "email" is, because an address without an @ is
# not an address in any dialect.
EMAIL = "email"
DATE = "date"
NUMBER = "number"
BOOLEAN = "boolean"

_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_NUMBER_RE = re.compile(r"-?\d[\d,]*(\.\d+)?")
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d %B %Y", "%B %d, %Y", "%d-%b-%Y")


def _looks_like_date(text: str) -> bool:
    text = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            datetime.strptime(text, fmt)
            return True
        except ValueError:
            continue
    return bool(re.search(r"\b(19|20)\d{2}\b", text)) and bool(
        re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d{1,2}[/-]\d{1,2})", text, re.I)
    )


def shape_verdict(value: Any, shape: Optional[str]) -> Optional[bool]:
    """Can this value possibly satisfy a requirement of this shape?

    Returns True (definitely the right shape), False (definitely not), or None
    (no deterministic opinion — ask the model).

    Only ever returns False when the answer is genuinely impossible. A value
    that is merely UNLIKELY gets None and goes to the judge, because being
    confidently wrong is the failure mode this whole module exists to remove
    and a trigger-happy regex would just relocate it.
    """
    if shape is None:
        return None
    if value is None:
        return False
    if isinstance(value, bool):
        return shape == BOOLEAN
    if isinstance(value, (int, float)):
        return shape in (NUMBER, BOOLEAN) or None  # type: ignore[return-value]

    text = str(value).strip()
    if not text:
        return False

    if shape == EMAIL:
        return bool(_EMAIL_RE.search(text))
    if shape == DATE:
        return _looks_like_date(text)
    if shape == NUMBER:
        return bool(_NUMBER_RE.fullmatch(text.replace(" ", "")))
    if shape == BOOLEAN:
        return text.lower() in {"yes", "no", "true", "false", "y", "n"}
    return None


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------


@dataclass
class Coverage:
    """Which of a question's requirements this answer actually satisfies.

    `met` and `unmet` together always account for every requirement, so a
    caller can never be left wondering about one. `notes` is per-requirement
    prose from the judge, used to tell the submitter WHY something is still
    outstanding rather than just that it is.
    """

    met: list[str]
    unmet: list[str]
    notes: dict[str, str]

    @property
    def complete(self) -> bool:
        return not self.unmet

    @property
    def partial(self) -> bool:
        return bool(self.met) and bool(self.unmet)

    def to_wire(self) -> dict:
        return {"met": list(self.met), "unmet": list(self.unmet), "notes": dict(self.notes)}


_JUDGE_SYSTEM_PROMPT = """You are checking whether an answer a submitter gave actually supplies each
specific thing a governance question asked for. You will be given the question, the list of things it
requires, and the submitter's answer.

For EACH requirement, decide whether the answer genuinely supplies it.

Be strict about substance and generous about form. "Rachel Torres" does supply a person's name even
though it is not a full sentence. "Rachel Torres, Operations Manager" does NOT supply an email
address — no rephrasing makes it one. An answer that gestures at a topic without giving the fact
("we have contracts in place") does NOT supply "which contracts are in place"; naming them does.

A REQUIREMENT ASKING FOR SOMETHING PLURAL OR GENERAL ("protection controls", "safeguards in place",
"the systems involved") IS MET BY NAMING AT LEAST ONE REAL, SPECIFIC INSTANCE OF IT — this is the
mistake that costs the most trust when gotten wrong. "We redact it" DOES supply "what protection
controls are in place": redaction is a real, specific, named control, not a vague gesture like "we
have security measures" — mark that met, even though there may be OTHER controls it does not
mention. Only mark a plural/general requirement unmet when the answer names literally nothing
concrete, or when the requirement explicitly asks for a COMPLETE or EXHAUSTIVE list ("list every
system involved") and the answer is visibly partial about that specific ask. Do not require
completeness where the question did not ask for it.

Never mark something met because the answer is confident, long, or on-topic. The only question is
whether the specific fact is present and usable by the team that asked for it.

For anything unmet, the "missing" clause must be GROUNDED IN WHAT THEY ACTUALLY SAID, never a bare
restatement of the requirement's own label — restating the label is a real failure mode that reads
to a submitter as "you ignored what I just told you." Reference their words and name the specific
gap: not "an email address" but "you named Rachel Torres but not an email address for her"; not
"technical description for structured and unstructured data stores" but "you said redaction is used,
but not whether that (or anything else) applies to BOTH structured and unstructured stores, or only
one." If a requirement is met, "missing" is empty.

Respond with STRICT JSON only:
{"requirements": [{"id": "...", "met": true|false, "missing": "short clause grounded in their answer, empty when met"}]}"""


def build_judge_prompt(question_text: str, requirements: Iterable[Requirement], answer_value: Any) -> str:
    reqs = [{"id": r.id, "needs": r.label} for r in requirements]
    return (
        "QUESTION:\n"
        + question_text
        + "\n\nWHAT IT REQUIRES:\n"
        + json.dumps(reqs, indent=2)
        + "\n\nTHE SUBMITTER'S ANSWER:\n"
        + ("" if answer_value is None else str(answer_value))
    )


def judge_coverage(
    question_text: str,
    requirements: list[Requirement],
    answer_value: Any,
    *,
    chat_completion,
) -> Coverage:
    """Coverage for one answer, deterministic checks first.

    `chat_completion` is injected rather than imported so this module stays
    testable without a provider and callable from either interview graph
    without either of them reaching into the other.

    A model failure degrades to "everything unmet" on purpose. The alternative
    — assuming coverage when we could not check — is how a wrong autofill gets
    banked as complete, which is the bug this module was written for. Unmet is
    the safe direction: it costs a question being asked, not an answer being
    wrong.
    """
    if not requirements:
        return Coverage(met=[], unmet=[], notes={})

    met: list[str] = []
    unmet: list[str] = []
    notes: dict[str, str] = {}
    undecided: list[Requirement] = []

    # Pass 1 — free, certain, and never overruled by the model below.
    for req in requirements:
        verdict = shape_verdict(answer_value, req.shape)
        if verdict is True:
            met.append(req.id)
        elif verdict is False:
            unmet.append(req.id)
            notes[req.id] = f"that does not look like {req.label}"
        else:
            undecided.append(req)

    if not undecided:
        return Coverage(met=met, unmet=unmet, notes=notes)

    # Pass 2 — the reading-comprehension half.
    try:
        raw = chat_completion(
            _JUDGE_SYSTEM_PROMPT,
            build_judge_prompt(question_text, undecided, answer_value),
            json_mode=True,
            temperature=0.0,
            max_tokens=500,
            # Coverage verdicts gate whether a requirement counts as met —
            # worth deliberation, unlike the quick persistence check below.
            thinking="high",
        )
        parsed = json.loads(raw)
        verdicts = {str(item.get("id")): item for item in parsed.get("requirements", [])}
    except Exception:
        verdicts = {}

    for req in undecided:
        item = verdicts.get(req.id)
        if item is not None and bool(item.get("met")):
            met.append(req.id)
        else:
            unmet.append(req.id)
            missing = str((item or {}).get("missing") or "").strip()
            notes[req.id] = missing or req.label

    return Coverage(met=met, unmet=unmet, notes=notes)


# ---------------------------------------------------------------------------
# When to stop asking — a judgment call, not a round count
# ---------------------------------------------------------------------------

_PERSISTENCE_SYSTEM_PROMPT = """You are deciding whether to keep asking a submitter for one specific
missing fact, or to accept that they cannot or will not provide it right now and let the reviewing
team follow up with them directly instead.

You will be given the fact being asked for and every attempt they have made to answer it so far, in
order. Decide from the PATTERN, not any single attempt: do their attempts show they are clearly
unable or unwilling to give this specific fact — the same wrong KIND of information repeated (a name
offered for an email, a yes/no for an open question), or an outright "I don't know" / "I don't have
that" — or are they still making a genuine attempt that asking once more, in plainer words or with an
example, has a real chance of resolving?

Default to asking again. Only give up when the pattern is unambiguous — the same kind of mismatch
repeated with no sign of movement, or explicit refusal/uncertainty. One imperfect attempt is never
enough evidence; two or more of the SAME kind of miss usually is.

Respond with STRICT JSON only: {"keepAsking": true|false, "reason": "one short clause"}"""


def _build_persistence_prompt(requirement_label: str, attempts: list[str]) -> str:
    numbered = "\n".join(f"{i + 1}. {a}" for i, a in enumerate(attempts))
    return f"WHAT'S BEING ASKED FOR:\n{requirement_label}\n\nTHEIR ATTEMPTS SO FAR, IN ORDER:\n{numbered}"


def should_keep_asking(requirement_label: str, attempts: list[str], *, chat_completion) -> bool:
    """Whether continuing to press this specific submitter for this specific
    fact is still worth it — an AI judgment over the real conversation, not a
    fixed round count.

    A round count could only ever measure HOW MANY TIMES someone replied, not
    WHETHER those replies showed a real pattern — "we redact it" three times
    in different words is still one honest, evolving answer; "donald trump"
    twice for an email address is a clear, immediate mismatch that a third
    ask will not fix. Two submitters hitting the same round count can be in
    completely different situations, and a fixed threshold cannot tell them
    apart. This reads the actual attempts and decides.

    A single attempt is never enough evidence of a pattern — always keep
    asking rather than spend a model call on one data point. A broken call
    fails the same direction: keep asking, never silently give up.
    """
    if len(attempts) < 2:
        return True
    try:
        raw = chat_completion(
            _PERSISTENCE_SYSTEM_PROMPT,
            _build_persistence_prompt(requirement_label, attempts),
            json_mode=True,
            temperature=0.0,
            max_tokens=150,
            thinking="low",
        )
        parsed = json.loads(raw)
        return bool(parsed.get("keepAsking", True))
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Sharing — the half that makes this scale
# ---------------------------------------------------------------------------


def satisfied_requirement_ids(
    answers: Iterable[dict],
) -> set[str]:
    """Every requirement any answer on this submission has already satisfied.

    This is where overlap stops being a curation problem. A question is not
    compared to other questions at all — it is compared to the set of facts
    already established, whichever question happened to establish them. Two
    questions that share a requirement id share its answer automatically, and
    nobody had to declare them related.
    """
    out: set[str] = set()
    for answer in answers or []:
        coverage = answer.get("coverage") or {}
        out.update(coverage.get("met") or [])
    return out


def outstanding_requirements(
    requirements: list[Requirement],
    already_satisfied: set[str],
    own_coverage: Optional[dict] = None,
) -> list[Requirement]:
    """What this question still genuinely needs asking about.

    Subtracts BOTH what its own answer covered and what any other answer
    established elsewhere — so a submitter is never asked a second time for a
    fact they have already given under someone else's wording.
    """
    met = set(already_satisfied)
    if own_coverage:
        met.update(own_coverage.get("met") or [])
    return [r for r in requirements if r.id not in met]
