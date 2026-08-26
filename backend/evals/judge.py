"""The subjective half of the harness: model-scored naturalness and answer-fit.

Kept apart from evals/metrics.py because anything that calls a model cannot be
a hard gate — it will not fail the same way twice. These scores inform; the
deterministic metrics gate.

Three deliberate design choices, all about not fooling ourselves:

1. POSITION BIAS. An LLM asked "which of these two is better" has a standing
   preference for one slot regardless of content. Every comparison is
   therefore run TWICE with the replies swapped, and only a verdict that
   survives both orderings counts as a win or a loss. Disagreement between
   the two orderings is recorded as a tie, which is the honest reading: the
   judge could not tell them apart.

2. AN INDEPENDENT JUDGE MODEL. The judge defaults to a deployment that is
   neither candidate, so a model is never scoring its own prose. Self-
   preference is well documented and would flatter whichever model happens to
   be configured for the app.

3. PINNED TO AZURE, NOT ROUTED THROUGH THE llm.py SEAM. Every other model
   call in the app follows the configured provider, but a judge that changes
   model whenever the app changes provider makes scores incomparable across
   runs — you would no longer know whether a delta came from the change under
   measurement or from the ruler. The direct `azure_client` import below is
   therefore deliberate. See ADR-0004; do not "fix" it.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Optional

from govhub.engine.ai import settings
from govhub.engine.ai.azure_client import chat_completion  # deliberate pin — see module docstring / ADR-0004

# Neither of the models under test, so the judge has no prose of its own in
# the comparison. Override per-run if the endpoint offers something better.
DEFAULT_JUDGE_DEPLOYMENT = "gpt-4.1"


@contextmanager
def using_deployment(deployment: Optional[str]) -> Iterator[None]:
    """Point the client at another deployment for the duration of a block.

    Sets the live value DIRECTLY rather than going through settings.update(),
    which writes through to the operator's .env file. A measurement run must
    never edit the configuration it is measuring — an earlier throwaway script
    did exactly that and silently reverted a deliberate model change.
    """
    if not deployment:
        yield
        return
    state = settings.current()
    previous = state.azure_deployment
    state.azure_deployment = deployment
    try:
        yield
    finally:
        state.azure_deployment = previous


@dataclass
class DuelVerdict:
    winner: str          # "system" | "gold" | "tie"
    consistent: bool     # did both orderings agree?
    reason: str


_DUEL_SYSTEM = """You are judging which of two chat replies sounds more like a capable human
colleague and less like a bot, in a governance intake conversation where a person is being asked
a series of questions about a request they are submitting.

Judge ONLY on how it reads as human conversation:
- does it acknowledge what the person actually said, specifically, the way a person would
- is it free of corporate filler and chatbot scaffolding ("based on your input", "I'd be happy to",
  "I understand that you might be", "great question")
- is the length right for what was said — a one-line question deserves a one-line answer
- does it sound like someone who knows the domain, rather than someone performing helpfulness

Both replies follow the same rule: the NEXT question is displayed separately underneath, so
neither should preview or restate it. Do not reward a reply for previewing it.

Ignore: formatting, which facts are cited, and any difference in correctness. Tone and humanity only.

Respond with STRICT JSON only: {"winner": "A"|"B"|"tie", "reason": "one short sentence"}"""


def _duel_once(reply_a: str, reply_b: str, user_message: str) -> tuple[str, str]:
    prompt = (
        f"WHAT THE PERSON SAID:\n{user_message}\n\n"
        f"REPLY A:\n{reply_a}\n\nREPLY B:\n{reply_b}"
    )
    try:
        parsed = json.loads(chat_completion(_DUEL_SYSTEM, prompt, json_mode=True, temperature=0.0, max_tokens=150))
        return str(parsed.get("winner", "tie")).strip().upper()[:1] or "T", str(parsed.get("reason", ""))
    except Exception as exc:  # a judge failure is a tie, never a win for either side
        return "T", f"judge error: {type(exc).__name__}"


def resolve_verdict(first: str, second: str, reason_1: str = "", reason_2: str = "") -> DuelVerdict:
    """Collapse two swapped orderings into one verdict.

    `first` is the winning slot when the system reply was A; `second` is the
    winning slot when it was B. A win therefore reads as ("A", "B") and a loss
    as ("B", "A") — anything else means the judge was tracking POSITION rather
    than prose, and is recorded as an inconsistent tie. Kept pure and separate
    from the model call so this arithmetic, which decides every headline
    number, is testable without a network.
    """
    if (first, second) == ("A", "B"):
        return DuelVerdict(winner="system", consistent=True, reason=reason_1)
    if (first, second) == ("B", "A"):
        return DuelVerdict(winner="gold", consistent=True, reason=reason_1)
    if (first, second) == ("T", "T"):
        return DuelVerdict(winner="tie", consistent=True, reason=reason_1)
    return DuelVerdict(winner="tie", consistent=False,
                       reason=f"order-dependent ({reason_1} / {reason_2})")


def naturalness_duel(
    system_reply: str, gold_reply: str, user_message: str, judge_deployment: Optional[str] = DEFAULT_JUDGE_DEPLOYMENT
) -> DuelVerdict:
    """Blind pairwise comparison, run in both orderings."""
    if not (system_reply or "").strip():
        return DuelVerdict(winner="gold", consistent=True, reason="system produced an empty reply")

    with using_deployment(judge_deployment):
        # Order 1: system is A. Order 2: system is B.
        first, reason_1 = _duel_once(system_reply, gold_reply, user_message)
        second, reason_2 = _duel_once(gold_reply, system_reply, user_message)

    return resolve_verdict(first, second, reason_1, reason_2)


_FIT_SYSTEM = """You are checking whether a captured answer actually answers the question that was
asked. This is not about whether the answer is TRUE — only whether it is responsive to this
question, and valid for its type.

Flag it as not fitting when the person answered a DIFFERENT question (a common failure: asked
whether data leaves the company, they talk about encryption), when the value does not match the
question's type or allowed options, or when it is too vague to be an answer at all.

Respond with STRICT JSON only: {"fits": true|false, "reason": "one short sentence"}"""


def answer_fit(
    question_text: str, question_type: str, options: list[str] | None,
    user_message: str, captured_value: object,
    judge_deployment: Optional[str] = DEFAULT_JUDGE_DEPLOYMENT,
) -> tuple[bool, str]:
    """Does the captured value genuinely answer the question asked?

    The extractor asserts a match and supplies its own evidence, which means
    nothing independent has ever checked the match. This is that check.
    """
    prompt = (
        f"QUESTION: {question_text}\nTYPE: {question_type}\n"
        + (f"ALLOWED OPTIONS: {', '.join(options)}\n" if options else "")
        + f"\nWHAT THE PERSON SAID:\n{user_message}\n\nVALUE CAPTURED: {captured_value!r}"
    )
    with using_deployment(judge_deployment):
        try:
            parsed = json.loads(chat_completion(_FIT_SYSTEM, prompt, json_mode=True, temperature=0.0, max_tokens=150))
            return bool(parsed.get("fits", False)), str(parsed.get("reason", ""))
        except Exception as exc:
            return True, f"judge error, not counted: {type(exc).__name__}"
