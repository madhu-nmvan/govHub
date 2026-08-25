from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

from govhub.workspace.services.agentic_reporting import AgenticReportPlan, DynamicReportSpec


class LoginInput(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=3, max_length=200)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class ClarificationInput(BaseModel):
    question: str = Field(min_length=8, max_length=1000)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        return value.strip()


class ClarificationResponseInput(BaseModel):
    answer: str = Field(min_length=3, max_length=4000)

    @field_validator("answer")
    @classmethod
    def clean_answer(cls, value: str) -> str:
        return value.strip()


class RemediationInput(BaseModel):
    response: str = Field(min_length=12, max_length=4000)

    @field_validator("response")
    @classmethod
    def clean_response(cls, value: str) -> str:
        return value.strip()


class TeamDecisionInput(BaseModel):
    decision: Literal["APPROVED", "APPROVED_CONDITIONS", "REJECTED"]
    rationale: str = Field(min_length=12, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def clean_rationale(cls, value: str) -> str:
        return value.strip()


class FinalDecisionInput(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    rationale: str = Field(min_length=12, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def clean_rationale(cls, value: str) -> str:
        return value.strip()


class AssistantInput(BaseModel):
    request_id: str = Field(alias="requestId", min_length=3, max_length=100)
    message: str = Field(min_length=1, max_length=1000)

    model_config = {"populate_by_name": True}


class TaskForceTransferInput(BaseModel):
    group_id: str = Field(alias="groupId", min_length=3, max_length=100)
    reason: str = Field(min_length=3, max_length=1000)

    model_config = {"populate_by_name": True}


class TaskForceHoldInput(BaseModel):
    reason: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=3, max_length=2000)

    @field_validator("reason", "note", mode="before")
    @classmethod
    def clean_hold_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class TaskForceReleaseInput(BaseModel):
    note: str = Field(min_length=3, max_length=2000)


class TaskForceCancelInput(BaseModel):
    reason: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=3, max_length=2000)

    @field_validator("reason", "note", mode="before")
    @classmethod
    def clean_cancellation_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class TaskForceMeetingInput(BaseModel):
    scheduled_at: datetime = Field(alias="scheduledAt")
    meeting_type: str = Field(alias="meetingType", min_length=3, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    attachment_name: str | None = Field(default=None, alias="attachmentName", max_length=255)

    model_config = {"populate_by_name": True}


class TaskForceMinutesInput(BaseModel):
    """What happened in the review meeting: typed notes, an attached file, or
    both. The engine rejects the case where neither arrives.

    `attachment_base64` is the file itself. This relay speaks JSON — it parses
    and re-serialises every body it forwards — so a multipart upload cannot
    survive the trip, and the alternative is teaching the same relay every
    Submitter and Reviewer call already goes through to carry raw bytes. The
    ceiling below is base64's 4/3 expansion of the engine's own 10 MB upload
    limit, which stays the real limit; this one only stops an unbounded string
    reaching the JSON parser."""

    notes: str | None = Field(default=None, max_length=20000)
    attachment_name: str | None = Field(default=None, alias="attachmentName", max_length=255)
    attachment_base64: str | None = Field(default=None, alias="attachmentBase64", max_length=14_000_000)

    model_config = {"populate_by_name": True}


class TaskForceInterventionInput(BaseModel):
    intervention_type: Literal["NUDGE", "MESSAGE", "STATUS_REQUEST", "ESCALATE", "COMMENT"] = Field(alias="type")
    team: str | None = Field(default=None, max_length=200)
    message: str = Field(min_length=3, max_length=2000)

    @field_validator("team", "message", mode="before")
    @classmethod
    def clean_intervention_text(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_team_for_targeted_intervention(self):
        if self.intervention_type in {"NUDGE", "MESSAGE", "STATUS_REQUEST", "ESCALATE"} and not self.team:
            raise ValueError("A governance team is required for this action")
        return self

    model_config = {"populate_by_name": True}


class AssistantTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)
    has_report: bool = Field(default=False, alias="hasReport")
    report_spec: DynamicReportSpec | None = Field(default=None, alias="reportSpec")
    # History is descriptive metadata, not an executable render instruction.
    # Accept safe kebab-case chart names so a newly added application-owned
    # renderer cannot invalidate the user's next message.
    chart_type: str | None = Field(
        default=None, alias="chartType", min_length=3, max_length=32,
        pattern=r"^[a-z][a-z0-9-]*$",
    )

    model_config = {"populate_by_name": True}


class TaskForceAssistantInput(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[AssistantTurn] = Field(default_factory=list, max_length=12)


class TaskForceReportRenderInput(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    plan: AgenticReportPlan


class AssistantReportRenderInput(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    chart_type: Literal["pie", "bar", "line"] = Field(alias="chartType")
    report_spec: DynamicReportSpec = Field(alias="reportSpec")

    model_config = {"populate_by_name": True}


class TaskForceAssignmentPreviewInput(BaseModel):
    primary_lob_bu: str = Field(alias="primaryLobBu", min_length=1, max_length=200)
    additional_lob_bus: list[str] = Field(default_factory=list, alias="additionalLobBus", max_length=50)

    model_config = {"populate_by_name": True}


class AdminQuestionInput(BaseModel):
    id: str | None = Field(default=None, max_length=100)
    text: str = Field(min_length=3, max_length=1000)

    @field_validator("id", "text")
    @classmethod
    def clean_admin_question(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else value


class AdminQuestionsInput(BaseModel):
    questions: list[AdminQuestionInput] = Field(max_length=200)


class AdminSlaInput(BaseModel):
    days: int = Field(ge=1, le=365)


AdminRole = Literal["request-owner", "expert-reviewer", "decision-owner", "taskforce-lead", "administrator"]
AdminSlaUnit = Literal["BUSINESS_DAYS", "CALENDAR_DAYS"]


class AdminTeamCreateInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    default_days: int = Field(alias="defaultDays", ge=1, le=365)
    sla_unit: AdminSlaUnit = Field(alias="slaUnit")

    model_config = {"populate_by_name": True}

    @field_validator("name")
    @classmethod
    def clean_team_name(cls, value: str) -> str:
        return " ".join(value.split())


class AdminPersonCreateInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=3, max_length=200)
    role: AdminRole
    team_ids: list[str] = Field(default_factory=list, alias="teamIds", max_length=100)
    product_manager_team_ids: list[str] = Field(default_factory=list, alias="productManagerTeamIds", max_length=100)

    model_config = {"populate_by_name": True}

    @field_validator("name", "username", "password")
    @classmethod
    def clean_admin_person_create(cls, value: str) -> str:
        return value.strip()

    @field_validator("username")
    @classmethod
    def normalize_admin_username(cls, value: str) -> str:
        return value.lower()


class AdminPersonUpdateInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=3, max_length=200)
    role: AdminRole
    active: bool = True
    team_ids: list[str] = Field(default_factory=list, alias="teamIds", max_length=100)
    product_manager_team_ids: list[str] = Field(default_factory=list, alias="productManagerTeamIds", max_length=100)

    model_config = {"populate_by_name": True}

    @field_validator("name", "password")
    @classmethod
    def clean_admin_person_update(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else value


class AdminTeamMembersInput(BaseModel):
    usernames: list[str] = Field(default_factory=list, max_length=500)
    product_manager_username: str | None = Field(default=None, alias="productManagerUsername", max_length=80)

    model_config = {"populate_by_name": True}

    @field_validator("usernames")
    @classmethod
    def normalize_member_usernames(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip().lower() for value in values if value.strip()))


class AdminTieredSlaInput(BaseModel):
    default_days: int = Field(alias="defaultDays", ge=1, le=365)
    low: int = Field(ge=1, le=365)
    medium: int = Field(ge=1, le=365)
    high: int = Field(ge=1, le=365)
    sla_unit: AdminSlaUnit = Field(default="BUSINESS_DAYS", alias="slaUnit")

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def validate_tiers(self):
        if not self.low <= self.medium <= self.high:
            raise ValueError("Tiered SLA values must increase from Low to Medium to High")
        return self


class AdminPolicyInput(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    url: HttpUrl

    @field_validator("title")
    @classmethod
    def clean_policy_title(cls, value: str) -> str:
        return value.strip()


class AdminQuestionLibraryInput(BaseModel):
    text: str = Field(min_length=3, max_length=1000)

    @field_validator("text")
    @classmethod
    def clean_library_question(cls, value: str) -> str:
        return value.strip()


class AdminTriggerMappingInput(BaseModel):
    question_ids: list[str] = Field(alias="questionIds", max_length=5000)

    model_config = {"populate_by_name": True}

    @field_validator("question_ids")
    @classmethod
    def unique_question_ids(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in values if value.strip()))
