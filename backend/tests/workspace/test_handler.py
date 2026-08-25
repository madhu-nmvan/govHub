import json
from pathlib import Path

import pytest

import govhub.workspace.api.handler as handler
from govhub.workspace.api.local_server import GovHubHandler
from govhub.workspace.store.seed import reporting_items
from govhub.workspace.services.admin import GovHubService
from govhub.workspace.store.table import LocalDynamoTable
from govhub.workspace.services.taskforce import TaskForceService


def test_ux_relay_removes_engine_only_identity_fields():
    payload = json.dumps({
        "accounts": [{"actorId": "reviewer:internal", "displayName": "Reviewer"}],
        "rejectionReasons": [{"code": "scope", "label": "Scope"}],
        "nested": {"askedBy": "reviewer:internal", "askedByName": "Reviewer"},
    }).encode()

    cleaned = json.loads(GovHubHandler._public_ux_payload(
        "/reviewer/accounts",
        payload,
        "application/json; charset=utf-8",
    ))

    assert cleaned == {"rejectionReasons": [{"code": "scope", "label": "Scope"}]}


@pytest.mark.parametrize(
    "path",
    [
        "/admin/data-summary",
        "/admin/reset/submissions",
        "/dev/submissions/sub-1/clarifications",
        # Every /settings route EXCEPT the /settings/ai pair below. Listed so
        # the exemption stays a two-route hole and does not quietly widen into
        # the whole prefix.
        "/settings",
        "/settings/identity",
        "/settings/ai-something-else",
    ],
)
def test_ux_relay_keeps_sensitive_local_routes_server_only(path: str):
    assert GovHubHandler._ux_path_is_public(path) is False


@pytest.mark.parametrize(
    "path",
    [
        "/sessions",
        "/sessions/session-1/documents",
        "/submissions/sub-1/status",
        "/reviewer/queue",
    ],
)
def test_ux_relay_allows_workflow_routes(path: str):
    assert GovHubHandler._ux_path_is_public(path) is True


@pytest.mark.parametrize(
    "path",
    ["/settings/ai", "/settings/ai/test?provider=gemini"],
)
def test_ux_relay_allows_the_ai_provider_settings_pair(path: str):
    """The one deliberate hole in the /settings prefix.

    It is how a signed-in user picks Azure OpenAI vs. Gemini and sets the key
    that backs extraction, matching and chat — the documented in-app route for
    supplying credentials, so blocking it removes the feature. It does not leak
    the key: GET reports only a `configured` flag and a masked hint, never the
    value (backend/src/govhub/engine/routers/settings.py).
    """
    assert GovHubHandler._ux_path_is_public(path) is True


@pytest.fixture()
def command_center(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    service = GovHubService(LocalDynamoTable(str(tmp_path / "table.json")))
    service.seed()
    taskforce = TaskForceService(service)
    taskforce.seed()
    monkeypatch.setattr(handler, "SERVICE", service)
    monkeypatch.setattr(handler, "TASKFORCE", taskforce)
    return service


@pytest.mark.parametrize(
    ("username", "accessible"),
    [
        ("submitter", {"submitter"}),
        ("demorev", {"reviewer"}),
        ("demodec", {"reviewer"}),
        ("carol", {"taskforce"}),
        ("demoadmin", {"admin"}),
    ],
)
def test_command_center_is_role_scoped_and_live(command_center: GovHubService, username: str, accessible: set[str]):
    _, public, _ = command_center.login(username, username)
    user = command_center.user_by_id(public["userId"])

    payload = handler.dashboard_payload(user)

    assert len(payload["workspaces"]) == 1
    assert {item["id"] for item in payload["workspaces"] if item["accessible"]} == accessible
    assert payload["workspaces"][0]["id"] == user["workspace_id"]
    assert payload["generatedAt"]
    assert payload["metrics"]["activeWork"] >= len(payload["notifications"])
    assert len(payload["notifications"]) <= 3
    assert "flow" not in payload
    assert "workItems" not in payload


def test_admin_team_routes_replace_questions_and_default_sla(command_center: GovHubService):
    token, _, _ = command_center.login("demoadmin", "demoadmin")
    base_event = {
        "requestContext": {"http": {}},
        "cookies": [f"govhub_session={token}"],
    }

    team_list = handler.route({**base_event, "rawPath": "/api/admin/teams", "requestContext": {"http": {"method": "GET"}}})
    assert team_list["statusCode"] == 200
    team_id = json.loads(team_list["body"])["items"][0]["id"]

    created = handler.route({
        **base_event,
        "rawPath": "/api/admin/teams",
        "requestContext": {"http": {"method": "POST"}},
        "body": '{"name":"Clinical Data Governance","defaultDays":12,"slaUnit":"CALENDAR_DAYS"}',
    })
    assert created["statusCode"] == 201
    assert json.loads(created["body"])["slaUnit"] == "CALENDAR_DAYS"

    questions = handler.route({
        **base_event,
        "rawPath": f"/api/admin/teams/{team_id}/questions",
        "requestContext": {"http": {"method": "PUT"}},
        "body": '{"questions":[{"text":"What evidence is available?"}]}',
    })
    assert questions["statusCode"] == 200
    assert json.loads(questions["body"])["questionCount"] == 1

    sla = handler.route({
        **base_event,
        "rawPath": f"/api/admin/teams/{team_id}/sla",
        "requestContext": {"http": {"method": "PUT"}},
        "body": '{"days":18}',
    })
    assert sla["statusCode"] == 200
    assert json.loads(sla["body"])["defaultSlaDays"] == 18

    invalid_tiers = handler.lambda_handler({
        **base_event,
        "rawPath": f"/api/admin/teams/{team_id}/tiered-sla",
        "requestContext": {"http": {"method": "PUT"}},
        "body": '{"defaultDays":18,"low":9,"medium":7,"high":7,"slaUnit":"BUSINESS_DAYS"}',
    }, None)
    assert invalid_tiers["statusCode"] == 400
    assert "Low to Medium to High" in json.loads(invalid_tiers["body"])["error"]


def test_admin_line_report_survives_rich_chart_history(command_center: GovHubService):
    command_center.table.batch_put(reporting_items())
    token, _, _ = command_center.login("demoadmin", "demoadmin")
    result = handler.route({
        "rawPath": "/api/assistant",
        "requestContext": {"http": {"method": "POST"}},
        "cookies": [f"govhub_session={token}"],
        "body": json.dumps({
            "message": "Create a line graph report of where the time goes by month.",
            "history": [{
                "role": "assistant",
                "text": "Built the previous report.",
                "hasReport": True,
                "chartType": "multi-line",
            }],
        }),
    })

    assert result["statusCode"] == 200
    payload = json.loads(result["body"])
    assert payload["action"] == "report"
    assert payload["blocks"][0]["artifact"]["reportType"] == "demo_admin_time_attribution"
    assert payload["blocks"][0]["artifact"]["chartType"] == "line"


def test_taskforce_hold_and_cancel_routes_explain_invalid_notes(command_center: GovHubService):
    token, _, _ = command_center.login("carol", "carol")

    def event(request_id: str, action: str, body: dict[str, str]):
        return {
            "rawPath": f"/api/taskforce/requests/{request_id}/{action}",
            "requestContext": {"http": {"method": "POST"}},
            "cookies": [f"govhub_session={token}"],
            "body": json.dumps(body),
        }

    held = handler.lambda_handler(event(
        "REQ-2026-0182",
        "hold",
        {"reason": "Scope not locked down", "note": "Scope confirmation is pending."},
    ), None)
    cancelled = handler.lambda_handler(event(
        "REQ-2026-0154",
        "cancel",
        {"reason": "Deprioritized", "note": "The sponsor ended this initiative."},
    ), None)
    invalid = handler.lambda_handler(event(
        "REQ-2026-0190",
        "hold",
        {"reason": "Scope not locked down", "note": "x"},
    ), None)

    assert held["statusCode"] == 200
    assert cancelled["statusCode"] == 200
    assert invalid["statusCode"] == 400
    message = json.loads(invalid["body"])["error"]
    assert "note" in message
    assert "at least 3 characters" in message


def test_taskforce_status_message_and_nudge_routes_accept_valid_messages(command_center: GovHubService):
    token, _, _ = command_center.login("carol", "carol")
    request_id = "REQ-2026-0182"
    team_id = command_center.packages(request_id)[0]["team_id"]

    def send(intervention_type: str, message: str):
        return handler.lambda_handler({
            "rawPath": f"/api/taskforce/requests/{request_id}/interventions",
            "requestContext": {"http": {"method": "POST"}},
            "cookies": [f"govhub_session={token}"],
            "body": json.dumps({"type": intervention_type, "team": team_id, "message": message}),
        }, None)

    for intervention_type in ("STATUS_REQUEST", "MESSAGE", "NUDGE"):
        result = send(intervention_type, f"Please respond to this {intervention_type.lower()}.")
        assert result["statusCode"] == 200

    invalid = send("MESSAGE", "x")
    assert invalid["statusCode"] == 400
    message = json.loads(invalid["body"])["error"]
    assert "message" in message
    assert "at least 3 characters" in message
