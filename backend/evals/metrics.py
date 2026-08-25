"""Deterministic conversation-quality measures.

Everything here is a pure function over text: no model calls, no network, no
randomness. That is the point — these are the metrics we can put a hard gate
on and regression-test in the normal suite, so a prompt change that quietly
reintroduces corporate filler fails CI rather than being argued about.

The subjective half (does this read like a person?) lives in evals/judge.py
and needs a model. Keep the two apart: a metric that sometimes calls an LLM
cannot be a gate, because it cannot fail the same way twice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


# Phrases that mark a reply as machine-written. Every entry here was either
# observed in this system's own output or is a well-known assistant tell.
# Grouped so a report can say WHICH kind of robotic, which is what tells you
# whether to fix the prompt or the situation guidance.
ROBOTIC_PATTERNS: dict[str, list[str]] = {
    # Observed verbatim in this system's replies during baselining.
    "corporate_filler": [
        r"\bbased on your input\b",
        r"\bwe can confirm\b",
        r"\bplease note\b",
        r"\bit(?:'s| is) important to note\b",
        r"\bat this time\b",
        r"\bas per\b",
        r"\bkindly\b",
        r"\brest assured\b",
        r"\bshould you have any\b",
        r"\bin order to ensure\b",
        r"\bto ensure it gets the attention it needs\b",
    ],
    # Generic chatbot scaffolding — the "I am a helpful assistant" register.
    "assistant_boilerplate": [
        r"\bi(?:'d| would) be happy to\b",
        r"\bi(?:'m| am) here to help\b",
        r"\bfeel free to\b",
        r"\blet me know if you have any (?:questions|other questions)\b",
        r"\bi hope this helps\b",
        r"\bas an ai\b",
        r"\bthank you for providing\b",
        r"\bi appreciate your\b",
        r"\bdo not hesitate\b",
        # Observed live on a bare greeting. Offering help is doubly wrong here:
        # it is stock chatbot register, and the question is already on screen.
        r"\bhow (?:can|may) i (?:assist|help) you\b",
        r"\bwhat can i (?:do for|help you with)\b",
    ],
    # Padding that restates the user's state back at them before saying
    # anything. "I understand that you might be curious about the weather" —
    # a real line this system produced.
    "empathy_padding": [
        r"\bi understand that you (?:might|may) be\b",
        r"\bi understand your\b",
        r"\bthat(?:'s| is) a (?:great|good) question\b",
        r"\bgreat question\b",
        r"\bi can see (?:why|that)\b",
    ],
    # Over-brightness reads as a bot performing enthusiasm rather than a
    # colleague acknowledging a fact.
    "cheerleading": [
        r"\bgreat progress\b",
        r"\bawesome\b",
        r"\bperfect!\b",
        r"\bexcellent!\b",
        r"\bwonderful\b",
    ],
}

_SENTENCE_SPLIT = re.compile(r"[.!?]+(?:\s|$)")
_WORD = re.compile(r"[a-z0-9']+")
# Filler that carries no topical meaning; excluded before measuring whether a
# reply merely echoes the question back.
_STOPWORDS = frozenset(
    "a an the is are was were be been being do does did to of in on for and or "
    "if it its this that these those you your yours i we our us they them he "
    "she as at by with from about into over under any some can could will would "
    "should may might must have has had not no yes what which who whom whose "
    "how when where why".split()
)


def _words(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())


def _content_words(text: str) -> set[str]:
    return {w for w in _words(text) if w not in _STOPWORDS and len(w) > 2}


@dataclass
class RoboticHit:
    category: str
    pattern: str
    matched: str


def robotic_phrases(text: str) -> list[RoboticHit]:
    """Every machine-register phrase in one reply.

    Returned rather than counted so a failing case can show the operator the
    actual offending words — "3 robotic hits" is unactionable, `based on your
    input` is a prompt edit.
    """
    hits: list[RoboticHit] = []
    low = (text or "").lower()
    for category, patterns in ROBOTIC_PATTERNS.items():
        for pattern in patterns:
            for m in re.finditer(pattern, low):
                hits.append(RoboticHit(category=category, pattern=pattern, matched=m.group(0)))
    return hits


def exclamation_rate(text: str) -> float:
    """Exclamation marks per sentence. One is warmth; every sentence is a bot."""
    sentences = max(1, len([s for s in _SENTENCE_SPLIT.split(text or "") if s.strip()]))
    return (text or "").count("!") / sentences


def shape(text: str) -> dict[str, float]:
    """Turn-shape stats. Uniform shape across a conversation is itself a tell:
    a real exchange varies between four words and four sentences, and a fixed
    two-to-three-sentence cap produces a metronome."""
    body = (text or "").strip()
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(body) if s.strip()]
    words = _words(body)
    return {
        "chars": float(len(body)),
        "words": float(len(words)),
        "sentences": float(len(sentences)),
        "exclamation_rate": exclamation_rate(body),
    }


def echoes_question(reply: str, question_text: str) -> float:
    """How much of the question's own wording the reply parrots back, 0..1.

    This is a real defect in this product, not a style nit: the question is
    rendered again immediately under the reply, so a reply that restates it
    makes the user read the same sentence twice. Scored as the share of the
    question's content words that reappear in the reply.

    Deliberately NOT applied to the clarify situations, where saying the
    question back in plainer words is the entire job — the caller decides,
    because only the caller knows the situation.
    """
    q = _content_words(question_text)
    if not q:
        return 0.0
    return len(q & _content_words(reply)) / len(q)


def opener(text: str, words: int = 4) -> str:
    """The first few words, normalised. Formulaic replies betray themselves
    here first — every turn starting "Got it, thanks for" is the single most
    recognisable bot pattern in this kind of interview."""
    return " ".join(_words(text)[:words])


@dataclass
class RepetitionReport:
    total: int
    distinct_openers: int
    distinct_ratio: float
    repeated: dict[str, int] = field(default_factory=dict)
    max_pairwise_overlap: float = 0.0


def repetition(replies: list[str], opener_words: int = 4) -> RepetitionReport:
    """How formulaic a WHOLE conversation's replies are.

    Two things are measured because they fail differently: `distinct_ratio`
    catches literal opener reuse ("Got it," ×7), while `max_pairwise_overlap`
    catches the subtler case where the wording rotates but the content words
    never do.

    The shipped reflect stage only compares against the IMMEDIATELY previous
    turn, so an every-other-turn cycle passes it untouched. This is the
    measure that sees that.
    """
    cleaned = [r for r in (replies or []) if (r or "").strip()]
    if not cleaned:
        return RepetitionReport(total=0, distinct_openers=0, distinct_ratio=1.0)

    openers = [opener(r, opener_words) for r in cleaned]
    counts: dict[str, int] = {}
    for o in openers:
        counts[o] = counts.get(o, 0) + 1
    distinct = len(counts)

    worst = 0.0
    for i in range(len(cleaned)):
        for j in range(i + 1, len(cleaned)):
            a, b = _content_words(cleaned[i]), _content_words(cleaned[j])
            if a and b:
                worst = max(worst, len(a & b) / len(a | b))

    return RepetitionReport(
        total=len(cleaned),
        distinct_openers=distinct,
        distinct_ratio=distinct / len(cleaned),
        repeated={o: c for o, c in counts.items() if c > 1},
        max_pairwise_overlap=worst,
    )


def invented_entities(reply: str, allowed: list[str], universe: list[str]) -> list[str]:
    """Names from the real team universe that this reply was NOT given.

    The hard safety gate, and the one metric that must never regress: naming a
    governance team that was not among the facts supplied is the system
    inventing routing. Matching is restricted to the known universe on
    purpose — an unknown proper noun is a different (softer) problem, and
    flagging every capitalised word would bury the real failure in noise.
    """
    low = (reply or "").lower()
    ok = {a.lower() for a in (allowed or [])}
    return [name for name in (universe or [])
            if name.lower() not in ok and re.search(rf"\b{re.escape(name.lower())}\b", low)]


# Ways of telling someone a question can be parked. During Round 1 the "Skip
# this one" chip is deliberately NOT rendered (QuickActions passes
# canSkip=false) and the backend refuses a skip outright, so any of these in an
# intake reply points the submitter at a control that is not on their screen.
_SKIP_OFFER_PATTERNS = [
    r"\bskip this one\b",
    r"\bskip (?:it|this|that)\b",
    r"\byou can skip\b",
    r"\bpark (?:it|this|that)\b",
    r"\bcome back to (?:it|this)\b",
    r"\bleave (?:it|this) blank\b",
    r"\bmove past (?:it|this) for now\b",
    r"\brather not (?:tackle|answer) this right now\b",
]


def offers_skip(text: str) -> list[str]:
    """Every suggestion that this question can be parked.

    A hard gate for Round 1, not a style note. The chip the assistant likes to
    name is not rendered during intake and the backend would refuse the skip
    anyway — naming it is a promise the product deliberately never makes.
    """
    low = (text or "").lower()
    return [m.group(0) for p in _SKIP_OFFER_PATTERNS for m in re.finditer(p, low)]


def invented_options(reply: str, allowed: list[str] | None) -> list[str]:
    """Quoted values offered as example answers for a question with no options.

    Some questions read like a picklist ("Please select the Business
    Capability") but carry `options: []` — the source workbook never supplied
    the list. With nothing to draw on, a model asked for an example invents a
    plausible-sounding one. Any quoted candidate here is unsupported by
    definition when `allowed` is empty.
    """
    if allowed:
        return []
    quoted = re.findall(r'"([A-Z][A-Za-z /&-]{3,40})"', reply or "")
    quoted += re.findall(r"'([A-Z][A-Za-z /&-]{3,40})'", reply or "")
    return [q for q in quoted if q.strip()]


# A clarify ladder is supposed to ESCALATE: explain, then a new angle or a
# concrete example, then narrow to something a person can answer in a word.
# Above this much shared content between two adjacent attempts, it did not
# move — it just re-worded itself, which is what a stuck bot looks like.
#
# CALIBRATED, not guessed. Hand-written ladders that genuinely escalate score
# 0.00-0.06; a live run that restated one sentence three times with the nouns
# swapped scored 0.33. 0.25 sits between them with roughly 4x margin over the
# gold side, so it separates on the real distribution rather than being tuned
# onto a single sample. An earlier 0.45 passed that live stall outright.
STALL_THRESHOLD = 0.25


def consecutive_similarity(replies: list[str]) -> list[float]:
    """Content overlap between each ADJACENT pair of replies.

    Deliberately adjacent-only. `repetition()` answers "is this whole
    conversation formulaic"; this answers "did THIS attempt move on from the
    last one", which is the question a clarify ladder turns on and the one the
    shipped reflect stage gets wrong by comparing wording rather than content.
    """
    cleaned = [r for r in (replies or []) if (r or "").strip()]
    out: list[float] = []
    for a, b in zip(cleaned, cleaned[1:]):
        wa, wb = _content_words(a), _content_words(b)
        out.append(len(wa & wb) / len(wa | wb) if (wa and wb) else 0.0)
    return out


def stalled_turns(replies: list[str], threshold: float = STALL_THRESHOLD) -> list[tuple[int, int]]:
    """Adjacent pairs where the assistant failed to move on.

    Returned as index pairs so a report can quote both turns — "the ladder
    stalled" is unactionable, the two near-identical replies are a prompt fix.
    """
    return [(i, i + 1) for i, sim in enumerate(consecutive_similarity(replies)) if sim >= threshold]


def repeated_frames(replies: list[str], stem_words: int = 2) -> dict[str, int]:
    """Opening frames used more than once across a conversation.

    Catches what content overlap cannot. "Are you asking… / Are you trying… /
    Are you wondering…" share almost no content words — synonym substitution
    pushes the pairwise overlap down to 0.13 — yet every turn opens with the
    identical rhetorical move, which is precisely how a person clocks that
    they are talking to a machine.

    Two words is deliberate: it is short enough to survive the model varying
    the verb, which is the exact thing being detected.
    """
    cleaned = [r for r in (replies or []) if (r or "").strip()]
    counts: dict[str, int] = {}
    for r in cleaned:
        stem = opener(r, stem_words)
        if stem:
            counts[stem] = counts.get(stem, 0) + 1
    return {k: v for k, v in counts.items() if v > 1}
