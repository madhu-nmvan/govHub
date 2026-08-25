"""
Manual end-to-end walkthrough of the Submitter flow, printed as it happens.

Not a test (pytest owns that — see backend/tests/). This exists to *watch* the
interview make its decisions: how few questions it asks, which teams settle
after each answer, and what it refuses to ask and why.

Run:  .venv/bin/python scripts/smoke_test.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="submitter_smoke_")
os.environ.setdefault("SUBMITTER_DB_PATH", str(Path(_tmp) / "smoke.db"))
os.environ.setdefault("SUBMITTER_GRAPH_DB_PATH", str(Path(_tmp) / "smoke_graph.sqlite"))
os.environ.setdefault("SUBMITTER_UPLOAD_DIR", str(Path(_tmp) / "uploads"))
os.environ.setdefault("AI_PROVIDER", "stub")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from govhub.engine.main import app  # noqa: E402

WALK = {
    "request_type": "Expansion of Data Use",
    "D.9": True,
    "O.1": ["1. No offshore resources will be used"],
    "D.3": ["ElevanceHealth Hosted – Elevance Health Cloud Instance"],
    "GI.9": True,
    "GI.11": False,
    "AI.1": False,
}


def rule(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def show(state: dict) -> None:
    r, p = state["routing"], state["progress"]
    print(
        f"  phase={state['phase']:<15} triggered={len(r['triggered']):>2} "
        f"ruledOut={len(r['ruledOut']):>2} undecided={len(r['undecided']):>2} "
        f"| asked={p['asked']} remaining={p['remaining']} skipped={p['skipped']}"
    )


def main() -> None:
    with TestClient(app) as c:
        c.headers.update({"Authorization": "Bearer smoke-token"})

        rule("1. Start a session — one LangGraph run, parked on its first interrupt")
        session = c.post("/sessions", json={}).json()
        session_id, submission_id = session["sessionId"], session["submissionId"]
        state = session["state"]
        print(f"  sessionId={session_id}\n  submissionId={submission_id}  (== graph thread_id)")
        show(state)

        rule("2. The adaptive interview — the engine picks every question")
        while state["phase"] == "INTAKE":
            q = state["currentQuestion"]
            print(f"\n  Q: {q['text'][:88]}")
            print(f"     why: {(q['rationale'] or '')[:88]}")
            value = WALK[q["questionId"]]
            print(f"     A: {value!r}")
            state = c.post(
                f"/sessions/{session_id}/answer",
                json={"questionId": q["questionId"], "value": value},
            ).json()["state"]
            show(state)

        print(f"\n  Routing complete after {state['progress']['asked']} questions.")
        print("  Never asked, and why:")
        for s in state["skipped"]:
            print(f"    - {s['questionId']:<16} {s['skipReason']}")

        rule("3. Triggered teams (each with the rule text that justifies it)")
        for t in state["routing"]["triggered"]:
            print(f"  {t['teamName']:<38} {t['engagement']:<9} {t['riskTier']:<4} SLA {t['slaHours']}h")
            for src in t["sourceTexts"]:
                print(f"      {src[:100]}")

        rule("4. Team artifact questions — only for teams that actually triggered")
        for tq in state["teamQuestions"]:
            print(f"  [{','.join(tq['appliesToTeams'])}] {tq['text'][:70]}")
        while state["phase"] == "TEAM_QUESTIONS":
            qid = state["currentQuestion"]["questionId"]
            state = c.post(
                f"/sessions/{session_id}/answer",
                json={"questionId": qid, "value": f"Artifact attached for {qid}."},
            ).json()["state"]
        show(state)

        rule("5. Seal, then dispatch (separate, idempotent)")
        state = c.post(f"/sessions/{session_id}/seal").json()["state"]
        print(f"  sealed. session status = {c.get(f'/sessions/{session_id}').json()['status']}")

        first = c.post(f"/submissions/{submission_id}/dispatch")
        body = first.json()
        print(f"  dispatch -> HTTP {first.status_code}, ticket {body['ticketId']}")
        print(f"  {len(body['teamRecords'])} team records, all at slaStartAt={body['dispatchedAt']}")

        replay = c.post(f"/submissions/{submission_id}/dispatch")
        print(f"  dispatch replay -> HTTP {replay.status_code}, same ticket: {replay.json()['ticketId'] == body['ticketId']}")

        rule("6. Audit trail")
        for e in c.get(f"/submissions/{submission_id}/audit").json():
            print(f"  {e['timestamp']}  {e['action']}")

        rule("7. Final status")
        print(json.dumps(c.get(f"/submissions/{submission_id}/status").json(), indent=2)[:600])


if __name__ == "__main__":
    main()
