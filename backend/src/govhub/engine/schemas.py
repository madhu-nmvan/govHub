"""
Pydantic request/response models — field-for-field mirrors of
`api/openapi.yaml` components/schemas. Field names are camelCase on purpose
(matching the wire contract exactly), not PEP8 snake_case: this file is the
JSON contract, not internal Python.

`AgentState` is the centrepiece: it is what every state-changing endpoint
returns, and it is a direct projection of the checkpointed LangGraph state
(app/graph/state.py `to_agent_state`). One shape, one source.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Error
# ---------------------------------------------------------------------------


class Error(BaseModel):
    code: str
    message: str
    details: Optional[dict[str, Any]] = None


class ApiException(Exception):
    """Raised by services; translated to an HTTP response with an Error body."""

    def __init__(self, status_code: int, code: str, message: str, details: Optional[dict] = None):
        self.status_code = status_code
        self.error = Error(code=code, message=message, details=details)
        super().__init__(message)


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

Phase = Literal["INTAKE", "CONFIRM_INTAKE", "TEAM_QUESTIONS", "SEAL", "DISPATCHED"]
SessionStatus = Literal["active", "sealed", "dispatched", "discarded"]
QuestionType = Literal["text", "number", "date", "boolean", "select", "multiselect"]
AnswerSource = Literal[
    "typed", "doc_extracted", "ai_inferred", "cascaded", "doc_attached", "confirmed",
    "not_applicable",
    # A literal answer supplied by the submitter via the "Not available"
    # canned response. Unlike `skipped_by_user`, this is an answer of record.
    "not_available",
    # The submitter deliberately passed on the question. Distinct from
    # `not_applicable`, which asserts the row does not apply to this request:
    # this one says only that the submitter did not answer it. A reviewer has
    # to be able to tell those apart, and both apart from a question nobody
    # has reached yet.
    "skipped_by_user",
    # The assistant DRAFTED this answer and the submitter sent it unchanged.
    # Held apart from `typed` deliberately: people agree with a plausible
    # suggestion far more readily than they would produce the same words
    # themselves, so a reviewer weighing an answer needs to know which of those
    # happened. See app/ai/drafting.py for what may be drafted at all.
    "ai_suggested_accepted",
    # The assistant drafted it and the submitter edited it before sending. Not
    # the same as either neighbour: they engaged with the substance and changed
    # it, which is stronger evidence than accepting a draft wholesale and
    # weaker than writing it cold.
    "ai_suggested_edited",
]
# What a row in a team's questionnaire actually is. The workbook does not say,
# so `app/seed/question_type_rule.py` works it out and the ingest persists it —
# see scripts/ingest_team_questions.py. They are not interchangeable: an
# `artifact` goes to the artifact matcher, everything else to fact extraction,
# a `field` belongs in a form block rather than a conversational turn, and a
# `conditional` is not asked until its `askWhen` parent says so.
QuestionKind = Literal["artifact", "question", "field", "conditional", "note"]
SkipReason = Literal["not_applicable_to_request_type", "cannot_change_routing"]
RiskTier = Literal["LOW", "MED", "HIGH"]
Engagement = Literal["approver", "informed"]
OverallStatus = Literal["in_progress", "in_review", "decided", "discarded"]
# `informed` is a real status, not the absence of one: the team is notified
# and never asked, so it never reaches a decision. Reporting it as `in_review`
# left it pending forever and — because the overall status waited on every row
# — kept the whole request reading as in review after every approver had
# signed off.
TeamDecisionStatus = Literal[
    "in_review", "clarification_requested", "approved", "rejected", "conditions", "informed"
]
ClarificationStatus = Literal["requested", "answered"]
DocType = Literal["docx", "pptx", "pdf"]
ExtractionStatus = Literal["pending", "complete", "failed"]


# ---------------------------------------------------------------------------
# AgentState and its parts
# ---------------------------------------------------------------------------


class Question(BaseModel):
    questionId: str
    text: str
    type: QuestionType = "text"
    required: bool = True
    options: list[str] = Field(default_factory=list)
    evidenceHints: list[str] = Field(default_factory=list)
    # Submitter-facing "why am I being asked this". Null for team artifact
    # questions, which carry no routing rationale.
    rationale: Optional[str] = None
    # Submitter-facing "how do I answer this" — what the reviewing team is
    # actually looking for. Team questions arrive from a spreadsheet and are
    # frequently unanswerable without it ("Business Owner on old form").
    helpText: Optional[str] = None
    # A suggested answer for a question the submitter cannot answer yet — the
    # GOV Number is assigned by the hub, not held by the person filling the
    # form. Pre-filled in the UI, never recorded until they accept it.
    defaultValue: Optional[str] = None
    # The workbook author's note to themselves, lifted out of the question so
    # the UI can drop it: "(INCLUDE SELECTIONS)", "ADD THIS QUESTION", "NEW".
    editorialNote: Optional[str] = None
    # The question rewritten so a person can read it, without changing what it
    # asks. ADDITIVE — it never replaces `text` above, and both ship on every
    # question. A friendly rewrite is a paraphrase and paraphrases drift; one
    # that quietly narrowed or widened the ask would have the submitter
    # answering an easier question than their reviewing team posed, with no
    # reviewer able to tell, because the answer of record is stamped with
    # `text`. Shipping both lets the UI render this and reveal `text` behind
    # the ⓘ, so the submitter can always see the exact governance-sheet
    # question they are answering. Null when no rewrite exists; the client
    # falls back to `text`.
    conversationalText: Optional[str] = None


class Coverage(BaseModel):
    """Which of a question's declared PARTS this answer actually covers.

    See app/coverage.py's module docstring for why a question is broken into
    parts at all — the short version: most questions bundle 2-3 separate asks
    into one sentence, and an answer that supplies one of them completely
    should not be treated the same as a question nobody has touched.
    """

    met: list[str] = Field(default_factory=list)
    unmet: list[str] = Field(default_factory=list)
    # requirementId -> a short clause naming what's still missing, written so
    # it can be read back to the submitter: "the actual contract type".
    notes: dict[str, str] = Field(default_factory=dict)
    # Requirement ids still in `unmet` that should_keep_asking (app/coverage.py)
    # has decided are not worth pursuing further in chat. Kept as a subset of
    # `unmet`, not a replacement for it — a reviewer still needs to see the gap
    # exists, this just marks that the submitter was genuinely pressed on it
    # and the graph has stopped asking. Declared here so it survives Pydantic's
    # response serialization; without it, the API silently dropped the one
    # field that distinguishes "never asked" from "asked, pushed on, given up".
    givenUp: list[str] = Field(default_factory=list)


class Answer(BaseModel):
    questionId: str
    text: str = ""
    value: Any = None
    source: AnswerSource
    relevanceScore: Optional[float] = None
    provenance: Optional[str] = None
    # Structured link to the uploaded file(s) behind this answer. Populated
    # for `doc_attached`; empty everywhere else. `provenance` remains the
    # human sentence, this is the machine-readable half.
    documentIds: list[str] = Field(default_factory=list)
    # Absent for the large majority of questions, which have no declared
    # parts yet. Present once a question has been decomposed — see
    # app/coverage.py — and lets an answer be "on record but not finished"
    # instead of forcing a binary answered/not-answered.
    coverage: Optional[Coverage] = None


class TeamQuestionCounts(BaseModel):
    """Three numbers a submitter needs to trust the screen: how many
    questions this team has at all, how many this request type actually
    triggers, and how many are answered. Without `catalog`, a 56-question
    team showing one row looks like data loss."""

    catalog: int = 0
    relevant: int = 0
    answered: int = 0


class TriggeredTeam(BaseModel):
    teamId: str
    teamName: str
    engagement: Engagement
    riskTier: RiskTier
    slaHours: int
    matchedRuleIds: list[str] = Field(default_factory=list)
    sourceTexts: list[str] = Field(default_factory=list)
    questionCounts: TeamQuestionCounts = Field(default_factory=TeamQuestionCounts)


class RuledOutTeam(BaseModel):
    teamId: str
    teamName: str


class UndecidedTeam(BaseModel):
    teamId: str
    teamName: str
    pendingFields: list[str] = Field(default_factory=list)


class Routing(BaseModel):
    triggered: list[TriggeredTeam] = Field(default_factory=list)
    ruledOut: list[RuledOutTeam] = Field(default_factory=list)
    undecided: list[UndecidedTeam] = Field(default_factory=list)
    complete: bool = False


class SkippedQuestion(BaseModel):
    questionId: str
    text: str
    skipReason: SkipReason


class Progress(BaseModel):
    asked: int
    remaining: int
    skipped: int
    teamsDecided: int
    teamsTotal: int


class TeamQuestion(BaseModel):
    questionId: str
    text: str
    type: QuestionType = "text"
    required: bool = True
    options: list[str] = Field(default_factory=list)
    appliesToTeams: list[str] = Field(default_factory=list)
    kind: QuestionKind = "artifact"
    # Which form block a `field` belongs to — "Business Owner", "Information
    # Security Contact". Null for every other kind. Eleven roster fields asked
    # as eleven chat turns is a typing test; asked as one block it is a form.
    group: Optional[str] = None
    helpText: Optional[str] = None
    # A suggested answer for a value the submitter cannot have yet — the
    # GOV Number is assigned by the hub. Pre-filled, never recorded until
    # the submitter submits the field.
    defaultValue: Optional[str] = None
    editorialNote: Optional[str] = None
    # Same contract as Question.conversationalText: a readable rewrite that is
    # shown INSTEAD OF nothing, never instead of `text`. Team questions come
    # straight out of a governance workbook and are the ones most in need of a
    # rewrite, which is exactly why the literal wording has to survive
    # alongside it — a submitter must always be able to check the friendly
    # sentence against the question the reviewing team actually wrote.
    conversationalText: Optional[str] = None
    existingAnswer: Optional[Answer] = None


class AgentState(BaseModel):
    """The whole submitter-visible world, in one object. Returned by every
    state-changing endpoint so a client never has to stitch together two
    calls to know what to render next."""

    phase: Phase
    currentQuestion: Optional[Question] = None
    answers: list[Answer] = Field(default_factory=list)
    routing: Routing = Field(default_factory=Routing)
    skipped: list[SkippedQuestion] = Field(default_factory=list)
    progress: Progress
    teamQuestions: list[TeamQuestion] = Field(default_factory=list)
    # Every file uploaded so far. Part of AgentState (rather than only the
    # upload response) so a reload during TEAM_QUESTIONS can still show what
    # was attached, and so an artifact answer's documentIds resolve to names.
    documents: list[Document] = Field(default_factory=list)
    ticketId: Optional[str] = None


class WorkspaceIdentity(BaseModel):
    """Backend-published labels for the active submitter workflow."""

    assistantName: str
    assistantDescription: str
    assistantAvatar: str
    channels: dict[Phase, str]


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


class SessionCreateRequest(BaseModel):
    sessionId: Optional[str] = None
    # What the submitter calls this request. Optional, and stored on the
    # submission rather than in the client, because the REVIEWER needs it —
    # see models.Submission.title.
    title: Optional[str] = Field(default=None, max_length=200)


class SessionCreated(BaseModel):
    sessionId: str
    submissionId: str
    workspace: WorkspaceIdentity
    state: AgentState


class SessionView(BaseModel):
    sessionId: str
    submissionId: str
    workspace: WorkspaceIdentity
    # A read-only projection of graph state + recorded facts, never a stored
    # phase column.
    status: SessionStatus
    state: AgentState


class StateEnvelope(BaseModel):
    state: AgentState


# ---------------------------------------------------------------------------
# Answer / chat / documents
# ---------------------------------------------------------------------------


class AnswerRequest(BaseModel):
    questionId: str
    value: Any = None
    # "This question does not apply to my submission."
    #
    # Needed as its own flag because a blank `value` alone already means the
    # opposite: rejecting a machine prefill writes a blank precisely so the
    # question RE-OPENS and gets asked directly (see the guard in
    # graph/state.py). Without this, skipping an "if applicable" question
    # recorded a blank the graph read as a rejection and re-served the same
    # question forever.
    notApplicable: bool = False
    # Set ONLY when the submitter is sending an answer the assistant drafted
    # for them, so the record can distinguish agreeing with a suggestion from
    # composing the answer independently.
    #
    # Deliberately a narrow Literal rather than the full AnswerSource: a
    # client must never be able to declare an answer `confirmed`,
    # `doc_extracted` or `cascaded` — those describe how the SYSTEM obtained a
    # value, and letting the browser assert them would let anything launder
    # itself as document-derived. Anything outside these two is rejected by
    # Pydantic before it reaches the graph.
    source: Optional[Literal["ai_suggested_accepted", "ai_suggested_edited"]] = None


class AnswerBatchRequest(BaseModel):
    """A block of reference fields saved together — a business owner's name,
    email, department and supervisor are one card, and asking them as four
    round trips is the tedium `kind: "field"` exists to remove. Every id is
    validated against the same `_answerable_ids` set a single answer is, so
    batching buys speed and nothing else."""

    answers: list[AnswerRequest] = Field(min_length=1, max_length=40)


class ConfirmRequest(BaseModel):
    """Accept prefills already on record — a document extraction, a carry-over
    from intake, an artifact match — without re-answering them.

    No upper bound worth setting below the size of the bank: the whole point
    is "accept the 52 sitting above 90%", and capping it at 40 would mean
    dividing one human decision into two requests for no reason. Ids that
    are not currently unconfirmed prefills are skipped, not refused."""

    questionIds: list[str] = Field(min_length=1, max_length=600)


class ChatHistoryTurn(BaseModel):
    role: Literal["ai", "user"]
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatHistoryTurn] = Field(default_factory=list)


class AnswerDraft(BaseModel):
    """An answer the assistant PROPOSED, for the submitter to edit or send.

    Never an answer of record. It becomes one only when the submitter presses
    send, and then through the ordinary answer endpoint with an
    `ai_suggested_*` source so the file records that they agreed to it rather
    than wrote it.
    """

    questionId: str
    value: Any
    # The value rendered for display — a joined list, a stringified boolean.
    # Precomputed so the client is not re-deriving formatting the backend
    # already had to do to validate it.
    displayValue: str
    # One short clause naming what the draft was built from, so the submitter
    # can judge it without reverse-engineering the reasoning.
    rationale: str = ""


class ChatResult(BaseModel):
    reply: str
    captured: list[Answer] = Field(default_factory=list)
    # Present only on the turn it was offered. Absent on every other turn, so
    # a client that reloads never finds a stale card waiting.
    draft: Optional[AnswerDraft] = None
    state: AgentState


class DocumentRelevance(BaseModel):
    """Whether this upload looks like part of a governance request.

    ADVISORY. Nothing blocks, deletes or re-routes on it — the submitter is
    asked to confirm and may proceed. Absent (`null`) means the check did not
    run, which is not the same as "relevant" and must not be rendered as a
    verdict. See app/ai/doc_relevance.py.
    """

    relevant: bool
    # One short sentence naming what the document appears to be, written to be
    # shown to the submitter.
    reason: str = ""


class Document(BaseModel):
    documentId: str
    filename: str
    docType: DocType
    uploadedAt: datetime
    extractionStatus: ExtractionStatus
    relevance: Optional[DocumentRelevance] = None


class DiscardDocumentsRequest(BaseModel):
    """Uploads to take back out of the request.

    Unknown or already-removed ids are ignored rather than refused: a client
    retrying a request that actually succeeded should not be told it failed.
    """

    documentIds: list[str] = Field(default_factory=list)


class DocumentUploadResult(BaseModel):
    documents: list[Document] = Field(default_factory=list)
    state: AgentState


# ---------------------------------------------------------------------------
# Ingest progress
#
# Read-only, polled while an upload is in flight, and the only endpoint in the
# API that is allowed to be stale — it describes work still happening. See
# app/progress.py for why none of these numbers are ever interpolated.
# ---------------------------------------------------------------------------


class IngestFileProgress(BaseModel):
    filename: str
    docType: str
    stage: Literal["queued", "reading_text", "extracting", "done", "failed"]
    # None until the text has actually been parsed. Zero is a real, useful
    # answer — a scanned PDF with no text layer — and is why this is not
    # defaulted to 0.
    characters: int | None = None
    passesDone: int = 0
    passesTotal: int | None = None
    captured: int = 0


class IngestMatchingProgress(BaseModel):
    documents: int
    documentsDone: int
    questions: int


class IngestProgress(BaseModel):
    active: bool
    stage: Literal["reading_text", "extracting", "matching", "done"]
    startedAt: datetime
    fileIndex: int
    fileCount: int
    captured: int
    files: list[IngestFileProgress] = Field(default_factory=list)
    matching: IngestMatchingProgress | None = None


# ---------------------------------------------------------------------------
# Chat-turn progress
#
# The same read-only, deliberately-stale footing as ingest progress, for the
# other wait a submitter sits through: one chat turn, which is four different
# model-and-code jobs rather than one. There is no `active` flag because there
# is nothing to keep after the turn ends — the whole response is `null` the
# moment nothing is running. See app/progress.py for why a stage is never
# published before its work is genuinely in flight.
# ---------------------------------------------------------------------------


TurnStage = Literal[
    # Chat turn.
    "reading",
    "checking",
    "writing",
    "reviewing",
    # Answer turn. Kept in step with app/progress.py `_TURN_LABELS`: a stage
    # this list does not know about fails RESPONSE validation, so the poll
    # 500s while the work it is reporting on succeeds.
    "saving",
    "routing",
    "matching",
]


class Reaction(BaseModel):
    """What the assistant says back about the answer just given.

    `text` is empty whenever no reaction could be produced — no model
    configured, the call failed, it came back too long, or the question is
    unknown. Empty is a normal outcome, not an error: the client falls back to
    its own deterministic line, which is what the product shipped with.
    """
    text: str


class TurnProgress(BaseModel):
    stage: TurnStage
    # Authored server-side (app/progress.py `_TURN_LABELS`), so the wording of
    # a stage lives with the definition of that stage and the client renders
    # what it is handed instead of maintaining its own copy of the vocabulary.
    label: str
    # When THIS STAGE began, not the turn — the useful number on screen is how
    # long the current job has been running.
    startedAt: datetime


# ---------------------------------------------------------------------------
# Dispatch / status
# ---------------------------------------------------------------------------


class TeamRecord(BaseModel):
    teamId: str
    recordId: str
    status: Literal["in_review"]
    slaStartAt: datetime


class DispatchResult(BaseModel):
    ticketId: str
    dispatchedAt: datetime
    teamRecords: list[TeamRecord] = Field(default_factory=list)
    state: AgentState


class SlaSnapshot(BaseModel):
    applies: bool
    slaHours: int
    slaDays: int
    startedAt: Optional[datetime] = None
    dueAt: Optional[datetime] = None
    status: str
    elapsedSeconds: float
    elapsedDays: float
    remainingSeconds: Optional[float] = None
    remainingDays: Optional[float] = None
    usedPct: int
    pausedSeconds: float
    pausedDays: float
    isPaused: bool
    stoppedAt: Optional[datetime] = None


class RequestSla(BaseModel):
    status: str
    startedAt: Optional[datetime] = None
    dueAt: Optional[datetime] = None
    elapsedDays: float = 0.0
    totalDays: float = 0.0
    remainingDays: Optional[float] = None
    usedPct: int = 0
    isPaused: bool = False
    totalTeams: int = 0
    activeTeams: int = 0
    pausedTeams: int = 0
    decidedTeams: int = 0
    criticalTeamId: Optional[str] = None
    criticalTeamName: Optional[str] = None


class TeamStatus(BaseModel):
    teamId: str
    # The status screen used to look team names up from the browser-local
    # session record, so a submission raised anywhere else rendered raw ids —
    # "ai_program_office", "edom" — down the page. A status response has to
    # describe itself.
    teamName: str = ""
    engagement: str = "approver"
    slaHours: int = 0
    status: TeamDecisionStatus
    state: Optional[str] = None
    stateLabel: str = "In review"
    clockState: str = "running"
    sla: Optional[SlaSnapshot] = None
    decisionRationale: Optional[str] = None
    decidedAt: Optional[datetime] = None


class RenameSubmissionRequest(BaseModel):
    """A name the submitter chose. Wins over any auto-generated one."""

    title: str = Field(min_length=1, max_length=200)


class ReviewMeeting(BaseModel):
    """The one live review meeting a request can have.

    Published to the submitter as read-only fact. They neither call it nor
    minute it — a governance review is the Task Force Lead's to run — but it
    is time booked in their project, and finding out about it from the meeting
    invitation rather than from the request is exactly the gap this closes.

    Written by app/taskforce/service.py; see `_meeting_dto` there, which is
    the single shape all three roles read."""

    meetingId: str
    # Null while the meeting is still only REQUESTED — a reviewing team has
    # asked for one and the Lead has not yet set a type or a date.
    type: Optional[str] = None
    scheduledAt: Optional[datetime] = None
    status: str
    requestedBy: Optional[str] = None
    requestReason: Optional[str] = None
    requestedAt: Optional[datetime] = None
    outcomeSummary: Optional[str] = None
    attachmentName: Optional[str] = None
    attachmentAvailable: bool = False
    minutesRecordedAt: Optional[datetime] = None
    attendeeTeams: list[str] = Field(default_factory=list)


class AssignedLead(BaseModel):
    """The Task Force Lead assigned to this request, as much as a submitter
    needs to know and no more.

    Deliberately narrower than app/routers/taskforce.py's own
    request-detail payload (leadUserId, assignmentRule,
    assignmentConfigVersion, complexity/business-unit metadata, audit
    detail) — that shape is for the Lead's own workspace, gated to
    taskforce-lead/domain-lead. A submitter gets only who is assigned, which
    team they lead, and since when; the rest is internal working detail, not
    something a submitter reads or acts on."""

    leadName: str
    groupName: str
    assignedAt: datetime


class SubmissionStatus(BaseModel):
    submissionId: str
    # What this request is CALLED. Auto-written from the uploaded documents and
    # overridable by the submitter — see submission_service._autoname_from_documents.
    # Null until a document has been read and no name has been set by hand.
    title: Optional[str] = None
    ticketId: Optional[str] = None
    overallStatus: OverallStatus
    requestSla: Optional[RequestSla] = None
    teams: list[TeamStatus] = Field(default_factory=list)
    meeting: Optional[ReviewMeeting] = None
    assignedLead: Optional[AssignedLead] = None
    createdAt: Optional[datetime] = None
    # When anything last HAPPENED to this request. There is no `updated_at`
    # column on `submissions`, so this is derived per read -- see
    # submission_service._last_activity_at for what counts as activity and,
    # more importantly, what does not.
    updatedAt: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Clarifications (post-dispatch)
# ---------------------------------------------------------------------------


class ClarificationAnswer(BaseModel):
    value: Any = None
    provenance: Optional[str] = None


class Clarification(BaseModel):
    clarificationId: str
    # The raw actor id — kept because it is the identity of record.
    askedBy: str
    # Who that IS. `askedBy` alone reached the screen as
    # "REVIEWER:PROCUREMENT", which is a database key shown to a submitter
    # being asked a question by a colleague.
    askedByName: Optional[str] = None
    askedByTeam: Optional[str] = None
    askedAt: Optional[datetime] = None
    target: Literal["submitter", "tfl"] = "submitter"
    question: str
    dedupedTeams: list[str] = Field(default_factory=list)
    # The same team ids, as team NAMES — "asked once, answered once" is only
    # reassuring if the submitter can read who it covers.
    dedupedTeamNames: list[str] = Field(default_factory=list)
    status: ClarificationStatus
    answer: Optional[Answer] = None
    answeredAt: Optional[datetime] = None


class AnswerClarificationRequest(BaseModel):
    answer: ClarificationAnswer


class RaiseClarificationRequest(BaseModel):
    """NOT part of api/openapi.yaml — see app/routers/dev.py. Local stand-in
    for the (separate, out-of-scope) Reviewer flow's "raise a clarification"."""

    questionId: str
    question: str
    askedBy: str


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


class AuditEntry(BaseModel):
    timestamp: datetime
    actor: str
    action: str
    ruleVersion: Optional[str] = None
    details: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Scoring — Quality of Submission + Risk dials.
# Config-driven (app/seed/{quality,risk}_rubric.json), computed by
# app/services/scoring_service.py. Not part of api/openapi.yaml — internal
# to this build, same footing as the /dev router.
# ---------------------------------------------------------------------------


class RubricItemResult(BaseModel):
    id: str
    text: str
    weight: Literal["high", "medium", "low"]
    pointsPossible: float
    pointsEarned: float
    # "yes"/"no" for a binary (risk) item, "full"/"partial"/"none" for a
    # graded (quality) item — whichever the rubric's own items call for.
    credit: str
    rationale: str


class QualityScore(BaseModel):
    score: float
    threshold: float
    accepted: bool
    failingItems: list[str] = Field(default_factory=list)
    items: list[RubricItemResult]


class RiskScore(BaseModel):
    score: float
    band: Literal["low", "medium", "high"]
    forcedHigh: bool
    items: list[RubricItemResult]


class SubmissionScores(BaseModel):
    submissionId: str
    summary: str
    quality: QualityScore
    risk: RiskScore
    computedAt: datetime
    fromCache: bool
