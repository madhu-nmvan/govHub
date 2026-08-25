"""One sentence, said back to the submitter after an answer lands.

WHY THIS EXISTS AS ITS OWN CALL. A typed chat message already gets a
model-written reply — it goes through the whole intake interview graph. A
CLICK does not: answering Yes/No or picking an option is recorded
deterministically with a by-construction relevance score and no model call at
all (`node_record_answer`), which is why that path is ~0.01s. The submitter
therefore got a model that talked back when they typed and a canned phrase
from a fixed list when they clicked — and round one is almost entirely
clicking. That asymmetry is what made the transcript read as a form.

WHY IT IS NOT PART OF `/answer`. Putting this inline would take the fastest
interaction in the product from 0.01s to about a second, ~80 times per
interview, every one of them a person waiting on a Yes/No they already
answered. The endpoint stays instant; this is fetched alongside the question
it introduces and rendered when it arrives. A beat before the assistant
responds is the rhythm of a conversation, not a defect.

EVERY failure here is silent and falls back to `reactionTo()` on the client,
which is the deterministic line the product shipped with. Worst case is
exactly the old behaviour, so this can never make the interview worse — only
warmer when it happens to land.
"""
from __future__ import annotations

import logging

from govhub.engine.ai.llm import chat_completion

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You write ONE short sentence: a governance intake assistant reacting to the
answer a submitter just gave, immediately before the next question is put to them.

You will be given the question they just answered, what they said, and the question that comes
next. Write only the reaction. The next question is displayed separately, directly underneath
your sentence.

HARD RULES
- ONE sentence. Under 15 words. Plain, warm, unfussy — how an experienced colleague running an
  intake would actually speak.
- NEVER ask the next question, restate it, preview it, or say what it is about. It is already
  on screen right below you. "Now let's look at hosting" is a preview: do not write it.
- NEVER claim a consequence you were not told. Do not say an answer "means", "keeps out",
  "triggers", "activates", "skips", or "saves time" for any team, review, or requirement. You
  are not given the routing rules and cannot know.
- NEVER evaluate the answer as good, bad, correct, risky or concerning. "No" is not good news.
- NEVER invent detail the submitter did not give, and never restate a long answer back at them.
- No emoji, no exclamation marks, no "Great!", no "Thanks for sharing", no filler openers.
- Do not thank them more than occasionally, and never twice running.

VARY YOURSELF. You may be given the sentence you said on the previous turn. Do not reuse its
construction. A run of "No" answers is common in this form and answering each with the same
three words is the single thing that makes this read as a machine. Rotate freely among: a bare
acknowledgement ("Noted."), an echo ("No — noted."), a confirmation ("Got it, that's a no."),
and an occasional thanks ("Thanks — recorded."). Never the same shape twice running.

WHAT GOOD LOOKS LIKE
  answered "No" to a risk question       -> "No — noted."
  the next one is also "No"               -> "Noted."
  and the one after that                  -> "Got it, that's a no."
  answered "Yes" to a risk question       -> "Got it, that's a yes."
  answered "Carelon" to a business unit   -> "Carelon — noted."
  answered a long free-text description   -> "Thanks, that's on record."
  answered "Production" to a stage        -> "Production, got it."

Respond with the sentence only. No quotes, no label, no preamble."""


def compose_reaction(
    answered_question: str,
    answer_value: str,
    next_question: str | None,
    previous_reaction: str | None = None,
) -> str:
    """The sentence, or "" when it cannot be produced.

    Returning "" rather than raising is deliberate: the caller has a perfectly
    good deterministic line to fall back to, and a reaction is a nicety. An
    exception escaping here would turn a cosmetic feature into a failed
    request on the answer path.
    """
    value = (answer_value or "").strip()
    if not answered_question.strip() or not value:
        return ""

    user_prompt = (
        f"QUESTION THEY JUST ANSWERED:\n{answered_question.strip()}\n\n"
        f"WHAT THEY SAID:\n{value[:400]}\n\n"
        + (
            f"THE QUESTION COMING NEXT (already on screen below you — do not mention it):\n"
            f"{next_question.strip()}\n"
            if next_question and next_question.strip()
            else "There is no next question; this was the last one.\n"
        )
        + (
            f"\nWHAT YOU SAID LAST TURN (do not reuse this construction):\n"
            f"{previous_reaction.strip()}\n"
            if previous_reaction and previous_reaction.strip()
            else ""
        )
    )

    try:
        raw = chat_completion(
            _SYSTEM_PROMPT,
            user_prompt,
            json_mode=False,
            # A reaction is not a reasoning task and it is on an interactive
            # path, so it gets the cheapest, shortest setting available.
            temperature=0.4,
            max_tokens=60,
            thinking="low",
        )
    except Exception:
        logger.warning("reaction compose failed; client falls back to its deterministic line",
                       exc_info=True)
        return ""

    text = (raw or "").strip().strip('"').strip()
    # A model that ignored the length rule is worse than no reaction: it would
    # push the question it is meant to introduce off the screen.
    if not text or len(text) > 160:
        return ""
    # One sentence. Anything after the first terminator is the preview of the
    # next question the prompt forbids, so it is cut rather than shown.
    for end in (". ", "! ", "? "):
        if end in text:
            text = text.split(end)[0] + end.strip()
            break
    return text
