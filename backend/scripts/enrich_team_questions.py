#!/usr/bin/env python3
"""Author `helpText` and `evidenceHints` for every team question in
backend/src/govhub/engine/seed/teams.json.

WHY THIS EXISTS. The intake bank has carried a submitter-facing `rationale`
and `evidenceHints` since it was written by hand. The team bank was ingested
from a workbook and carried NEITHER: 0 of 511 rows had help text, evidence
hints or a rationale. So a submitter reached round two and was shown a bare
spreadsheet cell — "Business Owner on old form", "Availability: To what extent
will you rely on the vendor, its systems, and its data to be available?" —
with nothing telling them what the reviewing team wanted or where to find it.
That is the single largest reason round two reads as a typing test.

WHAT IT WRITES, AND WHAT IT MUST NOT. It adds two fields ALONGSIDE the row:

  helpText       one or two sentences: what this team is actually looking for,
                 and where a submitter would find it.
  evidenceHints  1–3 short source names ("contract", "solution deck",
                 "APM record") — the same shape the intake bank uses.

It NEVER touches `text`. These are enterprise compliance questions and neither
this script nor the model behind it has authority to reword one; help is
additive, and the question of record stays the workbook cell verbatim. The
model is told this explicitly and the writer below asserts it.

REVIEW BEFORE YOU TRUST IT. Output is generated, then committed to the seed as
data — so it is diffable, reviewable by a governance owner, and frozen until
someone re-runs this. It is not generated per request at runtime.

Run:  python scripts/enrich_team_questions.py [--force] [--limit N] [--dry-run]
      --force    re-author rows that already have helpText
      --limit    stop after N batches (for a cheap look at the output first)
      --dry-run  print what would be written, touch nothing
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from govhub.engine.ai.azure_client import chat_completion  # noqa: E402

SEED = Path(__file__).resolve().parents[1] / "src/govhub/engine/seed/teams.json"

BATCH = 12

SYSTEM = """You write submitter-facing help for Elevance Health's governance intake.

A submitter is raising a technology/AI request. A governance team has asked them a
question, taken VERBATIM from that team's own questionnaire spreadsheet. Many of
these are terse, are bare form-field labels, or carry the workbook author's
shorthand. Your job is to make each one answerable.

For every question, return:
  helpText       ONE or TWO plain sentences. Say what this team is actually
                 looking for, and where the submitter would find it. Address the
                 submitter as "you". No preamble, no "This question asks...".
                 If the row is a bare field label, say what value goes in it.
  evidenceHints  1-3 SHORT source names, lowercase, where the answer lives.
                 e.g. "contract", "solution deck", "APM record", "vendor SOC 2
                 report", "data flow diagram", "your team's org chart".

HARD RULES
- NEVER reword, restate or "fix" the question. You are writing help ABOUT it.
- NEVER invent an Elevance policy, threshold, system name or approval step that
  is not implied by the question itself. If you are unsure what the team wants,
  say plainly what the words ask for. A vague-but-true hint beats a confident
  invention in a compliance package.
- If the question is genuinely unclear even to you, helpText should say what it
  most likely means and tell the submitter to answer with what they know.
- Keep it tight. This renders under the question in a narrow column.

Return JSON: {"items":[{"id":"<questionId>","helpText":"...","evidenceHints":["..."]}]}
One entry per question given, ids echoed exactly."""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _prompt(team_name: str, batch: list[dict]) -> str:
    lines = [f"Governance team: {team_name}", ""]
    for q in batch:
        bits = [f'id: {q["questionId"]}', f'question: {_clean(q["text"])}']
        bits.append(f'answer type: {q.get("type", "text")}')
        if q.get("kind") == "field":
            bits.append(f'this is a reference field in the "{q.get("group")}" block')
        if q.get("editorialNote"):
            bits.append(
                f'the workbook author left a note on this row ({q["editorialNote"]}) — '
                "it is not part of the question"
            )
        if q.get("options"):
            bits.append(f'options: {"; ".join(q["options"])}')
        lines.append("- " + "\n  ".join(bits))
    return "\n".join(lines)


def enrich(teams: list[dict], *, force: bool, limit: int | None, dry: bool) -> int:
    batches = 0
    written = 0
    for team in teams:
        todo = [
            q
            for q in team.get("questions", [])
            if q.get("kind") != "note" and (force or not q.get("helpText"))
        ]
        if not todo:
            continue
        by_id = {q["questionId"]: q for q in team["questions"]}
        for i in range(0, len(todo), BATCH):
            if limit is not None and batches >= limit:
                return written
            chunk = todo[i : i + BATCH]
            batches += 1
            try:
                raw = chat_completion(
                    SYSTEM,
                    _prompt(team["teamName"], chunk),
                    json_mode=True,
                    temperature=0.2,
                    max_tokens=2000,
                )
                items = json.loads(raw).get("items", [])
            except Exception as exc:  # noqa: BLE001
                print(f"  ! {team['teamId']} batch {batches}: {type(exc).__name__} {exc}")
                continue

            for item in items:
                q = by_id.get(item.get("id"))
                if q is None:
                    continue
                help_text = _clean(item.get("helpText", ""))
                if not help_text:
                    continue
                # The one invariant: help is additive. If a model ever tried to
                # hand back a rewritten question this is where it stops.
                assert "text" not in item, "the model must not return question text"
                hints = [
                    _clean(h).lower()
                    for h in (item.get("evidenceHints") or [])
                    if _clean(h)
                ][:3]
                if dry:
                    print(f"  {q['questionId']}\n     Q: {_clean(q['text'])[:88]}")
                    print(f"     H: {help_text}\n     E: {hints}")
                else:
                    q["helpText"] = help_text
                    if hints:
                        q["evidenceHints"] = hints
                written += 1
            print(f"  {team['teamId']:26s} batch {batches:3d}  +{len(items)}")
    return written


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    teams = json.loads(SEED.read_text())
    before = json.dumps(teams, sort_keys=True)
    written = enrich(teams, force=args.force, limit=args.limit, dry=args.dry_run)

    if args.dry_run:
        print(f"\ndry run — {written} rows would gain help text")
        return 0

    # Prove the questions themselves are untouched before writing anything.
    after_texts = [q["text"] for t in teams for q in t.get("questions", [])]
    before_texts = [q["text"] for t in json.loads(before) for q in t.get("questions", [])]
    if after_texts != before_texts:
        print("REFUSING TO WRITE: a question's text changed", file=sys.stderr)
        return 1

    SEED.write_text(json.dumps(teams, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum(1 for t in teams for q in t.get("questions", []) if q.get("helpText"))
    askable = sum(1 for t in teams for q in t.get("questions", []) if q.get("kind") != "note")
    print(f"\nwrote {written} rows; {total} of {askable} askable questions now carry help text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
