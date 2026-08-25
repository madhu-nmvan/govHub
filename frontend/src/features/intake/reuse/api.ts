import { request } from "@/shared/api/client";
import type { StateResult } from "@/shared/api/types";

const enc = encodeURIComponent;

/** SUB-14. Only sealed submissions are ever listed — see the contract. */
export interface PriorSubmission {
  submissionId: string;
  ticketId: string | null;
  label: string;
  requestType: string | null;
  sealedAt: string | null;
  answerCount: number;
  teamCount: number;
}

/** A candidate, not a decision. `stale` marks answers that describe THIS
 *  request (dates, volumes, the ask itself) rather than the product. */
export interface CopyCandidate {
  questionId: string;
  text: string;
  value: unknown;
  stale: boolean;
  /** `intake` answers always apply. A `team` answer survives only if this
   *  request engages that team — routing resolution drops the rest. */
  scope: "intake" | "team";
  teamId: string | null;
  sourceLabel: string;
}

export interface DuplicateMatch {
  submissionId: string;
  ticketId: string | null;
  label: string;
  similarity: number;
  sealedAt: string | null;
  matchedOn: { questionId: string; text: string; value: unknown }[];
  differsOn: { questionId: string; text: string; yours: unknown; theirs: unknown }[];
}

export interface DocumentWarning {
  documentId: string;
  filename: string;
  message: string;
}

export const reuseApi = {
  previous: (exclude: string) =>
    request<{ items: PriorSubmission[] }>(`/submissions/previous?exclude=${enc(exclude)}`),
  copyable: (submissionId: string, from: string) =>
    request<{ items: CopyCandidate[] }>(
      `/submissions/${enc(submissionId)}/copyable?from_=${enc(from)}`,
    ),
  copyForward: (sessionId: string, sourceSubmissionId: string, questionIds: string[]) =>
    request<StateResult>(`/sessions/${enc(sessionId)}/copy-forward`, {
      method: "POST",
      body: JSON.stringify({ sourceSubmissionId, questionIds }),
    }),
  duplicates: (submissionId: string) =>
    request<{ submissionId: string; matches: DuplicateMatch[]; totalMatches: number }>(
      `/submissions/${enc(submissionId)}/duplicate-check`,
    ),
  documentWarnings: (submissionId: string) =>
    request<{ submissionId: string; warnings: DocumentWarning[] }>(
      `/submissions/${enc(submissionId)}/document-warnings`,
    ),
};
