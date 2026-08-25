/**
 * Thin typed fetch client over the Submitter Flow REST API.
 *
 * One function per endpoint in the shared contract — nothing else. Every
 * state-changing call returns the whole `AgentState`, so the client never has
 * to stitch together partial updates.
 *
 * The browser always uses the same-origin authenticated backend relay. Keeping
 * this path out of Vite environment variables prevents a deployment setting
 * from accidentally sending browser traffic (and submission data) directly
 * to the local UX engine.
 */
import type {
  ApiError,
  ChatHistoryTurn,
  ChatResult,
  DispatchResult,
  DocumentUploadResult,
  IngestProgress,
  SessionCreated,
  SessionEnvelope,
  StateResult,
  SubmissionScores,
  SubmissionStatus,
  TurnProgress,
} from "@/shared/api/types";
import { ApiRequestError } from "@/shared/api/types";

export const API_BASE_URL = "/task-admin-api/ux";

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...init, headers, credentials: "same-origin" });
  } catch (cause) {
    throw new ApiRequestError(0, {
      code: "NETWORK_ERROR",
      message: `Could not reach the API at ${API_BASE_URL}. Is the backend running? (${
        cause instanceof Error ? cause.message : String(cause)
      })`,
    });
  }

  if (!res.ok) {
    let body: ApiError;
    try {
      body = (await res.json()) as ApiError;
    } catch {
      body = { code: `HTTP_${res.status}`, message: res.statusText || "Request failed" };
    }
    throw new ApiRequestError(res.status, body);
  }

  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

const enc = encodeURIComponent;

// ---------------------------------------------------------------------------
// Sessions
// ---------------------------------------------------------------------------

/** POST /sessions — idempotent on sessionId; omit it to start a new graph run.
 *
 * `title` goes to the SERVER, not just into the local registry. It is the only
 * handle a reviewer has for telling two requests apart: without it the review
 * queue falls back to `request_type`, so every Software Vendor Renewal reads
 * identically and only the ticket number distinguishes them. */
export function createSession(sessionId?: string, title?: string): Promise<SessionCreated> {
  const body: Record<string, string> = {};
  if (sessionId) body.sessionId = sessionId;
  if (title?.trim()) body.title = title.trim();
  return request<SessionCreated>("/sessions", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** GET /sessions/{sessionId} */
export function getSession(sessionId: string): Promise<SessionEnvelope> {
  return request<SessionEnvelope>(`/sessions/${enc(sessionId)}`);
}

/**
 * POST /sessions/{sessionId}/answer — one structured answer.
 *
 * Also the mechanism for accepting, editing and rejecting a machine-derived
 * pre-fill: accept re-sends the extracted value, edit sends the corrected one,
 * reject sends `null` (which the routing engine reads as "still unanswered",
 * so no team is ever decided off a rejected pre-fill).
 */
/** The assistant's one-line reaction to an answer just recorded.
 *
 * Its own request, on purpose: `/answer` is ~0.01s for a chip click because
 * nothing on that path calls a model, and composing this inline would put a
 * round trip in front of every Yes/No in the interview. Fetched alongside
 * the next question and rendered when it lands.
 *
 * `previousReaction` is what we rendered last turn — the server has no memory
 * of it, and without it a run of "No" answers all come back phrased the same.
 *
 * Never throws: a reaction is presentation, and the caller already has a
 * deterministic line to fall back to. An empty string is a normal answer.
 */
export async function fetchReaction(
  sessionId: string,
  answeredQuestionId: string,
  previousReaction?: string,
): Promise<string> {
  const params = new URLSearchParams({ answeredQuestionId });
  if (previousReaction) params.set("previousReaction", previousReaction);
  try {
    const res = await request<{ text: string }>(
      `/sessions/${enc(sessionId)}/reaction?${params.toString()}`,
    );
    return res.text ?? "";
  } catch {
    return "";
  }
}

export function submitAnswer(
  sessionId: string,
  questionId: string,
  value: unknown,
  notApplicable = false,
  /** Only ever an `ai_suggested_*` value, and only when the submitter is
   * sending an answer the assistant drafted. Omitted for ordinary answers,
   * which the server records as `typed`. The server re-checks this against a
   * two-value allowlist — a client cannot assert how the SYSTEM obtained a
   * value, only that it agreed with or edited a draft. */
  source?: "ai_suggested_accepted" | "ai_suggested_edited",
): Promise<StateResult> {
  return request<StateResult>(`/sessions/${enc(sessionId)}/answer`, {
    method: "POST",
    body: JSON.stringify({ questionId, value, notApplicable, source }),
  });
}

/**
 * POST /sessions/{sessionId}/answers — a block of reference fields in one go.
 *
 * Same validation and the same graph resume as `/answer`; the difference is
 * one round trip instead of one per field. A business owner's name, email,
 * department and supervisor are one card, and the server scores them by
 * construction rather than with a judge call each — see `kind: "field"`.
 */
export function submitAnswers(
  sessionId: string,
  answers: Array<{ questionId: string; value: unknown; notApplicable?: boolean }>,
): Promise<StateResult> {
  return request<StateResult>(`/sessions/${enc(sessionId)}/answers`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });
}

/** POST /sessions/{sessionId}/chat — free text; may capture several answers at once. */
export function sendChat(
  sessionId: string,
  message: string,
  history: ChatHistoryTurn[],
): Promise<ChatResult> {
  return request<ChatResult>(`/sessions/${enc(sessionId)}/chat`, {
    method: "POST",
    body: JSON.stringify({ message, history }),
  });
}

/** POST /sessions/{sessionId}/documents — multipart, field name `files`. */
export function uploadDocuments(sessionId: string, files: File[]): Promise<DocumentUploadResult> {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  return request<DocumentUploadResult>(`/sessions/${enc(sessionId)}/documents`, {
    method: "POST",
    body: form,
  });
}

/** PATCH /submissions/{submissionId} — rename a request. Allowed at any point
 *  in the lifecycle, including after it has been submitted. */
export function renameSubmission(submissionId: string, title: string): Promise<SubmissionStatus> {
  return request<SubmissionStatus>(`/submissions/${enc(submissionId)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

/** POST /sessions/{sessionId}/documents/discard — take uploads back out of
 *  the request, along with the machine-derived answers they produced. */
export function discardDocuments(sessionId: string, documentIds: string[]): Promise<StateResult> {
  return request<StateResult>(`/sessions/${enc(sessionId)}/documents/discard`, {
    method: "POST",
    body: JSON.stringify({ documentIds }),
  });
}

/**
 * GET /sessions/{sessionId}/ingest-progress — how far through the upload above
 * the server has got. Polled WHILE that upload is in flight, so it must never
 * be allowed to disturb it: a poll that fails is a poll that produced no new
 * information, not an error worth surfacing over the top of a working upload.
 * `null` covers both "nothing has run" and "that poll didn't land".
 */
export async function getIngestProgress(sessionId: string): Promise<IngestProgress | null> {
  try {
    return await request<IngestProgress | null>(`/sessions/${enc(sessionId)}/ingest-progress`);
  } catch {
    return null;
  }
}

/**
 * GET /sessions/{sessionId}/turn-progress — which call the chat turn above is
 * in right now. Polled WHILE that turn is in flight, under exactly the rule
 * `getIngestProgress` is polled under: a poll that fails produced no new
 * information, not an error worth surfacing over a conversation that is
 * working. `null` covers all three quiet cases — no turn is running, that poll
 * did not land, and a backend that does not serve this endpoint yet — and the
 * caller renders its static line for every one of them.
 */
export async function getTurnProgress(sessionId: string): Promise<TurnProgress | null> {
  try {
    return await request<TurnProgress | null>(`/sessions/${enc(sessionId)}/turn-progress`);
  } catch {
    return null;
  }
}

/**
 * POST /sessions/{sessionId}/confirm — accept prefills exactly as they stand.
 *
 * Not the same as re-submitting each value through `/answer`: that records
 * them as freshly typed and re-runs the relevance judge on every one, which
 * is a model call apiece and throws away the provenance that made them worth
 * accepting. Here only `source` changes.
 */
export function confirmAnswers(sessionId: string, questionIds: string[]): Promise<StateResult> {
  return request<StateResult>(`/sessions/${enc(sessionId)}/confirm`, {
    method: "POST",
    body: JSON.stringify({ questionIds }),
  });
}

/** POST /sessions/{sessionId}/seal — an explicit human act; locks the package. */
export function sealSession(sessionId: string): Promise<StateResult> {
  return request<StateResult>(`/sessions/${enc(sessionId)}/seal`, { method: "POST" });
}

/** GET /sessions/{sessionId}/scores — Quality-of-Submission + Risk dials
 * plus the one-line submission summary. See useSubmissionScores for when
 * the caller actually fires this. */
export function getScores(sessionId: string, force = false): Promise<SubmissionScores> {
  const qs = force ? "?force=true" : "";
  return request<SubmissionScores>(`/sessions/${enc(sessionId)}/scores${qs}`);
}

// ---------------------------------------------------------------------------
// Submissions
// ---------------------------------------------------------------------------

/** POST /submissions/{submissionId}/dispatch — idempotent; starts every SLA clock at once. */
export function dispatchSubmission(submissionId: string): Promise<DispatchResult> {
  return request<DispatchResult>(`/submissions/${enc(submissionId)}/dispatch`, { method: "POST" });
}

/** GET /submissions/{submissionId}/status */
export function getSubmissionStatus(submissionId: string): Promise<SubmissionStatus> {
  return request<SubmissionStatus>(`/submissions/${enc(submissionId)}/status`);
}

/** DELETE /submissions/{submissionId} — withdraw a request (soft delete server-side). */
export function discardSubmission(submissionId: string): Promise<void> {
  return request<void>(`/submissions/${enc(submissionId)}`, { method: "DELETE" });
}
