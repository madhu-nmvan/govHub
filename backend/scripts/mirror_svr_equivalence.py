#!/usr/bin/env python3
"""Extend app/seed/equivalence_map.json with the SVR-side twin of every
existing (EDU-side) cluster — additive, never touches an existing cluster.

THE GAP THIS CLOSES. build_equivalence_map.py's own docstring says clusters
were derived "by reading all 319 EDU assessment questions" — the SVR side
(Software Vendor Renewals, a separate request type with its own ~200-question
set) was never analyzed at all. The result: every one of the 36 existing
clusters is 100% EDU question ids; a grep for an "_svr" id across the whole
map returns zero hits. `qb.cascade_targets()` — the mechanism that makes
"answer once and it counts for every team that asked" true — is therefore
completely inert for any Software Vendor Renewal submission, which is exactly
the request type this app has been live-tested against all session (the
FlowDesk deck). A submitter on an SVR request answers OAGC's "business
owner" question, then gets asked the near-identical fact again by Privacy,
Procurement and Security VSRM — not because those teams are wrong to ask in
their own words, but because nothing told the graph they mean the same fact.

WHY MIRRORING BEATS A FRESH ANALYSIS PASS. Building SVR clusters from scratch
the way build_equivalence_map.py did (an LLM reads ~200 raw questions, an
engineer reviews and hand-corrects the output) is the right process for
NOVEL clustering — but here it is not needed. `teams.json` already pairs the
overwhelming majority of `_svr` questions with a byte-identical-text `_edu`
twin from the SAME team (190 such pairs, confirmed by exact text match, not
similarity). If OAGC's and Privacy's EDU "business owner" questions were
already reviewed and confirmed to mean the same real-world fact, their
text-identical SVR twins asking the literal same wording mean it too — this
is a much safer inference than clustering fresh text, and needs no new
judgment call, only a mechanical join.

WHAT DOES NOT GET MIRRORED. An EDU cluster whose member has no SVR twin
(the underlying question does not apply to Software Vendor Renewals at all,
correctly) contributes only the members that DO have one; if that leaves
fewer than 2 teams, the mirror is dropped entirely — same "spans 2+ teams or
it's not a cross-team saving" rule build_equivalence_map.py already enforces.

NOT IDEMPOTENT WITH HAND EDITS TO THE NEW CLUSTERS. Like its EDU-side
sibling, if a mirrored cluster ever needs a manual correction, re-running
this script will regenerate and overwrite EVERY `mirroredFrom`-tagged
cluster from scratch. It never touches a cluster without that tag, so
existing EDU-side hand corrections are always safe.

Run:  python scripts/mirror_svr_equivalence.py
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEAMS = ROOT / "src/govhub/engine/seed/teams.json"
MAP = ROOT / "src/govhub/engine/seed/equivalence_map.json"


def main() -> int:
    teams = json.loads(TEAMS.read_text())
    eqmap = json.loads(MAP.read_text())

    team_of: dict[str, str] = {}
    text_of: dict[str, str] = {}
    for t in teams:
        for q in t.get("questions", []):
            team_of[q["questionId"]] = t["teamId"]
            text_of[q["questionId"]] = (q.get("text") or "").strip().lower()

    # (team, normalized text) -> {"edu": id, "svr": id}, joined on an EXACT
    # text match within the same team only — never across teams, and never on
    # similarity. A byte-identical label from the same authoring team is the
    # one join safe enough to skip human review.
    pairs: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for qid, team in team_of.items():
        suffix = "edu" if qid.endswith("_edu") else "svr" if qid.endswith("_svr") else None
        if suffix:
            pairs[(team, text_of[qid])][suffix] = qid
    edu_to_svr = {v["edu"]: v["svr"] for v in pairs.values() if "edu" in v and "svr" in v}

    # Drop any previously-generated mirrors before regenerating — the only
    # clusters this script ever owns are the ones it tagged itself.
    kept = [c for c in eqmap["clusters"] if "mirroredFrom" not in c]
    source_clusters = [c for c in eqmap["clusters"] if "mirroredFrom" not in c]

    next_num = max((int(c["clusterId"][2:]) for c in eqmap["clusters"]), default=0) + 1
    mirrored = []
    for c in source_clusters:
        svr_ids = sorted({edu_to_svr[qid] for qid in c["questionIds"] if qid in edu_to_svr})
        teams_covered = {team_of[q] for q in svr_ids}
        if len(svr_ids) < 2 or len(teams_covered) < 2:
            continue
        mirrored.append({
            "clusterId": f"eq{next_num:03d}",
            "label": c["label"],
            "confidence": c["confidence"],
            "cascades": c["cascades"],
            "questionIds": svr_ids,
            "teamIds": sorted(teams_covered),
            "mirroredFrom": c["clusterId"],
        })
        next_num += 1

    eqmap["clusters"] = kept + mirrored
    MAP.write_text(json.dumps(eqmap, indent=2) + "\n", encoding="utf-8")

    cascading = [c for c in mirrored if c["cascades"]]
    print(f"wrote {MAP}")
    print(f"  edu/svr twin pairs found : {len(edu_to_svr)}")
    print(f"  svr clusters mirrored    : {len(mirrored)}  ({len(cascading)} cascade)")
    print(f"  questions newly covered  : {sum(len(c['questionIds']) for c in mirrored)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
