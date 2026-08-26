"""Gemini-backed, role-scoped reporting planner.

The model chooses a constrained report plan. GovHub executes that plan against
the authenticated user's PostgreSQL snapshot, so generated charts never rely
on model-invented values or expose records outside the user's portfolio.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from govhub.workspace.services.reporting import apply_visual_preference, build_report_artifact


ChartType = Literal["ticker", "bar", "pie", "donut", "line", "progress", "deadline", "stacked-bar", "grouped-bar"]
TileSize = Literal["ticker", "small", "medium", "large", "wide", "narrow"]
Metric = Literal[
    "request_count_by_status",
    "request_count_by_risk",
    "request_count_by_type",
    "request_count_by_holder",
    "request_age",
    "request_deadlines",
    "request_approval_progress",
    "team_open_tasks",
    "team_overdue",
    "team_sla_utilization",
    "team_bottleneck",
    "monthly_volume",
    "aging_distribution",
]
ReportFilter = Literal["all", "overdue", "held", "one_approval_left", "due_soon"]
SortOrder = Literal["value_desc", "value_asc", "label_asc", "chronological"]
ConversationAction = Literal["chat", "clarify", "report"]
ConversationIntent = Literal[
    "none",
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
    "dynamic_reporting",
]
ConversationChart = Literal["none", "ticker", "pie", "bar", "line"]
ReportDataset = Literal["requests", "team_activations"]
ReportDimension = Literal[
    "state",
    "current_holder",
    "request_type",
    "primary_lob_bu",
    "assigned_tf_lead_group",
    "aging_bucket",
    "submission_month",
    "closure_month",
    "overdue_status",
    "team",
    "role",
    "team_state",
    "decision",
    "sla_status",
    "decision_month",
]
ReportMeasure = Literal[
    "record_count",
    "average_age_days",
    "average_total_days",
    "average_clock_days",
    "average_sla_utilization",
    "average_paused_days",
]
ReportOperator = Literal["equals", "not_equals", "in"]
DynamicSortOrder = Literal["value_desc", "value_asc", "label_asc", "chronological"]


REQUEST_DIMENSIONS = {
    "state", "current_holder", "request_type", "primary_lob_bu", "assigned_tf_lead_group",
    "aging_bucket", "submission_month", "closure_month", "overdue_status",
}
ACTIVATION_DIMENSIONS = REQUEST_DIMENSIONS | {
    "team", "role", "team_state", "decision", "sla_status", "decision_month",
}
MEASURES_BY_DATASET = {
    "requests": {"record_count", "average_age_days", "average_total_days"},
    "team_activations": {"record_count", "average_clock_days", "average_sla_utilization", "average_paused_days"},
}


class DynamicReportFilter(BaseModel):
    field: ReportDimension
    operator: ReportOperator = "equals"
    values: list[str] = Field(min_length=1, max_length=12)

    model_config = {"extra": "forbid"}


class DynamicReportSpec(BaseModel):
    """Allow-listed report instructions; never executable SQL or UI code."""

    title: str = Field(min_length=3, max_length=90)
    subtitle: str = Field(min_length=3, max_length=180)
    dataset: ReportDataset
    group_by: ReportDimension = Field(alias="groupBy")
    measure: ReportMeasure = "record_count"
    filters: list[DynamicReportFilter] = Field(default_factory=list, max_length=6)
    tooltip_fields: list[ReportDimension] = Field(default_factory=list, alias="tooltipFields", max_length=4)
    sort: DynamicSortOrder = "value_desc"
    limit: int = Field(default=10, ge=2, le=16)

    model_config = {"populate_by_name": True, "extra": "forbid"}

    @model_validator(mode="after")
    def validate_allow_list(self):
        dimensions = REQUEST_DIMENSIONS if self.dataset == "requests" else ACTIVATION_DIMENSIONS
        if self.group_by not in dimensions:
            raise ValueError(f"{self.group_by} is not available for {self.dataset}")
        if self.measure not in MEASURES_BY_DATASET[self.dataset]:
            raise ValueError(f"{self.measure} is not available for {self.dataset}")
        referenced = {item.field for item in self.filters} | set(self.tooltip_fields)
        if not referenced.issubset(dimensions):
            raise ValueError("A filter or tooltip field is outside the selected non-confidential dataset")
        return self


class AgenticReportPlan(BaseModel):
    title: str = Field(min_length=3, max_length=90)
    subtitle: str = Field(min_length=3, max_length=180)
    metric: Metric
    chart_type: ChartType = Field(alias="chartType")
    size: TileSize
    filter: ReportFilter = "all"
    sort: SortOrder = "value_desc"
    limit: int = Field(default=8, ge=1, le=12)
    insight: str = Field(min_length=3, max_length=240)

    model_config = {"populate_by_name": True, "extra": "forbid"}


class AgenticReportingError(RuntimeError):
    pass


class GovAIConversationDecision(BaseModel):
    action: ConversationAction
    reply: str = Field(min_length=2, max_length=1200)
    intent: ConversationIntent = "none"
    chart_type: ConversationChart = Field(default="none", alias="chartType")
    report_spec: DynamicReportSpec | None = Field(default=None, alias="reportSpec")

    model_config = {"populate_by_name": True, "extra": "forbid"}


CONVERSATION_SCHEMA = GovAIConversationDecision.model_json_schema(by_alias=True)


def _current_provider() -> str:
    """Which model provider the environment has selected.

    Sampled at call time — the workspace has no in-process settings state to
    consult (unlike the engine's ``settings.current()``), so re-reading each
    turn is what lets the pin land as intended. Only ``ehap`` triggers the
    EHAP dispatch; every other value (including the ``stub`` the conftest
    pins) falls through to the Gemini path exactly as before.
    """
    return os.getenv("AI_PROVIDER", "").strip().lower()


def live_provider_label() -> str:
    """Which provider will actually serve a workspace model call, as an
    operator-facing string.

    Stamped onto artifact ``agentic.provider`` and folded into the health
    check. Byte-identical to the old hardcoded ``"gemini"`` when anything
    other than EHAP is selected — the workspace's dispatch collapses every
    non-EHAP value (blank, ``gemini``, the ``stub`` the test conftest pins)
    onto the Gemini path, so stamping ``gemini`` in those cases matches
    what actually happens.
    """
    return "ehap" if _current_provider() == "ehap" else "gemini"


def _live_report_model() -> str:
    """The model the current provider will use, for artifact stamping.

    Reads env at call time (like ``_current_provider()``) so a mid-session
    env change lands on the very next stamp. Under EHAP the ``ehap`` module
    owns the default; under Gemini the same ``GEMINI_REPORT_MODEL`` env var
    the workspace already used continues to.
    """
    if _current_provider() == "ehap":
        from govhub.core import ehap
        return ehap.model()
    return os.getenv("GEMINI_REPORT_MODEL", "gemini-3.6-flash").strip()


def _extract_ehap_text(payload: dict) -> str:
    """Pull the assistant text out of an EHAP ``chats`` response.

    Duplicated from the engine's adapter per ADR-0003 (thin adapter per
    service, no cross-service imports). The engine's copy in
    ``govhub.engine.ai.ehap_client`` is byte-identical.
    """
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("EHAP returned no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise RuntimeError("EHAP returned no message in the first choice")
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
                    continue
                inner = block.get("content")
                if isinstance(inner, str):
                    parts.append(inner)
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return ""


_EHAP_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", flags=re.IGNORECASE)


def _recover_json_text(text: str) -> str:
    """Strip a fenced ``` wrapper and any surrounding prose from a JSON answer.

    The Pydantic validator would happily reject a fenced JSON block for
    ``extra`` fields it never contained; this cleans up the two shapes Claude
    is known to emit — a ``` fence or a paragraph of prose — before validation.
    """
    stripped = text.strip()
    unfenced = _EHAP_FENCE_RE.sub("", stripped).strip()
    if unfenced.startswith("{") or unfenced.startswith("["):
        return unfenced
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = unfenced.find(open_ch)
        if start == -1:
            continue
        end = unfenced.rfind(close_ch)
        if end > start:
            return unfenced[start : end + 1]
    return unfenced


def _ehap_error_is_auth(error: Exception) -> bool:
    """Is this EHAP error a credential-level failure worth latching for?

    ``core.ehap`` handles token expiry transparently — a routine 401 is
    refreshed and retried without ever surfacing here. So the only shapes
    that reach us and mean ``the credential is definitively bad`` are:

    * ``token endpoint returned 401`` / ``403`` — initial mint rejected;
    * ``after token refresh`` — refresh-and-retry has also failed.

    Both leave "401" or "403" in the message. Network errors ("unreachable",
    5xx from the chat endpoint) do NOT — the caller can retry on the next
    turn.
    """
    msg = str(error)
    return "401" in msg or "403" in msg


def _gemini_generate(body: dict, *, api_key: str, model: str, timeout: float) -> str:
    """The one place the workspace actually talks to the model.

    Both the chat agent and the report planner used to build this request
    inline, with duplicated URL construction, TLS handling and response
    unwrapping. Consolidating them here keeps the imminent EHAP switch to a
    single edit and stops the two paths from drifting the way the two Gemini
    clients (this one and the engine's) already did.

    Returns the model's answer text with any surrounding ``` fence stripped;
    HTTPError / URLError / TimeoutError / KeyError / IndexError /
    JSONDecodeError all propagate unchanged, so each caller keeps its own
    existing error mapping and validation.
    """
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode("utf-8"),
        headers={"content-type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    tls_context = ssl.create_default_context()
    default_paths = ssl.get_default_verify_paths()
    macos_ca_bundle = "/etc/ssl/cert.pem"
    if not default_paths.cafile and os.path.isfile(macos_ca_bundle):
        tls_context.load_verify_locations(cafile=macos_ca_bundle)
    with urllib.request.urlopen(request, timeout=timeout, context=tls_context) as response:
        payload = json.load(response)
    text = payload["candidates"][0]["content"]["parts"][0]["text"]
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)


class GovAIChatAgent:
    """Conversational controller; it never receives credentials or renders UI."""

    def __init__(self) -> None:
        self.api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        self.model = os.getenv("GEMINI_CHAT_MODEL") or os.getenv("GEMINI_REPORT_MODEL", "gemini-3.6-flash")
        self.timeout = float(os.getenv("GEMINI_REPORT_TIMEOUT_SECONDS", "18"))
        self.max_output_tokens = int(os.getenv("GEMINI_REPORT_MAX_OUTPUT_TOKENS", "4096"))
        self.disabled_reason: str | None = None

    @property
    def available(self) -> bool:
        if self.disabled_reason is not None:
            return False
        if _current_provider() == "ehap":
            # Availability under EHAP tests EHAP creds or mock mode — never
            # the Gemini key, which a developer on this provider will not
            # have set. ``core.ehap.is_configured()`` includes mock mode.
            from govhub.core import ehap
            return ehap.is_configured()
        return bool(self.api_key)

    def respond(
        self,
        *,
        role: str,
        message: str,
        history: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> GovAIConversationDecision:
        provider = _current_provider()
        if provider == "ehap":
            from govhub.core import ehap
            if not ehap.is_configured():
                raise AgenticReportingError(
                    "EHAP reporting is not configured: set EHAP_CLIENT_ID and "
                    "EHAP_CLIENT_SECRET (or EHAP_MOCK_MODE=1)."
                )
        elif not self.api_key:
            raise AgenticReportingError("Gemini reporting is not configured")
        role_intents = {
            "taskforce-lead": [
                "tfl_overdue_holders", "tfl_one_team_left", "tfl_open_reviews",
                "tfl_waiting_submitter", "tfl_sla_risk", "dynamic_reporting",
            ],
            "administrator": [
                "admin_inventory_aging", "admin_time_attribution", "admin_monthly_flow",
                "admin_team_sla", "admin_outcomes", "dynamic_reporting",
            ],
        }.get(role, [])
        transcript = [{
            "role": turn.get("role"),
            "text": turn.get("text"),
            "hasReport": bool(turn.get("hasReport")),
            "reportSpec": turn.get("reportSpec"),
            "chartType": turn.get("chartType"),
        } for turn in history[-12:]]
        instruction = (
            "You are GovAI, a concise conversational governance reporting assistant. "
            "Use only the non-confidential report catalog supplied below. Never invent a count, request, holder, reason, or trend. "
            "You may respond in exactly one of three modes: chat, clarify, or report. "
            "Use chat for normal conversation and factual answers. Use clarify when the user explicitly asks for a report but the metric or desired breakdown is unclear. "
            "Use report when the CURRENT message asks for a report or explicitly asks to create a ticker pill, or when it clearly revises the most recent report (for example changing its chart, filters, grouping, hover breakdown, or tooltip). "
            "Never create a report merely because the user says chart, graph, show, visualize, or asks a question. "
            "For a catalog preset, choose its allowed intent. For any custom grouping, filter, or hover request, choose dynamic_reporting and provide reportSpec. "
            "reportSpec may use only the datasets, dimensions, measures, filter values, and tooltip fields in nonConfidentialData. Never output SQL, code, record IDs, titles, or people. "
            "tooltipFields control the deeper categorical breakdown shown when a user hovers or focuses a chart segment. Choose up to three useful tooltip fields when requested. "
            "Choose exactly one application-owned presentation: ticker, pie, bar, or line. "
            "Ticker is a single compact KPI with grouped hover detail, pie is for part-to-whole, bar is for comparisons/rankings, and line is for chronological trends. A line chart has no area fill. "
            "Respect an explicit chart choice. If no chart is specified but the report metric is clear, choose the best default without asking. "
            "For chat or clarify, intent and chartType must both be 'none'. For report, neither may be 'none'. "
            "You may receive allow-listed non-confidential catalog values and row counts, but never raw rows, request titles, IDs, submitter names, credentials, or confidential workflow content. GovHub computes every chart value locally. "
            "Do not mention implementation internals, JSON, schemas, or model routing. Keep clarifying questions to one direct question.\n\n"
            f"Authenticated role: {role}\n"
            f"Allowed report intents: {', '.join(role_intents) if role_intents else 'none'}\n"
            f"Authorized live context: {json.dumps(context, separators=(',', ':'))}\n"
            f"Conversation history: {json.dumps(transcript, separators=(',', ':'))}\n"
            f"Current user message: {message}"
        )
        if provider == "ehap":
            decision = self._respond_via_ehap(instruction)
        else:
            decision = self._respond_via_gemini(instruction)

        if decision.action == "report":
            if not report_gate_open(message, history):
                raise AgenticReportingError("Gemini attempted a report without an explicit report request")
            if decision.intent not in role_intents or decision.chart_type == "none":
                raise AgenticReportingError("Gemini selected a report outside the authenticated role")
            if decision.intent == "dynamic_reporting" and not decision.report_spec:
                raise AgenticReportingError("Gemini omitted the validated dynamic report specification")
            if decision.intent != "dynamic_reporting":
                decision.report_spec = None
        if decision.action != "report" and (decision.intent != "none" or decision.chart_type != "none" or decision.report_spec is not None):
            decision.intent = "none"
            decision.chart_type = "none"
            decision.report_spec = None
        return decision

    def _respond_via_gemini(self, instruction: str) -> GovAIConversationDecision:
        """The original path — byte-identical to before dispatch was added."""
        body = {
            "contents": [{"role": "user", "parts": [{"text": instruction}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": self.max_output_tokens,
                "responseFormat": {
                    "text": {"mimeType": "APPLICATION_JSON", "schema": CONVERSATION_SCHEMA}
                },
            },
        }
        try:
            model_text = _gemini_generate(body, api_key=self.api_key, model=self.model, timeout=self.timeout)
            return GovAIConversationDecision.model_validate_json(model_text)
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode()).get("error", {}).get("message", "request rejected")
            except (json.JSONDecodeError, UnicodeDecodeError):
                detail = "request rejected"
            if error.code in {401, 403}:
                self.disabled_reason = detail
            raise AgenticReportingError(f"Gemini API returned {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise AgenticReportingError(f"Gemini API connection failed: {error.reason}") from error
        except TimeoutError as error:
            raise AgenticReportingError("Gemini API request timed out") from error
        except (KeyError, IndexError, json.JSONDecodeError, ValidationError) as error:
            raise AgenticReportingError("Gemini returned an invalid conversational decision") from error

    def _respond_via_ehap(self, instruction: str) -> GovAIConversationDecision:
        """The EHAP path: schema in the prompt, one client-side retry.

        Three EHAP-specific concerns are pinned here and NOT in the shared
        transport (``core.ehap``):

        * the schema goes into the prompt (EHAP offers no structured-output
          enforcement) and validation is purely client-side against the same
          Pydantic model the Gemini path validates against;
        * a validation failure gets exactly ONE retry with an explicit repair
          hint — after which the caller's deterministic fallback kicks in;
        * a rejection is not automatically a permanent latch. The transport
          already refreshes the token and retries once transparently, so we
          only see success or the final ``after token refresh`` error. The
          latch engages when THAT error surfaces (or the first mint itself
          returned 401/403) — a bad credential, not a routine expiry.

        The generous chat timeout comes from ``core.ehap`` (~120s by
        default); the Gemini short budget is left untouched for the other
        provider.
        """
        from govhub.core import ehap as ehap_transport

        base_instruction = (
            instruction
            + "\n\nRespond with exactly one JSON object matching this schema, no prose, no fences:\n"
            + json.dumps(CONVERSATION_SCHEMA, separators=(",", ":"))
        )
        retry_hint = (
            "\n\nYour previous response did not match the required schema. "
            "Emit only strict JSON matching the schema, no prose, no fences."
        )

        last_error: Exception | None = None
        for attempt in range(2):
            prompt = base_instruction if attempt == 0 else base_instruction + retry_hint
            messages = [
                {"role": "system", "content": "You are GovAI. Reply with a single JSON object matching the schema."},
                {"role": "user", "content": prompt},
            ]
            try:
                payload = ehap_transport.chat(
                    messages,
                    temperature=0.1,
                    max_output_tokens=self.max_output_tokens,
                )
            except ehap_transport.EHAPError as error:
                if _ehap_error_is_auth(error):
                    # Credential-level failure (initial mint rejected, or a
                    # refresh-and-retry has also failed). Latch — a bad key
                    # must not keep costing round trips.
                    self.disabled_reason = str(error)
                raise AgenticReportingError(f"EHAP chat failed: {error}") from error
            except TimeoutError as error:
                raise AgenticReportingError("EHAP chat request timed out") from error
            try:
                text = _extract_ehap_text(payload)
            except RuntimeError as error:
                last_error = error
                if attempt == 0:
                    continue
                raise AgenticReportingError("EHAP returned an invalid conversational decision") from error
            try:
                return GovAIConversationDecision.model_validate_json(_recover_json_text(text))
            except (ValidationError, json.JSONDecodeError, ValueError) as error:
                last_error = error
                if attempt == 0:
                    continue
                raise AgenticReportingError("EHAP returned an invalid conversational decision") from error

        # Only reachable if the loop exits without returning or raising.
        raise AgenticReportingError("EHAP returned an invalid conversational decision") from last_error


# Alias so existing services and tests that import GeminiGovAIChatAgent keep
# working while the class name stops naming one specific provider. Once the
# EHAP switch lands, the chat agent will dispatch through the model-gateway
# seam and the "Gemini" in the old name will be actively misleading.
GeminiGovAIChatAgent = GovAIChatAgent


PLAN_SCHEMA = AgenticReportPlan.model_json_schema(by_alias=True)
ALLOWED_METRICS = list(PLAN_SCHEMA["$defs"]["Metric"]["enum"]) if "$defs" in PLAN_SCHEMA and "Metric" in PLAN_SCHEMA["$defs"] else [
    "request_count_by_status", "request_count_by_risk", "request_count_by_type", "request_count_by_holder",
    "request_age", "request_deadlines", "request_approval_progress", "team_open_tasks", "team_overdue",
    "team_sla_utilization", "team_bottleneck", "monthly_volume", "aging_distribution",
]


def agentic_reporting_configured() -> bool:
    """Whether the workspace's AI features have what they need to run.

    Provider-aware: under EHAP we test EHAP credentials (or mock mode) rather
    than a Gemini key a developer on this provider would not have set.
    """
    if _current_provider() == "ehap":
        from govhub.core import ehap
        return ehap.is_configured()
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def agentic_reporting_status() -> str:
    """The value the ``/api/health`` ``agenticReporting`` field stamps.

    ``deterministic-fallback`` if no provider is configured; otherwise the
    live provider label. One composition, one place to change — the handler
    stamps this value verbatim.
    """
    if not agentic_reporting_configured():
        return "deterministic-fallback"
    return live_provider_label()


def explicit_report_request(message: str) -> bool:
    """Require report language, except that 'ticker pill' is itself explicit."""
    return bool(re.search(r"\breport\b|\b(?:ticker|metric|kpi)\s+pill\b", message, flags=re.IGNORECASE))


def report_gate_open(message: str, history: list[dict[str, Any]]) -> bool:
    """Allow explicit report requests, clarifications, and clear report revisions."""
    if explicit_report_request(message):
        return True
    if any(turn.get("hasReport") for turn in history) and re.search(
        r"\b(hover|tooltip|drill(?:down)?|breakdown|slice|segment|ticker|pill|kpi|pie|donut|bar|line|chart|graph|group|filter|legend|size|colour|color)\b",
        message,
        flags=re.IGNORECASE,
    ):
        return True
    for index in range(len(history) - 1, -1, -1):
        turn = history[index]
        if turn.get("role") != "user" or not re.search(r"\breport\b", str(turn.get("text", "")), flags=re.IGNORECASE):
            continue
        return not any(later.get("hasReport") for later in history[index + 1:])
    return False


def previous_dynamic_report_spec(history: list[dict[str, Any]]) -> DynamicReportSpec | None:
    for turn in reversed(history):
        value = turn.get("reportSpec")
        if not value:
            continue
        try:
            return DynamicReportSpec.model_validate(value)
        except ValidationError:
            return None
    return None


def previous_report_request(history: list[dict[str, Any]]) -> str:
    """Return the user request associated with the latest generated report."""
    for index in range(len(history) - 1, -1, -1):
        if not history[index].get("hasReport"):
            continue
        for earlier in range(index - 1, -1, -1):
            if history[earlier].get("role") == "user":
                return str(history[earlier].get("text") or "")
    return ""


def requested_chart_type(message: str, history: list[dict[str, Any]] | None = None) -> str:
    normalized = message.lower()
    if re.search(r"\b(?:ticker|metric|kpi)\s+pill\b", normalized):
        return "ticker"
    if re.search(r"\bpie(?:\s+(?:chart|graph))?\b", normalized):
        return "pie"
    if re.search(r"\b(?:line|trend)(?:\s+(?:chart|graph))?\b", normalized):
        return "line"
    if re.search(r"\bbar(?:\s+(?:chart|graph))?\b", normalized):
        return "bar"
    for turn in reversed(history or []):
        chart_type = turn.get("chartType")
        if chart_type in {"ticker", "pie", "bar", "line"}:
            return chart_type
    return "bar"


def infer_dynamic_report_spec(
    message: str,
    role: str,
    previous: DynamicReportSpec | None = None,
) -> DynamicReportSpec | None:
    """Deterministic safe fallback for common custom report language.

    This is intentionally a small semantic router, not an SQL generator. The
    same Pydantic allow-list used for model output validates its result.
    """
    normalized = " ".join(message.lower().split())
    if not explicit_report_request(normalized) and not previous:
        return None

    dataset: ReportDataset = previous.dataset if previous else "requests"
    group_by: ReportDimension = previous.group_by if previous else "state"
    measure: ReportMeasure = previous.measure if previous else "record_count"
    filters = [item.model_copy(deep=True) for item in previous.filters] if previous else []
    tooltip_fields = list(previous.tooltip_fields) if previous else []
    sort: DynamicSortOrder = previous.sort if previous else "value_desc"
    limit = previous.limit if previous else 10

    if re.search(r"\b(holder|holding|waiting on|bucket)\b", normalized):
        dataset, group_by, measure = "requests", "current_holder", "record_count"
    if re.search(r"\brequest type|type of request|by type\b", normalized):
        dataset, group_by, measure = "requests", "request_type", "record_count"
    if re.search(r"\b(line of business|business unit|lob|bu)\b", normalized):
        dataset, group_by, measure = "requests", "primary_lob_bu", "record_count"
    if re.search(r"\btask force lead group|tf lead group|lead group\b", normalized):
        dataset, group_by, measure = "requests", "assigned_tf_lead_group", "record_count"
    if re.search(r"\b(age|aging)\b", normalized):
        dataset, group_by, measure = "requests", "aging_bucket", "record_count"
    if re.search(r"\b(submission|submitted|came in|intake)\b.*\bmonth|\bmonth.*\b(submission|submitted|came in|intake)\b", normalized):
        dataset, group_by, measure, sort = "requests", "submission_month", "record_count", "chronological"
    if re.search(r"\b(closure|closed|completed)\b.*\bmonth|\bmonth.*\b(closure|closed|completed)\b", normalized):
        dataset, group_by, measure, sort = "requests", "closure_month", "record_count", "chronological"
    if re.search(r"\b(team|governance team)\b", normalized) and re.search(r"\b(review|sla|clock|decision|activation|team)\b", normalized):
        dataset, group_by = "team_activations", "team"
        measure = "record_count"
    if re.search(r"\b(sla utilization|sla use|sla used|clock utilization)\b", normalized):
        dataset, group_by, measure = "team_activations", "team", "average_sla_utilization"
    elif re.search(r"\b(clock days|time by team|average time|avg time)\b", normalized):
        dataset, group_by, measure = "team_activations", "team", "average_clock_days"
    if re.search(r"\b(decision|outcome)\b", normalized) and dataset == "team_activations":
        group_by = "decision"

    def replace_filter(field: ReportDimension, operator: ReportOperator, values: list[str]) -> None:
        nonlocal filters
        filters = [item for item in filters if item.field != field]
        filters.append(DynamicReportFilter(field=field, operator=operator, values=values))

    if "overdue" in normalized:
        if dataset == "requests":
            replace_filter("overdue_status", "equals", ["Overdue"])
        else:
            replace_filter("sla_status", "equals", ["Over SLA"])
    if re.search(r"\bopen\b", normalized) and dataset == "requests":
        replace_filter("state", "in", ["Open - In review", "Open - On hold with the Task Force Lead"])
    if re.search(r"\bclosed\b", normalized) and dataset == "requests":
        replace_filter("state", "equals", ["Closed - Complete"])
    if "submitter" in normalized and re.search(r"\b(held|holder|holding|waiting)\b", normalized):
        replace_filter("current_holder", "equals", ["Submitter"])

    if re.search(r"\b(hover|tooltip|drill(?:down)?|deeper breakdown|breakdown)\b", normalized):
        candidates = (
            ["request_type", "primary_lob_bu", "aging_bucket", "state"]
            if dataset == "requests"
            else ["team_state", "sla_status", "request_type", "primary_lob_bu"]
        )
        tooltip_fields = [field for field in candidates if field != group_by][:3]

    dimension_name = group_by.replace("_", " ")
    measure_name = measure.replace("_", " ")
    title = previous.title if previous else f"{measure_name.title()} by {dimension_name}"
    subtitle = previous.subtitle if previous else "Computed from allow-listed non-confidential PostgreSQL reporting data"
    if not previous and re.search(r"\b(?:ticker|metric|kpi)\s+pill\b", normalized):
        title = "Overdue requests" if "overdue" in normalized else title
        subtitle = "Compact live count with grouped hover detail"
    if previous and any(word in normalized for word in ("hover", "tooltip", "breakdown", "drill")):
        title, subtitle = previous.title, previous.subtitle

    try:
        return DynamicReportSpec(
            title=title,
            subtitle=subtitle,
            dataset=dataset,
            groupBy=group_by,
            measure=measure,
            filters=filters,
            tooltipFields=tooltip_fields,
            sort=sort,
            limit=limit,
        )
    except ValidationError:
        return None


class ReportPlanner:
    """Chooses one validated report plan for a taskforce prompt.

    Dispatches through the same internal transport call as ``GovAIChatAgent``
    — under EHAP the plan goes through ``core.ehap``; under any other value
    it goes through ``_gemini_generate``. Currently unwired at call time
    (``TaskForceService.render_agentic_report`` replays a saved plan without
    invoking ``.plan()``), but routing it through the seam now stops a
    revival from silently reintroducing a hard-wired Gemini call under an
    EHAP-configured deployment.
    """

    def __init__(self) -> None:
        self.api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        self.timeout = float(os.getenv("GEMINI_REPORT_TIMEOUT_SECONDS", "18"))
        self.max_output_tokens = int(os.getenv("GEMINI_REPORT_MAX_OUTPUT_TOKENS", "4096"))

    @property
    def model(self) -> str:
        """The model name stamped onto artifacts.

        A property, not a field: the workspace re-reads the provider at
        each turn and the stamp has to keep step. A snapshot at construction
        time would freeze the value at process start and drift the moment
        an operator flipped ``AI_PROVIDER`` in the env.
        """
        return _live_report_model()

    @property
    def available(self) -> bool:
        """Provider-aware — the same rule the chat agent uses.

        Under EHAP the flag tests EHAP credentials (or mock mode); under
        anything else it tests the Gemini key. A developer on EHAP will not
        have set the Gemini key, and vice versa.
        """
        if _current_provider() == "ehap":
            from govhub.core import ehap
            return ehap.is_configured()
        return bool(self.api_key)

    def plan(self, prompt: str) -> AgenticReportPlan:
        instruction = (
            "You are GovAI's reporting planner. Convert the user's request into exactly one report plan. "
            "You do not calculate or invent values: GovHub executes your plan against the authenticated PostgreSQL scope. "
            "Choose the closest allowed metric. Respect explicit chart and size words. Use small for a single KPI-like donut, "
            "narrow for ranked lists, medium by default, wide for timelines and many categories, and large only when the user asks. "
            "Use line only for monthly_volume, progress for request_approval_progress, and deadline for request_deadlines. "
            "Keep title and subtitle concise. The insight should explain what the selected metric will reveal, without claiming values.\n\n"
            f"Allowed metrics: {', '.join(ALLOWED_METRICS)}\n"
            "You do not receive portfolio data, labels, counts, or database records. Select a plan from the user's wording only; "
            "GovHub will privately execute it after validation.\n"
            f"User request: {prompt}"
        )
        if _current_provider() == "ehap":
            return self._plan_via_ehap(instruction)
        return self._plan_via_gemini(instruction)

    def _plan_via_gemini(self, instruction: str) -> AgenticReportPlan:
        """The original Gemini path — byte-identical to before dispatch was added."""
        if not self.api_key:
            raise AgenticReportingError("Gemini reporting is not configured")
        body = {
            "contents": [{"role": "user", "parts": [{"text": instruction}]}],
            "generationConfig": {
                "temperature": 0.15,
                "maxOutputTokens": self.max_output_tokens,
                "responseFormat": {
                    "text": {"mimeType": "APPLICATION_JSON", "schema": PLAN_SCHEMA}
                },
            },
        }
        try:
            text = _gemini_generate(body, api_key=self.api_key, model=self.model, timeout=self.timeout)
            return AgenticReportPlan.model_validate_json(text)
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode()).get("error", {}).get("message", "request rejected")
            except (json.JSONDecodeError, UnicodeDecodeError):
                detail = "request rejected"
            raise AgenticReportingError(f"Gemini API returned {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise AgenticReportingError(f"Gemini API connection failed: {error.reason}") from error
        except TimeoutError as error:
            raise AgenticReportingError("Gemini API request timed out") from error
        except (KeyError, IndexError, json.JSONDecodeError, ValidationError) as error:
            raise AgenticReportingError("Gemini returned an invalid structured report plan") from error

    def _plan_via_ehap(self, instruction: str) -> AgenticReportPlan:
        """The EHAP path: schema in the prompt, one client-side retry.

        Mirrors ``GovAIChatAgent._respond_via_ehap`` — EHAP has no structured-
        output guarantee, so the schema moves into the prompt and validation
        is purely client-side against the same Pydantic model the Gemini
        path validates against. A validation failure gets exactly one retry
        with an explicit repair hint before the caller sees an error.

        The generous chat timeout comes from ``core.ehap`` (~120s by default);
        the Gemini short budget stays untouched for the other provider.
        """
        from govhub.core import ehap as ehap_transport
        if not ehap_transport.is_configured():
            raise AgenticReportingError(
                "EHAP reporting is not configured: set EHAP_CLIENT_ID and "
                "EHAP_CLIENT_SECRET (or EHAP_MOCK_MODE=1)."
            )

        base_instruction = (
            instruction
            + "\n\nRespond with exactly one JSON object matching this schema, no prose, no fences:\n"
            + json.dumps(PLAN_SCHEMA, separators=(",", ":"))
        )
        retry_hint = (
            "\n\nYour previous response did not match the required schema. "
            "Emit only strict JSON matching the schema, no prose, no fences."
        )

        last_error: Exception | None = None
        for attempt in range(2):
            prompt = base_instruction if attempt == 0 else base_instruction + retry_hint
            messages = [
                {"role": "system", "content": "You are GovAI. Reply with a single JSON object matching the schema."},
                {"role": "user", "content": prompt},
            ]
            try:
                payload = ehap_transport.chat(
                    messages,
                    temperature=0.15,
                    max_output_tokens=self.max_output_tokens,
                )
            except ehap_transport.EHAPError as error:
                raise AgenticReportingError(f"EHAP report planning failed: {error}") from error
            except TimeoutError as error:
                raise AgenticReportingError("EHAP report planning timed out") from error
            try:
                text = _extract_ehap_text(payload)
            except RuntimeError as error:
                last_error = error
                if attempt == 0:
                    continue
                raise AgenticReportingError("EHAP returned an invalid structured report plan") from error
            try:
                return AgenticReportPlan.model_validate_json(_recover_json_text(text))
            except (ValidationError, json.JSONDecodeError, ValueError) as error:
                last_error = error
                if attempt == 0:
                    continue
                raise AgenticReportingError("EHAP returned an invalid structured report plan") from error

        # Only reachable if the loop exits without returning or raising.
        raise AgenticReportingError("EHAP returned an invalid structured report plan") from last_error


# Alias so the historical name keeps working. Kept for the same reason the
# chat agent's ``GeminiGovAIChatAgent`` alias exists (see ticket #01): the
# class name stops being accurate under EHAP, but existing imports do not
# need to churn.
GeminiReportPlanner = ReportPlanner


def _filtered_requests(items: list[dict[str, Any]], report_filter: ReportFilter) -> list[dict[str, Any]]:
    if report_filter == "overdue":
        return [item for item in items if "overdue" in item.get("flags", [])]
    if report_filter == "held":
        return [item for item in items if "held" in item.get("flags", [])]
    if report_filter == "due_soon":
        return [item for item in items if 0 <= (item.get("daysDue") or 0) <= 14]
    if report_filter == "one_approval_left":
        result = []
        for item in items:
            approvers = [team for team in item.get("teams", []) if team.get("role") == "Approver"]
            pending = [team for team in approvers if team.get("status") not in {"Approved", "Rejected", "Cancelled"}]
            if len(pending) == 1:
                result.append(item)
        return result
    return items


def _request_progress(item: dict[str, Any]) -> int:
    approvers = [team for team in item.get("teams", []) if team.get("role") == "Approver"]
    approved = sum(team.get("status") == "Approved" for team in approvers)
    return round(approved / max(1, len(approvers)) * 100)


def _sort_data(data: list[dict[str, Any]], order: SortOrder) -> list[dict[str, Any]]:
    if order == "value_asc":
        return sorted(data, key=lambda row: (float(row.get("value") or 0), str(row.get("label", ""))))
    if order == "label_asc":
        return sorted(data, key=lambda row: str(row.get("label", "")))
    if order == "chronological":
        return sorted(data, key=lambda row: str(row.get("sortKey", row.get("label", ""))))
    return sorted(data, key=lambda row: (-float(row.get("value") or 0), str(row.get("label", ""))))


def _category_counts(items: list[dict[str, Any]], getter) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for item in items:
        label = str(getter(item) or "Unspecified")
        counts[label] = counts.get(label, 0) + 1
    return [{"label": label, "value": value} for label, value in counts.items()]


def _team_metrics(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    teams: dict[str, dict[str, Any]] = {}
    for item in items:
        for team in item.get("teams", []):
            row = teams.setdefault(team["name"], {
                "team": team["name"], "routes": 0, "openTasks": 0, "overdue": 0,
                "elapsedDays": 0, "allowedDays": 0, "paused": 0,
            })
            row["routes"] += 1
            clock = team.get("clockDetail", {})
            if team.get("role") == "Approver":
                row["elapsedDays"] += clock.get("elapsedDays") or 0
                row["allowedDays"] += clock.get("totalDays") or 0
                if team.get("status") not in {"Approved", "Rejected", "Cancelled"}:
                    row["openTasks"] += 1
                if str(clock.get("state", "")).startswith("PAUSED"):
                    row["paused"] += 1
            if clock.get("overdue"):
                row["overdue"] += 1
    return list(teams.values())


def execute_taskforce_plan(
    plan: AgenticReportPlan,
    prompt: str,
    items: list[dict[str, Any]],
    report: dict[str, Any],
    *,
    model: str,
) -> dict[str, Any]:
    scoped = _filtered_requests(items, plan.filter)
    metric = plan.metric
    unit = ""
    rows: list[dict[str, Any]] = []

    if metric == "request_count_by_status":
        data = _category_counts(scoped, lambda item: item.get("status"))
    elif metric == "request_count_by_risk":
        data = _category_counts(scoped, lambda item: item.get("riskTier"))
    elif metric == "request_count_by_type":
        data = _category_counts(scoped, lambda item: item.get("requestType"))
    elif metric == "request_count_by_holder":
        data = _category_counts(scoped, lambda item: item.get("holding", {}).get("label"))
    elif metric == "request_age":
        unit = "d"
        data = [{"label": item["title"], "value": item.get("age", 0), "unit": unit, "meta": item["id"]} for item in scoped]
        rows = [{"requestId": item["id"], "request": item["title"], "age": item.get("age", 0), "status": item.get("status")} for item in scoped]
    elif metric == "request_deadlines":
        unit = "d"
        data = [{"label": item["title"], "value": abs(item.get("daysDue") or 0), "unit": unit, "meta": "overdue" if (item.get("daysDue") or 0) < 0 else "remaining", "status": "overdue" if (item.get("daysDue") or 0) < 0 else "on-track"} for item in scoped]
        rows = [{"requestId": item["id"], "request": item["title"], "daysDue": item.get("daysDue"), "holder": item.get("holding", {}).get("label")} for item in scoped]
    elif metric == "request_approval_progress":
        unit = "%"
        data = [{"label": item["title"], "value": _request_progress(item), "unit": unit, "meta": item["id"]} for item in scoped]
        rows = [{"requestId": item["id"], "request": item["title"], "progress": _request_progress(item), "status": item.get("status")} for item in scoped]
    elif metric in {"team_open_tasks", "team_overdue", "team_sla_utilization", "team_bottleneck"}:
        key = {"team_open_tasks": "openTasks", "team_overdue": "overdue", "team_sla_utilization": "utilization", "team_bottleneck": "bottleneckScore"}[metric]
        team_rows = []
        for team in _team_metrics(scoped):
            utilization = round(team.get("elapsedDays", 0) / max(1, team.get("allowedDays", 0)) * 100)
            score = team.get("openTasks", 0) * 10 + team.get("overdue", 0) * 15 + min(10, utilization // 10)
            team_rows.append({**team, "utilization": utilization, "bottleneckScore": score})
        unit = "%" if metric == "team_sla_utilization" else ""
        data = [{"label": row["team"], "value": row[key], "unit": unit, "meta": f"{row['openTasks']} open · {row['overdue']} overdue"} for row in team_rows]
        rows = team_rows
    elif metric == "monthly_volume":
        data = [{"label": row["month"], "sortKey": row["month"], "value": row["count"]} for row in report.get("byMonth", [])]
    elif metric == "aging_distribution":
        data = [{"label": row["label"], "value": row["count"]} for row in report.get("aging", [])]
    else:  # pragma: no cover - protected by the validated Literal
        raise AgenticReportingError("Unsupported report metric")

    data = _sort_data(data, plan.sort)[: plan.limit]
    if not rows:
        rows = [{"label": row["label"], "value": row["value"]} for row in data]
    columns = [{"key": key, "label": key.replace("Id", " ID").replace("_", " ").title()} for key in (rows[0].keys() if rows else [])][:6]
    series = [{"name": plan.title, "data": data}] if plan.chart_type in {"stacked-bar", "grouped-bar"} else []
    artifact = build_report_artifact(
        report_type="taskforce_agentic",
        chart_type=plan.chart_type,
        title=plan.title,
        subtitle=plan.subtitle,
        metric=f"agentic_{metric}",
        scope="assigned_portfolio",
        data=data,
        series=series,
        kpis=[
            {"label": "In report", "value": len(scoped)},
            {"label": "Portfolio", "value": len(items)},
            {"label": "Data points", "value": len(data)},
        ],
        columns=columns,
        rows=rows[:12],
        insight=plan.insight,
        generated_at=report.get("generatedAt"),
    )
    fingerprint = sha256(f"{metric}|{plan.filter}|{plan.chart_type}|{prompt.strip().lower()}".encode()).hexdigest()[:12]
    artifact = apply_visual_preference(artifact, prompt)
    artifact.update({
        "query": prompt,
        "pinKey": f"taskforce_agentic:{fingerprint}",
        "layoutSize": plan.size,
        "agentic": {
            "planned": True,
            "provider": live_provider_label(),
            "model": model,
            "valuesComputedBy": "GovHub/PostgreSQL",
            "plan": plan.model_dump(by_alias=True),
        },
    })
    return artifact
