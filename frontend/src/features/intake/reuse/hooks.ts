import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { reuseApi } from "@/features/intake/reuse/api";

export function usePreviousSubmissions(exclude: string) {
  return useQuery({
    queryKey: ["reuse", "previous", exclude],
    queryFn: () => reuseApi.previous(exclude),
    // Prior sealed submissions do not change while someone fills in a form.
    staleTime: 60_000,
  });
}

export function useCopyable(submissionId: string, from: string | null) {
  return useQuery({
    queryKey: ["reuse", "copyable", submissionId, from],
    queryFn: () => reuseApi.copyable(submissionId, from!),
    enabled: !!from && !!submissionId,
  });
}

export function useCopyForward(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { sourceSubmissionId: string; questionIds: string[] }) =>
      reuseApi.copyForward(sessionId, v.sourceSubmissionId, v.questionIds),
    onSuccess: (result) => {
      // The response IS the new agent state, so write it straight into the
      // session cache rather than invalidating and re-fetching what we hold.
      qc.setQueryData(["session", sessionId], (old: unknown) =>
        old && typeof old === "object" ? { ...old, state: result.state } : old,
      );
    },
  });
}

export function useDuplicateCheck(submissionId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["reuse", "duplicates", submissionId],
    queryFn: () => reuseApi.duplicates(submissionId!),
    enabled: !!submissionId && enabled,
  });
}

export function useDocumentWarnings(submissionId: string | undefined) {
  return useQuery({
    queryKey: ["reuse", "docwarn", submissionId],
    queryFn: () => reuseApi.documentWarnings(submissionId!),
    enabled: !!submissionId,
  });
}
