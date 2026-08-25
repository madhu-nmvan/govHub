#!/usr/bin/env python3
"""Ingest the REAL intake/trigger questions from the source workbook into
backend/src/govhub/engine/seed/round1_questions.json.

WHY THIS EXISTS. The intake bank was hand-designed rather than sourced: 9
questions, of which 2 were invented outright. The workbook's own trigger
logic references 34 distinct question codes, so routing was deciding 23
governance teams on roughly a sixth of its real inputs — Compliance-
Technology's rule is "any TWO of seven conditions" and we held three of the
seven.

SOURCES, both in docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog
Types.xlsx:
  * "Intake Questions"  — 115 rows, the real intake form. 67 carry a code
    prefix (AI.1, D.3, GI.13 …) plus Type, Selections and Required.
  * "Trigger Logic"     — per-team activation rules, written in prose and
    referencing those codes ("D.9 … = YES", "any TWO of …").

This script ingests the QUESTIONS only. It reads Trigger Logic solely to
decide WHICH questions matter, never to rewrite teams.json rules — those are
hand-verified and `routing_engine` is proven against them. Widening the rules
to use the newly available codes is a separate, reviewed change.

VERBATIM. Question text is the workbook cell exactly, including its code
prefix. Presentation tidying happens at render time only
(frontend/src/lib/questionText.ts), never here — see the note in
scripts/ingest_team_questions.py about the 79 questions an earlier version of
that script silently altered.

Run:  python scripts/ingest_intake_questions.py [--check] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog Types.xlsx"
SEED = ROOT / "backend/src/govhub/engine/seed/round1_questions.json"

# Columns in "Intake Questions".
C_SECTION, C_NUM, C_PERSONA, C_QUESTION = 0, 1, 2, 3
C_SOURCE, C_REQUIRED, C_HELP, C_SELECTIONS, C_TYPE = 4, 5, 6, 7, 8

CODE = re.compile(r"^\s*([A-Z]{1,4}\.\d{1,2})\b")

# Workbook Type -> our QuestionType. "Singe Select" is a typo that appears 36
# times, i.e. more often than the correct spelling; both must map.
TYPE_MAP = {
    "single select": "select",
    "singe select": "select",
    "multi-select": "multiselect",
    "multi select": "multiselect",
    "select from predefined list": "select",
    "single select from directory": "text",
    "multi-select from directory": "text",
    "single select from pre-defined gov task force lead list": "text",
    "date selection": "date",
    "text": "text",
    "checkbox": "boolean",
    "attachment": "text",
}

YES_NO = {"yes", "no"}


def _norm(v) -> str:
    return "" if v is None else str(v).replace("\xa0", " ").strip()


def _split_options(raw: str) -> list[str]:
    """Selections are comma separated — except where they are newline
    separated, and except where an option legitimately contains a comma
    ("Pricing and UW, Risk Assessment"). Newlines win when present, because a
    cell that used them used them for every option."""
    raw = raw.strip().lstrip("`").strip()
    if not raw:
        return []
    parts = raw.split("\n") if "\n" in raw else raw.split(",")
    out = []
    for p in parts:
        p = p.strip().lstrip("-•").strip()
        if p:
            out.append(p)
    return out


def _infer_type(declared: str, options: list[str]) -> str:
    """Declared type first; the option set decides the ambiguous cases.

    A two-option Yes/No list is a boolean regardless of what the sheet calls
    it — that is what makes it render as Yes/No buttons and score
    deterministically instead of going through the prose judge.
    """
    lowered = {o.strip().lower() for o in options}
    if lowered and lowered <= YES_NO:
        return "boolean"
    mapped = TYPE_MAP.get(declared.strip().lower())
    if mapped:
        return mapped
    if options:
        return "select"
    return "text"


def load_trigger_codes(wb) -> set[str]:
    """Every question code the trigger logic actually depends on."""
    ws = wb["Trigger Logic"]
    blob = " ".join(_norm(r[0]) for r in ws.iter_rows(values_only=True) if r[0])
    return set(re.findall(r"\b([A-Z]{1,4}\.\d{1,2})\b", blob))


def load_intake(wb) -> dict[str, dict]:
    ws = wb["Intake Questions"]
    rows = list(ws.iter_rows(values_only=True))
    out: dict[str, dict] = {}
    for r in rows[1:]:
        text = _norm(r[C_QUESTION] if len(r) > C_QUESTION else None)
        if not text:
            continue
        m = CODE.match(text)
        if not m:
            continue  # uncoded rows are form furniture, not trigger inputs
        code = m.group(1)
        if code in out:
            continue  # first occurrence wins; later rows repeat it per section
        options = _split_options(_norm(r[C_SELECTIONS] if len(r) > C_SELECTIONS else None))
        declared = _norm(r[C_TYPE] if len(r) > C_TYPE else None)
        required_raw = _norm(r[C_REQUIRED] if len(r) > C_REQUIRED else None)
        out[code] = {
            "questionId": code,
            "text": text,  # VERBATIM, code prefix included
            "type": _infer_type(declared, options),
            "required": required_raw.lower().startswith("required"),
            "options": options,
            "evidenceHints": [],
            "sourceCode": code,
            "section": _norm(r[C_SECTION] if len(r) > C_SECTION else None),
            "helpText": _norm(r[C_HELP] if len(r) > C_HELP else None) or None,
            # e.g. "Required if MPI.1 = YES" — real conditional logic the sheet
            # states in prose. Carried through unparsed rather than guessed at.
            "requiredWhenRaw": required_raw if "if" in required_raw.lower() else None,
            "askWhen": None,
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    wb = openpyxl.load_workbook(WORKBOOK, data_only=True)
    needed = load_trigger_codes(wb)
    intake = load_intake(wb)

    existing = json.loads(SEED.read_text())
    by_id = {q["questionId"]: q for q in existing}

    keep: list[dict] = []

    # request_type stays exactly as it is: it is this build's own selector for
    # the two request types in scope, and routing_engine + every seeded team
    # rule keys off its literal option strings.
    if "request_type" in by_id:
        keep.append(by_id["request_type"])

    added, updated, absent = [], [], []
    for code in sorted(needed):
        q = intake.get(code)
        if q is None:
            absent.append(code)
            continue
        if code in by_id:
            # Preserve the hand-written rationale ("why am I being asked
            # this") — the workbook has no equivalent field and that copy was
            # reviewed.
            q["rationale"] = by_id[code].get("rationale")
            q["askWhen"] = by_id[code].get("askWhen")
            updated.append(code)
        else:
            q["rationale"] = None
            added.append(code)
        keep.append(q)

    # Anything previously seeded that the trigger logic does not reference.
    orphans = [
        q["questionId"]
        for q in existing
        if q["questionId"] not in needed and q["questionId"] != "request_type"
    ]

    print(f"trigger logic references : {len(needed)} codes")
    print(f"found in Intake Questions: {len(needed) - len(absent)}")
    print(f"  kept/updated           : {len(updated)}  {updated}")
    print(f"  newly added            : {len(added)}  {added}")
    print()
    print(f"NOT in the Intake Questions sheet ({len(absent)}): {absent}")
    print(f"previously seeded but unreferenced ({len(orphans)}): {orphans}")
    print()
    print(f"resulting bank size      : {len(keep)}  (was {len(existing)})")

    if args.check or args.dry_run:
        return 0

    SEED.write_text(json.dumps(keep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {SEED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
