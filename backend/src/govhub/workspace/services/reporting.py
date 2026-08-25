"""Renderer-independent reporting contracts shared by every GovAI persona."""

from __future__ import annotations

import uuid
import re
from datetime import datetime, timezone
from typing import Any


UTC = timezone.utc
CLOSED_STATUSES = {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}

# GovAI may select a chart type, but the actual UI always comes from one of
# these application-owned templates. No model output is ever rendered as code.
REPORT_TEMPLATES: dict[str, dict[str, str]] = {
    "ticker": {"templateId": "metric-ticker", "layoutSize": "ticker"},
    "bar": {"templateId": "ranked-bars", "layoutSize": "medium"},
    "deadline": {"templateId": "deadline-bars", "layoutSize": "medium"},
    "timeline": {"templateId": "timeline-bars", "layoutSize": "medium"},
    "donut": {"templateId": "distribution-donut", "layoutSize": "small"},
    "pie": {"templateId": "distribution-pie", "layoutSize": "medium"},
    "line": {"templateId": "trend-line", "layoutSize": "medium"},
    "multi-line": {"templateId": "multi-trend-line", "layoutSize": "medium"},
    "progress": {"templateId": "progress-bars", "layoutSize": "narrow"},
    "stacked-bar": {"templateId": "stacked-bars", "layoutSize": "medium"},
    "grouped-bar": {"templateId": "grouped-bars", "layoutSize": "medium"},
    "dashboard": {"templateId": "split-summary", "layoutSize": "medium"},
}


REPORT_SQL_BY_METRIC: dict[str, str] = {
    "overdue_requests_by_current_holder": """
SELECT
  COALESCE(payload ->> 'current_holder', 'Unassigned') AS current_holder,
  COUNT(*) AS overdue_requests
FROM govhub_items
WHERE entity_type = 'REPORTING_REQUEST'
  AND payload ->> 'state' LIKE 'Open%'
  AND (payload ->> 'request_due_date')::date < DATE '2026-08-12'
GROUP BY COALESCE(payload ->> 'current_holder', 'Unassigned')
ORDER BY overdue_requests DESC, current_holder;
""".strip(),
    "requests_with_one_undecided_team": """
WITH open_requests AS (
  SELECT payload ->> 'request_id' AS request_id, payload ->> 'title' AS title
  FROM govhub_items
  WHERE entity_type = 'REPORTING_REQUEST'
    AND payload ->> 'state' LIKE 'Open%'
), team_status AS (
  SELECT
    payload ->> 'request_id' AS request_id,
    COUNT(*) FILTER (WHERE payload ->> 'state' NOT LIKE 'Decided%') AS teams_remaining,
    COUNT(*) FILTER (WHERE payload ->> 'decision' = 'Approved') AS teams_approved,
    MAX(payload ->> 'team') FILTER (WHERE payload ->> 'state' NOT LIKE 'Decided%') AS remaining_team
  FROM govhub_items
  WHERE entity_type = 'REPORTING_TEAM_ACTIVATION'
  GROUP BY payload ->> 'request_id'
)
SELECT r.request_id, r.title, t.teams_approved, t.teams_remaining, t.remaining_team
FROM open_requests r
JOIN team_status t USING (request_id)
WHERE t.teams_remaining = 1
ORDER BY r.request_id;
""".strip(),
    "open_reviews_by_team": """
SELECT payload ->> 'team' AS governance_team, COUNT(*) AS open_reviews
FROM govhub_items
WHERE entity_type = 'REPORTING_TEAM_ACTIVATION'
  AND payload ->> 'state' NOT LIKE 'Decided%'
  AND payload ->> 'request_id' IN (
    SELECT payload ->> 'request_id'
    FROM govhub_items
    WHERE entity_type = 'REPORTING_REQUEST'
      AND payload ->> 'state' LIKE 'Open%'
  )
GROUP BY payload ->> 'team'
ORDER BY open_reviews DESC, governance_team
LIMIT 8;
""".strip(),
    "submitter_held_requests_by_tf_lead_group": """
SELECT payload ->> 'assigned_tf_lead_group' AS task_force_lead_group,
       COUNT(*) AS requests_waiting_on_submitter
FROM govhub_items
WHERE entity_type = 'REPORTING_REQUEST'
  AND payload ->> 'state' LIKE 'Open%'
  AND payload ->> 'current_holder' = 'Submitter'
GROUP BY payload ->> 'assigned_tf_lead_group'
ORDER BY requests_waiting_on_submitter DESC, task_force_lead_group;
""".strip(),
    "open_team_reviews_at_80_percent_sla": """
SELECT
  payload ->> 'request_id' AS request_id,
  payload ->> 'team' AS governance_team,
  (payload ->> 'clock_days_used')::numeric AS clock_days_used,
  (payload ->> 'team_sla_business_days')::numeric AS team_sla_business_days,
  ROUND(100 * (payload ->> 'clock_days_used')::numeric /
        NULLIF((payload ->> 'team_sla_business_days')::numeric, 0)) AS sla_used_percent
FROM govhub_items
WHERE entity_type = 'REPORTING_TEAM_ACTIVATION'
  AND payload ->> 'state' NOT LIKE 'Decided%'
  AND (payload ->> 'clock_days_used')::numeric >=
      0.8 * (payload ->> 'team_sla_business_days')::numeric
ORDER BY sla_used_percent DESC, request_id, governance_team;
""".strip(),
    "open_requests_by_aging_bucket": """
WITH open_requests AS (
  SELECT DATE '2026-08-12' - (payload ->> 'submitted_date')::date AS age_days
  FROM govhub_items
  WHERE entity_type = 'REPORTING_REQUEST'
    AND payload ->> 'state' LIKE 'Open%'
)
SELECT CASE
         WHEN age_days <= 30 THEN '0–30 days'
         WHEN age_days <= 60 THEN '31–60 days'
         WHEN age_days <= 90 THEN '61–90 days'
         ELSE '90+ days'
       END AS aging_bucket,
       COUNT(*) AS open_requests
FROM open_requests
GROUP BY aging_bucket
ORDER BY MIN(age_days);
""".strip(),
    "average_attribution_share_by_month": """
SELECT
  DATE_TRUNC('month', (payload ->> 'submitted_date')::date)::date AS submission_month,
  ROUND(AVG(100 * (payload #>> '{attribution_business_days,submitter}')::numeric /
            NULLIF((payload #>> '{attribution_business_days,total}')::numeric, 0))) AS submitter_percent,
  ROUND(AVG(100 * (payload #>> '{attribution_business_days,governance_teams}')::numeric /
            NULLIF((payload #>> '{attribution_business_days,total}')::numeric, 0))) AS governance_team_percent,
  ROUND(AVG(100 * (payload #>> '{attribution_business_days,task_force_lead}')::numeric /
            NULLIF((payload #>> '{attribution_business_days,total}')::numeric, 0))) AS task_force_lead_percent
FROM govhub_items
WHERE entity_type = 'REPORTING_REQUEST'
  AND payload ->> 'state' = 'Closed - Complete'
GROUP BY submission_month
ORDER BY submission_month;
""".strip(),
    "monthly_submissions_and_closures": """
WITH submissions AS (
  SELECT DATE_TRUNC('month', (payload ->> 'submitted_date')::date)::date AS month,
         COUNT(*) AS submissions
  FROM govhub_items
  WHERE entity_type = 'REPORTING_REQUEST'
  GROUP BY month
), closures AS (
  SELECT DATE_TRUNC('month', (payload ->> 'closed_date')::date)::date AS month,
         COUNT(*) AS closures
  FROM govhub_items
  WHERE entity_type = 'REPORTING_REQUEST'
    AND NULLIF(payload ->> 'closed_date', '') IS NOT NULL
  GROUP BY month
)
SELECT COALESCE(s.month, c.month) AS month,
       COALESCE(s.submissions, 0) AS submissions,
       COALESCE(c.closures, 0) AS closures
FROM submissions s
FULL OUTER JOIN closures c USING (month)
ORDER BY month;
""".strip(),
    "decided_team_reviews_within_sla": """
SELECT
  payload ->> 'team' AS governance_team,
  COUNT(*) AS decided_reviews,
  COUNT(*) FILTER (
    WHERE (payload ->> 'clock_days_used')::numeric <=
          (payload ->> 'team_sla_business_days')::numeric
  ) AS within_sla,
  ROUND(100.0 * COUNT(*) FILTER (
    WHERE (payload ->> 'clock_days_used')::numeric <=
          (payload ->> 'team_sla_business_days')::numeric
  ) / NULLIF(COUNT(*), 0)) AS sla_met_percent
FROM govhub_items
WHERE entity_type = 'REPORTING_TEAM_ACTIVATION'
  AND payload ->> 'state' LIKE 'Decided%'
GROUP BY payload ->> 'team'
ORDER BY sla_met_percent DESC, decided_reviews DESC, governance_team;
""".strip(),
    "withdrawn_and_cancelled_by_outcome": """
SELECT
  payload ->> 'state' AS outcome,
  COALESCE(payload #>> '{withdrawal,initiated_by}',
           payload #>> '{cancellation,initiated_by}') AS initiated_by,
  COUNT(*) AS requests
FROM govhub_items
WHERE entity_type = 'REPORTING_REQUEST'
  AND payload ->> 'state' IN ('Withdrawn', 'Cancelled')
GROUP BY outcome, initiated_by
ORDER BY outcome, initiated_by;
""".strip(),
}


REPORT_AGGREGATION_BY_METRIC: dict[str, str] = {
    "overdue_requests_by_current_holder": """
overdue = [
    request for request in open_requests
    if date.fromisoformat(request["request_due_date"]) < DEMO_AS_OF
]
overdue.sort(key=lambda item: item["request_due_date"])
holder_counts = Counter(
    request.get("current_holder") or "Unassigned"
    for request in overdue
)
data = [
    {"label": label, "value": value}
    for label, value in holder_counts.most_common()
]
""".strip(),
    "requests_with_one_undecided_team": """
rows = []
for request in open_requests:
    teams = by_request[request["request_id"]]
    pending = [team for team in teams if not _is_decided(team)]
    if len(pending) != 1:
        continue
    approved = sum(team.get("decision") == "Approved" for team in teams)
    rows.append({
        "requestId": request["request_id"],
        "approved": approved,
        "totalTeams": len(teams),
        "remainingTeam": pending[0]["team"],
        "progress": round(approved / max(1, len(teams)) * 100),
    })
""".strip(),
    "open_reviews_by_team": """
open_ids = {request["request_id"] for request in open_requests}
counts = Counter(
    activation["team"]
    for activation in activations
    if activation["request_id"] in open_ids
    and not _is_decided(activation)
)
data = [
    {"label": label, "value": value}
    for label, value in counts.most_common(8)
]
""".strip(),
    "submitter_held_requests_by_tf_lead_group": """
waiting = [
    request for request in open_requests
    if request.get("current_holder") == "Submitter"
]
lead_counts = Counter(
    request["assigned_tf_lead_group"]
    for request in waiting
)
data = [
    {"label": label, "value": value}
    for label, value in lead_counts.most_common()
]
""".strip(),
    "open_team_reviews_at_80_percent_sla": """
open_ids = {request["request_id"] for request in open_requests}
near_sla = [
    activation for activation in activations
    if activation["request_id"] in open_ids
    and not _is_decided(activation)
    and activation["clock_days_used"]
        >= activation["team_sla_business_days"] * 0.8
]
near_sla.sort(
    key=lambda item: item["clock_days_used"]
        / max(1, item["team_sla_business_days"]),
    reverse=True,
)
""".strip(),
    "open_requests_by_aging_bucket": """
buckets = Counter()
for request in open_requests:
    age = _days_between(request["submitted_date"])
    bucket = (
        "0–30 days" if age <= 30
        else "31–60 days" if age <= 60
        else "61–90 days" if age <= 90
        else "90+ days"
    )
    buckets[bucket] += 1
ordered = ["0–30 days", "31–60 days", "61–90 days", "90+ days"]
data = [{"label": label, "value": buckets[label]} for label in ordered]
""".strip(),
    "average_attribution_share_by_month": """
by_month = defaultdict(list)
for request in requests:
    if request["state"] == "Closed - Complete":
        by_month[request["submitted_date"][:7]].append(request)

series = []
for name, key in (
    ("Submitters", "submitter"),
    ("Governance teams", "governance_teams"),
    ("Task Force Lead", "task_force_lead"),
):
    points = []
    for month in sorted(by_month):
        rows = by_month[month]
        average_share = round(sum(
            row["attribution_business_days"][key]
            / max(1, row["attribution_business_days"]["total"]) * 100
            for row in rows
        ) / max(1, len(rows)))
        points.append({"label": _month_label(f"{month}-01"), "value": average_share})
    series.append({"name": name, "data": points})
""".strip(),
    "monthly_submissions_and_closures": """
submissions = Counter(request["submitted_date"][:7] for request in requests)
closures = Counter(
    request["closed_date"][:7]
    for request in requests
    if request.get("closed_date")
)
months = sorted(set(submissions) | set(closures))
series = [
    {"name": "Submissions", "data": [
        {"label": _month_label(f"{month}-01"), "value": submissions[month]}
        for month in months
    ]},
    {"name": "Closures", "data": [
        {"label": _month_label(f"{month}-01"), "value": closures[month]}
        for month in months
    ]},
]
""".strip(),
    "decided_team_reviews_within_sla": """
stats = defaultdict(lambda: {"decided": 0, "within": 0})
for activation in activations:
    if not _is_decided(activation):
        continue
    stat = stats[activation["team"]]
    stat["decided"] += 1
    stat["within"] += (
        activation["clock_days_used"]
        <= activation["team_sla_business_days"]
    )
rows = [{
    "team": team,
    "decidedReviews": stat["decided"],
    "withinSla": stat["within"],
    "slaMet": round(stat["within"] / max(1, stat["decided"]) * 100),
} for team, stat in stats.items()]
rows.sort(key=lambda row: (-row["slaMet"], -row["decidedReviews"], row["team"]))
""".strip(),
    "withdrawn_and_cancelled_by_outcome": """
withdrawn = [request for request in requests if request["state"] == "Withdrawn"]
cancelled = [request for request in requests if request["state"] == "Cancelled"]
data = [
    {"label": "Withdrawn by submitter", "value": len(withdrawn)},
    {"label": "Cancelled by Task Force Lead", "value": len(cancelled)},
]
rows = [{
    "requestId": request["request_id"],
    "outcome": request["state"],
    "initiatedBy": (
        request.get("withdrawal")
        or request.get("cancellation")
        or {}
    ).get("initiated_by"),
} for request in withdrawn + cancelled]
""".strip(),
}


REPORT_READ_STATEMENT = "SELECT payload FROM govhub_items WHERE payload @> %s ORDER BY pk, sk"


def report_source_package(metric: str) -> dict[str, Any] | None:
    """Describe the real DB reads and deterministic code used for a curated report."""
    aggregation = REPORT_AGGREGATION_BY_METRIC.get(metric)
    compiled_sql = REPORT_SQL_BY_METRIC.get(metric)
    if not aggregation or not compiled_sql:
        return None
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
        "aggregationCode": aggregation,
        "compiledSql": compiled_sql,
        "compiledSqlExecutedDirectly": False,
    }


def report_source_sql(metric: str) -> str:
    """Return the complete SQL representation of a report calculation."""
    return REPORT_SQL_BY_METRIC.get(metric, f"""
SELECT payload
FROM govhub_items
WHERE entity_type IN ('REQUEST', 'TEAM_PACKAGE')
ORDER BY pk, sk;
-- GovHub computes the allow-listed metric: {metric}
""".strip())


def report_template(chart_type: str) -> dict[str, str]:
    return REPORT_TEMPLATES.get(chart_type, REPORT_TEMPLATES["bar"])


def ticker_summary(
    title: str,
    data: list[dict[str, Any]],
    kpis: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build one compact value while retaining grouped rows for hover detail."""
    if kpis:
        primary = kpis[0]
        return {
            "label": primary.get("label") or title,
            "value": primary.get("value", 0),
            "unit": primary.get("unit", ""),
        }
    values = [_number(item.get("value")) for item in data]
    if data and all(item.get("unit") == "%" for item in data):
        return {
            "label": title,
            "value": round(sum(values) / len(values), 1),
            "unit": "%",
        }
    return {"label": title, "value": sum(values), "unit": data[0].get("unit", "") if data else ""}


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


def now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def build_report_artifact(
    *,
    report_type: str,
    chart_type: str,
    title: str,
    subtitle: str,
    metric: str,
    scope: str,
    data: list[dict[str, Any]] | None = None,
    series: list[dict[str, Any]] | None = None,
    kpis: list[dict[str, Any]] | None = None,
    columns: list[dict[str, Any]] | None = None,
    rows: list[dict[str, Any]] | None = None,
    insight: str | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Create a versioned artifact that can be rendered outside the chat.

    ``data`` remains part of the contract for backward-compatible single-series
    bar, line, and donut charts. Rich reports add KPI cards, named series, and a
    supporting detail table without embedding any presentation library details.
    """
    template = report_template(chart_type)
    artifact = {
        "schemaVersion": 2,
        "artifactId": f"ART-{uuid.uuid4().hex[:12].upper()}",
        "reportType": report_type,
        "chartType": chart_type,
        **template,
        "title": title,
        "subtitle": subtitle,
        "insight": insight,
        "kpis": kpis or [],
        "data": data or [],
        "series": series or [],
        "table": {"columns": columns or [], "rows": rows or []},
        "generatedAt": generated_at or now_iso(),
        "source": {"metric": metric, "scope": scope, "system": "PostgreSQL"},
        "sourceSql": report_source_sql(metric),
    }
    source_package = report_source_package(metric)
    if source_package:
        artifact["sourcePackage"] = source_package
    if chart_type == "ticker":
        artifact["ticker"] = ticker_summary(title, artifact["data"], artifact["kpis"])
    return artifact


def apply_visual_preference(artifact: dict[str, Any], prompt: str) -> dict[str, Any]:
    """Honor an explicit visual request without changing the computed metric."""
    normalized = prompt.lower()
    requested = None
    if re.search(r"\b(?:ticker|metric|kpi)\s+pill\b", normalized):
        requested = "ticker"
    elif re.search(r"\bpie(?:\s+(?:chart|graph))?\b", normalized):
        requested = "pie"
    elif re.search(r"\bdonut(?:\s+(?:chart|graph))?\b", normalized):
        requested = "donut"
    elif re.search(r"\b(?:line|trend(?:ing)?)(?:\s+(?:chart|graph))?\b", normalized):
        requested = "line"
    elif re.search(r"\bbar(?:\s+(?:chart|graph))?\b", normalized):
        requested = "bar"
    if not requested:
        return artifact

    updated = {**artifact, "chartType": requested, **report_template(requested), "visualRequested": requested}
    if requested == "ticker":
        updated["ticker"] = ticker_summary(
            updated.get("title", "Report"),
            updated.get("data", []),
            updated.get("kpis", []),
        )
    if requested in {"donut", "pie"} and not updated.get("data"):
        updated["data"] = [
            {
                "label": series.get("name", "Series"),
                "value": sum(_number(point.get("value", 0)) for point in series.get("data", [])),
            }
            for series in updated.get("series", [])
        ]
    return updated


def month_label(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%b")
    except (TypeError, ValueError):
        return str(value)


def days_between(value: str | None, *, now: datetime | None = None) -> int:
    if not value:
        return 0
    try:
        point = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0
    current = now or datetime.now(UTC)
    return max(0, (current.date() - point.date()).days)


def days_until(value: str | None, *, now: datetime | None = None) -> int | None:
    if not value:
        return None
    try:
        point = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    current = now or datetime.now(UTC)
    return (point.date() - current.date()).days


def aging_bucket(age: int) -> str:
    if age <= 15:
        return "0–15 days"
    if age <= 30:
        return "16–30 days"
    if age <= 60:
        return "31–60 days"
    return "61+ days"
