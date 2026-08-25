import type { Answer, Engagement, Phase, TeamDecisionStatus } from "@/shared/api/types";
import type { ReviewState } from "@/features/review/api";
import { formatAnswerValue } from "@/shared/lib/format";
import { TEAM_REGISTRY } from "@/shared/lib/teamRegistry.generated";

/**
 * Product language for people using GovHub.
 *
 * The backend deliberately keeps its durable workflow vocabulary (`SEAL`,
 * `DISPATCHED`, routing, triggered teams). Those names are contracts and audit
 * facts. This module is the presentation boundary: the UI describes the same
 * facts in the words from the UI Specification Addendum, without leaking the
 * state machine into submitter or reviewer screens.
 */
export interface PhaseLanguage {
  label: string;
  activeLabel: string;
  detail: string;
  completeLabel: string;
}

export const PHASE_LANGUAGE: Record<Phase, PhaseLanguage> = {
  INTAKE: {
    label: "Intake",
    activeLabel: "Intake in progress",
    detail: "Tell us about the request",
    completeLabel: "Intake complete",
  },
  CONFIRM_INTAKE: {
    label: "Intake",
    activeLabel: "Checking what was found",
    detail: "Check answers found in your documents",
    completeLabel: "Intake complete",
  },
  TEAM_QUESTIONS: {
    label: "Team questions",
    activeLabel: "Team questions in progress",
    detail: "Answer once for every team that asked",
    completeLabel: "Team questions complete",
  },
  SEAL: {
    label: "Finalize information",
    activeLabel: "Finalizing information",
    detail: "Check and submit the request",
    completeLabel: "Information finalized",
  },
  DISPATCHED: {
    label: "Submitted",
    activeLabel: "Submitted",
    detail: "Review teams are working",
    completeLabel: "Submitted",
  },
};

export const SUBMIT_REQUEST_LABEL = "Submit request";
export const START_REQUEST_LABEL = "Start a new request";
export const NEW_REQUEST_LABEL = "New request";
export const REVIEW_CONFIRM_LABEL = "Review and confirm";
/** The dedicated way into the submit flow. Kept distinct from "View status",
 * which now only ever shows progress. */
export const REVIEW_SUBMIT_LABEL = "Review and submit";
export const REVIEWER_QUEUE_LABEL = "My portfolio";
export const GOVERNANCE_ASSISTANT_LABEL = "Governance assistant";
export const CLOSED_REQUESTS_LABEL = "Closed complete / Closed incomplete / Withdrawn";
// The required first upload is no longer one PowerPoint: any mix of DOCX,
// PPTX and PDF is read, and several can be dropped at once.
export const SOLUTION_OVERVIEW_LABEL = "solution documents";
export const RELEVANCE_ACCEPT_THRESHOLD = 0.85;
/** SUB-27 fallback. The current clarification/status APIs do not yet publish
 * a submitter SLA allowance or due date; replace this fallback with that live
 * field as soon as it is added to the backend contract. */
export const SUBMITTER_CLARIFICATION_SLA_DAYS = 5;

/** Human-readable request type from the live answer returned by the session
 * API. The two known catalogue values only need grammatical normalization;
 * an unfamiliar future value is preserved rather than guessed. */
export function requestTypeLabel(answers: readonly Answer[]): string {
  const answer = answers.find((item) => item.questionId === "request_type");
  const value = answer ? formatAnswerValue(answer.value).trim().replace(/[.!?]+$/, "") : "Governance";
  return value === "Software Vendor Renewals" ? "Software Vendor Renewal" : value;
}

/** The backend does not yet return a Task Force Lead assignment. Until it
 * does, show the live LOB/BU input as assignment context without inventing a
 * person or group. */
export function primaryLineOfBusinessLabel(answers: readonly Answer[]): string {
  const answer = answers.find((item) => item.questionId === "LOB.1");
  return answer ? formatAnswerValue(answer.value) : "Pending backend assignment";
}

/** Required fallback from the UI specification when the deck has not yielded
 * a solution name yet. It keeps draft rows named and keeps IDs secondary. */
export function draftRequestTitle(startedAt: string | Date = new Date()): string {
  const date = startedAt instanceof Date ? startedAt : new Date(startedAt);
  const safeDate = Number.isNaN(date.getTime()) ? new Date() : date;
  return `Draft request, started ${safeDate.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
  })}`;
}

const PLACEHOLDER_REQUEST_TITLE = /^(?:draft request(?:,.*)?|untitled(?: ai)? submission|new request|governance request)$/i;

/**
 * A request name is part of the story, not a database placeholder.
 *
 * Prefer a real backend/local title. Until auto-naming has produced one, use
 * the uploaded solution document and request type so the submitter and
 * reviewer see the same useful name. This is presentation-only: it does not
 * write a guessed title back to the governed record.
 */
export function requestDisplayTitle(options: {
  serverTitle?: string | null;
  localTitle?: string | null;
  documentNames?: readonly string[];
  requestType?: string | null;
}): string {
  const candidates = [options.serverTitle, options.localTitle]
    .map((value) => value?.trim() ?? "")
    .filter(Boolean);
  const named = candidates.find((value) => !PLACEHOLDER_REQUEST_TITLE.test(value));
  if (named) return named;

  const filename = options.documentNames?.find(Boolean);
  if (filename) {
    const stem = filename.replace(/\.(?:pptx?|docx?|pdf)$/i, "").trim();
    const solution = stem
      .replace(/[\s_-]+solution[\s_-]+overview.*$/i, "")
      .replace(/[\s_-]+svr[\s_-]+demo.*$/i, "")
      .replace(/[_-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (solution) {
      return options.requestType === "Software Vendor Renewals"
        ? `${solution} Vendor Renewal`
        : solution;
    }
  }

  return candidates[0] || "Governance request";
}

/** Normalizes legacy team-selection prose supplied by question/rule seeds.
 * Durable field names stay untouched; only copy shown to a person changes. */
export function canonicalTeamCopy(value: string): string {
  return value
    .replace(/\bengages\b/gi, "activates")
    .replace(/\bengaged\b/gi, "activated")
    .replace(/\brouted\b/gi, "activated")
    .replace(/team's engagement/gi, "team's role");
}

/** Exact role language from Part C of the Aug 14 UI specification. */
export const TEAM_ROLE_LABEL: Record<Engagement, "Approver" | "Informed"> = {
  approver: "Approver",
  informed: "Informed",
};

/** Reviewer state labels are normalized here instead of trusting whichever
 * wording an older API response happened to carry. */
export const REVIEW_STATE_LABEL: Record<ReviewState, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  waiting_on_submitter: "Waiting on the submitter",
  on_hold_tfl: "On hold with the Task Force Lead",
  decided: "Decided",
};

export function submitterTeamStateLabel(status: TeamDecisionStatus): string {
  // "Waiting on me": this label is read BY the submitter, about their own
  // outstanding action, so it is written from their side.
  if (status === "clarification_requested") return "Waiting on me";
  if (status === "approved") return "Decided (Approved)";
  if (status === "rejected") return "Decided (Rejected)";
  if (status === "conditions") return "Decided (Approved with conditions)";
  if (status === "informed") return "No decision required";
  // A dispatched team nobody has picked up yet is NOT started. The submitter
  // screen said "In progress" while the reviewer's own screen said "Not
  // started" for the same team at the same moment — one of them had to be
  // wrong, and it was this one.
  return "Not started";
}

/** Teams that were ever candidates for THIS request, and how many of them sat
 * it out.
 *
 * "19 not involved" was `routing.ruledOut.length` — every team in the system
 * that did not fire. On a Software Vendor Renewal that counts twelve teams the
 * request type alone excluded: they were never candidates, so presenting them
 * as filtered-out overstates the narrowing, and 4 + 19 = 23 gave the whole
 * catalogue away as the denominator.
 *
 * In scope = teams holding questions for this request type, UNION the teams
 * that actually triggered. The union matters: trigger rules are mostly not
 * request-type scoped, so a team can fire while having nothing to ask (EDOM on
 * a vendor renewal — an `informed` team, notified rather than questioned).
 * Without it this could report fewer in scope than activated.
 */
export function notInvolvedCount(
  triggeredTeamIds: string[],
  requestType: string | null,
): number {
  const triggered = new Set(triggeredTeamIds);
  let inScope = triggered.size;
  for (const team of TEAM_REGISTRY) {
    if (triggered.has(team.teamId)) continue;
    const scoped = team.requestTypes;
    // `null` = asks on every request type. An empty list = asks on none, so it
    // is only in scope if it actually triggered, which it did not.
    if (scoped === null || (requestType !== null && scoped.includes(requestType))) inScope += 1;
  }
  return Math.max(0, inScope - triggered.size);
}

/** Is this team question still outstanding?
 *
 * The mirror of the backend's `needs_more` (app/graph/state.py), whose own
 * docstring records that `existingAnswer is None` was the wrong test: it goes
 * true the instant ANY value lands. A rejected pre-fill writes a blank on
 * purpose so the question re-opens, and a partial answer leaves declared parts
 * unmet — both are still outstanding, and both were being counted as done, so
 * "0 questions left" could sit next to questions the form still showed empty.
 */
export function isOutstanding(question: { existingAnswer: Answer | null }): boolean {
  const answer = question.existingAnswer;
  if (answer === null) return true;
  // "Does not apply" is a settled answer with an empty value, not a gap.
  if (answer.source === "not_applicable") return false;
  const value = answer.value;
  const blank =
    value === null ||
    value === undefined ||
    value === "" ||
    (Array.isArray(value) && value.length === 0);
  if (blank) return true;
  return (answer.coverage?.unmet?.length ?? 0) > 0;
}

/** The request type on record, or null before it is answered. */
export function requestTypeOf(answers: Answer[]): string | null {
  const answer = answers.find((a) => a.questionId === "request_type");
  return typeof answer?.value === "string" ? answer.value : null;
}

/** "3 approvers, 1 informed" — the split behind the activated count.
 *
 * Approver and Informed are both roles held by an ACTIVATED team, so both stay
 * in the headline count; splitting informed teams out of it would reintroduce
 * the ambiguity that "not involved" was fixed to remove. This second line
 * exists so a submitter can still see how many of those teams can actually
 * block the request. Returns "" when there is nothing to break down.
 */
/**
 * The activated teams BY NAME, split by what each one actually does.
 *
 * "3 approvers, 1 informed" told a submitter how many people were about to
 * look at their request but not who, which is the only part they can act on —
 * an approver can block them, an informed team cannot, and until this said so
 * every activated team read as a gate. Names also make the count checkable:
 * a submitter who knows Privacy should be here can see whether it is.
 *
 * Returns an empty array when nothing is activated, so callers can render
 * nothing rather than an empty heading.
 */
export function engagementRoster(
  triggered: { teamName: string; engagement?: Engagement | null }[],
): { label: string; engagement: Engagement; teams: string[] }[] {
  const named = (engagement: Engagement) =>
    triggered.filter((team) => team.engagement === engagement).map((team) => team.teamName);
  const approvers = named("approver");
  const informed = named("informed");
  // `teams` stays an array of names, not a joined string: every caller has
  // been rendering it as one run-on line of text, which is unreadable past
  // two or three teams. Handing back names lets each caller render its own
  // chips instead of re-splitting a string it never should have received
  // joined in the first place.
  const groups: { label: string; engagement: Engagement; teams: string[] }[] = [];
  if (approvers.length) {
    groups.push({
      label: approvers.length === 1 ? "Approver" : "Approvers",
      engagement: "approver",
      teams: approvers,
    });
  }
  if (informed.length) {
    // Named separately and worded as a non-gate, because an informed team
    // appearing in the same list as the approvers reads as another wait.
    groups.push({ label: "Informed (no decision needed)", engagement: "informed", teams: informed });
  }
  return groups;
}


/** The one place the routing headline's numbers are worked out, so the eight
 * surfaces that show it cannot disagree about what they mean. */
export function routingSummary(
  state: {
    routing: { triggered: { teamId: string }[] };
    answers: Answer[];
    teamQuestions: { existingAnswer: Answer | null }[];
  },
  options: { includeQuestions?: boolean } = {},
): string {
  const triggered = state.routing.triggered.map((t) => t.teamId);
  const notInvolved = notInvolvedCount(triggered, requestTypeOf(state.answers));
  const remaining = options.includeQuestions
    ? state.teamQuestions.filter(isOutstanding).length
    : undefined;
  return teamSelectionSummary(triggered.length, notInvolved, remaining);
}

export function teamSelectionSummary(
  activated: number,
  ruledOut = 0,
  questionsRemaining?: number,
): string {
  const teams = `${activated} ${activated === 1 ? "team" : "teams"} activated`;
  const ruledOutCopy = ruledOut > 0 ? `, ${ruledOut} not involved` : "";
  const questions = questionsRemaining === undefined
    ? ""
    : `. ${questionsRemaining} ${questionsRemaining === 1 ? "question" : "questions"} left`;
  return `${teams}${ruledOutCopy}${questions}.`;
}
