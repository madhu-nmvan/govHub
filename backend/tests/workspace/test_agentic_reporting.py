import json

from govhub.workspace.services.agentic_reporting import (
    AgenticReportPlan,
    DynamicReportSpec,
    GeminiGovAIChatAgent,
    GeminiReportPlanner,
    execute_taskforce_plan,
    explicit_report_request,
    infer_dynamic_report_spec,
    report_gate_open,
)
from govhub.workspace.services.reporting import REPORT_TEMPLATES, build_report_artifact
from govhub.workspace.schemas import TaskForceAssistantInput


def sample_items():
    return [
        {
            "id": "REQ-1", "title": "Member routing", "status": "In review", "riskTier": "HIGH",
            "requestType": "AI", "age": 18, "daysDue": -4, "flags": ["overdue"],
            "holding": {"label": "RAI"},
            "teams": [
                {"name": "RAI", "role": "Approver", "status": "In review", "clockDetail": {"elapsedDays": 8, "totalDays": 5, "overdue": True, "state": "RUNNING"}},
                {"name": "Privacy", "role": "Approver", "status": "Approved", "clockDetail": {"elapsedDays": 3, "totalDays": 5, "overdue": False, "state": "STOPPED"}},
            ],
        },
        {
            "id": "REQ-2", "title": "Claims assistant", "status": "On hold", "riskTier": "MEDIUM",
            "requestType": "AI", "age": 6, "daysDue": 9, "flags": ["held"],
            "holding": {"label": "Task Force Lead"},
            "teams": [
                {"name": "RAI", "role": "Approver", "status": "Not started", "clockDetail": {"elapsedDays": 1, "totalDays": 5, "overdue": False, "state": "PAUSED_TFL"}},
            ],
        },
    ]


def sample_report():
    return {
        "generatedAt": "2026-08-13T12:00:00Z",
        "byMonth": [{"month": "2026-07", "count": 1}, {"month": "2026-08", "count": 2}],
        "aging": [{"label": "0-15 days", "count": 1}, {"label": "16-30 days", "count": 1}],
        "teams": [],
    }


def test_every_supported_chart_uses_an_application_owned_template():
    for chart_type, template in REPORT_TEMPLATES.items():
        artifact = build_report_artifact(
            report_type="test", chart_type=chart_type, title="Template test",
            subtitle="Application-owned report template", metric="test", scope="test",
        )
        assert artifact["templateId"] == template["templateId"]
        assert artifact["layoutSize"] == template["layoutSize"]


def test_ticker_pill_is_an_explicit_compact_report_request():
    assert explicit_report_request("Create a ticker pill for overdue requests") is True
    assert report_gate_open("Create a ticker pill for overdue requests", []) is True
    spec = infer_dynamic_report_spec("Create a ticker pill for overdue requests", "administrator")
    assert spec is not None
    assert spec.measure == "record_count"
    assert spec.filters[0].field == "overdue_status"


def test_executes_agent_plan_against_scoped_values_and_keeps_layout():
    plan = AgenticReportPlan.model_validate({
        "title": "Live bottlenecks", "subtitle": "Overdue assigned work only",
        "metric": "team_bottleneck", "chartType": "bar", "size": "narrow",
        "filter": "overdue", "sort": "value_desc", "limit": 8,
        "insight": "Ranks the teams holding overdue work.",
    })
    artifact = execute_taskforce_plan(plan, "Show overdue bottlenecks in a narrow tile", sample_items(), sample_report(), model="test-model")

    assert artifact["layoutSize"] == "narrow"
    assert artifact["templateId"] == "ranked-bars"
    assert artifact["data"] == [{"label": "RAI", "value": 35, "unit": "", "meta": "1 open · 1 overdue"}, {"label": "Privacy", "value": 6, "unit": "", "meta": "0 open · 0 overdue"}]
    assert artifact["source"]["scope"] == "assigned_portfolio"
    assert artifact["agentic"]["valuesComputedBy"] == "GovHub/PostgreSQL"
    assert artifact["query"] == "Show overdue bottlenecks in a narrow tile"


def test_grouped_agent_plan_builds_renderable_series():
    plan = AgenticReportPlan.model_validate({
        "title": "Monthly flow", "subtitle": "Assigned submissions by month",
        "metric": "monthly_volume", "chartType": "grouped-bar", "size": "wide",
        "filter": "all", "sort": "chronological", "limit": 12,
        "insight": "Shows portfolio volume over time.",
    })
    artifact = execute_taskforce_plan(plan, "Monthly flow", sample_items(), sample_report(), model="test-model")
    assert artifact["series"][0]["data"] == artifact["data"]
    assert artifact["data"][0]["label"] == "2026-07"


def test_gemini_planner_uses_server_key_and_structured_schema(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-server-key")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            plan = {
                "title": "Risk mix", "subtitle": "Assigned requests by risk",
                "metric": "request_count_by_risk", "chartType": "donut", "size": "small",
                "filter": "all", "sort": "value_desc", "limit": 6,
                "insight": "Shows the current risk distribution.",
            }
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(plan)}]}}]}).encode()

    def fake_urlopen(request, timeout, context):
        captured["request"] = request
        captured["timeout"] = timeout
        captured["context"] = context
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    planner = GeminiReportPlanner()
    plan = planner.plan("Show risk as a small pie")

    assert plan.metric == "request_count_by_risk"
    assert plan.size == "small"
    assert captured["context"].verify_mode != 0
    assert captured["request"].get_header("X-goog-api-key") == "test-server-key"
    body = json.loads(captured["request"].data)
    sent_prompt = body["contents"][0]["parts"][0]["text"]
    assert "requestCount" not in sent_prompt
    assert "portfolio data, labels, counts, or database records" in sent_prompt
    assert body["generationConfig"]["responseFormat"]["text"]["mimeType"] == "APPLICATION_JSON"
    assert body["generationConfig"]["responseFormat"]["text"]["schema"]["additionalProperties"] is False
    assert body["generationConfig"]["maxOutputTokens"] == 4096


def test_conversational_agent_passes_history_and_can_ask_for_clarification(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-server-key")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            decision = {
                "action": "clarify", "reply": "Which report should I build?",
                "intent": "none", "chartType": "none",
            }
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(decision)}]}}]}).encode()

    def fake_urlopen(request, timeout, context):
        captured["request"] = request
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    agent = GeminiGovAIChatAgent()
    result = agent.respond(
        role="administrator", message="Build me a report",
        history=[{"role": "user", "text": "Hello", "hasReport": False}],
        context={"population": {"open": 65}},
    )

    assert result.action == "clarify"
    body = json.loads(captured["request"].data)
    sent_prompt = body["contents"][0]["parts"][0]["text"]
    assert '"text":"Hello"' in sent_prompt
    assert '"open":65' in sent_prompt
    chart_enum = body["generationConfig"]["responseFormat"]["text"]["schema"]["properties"]["chartType"]["enum"]
    assert chart_enum == ["none", "ticker", "pie", "bar", "line"]
    assert body["generationConfig"]["maxOutputTokens"] == 4096


def test_gemini_output_budget_can_be_configured(monkeypatch):
    monkeypatch.setenv("GEMINI_REPORT_MAX_OUTPUT_TOKENS", "6144")

    assert GeminiGovAIChatAgent().max_output_tokens == 6144
    assert GeminiReportPlanner().max_output_tokens == 6144


def test_conversational_agent_returns_validated_report_intent(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-server-key")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            decision = {
                "action": "report", "reply": "I’ll build that as a pie chart.",
                "intent": "tfl_overdue_holders", "chartType": "pie",
            }
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(decision)}]}}]}).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda *_args, **_kwargs: FakeResponse())
    result = GeminiGovAIChatAgent().respond(
        role="taskforce-lead", message="Create an overdue holder report as a pie chart",
        history=[], context={"overdue": 14},
    )
    assert result.action == "report"
    assert result.intent == "tfl_overdue_holders"
    assert result.chart_type == "pie"


def test_conversational_agent_returns_validated_dynamic_report_spec(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-server-key")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            decision = {
                "action": "report",
                "reply": "I’ll group the overdue requests by holder and add hover detail.",
                "intent": "dynamic_reporting",
                "chartType": "pie",
                "reportSpec": {
                    "title": "Overdue requests by holder",
                    "subtitle": "Current distribution with non-confidential detail",
                    "dataset": "requests",
                    "groupBy": "current_holder",
                    "measure": "record_count",
                    "filters": [{"field": "overdue_status", "operator": "equals", "values": ["Overdue"]}],
                    "tooltipFields": ["request_type", "primary_lob_bu"],
                    "sort": "value_desc",
                    "limit": 10,
                },
            }
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(decision)}]}}]}).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda *_args, **_kwargs: FakeResponse())
    result = GeminiGovAIChatAgent().respond(
        role="taskforce-lead",
        message="Create an overdue report by holder as a pie chart with hover breakdown",
        history=[],
        context={"nonConfidentialData": {"dimensions": {"current_holder": {}}}},
    )
    assert result.intent == "dynamic_reporting"
    assert result.report_spec.group_by == "current_holder"
    assert result.report_spec.tooltip_fields == ["request_type", "primary_lob_bu"]


def test_dynamic_spec_rejects_cross_dataset_and_unknown_fields():
    try:
        DynamicReportSpec.model_validate({
            "title": "Unsafe grouping",
            "subtitle": "Must fail validation",
            "dataset": "requests",
            "groupBy": "team",
            "measure": "record_count",
        })
    except ValueError:
        pass
    else:
        raise AssertionError("Cross-dataset field should not validate")


def test_local_fallback_infers_hover_breakdowns_without_model_access():
    spec = infer_dynamic_report_spec(
        "Generate a report of overdue requests by current holder as a pie chart with deeper hover breakdown",
        "taskforce-lead",
    )
    assert spec.dataset == "requests"
    assert spec.group_by == "current_holder"
    assert spec.filters[0].field == "overdue_status"
    assert spec.tooltip_fields == ["request_type", "primary_lob_bu", "aging_bucket"]


def test_report_gate_requires_explicit_or_unresolved_report_request():
    assert report_gate_open("Create a report", []) is True
    assert report_gate_open("Show me a pie chart", []) is False
    pending = [
        {"role": "user", "text": "Create a report", "hasReport": False},
        {"role": "assistant", "text": "What should it show?", "hasReport": False},
    ]
    assert report_gate_open("Overdue by holder, pie", pending) is True
    completed = pending + [{"role": "assistant", "text": "Done", "hasReport": True}]
    assert report_gate_open("Make it blue", completed) is False
    assert report_gate_open("Add a deeper breakdown when I hover each pie slice", completed) is True


def test_assistant_history_accepts_every_application_owned_chart_type():
    history = [
        {
            "role": "assistant",
            "text": "Built the previous report.",
            "hasReport": True,
            "chartType": chart_type,
        }
        for chart_type in REPORT_TEMPLATES
    ]

    request = TaskForceAssistantInput.model_validate({
        "message": "Create a line graph report of where the time goes by month.",
        "history": history,
    })

    assert request.message == "Create a line graph report of where the time goes by month."
    assert [turn.chart_type for turn in request.history] == list(REPORT_TEMPLATES)

    future_request = TaskForceAssistantInput.model_validate({
        "message": "Create another report.",
        "history": [{
            "role": "assistant", "text": "Built a report.",
            "hasReport": True, "chartType": "future-chart",
        }],
    })
    assert future_request.history[0].chart_type == "future-chart"
