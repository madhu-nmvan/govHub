"""What the assistant is allowed to GUESS on a submitter's behalf, and what it
must only ever help them work out for themselves.

Both interview graphs reach a point — after two honest attempts to explain a
question — where the most useful thing left is to propose an answer. That is
genuinely helpful on "describe the work performed offshore", where the
submitter has already told us enough to write a first draft they can correct.
It is NOT acceptable on "will PHI be collected", because:

  - people agree with a plausible-sounding suggestion far more readily than
    they generate the same answer unprompted, and
  - that particular answer decides whether Privacy and Legal-Data-Governance
    are engaged on the request at all.

A wrong prose description gets corrected by the reviewing team. A wrong
regulatory gate means a team that legally needed to see this request never
finds out it existed. Those are not the same mistake, so they do not get the
same feature.

So the rule is asymmetric on purpose, and it is a DENY-list rather than an
allow-list: a question is draft-eligible unless something disqualifies it.
An allow-list would silently make every newly-authored question ineligible,
which fails closed on helpfulness — here failing closed means the feature
quietly stops working as the bank grows, and nobody notices.

For everything disqualified, the graphs do not go silent — they fall back to
asking ONE narrowing question instead ("does the platform ever display member
names or claims, even just on screen?"). Same destination, but the submitter
is the one who asserts the answer.
"""
from __future__ import annotations

import re

from govhub.engine.question_bank import BankQuestion

# Case-SENSITIVE: these acronyms are unambiguous in caps, but lowercase "pi"
# and "phi" collide with ordinary words ("pin", "graphics") and, more
# annoyingly, with this bank's own question-id prefixes (PI.1, MPI.4) which
# appear inside question text often enough to matter.
_HIGH_STAKES_ACRONYMS = re.compile(r"\b(PHI|PII|PFI|HIPAA|PCI|SSN)\b")

# Case-insensitive: whole words whose presence means this question is load
# -bearing for a compliance, privacy or security decision.
_HIGH_STAKES_WORDS = re.compile(
    r"\b("
    r"regulator\w*|regulated|"
    r"breach\w*|"
    r"audit\w*|"
    r"encrypt\w*|"
    r"complian\w*|"
    r"protected information|"
    r"member data|member name\w*|"
    r"claims data|"
    r"health record\w*|"
    r"personally identifiable|"
    r"security incident|"
    r"privacy"
    r")\b",
    re.IGNORECASE,
)

# Types where the answer is a CHOICE rather than prose. A drafted choice is a
# single click away from becoming the answer of record, with none of the
# friction that makes someone actually read a drafted paragraph before
# sending it.
_CHOICE_TYPES = frozenset({"boolean", "select", "multiselect"})


def is_high_stakes(text: str) -> bool:
    """Whether this question's wording marks it as compliance/privacy/security
    load-bearing. Public so tests can assert the vocabulary directly rather
    than only through the eligibility decision."""
    text = text or ""
    return bool(_HIGH_STAKES_ACRONYMS.search(text) or _HIGH_STAKES_WORDS.search(text))


def is_draft_eligible(question: BankQuestion, *, is_routing: bool) -> bool:
    """May the assistant propose an answer to this question?

    `is_routing` is True for Round 1 intake questions — the ones that decide
    which governance teams are engaged at all. Their choice-type questions are
    never draft-eligible regardless of wording, because there is no reviewing
    team downstream to catch a wrong one: getting it wrong is precisely what
    stops the review from happening.
    """
    if question is None:
        return False
    if is_routing and question.type in _CHOICE_TYPES:
        return False
    if is_high_stakes(question.text):
        return False
    return True
