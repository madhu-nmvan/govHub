"""A short, human name for a request, read out of its own documents.

WHY THIS EXISTS. Every request was called "Draft request, started 16 August".
On a dashboard with four of them that is not a name, it is a timestamp wearing
one — a submitter cannot tell their vendor renewal from their data-use
expansion, and neither can the reviewer, whose queue falls back to the same
string. The documents already say what the request is about; nobody should
have to retype it.

FOUR WORDS, and the limit is the feature. A sentence would be a summary, and
there is already one of those (app/ai/scoring.py `summarize_submission`). This
has to survive being a row label in a narrow column beside a ticket id, so it
is enforced here rather than trusted to the model: whatever comes back is
trimmed to four words before anyone sees it.

Degrades to None on every failure — no key, no network, malformed output, an
empty document. The caller keeps whatever name the request already had, which
is always safe: a request with a dull name is a smaller problem than one that
renamed itself into nonsense.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from govhub.engine.ai.llm import chat_completion

logger = logging.getLogger(__name__)

# The opening of a document says what it is; the body says how it works. Only
# the first is a name, and a short prompt keeps this cheap enough to re-run on
# every upload.
_MAX_CHARS = 3_000
MAX_WORDS = 4

_SYSTEM_PROMPT = """You name an enterprise technology governance request from the documents attached
to it, so a person can tell it apart from their other requests at a glance.

Rules:
- AT MOST 4 words. Fewer is better.
- Name the SUBJECT: the product, vendor, platform or system, and what is happening to it.
  "ClearLedger Vendor Renewal", "TrendScope Data Expansion", "Claims Model Pilot".
- Use the real product or vendor name from the document whenever there is one.
- No ticket numbers, no dates, no file names, no words like "request", "governance",
  "submission", "document" or "overview" unless the subject genuinely has no other name.
- Title Case. No trailing punctuation. No quotes.

Respond with the name only — plain text, nothing else."""


def _tidy(raw: str) -> Optional[str]:
    """Whatever the model said, reduced to something that fits a row label."""
    text = (raw or "").strip().strip('"').strip("'")
    # A model that ignored "plain text" and wrote a sentence gets its first
    # line taken rather than the whole essay.
    text = text.splitlines()[0] if text else ""
    text = re.sub(r"[.!?,;:]+$", "", text).strip()
    if not text:
        return None
    words = text.split()
    if len(words) > MAX_WORDS:
        words = words[:MAX_WORDS]
    name = " ".join(words).strip()
    # Guard against a "name" that is just the instruction echoed back, or a
    # single meaningless token.
    if len(name) < 3:
        return None
    return name[:80]


def suggest_request_title(document_text: str, filename: str = "") -> Optional[str]:
    """A <=4 word name for this request, or None when there is no opinion."""
    text = (document_text or "").strip()
    if not text:
        return None

    prompt = f"FILENAME: {filename}\n\nDOCUMENT TEXT:\n{text[:_MAX_CHARS]}"
    try:
        raw = chat_completion(_SYSTEM_PROMPT, prompt, json_mode=False, max_tokens=40, thinking="low")
    except Exception as exc:
        logger.info("Request naming unavailable for %s: %s", filename or "upload", exc)
        return None
    return _tidy(raw)
