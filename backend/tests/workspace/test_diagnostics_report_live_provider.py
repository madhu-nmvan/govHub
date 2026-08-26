"""
Diagnostic values must name the provider that will actually serve model calls.

Ticket #07 (tracker #8). Four backend-produced values previously named one
specific provider unconditionally: the ``/api/health`` ``agenticReporting``
field, the two artifact ``agentic.provider`` strings, and the stamped
``agentic.model`` on report artifacts. Once EHAP can serve those calls, all
four are simply wrong — a diagnostic field that lies is worse than no field.

All four values are confirmed unread by the frontend (the report card footer
shows the data system, and user-facing branding is GovAI throughout), so this
is invisible to end users — the audience is the operator reading a health
probe or the ``agentic`` block on a stored artifact.

Also pinned: the dead ``GeminiReportPlanner`` routes through the same internal
transport call the chat agent uses, rather than leaving a provider-hardwired
path lying around for someone to revive against the wrong gateway later.

With any other provider selected (including the ``stub`` the workspace test
conftest pins), all four values read exactly as they do today — the ticket's
final acceptance line.
"""
from __future__ import annotations

import io
import json
from unittest.mock import patch

import pytest

from govhub.core import ehap
from govhub.core.paths import PACKAGE_ROOT
from govhub.workspace.services import agentic_reporting
from govhub.workspace.services.agentic_reporting import (
    AgenticReportPlan,
    GeminiReportPlanner,
    agentic_reporting_configured,
    execute_taskforce_plan,
)
from govhub.workspace.services.demo_reporting import DemoReportingService


_DATA_DIR = PACKAGE_ROOT / "workspace" / "store" / "reporting_data"


class _FixtureTable:
    def __init__(self):
        requests = json.loads((_DATA_DIR / "requests.json").read_text())
        activations = json.loads((_DATA_DIR / "team_activations.json").read_text())
        self.rows = {
            "REPORTING_REQUEST": [{**row, "entity_type": "REPORTING_REQUEST"} for row in requests],
            "REPORTING_TEAM_ACTIVATION": [{**row, "entity_type": "REPORTING_TEAM_ACTIVATION"} for row in activations],
        }

    def find(self, *, entity_type, **_filters):
        return self.rows.get(entity_type, [])


# ---------------------------------------------------------------------------
# Fixtures shared with the existing tests
# ---------------------------------------------------------------------------


def _sample_items():
    return [
        {
            "id": "REQ-1", "title": "Member routing", "status": "In review", "riskTier": "HIGH",
            "requestType": "AI", "age": 18, "daysDue": -4, "flags": ["overdue"],
            "holding": {"label": "RAI"},
            "teams": [
                {"name": "RAI", "role": "Approver", "status": "In review",
                 "clockDetail": {"elapsedDays": 8, "totalDays": 5, "overdue": True, "state": "RUNNING"}},
            ],
        },
    ]


def _sample_report():
    return {
        "generatedAt": "2026-08-13T12:00:00Z",
        "byMonth": [{"month": "2026-08", "count": 1}],
        "aging": [{"label": "0-15 days", "count": 1}],
        "teams": [],
    }


def _sample_plan():
    return AgenticReportPlan.model_validate({
        "title": "Live bottlenecks", "subtitle": "Overdue assigned work only",
        "metric": "team_bottleneck", "chartType": "bar", "size": "narrow",
        "filter": "overdue", "sort": "value_desc", "limit": 8,
        "insight": "Ranks the teams holding overdue work.",
    })


class _FakeGateway:
    """Records every ``urlopen`` call. Routes token vs chats by URL."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.token_bodies: list[dict] = [
            {"access_token": "TOKEN-1", "expires_in": 3600},
        ]
        self.chat_responses: list = []

    def __call__(self, request, timeout=None, context=None):
        self.requests.append({
            "url": request.full_url,
            "body": json.loads(request.data) if request.data else None,
            "timeout": timeout,
        })
        if "oauth2/token" in request.full_url:
            body = self.token_bodies.pop(0) if self.token_bodies else self.token_bodies[-1]
            return io.BytesIO(json.dumps(body).encode("utf-8"))
        response = self.chat_responses.pop(0)
        return io.BytesIO(json.dumps(response).encode("utf-8"))


def _chat_response(text: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def _valid_plan_json() -> str:
    return json.dumps({
        "title": "Risk mix", "subtitle": "Assigned requests by risk",
        "metric": "request_count_by_risk", "chartType": "donut", "size": "small",
        "filter": "all", "sort": "value_desc", "limit": 6,
        "insight": "Shows the current risk distribution.",
    })


# ---------------------------------------------------------------------------
# 1. Health-check field names the live provider
#
# Tested through the ``agentic_reporting_status()`` helper the handler stamps
# from — one composition, one place to change if the vocabulary ever widens.
# The handler cannot be imported at collection time in this environment (a
# pre-existing seed failure, unrelated to this ticket), so testing through it
# would only reproduce that failure.
# ---------------------------------------------------------------------------


def test_health_status_names_ehap_when_the_environment_selects_it(monkeypatch):
    """Under EHAP the operator-facing ``agenticReporting`` field must say so,
    not the old hardcoded ``gemini`` string."""
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    monkeypatch.setenv("EHAP_CLIENT_ID", "id")
    monkeypatch.setenv("EHAP_CLIENT_SECRET", "secret")
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    assert agentic_reporting.agentic_reporting_status() == "ehap"


def test_health_status_names_gemini_when_gemini_is_configured(monkeypatch):
    """Byte-identical to today when Gemini is available: the string is
    ``gemini`` — the value dashboards and log alerts already look for."""
    monkeypatch.setenv("AI_PROVIDER", "stub")  # workspace conftest pins this
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_ID", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_SECRET", raising=False)

    assert agentic_reporting.agentic_reporting_status() == "gemini"


def test_health_status_names_deterministic_fallback_when_nothing_is_configured(monkeypatch):
    """Unchanged: no credential at all means the deterministic fallback path
    is what will actually serve calls."""
    monkeypatch.setenv("AI_PROVIDER", "stub")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_ID", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)

    assert agentic_reporting.agentic_reporting_status() == "deterministic-fallback"


def test_agentic_reporting_configured_is_still_the_readiness_predicate(monkeypatch):
    """The helper's composition is exactly the two-piece rule the handler had
    inline: live provider name, unless nothing is configured — a regression
    against this pairing would silently drift the health field."""
    monkeypatch.setenv("AI_PROVIDER", "stub")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_ID", raising=False)
    monkeypatch.delenv("EHAP_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    assert agentic_reporting_configured() is False
    assert agentic_reporting.agentic_reporting_status() == "deterministic-fallback"

    monkeypatch.setenv("GEMINI_API_KEY", "ok")
    assert agentic_reporting_configured() is True
    assert agentic_reporting.agentic_reporting_status() == "gemini"


# ---------------------------------------------------------------------------
# 2. Artifact attribution string on execute_taskforce_plan
# ---------------------------------------------------------------------------


def test_taskforce_plan_stamps_ehap_provider_when_ehap_is_selected(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "ehap")

    artifact = execute_taskforce_plan(
        _sample_plan(), "Show overdue bottlenecks",
        _sample_items(), _sample_report(), model="doesnt-matter",
    )
    assert artifact["agentic"]["provider"] == "ehap"


def test_taskforce_plan_stamps_gemini_provider_when_ai_provider_is_not_ehap(monkeypatch):
    """The stub provider the workspace conftest pins falls through to the
    Gemini stamp today; that stays true."""
    monkeypatch.setenv("AI_PROVIDER", "stub")

    artifact = execute_taskforce_plan(
        _sample_plan(), "Show overdue bottlenecks",
        _sample_items(), _sample_report(), model="doesnt-matter",
    )
    assert artifact["agentic"]["provider"] == "gemini"


# ---------------------------------------------------------------------------
# 3. Stamped model name reports the live model
# ---------------------------------------------------------------------------


def test_taskforce_plan_stamps_the_live_ehap_model_id(monkeypatch):
    """Under EHAP the ``anthropic:claude-sonnet-4-6`` default (or whatever
    ``EHAP_MODEL`` overrides it to) is what actually answers — that is the
    value an operator needs to see on the artifact."""
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    monkeypatch.setenv("EHAP_MODEL", "anthropic:claude-opus-4-7")

    # ``model`` on the report planner is now a property that reads live state;
    # taskforce.py passes it through to execute_taskforce_plan unchanged.
    live_model = GeminiReportPlanner().model
    artifact = execute_taskforce_plan(
        _sample_plan(), "Show overdue bottlenecks",
        _sample_items(), _sample_report(), model=live_model,
    )
    assert artifact["agentic"]["model"] == "anthropic:claude-opus-4-7"


def test_taskforce_plan_stamps_the_live_gemini_model_id(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "stub")  # falls through to Gemini stamp
    monkeypatch.setenv("GEMINI_REPORT_MODEL", "gemini-2.0-flash")

    live_model = GeminiReportPlanner().model
    artifact = execute_taskforce_plan(
        _sample_plan(), "Show overdue bottlenecks",
        _sample_items(), _sample_report(), model=live_model,
    )
    assert artifact["agentic"]["model"] == "gemini-2.0-flash"


# ---------------------------------------------------------------------------
# 4. demo_reporting.artifact_for_intent stamps the live provider
# ---------------------------------------------------------------------------


def test_demo_reporting_artifact_stamps_live_provider_under_ehap(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "ehap")

    service = DemoReportingService(_FixtureTable())
    artifact = service.artifact_for_intent("tfl_overdue_holders", "Overdue by holder", "pie")
    assert artifact is not None
    assert artifact["agentic"]["provider"] == "ehap"


def test_demo_reporting_artifact_stamps_gemini_when_ai_provider_is_not_ehap(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "stub")

    service = DemoReportingService(_FixtureTable())
    artifact = service.artifact_for_intent("tfl_overdue_holders", "Overdue by holder", "pie")
    assert artifact is not None
    assert artifact["agentic"]["provider"] == "gemini"


# ---------------------------------------------------------------------------
# 5. Report planner routes through the same internal transport call
# ---------------------------------------------------------------------------


def test_report_planner_dispatches_through_ehap_when_selected(monkeypatch):
    """The dead planner is revived through the seam — an EHAP-configured
    deployment must NOT let a stray revival slip past onto the Gemini URL."""
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    monkeypatch.setenv("EHAP_CLIENT_ID", "id")
    monkeypatch.setenv("EHAP_CLIENT_SECRET", "secret")
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    ehap._reset_token_cache_for_tests()

    gateway = _FakeGateway()
    gateway.chat_responses = [_chat_response(_valid_plan_json())]

    with patch("urllib.request.urlopen", gateway):
        plan = GeminiReportPlanner().plan("Show risk as a small pie")

    assert plan.metric == "request_count_by_risk"
    urls = [r["url"] for r in gateway.requests]
    assert any("chats" in url for url in urls), urls
    assert not any("generativelanguage.googleapis.com" in url for url in urls), urls
    ehap._reset_token_cache_for_tests()


def test_report_planner_still_dispatches_through_gemini_when_gemini_is_selected(monkeypatch):
    """Byte-identical to today when EHAP is not selected: the planner hits
    the Gemini URL with the same server key it always has."""
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-server-key")

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({
                "candidates": [{"content": {"parts": [{"text": _valid_plan_json()}]}}]
            }).encode()

    def fake_urlopen(request, timeout, context):
        captured["url"] = request.full_url
        captured["header"] = request.get_header("X-goog-api-key")
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    plan = GeminiReportPlanner().plan("Show risk as a small pie")

    assert plan.metric == "request_count_by_risk"
    assert "generativelanguage.googleapis.com" in captured["url"]
    assert captured["header"] == "test-server-key"


def test_report_planner_available_flag_is_provider_aware(monkeypatch):
    """Same pattern as the chat agent: under EHAP the flag tests EHAP creds
    (or mock mode); under Gemini it tests the Gemini key."""
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    monkeypatch.setenv("EHAP_CLIENT_ID", "id")
    monkeypatch.setenv("EHAP_CLIENT_SECRET", "secret")
    monkeypatch.delenv("EHAP_MOCK_MODE", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert GeminiReportPlanner().available is True

    monkeypatch.delenv("EHAP_CLIENT_ID")
    monkeypatch.delenv("EHAP_CLIENT_SECRET")
    assert GeminiReportPlanner().available is False


# ---------------------------------------------------------------------------
# 6. live_provider_label helper is the one source of truth
# ---------------------------------------------------------------------------


def test_live_provider_label_returns_ehap_when_the_environment_selects_it(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "ehap")
    assert agentic_reporting.live_provider_label() == "ehap"


def test_live_provider_label_returns_gemini_for_every_non_ehap_value(monkeypatch):
    for value in ("", "gemini", "stub", "azure_openai", "unknown"):
        monkeypatch.setenv("AI_PROVIDER", value)
        assert agentic_reporting.live_provider_label() == "gemini"
