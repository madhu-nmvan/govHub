"""
Pytest fixtures.

Everything is pointed at a throwaway temp directory BEFORE `app.*` is
imported (app/config.py reads env at import time), so tests never touch
backend/submitter.db or backend/graph_checkpoints.sqlite. `AI_PROVIDER` is
pinned to the stub regardless of a developer's local .env, so the suite makes
zero network calls, spends zero tokens and needs zero credentials.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

_tmp_dir = tempfile.mkdtemp(prefix="submitter_flow_tests_")
# Tests own their database, always. Without this, a developer who has
# SUBMITTER_DATABASE_URL pointed at local Postgres would have the whole suite
# run against that real database — creating, truncating and rewriting rows in
# it.
#
# It is ASSIGNED to the throwaway SQLite file, never merely popped. Popping is
# not enough and quietly stopped being safe once setup.sh began writing
# SUBMITTER_DATABASE_URL into backend/.env: app/config.py calls load_dotenv()
# at import, and load_dotenv fills in any name that is absent from the
# environment — so the value this file had just removed came straight back from
# .env, and the suite resolved to the developer's live database. Assigning wins
# because load_dotenv defaults to override=False and leaves a name that is
# already set alone.
#
# `SUBMITTER_TEST_DATABASE_URL` is the deliberate opt-in: set it to a
# THROWAWAY Postgres database and the whole suite runs against Postgres,
# which is how dialect compatibility is proven rather than assumed. It is a
# separate variable from the app's own so that opting in is always explicit
# and can never happen by inheriting a developer's normal environment.
_test_db_url = os.environ.pop("SUBMITTER_TEST_DATABASE_URL", "").strip()
os.environ["SUBMITTER_DATABASE_URL"] = _test_db_url or "sqlite:///" + str(
    Path(_tmp_dir) / "test.db"
)

os.environ["SUBMITTER_DB_PATH"] = str(Path(_tmp_dir) / "test.db")
os.environ["SUBMITTER_GRAPH_DB_PATH"] = str(Path(_tmp_dir) / "test_graph.sqlite")
os.environ["SUBMITTER_UPLOAD_DIR"] = str(Path(_tmp_dir) / "uploads")
os.environ["AI_PROVIDER"] = "stub"

# The settings API writes credentials through to backend/.env so they survive
# a restart. Point that at the temp directory too: without this, running the
# suite rewrites the developer's real .env — it cleared a live API key once
# before this line existed.
os.environ["SUBMITTER_ENV_FILE"] = str(Path(_tmp_dir) / "test.env")


# This directory was never cleaned up. Every run since the suite was written
# left one behind holding a full graph-checkpoint database — the largest
# measured over 1GB, because a checkpoint is written per interrupt and the
# lifecycle tests walk 160+ questions — and 105 of them eventually filled the
# disk to the point where no process could open a file for writing.
#
# atexit rather than a fixture: the paths above are set at IMPORT time, before
# any fixture exists, because app/config.py reads them at import. Cleanup has
# to be bound to the same scope that created it.
#
# ignore_errors so a crashed run's locked SQLite handle can never turn a test
# failure into a teardown error that hides it.
atexit.register(lambda: shutil.rmtree(_tmp_dir, ignore_errors=True))

from fastapi.testclient import TestClient  # noqa: E402

from govhub.engine.main import app  # noqa: E402

# The two demo cases are the routing fixtures. They intentionally carry a
# value for the whole published intake bank; ``drive_intake`` still submits
# only what the adaptive engine asks. Keeping the complete answer profile
# here makes the expected absences as testable as the activations.
PRODUCTION = "Production for Go-Live Deployment"

# GI.16 / LOB.3 / PI.11 / PI.12 / MPI.13 / MPI.18 are the six codes the
# workbook's Trigger Logic references but its Intake Questions sheet never
# defines, added to the bank so the rules depending on them can be satisfied.
# Every one of those rules fires on True, so both walks answer them False:
# these fixtures exist to pin a SPECIFIC set of triggered teams, and a True
# here would quietly recruit EA, Legal-Tech-NewNovel, DUE or EDOM into a walk
# whose whole point is which teams it does and does not activate.
#
# TrendScope — an approved internal analytics tool expanding to de-identified,
# Proxy-ID-keyed survey data. Internal hosting adds On-Prem; Proxy ID activates
# DUE; Production activates InfoSec. It deliberately has only one of
# Compliance-Tech's published threshold conditions (hosting).
EDU_WALK = {
    "request_type": "Expansion of Data Use",
    "AI.1": False,
    "D.1": True,
    # Kyndryl Managed, not "Subsidiary Hosted - Internally Hosted Data Center".
    # `r_onprem_prod` names the hosting options that actually put a request in
    # On-Prem's scope, and the subsidiary-data-centre option is not one of
    # them, so the walk that documents itself as "internal hosting adds
    # On-Prem" had quietly stopped doing that.
    "D.3": ["Kyndryl Managed"],
    "D.4": False,
    "D.5": False,
    "D.6": False,
    "D.7": False,
    "D.8": True,
    "D.9": False,
    "GI.1": PRODUCTION,
    "GI.10": False,
    "GI.11": False,
    "GI.12": False,
    "GI.13": "No",
    "GI.16": False,
    "GI.9": False,
    "LOB.1": ["All (Enterprise)"],
    "LOB.1a": "All (Enterprise)",
    "LOB.1b": ["None - only the primary LOB/BU applies"],
    "LOB.3": False,
    "MPI.1": False,
    "MPI.13": False,
    "MPI.18": False,
    "MPI.4": False,
    "MPI.5": False,
    "MPI.6": False,
    "MPI.9": False,
    "O.1": ["1. No offshore resources will be used"],
    "PI.1": False,
    "PI.11": False,
    "PI.12": False,
    "PI.4": False,
    "PI.5": False,
    "PI.8": False,
    "RBI.7": ["Deidentified Information", "Proxy ID"],
    # The last 28 real questions the source sheet ever named — none
    # routing-relevant, same reasoning as LOB.1a/LOB.1b above.
    "RT.2": False,
    "RI.2a": "Jordan Blake",
    "RI.2b": "Priya Sharma",
    "RBI.1a": "Reduce manual review time for vendor security assessments.",
    "RBI.2a": "Q1 2027",
    "RBI.5a": "n/a",
    "RBI.6a": "n/a",
    "LOB.4a": ["Corporate Applications"],
    "LOB.4b": "n/a",
    "LOB.4c": "Elevance Health Integrated",
    "LOB.4d": "No",
    "PI.2a": "n/a",
    "PI.2b": "n/a",
    "PI.4a": "n/a",
    "PI.4b": "n/a",
    "RA.1": "No",
    "RA.2": ["Existing AI model"],
    "RA.3": ["None"],
    "RA.4": "No",
    "RA.5": "No",
    "RA.6": "Limited",
    "RA.7": "Sandbox/Bronze",
    "RA.8": "No",
    "RA.9": "No",
    "RA.10": "No",
    "RA.11": "No",
    "RA.12": "Low (<60 days / <$5k)",
    "RA.13": ["Developers Only"],
    # Filled in so drive_intake() never hits a question the walk has no
    # value for. These rows do not steer routing — every one is either
    # conditional on a parent this walk answers False, or documented in
    # test_seed_shape as unable to change which teams activate.
    "AI.2": "New AI Solution",
    "AI.3": "Not applicable to this request.",
    "AI.4": "Not applicable to this request.",
    "D.11": False,
    "D.12": False,
    "D.14": False,
    "D.2": "Not applicable to this request.",
    "GI.14": "Yes",
    "GI.17": "Not applicable to this request.",
    "GI.18": "Internal",
    "GI.19": False,
    "GI.20": False,
    "GI.21": "Not applicable to this request.",
    "GI.3": False,
    "GI.4": "Not applicable to this request.",
    "GI.5": False,
    "GI.6": "Not applicable to this request.",
    "GI.8": False,
    "LOB.2": False,
    "MPI.2": False,
    "MPI.3": False,
    "MPI.7": False,
    "MPI.8": False,
    "PI.2": False,
    "PI.6": False,
    "PI.7": False,
    "RBI.1": "Not applicable to this request.",
    "RBI.10": False,
    "RBI.11": "SVRO",
    "RBI.2": False,
    "RBI.3": "Not applicable to this request.",
    "RBI.4": "Not applicable to this request.",
    "RBI.5": "Not applicable to this request.",
    "RBI.6": "Not applicable to this request.",
    "RBI.8": "X-Large (>$10M)",
    "RBI.9": "X-Large (>$10M)",
    "RI.1": "Not applicable to this request.",
    "RI.2": "Not applicable to this request.",
    "RI.3": "Not applicable to this request.",
}

# ClearLedger — production vendor-SaaS renewal with no AI, offshore, sensitive
# data, PHI, card data or novel functionality. Its two Compliance-Tech
# conditions are vendor + hosted deployment.
SVR_WALK = {
    "request_type": "Software Vendor Renewals",
    "AI.1": False,
    "D.1": False,
    "D.3": ["Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"],
    "D.4": False,
    "D.5": False,
    "D.6": False,
    "D.7": False,
    "D.8": True,
    "D.9": False,
    "GI.1": PRODUCTION,
    "GI.10": False,
    "GI.11": False,
    "GI.12": False,
    "GI.13": "No",
    "GI.16": False,
    "GI.9": False,
    "LOB.1": ["Government - Medicare"],
    "LOB.1a": "Government - Medicare",
    "LOB.1b": ["None - only the primary LOB/BU applies"],
    "LOB.3": False,
    "MPI.1": False,
    "MPI.13": False,
    "MPI.18": False,
    "MPI.4": False,
    "MPI.5": False,
    "MPI.6": False,
    "MPI.9": False,
    "O.1": ["1. No offshore resources will be used"],
    "PI.1": True,
    "PI.11": False,
    "PI.12": False,
    "PI.4": False,
    "PI.5": False,
    "PI.8": False,
    "RBI.7": ["None of the Above"],
    # The last 28 real questions the source sheet ever named — none
    # routing-relevant, same reasoning as LOB.1a/LOB.1b above.
    "RT.2": False,
    "RI.2a": "Jordan Blake",
    "RI.2b": "Priya Sharma",
    "RBI.1a": "Renew the existing vendor contract on current terms.",
    "RBI.2a": "Q1 2027",
    "RBI.5a": "n/a",
    "RBI.6a": "n/a",
    "LOB.4a": ["Government"],
    "LOB.4b": "n/a",
    "LOB.4c": "Elevance Health Integrated",
    "LOB.4d": "No",
    "PI.2a": "n/a",
    "PI.2b": "n/a",
    "PI.4a": "n/a",
    "PI.4b": "n/a",
    "RA.1": "No",
    "RA.2": ["Existing AI model"],
    "RA.3": ["None"],
    "RA.4": "No",
    "RA.5": "No",
    "RA.6": "Limited",
    "RA.7": "Sandbox/Bronze",
    "RA.8": "No",
    "RA.9": "No",
    "RA.10": "No",
    "RA.11": "No",
    "RA.12": "Low (<60 days / <$5k)",
    "RA.13": ["Developers Only"],
    # Filled in so drive_intake() never hits a question the walk has no
    # value for. These rows do not steer routing — every one is either
    # conditional on a parent this walk answers False, or documented in
    # test_seed_shape as unable to change which teams activate.
    "AI.2": "New AI Solution",
    "AI.3": "Not applicable to this request.",
    "AI.4": "Not applicable to this request.",
    "D.11": False,
    "D.12": False,
    "D.14": False,
    "D.2": "Not applicable to this request.",
    "GI.14": "Yes",
    "GI.17": "Not applicable to this request.",
    "GI.18": "Internal",
    "GI.19": False,
    "GI.20": False,
    "GI.21": "Not applicable to this request.",
    "GI.3": False,
    "GI.4": "Not applicable to this request.",
    "GI.5": False,
    "GI.6": "Not applicable to this request.",
    "GI.8": False,
    "LOB.2": False,
    "MPI.2": False,
    "MPI.3": False,
    "MPI.7": False,
    "MPI.8": False,
    "PI.2": False,
    "PI.6": False,
    "PI.7": False,
    "RBI.1": "Not applicable to this request.",
    "RBI.10": False,
    "RBI.11": "SVRO",
    "RBI.2": False,
    "RBI.3": "Not applicable to this request.",
    "RBI.4": "Not applicable to this request.",
    "RBI.5": "Not applicable to this request.",
    "RBI.6": "Not applicable to this request.",
    "RBI.8": "X-Large (>$10M)",
    "RBI.9": "X-Large (>$10M)",
    "RI.1": "Not applicable to this request.",
    "RI.2": "Not applicable to this request.",
    "RI.3": "Not applicable to this request.",
}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        c.headers.update({"Authorization": "Bearer pytest-token"})
        yield c


# ---------------------------------------------------------------------------
# Flow helpers
# ---------------------------------------------------------------------------


def start_session(client) -> dict:
    r = client.post("/sessions", json={})
    assert r.status_code == 200, r.text
    return r.json()


def answer(client, session_id: str, question_id: str, value) -> dict:
    r = client.post(f"/sessions/{session_id}/answer", json={"questionId": question_id, "value": value})
    assert r.status_code == 200, r.text
    return r.json()["state"]


def drive_intake(client, session_id: str, walk: dict = EDU_WALK) -> dict:
    """Answer whatever the engine asks next, taking values from `walk`, until
    routing is complete. Deliberately driven BY the engine's ordering rather
    than by a fixed list — if the ordering changes, this stops silently
    passing."""
    r = client.get(f"/sessions/{session_id}")
    state = r.json()["state"]
    while state["phase"] == "INTAKE":
        qid = state["currentQuestion"]["questionId"]
        assert qid in walk, f"walk has no value for {qid}"
        state = answer(client, session_id, qid, walk[qid])
    return state


def value_for(question: dict):
    """A structurally valid answer to whatever the engine is asking.

    Team questions are not all free text — 155 booleans and a few selects sit
    among them — and the service now refuses a value the question's own type
    and option list do not accept (422 INVALID_VALUE), which is the same bar
    app/ai/matching.py has always held model output to. Answering every one of
    them with a sentence only ever worked because that gap existed.
    """
    qtype = question.get("type", "text")
    options = question.get("options") or []
    if qtype == "boolean":
        return True
    if qtype == "select":
        return options[0] if options else "Yes"
    if qtype == "multiselect":
        return [options[0]] if options else ["Yes"]
    if qtype == "number":
        return 1
    return f"Artifact provided for {question['questionId']}."


def drive_to_seal(client, walk: dict = EDU_WALK) -> tuple[str, str, dict]:
    """Fresh submission -> routed -> every team question answered -> sealed."""
    session = start_session(client)
    session_id, submission_id = session["sessionId"], session["submissionId"]

    state = drive_intake(client, session_id, walk)
    while state["phase"] == "TEAM_QUESTIONS":
        question = state["currentQuestion"]
        state = answer(client, session_id, question["questionId"], value_for(question))

    assert state["phase"] == "SEAL", state["phase"]
    r = client.post(f"/sessions/{session_id}/seal")
    assert r.status_code == 200, r.text
    return session_id, submission_id, r.json()["state"]
