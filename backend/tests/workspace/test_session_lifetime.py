"""How long a sign-in lasts, and what happens when it stops lasting.

A session expiring is not itself a bug — this exists because of what the
expiry LOOKED like. Eight hours meant signing in the evening before a
walkthrough and finding the session dead the next morning; the browser held a
localStorage flag saying "signed in", the route guard believed it, and every
API call came back 401 while the command center reported "the local GovHub
service is reconnecting". That sends someone to read server logs about a
process that is perfectly healthy, and the only button on screen re-issues the
same doomed request forever.

The client half of the fix (sign out on 401, say why) lives in
frontend/src/reviewer/api.ts. This is the server half: a lifetime that is
long enough to be sane on a demo box, overridable, and impossible to
misconfigure into locking everyone out.

Deliberately its own module rather than an addition to test_service.py —
that one imports seed_postgres, which needs psycopg, so it does not collect
without a database driver installed. These need nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta, UTC
from pathlib import Path

import pytest

from govhub.workspace.services.admin import ApiError, GovHubService, parse_iso, token_hash
from govhub.workspace.store.table import LocalDynamoTable


@pytest.fixture()
def service(tmp_path: Path) -> GovHubService:
    instance = GovHubService(LocalDynamoTable(str(tmp_path / "table.json")))
    instance.seed()
    return instance


def _remaining(expires_at: str) -> timedelta:
    return parse_iso(expires_at) - datetime.now(UTC)


def test_a_session_lasts_a_day_by_default(service: GovHubService, monkeypatch):
    monkeypatch.delenv("GOVHUB_SESSION_HOURS", raising=False)
    _, _, expires_at = service.login("submitter", "submitter")
    assert timedelta(hours=23) < _remaining(expires_at) <= timedelta(hours=24)


def test_the_lifetime_is_overridable(service: GovHubService, monkeypatch):
    monkeypatch.setenv("GOVHUB_SESSION_HOURS", "2")
    _, _, expires_at = service.login("submitter", "submitter")
    assert timedelta(hours=1) < _remaining(expires_at) <= timedelta(hours=2)


@pytest.mark.parametrize("bad", ["0", "-5", "not-a-number", ""])
def test_a_nonsense_lifetime_falls_back_instead_of_locking_everyone_out(
    service: GovHubService, monkeypatch, bad: str
):
    """A zero, negative or unparseable TTL would expire every session the
    instant it was created — everyone locked out of a running system with no
    error explaining why. Refuse the value; never honour it."""
    monkeypatch.setenv("GOVHUB_SESSION_HOURS", bad)
    token, _, _ = service.login("submitter", "submitter")
    assert service.authenticate(token)["user_id"]


def test_an_expired_session_is_rejected_with_401(service: GovHubService, monkeypatch):
    """401 specifically, because that is the status the browser acts on: it is
    what tells the client to sign itself out instead of retrying forever."""
    monkeypatch.setenv("GOVHUB_SESSION_HOURS", "24")
    token, _, _ = service.login("submitter", "submitter")

    stored = service.table.get(f"SESSION#{token_hash(token)}", "META")
    stored["expires_at"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    service.table.put(stored)

    with pytest.raises(ApiError) as raised:
        service.authenticate(token)
    assert raised.value.status == 401


def test_a_live_session_still_authenticates(service: GovHubService, monkeypatch):
    """The guard against "fixed the expiry by never expiring / always
    expiring" — a long TTL is only correct if it still admits the user."""
    monkeypatch.setenv("GOVHUB_SESSION_HOURS", "24")
    token, public, _ = service.login("submitter", "submitter")
    assert service.authenticate(token)["user_id"] == public["userId"]
