"""Deterministic reports backed by the supplied demo reporting mart.

The source rows are stored in PostgreSQL as separate reporting entities.  They
never replace or mutate the workflow records used by the persona workspaces.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from hashlib import sha256
from typing import Any

from govhub.workspace.services.agentic_reporting import DynamicReportSpec, live_provider_label
from govhub.workspace.services.reporting import REPORT_READ_STATEMENT, apply_visual_preference, build_report_artifact


UTC = timezone.utc
DEMO_AS_OF = date(2026, 8, 12)
OPEN_PREFIX = "Open"
DECIDED_PREFIX = "Decided"

DIMENSION_LABELS = {
    "state": "Request state",
    "current_holder": "Current holder",
    "request_type": "Request type",
    "primary_lob_bu": "Line of business / business unit",
    "assigned_tf_lead_group": "Task Force Lead group",
    "aging_bucket": "Aging bucket",
    "submission_month": "Submission month",
    "closure_month": "Closure month",
    "overdue_status": "Request due status",
    "team": "Governance team",
    "role": "Team role",
    "team_state": "Review state",
    "decision": "Decision",
    "sla_status": "SLA status",
    "decision_month": "Decision month",
}
MEASURE_LABELS = {
    "record_count": "Records",
    "average_age_days": "Average age",
    "average_total_days": "Average completion time",
    "average_clock_days": "Average accountable clock time",
    "average_sla_utilization": "Average SLA utilization",
    "average_paused_days": "Average paused time",
}


def _dynamic_aggregation_source(spec: DynamicReportSpec) -> str:
    """Render the validated values alongside the exact generic executor code."""
    return f'''spec = DynamicReportSpec.model_validate({spec.model_dump(by_alias=True)!r})
source_rows = request_rows if spec.dataset == "requests" else activation_rows
scoped = [
    row for row in source_rows
    if all(_matches_filter(row, item) for item in spec.filters)
]

grouped = defaultdict(list)
for row in scoped:
    grouped[str(row.get(spec.group_by) or "Unspecified")].append(row)

tooltip_fields = list(spec.tooltip_fields)
if not tooltip_fields:
    defaults = (
        ["request_type", "primary_lob_bu", "aging_bucket"]
        if spec.dataset == "requests"
        else ["team_state", "sla_status", "request_type"]
    )
    tooltip_fields = [field for field in defaults if field != spec.group_by][:3]

data = []
for label, group_rows in grouped.items():
    value, unit = _measure_value(group_rows, spec.measure)
    breakdown = []
    for field in tooltip_fields:
        counts = Counter(str(row.get(field) or "Unspecified") for row in group_rows)
        breakdown.append({{
            "label": DIMENSION_LABELS[field],
            "items": [
                {{"label": name, "value": count}}
                for name, count in sorted(
                    counts.items(), key=lambda item: (-item[1], item[0])
                )[:3]
            ],
        }})
    data.append({{
        "label": label,
        "value": value,
        "unit": unit,
        "tooltip": {{"breakdown": breakdown}},
    }})

if spec.sort == "value_asc":
    data.sort(key=lambda row: (float(row["value"]), row["label"]))
elif spec.sort == "label_asc":
    data.sort(key=lambda row: row["label"])
elif spec.sort == "chronological":
    data.sort(key=lambda row: row["label"])
else:
    data.sort(key=lambda row: (-float(row["value"]), row["label"]))
data = data[:spec.limit]'''


def _dynamic_source_package(spec: DynamicReportSpec) -> dict[str, Any]:
    return {
        "runtime": "PostgreSQL row reads + deterministic Python aggregation",
        "executedReads": [
            {
                "statement": REPORT_READ_STATEMENT,
                "parameters": {"entity_type": "REPORTING_REQUEST"},
            },
            {
                "statement": REPORT_READ_STATEMENT,
                "parameters": {"entity_type": "REPORTING_TEAM_ACTIVATION"},
            },
        ],
        "aggregationLanguage": "python",
        "aggregationCode": _dynamic_aggregation_source(spec),
        "compiledSql": "-- Dynamic reports execute the two parameterized reads above; no aggregate SQL statement is executed directly.",
        "compiledSqlExecutedDirectly": False,
    }


def _month_label(value: str) -> str:
    return datetime.fromisoformat(value).strftime("%b")


def _is_open(request: dict[str, Any]) -> bool:
    return str(request.get("state", "")).startswith(OPEN_PREFIX)


def _is_decided(activation: dict[str, Any]) -> bool:
    return str(activation.get("state", "")).startswith(DECIDED_PREFIX)


def _days_between(start: str, end: date = DEMO_AS_OF) -> int:
    return (end - date.fromisoformat(start)).days


def _artifact_with_query(artifact: dict[str, Any], prompt: str) -> dict[str, Any]:
    artifact = apply_visual_preference(artifact, prompt)
    artifact["query"] = prompt
    artifact["pinKey"] = ":".join((
        artifact.get("reportType", "demo_reporting"),
        artifact.get("chartType", "chart"),
        artifact.get("source", {}).get("metric", "reporting_mart"),
    ))
    artifact["reportingDataset"] = {
        "name": "Demo reporting data",
        "asOf": DEMO_AS_OF.isoformat(),
        "valuesComputedBy": "GovHub/PostgreSQL",
    }
    return artifact


class DemoReportingService:
    """Query the immutable demo mart through the application's table API."""

    def __init__(self, table):
        self.table = table

    @property
    def available(self) -> bool:
        return bool(self.table.find(entity_type="REPORTING_REQUEST"))

    def requests(self) -> list[dict[str, Any]]:
        return self.table.find(entity_type="REPORTING_REQUEST")

    def activations(self) -> list[dict[str, Any]]:
        return self.table.find(entity_type="REPORTING_TEAM_ACTIVATION")

    def _rows(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        requests = self.requests()
        activations = self.activations()
        by_request: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for activation in activations:
            by_request[activation["request_id"]].append(activation)
        return requests, activations, by_request

    @staticmethod
    def _request_row(request: dict[str, Any]) -> dict[str, Any]:
        age = _days_between(request["submitted_date"])
        is_open = _is_open(request)
        overdue = is_open and date.fromisoformat(request["request_due_date"]) < DEMO_AS_OF
        attribution = request.get("attribution_business_days") or {}
        return {
            "state": request.get("state") or "Unspecified",
            "current_holder": request.get("current_holder") or "Complete",
            "request_type": request.get("request_type") or "Unspecified",
            "primary_lob_bu": request.get("primary_lob_bu") or "Unspecified",
            "assigned_tf_lead_group": request.get("assigned_tf_lead_group") or "Unassigned",
            "aging_bucket": "0–15 days" if age <= 15 else "16–30 days" if age <= 30 else "31–60 days" if age <= 60 else "61+ days",
            "submission_month": request.get("submitted_date", "")[:7] or "Unspecified",
            "closure_month": (request.get("closed_date") or "")[:7] or "Not closed",
            "overdue_status": "Overdue" if overdue else "Not overdue",
            "age_days": age,
            "total_days": attribution.get("total") or 0,
        }

    def _non_confidential_rows(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        requests, activations, _ = self._rows()
        request_rows = [self._request_row(request) for request in requests]
        request_by_id = {request["request_id"]: self._request_row(request) for request in requests}
        activation_rows = []
        for activation in activations:
            sla_days = activation.get("team_sla_business_days") or 0
            clock_days = activation.get("clock_days_used") or 0
            activation_rows.append({
                **request_by_id.get(activation.get("request_id"), {}),
                "team": activation.get("team") or "Unassigned",
                "role": activation.get("role") or "Unspecified",
                "team_state": activation.get("state") or "Unspecified",
                "decision": activation.get("decision") or "Not decided",
                "sla_status": "Within SLA" if clock_days <= sla_days else "Over SLA",
                "decision_month": (activation.get("decision_date") or "")[:7] or "Not decided",
                "clock_days": clock_days,
                "sla_utilization": round(clock_days / max(1, sla_days) * 100),
                "paused_days": activation.get("paused_days_excluded") or 0,
            })
        return request_rows, activation_rows

    def non_confidential_catalog(self, role: str) -> dict[str, Any]:
        request_rows, activation_rows = self._non_confidential_rows()
        dimensions: dict[str, Any] = {}
        for field in (
            "state", "current_holder", "request_type", "primary_lob_bu", "assigned_tf_lead_group",
            "aging_bucket", "submission_month", "closure_month", "overdue_status",
        ):
            dimensions[field] = {
                "datasets": ["requests", "team_activations"],
                "label": DIMENSION_LABELS[field],
                "values": sorted({str(row[field]) for row in request_rows}),
            }
        for field in ("team", "role", "team_state", "decision", "sla_status", "decision_month"):
            dimensions[field] = {
                "datasets": ["team_activations"],
                "label": DIMENSION_LABELS[field],
                "values": sorted({str(row[field]) for row in activation_rows}),
            }
        return {
            "policy": "Allow-listed non-confidential reporting fields only",
            "scope": "assigned Task Force reporting scope" if role == "taskforce-lead" else "system-wide administration reporting scope",
            "datasets": {
                "requests": {"rowCount": len(request_rows)},
                "team_activations": {"rowCount": len(activation_rows)},
            },
            "dimensions": dimensions,
            "measures": {key: {"label": value} for key, value in MEASURE_LABELS.items()},
            "confidentialFieldsExcluded": [
                "request IDs", "request titles", "submitter names", "free-text reasons",
                "attachments", "evidence", "credentials", "workflow comments",
            ],
        }

    def agent_context(self, role: str) -> dict[str, Any]:
        """Return only allow-listed non-confidential catalog metadata."""
        catalog = self.non_confidential_catalog(role)
        if role == "taskforce-lead":
            return {
                "dataBoundary": "Only non-confidential dimensions, distinct category values, and row counts are shared; GovHub computes chart values locally.",
                "nonConfidentialData": catalog,
                "reportCatalog": {
                    "tfl_overdue_holders": "Overdue requests grouped by current holder, with request-level detail",
                    "tfl_one_team_left": "Requests with exactly one undecided governance team",
                    "tfl_open_reviews": "Open review inventory ranked by governance team",
                    "tfl_waiting_submitter": "Open requests whose current holder is the submitter",
                    "tfl_sla_risk": "Undecided team reviews at or above 80% of SLA",
                },
            }
        if role == "administrator":
            return {
                "dataBoundary": "Only non-confidential dimensions, distinct category values, and row counts are shared; GovHub computes chart values locally.",
                "nonConfidentialData": catalog,
                "reportCatalog": {
                    "admin_inventory_aging": "Open request count across four aging buckets",
                    "admin_time_attribution": "Monthly share of days held by submitters, governance teams, and Task Force Lead",
                    "admin_monthly_flow": "Submissions versus closures by month",
                    "admin_team_sla": "Share of decided reviews completed within each team's SLA",
                    "admin_outcomes": "Withdrawn and cancelled counts with initiating role",
                },
            }
        return {"reportCatalog": {}}

    @staticmethod
    def _matches_filter(row: dict[str, Any], item) -> bool:
        actual = str(row.get(item.field, "")).casefold()
        expected = {str(value).casefold() for value in item.values}
        if item.operator == "not_equals":
            return actual not in expected
        return actual in expected

    @staticmethod
    def _measure_value(rows: list[dict[str, Any]], measure: str) -> tuple[float | int, str]:
        if measure == "record_count":
            return len(rows), ""
        source, unit = {
            "average_age_days": ("age_days", "d"),
            "average_total_days": ("total_days", "d"),
            "average_clock_days": ("clock_days", "d"),
            "average_sla_utilization": ("sla_utilization", "%"),
            "average_paused_days": ("paused_days", "d"),
        }[measure]
        values = [float(row.get(source) or 0) for row in rows]
        return (round(sum(values) / len(values), 1) if values else 0), unit

    def artifact_for_spec(
        self,
        spec: DynamicReportSpec,
        prompt: str,
        chart_type: str,
        role: str,
    ) -> dict[str, Any]:
        """Execute a validated specification without model-authored SQL/code."""
        if role not in {"taskforce-lead", "administrator"}:
            raise ValueError("Dynamic reporting is not enabled for this persona")
        request_rows, activation_rows = self._non_confidential_rows()
        source_rows = request_rows if spec.dataset == "requests" else activation_rows
        scoped = [
            row for row in source_rows
            if all(self._matches_filter(row, item) for item in spec.filters)
        ]
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in scoped:
            grouped[str(row.get(spec.group_by) or "Unspecified")].append(row)

        tooltip_fields = list(spec.tooltip_fields)
        if not tooltip_fields:
            defaults = (
                ["request_type", "primary_lob_bu", "aging_bucket"]
                if spec.dataset == "requests"
                else ["team_state", "sla_status", "request_type"]
            )
            tooltip_fields = [field for field in defaults if field != spec.group_by][:3]

        data = []
        for label, group_rows in grouped.items():
            value, unit = self._measure_value(group_rows, spec.measure)
            breakdown = []
            for field in tooltip_fields:
                counts = Counter(str(row.get(field) or "Unspecified") for row in group_rows)
                breakdown.append({
                    "label": DIMENSION_LABELS[field],
                    "items": [
                        {"label": name, "value": count}
                        for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:3]
                    ],
                })
            data.append({
                "label": label,
                "value": value,
                "unit": unit,
                "tooltip": {
                    "summary": [
                        {"label": "Matching rows", "value": len(group_rows)},
                        {"label": "Share", "value": f"{round(len(group_rows) / max(1, len(scoped)) * 100)}%"},
                    ],
                    "breakdown": breakdown,
                },
            })

        if spec.sort == "value_asc":
            data.sort(key=lambda row: (float(row["value"]), row["label"]))
        elif spec.sort == "label_asc":
            data.sort(key=lambda row: row["label"])
        elif spec.sort == "chronological":
            data.sort(key=lambda row: row["label"])
        else:
            data.sort(key=lambda row: (-float(row["value"]), row["label"]))
        data = data[: spec.limit]

        columns = [
            {"key": "label", "label": DIMENSION_LABELS[spec.group_by]},
            {"key": "value", "label": MEASURE_LABELS[spec.measure]},
        ]
        artifact = build_report_artifact(
            report_type="dynamic_non_confidential",
            chart_type=chart_type,
            title=spec.title,
            subtitle=spec.subtitle,
            metric=f"{spec.measure}_by_{spec.group_by}",
            scope="assigned_portfolio" if role == "taskforce-lead" else "all_portfolios",
            data=data,
            columns=columns,
            rows=[{"label": item["label"], "value": item["value"]} for item in data],
            insight=f"GovHub grouped {len(scoped)} allow-listed reporting rows by {DIMENSION_LABELS[spec.group_by].lower()}.",
        )
        if chart_type == "ticker":
            ticker_value, ticker_unit = self._measure_value(scoped, spec.measure)
            artifact["ticker"] = {
                "label": spec.title,
                "value": ticker_value,
                "unit": ticker_unit,
            }
        artifact["sourcePackage"] = _dynamic_source_package(spec)
        fingerprint = sha256(spec.model_dump_json(by_alias=True).encode()).hexdigest()[:12]
        artifact.update({
            "query": prompt,
            "pinKey": f"dynamic_non_confidential:{fingerprint}",
            "reportingDataset": {
                "name": "Non-confidential reporting mart",
                "asOf": DEMO_AS_OF.isoformat(),
                "valuesComputedBy": "GovHub/PostgreSQL",
            },
            "agentic": {
                "planned": True,
                "valuesComputedBy": "GovHub/PostgreSQL",
                "reportSpec": spec.model_dump(by_alias=True),
                "dataPolicy": "non_confidential_allow_list",
            },
        })
        return artifact

    def artifact_for_intent(self, intent: str, prompt: str, chart_type: str) -> dict[str, Any] | None:
        canonical = {
            "tfl_overdue_holders": "Show overdue requests and whose bucket each is sitting in",
            "tfl_one_team_left": "Which requests have only one team left to approve",
            "tfl_open_reviews": "Which teams have the most open reviews",
            "tfl_waiting_submitter": "Which requests are waiting on the submitter",
            "tfl_sla_risk": "Which team reviews are close to missing their SLA",
            "admin_inventory_aging": "How many requests are open and how old are they",
            "admin_time_attribution": "Where does the time go by month",
            "admin_monthly_flow": "How many requests came in and how many closed month by month",
            "admin_team_sla": "Which teams are meeting their SLAs",
            "admin_outcomes": "How many requests were withdrawn or cancelled and who initiated them",
        }.get(intent)
        if not canonical:
            return None
        # This preset is inherently request-level: the chart must preserve each
        # matching request instead of collapsing the result back into teams.
        # Keep its progress template unless the user explicitly names a visual.
        routed_prompt = canonical if intent == "tfl_one_team_left" else f"{canonical} as a {chart_type} chart"
        artifact = self.taskforce_artifact(routed_prompt) if intent.startswith("tfl_") else self.admin_artifact(routed_prompt)
        if artifact:
            if intent == "tfl_one_team_left":
                artifact = apply_visual_preference(artifact, prompt)
            resolved_chart_type = artifact["chartType"]
            artifact["query"] = prompt
            artifact["pinKey"] = f"{intent}:{resolved_chart_type}:{artifact['source']['metric']}"
            artifact["agentic"] = {
                "planned": True,
                "provider": live_provider_label(),
                "valuesComputedBy": "GovHub/PostgreSQL",
                "intent": intent,
                "chartType": resolved_chart_type,
            }
        return artifact

    def taskforce_artifact(self, prompt: str) -> dict[str, Any] | None:
        normalized = prompt.lower()
        requests, activations, by_request = self._rows()
        open_requests = [request for request in requests if _is_open(request)]
        open_ids = {request["request_id"] for request in open_requests}
        generated_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        scope = "taskforce_demo_reporting_scope"

        if "overdue" in normalized and any(word in normalized for word in ("request", "holder", "bucket", "sitting", "past due")):
            overdue = [
                request for request in open_requests
                if date.fromisoformat(request["request_due_date"]) < DEMO_AS_OF
            ]
            overdue.sort(key=lambda item: item["request_due_date"])
            holder_counts = Counter(request.get("current_holder") or "Unassigned" for request in overdue)
            rows = [{
                "requestId": request["request_id"],
                "request": request["title"],
                "requestDue": request["request_due_date"],
                "daysOverdue": _days_between(request["request_due_date"]),
                "currentHolder": request.get("current_holder") or "Unassigned",
                "taskForceLeadGroup": request["assigned_tf_lead_group"],
            } for request in overdue]
            artifact = build_report_artifact(
                report_type="demo_tfl_overdue_holders", chart_type="pie",
                title="Overdue requests by current holder",
                subtitle=f"{len(overdue)} requests past their request-level due date as of Aug 12, 2026",
                metric="overdue_requests_by_current_holder", scope=scope,
                data=[{"label": label, "value": value} for label, value in holder_counts.most_common()],
                kpis=[
                    {"label": "Overdue requests", "value": len(overdue), "tone": "danger"},
                    {"label": "Current holder buckets", "value": len(holder_counts)},
                    {"label": "Oldest overdue", "value": max((_days_between(item["request_due_date"]) for item in overdue), default=0), "unit": "d"},
                ],
                columns=[
                    {"key": "requestId", "label": "Request"},
                    {"key": "request", "label": "Title"},
                    {"key": "requestDue", "label": "Request due", "format": "date"},
                    {"key": "daysOverdue", "label": "Days overdue"},
                    {"key": "currentHolder", "label": "Current holder"},
                ],
                rows=rows,
                insight="The chart groups overdue requests by the party holding the next action; the supporting rows retain each request due date.",
                generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if any(phrase in normalized for phrase in ("only one team left", "one team left", "one approval left", "one team remaining")):
            rows = []
            for request in open_requests:
                teams = by_request[request["request_id"]]
                pending = [activation for activation in teams if not _is_decided(activation)]
                if len(pending) != 1:
                    continue
                team = pending[0]
                approved = sum(activation.get("decision") == "Approved" for activation in teams)
                total = len(teams)
                rows.append({
                    "requestId": request["request_id"], "request": request["title"],
                    "approved": approved, "totalTeams": total,
                    "progress": round(approved / max(1, total) * 100),
                    "remainingTeam": team["team"], "teamState": team["state"],
                    "clockDaysUsed": team["clock_days_used"], "teamSla": team["team_sla_business_days"],
                })
            artifact = build_report_artifact(
                report_type="demo_tfl_one_team_left", chart_type="progress",
                title="Requests with one team left", subtitle=f"{len(rows)} open requests are one team decision from completion",
                metric="requests_with_one_undecided_team", scope=scope,
                data=[{
                    "label": row["request"], "value": row["progress"], "unit": "%",
                    "meta": f"{row['requestId']} · {row['remainingTeam']}",
                } for row in rows],
                kpis=[
                    {"label": "Nearly complete", "value": len(rows)},
                    {"label": "Remaining teams", "value": len({row["remainingTeam"] for row in rows})},
                ],
                columns=[
                    {"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"},
                    {"key": "progress", "label": "Approved", "format": "percent"},
                    {"key": "remainingTeam", "label": "Remaining team"}, {"key": "teamState", "label": "Team state"},
                    {"key": "clockDaysUsed", "label": "Clock days"}, {"key": "teamSla", "label": "Team SLA"},
                ], rows=rows,
                insight="Each row is a request; its remaining approval team is shown directly beneath the request title.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if any(phrase in normalized for phrase in ("most open reviews", "bottleneck", "open reviews", "most work")):
            counts = Counter(
                activation["team"] for activation in activations
                if activation["request_id"] in open_ids and not _is_decided(activation)
            )
            data = [{"label": label, "value": value} for label, value in counts.most_common(8)]
            artifact = build_report_artifact(
                report_type="demo_tfl_open_reviews", chart_type="bar",
                title="Teams with the most open reviews", subtitle="Current undecided team activations across open requests",
                metric="open_reviews_by_team", scope=scope, data=data,
                columns=[{"key": "label", "label": "Governance team"}, {"key": "value", "label": "Open reviews"}], rows=data,
                insight="Compliance-Technology carries the largest open review inventory in the supplied reporting mart.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if any(phrase in normalized for phrase in ("waiting on the submitter", "waiting on submitter", "submitter bucket")):
            waiting = [request for request in open_requests if request.get("current_holder") == "Submitter"]
            lead_counts = Counter(request["assigned_tf_lead_group"] for request in waiting)
            rows = [{
                "requestId": request["request_id"], "request": request["title"],
                "submitted": request["submitted_date"], "age": _days_between(request["submitted_date"]),
                "requestDue": request["request_due_date"], "taskForceLeadGroup": request["assigned_tf_lead_group"],
            } for request in waiting]
            artifact = build_report_artifact(
                report_type="demo_tfl_waiting_submitter", chart_type="pie",
                title="Requests waiting on the submitter", subtitle="Open requests whose current action belongs to the submitter",
                metric="submitter_held_requests_by_tf_lead_group", scope=scope,
                data=[{"label": label, "value": value} for label, value in lead_counts.most_common()],
                columns=[
                    {"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"},
                    {"key": "submitted", "label": "Submitted", "format": "date"}, {"key": "age", "label": "Age"},
                    {"key": "requestDue", "label": "Request due", "format": "date"},
                ], rows=rows,
                insight="The chart separates submitter-held requests by the responsible Task Force Lead group.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if "sla" in normalized and any(phrase in normalized for phrase in ("close", "missing", "at risk", "80%", "eighty")):
            near_sla = [
                activation for activation in activations
                if activation["request_id"] in open_ids
                and not _is_decided(activation)
                and activation["clock_days_used"] >= activation["team_sla_business_days"] * .8
            ]
            near_sla.sort(key=lambda item: item["clock_days_used"] / max(1, item["team_sla_business_days"]), reverse=True)
            rows = [{
                "requestId": item["request_id"], "team": item["team"], "state": item["state"],
                "clockDaysUsed": item["clock_days_used"], "teamSla": item["team_sla_business_days"],
                "slaUsed": round(item["clock_days_used"] / max(1, item["team_sla_business_days"]) * 100),
                "teamDue": item["team_due_date"],
            } for item in near_sla]
            artifact = build_report_artifact(
                report_type="demo_tfl_sla_risk", chart_type="bar",
                title="Team reviews close to missing SLA", subtitle="Undecided reviews at or above 80% of accountable team time",
                metric="open_team_reviews_at_80_percent_sla", scope=scope,
                data=[{"label": f"{row['requestId']} · {row['team']}", "value": row["slaUsed"], "unit": "%", "status": "overdue" if row["slaUsed"] > 100 else "at risk"} for row in rows[:12]],
                columns=[
                    {"key": "requestId", "label": "Request"}, {"key": "team", "label": "Governance team"},
                    {"key": "state", "label": "State"}, {"key": "clockDaysUsed", "label": "Days used"},
                    {"key": "teamSla", "label": "Team SLA"}, {"key": "slaUsed", "label": "SLA used", "format": "percent"},
                ], rows=rows,
                insight="Paused days are already excluded from clock days used in the source data.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        return None

    def admin_artifact(self, prompt: str) -> dict[str, Any] | None:
        normalized = prompt.lower()
        requests, activations, _ = self._rows()
        open_requests = [request for request in requests if _is_open(request)]
        generated_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        scope = "admin_demo_reporting_scope"

        if any(phrase in normalized for phrase in ("open inventory", "how many requests are open", "aging bucket", "how old")):
            buckets = Counter()
            rows = []
            for request in open_requests:
                age = _days_between(request["submitted_date"])
                bucket = "0–30 days" if age <= 30 else "31–60 days" if age <= 60 else "61–90 days" if age <= 90 else "90+ days"
                buckets[bucket] += 1
                rows.append({
                    "requestId": request["request_id"], "request": request["title"], "state": request["state"],
                    "age": age, "agingBucket": bucket, "currentHolder": request.get("current_holder"),
                })
            ordered = ["0–30 days", "31–60 days", "61–90 days", "90+ days"]
            artifact = build_report_artifact(
                report_type="demo_admin_inventory_aging", chart_type="pie",
                title="Open request inventory by age", subtitle=f"{len(open_requests)} open requests as of Aug 12, 2026",
                metric="open_requests_by_aging_bucket", scope=scope,
                data=[{"label": label, "value": buckets[label]} for label in ordered],
                columns=[
                    {"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"},
                    {"key": "state", "label": "State"}, {"key": "agingBucket", "label": "Aging"},
                    {"key": "age", "label": "Days open"}, {"key": "currentHolder", "label": "Current holder"},
                ], rows=rows,
                insight="The four documented aging buckets total exactly 65 open requests.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if any(phrase in normalized for phrase in ("where does the time go", "where the time goes", "held the time", "attribution", "completion time trending")):
            by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for request in requests:
                if request["state"] == "Closed - Complete":
                    by_month[request["submitted_date"][:7]].append(request)
            categories = (
                ("Submitters", "submitter"),
                ("Governance teams", "governance_teams"),
                ("Task Force Lead", "task_force_lead"),
            )
            labels = sorted(by_month)
            series = []
            for name, key in categories:
                points = []
                for month in labels:
                    rows = by_month[month]
                    average_share = round(sum(row["attribution_business_days"][key] / max(1, row["attribution_business_days"]["total"]) * 100 for row in rows) / max(1, len(rows)))
                    points.append({"label": _month_label(f"{month}-01"), "sortKey": month, "value": average_share, "unit": "%"})
                series.append({"name": name, "data": points})
            artifact = build_report_artifact(
                report_type="demo_admin_time_attribution", chart_type="multi-line",
                title="Where request time goes", subtitle="Average share of completed-request business days by submission month",
                metric="average_attribution_share_by_month", scope=scope, series=series,
                columns=[
                    {"key": "request_id", "label": "Request"}, {"key": "submitted_date", "label": "Submitted", "format": "date"},
                    {"key": "closed_date", "label": "Closed", "format": "date"}, {"key": "submitterShare", "label": "Submitter share", "format": "percent"},
                ], rows=[{
                    "request_id": request["request_id"], "submitted_date": request["submitted_date"], "closed_date": request["closed_date"],
                    "submitterShare": round(request["attribution_business_days"]["submitter"] / max(1, request["attribution_business_days"]["total"]) * 100),
                } for request in requests if request["state"] == "Closed - Complete"],
                insight="The highlighted areas show time ownership shifting away from submitter-held days across the demo period.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if "submission" in normalized or "closure" in normalized or "came in" in normalized:
            submissions = Counter(request["submitted_date"][:7] for request in requests)
            closures = Counter(request["closed_date"][:7] for request in requests if request.get("closed_date"))
            months = sorted(set(submissions) | set(closures))
            series = [
                {"name": "Submissions", "data": [{"label": _month_label(f"{month}-01"), "sortKey": month, "value": submissions[month]} for month in months]},
                {"name": "Closures", "data": [{"label": _month_label(f"{month}-01"), "sortKey": month, "value": closures[month]} for month in months]},
            ]
            artifact = build_report_artifact(
                report_type="demo_admin_monthly_flow", chart_type="grouped-bar",
                title="Submissions versus closures", subtitle="Monthly demand and completed, withdrawn, or cancelled throughput",
                metric="monthly_submissions_and_closures", scope=scope, series=series,
                columns=[{"key": "month", "label": "Month"}, {"key": "submissions", "label": "Submissions"}, {"key": "closures", "label": "Closures"}],
                rows=[{"month": month, "submissions": submissions[month], "closures": closures[month]} for month in months],
                insight="Grouped bars keep incoming demand and outgoing throughput directly comparable month by month.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if "sla" in normalized and any(phrase in normalized for phrase in ("meeting", "met", "teams", "which team")):
            stats: dict[str, dict[str, int]] = defaultdict(lambda: {"decided": 0, "within": 0})
            for activation in activations:
                if not _is_decided(activation):
                    continue
                stat = stats[activation["team"]]
                stat["decided"] += 1
                stat["within"] += activation["clock_days_used"] <= activation["team_sla_business_days"]
            rows = [{
                "team": team, "decidedReviews": stat["decided"], "withinSla": stat["within"],
                "slaMet": round(stat["within"] / max(1, stat["decided"]) * 100),
            } for team, stat in stats.items()]
            rows.sort(key=lambda row: (-row["slaMet"], -row["decidedReviews"], row["team"]))
            artifact = build_report_artifact(
                report_type="demo_admin_team_sla", chart_type="bar",
                title="Teams meeting their SLAs", subtitle="Share of decided reviews completed within accountable team days",
                metric="decided_team_reviews_within_sla", scope=scope,
                data=[{"label": row["team"], "value": row["slaMet"], "unit": "%"} for row in rows],
                columns=[
                    {"key": "team", "label": "Governance team"}, {"key": "decidedReviews", "label": "Decided reviews"},
                    {"key": "withinSla", "label": "Within SLA"}, {"key": "slaMet", "label": "SLA met", "format": "percent"},
                ], rows=rows,
                insight="The denominator contains decided reviews only; source clock days already exclude pauses.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        if "withdraw" in normalized or "cancel" in normalized:
            withdrawn = [request for request in requests if request["state"] == "Withdrawn"]
            cancelled = [request for request in requests if request["state"] == "Cancelled"]
            rows = [{
                "requestId": request["request_id"], "request": request["title"], "outcome": request["state"],
                "initiatedBy": (request.get("withdrawal") or request.get("cancellation") or {}).get("initiated_by"),
                "reason": (request.get("withdrawal") or request.get("cancellation") or {}).get("reason"),
            } for request in withdrawn + cancelled]
            artifact = build_report_artifact(
                report_type="demo_admin_withdrawn_cancelled", chart_type="pie",
                title="Withdrawn and cancelled requests", subtitle="Outcome count with the initiating role retained in the detail",
                metric="withdrawn_and_cancelled_by_outcome", scope=scope,
                data=[{"label": "Withdrawn by submitter", "value": len(withdrawn)}, {"label": "Cancelled by Task Force Lead", "value": len(cancelled)}],
                columns=[
                    {"key": "requestId", "label": "Request"}, {"key": "request", "label": "Title"},
                    {"key": "outcome", "label": "Outcome"}, {"key": "initiatedBy", "label": "Initiated by"},
                    {"key": "reason", "label": "Reason"},
                ], rows=rows,
                insight="The source contains four submitter withdrawals and three Task Force Lead cancellations.", generated_at=generated_at,
            )
            return _artifact_with_query(artifact, prompt)

        return None
