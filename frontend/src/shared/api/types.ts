/**
 * TypeScript mirror of the Submitter Flow API contract.
 *
 * The whole app is driven by ONE object: `AgentState`. Every state-changing
 * endpoint returns it, and `GET /sessions/{id}` carries it as `state`. There
 * is no second source of truth on the client — no locally reconstructed
 * routing, no locally cached question bank, no localStorage transcript.
 *
 * If the contract changes, change this file in the same commit.
 */

// ---------------------------------------------------------------------------
// Error
// ---------------------------------------------------------------------------

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

/** Thrown by the API client so callers can `instanceof` it and read `.error`. */
export class ApiRequestError extends Error {
  readonly status: number;
  readonly error: ApiError;

  constructor(status: number, error: ApiError) {
    super(error.message || `Request failed with status ${status}`);
    this.name = "ApiRequestError";
    this.status = status;
    this.error = error;
  }
}

// ---------------------------------------------------------------------------
// Questions & answers
// ---------------------------------------------------------------------------

export type QuestionType = "text" | "number" | "date" | "boolean" | "select" | "multiselect";

export interface Question {
  questionId: string;
  /** The question EXACTLY as the governance workbook wrote it. This is the
   * question of record — the wording the submitter's answer is filed against,
   * and the wording a reviewer will read it under. It is never replaced,
   * never rewritten in place, and always reachable in the UI (see
   * components/interview/QuestionSource). */
  text: string;
  type: QuestionType;
  required: boolean;
  options: string[];
  evidenceHints: string[];
  /** Submitter-facing "why am I being asked this" copy. The agent explaining itself. */
  rationale: string | null;
  /** Submitter-facing "how do I answer this" — what the reviewing team wants
   * and where to find it. Team questions arrive from a spreadsheet and are
   * frequently unanswerable without it. */
  helpText: string | null;
  /** A suggested answer for a question the submitter cannot answer yet — the
   * GOV Number is assigned by the hub, not held by the person filling the
   * form. Pre-fill an empty field with it and let them overwrite; it is a
   * suggestion, not a value, and nothing is recorded until they submit. */
  defaultValue: string | null;
  /** The workbook author's note to themselves, lifted out of the question. */
  editorialNote: string | null;
  /** The same question rewritten so a person can read it, WITHOUT changing
   * what it asks. Purely additive: `text` above stays the question of record
   * forever, and this is only how the assistant SAYS it out loud.
   *
   * Null until the phrasing pass has run for a question, which is why every
   * render site falls back to `asAsked(text)` rather than assuming it. */
  conversationalText: string | null;
}

export type AnswerSource =
  | "typed"
  | "doc_extracted"
  | "ai_inferred"
  | "cascaded"
  | "confirmed"
  /** An already-uploaded document IS the artifact a team asked for — a
   * different claim from `doc_extracted` ("this text says the answer is X").
   * `documentIds` names the file(s). */
  | "doc_attached"
  /** The submitter said this question does not apply to their submission.
   * A real answer of record with an empty value — and deliberately NOT the
   * same as a blank `typed` answer, which is what rejecting a prefill writes
   * in order to RE-OPEN the question. Sharing one representation made a
   * skipped question come straight back and the interview stall on it. */
  | "not_applicable"
  /** The submitter explicitly said the requested information is unavailable.
   * This is a visible answer, not workflow navigation and not a skip. */
  | "not_available"
  /** The submitter deliberately passed on the question, using the Skip
   * control. Its own source because it claims something different from
   * `not_applicable`: that one asserts the row does not apply to the
   * request, this one says only that the submitter did not answer it. A
   * reviewer needs to tell those apart, and both apart from a gap nobody
   * has reached yet.
   *
   * Only reachable on TEAM questions. An intake question decides which teams
   * are engaged at all, so it has no Skip control — skipping one would not
   * leave a gap in the record, it would leave a team never knowing the
   * request existed. */
  | "skipped_by_user"
  /** The assistant DRAFTED this answer and the submitter sent it unchanged.
   * Held apart from `typed` deliberately: people agree with a plausible
   * suggestion far more readily than they would write the same words
   * themselves, so a reviewer weighing the answer needs to know which
   * happened. */
  | "ai_suggested_accepted"
  /** The assistant drafted it and the submitter edited it before sending.
   * Stronger evidence than accepting a draft wholesale, weaker than writing
   * it cold — its own state because it is genuinely a third thing. */
  | "ai_suggested_edited";

export interface Answer {
  questionId: string;
  /** The question text as asked — so nothing has to be looked up client-side. */
  text: string;
  value: unknown;
  source: AnswerSource;
  /** 0–1. Present for machine-derived answers (doc_extracted / ai_inferred). */
  relevanceScore: number | null;
  /** Where it came from, as prose for a human. Never parse this — use
   * `documentIds` for the machine-readable link. */
  provenance: string | null;
  /** Uploaded file(s) this answer rests on. Populated for `doc_attached`. */
  documentIds: string[];
  /** Which of the question's declared PARTS this answer actually covers.
   * Absent for the large majority of questions, which have no declared parts
   * yet. Present once a question has been decomposed, and is what turns
   * "answered" into "answered, but still needs the contract type" instead of
   * a binary answered/not-answered. */
  coverage?: Coverage | null;
}

export interface Coverage {
  /** Requirement ids this answer genuinely supplies. */
  met: string[];
  /** Requirement ids still outstanding. */
  unmet: string[];
  /** requirementId -> a short clause naming what's still missing, written so
   * it can be shown to the submitter as-is. */
  notes: Record<string, string>;
  /** Ids still in `unmet` that the graph has stopped pursuing in chat — the
   * submitter was genuinely asked and pushed on, this isn't a gap nobody
   * noticed. A row whose only unmet ids are all given up is why a blank
   * `value` can still belong to a "dealt with" question (see AnswerLedger's
   * `blank` handling) rather than reading as skipped or missed. */
  givenUp: string[];
}

/** One free-text exchange, pinned to the question that was visible when the
 * submitter sent it. The live graph may advance phases before the response
 * arrives; this snapshot is the transcript and must not be reconstructed
 * from the new `currentQuestion`. */
export interface ChatTurn {
  message: string;
  reply: string;
  captured: Answer[];
  question: Question | null;
  questionNumber: number | null;
}

/** Answers the submitter did not give to THIS question are proposals until a
 * human accepts or edits them.
 *
 * `doc_attached` is included: the matcher deciding a deck satisfies a team's
 * artifact list is a judgement call, and one a submitter must be able to
 * overrule before it reaches a reviewer. So is `cascaded`: the submitter did
 * answer the fact, but under someone else's wording, and only they can say
 * whether that wording meant the same thing here. */
export function isPrefill(a: Answer): boolean {
  return (
    a.source === "doc_extracted" ||
    a.source === "ai_inferred" ||
    a.source === "cascaded" ||
    a.source === "doc_attached"
  );
}

// ---------------------------------------------------------------------------
// Routing
// ---------------------------------------------------------------------------

export type Engagement = "approver" | "informed";
export type RiskTier = "LOW" | "MED" | "HIGH";

/** How many questions this team asks at all, how many this request type
 * triggers, and how many are answered. `catalog` is the number that stops a
 * 56-question team showing one row from reading as data loss. */
export interface TeamQuestionCounts {
  catalog: number;
  relevant: number;
  answered: number;
}

export interface TriggeredTeam {
  teamId: string;
  teamName: string;
  engagement: Engagement;
  riskTier: RiskTier;
  slaHours: number;
  /** Which published rules fired — the audit trail for this decision. */
  matchedRuleIds: string[];
  /** Verbatim source text of each firing rule, from the governance workbook. */
  sourceTexts: string[];
  questionCounts: TeamQuestionCounts;
}

export interface RuledOutTeam {
  teamId: string;
  teamName: string;
}

export interface UndecidedTeam {
  teamId: string;
  teamName: string;
  /** Question ids that could still decide this team, either way. */
  pendingFields: string[];
}

export interface Routing {
  triggered: TriggeredTeam[];
  ruledOut: RuledOutTeam[];
  undecided: UndecidedTeam[];
  /** True when no remaining answer can add or remove a team. */
  complete: boolean;
}

// ---------------------------------------------------------------------------
// Skipped questions — what the agent chose NOT to ask, and why
// ---------------------------------------------------------------------------

export type SkipReason = "not_applicable_to_request_type" | "cannot_change_routing";

export interface SkippedQuestion {
  questionId: string;
  text: string;
  skipReason: SkipReason;
}

// ---------------------------------------------------------------------------
// Progress / team questions
// ---------------------------------------------------------------------------

export interface Progress {
  asked: number;
  remaining: number;
  skipped: number;
  teamsDecided: number;
  teamsTotal: number;
}

/**
 * What a row in a team's questionnaire actually is. The workbook does not say;
 * the seed pipeline works it out. These are not interchangeable — see
 * `scripts/ingest_team_questions.py`.
 *
 * `field` is the one that changes the UI: a roster/reference value belongs in
 * a form block with its siblings, not in its own conversational turn. OAGC
 * alone opens with eleven of them.
 */
export type QuestionKind = "artifact" | "question" | "field" | "conditional" | "note";

export interface TeamQuestion {
  questionId: string;
  /** Verbatim from the team's questionnaire. Same contract as `Question.text`:
   * this is what the answer is recorded against, so it is never replaced by
   * the friendlier phrasing below. */
  text: string;
  type: QuestionType;
  required: boolean;
  options: string[];
  /** Every team that asked a version of this question — asked once, answered once. */
  appliesToTeams: string[];
  kind: QuestionKind;
  /** Which form block a `field` belongs to ("Business Owner"). Null otherwise. */
  group: string | null;
  /** What this team is looking for and where to find it. */
  helpText: string | null;
  /** A suggested answer for a question the submitter cannot answer yet — the
   * GOV Number is assigned by the hub, not held by the person filling the
   * form. Pre-fill an empty field with it and let them overwrite; it is a
   * suggestion, not a value, and nothing is recorded until they submit. */
  defaultValue: string | null;
  /** The workbook author's note to themselves — rendered as an aside, never as
   * part of the question. "(INCLUDE SELECTIONS)", "ADD THIS QUESTION", "NEW". */
  editorialNote: string | null;
  /** The row rewritten so a person can read it, WITHOUT changing what it asks.
   * Additive only — `text` above remains the question of record. Null until
   * the phrasing pass has run, so every call site falls back to `asAsked`. */
  conversationalText: string | null;
  /** Already on record (most often source="cascaded" from an intake answer). */
  existingAnswer: Answer | null;
}

// ---------------------------------------------------------------------------
// The graph state — the whole client-visible world
// ---------------------------------------------------------------------------

export type Phase =
  | "INTAKE"
  /** PRD phase 4 — the HUMAN gate on machine-derived intake answers. Reached
   * when routing has fully resolved but one or more of the answers that
   * resolved it is still an unconfirmed prefill, which is the normal outcome
   * of uploading a charter. `currentQuestion` is null here: the whole SET
   * needs one decision, not one question at a time. Rejecting a prefill
   * blanks it, re-opens routing and drops the phase back to INTAKE, so the
   * gate genuinely holds. */
  | "CONFIRM_INTAKE"
  | "TEAM_QUESTIONS"
  | "SEAL"
  | "DISPATCHED";

export interface AgentState {
  phase: Phase;
  currentQuestion: Question | null;
  answers: Answer[];
  routing: Routing;
  skipped: SkippedQuestion[];
  progress: Progress;
  teamQuestions: TeamQuestion[];
  /** Every file uploaded so far. In state (not just the upload response) so a
   * reload still shows attachments and `documentIds` resolve to filenames. */
  documents: ApiDocument[];
  ticketId: string | null;
}

export interface WorkspaceIdentity {
  assistantName: string;
  assistantDescription: string;
  assistantAvatar: string;
  channels: Record<Phase, string>;
}

// ---------------------------------------------------------------------------
// Session envelopes
// ---------------------------------------------------------------------------

export type SessionStatus = "active" | "sealed" | "dispatched" | "complete";

/** POST /sessions */
export interface SessionCreated {
  sessionId: string;
  submissionId: string;
  workspace: WorkspaceIdentity;
  state: AgentState;
}

/** GET /sessions/{sessionId} */
export interface SessionEnvelope {
  sessionId: string;
  submissionId: string;
  workspace: WorkspaceIdentity;
  status: SessionStatus;
  state: AgentState;
}

/** POST /sessions/{sessionId}/answer, POST /sessions/{sessionId}/seal */
export interface StateResult {
  state: AgentState;
}

// ---------------------------------------------------------------------------
// Scoring — Quality of Submission + Risk dials. Not in api/openapi.yaml;
// internal to this build (see backend/src/govhub/engine/services/scoring_service.py).
// ---------------------------------------------------------------------------

export interface RubricItemResult {
  id: string;
  text: string;
  weight: "high" | "medium" | "low";
  pointsPossible: number;
  pointsEarned: number;
  /** "yes"/"no" for a binary (risk) item, "full"/"partial"/"none" for a
   * graded (quality) item — whichever that item's own rubric config uses. */
  credit: string;
  rationale: string;
}

export interface QualityScore {
  score: number;
  threshold: number;
  accepted: boolean;
  failingItems: string[];
  items: RubricItemResult[];
}

export interface RiskScore {
  score: number;
  band: "low" | "medium" | "high";
  forcedHigh: boolean;
  items: RubricItemResult[];
}

/** GET /sessions/{sessionId}/scores */
export interface SubmissionScores {
  submissionId: string;
  summary: string;
  quality: QualityScore;
  risk: RiskScore;
  computedAt: string;
  fromCache: boolean;
}

export interface ChatHistoryTurn {
  role: "ai" | "user";
  content: string;
}

/** An answer the assistant PROPOSED, for the submitter to edit or send.
 *
 * Never an answer of record on its own. It becomes one only when they press
 * send, through the ordinary answer endpoint, carrying an `ai_suggested_*`
 * source so the file shows they agreed to it rather than wrote it.
 *
 * Offered only after the assistant has already tried twice to explain the
 * question, and never for a routing question or one whose wording marks it as
 * compliance, privacy or security load-bearing — those get a narrowing
 * question instead, so the submitter is the one asserting the answer. */
export interface AnswerDraft {
  questionId: string;
  /** Already validated against the question's own type and options server-side. */
  value: unknown;
  /** The value rendered for display — a joined list, a stringified boolean. */
  displayValue: string;
  /** One short clause naming what the draft was built from. */
  rationale: string;
}

/** POST /sessions/{sessionId}/chat — one message can capture several answers. */
export interface ChatResult {
  reply: string;
  captured: Answer[];
  /** Present only on the turn it was offered, so a reload never resurrects a
   * stale draft card. */
  draft?: AnswerDraft | null;
  state: AgentState;
}

// ---------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------

export type DocType = "docx" | "pptx" | "pdf";
export type ExtractionStatus = "pending" | "complete" | "failed";

/** A model's read on whether an upload belongs to a governance request.
 *
 * ADVISORY. It never blocks or removes anything — the submitter is shown it,
 * asked to confirm, and may carry on with the document as uploaded. */
export interface DocumentRelevance {
  relevant: boolean;
  /** One sentence naming what the document appears to be. */
  reason: string;
}

export interface ApiDocument {
  documentId: string;
  filename: string;
  docType: DocType;
  uploadedAt: string;
  extractionStatus: ExtractionStatus;
  /** `null` means the check did not run — NOT that the document is fine.
   *  Render nothing in that case; absence is not approval. */
  relevance?: DocumentRelevance | null;
}

/** POST /sessions/{sessionId}/documents */
export interface DocumentUploadResult {
  documents: ApiDocument[];
  state: AgentState;
}

// ---------------------------------------------------------------------------
// Ingest progress — GET /sessions/{sessionId}/ingest-progress
//
// The upload above is the longest call in the product. This is what the server
// is doing while it runs. Every number is observed rather than interpolated,
// which is the property the UI depends on: a stage that stalls must look
// stalled, not animate toward a finish that is not coming.
// ---------------------------------------------------------------------------

export type IngestStage = "reading_text" | "extracting" | "matching" | "done";
export type IngestFileStage = "queued" | "reading_text" | "extracting" | "done" | "failed";

export interface IngestFileProgress {
  filename: string;
  docType: string;
  stage: IngestFileStage;
  /** Null until parsing finishes. Zero is a real answer — a scanned PDF with
   * no text layer — and is why extraction found nothing in it. */
  characters: number | null;
  passesDone: number;
  /** Null until the question bank has been sized for this file. */
  passesTotal: number | null;
  captured: number;
}

export interface IngestMatchingProgress {
  /** Every retained document, not only the files just uploaded. */
  documents: number;
  documentsDone: number;
  questions: number;
}

export interface IngestProgress {
  active: boolean;
  stage: IngestStage;
  startedAt: string;
  fileIndex: number;
  fileCount: number;
  captured: number;
  files: IngestFileProgress[];
  matching: IngestMatchingProgress | null;
}

// ---------------------------------------------------------------------------
// Turn progress — GET /sessions/{sessionId}/turn-progress
//
// What the assistant is doing during the several seconds a chat turn takes.
// The same honesty contract as ingest progress above, and for the same reason:
// a stage is reported only while that work is genuinely in flight, never as a
// canned sequence played on a timer over the top of the wait. A stage that
// stalls must look stalled, and a turn that has ended must show nothing.
//
// `null` is a real and expected answer — no turn is in flight right now.
// ---------------------------------------------------------------------------

/**
 * Which call is running, mapped to what the backend actually does:
 *   reading    the understand call is in flight
 *   checking   validation plus the relevance judge are running
 *   writing    the compose call is in flight
 *   reviewing  the reflect call is in flight, or a recompose retry
 *
 * A turn does not necessarily pass through all four — reflect may not run at
 * all — so this is a set of possible states, not a sequence to step through.
 */
export type TurnStage = "reading" | "checking" | "writing" | "reviewing";

export interface TurnProgress {
  stage: TurnStage;
  /**
   * The submitter-facing line, authored server-side and rendered verbatim.
   * The client deliberately holds NO stage → text map: the wording belongs
   * next to the work it describes, and a second copy in the browser would
   * drift from it the first time either side changed.
   */
  label: string;
  /** ISO8601 — when THIS stage began, not when the turn began. */
  startedAt: string;
}

// ---------------------------------------------------------------------------
// Dispatch & status
// ---------------------------------------------------------------------------

export type TeamRecordStatus = "in_review";

export interface TeamRecord {
  teamId: string;
  recordId: string;
  status: TeamRecordStatus;
  slaStartAt: string;
}

/** POST /submissions/{submissionId}/dispatch */
export interface DispatchResult {
  ticketId: string;
  dispatchedAt: string;
  teamRecords: TeamRecord[];
  state: AgentState;
}

export type OverallStatus = "in_progress" | "in_review" | "decided" | "discarded";

/** `informed` is a real status, not a missing one: the team is notified and
 *  never asked, so it never reaches a decision. It used to report as
 *  `in_review` and sit there forever, which also kept the whole request
 *  reading as in review after every approver had signed off. */
export type TeamDecisionStatus =
  | "in_review"
  | "clarification_requested"
  | "approved"
  | "rejected"
  | "conditions"
  | "informed";

export interface TeamStatus {
  teamId: string;
  /** Present on the response itself. The screen used to look this up from the
   *  browser-local session record, so a submission raised anywhere else showed
   *  raw ids down the page. */
  teamName: string;
  engagement: string;
  slaHours: number;
  status: TeamDecisionStatus;
  state?: string | null;
  stateLabel: string;
  clockState: "running" | "paused" | "stopped" | "off";
  sla?: {
    applies: boolean;
    slaHours: number;
    slaDays: number;
    startedAt: string | null;
    dueAt: string | null;
    status: "ok" | "nearly_due" | "overdue" | "not_applicable";
    elapsedSeconds: number;
    elapsedDays: number;
    remainingSeconds: number | null;
    remainingDays: number | null;
    usedPct: number;
    pausedSeconds: number;
    pausedDays: number;
    /** Always false — a dispatched request's clock never pauses. */
    isPaused: boolean;
    /** Whether elapsed is advancing right now (false on weekends/holidays). */
    accruing: boolean;
    stoppedAt: string | null;
  } | null;
  decisionRationale?: string | null;
  decidedAt?: string | null;
}

/** GET /submissions/{submissionId}/status */
export interface SubmissionStatus {
  submissionId: string;
  /** What the request is CALLED — written from its documents, overridable by
   *  the submitter. Null until a document has been read and nobody has named
   *  it by hand. */
  title?: string | null;
  ticketId: string | null;
  overallStatus: OverallStatus;
  requestSla: import("@/features/review/api").RequestSla | null;
  teams: TeamStatus[];
  /** The live review meeting, if a governance team asked for one or the Task
   *  Force Lead called one. Read-only here: the submitter neither schedules
   *  it nor minutes it, but it is time booked in their project, and the
   *  minutes are the record of what governance decided about their request. */
  meeting?: import("@/features/review/api").ReviewMeeting | null;
  /** The Task Force Lead assigned to this request, once dispatch has run.
   *  Deliberately narrow — just who, which team, and since when — the
   *  Lead's own working detail (assignment rule, complexity, audit trail)
   *  lives in their own workspace, not here. */
  assignedLead?: { leadName: string; groupName: string; assignedAt: string } | null;
}
