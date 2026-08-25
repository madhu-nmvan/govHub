"""Shared "never trust the model" validation, used by both real-AI agents
that turn free-form input into candidate answers: the document extraction
graph (app/ai/extraction_graph.py) and the live chat interview graph
(app/ai/interview_graph.py). One rule set, so a value that's good enough to
accept from a document is held to exactly the same bar when it comes from a
typed chat message — same guard, same discipline, defined once.

Relevance scoring lives here too, for the same reason: `validate_matches` is
the one place both agents' output already passes through, so it is the one
place that can turn "the extractor's own self-reported confidence" into "an
independent judge's score" for every caller at once, in exactly one extra
model call per batch — see app/ai/relevance.py for why the scoring is
type-aware (closed types never need a call at all) and
app/ai/relevance_graph.py for the judge itself."""
from __future__ import annotations

from govhub.engine.ai.relevance import DETERMINISTIC_SCORE_BY_TYPE
from govhub.engine.ai.relevance_graph import judge_batch
from govhub.engine.question_bank import BankQuestion, value_matches_type


def _model_available() -> bool:
    """Is there a real provider behind `chat_completion` right now?

    Asked before spending a judge call rather than after: with the stub
    selected every judge call fails and lands on the 0.5 fallback, which would
    replace a closed type's correct by-construction score with a worse guess.
    """
    from govhub.engine.ai import settings

    provider = settings.current().provider
    return provider != "stub" and settings.is_configured(provider)


def _structurally_valid(value: object, q: BankQuestion) -> bool:
    """Type/option shape check only — never trust the model's own claim
    about what it captured, only what the question actually accepts.

    The rule itself lives in app/question_bank.py so the submitter's typed
    answers are held to exactly this bar too; see `value_matches_type`."""
    return value_matches_type(value, q.type, q.options)


def coerce_and_validate_match(match: dict, bank_by_id: dict[str, BankQuestion]) -> dict | None:
    """Re-checks one {questionId, value, confidence, evidence} model-returned
    match against the question's REAL declared type/options. Returns a
    normalized {questionId, value, relevanceScore, provenance} dict — with
    relevanceScore already filled in for closed types, `None` as a marker
    for "still needs the judge" on open ones (resolved by `validate_matches`
    right after) — or `None` outright if the match doesn't survive
    validation at all (unknown question, wrong type, an option the question
    doesn't actually offer, an empty value)."""
    qid = match.get("questionId")
    q = bank_by_id.get(qid)
    if q is None:
        return None
    value = match.get("value")
    if isinstance(value, str) and q.type in ("text", "date"):
        # A table row read as "Label | Value" sometimes gets extracted with
        # the separator still attached (e.g. "| Daniel Osei, Technical
        # Owner..." instead of "Daniel Osei") even when the model trims it
        # correctly for a near-identical question one line later — model
        # inconsistency, not a real answer starting with a pipe character.
        value = value.lstrip("|").strip()
    if not _structurally_valid(value, q):
        return None

    return {
        "questionId": qid,
        "value": value,
        "relevanceScore": DETERMINISTIC_SCORE_BY_TYPE.get(q.type),  # None => judge it, below
        # Closed types are on topic by construction: you cannot pick "Yes" or
        # an option off this question's own list and be answering a different
        # question. Only text/date can wander, and only those get judged.
        "onTopic": True,
        "provenance": (match.get("evidence") or "").strip()[:400],
    }


def validate_matches(raw_matches: list, bank_by_id: dict[str, BankQuestion]) -> list[dict]:
    out = []
    for m in raw_matches or []:
        if not isinstance(m, dict):
            continue
        v = coerce_and_validate_match(m, bank_by_id)
        if v is not None:
            out.append(v)

    # Judged in ONE batched call, never one call per match, so a document pass
    # or a chat turn that surfaces a dozen answers still costs one round trip.
    #
    # EVERY match is judged when a model is available, not just the open-ended
    # ones. A closed type is unambiguous about what was *picked* — that is why
    # its type alone settles `onTopic` — but it says nothing about whether the
    # document actually supports the pick. "Involves AI? No" cited against a
    # quote that never mentions AI is exactly the failure a per-answer score is
    # supposed to expose, and stamping it 0.9 because booleans are tidy hid it.
    # The judge sees the evidence and scores support against it.
    #
    # Without a configured model the old rule stands exactly as before: closed
    # types keep their by-construction score and only open ones are sent (where
    # they degrade to the honest 0.5). That keeps the stub path deterministic.
    to_judge = out if _model_available() else [v for v in out if v["relevanceScore"] is None]
    if to_judge:
        verdicts = judge_batch(
            [
                {
                    "ref": v["questionId"],
                    "question": bank_by_id[v["questionId"]].text,
                    "answer": str(v["value"]),
                    "evidence": v.get("provenance") or "",
                }
                for v in to_judge
            ]
        )
        for v in to_judge:
            verdict = verdicts[v["questionId"]]
            v["relevanceScore"] = verdict["score"]
            v["onTopic"] = verdict["onTopic"]

    return out


def question_bank_json(bank: list[BankQuestion]) -> list[dict]:
    """The question-bank shape every prompt in app/ai/ sends the model —
    id/text/type/options only, never anything answer-related."""
    return [
        {"questionId": q.question_id, "text": q.text, "type": q.type, "options": q.options or None} for q in bank
    ]
