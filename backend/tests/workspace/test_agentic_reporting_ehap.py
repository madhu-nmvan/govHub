"""
GovAI chat over EHAP.

The workspace's GovAI chat agent dispatches through EHAP when the environment
selects it. Every governance control the current Gemini path enforces (prompt
construction, the explicit report gate, role-scoped intent checks and output
sanitisation) must be byte-identical under either provider — dispatch happens
only at the internal transport call, so a gateway swap cannot loosen a control.

Three EHAP-specific concerns pinned here:

* structured output loses its gateway-enforced guarantee, so the schema moves
  into the prompt and validation is purely client-side; a validation failure
  gets ONE retry before the caller's deterministic fallback kicks in;
* the permanent-disable latch must NOT engage when the token expired and the
  transport transparently refreshed it — that is a routine event under EHAP;
  it must still engage when a refresh-and-retry has also failed;
* the timeout budget is generous under EHAP (per the product decision, a slow
  real answer is preferred to a fast deterministic one); the existing short
  budget for the other provider is untouched.

Tests inject at the transport boundary (``urllib.request.urlopen``) — the same
seam ``core.ehap`` and the Gemini path already use — so no test needs to know
which client dispatched.
"""
from __future__ import annotations

import io
import json
import urllib.error
from unittest.mock import patch

import pytest

from govhub.core import ehap
from govhub.workspace.services import agentic_reporting
from govhub.workspace.services.agentic_reporting import (
    AgenticReportingError,
    GovAIChatAgent,
    agentic_reporting_configured,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _ehap_env(monkeypatch):
    """Every EHAP test starts from a known credential and empty token cache.

    The workspace suite's conftest pins ``AI_PROVIDER=stub`` so the imminent
    seam dispatch stays inert for the rest of the suite; here we override it
    per-test to exercise the EHAP branch, and clear it again on teardown.
    """
    monkeypatch.setenv("EHAP_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("EHAP_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("EHAP_MODEL", "anthropic:claude-sonnet-4-6")
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    monkeypatch.delenv("EHAP_TOKEN_URL", raising=False)
    monkeypatch.delenv("EHAP_CHAT_URL", raising=False)
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    ehap._reset_token_cache_for_tests()
    yield
    ehap._reset_token_cache_for_tests()


class _FakeGateway:
    """One place to record every request and script every response.

    Routing between the ``token`` and ``chats`` endpoints is by URL, so a test
    scripts chat responses in order and never has to interleave token responses.
    """

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.token_bodies: list[dict] = [
            {"access_token": "TOKEN-1", "expires_in": 3600},
            {"access_token": "TOKEN-2", "expires_in": 3600},
            {"access_token": "TOKEN-3", "expires_in": 3600},
        ]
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
        response = self.chat_responses.pop(0)
        if callable(response):
            response = response(request)
        if isinstance(response, BaseException):
            raise response
        return io.BytesIO(json.dumps(response).encode("utf-8"))


def _chat_response(text: str) -> dict:
    return {
        "choices": [
            {"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
        ]
    }


def _valid_decision_json(**overrides) -> str:
    decision = {
        "action": "clarify",
        "reply": "Which report should I build?",
        "intent": "none",
        "chartType": "none",
    }
    decision.update(overrides)
    return json.dumps(decision)


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


def test_availability_reports_ready_under_ehap_when_credentials_are_set():
    """Under EHAP the availability check tests EHAP creds, not the Gemini
    key that a developer under this provider would not have set."""
    agent = GovAIChatAgent()
    assert agent.available is True


def test_availability_reports_ready_under_ehap_mock_mode_without_credentials(monkeypatch):
    """Mock mode is the off-network development path (ticket #04) — the whole
    point is that the app runs end-to-end without a credential."""
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    agent = GovAIChatAgent()
    assert agent.available is True


def test_availability_is_false_under_ehap_without_credentials_or_mock(monkeypatch):
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    agent = GovAIChatAgent()
    assert agent.available is False


def test_agentic_reporting_configured_reports_ready_under_ehap_mock_mode(monkeypatch):
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    monkeypatch.setenv("EHAP_MOCK_MODE", "1")
    assert agentic_reporting_configured() is True


def test_agentic_reporting_configured_is_false_under_ehap_without_creds_or_mock(monkeypatch):
    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    assert agentic_reporting_configured() is False


# ---------------------------------------------------------------------------
# Dispatch and prompt construction
# ---------------------------------------------------------------------------


def test_govai_chat_dispatches_through_ehap_when_the_environment_selects_it():
    """The message list has one system prompt and one user prompt, the same
    two-element shape the engine's adapter uses. No key travels in any URL."""
    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response(_valid_decision_json())]

    with patch("urllib.request.urlopen", gateway):
        agent = GovAIChatAgent()
        decision = agent.respond(
            role="administrator",
            message="Hello",
            history=[],
            context={"population": {"open": 3}},
        )

    assert decision.action == "clarify"

    # Token call first, then chats — same order the engine adapter uses.
    assert "oauth2/token" in gateway.requests[0]["url"]
    assert "chats" in gateway.requests[1]["url"]
    chat = gateway.requests[1]
    messages = chat["body"]["messages"]
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert chat["headers"]["authorization"] == "Bearer TOKEN-1"


def test_govai_chat_includes_the_decision_schema_in_the_prompt_under_ehap():
    """EHAP offers no structured-output guarantee, so the schema moves into
    the prompt and validation is purely client-side."""
    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response(_valid_decision_json())]

    with patch("urllib.request.urlopen", gateway):
        GovAIChatAgent().respond(
            role="administrator", message="Hello", history=[], context={},
        )

    chat = gateway.requests[1]
    prompt_text = "".join(m["content"] for m in chat["body"]["messages"])
    # A field the decision schema is expected to name.
    assert "action" in prompt_text
    # The literal enum values the client will validate against.
    assert "clarify" in prompt_text
    assert "report" in prompt_text


def test_prompt_construction_and_role_scoped_intents_are_unchanged_under_ehap():
    """The report gate, role-scoped intent checks and output sanitisation are
    OUTSIDE dispatch — they run for every provider identically."""
    gateway = _FakeGateway()
    # EHAP model returns a report decision with an admin-only intent while
    # the caller is a taskforce-lead. The role-scoped intent check must reject
    # it, exactly as it does under Gemini today.
    gateway.chat_responses = [
        _chat_response(_valid_decision_json(
            action="report",
            reply="Here it is.",
            intent="admin_inventory_aging",
            chartType="pie",
        ))
    ]

    with patch("urllib.request.urlopen", gateway):
        with pytest.raises(AgenticReportingError, match="outside the authenticated role"):
            GovAIChatAgent().respond(
                role="taskforce-lead",
                message="Create a report about inventory aging",
                history=[],
                context={},
            )


def test_report_gate_still_blocks_ehap_reports_without_an_explicit_request():
    """A model that chooses ``report`` when the current message never asked
    for one must be rejected — the report gate is a governance control, not
    an implementation detail of one provider."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response(_valid_decision_json(
            action="report",
            reply="Here you go.",
            intent="tfl_overdue_holders",
            chartType="pie",
        ))
    ]

    with patch("urllib.request.urlopen", gateway):
        with pytest.raises(AgenticReportingError, match="without an explicit report request"):
            GovAIChatAgent().respond(
                role="taskforce-lead",
                message="How's the weather?",  # no report language, no history
                history=[],
                context={},
            )


# ---------------------------------------------------------------------------
# Timeout
# ---------------------------------------------------------------------------


def test_ehap_uses_a_generous_timeout_larger_than_the_gemini_short_budget():
    """Per the product decision: under EHAP a slow real answer is preferred
    to a fast deterministic one; the existing short budget stays for other
    providers."""
    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response(_valid_decision_json())]

    with patch("urllib.request.urlopen", gateway):
        GovAIChatAgent().respond(
            role="administrator", message="Hi", history=[], context={},
        )

    chat_call = next(r for r in gateway.requests if "chats" in r["url"])
    # The Gemini default is 18s; the EHAP budget must be strictly larger.
    assert chat_call["timeout"] > 18


def test_gemini_timeout_is_unchanged_when_the_gemini_provider_is_selected(monkeypatch):
    """Byte-identical to today when AI_PROVIDER is not ehap: the seam still
    hits Gemini with the same short timeout every existing test asserts."""
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({
                "candidates": [{"content": {"parts": [{"text": _valid_decision_json()}]}}]
            }).encode()

    def fake_urlopen(request, timeout, context):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    GovAIChatAgent().respond(
        role="administrator", message="Hi", history=[], context={},
    )

    # Same 18s Gemini budget every existing test relies on.
    assert captured["timeout"] == 18
    assert "generativelanguage.googleapis.com" in captured["url"]


# ---------------------------------------------------------------------------
# Validation retry
# ---------------------------------------------------------------------------


def test_ehap_retries_once_on_a_client_side_validation_failure():
    """The gateway does not enforce the schema, so a malformed first answer
    is retried once with an explicit repair hint before the caller falls back
    deterministically."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response('{"nonsense": true}'),  # fails schema
        _chat_response(_valid_decision_json()),
    ]

    with patch("urllib.request.urlopen", gateway):
        decision = GovAIChatAgent().respond(
            role="administrator", message="Hi", history=[], context={},
        )

    assert decision.action == "clarify"
    # Exactly two chat attempts.
    chat_calls = [r for r in gateway.requests if "chats" in r["url"]]
    assert len(chat_calls) == 2


def test_ehap_gives_up_after_a_second_validation_failure_without_latching():
    """A second validation failure is the caller's cue to fall back to the
    deterministic path. The disabled_reason latch is for auth failure, not
    for a schema drift — the latch must NOT engage here."""
    gateway = _FakeGateway()
    gateway.chat_responses = [
        _chat_response('{"nonsense": true}'),
        _chat_response('{"still": "bad"}'),
    ]

    with patch("urllib.request.urlopen", gateway):
        agent = GovAIChatAgent()
        with pytest.raises(AgenticReportingError):
            agent.respond(
                role="administrator", message="Hi", history=[], context={},
            )

    # Two chat attempts, no latch — the caller can retry on the next turn.
    chat_calls = [r for r in gateway.requests if "chats" in r["url"]]
    assert len(chat_calls) == 2
    assert agent.disabled_reason is None
    assert agent.available is True


# ---------------------------------------------------------------------------
# Auth-latch semantics
# ---------------------------------------------------------------------------


def test_an_expired_token_is_transparently_refreshed_without_latching():
    """The current Gemini flow latches on any 401. Under EHAP a 401 usually
    means the token expired — a routine event — so the transport refreshes
    once and retries. The workspace agent sees success and does NOT latch."""
    def _reject_once(request):
        return urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"expired")
        )

    gateway = _FakeGateway()
    gateway.chat_responses = [_reject_once, _chat_response(_valid_decision_json())]

    with patch("urllib.request.urlopen", gateway):
        agent = GovAIChatAgent()
        decision = agent.respond(
            role="administrator", message="Hi", history=[], context={},
        )

    assert decision.action == "clarify"
    assert agent.disabled_reason is None
    assert agent.available is True


def test_disabled_reason_latches_when_refresh_and_retry_has_also_failed():
    """A credential that is actually wrong must not keep costing round trips
    on every subsequent call. The latch DOES engage when the second call also
    returns 401 — the transport surfaces that as ``after token refresh``."""
    def _reject_always(request):
        return urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"bad")
        )

    gateway = _FakeGateway()
    gateway.chat_responses = [_reject_always, _reject_always]

    with patch("urllib.request.urlopen", gateway):
        agent = GovAIChatAgent()
        with pytest.raises(AgenticReportingError):
            agent.respond(
                role="administrator", message="Hi", history=[], context={},
            )

    assert agent.disabled_reason is not None
    assert agent.available is False


# ---------------------------------------------------------------------------
# Byte-identical behaviour under other providers
# ---------------------------------------------------------------------------


def test_when_ai_provider_is_not_ehap_the_seam_still_calls_gemini(monkeypatch):
    """Byte-identical to today: nothing about EHAP dispatch leaks into the
    Gemini code path when the environment has selected Gemini."""
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({
                "candidates": [{"content": {"parts": [{"text": _valid_decision_json()}]}}]
            }).encode()

    def fake_urlopen(request, timeout, context):
        captured["url"] = request.full_url
        captured["header"] = request.get_header("X-goog-api-key")
        captured["body"] = json.loads(request.data)
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    GovAIChatAgent().respond(
        role="administrator", message="Hi", history=[], context={},
    )

    # Same Gemini shape every existing test asserts.
    assert "generativelanguage.googleapis.com" in captured["url"]
    assert captured["header"] == "test-key"
    # The Gemini generationConfig still carries the response-format schema.
    assert (
        captured["body"]["generationConfig"]["responseFormat"]["text"]["mimeType"]
        == "APPLICATION_JSON"
    )
