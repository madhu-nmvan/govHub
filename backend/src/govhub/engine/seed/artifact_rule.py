"""
Turn the workbook's `What artifacts must the submitter complete for your gov
team?` cell into the individual things it actually asks for.

WHY THIS EXISTS. That column is a requirements INVENTORY, written by
governance staff to the workbook's author — its own header ends "Please send
your artifact templates to Scott Ed…". It is not a question column, and the
ingest turned each cell into an ask by concatenation:

    "Please attach or describe the required artifact(s): " + <raw cell>

so a submitter was shown a spreadsheet cell with a sentence bolted on the
front. One cell holds anywhere from one to six artifacts, plus conditionals
("Only as needed…", "if applicable"), plus identifiers that are not documents
at all ("APM Number", "SIR Number"), plus asides to the author ("No
template"). Nothing downstream could tell any of that apart, so the artifact
matcher was asked "does this deck satisfy 'GOV Intake and the PPT'?" — a
question with no clean answer, which is why an uploaded deck scored a partial
and got discarded.

THE GOVHUB SELF-REFERENCE is the sharpest case. Several teams name the
governance intake form as a required artifact, and three say outright what it
is:

    EA                            "GOVHub Intake and the Solution PPT"
    Legal-Tech-AI                 "We use intake form … already in GovHub"
    Legal-Tech-Commercialization  "We use intake question already in GovHub"
    Legal-Tech-NewNovel           "We use intake question already in GovHub"

GovHub is this product. That artifact is the submission being filled in right
now — asking a submitter to attach it is asking them to attach the thing they
are creating. Those items are marked `govhub_intake` and are satisfied by the
submission itself, never posed.

WHAT THIS DOES NOT DO. It never rewrites `text`. The stored question stays the
verbatim cell, because that is what is sealed and audited; the parse is stored
ALONGSIDE it as `artifactItems`, the same discipline question_type_rule.py
follows for `type` / `section` / `trigger`.
"""
from __future__ import annotations

import re
from typing import Any, Literal, Optional

__all__ = ["parse_artifacts", "ArtifactItem"]

ItemKind = Literal["document", "identifier", "govhub_intake"]

# "1.) foo 2.) bar", "1. foo 2. bar", "1) foo 2) bar".
_NUMBERED = re.compile(r"(?:(?<=\s)|^)\d+\s*[.)]+\s*")

# A part that is nothing but a parenthetical — the workbook puts conditions
# and asides on their own line: "(Only as needed based on EDOM audit…)".
_BARE_PAREN = re.compile(r"^\((.*)\)$", re.DOTALL)

# Conditions that make an artifact optional rather than required.
#
# The optional wrapping `(` … `)` is load-bearing: EDOM's cell puts the whole
# condition in parentheses on its own line, and a pattern that consumed the
# words but not the brackets left a stray "(" behind as an artifact named "(".
# `[^,.;)]*` stops at the closing bracket so `\)?` can take it deliberately.
_CONDITIONAL = re.compile(
    r"[(,]?\s*\b(?:only\s+as\s+needed|as\s+needed|if\s+applicable|if\s+needed|"
    r"only\s+if|where\s+applicable|as\s+required)\b[^,.;)]*\)?",
    re.IGNORECASE,
)

# Parenthetical asides that say something about the TEMPLATE, not the artifact.
_ASIDE = re.compile(r"\(\s*no\s+template\s*\)", re.IGNORECASE)

# Not a document — a value that has to appear somewhere. Matching the matcher's
# own rule 6, which already treats these separately.
_IDENTIFIER = re.compile(r"\b(?:APM|SIR|OAGC|AIO)\s*(?:Number|ID|#)\b", re.IGNORECASE)

# The governance intake form held in this product. "GOV Intake", "GOVHub
# Intake", "Governance Team Intake Form", "intake form … already in GovHub".
_GOVHUB_INTAKE = re.compile(
    r"\b(?:gov(?:hub)?|governance)\s*(?:team\s*)?intake\b|\bintake\s+(?:form|question)s?\b"
    r"[^.]*\balready\s+in\s+gov\s*hub\b",
    re.IGNORECASE,
)

# Leading article left behind by an " and " split: "the PPT" -> "PPT".
_LEADING_ARTICLE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)

# Conservative " and " split. Only for a short cell with no parentheses and no
# other separator — which is exactly "GOV Intake and the PPT" and "GOVHub
# Intake and the Solution PPT", and nothing else in the workbook. A cell like
# "Data samples … (include all fields and identify any fields …)" must never
# be split on its internal "and", and cannot reach here.
_AND_SPLIT_MAX_LEN = 60


class ArtifactItem(dict):
    """One thing the team wants. A dict subclass so it serialises straight
    into the seed with no converter."""

    def __init__(self, label: str, kind: ItemKind, optional: bool, condition: Optional[str]):
        super().__init__(label=label, kind=kind, optional=optional, condition=condition)


def _split_outside_parens(text: str, sep: str) -> list[str]:
    """Split on `sep`, ignoring separators inside (). "Solution Summary PPT
    (Data Flow Diagram), APM Number" is two artifacts, not three."""
    out, depth, buf = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return [p.strip() for p in out if p.strip()]


def _classify(label: str) -> ItemKind:
    if _GOVHUB_INTAKE.search(label):
        return "govhub_intake"
    if _IDENTIFIER.search(label):
        return "identifier"
    return "document"


def _tidy(label: str) -> str:
    label = _ASIDE.sub("", label)
    label = _LEADING_ARTICLE.sub("", label.strip())
    label = re.sub(r"\s{2,}", " ", label).strip(" .;,")
    return label


def parse_artifacts(cell: str) -> list[ArtifactItem]:
    """Split one artifacts cell into the artifacts it names.

    Order matters. Conditions are lifted before any splitting, because
    "Data flow diagram of cc payment process, if applicable (No template)"
    would otherwise comma-split into an artifact called "if applicable".
    Numbered markers beat newlines beat commas beat " and ", so the most
    explicit separator the author used is the one that wins.
    """
    if not cell or not cell.strip():
        return []

    raw = cell.replace("\xa0", " ").strip()

    # 0. "(No template)" is the workbook author telling Scott there is no
    #    template to send. It says nothing to a submitter and belongs in
    #    neither the artifact name nor its condition.
    raw = _ASIDE.sub("", raw).strip()

    # 1. Lift a trailing/inline condition off the whole cell. Before any
    #    splitting: "…cc payment process, if applicable" comma-splits into an
    #    artifact called "if applicable" otherwise.
    shared_condition: Optional[str] = None
    m = _CONDITIONAL.search(raw)
    if m:
        shared_condition = m.group(0).strip(" ,()").strip()
        raw = (raw[: m.start()] + " " + raw[m.end() :]).strip()

    # 2. Split, most explicit separator first.
    if _NUMBERED.search(raw):
        parts = [p for p in _NUMBERED.split(raw) if p.strip()]
    elif "\n" in raw:
        parts = [p.strip() for p in raw.split("\n") if p.strip()]
    elif "," in raw and len(_split_outside_parens(raw, ",")) > 1:
        parts = _split_outside_parens(raw, ",")
    elif (
        " and " in raw.lower()
        and len(raw) <= _AND_SPLIT_MAX_LEN
        and "(" not in raw
    ):
        parts = [p.strip() for p in re.split(r"\s+and\s+", raw, flags=re.IGNORECASE) if p.strip()]
    else:
        parts = [raw]

    # 3. A part that is only a parenthetical is a condition on what precedes
    #    it, not an artifact of its own.
    items: list[ArtifactItem] = []
    for part in parts:
        bare = _BARE_PAREN.match(part.strip())
        if bare:
            cond = bare.group(1).strip()
            if items:
                items[-1]["optional"] = True
                items[-1]["condition"] = cond
            else:
                shared_condition = cond
            continue
        label = _tidy(part)
        if not label:
            continue
        items.append(
            ArtifactItem(
                label=label,
                kind=_classify(label),
                optional=bool(shared_condition),
                condition=shared_condition,
            )
        )

    return items


def summarise(items: list[dict]) -> dict[str, Any]:
    """Counts the ingest reports, so a change in the parse is visible in the
    diff rather than only in the data."""
    return {
        "items": len(items),
        "documents": sum(1 for i in items if i["kind"] == "document"),
        "identifiers": sum(1 for i in items if i["kind"] == "identifier"),
        "govhub_intake": sum(1 for i in items if i["kind"] == "govhub_intake"),
        "optional": sum(1 for i in items if i["optional"]),
    }
