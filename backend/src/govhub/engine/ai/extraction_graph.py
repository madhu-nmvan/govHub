"""
The real extraction agent: a LangGraph StateGraph that turns an uploaded
document into validated candidate answers for the Round 1 (and eventually
Round 2) question bank.

Graph shape:

    load_text --> has_text? --[no]--> empty_result --> END
                       |
                     [yes]
                       v
                  call_model --> validate_matches --> END

Design choices, and why:

- `load_text` / `has_text` is a real conditional edge, not decoration: a
  scanned/image-only PDF (no OCR in this local build) produces "" from
  text_extraction.py, and there is no point spending a real model call (real
  tokens, real latency, real $) reasoning over nothing. This is the kind of
  guard a hand-rolled "call the API and hope" script tends to skip.
- The model is asked for ONE thing only: which of these known questions does
  this text answer, with what value and what evidence. It is never asked to
  invent a question, never asked to decide routing, never asked to produce
  free-form prose that downstream code has to re-parse loosely. Structured
  JSON in, structured JSON out.
- `validate_matches` never trusts the model's output as-is: every match is
  re-checked against the question's actual declared type/options from the
  real question bank (BankQuestion) before it's allowed to become a prefill.
  A model that returns a value outside a select's options, a non-boolean for
  a boolean question, or a questionId that doesn't exist gets that one match
  dropped, not the whole extraction. This mirrors the same "never let an LLM
  phase skip a guard" discipline CLAUDE.md already establishes for the
  human-facing gates.
- Confidence -> relevanceScore is the model's own stated confidence, clamped
  to [0, 1] and never taken above 0.95 (a document match is corroborating
  evidence, not certainty). An extracted answer is stored with
  source="doc_extracted" alongside that score and its evidence, so it stays
  visibly distinct from something the submitter typed and can be overwritten
  by simply answering the question again.
"""
from __future__ import annotations

import json
import os
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from typing import Any, Callable, TypedDict

from langgraph.graph import StateGraph, END

from govhub.engine.question_bank import BankQuestion
from govhub.engine.ai.llm import chat_completion
from govhub.engine.ai.matching import (
    _model_available,
    coerce_and_validate_match,
    question_bank_json,
    validate_matches,
)
from govhub.engine.ai.relevance_graph import judge_batch
from govhub.engine.ai.local_extraction import extract_local_matches
from govhub.engine.ai.text_extraction import extract_text

_MAX_DOCUMENT_CHARS = 24_000  # keep the prompt (and the bill) bounded
_MODEL_ATTEMPTS = 2
logger = logging.getLogger(__name__)


class ExtractionState(TypedDict, total=False):
    file_path: str
    doc_type: str
    filename: str
    question_bank: list[BankQuestion]
    document_text: str
    temperature: float
    raw_model_json: str
    prefills: list[dict[str, Any]]


def _node_load_text(state: ExtractionState) -> ExtractionState:
    # Already-extracted text wins. A re-sweep (documents uploaded during
    # intake, re-examined once team questions appear) has the text on the
    # checkpoint and no longer has the file path — re-reading from disk would
    # be both wasteful and, after a restart, impossible.
    pre = state.get("document_text")
    if pre:
        return {"document_text": pre[:_MAX_DOCUMENT_CHARS]}
    text = extract_text(state["file_path"], state["doc_type"])
    return {"document_text": text[:_MAX_DOCUMENT_CHARS]}


def _has_text(state: ExtractionState) -> str:
    return "call_model" if state.get("document_text", "").strip() else "empty_result"


def _node_empty_result(_state: ExtractionState) -> ExtractionState:
    return {"prefills": []}


def _question_bank_prompt(bank: list[BankQuestion]) -> str:
    return json.dumps(question_bank_json(bank), indent=2)


_SYSTEM_PROMPT = """You are an extraction agent for a healthcare governance intake form.
You will be given the raw text of a submitted document (a project charter, architecture
deck, or data inventory) and a fixed list of intake questions with their id, text, type,
and — for select/multiselect/boolean — their allowed values.

Your ONLY job: find questions from the list that this document's text directly and
unambiguously answers. For each one, return the matching value and a short verbatim (or
near-verbatim) quote from the document as evidence.

Hard rules:
- Only include a question if the text gives real, specific evidence — never guess, never
  infer from silence, never use general knowledge about the topic.
- Your evidence quote MUST come from THIS document's text, copied out of it — not
  recalled, not reconstructed from what such a document usually says. If you cannot point
  to the exact place in the text below where the words came from, do not include the match.
- A document section that explains a general concept (e.g. a slide defining what "agentic
  AI" is, a glossary, boilerplate about a technology category) is NOT evidence that THIS
  submission uses, involves, or is described by that concept — only a passage that makes a
  specific claim about THIS solution counts. If the document's own specific statement
  elsewhere contradicts the general explainer (e.g. a glossary slide about AI agents next to
  an explicit "this solution has no AI agents"), the specific statement about the solution
  wins; do not extract from the glossary/explainer passage.
- A question naming a SPECIFIC category (payment card data, biometric data, genetic data,
  a named regulation) is answered only by text that actually says something about THAT
  category by name — never by a blanket statement about a DIFFERENT category, even an
  adjacent or broader-sounding one. "No PHI, PII, PFI, or member data" does not establish
  "no payment card data" — payment card / PCI-scoped data is its own named category and
  none of those acronyms is it, however similar the sentence sounds. If the document never
  names the specific category the question asks about, that question has no evidence here
  — do not borrow a neighboring privacy/compliance statement to cover it.
- The value you return MUST be valid for that question's type:
  - boolean -> true or false (JSON booleans, not strings)
  - select -> exactly one of that question's listed options, verbatim
  - multiselect -> a JSON array of one or more of that question's listed options, verbatim
  - text / number / date -> a plain value taken from the document
- confidence is your own 0.0-1.0 estimate of how directly the text supports this exact
  value (not how important the question is).
- Do not include a question you are not answering. Do not pad the list.

Respond with STRICT JSON only, no prose, no markdown fences, exactly this shape:
{"matches": [{"questionId": "...", "value": <...>, "confidence": 0.0, "evidence": "..."}]}
If nothing in the document answers any question, respond {"matches": []}.
"""


def _node_call_model(state: ExtractionState) -> ExtractionState:
    # Pass 0 runs at temperature 0 — the model's single best reading. Later
    # passes are nudged off zero ON PURPOSE: identical sampling would return
    # a near-identical answer and the union below would gain nothing. This is
    # standard self-consistency, and it is safe here precisely because every
    # pass is filtered independently — a warmer sample cannot smuggle anything
    # past validate_matches or the grounding check.
    temperature = float(state.get("temperature") or 0.0)
    user_prompt = (
        f"DOCUMENT TEXT:\n{state['document_text']}\n\n"
        f"QUESTIONS:\n{_question_bank_prompt(state['question_bank'])}"
    )
    raw = ""
    last_error: Exception | None = None
    for _attempt in range(_MODEL_ATTEMPTS):
        try:
            # Extraction is the analysis-heavy call: a full document against a
            # 25-question batch. Worth real deliberation, and a bigger visible
            # budget so a match-rich document never truncates the JSON.
            candidate = chat_completion(
                _SYSTEM_PROMPT,
                user_prompt,
                json_mode=True,
                temperature=temperature,
                max_tokens=3000,
                thinking="high",
            )
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and isinstance(parsed.get("matches"), list):
                raw = candidate
                break
            last_error = ValueError("model response did not contain a matches array")
        except Exception as exc:
            last_error = exc
    if not raw:
        # Do not leak document text or credentials into logs. The exception
        # class/message is enough to diagnose DNS, model-name and JSON issues.
        logger.warning(
            "Document extraction model failed for %s after %s attempts: %s",
            state.get("filename") or "uploaded document",
            _MODEL_ATTEMPTS,
            last_error or "empty response",
        )
        raw = '{"matches": []}'
    return {"raw_model_json": raw}


def _normalize_for_comparison(text: str) -> str:
    """Collapse whitespace and normalize the handful of characters real
    documents and model output disagree on (curly vs straight quotes,
    non-breaking spaces) so a genuine near-verbatim quote isn't rejected over
    formatting alone."""
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


def _evidence_is_grounded(evidence: str, document_text: str) -> bool:
    """Is this evidence actually IN the document, not just plausible?

    The extraction prompt asks for "a short verbatim (or near-verbatim)
    quote" — it never asks the model to prove the quote is real, and nothing
    downstream checked that it was. That gap is exactly how a fabricated
    citation got through once already: a match whose evidence was a real,
    coherent, on-topic sentence that simply never appeared anywhere in the
    uploaded document (it was, in fact, lifted from unrelated reference
    text this question's own definition never shows the model — see
    app/ai/matching.py:question_bank_json, which sends only id/text/type/
    options, not rationale). The judge that runs after this (relevance_graph.
    judge_batch) only ever sees the extractor's self-reported evidence, never
    the source document, so it cannot catch this either — it can only ask
    "does this quote support this answer," never "is this quote real."

    This is the one check that can: it has the actual document text, so it
    is the only place fabrication is even detectable. Exact substring match
    would reject genuine "near-verbatim" quotes over trivial rewording, so
    instead this requires evidence to share one long enough contiguous run
    of characters with the document — real enough to have been read out of
    it, permissive enough to survive minor paraphrasing.
    """
    evidence_norm = _normalize_for_comparison(evidence)
    if len(evidence_norm) < 8:
        # Too short for a meaningful match either way; do not let this check
        # silently veto a terse but genuine extraction (e.g. an ID or a
        # single word quoted as its own evidence).
        return True
    document_norm = _normalize_for_comparison(document_text)
    match = SequenceMatcher(None, evidence_norm, document_norm, autojunk=False).find_longest_match(
        0, len(evidence_norm), 0, len(document_norm)
    )
    # Grounded if the longest shared run covers most of a short quote, or a
    # substantial absolute chunk of a longer one — a paraphrase still shares
    # long runs with its source; a fabrication generally shares none.
    return match.size >= min(30, max(8, int(len(evidence_norm) * 0.6)))


def _node_validate_matches(state: ExtractionState) -> ExtractionState:
    bank_by_id = {q.question_id: q for q in state["question_bank"]}
    try:
        parsed = json.loads(state.get("raw_model_json") or "{}")
        matches = parsed.get("matches", [])
        if not isinstance(matches, list):
            matches = []
    except (json.JSONDecodeError, AttributeError):
        matches = []
    model_prefills = validate_matches(matches, bank_by_id)

    # Drop anything whose evidence cannot actually be found in the document
    # that was extracted from. `validate_matches` already checked the VALUE
    # against the question's real type/options; this is the same discipline
    # applied to the EVIDENCE, which nothing checked before — see
    # _evidence_is_grounded's own docstring for why that gap mattered. A
    # match this drops is one the model could not actually point to in the
    # text; better to leave the question unanswered than record a value
    # backed by a citation that does not exist.
    document_text = state.get("document_text") or ""
    ungrounded = [
        p for p in model_prefills
        if p.get("provenance") and not _evidence_is_grounded(p["provenance"], document_text)
    ]
    ungrounded_ids = {p["questionId"] for p in ungrounded}
    if ungrounded_ids:
        logger.warning(
            "Dropped %d extraction match(es) with ungrounded evidence for %s: %s",
            len(ungrounded_ids),
            state.get("filename") or "uploaded document",
            sorted(ungrounded_ids),
        )
    model_prefills = [p for p in model_prefills if p["questionId"] not in ungrounded_ids]

    # The provider is the broad semantic reader; this local pass guarantees
    # that literal, schema-constrained facts do not disappear merely because
    # the provider timed out or returned malformed JSON. Model results win on
    # conflicts. The fallback only fills still-missing closed questions and
    # quotes the exact document line as provenance.
    local_matches = extract_local_matches(
        state.get("document_text") or "", state["question_bank"]
    )
    local_prefills = []
    for match in local_matches:
        prefill = coerce_and_validate_match(match, bank_by_id)
        if prefill is None:
            continue
        if prefill["relevanceScore"] is None:
            prefill["relevanceScore"] = round(
                max(0.0, min(float(match.get("confidence", 0.8)), 0.95)), 4
            )
        local_prefills.append(prefill)

    # Model wins on conflicts, as the comment above has always said it should.
    # It briefly did not: the merge kept whichever side carried the higher
    # score, which was a reasonable tiebreak while BOTH numbers were
    # by-construction constants. They are not any more — the model's score is
    # now a judged measure of how well the cited evidence supports the value,
    # so a match the judge scored 0.2 ("that quote does not say this") would
    # lose to a regex line at a flat 0.9 and take the warning with it. Highest
    # number wins is the wrong rule once one of the numbers means something.
    merged = {prefill["questionId"]: prefill for prefill in model_prefills}
    local_only = [p for p in local_prefills if p["questionId"] not in merged]
    for prefill in local_only:
        merged[prefill["questionId"]] = prefill

    # The local pass quotes the exact document line it matched, so those are
    # judgeable on the same footing as the model's own. Judged here rather
    # than inside the local extractor so the fallback still stands on its own
    # when there is no provider — it keeps its rule confidence then, which is
    # the whole point of it being provider-independent.
    if local_only and _model_available():
        verdicts = judge_batch(
            [
                {
                    "ref": p["questionId"],
                    "question": bank_by_id[p["questionId"]].text,
                    "answer": str(p["value"]),
                    "evidence": p.get("provenance") or "",
                }
                for p in local_only
            ]
        )
        for p in local_only:
            verdict = verdicts.get(p["questionId"])
            if verdict is not None:
                p["relevanceScore"] = verdict["score"]
                p["onTopic"] = verdict["onTopic"]

    return {"prefills": list(merged.values())}


def build_extraction_graph():
    graph = StateGraph(ExtractionState)
    graph.add_node("load_text", _node_load_text)
    graph.add_node("empty_result", _node_empty_result)
    graph.add_node("call_model", _node_call_model)
    graph.add_node("validate_matches", _node_validate_matches)

    graph.set_entry_point("load_text")
    graph.add_conditional_edges("load_text", _has_text, {"call_model": "call_model", "empty_result": "empty_result"})
    graph.add_edge("call_model", "validate_matches")
    graph.add_edge("validate_matches", END)
    graph.add_edge("empty_result", END)
    return graph.compile()


_compiled_graph = None


# Questions per model call. Round two asks 160+ team questions; putting them
# all in one prompt is what made a single upload take 110 seconds, and past a
# few dozen the model's recall drops sharply — it starts skimming the list
# rather than considering each entry against the text. Batches of this size
# stay well inside the context budget and are answered carefully.
BATCH_SIZE = 25

# How many independent readings of each batch to take before merging.
#
# A single reading is not a stable measurement. Two runs over BYTE-IDENTICAL
# documents returned 58 and 47 answers, overlapping on only 46 — each found
# real, grounded matches the other missed, and neither alone reached the union
# of the two. That gap is sampling noise, not a difference in the documents,
# and no amount of prompt work removes it.
#
# So read more than once and keep everything that survives. This is ordinary
# self-consistency, and it is safe rather than merely optimistic BECAUSE every
# pass is filtered independently: each one runs the full graph, so each match
# is type-checked against its question and its evidence is verified against
# the document before it can reach the merge. A union of two filtered passes
# is strictly better evidence than one, never weaker.
#
# Cost is linear — N passes is N times the calls — which is why the default is
# modest and lives in config rather than being hard-coded per document.
EXTRACTION_PASSES = max(1, int(os.environ.get("SUBMITTER_EXTRACTION_PASSES", "2")))

# Temperature for passes after the first. Pass 0 stays at 0.0.
EXTRACTION_PASS_TEMPERATURE = float(os.environ.get("SUBMITTER_EXTRACTION_PASS_TEMPERATURE", "0.3"))

# Batches in flight at once. The document text is identical across batches, so
# these are genuinely independent calls; the cap keeps a 160-question sweep
# from opening 7 sockets at once against a rate-limited deployment.
MAX_PARALLEL = 4


def _run_one_batch(
    file_path: str,
    doc_type: str,
    filename: str,
    batch: list[BankQuestion],
    document_text: str = "",
    temperature: float = 0.0,
) -> list[dict]:
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_extraction_graph()
    result: ExtractionState = _compiled_graph.invoke(
        {
            "file_path": file_path,
            "doc_type": doc_type,
            "filename": filename,
            "question_bank": batch,
            "document_text": document_text,
            "temperature": temperature,
        }
    )
    return result.get("prefills", [])


def plan_batches(question_bank: list[BankQuestion]) -> int:
    """How many model calls `run_extraction` will make for this bank.

    Exposed so the caller can publish the denominator BEFORE the work starts.
    A progress bar that learns its total only once the work is finished is
    not a progress bar, and duplicating `ceil(len/BATCH_SIZE)` at the call
    site would silently drift the moment BATCH_SIZE changed.
    """
    if not question_bank:
        return 0
    # Times EXTRACTION_PASSES: a pass is a full set of model calls, and
    # `on_batch` fires once per call. Leaving this at the batch count alone
    # would have the bar reach 100% halfway through the first pass and then
    # keep ticking — the exact failure this function's docstring exists to
    # prevent, reintroduced by the change that added passes.
    batches = (len(question_bank) + BATCH_SIZE - 1) // BATCH_SIZE
    return batches * EXTRACTION_PASSES


def _merge_passes(prefills: list[dict]) -> list[dict]:
    """Collapse several independent readings into one answer per question.

    Every prefill reaching here has already survived its own pass in full:
    validated against the question's type and options, and its evidence
    verified as really present in the document. So this is a merge, not a
    second filter — it decides which of several ALREADY-TRUSTWORTHY readings
    to keep, and never lets a match in that a single pass would have rejected.

    Two cases:

    AGREEMENT — the passes found the same value. That is corroboration, and
    the reading kept is the one whose evidence the judge scored highest, since
    the claim is identical and only the citation differs.

    DISAGREEMENT — the passes read different values for the same question.
    That is a real signal of ambiguity in the document, and the honest
    resolution is the better-evidenced reading, so the highest judged score
    wins. It is logged, because a question the model reads two ways is worth
    knowing about and is exactly what a reviewer should look at first.

    Deliberately NOT done here: inventing a confidence bonus for agreement.
    The score means "how well does the cited evidence support this value", and
    two passes agreeing does not change how well a quote supports a claim.
    Inflating it would corrupt the one number the ledger, the nudge and the
    sign-off gate all read.
    """
    def score(p: dict) -> float:
        value = p.get("relevanceScore")
        return float(value) if isinstance(value, (int, float)) else -1.0

    best: dict[str, dict] = {}
    seen_values: dict[str, set[str]] = {}
    for prefill in prefills:
        qid = prefill["questionId"]
        seen_values.setdefault(qid, set()).add(repr(prefill.get("value")))
        incumbent = best.get(qid)
        if incumbent is None or score(prefill) > score(incumbent):
            best[qid] = prefill

    conflicted = sorted(q for q, values in seen_values.items() if len(values) > 1)
    if conflicted:
        logger.info(
            "Extraction passes disagreed on %d question(s); kept the best-evidenced reading for each: %s",
            len(conflicted),
            conflicted,
        )
    return list(best.values())


def run_extraction(
    file_path: str,
    doc_type: str,
    filename: str,
    question_bank: list[BankQuestion],
    document_text: str = "",
    on_batch: Callable[[], None] | None = None,
) -> list[dict]:
    """Synchronous entry point used by AzureOpenAIProvider.extract_prefills.

    Batched and run concurrently: one model call per BATCH_SIZE questions,
    MAX_PARALLEL in flight. A round-two sweep over 160 team questions is 7
    calls taking about as long as the slowest one, rather than a single
    enormous prompt the model answers badly (or times out on).

    `on_batch` fires once per completed call — including a failed one, since
    a batch that lost its questions is still a batch no longer being waited
    on, and skipping it would strand the bar one notch short forever. It is
    invoked from the `as_completed` loop, which yields on THIS thread, so an
    implementation does not need to be safe against the pool's workers.
    """
    if not question_bank:
        return []

    # One unit of work is (batch, pass). Passes are submitted alongside batches
    # rather than as an outer loop so the pool stays saturated: with 5 batches
    # and 2 passes that is 10 independent calls sharing MAX_PARALLEL, which
    # costs roughly one extra wave of wall-clock, not double.
    batches = [
        question_bank[i : i + BATCH_SIZE] for i in range(0, len(question_bank), BATCH_SIZE)
    ]
    jobs = [
        (b, 0.0 if attempt == 0 else EXTRACTION_PASS_TEMPERATURE)
        for attempt in range(EXTRACTION_PASSES)
        for b in batches
    ]

    def tick() -> None:
        if on_batch is None:
            return
        try:
            on_batch()
        except Exception:
            # Reporting progress must never be able to fail extraction.
            pass

    prefills: list[dict] = []
    if len(jobs) == 1:
        batch, temperature = jobs[0]
        try:
            prefills = _run_one_batch(file_path, doc_type, filename, batch, document_text, temperature)
        finally:
            tick()
    else:
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
            futures = [
                pool.submit(_run_one_batch, file_path, doc_type, filename, b, document_text, t)
                for b, t in jobs
            ]
            for fut in as_completed(futures):
                try:
                    prefills.extend(fut.result())
                except Exception:
                    # One bad batch loses its own questions, never the sweep.
                    # Those simply stay unanswered and get asked normally.
                    continue
                finally:
                    tick()

    prefills = _merge_passes(prefills)

    for p in prefills:
        p["provenance"] = f"document:{filename} — “{p['provenance']}”" if p["provenance"] else f"document:{filename}"
    return prefills
