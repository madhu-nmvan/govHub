from pathlib import Path

import pytest

from govhub.workspace.services.admin import ApiError, GovHubService
from govhub.workspace.store.table import LocalDynamoTable


@pytest.fixture()
def configured_admin(tmp_path: Path):
    service = GovHubService(LocalDynamoTable(str(tmp_path / "admin.json")))
    service.seed()
    _, public, _ = service.login("demoadmin", "demoadmin")
    return service, service.user_by_id(public["userId"])


def test_workbook_trigger_mapping_is_imported_and_editable(configured_admin):
    service, admin = configured_admin
    matrix = service.admin_trigger_mapping(admin)

    assert len(matrix["teams"]) >= 27
    assert len(matrix["questions"]) >= 1500
    # The default import path was wrong — pointed one directory above the
    # repo, at a filename with a date suffix that never existed there — so
    # this test only ever exercised the assertions above it (>=27 teams,
    # >=1500 questions) by coincidence-of-being-skipped: `is_file()` was
    # False, `_ensure_admin_reference_data` silently no-op'd, and every
    # earlier run of this test either failed on the length assertions too or
    # was masked by a stale marker row. Fixed to the real, tracked workbook.
    assert matrix["source"] == "Gov Team Reqs by Service Catalog Types.xlsx"

    team_id = "TEAM-AIPO"
    question_ids = [matrix["questions"][0]["id"], matrix["questions"][1]["id"]]
    service.update_admin_trigger_mapping(admin, team_id, question_ids)
    assert service.admin_trigger_mapping(admin)["mappings"][team_id] == sorted(question_ids)


def test_admin_team_roster_and_slas_match_current_state_workbook(configured_admin):
    service, admin = configured_admin
    teams = {item["id"]: item for item in service.admin_teams(admin)}

    assert len(teams) == 35
    assert (teams["TEAM-AIPO"]["name"], teams["TEAM-AIPO"]["defaultSlaDays"], teams["TEAM-AIPO"]["slaUnit"]) == (
        "AI Program Office", 7, "BUSINESS_DAYS",
    )
    assert (teams["TEAM-CLOUD"]["defaultSlaDays"], teams["TEAM-CLOUD"]["slaUnit"]) == (100, "CALENDAR_DAYS")
    assert (teams["TEAM-PRIV"]["defaultSlaDays"], teams["TEAM-PRIV"]["slaUnit"]) == (5, "BUSINESS_DAYS")
    assert teams["TEAM-EA"]["defaultSlaDays"] is None
    assert teams["TEAM-EA"]["slaStatus"] == "TBD"
    assert teams["TEAM-LEGAL-PROC"]["slaStatus"] == "TBD"
    assert teams["TEAM-PROC"]["slaStatus"] == "TBD"


def test_administrator_can_add_a_team_from_the_team_catalog(configured_admin):
    service, admin = configured_admin
    created = service.create_admin_team(admin, "Clinical Data Governance", 12, "CALENDAR_DAYS")

    assert created["id"] == "TEAM-CLINICAL-DATA-GOVERNANCE"
    assert created["defaultSlaDays"] == 12
    assert created["tieredSlaDays"] == {"LOW": 12, "MEDIUM": 12, "HIGH": 12}
    assert created["slaUnit"] == "CALENDAR_DAYS"
    assert len(service.admin_teams(admin)) == 36
    with pytest.raises(ApiError, match="already exists"):
        service.create_admin_team(admin, "clinical data governance", 12, "CALENDAR_DAYS")


def test_people_can_be_added_assigned_promoted_and_deactivated(configured_admin):
    service, admin = configured_admin
    created = service.create_admin_person(admin, {
        "name": "Demo Analyst", "username": "demoanalyst", "password": "demoanalyst",
        "role": "expert-reviewer", "team_ids": ["TEAM-RAI"],
        "product_manager_team_ids": ["TEAM-RAI"],
    })

    assert created["teamIds"] == ["TEAM-RAI"]
    team = service.admin_team(admin, "TEAM-RAI")
    assert team["productManager"]["username"] == "demoanalyst"
    assert next(item for item in team["members"] if item["username"] == "demoanalyst")["isProductManager"]

    updated = service.update_admin_person(admin, "demoanalyst", {
        "name": "Demo Analyst", "password": None, "role": "expert-reviewer", "active": False,
        "team_ids": ["TEAM-RAI"], "product_manager_team_ids": [],
    })
    assert updated["active"] is False
    with pytest.raises(ApiError, match="deactivated") as error:
        service.login("demoanalyst", "demoanalyst")
    assert error.value.status == 403


def test_team_membership_can_be_managed_from_the_team(configured_admin):
    service, admin = configured_admin
    updated = service.update_admin_team_members(admin, "TEAM-RAI", ["demorev", "demoadmin"], "demorev")

    assert {person["username"] for person in updated["members"]} == {"demorev", "demoadmin"}
    assert updated["productManager"]["username"] == "demorev"
    assert updated["memberCount"] == 2


def test_questionnaire_saves_create_immutable_versions(configured_admin):
    service, admin = configured_admin
    first = service.update_admin_team_questions(admin, "TEAM-RAI", [{"text": "Who owns model monitoring?"}])
    second = service.update_admin_team_questions(admin, "TEAM-RAI", [
        {"id": first["questions"][0]["id"], "text": "Who owns model monitoring?"},
        {"text": "Which escalation threshold is approved?"},
    ])

    assert first["currentQuestionVersion"] == 2
    assert second["currentQuestionVersion"] == 3
    assert [version["version"] for version in second["questionVersions"]] == [3, 2, 1]
    assert second["questionVersions"][-1]["questions"] != second["questions"]


def test_default_tiered_slas_and_policy_links_are_persistent(configured_admin):
    service, admin = configured_admin
    updated = service.update_admin_team_tiered_sla(
        admin, "TEAM-RAI", 15, {"LOW": 10, "MEDIUM": 20, "HIGH": 30}, "CALENDAR_DAYS",
    )
    assert updated["defaultSlaDays"] == 15
    assert updated["tieredSlaDays"] == {"LOW": 10, "MEDIUM": 20, "HIGH": 30}
    assert updated["slaUnit"] == "CALENDAR_DAYS"

    policy = service.save_admin_policy(admin, "TEAM-RAI", "Responsible AI policy", "https://example.com/policy")
    assert service.admin_policies(admin, "TEAM-RAI")[0]["url"] == "https://example.com/policy"
    assert service.admin_policies(admin, "TEAM-COMP") == []
    service.delete_admin_policy(admin, "TEAM-RAI", policy["id"])
    assert service.admin_policies(admin, "TEAM-RAI") == []


def test_taskforce_chat_returns_specific_answers_instead_of_one_fallback(configured_admin):
    service, _ = configured_admin
    from govhub.workspace.services.taskforce import TaskForceService

    taskforce = TaskForceService(service)
    taskforce.seed()
    _, public, _ = service.login("carol", "carol")
    lead = service.user_by_id(public["userId"])

    greeting = taskforce.assistant_response(lead, "yo")
    identity = taskforce.assistant_response(lead, "what's your name")
    request_list = taskforce.assistant_response(lead, "Can you give me a list of all requests with their teams?")

    assert "Hi Carol Haupt" in greeting["reply"]
    assert "GovAI" in identity["reply"]
    assert "REQ-" in request_list["reply"]
    assert len({greeting["reply"], identity["reply"], request_list["reply"]}) == 3
