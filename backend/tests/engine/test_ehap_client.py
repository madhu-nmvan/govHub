"""
EHAP as a provider behind the engine's model-gateway seam.

The transport itself lives in ``govhub.core.ehap`` and owns the OAuth token
cache; the engine's ``ehap_client`` is the adapter that maps the seam's
``(system_prompt, user_prompt)`` onto EHAP's two-element message list and
unwraps the answer back. Both are exercised here with a fake injected at the
transport boundary (urllib.request.urlopen), the same way the Gemini test
does — an integration test that touches the real gateway would need a
credential and network access neither the suite nor CI has.

What is worth pinning, in one place:

* the seam signature stays what every existing caller was written against
  (system prompt, user prompt, ``json_mode``) — no message array widening;
* the token is minted once and reused across calls, force-refreshed exactly
  once on a rejected call;
* the JSON caller gets a STRING back, cleaned but not parsed, whether the
  gateway wrapped it in a triple-backtick fence or a paragraph of prose;
* an empty answer raises rather than returning ``""`` — a silent empty
  string would be taken as a real, empty answer by callers that treat an
  exception as ``fall back to the deterministic result``;
* no credential appears in the URL or in any error message.
"""
from __future__ import annotations

import io
import json
from unittest.mock import patch

import pytest

from govhub.core import ehap
from govhub.engine.ai import settings as ai_settings


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _ehap_env(monkeypatch):
    """Every EHAP test starts from a known credential and empty token cache."""
    monkeypatch.setenv("EHAP_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("EHAP_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("EHAP_MODEL", "anthropic:claude-sonnet-4-6")
    monkeypatch.delenv("EHAP_TOKEN_URL", raising=False)
    monkeypatch.delenv("EHAP_CHAT_URL", raising=False)
    ehap._reset_token_cache_for_tests()
    yield
    ehap._reset_token_cache_for_tests()
    ai_settings.update(provider="stub")


class _FakeGateway:
    """One place to record every request and script every response.

    The gateway is exercised through ``urllib.request.urlopen`` — the same
    injection point the Gemini test uses. Routing between ``token`` and
    ``chats`` is by URL, so a test never has to know which call is next.
    """

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.token_bodies: list[dict] = [
            {"access_token": "TOKEN-1", "expires_in": 3600},
            {"access_token": "TOKEN-2", "expires_in": 3600},
            {"access_token": "TOKEN-3", "expires_in": 3600},
        ]
        # `chat_responses` may be a callable (payload -> bytes | exception)
        # or a plain payload dict; anything raiseable is raised.
        self.chat_responses: list = []

    def __call__(self, request, timeout=None, context=None):
        self.requests.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": json.loads(request.data) if request.data else None,
                "timeout": timeout,
                "context": context,
            }
        )
        url = request.full_url
        if "oauth2/token" in url:
            body = self.token_bodies.pop(0) if self.token_bodies else self.token_bodies[-1]
            return io.BytesIO(json.dumps(body).encode("utf-8"))
        # chat
        response = self.chat_responses.pop(0)
        if callable(response):
            response = response(request)
        if isinstance(response, BaseException):
            raise response
        return io.BytesIO(json.dumps(response).encode("utf-8"))


def _chat_response(text: str) -> dict:
    """Shape a Claude-through-EHAP ``chats`` response with plain-text content."""
    return {
        "choices": [
            {"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
        ]
    }


def _chat_response_blocks(*texts: str) -> dict:
    """Same, but with content as a list of Anthropic-style content blocks."""
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": t} for t in texts],
                }
            }
        ]
    }


# ---------------------------------------------------------------------------
# Provider registration and dispatch
# ---------------------------------------------------------------------------


def test_ehap_is_registered_as_a_provider_but_not_offered_by_the_panel():
    """ADR-0001: environment-only provider.

    It has to be in the vocabulary and the configured-check (so the seam can
    dispatch to it and the ``test connection`` button can name it), and it
    has to be absent from the panel's provider list (so a submitter's browser
    cannot silently move a deployment off the sanctioned gateway).
    """
    assert "ehap" in ai_settings.PROVIDERS
    assert ai_settings.is_configured("ehap") is True  # env is set by the fixture

    listed_ids = {p["id"] for p in ai_settings.public_state()["providers"]}
    assert "ehap" not in listed_ids

    # The update contract likewise never mentions it — a request that names
    # EHAP is not a route we recognise and is not offered anywhere in the UI.
    from govhub.engine.routers.settings import ProviderSettingsRequest

    assert "ehap" not in ProviderSettingsRequest.model_fields


def test_configured_check_is_false_when_credentials_are_missing(monkeypatch):
    """``is_configured`` is what stops the seam trying to call the gateway
    with no credential — the reason the settings panel's Ready dot goes off.
    """
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    assert ai_settings.is_configured("ehap") is False


# ---------------------------------------------------------------------------
# Seam dispatch and adapter shape
# ---------------------------------------------------------------------------


def test_the_seam_routes_to_ehap_and_sends_a_two_element_message_list():
    """The signature the seam has always had must keep working under EHAP.

    The system prompt and the user prompt end up as one ``system`` message
    and one ``user`` message; nothing streams; no key travels in the URL.
    """
    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response("ready")]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        reply = chat_completion("SYS", "USER", json_mode=False, max_tokens=32)

    assert reply == "ready"

    # Token call first, then chat.
    assert "oauth2/token" in gateway.requests[0]["url"]
    assert "chats" in gateway.requests[1]["url"]

    chat_request = gateway.requests[1]
    assert chat_request["body"]["stream"] is False
    assert chat_request["body"]["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USER"},
    ]
    assert chat_request["headers"]["authorization"] == "Bearer TOKEN-1"
    assert "test-client-secret" not in chat_request["url"]
    assert "test-client-secret" not in json.dumps(chat_request["body"])


def test_json_mode_returns_a_cleaned_string_not_a_parsed_object():
    """The seam's contract is ``returns a string``. When the caller asked for
    JSON the string is cleaned (fence stripped, prose wrapper discarded) but
    it is deliberately not parsed here — the caller's own validator does that
    with a schema that would tell it far more than "it is a dict".
    """
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response('```json\n{"decision": "chat"}\n```'),
        _chat_response('Sure, here you go: {"decision": "clarify"}'),
        _chat_response('{"decision": "report"}'),
    ]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        fenced = chat_completion("SYS", "USER", json_mode=True, max_tokens=32)
        prose = chat_completion("SYS", "USER", json_mode=True, max_tokens=32)
        clean = chat_completion("SYS", "USER", json_mode=True, max_tokens=32)

    assert fenced == '{"decision": "chat"}'
    assert prose == '{"decision": "clarify"}'
    assert clean == '{"decision": "report"}'
    for value in (fenced, prose, clean):
        assert isinstance(value, str)


def test_content_is_unwrapped_from_either_a_string_or_a_list_of_blocks():
    """Some paths return a raw string content; others return Anthropic-style
    content blocks. The adapter treats both as one answer."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response("plain string answer"),
        _chat_response_blocks("part one ", "part two"),
    ]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        assert chat_completion("s", "u", json_mode=False) == "plain string answer"
        assert chat_completion("s", "u", json_mode=False) == "part one part two"


def test_an_empty_answer_raises_rather_than_returning_an_empty_string():
    """Every existing caller treats an exception as ``fall back to the
    deterministic result``; an empty string would look like a real answer and
    would trip through the normal path."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response(""),
        _chat_response_blocks(),
        {"choices": []},
    ]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        for _ in range(3):
            with pytest.raises(RuntimeError):
                chat_completion("s", "u", json_mode=False)


# ---------------------------------------------------------------------------
# Token cache and refresh
# ---------------------------------------------------------------------------


def test_the_token_is_minted_once_and_reused_across_calls():
    """A short chat turn makes several model calls in sequence. Minting a
    fresh token for each would burn one auth round trip per model call, and
    the gateway would issue the token whether we needed it or not."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response("one"),
        _chat_response("two"),
        _chat_response("three"),
    ]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        chat_completion("s", "u", json_mode=False)
        chat_completion("s", "u", json_mode=False)
        chat_completion("s", "u", json_mode=False)

    urls = [r["url"] for r in gateway.requests]
    token_calls = [u for u in urls if "oauth2/token" in u]
    chat_calls = [u for u in urls if "chats" in u]
    assert len(token_calls) == 1
    assert len(chat_calls) == 3


def test_a_rejected_call_triggers_exactly_one_forced_refresh_and_retry():
    """The current code base's Gemini flow latches on a 401 and never clears
    it. Under EHAP a 401 usually means the token expired — a routine event —
    so the client force-refreshes once and retries. A second 401 is the
    credential itself and the caller sees an error."""
    import urllib.error

    def _reject_once(request):
        return urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"expired")
        )

    gateway = _FakeGateway()
    gateway.chat_responses = [_reject_once, _chat_response("after refresh")]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        reply = chat_completion("s", "u", json_mode=False)

    assert reply == "after refresh"

    # Two token mints (initial + forced refresh), two chat attempts.
    urls = [r["url"] for r in gateway.requests]
    token_calls = [u for u in urls if "oauth2/token" in u]
    chat_calls = [u for u in urls if "chats" in u]
    assert len(token_calls) == 2
    assert len(chat_calls) == 2
    # The second chat attempt uses the freshly-minted token.
    assert gateway.requests[3]["headers"]["authorization"] == "Bearer TOKEN-2"


def test_a_second_rejection_after_refresh_surfaces_as_an_error():
    """A credential that is actually wrong should not be retried forever."""
    import urllib.error

    def _reject_always(request):
        return urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"bad")
        )

    gateway = _FakeGateway()
    gateway.chat_responses = [_reject_always, _reject_always]

    ai_settings.update(provider="ehap")

    with patch("urllib.request.urlopen", gateway):
        from govhub.engine.ai.llm import chat_completion

        with pytest.raises(Exception) as excinfo:
            chat_completion("s", "u", json_mode=False)

    # Message names what happened; the credential itself is not in the message.
    assert "401" in str(excinfo.value)
    assert "test-client-secret" not in str(excinfo.value)


# ---------------------------------------------------------------------------
# Test-connection endpoint
# ---------------------------------------------------------------------------


def test_the_settings_test_connection_makes_a_real_ehap_round_trip(client):
    """The connectivity button has to exercise the same path a real call takes.

    EHAP is not offered by the panel's provider list, but the endpoint accepts
    an explicit ``provider`` argument (that is how the panel supports
    per-provider testing today), and this is what makes the button meaningful
    for an operator who has set ``AI_PROVIDER=ehap`` in the environment.
    """
    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response("ready")]

    with patch("urllib.request.urlopen", gateway):
        body = client.post("/settings/ai/test", json={"provider": "ehap"}).json()

    assert body["ok"] is True
    assert body["provider"] == "ehap"
    assert "ready" in body["message"]

    # A real chat round trip was made, not a stubbed hello.
    assert any("chats" in r["url"] for r in gateway.requests)


def test_the_test_connection_reports_failure_when_credentials_are_missing(client, monkeypatch):
    """The panel's test button is precisely the place where a bad credential
    is the expected finding — this must never be a 500 the UI has to unpick.
    """
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")

    body = client.post("/settings/ai/test", json={"provider": "ehap"}).json()
    assert body["ok"] is False
    assert "configured" in body["message"].lower()
