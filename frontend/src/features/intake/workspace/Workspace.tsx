import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import type { AgentState, AnswerDraft, ChatHistoryTurn, ChatTurn, Phase, SubmissionStatus } from "@/shared/api/types";
import { ApiRequestError, isPrefill } from "@/shared/api/types";
import { BANK_BY_ID } from "@/shared/lib/questionBank.generated";
import {
  useChat,
  useConfirmAnswers,
  useDispatch,
  useDiscardDocuments,
  useDiscardSubmission,
  useSeal,
  useSession,
  useSubmitAnswer,
  useSubmitAnswers,
  useUploadDocuments,
  useSubmissionScores,
} from "@/shared/api/queries";
import { fetchReaction } from "@/shared/api/client";
import { AppShell } from "@/shared/layout/AppShell";
import { SubmitterRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { getRegistryEntry, touchRegistryEntry } from "@/shared/lib/registry";
import { PHASE_LANGUAGE, RELEVANCE_ACCEPT_THRESHOLD, requestTypeOf } from "@/shared/lib/uiLanguage";
import { IconArrowRight } from "@/shared/ui/icons";
import { DocumentWarnings } from "@/features/intake/reuse/Warnings";
import { IrrelevantDocumentNotice } from "@/features/intake/documents/IrrelevantDocumentNotice";
import { DemoFill } from "@/dev/DemoFill";

/** How long the "considering your answer" beat lasts, at minimum.
 *
 * Long enough to register as the assistant thinking, short enough that a
 * submitter clicking through forty questions never feels held up. Real work
 * longer than this is not padded — see `beginSettle`. */
const SETTLE_MS = 900;
import { TeamQuestionsPanel, type UploadFeedback } from "@/features/intake/workspace/TeamQuestionsPanel";
import { FinalReviewPanel } from "@/features/intake/workspace/FinalReviewPanel";
import { DispatchedPanel } from "@/features/intake/workspace/DispatchedPanel";

interface LocationState {
  submissionId?: string;
}

const PHASE_TITLE: Record<Phase, string> = {
  INTAKE: PHASE_LANGUAGE.INTAKE.label,
  CONFIRM_INTAKE: PHASE_LANGUAGE.CONFIRM_INTAKE.label,
  TEAM_QUESTIONS: PHASE_LANGUAGE.TEAM_QUESTIONS.label,
  SEAL: PHASE_LANGUAGE.SEAL.label,
  DISPATCHED: PHASE_LANGUAGE.DISPATCHED.label,
};

function errText(err: unknown): string | null {
  if (!err) return null;
  if (err instanceof ApiRequestError) return err.error.message;
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}

export function Workspace() {
  const { sessionId = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const locationState = (location.state as LocationState | null) ?? null;

  const sessionQuery = useSession(sessionId);
  const envelope = sessionQuery.data;
  const state: AgentState | undefined = envelope?.state;
  const workspaceIdentity = envelope?.workspace;
  const submissionId = envelope?.submissionId ?? locationState?.submissionId ?? "";

  const answerM = useSubmitAnswer(sessionId);
  const demoFillM = useSubmitAnswers(sessionId);
  const chatM = useChat(sessionId);
  const uploadM = useUploadDocuments(sessionId);
  const confirmM = useConfirmAnswers(sessionId);
  const sealM = useSeal(sessionId);
  const dispatchM = useDispatch(sessionId, submissionId);
  const discardM = useDiscardSubmission();
  const discardDocsM = useDiscardDocuments(sessionId);

  // Recompute the scores in the BACKGROUND as answers land. Without this the
  // cache sat stale with nobody watching, so the entire scoring wait happened
  // in front of the submitter the moment they opened Review and submit. With
  // it, that panel opens on dials that are already computed.
  useSubmissionScores(sessionId, Boolean(state?.routing?.complete));

  const [lastTurn, setLastTurn] = useState<ChatTurn | null>(null);
  const lastTurnRef = useRef<ChatTurn | null>(null);
  // An answer the assistant proposed on the last turn. Held separately from
  // `lastTurn` because it is cleared by more things than a turn is — any
  // action at all retires it, since a draft belongs to the moment it was
  // offered in and one that outlives that is an offer to answer a question
  // the submitter has already moved past.
  const [lastDraft, setLastDraft] = useState<AnswerDraft | null>(null);

  // Non-null while the demo sweep is clearing questions; the number is how many
  // it has cleared. See the veil below for why the workspace, and not DemoFill,
  // owns this.
  const [sweepCleared, setSweepCleared] = useState<number | null>(null);
  const [sweepTarget, setSweepTarget] = useState("the next stage");
  const sweeping = sweepCleared !== null;
  // The assistant's line about the answer just recorded, written server-side.
  // Kept out of `lastTurn` because it is not a turn: it belongs to the answer
  // that produced it and is replaced wholesale by the next one. Empty
  // whenever the fetch has not landed (or could not) — IntakeChat/TeamChat
  // fall back to their deterministic `reactionTo` line in exactly that case,
  // which is the behaviour that shipped before this existed.
  // ONE acknowledgement of the low-relevance answers, shared by the two
  // surfaces that raise them: the in-chat checkpoint and the pre-submission
  // sign-off in the review modal.
  //
  // They were independent, and it showed — the same seven answers were put to
  // the submitter twice with the same buttons, so clearing the chat gate and
  // then pressing Review and submit asked for approval all over again. Both
  // are still worth having (one is where you notice, the other is the last
  // moment before it goes to the teams), but agreeing once has to be enough.
  const [thinAcknowledged, setThinAcknowledged] = useState(false);
  // A deliberate beat after an answer lands, before the next question shows.
  //
  // Recording a chip click is ~10ms of deterministic work — no model call at
  // all — so `answerM.isPending` is true for about one frame and the busy
  // bubble never actually appears. The next question simply replaces the last
  // one instantly, which reads as a form advancing a field rather than as
  // someone considering what you just said.
  //
  // A MINIMUM, not a delay: if the round trip genuinely takes longer than
  // SETTLE_MS this adds nothing, and it never holds the UI past work that has
  // already finished. It only stops a real event from being too fast to see.
  const [settling, setSettling] = useState(false);
  const settleTimer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(settleTimer.current), []);
  const [aiReaction, setAiReaction] = useState("");
  const aiReactionRef = useRef("");
  const [archivedChatTurns, setArchivedChatTurns] = useState<ChatTurn[]>([]);
  const [uploadFeedback, setUploadFeedback] = useState<UploadFeedback | null>(null);
  // Documents whose "this does not look like a governance document" warning
  // the submitter has already answered. Per documentId, so confirming one file
  // never silences the warning for the next one.
  const [acknowledgedDocuments, setAcknowledgedDocuments] = useState<string[]>([]);
  const [pendingQuestionId, setPendingQuestionId] = useState<string | null>(null);
  const [sealedLocally, setSealedLocally] = useState(false);
  // Which stage the centre panel shows. Null = follow the live phase, which
  // is the normal case. Set only while the submitter is deliberately looking
  // back at a stage they have finished. Cleared the moment the phase itself
  // moves, so a live change can never be hidden behind a historical view.
  const [viewingPhase, setViewingPhase] = useState<Phase | null>(null);

  const prevPhaseRef = useRef<Phase | null>(null);
  const autoConfirmKeyRef = useRef("");

  const historyRef = useRef<ChatHistoryTurn[]>([]);

  function replaceLastTurn(turn: ChatTurn | null) {
    lastTurnRef.current = turn;
    setLastTurn(turn);
  }

  // Answer-bearing turns persist through `state.answers`. Explanation-only
  // exchanges do not, so archive those before another interaction replaces
  // `lastTurn`; otherwise a completed "Why this?" exchange disappears on the
  // next click even though it is part of the visible conversation.
  function archiveExplanationTurn() {
    const turn = lastTurnRef.current;
    if (turn?.reply && turn.captured.length === 0) {
      setArchivedChatTurns((current) => [...current, turn]);
    }
    lastTurnRef.current = null;
    setLastTurn(null);
  }

  useEffect(() => {
    if (!state) return;
    const prev = prevPhaseRef.current;
    prevPhaseRef.current = state.phase;
    if (prev !== null && prev !== state.phase) setViewingPhase(null);
  }, [state]);

  // Document-derived answers are accepted automatically — but only the ones
  // the evidence actually supports. The backend still records the confirmation
  // transition (and preserves score/provenance), and every value remains
  // visible and editable in Form view.
  //
  // The threshold is the point of this. Auto-confirming EVERY prefill meant a
  // match the judge had scored 20% — the same document line matched to two
  // different questions, right for one and wrong for the other — was banked as
  // a settled answer of record without anyone seeing it. The score existed and
  // said "do not trust this"; nothing read it. Anything below the bar stays an
  // unconfirmed prefill with its Accept / Edit / Reject controls, which is
  // exactly what that affordance is for.
  useEffect(() => {
    if (!state || (state.phase !== "CONFIRM_INTAKE" && state.phase !== "TEAM_QUESTIONS")) return;
    const ids = state.answers
      .filter(isPrefill)
      .filter((answer) => (answer.relevanceScore ?? 0) >= RELEVANCE_ACCEPT_THRESHOLD)
      .map((answer) => answer.questionId)
      .sort();
    if (ids.length === 0) {
      autoConfirmKeyRef.current = "";
      return;
    }
    const key = `${sessionId}:${ids.join("|")}`;
    if (autoConfirmKeyRef.current === key || confirmM.isPending) return;
    autoConfirmKeyRef.current = key;
    confirmM.mutate(ids);
  }, [confirmM, sessionId, state]);

  const label = getRegistryEntry(submissionId)?.label ?? "Governance request";

  useEffect(() => {
    if (submissionId) touchRegistryEntry(submissionId);
  }, [submissionId]);

  /** Hold the "considering" beat until at least SETTLE_MS has passed. */
  function beginSettle(): () => void {
    const startedAt = Date.now();
    clearTimeout(settleTimer.current);
    setSettling(true);
    return () => {
      const remaining = Math.max(0, SETTLE_MS - (Date.now() - startedAt));
      settleTimer.current = setTimeout(() => setSettling(false), remaining);
    };
  }

  async function handleAnswer(questionId: string, value: unknown) {
    archiveExplanationTurn();
    setPendingQuestionId(questionId);
    setLastDraft(null);
    const endSettle = beginSettle();
    try {
      await answerM.mutateAsync({ questionId, value });
      replaceLastTurn(null);
      void reactTo(questionId);
    } catch {
      // surfaced through answerM.error below
    } finally {
      endSettle();
      setPendingQuestionId(null);
    }
  }

  /** Ask the server for its line about the answer just recorded.
   *
   * Deliberately NOT awaited by the caller: the next question is already on
   * screen and must not wait on this. Cleared first so a stale line from the
   * previous question can never sit under a new one while this is in flight.
   */
  async function reactTo(questionId: string) {
    if (!sessionId) return;
    setAiReaction("");
    const text = await fetchReaction(sessionId, questionId, aiReactionRef.current);
    aiReactionRef.current = text;
    setAiReaction(text);
  }

  /** Sending an answer the assistant drafted.
   *
   * Goes through the ordinary answer endpoint — a draft is not a second kind
   * of answer, just one with a different origin. `edited` picks which of the
   * two ai_suggested sources gets recorded, which is the whole reason the
   * distinction is tracked: a reviewer weighing this answer needs to know
   * whether the submitter wrote it, corrected it, or simply agreed with it.
   */
  async function handleSendDraft(questionId: string, value: unknown, edited: boolean) {
    archiveExplanationTurn();
    setPendingQuestionId(questionId);
    setLastDraft(null);
    const endSettle = beginSettle();
    try {
      await answerM.mutateAsync({
        questionId,
        value,
        source: edited ? "ai_suggested_edited" : "ai_suggested_accepted",
      });
      replaceLastTurn(null);
      void reactTo(questionId);
    } catch {
      // surfaced through answerM.error below
    } finally {
      endSettle();
      setPendingQuestionId(null);
    }
  }

  async function handleFreeText(message: string) {
    archiveExplanationTurn();
    const history = historyRef.current.slice(-10);
    const turnQuestion = state?.currentQuestion ?? null;
    // `state.progress.asked` is `len(answers)` on the wire — a total across
    // intake AND team questions, not "intake questions answered so far". It
    // jumps arbitrarily once routing resolves and document-derived
    // team-question prefills get bulk-confirmed into that same array. Count
    // only explicitly-chatted intake answers instead, matching how
    // IntakeChat.tsx's own `turns`/`historicalTurns` counters are scoped.
    const intakeChattedCount = (state?.answers ?? []).filter(
      (answer) => answer.questionId in BANK_BY_ID && !isPrefill(answer) && answer.source !== "confirmed",
    ).length;
    const turnQuestionNumber = turnQuestion ? intakeChattedCount + 1 : null;
    historyRef.current.push({ role: "user", content: message });
    setLastDraft(null);
    replaceLastTurn({ message, reply: "", captured: [], question: turnQuestion, questionNumber: turnQuestionNumber });
    try {
      const res = await chatM.mutateAsync({ message, history });
      historyRef.current.push({ role: "ai", content: res.reply });
      replaceLastTurn({ message, reply: res.reply, captured: res.captured, question: turnQuestion, questionNumber: turnQuestionNumber });
      setLastDraft(res.draft ?? null);
    } catch {
      replaceLastTurn({ message, reply: "", captured: [], question: turnQuestion, questionNumber: turnQuestionNumber });
    }
  }

  /** Replace the flagged uploads with the ones just picked.
   *
   * Upload FIRST, discard second. The other order is tempting and wrong: a
   * failed or cancelled upload would leave the request with no document at
   * all, having thrown away the one the submitter already had. Discarding
   * only after the replacement is safely on the record means the worst case
   * is two documents, which is recoverable, rather than none.
   *
   * The ids are captured before the upload so a re-render mid-flight cannot
   * change which documents get removed.
   */
  async function handleReplaceDocuments(files: File[]) {
    const doomed = flaggedDocuments.map((document) => document.documentId);
    await handleFiles(files);
    if (!doomed.length) return;
    try {
      await discardDocsM.mutateAsync(doomed);
    } catch {
      // The replacement landed; only the cleanup failed. Acknowledge the old
      // documents so the submitter is not stuck re-answering the same prompt,
      // and leave them attached rather than claiming they are gone.
      setAcknowledgedDocuments((current) => [...current, ...doomed]);
    }
  }

  async function handleFiles(files: File[]) {
    setUploadFeedback(null);
    const filenames = files.map((file) => file.name);
    const filenameCopy = filenames.length === 1 ? filenames[0] : `${filenames.length} documents`;
    const previousDocumentAnswers = new Set(
      (state?.answers ?? [])
        .filter((answer) =>
          answer.source === "doc_extracted" ||
          answer.source === "ai_inferred" ||
          answer.source === "doc_attached",
        )
        .map((answer) => answer.questionId),
    );

    try {
      // The mutation's onSuccess writes the returned AgentState into the
      // query cache, and `documents` is read from there — so there is
      // nothing to merge locally.
      const result = await uploadM.mutateAsync(files);
      const uploadedNames = new Set(filenames);
      const failed = result.documents.filter(
        (document) => uploadedNames.has(document.filename) && document.extractionStatus === "failed",
      );
      const extracted = result.state.answers.filter(
        (answer) =>
          (answer.source === "doc_extracted" ||
            answer.source === "ai_inferred" ||
            answer.source === "doc_attached") &&
          !previousDocumentAnswers.has(answer.questionId),
      ).length;
      // Naming the lane the deck put this request in makes the extraction
      // result checkable at a glance — "37 answers" alone says nothing about
      // whether GovHub read the document as the kind of request it actually is.
      const requestType = requestTypeOf(result.state.answers);

      if (failed.length > 0) {
        setUploadFeedback({
          kind: "error",
          title: "Document could not be read",
          message: `${failed.map((document) => document.filename).join(", ")} could not be processed. Try the file again or upload another document.`,
        });
      } else if (extracted === 0) {
        setUploadFeedback({
          kind: "error",
          title: "No information was extracted",
          message: `${filenameCopy} finished uploading, but GovHub could not extract any usable answers. You can continue manually or try another document.`,
        });
      } else {
        setUploadFeedback({
          kind: "success",
          title: "Information extracted",
          message: `${extracted} ${extracted === 1 ? "answer was" : "answers were"} filled in from ${filenameCopy}${requestType ? ` for request type ${requestType}` : ""}.`,
        });
      }
    } catch (error) {
      setUploadFeedback({
        kind: "error",
        title: "Upload failed",
        message: errText(error) ?? `${filenameCopy} could not be uploaded. Try again.`,
      });
    }
  }

  async function handleSubmit() {
    try {
      const alreadyFinalized =
        sealedLocally ||
        sealM.isSuccess ||
        envelope?.status === "sealed" ||
        envelope?.status === "dispatched" ||
        envelope?.status === "complete";
      if (!alreadyFinalized) {
        await sealM.mutateAsync();
        setSealedLocally(true);
      }
      await dispatchM.mutateAsync();
    } catch {
      // Both durable operations surface through the shared submission error.
    }
  }

  // Each cleared question appends a turn, so the document grows ~30 times in a
  // few seconds and the scroll position walks down the page with it. The veil is
  // `position: fixed`, so it covers that churn wherever the page has drifted to;
  // this only settles where the page lands once it lifts, at the top of whatever
  // stage the sweep reached.
  //
  // Deliberately NOT an `overflow: hidden` lock for the duration: on a platform
  // with classic scrollbars that reflows the whole page by the scrollbar width
  // on the way in and again on the way out, which is the exact jank the veil
  // exists to remove.
  useEffect(() => {
    if (!sweeping) return;
    return () => window.scrollTo({ top: 0, behavior: "auto" });
  }, [sweeping]);

  const shell = (children: ReactNode, aside?: ReactNode) => {
    return (
      <AppShell
      showHeader={false}
      collapsibleRail
      crumb={
        <>
          <b>Submit</b>
          <span>·</span>
          <span>{label}</span>
        </>
      }
      sidebar={state ? <SubmitterRoleNavigation active="all" /> : null}
      aside={aside}
    >
      {children}
      </AppShell>
    );
  };

  if (sessionQuery.isLoading) {
    return shell(
      <div className="cv">
        <LoadingBlock label="Resuming your session…" />
      </div>,
    );
  }

  if (sessionQuery.isError || !state || !workspaceIdentity) {
    return shell(
      <div className="cv">
        <div className="stage fade">
          <ErrorBanner
            message={errText(sessionQuery.error) ?? "Could not load this session."}
            title={
              sessionQuery.error instanceof ApiRequestError ? sessionQuery.error.error.code : undefined
            }
          />
        </div>
      </div>,
    );
  }

  // Auto-confirm is bookkeeping, not a user-facing interaction. It must not
  // disable the composer or the current question while it runs in the
  // background.
  const busy =
    answerM.isPending || demoFillM.isPending || chatM.isPending || uploadM.isPending;
  const mutationError =
    errText(answerM.error) ?? errText(chatM.error) ?? errText(confirmM.error) ?? null;
  const dispatched = state.phase === "DISPATCHED" || Boolean(state.ticketId);

  // What the centre shows. `viewingPhase` is a deliberate look backwards;
  // everything else follows the graph. Kept as one value so every branch
  // below reads from a single source rather than each re-deciding.
  const shownPhase: Phase = viewingPhase ?? state.phase;
  const lookingBack = viewingPhase !== null && viewingPhase !== state.phase;

  // Looking back at a finished stage must not carry the LIVE question into
  // it. `currentQuestion` belongs to whatever phase the graph is actually in,
  // so revisiting Intake from TEAM_QUESTIONS rendered the team's question —
  // "Offshore Service Locations" — inside the intake view, with an input that
  // would have answered it from a screen claiming nothing was waiting on you.
  // Nulling it is the whole fix: every panel already handles no-current-
  // question, because that is the state at the end of its own stage.
  const shownState: AgentState = lookingBack ? { ...state, currentQuestion: null } : state;

  // A real "unrelated" verdict the submitter has not answered yet. `relevance`
  // absent means the check never ran, which is not a verdict and must not
  // produce a warning.
  const flaggedDocuments = (state?.documents ?? []).filter(
    (document) =>
      document.relevance?.relevant === false
      && !acknowledgedDocuments.includes(document.documentId),
  );

  const submittedContent = dispatched && !lookingBack ? (
    <DispatchedPanel
      submissionId={submissionId}
      assistantAvatar={workspaceIdentity.assistantAvatar}
      assistantName={workspaceIdentity.assistantName}
      archivedTurns={archivedChatTurns.filter((turn) => turn.question === null)}
      lastTurn={lastTurn?.question === null ? lastTurn : null}
      thinking={chatM.isPending}
    />
  ) : null;

  const renderFinalize = shownPhase === "SEAL" || shownPhase === "DISPATCHED"
    ? (options: { onClose: () => void; submitted: boolean; status?: SubmissionStatus; onClarification: () => void }) => (
        <FinalReviewPanel
          sessionId={sessionId}
          state={state}
          submitted={options.submitted}
          status={options.status}
          submitting={sealM.isPending || dispatchM.isPending}
          withdrawing={discardM.isPending}
          errorMessage={errText(sealM.error) ?? errText(dispatchM.error) ?? errText(discardM.error) ?? null}
          onBack={options.onClose}
          onSubmit={handleSubmit}
          onWithdraw={() => discardM.mutate(submissionId)}
          onClarification={options.onClarification}
          thinAcknowledged={thinAcknowledged}
          onAcknowledgeThin={() => setThinAcknowledged(true)}
        />
      )
    : undefined;

  const center = (
      <TeamQuestionsPanel
        identity={workspaceIdentity}
        sessionId={sessionId}
        submissionId={submissionId}
        submissionLabel={label}
        state={shownState}
        busy={busy}
        pendingQuestionId={pendingQuestionId}
        errorMessage={mutationError}
        lastMessage={lastTurn?.message ?? null}
        lastReply={lastTurn?.reply ?? null}
        aiReaction={aiReaction}
        thinAcknowledged={thinAcknowledged}
        onAcknowledgeThin={() => setThinAcknowledged(true)}
        lastCaptured={lastTurn?.captured}
        lastQuestion={lastTurn?.question ?? null}
        lastDraft={lastDraft}
        onSendDraft={handleSendDraft}
        archivedChatTurns={archivedChatTurns}
        // Any resume the chat is waiting on, not just a chat turn. Tied to
        // `chatM` alone, answering by chip left the chat with no busy line AND
        // — because useTurnProgress only polls while this is true — no live
        // status either. The wait that needed it most was the last intake
        // answer, where the backend is settling routing and building every
        // triggered team's questionnaire.
        thinking={chatM.isPending || answerM.isPending || confirmM.isPending || settling}
        uploading={uploadM.isPending}
        uploadFeedback={uploadFeedback}
        onAnswer={handleAnswer}
        onFreeText={handleFreeText}
        onFiles={handleFiles}
        onSaveAndExit={() => navigate("/")}
        renderFinalize={renderFinalize}
        submittedContent={submittedContent}
        // Beside the upload it is about, not above the greeting.
        documentNotice={
          flaggedDocuments.length > 0 ? (
            <IrrelevantDocumentNotice
              documents={flaggedDocuments}
              busy={uploadM.isPending || discardDocsM.isPending}
              onKeep={() =>
                setAcknowledgedDocuments((current) => [
                  ...current,
                  ...flaggedDocuments.map((document) => document.documentId),
                ])
              }
              onReplace={handleReplaceDocuments}
            />
          ) : null
        }
        banner={submissionId ? <DocumentWarnings submissionId={submissionId} /> : null}
      />
    );

  // Looking back is a mode, and a mode with no visible exit is a trap.
  const backBar = lookingBack ? (
    <div className="lookback">
      <span>
        Looking back at <b>{PHASE_TITLE[shownPhase]}</b> — nothing here is
        waiting on you.
      </span>
      <button type="button" onClick={() => setViewingPhase(null)}>
        Back to {PHASE_TITLE[state.phase]}
        <IconArrowRight size={11} />
      </button>
    </div>
  ) : null;

  return shell(
    <>
      {backBar}
      {center}
      <DemoFill
        state={state}
        onFill={demoFillM.mutateAsync}
        onConfirm={confirmM.mutateAsync}
        onProgress={(cleared, destination) => {
          if (destination) setSweepTarget(destination);
          setSweepCleared(cleared);
        }}
      />
      {/* The veil, rather than letting the transcript churn on screen. The
          sweep has to answer round one one question at a time, so the churn is
          not avoidable — only whether it is watched. */}
      {sweeping ? (
        <div className="sweep-veil" role="status" aria-live="polite">
          <div className="sweep-veil-card">
            <span className="dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <strong>Clearing this stage — going to {sweepTarget}</strong>
            <small>
              {sweepCleared === 0
                ? "one moment"
                : `${sweepCleared} ${sweepCleared === 1 ? "question" : "questions"} cleared`}
            </small>
          </div>
        </div>
      ) : null}
    </>,
  );
}
