"""Relevance scoring and clarification framing — the two small AI-derived
judgments that sit outside the two big agents (interview, extraction).

Relevance scoring is deliberately type-aware, not value-aware: a question's
TYPE decides whether there is anything for a judge to weigh at all.
- boolean / select / multiselect: the answer is constrained to the
  question's own option set. There is no vaguer or more specific way to pick
  "Yes" or one of three listed options — it is unambiguous by construction,
  so no model call happens.
- number: same reasoning — a concrete figure isn't "vague".
- text / date: genuinely open-ended. A submitter can type "n/a" to a text
  question in a way they cannot to a Yes/No or a closed list, so this is the
  one case actually worth an independent judgment call — see
  app/ai/relevance_graph.py, a real (batched, retryable) LangGraph, not a
  bare function, because a judge that never double-checks its own output on
  a malformed response isn't much of a judge.

Clarification framing stays a single bounded call with no branching, so it
stays a plain function rather than a graph of its own."""
from __future__ import annotations

from typing import Any

from govhub.engine.ai.llm import chat_completion
from govhub.engine.ai.relevance_graph import judge_relevance_batch

_CLARIFY_SYSTEM_PROMPT = """You rephrase an internal governance reviewer's clarification
request into one plain-language sentence a non-technical submitter can act on
immediately, without changing what is actually being asked. No preamble, no
apology, no "please" padding — just the clear question. Respond with plain text
only, no JSON, no quotes."""

# Closed types are scored by construction, never by a model call — see the
# module docstring. These constants are the single source of truth for that
# mapping; app/ai/matching.py imports them directly for the batch path.
DETERMINISTIC_SCORE_BY_TYPE: dict[str, float] = {
    "boolean": 0.9,
    "number": 0.85,
    "select": 0.95,
    "multiselect": 0.95,
}
OPEN_ENDED_TYPES = {"text", "date"}


def _answer_text(answer_value: Any) -> str:
    if isinstance(answer_value, list):
        return ", ".join(str(v) for v in answer_value)
    return str(answer_value).strip()


def score_relevance_via_model(answer_value: Any, question_text: str = "", question_type: str = "text") -> float:
    """Single-answer entry point — used where batching doesn't apply
    (post-dispatch clarifications, which are always one answer at a time).
    For the batched path (a chat turn or a document pass, either of which
    can surface several open-ended answers at once), call
    `judge_relevance_batch` directly instead — see app/ai/matching.py."""
    if answer_value is None:
        return 0.0
    fixed = DETERMINISTIC_SCORE_BY_TYPE.get(question_type)
    if fixed is not None:
        return fixed
    text = _answer_text(answer_value)
    if not text:
        return 0.0
    scores = judge_relevance_batch([{"ref": "answer", "question": question_text, "answer": text}])
    return scores["answer"]


def frame_clarification_via_model(question_text: str) -> str:
    raw = chat_completion(_CLARIFY_SYSTEM_PROMPT, question_text, json_mode=False, max_tokens=150, thinking="low")
    return raw.strip() or question_text
