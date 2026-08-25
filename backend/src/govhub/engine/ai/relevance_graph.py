"""
The real LLM-as-judge for open-ended answers: a small LangGraph, not a bare
function call, because the thing that makes a judge trustworthy is that it
retries on a malformed verdict instead of silently guessing.

    call_model --> validate --[all refs scored]--> END
                              --[unparseable, attempts left]--> call_model (retry)
                              --[still short some refs after retries]--> fallback --> END

Design choices, and why:

- ONE call per batch, not one per answer. `score_relevance` (app/ai/
  relevance.py) only ever routes here for genuinely open-ended (text/date)
  answers — closed types (boolean/select/multiselect/number) are scored
  deterministically, no model call at all. But a single chat turn or
  document pass can still surface several open-ended answers at once, and
  interview_graph.py's own design rule is ONE model call per turn for the
  extraction itself; asking the judge once per answer would silently
  multiply that. Batching keeps the judge to at most one extra call
  regardless of how many open-ended answers landed in this turn.
- The judge is a genuinely independent second opinion, not the extracting
  model grading its own homework: it never sees the extractor's own
  self-reported confidence, only the bare {question, answer} pair.
- Retries are bounded and cheap to reason about: a totally malformed
  response (bad JSON, wrong shape) gets one retry of the WHOLE batch; a
  response that's valid JSON but missing a ref or two degrades just those
  refs to a fallback score rather than re-paying for entries that already
  scored fine.
"""
from __future__ import annotations

import json
from typing import Any, TypedDict

from langgraph.graph import StateGraph, END

from govhub.engine.ai.llm import chat_completion

_SYSTEM_PROMPT = """You judge a submitter's answers against their paired governance intake
questions. For EACH item return TWO INDEPENDENT judgments — they are not the same thing and
must not be collapsed into one:

1. onTopic (boolean): does this answer ADDRESS THE QUESTION ASKED, at all? This is about
   subject matter and nothing else. A one-word answer is on topic if that word answers the
   question — "Deloitte" fully answers "who is the vendor?". Brevity, missing detail, poor
   writing and uncertainty are ALL still on topic. Return false ONLY when the answer is about
   something else entirely, is empty, or is a placeholder standing in for an answer
   ("n/a", "tbd", "see attached", "?", "will confirm later").

2. score (0.0-1.0): how well this answer is SUPPORTED.

   When an item carries `evidence` — text quoted from the submitter's own uploaded document,
   which is where the answer was read from — score how strongly that evidence supports THIS
   EXACT answer:
     1.0  the evidence states this answer outright.
     0.6  the evidence is about the right subject but does not actually establish this answer.
     0.2  the evidence does not support this answer.
     0.0  the evidence CONTRADICTS this answer.
   Judge the evidence in front of you, not how plausible the answer sounds on its own, and not
   whether the answer is a sensible thing to say. An answer of "No" backed by a quote that says
   nothing about the subject is unsupported, however reasonable "No" may be. This is the check
   that catches a document being misread, so be strict: if the quote does not contain the fact,
   the score is low.

   A quote that explains a general concept (what a technology category IS, a glossary
   definition, boilerplate about how something typically works) is NOT support for a claim
   that THIS submission uses, involves, or is described by it — score that 0.2 at most, same
   as evidence about the right subject that does not establish the answer, even though the
   quote itself is real and topically related. Only a passage making a specific statement
   about the submission itself counts as 1.0-level support.

   Same rule when the question names a SPECIFIC category (payment card data, biometric
   data, a named regulation) and the evidence only speaks to a DIFFERENT, merely adjacent
   category: "no PHI, PII, PFI, or member data" does not support a claim about payment card
   data — PCI-scoped data is its own category, not a synonym for any of those. Score that
   0.2 at most too, even though the quote is real and sounds like it is in the same
   neighborhood of "sensitive data" — it never actually names what the question asked about.

   When an item carries NO `evidence`, score how RELEVANT the answer is to the question — how
   much it is actually an answer to what was asked:
     1.0  exactly the kind of thing the question asked for, and it answers it.
     0.6  answers the question but leaves much of what was asked unaddressed.
     0.2  barely engages with the question.
     0.0  not an answer to this question at all — a placeholder, a joke, or a value of the
          wrong kind entirely ("yo mama" for a GOV Number, "asdf" for a contact email).
   Length is NOT the measure. A short answer that is precisely what was asked is a 1.0:
   "Deloitte" fully answers "who is the vendor?", and "Rachel Torres" fully answers "Business
   Owner Name". Judge whether the answer belongs to the question, not how much was typed. When
   the question asks for an identifier, a name, a date or an email, an answer that could not
   plausibly BE one of those is a 0.0 however confidently it is written.

   Never let a low score drag onTopic down.

Judge each item independently of the others. Respond with STRICT JSON only, exactly this
shape: {"scores": [{"ref": "...", "score": 0.0, "onTopic": true}, ...]} — one entry per item
you were given, in any order."""

_MAX_ATTEMPTS = 2
_FALLBACK_SCORE = 0.5  # honest "couldn't judge it" default, not a guess dressed up as one
# An unjudged answer is assumed to be ON topic. The alternative — treating a
# failed judge call as "off topic" — would make the assistant interrogate a
# submitter because OUR model call fell over, which is the worst possible way
# to spend their patience.
_FALLBACK_ON_TOPIC = True


class RelevanceState(TypedDict, total=False):
    items: list[dict[str, str]]  # [{ref, question, answer}]
    raw: str
    scores: dict[str, float]
    on_topic: dict[str, bool]
    attempts: int


def _build_user_prompt(items: list[dict[str, str]]) -> str:
    payload = []
    for it in items:
        entry = {"ref": it["ref"], "question": it["question"], "answer": it["answer"]}
        # Only sent when there IS one — an empty evidence field would read as
        # "the document said nothing", which is a different claim from "this
        # answer was not read out of a document at all".
        evidence = (it.get("evidence") or "").strip()
        if evidence:
            entry["evidence"] = evidence[:600]
        payload.append(entry)
    return json.dumps({"items": payload}, indent=2)


def _node_call_model(state: RelevanceState) -> RelevanceState:
    attempts = state.get("attempts", 0) + 1
    try:
        raw = chat_completion(
            _SYSTEM_PROMPT,
            _build_user_prompt(state["items"]),
            json_mode=True,
            # A verdict row is ~30 tokens; 120 with a floor leaves room for the
            # envelope and pretty-printing. Scoring is a direct judgment call,
            # not analysis — "low" keeps a per-answer save feeling instant.
            max_tokens=max(240, 120 * len(state["items"])),
            thinking="low",
        )
    except Exception:
        raw = ""
    return {"raw": raw, "attempts": attempts}


def _node_validate(state: RelevanceState) -> RelevanceState:
    refs = {it["ref"] for it in state["items"]}
    scores: dict[str, float] = {}
    on_topic: dict[str, bool] = {}
    try:
        parsed = json.loads(state.get("raw") or "")
        for entry in parsed.get("scores", []):
            ref = entry.get("ref")
            if ref in refs:
                scores[ref] = round(max(0.0, min(float(entry.get("score", 0)), 1.0)), 4)
                # Absent or non-boolean => on topic. Only an explicit `false`
                # sends a submitter back round for another go at a question.
                on_topic[ref] = entry.get("onTopic") is not False
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return {"scores": scores, "on_topic": on_topic}


def _route(state: RelevanceState) -> str:
    refs = {it["ref"] for it in state["items"]}
    if set(state.get("scores", {})) >= refs:
        return "done"
    if state.get("attempts", 0) < _MAX_ATTEMPTS:
        return "retry"
    return "fallback"


def _node_fallback(state: RelevanceState) -> RelevanceState:
    refs = {it["ref"] for it in state["items"]}
    scores = dict(state.get("scores", {}))
    on_topic = dict(state.get("on_topic", {}))
    for ref in refs - set(scores):
        scores[ref] = _FALLBACK_SCORE
        on_topic[ref] = _FALLBACK_ON_TOPIC
    return {"scores": scores, "on_topic": on_topic}


def build_relevance_graph():
    graph = StateGraph(RelevanceState)
    graph.add_node("call_model", _node_call_model)
    graph.add_node("validate", _node_validate)
    graph.add_node("fallback", _node_fallback)

    graph.set_entry_point("call_model")
    graph.add_edge("call_model", "validate")
    graph.add_conditional_edges(
        "validate", _route, {"done": END, "retry": "call_model", "fallback": "fallback"}
    )
    graph.add_edge("fallback", END)
    return graph.compile()


_compiled_graph = None


def judge_batch(items: list[dict[str, str]]) -> dict[str, dict]:
    """Both judgments, in one call: {ref: {"score": float, "onTopic": bool}}.

    `ref` is caller-chosen (a questionId works fine) and just has to be unique
    within the batch. Every input item gets an entry — never a partial result,
    so callers never have to null-check.

    The two verdicts are deliberately independent. `score` says how complete
    an answer is and drives display and sorting; `onTopic` says only whether
    it answered the question that was asked, and is the ONLY one the interview
    is allowed to re-ask on. Routing on `score` would mean badgering someone
    who wrote "Deloitte" instead of a paragraph, which is not a governance
    problem — it's a formatting preference.
    """
    if not items:
        return {}
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_relevance_graph()
    result: RelevanceState = _compiled_graph.invoke({"items": items})
    scores = dict(result.get("scores", {}))
    on_topic = dict(result.get("on_topic", {}))
    return {
        it["ref"]: {
            "score": scores.get(it["ref"], _FALLBACK_SCORE),
            "onTopic": on_topic.get(it["ref"], _FALLBACK_ON_TOPIC),
        }
        for it in items
    }


def judge_relevance_batch(items: list[dict[str, str]]) -> dict[str, float]:
    """Scores only — the long-standing signature, unchanged.

    Kept as-is because the document extractor and every score consumer
    downstream (the ledger, bulk-confirm-above-threshold, the reviewer's
    per-answer percentage) were built against it and mean exactly what they
    meant before. Callers that also need the on-topic verdict call
    `judge_batch` instead; there is one model call either way.
    """
    return {ref: v["score"] for ref, v in judge_batch(items).items()}
