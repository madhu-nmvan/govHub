from pathlib import Path

import pytest

from govhub.workspace.services.admin import ApiError, GovHubService
from govhub.workspace.store.seed import reporting_items
from govhub.workspace.store.table import LocalDynamoTable


REQUEST_ID = "REQ-2026-0182"


@pytest.fixture()
def service(tmp_path: Path) -> GovHubService:
    instance = GovHubService(LocalDynamoTable(str(tmp_path / "table.json")))
    instance.seed()
    return instance


def login(service: GovHubService, username: str):
    _, public, _ = service.login(username, username)
    return service.user_by_id(public["userId"])


def test_login_rejects_bad_password(service: GovHubService):
    with pytest.raises(ApiError, match="Invalid username or password") as error:
        service.login("demorev", "wrong-password")
    assert error.value.status == 401


def test_uxfile_actor_ids_stay_on_the_server(
    service: GovHubService,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GOVHUB_SUBMITTER_ACTOR_ID", "submitter:configured")
    monkeypatch.setenv("GOVHUB_REVIEWER_ACTOR_ID", "reviewer:configured")

    _, submitter_public, _ = service.login("submitter", "submitter")
    _, reviewer_public, _ = service.login("demorev", "demorev")
    submitter = service.user_by_username("submitter")
    reviewer = service.user_by_username("demorev")
    taskforce = service.user_by_username("carol")

    assert "actorId" not in submitter_public
    assert "actorId" not in reviewer_public
    assert service.ux_actor_id(submitter) == "submitter:configured"
    assert service.ux_actor_id(reviewer) == "reviewer:configured"
    with pytest.raises(ApiError, match="does not use the UX engine"):
        service.ux_actor_id(taskforce)


def test_reviewer_clarification_decision_and_final_close(service: GovHubService):
    reviewer = login(service, "demorev")
    submitter = login(service, "submitter")
    decision_owner = login(service, "demodec")

    queue = service.reviewer_queue(reviewer)
    assert len(queue) == 1
    assert queue[0]["team_name"] == "Responsible AI (RAI)"

    started = service.start_review(reviewer, REQUEST_ID)
    assert started["activePackage"]["status"] == "IN_REVIEW"

    asked = service.ask_clarification(
        reviewer,
        REQUEST_ID,
        "Who owns fairness monitoring and what threshold triggers escalation?",
    )
    clarification = asked["clarifications"][0]
    assert asked["activePackage"]["clock_state"] == "PAUSED"
    assert clarification["status"] == "OPEN"

    with pytest.raises(ApiError, match="Resolve open clarification"):
        service.decide(reviewer, REQUEST_ID, "APPROVED", "The control evidence is sufficient for approval.")

    inbox = service.open_clarifications(submitter)
    assert [item["clarification_id"] for item in inbox] == [clarification["clarification_id"]]
    answered = service.answer_clarification(
        submitter,
        clarification["clarification_id"],
        "The RAI lead owns a quarterly review and any material subgroup variance pauses production.",
    )
    assert answered["activePackage"]["clock_state"] == "RUNNING"
    assert answered["clarifications"][0]["status"] == "RESOLVED"

    decided = service.decide(
        reviewer,
        REQUEST_ID,
        "APPROVED_CONDITIONS",
        "Human authority remains mandatory and quarterly fairness reports are required.",
    )
    assert decided["request"]["status"] == "DECIDED"
    assert decided["activePackage"]["decision"] == "APPROVED_CONDITIONS"

    with pytest.raises(ApiError, match="immutable"):
        service.decide(reviewer, REQUEST_ID, "REJECTED", "Attempting to replace the existing team outcome.")

    assert [item["request_id"] for item in service.decision_queue(decision_owner)] == [REQUEST_ID]
    closed = service.final_decision(
        decision_owner,
        REQUEST_ID,
        "APPROVED",
        "Approved subject to every condition recorded by the governance teams.",
    )
    assert closed["request"]["status"] == "CLOSED"
    assert closed["request"]["final_decision"] == "APPROVED"

    with pytest.raises(ApiError, match="must decide first|immutable"):
        service.final_decision(decision_owner, REQUEST_ID, "REJECTED", "Attempting to replace the final outcome.")

    actions = [event["action"] for event in closed["auditEvents"]]
    assert "CLARIFICATION_REQUESTED" in actions
    assert "CLARIFICATION_RESOLVED" in actions
    assert "TEAM_DECISION_RECORDED" in actions
    assert "FINAL_DECISION_RECORDED" in actions


def test_roles_and_informed_teams_follow_access_matrix(service: GovHubService):
    submitter = login(service, "submitter")
    reviewer = login(service, "demorev")
    taskforce_lead = login(service, "carol")

    with pytest.raises(ApiError) as error:
        service.reviewer_queue(submitter)
    assert error.value.status == 403

    snapshot = service.snapshot(reviewer, REQUEST_ID)
    informed = [package for package in snapshot["packages"] if package["role"] == "INFORMED"]
    assert len(snapshot["packages"]) == 9
    assert len(informed) == 2
    assert all(package["due_date"] is None and package["clock_state"] == "STOPPED" for package in informed)

    portfolio = service.portfolio(taskforce_lead)
    assert portfolio[0]["teams"] == 9
    assert portfolio[0]["pending"] == 1


def test_review_guide_is_read_only_and_audited(service: GovHubService):
    reviewer = login(service, "demorev")
    before = service.snapshot(reviewer, REQUEST_ID)
    reply = service.assistant(reviewer, REQUEST_ID, "Should I approve this request?")
    after = service.snapshot(reviewer, REQUEST_ID)

    assert "cannot recommend" in reply
    assert after["activePackage"]["status"] == before["activePackage"]["status"]
    assert after["activePackage"]["decision"] is None
    assert after["auditEvents"][0]["action"] == "REVIEW_GUIDE_QUERY"


@pytest.mark.parametrize(
    ("username", "expected_label"),
    [
        ("submitter", "GovAI"),
        ("demorev", "GovAI"),
        ("demodec", "GovAI"),
        ("demoadmin", "GovAI"),
    ],
)
def test_role_assistant_is_scoped_to_the_users_persona(service: GovHubService, username: str, expected_label: str):
    user = login(service, username)
    context = service.role_assistant_context(user)
    result = service.role_assistant_response(user, "Summarize what I can access")

    assert context["label"] == expected_label
    assert context["scope"]
    assert result["reply"]
    assert result["context"]["label"] == expected_label


def test_admin_chat_does_not_create_a_chart_without_the_word_report(service: GovHubService):
    result = service.role_assistant_response(login(service, "demoadmin"), "How many requests are open?")
    assert result["action"] == "chat"
    assert result["blocks"] == []


def test_admin_can_create_a_compact_overdue_ticker_without_the_report_word(service: GovHubService):
    service.table.batch_put(reporting_items())
    service.govai_agent.disabled_reason = "deterministic test"
    result = service.role_assistant_response(
        login(service, "demoadmin"),
        "Create a ticker pill for overdue requests",
    )
    artifact = result["blocks"][0]["artifact"]

    assert result["action"] == "report"
    assert artifact["chartType"] == "ticker"
    assert artifact["templateId"] == "metric-ticker"
    assert artifact["layoutSize"] == "ticker"
    assert artifact["ticker"] == {"label": "Overdue requests", "value": 14, "unit": ""}
    assert sum(point["value"] for point in artifact["data"]) == 14
    assert len(artifact["sourcePackage"]["executedReads"]) == 2
    assert "DynamicReportSpec.model_validate" in artifact["sourcePackage"]["aggregationCode"]


@pytest.mark.parametrize(
    ("prompt", "report_type", "chart_type"),
    [
        ("Create a report showing open inventory by aging bucket.", "demo_admin_inventory_aging", "pie"),
        ("Create a report showing where the time goes by month.", "demo_admin_time_attribution", "multi-line"),
        ("Create a report showing submissions versus closures by month.", "demo_admin_monthly_flow", "grouped-bar"),
        ("Create a report showing which teams are meeting their SLAs.", "demo_admin_team_sla", "bar"),
        ("Create a report showing withdrawn and cancelled requests and who initiated them.", "demo_admin_withdrawn_cancelled", "pie"),
    ],
)
def test_supplied_admin_reports_bypass_gemini(service: GovHubService, prompt: str, report_type: str, chart_type: str):
    class GeminiMustNotRun:
        available = True

        def respond(self, **_kwargs):
            raise AssertionError("A supplied report must bypass Gemini")

    service.table.batch_put(reporting_items())
    service.govai_agent = GeminiMustNotRun()
    result = service.role_assistant_response(login(service, "demoadmin"), prompt)

    assert result["deterministic"] is True
    assert result["action"] == "report"
    assert result["blocks"][0]["artifact"]["reportType"] == report_type
    assert result["blocks"][0]["artifact"]["chartType"] == chart_type


@pytest.mark.parametrize(
    ("username", "prompt", "report_type", "chart_type"),
    [
        ("submitter", "Create a report: where is my request right now, and who is it waiting on?", "submitter_request_position", "progress"),
        ("submitter", "Create a report: is anything waiting on me across my requests?", "submitter_actions", "donut"),
        ("submitter", "Create a report: when will my request be done?", "submitter_completion_forecast", "timeline"),
        ("demorev", "Create a report: what is due for my team this week, and what is already overdue?", "reviewer_due_work", "deadline"),
        ("demorev", "Create a report: for each open request in our queue, how much of our SLA have we used?", "reviewer_sla_utilization", "progress"),
        ("demorev", "Create a report: last month, how much time did requests spend with our team versus waiting on submitters?", "reviewer_holder_time", "stacked-bar"),
        ("demoadmin", "Create a report showing open inventory by state and aging bucket.", "admin_inventory_aging", "dashboard"),
        ("demoadmin", "Create a report: how is average completion time trending this year, split by who held the time: submitters, teams, TF Lead?", "admin_completion_attribution", "line"),
        ("demoadmin", "Create a report: submissions versus closures by month, and which teams are meeting their SLAs on days they actually held requests?", "admin_flow_and_sla", "grouped-bar"),
    ],
)
def test_role_reporting_defaults_return_rich_scoped_artifacts(service: GovHubService, username: str, prompt: str, report_type: str, chart_type: str):
    user = login(service, username)
    result = service.role_assistant_response(user, prompt)
    artifact = result["blocks"][0]["artifact"]

    assert artifact["schemaVersion"] == 2
    assert artifact["reportType"] == report_type
    assert artifact["chartType"] == chart_type
    assert artifact["source"]["system"] == "PostgreSQL"
    assert artifact["source"]["scope"]
    assert artifact["kpis"]
    assert artifact["table"]["columns"]
    assert "holder" in artifact["insight"].lower() or report_type in {"admin_flow_and_sla", "reviewer_sla_utilization"}


@pytest.mark.parametrize(("username", "expected_count"), [("submitter", 3), ("demorev", 3), ("demoadmin", 3)])
def test_role_reporting_context_exposes_three_default_reports(service: GovHubService, username: str, expected_count: int):
    context = service.role_assistant_context(login(service, username))
    assert len(context["suggestions"]) == expected_count
    assert all(suggestion.endswith(("?", ".")) for suggestion in context["suggestions"])


def test_admin_default_pin_prompts_remain_distinct_without_reporting_mart(service: GovHubService):
    admin = login(service, "demoadmin")
    prompts = service.role_assistant_context(admin)["suggestions"][:2]
    artifacts = [service.role_assistant_response(admin, prompt)["blocks"][0]["artifact"] for prompt in prompts]

    assert [(artifact["reportType"], artifact["chartType"]) for artifact in artifacts] == [
        ("admin_inventory_aging", "bar"),
        ("admin_completion_attribution", "line"),
    ]
    assert artifacts[0]["source"]["metric"] != artifacts[1]["source"]["metric"]


@pytest.mark.parametrize(
    ("username", "prompt", "chart_type"),
    [
        ("submitter", "Create a report showing where my requests are as a line graph.", "line"),
        ("demorev", "Create a report of SLA used as a bar chart.", "bar"),
        ("demoadmin", "Create a report of average completion time by holder as a pie chart.", "pie"),
    ],
)
def test_role_reporting_honors_explicit_visual_form_without_losing_scope(service: GovHubService, username: str, prompt: str, chart_type: str):
    artifact = service.role_assistant_response(login(service, username), prompt)["blocks"][0]["artifact"]
    assert artifact["chartType"] == chart_type
    assert artifact["visualRequested"] == chart_type
    assert artifact["source"]["scope"]
    assert artifact["table"]["columns"]


def test_administrator_cannot_enter_other_persona_apis(service: GovHubService):
    admin = login(service, "demoadmin")

    for operation in (
        lambda: service.submitter_requests(admin),
        lambda: service.reviewer_queue(admin),
        lambda: service.decision_queue(admin),
        lambda: service.portfolio(admin),
    ):
        with pytest.raises(ApiError) as forbidden:
            operation()
        assert forbidden.value.status == 403


def test_administrator_team_configuration_is_live_and_persistent(service: GovHubService):
    admin = login(service, "demoadmin")
    reviewer = login(service, "demorev")
    service.table.put({
        "PK": f"REQUEST#{REQUEST_ID}",
        "SK": "TEAM_ANSWER#TEAM-RAI#RAI.1",
        "entity_type": "TEAM_ANSWER",
        "request_id": REQUEST_ID,
        "team_id": "TEAM-RAI",
        "team_name": "Responsible AI (RAI)",
        "question_code": "RAI.1",
        "question_text": "Describe the model oversight plan.",
        "value": "Quarterly review",
    })

    teams = service.admin_teams(admin)
    responsible_ai = next(item for item in teams if item["id"] == "TEAM-RAI")
    # Two, not one: the legacy generic `demorev` (whose role label is
    # "Responsible AI") plus `rai`/Sofia Almeida, the real per-team Responsible
    # AI reviewer. Both genuinely belong to this roster. This was 1 only while
    # demorev was the single reviewer account in the whole system.
    assert responsible_ai["memberCount"] == 2
    # ZERO, not one — and that is the point of this fixture, not a fluke.
    # TEAM-RAI is a REAL team in the governance catalogue
    # (backend/src/govhub/engine/seed/teams.json), and that catalogue gives it no
    # team-specific questions. Before this test's own change was made,
    # Administration had no real catalogue to read, so it GUESSED a
    # questionnaire from whatever TEAM_ANSWER rows happened to exist — the
    # RAI.1 answer put above is exactly that kind of row. Now that the real
    # source is available, it is authoritative: a real team's real empty
    # catalogue must not be overridden by a guess built from stray history,
    # which is what let a demo answer masquerade as a published question.
    assert responsible_ai["questionCount"] == 0
    assert "triggers" not in responsible_ai

    detail = service.admin_team(admin, "TEAM-RAI")
    assert {member["username"] for member in detail["members"]} == {"demorev", "rai"}
    assert detail["questions"] == []

    updated = service.update_admin_team_questions(admin, "TEAM-RAI", [
        {"id": "RAI.1", "text": "Describe the model oversight and monitoring plan."},
        {"id": None, "text": "Who owns escalation?"},
    ])
    assert updated["questionCount"] == 2
    assert [item["text"] for item in updated["questions"]] == [
        "Describe the model oversight and monitoring plan.",
        "Who owns escalation?",
    ]

    reduced = service.update_admin_team_questions(admin, "TEAM-RAI", [updated["questions"][1]])
    assert reduced["questionCount"] == 1
    assert service.admin_team(admin, "TEAM-RAI")["questions"] == reduced["questions"]

    sla = service.update_admin_team_sla(admin, "TEAM-RAI", 21)
    assert sla["defaultSlaDays"] == 21
    assert service.admin_team(admin, "TEAM-RAI")["defaultSlaDays"] == 21

    with pytest.raises(ApiError) as forbidden:
        service.admin_teams(reviewer)
    assert forbidden.value.status == 403


def test_submitter_portfolio_is_scoped_and_assembled_from_live_records(service: GovHubService):
    submitter = login(service, "submitter")
    reviewer = login(service, "demorev")

    requests = service.submitter_requests(submitter)

    assert requests
    assert {item["requestId"] for item in requests} == {
        item["request_id"]
        for item in service.table.find(entity_type="REQUEST")
        if item["submitter_user_id"] == submitter["user_id"]
    }
    assert all(item["teamCount"] == len(item["teams"]) for item in requests)
    assert all(item["decisionTeams"] == sum(1 for team in item["teams"] if team["role"] == "APPROVE") for item in requests)

    with pytest.raises(ApiError) as forbidden:
        service.submitter_requests(reviewer)
    assert forbidden.value.status == 403
