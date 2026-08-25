import base64
import http.client
import json
import os
from decimal import Decimal
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from govhub.workspace.services.agentic_reporting import agentic_reporting_configured
from govhub.workspace.schemas import (
    AdminPersonCreateInput,
    AdminPersonUpdateInput,
    AdminPolicyInput,
    AdminQuestionLibraryInput,
    AdminQuestionsInput,
    AdminSlaInput,
    AdminTeamCreateInput,
    AdminTeamMembersInput,
    AdminTieredSlaInput,
    AdminTriggerMappingInput,
    AssistantReportRenderInput,
    AssistantInput,
    ClarificationInput,
    ClarificationResponseInput,
    FinalDecisionInput,
    LoginInput,
    RemediationInput,
    TaskForceAssistantInput,
    TaskForceAssignmentPreviewInput,
    TaskForceCancelInput,
    TaskForceHoldInput,
    TaskForceInterventionInput,
    TaskForceMeetingInput,
    TaskForceMinutesInput,
    TaskForceReleaseInput,
    TaskForceReportRenderInput,
    TaskForceTransferInput,
    TeamDecisionInput,
)
from govhub.workspace.services.admin import ApiError, GovHubService, now_iso
from govhub.workspace.store.table import create_table
from govhub.workspace.services.taskforce import TaskForceService


TABLE = create_table()
SERVICE = GovHubService(TABLE)
TASKFORCE = TaskForceService(SERVICE)

# --- Task Force Lead consolidation ------------------------------------------
#
# Historically Task Force Lead lived entirely in this service, over its own
# JSON-table store — a REQUEST# entity was only ever written by the two seed
# functions in service.py/taskforce_service.py, never by real Submitter/
# Reviewer traffic (that flows through the completely separate /api/ux/*
# relay into backend/'s own SQLite). So a real, non-demo dispatched request
# was never visible to a Task Force Lead at all before this.
#
# Rather than reimplementing the four seeded demo portfolio requests inside
# backend/'s schema — they're synthetic fixtures with fields (case context,
# hand-placed clock states, a pre-baked hold) that schema has no column for,
# and porting them would risk them silently drifting from what a Task Force
# Lead already recognizes — they stay served natively, exactly as before.
# Every REAL request now gets a Task Force Lead assignment and full action
# set from backend/'s consolidated app/taskforce module, reached the same
# way /api/ux/* already reaches backend/ for Submitter/Reviewer: a
# server-to-server relay, authenticated once here.


def _is_local_taskforce_request(request_id: str) -> bool:
    """True only for the handful of seeded demo requests — everything else
    (every request a real Submitter dispatched) is relayed."""
    return TABLE.get(f"REQUEST#{request_id}", "META") is not None


def _taskforce_engine_actor(user: dict[str, Any]) -> str:
    # effective_lead_user_id, not user_id: a Domain Lead (TFL-04) relays as the
    # Task Force Lead they mirror, so the consolidated engine returns that
    # lead's real dispatched requests. A Domain Lead's own id owns nothing in
    # backend/, so relaying it verbatim would return an empty portfolio while
    # the legacy demo half still showed the mirrored lead's items -- one screen,
    # two different answers.
    return f"taskforce:{SERVICE.effective_lead_user_id(user)}"


def _relay_to_taskforce_engine(
    method: str, path: str, actor_id: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Forward a Task Force Lead call to the consolidated backend/ engine —
    the same server /api/ux/* already relays Submitter/Reviewer traffic to
    (see local_server.py's `_send_ux_api`). Implemented directly here rather
    than routed back through local_server.py, since handler.py already has
    everything a relay needs: the resolved user and the parsed request body.
    """
    base = urlsplit(os.getenv("GOVHUB_UX_ENGINE_URL", "http://127.0.0.1:8000"))
    connection_type = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(
        base.hostname or "127.0.0.1",
        base.port,
        timeout=float(os.getenv("GOVHUB_UX_ENGINE_TIMEOUT_SECONDS", "300")),
    )
    headers = {"accept": "application/json", "x-govhub-actor": actor_id}
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    if payload is not None:
        headers["content-type"] = "application/json"
    try:
        connection.request(method, f"{base.path.rstrip('/')}{path}", body=payload, headers=headers)
        upstream = connection.getresponse()
        raw = upstream.read()
        status = upstream.status
    except (OSError, http.client.HTTPException) as error:
        raise ApiError(502, "Task Force engine unavailable") from error
    finally:
        connection.close()
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {}
    if status >= 400:
        raise ApiError(status, (parsed.get("message") if isinstance(parsed, dict) else None) or "Task Force request failed")
    return parsed


STORE_KIND = os.getenv("GOVHUB_STORE", "postgres").lower()
if STORE_KIND == "postgres":
    if not TABLE.find(entity_type="USER"):
        raise RuntimeError(
            "The GovHub PostgreSQL database is empty. Create the native 'govhub' database and run "
            "`.venv/bin/python seed_postgres.py`."
        )
    # SERVICE.seed() is idempotent -- with force=False it only ever upserts
    # accounts (harmless on a live database) and re-creates the primary demo
    # request when NO request rows exist at all. It used to run only on the
    # non-postgres branch, on the assumption seed_postgres.py's one-time
    # import fully covers postgres. That held right up until an admin reset
    # legitimately cleared every request (see app/services/reset_service.py
    # for the equivalent backend/ operation) and the process was restarted:
    # TASKFORCE.seed() -> _prepare_primary_request() unconditionally expects
    # REQ-2026-0182 to already exist and crashes the whole server at import
    # time if it does not. Calling SERVICE.seed() here first is what
    # actually re-bootstraps it, matching the non-postgres branch exactly.
    SERVICE.seed()
    TASKFORCE.seed()
else:
    SERVICE.seed()
    TASKFORCE.seed()


def json_default(value: Any) -> int | float:
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def response(status: int, payload: Any, *, cookies: list[str] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "statusCode": status,
        "headers": {
            "content-type": "application/json; charset=utf-8",
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
        },
        "body": json.dumps(payload, separators=(",", ":"), default=json_default),
        "isBase64Encoded": False,
    }
    if cookies:
        result["cookies"] = cookies
    return result


def request_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ApiError(400, "Invalid JSON body") from error
    if not isinstance(parsed, dict):
        raise ApiError(400, "JSON body must be an object")
    return parsed


def cookie_value(event: dict[str, Any], name: str) -> str | None:
    values = event.get("cookies") or []
    if not values:
        header = (event.get("headers") or {}).get("cookie") or (event.get("headers") or {}).get("Cookie")
        if header:
            values = [header]
    jar = SimpleCookie()
    for value in values:
        jar.load(value)
    return jar[name].value if name in jar else None


def user_from_okta_claims(event: dict[str, Any]) -> dict[str, Any] | None:
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims")
    if not claims:
        return None
    groups = claims.get("groups") or []
    if isinstance(groups, str):
        try:
            groups = json.loads(groups)
        except json.JSONDecodeError:
            groups = [groups]
    role = next((role for group, role in {
        "GovHub-Submitter": "request-owner",
        "GovHub-Reviewer": "expert-reviewer",
        "GovHub-DecisionOwner": "decision-owner",
        "GovHub-TaskForceLead": "taskforce-lead",
        "GovHub-Admin": "administrator",
    }.items() if group in groups), None)
    if not role:
        raise ApiError(403, "Okta identity has no GovHub persona")
    display_name = claims.get("name") or claims.get("preferred_username") or claims.get("email") or claims["sub"]
    user = SERVICE.expand_user({
        "username": claims.get("preferred_username") or claims.get("email") or claims["sub"],
        "name": display_name,
        "password": "",
        "role": role,
    })
    user.update({"user_id": claims["sub"], "team": claims.get("govhub_team", user["team"])})
    return user


def authenticated_user(event: dict[str, Any]) -> dict[str, Any]:
    return user_from_okta_claims(event) or SERVICE.authenticate(cookie_value(event, "govhub_session"))


def dashboard_payload(user: dict[str, Any]) -> dict[str, Any]:
    """Build the role-aware command center shared by every authenticated persona."""
    role = user["role"]
    role_workspace = {
        "request-owner": {"id": "submitter", "label": "Submitter workspace", "description": "Respond to clarifications and track governance requests.", "route": "/submitter/", "countLabel": "open clarifications"},
        "expert-reviewer": {"id": "reviewer", "label": "Reviewer workspace", "description": "Complete assigned governance reviews.", "route": "/reviewer/", "countLabel": "assigned"},
        "decision-owner": {"id": "reviewer", "label": "Decision workspace", "description": "Record final accountable governance outcomes.", "route": "/decisions/", "countLabel": "final decisions"},
        "taskforce-lead": {"id": "taskforce", "label": "Task Force Lead workspace", "description": "Coordinate your assigned portfolio and reporting.", "route": "/taskforce/", "countLabel": "need attention"},
        # Same workspace and route as the lead they mirror (TFL-04) -- only the
        # description differs, because the screens are identical and every
        # action on them is refused server-side.
        "domain-lead": {"id": "taskforce", "label": "Task Force Lead workspace", "description": "View the assigned portfolio and reporting. Read only.", "route": "/taskforce/", "countLabel": "need attention"},
        "administrator": {"id": "admin", "label": "Administration workspace", "description": "Manage governed configuration and demo controls.", "route": "/admin/", "countLabel": "available actions"},
    }
    workspace_id = user.get("workspace_id")
    assigned = role_workspace.get(role) if role_workspace.get(role, {}).get("id") == workspace_id else None
    if not assigned:
        raise ApiError(403, "No GovHub workspace is assigned to this user role")
    workspaces = [{**assigned, "accessible": True, "count": 0}]
    by_id = {workspace["id"]: workspace for workspace in workspaces}
    work_items: list[dict[str, Any]] = []
    clarification_count = 0
    decision_count = 0

    if role == "request-owner":
        clarifications = SERVICE.open_clarifications(user)
        clarification_count = len(clarifications)
        by_id["submitter"]["count"] = clarification_count
        for item in clarifications:
            work_items.append({
                "id": item["request_id"], "title": item["title"], "workspace": "submitter",
                "meta": f"{item['team_name']} · Request owner", "detail": item["question"],
                "status": "Clarification requested", "timing": item["asked_at"], "attention": True,
            })

    if role == "expert-reviewer":
        queue = SERVICE.reviewer_queue(user)
        open_queue = [item for item in queue if item["status"] != "DECIDED"]
        by_id["reviewer"]["count"] = len(open_queue)
        for item in open_queue:
            work_items.append({
                "id": item["request_id"], "title": item["title"], "workspace": "reviewer",
                "meta": f"{item['team_name']} · {item['risk_tier']} risk", "detail": f"{item['open_clarifications']} open clarification(s)" if item["open_clarifications"] else "Assigned governance review",
                "status": item["status"].replace("_", " ").title(), "timing": item.get("due_date"),
                "attention": item["status"] in {"NOTIFIED", "CLARIFICATION_REQUESTED"},
            })

    if role == "decision-owner":
        decisions = SERVICE.decision_queue(user)
        decision_count = len(decisions)
        if role == "decision-owner":
            by_id["reviewer"]["count"] = decision_count
            by_id["reviewer"]["countLabel"] = "final decisions"
        for item in decisions:
            work_items.append({
                "id": item["request_id"], "title": item["title"], "workspace": "reviewer",
                "meta": f"{item['business_unit']} · Decision owner", "detail": "All governance teams have recorded outcomes",
                "status": "Final decision ready", "timing": item.get("overall_due_date"), "attention": True,
            })

    if role in {"taskforce-lead", "domain-lead"}:
        portfolio = TASKFORCE.portfolio(user)
        attention = [item for item in portfolio if any(flag in item["flags"] for flag in ("overdue", "inactive", "repeat")) or (item.get("meeting") or {}).get("status") == "NEEDS_SCHEDULING"]
        by_id["taskforce"]["count"] = len(attention)
        for item in attention:
            work_items.append({
                "id": item["id"], "title": item["title"], "workspace": "taskforce",
                "meta": f"{item['holding']['label']} · {item['riskTier']} risk", "detail": " · ".join(item["flags"]) or "Portfolio coordination",
                "status": "Needs attention", "timing": item["overallClock"].get("dueAt"), "attention": True,
            })

    if role == "administrator":
        by_id["admin"]["count"] = 1
        by_id["admin"]["countLabel"] = "demo control"

    return {
        "generatedAt": now_iso(),
        "workspaces": workspaces,
        "metrics": {
            "activeWork": len(work_items),
            "needsAttention": sum(1 for item in work_items if item["attention"]),
            "clarifications": clarification_count,
            "decisions": decision_count,
        },
        "notifications": [
            {"title": item["status"], "detail": item["title"], "workspace": item["workspace"], "id": item["id"]}
            for item in work_items[:3]
        ],
    }


def route(event: dict[str, Any]) -> dict[str, Any]:
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method") or event.get("httpMethod") or "GET"
    method = method.upper()
    path = event.get("rawPath") or event.get("path") or "/"

    if method == "GET" and path == "/api/health":
        return response(200, {
            "ok": True,
            "service": "govhub-unified-role-api",
            "runtime": "python",
            "store": os.getenv("GOVHUB_STORE", "postgres"),
            "agenticReporting": "gemini" if agentic_reporting_configured() else "deterministic-fallback",
        })

    if method == "POST" and path == "/api/auth/login":
        values = LoginInput.model_validate(request_body(event))
        token, user, expires_at = SERVICE.login(values.username, values.password)
        return response(200, {"user": user, "expiresAt": expires_at}, cookies=[f"govhub_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800"])

    if method == "POST" and path == "/api/auth/logout":
        SERVICE.logout(cookie_value(event, "govhub_session"))
        return response(200, {"ok": True}, cookies=["govhub_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"])

    if method == "GET" and path == "/api/auth/me":
        return response(200, {"user": SERVICE.public_user(authenticated_user(event))})

    user = authenticated_user(event)

    if method == "GET" and path == "/api/assistant/context":
        # Domain Leads get the same GovAI scope description as the lead they
        # mirror -- reporting is a read, and SERVICE.role_assistant_context()
        # below has no branch for this role (it 403s on an unknown one).
        if user["role"] in {"taskforce-lead", "domain-lead"}:
            portfolio = TASKFORCE.portfolio(user)
            reporting_count = len(TASKFORCE.demo_reporting.requests()) if TASKFORCE.demo_reporting.available else len(portfolio)
            return response(200, {
                "label": "GovAI",
                "scope": "Only requests assigned to your Task Force Lead portfolio",
                "introduction": f"Tell me what you want to see. I can build a live report from {reporting_count} governed reporting records in your Task Force Lead scope.",
                "suggestions": [
                    "Create a pie chart report of overdue requests by current holder.",
                    "Create a bar graph report of requests with only one team left to approve.",
                    "Create a bar graph report of teams with the most open reviews.",
                ],
            })
        return response(200, SERVICE.role_assistant_context(user))

    if method == "POST" and path == "/api/assistant":
        values = TaskForceAssistantInput.model_validate(request_body(event))
        history = [turn.model_dump(by_alias=True) for turn in values.history]
        if user["role"] in {"taskforce-lead", "domain-lead"}:
            result = TASKFORCE.assistant_response(user, values.message, history)
            result["context"] = {
                "label": "GovAI",
                "scope": "Only requests assigned to your Task Force Lead portfolio",
            }
            return response(200, result)
        return response(200, SERVICE.role_assistant_response(user, values.message, history))

    if method == "POST" and path == "/api/assistant/reports/render":
        SERVICE.require_role(user, "taskforce-lead", "administrator")
        values = AssistantReportRenderInput.model_validate(request_body(event))
        artifact = SERVICE.demo_reporting.artifact_for_spec(
            values.report_spec,
            values.message,
            values.chart_type,
            user["role"],
        )
        return response(200, {
            "reply": f"Refreshed “{artifact['title']}” from allow-listed non-confidential PostgreSQL reporting data.",
            "blocks": [{"type": "chart", "artifact": artifact}],
            "action": "report",
        })

    if method == "GET" and path == "/api/dashboard":
        return response(200, dashboard_payload(user))

    if method == "GET" and path == "/api/admin/users":
        return response(200, {"items": SERVICE.admin_users(user)})

    if method == "POST" and path == "/api/admin/users":
        values = AdminPersonCreateInput.model_validate(request_body(event))
        return response(201, SERVICE.create_admin_person(user, values.model_dump()))

    if method == "GET" and path == "/api/admin/teams":
        return response(200, {"items": SERVICE.admin_teams(user)})

    if method == "POST" and path == "/api/admin/teams":
        values = AdminTeamCreateInput.model_validate(request_body(event))
        return response(201, SERVICE.create_admin_team(
            user, values.name, values.default_days, values.sla_unit,
        ))

    if method == "GET" and path == "/api/admin/trigger-mapping":
        return response(200, SERVICE.admin_trigger_mapping(user))

    if method == "POST" and path == "/api/admin/questions":
        values = AdminQuestionLibraryInput.model_validate(request_body(event))
        return response(201, SERVICE.add_admin_question(user, values.text))

    if method == "GET" and path == "/api/reviewer/queue":
        return response(200, {"items": SERVICE.reviewer_queue(user)})

    if method == "GET" and path == "/api/submitter/clarifications":
        return response(200, {"items": SERVICE.open_clarifications(user)})

    if method == "GET" and path == "/api/submitter/requests":
        return response(200, {"items": SERVICE.submitter_requests(user)})

    if method == "GET" and path == "/api/decision/requests":
        return response(200, {"items": SERVICE.decision_queue(user)})

    if method == "GET" and path == "/api/taskforce/portfolio":
        # Demo items first (native — TASKFORCE.portfolio already enforces the
        # taskforce-lead role), then every real, dispatched request from the
        # consolidated engine. Two calls because they are genuinely two
        # stores with no overlap: the four seeded requests can never appear
        # in backend/'s answer, and a real request can never appear in this
        # service's own JSON-table store (see the module docstring above).
        demo_items = TASKFORCE.portfolio(user)
        relayed = _relay_to_taskforce_engine("GET", "/taskforce/portfolio", _taskforce_engine_actor(user))
        return response(200, {"items": [*relayed.get("items", []), *demo_items]})

    if method == "GET" and path == "/api/taskforce/leads":
        return response(200, {"items": TASKFORCE.leads(user)})

    if method == "GET" and path == "/api/taskforce/reports":
        return response(200, TASKFORCE.reports(user))

    if method == "GET" and path == "/api/taskforce/notifications":
        return response(200, {"items": TASKFORCE.notifications(user)})

    if method == "GET" and path == "/api/taskforce/configuration":
        return response(200, TASKFORCE.configuration(user))

    if method == "POST" and path == "/api/taskforce/assistant":
        values = TaskForceAssistantInput.model_validate(request_body(event))
        return response(200, TASKFORCE.assistant_response(
            user, values.message, [turn.model_dump(by_alias=True) for turn in values.history],
        ))

    if method == "POST" and path == "/api/taskforce/reports/render":
        values = TaskForceReportRenderInput.model_validate(request_body(event))
        return response(200, TASKFORCE.render_agentic_report(user, values.message, values.plan))

    if method == "POST" and path == "/api/taskforce/assignment-preview":
        values = TaskForceAssignmentPreviewInput.model_validate(request_body(event))
        SERVICE.require_role(user, "taskforce-lead", "administrator")
        return response(200, TASKFORCE.resolve_assignment(values.primary_lob_bu, values.additional_lob_bus))

    if method == "POST" and path == "/api/reviewer/assistant":
        values = AssistantInput.model_validate(request_body(event))
        return response(200, {"reply": SERVICE.assistant(user, values.request_id, values.message)})

    parts = [part for part in path.split("/") if part]
    if len(parts) == 4 and parts[:3] == ["api", "admin", "users"] and method == "PUT":
        values = AdminPersonUpdateInput.model_validate(request_body(event))
        return response(200, SERVICE.update_admin_person(user, parts[3], values.model_dump()))

    if len(parts) == 4 and parts[:3] == ["api", "admin", "trigger-mapping"] and method == "PUT":
        values = AdminTriggerMappingInput.model_validate(request_body(event))
        return response(200, SERVICE.update_admin_trigger_mapping(user, parts[3], values.question_ids))

    if len(parts) == 4 and parts[:3] == ["api", "admin", "teams"] and method == "GET":
        return response(200, SERVICE.admin_team(user, parts[3]))

    if len(parts) == 5 and parts[:3] == ["api", "admin", "teams"] and parts[4] == "policies":
        team_id = parts[3]
        if method == "GET":
            return response(200, {"items": SERVICE.admin_policies(user, team_id)})
        if method == "POST":
            values = AdminPolicyInput.model_validate(request_body(event))
            return response(201, SERVICE.save_admin_policy(user, team_id, values.title, str(values.url)))

    if len(parts) == 6 and parts[:3] == ["api", "admin", "teams"] and parts[4] == "policies":
        team_id, policy_id = parts[3], parts[5]
        if method == "PUT":
            values = AdminPolicyInput.model_validate(request_body(event))
            return response(200, SERVICE.save_admin_policy(user, team_id, values.title, str(values.url), policy_id))
        if method == "DELETE":
            SERVICE.delete_admin_policy(user, team_id, policy_id)
            return response(200, {"ok": True})

    if len(parts) == 5 and parts[:3] == ["api", "admin", "teams"] and method == "PUT":
        team_id, section = parts[3], parts[4]
        if section == "questions":
            values = AdminQuestionsInput.model_validate(request_body(event))
            return response(200, SERVICE.update_admin_team_questions(
                user,
                team_id,
                [question.model_dump() for question in values.questions],
            ))
        if section == "sla":
            values = AdminSlaInput.model_validate(request_body(event))
            return response(200, SERVICE.update_admin_team_sla(user, team_id, values.days))
        if section == "tiered-sla":
            values = AdminTieredSlaInput.model_validate(request_body(event))
            return response(200, SERVICE.update_admin_team_tiered_sla(
                user, team_id, values.default_days,
                {"LOW": values.low, "MEDIUM": values.medium, "HIGH": values.high},
                values.sla_unit,
            ))
        if section == "members":
            values = AdminTeamMembersInput.model_validate(request_body(event))
            return response(200, SERVICE.update_admin_team_members(
                user, team_id, values.usernames, values.product_manager_username,
            ))

    if len(parts) == 4 and parts[:3] == ["api", "taskforce", "requests"] and method == "GET":
        request_id = parts[3]
        if _is_local_taskforce_request(request_id):
            return response(200, TASKFORCE.request_detail(user, request_id))
        # A GET: Domain Leads read the mirrored lead's requests (TFL-04). The
        # POST block below stays taskforce-lead only, which is what keeps this
        # read-only.
        SERVICE.require_role(user, "taskforce-lead", "domain-lead")
        return response(
            200, _relay_to_taskforce_engine("GET", f"/taskforce/requests/{request_id}", _taskforce_engine_actor(user))
        )

    if (
        len(parts) == 6
        and parts[:3] == ["api", "taskforce", "requests"]
        and parts[4:6] == ["minutes", "file"]
        and method == "GET"
    ):
        # Reading meeting minutes is a read, so a Domain Lead gets it on the
        # same terms as the request detail above.
        SERVICE.require_role(user, "taskforce-lead", "domain-lead")
        return response(200, _relay_to_taskforce_engine(
            "GET", f"/taskforce/requests/{parts[3]}/minutes/file", _taskforce_engine_actor(user)
        ))

    if len(parts) == 5 and parts[:3] == ["api", "taskforce", "requests"] and method == "POST":
        request_id, action = parts[3], parts[4]
        if _is_local_taskforce_request(request_id):
            if action == "transfer":
                values = TaskForceTransferInput.model_validate(request_body(event))
                return response(200, TASKFORCE.transfer(user, request_id, values.group_id, values.reason))
            if action == "hold":
                values = TaskForceHoldInput.model_validate(request_body(event))
                return response(200, TASKFORCE.hold(user, request_id, values.reason, values.note))
            if action == "release":
                values = TaskForceReleaseInput.model_validate(request_body(event))
                return response(200, TASKFORCE.release(user, request_id, values.note))
            if action == "cancel":
                values = TaskForceCancelInput.model_validate(request_body(event))
                return response(200, TASKFORCE.cancel(user, request_id, values.reason, values.note))
            if action == "meeting":
                values = TaskForceMeetingInput.model_validate(request_body(event))
                scheduled_at = values.scheduled_at.isoformat().replace("+00:00", "Z")
                return response(200, TASKFORCE.meeting(user, request_id, scheduled_at, values.meeting_type, values.summary, values.attachment_name))
            if action == "interventions":
                values = TaskForceInterventionInput.model_validate(request_body(event))
                return response(200, TASKFORCE.intervene(user, request_id, values.intervention_type, values.team, values.message))
        else:
            SERVICE.require_role(user, "taskforce-lead")
            actor_id = _taskforce_engine_actor(user)
            relay_path = f"/taskforce/requests/{request_id}/{action}"
            if action == "transfer":
                values = TaskForceTransferInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine(
                    "POST", relay_path, actor_id, {"groupId": values.group_id, "reason": values.reason}
                ))
            if action == "hold":
                values = TaskForceHoldInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine(
                    "POST", relay_path, actor_id, {"reason": values.reason, "note": values.note}
                ))
            if action == "release":
                values = TaskForceReleaseInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine("POST", relay_path, actor_id, {"note": values.note}))
            if action == "cancel":
                values = TaskForceCancelInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine(
                    "POST", relay_path, actor_id, {"reason": values.reason, "note": values.note}
                ))
            if action == "meeting":
                values = TaskForceMeetingInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine("POST", relay_path, actor_id, {
                    "scheduledAt": values.scheduled_at.isoformat().replace("+00:00", "Z"),
                    "meetingType": values.meeting_type,
                    "summary": values.summary,
                    "attachmentName": values.attachment_name,
                }))
            if action == "minutes":
                values = TaskForceMinutesInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine("POST", relay_path, actor_id, {
                    "notes": values.notes,
                    "attachmentName": values.attachment_name,
                    "attachmentBase64": values.attachment_base64,
                }))
            if action == "interventions":
                values = TaskForceInterventionInput.model_validate(request_body(event))
                return response(200, _relay_to_taskforce_engine("POST", relay_path, actor_id, {
                    "type": values.intervention_type,
                    "team": values.team,
                    "message": values.message,
                }))

    if len(parts) >= 4 and parts[:3] == ["api", "reviewer", "requests"]:
        request_id = parts[3]
        if len(parts) == 4 and method == "GET":
            return response(200, SERVICE.snapshot(user, request_id))
        if len(parts) == 5 and parts[4] == "start" and method == "POST":
            return response(200, SERVICE.start_review(user, request_id))
        if len(parts) == 5 and parts[4] == "clarifications" and method == "POST":
            values = ClarificationInput.model_validate(request_body(event))
            return response(201, SERVICE.ask_clarification(user, request_id, values.question))
        if len(parts) == 5 and parts[4] == "decision" and method == "POST":
            values = TeamDecisionInput.model_validate(request_body(event))
            return response(200, SERVICE.decide(user, request_id, values.decision, values.rationale))
        if len(parts) == 5 and parts[4] == "audit" and method == "GET":
            snapshot = SERVICE.snapshot(user, request_id)
            return response(200, {"requestId": request_id, "events": list(reversed(snapshot["auditEvents"]))})

    if len(parts) == 5 and parts[:3] == ["api", "reviewer", "clarifications"] and parts[4] == "respond" and method == "POST":
        values = ClarificationResponseInput.model_validate(request_body(event))
        return response(200, SERVICE.answer_clarification(user, parts[3], values.answer))

    if len(parts) == 5 and parts[:3] == ["api", "submitter", "requests"] and parts[4] == "resubmit" and method == "POST":
        values = RemediationInput.model_validate(request_body(event))
        return response(200, SERVICE.resubmit_after_rejection(user, parts[3], values.response))

    if len(parts) == 4 and parts[:3] == ["api", "decision", "requests"] and method == "POST":
        values = FinalDecisionInput.model_validate(request_body(event))
        return response(200, SERVICE.final_decision(user, parts[3], values.decision, values.rationale))

    if method == "POST" and path == "/api/demo/reset":
        SERVICE.require_role(user, "administrator")
        if STORE_KIND == "postgres":
            raise ApiError(409, "The PostgreSQL demo is reset through its database seed, not application code")
        SERVICE.seed(force=True)
        TASKFORCE.seed()
        return response(200, {"ok": True})

    raise ApiError(404, "API route not found")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    try:
        return route(event)
    except ValidationError as error:
        details = error.errors(include_url=False, include_context=False)
        readable = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in details[:3]
        )
        return response(400, {"error": readable or "Validation failed", "details": details})
    except ApiError as error:
        return response(error.status, {"error": str(error)})
    except Exception:
        return response(500, {"error": "Internal server error"})
