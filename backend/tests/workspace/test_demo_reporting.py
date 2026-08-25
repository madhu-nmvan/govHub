import json
from pathlib import Path

from govhub.workspace.services.agentic_reporting import DynamicReportSpec
from govhub.workspace.services.demo_reporting import DemoReportingService
from govhub.core.paths import PACKAGE_ROOT


# The fixtures ship with the package they belong to.
DATA_DIR = PACKAGE_ROOT / "workspace" / "store" / "reporting_data"


class FixtureTable:
    def __init__(self):
        requests = json.loads((DATA_DIR / "requests.json").read_text())
        activations = json.loads((DATA_DIR / "team_activations.json").read_text())
        self.rows = {
            "REPORTING_REQUEST": [{**row, "entity_type": "REPORTING_REQUEST"} for row in requests],
            "REPORTING_TEAM_ACTIVATION": [{**row, "entity_type": "REPORTING_TEAM_ACTIVATION"} for row in activations],
        }

    def find(self, *, entity_type, **_filters):
        return self.rows.get(entity_type, [])


def reporting():
    return DemoReportingService(FixtureTable())


def test_overdue_holder_report_matches_supplied_answer_key_and_keeps_detail():
    artifact = reporting().taskforce_artifact(
        "Show my overdue requests and whose bucket each is sitting in as a pie chart."
    )
    assert artifact["chartType"] == "pie"
    assert artifact["templateId"] == "distribution-pie"
    assert artifact["data"] == [
        {"label": "Governance teams", "value": 9},
        {"label": "Submitter", "value": 5},
    ]
    assert len(artifact["table"]["rows"]) == 14
    assert all(row["requestDue"] and row["currentHolder"] for row in artifact["table"]["rows"])


def test_explicit_bar_word_changes_only_the_overdue_visual_template():
    artifact = reporting().taskforce_artifact(
        "Show overdue requests and whose bucket they are in as a bar graph"
    )
    assert artifact["chartType"] == "bar"
    assert artifact["templateId"] == "ranked-bars"
    assert sum(row["value"] for row in artifact["data"]) == 14


def test_taskforce_demo_prompts_match_documented_counts():
    service = reporting()
    one_left = service.taskforce_artifact("Which requests have only one team left to approve?")
    bottlenecks = service.taskforce_artifact("Which teams have the most open reviews right now?")
    assert one_left["chartType"] == "progress"
    assert len(one_left["table"]["rows"]) == 13
    assert len(one_left["data"]) == 13
    assert one_left["data"][0]["label"] == "Expansion of data use - internal audit sampling"
    assert one_left["data"][0]["meta"] == "REQ-1065 · InfoSec - VSRM"
    assert {point["value"] for point in one_left["data"]} == {75, 80}
    assert bottlenecks["data"][:3] == [
        {"label": "Compliance-Technology", "value": 44},
        {"label": "InfoSec - Office", "value": 41},
        {"label": "Procurement & Legal-Procurement", "value": 37},
    ]


def test_agentic_one_team_left_intent_keeps_requests_and_honors_only_explicit_visuals():
    service = reporting()
    default = service.artifact_for_intent(
        "tfl_one_team_left", "Create a report showing which requests have one team left", "bar",
    )
    explicit = service.artifact_for_intent(
        "tfl_one_team_left", "Create a bar chart report showing which requests have one team left", "bar",
    )

    assert default["chartType"] == "progress"
    assert default["agentic"]["chartType"] == "progress"
    assert explicit["chartType"] == "bar"
    assert all(point["label"].startswith(("Expansion", "MailMint", "DataLoom", "BrightPath", "ClearLedger", "FormaTrack", "PulseBoard", "TaskHive")) for point in explicit["data"])


def test_admin_inventory_and_outcomes_match_documented_answer_key():
    service = reporting()
    inventory = service.admin_artifact("Show open inventory by aging bucket as a bar graph")
    outcomes = service.admin_artifact("Show withdrawn or cancelled requests as a pie chart")
    assert inventory["chartType"] == "bar"
    assert [row["value"] for row in inventory["data"]] == [25, 28, 9, 3]
    assert sum(row["value"] for row in inventory["data"]) == 65
    assert outcomes["data"] == [
        {"label": "Withdrawn by submitter", "value": 4},
        {"label": "Cancelled by Task Force Lead", "value": 3},
    ]


def test_trending_request_uses_the_area_line_template():
    artifact = reporting().admin_artifact(
        "Show where the time goes by month as a trending graph with the area highlighted"
    )
    assert artifact["chartType"] == "line"
    assert artifact["templateId"] == "trend-line"
    assert [series["name"] for series in artifact["series"]] == [
        "Submitters", "Governance teams", "Task Force Lead"
    ]


def test_dynamic_non_confidential_report_filters_groups_and_builds_hover_breakdowns():
    service = reporting()
    spec = DynamicReportSpec.model_validate({
        "title": "Overdue requests by holder",
        "subtitle": "Current overdue distribution with hover detail",
        "dataset": "requests",
        "groupBy": "current_holder",
        "measure": "record_count",
        "filters": [{"field": "overdue_status", "operator": "equals", "values": ["Overdue"]}],
        "tooltipFields": ["request_type", "primary_lob_bu", "aging_bucket"],
        "sort": "value_desc",
        "limit": 10,
    })
    artifact = service.artifact_for_spec(spec, "Generate an overdue holder report with hover detail", "pie", "taskforce-lead")

    assert artifact["chartType"] == "pie"
    assert sum(point["value"] for point in artifact["data"]) == 14
    assert {point["label"] for point in artifact["data"]} == {"Governance teams", "Submitter"}
    assert all(len(point["tooltip"]["breakdown"]) == 3 for point in artifact["data"])
    assert artifact["agentic"]["dataPolicy"] == "non_confidential_allow_list"
    serialized = json.dumps(artifact)
    assert "Daniel Ross" not in serialized
    assert "OptiQueue vendor contract renewal" not in serialized


def test_model_catalog_exposes_categories_but_never_confidential_reporting_fields():
    catalog = reporting().agent_context("administrator")["nonConfidentialData"]
    assert catalog["datasets"]["requests"]["rowCount"] == 104
    assert "Governance teams" in catalog["dimensions"]["current_holder"]["values"]
    assert "submitter" not in catalog["dimensions"]
    assert "title" not in catalog["dimensions"]
    assert "request_id" not in catalog["dimensions"]
    assert "submitter names" in catalog["confidentialFieldsExcluded"]


def test_every_curated_report_includes_its_complete_postgresql_source():
    service = reporting()
    artifacts = [
        service.artifact_for_intent(intent, "Create a report", "bar")
        for intent in (
            "tfl_overdue_holders",
            "tfl_one_team_left",
            "tfl_open_reviews",
            "tfl_waiting_submitter",
            "tfl_sla_risk",
            "admin_inventory_aging",
            "admin_time_attribution",
            "admin_monthly_flow",
            "admin_team_sla",
            "admin_outcomes",
        )
    ]

    assert all(artifact is not None for artifact in artifacts)
    for artifact in artifacts:
        sql = artifact["sourceSql"]
        assert sql.startswith(("SELECT", "WITH"))
        assert "FROM govhub_items" in sql
        assert "ORDER BY" in sql
        assert artifact.get("query", "") not in sql
        source_package = artifact["sourcePackage"]
        assert source_package["compiledSql"] == sql
        assert source_package["compiledSqlExecutedDirectly"] is False
        assert source_package["aggregationLanguage"] == "python"
        assert source_package["aggregationCode"]
        assert source_package["executedReads"] == [
            {
                "statement": "SELECT payload FROM govhub_items WHERE payload @> %s ORDER BY pk, sk",
                "parameters": {"entity_type": "REPORTING_REQUEST"},
            },
            {
                "statement": "SELECT payload FROM govhub_items WHERE payload @> %s ORDER BY pk, sk",
                "parameters": {"entity_type": "REPORTING_TEAM_ACTIVATION"},
            },
        ]
