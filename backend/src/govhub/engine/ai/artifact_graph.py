"""Artifact matching: deciding whether a document the submitter already
uploaded IS the artifact a governance team is asking for.

WHY THIS IS NOT extraction_graph.py. Those two agents look similar and are
not. Extraction asks *"what does this text say the answer is?"* — it mines a
document for a fact (`D.3 = vendor cloud`). A team artifact question asks
something categorically different: *"do you have this document?"* The team
does not want a sentence about a PowerPoint, it wants the PowerPoint. Running
the extraction agent at a request for "GOV Intake and the PPT" produces, at
best, a prose description of a deck — which is not the deck, and which the
relevance judge then scores as vague text. The two questions need two agents.

So this agent reasons over the CATALOG of uploaded documents (filename, type,
and a text excerpt of each) rather than over one document's full text, and
returns a per-requirement verdict: which uploaded document satisfies it, how
confident, and one line of why. That shape matters — a requirement like
"PIA Intake PIA Presentation Deck PIA Schedule" names three artifacts, and
the honest answer can be "the deck is here, the schedule is not".

Deliberately conservative. A team's artifact list is a compliance
requirement, so a false "yes, you already provided that" is far more damaging
than a false "please attach this" — the first silently ships an incomplete
package to a reviewer who will bounce it days later, the second costs the
submitter one upload. Every prompt rule below is pushed in that direction,
and `MIN_CONFIDENCE` gates on top.
"""
from __future__ import annotations

import json
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from govhub.engine.ai.llm import chat_completion

# Below this a FULL match is dropped entirely and the submitter is asked
# normally. Set high on purpose: see the module docstring on why a false
# positive costs more than a false negative here.
MIN_CONFIDENCE = 0.7

# The floor for a PARTIAL match, which is a different claim and needs a
# different bar. "Your deck covers this, the GOV Intake form is still missing"
# is useful precisely because the model is unsure the requirement is met — it
# is not asserting the requirement is satisfied, it is naming the gap. Held
# above zero only so a verdict the model has no confidence in at all still
# falls through to asking the submitter directly.
MIN_PARTIAL_CONFIDENCE = 0.25

# Per document, in the catalog prompt. Enough for the model to recognise what
# a deck IS (title slide, agenda, section headers all land inside this) without
# paying for the full body of every file on every sweep.
EXCERPT_CHARS = 3000


class ArtifactState(TypedDict, total=False):
    requirements: list[dict]  # [{questionId, text, teamNames}]
    documents: list[dict]  # [{documentId, filename, docType, text}]
    matches: list[dict]


_SYSTEM_PROMPT = """You decide whether documents a user has ALREADY UPLOADED satisfy a governance team's artifact requirement.

You are given REQUIREMENTS (what each governance team asks the submitter to attach) and DOCUMENTS (files the submitter already uploaded, with an excerpt of each).

For each requirement, decide: do the uploaded documents satisfy it?

Return JSON exactly:
{"matches": [{"questionId": "...", "documentIds": ["..."], "confidence": 0.0, "satisfied": "full"|"partial", "reason": "...", "summary": "..."}]}

RULES — read carefully, they are the whole job:
1. Match on WHAT THE DOCUMENT IS, not on whether it mentions the topic. A requirement for "Solution Summary PPT" is satisfied by an uploaded solution-overview deck. It is NOT satisfied by a Word document that merely discusses the solution.
2. A requirement naming SEVERAL artifacts (e.g. "PIA Intake, PIA Presentation Deck, PIA Schedule") is "full" only if the uploads cover ALL of them. If they cover some, say "partial" and name the missing ones in `reason`.
3. NEVER match on topic overlap alone. Governance documents all discuss the same project; that is not evidence that one IS the artifact requested.
4. Requirements for an IDENTIFIER, not a document — "APM Number", "SIR Number" — are satisfied only if the actual value appears in a document's text. Put that value in `summary` (e.g. "APM-104276").
5. If a requirement is conditional ("if applicable", "only as needed") and the documents show it does not apply, return it with satisfied "full", confidence high, and a `reason` explaining why it does not apply.
6. Omit any requirement you cannot confidently match. An omission means "ask the submitter" — that is a SAFE, cheap outcome. A wrong match ships an incomplete package to a reviewer. When genuinely unsure, OMIT.
7. `confidence` is 0.0-1.0, your honest probability that a reviewer on that team would accept these uploads as meeting the requirement.
8. `summary` states ONLY what IS being provided, e.g. "FlowDesk Solution Overview deck (attached) - covers problem, solution, data and APM details." Never write it as a question or a hedge, and never mention what is missing — that belongs in `reason` and is added separately.
9. `reason` for a "partial" names ONLY what is still missing, as a noun phrase the submitter can act on, e.g. "GOV Intake form". Do not restate what was provided.
"""


def _catalog_prompt(documents: list[dict]) -> str:
    out = []
    for d in documents:
        text = (d.get("text") or "")[:EXCERPT_CHARS]
        out.append(
            f"--- documentId: {d['documentId']}\n"
            f"filename: {d['filename']}\n"
            f"type: {d.get('docType')}\n"
            f"excerpt:\n{text}\n"
        )
    return "\n".join(out)


def _requirements_prompt(requirements: list[dict]) -> str:
    return json.dumps(
        [
            {
                "questionId": r["questionId"],
                "requirement": r["text"],
                "askedBy": r.get("teamNames") or [],
            }
            for r in requirements
        ],
        indent=2,
    )


def node_match(state: ArtifactState) -> dict:
    user_prompt = (
        f"REQUIREMENTS:\n{_requirements_prompt(state['requirements'])}\n\n"
        f"DOCUMENTS ALREADY UPLOADED:\n{_catalog_prompt(state['documents'])}"
    )
    try:
        raw = chat_completion(_SYSTEM_PROMPT, user_prompt, json_mode=True, max_tokens=1500, thinking="high")
    except Exception:
        # Same contract as every other agent in this layer: a model or network
        # failure means "we learned nothing", never a failed request. The
        # submitter is simply asked the question normally.
        raw = '{"matches": []}'

    try:
        parsed = json.loads(raw)
        matches = parsed.get("matches") or []
    except (json.JSONDecodeError, AttributeError):
        matches = []

    return {"matches": _validate(matches, state)}


# Filler that carries no claim. Without this, padding an echo with two joining
# words ("The X, Y and Z.") reads as novel content and slips the guard.
_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "are", "was", "were", "has",
    "have", "all", "any", "our", "its", "from", "will", "been", "both", "plus",
    "also", "included", "including", "provided", "attached", "required",
}


def _norm(s: str) -> set[str]:
    words = "".join(c if c.isalnum() else " " for c in s.lower()).split()
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _echoes(summary: str, requirement: str) -> bool:
    """True when the summary is essentially the requirement restated.

    Word-set containment rather than string equality, because the echo comes
    back lightly reworded ("GOVHub Intake and the Solution PPT" for a
    requirement reading the same). A real answer says something the
    requirement does not — a filename, a value, or why it does not apply — so
    it always carries words of its own.
    """
    req = _norm(requirement.split(":", 1)[-1])
    summ = _norm(summary)
    if not req or not summ:
        return False
    novel = summ - req
    # A token carrying a digit is content, never filler: "APM-104276" answers
    # a requirement that merely says "APM Number", and rejecting it as an echo
    # would throw away exactly the identifier rule 4 asks the model to find.
    if any(any(c.isdigit() for c in w) for w in novel):
        return False
    return len(novel) <= 1


def _validate(matches: list[Any], state: ArtifactState) -> list[dict]:
    """Never trust the model's ids. A hallucinated questionId or documentId
    silently answering a real governance question is exactly the failure this
    whole module is written to avoid."""
    valid_q = {r["questionId"] for r in state["requirements"]}
    valid_d = {d["documentId"] for d in state["documents"]}
    out: list[dict] = []

    for m in matches:
        if not isinstance(m, dict):
            continue
        qid = m.get("questionId")
        if qid not in valid_q:
            continue
        doc_ids = [d for d in (m.get("documentIds") or []) if d in valid_d]

        try:
            confidence = float(m.get("confidence", 0.0))
        except (TypeError, ValueError):
            continue

        satisfied_claim = m.get("satisfied")
        if satisfied_claim not in ("full", "partial"):
            satisfied_claim = "partial"

        # The gate applies to a FULL claim only.
        #
        # It used to run over every verdict, ahead of the partial branch
        # below, and that made the partial branch unreachable for the exact
        # case it was written for. `confidence` is defined in the prompt as
        # "your honest probability that a reviewer would accept these uploads
        # as meeting the requirement" — for a requirement that is half met,
        # an honest answer is necessarily low, so every genuine partial was
        # scored under 0.7 and dropped. Observed live: a submitter uploaded
        # the deck for "GOV Intake and the PPT", the model returned
        # {satisfied: partial, confidence: 0.4, reason: "GOV Intake form"},
        # and the submitter was shown the cold original question as though
        # nothing had been attached.
        #
        # A partial is MORE useful the less confident it is — the whole
        # message is "here is what is still missing" — so gating it on high
        # confidence inverts its value. It is capped at 0.4 below, which puts
        # it under the low-relevance threshold and renders it as an explicitly
        # incomplete amber answer needing confirmation, never a green tick.
        if satisfied_claim == "full" and confidence < MIN_CONFIDENCE:
            continue
        if satisfied_claim == "partial" and confidence < MIN_PARTIAL_CONFIDENCE:
            continue

        summary = str(m.get("summary") or "").strip()
        if not summary:
            continue
        # Reject the requirement echoed back as its own answer. A model under
        # pressure to produce a summary will happily return "Solution Summary
        # PPT (Data Flow Diagram), APM Number" as the ANSWER to the question
        # asking for exactly that — which asserts nothing, but would mark a
        # governance requirement satisfied. Observed live before this guard.
        requirement = next(
            (r["text"] for r in state["requirements"] if r["questionId"] == qid), ""
        )
        if _echoes(summary, requirement):
            continue

        satisfied = satisfied_claim
        reason = str(m.get("reason") or "").strip()
        if satisfied == "partial":
            # A partial match is the dangerous case: "GOV Intake and the PPT"
            # met by a deck alone is genuinely useful information, but if it
            # lands as a confident answer the submitter is never asked for the
            # other half and an incomplete package reaches a reviewer who
            # bounces it days later. So it is recorded (the work is not lost,
            # and it pre-fills the answer) but deliberately scored below the
            # low-relevance threshold, which is what drives the warning
            # treatment in the ledger — the submitter is shown an amber,
            # explicitly-incomplete answer rather than a green tick.
            summary = f"{summary} — STILL NEEDED: {reason}" if reason else f"{summary} — INCOMPLETE"
            confidence = min(confidence, 0.4)

        # Rule 4/5 cases legitimately have no document behind them — an
        # identifier read out of a file, or a conditional requirement that
        # does not apply. Those stay; only a "full" claim with no document and
        # no explanation is incoherent enough to drop.
        if not doc_ids and satisfied == "full" and not reason:
            continue

        out.append(
            {
                "questionId": qid,
                "documentIds": doc_ids,
                "value": summary,
                "confidence": round(min(max(confidence, 0.0), 1.0), 4),
                "satisfied": satisfied,
                "reason": reason,
            }
        )
    return out


def build_artifact_graph():
    graph = StateGraph(ArtifactState)
    graph.add_node("match", node_match)
    graph.set_entry_point("match")
    graph.add_edge("match", END)
    return graph.compile()


_compiled = None


def run_artifact_matching(requirements: list[dict], documents: list[dict]) -> list[dict]:
    """Match uploaded documents against team artifact requirements.

    Returns [{questionId, documentIds, value, confidence, satisfied, reason}].
    Returns [] when there is nothing to match or the model gives nothing
    usable — the caller then just asks the submitter.
    """
    global _compiled
    if not requirements or not documents:
        return []
    if any(d.get("text") for d in documents) is False:
        return []
    if _compiled is None:
        _compiled = build_artifact_graph()
    result = _compiled.invoke({"requirements": requirements, "documents": documents})
    return result.get("matches") or []
