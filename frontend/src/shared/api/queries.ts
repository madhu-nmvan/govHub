/**
 * React Query hooks over the API client.
 *
 * The shape of this file follows the shape of the contract: there is exactly
 * one cache entry per session — `["session", sessionId]` holding a
 * `SessionEnvelope` — and every mutation folds the `AgentState` it gets back
 * straight into that entry. No invalidation, no refetch, no polling: the
 * response to the write IS the next state, so the UI is never briefly out of
 * step with the graph.
 */
import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import * as api from "@/shared/api/client";
import type {
  AgentState,
  Answer,
  ApiDocument,
  ChatHistoryTurn,
  SessionEnvelope,
  TurnProgress,
} from "@/shared/api/types";
import { ApiRequestError, isPrefill } from "@/shared/api/types";
import { removeRegistryEntry, setRegistryTicket, upsertRegistryEntry } from "@/shared/lib/registry";

export const sessionKey = (sessionId: string) => ["session", sessionId] as const;

/** Fold a fresh AgentState into the one cache entry that drives the whole UI. */
function applyState(qc: QueryClient, sessionId: string, state: AgentState): void {
  qc.setQueryData<SessionEnvelope>(sessionKey(sessionId), (prev) =>
    prev ? { ...prev, state } : prev,
  );
  // The summary, the quality score and the risk score are all computed FROM
  // these answers, so an answer landing makes every one of them stale. They
  // are cached for a minute, which meant a submitter who corrected an answer
  // watched a written analysis of the answer they had just replaced — and the
  // dials beside it kept the old numbers, so the correction looked ignored.
  // Invalidate rather than refetch: the scores only reload where something is
  // actually showing them.
  void qc.invalidateQueries({ queryKey: ["scores", sessionId] });
}

// ---------------------------------------------------------------------------
// Session lifecycle
// ---------------------------------------------------------------------------

/**
 * Starts a brand-new session the moment the "new submission" screen mounts.
 *
 * Deliberately a `useQuery`, not a `useMutation` fired from an effect: this is
 * a "run exactly once for this visit, then cache the result" operation, and
 * `useQuery` is the only one of the two that survives React 18 StrictMode's
 * dev-only double mount correctly (a mutation's `isPending`/`data` can
 * permanently desync from an in-flight call made in the pre-cleanup pass).
 *
 * `draftKey` must be stable for one visit — create it with
 * `useState(() => crypto.randomUUID())` in the caller.
 */
export function useNewSession(draftKey: string) {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ["new-session", draftKey],
    queryFn: () => api.createSession(),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  // Seed the session cache so navigating into the workspace has state already.
  useEffect(() => {
    const created = query.data;
    if (!created) return;
    qc.setQueryData<SessionEnvelope>(sessionKey(created.sessionId), {
      sessionId: created.sessionId,
      submissionId: created.submissionId,
      workspace: created.workspace,
      status: "active",
      state: created.state,
    });
    upsertRegistryEntry({ sessionId: created.sessionId, submissionId: created.submissionId });
  }, [query.data, qc]);

  return query;
}

export function useSession(sessionId: string | undefined) {
  return useQuery({
    queryKey: sessionKey(sessionId ?? ""),
    queryFn: () => api.getSession(sessionId as string),
    enabled: Boolean(sessionId),
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
}

// ---------------------------------------------------------------------------
// The four state-changing session calls
// ---------------------------------------------------------------------------

/** Marks an answer the client has recorded but the server has not confirmed.
 * Read by the transcript and the ledger to render it as in-flight rather than
 * settled. Never sent to the server. */
export const PENDING_SCORE = -1;

/**
 * Answering, with the answer on screen the instant it is submitted.
 *
 * Every team question is free text, and the server scores each one with a live
 * relevance-judge model call — measured at 3.1–3.5s per answer against ~3.5s
 * for the whole round trip. Without an optimistic write the submitted text is
 * cleared from the input at frame 0 and does not exist anywhere on screen
 * until the response lands, so the user's own words vanish for three seconds
 * with nothing but two buttons fading out. Across 161 team questions that
 * reads as a broken screen, not a working one.
 *
 * So the answer is folded into the cache in `onMutate` and the transcript
 * renders it immediately, carrying PENDING_SCORE until the server replies with
 * the real score and provenance. `onError` rolls the whole envelope back —
 * the answer must not linger as though it were saved.
 */
export function useSubmitAnswer(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      value,
      notApplicable,
      source,
    }: {
      questionId: string;
      value: unknown;
      notApplicable?: boolean;
      source?: "ai_suggested_accepted" | "ai_suggested_edited";
    }) => api.submitAnswer(sessionId, questionId, value, notApplicable ?? false, source),

    onMutate: ({ questionId, value, notApplicable, source }) => {
      const key = sessionKey(sessionId);
      const previous = qc.getQueryData<SessionEnvelope>(key);
      if (!previous) return { previous: undefined };

      const state = previous.state;
      // Question text comes from whatever the client already knows about this
      // question, so the optimistic bubble reads identically to the real one.
      const known =
        state.teamQuestions.find((q) => q.questionId === questionId) ??
        (state.currentQuestion?.questionId === questionId ? state.currentQuestion : null);
      const existing = state.answers.find((a) => a.questionId === questionId);

      const optimistic: Answer = {
        questionId,
        text: known?.text ?? existing?.text ?? "",
        value,
        source: notApplicable ? "not_applicable" : (source ?? "typed"),
        // Not applicable is not scored — there is no value to judge — so it
        // must not render the "checking your answer" spinner forever.
        relevanceScore: notApplicable ? null : PENDING_SCORE,
        provenance: null,
        documentIds: [],
      };

      const answers = existing
        ? state.answers.map((a) => (a.questionId === questionId ? optimistic : a))
        : [...state.answers, optimistic];

      qc.setQueryData<SessionEnvelope>(key, {
        ...previous,
        state: {
          ...state,
          answers,
          // The question stays on screen until the server says what is next —
          // guessing the next question here would flash the wrong one.
          teamQuestions: state.teamQuestions.map((q) =>
            q.questionId === questionId ? { ...q, existingAnswer: optimistic } : q,
          ),
        },
      });
      return { previous };
    },

    onError: (_err, _vars, ctx) => {
      if (ctx?.previous) qc.setQueryData(sessionKey(sessionId), ctx.previous);
    },

    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

/**
 * Saving a whole form block.
 *
 * No optimistic write, deliberately: a `field` is scored by construction on
 * the server, so this returns in one round trip with no judge call to wait
 * out — the three seconds `useSubmitAnswer` exists to paper over do not
 * happen here, and a speculative render of eleven fields would flicker for
 * no gain.
 */
export function useSubmitAnswers(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (answers: Array<{ questionId: string; value: unknown; notApplicable?: boolean }>) =>
      api.submitAnswers(sessionId, answers),
    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

/**
 * Accepting prefills in bulk.
 *
 * Optimistic, like `useSubmitAnswer` and for the same reason: this is the one
 * action that can change fifty rows at once, and leaving all fifty visibly
 * unchanged until the round trip lands reads as the button having done
 * nothing. The optimistic write flips `source` only — value, score and
 * provenance are what the server carries over, so the row barely moves.
 */
export function useConfirmAnswers(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (questionIds: string[]) => api.confirmAnswers(sessionId, questionIds),

    onMutate: (questionIds: string[]) => {
      const key = sessionKey(sessionId);
      const previous = qc.getQueryData<SessionEnvelope>(key);
      if (!previous) return { previous: undefined };
      const target = new Set(questionIds);
      const flip = (a: Answer): Answer =>
        target.has(a.questionId) && isPrefill(a) ? { ...a, source: "confirmed" } : a;

      qc.setQueryData<SessionEnvelope>(key, {
        ...previous,
        state: {
          ...previous.state,
          answers: previous.state.answers.map(flip),
          teamQuestions: previous.state.teamQuestions.map((q) =>
            q.existingAnswer ? { ...q, existingAnswer: flip(q.existingAnswer) } : q,
          ),
        },
      });
      return { previous };
    },

    onError: (_e, _v, ctx) => {
      if (ctx?.previous) qc.setQueryData(sessionKey(sessionId), ctx.previous);
    },

    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

export function useChat(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ message, history }: { message: string; history: ChatHistoryTurn[] }) =>
      api.sendChat(sessionId, message, history),
    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

/** Client-minted id for a file that is uploading. Replaced wholesale by the
 * server's real document list on success. */
const OPTIMISTIC_DOC_PREFIX = "uploading:";

export function isUploading(d: ApiDocument): boolean {
  return d.documentId.startsWith(OPTIMISTIC_DOC_PREFIX);
}

/**
 * Uploading, with the file named on screen while it is read.
 *
 * An upload is the longest operation in the product — text parsing, then a
 * model call per file, then artifact matching — and previously the only sign
 * of it was a 200px pill in the far-left rail dimming to 55% opacity with its
 * label changed to "Reading…". Dimming is the app's DISABLED treatment, so the
 * one visible cue said "switched off" rather than "working", and the filename
 * never appeared anywhere.
 *
 * Writing the files into `state.documents` up front means the evidence list,
 * the per-file status row and the composer all describe the actual file for
 * the whole wait, using rendering that already exists.
 */
export function useUploadDocuments(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (files: File[]) => api.uploadDocuments(sessionId, files),

    onMutate: (files: File[]) => {
      const key = sessionKey(sessionId);
      const previous = qc.getQueryData<SessionEnvelope>(key);
      if (!previous) return { previous: undefined };

      const placeholders: ApiDocument[] = files.map((f, i) => ({
        documentId: `${OPTIMISTIC_DOC_PREFIX}${i}:${f.name}`,
        filename: f.name,
        docType: (f.name.split(".").pop() ?? "pdf").toLowerCase() as ApiDocument["docType"],
        uploadedAt: new Date().toISOString(),
        extractionStatus: "pending",
      }));

      qc.setQueryData<SessionEnvelope>(key, {
        ...previous,
        state: { ...previous.state, documents: [...previous.state.documents, ...placeholders] },
      });
      return { previous };
    },

    onError: (_err, _files, ctx) => {
      if (ctx?.previous) qc.setQueryData(sessionKey(sessionId), ctx.previous);
    },

    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

export const ingestProgressKey = (sessionId: string) => ["ingest-progress", sessionId] as const;

/**
 * Polls the server for what the in-flight upload is actually doing.
 *
 * `enabled` should be the upload mutation's own pending flag, so this runs for
 * exactly as long as there is a request to describe and not one poll longer.
 *
 * The interval is short because the thing it drives is a progress bar a person
 * is watching; the endpoint copies a small dict and touches no database, so
 * the cost of asking twice a second is not the consideration. What matters
 * more: `refetchInterval` is the only refetch trigger. Window-focus and
 * reconnect refetches are off, since a poll landing out of band after the
 * upload finished would repaint a finished panel with a stale stage.
 *
 * `select` drops any snapshot that is not `active`, which is how a SECOND
 * upload avoids opening on the finished state of the first — "2 of 2 files,
 * done" — for the half-second before its own first poll lands. Clearing the
 * cache entry in the mutation's `onMutate` was the obvious way to do that and
 * is the wrong one: removing a query disposes the observer's refetch timer, so
 * exactly one poll fires and the panel silently freezes on its pre-poll
 * fallback for the entire upload.
 */
export function useIngestProgress(sessionId: string, enabled: boolean) {
  return useQuery({
    queryKey: ingestProgressKey(sessionId),
    queryFn: () => api.getIngestProgress(sessionId),
    enabled,
    select: (d) => (d?.active ? d : null),
    refetchInterval: 500,
    // React Query PAUSES refetchInterval while the document is hidden. An
    // upload runs for the better part of a minute, which is long enough that
    // switching tabs and coming back is normal behaviour — and without this
    // the panel is frozen at whatever stage it had reached when the tab lost
    // visibility, reporting "reading the text" over work that finished
    // thirty seconds ago. The upload does not pause, so neither may this.
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    // The client swallows poll failures into `null`, so a retry here would
    // only ever re-ask a question the next tick is about to ask anyway.
    retry: false,
    // NOT `gcTime: 0`, which looks right for data this disposable and is
    // what this was first written with: it garbage-collects the entry as the
    // fetch settles and takes the refetch timer with it, so exactly ONE poll
    // ever fires and the panel sits on its pre-poll fallback for the whole
    // upload — the precise failure this hook exists to prevent, and one that
    // is invisible in the UI because that fallback renders perfectly well.
    gcTime: 30_000,
  });
}

export const turnProgressKey = (sessionId: string) => ["turn-progress", sessionId] as const;

/**
 * What the assistant is actually doing during the several seconds a chat turn
 * takes — the same idea as `useIngestProgress` above, at the other end of the
 * duration scale, and with a stricter obligation.
 *
 * The whole value of this indicator is that it cannot lie, so the hook is
 * built to return NOTHING rather than anything doubtful. Three rules do that,
 * and each one closes a way a status line can end up describing work that is
 * not happening:
 *
 *  1. `inFlight` gates the polling AND the return value. React Query keeps a
 *     disabled query's last data, so reading `query.data` straight out would
 *     leave the final stage of a finished turn frozen on screen — a bubble
 *     still saying "writing" over a reply that has already been read. Idle
 *     returns null, full stop.
 *  2. Data from a PREVIOUS turn never shows on this one. When a new turn
 *     starts, the cache still holds the last turn's final stage, and it would
 *     paint for the ~400ms until the first poll lands — so a turn would open
 *     on "reviewing" before anything had been read. `turnStartedAt` marks the
 *     moment this turn began and anything older than it is discarded.
 *  3. Failures are already `null` by the time they arrive (the client
 *     swallows them), so a dropped poll shows the caller's static line rather
 *     than a stale stage or an error.
 *
 * Interval: 400ms. A stage can be as short as a second, so a slower poll would
 * miss whole stages; a faster one buys nothing but requests, since there is
 * nothing between two stages to interpolate.
 *
 * Returns the progress value itself rather than the query, because every
 * caller wants exactly one thing — "what, if anything, is honestly happening
 * right now" — and handing back a query object invites reading `.data`
 * directly, which is precisely rule 1's failure.
 */
export function useTurnProgress(sessionId: string, inFlight: boolean): TurnProgress | null {
  // Written during render on the false→true edge so it is already correct on
  // the FIRST render of the turn; an effect would run a paint too late, which
  // is the one frame the stale previous stage could appear in.
  const turnStartedAt = useRef(0);
  const wasInFlight = useRef(false);
  if (inFlight !== wasInFlight.current) {
    wasInFlight.current = inFlight;
    if (inFlight) turnStartedAt.current = Date.now();
  }

  const query = useQuery({
    queryKey: turnProgressKey(sessionId),
    queryFn: () => api.getTurnProgress(sessionId),
    enabled: inFlight && Boolean(sessionId),
    refetchInterval: 400,
    // React Query pauses `refetchInterval` while the document is hidden. A
    // turn is short, so this costs a handful of tiny requests at most — and
    // without it, coming back to the tab shows whichever stage was current
    // when it lost visibility, over work that has long since moved on.
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    // The client turns poll failures into `null`, so a retry would only
    // re-ask what the next tick is about to ask anyway.
    retry: false,
    // NOT `gcTime: 0`: disposing the entry as a fetch settles takes the
    // refetch timer with it, so exactly one poll fires and the line freezes
    // on its first stage for the rest of the turn — see useIngestProgress.
    gcTime: 30_000,
  });

  if (!inFlight) return null;
  if (query.dataUpdatedAt < turnStartedAt.current) return null;
  return query.data ?? null;
}

/**
 * GET /sessions/{sessionId}/scores — Quality-of-Submission + Risk dials, and
 * the one-line "what is this request" summary the collapsed card shows.
 *
 * `enabled` still matters: the caller passes it as false until there is
 * enough on record to summarise at all (no point spending a model call on
 * an empty submission), not gated on the card being expanded — the
 * COLLAPSED view needs `summary` immediately. Expanding to see the dials
 * costs nothing extra: same call, already cached. Backend caches
 * per-submission on its own (keyed to the answers that produced it), so
 * re-collapsing and re-expanding within the same session is free either way.
 */
export function useSubmissionScores(sessionId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["scores", sessionId] as const,
    queryFn: () => api.getScores(sessionId),
    enabled: enabled && Boolean(sessionId),
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
}

/** Replace a document: the new files are already uploaded, these ones go.
 *
 * Separate from the upload mutation on purpose — the caller uploads FIRST and
 * discards second, so a failed upload leaves the original in place rather than
 * removing what the submitter had before giving them anything back. */
/** Rename a request from the list. Invalidates the status query it reads its
 *  name from, so every row showing that request updates at once. */
export function useRenameSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ submissionId, title }: { submissionId: string; title: string }) =>
      api.renameSubmission(submissionId, title),
    onSuccess: (status) => {
      qc.setQueryData(["status", status.submissionId], status);
      void qc.invalidateQueries({ queryKey: ["status", status.submissionId] });
    },
  });
}

export function useDiscardDocuments(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (documentIds: string[]) => api.discardDocuments(sessionId, documentIds),
    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

export function useSeal(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.sealSession(sessionId),
    onSuccess: (res) => applyState(qc, sessionId, res.state),
  });
}

export function useDispatch(sessionId: string, submissionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.dispatchSubmission(submissionId),
    onSuccess: (res) => {
      applyState(qc, sessionId, res.state);
      setRegistryTicket(submissionId, res.ticketId);
      qc.invalidateQueries({ queryKey: ["submission", submissionId] });
    },
  });
}

// ---------------------------------------------------------------------------
// Submissions ("My Requests")
// ---------------------------------------------------------------------------

export function useSubmissionStatus(submissionId: string | undefined, opts?: { poll?: boolean }) {
  return useQuery({
    queryKey: ["submission", submissionId],
    queryFn: () => api.getSubmissionStatus(submissionId as string),
    enabled: Boolean(submissionId),
    refetchInterval: opts?.poll ? 8000 : false,
    retry: 1,
  });
}

/** Withdraw a request. It remains in the browser registry so the submitter can
 * find the auditable, soft-deleted record under Closed. */
export function useDiscardSubmission() {
  const qc = useQueryClient();
  function forget(submissionId: string) {
    removeRegistryEntry(submissionId);
    qc.removeQueries({ queryKey: ["submission", submissionId] });
  }
  return useMutation({
    mutationFn: (submissionId: string) => api.discardSubmission(submissionId),
    onSuccess: (_data, submissionId) => {
      qc.invalidateQueries({ queryKey: ["submission", submissionId] });
    },
    onError: (err, submissionId) => {
      // A 404 means the backend has never heard of this submission — most
      // often a stale local pointer from a wiped dev database. There is
      // nothing server-side left to protect, and the user's actual goal
      // ("stop showing me this") is met by dropping the pointer anyway. Any
      // other error is left on the mutation for the caller to surface.
      if (err instanceof ApiRequestError && err.status === 404) forget(submissionId);
    },
  });
}
