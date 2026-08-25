"""Infer the true input type of a workbook-derived assessment question.

classify(raw) -> (kind, meta)
  kind: "boolean" | "select" | "text" | "note"   ("note" == drop the row)
  meta: normalised text, stripped decoration, reason, optional subtype
"""
from __future__ import annotations

import re
import unicodedata

# ────────────────────────────────────────────────────────── 0. normalisation

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍﻿­"), None)

# workbook list decoration: "o\xa0\xa0 ", "• ", "12." (privacy numbers its rows
# with no space after the dot), "1. "
_BULLET = re.compile(r"^\s*(?:[o•·▪]\s{1,3}|[•▪]\s*|\d{1,2}[.)]\s*)")

# "§ GI.13 ", "§ PI.1 ", "§ D.9 ", "§ AI.1 ", "§ NEW: "
_SECTION = re.compile(r"^\s*§\s*(NEW|[A-Z]{1,4}(?:\.\d+)+|[A-Z]{1,4}\d*)\s*[:.\-–]?\s+")

# trailing TRIGGER marker: "= YES" / "- NO" / "– YES" / '= Any EXCEPT "..."'
_TRIGGER = re.compile(
    r'\s*[=–—-]\s*(?P<val>YES|NO|Any(?:\s+EXCEPT\s*(?P<exc>"[^"]*"|\S[^"]*))?)\s*$',
    re.IGNORECASE)

# trailing reviewer commentary: "...workflow? - This is usually accounted for ..."
_TRAILING_ASIDE = re.compile(r"(?<=\?)\s*[–—-]\s+\S.*$")

# trailing operator instruction sentence: "See the X policy for details."
_TRAILING_SEE = re.compile(r"(?<=[.?!])\s*See (?:the )?[^.?!]*[.?!]?\s*$", re.IGNORECASE)


def normalise(raw: str) -> dict:
    t = unicodedata.normalize("NFKC", raw).translate(_ZERO_WIDTH)
    t = re.sub(r"\s+", " ", t).strip()
    t = _BULLET.sub("", t, count=1).strip()

    section = None
    m = _SECTION.match(t)
    if m:
        section, t = m.group(1), t[m.end():].strip()

    trigger = trigger_value = None
    m = _TRIGGER.search(t)
    if m:
        trigger = m.group("val").upper().split()[0]        # YES | NO | ANY
        trigger_value = (m.group("exc") or "").strip('"') or None
        t = t[: m.start()].strip()

    required = t.rstrip().endswith("*")
    t = t.rstrip("* ").strip()
    t = _TRAILING_SEE.sub("", t).strip()
    t = _TRAILING_ASIDE.sub("", t).strip()
    return {"text": t, "section": section, "trigger": trigger,
            "triggerValue": trigger_value, "required": required}


# ────────────────────────────────────────────────────────── 1. vocabulary

AUX = (r"(?:is|are|was|were|am|do|does|did|has|have|had|will|would|can|could|"
       r"shall|should|may|must)")
WH = r"(?:what|which|who|whom|whose|where|when|why|how)"
ELICIT = (r"(?:describe|provide|list|specify|explain|identify|enter|attach|include|"
          r"outline|upload|state|summari[sz]e|detail|indicate|add|give|complete)")
ATTEST = r"(?:confirm|acknowledge|acknowledgement|acknowledgment|certify|attest)"
LEAD = rf"(?:please\s+)?(?:{AUX}|{WH}|{ELICIT}|{ATTEST}|select|choose)"

# "Breach: Select the most ...", "Medicare Star Ratings - Does this program ..."
# Only stripped when a real question follows, so "MCID - if using in solution we
# would recommend ..." (a note) is left intact.
_LABEL_PREFIX = re.compile(rf"^[A-Z0-9][\w'&/ \-]{{1,45}}?\s*[:–-]\s+(?={LEAD}\b)", re.IGNORECASE)
# "Offshore Personnel: Personnel accessing ... will be located:" — a <=4-word
# Title Case label with a real clause after it.
_LABEL_COLON = re.compile(r"^((?:[A-Z0-9][\w/&'-]*\s*){1,4}):\s+(?=\S)")

# "Project Name This project name will be used for ...", "Date Completed Use
# format: yyyy-MM-dd" -> a field label followed by an instruction sentence.
# The tail must *start* like an instruction, or every Title Case label
# ("TCPA Review Status ...") gets split in half.
_LABEL_THEN_SENTENCE = re.compile(
    r"^((?:[A-Z][\w/&#'-]*\s+){1,4})(?=(?:This|These|The|Use|Please|Enter|Note|Do)\b)")


def _core(t: str) -> str:
    """The clause that carries the grammatical shape: parentheticals, inline
    *notes*, pipe-numbered continuations and trailing clarifiers removed."""
    c = re.sub(r"\s*\([^)]*\)", " ", t)
    c = re.sub(r"\s*\*[^*]*\*\s*", " ", c)
    c = re.split(r"\s*\|\s*\d+\.", c)[0]
    return re.sub(r"\s+", " ", c).strip(" ,;")


# ────────────────────────────────────────────────────────── 2. NOTE cues

_NOTE_HEADING_NOUNS = r"(?:information|form|attachments?|overview|section|instructions)"
_NOTE_CUES = re.compile(
    r"^n\.?\s*/?\s*a\b|^not applicable\b"          # "N/A - Team uses questions ..."
    r"|\bgov(?:ernment)?\s+intake form\b"          # leaked cross-references
    r"|\bclick here\b"                             # UI instruction
    r"|_do_not_modify\b",
    re.IGNORECASE)

# ────────────────────────────────────────────────────────── 3. SELECT cues

_SELECT_CUE = re.compile(
    r"select all that (?:apply|applies)"
    r"|\(\s*include\s+selec?tions?\s*\)|\binclude\s+selec?tions?\s*$"
    r"|include drop ?down selections"
    r"|select one from the following|please select one"
    r"|select the most appropriate option"
    r"|^(?:please\s+)?(?:select|choose)\b"
    r"|\bfrom the (?:following|drop ?down) list\b",
    re.IGNORECASE)

# label-shaped enumerations: "Type of Program", "Category", "Company size:"
_SELECT_LABEL_HEAD = re.compile(
    r"^(?:types?|status|category|subcategory|frequency|company size|service type|"
    r"sourcing objective|line of business)\b", re.IGNORECASE)
_SELECT_LABEL_TAIL = re.compile(r"\b(?:type|status|category|locations?)\s*$", re.IGNORECASE)

# a parenthesised option list at the very end — NOT an "e.g./i.e./etc." example
_PAREN_ENUM = re.compile(r"\(([^)]*,[^)]*)\)\s*\??\s*$")
_EXAMPLE_MARK = re.compile(r"\b(?:e\.?g\.?|i\.?e\.?|etc\.?|such as|including|and/or|character)\b",
                           re.IGNORECASE)

# Exclusive-choice questions that read like yes/no but are not. Two- and
# three-term "or" enumerations are NOT reliably separable from inclusive "or"
# by regex (see report §edge cases), so this stays a curated list.
_CHOICE_OVERRIDES = {
    "is the data you are using original records or copies",
    "will ai learn independently or follow our input/instructions only",
    "are the work activities described in this submission existing or new offshore work",
    "is production data maintained in a data center, cloud environment, or hybrid environment",
    "is this a new initiative, update to an existing program, or an expansion",
    "which is this for",
    "which do you intend to use",
}

# ────────────────────────────────────────────────────────── 4. compound cues

# a yes/no whose answer must also carry an explanation -> open text
_COMPOUND = re.compile(
    r"\bif (?:so|yes|not|no)\b"
    r"|\?\s*\S"                                        # a second sentence after '?'
    rf"|,\s*(?:and\s+)?{WH}\b"
    rf"|\band\s+{WH}\b"
    rf"|,\s*and\s+{AUX}\b",                            # ", and does ..." = two facts
    re.IGNORECASE)

# ────────────────────────────────────────────────────────── 5. optional subtype

_SUBTYPE = [
    ("number", re.compile(r"^how many\b|\bhow many\b.*\?$|\b(?:number of|#\s*of|estimated\s+#)\b"
                          r"|\bcontract value\b|\bcompany size\b|\byear when\b", re.I)),
    ("date",   re.compile(r"\bdate\b(?!\s*of\s*birth)|\bgo-?live\b|^year\b", re.I)),
    ("email",  re.compile(r"\bemail address\b", re.I)),
    ("phone",  re.compile(r"\bphone number\b(?!\s+or\s+short)", re.I)),
    ("url",    re.compile(r"\bURL\b")),
]


def _subtype(core: str) -> str | None:
    for name, rx in _SUBTYPE:
        if not rx.search(core):
            continue
        # "Target audience, outreach purpose, and go-live date" is a composite
        # free-text field, not a date picker.
        if name == "date" and ("," in core or len(core.split()) > 9):
            continue
        return name
    return None


# ────────────────────────────────────────────────────────── classify

def classify(raw: str) -> tuple[str, dict]:
    n = normalise(raw)
    t = n["text"]
    note_cue = bool(_NOTE_CUES.search(t))

    m = _LABEL_PREFIX.match(t)
    if m:
        n["labelPrefix"], t = t[: m.end()].strip(" :-–"), t[m.end():].strip()

    if not n.get("labelPrefix"):
        m = _LABEL_COLON.match(t)
        if m and len(t[m.end():].split()) >= 2:
            n["labelPrefix"], t = m.group(1).strip(), t[m.end():].strip()

    m = _LABEL_THEN_SENTENCE.match(t)
    if m and len(t[m.end():].split()) >= 5 and "?" not in t:
        n["instructions"], t = t[m.end():].strip(), m.group(1).strip()

    core = _core(t)
    low, words = core.lower(), core.lower().split()
    meta = dict(n, text=t, core=core, reason="", subtype=None)

    def done(kind, reason):
        meta["reason"] = reason
        if kind == "text":
            meta["subtype"] = _subtype(core)
        return kind, meta

    # ── A. notes / headings / leaked commentary ──────────────────────────────
    if not core:
        return done("note", "empty after decoration strip")
    if note_cue:
        return done("note", "note cue (n/a, cross-reference, UI instruction)")
    if ("?" not in t and len(words) <= 4
            and re.search(_NOTE_HEADING_NOUNS + r"\s*$", low)
            and not re.search(r"\b(?:of|on|in|for|to|by|with|from)\b", low)):
        return done("note", "section heading / non-input")

    starts = lambda pat: bool(re.match(rf"^(?:please\s+)?{pat}\b", low))
    starts_aux, starts_wh = starts(AUX), starts(WH)
    starts_elicit, starts_attest = starts(ELICIT), starts(ATTEST)
    starts_select = starts(r"(?:select|choose)")
    has_wh = bool(re.search(rf"\b{WH}\b", low))
    asks = ("?" in t or starts_aux or starts_wh or starts_elicit or starts_attest
            or starts_select or re.match(r"^(?:if|for|prior to|additionally|when)\b", low))

    # ── B. explicit selection cues ───────────────────────────────────────────
    if n["trigger"] == "ANY":
        return done("select", "trigger '= Any EXCEPT …' enumerates an option set")
    if _SELECT_CUE.search(t):
        return done("select", "explicit selection cue")
    tail_clause = re.split(r"[.?]\s+", low)[-1].rstrip(" ?:.")
    if low.rstrip(" ?:") in _CHOICE_OVERRIDES or tail_clause in _CHOICE_OVERRIDES:
        return done("select", "curated exclusive-choice override")
    pe = _PAREN_ENUM.search(t)
    if pe and t.count("?") <= 1 and len(t[: pe.start()].split()) <= 12 \
            and not _EXAMPLE_MARK.search(pe.group(1)) and len(pe.group(1).split(",")) >= 3 \
            and all(len(i.split()) <= 4 for i in pe.group(1).split(",")):
        return done("select", "parenthesised option list")
    if not (starts_aux or starts_wh or starts_elicit or starts_attest) \
            and (_SELECT_LABEL_HEAD.match(low) or _SELECT_LABEL_TAIL.search(low)) \
            and len(words) <= 6:
        return done("select", "enumerable field label")
    if t.endswith(":") and "?" not in t and not starts_elicit and len(words) <= 8:
        return done("select", "label ending in ':' — fill-from-list field")

    # ── C. boolean ───────────────────────────────────────────────────────────
    if n["trigger"] in ("YES", "NO"):
        return done("boolean", f"trigger '= {n['trigger']}' — yes/no gate")
    if re.search(rf"\b(?:indicate|confirm|state)\s+whether\b", low):
        return done("boolean", "'indicate whether …'")
    if starts_attest or re.search(rf"\b{ATTEST}\b", low) and len(words) <= 6:
        return done("boolean", "attestation / acknowledgement")
    if starts_aux:
        if _COMPOUND.search(core):
            return done("text", "yes/no + explanation demanded in the same field")
        return done("boolean", "auxiliary-verb question")
    if t.endswith("?") and not starts_wh and not starts_elicit and not has_wh \
            and not re.search(rf"\b{ELICIT}\b", low) and not _COMPOUND.search(core):
        return done("boolean", "elliptical yes/no (verb-initial or noun+'?')")

    # ── D. long declarative with nothing being asked ─────────────────────────
    if not asks and len(words) >= 12:
        return done("note", "long declarative sentence, nothing asked")

    # ── E. text (default) ────────────────────────────────────────────────────
    return done("text", "open-ended question or free-entry field")
