from pathlib import Path

import pytest

from govhub.workspace.services.admin import ApiError, GovHubService
from govhub.workspace.store.seed import reporting_items
from govhub.workspace.store.table import LocalDynamoTable
from govhub.workspace.services.taskforce import (
    ASSIGNMENT_CONFIG_VERSION,
    OPTION_GROUPS,
    TFL_DEMO_DATA_VERSION,
    TFL_GROUPS,
    TaskForceService,
    days_ago,
)


PRIMARY_REQUEST = "REQ-2026-0182"


@pytest.fixture()
def services(tmp_path: Path):
    core = GovHubService(LocalDynamoTable(str(tmp_path / "table.json")))
    core.seed()
    taskforce = TaskForceService(core)
    taskforce.seed()
    return core, taskforce


def login(core: GovHubService, username: str):
    _, public, _ = core.login(username, username)
    return core.user_by_id(public["userId"])


def test_assignment_bootstrap_repairs_a_partial_catalog(tmp_path: Path):
    core = GovHubService(LocalDynamoTable(str(tmp_path / "table.json")))
    core.seed()
    core.table.put({
        "PK": f"CONFIG#{ASSIGNMENT_CONFIG_VERSION}",
        "SK": "OPTION#043",
        "entity_type": "LOB_BU_OPTION",
        "config_version": ASSIGNMENT_CONFIG_VERSION,
        "option_value": "No LOB/BU - Logged as POC",
        "assignment_group": "CATCH_ALL",
        "published": True,
    })

    taskforce = TaskForceService(core)
    taskforce._seed_people_and_configuration()

    options = core.table.find(
        entity_type="LOB_BU_OPTION", config_version=ASSIGNMENT_CONFIG_VERSION
    )
    groups = core.table.find(
        entity_type="TFL_ASSIGNMENT_GROUP", config_version=ASSIGNMENT_CONFIG_VERSION
    )
    assert {item["option_value"] for item in options} == set(OPTION_GROUPS)
    assert {item["assignment_group"] for item in groups} == set(TFL_GROUPS)
    assert taskforce.resolve_assignment("Health Solutions", [])["assignmentGroup"] == "CATCH_ALL"


@pytest.mark.parametrize(
    ("prompt", "report_type", "chart_type"),
    [
        ("Create a report showing overdue requests and whose bucket each is sitting in.", "demo_tfl_overdue_holders", "pie"),
        ("Create a report showing requests with only one team left to approve.", "demo_tfl_one_team_left", "progress"),
        ("Create a report showing teams with the most open reviews.", "demo_tfl_open_reviews", "bar"),
        ("Create a report showing requests waiting on the submitter.", "demo_tfl_waiting_submitter", "pie"),
        ("Create a report showing team reviews close to missing SLA.", "demo_tfl_sla_risk", "bar"),
    ],
)
def test_supplied_taskforce_reports_bypass_gemini(services, prompt: str, report_type: str, chart_type: str):
    core, taskforce = services

    class GeminiMustNotRun:
        available = True

        def respond(self, **_kwargs):
            raise AssertionError("A supplied report must bypass Gemini")

    core.table.batch_put(reporting_items())
    taskforce.govai_agent = GeminiMustNotRun()
    result = taskforce.assistant_response(login(core, "carol"), prompt)

    assert result["deterministic"] is True
    assert result["action"] == "report"
    assert result["blocks"][0]["artifact"]["reportType"] == report_type
    assert result["blocks"][0]["artifact"]["chartType"] == chart_type


def test_taskforce_can_create_a_compact_overdue_ticker_with_hover_breakdown(services):
    core, taskforce = services
    core.table.batch_put(reporting_items())
    taskforce.govai_agent.disabled_reason = "deterministic test"
    result = taskforce.assistant_response(
        login(core, "carol"),
        "Create a ticker pill for overdue requests",
    )
    artifact = result["blocks"][0]["artifact"]

    assert result["action"] == "report"
    assert artifact["chartType"] == "ticker"
    assert artifact["ticker"] == {"label": "Overdue requests", "value": 14, "unit": ""}
    assert artifact["data"] == [
        {"label": "Governance teams", "value": 9},
        {"label": "Submitter", "value": 5},
    ]


@pytest.mark.parametrize(
    ("primary", "additional", "lead", "rule"),
    [
        ("Commercial - Small Group", ["Health Solutions"], "Lysa Rowe", "RULE_2_PRIMARY"),
        ("Health Solutions", ["Commercial - Small Group"], "Carol Haupt", "RULE_3_PRIMARY_CATCH_ALL"),
        ("Enterprise Data Analytics", [], "Carol Haupt", "RULE_3_PRIMARY_CATCH_ALL"),
        ("Enterprise Data Analytics (EDA)", [], "Carol Haupt", "RULE_3_PRIMARY_CATCH_ALL"),
        ("Health Solutions", ["CarelonRx"], "Jennifer Hartman", "RULE_1_CARELON_ANYWHERE"),
        ("Commercial - Small Group", ["CareBridge (under Carelon Health)"], "Jennifer Hartman", "RULE_1_CARELON_ANYWHERE"),
    ],
)
def test_august_7_assignment_precedence_is_tag_driven_and_deterministic(services, primary, additional, lead, rule):
    _, taskforce = services
    first = taskforce.resolve_assignment(primary, additional)
    second = taskforce.resolve_assignment(primary, additional)

    assert first == second
    assert first["leadName"] == lead
    assert first["rule"] == rule
    assert first["groupId"].startswith("AD-GOVHUB-TFL-")
    assert first["configVersion"] == ASSIGNMENT_CONFIG_VERSION


def test_assignment_requires_configured_primary_value(services):
    _, taskforce = services
    with pytest.raises(ApiError, match="Primary LOB/BU is required") as missing:
        taskforce.resolve_assignment("", [])
    assert missing.value.status == 422

    with pytest.raises(ApiError, match="not configured") as unknown:
        taskforce.resolve_assignment("A name the engine has never seen", [])
    assert unknown.value.status == 422


def test_in_flight_assignment_is_frozen_until_explicit_transfer(services):
    core, taskforce = services
    request = core.request(PRIMARY_REQUEST)
    assigned_at = request["taskforce_assigned_at"]
    result = taskforce.apply_auto_assignment(request, "CarelonRx", [], audit=True)
    persisted = core.request(PRIMARY_REQUEST)

    assert result["leadName"] == "Carol Haupt"
    assert persisted["assigned_taskforce_lead_name"] == "Carol Haupt"
    assert persisted["taskforce_assigned_at"] == assigned_at


def test_portfolio_is_scoped_and_exposes_both_clock_concepts(services):
    core, taskforce = services
    carol = login(core, "carol")
    jennifer = login(core, "jennifer")
    lysa = login(core, "lysa")

    carol_items = taskforce.portfolio(carol)
    assert {item["id"] for item in carol_items} == {PRIMARY_REQUEST, "REQ-2026-0190", "REQ-2026-0154", "REQ-1042"}
    assert {item["id"] for item in taskforce.portfolio(jennifer)} == {"REQ-2026-0169"}
    assert {item["id"] for item in taskforce.portfolio(lysa)} == {"REQ-2026-0181", "REQ-1070", "REQ-1075"}

    primary = next(item for item in carol_items if item["id"] == PRIMARY_REQUEST)
    assert primary["overallClock"]["totalDays"] == 90
    assert primary["overallClock"]["dueAt"]
    assert len(primary["teams"]) == 9
    assert all("clockDetail" in team for team in primary["teams"])
    assert primary["assignmentRule"] == "RULE_3_PRIMARY_CATCH_ALL"
    assert any(item["type"] == "TASKFORCE_ASSIGNED" for item in taskforce.notifications(carol))

    detail = taskforce.request_detail(carol, PRIMARY_REQUEST)
    assert detail["currentAttribution"]["holders"] == ["Responsible AI (RAI)"]
    assert detail["teamSummary"]["approvedTeams"]
    rai = next(team for team in detail["teams"] if team["id"] == "TEAM-RAI")
    assert len(rai["questions"]) == 12
    assert rai["evidence"] == [{
        "id": "EVD-002",
        "name": "Model card and evaluation.pdf",
        "category": "Responsible AI",
        "status": "Verified",
        "summary": "Performance, fairness, explainability, and limitation evidence included.",
        "required": True,
    }]


def test_seeded_taskforce_portfolio_has_varied_realistic_team_clocks(services):
    core, taskforce = services
    details = []
    for username in ("carol", "jennifer", "lysa"):
        user = login(core, username)
        details.extend(taskforce.request_detail(user, item["id"]) for item in taskforce.portfolio(user))

    teams = [team for detail in details for team in detail["teams"]]
    approvals = [team for team in teams if team["status"] == "Approved"]
    approval_days = {team["clockDetail"]["elapsedDays"] for team in approvals}
    statuses = {team["status"] for team in teams}
    paused = [team for team in teams if str(team["clockDetail"]["state"]).startswith("PAUSED")]

    assert approvals
    assert all(team["clockDetail"]["elapsedDays"] > 0 for team in approvals)
    assert len(approval_days) >= 5
    assert {"Approved", "In review", "Not started", "Waiting on submitter", "On hold with the Task Force Lead", "Informed"} <= statuses
    assert any((team["clockDetail"]["elapsedDays"] or 0) > 0 for team in paused)
    assert all(core.request(detail["id"])["taskforce_demo_seed_version"] == TFL_DEMO_DATA_VERSION for detail in details)


def test_august_14_cases_have_expected_scope_routing_and_lineage(services):
    core, taskforce = services
    carol = login(core, "carol")
    lysa = login(core, "lysa")

    clearledger = taskforce.request_detail(lysa, "REQ-1075")
    assert clearledger["lead"] == "Lysa Rowe"
    assert {team["id"] for team in clearledger["teams"]} == {"TEAM-PROC", "TEAM-INFO", "TEAM-COMP"}
    assert clearledger["caseContext"]["changed"] == []
    assert {item["value"] for item in clearledger["caseContext"]["references"]} == {"APM-101948", "PRJ-90112", "ESG-1877"}

    flowdesk = taskforce.request_detail(lysa, "REQ-1070")
    assert flowdesk["status"] == "On hold"
    assert {"TEAM-AIPO", "TEAM-OAGC"} <= {team["id"] for team in flowdesk["teams"]}
    assert len(flowdesk["caseContext"]["changed"]) == 2
    assert next(team for team in flowdesk["teams"] if team["id"] == "TEAM-OAGC")["clarifications"]

    trendscope = taskforce.request_detail(carol, "REQ-1042")
    assert trendscope["lead"] == "Carol Haupt"
    assert {team["id"] for team in trendscope["teams"]} == {"TEAM-DUE", "TEAM-INFO", "TEAM-COMP"}
    assert not {"TEAM-LEGAL-PRIV", "TEAM-PRIV"} & {team["id"] for team in trendscope["teams"]}
    assert trendscope["caseContext"]["references"]


def test_transfer_is_audited_notified_and_moves_portfolio_ownership(services):
    core, taskforce = services
    carol = login(core, "carol")
    jennifer = login(core, "jennifer")

    transferred = taskforce.transfer(carol, PRIMARY_REQUEST, "AD-GOVHUB-TFL-CARELON", "Carelon governance support is taking ownership.")
    assert transferred["lead"] == "Jennifer Hartman"
    assert PRIMARY_REQUEST not in {item["id"] for item in taskforce.portfolio(carol)}
    assert PRIMARY_REQUEST in {item["id"] for item in taskforce.portfolio(jennifer)}
    assert any(item["action"] == "TASKFORCE_TRANSFERRED" for item in core.request_items(PRIMARY_REQUEST, "AUDIT#"))
    assert any(item["notification_type"] == "TASKFORCE_TRANSFERRED" for item in core.request_items(PRIMARY_REQUEST, "NOTIFICATION#"))


def test_request_hold_pauses_every_unfinished_team_clock_and_release_restores_it(services):
    core, taskforce = services
    carol = login(core, "carol")
    before = {item["package_id"]: item for item in core.packages(PRIMARY_REQUEST)}

    held = taskforce.hold(carol, PRIMARY_REQUEST, "Scope not locked down", "The product team must confirm the material scope.")
    assert held["status"] == "On hold"
    after_hold = {item["package_id"]: item for item in core.packages(PRIMARY_REQUEST)}
    for package_id, package in before.items():
        current = after_hold[package_id]
        if package["role"] == "APPROVE" and package["status"] != "DECIDED":
            assert current["status"] == "ON_HOLD_TFL"
            assert current["clock_state"] == "PAUSED_REQUEST"
        else:
            assert current["status"] == package["status"]
            assert current.get("decision") == package.get("decision")

    hold = taskforce.active_hold(PRIMARY_REQUEST)
    hold["started_at"] = days_ago(3)
    core.table.put(hold)
    released = taskforce.release(carol, PRIMARY_REQUEST, "Scope and funding are confirmed.")
    assert released["status"] == "In review"
    assert taskforce.active_hold(PRIMARY_REQUEST) is None
    after_release = {item["package_id"]: item for item in core.packages(PRIMARY_REQUEST)}
    for package_id, package in before.items():
        current = after_release[package_id]
        assert current["status"] == package["status"]
        assert current["clock_state"] == package["clock_state"]
        if package["role"] == "APPROVE" and package["status"] != "DECIDED":
            assert current["due_date"] != package["due_date"]


def test_hold_blocks_reviewer_decision_without_granting_tfl_decision_authority(services):
    core, taskforce = services
    carol = login(core, "carol")
    reviewer = login(core, "demorev")
    taskforce.hold(carol, PRIMARY_REQUEST, "Funding not approved", "The release budget is awaiting confirmation.")

    with pytest.raises(ApiError, match="request hold") as error:
        core.decide(reviewer, PRIMARY_REQUEST, "APPROVED", "This otherwise has enough evidence for the accountable team decision.")
    assert error.value.status == 409


def test_hold_and_cancel_accept_database_configured_reasons(services):
    core, taskforce = services
    carol = login(core, "carol")
    core.table.put({
        "PK": "CONFIG#TASKFORCE",
        "SK": "UI",
        "entity_type": "TASKFORCE_UI_CONFIG",
        "hold_reasons": ["External dependency"],
        "cancellation_reasons": ["Portfolio decision"],
    })

    held = taskforce.hold(
        carol,
        PRIMARY_REQUEST,
        "External dependency",
        "Waiting for the external dependency owner.",
    )
    cancelled = taskforce.cancel(
        carol,
        "REQ-2026-0154",
        "Portfolio decision",
        "The portfolio owner ended this initiative.",
    )

    assert held["status"] == "On hold"
    assert cancelled["status"] == "Closed incomplete"


def test_repeat_rejection_meeting_intervention_and_cancel_records_are_persisted(services):
    core, taskforce = services
    carol = login(core, "carol")

    repeat_request = next(item for item in taskforce.portfolio(carol) if item["id"] == "REQ-2026-0154")
    assert repeat_request["repeatRejections"] == [{"team": "OAGC", "count": 2, "reason": "The offshore data-access controls require a narrower operating model."}]

    scheduled = taskforce.meeting(carol, "REQ-2026-0154", "2026-08-20T18:00:00Z", "Governance Task Force Deep Dive", "Reviewers agreed on a bounded remediation plan.", "meeting-notes.docx")
    assert scheduled["meeting"]["status"] == "OUTCOME_RECORDED"
    assert scheduled["meeting"]["attachmentName"] == "meeting-notes.docx"

    nudged = taskforce.intervene(carol, "REQ-2026-0154", "STATUS_REQUEST", "TEAM-OAGC", "Please confirm the current review status.")
    assert nudged["id"] == "REQ-2026-0154"
    taskforce.intervene(carol, "REQ-2026-0154", "MESSAGE", "TEAM-OAGC", "Please review the coordination note attached to this request.")
    assert any(item["notification_type"] == "TASKFORCE_MESSAGE" for item in core.request_items("REQ-2026-0154", "NOTIFICATION#"))
    before_decisions = {item["package_id"]: item.get("decision") for item in core.packages("REQ-2026-0154")}
    cancelled = taskforce.cancel(carol, "REQ-2026-0154", "Deprioritized", "The sponsor ended the initiative after the live review.")
    assert cancelled["status"] == "Closed incomplete"
    assert core.request("REQ-2026-0154")["closure_reason"] == "Deprioritized"
    assert {item["package_id"]: item.get("decision") for item in core.packages("REQ-2026-0154")} == before_decisions
    assert any(item["notification_type"] == "REQUEST_CANCELLED" for item in core.request_items("REQ-2026-0154", "NOTIFICATION#"))


def test_second_and_subsequent_team_rejections_notify_the_tfl_without_auto_close(services):
    core, taskforce = services
    reviewer = login(core, "demorev")
    submitter = login(core, "submitter")
    carol = login(core, "carol")
    package = next(item for item in core.packages(PRIMARY_REQUEST) if item["team_id"] == "TEAM-RAI")
    package["rejection_count"] = 1
    core.table.put(package)

    result = core.decide(
        reviewer,
        PRIMARY_REQUEST,
        "REJECTED",
        "The documented fairness monitoring control does not yet define a material subgroup threshold.",
    )
    notices = taskforce.notifications(carol)

    assert result["activePackage"]["rejection_count"] == 2
    assert result["activePackage"]["status"] == "REMEDIATION_REQUIRED"
    assert result["activePackage"]["clock_state"] == "PAUSED"
    assert result["request"]["status"] == "REMEDIATION_REQUIRED"
    assert result["request"]["status"] != "CLOSED_INCOMPLETE"
    assert any(item["type"] == "REPEAT_REJECTION_ALERT" and "rejection #2" in item["message"] for item in notices)
    assert any(item["action"] == "REPEAT_REJECTION_ALERT" for item in core.request_items(PRIMARY_REQUEST, "AUDIT#"))
    assert core.request_items(PRIMARY_REQUEST, "TEAM_DECISION_ATTEMPT#")

    rejected = result["activePackage"]
    prior_due_date = rejected["due_date"]
    rejected["pause_started_at"] = days_ago(3)
    core.table.put(rejected)
    resubmitted = core.resubmit_after_rejection(
        submitter,
        PRIMARY_REQUEST,
        "The fairness monitoring threshold and named accountable owner are now documented.",
    )

    assert resubmitted["request"]["status"] == "IN_REVIEW"
    assert resubmitted["activePackage"]["status"] == "IN_REVIEW"
    assert resubmitted["activePackage"]["clock_state"] == "RUNNING"
    assert resubmitted["activePackage"]["due_date"] != prior_due_date
    assert core.request_items(PRIMARY_REQUEST, "REMEDIATION#")
    assert all(
        package["status"] == "DECIDED"
        for package in resubmitted["packages"]
        if package["team_id"] != "TEAM-RAI" and package["role"] == "APPROVE"
    )


def test_only_overdue_teams_can_be_escalated_and_admin_has_no_taskforce_persona(services):
    core, taskforce = services
    carol = login(core, "carol")
    admin = login(core, "demoadmin")

    escalated = taskforce.intervene(carol, PRIMARY_REQUEST, "ESCALATE", "TEAM-RAI", "The configured team SLA has expired; requesting manager attention.")
    assert escalated["id"] == PRIMARY_REQUEST
    with pytest.raises(ApiError, match="Only an overdue") as not_overdue:
        taskforce.intervene(carol, PRIMARY_REQUEST, "ESCALATE", "TEAM-PRIV", "This review is not actually overdue.")
    assert not_overdue.value.status == 409

    with pytest.raises(ApiError) as no_portfolio:
        taskforce.portfolio(admin)
    assert no_portfolio.value.status == 403
    with pytest.raises(ApiError) as forbidden:
        taskforce.hold(admin, PRIMARY_REQUEST, "Project descoped", "Administrators must not perform lead operations.")
    assert forbidden.value.status == 403


def test_portfolio_assistant_reports_live_data_without_mutation(services):
    core, taskforce = services
    carol = login(core, "carol")
    before = core.table.all_items()
    report = taskforce.reports(carol)
    reply = taskforce.assistant(carol, "What needs my attention today?")
    after = core.table.all_items()
    assert report["activeRequests"] == 4
    assert report["openTeamTasks"] >= 1
    assert report["teams"]
    assert report["byRequestType"]
    assert report["byRiskTier"]
    assert report["byMonth"]
    assert report["aging"]
    assert "overdue team clock" in reply
    assert after == before


def test_portfolio_assistant_returns_renderer_independent_chart_artifact(services):
    _, taskforce = services
    carol = login(taskforce.core, "carol")

    response = taskforce.assistant_response(carol, "Create a report showing the risk mix")

    assert response["reply"]
    assert response["blocks"][0]["type"] == "chart"
    artifact = response["blocks"][0]["artifact"]
    assert artifact["chartType"] == "pie"
    assert artifact["title"] == "Requests by risk tier"
    assert artifact["data"]
    assert artifact["source"]["scope"] == "assigned_portfolio"


def test_taskforce_chat_does_not_create_a_chart_without_the_word_report(services):
    core, taskforce = services
    result = taskforce.assistant_response(login(core, "carol"), "How many overdue clocks do I have?")
    assert result["action"] == "chat"
    assert result["blocks"] == []


@pytest.mark.parametrize(
    ("prompt", "report_type", "chart_type"),
    [
        ("Create a report showing my overdue requests, days overdue, and whose bucket each is sitting in right now.", "taskforce_overdue_holders", "deadline"),
        ("Create a report showing which requests have only one team left to approve.", "taskforce_one_approval_left", "progress"),
        ("Create a report showing which teams are the bottleneck right now.", "taskforce_bottlenecks", "bar"),
    ],
)
def test_taskforce_default_reports_include_holders_and_supporting_records(services, prompt, report_type, chart_type):
    core, taskforce = services
    artifact = taskforce.assistant_response(login(core, "carol"), prompt)["blocks"][0]["artifact"]

    assert artifact["schemaVersion"] == 2
    assert artifact["reportType"] == report_type
    assert artifact["chartType"] == chart_type
    assert artifact["source"]["scope"] == "assigned_portfolio"
    assert artifact["kpis"]
    assert artifact["table"]["columns"]
    assert artifact["insight"]
    assert artifact["query"] == prompt
    assert artifact["pinKey"].startswith(f"{report_type}:")


def test_taskforce_default_pin_prompts_resolve_to_distinct_reports_without_reporting_mart(services):
    core, taskforce = services
    lead = login(core, "carol")
    prompts = [
        "Create a pie chart report of overdue requests by current holder.",
        "Create a bar graph report of requests with only one team left to approve.",
    ]
    artifacts = [taskforce.assistant_response(lead, prompt)["blocks"][0]["artifact"] for prompt in prompts]

    assert [(artifact["reportType"], artifact["chartType"]) for artifact in artifacts] == [
        ("taskforce_overdue_holders", "pie"),
        ("taskforce_one_approval_left", "bar"),
    ]
    assert artifacts[0]["source"]["metric"] != artifacts[1]["source"]["metric"]


def test_taskforce_rich_report_honors_explicit_visual_without_losing_detail(services):
    core, taskforce = services
    artifact = taskforce.assistant_response(
        login(core, "carol"),
        "Create a report showing which teams are the bottleneck right now as a pie chart.",
    )["blocks"][0]["artifact"]

    assert artifact["reportType"] == "taskforce_bottlenecks"
    assert artifact["chartType"] == "pie"
    assert artifact["visualRequested"] == "pie"
    assert artifact["table"]["rows"]
    assert artifact["query"].endswith("pie chart.")


def test_taskforce_report_recomputes_after_live_clock_pause(services):
    core, taskforce = services
    lead = login(core, "carol")
    prompt = "Create a report showing my overdue requests, days overdue, and whose bucket each is sitting in right now."
    before = taskforce.assistant_response(lead, prompt)["blocks"][0]["artifact"]
    before_row = next(row for row in before["table"]["rows"] if row["requestId"] == PRIMARY_REQUEST)
    before_total = before["kpis"][0]["value"]

    taskforce.hold(lead, PRIMARY_REQUEST, "Scope not locked down", "Refresh holder reporting after this live change.")
    after = taskforce.assistant_response(lead, prompt)["blocks"][0]["artifact"]

    assert before_row["holder"] == "Responsible AI (RAI)"
    assert all(row["requestId"] != PRIMARY_REQUEST for row in after["table"]["rows"])
    assert after["kpis"][0]["value"] == before_total - 1
    assert after["artifactId"] != before["artifactId"]
    assert after["query"] == prompt
