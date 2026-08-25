"""Reading a whole document once, and answering every question's PARTS from it.

The bug this replaces: a local, non-AI shortcut rule matched on the words
"business owner" appearing anywhere in a question's text and pasted the same
document sentence into three different fields — name, email, and department —
stamping all three "90% confident" with nothing that ever actually looked at
what those fields were asking for individually. See app/coverage.py's module
docstring for the full account.

THE ALTERNATIVE TO CHUNK-AND-EMBED, AND WHY IT FITS HERE: every document this
app has actually been given (a solution-overview deck, a few thousand words)
fits in a single prompt with room to spare — the app already retains up to
24,000 characters of a document for exactly this reason
(app/graph/submission_graph.py `_RETAINED_TEXT_CHARS`). So instead of chunking
the document, embedding the chunks, and retrieving the "best matching" one —
introducing a failure mode where the truth is sitting in the document but the
retrieval step never surfaces it — this hands the model the ENTIRE document
once, alongside every question's parts, and lets it read the whole thing. It
cannot miss a passage it never saw, because it always sees everything. If a
future document is too large for one prompt, split by the document's own
structure (headings, slides) and let the model pick the relevant section
first — still no embeddings, no vector store, just a second, cheap question.

TWO-PASS ACCURACY, same discipline as app/coverage.py: the model proposes a
value per part, and `coverage.shape_verdict` — deterministic, free, and never
overruled — is run against it afterward. If the model claims it found an email
address and what it actually extracted has no "@" in it, that claim is
downgraded to not-found rather than trusted. This is what would have caught
the original bug even if a smarter prompt had not: the shape check does not
care how confident the model sounds.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

from govhub.engine.coverage import Requirement, shape_verdict


@dataclass
class PartResult:
    requirement_id: str
    found: bool
    value: Optional[str]
    evidence: Optional[str]
    # Set only when the model's own claim was overruled by the deterministic
    # shape check — kept rather than discarded so a precision report can show
    # exactly where the safety net fired, not just its final verdict.
    shape_overruled: bool = False


@dataclass
class QuestionResult:
    question_id: str
    parts: list[PartResult]

    @property
    def found(self) -> list[PartResult]:
        return [p for p in self.parts if p.found]

    @property
    def missing(self) -> list[PartResult]:
        return [p for p in self.parts if not p.found]

    @property
    def complete(self) -> bool:
        return bool(self.parts) and not self.missing

    @property
    def partial(self) -> bool:
        return bool(self.found) and bool(self.missing)

    @property
    def unanswered(self) -> bool:
        return not self.found


_SYSTEM_PROMPT = """You are reading ONE uploaded document to answer specific parts of governance
questions, on behalf of a submitter who should not have to retype what the document already says.

You will be given the full document text once, then a list of questions, each broken into its
separate parts. For EVERY part of EVERY question, decide whether the document actually states that
specific thing — not whether the document is generally on the same topic.

Be exact, not generous. The document naming a vendor does NOT mean it states the vendor's contract
terms. A person's name appearing in the document does NOT mean their email address is in it too —
if the document does not show an actual address, that part is NOT found, even if a name is right
there. Never infer a value that is not actually written down; a plausible guess is not evidence.

TOPIC OVERLAP IS NOT AN ANSWER — this is the mistake that matters most. A passage that happens to
share a WORD with the question ("vendor", "offshore", "data") is not the same as a passage that
actually makes the specific claim the question asks for. "The vendor expanded its offshore support
team" mentions both "vendor" and "offshore" but does NOT say who performs offshore work in the
sense a question about third-party-vendor-vs-CGS-vs-both means — it is describing something else
entirely. Before marking a part found, ask yourself: does this exact passage make a clear, specific
claim that answers THIS part, or does it just happen to use similar words while talking about
something else? If you cannot point to the specific claim, it is not found. Sharing vocabulary
with the question is the trap — read for whether the SPECIFIC FACT asked for is actually stated.

When a part IS found: extract the value in a form that could be used as the literal answer (not a
paraphrase — pull the real name, date, number, or short phrase), and quote the short passage it
came from as evidence.

When a part is NOT found: say so. An empty or missing document section is copied nowhere.

Respond with STRICT JSON only:
{"questions": [{"questionId": "...", "parts": [{"requirementId": "...", "found": true|false,
"value": "...", "evidence": "..."}]}]}
Include EVERY requirementId you were given, for every question, whether found or not. When not
found, value and evidence are null."""


def _build_prompt(document_text: str, items: list[tuple[dict, list[Requirement]]]) -> str:
    # Document first: the same static-first-volatile-last ordering used
    # elsewhere in this codebase (see team_interview_graph.py) — it is the
    # largest and most stable part of the prompt, and providers cache the
    # longest unchanged prefix.
    questions_block = [
        {
            "questionId": q["questionId"],
            "text": q["text"],
            "parts": [{"requirementId": r.id, "needs": r.label} for r in reqs],
        }
        for q, reqs in items
    ]
    return (
        "THE UPLOADED DOCUMENT:\n"
        + document_text
        + "\n\nQUESTIONS AND THEIR PARTS:\n"
        + json.dumps(questions_block, indent=2)
    )


_VERIFY_SYSTEM_PROMPT = """You are checking claims an extraction pass made about a document, looking
specifically for TOPIC OVERLAP mistaken for an actual answer. That extraction pass tends to fail in
one specific way: a passage shares a word with what was asked ("vendor", "offshore", "data") and gets
accepted as answering it, when the passage is actually about something else that happens to use
the same word.

For each claim you will see the specific thing that was supposedly found, and the exact quote it was
supposedly found in. Decide: does that quote make a DIRECT, SPECIFIC statement of that exact fact —
or does it just happen to share vocabulary while actually describing something else?

Default to REJECTING when in doubt. A real match should be obvious and specific; if you have to
stretch to make the quote fit the claim, it does not fit.

Respond with STRICT JSON only:
{"claims": [{"requirementId": "...", "genuinely_supported": true|false}]}
Include every requirementId you were given."""


def _build_verify_prompt(claims: list[dict]) -> str:
    return "CLAIMS TO CHECK:\n" + json.dumps(claims, indent=2)


def verify_coverage(
    results: dict[str, "QuestionResult"],
    items: list[tuple[dict, list[Requirement]]],
    *,
    chat_completion,
) -> dict[str, "QuestionResult"]:
    """A second, independent, skeptical pass over every part the first pass
    marked found — never over what it marked not-found, since there is
    nothing to over-claim in a refusal.

    Exists because a stronger instruction in the SAME call was not enough:
    tightening _SYSTEM_PROMPT's wording did not change the outcome on a real
    case (a passage about a vendor's own support team getting accepted as the
    answer to a specific vendor-vs-CGS question because both mention "vendor"
    and "offshore"). The model needed a genuinely separate pass, asked to
    specifically hunt for that one failure mode with nothing else to think
    about, not a longer version of the same instruction bundled in with
    everything else the first pass was doing. Same shape as `reflect` in
    app/ai/team_interview_graph.py — propose, then have an independent pass
    try to refute before it ships.
    """
    req_by_id = {r.id: r for _, reqs in items for r in reqs}
    question_text_by_id = {q["questionId"]: q["text"] for q, _ in items}

    claims = []
    index: dict[str, tuple[str, PartResult]] = {}
    for qid, result in results.items():
        for part in result.parts:
            if not part.found:
                continue
            req = req_by_id.get(part.requirement_id)
            claims.append({
                "requirementId": part.requirement_id,
                # What was actually being asked — without this the verifier
                # has an id, a value and a quote but no idea what claim they
                # are supposed to add up to.
                "whatWasAsked": req.label if req else part.requirement_id,
                "partOfQuestion": question_text_by_id.get(qid, ""),
                "claimedToBeFound": part.value,
                "supposedEvidence": part.evidence,
            })
            index[part.requirement_id] = (qid, part)

    if not claims:
        return results

    try:
        raw = chat_completion(_VERIFY_SYSTEM_PROMPT, _build_verify_prompt(claims), json_mode=True, temperature=0.0, max_tokens=3000, thinking="high")
        parsed = json.loads(raw)
        verdicts = {str(c.get("requirementId")): bool(c.get("genuinely_supported")) for c in parsed.get("claims", [])}
    except Exception:
        # A broken verify pass must never silently accept everything — that
        # would make the safety net disappear exactly when it matters most.
        # Failing closed costs a question being asked again; failing open
        # costs a wrong answer being trusted.
        verdicts = {rid: False for rid in index}

    out: dict[str, QuestionResult] = {}
    rejected: dict[str, list[PartResult]] = {}
    for qid, result in results.items():
        new_parts = []
        for part in result.parts:
            if part.found and not verdicts.get(part.requirement_id, False):
                new_parts.append(PartResult(part.requirement_id, found=False, value=None, evidence=None, shape_overruled=False))
                rejected.setdefault(qid, []).append(part)
            else:
                new_parts.append(part)
        out[qid] = QuestionResult(question_id=qid, parts=new_parts)

    return out


def extract_with_coverage(
    document_text: str,
    items: list[tuple[dict, list[Requirement]]],
    *,
    chat_completion,
) -> dict[str, QuestionResult]:
    """One call, the whole document, every question's parts answered at once.

    `items` is `[(question_dict, [Requirement, ...]), ...]` — question_dict
    needs at least `questionId` and `text`. Returns `{questionId:
    QuestionResult}`, always one entry per question passed in, even when the
    model call fails entirely (every part reported not-found rather than the
    question vanishing from the result).
    """
    req_by_id: dict[str, Requirement] = {r.id: r for _, reqs in items for r in reqs}

    try:
        raw = chat_completion(
            _SYSTEM_PROMPT,
            _build_prompt(document_text, items),
            json_mode=True,
            temperature=0.0,
            max_tokens=6000,
            thinking="high",
        )
        parsed = json.loads(raw)
        rows = {str(item.get("questionId")): item for item in parsed.get("questions", [])}
    except Exception:
        rows = {}

    out: dict[str, QuestionResult] = {}
    for question, reqs in items:
        qid = question["questionId"]
        row = rows.get(qid) or {}
        returned = {str(p.get("requirementId")): p for p in (row.get("parts") or [])}

        parts: list[PartResult] = []
        for req in reqs:
            p = returned.get(req.id)
            if p is None:
                parts.append(PartResult(req.id, found=False, value=None, evidence=None))
                continue

            found = bool(p.get("found"))
            value = p.get("value")
            evidence = p.get("evidence")
            overruled = False

            if found and value:
                verdict = shape_verdict(value, req.shape)
                if verdict is False:
                    # The model says it found an email; the value has no "@".
                    # The shape check wins — see the module docstring.
                    found = False
                    overruled = True

            parts.append(PartResult(req.id, found=found, value=value if found else None,
                                     evidence=evidence if found else None, shape_overruled=overruled))

        out[qid] = QuestionResult(question_id=qid, parts=parts)

    return out
