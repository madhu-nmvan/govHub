#!/usr/bin/env python3
"""Author `conversationalText` for every question in both banks.

WHY THIS EXISTS. Both banks are transcriptions. `round1_questions.json` came
out of the intake form and `teams.json` out of 23 governance questionnaire
tabs, and both were transcribed VERBATIM on purpose — the question of record
has to be the question the governance owner actually published. What that
gives a submitter, though, is the spreadsheet:

    "§  GI.13 Does this request carry regulatory or reputational risks that
     could impact Public Affairs or investors' perception of the company
     (similar to how Government Relations/Public Relations would think about
     it)? = YES"

    "o   Is the data going to a vendor, what contracts are in place with that
     vendor?"

    "Who will be performing the offshore work? Identify if the offshore work
     will be performed by third party vendor, Carelon Global Solution (CGS),
     or both. (SUGGESTION THAT EACH VENDOR HAVE THEIR OWN TICKETS AS THE WORK
     MAY DIFFER BETWEEN VENDORS)"

The question code, the trigger annotation, the bullet leader and the note the
workbook author left themselves are all noise to the person answering, and the
last one is worse than noise — it is an instruction aimed at somebody else.

WHAT IT WRITES. One field, `conversationalText`, appended last on the row:
the same question asked the way a colleague would ask it out loud.

WHAT IT MUST NOT DO — and this is the whole design. It is ADDITIVE. `text`
keeps the published wording forever, `question_bank.question_text` still
stamps `text` (not this) onto a stored Answer, and the UI's ⓘ still reveals
`text`. A rewrite can drift, and a drifted rewrite is a compliance defect that
nobody is positioned to catch: "Do you transmit, store, or process PHI outside
the continental US?" softened into "Is any of your data hosted abroad?" is a
materially easier question, and a submitter who answers the easier one
honestly still produces a wrong record — the reviewing team only ever sees the
answer and the wording they themselves wrote. Keeping `text` on the wire is
what makes drift visible instead of silent. Null is a perfectly good value: a
row with no rewrite simply renders `text`.

The prompt below is therefore the product, not the plumbing. It is tuned for
one thing — asking EXACTLY what the original asks, never narrower, never
broader, never easier — and the writer re-checks the model's work for dropped
acronyms and un-stripped question codes before letting anything land.

REVIEW BEFORE YOU TRUST IT. Output is generated once and committed to the seed
as data: diffable, reviewable by a governance owner, frozen until someone
re-runs this. It is not generated per request at runtime.

Run:  python scripts/enrich_conversational_text.py [--force] [--limit N]
                                                   [--dry-run] [--only BANK]
      --force    re-author rows that already have conversationalText
      --limit    stop after N batches (for a cheap look at the output first)
      --dry-run  print what would be written, touch nothing
      --only     teams | intake  (default: both)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from govhub.engine.ai.llm import chat_completion  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TEAMS = ROOT / "src/govhub/engine/seed/teams.json"
INTAKE = ROOT / "src/govhub/engine/seed/round1_questions.json"

BATCH = 15

SYSTEM = """You rewrite Elevance Health governance questions so a person can read them.

Every question below is asked of a submitter raising a technology/AI request, and every
one was transcribed VERBATIM out of a governance team's own questionnaire spreadsheet.
It shows: question codes, trigger annotations, notes the workbook author left themselves,
ALL-CAPS asides, "o" bullet leaders, doubled spaces, and sentences written for a
reviewer's eye rather than a submitter's.

For each one return `conversationalText`: THE SAME QUESTION, asked the way a colleague
sitting next to them would ask it out loud.

THE SAME QUESTION is the entire job, and the way to fail it is by being helpful. Your
rewrite must ask for exactly what the original asks for — not less, not more, and above
all not something easier to answer. The submitter's answer becomes a compliance record;
if you quietly asked them a softer question, they answer honestly and the record is
wrong, and nobody downstream is positioned to notice.

DROP — these are artifacts of the spreadsheet, never part of the ask:
- leading question codes and numbering: "GI.13", "D.5", "AI.1", "27.", "3.", "§", and
  "o" / "o " bullet leaders
- the workbook author's notes to themselves: "(INCLUDE SELECTIONS)", "include drop down
  selections", "(ADD THIS QUESTION)", "(SUGGESTION THAT EACH VENDOR HAVE THEIR OWN
  TICKETS ...)", "on old form", "NEW"
- a trailing routing annotation copied off the trigger sheet — "= YES", "– YES",
  '= Any EXCEPT "No Data Center Deployment Location"'. That records when this team gets
  pulled in; it is not part of what you are asking. Drop only the trailing "= <value>"
  clause, never the question in front of it.
- ALL-CAPS shouting becomes sentence case, and stray asterisks, doubled spaces and
  "What is/are" / "(s)" hedges become ordinary English — resolved to the PLURAL, so that
  one-or-more stays answerable. "What is/are the target deployment environment(s)?"
  becomes "What are the target deployment environments?", NEVER "What is the target
  deployment environment?"

KEEP, EXACTLY AS WRITTEN:
- every proper noun, product, system, form, team and acronym, spelled and capitalised
  exactly as the original spells it — "Carelon Global Solution (CGS)", "DaaS",
  "AppStream", "GOVHub", "APM", "PHI", "PI", "PFI", "PCI", "SIR". Copy them character
  for character even where the original looks like it has a typo. Never expand an
  acronym the original leaves short, never shorten one it spells out.
- every enumerated option, threshold, character limit, date, timeframe and example the
  original gives: "200 Character Minimum and 1000 character Max", "(e.g. contractors,
  consultants, SaaS provider, cloud service provider, AI service (LLMs))"
- the original's connectives and its parenthetical definitions, character for character.
  "and/or" stays "and/or" and never becomes "or". '(collectively "Data")' stays
  '(collectively "Data")' and never becomes "(collectively referred to as 'Data')".
  "1000 character Max" stays "1000 character Max" and is never re-cased or expanded to
  "maximum". "i.e." stays "i.e." and never becomes "e.g." — one says the list is the
  whole of it, the other says it is a sample. These read as clutter; they are the part a
  reviewer checks.
- every distinct ask. If the original bundles three things, your rewrite carries all
  three. Dropping two so it reads nicely is the worst thing you can do here.
- any condition attached to the ask ("If you selected any audience(s) above, ...")

NEVER:
- never invent a requirement, threshold, example, system, deadline or reassurance that
  is not in the original
- never narrow ("data" -> "member data"), never broaden ("PHI" -> "any data"), never
  soften a hard test ("collected, used, disclosed, and/or maintained" -> "used")
- never turn a closed list into an open one. "the required artifact: X" is not
  "artifacts such as X", and "the only acceptable mechanisms are A, B and C" is not
  "mechanisms like A, B and C".
- never add or drop a quantity or scope word. "Which do you intend to use?" must not
  become "Which ONE do you intend to use?" — the original allows more than one answer and
  the rewrite just forbade it. Same for "all", "each", "only", "any", "primary".
- never answer it, hint at the expected answer, or explain why it is being asked
- never add "please", "kindly", "if applicable", or a preamble like "We'd like to know"
- it stays ONE question: one thing the submitter answers in one box. A row that bundles
  several asks keeps them bundled inside that one question — never split it into a
  numbered checklist, and never drop an ask to get it down to a single sentence.

VOICE:
- address the submitter as "you", contractions welcome, no form-speak
- one sentence where the original allows it; if the original genuinely bundles several
  asks, lead with one question and carry the rest inside it. Aim to come out no longer
  than the original — if yours is meaningfully longer, you have added something.
- a bare field label ("Business Owner Email") becomes the natural ask for that value
  ("What's the business owner's email address?")
- an artifact row ("Please attach or describe the required artifact(s): X, Y, Z")
  becomes a natural request that still names X, Y and Z exactly
- the option list is shown to the submitter as buttons right next to the question. You
  are given it for context only — never recite the options in your rewrite unless the
  original text itself spells them out. "Select the type of request:" becomes "What type
  of request is this?", not "What type of request is this? (Select from: ...)".
- if the original is already plain and readable, a near-verbatim answer is the correct
  answer. A light touch beats an unnecessary rewrite.

WORKED EXAMPLE
original: "Who will be performing the offshore work? Identify if the offshore work will
be performed by third party vendor, Carelon Global Solution (CGS), or both. (SUGGESTION
THAT EACH VENDOR HAVE THEIR OWN TICKETS AS THE WORK MAY DIFFER BETWEEN VENDORS)"
GOOD: "Who's actually doing the offshore work — a third party vendor, Carelon Global
Solution (CGS), or both?"
  the note to the workbook author is gone, all three answers survive verbatim, and it
  asks neither more nor less than the original.
BAD: "Who's doing the offshore work?"  — drops the three options the team needs to see.
BAD: "Which vendor is doing the offshore work?"  — narrows it; CGS is not a third party
vendor here, and "both" has become unanswerable.
BAD: "Who's doing the offshore work, and should each vendor get its own ticket?"  — the
aside was an instruction to the workbook author, not a second question.

Return JSON: {"items":[{"id":"<questionId>","conversationalText":"..."}]}
One entry per question given, ids echoed exactly. Never return the question's text."""


def _clean(s: str) -> str:
    """Collapse the workbook's whitespace — including the non-breaking spaces
    that ride along with the "§" and "o" leaders."""
    return re.sub(r"\s+", " ", s or "").strip()


# ---------------------------------------------------------------------------
# Guards. The model is asked for a faithful rewrite; these check it got one.
# ---------------------------------------------------------------------------

# Anything with two or more capitals in it: PHI, CGS, DaaS, AppStream, GOVHub,
# APM, LLM, PPT, SIR, URL. The names and acronyms a governance team reads the
# question by, and the first thing a "nicer" rewrite tends to lose.
_ACRONYM = re.compile(r"\b(?=[A-Za-z]*[A-Z][A-Za-z]*[A-Z])[A-Za-z][A-Za-z0-9]{1,14}\b")

# Words that only ever appear as shouting or as trigger-sheet grammar, and are
# supposed to disappear.
_NOT_A_NAME = {
    "YES", "NO", "EXCEPT", "ANY", "ALL", "AND", "OR", "NOT", "THE", "THIS",
    "ADD", "QUESTION", "INCLUDE", "INCLUDED", "SELECTIONS", "NEW", "TBD", "NA",
    "IF", "OF", "TO", "FOR", "WITH", "THAT", "THEIR", "OWN", "MAY", "BETWEEN",
    "EACH", "HAVE", "WILL", "WORK", "AS", "IS", "ARE", "SUGGESTION",
}

# A run of three or more shouted words is the workbook author raising their
# voice, not a system name. Blank it before hunting for acronyms.
_SHOUT_RUN = re.compile(r"(?:\b[A-Z][A-Z0-9/&'-]{1,}\b[ ,]+){2,}\b[A-Z][A-Z0-9/&'-]{1,}\b")

# A question code — "GI.13", "PI.1", "D.9", "27." — is a spreadsheet locator the
# rewrite is meant to strip, so it must not be mistaken for a name the rewrite
# has to keep. "PI.1" in particular collides with PI, which IS a name where the
# question body actually uses it.
_CODE = re.compile(r"(?:§|\b[A-Z]{1,3}\s*\.\s*\d+(?:\.\d+)*|(?<![\w.])\d{1,2}\s*\.)")

# A question code the rewrite was supposed to strip, still leading the line.
_UNSTRIPPED_CODE = re.compile(r"^\s*(?:[§o]\s|\d+\s*\.|[A-Z]{1,3}\s*\.\s*\d)")


def _names(text: str) -> list[str]:
    """The proper nouns / acronyms in `text` that a faithful rewrite must carry."""
    body = _SHOUT_RUN.sub(" ", _CODE.sub(" ", _clean(text)))
    seen: list[str] = []
    for tok in _ACRONYM.findall(body):
        if tok.upper() in _NOT_A_NAME or tok in seen:
            continue
        seen.append(tok)
    return seen


def _reject(original: str, rewrite: str) -> str | None:
    """Why this rewrite must not be written, or None if it is sound.

    Rejecting is cheap and safe: a row with no `conversationalText` renders its
    published `text`, which is what shipped before this script existed.
    """
    if not rewrite:
        return "empty"
    if len(rewrite.split()) < 3:
        return "too short to be a question"
    if len(rewrite) > int(len(_clean(original)) * 1.5) + 60:
        return "longer than the original — the model added something"
    if _UNSTRIPPED_CODE.search(rewrite):
        return "still carries the question code"
    lost = [n for n in _names(original) if n not in rewrite]
    if lost:
        return f"dropped {', '.join(lost)}"
    return None


# ---------------------------------------------------------------------------
# Prompting
# ---------------------------------------------------------------------------


def _describe(q: dict) -> str:
    bits = [f'id: {q["questionId"]}', f'question: {_clean(q["text"])}']
    bits.append(f'answer type: {q.get("type", "text")}')
    if q.get("kind") == "field":
        bits.append(f'this is a bare reference field in the "{q.get("group")}" block')
    if q.get("kind") == "artifact":
        items = "; ".join(
            i.get("label", "") for i in (q.get("artifactItems") or []) if i.get("label")
        )
        bits.append(f"this asks for documents to be attached: {items}" if items else
                    "this asks for documents to be attached")
    if q.get("kind") == "conditional" or q.get("askWhen"):
        bits.append("this is a follow-up, only shown after an earlier answer")
    if q.get("section"):
        bits.append(f'section: {q["section"]}')
    if q.get("editorialNote"):
        bits.append(
            f'the workbook author left a note on this row ({q["editorialNote"]}) — '
            "it is not part of the question and must not appear in your rewrite"
        )
    if q.get("options"):
        bits.append(f'options the submitter picks from: {"; ".join(q["options"])}')
    return "- " + "\n  ".join(bits)


def _prompt(header: str, batch: list[dict]) -> str:
    return "\n".join([header, ""] + [_describe(q) for q in batch])


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


class Counter:
    def __init__(self) -> None:
        self.batches = 0
        self.written = 0
        self.rejected = 0


def _selector(questions: list[dict], force: bool) -> list[dict]:
    """The rows this run is responsible for. Notes are headings, not questions;
    a row that already carries a rewrite is left alone unless --force."""
    return [
        q
        for q in questions
        if q.get("kind") != "note" and (force or not q.get("conversationalText"))
    ]


def _run_batch(
    header: str,
    label: str,
    chunk: list[dict],
    by_id: dict[str, dict],
    counts: Counter,
    *,
    dry: bool,
) -> None:
    counts.batches += 1
    try:
        raw = chat_completion(
            SYSTEM,
            _prompt(header, chunk),
            json_mode=True,
            temperature=0.2,
            max_tokens=3000,
        )
        items = json.loads(raw).get("items", [])
    except Exception as exc:  # noqa: BLE001
        print(f"  ! {label} batch {counts.batches}: {type(exc).__name__} {exc}", flush=True)
        return

    kept = 0
    for item in items:
        # Matched by id, NEVER by position: key order differs row to row in
        # teams.json (questionId is first on some rows and ninth on others),
        # and the model is free to reorder or drop entries.
        q = by_id.get(item.get("id"))
        if q is None:
            continue
        # The one invariant: this is additive. If a model ever tries to hand
        # back a replacement question, this is where it stops.
        assert "text" not in item, "the model must not return question text"
        rewrite = _clean(item.get("conversationalText", ""))
        why = _reject(q["text"], rewrite)
        if why:
            counts.rejected += 1
            print(f"    - {q['questionId']}: rejected ({why})", flush=True)
            if dry:
                print(f"       had: {rewrite}")
            continue
        if dry:
            print(f"    {q['questionId']}\n       was: {_clean(q['text'])[:110]}")
            print(f"       now: {rewrite}")
        else:
            # Pop first so the field lands LAST on the row, after helpText,
            # on a re-run as well as a first run.
            q.pop("conversationalText", None)
            q["conversationalText"] = rewrite
        kept += 1
        counts.written += 1
    print(
        f"  {label:28s} batch {counts.batches:3d}  +{kept}/{len(chunk)}",
        flush=True,
    )


def enrich_teams(teams: list[dict], counts: Counter, *, force: bool, limit: int | None,
                 dry: bool) -> None:
    print(f"teams.json — {sum(len(t.get('questions', [])) for t in teams)} rows "
          f"across {len(teams)} teams", flush=True)
    for team in teams:
        todo = _selector(team.get("questions", []), force)
        if not todo:
            continue
        by_id = {q["questionId"]: q for q in team["questions"]}
        header = (
            f'Governance team: {team["teamName"]}. These are its own questionnaire '
            "rows, transcribed verbatim."
        )
        for i in range(0, len(todo), BATCH):
            if limit is not None and counts.batches >= limit:
                return
            _run_batch(header, team["teamId"], todo[i : i + BATCH], by_id, counts, dry=dry)


def enrich_intake(questions: list[dict], counts: Counter, *, force: bool,
                  limit: int | None, dry: bool) -> None:
    print(f"round1_questions.json — {len(questions)} intake questions", flush=True)
    todo = _selector(questions, force)
    by_id = {q["questionId"]: q for q in questions}
    header = (
        "These are the intake questions everyone answers first, transcribed verbatim "
        "from the governance intake form."
    )
    for i in range(0, len(todo), BATCH):
        if limit is not None and counts.batches >= limit:
            return
        _run_batch(header, "intake", todo[i : i + BATCH], by_id, counts, dry=dry)


def _texts(rows: list[dict]) -> list[str]:
    return [q["text"] for q in rows]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", choices=("teams", "intake"), default=None)
    args = ap.parse_args()

    counts = Counter()

    if args.only != "intake":
        teams = json.loads(TEAMS.read_text(encoding="utf-8"))
        before = _texts([q for t in teams for q in t.get("questions", [])])
        enrich_teams(teams, counts, force=args.force, limit=args.limit, dry=args.dry_run)
        if not args.dry_run:
            after = _texts([q for t in teams for q in t.get("questions", [])])
            if after != before:
                print("REFUSING TO WRITE: a question's text changed", file=sys.stderr)
                return 1
            TEAMS.write_text(
                json.dumps(teams, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            rows = [q for t in teams for q in t.get("questions", [])]
            have = sum(1 for q in rows if q.get("conversationalText"))
            askable = sum(1 for q in rows if q.get("kind") != "note")
            print(f"teams.json: {have} of {askable} askable questions now read like a "
                  f"person asked them", flush=True)

    if args.only != "teams":
        intake = json.loads(INTAKE.read_text(encoding="utf-8"))
        before = _texts(intake)
        enrich_intake(intake, counts, force=args.force, limit=args.limit, dry=args.dry_run)
        if not args.dry_run:
            if _texts(intake) != before:
                print("REFUSING TO WRITE: a question's text changed", file=sys.stderr)
                return 1
            INTAKE.write_text(
                json.dumps(intake, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            have = sum(1 for q in intake if q.get("conversationalText"))
            print(f"round1_questions.json: {have} of {len(intake)} intake questions now "
                  f"read like a person asked them", flush=True)

    verb = "would gain" if args.dry_run else "gained"
    print(f"\n{counts.batches} batches — {counts.written} rows {verb} conversationalText, "
          f"{counts.rejected} rejected and left showing their published text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
