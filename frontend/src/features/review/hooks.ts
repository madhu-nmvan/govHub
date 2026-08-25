/**
 * React Query hooks for the reviewer flow.
 *
 * Every mutation returns the whole package and folds it straight into the
 * cache — the same discipline the submitter flow uses, for the same reason:
 * the response to the write IS the next state, so the screen is never briefly
 * out of step with the server.
 *
 * The one thing that polls is notifications. A reviewer's whole model is
 * "work arrives without me asking", so a bell that only updates on navigation
 * would undercut the feature it exists to demonstrate.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { reviewerApi, currentWorkspaceId } from "@/features/review/api";
import type { Clarification, ReviewPackage } from "@/features/review/api";

/** Keyed by workspace so stale data never crosses authenticated role views. */
const actorKey = () => currentWorkspaceId();

export function useAccounts() {
  return useQuery({
    queryKey: ["reviewer", "accounts"],
    queryFn: reviewerApi.accounts,
    staleTime: Infinity,
  });
}

export function useMe() {
  return useQuery({
    queryKey: ["reviewer", "me", actorKey()],
    queryFn: reviewerApi.me,
    staleTime: 60_000,
    // The command center depends on identity. If the local API is restarted,
    // recover without leaving the user on a permanent loading screen — but
    // NOT for a 401: that session is gone for good, the client has already
    // signed itself out, and polling it every three seconds only delays the
    // redirect while pretending something is being retried.
    refetchInterval: (query) => {
      if (query.state.status !== "error") return false;
      return (query.state.error as { status?: number } | null)?.status === 401 ? false : 3_000;
    },
  });
}

export function useQueue() {
  return useQuery({
    queryKey: ["reviewer", "queue", actorKey()],
    queryFn: reviewerApi.queue,
    refetchOnWindowFocus: true,
  });
}

export function useReviewPackage(submissionId: string | undefined) {
  return useQuery({
    queryKey: ["reviewer", "package", actorKey(), submissionId],
    queryFn: () => reviewerApi.package(submissionId as string),
    enabled: Boolean(submissionId),
    refetchInterval: 8000,
    refetchIntervalInBackground: true,
  });
}

export function useNotifications() {
  return useQuery({
    queryKey: ["reviewer", "notifications", actorKey()],
    queryFn: reviewerApi.notifications,
    // Work arriving unprompted is the point of the reviewer flow; a bell that
    // only moved on navigation would quietly disprove it.
    refetchInterval: 6000,
    refetchIntervalInBackground: true,
  });
}

function usePackageMutation<V>(
  submissionId: string,
  fn: (v: V) => Promise<ReviewPackage>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (pkg) => {
      qc.setQueryData(["reviewer", "package", actorKey(), submissionId], pkg);
      // A decision or a clarification changes this request's place in the
      // queue and may have produced a notification for someone else.
      qc.invalidateQueries({ queryKey: ["reviewer", "queue"] });
      qc.invalidateQueries({ queryKey: ["reviewer", "notifications"] });
    },
  });
}

export function useStartReview(submissionId: string) {
  return usePackageMutation<void>(submissionId, () => reviewerApi.start(submissionId));
}

export function useDecide(submissionId: string) {
  return usePackageMutation<{ decision: string; reason?: string; note?: string }>(
    submissionId,
    (body) => reviewerApi.decide(submissionId, body),
  );
}

export function useClarify(submissionId: string) {
  return usePackageMutation<{ questionText: string; target: "submitter" | "tfl" }>(
    submissionId,
    (body) => reviewerApi.clarify(submissionId, body),
  );
}

/** Ask the Task Force Lead to convene a live review.
 *
 *  Not a `usePackageMutation`: the endpoint returns the meeting, not the
 *  package, so this refetches the package instead of overwriting the cache
 *  with the wrong shape. */
export function useRequestMeeting(submissionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) => reviewerApi.requestMeeting(submissionId, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reviewer", "package", actorKey(), submissionId] });
      qc.invalidateQueries({ queryKey: ["reviewer", "notifications"] });
    },
  });
}

/** Read by the SUBMITTER's screen — what a rejecting team wants fixed. */
export function useRejections(submissionId: string | undefined) {
  return useQuery({
    queryKey: ["reviewer", "rejections", actorKey(), submissionId],
    queryFn: () => reviewerApi.rejections(submissionId as string),
    enabled: Boolean(submissionId),
  });
}

export function useResubmit(submissionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (note?: string) => reviewerApi.resubmit(submissionId, note),
    onSuccess: (summary) => {
      qc.setQueryData(["reviewer", "rejections", actorKey(), submissionId], summary);
      qc.invalidateQueries({ queryKey: ["reviewer", "notifications"] });
    },
  });
}

/** SUB-19. Polls: a reviewer approving in another tab should land here
 *  without the submitter reloading. */
export function useOutcome(submissionId: string | undefined) {
  return useQuery({
    queryKey: ["reviewer", "outcome", submissionId],
    queryFn: () => reviewerApi.outcome(submissionId!),
    enabled: !!submissionId,
    refetchInterval: 8000,
    refetchIntervalInBackground: true,
  });
}

/** SUB-16 — what a reviewer has asked the submitter since dispatch. */
export function useClarifications(submissionId: string | undefined) {
  return useQuery({
    queryKey: ["clarifications", submissionId],
    queryFn: () => reviewerApi.clarifications(submissionId!),
    enabled: !!submissionId,
    refetchInterval: 8000,
    refetchIntervalInBackground: true,
  });
}

export function useAnswerClarification(submissionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { clarificationId: string; answer: unknown }) =>
      reviewerApi.answerClarification(submissionId, v.clarificationId, v.answer),
    onSuccess: (updated) => {
      // Answering restarts the reviewing team's clock, so the review package
      // and the outcome are both stale the moment this lands.
      qc.setQueryData<Clarification[]>(["clarifications", submissionId], (current) =>
        current?.map((item) => item.clarificationId === updated.clarificationId ? updated : item),
      );
      qc.invalidateQueries({ queryKey: ["clarifications", submissionId] });
      qc.invalidateQueries({ queryKey: ["reviewer"] });
    },
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: string[]) => reviewerApi.markRead(ids),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reviewer", "notifications"] }),
  });
}
