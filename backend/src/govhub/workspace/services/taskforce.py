import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from govhub.workspace.services.agentic_reporting import (
    AgenticReportingError,
    GeminiReportPlanner,
    execute_taskforce_plan,
    explicit_report_request,
    infer_dynamic_report_spec,
    previous_dynamic_report_spec,
    previous_report_request,
    report_gate_open,
    requested_chart_type,
)
from govhub.workspace.services.reporting import apply_visual_preference, build_report_artifact
from govhub.workspace.services.admin import ApiError, UTC, login_username, now_iso, parse_iso, password_hash, seeded_password_hash


ASSIGNMENT_CONFIG_VERSION = "TFL-ASSIGNMENT-2026-08-14-V2"
TFL_DEMO_DATA_VERSION = "TFL-PORTFOLIO-2026-08-14-V3"
COMPLEXITY_SLA_DAYS = {"LOW": 30, "MEDIUM": 60, "HIGH": 90}
LOGGER = logging.getLogger(__name__)

TFL_GROUPS = {
    "CARELON": {
        "group_id": "AD-GOVHUB-TFL-CARELON",
        "group_name": "GovHub Task Force Leads - Carelon",
        "lead_user_id": "USER-TFL-002",
    },
    "COMMERCIAL_GOVERNMENT": {
        "group_id": "AD-GOVHUB-TFL-COMM-GOV",
        "group_name": "GovHub Task Force Leads - Commercial and Government",
        "lead_user_id": "USER-TFL-003",
    },
    "CATCH_ALL": {
        "group_id": "AD-GOVHUB-TFL-CATCH-ALL",
        "group_name": "GovHub Task Force Leads - Enterprise",
        "lead_user_id": "USER-TFL-001",
    },
}

TFL_DEMO_USERS = [
    ("carol", "Carol Haupt"),
    ("jennifer", "Jennifer Hartman"),
    ("lysa", "Lysa Rowe"),
]

CARELON_OPTIONS = [
    "Carelon",
    "Carelon Global",
    "Carelon Health",
    "Carelon Insights",
    "CarelonRx",
    "CareBridge (under Carelon Health)",
]

COMMERCIAL_GOVERNMENT_OPTIONS = [
    "Commercial - ANA",
    "Commercial - Anthem FEP",
    "Commercial - Direct to Consumer",
    "Commercial - FGS",
    "Commercial - Individual",
    "Commercial - JAA",
    "Commercial - Large Group ASO",
    "Commercial - Large Group Fully Insured",
    "Commercial - NGS",
    "Commercial - Small Group",
    "Commercial - Specialty Dental",
    "Commercial - Specialty Life",
    "Commercial - Student",
    "Commercial - WellPoint",
    "Commercial - WMC",
    "Government - DSNP",
    "Government - GRS",
    "Government - Medicare",
    "Government - Medicaid",
    "Government - MMP",
]

CATCH_ALL_OPTIONS = [
    "All (Enterprise)",
    "Chief Human Resource Officer (CHRO)",
    "CLO",
    "Corporate Applications",
    "Cost of Care",
    "Digital Experience & Product Engineering (DEPE)",
    "Digital Products and AI Office (DPAIO)",
    "Enterprise Data Analytics (EDA)",
    "Enterprise Data Analytics",
    "Enterprise Technology Services (ETS)",
    "Health Benefits Operations (HBO)",
    "Health Outcomes Organization (HOO)",
    "Health Solutions",
    "Risk Adjustment",
    "No LOB/BU - Logged as New AI Model",
    "No LOB/BU - Logged as Other",
    "No LOB/BU - Logged as POC",
]

OPTION_GROUPS = {
    **{value: "CARELON" for value in CARELON_OPTIONS},
    **{value: "COMMERCIAL_GOVERNMENT" for value in COMMERCIAL_GOVERNMENT_OPTIONS},
    **{value: "CATCH_ALL" for value in CATCH_ALL_OPTIONS},
}

CANCELLATION_REASONS = [
    "Access Request Only",
    "Cannot Determine",
    "Deprioritized",
    "Duplicate",
    "EA Support Only",
    "Inactivity",
    "Incorrect Submission",
    "No Solution Required",
    "Not Architecturally Significant",
    "Replaced by Another Request",
    "Resubmit as AI Request",
    "Resubmit as Non-AI Request",
    "Test Ticket",
    "Other",
]

HOLD_REASONS = [
    "Funding not approved",
    "Scope not locked down",
    "Significant scope change",
    "Project descoped",
]


def add_business_days(value: str | datetime, days: int) -> str:
    current = parse_iso(value) if isinstance(value, str) else value
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    while remaining:
        current += timedelta(days=step)
        if current.weekday() < 5:
            remaining -= 1
    return current.isoformat().replace("+00:00", "Z")


def business_days_between(start: str | datetime, end: str | datetime) -> int:
    first = parse_iso(start) if isinstance(start, str) else start
    second = parse_iso(end) if isinstance(end, str) else end
    if second < first:
        return -business_days_between(second, first)
    cursor = first.date()
    finish = second.date()
    count = 0
    while cursor < finish:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            count += 1
    return count


def days_ago(days: int, hours: int = 0) -> str:
    return (datetime.now(UTC) - timedelta(days=days, hours=hours)).isoformat().replace("+00:00", "Z")


class TaskForceService:
    def __init__(self, core):
        self.core = core
        self.table = core.table
        self.demo_reporting = core.demo_reporting
        self.govai_agent = core.govai_agent
        self.report_planner = GeminiReportPlanner()

    def seed(self) -> None:
        self._seed_people_and_configuration()
        self._prepare_primary_request()
        self._seed_portfolio_requests()
        self._sync_assignment_display_names()

    def _lead_name(self, user_id: str | None) -> str:
        user = self.core.user_by_id(user_id)
        return user["name"] if user else "Unassigned"

    def _sync_assignment_display_names(self) -> None:
        for request in self.table.find(entity_type="REQUEST"):
            user_id = request.get("assigned_taskforce_lead_user_id")
            if user_id and request.get("assigned_taskforce_lead_name") != self._lead_name(user_id):
                request["assigned_taskforce_lead_name"] = self._lead_name(user_id)
                self.table.put(request)

    def _seed_people_and_configuration(self) -> None:
        # login_username(): the login endpoint lowercases whatever username it
        # receives (schemas.py's LoginInput) before it ever reaches storage or
        # a lookup -- a real name like "Jennifer Hartman" has to be STORED
        # (and looked up) in that same normalized form, or it 401s the moment
        # anyone actually logs in as themselves. See service.py's
        # login_username()/seeded_password_hash() for the full reasoning.
        for username, name in TFL_DEMO_USERS:
            stored_username = login_username(username)
            existing = self.table.get(f"USERNAME#{stored_username}", "PROFILE")
            if not existing or existing.get("name") != name:
                self.table.put({
                    "PK": f"USERNAME#{stored_username}", "SK": "PROFILE", "entity_type": "USER",
                    "username": stored_username, "name": name,
                    "password": existing.get("password") if existing else seeded_password_hash(username),
                    "role": "taskforce-lead",
                })
        existing_options = {
            item["option_value"]
            for item in self.table.find(
                entity_type="LOB_BU_OPTION", config_version=ASSIGNMENT_CONFIG_VERSION
            )
        }
        for index, (option_value, assignment_group) in enumerate(OPTION_GROUPS.items(), 1):
            if option_value not in existing_options:
                self.table.put({
                    "PK": f"CONFIG#{ASSIGNMENT_CONFIG_VERSION}", "SK": f"OPTION#{index:03d}",
                    "entity_type": "LOB_BU_OPTION", "config_version": ASSIGNMENT_CONFIG_VERSION,
                    "option_value": option_value, "assignment_group": assignment_group,
                    "published": True,
                })
        existing_groups = {
            item["assignment_group"]
            for item in self.table.find(
                entity_type="TFL_ASSIGNMENT_GROUP", config_version=ASSIGNMENT_CONFIG_VERSION
            )
        }
        for group_key, group in TFL_GROUPS.items():
            if group_key not in existing_groups:
                self.table.put({
                    "PK": f"CONFIG#{ASSIGNMENT_CONFIG_VERSION}", "SK": f"GROUP#{group_key}",
                    "entity_type": "TFL_ASSIGNMENT_GROUP", "config_version": ASSIGNMENT_CONFIG_VERSION,
                    "assignment_group": group_key, **group, "published": True,
                })
        for group in self.table.find(entity_type="TFL_ASSIGNMENT_GROUP", config_version=ASSIGNMENT_CONFIG_VERSION):
            if "lead_name" in group:
                group.pop("lead_name", None)
                self.table.put(group)

    def _prepare_primary_request(self) -> None:
        request = self.core.request("REQ-2026-0182")
        if request.get("taskforce_demo_seed_version") == TFL_DEMO_DATA_VERSION:
            return
        submitted_at = days_ago(24)
        request.update({
            "status": "IN_REVIEW",
            "created_at": submitted_at,
            "submitted_at": submitted_at,
            "primary_lob_bu": "Health Solutions",
            "additional_lob_bus": [],
            "complexity_tier": "HIGH",
            "overall_sla_days": 90,
            "overall_due_date": add_business_days(submitted_at, 90),
            "last_activity_at": days_ago(3),
            "holding_point": "Responsible AI (RAI)",
            "holding_since": days_ago(3),
            "meeting_required": False,
            "rejection_alert_threshold": 2,
            "taskforce_demo_seed_version": TFL_DEMO_DATA_VERSION,
        })
        self.apply_auto_assignment(request, request["primary_lob_bu"], request["additional_lob_bus"], audit=False)
        self.table.put(request)
        sla_by_team = {
            "TEAM-RAI": 10, "TEAM-COMP": 12, "TEAM-PRIV": 15, "TEAM-INFO": 15,
            "TEAM-ESG": 10, "TEAM-VSRM": 12, "TEAM-OAGC": 10,
        }
        approval_days = {
            "TEAM-COMP": 6,
            "TEAM-PRIV": 9,
            "TEAM-INFO": 11,
            "TEAM-ESG": 5,
            "TEAM-VSRM": 8,
            "TEAM-OAGC": 7,
        }
        for package in self.core.packages(request["request_id"]):
            team_id = package["team_id"]
            package.update({
                "queue_entered_at": submitted_at,
                "clock_started_at": submitted_at,
                "rejection_count": 0,
                "last_rejection_reason": None,
                "pause_started_at": None,
            })
            if package["role"] == "INFORMED":
                package.update({
                    "status": "ACKNOWLEDGED", "sla_days": 0, "due_date": None,
                    "clock_state": "STOPPED", "decision": "ACKNOWLEDGED",
                    "decided_by": "SYSTEM", "decided_at": add_business_days(submitted_at, 1),
                    "rationale": "Package delivered for visibility; no decision or SLA is required.",
                })
            elif team_id == "TEAM-RAI":
                package.update({
                    "status": "IN_REVIEW", "sla_days": 10,
                    "due_date": add_business_days(now_iso(), -2), "clock_state": "RUNNING",
                    "decision": None, "decided_by": None, "decided_at": None, "rationale": None,
                })
            else:
                sla_days = sla_by_team.get(team_id, 10)
                elapsed_days = approval_days.get(team_id, max(3, sla_days // 2))
                package.update({
                    "status": "DECIDED", "sla_days": sla_days,
                    "due_date": add_business_days(submitted_at, sla_days), "clock_state": "STOPPED",
                    "decision": "APPROVED_CONDITIONS" if team_id in {"TEAM-PRIV", "TEAM-INFO"} else "APPROVED",
                    "decided_by": f"{package['team_name']} reviewer",
                    "decided_at": add_business_days(submitted_at, elapsed_days),
                    "rationale": f"{package['team_name']} completed its accountable review.",
                })
            self.table.put(package)
        for hold in self.core.request_items(request["request_id"], "HOLD#"):
            if hold.get("active"):
                hold.update({"active": False, "ended_at": now_iso(), "ended_by": "SYSTEM", "release_note": "Demo portfolio data refreshed"})
                self.table.put(hold)
        self.core.audit(request["request_id"], "SYSTEM", "TASKFORCE_AUTO_ASSIGNED", request["request_id"], f"{request['assigned_taskforce_group_name']} assigned by {request['taskforce_assignment_rule']} using {request['taskforce_assignment_config_version']}.")
        self._record_assignment_notice(request)

    def _seed_portfolio_requests(self) -> None:
        specs = [
            {
                "request_id": "REQ-2026-0190", "title": "Benefits Knowledge Search",
                "request_type": "AI production", "primary": "Corporate Applications", "additional": [],
                "complexity": "MEDIUM", "risk": "MEDIUM", "age": 9,
                "last_activity_days": 4, "holding_point": "Task Force Lead · scope not locked down",
                "holding_days": 4, "status": "ON_HOLD", "hold_reason": "Scope not locked down",
                "meeting_required": False,
                "packages": [
                    ("TEAM-INFO", "Information Security", "APPROVE", "IN_REVIEW", 15, 7, 0, None),
                    ("TEAM-RAI", "Responsible AI (RAI)", "APPROVE", "NOTIFIED", 20, 20, 0, None),
                    ("TEAM-EA", "Enterprise Architecture", "APPROVE", "IN_REVIEW", 15, 10, 0, None),
                ],
            },
            {
                "request_id": "REQ-2026-0154", "title": "Provider Directory Data Expansion",
                "request_type": "Data use", "primary": "Risk Adjustment", "additional": [],
                "complexity": "LOW", "risk": "MEDIUM", "age": 34,
                "last_activity_days": 7, "holding_point": "OAGC", "holding_days": 7,
                "status": "IN_REVIEW", "meeting_required": True,
                "packages": [
                    ("TEAM-OAGC", "OAGC", "APPROVE", "IN_REVIEW", 15, -3, 2, None),
                    ("TEAM-PRIV", "Privacy", "APPROVE", "DECIDED", 10, 0, 0, 6),
                    ("TEAM-DUE", "Data Use Enablement", "APPROVE", "DECIDED", 10, 0, 0, 8),
                    ("TEAM-EDOM", "EDOM", "INFORMED", "ACKNOWLEDGED", 0, 0, 0, 1),
                ],
            },
            {
                "request_id": "REQ-2026-0169", "title": "Member Outreach Modernization",
                "request_type": "Solution launch", "primary": "Health Solutions",
                "additional": ["CareBridge (under Carelon Health)"],
                "complexity": "MEDIUM", "risk": "HIGH", "age": 19,
                "last_activity_days": 2, "holding_point": "Legal - Technology AI", "holding_days": 2,
                "status": "IN_REVIEW", "meeting_required": True,
                "packages": [
                    ("TEAM-LEGAL", "Legal - Technology AI", "APPROVE", "IN_REVIEW", 12, 5, 0, None),
                    ("TEAM-PRIV", "Privacy", "APPROVE", "CLARIFICATION_REQUESTED", 10, 4, 0, None),
                    ("TEAM-OAGC", "OAGC", "APPROVE", "NOTIFIED", 15, 15, 0, None),
                    ("TEAM-DUE", "Data Use Enablement", "INFORMED", "ACKNOWLEDGED", 0, 0, 0, 1),
                ],
            },
            {
                "request_id": "REQ-2026-0181", "title": "Claims Coding Automation",
                "request_type": "Automation", "primary": "Commercial - Small Group",
                "additional": ["Health Solutions"], "complexity": "HIGH", "risk": "HIGH", "age": 41,
                "last_activity_days": 12, "holding_point": "Submitter", "holding_days": 12,
                "status": "IN_REVIEW", "meeting_required": False,
                "packages": [
                    ("TEAM-RAI", "Responsible AI (RAI)", "APPROVE", "CLARIFICATION_REQUESTED", 15, 6, 0, None),
                    ("TEAM-PRIV", "Privacy", "APPROVE", "DECIDED", 10, 0, 0, 7),
                    ("TEAM-COMP", "Compliance - Technology", "APPROVE", "IN_REVIEW", 12, 4, 0, None),
                    ("TEAM-COMMS", "Corporate Communications", "INFORMED", "ACKNOWLEDGED", 0, 0, 0, 1),
                ],
            },
            {
                "request_id": "REQ-1075", "title": "ClearLedger vendor contract renewal",
                "request_type": "Software Vendor Renewal", "primary": "Government - Medicare",
                "additional": [], "complexity": "LOW", "risk": "LOW", "age": 6,
                "last_activity_days": 1, "holding_point": "InfoSec - Information Security Office",
                "holding_days": 1, "status": "IN_REVIEW", "meeting_required": False,
                "submitter_name": "Marcus Webb", "submitter_title": "Finance Operations Manager, HBO",
                "contract_expiry": "2026-12-15",
                "case_summary": "Straightforward renewal of the existing invoice-to-cost-center matching service.",
                "prior_approvals": [
                    {"label": "Application", "value": "APM-101948", "status": "Existing"},
                    {"label": "Project", "value": "PRJ-90112", "status": "Linked"},
                    {"label": "Enterprise standards", "value": "ESG-1877", "status": "Approved"},
                ],
                "scope_changes": [],
                "scope_unchanged": [
                    "Same features and user population",
                    "Operational finance data only; no member or sensitive data",
                    "No AI and no offshore access",
                    "Existing vendor-hosted deployment",
                ],
                "activation_reasons": {
                    "TEAM-PROC": "Vendor contract renewal requires Procurement review.",
                    "TEAM-INFO": "Production vendor-hosted service requires InfoSec Office review.",
                    "TEAM-COMP": "Vendor-hosted operational service requires Compliance review.",
                },
                "packages": [
                    ("TEAM-PROC", "Procurement", "APPROVE", "DECIDED", 10, 0, 0, 3),
                    ("TEAM-INFO", "InfoSec - Information Security Office", "APPROVE", "IN_REVIEW", 12, 6, 0, None),
                    ("TEAM-COMP", "Compliance - Technology", "APPROVE", "NOTIFIED", 10, 10, 0, None),
                ],
                "answers": [
                    ("SVR-01", "Is functionality changing as part of this renewal?", "No — the same features and users remain in scope."),
                    ("SVR-02", "Does the solution use AI or agentic functionality?", "No."),
                    ("SVR-03", "Does the solution use sensitive or member data?", "No — operational finance data only."),
                    ("SVR-04", "Is offshore access being added or expanded?", "No."),
                ],
                "evidence": [
                    ("EVD-CL-01", "ClearLedger renewal overview.pptx", "Procurement", "VERIFIED", "Renewal scope, term, ownership, and unchanged functionality are documented.", ["TEAM-PROC"]),
                    ("EVD-CL-02", "ClearLedger security attestation.pdf", "Information Security", "VERIFIED", "Existing production security controls remain in force for the renewal.", ["TEAM-INFO"]),
                ],
            },
            {
                "request_id": "REQ-1070", "title": "FlowDesk vendor contract renewal",
                "request_type": "Software Vendor Renewal", "primary": "Commercial - Large Group ASO",
                "additional": [], "complexity": "HIGH", "risk": "HIGH", "age": 11,
                "last_activity_days": 3, "holding_point": "Task Force Lead · scope clarification",
                "holding_days": 3, "status": "ON_HOLD", "hold_reason": "Scope not locked down",
                "meeting_required": True, "submitter_name": "Rachel Torres",
                "contract_expiry": "2026-11-30",
                "case_summary": "Renewal adds vendor AI ticket classification and expands offshore support responsibilities.",
                "prior_approvals": [
                    {"label": "Application", "value": "APM-104276", "status": "Existing"},
                    {"label": "Project", "value": "PRJ-88231", "status": "Linked"},
                    {"label": "Enterprise standards", "value": "ESG-2213", "status": "Approved"},
                ],
                "scope_changes": [
                    "Vendor-hosted supervised-ML ticket classifier added",
                    "Offshore support responsibilities expanded",
                ],
                "scope_unchanged": [
                    "Operational ticket data only; no PHI or member data",
                    "Vendor-hosted deployment and existing user population",
                    "Human reviewers can override every classification",
                    "No agentic AI behavior",
                ],
                "activation_reasons": {
                    "TEAM-PROC": "The vendor contract renewal requires Procurement review.",
                    "TEAM-INFO": "Production vendor-hosted AI functionality requires InfoSec Office review.",
                    "TEAM-COMP": "The vendor-hosted workflow requires Compliance review.",
                    "TEAM-AIPO": "New AI ticket classification activates AI Program Office review.",
                    "TEAM-OAGC": "Expanded offshore support responsibilities activate OAGC review.",
                },
                "packages": [
                    ("TEAM-PROC", "Procurement", "APPROVE", "DECIDED", 10, 0, 0, 4),
                    ("TEAM-INFO", "InfoSec - Information Security Office", "APPROVE", "IN_REVIEW", 15, 8, 0, None),
                    ("TEAM-COMP", "Compliance - Technology", "APPROVE", "DECIDED", 12, 0, 0, 6),
                    ("TEAM-AIPO", "AI Program Office", "APPROVE", "IN_REVIEW", 10, 5, 0, None),
                    ("TEAM-OAGC", "Offshore Advisory and Governance Committee (OAGC)", "APPROVE", "CLARIFICATION_REQUESTED", 10, 6, 0, None),
                ],
                "answers": [
                    ("SVR-01", "What functionality changes in this renewal?", "A supervised-ML ticket classifier is being added."),
                    ("SVR-02", "Can the AI take autonomous action?", "No — it classifies tickets and a human can override the result."),
                    ("SVR-03", "What data is processed?", "Operational ticket data only; no PHI or member data."),
                    ("SVR-04", "Is offshore access changing?", "Yes — support responsibilities are expanding; access boundaries require confirmation."),
                ],
                "clarifications": [
                    ("TEAM-OAGC", "Confirm the offshore support locations, responsibilities, and production-access boundaries.", None),
                ],
                "evidence": [
                    ("EVD-FD-01", "FlowDesk renewal overview.pptx", "Procurement", "VERIFIED", "Renewal scope and the two material changes are documented.", ["TEAM-PROC"]),
                    ("EVD-FD-02", "Ticket classifier model summary.pdf", "AI Program Office", "ATTACHED", "Supervised model behavior, human override, and non-agentic boundaries are described.", ["TEAM-AIPO"]),
                    ("EVD-FD-03", "Offshore operating model.docx", "Offshore", "NEEDS_UPDATE", "Support responsibilities are documented; production-access boundaries remain open.", ["TEAM-OAGC"]),
                ],
            },
            {
                "request_id": "REQ-1042", "title": "TrendScope expansion of data use",
                "request_type": "Expansion of Data Use", "primary": "Enterprise Data Analytics",
                "additional": [], "complexity": "MEDIUM", "risk": "MEDIUM", "age": 5,
                "last_activity_days": 2, "holding_point": "Submitter", "holding_days": 2,
                "status": "IN_REVIEW", "meeting_required": False,
                "submitter_name": "Enterprise Data Analytics",
                "case_summary": "Existing analytics approval expanded to de-identified internal survey responses using proxy identifiers.",
                "prior_approvals": [
                    {"label": "Original approval", "value": "Linked GovHub record", "status": "Approved"},
                    {"label": "Data lineage", "value": "Survey responses → proxy IDs → TrendScope", "status": "Linked"},
                ],
                "scope_changes": [
                    "De-identified internal survey responses added",
                    "Proxy identifiers added for longitudinal analysis",
                ],
                "scope_unchanged": [
                    "Existing internal analytics tool and user population",
                    "No member data or PHI",
                    "No Legal or Privacy trigger",
                ],
                "activation_reasons": {
                    "TEAM-DUE": "The changed data scope activates Data Use Enablement review.",
                    "TEAM-INFO": "Proxy-identifier handling requires InfoSec Office confirmation.",
                    "TEAM-COMP": "Use of internal survey data requires Compliance review.",
                },
                "packages": [
                    ("TEAM-DUE", "Data Use Enablement (DUE)", "APPROVE", "CLARIFICATION_REQUESTED", 10, 7, 0, None),
                    ("TEAM-INFO", "InfoSec - Information Security Office", "APPROVE", "IN_REVIEW", 12, 9, 0, None),
                    ("TEAM-COMP", "Compliance - Technology", "APPROVE", "DECIDED", 10, 0, 0, 3),
                ],
                "answers": [
                    ("EDU-01", "What data use is changing?", "De-identified internal survey responses are being added."),
                    ("EDU-02", "How are responses linked over time?", "Proxy identifiers are used; direct identities are not provided to TrendScope."),
                    ("EDU-03", "Does the expansion include member data or PHI?", "No."),
                    ("EDU-04", "Does the expansion change the solution or hosting?", "No — only the approved data scope changes."),
                ],
                "clarifications": [
                    ("TEAM-DUE", "Confirm the retention period and accountable owner for the proxy-key crosswalk.", None),
                ],
                "evidence": [
                    ("EVD-TS-01", "TrendScope original approval.pdf", "Data Use Enablement", "VERIFIED", "The original internal analytics approval is linked for lineage review.", ["TEAM-DUE"]),
                    ("EVD-TS-02", "Survey de-identification flow.pdf", "Information Security", "ATTACHED", "The proxy-ID flow and separation from direct identifiers are documented.", ["TEAM-DUE", "TEAM-INFO"]),
                ],
            },
        ]
        for spec in specs:
            existing = self.table.get(f"REQUEST#{spec['request_id']}", "META")
            if not existing or existing.get("taskforce_demo_seed_version") != TFL_DEMO_DATA_VERSION:
                self._seed_request(spec)

    def _seed_request(self, spec: dict[str, Any]) -> None:
        for hold in self.core.request_items(spec["request_id"], "HOLD#"):
            if hold.get("active"):
                hold.update({"active": False, "ended_at": now_iso(), "ended_by": "SYSTEM", "release_note": "Demo portfolio data refreshed"})
                self.table.put(hold)
        submitted_at = days_ago(spec["age"])
        complexity = spec["complexity"]
        request = {
            "PK": f"REQUEST#{spec['request_id']}", "SK": "META", "entity_type": "REQUEST",
            "request_id": spec["request_id"], "title": spec["title"], "request_type": spec["request_type"],
            "status": spec["status"], "submitter_user_id": "USER-SUB-001",
            "business_unit": spec["primary"], "primary_lob_bu": spec["primary"],
            "additional_lob_bus": spec["additional"], "complexity_tier": complexity,
            "risk_tier": spec["risk"], "created_at": submitted_at, "submitted_at": submitted_at,
            "overall_sla_days": COMPLEXITY_SLA_DAYS[complexity],
            "overall_due_date": add_business_days(submitted_at, COMPLEXITY_SLA_DAYS[complexity]),
            "version": 1, "final_decision": None, "final_decided_by": None, "final_decided_at": None,
            "last_activity_at": days_ago(spec["last_activity_days"]),
            "holding_point": spec["holding_point"], "holding_since": days_ago(spec["holding_days"]),
            "meeting_required": spec["meeting_required"], "rejection_alert_threshold": 2,
            "taskforce_demo_seed_version": TFL_DEMO_DATA_VERSION,
        }
        request.update({
            key: spec[key]
            for key in (
                "submitter_name", "submitter_title", "contract_expiry", "case_summary",
                "prior_approvals", "scope_changes", "scope_unchanged",
            )
            if key in spec
        })
        self.apply_auto_assignment(request, spec["primary"], spec["additional"], audit=False)
        self.table.put(request)
        package_states = []
        package_ids_by_team: dict[str, str] = {}
        for index, (team_id, team_name, role, status, sla_days, remaining_days, rejection_count, decision_days) in enumerate(spec["packages"], 1):
            informed = role == "INFORMED"
            decided = status == "DECIDED"
            original_status = status
            original_clock = "STOPPED" if informed or decided else "PAUSED_SUBMITTER" if status == "CLARIFICATION_REQUESTED" else "RUNNING"
            if spec["status"] == "ON_HOLD" and not informed and not decided:
                status = "ON_HOLD_TFL"
                clock_state = "PAUSED_REQUEST"
            else:
                clock_state = original_clock
            package_id = f"PKG-{spec['request_id'].split('-')[-1]}-{index:02d}"
            package_ids_by_team[team_id] = package_id
            pause_started_at = days_ago(spec["holding_days"]) if clock_state.startswith("PAUSED") else None
            if informed:
                due_date = None
            elif decided:
                due_date = add_business_days(submitted_at, sla_days)
            else:
                due_date = add_business_days(pause_started_at or now_iso(), remaining_days)
            package = {
                "PK": f"REQUEST#{spec['request_id']}", "SK": f"PACKAGE#{package_id}", "entity_type": "TEAM_PACKAGE",
                "package_id": package_id, "request_id": spec["request_id"], "team_id": team_id,
                "team_name": team_name, "role": role, "status": status, "assignee_user_id": None,
                "activated_by": spec.get("activation_reasons", {}).get(team_id, "Versioned governance criteria"),
                "queue_entered_at": submitted_at,
                "clock_started_at": submitted_at, "sla_days": sla_days,
                "due_date": due_date,
                "clock_state": clock_state, "decision": "APPROVED" if decided else "ACKNOWLEDGED" if informed else None,
                "decided_by": f"{team_name} reviewer" if decided else "SYSTEM" if informed else None,
                "decided_at": add_business_days(submitted_at, decision_days or 1) if decided or informed else None,
                "rationale": f"{team_name} completed its accountable review." if decided else None,
                "rejection_count": rejection_count,
                "last_rejection_reason": "The offshore data-access controls require a narrower operating model." if rejection_count else None,
                "pause_started_at": pause_started_at,
            }
            self.table.put(package)
            if status == "ON_HOLD_TFL":
                package_states.append({"package_id": package_id, "status": original_status, "clock_state": original_clock})
        for index, (code, question, value) in enumerate(spec.get("answers", []), 1):
            self.table.put({
                "PK": f"REQUEST#{spec['request_id']}", "SK": f"ANSWER#DEMO#{index:02d}",
                "entity_type": "ANSWER", "answer_id": f"ANS-{spec['request_id']}-{index:02d}",
                "request_id": spec["request_id"], "question_code": code, "question_text": question,
                "value": value, "source": "Confirmed submission", "relevance_score": 100,
                "confirmed_by": spec.get("submitter_name", "Request owner"), "confirmed_at": submitted_at,
                "taskforce_demo_seed_version": TFL_DEMO_DATA_VERSION,
            })
        for evidence_id, name, category, status, summary, team_ids in spec.get("evidence", []):
            self.table.put({
                "PK": f"REQUEST#{spec['request_id']}", "SK": f"EVIDENCE#{evidence_id}",
                "entity_type": "EVIDENCE", "evidence_id": evidence_id,
                "request_id": spec["request_id"], "name": name, "category": category,
                "status": status, "summary": summary, "required": True, "team_ids": team_ids,
                "taskforce_demo_seed_version": TFL_DEMO_DATA_VERSION,
            })
        for index, (team_id, question, answer) in enumerate(spec.get("clarifications", []), 1):
            clarification_id = f"CLAR-{spec['request_id']}-{index:02d}"
            asked_at = days_ago(min(spec["holding_days"], spec["age"]))
            self.table.put({
                "PK": f"REQUEST#{spec['request_id']}", "SK": f"CLAR#{asked_at}#{clarification_id}",
                "entity_type": "CLARIFICATION", "clarification_id": clarification_id,
                "request_id": spec["request_id"], "package_id": package_ids_by_team[team_id],
                "question": question, "answer_text": answer, "status": "ANSWERED" if answer else "OPEN",
                "asked_at": asked_at, "answered_at": asked_at if answer else None,
                "asked_by": f"{team_id} reviewer", "taskforce_demo_seed_version": TFL_DEMO_DATA_VERSION,
            })
        if spec["status"] == "ON_HOLD":
            hold_id = f"HOLD-DEMO-{spec['request_id']}"
            self.table.put({
                "PK": f"REQUEST#{spec['request_id']}", "SK": f"HOLD#{hold_id}", "entity_type": "HOLD",
                "hold_id": hold_id, "request_id": spec["request_id"], "hold_type": "REQUEST",
                "reason": spec["hold_reason"], "note": "Material scope blocker requires Task Force Lead coordination.",
                "started_at": days_ago(spec["holding_days"]), "started_by": request["assigned_taskforce_lead_user_id"],
                "ended_at": None, "ended_by": None, "release_note": None, "active": True,
                "prior_request_status": "IN_REVIEW", "package_states": package_states,
            })
        self._record_assignment_notice(request)
        self.core.audit(spec["request_id"], "SYSTEM", "TASKFORCE_AUTO_ASSIGNED", spec["request_id"], f"{request['assigned_taskforce_group_name']} assigned by {request['taskforce_assignment_rule']} using {request['taskforce_assignment_config_version']}.")
        self.core.audit(spec["request_id"], "SYSTEM", "REQUEST_DISPATCHED", spec["request_id"], "Governance packages and the Task Force Lead notification were dispatched in parallel.")
        if any(package[6] >= 2 for package in spec["packages"]):
            self._notify(spec["request_id"], request["assigned_taskforce_group_id"], "REPEAT_REJECTION_ALERT", "A team has rejected this request at least twice; Task Force Lead intervention may be needed.")

    def _option(self, value: str) -> dict[str, Any]:
        match = self.table.find(entity_type="LOB_BU_OPTION", config_version=ASSIGNMENT_CONFIG_VERSION, option_value=value, published=True)
        if not match:
            raise ApiError(422, f"LOB/BU option is not configured for assignment: {value}")
        return match[0]

    def resolve_assignment(self, primary: str, additional: list[str]) -> dict[str, Any]:
        if not primary or not primary.strip():
            raise ApiError(422, "Primary LOB/BU is required before submission")
        primary_option = self._option(primary)
        additional_options = [self._option(value) for value in additional]
        all_options = [primary_option, *additional_options]
        if any(option["assignment_group"] == "CARELON" for option in all_options):
            group_key, rule = "CARELON", "RULE_1_CARELON_ANYWHERE"
        elif primary_option["assignment_group"] == "COMMERCIAL_GOVERNMENT":
            group_key, rule = "COMMERCIAL_GOVERNMENT", "RULE_2_PRIMARY"
        elif primary_option["assignment_group"] == "CATCH_ALL":
            group_key, rule = "CATCH_ALL", "RULE_3_PRIMARY_CATCH_ALL"
        else:
            raise ApiError(422, "Primary LOB/BU assignment tag is invalid")
        group = next((item for item in self.table.find(entity_type="TFL_ASSIGNMENT_GROUP", config_version=ASSIGNMENT_CONFIG_VERSION, published=True) if item["assignment_group"] == group_key), None)
        if not group:
            raise ApiError(500, f"Task Force Lead assignment group is not configured: {group_key}")
        return {
            "assignmentGroup": group_key, "groupId": group["group_id"], "groupName": group["group_name"],
            "leadUserId": group["lead_user_id"], "leadName": self._lead_name(group["lead_user_id"]),
            "rule": rule, "configVersion": ASSIGNMENT_CONFIG_VERSION,
        }

    def apply_auto_assignment(self, request: dict[str, Any], primary: str, additional: list[str], audit: bool = True) -> dict[str, Any]:
        if request.get("taskforce_assigned_at") and request.get("status") not in {"DRAFT", "INTAKE"}:
            return {
                "assignmentGroup": request.get("assigned_taskforce_group_key", "FROZEN"),
                "groupId": request["assigned_taskforce_group_id"],
                "groupName": request["assigned_taskforce_group_name"],
                "leadUserId": request["assigned_taskforce_lead_user_id"],
                "leadName": self._lead_name(request["assigned_taskforce_lead_user_id"]),
                "rule": request["taskforce_assignment_rule"],
                "configVersion": request["taskforce_assignment_config_version"],
            }
        assignment = self.resolve_assignment(primary, additional)
        assigned_at = now_iso()
        request.update({
            "assigned_taskforce_group_id": assignment["groupId"],
            "assigned_taskforce_group_name": assignment["groupName"],
            "assigned_taskforce_group_key": assignment["assignmentGroup"],
            "assigned_taskforce_lead_user_id": assignment["leadUserId"],
            "assigned_taskforce_lead_name": assignment["leadName"],
            "taskforce_assignment_rule": assignment["rule"],
            "taskforce_assignment_config_version": assignment["configVersion"],
            "taskforce_assigned_at": assigned_at,
        })
        if audit and request.get("request_id"):
            self.table.put(request)
            self.core.audit(request["request_id"], "SYSTEM", "TASKFORCE_AUTO_ASSIGNED", request["request_id"], f"{assignment['groupName']} assigned by {assignment['rule']} using {assignment['configVersion']}.")
            self._record_assignment_notice(request)
        return assignment

    def _record_assignment_notice(self, request: dict[str, Any]) -> None:
        existing = [item for item in self.core.request_items(request["request_id"], "NOTIFICATION#") if item.get("notification_type") == "TASKFORCE_ASSIGNED"]
        if not existing:
            self._notify(request["request_id"], request["assigned_taskforce_group_id"], "TASKFORCE_ASSIGNED", f"{request['title']} was assigned in parallel with governance dispatch; no triage action is required.")

    def _notify(self, request_id: str, recipient: str, notification_type: str, message: str) -> dict[str, Any]:
        notification_id = f"NTF-{uuid.uuid4()}"
        timestamp = now_iso()
        item = {
            "PK": f"REQUEST#{request_id}", "SK": f"NOTIFICATION#{timestamp}#{notification_id}",
            "entity_type": "NOTIFICATION", "notification_id": notification_id,
            "request_id": request_id, "recipient": recipient, "notification_type": notification_type,
            "channel": "IN_APP_AND_LINK_EMAIL", "message": message, "sent_at": timestamp,
        }
        self.table.put(item)
        return item

    def _require_access(self, user: dict[str, Any], request_id: str) -> dict[str, Any]:
        # Operational mutations remain exclusively inside the assigned Task
        # Force Lead persona and portfolio boundary.
        self.core.require_role(user, "taskforce-lead")
        request = self.core.request(request_id)
        if request.get("assigned_taskforce_lead_user_id") != user["user_id"]:
            raise ApiError(403, "This request is assigned to another Task Force Lead group")
        return request

    def _require_view_access(self, user: dict[str, Any], request_id: str) -> dict[str, Any]:
        # Read-only Domain Leads (TFL-04) see exactly what the lead they mirror
        # sees. Note this is the VIEW gate -- _require_access above is the write
        # gate and still admits taskforce-lead only, which is what makes every
        # hold/release/cancel/transfer/intervene 403 for a Domain Lead without
        # each one needing its own check.
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        request = self.core.request(request_id)
        scoped_to = self.core.effective_lead_user_id(user)
        if request.get("assigned_taskforce_lead_user_id") != scoped_to:
            raise ApiError(403, "This request is assigned to another Task Force Lead group")
        return request

    def configuration(self, user: dict[str, Any]) -> dict[str, Any]:
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        configured = self.table.get("CONFIG#TASKFORCE", "UI") or {}
        return {
            "holdReasons": configured.get("hold_reasons", HOLD_REASONS),
            "cancellationReasons": configured.get("cancellation_reasons", CANCELLATION_REASONS),
            "meetingTypes": configured.get("meeting_types", ["Governance Task Force Deep Dive"]),
            "complexitySlas": configured.get("complexity_slas", COMPLEXITY_SLA_DAYS),
            "terminology": configured.get("terminology", {
                "request_clock": "Request-level clock",
                "team_clock": "Team clock",
                "submitter_time": "Time with submitter",
                "governance_time": "Time with governance team",
                "taskforce_time": "Time with Task Force Lead",
                "waiting_reviewer": "Waiting on the submitter",
                "waiting_submitter": "Action needed from you",
                "held": "On hold with the Task Force Lead",
            }),
            "leads": self.leads(user),
            # The UI already honours this everywhere (every action button in
            # frontend/src/task-admin/TaskForceWorkspace.jsx is
            # disabled={readOnly}, plus a "Read only" badge) -- it just never
            # had a role that set it true. It is a UI affordance, not the
            # enforcement: the server refuses the writes regardless.
            "readOnly": user["role"] == "domain-lead",
        }

    def leads(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        groups = self.table.find(
            entity_type="TFL_ASSIGNMENT_GROUP",
            config_version=ASSIGNMENT_CONFIG_VERSION,
            published=True,
        )
        return sorted([
            {
                "groupId": group["group_id"], "groupName": group["group_name"],
                "leadUserId": group["lead_user_id"], "leadName": self._lead_name(group["lead_user_id"]),
            }
            for group in groups
        ], key=lambda group: group["leadName"])

    def active_hold(self, request_id: str) -> dict[str, Any] | None:
        return next((item for item in self.core.request_items(request_id, "HOLD#") if item.get("active")), None)

    def _clock(self, package: dict[str, Any]) -> dict[str, Any]:
        if package["role"] == "INFORMED" or not package.get("due_date"):
            return {"state": "NO_CLOCK", "label": "No clock", "totalDays": None, "elapsedDays": None, "remainingDays": None, "dueAt": None, "overdue": False}
        clock_state = package.get("clock_state", "RUNNING")
        total = int(package.get("sla_days") or 1)
        effective_now = datetime.now(UTC)
        if clock_state == "STOPPED" and package.get("decided_at"):
            elapsed = max(0, business_days_between(package.get("clock_started_at", package["queue_entered_at"]), package["decided_at"]))
            remaining = total - elapsed
        else:
            if clock_state.startswith("PAUSED") and package.get("pause_started_at"):
                effective_now = parse_iso(package["pause_started_at"])
            remaining = business_days_between(effective_now, package["due_date"])
            elapsed = max(0, total - remaining)
        if clock_state == "STOPPED":
            label = f"Closed in {elapsed} business day{'s' if elapsed != 1 else ''}"
        elif clock_state.startswith("PAUSED"):
            label = f"Paused · {elapsed} days used · {max(0, remaining)} left"
        elif remaining < 0:
            label = f"Overdue by {abs(remaining)} business day{'s' if abs(remaining) != 1 else ''}"
        elif remaining == 0:
            label = "Due today"
        else:
            label = f"{remaining} business days left"
        return {"state": clock_state, "label": label, "totalDays": total, "elapsedDays": elapsed, "remainingDays": remaining, "dueAt": package["due_date"], "overdue": remaining < 0 and clock_state == "RUNNING"}

    def _overall_clock(self, request: dict[str, Any]) -> dict[str, Any]:
        total = int(request.get("overall_sla_days") or COMPLEXITY_SLA_DAYS.get(request.get("complexity_tier", "MEDIUM"), 60))
        effective_now = datetime.now(UTC)
        if request["status"] == "ON_HOLD" and request.get("holding_since"):
            effective_now = parse_iso(request["holding_since"])
        remaining = business_days_between(effective_now, request["overall_due_date"])
        elapsed = max(0, total - remaining)
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            state = "STOPPED"
        elif request["status"] == "ON_HOLD":
            state = "REQUEST_ON_HOLD"
        else:
            state = "RUNNING"
        label = f"Overdue by {abs(remaining)} business days" if remaining < 0 else "Due today" if remaining == 0 else f"{remaining} business days left"
        return {"state": state, "label": label, "totalDays": total, "elapsedDays": elapsed, "remainingDays": remaining, "dueAt": request["overall_due_date"], "overdue": remaining < 0 and state == "RUNNING"}

    @staticmethod
    def _team_status(package: dict[str, Any]) -> str:
        if package["role"] == "INFORMED":
            return "Informed"
        if package["status"] == "NOTIFIED":
            return "Not started"
        if package["status"] == "IN_REVIEW":
            return "In review"
        if package["status"] == "CLARIFICATION_REQUESTED":
            return "Waiting on submitter"
        if package["status"] == "REMEDIATION_REQUIRED":
            return "Waiting on submitter"
        if package["status"] == "ON_HOLD_TFL":
            return "On hold with the Task Force Lead"
        if package["status"] == "DECIDED":
            return "Rejected" if package.get("decision") == "REJECTED" else "Approved"
        if package["status"] == "CANCELLED":
            return "Cancelled"
        return package["status"].replace("_", " ").title()

    def _meeting(self, request_id: str) -> dict[str, Any] | None:
        meetings = sorted(self.core.request_items(request_id, "MEETING#"), key=lambda item: item["created_at"], reverse=True)
        if not meetings:
            return None
        item = meetings[0]
        return {"meetingId": item["meeting_id"], "required": True, "scheduledAt": item["scheduled_at"], "date": item["scheduled_at"], "type": item["meeting_type"], "status": item["status"], "outcomeSummary": item.get("outcome_summary"), "attachmentName": item.get("attachment_name")}

    def portfolio_item(self, request: dict[str, Any]) -> dict[str, Any]:
        packages = self.core.packages(request["request_id"])
        teams = []
        nearest = None
        repeat_teams = []
        for package in packages:
            clock = self._clock(package)
            if package["role"] == "APPROVE" and package["status"] != "DECIDED" and clock["remainingDays"] is not None:
                nearest = clock["remainingDays"] if nearest is None else min(nearest, clock["remainingDays"])
            if int(package.get("rejection_count", 0)) >= int(request.get("rejection_alert_threshold", 2)):
                repeat_teams.append({"team": package["team_name"], "count": package["rejection_count"], "reason": package.get("last_rejection_reason")})
            teams.append({
                "id": package["team_id"], "name": package["team_name"],
                "role": "Informed" if package["role"] == "INFORMED" else "Approver",
                "status": self._team_status(package), "clock": clock["label"], "clockDetail": clock,
                "rejectionCount": int(package.get("rejection_count", 0)),
            })
        submitted = parse_iso(request["submitted_at"])
        last_activity = parse_iso(request.get("last_activity_at", request["submitted_at"]))
        holding_since = parse_iso(request.get("holding_since", request.get("last_activity_at", request["submitted_at"])))
        inactive_days = max(0, (datetime.now(UTC).date() - last_activity.date()).days)
        hold = self.active_hold(request["request_id"])
        flags = []
        if any(team["clockDetail"]["overdue"] for team in teams):
            flags.append("overdue")
        if hold:
            flags.append("held")
        if repeat_teams:
            flags.append("repeat")
        if inactive_days >= 7:
            flags.append("inactive")
        meeting = self._meeting(request["request_id"])
        if request.get("meeting_required") and not meeting:
            meeting = {"required": True, "date": "Not scheduled", "scheduledAt": None, "type": "Governance Task Force Deep Dive", "status": "NEEDS_SCHEDULING", "outcomeSummary": None}
        audit = sorted(self.core.request_items(request["request_id"], "AUDIT#"), key=lambda item: item["timestamp"], reverse=True)[:12]
        status_label = {"IN_REVIEW": "In review", "ON_HOLD": "On hold", "DECIDED": "Decided", "CLOSED": "Closed complete", "CLOSED_INCOMPLETE": "Closed incomplete"}.get(request["status"], request["status"].replace("_", " ").title())
        primary = request.get("primary_lob_bu", request.get("business_unit", "Unassigned"))
        return {
            "id": request["request_id"], "title": request["title"], "requestType": request["request_type"],
            "lob": primary, "bu": primary, "primaryLobBu": primary,
            "additionalLobBus": request.get("additional_lob_bus", []),
            "lead": self._lead_name(request.get("assigned_taskforce_lead_user_id")),
            "leadUserId": request.get("assigned_taskforce_lead_user_id"),
            "leadGroupId": request.get("assigned_taskforce_group_id"),
            "leadGroupName": request.get("assigned_taskforce_group_name"),
            "assignmentRule": request.get("taskforce_assignment_rule"),
            "assignmentConfigVersion": request.get("taskforce_assignment_config_version"),
            "age": max(0, (datetime.now(UTC).date() - submitted.date()).days),
            "inactive": inactive_days,
            "daysDue": nearest if nearest is not None else self._overall_clock(request)["remainingDays"],
            "status": status_label,
            "holding": {"label": request.get("holding_point", "Governance review"), "duration": f"{max(0, (datetime.now(UTC).date() - holding_since.date()).days)} days", "type": "lead" if hold or "Task Force Lead" in request.get("holding_point", "") else "team"},
            "flags": flags, "meeting": meeting, "teams": teams,
            "overallClock": self._overall_clock(request), "riskTier": request.get("risk_tier"),
            "complexity": request.get("complexity_tier"), "repeatRejections": repeat_teams,
            "history": [{"event": event["detail"], "actor": event["actor_user_id"], "time": event["timestamp"], "action": event["action"]} for event in audit],
            "hold": hold,
        }

    def request_detail(self, user: dict[str, Any], request_id: str) -> dict[str, Any]:
        request = self._require_view_access(user, request_id)
        item = self.portfolio_item(request)
        packages = {package["team_id"]: package for package in self.core.packages(request_id)}
        team_answers = self.core.request_items(request_id, "TEAM_ANSWER#")
        request_answers = self.core.request_items(request_id, "ANSWER#")
        evidence_items = self.core.request_items(request_id, "EVIDENCE#")
        clarifications = self.core.request_items(request_id, "CLAR#")
        answers_by_team: dict[str, list[dict[str, Any]]] = {}
        for answer in team_answers:
            answers_by_team.setdefault(answer["team_id"], []).append({
                "code": answer.get("question_code"),
                "question": answer.get("question_text"),
                "answer": answer.get("value"),
                "source": answer.get("source"),
                "relevanceScore": answer.get("relevance_score"),
            })
        shared_answers = [{
            "code": answer.get("question_code"),
            "question": answer.get("question_text"),
            "answer": answer.get("value"),
            "source": answer.get("source"),
            "relevanceScore": answer.get("relevance_score"),
        } for answer in request_answers]
        clarifications_by_package: dict[str, list[dict[str, Any]]] = {}
        for clarification in clarifications:
            clarifications_by_package.setdefault(clarification["package_id"], []).append({
                "id": clarification["clarification_id"],
                "question": clarification["question"],
                "answer": clarification.get("answer_text"),
                "status": clarification["status"],
                "askedAt": clarification["asked_at"],
                "answeredAt": clarification.get("answered_at"),
            })

        def evidence_for_team(team: dict[str, Any], package: dict[str, Any]) -> list[dict[str, Any]]:
            team_aliases = {
                "TEAM-RAI": {"responsible ai", "rai"},
                "TEAM-INFO": {"information security", "infosec", "security"},
                "TEAM-VSRM": {"vendor security", "vsrm"},
                "TEAM-EA": {"enterprise architecture", "architecture"},
                "TEAM-PRIV": {"privacy"},
                "TEAM-COMP": {"compliance"},
                "TEAM-OAGC": {"oagc", "offshore"},
            }
            aliases = {team["name"].lower(), *team_aliases.get(team["id"], set())}
            matches = []
            for evidence in evidence_items:
                explicit_team_ids = {
                    str(value)
                    for value in [evidence.get("team_id"), *(evidence.get("team_ids") or [])]
                    if value
                }
                explicit_package_ids = {
                    str(value)
                    for value in [evidence.get("package_id"), *(evidence.get("package_ids") or [])]
                    if value
                }
                category = str(evidence.get("category", "")).lower()
                explicitly_attached = team["id"] in explicit_team_ids or package["package_id"] in explicit_package_ids
                category_attached = not explicit_team_ids and not explicit_package_ids and any(alias in category or category in alias for alias in aliases if category)
                if not explicitly_attached and not category_attached:
                    continue
                matches.append({
                    "id": evidence.get("evidence_id", evidence.get("SK")),
                    "name": evidence.get("name", "Supporting evidence"),
                    "category": evidence.get("category", "Evidence"),
                    "status": evidence.get("status", "ATTACHED").replace("_", " ").title(),
                    "summary": evidence.get("summary", "No evidence summary is available."),
                    "required": bool(evidence.get("required")),
                })
            return sorted(matches, key=lambda evidence: (evidence["category"], evidence["name"]))

        detailed_teams = []
        for team in item["teams"]:
            package = packages[team["id"]]
            detailed_teams.append({
                **team,
                "packageId": package["package_id"],
                "activationReason": package.get("activated_by"),
                "queueEnteredAt": package.get("queue_entered_at"),
                "clockStartedAt": package.get("clock_started_at", package.get("queue_entered_at")),
                "dueAt": package.get("due_date"),
                "decision": package.get("decision"),
                "decisionRationale": package.get("rationale"),
                "decidedAt": package.get("decided_at"),
                "lastRejectionReason": package.get("last_rejection_reason"),
                "questions": sorted(answers_by_team.get(team["id"]) or shared_answers, key=lambda answer: answer.get("code") or ""),
                "evidence": evidence_for_team(team, package),
                "clarifications": sorted(clarifications_by_package.get(package["package_id"], []), key=lambda clarification: clarification["askedAt"], reverse=True),
            })

        if item["hold"]:
            current_attribution = {
                "reportLabel": "Time with Task Force Lead",
                "holder": item["lead"],
                "holders": [item["lead"]],
                "since": item["hold"]["started_at"],
                "reason": item["hold"]["reason"],
            }
        else:
            waiting = next((team for team in detailed_teams if team["status"] == "Waiting on submitter"), None)
            if waiting:
                current_attribution = {
                    "reportLabel": "Time with submitter",
                    "holder": "Submitter",
                    "holders": ["Submitter"],
                    "since": next((clarification["askedAt"] for clarification in waiting["clarifications"] if clarification["status"] == "OPEN"), request.get("holding_since")),
                    "reason": f"Waiting for an answer requested by {waiting['name']}",
                }
            else:
                active = [team for team in detailed_teams if team["status"] in {"In review", "Not started"}]
                holders = [team["name"] for team in active] or [request.get("holding_point", "Governance review")]
                current_attribution = {
                    "reportLabel": "Time with governance team",
                    "holder": ", ".join(holders),
                    "holders": holders,
                    "since": request.get("holding_since", request.get("last_activity_at")),
                    "reason": "Parallel governance review" if len(active) > 1 else active[0]["status"] if active else item["status"],
                }

        return {
            **item,
            "submittedAt": request["submitted_at"],
            "businessUnit": request.get("business_unit"),
            "caseContext": {
                "summary": request.get("case_summary"),
                "submitter": request.get("submitter_name"),
                "submitterTitle": request.get("submitter_title"),
                "contractExpiry": request.get("contract_expiry"),
                "references": request.get("prior_approvals", []),
                "changed": request.get("scope_changes", []),
                "unchanged": request.get("scope_unchanged", []),
            } if any(request.get(key) for key in (
                "case_summary", "submitter_name", "contract_expiry", "prior_approvals",
                "scope_changes", "scope_unchanged",
            )) else None,
            "currentAttribution": current_attribution,
            "teams": detailed_teams,
            "teamSummary": {
                "total": len(detailed_teams),
                "approved": sum(1 for team in detailed_teams if team["status"] == "Approved"),
                "approvedTeams": [team["name"] for team in detailed_teams if team["status"] == "Approved"],
                "inReview": sum(1 for team in detailed_teams if team["status"] in {"In review", "Not started"}),
                "waiting": sum(1 for team in detailed_teams if team["status"] == "Waiting on submitter"),
                "informed": sum(1 for team in detailed_teams if team["role"] == "Informed"),
            },
        }

    def portfolio(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        requests = [item for item in self.table.find(entity_type="REQUEST") if item["status"] not in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}]
        scoped_to = self.core.effective_lead_user_id(user)
        requests = [item for item in requests if item.get("assigned_taskforce_lead_user_id") == scoped_to]
        return sorted([self.portfolio_item(item) for item in requests], key=lambda item: item["daysDue"])

    def reports(self, user: dict[str, Any]) -> dict[str, Any]:
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        scoped_to = self.core.effective_lead_user_id(user)
        assigned_requests = self.table.find(entity_type="REQUEST")
        assigned_requests = [item for item in assigned_requests if item.get("assigned_taskforce_lead_user_id") == scoped_to]
        active_items = [self.portfolio_item(item) for item in assigned_requests if item["status"] not in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}]
        by_type: dict[str, int] = {}
        by_risk: dict[str, int] = {}
        by_month: dict[str, int] = {}
        by_team: dict[str, dict[str, Any]] = {}
        age_buckets = {"0-15 days": 0, "16-30 days": 0, "31-60 days": 0, "61+ days": 0}
        open_tasks = 0
        for request in assigned_requests:
            by_type[request["request_type"]] = by_type.get(request["request_type"], 0) + 1
            by_risk[request.get("risk_tier", "UNSET")] = by_risk.get(request.get("risk_tier", "UNSET"), 0) + 1
            month = parse_iso(request["submitted_at"]).strftime("%Y-%m")
            by_month[month] = by_month.get(month, 0) + 1
        for item in active_items:
            if item["age"] <= 15:
                age_buckets["0-15 days"] += 1
            elif item["age"] <= 30:
                age_buckets["16-30 days"] += 1
            elif item["age"] <= 60:
                age_buckets["31-60 days"] += 1
            else:
                age_buckets["61+ days"] += 1
            for team in item["teams"]:
                current = by_team.setdefault(team["name"], {"team": team["name"], "routes": 0, "openTasks": 0, "overdue": 0, "informed": 0, "elapsedDays": 0, "allowedDays": 0, "paused": 0})
                current["routes"] += 1
                if team["role"] == "Informed":
                    current["informed"] += 1
                else:
                    current["elapsedDays"] += team["clockDetail"].get("elapsedDays") or 0
                    current["allowedDays"] += team["clockDetail"].get("totalDays") or 0
                    if str(team["clockDetail"].get("state", "")).startswith("PAUSED"):
                        current["paused"] += 1
                    if team["status"] not in {"Approved", "Rejected", "Cancelled"}:
                        current["openTasks"] += 1
                        open_tasks += 1
                if team["clockDetail"]["overdue"]:
                    current["overdue"] += 1
        return {
            "generatedAt": now_iso(),
            "activeRequests": len(active_items),
            "openTeamTasks": open_tasks,
            "heldRequests": sum(1 for item in active_items if "held" in item["flags"]),
            "overdueRequests": sum(1 for item in active_items if "overdue" in item["flags"]),
            "byRequestType": [{"label": label, "count": count} for label, count in sorted(by_type.items())],
            "byRiskTier": [{"label": label, "count": count} for label, count in sorted(by_risk.items())],
            "byMonth": [{"month": month, "count": count} for month, count in sorted(by_month.items())],
            "aging": [{"label": label, "count": count} for label, count in age_buckets.items()],
            "teams": sorted(by_team.values(), key=lambda item: (-item["openTasks"], -item["overdue"], item["team"])),
        }

    def notifications(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.core.require_role(user, "taskforce-lead", "domain-lead")
        scoped_to = self.core.effective_lead_user_id(user)
        requests = self.table.find(entity_type="REQUEST")
        requests = [item for item in requests if item.get("assigned_taskforce_lead_user_id") == scoped_to]
        results = []
        for request in requests:
            group_id = request.get("assigned_taskforce_group_id")
            for notice in self.core.request_items(request["request_id"], "NOTIFICATION#"):
                # `scoped_to`, not user_id: a Domain Lead reads the notices
                # addressed to the lead they mirror -- their own id never
                # appears as a recipient anywhere.
                if notice.get("recipient") not in {group_id, scoped_to}:
                    continue
                results.append({
                    "notificationId": notice["notification_id"], "requestId": request["request_id"],
                    "title": request["title"], "type": notice["notification_type"],
                    "message": notice["message"], "sentAt": notice["sent_at"],
                })
        return sorted(results, key=lambda item: item["sentAt"], reverse=True)

    def transfer(self, user: dict[str, Any], request_id: str, group_id: str, reason: str) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        target = next((group for group in self.table.find(
            entity_type="TFL_ASSIGNMENT_GROUP",
            config_version=ASSIGNMENT_CONFIG_VERSION,
            published=True,
        ) if group["group_id"] == group_id), None)
        if not target:
            raise ApiError(422, "Target Task Force Lead group is not configured")
        prior_name = self._lead_name(request.get("assigned_taskforce_lead_user_id"))
        target_name = self._lead_name(target["lead_user_id"])
        prior_group = request.get("assigned_taskforce_group_id")
        if prior_group == target["group_id"]:
            raise ApiError(409, "Request is already assigned to that Task Force Lead group")
        request.update({
            "assigned_taskforce_group_id": target["group_id"], "assigned_taskforce_group_name": target["group_name"],
            "assigned_taskforce_group_key": target["assignment_group"],
            "assigned_taskforce_lead_user_id": target["lead_user_id"], "assigned_taskforce_lead_name": target_name,
            "taskforce_transferred_at": now_iso(), "taskforce_transfer_reason": reason,
            "last_activity_at": now_iso(),
        })
        self.table.put(request)
        self.core.audit(request_id, user["user_id"], "TASKFORCE_TRANSFERRED", request_id, f"Task Force Lead transferred from {prior_name} to {target_name}. Reason: {reason}")
        self._notify(request_id, target["group_id"], "TASKFORCE_TRANSFERRED", f"{request['title']} was transferred to {target['group_name']}. Reason: {reason}")
        return self.portfolio_item(request)

    def hold(self, user: dict[str, Any], request_id: str, reason: str, note: str) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        if reason not in self.configuration(user)["holdReasons"]:
            raise ApiError(422, "Hold reason is not in the configured material-blocker list")
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot be placed on hold")
        if self.active_hold(request_id):
            raise ApiError(409, "Request is already on hold")
        started_at = now_iso()
        hold_id = f"HOLD-{uuid.uuid4()}"
        package_states = []
        with self.table.transaction():
            for package in self.core.packages(request_id):
                if package["role"] == "APPROVE" and package["status"] not in {"DECIDED", "CANCELLED"}:
                    package_states.append({"package_id": package["package_id"], "status": package["status"], "clock_state": package["clock_state"]})
                    package.update({"status": "ON_HOLD_TFL", "clock_state": "PAUSED_REQUEST", "pause_started_at": started_at})
                    self.table.put(package)
            self.table.put({
                "PK": f"REQUEST#{request_id}", "SK": f"HOLD#{hold_id}", "entity_type": "HOLD",
                "hold_id": hold_id, "request_id": request_id, "hold_type": "REQUEST", "reason": reason,
                "note": note, "started_at": started_at, "started_by": user["user_id"], "ended_at": None,
                "ended_by": None, "release_note": None, "active": True,
                "prior_request_status": request["status"], "package_states": package_states,
            })
            request.update({
                "status": "ON_HOLD", "holding_point": f"Task Force Lead · {reason.lower()}",
                "holding_since": started_at, "last_activity_at": started_at,
            })
            self.table.put(request)
            self.core.audit(request_id, user["user_id"], "REQUEST_HOLD_STARTED", hold_id, f"Request placed on hold: {reason}. Every unfinished decision-team clock paused.")
            self._notify(request_id, "REQUEST_PARTIES", "REQUEST_ON_HOLD", f"{request['title']} is on hold: {reason}.")
        return self.portfolio_item(request)

    def release(self, user: dict[str, Any], request_id: str, note: str) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        hold = self.active_hold(request_id)
        if not hold:
            raise ApiError(409, "Request does not have an active Task Force Lead hold")
        ended_at = now_iso()
        paused_days = business_days_between(hold["started_at"], ended_at)
        prior = {entry["package_id"]: entry for entry in hold.get("package_states", [])}
        with self.table.transaction():
            for package in self.core.packages(request_id):
                if package["package_id"] in prior:
                    state = prior[package["package_id"]]
                    package.update({"status": state["status"], "clock_state": state["clock_state"], "pause_started_at": None})
                    if package.get("due_date") and paused_days:
                        package["due_date"] = add_business_days(package["due_date"], paused_days)
                    self.table.put(package)
            hold.update({"active": False, "ended_at": ended_at, "ended_by": user["user_id"], "release_note": note, "paused_business_days": paused_days})
            self.table.put(hold)
            active_team = next((package["team_name"] for package in self.core.packages(request_id) if package["role"] == "APPROVE" and package["status"] not in {"DECIDED", "CANCELLED"}), "Governance review")
            request.update({
                "status": hold.get("prior_request_status", "IN_REVIEW"),
                "holding_point": active_team,
                "holding_since": ended_at,
                "last_activity_at": ended_at,
                "overall_due_date": add_business_days(request["overall_due_date"], paused_days) if paused_days else request["overall_due_date"],
            })
            self.table.put(request)
            self.core.audit(request_id, user["user_id"], "REQUEST_HOLD_RELEASED", hold["hold_id"], f"Request-level hold released after {paused_days} business days; unfinished team due dates moved by the same amount.")
            self._notify(request_id, "REQUEST_PARTIES", "REQUEST_RESUMED", f"{request['title']} resumed. Team clocks continue with their remaining balances.")
        return self.portfolio_item(request)

    def cancel(self, user: dict[str, Any], request_id: str, reason: str, note: str) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        if reason not in self.configuration(user)["cancellationReasons"]:
            raise ApiError(422, "Cancellation reason is not in the canonical list")
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Request is already closed")
        timestamp = now_iso()
        with self.table.transaction():
            hold = self.active_hold(request_id)
            if hold:
                hold.update({"active": False, "ended_at": timestamp, "ended_by": user["user_id"], "release_note": "Request cancelled while held"})
                self.table.put(hold)
            for package in self.core.packages(request_id):
                if package["role"] == "APPROVE" and package["status"] != "DECIDED":
                    package.update({"status": "CANCELLED", "clock_state": "STOPPED", "pause_started_at": None})
                    self.table.put(package)
            request.update({
                "status": "CLOSED_INCOMPLETE", "closure_type": "CLOSED_INCOMPLETE", "closure_reason": reason,
                "closure_note": note, "closed_by": user["user_id"], "closed_at": timestamp,
                "holding_point": "Closed by Task Force Lead", "holding_since": timestamp, "last_activity_at": timestamp,
            })
            self.table.put(request)
            self.core.audit(request_id, user["user_id"], "REQUEST_CANCELLED_BY_TASKFORCE", request_id, f"Request closed incomplete: {reason}. {note}")
            self._notify(request_id, "REQUEST_PARTIES", "REQUEST_CANCELLED", f"{request['title']} was cancelled by the Task Force Lead. Reason: {reason}.")
        return self.portfolio_item(request)

    def meeting(self, user: dict[str, Any], request_id: str, scheduled_at: str, meeting_type: str, summary: str | None, attachment_name: str | None) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot schedule a review meeting")
        current = sorted(self.core.request_items(request_id, "MEETING#"), key=lambda item: item["created_at"], reverse=True)
        timestamp = now_iso()
        if current:
            item = current[0]
            action = "REVIEW_MEETING_UPDATED"
        else:
            meeting_id = f"MTG-{uuid.uuid4()}"
            item = {
                "PK": f"REQUEST#{request_id}", "SK": f"MEETING#{meeting_id}", "entity_type": "REVIEW_MEETING",
                "meeting_id": meeting_id, "request_id": request_id, "created_at": timestamp, "created_by": user["user_id"],
            }
            action = "REVIEW_MEETING_SCHEDULED"
        teams = [package["team_name"] for package in self.core.packages(request_id) if package["role"] == "APPROVE"]
        item.update({
            "scheduled_at": scheduled_at, "meeting_type": meeting_type, "attendee_teams": teams,
            "outcome_summary": summary or None, "attachment_name": attachment_name or None,
            "status": "OUTCOME_RECORDED" if summary or attachment_name else "SCHEDULED",
            "updated_at": timestamp, "updated_by": user["user_id"],
        })
        self.table.put(item)
        request.update({
            "meeting_required": True,
            "holding_point": "Governance review" if item["status"] == "OUTCOME_RECORDED" else "Task Force Lead scheduling",
            "holding_since": timestamp, "last_activity_at": timestamp,
        })
        self.table.put(request)
        self.core.audit(request_id, user["user_id"], action, item["meeting_id"], f"{meeting_type} set for {scheduled_at}. Outcome status: {item['status']}.")
        self._notify(request_id, "ACTIVATED_REVIEWERS", action, f"{meeting_type} for {request['title']} is scheduled for {scheduled_at}.")
        return self.portfolio_item(request)

    def intervene(self, user: dict[str, Any], request_id: str, intervention_type: str, team: str | None, message: str) -> dict[str, Any]:
        request = self._require_access(user, request_id)
        allowed = {"NUDGE", "MESSAGE", "STATUS_REQUEST", "ESCALATE", "COMMENT"}
        if intervention_type not in allowed:
            raise ApiError(422, "Unsupported intervention type")
        package = None
        if team:
            package = next((item for item in self.core.packages(request_id) if item["team_id"] == team or item["team_name"] == team), None)
            if not package:
                raise ApiError(422, "Governance team is not activated on this request")
        if intervention_type == "ESCALATE":
            if not package or not self._clock(package)["overdue"]:
                raise ApiError(409, "Only an overdue team review can be escalated")
        timestamp = now_iso()
        request.update({"last_activity_at": timestamp})
        self.table.put(request)
        target = package["team_name"] if package else "request followers"
        self.core.audit(request_id, user["user_id"], f"TASKFORCE_{intervention_type}", package["package_id"] if package else request_id, f"{target}: {message}")
        if intervention_type != "COMMENT":
            recipient = f"{package['team_id']}:MANAGER" if intervention_type == "ESCALATE" else package["team_id"] if package else "REQUEST_PARTIES"
            self._notify(request_id, recipient, f"TASKFORCE_{intervention_type}", message)
        return self.portfolio_item(request)

    def assistant(self, user: dict[str, Any], message: str, *, generic: bool = True) -> str | None:
        items = self.portfolio(user)
        normalized = message.lower()
        overdue = [item for item in items if "overdue" in item["flags"]]
        repeats = [item for item in items if "repeat" in item["flags"]]
        meetings = [item for item in items if item["meeting"] and item["meeting"]["status"] == "NEEDS_SCHEDULING"]
        if re.search(r"\b(what(?:'s| is) your name|who are you|your name)\b", normalized):
            return "I’m GovAI, your role-scoped governance assistant. In this session I can discuss only the requests assigned to your Task Force Lead portfolio."
        if re.search(r"\b(who am i|my name|which user)\b", normalized):
            return f"You’re signed in as {user['display_name']} with the Task Force Lead role."
        if re.fullmatch(r"\s*(hi|hello|hey|yo|good morning|good afternoon|good evening)[!.?\s]*", normalized):
            return f"Hi {user['display_name']}. I’m GovAI. Ask me about your assigned requests, their teams, overdue clocks, meetings, risk, or ask for a report."
        if re.search(r"\b(thanks|thank you|thx)\b", normalized):
            return "You’re welcome. I’m ready for the next portfolio question."
        if (("list" in normalized or "all" in normalized or "which" in normalized)
                and "request" in normalized and "team" in normalized):
            if not items:
                return "There are no requests assigned to your Task Force Lead portfolio."
            lines = []
            for item in items:
                teams = ", ".join(f"{team['name']} ({team['status']})" for team in item.get("teams", [])) or "No teams assigned"
                lines.append(f"{item['id']} — {item['title']}: {teams}")
            return f"You have {len(items)} assigned request(s):\n" + "\n".join(lines)
        if ("list" in normalized or "all" in normalized or "which" in normalized) and "request" in normalized:
            if not items:
                return "There are no requests assigned to your Task Force Lead portfolio."
            return "Your assigned requests are:\n" + "\n".join(
                f"{item['id']} — {item['title']} ({item['status']})" for item in items
            )
        if any(phrase in normalized for phrase in ("what can you do", "help me", "capabilities", "how can you help")):
            return "I can answer questions about assigned requests and teams, explain overdue clocks and meetings, summarize risk and repeat rejections, or build a pie, bar, or unfilled line report when you explicitly ask for a report."
        if any(word in normalized for word in ("attention", "brief", "today")):
            return f"{len(overdue)} request(s) have an overdue team clock, {len(repeats)} have repeat-rejection signals, and {len(meetings)} need a meeting scheduled. No Task Force Lead decision is required for requests that are moving normally."
        if "sla" in normalized or "overdue" in normalized:
            return "No assigned request has an overdue team clock." if not overdue else "; ".join(f"{item['id']} — {next(team['clock'] for team in item['teams'] if team['clockDetail']['overdue'])}" for item in overdue)
        if "meeting" in normalized or "schedule" in normalized:
            return "No live review needs scheduling." if not meetings else "; ".join(f"{item['id']} — {item['title']}" for item in meetings)
        if "reject" in normalized or "circle" in normalized:
            return "No repeat-rejection signal is active." if not repeats else "; ".join(f"{item['id']} — {', '.join(signal['team'] + ' rejected ' + str(signal['count']) + ' times' for signal in item['repeatRejections'])}" for item in repeats)
        if any(phrase in normalized for phrase in ("volume", "month", "request type", "risk", "open task", "by team", "team workload")):
            report = self.reports(user)
            by_type = {item["label"]: item["count"] for item in report["byRequestType"]}
            by_risk = {item["label"]: item["count"] for item in report["byRiskTier"]}
            by_month = {item["month"]: item["count"] for item in report["byMonth"]}
            return f"{report['activeRequests']} active assigned request(s) with {report['openTeamTasks']} open team task(s). By type: {by_type}. By risk tier: {by_risk}. Monthly volume: {by_month}."
        if not generic:
            return None
        compact = " ".join(message.strip().split())
        topic = compact[:90] + ("…" if len(compact) > 90 else "")
        return f"I don’t have a governed answer for “{topic}” yet. I can answer about {len(items)} assigned request(s), their teams, overdue clocks, promise dates, repeat rejections, meetings, request types, and risk tiers."

    def assistant_response(self, user: dict[str, Any], message: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Return a narrative plus a renderer-independent reporting artifact.

        The chart data is always calculated from the user's authorized portfolio.
        The browser chooses how to draw the constrained chart specification.
        """
        normalized = message.lower()
        report = self.reports(user)
        items = self.portfolio(user)
        history = history or []
        report_requested = explicit_report_request(message)
        report_pending = report_gate_open(message, history) and not report_requested

        if not report_requested and not report_pending:
            direct_reply = self.assistant(user, message, generic=False)
            if direct_reply:
                return {"reply": direct_reply, "blocks": [], "agentic": False, "action": "chat"}

        # The five supplied Task Force Lead reports are prebuilt application
        # charts. Resolve them before Gemini so known demo wording always
        # produces the governed PostgreSQL artifact immediately.
        if report_requested and self.demo_reporting.available:
            supplied = self.demo_reporting.taskforce_artifact(message)
            if supplied:
                return {
                    "reply": f"Built “{supplied['title']}” from the live PostgreSQL reporting mart. Pin it anywhere in your reporting grid.",
                    "blocks": [{"type": "chart", "artifact": supplied}],
                    "agentic": False,
                    "deterministic": True,
                    "action": "report",
                }

        if self.govai_agent.available and self.demo_reporting.available:
            try:
                decision = self.govai_agent.respond(
                    role=user["role"], message=message, history=history,
                    context=self.demo_reporting.agent_context(user["role"]),
                )
                if decision.action == "report":
                    artifact = (
                        self.demo_reporting.artifact_for_spec(
                            decision.report_spec, message, decision.chart_type, user["role"],
                        )
                        if decision.intent == "dynamic_reporting" and decision.report_spec
                        else self.demo_reporting.artifact_for_intent(
                            decision.intent, message, decision.chart_type,
                        )
                    )
                    if not artifact:
                        raise AgenticReportingError("GovAI selected an unavailable report")
                    artifact.setdefault("agentic", {})["model"] = self.govai_agent.model
                    return {
                        "reply": decision.reply,
                        "blocks": [{"type": "chart", "artifact": artifact}],
                        "agentic": True,
                        "action": "report",
                    }
                return {
                    "reply": decision.reply, "blocks": [], "agentic": True,
                    "action": decision.action,
                }
            except AgenticReportingError as error:
                LOGGER.warning("GovAI conversational fallback: %s", error)

        if not report_requested and not report_pending:
            return {"reply": self.assistant(user, message), "blocks": [], "agentic": False, "action": "chat"}

        # The ten supplied demo questions have an exact answer key. Resolve
        # them before model planning so wording never changes the underlying
        # metric, grouping, or values. Explicit chart words still select one
        # of the application-owned visual templates.
        if self.demo_reporting.available:
            previous_spec = previous_dynamic_report_spec(history)
            previous_query = previous_report_request(history)
            revision = bool(previous_spec or previous_query) and not report_requested
            rich_interaction = bool(re.search(r"\b(hover|tooltip|drill(?:down)?|breakdown)\b", normalized))
            supplied = None if revision or rich_interaction else self.demo_reporting.taskforce_artifact(message)
            if supplied:
                return {
                    "reply": f"Built “{supplied['title']}” from the live PostgreSQL reporting mart. Pin it anywhere in your reporting grid.",
                    "blocks": [{"type": "chart", "artifact": supplied}],
                    "agentic": False,
                    "deterministic": True,
                }
            planning_message = f"{previous_query}. {message}" if revision and previous_query else message
            dynamic_spec = infer_dynamic_report_spec(planning_message, user["role"], previous_spec)
            if dynamic_spec:
                artifact = self.demo_reporting.artifact_for_spec(
                    dynamic_spec,
                    message,
                    requested_chart_type(message, history),
                    user["role"],
                )
                return {
                    "reply": f"Built “{artifact['title']}” from allow-listed non-confidential PostgreSQL reporting data.",
                    "blocks": [{"type": "chart", "artifact": artifact}],
                    "agentic": False,
                    "action": "report",
                }
            return {
                "reply": "What should the report show? I can report on overdue holders, one team left, open reviews by team, submitter-held requests, or team SLA risk. You can also say ticker pill, pie, bar, or line.",
                "blocks": [], "agentic": False, "action": "clarify",
            }

        def report_response(reply: str, artifact: dict[str, Any]) -> dict[str, Any]:
            # The originating query is part of the artifact contract so a
            # pinned report can be recomputed after load or a portfolio update.
            artifact["query"] = message
            artifact["pinKey"] = ":".join((
                artifact.get("reportType", "taskforce_report"),
                artifact.get("chartType", "chart"),
                artifact.get("source", {}).get("metric", "portfolio"),
            ))
            return {"reply": reply, "blocks": [{"type": "chart", "artifact": artifact}]}

        if "overdue request" in normalized and any(phrase in normalized for phrase in ("whose bucket", "sitting", "holder", "days overdue")):
            overdue_rows = []
            for item in items:
                overdue_clocks = [team["clockDetail"] for team in item["teams"] if team["clockDetail"].get("overdue")]
                if not overdue_clocks:
                    continue
                days_overdue = max(abs(clock.get("remainingDays") or 0) for clock in overdue_clocks)
                overdue_rows.append({
                    "request": item["title"], "requestId": item["id"], "daysOverdue": days_overdue,
                    "holder": item["holding"]["label"], "holdingFor": item["holding"]["duration"], "state": item["status"],
                })
            artifact = build_report_artifact(
                report_type="taskforce_overdue_holders", chart_type="deadline", title="Overdue requests and current holders",
                subtitle="Assigned requests with an expired team clock, ranked by days overdue",
                metric="overdue_days_by_request_and_holder", scope="assigned_portfolio",
                data=[{"label": row["request"], "value": row["daysOverdue"], "unit": "d", "meta": row["holder"], "status": "overdue"} for row in overdue_rows],
                kpis=[{"label": "Overdue requests", "value": len(overdue_rows), "tone": "danger"}, {"label": "Worst position", "value": max((row["daysOverdue"] for row in overdue_rows), default=0), "unit": "d"}, {"label": "Current holders", "value": len({row["holder"] for row in overdue_rows})}],
                columns=[{"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"}, {"key": "daysOverdue", "label": "Days overdue"}, {"key": "holder", "label": "Current holder"}, {"key": "holdingFor", "label": "Held for"}], rows=overdue_rows,
                insight="Overdue clock position and current holder are kept together so coordination goes to the right bucket.", generated_at=report["generatedAt"],
            )
            artifact = apply_visual_preference(artifact, normalized)
            return report_response(self.assistant(user, message), artifact)

        if any(phrase in normalized for phrase in ("only one team left", "one team left", "one approval left", "one team remaining")):
            almost_done = []
            for item in items:
                decision_teams = [team for team in item["teams"] if team["role"] == "Approver"]
                pending = [team for team in decision_teams if team["status"] not in {"Approved", "Rejected", "Cancelled"}]
                if len(pending) != 1:
                    continue
                approved = sum(team["status"] == "Approved" for team in decision_teams)
                almost_done.append({
                    "request": item["title"], "requestId": item["id"], "approved": approved,
                    "total": len(decision_teams), "progress": round(approved / max(1, len(decision_teams)) * 100),
                    "remainingTeam": pending[0]["name"], "clock": pending[0]["clock"], "holder": item["holding"]["label"],
                })
            artifact = build_report_artifact(
                report_type="taskforce_one_approval_left", chart_type="progress", title="One team left to approve",
                subtitle="Requests one accountable team decision away from completion",
                metric="requests_with_one_approval_remaining", scope="assigned_portfolio",
                data=[{"label": row["request"], "value": row["progress"], "unit": "%", "meta": row["remainingTeam"], "status": row["clock"]} for row in almost_done],
                kpis=[{"label": "Nearly complete", "value": len(almost_done)}, {"label": "Remaining teams", "value": len({row["remainingTeam"] for row in almost_done})}, {"label": "Overdue final teams", "value": sum("Overdue" in row["clock"] for row in almost_done), "tone": "warning"}],
                columns=[{"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"}, {"key": "progress", "label": "Approved", "format": "percent"}, {"key": "remainingTeam", "label": "Remaining team"}, {"key": "clock", "label": "Team clock"}], rows=almost_done,
                insight="The remaining approval team and its clock are shown beside each nearly complete request.", generated_at=report["generatedAt"],
            )
            artifact = apply_visual_preference(artifact, normalized)
            return report_response(f"{len(almost_done)} assigned request(s) have exactly one approval team remaining.", artifact)

        if "bottleneck" in normalized:
            team_rows = []
            for team in report["teams"]:
                utilization = round(team["elapsedDays"] / max(1, team["allowedDays"]) * 100) if team["allowedDays"] else 0
                score = team["openTasks"] * 10 + team["overdue"] * 15 + min(10, utilization // 10)
                team_rows.append({**team, "utilization": utilization, "bottleneckScore": score})
            team_rows.sort(key=lambda row: (-row["bottleneckScore"], -row["openTasks"], row["team"]))
            artifact = build_report_artifact(
                report_type="taskforce_bottlenecks", chart_type="bar", title="Governance bottlenecks right now",
                subtitle="Open workload ranked with overdue routes and accountable SLA use",
                metric="team_bottleneck_position", scope="assigned_portfolio",
                data=[{"label": row["team"], "value": row["bottleneckScore"], "meta": f"{row['openTasks']} open · {row['overdue']} overdue"} for row in team_rows[:8]],
                kpis=[{"label": "Teams with open work", "value": sum(row["openTasks"] > 0 for row in team_rows)}, {"label": "Overdue routes", "value": sum(row["overdue"] for row in team_rows), "tone": "danger"}, {"label": "Top bottleneck", "value": team_rows[0]["team"] if team_rows else "None"}],
                columns=[{"key": "team", "label": "Governance team"}, {"key": "openTasks", "label": "Open tasks"}, {"key": "overdue", "label": "Overdue"}, {"key": "utilization", "label": "SLA used", "format": "percent"}, {"key": "paused", "label": "Paused"}], rows=team_rows,
                insight="Ranking combines open load, overdue routes, and SLA utilization; paused submitter time remains separately visible.", generated_at=report["generatedAt"],
            )
            artifact = apply_visual_preference(artifact, normalized)
            return report_response("The highest-ranked teams combine the largest open workload, overdue routes, and consumed accountable clock time.", artifact)

        chart_type = "bar"
        title = "Portfolio operating snapshot"
        subtitle = "Active work in your assigned portfolio"
        source_metric = "portfolio_status"
        data = [
            {"label": "Active requests", "value": report["activeRequests"]},
            {"label": "Open team tasks", "value": report["openTeamTasks"]},
            {"label": "Overdue requests", "value": report["overdueRequests"]},
            {"label": "Held requests", "value": report["heldRequests"]},
        ]

        if "sla" in normalized or "overdue" in normalized or "clock" in normalized:
            title = "Team clock position"
            subtitle = "Business days used; submitter and Task Force hold time is excluded"
            source_metric = "team_clock_elapsed_business_days"
            data = [
                {
                    "label": team["team"],
                    "value": team["elapsedDays"],
                    "unit": "d",
                }
                for team in report["teams"][:8]
            ]
        elif "team" in normalized:
            title = "Open work by governance team"
            subtitle = "Unfinished decision-bearing team packages in the assigned portfolio"
            source_metric = "open_team_tasks"
            data = [
                {"label": team["team"], "value": team["openTasks"]}
                for team in report["teams"][:8]
                if team["openTasks"] or team["routes"]
            ]
        elif "risk" in normalized:
            chart_type = "pie"
            title = "Requests by risk tier"
            subtitle = "All assigned requests in the reporting record"
            source_metric = "request_count_by_risk"
            data = [{"label": item["label"].title(), "value": item["count"]} for item in report["byRiskTier"]]
        elif "request type" in normalized or "type" in normalized:
            chart_type = "pie" if len(report["byRequestType"]) <= 6 else "bar"
            title = "Requests by type"
            subtitle = "Portfolio mix by submitted request type"
            source_metric = "request_count_by_type"
            data = [{"label": item["label"], "value": item["count"]} for item in report["byRequestType"]]
        elif "month" in normalized or "volume" in normalized or "trend" in normalized:
            chart_type = "line"
            title = "Monthly request volume"
            subtitle = "Assigned requests grouped by submission month"
            source_metric = "request_count_by_month"
            data = [{"label": item["month"], "value": item["count"]} for item in report["byMonth"]]
        elif "age" in normalized or "aging" in normalized or "inactive" in normalized:
            title = "Request aging"
            subtitle = "Active requests grouped by elapsed calendar days"
            source_metric = "active_requests_by_age"
            data = [{"label": item["label"], "value": item["count"]} for item in report["aging"]]
        elif any(word in normalized for word in ("attention", "brief", "today", "meeting", "reject")):
            title = "Coordination watchlist"
            subtitle = "Exceptions that may need Task Force Lead coordination"
            source_metric = "coordination_signal_count"
            data = [
                {"label": "Overdue", "value": sum(1 for item in items if "overdue" in item["flags"])},
                {"label": "Repeat rejection", "value": sum(1 for item in items if "repeat" in item["flags"])},
                {"label": "Meeting needed", "value": sum(1 for item in items if item["meeting"] and item["meeting"]["status"] == "NEEDS_SCHEDULING")},
                {"label": "Inactive", "value": sum(1 for item in items if "inactive" in item["flags"])},
            ]

        # Honour an explicitly requested visual form after choosing the metric.
        if "pie" in normalized:
            chart_type = "pie"
        elif "donut" in normalized:
            chart_type = "donut"
        elif "line chart" in normalized or "line graph" in normalized:
            chart_type = "line"
        elif "bar chart" in normalized or "bar graph" in normalized:
            chart_type = "bar"

        artifact = build_report_artifact(
            report_type="taskforce_ad_hoc", chart_type=chart_type, title=title, subtitle=subtitle,
            metric=source_metric, scope="assigned_portfolio" if user["role"] == "taskforce-lead" else "all_portfolios",
            data=data, generated_at=report["generatedAt"],
        )
        return report_response(self.assistant(user, message), artifact)

    def render_agentic_report(self, user: dict[str, Any], message: str, plan) -> dict[str, Any]:
        """Recompute a validated saved plan without another model invocation."""
        items = self.portfolio(user)
        report = self.reports(user)
        artifact = execute_taskforce_plan(
            plan, message, items, report, model=self.report_planner.model,
        )
        return {
            "reply": f"Refreshed “{artifact['title']}” from your live assigned portfolio.",
            "blocks": [{"type": "chart", "artifact": artifact}],
            "agentic": True,
            "replanned": False,
        }
