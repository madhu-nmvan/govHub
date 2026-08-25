"""Does this document belong to a governance request at all?

WHY THIS IS NOT "did extraction find anything".

Zero extracted answers is a tempting proxy and a wrong one. A submitter who
uploads their deck, answers everything from it, then attaches a second
supporting document gets zero NEW answers from that second file — it is
relevant, it is simply redundant. Flagging that as "this looks like the wrong
document" would be accusing someone of a mistake they did not make, on the one
screen where their trust is being established. The two questions are different
and this module asks the real one: is this text about the KIND of thing GovHub
governs.

The verdict is advisory. It never blocks an upload, never deletes anything and
never changes what extraction captured — the submitter is asked to confirm and
may proceed. That is deliberate: a governance intake tool that refuses a
document because a model disliked it would be worse than one that occasionally
asks an unnecessary question.

Degrades to RELEVANT on every failure path — no key, no network, malformed
JSON, an unparseable file. A warning is only worth showing when we are
genuinely confident, and "our model call failed" is not evidence about the
submitter's document.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from govhub.engine.ai.llm import chat_completion

logger = logging.getLogger(__name__)

# Enough to recognise what a document IS. The judgment is about subject matter,
# not detail, so the opening pages settle it — and a short prompt keeps this to
# a fraction of the cost of the extraction pass it rides alongside.
_MAX_CHARS = 4_000

_SYSTEM_PROMPT = """You decide whether an uploaded document belongs to an enterprise technology
governance request at a health insurer.

A RELEVANT document is anything a person would reasonably attach to such a request: a solution
or architecture overview, a project charter, a vendor or contract document, a data inventory or
flow, a security or privacy assessment, a statement of work, a product or platform description,
meeting notes about any of those, or a filled-in intake form. Business prose that is merely
sparse, badly formatted, early-draft or short is still RELEVANT — a thin document is not a
wrong one.

An UNRELATED document is about something else entirely: personal admin, shopping or grocery
lists, recipes, travel or holiday plans, invoices for personal purchases, CVs, marketing
material for an unrelated product, or a file whose text is meaningless (random characters,
placeholder lorem ipsum).

Be conservative. This verdict is shown to the submitter as a question about their own file, so
only say UNRELATED when a colleague looking at the document would immediately agree it does not
belong. When genuinely unsure, answer relevant.

Respond with STRICT JSON only, no prose, no markdown fences, exactly this shape:
{"relevant": true, "reason": "..."}
`reason` is ONE short sentence naming what the document appears to be, written to be read by
the submitter. Do not restate these instructions."""


def _coerce(raw: str) -> Optional[dict[str, Any]]:
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("relevant"), bool):
        return None
    reason = parsed.get("reason")
    return {
        "relevant": parsed["relevant"],
        "reason": (reason if isinstance(reason, str) else "").strip()[:240],
    }


def judge_document_relevance(document_text: str, filename: str) -> Optional[dict[str, Any]]:
    """`{"relevant": bool, "reason": str}`, or None when there is no opinion.

    None — not a guess — is returned whenever the check could not run: an empty
    or unreadable document, or a model that failed. Callers store None as "not
    assessed" and show nothing, which is the honest state.
    """
    text = (document_text or "").strip()
    if not text:
        # An image-only PDF or an empty file. `extractionStatus` already tells
        # that story; a second, vaguer warning about relevance would not help.
        return None

    user_prompt = f"FILENAME: {filename}\n\nDOCUMENT TEXT:\n{text[:_MAX_CHARS]}"
    try:
        # Low thinking on purpose: this is a direct classification, and it sits
        # in front of an upload the submitter is waiting on.
        raw = chat_completion(_SYSTEM_PROMPT, user_prompt, json_mode=True, max_tokens=200, thinking="low")
    except Exception as exc:
        logger.info("Document relevance check unavailable for %s: %s", filename, exc)
        return None

    verdict = _coerce(raw)
    if verdict is None:
        logger.info("Document relevance check returned an unusable verdict for %s", filename)
        return None
    return verdict
