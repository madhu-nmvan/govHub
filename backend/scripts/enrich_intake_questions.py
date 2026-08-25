#!/usr/bin/env python3
"""Author the missing `rationale` and `helpText` on the intake bank.

WHY. `round1_questions.json` was regenerated from the source intake form and
went from 9 hand-written questions to 28 ingested ones — which is right, that
IS the real bank — but the ingest carried no submitter-facing copy, so 21 of
the 28 arrived with `rationale: null`. Rationale is the "why am I being asked
this" line the intake screen renders under every question; without it the
agent asks 21 questions and explains none of them.

GROUNDED, NOT INVENTED. A rationale here is not a general explanation of the
question — it is why THIS FLOW asks it, and that has a deterministic answer:
the routing rules in teams.json that reference the field. This script computes
that set first and hands it to the model as the only permitted basis. A
question no rule references gets told so, and gets a rationale that says it is
recorded for the reviewing teams rather than pretending it decides something.

Run:  python scripts/enrich_intake_questions.py [--force] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from govhub.engine.ai.azure_client import chat_completion  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
INTAKE = ROOT / "src/govhub/engine/seed/round1_questions.json"
TEAMS = ROOT / "src/govhub/engine/seed/teams.json"

BATCH = 6

SYSTEM = """You write the submitter-facing copy for Elevance Health's governance intake.

Each question below is asked of someone raising a technology/AI request. You are
given the governance teams whose published routing rules actually read that
answer — that list is the ONLY basis for the rationale.

For every question return:
  rationale  ONE sentence: why this flow is asking, in terms of what the answer
             decides. Name the teams it decides when there are one or two; say
             "several review teams" when there are more than three. If the list
             is empty, say plainly that it does not change who reviews, and that
             it is recorded because the reviewing teams need it. Address the
             submitter as "you". Never say "this question asks".
  helpText   ONE sentence: how to answer it, and where to look if unsure.
  evidenceHints  1-3 SHORT lowercase source names ("solution deck", "contract",
             "architecture diagram").

HARD RULES
- NEVER reword the question. You are writing copy ABOUT it.
- NEVER name a team that is not in the supplied list, and never invent a policy,
  threshold or approval step. This copy sits inside a compliance package.
- Keep every line to one sentence. It renders in a narrow column.

Return JSON: {"items":[{"id":"<questionId>","rationale":"...","helpText":"...","evidenceHints":["..."]}]}"""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _fields_by_team(teams: list[dict]) -> dict[str, list[str]]:
    """questionId -> the teams whose rules read it. The real, checkable answer
    to "why am I being asked this"."""
    out: dict[str, set[str]] = {}
    for team in teams:
        for rule in team.get("rules", []) or []:
            for cond in rule.get("allOf", []) or []:
                out.setdefault(cond["field"], set()).add(team["teamName"])
    return {k: sorted(v) for k, v in out.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    questions = json.loads(INTAKE.read_text())
    decides = _fields_by_team(json.loads(TEAMS.read_text()))
    by_id = {q["questionId"]: q for q in questions}

    todo = [q for q in questions if args.force or not q.get("rationale")]
    if not todo:
        print("nothing to do — every intake question already has a rationale")
        return 0

    written = 0
    for i in range(0, len(todo), BATCH):
        chunk = todo[i : i + BATCH]
        lines = []
        for q in chunk:
            teams_for = decides.get(q["questionId"], [])
            lines.append(
                f'- id: {q["questionId"]}\n'
                f'  question: {_clean(q["text"])}\n'
                f'  answer type: {q.get("type", "text")}\n'
                + (f'  options: {"; ".join(q["options"])}\n' if q.get("options") else "")
                + f'  teams whose rules read this answer: {", ".join(teams_for) or "(none)"}'
            )
        try:
            raw = chat_completion(
                SYSTEM, "\n".join(lines), json_mode=True, temperature=0.2, max_tokens=1600
            )
            items = json.loads(raw).get("items", [])
        except Exception as exc:  # noqa: BLE001
            print(f"  ! batch {i // BATCH + 1}: {type(exc).__name__} {exc}")
            continue

        for item in items:
            q = by_id.get(item.get("id"))
            if q is None:
                continue
            rationale, help_text = _clean(item.get("rationale", "")), _clean(item.get("helpText", ""))
            if not rationale:
                continue
            if args.dry_run:
                print(f'  {q["questionId"]}\n     Q: {_clean(q["text"])[:84]}\n     W: {rationale}\n     H: {help_text}')
            else:
                q["rationale"] = rationale
                if help_text:
                    q["helpText"] = help_text
                hints = [_clean(h).lower() for h in (item.get("evidenceHints") or []) if _clean(h)][:3]
                if hints and not q.get("evidenceHints"):
                    q["evidenceHints"] = hints
            written += 1
        print(f"  batch {i // BATCH + 1:2d}  +{len(items)}")

    if args.dry_run:
        print(f"\ndry run — {written} questions would gain copy")
        return 0

    texts_before = [q["text"] for q in json.loads(INTAKE.read_text())]
    if [q["text"] for q in questions] != texts_before:
        print("REFUSING TO WRITE: a question's text changed", file=sys.stderr)
        return 1

    INTAKE.write_text(json.dumps(questions, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    have = sum(1 for q in questions if q.get("rationale"))
    print(f"\nwrote {written}; {have} of {len(questions)} intake questions now explain themselves")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
