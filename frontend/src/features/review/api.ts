/**
 * The reviewer flow's own client, deliberately separate from src/api/client.ts.
 *
 * The submitter client speaks one language: every call returns `AgentState`,
 * a projection of one checkpointed graph run. A review is not that — it is
 * per-team state on an already-sealed package, several teams in parallel, each
 * with a clock. Sharing a module would mean one file with two vocabularies.
 *
 * Identity is the other difference. The unified authentication service
 * resolves the UXFile actor behind its relay; the browser stores only a
 * presentation workspace marker. Credentials and username-to-engine mappings
 * never ship in this bundle.
 */
import { API_BASE_URL } from "@/shared/api/client";
import { clearUnifiedSession } from "@/shared/api/session";

export type ReviewState =
  | "not_started"
  | "in_progress"
  | "waiting_on_submitter"
  | "on_hold_tfl"
  | "decided";

export interface Account {
  role: "submitter" | "reviewer";
  displayName: string;
  personName: string;
  teamId: string | null;
  teamName: string | null;
  initials: string;
}

export interface RejectionReason {
  code: string;
  label: string;
}

/** The clock, fully described. Business days throughout — see `_sla` on the
 *  server for why elapsed and remaining are never calendar time. */
export interface Sla {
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
  /** Business time the SUBMITTER held. Attribution only — the clock is NOT
   *  stopped for these; nothing pauses a dispatched request. Includes a hold
   *  that is still OPEN, otherwise it read zero for exactly as long as
   *  someone was waiting. */
  pausedSeconds: number;
  pausedDays: number;
  /** Always false: the clock never pauses once a request is dispatched. */
  isPaused: boolean;
  /** Whether elapsed is advancing right now — false on weekends, holidays,
   *  and after the team has stopped. A live counter must not tick when this
   *  is false or it invents time the server will never agree with. */
  accruing: boolean;
  stoppedAt: string | null;
}

export interface RequestSla {
  status: "ok" | "nearly_due" | "overdue" | "complete" | "not_applicable";
  startedAt: string | null;
  dueAt: string | null;
  elapsedDays: number;
  totalDays: number;
  remainingDays: number | null;
  usedPct: number;
  isPaused: boolean;
  totalTeams: number;
  activeTeams: number;
  pausedTeams: number;
  decidedTeams: number;
  criticalTeamId: string | null;
  criticalTeamName: string | null;
}

export interface QueueItem {
  submissionId: string;
  ticketId: string;
  /** What the request IS. A bare ticket number is not an identity — see
   *  `_request_label` on the server. */
  label: string;
  requestType: string | null;
  claimedBy: string | null;
  claimedByName: string | null;
  state: ReviewState;
  stateLabel: string;
  slaHours: number;
  clockApplies: boolean;
  dueAt: string | null;
  elapsedDays: number;
  slaStatus: "ok" | "nearly_due" | "overdue" | "not_applicable";
  sla: Sla;
  requestSla: RequestSla | null;
  decision: string | null;
  engagement: "approver" | "informed";
  riskTier: string;
  dispatchedAt: string;
  openClarifications: number;
  /** What was decided, and why. A queue that only says "Decided" makes a
   *  reviewer open the request to remember their own conclusion. */
  decisionReason: string | null;
  decisionReasonLabel: string | null;
  decisionNote: string | null;
  decidedAt: string | null;
  rejectionCount: number;
  /** What a paused row is paused ON. "Waiting on the submitter" without the
   *  question is an instruction to go and look it up. */
  outstandingQuestion: string | null;
  outstandingSince: string | null;
}

export interface TeamPanel {
  teamId: string;
  teamName: string;
  engagement: "approver" | "informed";
  riskTier: string;
  state: ReviewState;
  stateLabel: string;
  submitterLabel: string;
  slaHours: number;
  clockApplies: boolean;
  dueAt: string | null;
  elapsedDays: number;
  slaStatus: QueueItem["slaStatus"];
  sla: Sla;
  decision: string | null;
  decisionReason: string | null;
  decisionReasonLabel: string | null;
  decisionNote: string | null;
  decidedBy: string | null;
  decidedAt: string | null;
  rejectionCount: number;
  claimedBy: string | null;
  isMine: boolean;
  /** REV-02 — how this team is worked: one designated approver, or the
   * whole assignment group. */
  routingModel: "assignee" | "group";
  /** REV-05 — the team's own controls and policy references. */
  controlsUrl: string | null;
  controlsLabel: string | null;
  questions: PackageAnswer[];
}

export interface RejectionSummary {
  submissionId: string;
  canResubmit: boolean;
  rejectedBy: {
    teamId: string;
    teamName: string;
    reason: string | null;
    reasonLabel: string | null;
    note: string | null;
    decidedAt: string | null;
    rejectionCount: number;
  }[];
  /** Named explicitly so a submitter can see that fixing one team's objection
   * does not send them back to the start. */
  alreadyApproved: { teamId: string; teamName: string }[];
  outstanding: number;
}

export interface PackageAnswer {
  questionId: string;
  text: string;
  value: unknown;
  source: string;
  relevanceScore: number | null;
  provenance: string | null;
}

export interface ReviewPackage {
  sessionId: string;
  submissionId: string;
  ticketId: string;
  dispatchedAt: string;
  submittedBy: string;
  requestSla: RequestSla | null;
  myTeam: TeamPanel | null;
  teams: TeamPanel[];
  answers: PackageAnswer[];
  documents: { documentId: string; filename: string; docType: string }[];
  clarifications: {
    clarificationId: string;
    question: string;
    askedBy: string;
    askedByName: string;
    askedByTeam: string | null;
    target: "submitter" | "tfl";
    status: "requested" | "answered";
    answer: unknown;
    answeredAt: string | null;
    createdAt: string;
    dedupedTeams: string[];
  }[];
  /** The one live review meeting on this request, at whatever stage it has
   *  reached, or null if nobody has asked for one. Not scoped to your team:
   *  a governance review is one appointment the whole request attends. */
  meeting: ReviewMeeting | null;
}

/** Written by the Task Force Lead's module and read identically by all three
 *  roles — see `_meeting_dto` in backend/src/govhub/engine/taskforce/service.py. */
export interface ReviewMeeting {
  meetingId: string;
  /** Null until the Task Force Lead schedules it. */
  type: string | null;
  scheduledAt: string | null;
  status: "requested" | "scheduled" | "outcome_recorded";
  requestedBy: string | null;
  requestReason: string | null;
  requestedAt: string | null;
  outcomeSummary: string | null;
  attachmentName: string | null;
  /** Whether the named file is actually retrievable, as opposed to a name
   *  recorded without one. Gates the download so it can never 404. */
  attachmentAvailable: boolean;
  minutesRecordedAt: string | null;
  attendeeTeams: string[];
}

export interface AppNotification {
  id: string;
  kind: string;
  submissionId: string;
  teamId: string | null;
  title: string;
  body: string;
  link: string;
  createdAt: string;
  readAt: string | null;
}

// ---------------------------------------------------------------------------
// Who am I
// ---------------------------------------------------------------------------

const WORKSPACE_KEY = "govhub.workspace";
/**
 * Set only by a deliberate sign-in.
 *
 * The workspace marker is presentation state only. Authorization comes from
 * the backend-issued HttpOnly session and the backend relay chooses the UX
 * engine identity.
 */
const SESSION_KEY = "govhub.session";

export function currentWorkspaceId(): string {
  return localStorage.getItem(WORKSPACE_KEY) || "";
}

export function setWorkspaceId(workspaceId: string): void {
  localStorage.setItem(WORKSPACE_KEY, workspaceId);
}

/**
 * Sign-in state is SUBSCRIBABLE, not just readable.
 *
 * It was a bare localStorage read, and that produced a blank screen on sign
 * out. The route table in App.tsx is built during App's render, so the
 * element for `/` was decided while still signed in — a `<Navigate>` to the
 * dashboard. Signing out re-renders `Routes` but not `App`, so `/` still
 * pushed to `/requests`, whose guard read the FRESH value and pushed back to
 * `/`. Two stale-vs-fresh reads pointing at each other is an infinite
 * redirect, which React Router ends by rendering nothing at all. Reloading
 * rebuilt the table, which is exactly why a refresh "fixed" it.
 *
 * A store with subscribers means every reader re-renders on the same tick, so
 * there is no window in which two of them disagree.
 */
const listeners = new Set<() => void>();

function emit(): void {
  listeners.forEach((l) => l());
}

export function subscribeSession(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** True once someone has picked a side at the door. */
export function isSignedIn(): boolean {
  return localStorage.getItem(SESSION_KEY) === "1";
}

export function signIn(workspaceId: string): void {
  setWorkspaceId(workspaceId);
  localStorage.setItem(SESSION_KEY, "1");
  localStorage.removeItem("govhub.actor");
  localStorage.removeItem("govhub.signedInAs");
  emit();
}

export function signOut(): void {
  localStorage.removeItem(SESSION_KEY);
  // The workspace marker is presentation state only; the unified logout
  // request revokes the actual HttpOnly session.
  emit();
}

/** Presentation role only; the backend session is the authorization source. */
export function currentRole(): "submitter" | "reviewer" {
  return currentWorkspaceId() === "reviewer" ? "reviewer" : "submitter";
}

/** Where a signed-out redirect explains itself. Read once by the login screen
 *  and cleared, so it says "your session expired" exactly when that is what
 *  happened and never on an ordinary visit. */
const EXPIRY_NOTICE_KEY = "govhub.session.notice";

/**
 * The server has rejected our session. Stop pretending we have one.
 *
 * `signedIn` is a localStorage flag and the route guard trusts it, so a
 * browser holding a stale flag was admitted into a workspace where every call
 * 401s — and the command center reported that as "the local GovHub service is
 * reconnecting", an infrastructure story for an auth event. It sent people to
 * read server logs about a process that was healthy, and the only action on
 * screen ("Try again") re-issued the same doomed request forever.
 *
 * Clearing both markers flips `useSignedIn`, which drops the guard to the
 * login screen on the next render. The session cookie itself is HttpOnly and
 * already refused server-side; there is nothing here to revoke.
 */
export function expireLocalSession(): void {
  try {
    sessionStorage.setItem(EXPIRY_NOTICE_KEY, "Your session expired. Please sign in again.");
  } catch {
    /* Private-mode storage failures must not block the sign-out itself. */
  }
  clearUnifiedSession();
  signOut();
}

/** The reason for the last forced sign-out, consumed once. */
export function takeSessionNotice(): string {
  try {
    const notice = sessionStorage.getItem(EXPIRY_NOTICE_KEY);
    if (notice) sessionStorage.removeItem(EXPIRY_NOTICE_KEY);
    return notice ?? "";
  } catch {
    return "";
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (!currentWorkspaceId()) {
    throw Object.assign(new Error("Sign in is required before opening a workspace."), {
      status: 401,
      code: "AUTH_REQUIRED",
    });
  }
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  const res = await fetch(`${API_BASE_URL}${path}`, { ...init, headers, credentials: "same-origin" });
  // 401 means the SERVER says this session is gone — expired (they last 8
  // hours), revoked, or from a rebuilt store. No amount of retrying fixes it,
  // so recover instead of looping: sign out locally and let the guard route
  // to login. 403 is deliberately NOT included — that is a real session
  // without permission for one thing, and signing someone out over a single
  // forbidden call would be a much worse bug than the one this fixes.
  if (res.status === 401) expireLocalSession();
  if (!res.ok) {
    let detail: { code?: string; message?: string; details?: Record<string, unknown> } = {};
    try {
      detail = await res.json();
    } catch {
      /* a non-JSON error body is still an error */
    }
    throw Object.assign(new Error(detail.message || `HTTP ${res.status}`), {
      status: res.status,
      code: detail.code,
      details: detail.details,
    });
  }
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** SUB-19. `outcome` is "approved" or null — never "rejected". A rejected
 *  request is not finished, it is waiting on the submitter, and the two must
 *  not look the same on a status screen. */
export interface RequestOutcome {
  submissionId: string;
  approverCount: number;
  decidedCount: number;
  approvedCount: number;
  rejectedCount: number;
  outcome: "approved" | null;
  waitingOnSubmitter: number;
  teams: {
    teamId: string;
    teamName: string;
    state: string;
    label: string;
    decision: string | null;
    clockApplies: boolean;
  }[];
}

/** SUB-16. `dedupedTeams` is why one answer can close several teams' questions
 *  at once — the same ask, collapsed by the equivalence map. */
export interface Clarification {
  clarificationId: string;
  /** The raw actor id — the identity of record. Never render it: it reached
   *  the screen as "REVIEWER:PROCUREMENT", which is a database key shown to a
   *  submitter being asked a question by a colleague. */
  askedBy: string;
  askedByName: string | null;
  askedByTeam: string | null;
  askedAt: string | null;
  target: "submitter" | "tfl";
  question: string;
  dedupedTeams: string[];
  /** The same teams, readable. "Asked once, answered once" only reassures if
   *  the submitter can see who it covers. */
  dedupedTeamNames: string[];
  status: "requested" | "answered";
  /** The full Answer record once given — value plus provenance, not a scalar. */
  answer: { value: unknown; provenance: string | null } | null;
  answeredAt: string | null;
}

/** One governance team's standing workload. `notStarted` is called out
 *  separately from `open` because a request nobody has opened is the most
 *  urgent kind there is — its clock started at dispatch regardless. */
export const reviewerApi = {
  accounts: () =>
    call<{ rejectionReasons: RejectionReason[] }>("/reviewer/accounts"),
  me: () => call<Account>("/reviewer/me"),
  queue: () =>
    call<{ teamId: string | null; teamName: string | null; items: QueueItem[]; dueThisWeek: number }>(
      "/reviewer/queue",
    ),
  package: (submissionId: string) =>
    call<ReviewPackage>(`/reviewer/requests/${encodeURIComponent(submissionId)}`),
  start: (submissionId: string) =>
    call<ReviewPackage>(`/reviewer/requests/${encodeURIComponent(submissionId)}/start`, {
      method: "POST",
    }),
  decide: (submissionId: string, body: { decision: string; reason?: string; note?: string }) =>
    call<ReviewPackage>(`/reviewer/requests/${encodeURIComponent(submissionId)}/decision`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  clarify: (submissionId: string, body: { questionText: string; target: "submitter" | "tfl" }) =>
    call<ReviewPackage>(`/reviewer/requests/${encodeURIComponent(submissionId)}/clarifications`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  /** Ask the Task Force Lead to convene a live review, and say why. Returns
   *  the new meeting rather than the whole package — nothing else about the
   *  request changes, and the clock keeps running throughout. */
  requestMeeting: (submissionId: string, reason: string) =>
    call<ReviewMeeting>(`/reviewer/requests/${encodeURIComponent(submissionId)}/meeting-request`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  minutesFile: (submissionId: string) =>
    call<{ filename: string; contentBase64: string }>(
      `/taskforce/requests/${encodeURIComponent(submissionId)}/minutes/file`,
    ),
  rejections: (submissionId: string) =>
    call<RejectionSummary>(`/reviewer/requests/${encodeURIComponent(submissionId)}/rejections`),
  resubmit: (submissionId: string, note?: string) =>
    call<RejectionSummary>(`/reviewer/requests/${encodeURIComponent(submissionId)}/resubmit`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    }),
  /** SUB-19 — the request-level answer, in the SUBMITTER's wording. Only ever
   *  resolves to "approved"; a rejection leaves the request open. */
  outcome: (submissionId: string) =>
    call<RequestOutcome>(`/reviewer/requests/${encodeURIComponent(submissionId)}/outcome`),
  /** SUB-16 — the submitter's half of the clarification lifecycle. These two
   *  are NOT under /reviewer: they are the submitter's own endpoints and were
   *  in the contract before the reviewer flow existed. */
  clarifications: (submissionId: string) =>
    call<Clarification[]>(`/submissions/${encodeURIComponent(submissionId)}/clarifications`),
  answerClarification: (submissionId: string, clarificationId: string, answer: unknown) =>
    call<Clarification>(
      `/submissions/${encodeURIComponent(submissionId)}/clarifications/${encodeURIComponent(
        clarificationId,
      )}/answer`,
      // The contract wraps the value: `answer` is a ClarificationAnswer
      // ({value, provenance}), not a bare scalar. Provenance is set here
      // rather than server-side because only the client knows a human typed it.
      {
        method: "POST",
        body: JSON.stringify({
          answer: { value: answer, provenance: "Typed by the submitter after submission." },
        }),
      },
    ),
  notifications: () =>
    call<{ unread: number; items: AppNotification[] }>("/reviewer/notifications"),
  markRead: (notificationIds?: string[]) =>
    call<{ marked: number }>("/reviewer/notifications/read", {
      method: "POST",
      body: JSON.stringify({ notificationIds: notificationIds ?? null }),
    }),
};
