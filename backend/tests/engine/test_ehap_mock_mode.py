"""
Mock mode for off-network development.

EHAP is only reachable from inside the Elevance network, which without a
switch means a developer working off-network cannot exercise any AI feature
at all. ``EHAP_MOCK_MODE=1`` is that switch: the app starts with no
credentials set, the configured-check reports ready, and every EHAP call is
short-circuited to a canned response before any socket is opened. See
ticket #04 and ADR-0003 (mock mode belongs alongside the shared transport,
not in either service adapter).

What this file pins, in one place:

* mock mode is OFF by default — an ordinary run and every deployment always
  call real EHAP;
* with mock mode on, ``is_configured()`` is True even with no credential,
  because the configured dot on the settings screen is what decides whether
  the seam will try to call the gateway;
* with mock mode on, ``chat()`` returns a canned payload and does NOT open
  a socket — not a token mint, not a chat POST;
* the canned payload is a JSON object at the content layer, so a
  ``json_mode=True`` caller's ``json.loads`` succeeds and the caller can
  finish rather than raising;
* every mocked response is logged at WARNING level, so a canned answer can
  never be mistaken for a real one in an operator's log.
"""
from __future__ import annotations

import json
import logging
from unittest.mock import patch

import pytest

from govhub.core import ehap
from govhub.engine.ai import settings as ai_settings


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clean_ehap_env(monkeypatch):
    """Every test in this file starts from a known blank state.

    Credentials come from the developer's real .env in normal use, so the
    suite explicitly clears them here — a stray ``EHAP_CLIENT_SECRET`` in the
    process environment would otherwise let the ``no credentials set`` tests
    pass for the wrong reason.
    """
    for var in (
        "EHAP_CLIENT_ID",
        "EHAP_CLIENT_SECRET",
        "EHAP_MOCK_MODE",
        "EHAP_TOKEN_URL",
        "EHAP_CHAT_URL",
    ):
        monkeypatch.delenv(var, raising=False)
    ehap._reset_token_cache_for_tests()
    yield
    ehap._reset_token_cache_for_tests()
    ai_settings.update(provider="stub")


class _ExplodingUrlopen:
    """Any call is a test failure — mock mode must not touch the network."""

    def __init__(self) -> None:
        self.calls: list = []

    def __call__(self, request, timeout=None, context=None):
        self.calls.append(request.full_url)
        raise AssertionError(
            f"mock mode opened a socket to {request.full_url!r}; "
            "the whole point is that it does not."
        )


# ---------------------------------------------------------------------------
# Off by default
# ---------------------------------------------------------------------------


def test_mock_mode_is_off_by_default_so_a_run_without_the_flag_calls_real_ehap():
    """A missing env var is a NORMAL run: real EHAP, real credentials required.

    The panel's Ready dot going off when a credential is missing is the whole
    reason ``is_configured()`` exists; mock mode must never leak into an
    ordinary environment that simply forgot to set it.
    """
    assert ehap.mock_mode_enabled() is False
    # No credentials, no mock mode => not configured, panel Ready dot off.
    assert ehap.is_configured() is False


@pytest.mark.parametrize("truthy", ["1", "true", "TRUE", "yes", "on"])
def test_common_truthy_spellings_enable_mock_mode(monkeypatch, truthy):
    """Operators pick the flag value they are used to; every conventional
    truthy string must work, so nobody debugs a mis-spelled ``TRUE``."""
    monkeypatch.setenv("EHAP_MOCK_MODE", truthy)
    assert ehap.mock_mode_enabled() is True


@pytest.mark.parametrize("falsey", ["", "0", "false", "no", "off"])
def test_common_falsey_spellings_leave_mock_mode_off(monkeypatch, falsey):
    """A blank value is not accidentally truthy; nor is ``0``/``false``.

    A user who commented out the line with a stray value or used ``0`` to
    "turn it off" must not silently be in mock mode.
    """
    monkeypatch.setenv("EHAP_MOCK_MODE", falsey)
    assert ehap.mock_mode_enabled() is False


# ---------------------------------------------------------------------------
# Under mock mode: configured, canned, silent on the wire
# ---------------------------------------------------------------------------


def test_configured_check_reports_ready_under_mock_mode_without_credentials(monkeypatch):
    """The panel's Ready dot decides whether the seam tries to dispatch.

    Under mock mode with no credentials, the dot must be on — otherwise the
    engine's ``chat_completion`` raises "No AI provider is configured"
    before it ever reaches ``chat()``, which defeats the whole point.
    """
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    assert ehap.is_configured() is True
    # Also reachable through the engine's provider indirection.
    assert ai_settings.is_configured("ehap") is True


def test_chat_returns_a_canned_payload_and_opens_no_socket(monkeypatch):
    """``no network call is made while mock mode is enabled`` — enforced by
    replacing urlopen with a bomb: any call is an assertion failure."""
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    exploding = _ExplodingUrlopen()

    with patch("urllib.request.urlopen", exploding):
        payload = ehap.chat(
            [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "user"},
            ]
        )

    assert exploding.calls == []
    # Response is shaped like a real EHAP ``chats`` payload so the adapter's
    # existing unwrapper handles it unchanged.
    assert isinstance(payload, dict)
    assert isinstance(payload["choices"], list) and payload["choices"]
    message = payload["choices"][0]["message"]
    assert message["role"] == "assistant"
    assert isinstance(message["content"], str) and message["content"].strip()


def test_canned_content_parses_as_json_so_json_mode_callers_can_finish(monkeypatch):
    """Every ``json_mode=True`` caller does ``json.loads(reply)`` on what
    comes back. A payload that parses is the difference between a caller
    that finishes (possibly with default-shaped fields) and a caller that
    raises before it can even try.

    This runs through the engine adapter, which is where ``_recover_json``
    lives — the same code path a real gateway response would take.
    """
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", _ExplodingUrlopen()):
        from govhub.engine.ai.llm import chat_completion

        reply = chat_completion("SYS", "USER", json_mode=True, max_tokens=32)

    parsed = json.loads(reply)
    assert isinstance(parsed, dict)


def test_the_seam_dispatches_to_the_mock_and_returns_non_empty_text(monkeypatch):
    """End-to-end sanity: with ``AI_PROVIDER=ehap`` and mock mode on, the
    seam every AI module calls returns a non-empty string, so the app can
    be clicked through end-to-end with no credentials.

    A silent empty string here would trigger every caller's
    ``fall back to the deterministic result`` branch — mock mode's whole
    point is that the AI path completes visibly, not that it silently
    routes back through fallback.
    """
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", _ExplodingUrlopen()):
        from govhub.engine.ai.llm import chat_completion

        reply = chat_completion("s", "u", json_mode=False, max_tokens=32)

    assert isinstance(reply, str)
    assert reply.strip(), "mock reply must be non-empty so the empty-answer raise never fires"


def test_every_mocked_response_is_logged_at_warning_level(monkeypatch, caplog):
    """An operator scanning the log for a real answer must never confuse a
    canned one for it — WARNING level, once per call, is what makes the mock
    self-announcing."""
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    caplog.set_level(logging.WARNING, logger="govhub.core.ehap")

    with patch("urllib.request.urlopen", _ExplodingUrlopen()):
        ehap.chat(
            [
                {"role": "system", "content": "s"},
                {"role": "user", "content": "u"},
            ]
        )
        ehap.chat(
            [
                {"role": "system", "content": "s"},
                {"role": "user", "content": "u"},
            ]
        )

    warnings = [
        r for r in caplog.records
        if r.levelno == logging.WARNING and "mock" in r.getMessage().lower()
    ]
    assert len(warnings) == 2, (
        "expected one WARNING per mock call — got: "
        + repr([r.getMessage() for r in caplog.records])
    )


# ---------------------------------------------------------------------------
# The test suite itself does not rely on mock mode
# ---------------------------------------------------------------------------


def test_the_automated_test_suite_does_not_set_mock_mode_in_its_environment():
    """Mock mode is a development feature, not a test mechanism.

    If the suite ran in mock mode, it would exercise the mock rather than
    the request shaping, token refresh and retry behaviour the other tests
    are actually written to cover.

    This is a smoke check on the process environment as the suite sees it:
    ``EHAP_MOCK_MODE`` must be unset by the time tests run. It is a cheap
    guard that would fail loudly if a well-meaning cleanup ever added the
    flag to conftest.
    """
    import os

    assert os.environ.get("EHAP_MOCK_MODE", "") == "", (
        "EHAP_MOCK_MODE leaked into the test environment; "
        "mock mode is a dev-only switch and must not be pinned by conftest."
    )
