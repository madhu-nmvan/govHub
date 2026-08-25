"""The real half of rubric scoring and submission summarisation — one bounded
model call each, same shape as app/ai/relevance.py's frame_clarification: no
graph, no retries, because a malformed response here degrades to the stub's
own honest defaults (see ModelProvider.evaluate_rubric) rather than needing
a self-correcting loop to avoid a crash.

The rubric's arithmetic (weight x credit, normalised to 0-100, the risk-band
override) is NEVER delegated to the model — only the per-item judgment is.
See app/services/scoring_service.py for where the numbers actually get
computed, deterministically, from what this returns.
"""
from __future__ import annotations

import json
from typing import Any

from govhub.engine.ai.llm import chat_completion

_RUBRIC_SYSTEM_PROMPT = """You are evaluating an AI-governance intake submission against a
fixed checklist. You are given the submission's answers (question id, value, and where it
came from) and a numbered list of checklist items. Each item is tagged with its own credit
SCALE — use exactly that scale's vocabulary, never infer it from how the question happens to
be phrased:

  [binary] items: answer "yes" or "no". Nothing else.
  [graded] items: answer "full", "partial", or "none". Never "yes"/"no" for one of these,
  even if the item reads like a yes/no question — "full" means fully satisfied, "partial"
  means partially, "none" means not at all.

For EACH item, decide the credit level from the evidence actually present in the answers and
documents given — do not assume anything they don't say.

Respond with ONLY a JSON object of this exact shape, one entry per item, in the same order
as given:
{"items": [{"id": "<item id>", "credit": "<yes|no|full|partial|none, matching that item's own scale>", "rationale": "<one sentence, citing the specific answer or its absence>"}]}

No prose outside the JSON. No item omitted. If the answers don't say enough to judge an
item, credit it at the lowest level of its own scale and say so in the rationale — never
guess favourably."""

_SUMMARY_SYSTEM_PROMPT = """You write a single, plain-language sentence describing what an AI
governance intake request is actually about, for someone who has not read any of the
underlying answers. Name the concrete thing (the vendor, platform, or system named in the
answers) and what's actually changing, if anything is. No preamble, no "This request...",
just the sentence itself. Under 30 words. Plain text only, no quotes, no markdown."""


# Per-document cap, not a total cap — one long doc shouldn't starve every
# other doc's share of context the way a fixed total budget would.
_DOC_EXCERPT_CHARS = 6000


def _answers_block(answers_by_id: dict[str, dict]) -> str:
    lines = []
    for qid, a in answers_by_id.items():
        prov = a.get("provenance")
        lines.append(f"- {qid}: {a.get('value')!r}" + (f" — evidence: {prov}" if prov else ""))
    return "\n".join(lines) or "(no answers recorded yet)"


def _documents_block(documents: list[dict]) -> str:
    if not documents:
        return "(no documents uploaded)"
    parts = []
    for d in documents:
        text = (d.get("text") or "").strip()
        if not text:
            parts.append(f"--- {d.get('filename')} ---\n(no extractable text found)")
            continue
        excerpt = text[:_DOC_EXCERPT_CHARS]
        if len(text) > _DOC_EXCERPT_CHARS:
            excerpt += f"\n... [truncated, {len(text) - _DOC_EXCERPT_CHARS} more characters]"
        parts.append(f"--- {d.get('filename')} ---\n{excerpt}")
    return "\n\n".join(parts)


def _dossier(context: dict[str, Any]) -> str:
    answers = _answers_block(context.get("answersById", {}))
    docs = _documents_block(context.get("documents", []))
    return f"ANSWERS ON RECORD:\n{answers}\n\nUPLOADED DOCUMENT(S):\n{docs}"


def evaluate_rubric_via_model(items: list[dict], context: dict[str, Any]) -> list[dict]:
    dossier = _dossier(context)
    numbered = "\n".join(
        f"{i + 1}. [{it['id']}] [{it.get('scale', 'binary')}] {it['text']}" for i, it in enumerate(items)
    )
    user_prompt = f"{dossier}\n\nCHECKLIST:\n{numbered}"
    raw = chat_completion(_RUBRIC_SYSTEM_PROMPT, user_prompt, json_mode=True, max_tokens=1600, thinking="high")
    parsed = json.loads(raw)
    # json_object mode (what every provider here actually guarantees) returns
    # an OBJECT, not a bare array — asking for the array directly and hoping
    # the model complies anyway is exactly the mismatch that sent every one
    # of these to the stub fallback the first time this ran. Still accept a
    # bare array too, in case a future provider's json_object mode is looser
    # about the root type than today's.
    rows = parsed.get("items") if isinstance(parsed, dict) else parsed
    if not isinstance(rows, list):
        raise ValueError(f"rubric response had no usable item list: {parsed!r}")
    by_id = {row["id"]: row for row in rows if isinstance(row, dict) and "id" in row}
    # Every item gets a result even if the model dropped one from its reply —
    # a missing item must still fail closed, not silently vanish from the
    # score. Lowest credit in THAT item's own scale, not a bare "no" a
    # graded item would never actually use.
    return [
        by_id.get(
            it["id"],
            {
                "id": it["id"],
                "credit": "none" if it.get("scale") == "graded" else "no",
                "rationale": "Not returned by the model.",
            },
        )
        for it in items
    ]


def summarize_submission_via_model(context: dict[str, Any], request_type: str) -> str:
    dossier = _dossier(context)
    user_prompt = f"Request type: {request_type or 'not yet known'}\n\n{dossier}"
    raw = chat_completion(_SUMMARY_SYSTEM_PROMPT, user_prompt, json_mode=False, max_tokens=100, thinking="low")
    return raw.strip().strip('"')
