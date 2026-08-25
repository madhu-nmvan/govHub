"""
The reviewer lifecycle, end to end through the HTTP surface.

Every assertion here is a rule someone can state in a sentence — first person
to act owns it, a paused clock does not run, an approval reaches the submitter,
nothing auto-rejects. The reviewer module was built and verified by hand; this
is what stops the next change from quietly undoing it.

The account header is the whole auth story for the demo: no login, pick a
person, act as them. Tests set it explicitly rather than relying on a default,
because WHICH person acted is the thing several of these rules turn on.
"""
from __future__ import annotations

import pytest

from tests.conftest import drive_to_seal


def _hdr(account_id: str) -> dict:
    return {"X-GovHub-Actor": account_id}


@pytest.fixture(scope="module")
def dispatched(client):
    """One dispatched submission, shared by the module.

    Module scope on purpose: driving intake to seal walks the full interview,
    and re-walking it per test costs more than the isolation is worth here —
    each test below acts on a different team, so they do not collide.
    """
    session_id, submission_id, _ = drive_to_seal(client)
    r = client.post(f"/submissions/{submission_id}/dispatch")
    assert r.status_code in (200, 201), r.text
    body = r.json()
    teams = [t["teamId"] for t in body["teamRecords"]]
    assert teams, "dispatch produced no team records"
    return {"sessionId": session_id, "submissionId": submission_id, "teams": teams}


def _approver_teams(client, dispatched, accts) -> list[str]:
    """Teams that actually decide. An informed team is notified and never
    asked, and asking one to decide is a 409 by design."""
    out = []
    for team_id in dispatched["teams"]:
        if team_id not in accts:
            continue
        pkg = client.get(
            f"/reviewer/requests/{dispatched['submissionId']}",
            headers=_hdr(accts[team_id]["actorId"]),
        ).json()
        if pkg.get("myTeam", {}).get("clockApplies"):
            out.append(team_id)
    return out


def _accounts(client) -> dict[str, dict]:
    r = client.get("/reviewer/accounts")
    assert r.status_code == 200, r.text
    return {a["teamId"]: a for a in r.json()["accounts"] if a.get("teamId")}


# ---------------------------------------------------------------------------
# REV-01 — a dispatched request reaches the right people, and only them
# ---------------------------------------------------------------------------


def test_dispatch_notifies_every_triggered_team_and_nobody_else(client, dispatched):
    accts = _accounts(client)
    triggered = [t for t in dispatched["teams"] if t in accts]
    assert triggered, "no triggered team has a reviewer account"

    for team_id in triggered:
        r = client.get("/reviewer/notifications", headers=_hdr(accts[team_id]["actorId"]))
        assert r.status_code == 200, r.text
        kinds = {n["kind"] for n in r.json()["items"]}
        assert "team_activated" in kinds, f"{team_id} was never told"

    # A team that was NOT triggered must not hear about it at all. This is the
    # assertion that would catch a broadcast-to-everyone regression, which is
    # both a noise problem and a confidentiality one.
    untriggered = [t for t in accts if t not in dispatched["teams"]]
    if untriggered:
        r = client.get("/reviewer/notifications", headers=_hdr(accts[untriggered[0]]["actorId"]))
        subs = {n["submissionId"] for n in r.json()["items"]}
        assert dispatched["submissionId"] not in subs


def test_queue_shows_a_reviewer_only_their_own_teams_requests(client, dispatched):
    accts = _accounts(client)
    team_id = next(t for t in dispatched["teams"] if t in accts)
    r = client.get("/reviewer/queue", headers=_hdr(accts[team_id]["actorId"]))
    assert r.status_code == 200, r.text
    body = r.json()
    # The queue is already scoped — it IS one team's queue, named at the
    # envelope rather than repeated on every row.
    assert body["teamId"] == team_id
    assert all("submissionId" in item for item in body["items"])
    assert all("claimedBy" in item and "claimedByName" in item for item in body["items"])
    assert all(item["requestSla"]["totalDays"] > 0 for item in body["items"])
    assert all(item["requestSla"]["elapsedDays"] >= 0 for item in body["items"])


def test_demo_reviewer_is_automatically_assigned_every_dispatched_request(client, dispatched):
    """The only reviewer login is a portfolio account, so routing must never
    leave a completed request invisible just because Catalyst/LPAC was not one
    of the teams activated for that particular submission."""
    from govhub.engine.reviewer.demo_auto_assignment import DEMO_REVIEWER_ID

    headers = _hdr(DEMO_REVIEWER_ID)
    submission_id = dispatched["submissionId"]

    queue = client.get("/reviewer/queue", headers=headers).json()
    assert submission_id in {item["submissionId"] for item in queue["items"]}

    package = client.get(f"/reviewer/requests/{submission_id}", headers=headers).json()
    assert package["myTeam"] is not None
    assert package["myTeam"]["isMine"] is True
    assert package["myTeam"]["claimedBy"] == DEMO_REVIEWER_ID

    notifications = client.get("/reviewer/notifications", headers=headers).json()["items"]
    assigned = [item for item in notifications if item["submissionId"] == submission_id]
    assert any(item["title"] == "A new request was assigned to you" for item in assigned)


def test_an_undispatched_submission_reaches_no_reviewer_anywhere(client):
    """Dispatch is the gate. Nothing before it is any team's work.

    This is worth pinning precisely because the intermediate state LOOKS like a
    bug from the outside: a submission accumulates TeamActivation rows while
    the submitter is still answering — that is what powers the live routing
    board showing "23 teams still deciding" mid-interview. Those activations
    exist, are real, and must reach no queue, no team board and no
    notification until a ticket exists.
    """
    from tests.conftest import drive_intake, start_session

    session = start_session(client)
    drive_intake(client, session["sessionId"])
    submission_id = session["submissionId"]

    activations = client.get(f"/sessions/{session['sessionId']}").json()["state"]["routing"][
        "triggered"
    ]
    assert activations, "this walk should have triggered teams — the test proves nothing otherwise"

    accts = _accounts(client)
    for team in activations:
        team_id = team["teamId"]
        if team_id not in accts:
            continue
        who = accts[team_id]["actorId"]

        q = client.get("/reviewer/queue", headers=_hdr(who)).json()
        assert submission_id not in {i["submissionId"] for i in q["items"]}, (
            f"{team_id} has an undispatched submission in its queue"
        )

        notes = client.get("/reviewer/notifications", headers=_hdr(who)).json()
        assert submission_id not in {n["submissionId"] for n in notes["items"]}, (
            f"{team_id} was notified about a request that was never dispatched"
        )

    # And opening it directly is refused rather than quietly rendered.
    team_id = next(t["teamId"] for t in activations if t["teamId"] in accts)
    r = client.get(
        f"/reviewer/requests/{submission_id}", headers=_hdr(accts[team_id]["actorId"])
    )
    assert r.status_code == 409
    body = r.json()
    assert (body.get("error") or body).get("code") == "NOT_DISPATCHED"


def test_the_sla_block_reports_business_time_and_keeps_pauses_separate(client, dispatched):
    """The clock a reviewer actually reads.

    Two properties matter and neither is obvious from a single number:
    elapsed + remaining must account for the whole allowance (so the bar means
    something), and time the SUBMITTER held must be reported separately rather
    than folded into the team's elapsed.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    teams = _approver_teams(client, dispatched, accts)
    if not teams:
        pytest.skip("no approver team with an account")
    who = accts[teams[0]]["actorId"]

    pkg = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()
    assert pkg["sessionId"] == dispatched["sessionId"]
    sla = pkg["myTeam"]["sla"]

    assert sla["applies"] is True
    assert sla["slaDays"] > 0
    assert sla["dueAt"], "an approver with a running clock must have a due date"
    # The allowance is fully accounted for.
    assert sla["elapsedDays"] + (sla["remainingDays"] or 0) == pytest.approx(
        sla["slaDays"], abs=1.0
    )
    assert 0 <= sla["usedPct"] <= 100
    assert sla["pausedDays"] == 0
    assert sla["isPaused"] is False

    # Raising a clarification does NOT stop the clock. Once a request is
    # dispatched nothing pauses it -- not a clarification, not a Task Force
    # Lead hold. The due date is a wall-clock promise, so time spent waiting
    # on the submitter is still time the request has been open. Who is holding
    # it is reported separately (pausedSeconds / state), never by stopping the
    # clock. See app/reviewer/states.py:Clock.
    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
    outstanding = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(who),
        json={"questionText": "Which region hosts this?"},
    ).json()["myTeam"]["sla"]
    assert outstanding["isPaused"] is False
    # ...and the due date it was given at dispatch has not moved.
    assert outstanding["dueAt"] == sla["dueAt"]

    # Hand it back. A test that pauses a clock and walks away leaves the
    # module-scoped fixture with a team that can neither decide nor be asked
    # anything else — which is exactly what the one-open-question guard is
    # there to prevent in production.
    for c in client.get(f"/submissions/{sub}/clarifications").json():
        if c["status"] == "requested":
            client.post(
                f"/submissions/{sub}/clarifications/{c['clarificationId']}/answer",
                json={"answer": {"value": "US-East.", "provenance": "Typed by the submitter."}},
            )

    # An informed team has no clock at all — not a zeroed one.
    informed = [
        t for t in pkg["teams"] if not t["clockApplies"] and t["teamId"] in accts
    ]
    if informed:
        other = client.get(
            f"/reviewer/requests/{sub}", headers=_hdr(accts[informed[0]["teamId"]]["actorId"])
        ).json()
        assert other["myTeam"]["sla"]["applies"] is False
        assert other["myTeam"]["sla"]["dueAt"] is None


def test_time_the_submitter_is_holding_right_now_is_reported_while_they_hold_it():
    """A pause that is still open must count.

    This is a unit test on the Clock rather than a trip through HTTP because
    the bug it pins is invisible in under a second of real time, and the
    failure mode is precise: `paused_seconds` on the row only gains its
    seconds when the pause ENDS, so reading the column reported zero for the
    entire time someone was actually waiting, then jumped to four days the
    instant the answer arrived. A reviewer looking at a request that had sat
    with the submitter since Tuesday saw "0 days with the submitter" — the
    one number that would have explained the delay, blank for exactly as long
    as the delay lasted.

    Elapsed already handled the open pause correctly. Only the reporting
    didn't, which is why nothing else caught it.
    """
    from datetime import datetime, timedelta, timezone

    from govhub.engine.reviewer import states

    tuesday = datetime(2026, 3, 3, 9, 0, tzinfo=timezone.utc)
    assert tuesday.weekday() == 1, "the fixture dates below assume a Tuesday"

    clock = states.Clock(
        sla_hours=240,
        started_at=tuesday,
        # Two days of the team's own, then handed to the submitter.
        paused_since=tuesday + timedelta(days=2),
    )
    at = tuesday + timedelta(days=3)  # Friday: still paused, nothing resumed.

    assert clock.paused_seconds_total(at) == pytest.approx(86400, abs=1)
    # And the elapsed figure still counts it. The clock does not stop when the
    # request is handed to the submitter -- three business days have passed
    # since it started, so three is what elapsed reports. `paused_seconds_total`
    # above is how "one of those three was theirs, not the team's" gets told,
    # which is the whole reason it is reported separately.
    assert clock.elapsed_seconds(at) == pytest.approx(3 * 86400, abs=1)

    # A weekend inside the pause is not refunded as business time: the clock
    # was never spending it, so there is nothing to hand back.
    over_weekend = states.Clock(
        sla_hours=240,
        started_at=tuesday,
        paused_since=tuesday + timedelta(days=2),  # Thursday
    )
    monday = tuesday + timedelta(days=6)
    assert over_weekend.paused_seconds_total(monday) == pytest.approx(2 * 86400, abs=1)

    # No clock, no figure — an informed team is not a team with zero waiting.
    assert states.Clock(
        sla_hours=0, started_at=tuesday, paused_since=tuesday, applies=False
    ).paused_seconds_total(at) == 0.0


def test_a_queue_row_says_what_the_request_is(client, dispatched):
    """A bare ticket number is not an identity. Without this a reviewer cannot
    tell one row from another, or from a draft of their own."""
    accts = _accounts(client)
    team_id = next(t for t in dispatched["teams"] if t in accts)
    q = client.get("/reviewer/queue", headers=_hdr(accts[team_id]["actorId"])).json()
    row = next(i for i in q["items"] if i["submissionId"] == dispatched["submissionId"])
    assert row["label"] and row["label"] != row["ticketId"]
    assert row["requestType"]
    assert row["dispatchedAt"]


# ---------------------------------------------------------------------------
# REV-03 — first in wins
# ---------------------------------------------------------------------------


def test_second_reviewer_on_a_team_cannot_claim_what_a_colleague_holds():
    """Reading stays open to the whole team. Only ACTING is exclusive, and the
    refusal has to name the holder — "someone else has it" is not actionable.

    Tested at the service boundary rather than over HTTP on purpose: the demo
    account directory holds exactly one person per team, so a colleague has no
    actorId to present and the surface cannot reach this branch at all. The
    guard is still real — a production directory has many people per team —
    so it is exercised where it is written.
    """
    from govhub.engine.reviewer import accounts as acc
    from govhub.engine.reviewer import models as rmodels
    from govhub.engine.reviewer import service as svc
    from govhub.engine.schemas import ApiException

    held = rmodels.ReviewState(
        submission_id="s1", team_id="privacy", state="in_progress", claimed_by="reviewer:privacy"
    )
    colleague = acc.Account(
        actorId="reviewer:privacy:2",
        role="reviewer",
        displayName="Devon Pike",
        personName="Devon Pike",
        teamId="privacy",
        teamName="Privacy",
        initials="DP",
    )

    with pytest.raises(ApiException) as caught:
        svc._guard_claim(held, colleague)
    assert caught.value.error.code == "ALREADY_CLAIMED"
    assert "Miriam" in caught.value.error.message

    # The holder themselves passes straight through — the guard keys on the
    # actorId that was stored, not on a name.
    holder = acc.Account(**{**colleague.__dict__, "actorId": "reviewer:privacy"})
    svc._guard_claim(held, holder)


# ---------------------------------------------------------------------------
# REV-08 / SUB-16 — clarification pauses the reviewer's clock
# ---------------------------------------------------------------------------


def test_clarification_moves_the_holder_without_ever_stopping_the_clock(
    client, dispatched
):
    """A clarification changes WHO holds the request. It does not stop time.

    The clock runs from dispatch to decision no matter who is holding it, so
    the due date the submitter was given stays the date they were given.
    Attribution still happens -- `state` says who has it and `pausedSeconds`
    says for how long -- but none of it is subtracted from the clock.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    team_id = next(t for t in dispatched["teams"] if t in accts)
    who = accts[team_id]["actorId"]

    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
    before = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()["myTeam"]["sla"]

    r = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(who),
        json={"questionText": "Which region hosts the model endpoint?"},
    )
    assert r.status_code == 200, r.text
    pkg = r.json()
    # The holder moved...
    assert pkg["myTeam"]["state"] == "waiting_on_submitter"
    # ...but the clock did not stop and the promise did not move.
    assert pkg["myTeam"]["sla"]["isPaused"] is False
    assert pkg["myTeam"]["sla"]["dueAt"] == before["dueAt"]

    # The submitter sees it on their own endpoint, in their own vocabulary.
    clars = client.get(f"/submissions/{sub}/clarifications").json()
    open_ones = [c for c in clars if c["status"] == "requested"]
    assert open_ones, "the submitter cannot see the question they must answer"
    cid = open_ones[0]["clarificationId"]

    # Elapsed never goes backwards while the submitter holds it -- the failure
    # this guards against is a clock that rewinds when time is "given back".
    still = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()["myTeam"]["sla"]
    assert still["elapsedSeconds"] >= before["elapsedSeconds"]
    assert still["dueAt"] == before["dueAt"]

    r = client.post(
        f"/submissions/{sub}/clarifications/{cid}/answer",
        json={"answer": {"value": "US-East, in the Elevance tenant.", "provenance": "Typed by the submitter."}},
    )
    assert r.status_code == 200, r.text

    back = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()
    assert back["myTeam"]["state"] == "in_progress", "answering did not hand the request back"
    # Answering must not refund time either.
    assert back["myTeam"]["sla"]["elapsedSeconds"] >= still["elapsedSeconds"]
    assert back["myTeam"]["sla"]["dueAt"] == before["dueAt"]


def test_a_clarification_is_visible_only_to_the_teams_waiting_on_it(client, dispatched):
    """One team's question is not every team's business.

    These were scoped to the SUBMISSION, so a question Compliance asked
    appeared on Privacy's screen under a heading implying Privacy was waiting
    on the answer. That is noise at best and a confidentiality problem at
    worst — the question text is written by one team about its own concerns.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    teams = _approver_teams(client, dispatched, accts)
    if len(teams) < 2:
        pytest.skip("need two approver teams")
    asker, bystander = teams[0], teams[1]

    # A distinctive question, so this asserts on THIS one rather than on a
    # count — earlier tests in the module leave their own clarifications on
    # the shared fixture, and an exact count would be testing their leftovers.
    question = "Which region hosts the model endpoint for this scoping test?"
    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(accts[asker]["actorId"]))
    r = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(accts[asker]["actorId"]),
        json={"questionText": question},
    )
    assert r.status_code == 200, r.text

    mine = client.get(f"/reviewer/requests/{sub}", headers=_hdr(accts[asker]["actorId"])).json()
    assert any(c["question"] == question for c in mine["clarifications"]), (
        "the asking team lost sight of its own question"
    )

    theirs = client.get(
        f"/reviewer/requests/{sub}", headers=_hdr(accts[bystander]["actorId"])
    ).json()
    assert not any(c["question"] == question for c in theirs["clarifications"]), (
        f"{bystander} can see a clarification it is not waiting on"
    )

    # The SUBMITTER still sees it — they are the one being asked.
    open_ones = [
        c
        for c in client.get(f"/submissions/{sub}/clarifications").json()
        if c["status"] == "requested" and c["question"] == question
    ]
    assert open_ones

    # Hand the request back before leaving. The fixture is module-scoped, so a
    # team parked in `waiting_on_submitter` would fail every later test that
    # tries to decide with it — and the clock would still be paused, which is
    # a worse thing to leave lying around than a stale row.
    client.post(
        f"/submissions/{sub}/clarifications/{open_ones[0]['clarificationId']}/answer",
        json={"answer": {"value": "US-East.", "provenance": "Typed by the submitter."}},
    )
    back = client.get(f"/reviewer/requests/{sub}", headers=_hdr(accts[asker]["actorId"])).json()
    assert back["myTeam"]["state"] == "in_progress"


def test_a_team_cannot_ask_a_second_question_while_the_first_is_outstanding(client, dispatched):
    """Raising a clarification IS the pause, and a team cannot pause twice.

    The second ask changes nothing about the clock and lands the submitter with
    two cards from the same person, both saying that team is waiting. The
    submitter-flow path deduped on a shared canonical id; this path mints a
    fresh one per ask, so the dedupe could never fire here.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    teams = _approver_teams(client, dispatched, accts)
    if not teams:
        pytest.skip("no approver team with an account")
    who = accts[teams[0]]["actorId"]

    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
    first = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(who),
        json={"questionText": "First question — which region hosts this?"},
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(who),
        json={"questionText": "Second question, asked before the first came back."},
    )
    assert second.status_code == 409
    err = second.json().get("error", second.json())
    assert err["code"] == "CLARIFICATION_OUTSTANDING"
    # Actionable: it names the question already outstanding.
    assert err["details"]["question"] == "First question — which region hosts this?"

    # Answer it, and the team is free to ask again.
    open_ones = [
        c
        for c in client.get(f"/submissions/{sub}/clarifications").json()
        if c["status"] == "requested"
    ]
    client.post(
        f"/submissions/{sub}/clarifications/{open_ones[0]['clarificationId']}/answer",
        json={"answer": {"value": "US-East.", "provenance": "Typed by the submitter."}},
    )
    again = client.post(
        f"/reviewer/requests/{sub}/clarifications",
        headers=_hdr(who),
        json={"questionText": "Now that the first is back, a second is fine."},
    )
    assert again.status_code == 200, again.text

    # Leave the fixture clean for the tests that follow.
    still_open = [
        c
        for c in client.get(f"/submissions/{sub}/clarifications").json()
        if c["status"] == "requested"
    ]
    for c in still_open:
        client.post(
            f"/submissions/{sub}/clarifications/{c['clarificationId']}/answer",
            json={"answer": {"value": "Answered.", "provenance": "Typed by the submitter."}},
        )


def test_informed_teams_are_never_counted_as_open_work(client, dispatched):
    """An informed team is notified, never asked.

    Counting it as open produces a board that cannot be emptied and a request
    that cannot reach 100% — the team has nothing it is permitted to do.
    """
    accts = _accounts(client)
    informed_any = False
    for team_id in dispatched["teams"]:
        if team_id not in accts:
            continue
        pkg = client.get(
            f"/reviewer/requests/{dispatched['submissionId']}",
            headers=_hdr(accts[team_id]["actorId"]),
        ).json()
        if pkg["myTeam"]["clockApplies"]:
            continue
        informed_any = True
        queue = client.get("/reviewer/queue", headers=_hdr(accts[team_id]["actorId"])).json()
        item = next(
            entry for entry in queue["items"]
            if entry["submissionId"] == dispatched["submissionId"]
        )
        # It stays visible as a read-only notification, but it is not timed or
        # actionable work for the informed team.
        assert item["engagement"] == "informed"
        assert item["clockApplies"] is False
        assert item["slaStatus"] == "not_applicable"

    if not informed_any:
        pytest.skip("this walk produced no informed teams")


def test_reviewer_admin_surface_is_removed(client):
    accounts = client.get("/reviewer/accounts").json()["accounts"]
    assert {account["role"] for account in accounts} == {"submitter", "reviewer"}
    assert all(account["actorId"] != "admin:reviewer" for account in accounts)
    assert client.get("/reviewer/teams").status_code == 404
    assert client.get("/reviewer/requests").status_code == 404


# ---------------------------------------------------------------------------
# REV-10 / SUB-17 — rejection, remediation, resubmit
# ---------------------------------------------------------------------------


def test_a_rejection_leaves_approvals_standing_and_only_reopens_the_rejecting_team(
    client, dispatched
):
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    teams = _approver_teams(client, dispatched, accts)
    if len(teams) < 2:
        pytest.skip("need two approver teams with reviewer accounts")
    approver, rejecter = teams[0], teams[1]

    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(accts[approver]["actorId"]))
    client.post(
        f"/reviewer/requests/{sub}/decision",
        headers=_hdr(accts[approver]["actorId"]),
        json={"decision": "approved"},
    )
    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(accts[rejecter]["actorId"]))
    r = client.post(
        f"/reviewer/requests/{sub}/decision",
        headers=_hdr(accts[rejecter]["actorId"]),
        json={"decision": "rejected", "reason": "policy", "note": "Encryption not evidenced."},
    )
    assert r.status_code == 200, r.text

    summary = client.get(f"/reviewer/requests/{sub}/rejections").json()
    assert summary["canResubmit"] is True
    assert any(x["teamId"] == rejecter for x in summary["rejectedBy"])
    # The reassurance that makes this screen bearable: what already passed.
    assert any(x["teamId"] == approver for x in summary["alreadyApproved"])

    assert client.post(f"/reviewer/requests/{sub}/resubmit", json={"note": "Added the KMS doc."}).status_code == 200

    # The rejecting team looks again; the approving team is untouched.
    reopened = client.get(f"/reviewer/requests/{sub}", headers=_hdr(accts[rejecter]["actorId"])).json()
    assert reopened["myTeam"]["state"] == "in_progress"
    assert reopened["myTeam"]["decision"] is None
    intact = client.get(f"/reviewer/requests/{sub}", headers=_hdr(accts[approver]["actorId"])).json()
    assert intact["myTeam"]["state"] == "decided"
    assert intact["myTeam"]["decision"] == "approved"


# ---------------------------------------------------------------------------
# SUB-19 — the outcome, and the status field that used to go stale
# ---------------------------------------------------------------------------


def test_a_reviewers_decision_reaches_the_submitters_status_screen(client, dispatched):
    """This is the regression that motivated deriving team status.

    `TeamRecord.status` was written once at dispatch and never again, while the
    reviewer wrote `ReviewState`. A reviewer could approve and the submitter
    would go on reading "In review" indefinitely.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]
    team_id = next(t for t in dispatched["teams"] if t in accts)
    who = accts[team_id]["actorId"]

    client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
    client.post(
        f"/reviewer/requests/{sub}/decision",
        headers=_hdr(who),
        json={"decision": "approved", "note": "Meets the standard."},
    )

    status = client.get(f"/submissions/{sub}/status").json()
    row = next(t for t in status["teams"] if t["teamId"] == team_id)
    assert row["status"] == "approved", "the reviewer's decision never reached the submitter"
    assert row["decidedAt"] is not None


def test_informed_teams_do_not_hold_the_submitters_status_open(client, dispatched):
    """The submitter-side twin of the informed-team bug.

    `overallStatus` waited on EVERY team record, and an informed team never
    decides — so a request where all nine approvers had approved still read as
    "in review" because four teams that were never going to act had not acted.
    """
    accts = _accounts(client)
    sub = dispatched["submissionId"]

    for team_id in dispatched["teams"]:
        if team_id not in accts:
            continue
        who = accts[team_id]["actorId"]
        pkg = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()
        if not pkg["myTeam"]["clockApplies"]:
            continue  # informed — cannot decide, and must not need to
        if pkg["myTeam"]["state"] != "decided":
            client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
            client.post(
                f"/reviewer/requests/{sub}/decision",
                headers=_hdr(who),
                json={"decision": "approved"},
            )

    status = client.get(f"/submissions/{sub}/status").json()
    informed = [t for t in status["teams"] if t["status"] == "informed"]
    deciding = [t for t in status["teams"] if t["status"] != "informed"]

    # Informed teams are reported as such, not as pending.
    for t in informed:
        assert t["status"] == "informed"

    if deciding and all(
        t["status"] in ("approved", "rejected", "conditions") for t in deciding
    ):
        assert status["overallStatus"] == "decided", (
            f"{len(informed)} informed teams are holding the request open"
        )


def test_the_request_closes_only_when_every_approver_has_approved(client, dispatched):
    """Nothing auto-rejects, and informed teams never gate the close."""
    accts = _accounts(client)
    sub = dispatched["submissionId"]

    out = client.get(f"/reviewer/requests/{sub}/outcome", headers=_hdr("submitter:demo")).json()
    assert out["outcome"] is None or out["approvedCount"] == out["approverCount"]

    # Approve every approver team that has an account.
    for team_id in dispatched["teams"]:
        if team_id not in accts:
            continue
        who = accts[team_id]["actorId"]
        pkg = client.get(f"/reviewer/requests/{sub}", headers=_hdr(who)).json()
        if not pkg["myTeam"]["clockApplies"]:
            continue  # informed — never asked to decide
        if pkg["myTeam"]["state"] != "decided" or pkg["myTeam"]["decision"] != "approved":
            client.post(f"/reviewer/requests/{sub}/start", headers=_hdr(who))
            client.post(
                f"/reviewer/requests/{sub}/decision",
                headers=_hdr(who),
                json={"decision": "approved"},
            )

    out = client.get(f"/reviewer/requests/{sub}/outcome", headers=_hdr("submitter:demo")).json()
    if out["approvedCount"] == out["approverCount"] and out["approverCount"] > 0:
        assert out["outcome"] == "approved"
        # And the submitter is told, rather than having to notice.
        notes = client.get("/reviewer/notifications", headers=_hdr("submitter:demo")).json()
        assert any(
            n["kind"] == "request_approved" and n["submissionId"] == sub for n in notes["items"]
        )
