#!/usr/bin/env python3
"""Ingest the real governance-team questions from the source workbook into
backend/src/govhub/engine/seed/teams.json.

WHY THIS EXISTS. The seed previously carried ONE "question" per team — the
`What artifacts must the submitter complete` cell, wrapped in a sentence. The
actual assessment questions each team asks, which is most of what a submitter
answers in round two, were never ingested at all: 324 of them for Expansion
of Data Use, 205 for Software Vendor Renewals.

SOURCE. docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog Types.xlsx.
Each governance team has its own tab. Inside a tab, below the request-type
matrix, sits a questionnaire block: a header row naming every service-catalog
request type, then one row per question with a per-request-type applicability
cell. A cell of "N/A"/"No"/blank means that team does not ask that question
for that request type; anything else ("Yes", "X", a note) means it does.

That per-tab block is authoritative, NOT the consolidated `All Gov Team Qs`
sheet — the consolidated sheet is missing several teams outright (On-Prem
Hosting, the three Legal-Tech teams), and would have silently under-seeded
them by 39 questions.

WHAT COMES OUT. `app/seed/question_type_rule.py` already works out, per row,
whether it is a yes/no, a pick-list, a free-text field, or not a question at
all — plus its section code, its trigger, its label prefix, and a subtype
(number/date/email/phone/url). An earlier version of this script computed all
of that and then wrote `boolean` or `text` and nothing else, which is why 511
rows reached submitters as bare spreadsheet cells: no options on a pick-list,
no gate on a follow-up, roster fields asked one per conversational turn. It is
all persisted now.

Five kinds, and they are NOT interchangeable:

  * `question`    — a real assessment question with an answer. Fact extraction
    can fill it from an uploaded document.
  * `field`       — a roster/contact/reference value (Business Owner Email, APM
    Number, Contact Phone Number). Same answerability, but asking 31 of these
    one at a time in a chat is a typing test; they carry a `group` so the UI
    can render one block per owner/contact instead.
  * `conditional` — a follow-up that only exists if an earlier answer went a
    certain way ("If you selected 'yes,' list the previous OAGC ID"). Carries
    `askWhen` naming the row above it, and is not asked otherwise.
  * `artifact`    — a request to attach a document, from the tab's `What
    artifacts must the submitter complete` column. Answerable only by the
    artifact matcher; see app/ai/artifact_graph.py on why pointing fact
    extraction at one echoes the requirement back as its own answer.
  * `note`        — not an ask at all. Kept verbatim, never posed.

VERBATIM STILL MEANS VERBATIM. `text` is the workbook cell, unchanged; this
script has no authority to reword a compliance question. Everything it works
out about a row is stored ALONGSIDE the text — `type`, `options`, `kind`,
`askWhen`, `group`, `editorialNote` — never folded into it. `editorialNote`
carries the workbook author's notes-to-self ("(INCLUDE SELECTIONS)", "ADD THIS
QUESTION", "on old form") so the render layer can drop them from what the
submitter reads while the seed keeps the row intact.

Run:  python scripts/ingest_team_questions.py [--check] [--report]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from govhub.engine.seed.artifact_rule import parse_artifacts  # noqa: E402
from govhub.engine.seed.question_type_rule import classify  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog Types.xlsx"
SEED = ROOT / "backend/src/govhub/engine/seed/teams.json"

# The two request types this build is scoped to, and their exact column
# headers in every team tab.
REQUEST_TYPES = {
    "Expansion of Data Use": "Expansion of Data Use",
    "Software Vendor Renewals": "Software Vendor Renewals",
}

# A cell meaning "this team does not ask this question for this request type".
NOT_APPLICABLE = {"", "n/a", "na", "no", "none", "-", "–"}

ARTIFACT_PREFIX = "Please attach or describe the required artifact(s): "

# Rows inside a questionnaire block that are structural, not asks.
_NOISE = re.compile(
    r"^(use the questionnaire|questionnaire list|questions?$|n/?a$|tbd$|see |note:)",
    re.IGNORECASE,
)

# Helper prose sitting under the field it explains. NOT the same as a short
# field label: "Vendor Legal Name" is a real ask, "This individual would be
# the person at the vendor responsible for..." is guidance about the ask
# above it. Filtering by length alone would delete the former, so this keys
# on the declarative openings guidance actually uses.
_GUIDANCE = re.compile(
    r"^(this (individual|person|section|field|form|question|document)|"
    r"the following|for example|e\.g\.|i\.e\.|if yes[, ]|if no[, ]|"
    r"please note|reminder|instructions?:)",
    re.IGNORECASE,
)

# Bullet glyphs and list numbering the workbook carries into the cell text.
_BULLET = re.compile(r"^\s*(?:[o•▪·*\-–—]\s+|\d+[.)]\s*(?=\S))")

# ---------------------------------------------------------------------------
# Editorial residue — the workbook author talking to the workbook author
# ---------------------------------------------------------------------------
# "Project status? (INCLUDE SELECTIONS)", "Cost savings of offshore work (ADD
# THIS QUESTION)", "Business Owner on old form". These are notes-to-self that
# survived into a question a submitter is asked to answer. Extracted to
# `editorialNote` so the row stays verbatim and the render layer can drop them.
_EDITORIAL = re.compile(
    r"\(\s*(?:INCLUDE\s+SELEC?TIONS?|ADD\s+THIS\s+QUESTION)\s*\)"
    r"|\(\s*include\s+drop\s?down\s+selections?\s*\)"
    r"|\binclude\s+drop\s?down\s+selections?\b"
    r"|\binclude\s+selec?tions?\b"
    r"|\bon old form\b"
    r"|\(\s*SUGGESTION\s+THAT[^)]*\)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Roster / reference fields
# ---------------------------------------------------------------------------
# A value someone looks up, not a judgement they make. Asked one per chat turn
# these are the single biggest source of "why is this so long" — OAGC alone
# opens with eleven of them (Business Owner Name / Email / Department /
# Supervisor Name / Secondary Business Owner …).
_FIELD_TAIL = re.compile(
    r"\b(name|names|email|email address|phone|phone number|title|department|"
    r"address|number|#|id|contact|contacts?\(s\)|manager|recipient|sponsor|"
    r"supervisor|owner|preparer|submitter|supplier|date)\s*\(?s?\)?\s*[:.]?$",
    re.IGNORECASE,
)
# The owner of a field — "Business Owner Name" and "Business Owner Email" are
# two cells of one person's record, and belong on one screen.
_FIELD_GROUP_TAIL = re.compile(
    r"\s+(name|names|email address|email|phone number|phone|title|department|"
    r"address|number|#|id|supervisor name)\s*\(?s?\)?\s*[:.]?$",
    re.IGNORECASE,
)

# A follow-up that only exists because of the row above it.
#
# DELIBERATELY NARROW. The workbook expresses the dependency purely by row
# adjacency, so the anchor is a guess, and a wrong guess HIDES A COMPLIANCE
# QUESTION — the one failure this pipeline must not have. A first, looser
# version anchored "If this Vendor Security Review is for a GovHub project…"
# to the row above it, which happened to be "Manager", and "Integrity: If the
# vendor modified…" to "Availability: …". Both would have vanished.
#
# So this only fires when the row REFERS BACK — "if you selected", "if yes",
# "above". A self-contained precondition ("If using Okta…", "If CVV is stored
# electronically…") keeps its `if` as part of the question and is asked
# normally: answering "n/a" costs one line, never being asked costs an audit.
_CONDITIONAL = re.compile(
    r"^\s*if\s+(?:you\s+(?:selected|answered|indicated|chose)\b"
    r"|(?:yes|no|so|not)\b"
    r"|an?\s+expansion\s+or\s+update\b)"
    r"|^\s*if\s+[^.?]{0,60}\babove\b",
    re.IGNORECASE,
)


def _match_key(text: str) -> str:
    """A decoration-free form of the text, used ONLY to decide whether a row
    is a real question or spreadsheet noise.

    Never stored. The seeded `text` is the workbook cell VERBATIM: these are
    enterprise compliance questions, and this pipeline has no authority to
    reword, retrim or debullet them. An earlier version of this script wrote
    the cleaned form into the seed and silently altered 79 questions (mostly
    stripping "o   " bullet prefixes) — the app now does that tidying at
    render time instead, where it can be undone and where the original is
    always one hover away.
    """
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    prev = None
    while prev != text:
        prev = text
        text = _BULLET.sub("", text).strip()
    return text


def _norm(v) -> str:
    return "" if v is None else str(v).strip()


def _applies(cell) -> bool:
    return _norm(cell).lower() not in NOT_APPLICABLE


def _find_questionnaire_header(rows) -> int | None:
    """The block header is the row naming BOTH request types. Teams format
    their tabs inconsistently (different row offsets, extra preamble), so it
    is located by content rather than by a fixed index."""
    for i, row in enumerate(rows):
        labels = {_norm(c) for c in row}
        if REQUEST_TYPES["Expansion of Data Use"] in labels and (
            REQUEST_TYPES["Software Vendor Renewals"] in labels
        ):
            return i
    return None


def _slug(team_id: str, n: int, request_type: str) -> str:
    suffix = "edu" if request_type == "Expansion of Data Use" else "svr"
    return f"{team_id}_q{n:03d}_{suffix}"


# The subtypes the classifier reports that are genuinely a different input,
# not just a flavour of text. `number` is deliberately absent: "How many
# records will be accessed?" is routinely answered "~50k, mostly claims", and
# a number input would reject that.
_SUBTYPE_AS_TYPE = {"date": "date", "email": "text", "phone": "text", "url": "text"}


def _editorial_note(text: str) -> str | None:
    found = [m.group(0).strip() for m in _EDITORIAL.finditer(text)]
    return "; ".join(dict.fromkeys(found)) or None


def _field_group(core: str) -> str | None:
    """"Business Owner Email" -> "Business Owner". The owner of the value,
    which is what makes two rows belong on one screen."""
    stem = _FIELD_GROUP_TAIL.sub("", core).strip(" :–-")
    words = stem.split()
    if not words or len(words) > 5:
        return None
    return stem or None


def _derive_options(text: str, meta: dict, intake_options: dict[str, list[str]]) -> list[str]:
    """Options for a pick-list, but only where the workbook actually supplies
    them. A `select` with an empty list is worse than a text box — see the
    note in `extract_for_team` — so anything unresolved stays free text.

    Three real sources, in order of certainty:
      1. the row restates an intake question (`§ D.3 …`), whose options are
         authored and published — borrow them;
      2. an `= Any EXCEPT "…"` trigger, which names an option to exclude and
         therefore presupposes the intake list it excludes from;
      3. a parenthesised enumeration at the end of the row.
    """
    section = meta.get("section")
    if section and section in intake_options:
        opts = list(intake_options[section])
        excluded = (meta.get("triggerValue") or "").strip()
        if excluded:
            opts = [o for o in opts if o.strip().lower() != excluded.strip().lower()]
        return opts

    tail = re.search(r"\(([^)]*,[^)]*)\)\s*\??\s*$", text)
    if tail and not re.search(
        r"\b(e\.?g\.?|i\.?e\.?|etc\.?|such as|including|and/or)\b", tail.group(1), re.I
    ):
        parts = [p.strip(" .;") for p in tail.group(1).split(",")]
        # "(or the Project, LO Project, or Program)" is one sentence with
        # commas in it, not three options — a leading "or" gives it away, and
        # splitting it produced the option "or Program".
        if any(re.match(r"^or\b", p, re.I) for p in parts):
            return []
        if len(parts) >= 3 and all(0 < len(p.split()) <= 4 for p in parts):
            return parts
    return []


def extract_for_team(wb, tab: str, team_id: str, intake_options: dict[str, list[str]]) -> tuple[list[dict], int]:
    """Returns (questions applicable to our two request types, catalog size).

    The catalog size counts EVERY distinct question in the team's
    questionnaire, including the ones that apply to none of our request
    types. It exists to answer the question a submitter actually asks:
    "EDOM has 58 questions — why am I only seeing one?" The honest answer is
    that all 58 are marked N/A for both Expansion of Data Use and Software
    Vendor Renewals, and a UI that only ever shows the filtered number can
    never say so.
    """
    if tab not in wb.sheetnames:
        return [], 0
    rows = list(wb[tab].iter_rows(values_only=True))
    header_idx = _find_questionnaire_header(rows)
    if header_idx is None:
        return [], 0

    header = rows[header_idx]
    cols = {
        rt: j
        for rt, label in REQUEST_TYPES.items()
        for j, h in enumerate(header)
        if _norm(h) == label
    }

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    catalog: set[str] = set()
    # The row above, per request type — the only thing a conditional follow-up
    # can be anchored to, because the workbook expresses the dependency purely
    # by putting the two rows next to each other.
    previous: dict[str, dict] = {}

    for row in rows[header_idx + 1 :]:
        # VERBATIM. Only the noise test sees the tidied form.
        text = _norm(row[0])
        probe = _match_key(text)
        if not probe or _NOISE.match(probe) or _GUIDANCE.match(probe):
            continue
        catalog.add(probe.lower())
        for request_type, col in cols.items():
            if col >= len(row) or not _applies(row[col]):
                continue
            # The same question can legitimately appear twice in a tab (teams
            # repeat rows across sections); one ask is enough.
            key = (text.lower(), request_type)
            if key in seen:
                continue
            seen.add(key)
            inferred, meta = classify(text)
            core = meta.get("core") or meta.get("text") or text
            note = _editorial_note(text)

            options = (
                _derive_options(text, meta, intake_options) if inferred == "select" else []
            )
            # A `select` we could not resolve options for stays free text.
            # An empty option list is worse than a text box: relevance.py
            # scores `select` a flat 0.95 with no model call, so an
            # unanswerable question would score as a perfect answer, and both
            # the extraction and interview agents are told to return one of
            # the listed options verbatim — of which there would be none.
            if inferred == "select":
                q_type = "select" if options else "text"
            elif inferred == "boolean":
                q_type = "boolean"
            else:
                q_type = _SUBTYPE_AS_TYPE.get(meta.get("subtype") or "", "text")

            prev = previous.get(request_type)
            is_conditional = bool(_CONDITIONAL.match(core)) and prev is not None
            looks_like_field = (
                inferred != "boolean"
                and not options
                and "?" not in core
                and len(core.split()) <= 8
                and bool(_FIELD_TAIL.search(core))
            )

            if inferred == "note":
                # Not an ask at all — "N/A - Team uses questions on the GOV
                # intake form.", a HIPAA statement, a note about MCID policy.
                q_kind = "note"
            elif is_conditional:
                q_kind = "conditional"
            elif looks_like_field:
                q_kind = "field"
            else:
                q_kind = "question"

            entry = {
                "text": text,
                "type": q_type,
                "required": bool(meta.get("required", True)) or True,
                "evidenceHints": [],
                "options": options,
                "appliesToRequestType": request_type,
                "kind": q_kind,
            }
            section = meta.get("section")
            if section == "NEW":
                # "§ NEW:" marks a question the team added since the last
                # revision. That is provenance for the workbook's authors, not
                # a section a submitter can be shown.
                note = "; ".join(filter(None, [note, "NEW"]))
                section = None
            if note:
                entry["editorialNote"] = note
            if section:
                entry["section"] = section
            # The workbook's trailing TRIGGER marker — "§ D.9 …? – YES" — says
            # this row is only asked when an INTAKE answer went a certain way.
            # `question_type_rule` has always parsed it; nothing ever stored
            # it, so all 8 such rows were asked unconditionally. Carried on a
            # temp key and resolved against the real intake bank in main(),
            # the same way `_askWhenPrev` is: the section code has to be a
            # question that actually exists before it can gate anything.
            if section and meta.get("trigger"):
                entry["_intakeTrigger"] = {
                    "section": section,
                    "trigger": meta["trigger"],
                    "triggerValue": meta.get("triggerValue"),
                }
            if q_kind == "field":
                entry["group"] = _field_group(core) or "Details"
            if q_kind == "conditional":
                # Resolved to a questionId in main(), once ids exist. The
                # parent is the row physically above it in the tab — a real
                # signal, and the only one the workbook gives.
                entry["_askWhenPrev"] = prev["text"]
                entry["_askWhenPrevType"] = prev["type"]

            out.append(entry)
            if q_kind != "note":
                previous[request_type] = entry
    return out, len(catalog)


_ARTIFACT_COL_HEADER = ("artifacts", "submitter")
_ARTIFACT_NA = {"", "n/a", "na", "no", "none", "-", "–", "tbd"}


def _artifacts_cell(wb, tab: str, request_type: Optional[str]) -> Optional[str]:
    """The raw `What artifacts must the submitter complete` cell for one
    request type, straight off the tab — newlines, numbering and all."""
    if not request_type or tab not in wb.sheetnames:
        return None
    ws = wb[tab]
    col = next(
        (
            c
            for c in range(1, ws.max_column + 1)
            if all(w in str(ws.cell(1, c).value or "").lower() for w in _ARTIFACT_COL_HEADER)
        ),
        None,
    )
    if col is None:
        return None
    for r in range(2, min(ws.max_row, 40) + 1):
        if str(ws.cell(r, 2).value or "").strip() == request_type:
            v = ws.cell(r, col).value
            if v is None or str(v).strip().lower() in _ARTIFACT_NA:
                return None
            return str(v).strip()
    return None


def _intake_gate(trig: dict, parent_type: Optional[str]) -> Optional[dict]:
    """Turn a workbook TRIGGER marker into an `askWhen` gate on an intake answer.

    Three markers appear:
      `= YES` / `– YES`  -> ask only when the intake answer is true
      `= NO`             -> ask only when it is false
      `= Any EXCEPT "X"` -> ask unless the intake answer is exactly X

    `whenParentUnknown: "ask"` is the important part and the reason this is
    NOT the same gate a same-tab conditional gets. A conditional ("If you
    selected yes above, list the ID") is meaningless without its parent, so an
    unanswered parent correctly suppresses it. An intake trigger is a
    RELEVANCE claim about a compliance question that stands on its own: if the
    intake question was never asked — skipped as unable to change routing, or
    retired — suppressing the team's question would silently drop a governance
    ask on the strength of a fact nobody established. Unknown means ask.

    Only booleans get an equality gate. A `= YES` hung off a select would be
    comparing True against a string, which is never equal, and would suppress
    the question permanently.
    """
    kind = (trig.get("trigger") or "").upper()
    section = trig["section"]

    if kind in ("YES", "NO"):
        if parent_type != "boolean":
            return None
        return {
            "questionId": section,
            "equals": kind == "YES",
            "whenParentUnknown": "ask",
        }

    if kind == "ANY":
        excluded = (trig.get("triggerValue") or "").strip()
        if not excluded:
            return None
        return {
            "questionId": section,
            "notEquals": excluded,
            "whenParentUnknown": "ask",
        }

    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if the seed has drifted")
    args = ap.parse_args()

    if not WORKBOOK.exists():
        print(f"workbook not found: {WORKBOOK}", file=sys.stderr)
        return 2

    wb = openpyxl.load_workbook(WORKBOOK, data_only=True)
    teams = json.loads(SEED.read_text())

    # Everything authored ONTO a row after it was ingested, keyed by content
    # rather than by position.
    #
    # This script regenerates every assessment row from the workbook, which
    # silently discarded all 503 `helpText` / `evidenceHints` written by
    # scripts/enrich_team_questions.py the first time it was re-run — a full
    # re-author, paid for again, for a change that touched none of the text.
    # Keying on (team, request type, verbatim text) rather than questionId is
    # deliberate: ids are positional, so a row inserted mid-tab renumbers
    # everything below it and a position-keyed merge would reattach help to
    # the wrong questions. The verbatim text IS the identity.
    preserved: dict[tuple[str, str, str], dict] = {}
    for team in teams:
        for q in team.get("questions") or []:
            keep = {k: q[k] for k in ("helpText", "evidenceHints") if q.get(k)}
            if keep:
                key = (team["teamId"], q.get("appliesToRequestType") or "", q["text"])
                preserved[key] = keep

    # Option lists for the rows that restate an intake question. These are
    # authored, published governance content — borrowing them is the one way
    # this pipeline can supply a pick-list without inventing one.
    intake = json.loads((ROOT / "backend/src/govhub/engine/seed/round1_questions.json").read_text())
    intake_options = {q["questionId"]: q.get("options") or [] for q in intake if q.get("options")}
    # Every published intake question, and its type. A trigger may only gate
    # on a question that actually exists and, for a yes/no marker, is actually
    # a boolean — see `_intake_gate`.
    intake_ids = {q["questionId"] for q in intake}
    intake_types = {q["questionId"]: q.get("type") for q in intake}
    unresolved_triggers: list[tuple[str, str, str]] = []
    gated_by_intake = 0
    restored = 0
    artifact_items = 0
    govhub_items = 0
    unparsed_artifacts: list[str] = []

    total = {"Expansion of Data Use": 0, "Software Vendor Renewals": 0}
    report: list[tuple[str, int, int, int]] = []
    kinds: dict[str, int] = {}

    for team in teams:
        tab = team.get("sourceTab")
        team_id = team["teamId"]

        # Artifact questions already in the seed are preserved verbatim —
        # they came from the tab's artifacts column and are hand-verified.
        # Anything without an explicit kind is one of those.
        artifacts = [
            {**q, "kind": "artifact"}
            for q in (team.get("questions") or [])
            if q.get("kind", "artifact") == "artifact"
        ]
        # Break each artifacts cell into the individual artifacts it names.
        # Read back off the WORKBOOK rather than the stored `text`, because
        # the stored copy has already had its newlines flattened — Privacy's
        # three artifacts arrived as the single run-on string "PIA Intake PIA
        # Presentation Deck PIA Schedule", which no separator can recover.
        # `text` itself is left exactly as it was: it is the sealed record.
        for a in artifacts:
            cell = _artifacts_cell(wb, tab, a.get("appliesToRequestType")) if tab else None
            items = parse_artifacts(cell) if cell else []
            if items:
                a["artifactItems"] = [dict(i) for i in items]
                artifact_items += len(items)
                govhub_items += sum(1 for i in items if i["kind"] == "govhub_intake")
            else:
                # Loud rather than silent: an artifact question with nothing
                # parsed still poses the raw cell, which is the behaviour this
                # whole change exists to remove.
                unparsed_artifacts.append(a["questionId"])

        assessments, catalog_size = (
            extract_for_team(wb, tab, team_id, intake_options) if tab else ([], 0)
        )
        for n, q in enumerate(assessments, start=1):
            q["questionId"] = _slug(team_id, n, q["appliesToRequestType"])

        # Now that ids exist, anchor each conditional to the row above it.
        by_text = {(q["text"], q["appliesToRequestType"]): q for q in assessments}
        for q in assessments:
            parent_text = q.pop("_askWhenPrev", None)
            parent_type = q.pop("_askWhenPrevType", None)
            if parent_text is None:
                continue
            parent = by_text.get((parent_text, q["appliesToRequestType"]))
            if parent is None:
                q["kind"] = "question"  # unanchorable — ask it rather than lose it
                continue
            # A boolean parent gates on "yes"; anything else gates on merely
            # having been answered, because "If you selected …" after a
            # free-text row can only mean "if you said something".
            q["askWhen"] = (
                {"questionId": parent["questionId"], "equals": True}
                if parent_type == "boolean"
                else {"questionId": parent["questionId"], "answered": True}
            )

        # Intake triggers. Resolved here because the section code has to name
        # a question that genuinely exists in the published intake bank — a
        # code the workbook invented, or one retired since, must gate nothing
        # rather than gate on a key no answer will ever have.
        for q in assessments:
            trig = q.pop("_intakeTrigger", None)
            if trig is None or trig["section"] not in intake_ids:
                if trig is not None:
                    unresolved_triggers.append((team_id, q["questionId"], trig["section"]))
                continue
            gate = _intake_gate(trig, intake_types.get(trig["section"]))
            if gate:
                # Never overwrite a same-tab conditional gate: that one is
                # anchored to the row above and is the more specific claim.
                q.setdefault("askWhen", gate)
                gated_by_intake += 1

        # A "group" of one is not a group — it would render as a one-field
        # block per row, which is the very thing grouping exists to stop.
        # Those fold into the team's catch-all.
        for request_type in REQUEST_TYPES:
            sized: dict[str, int] = {}
            for q in assessments:
                if q["kind"] == "field" and q["appliesToRequestType"] == request_type:
                    sized[q["group"]] = sized.get(q["group"], 0) + 1
            for q in assessments:
                if (
                    q["kind"] == "field"
                    and q["appliesToRequestType"] == request_type
                    and sized.get(q["group"], 0) < 2
                ):
                    q["group"] = "Reference details"

        for q in assessments:
            q.pop("_intakeTrigger", None)
            carried = preserved.get(
                (team_id, q.get("appliesToRequestType") or "", q["text"])
            )
            if carried:
                # setdefault, not update: if this run derived evidence hints
                # from the workbook itself they outrank an authored guess.
                for k, v in carried.items():
                    q.setdefault(k, v)
                restored += 1
            kinds[q["kind"]] = kinds.get(q["kind"], 0) + 1
        team["questions"] = artifacts + assessments
        # Every distinct question in this team's questionnaire, whether or not
        # it applies to our two request types. Lets the UI say "58 questions,
        # none of them apply to this request" instead of silently showing one.
        team["catalogQuestionCount"] = catalog_size + len(artifacts)

        edu = sum(1 for q in team["questions"] if q["appliesToRequestType"] == "Expansion of Data Use")
        svr = sum(
            1 for q in team["questions"] if q["appliesToRequestType"] == "Software Vendor Renewals"
        )
        total["Expansion of Data Use"] += edu
        total["Software Vendor Renewals"] += svr
        if team["questions"]:
            report.append((team["teamName"], len(team["questions"]), edu, svr))

    payload = json.dumps(teams, indent=2, ensure_ascii=False) + "\n"

    if args.check:
        if SEED.read_text() != payload:
            print("teams.json is stale — run scripts/ingest_team_questions.py", file=sys.stderr)
            return 1
        print("teams.json is up to date.")
        return 0

    SEED.write_text(payload, encoding="utf-8")

    print(f"{'TEAM':46s} {'all':>5s} {'EDU':>5s} {'SVR':>5s}")
    for name, n, edu, svr in sorted(report, key=lambda r: -r[1]):
        print(f"{name[:46]:46s} {n:5d} {edu:5d} {svr:5d}")
    print()
    print(f"{'TOTAL':46s} {sum(r[1] for r in report):5d} "
          f"{total['Expansion of Data Use']:5d} {total['Software Vendor Renewals']:5d}")
    print()
    print("kinds:", ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())))
    typed = {}
    conds = notes = 0
    for team in teams:
        for q in team.get("questions", []):
            typed[q["type"]] = typed.get(q["type"], 0) + 1
            conds += 1 if q.get("askWhen") else 0
            notes += 1 if q.get("editorialNote") else 0
    print("types:", ", ".join(f"{k}={v}" for k, v in sorted(typed.items())))
    print(f"gated by askWhen: {conds}   carrying an editorial note: {notes}")
    print(f"  of those, gated on an INTAKE answer: {gated_by_intake}")
    print(f"authored help carried across this re-ingest: {restored}")
    print(f"artifact cells parsed into {artifact_items} individual artifacts "
          f"({govhub_items} of them THIS product's own intake form)")
    if unparsed_artifacts:
        print(f"  UNPARSED artifact cells ({len(unparsed_artifacts)}): {unparsed_artifacts}")
    # Loud, not silent. A trigger that names a question the intake bank does
    # not have is exactly how this went unnoticed the first time: the marker
    # was parsed, discarded, and nothing said so. If this list is ever
    # non-empty the workbook and the intake bank have drifted apart.
    if unresolved_triggers:
        print(f"  UNRESOLVED triggers ({len(unresolved_triggers)}) — section code not in the intake bank:")
        for team_id, qid, section in unresolved_triggers:
            print(f"    {team_id}/{qid}: § {section}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
