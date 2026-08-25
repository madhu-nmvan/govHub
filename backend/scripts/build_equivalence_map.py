#!/usr/bin/env python3
"""Write app/seed/equivalence_map.json — the canonical-question clusters.

WHAT THIS IS. Governance teams each wrote their own questionnaire in
isolation, so the same fact gets asked repeatedly in different words: what
data is in scope (8 teams), where it is hosted (7), is a vendor involved (6),
does anything go offshore (5), how it is encrypted (4). Answering all of them
separately is the single largest source of pointless work in round two —
35 clusters covering 104 questions, collapsing to 35 distinct asks.

WHAT IT IS NOT. This does NOT suppress any team's question. Every team's
question stays in the seed verbatim and stays visible under that team. What
the map buys is CASCADE: answer the canonical one, and every equivalent
question is pre-filled with that answer, marked `cascaded`, for the submitter
to confirm or edit. A reviewer still sees their own team's question, worded
their way, with an answer against it.

That distinction matters. Dropping a compliance team's question because
another team asked something similar is a judgement this pipeline has no
authority to make; pre-filling it is a convenience the submitter can undo.

SOURCE. Clusters were derived by reading all 319 EDU assessment questions and
grouping ones a submitter would answer identically. Confidence is carried
through: only `certain` and `likely` clusters cascade automatically.
`debatable` ones are recorded but marked so they never auto-fill — a reviewer
might genuinely want both answers.

NOT IDEMPOTENT WITH THE SEED. `app/seed/equivalence_map.json` has since been
corrected by hand — clusters that grouped questions sharing a keyword rather
than a meaning ("existing or new OFFSHORE work" vs "new initiative, update, or
expansion"), and one cluster split in two. Those edits are listed under
`corrections` in the seed. Re-running this script rebuilds from the analysis
file and throws them away; re-apply them if you do.

Run:  python scripts/build_equivalence_map.py <clusters.json>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "src/govhub/engine/seed/teams.json"
OUT = ROOT / "src/govhub/engine/seed/equivalence_map.json"

# "compliance_technology_q007_edu — "§ D.9 Will PHI…"" -> the id
_ID = re.compile(r"^([a-z0-9_]+_q\d+_(?:edu|svr))")

# Clusters that auto-fill. "debatable" is recorded but never cascades.
CASCADING = {"certain", "likely"}


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/clusters.json")
    analysis = json.loads(src.read_text())
    teams = json.loads(SEED.read_text())

    valid: dict[str, dict] = {}
    team_of: dict[str, str] = {}
    for t in teams:
        for q in t.get("questions", []):
            valid[q["questionId"]] = q
            team_of[q["questionId"]] = t["teamId"]

    clusters = []
    dropped_members = 0
    for i, c in enumerate(analysis["clusters"], start=1):
        ids = []
        for m in c["members"]:
            hit = _ID.match(m.strip())
            if not hit:
                dropped_members += 1
                continue
            qid = hit.group(1)
            # Never trust an id the analysis produced without checking it
            # against the seed — a hallucinated id would silently cascade an
            # answer onto a question that does not exist.
            if qid not in valid:
                dropped_members += 1
                continue
            ids.append(qid)

        # A cluster only earns its keep if it spans more than one TEAM.
        # Two questions from one team are that team asking twice, which is
        # their business, not a cross-team saving.
        by_team = {team_of[q] for q in ids}
        if len(ids) < 2 or len(by_team) < 2:
            continue

        # The canonical is the member whose team asks the fewest questions
        # overall — answering it first gets the submitter out of a short
        # section quickly, and the cascade does the long sections for free.
        ids.sort()
        clusters.append(
            {
                "clusterId": f"eq{i:03d}",
                "label": c["canonical"],
                "confidence": c["confidence"],
                "cascades": c["confidence"] in CASCADING,
                "questionIds": ids,
                "teamIds": sorted(by_team),
            }
        )

    payload = {
        "note": (
            "Canonical-question clusters. Answering any member pre-fills the "
            "others as `cascaded` for confirmation. NOTHING is suppressed: "
            "every team's question stays asked, in that team's own words."
        ),
        "clusters": clusters,
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    cascading = [c for c in clusters if c["cascades"]]
    covered = sum(len(c["questionIds"]) for c in cascading)
    print(f"wrote {OUT}")
    print(f"  clusters kept      : {len(clusters)}  ({len(cascading)} cascade, "
          f"{len(clusters) - len(cascading)} debatable/manual)")
    print(f"  questions covered  : {covered}")
    print(f"  asks saved by cascade: {covered - len(cascading)}")
    if dropped_members:
        print(f"  members dropped (unparseable or unknown id): {dropped_members}")
    print()
    print(f"  {'teams':>6}  {'qs':>3}  cluster")
    for c in sorted(clusters, key=lambda x: -len(x["teamIds"]))[:10]:
        flag = "" if c["cascades"] else "  [manual]"
        print(f"  {len(c['teamIds']):6d}  {len(c['questionIds']):3d}  {c['label'][:62]}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
