import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from "react";
import { isPrefill } from "@/shared/api/types";
import type { AgentState, Answer, AnswerDraft, ChatTurn, Question, SubmissionStatus, WorkspaceIdentity } from "@/shared/api/types";
import { useSubmissionStatus, useTurnProgress } from "@/shared/api/queries";
import { useAnswerClarification, useClarifications } from "@/features/review/hooks";
import { DocumentPanel } from "@/features/intake/documents/DocumentPanel";
import { FreeTextDock } from "@/features/intake/interview/FreeTextDock";
import { QuickActions } from "@/features/intake/interview/QuickActions";
import { useStickToBottom } from "@/shared/lib/useStickToBottom";
import { TeamChat } from "@/features/intake/interview/TeamChat";
import { IntakeChat } from "@/features/intake/interview/IntakeChat";
import { IntakeFormView } from "@/features/intake/interview/IntakeFormView";
import { TeamFormView } from "@/features/intake/interview/TeamFormView";
import { IconAlert } from "@/shared/ui/icons";
import { ErrorBanner } from "@/shared/ui/Feedback";
import { plural } from "@/shared/lib/format";
import { GOVERNANCE_ASSISTANT_LABEL, NEW_REQUEST_LABEL, REVIEW_CONFIRM_LABEL, REVIEW_SUBMIT_LABEL, SUBMITTER_CLARIFICATION_SLA_DAYS, routingSummary } from "@/shared/lib/uiLanguage";
import { BANK_BY_ID, INTAKE_BANK } from "@/shared/lib/questionBank.generated";
import { hubIssuedDefault, isSubmitterVisibleTeamQuestion } from "@/shared/lib/questionVisibility";
import { ReviewMeetingNotice } from "@/features/intake/workspace/ReviewMeetingNotice";

interface TeamQuestionsPanelProps {
  identity: WorkspaceIdentity;
  /** Needed to ask the server what the in-flight turn is doing. The panel
   *  owns that poll rather than either chat, so one turn is described by one
   *  request no matter which phase is on screen. */
  sessionId: string;
  submissionId: string;
  submissionLabel: string;
  state: AgentState;
  busy: boolean;
  pendingQuestionId: string | null;
  errorMessage: string | null;
  /** The assistant's reply to the last free-text turn, so the transcript can
   * show it. Absent until the assistant has actually been used. */
  /** What the submitter just said, echoed back the instant they said it. */
  lastMessage?: string | null;
  lastReply?: string | null;
  /** The server-written line about the answer just recorded, or "" while it
   *  is in flight / unavailable. Both chats fall back to their deterministic
   *  `reactionTo` when it is empty. */
  aiReaction?: string;
  /** Shared with the pre-submission sign-off — see Workspace. Agreeing in one
   *  place must not leave the other still asking. */
  thinAcknowledged?: boolean;
  onAcknowledgeThin?: () => void;
  lastCaptured?: Answer[];
  lastQuestion?: Question | null;
  /** An answer the assistant proposed on the last turn, and the way to send it. */
  lastDraft?: AnswerDraft | null;
  onSendDraft?: (questionId: string, value: unknown, edited: boolean) => void;
  archivedChatTurns?: ChatTurn[];
  /** The chat round trip is in flight — show that it is being read. */
  thinking?: boolean;
  uploading?: boolean;
  uploadFeedback?: UploadFeedback | null;
  /** Warning about the just-uploaded documents, shown inside the transcript. */
  documentNotice?: ReactNode;
  onAnswer: (questionId: string, value: unknown) => void;
  onFreeText: (text: string) => void;
  /** Attaching here is answering: a team artifact question asks for a file,
   * so the upload control belongs in the composer, not only in the rail. */
  onFiles: (files: File[]) => void;
  /** Leave the request as a draft. Everything is already saved. */
  onSaveAndExit: () => void;
  /** Final review is rendered inside the status modal so chat remains behind it. */
  renderFinalize?: (options: {
    onClose: () => void;
    submitted: boolean;
    status?: SubmissionStatus;
    onClarification: () => void;
  }) => ReactNode;
  /** Submitted guidance remains in the normal chat. */
  submittedContent?: ReactNode;
  banner?: ReactNode;
}

export interface UploadFeedback {
  kind: "success" | "error";
  title: string;
  message: string;
}

function StatusStageIcon({ index }: { index: number }) {
  const paths = [
    <g key="intake"><circle cx="12" cy="12" r="9" /><path d="M9.7 9a2.4 2.4 0 1 1 3.5 2.1c-.8.4-1.2.9-1.2 1.9M12 16.7h.01" /></g>,
    <g key="teams"><circle cx="9" cy="8" r="3" /><circle cx="17" cy="10" r="2.4" /><path d="M3.5 19c.3-3.5 2.2-5.5 5.5-5.5s5.2 2 5.5 5.5M14.2 14.2c3.5-.6 5.8 1.1 6.3 4.3" /></g>,
    <g key="finalize"><path d="M5 12.5 9.2 17 19 7" /><path d="M5 5h8M5 9h5" /></g>,
    <path key="dispatched" d="M6 21V4m0 1h11l-2 4 2 4H6" />,
  ];
  return <svg viewBox="0 0 24 24">{paths[index]}</svg>;
}

/**
 * Round two: the team-grouped index on the left, the conversation on the
 * right.
 *
 * The right column is a transcript rather than a single centred question
 * card because that is what actually happened — a sequence of "this team
 * needs X" / "here is X" exchanges — and because a lone card left most of
 * a tall column empty. Every answer stays editable in place, with its
 * relevance score, via the same LedgerRow the intake ledger and the left
 * rail use.
 *
 * The composer is pinned below the transcript and holds ONE input in one of
 * two modes: answer this question, or let the assistant cover several at
 * once. Never two boxes at the same time.
 */
export function TeamQuestionsPanel({
  identity,
  sessionId,
  submissionId,
  submissionLabel,
  state,
  busy,
  pendingQuestionId,
  errorMessage,
  lastMessage,
  lastReply,
  aiReaction,
  thinAcknowledged,
  onAcknowledgeThin,
  lastCaptured,
  lastQuestion,
  lastDraft,
  onSendDraft,
  archivedChatTurns = [],
  thinking,
  uploading,
  uploadFeedback,
  documentNotice,
  onAnswer,
  onFreeText,
  onFiles,
  onSaveAndExit,
  renderFinalize,
  submittedContent,
  banner,
}: TeamQuestionsPanelProps) {
  // The scrollport lives here, so the stick-to-bottom behaviour lives here.
  const { ref: scrollRef, pin, stickNow } =
    useStickToBottom<HTMLDivElement>();
  const onContentChange = useCallback(() => pin(false), [pin]);

  // What the server is doing for THIS turn, polled only while it runs. Null
  // whenever there is nothing truthful to say — idle, a dropped poll, a
  // backend without the endpoint — and both chats fall back to their existing
  // static line in exactly that case. `thinking` is the round trip's own
  // pending flag, so the poll starts and stops with the work it describes.
  const turnProgress = useTurnProgress(sessionId, Boolean(thinking));

  // Sending is an explicit request to be shown the result, so it overrides
  // "I had scrolled up to read".
  const handleFreeText = useCallback(
    (text: string) => {
      stickNow();
      onFreeText(text);
    },
    [stickNow, onFreeText],
  );

  const handleChatAnswer = useCallback(
    (questionId: string, value: unknown) => {
      stickNow();
      onAnswer(questionId, value);
    },
    [stickNow, onAnswer],
  );

  // A free-text turn is rendered by the phase that owned its snapshotted
  // question. Without this guard, the final intake response was handed to
  // TeamChat after routing and appeared under a blank team label.
  const visibleTeamQuestions = state.teamQuestions.filter(isSubmitterVisibleTeamQuestion);
  const lastTurnIsTeamQuestion = Boolean(
    lastQuestion && visibleTeamQuestions.some((item) => item.questionId === lastQuestion.questionId),
  );
  const lastTurnIsIntakeQuestion = Boolean(lastQuestion && lastQuestion.questionId in BANK_BY_ID);
  const archivedIntakeTurns = archivedChatTurns.filter(
    (turn) => Boolean(turn.question && turn.question.questionId in BANK_BY_ID),
  );
  const teamQuestionIds = new Set(visibleTeamQuestions.map((item) => item.questionId));
  const archivedTeamTurns = archivedChatTurns.filter(
    (turn) => Boolean(turn.question && teamQuestionIds.has(turn.question.questionId)),
  );

  const [formOpen, setFormOpen] = useState(false);
  // Submitted requests open on their central review surface. Status remains
  // available through its own explicit control instead of covering the
  // review-and-confirm content when a dashboard row is opened.
  const [statusOpen, setStatusOpen] = useState(false);
  // Review-and-submit is its OWN surface, not a mode of "View status".
  // "View status" opening a screen titled "Review and confirm" meant the
  // status stepper had no home from Finalize onward: the progress a submitter
  // watched through intake simply disappeared at the point they most wanted to
  // check it, and submitting was reachable only by opening something that did
  // not claim to submit anything.
  const [reviewOpen, setReviewOpen] = useState(state.phase === "DISPATCHED");
  // Which question the submitter asked to be taken to from the chat's
  // outstanding list. Cleared as soon as the form has acted on it, so picking
  // the same question twice works.
  const [focusQuestionId, setFocusQuestionId] = useState<string | null>(null);
  const phaseIndex = { INTAKE: 0, CONFIRM_INTAKE: 0, TEAM_QUESTIONS: 1, SEAL: 2, DISPATCHED: 3 }[state.phase];
  const [selectedStatusStage, setSelectedStatusStage] = useState(phaseIndex);
  const statusRef = useRef<HTMLDivElement>(null);
  const statusDetailsRef = useRef<HTMLButtonElement>(null);
  const restoreStatusFocusRef = useRef(false);
  const workspaceRef = useRef<HTMLElement>(null);
  const requiredUploadRef = useRef<HTMLElement>(null);
  const statusQuery = useSubmissionStatus(state.phase === "DISPATCHED" ? submissionId : undefined, { poll: state.phase === "DISPATCHED" });
  // A reviewer question the submitter has not answered yet. Drives the single
  // composer rule below.
  const clarifications = useClarifications(state.phase === "DISPATCHED" ? submissionId : undefined);
  const clarificationAnswer = useAnswerClarification(submissionId);
  const activeClarification = (clarifications.data ?? []).find((clarification) => clarification.status === "requested") ?? null;
  const handleConversationSend = useCallback((text: string) => {
    if (activeClarification) {
      stickNow();
      clarificationAnswer.mutate({ clarificationId: activeClarification.clarificationId, answer: text });
      return;
    }
    handleFreeText(text);
  }, [activeClarification, clarificationAnswer, handleFreeText, stickNow]);
  const liveTeams = statusQuery.data?.teams ?? [];
  const clarificationTeams = liveTeams.filter((team) => team.status === "clarification_requested");
  const needsSubmitterInput = clarificationTeams.length > 0;
  const requestStateLabel = needsSubmitterInput
    ? "Waiting on you"
    : statusQuery.data?.overallStatus === "discarded"
      ? "Withdrawn"
      : statusQuery.data?.overallStatus === "decided"
        ? liveTeams.some((team) => team.status === "rejected")
          ? "Closed incomplete"
          : "Closed complete"
        : state.phase === "DISPATCHED"
          ? "In review"
          : "Draft";
  const requestName = statusQuery.data?.title?.trim() || submissionLabel;
  const pageTitle = state.phase === "SEAL"
    ? REVIEW_CONFIRM_LABEL
    : state.phase === "DISPATCHED"
      ? requestName
      : NEW_REQUEST_LABEL;
  // A hub-issued default (e.g. the Procurement GOV Number, assigned by the
  // hub rather than the submitter) is answered automatically and never shown
  // as a question the submitter must act on.
  const hiddenCurrentDefault = hubIssuedDefault(state.currentQuestion);
  const q = state.currentQuestion && !hiddenCurrentDefault ? state.currentQuestion : null;
  const autoAnsweredHubQuestion = useRef<string | null>(null);
  useEffect(() => {
    const current = state.currentQuestion;
    if (!current || !hiddenCurrentDefault || busy) return;
    if (autoAnsweredHubQuestion.current === current.questionId) return;
    const record = state.teamQuestions.find((item) => item.questionId === current.questionId);
    if (record?.existingAnswer !== null && record?.existingAnswer !== undefined) return;
    autoAnsweredHubQuestion.current = current.questionId;
    onAnswer(current.questionId, hiddenCurrentDefault);
  }, [busy, hiddenCurrentDefault, onAnswer, state.currentQuestion, state.teamQuestions]);

  useEffect(() => {
    if (state.currentQuestion?.questionId !== autoAnsweredHubQuestion.current) {
      autoAnsweredHubQuestion.current = null;
    }
  }, [state.currentQuestion?.questionId]);
  const intakeMode = state.phase === "INTAKE" || state.phase === "CONFIRM_INTAKE";
  const documentRequired = intakeMode && state.documents.length === 0 && !uploading;

  const questions = visibleTeamQuestions;
  const answered = questions.filter((x) => x.existingAnswer !== null).length;
  const remaining = questions.length - answered;
  const intakeAnswers = state.answers.filter((item) => item.questionId in BANK_BY_ID).length;
  // Both halves of this fraction have to count the SAME set of questions.
  // `intakeOpen` used to be `state.progress.remaining`, which is the count
  // across intake AND team questions — so the numerator was intake-scoped
  // and the denominator was not, and the total drifted upward (past the size
  // of the intake bank itself) the moment document-derived team-question
  // prefills landed. Derived from the bank here for the same reason
  // IntakeChat's progress line is: it can only ever count intake questions.
  const skippedIntake = state.skipped.filter((item) => item.questionId in BANK_BY_ID).length;
  const intakeTotal = INTAKE_BANK.length - skippedIntake;
  const intakeOpen = intakeMode ? Math.max(0, intakeTotal - intakeAnswers) : 0;

  // How far through the CURRENT stage the submitter is, 0-1. Stages 0 and 1
  // are question-counted; the later two are states, not tallies, so they read
  // as "just entered" rather than inventing a fraction.
  // The whole journey as one number, so the hairline along the top of the band
  // is a real measure and not four equal quarters.
  const intakeAutofilled = state.answers.filter((item) =>
    item.questionId in BANK_BY_ID && (isPrefill(item) || item.source === "confirmed"),
  ).length;
  const teamAutofilled = questions.filter((item) =>
    item.existingAnswer && (isPrefill(item.existingAnswer) || item.existingAnswer.source === "confirmed"),
  ).length;
  const reviewingTeamCount = liveTeams.length || state.routing.triggered.length;

  /* Deliberately NOT one global percentage. The four stages are wildly unequal
     — intake is ~90 questions, "review & submit" is one confirmation — so an
     averaged number would be a lie dressed as precision. The rail carries the
     stage position; the fill carries progress WITHIN the stage. Two facts, two
     mechanisms. */
  const stageAnswered = phaseIndex === 0 ? intakeAnswers : answered;
  const stageTotal = phaseIndex === 0 ? intakeTotal : questions.length;
  const stageAutofilled = phaseIndex === 0 ? intakeAutofilled : teamAutofilled;
  const stageLeft = Math.max(0, stageTotal - stageAnswered);
  /* Share of the CURRENT zone the machine filled, and the share the person
     added on top. Rendered as two lengths of one bar rather than two counters,
     so the product's claim is seen before it is read. */
  const aiShare = stageTotal > 0 ? Math.min(1, stageAutofilled / stageTotal) : 0;
  const youShare = stageTotal > 0 ? Math.min(1, stageAnswered / stageTotal) : 0;
  const requestClosed = statusQuery.data?.overallStatus === "decided" || statusQuery.data?.overallStatus === "discarded";
  const journeyStageLabels = ["Intake", "Team questions", "Review & submit", "Team review"];

  /* Each stage reports its OWN state instead of one global counter sitting
     apart from the track. A stage you have not reached says so; a stage you
     finished says what it produced; the stage you are in says how far in you
     are. That is the whole point of showing four of them. */
  const statusStages = [
    {
      label: journeyStageLabels[0],
      detail: "Share what is already known",
      what: "Upload the documents that describe your request. GovHub reuses those details and asks only for information that is genuinely missing.",
      next: "Your answers determine which governance teams need to participate.",
    },
    {
      label: journeyStageLabels[1],
      detail: "Complete the questions for activated teams",
      what: "Relevant teams contribute their questions after intake. Shared questions are asked once, and the answer counts for every team that needs it.",
      next: "When the open questions are complete, you will review the full request before submitting it.",
    },
    {
      label: journeyStageLabels[2],
      detail: "Check the complete request",
      what: "Review the captured answers, document evidence, activated teams, and submission quality in one final checkpoint.",
      next: "Submitting sends the same governance package to all activated review teams.",
    },
    {
      label: journeyStageLabels[3],
      detail: "Teams review in parallel",
      what: "Approver teams work in parallel while informed teams can follow the request without blocking it.",
      next: "You only need to return if a team asks for clarification; GovHub keeps the live outcome here.",
    },
  ];

  const journeyTitle = needsSubmitterInput
    ? "Waiting on you"
    : state.phase === "INTAKE" && documentRequired
      ? "Upload solution documents"
      : state.phase === "INTAKE"
        ? "Continue your intake"
        : state.phase === "CONFIRM_INTAKE"
          ? "Review what GovHub found"
          : state.phase === "TEAM_QUESTIONS"
            ? "Complete team questions"
            : state.phase === "SEAL"
              ? "Ready for your review"
              : requestClosed
                ? requestStateLabel
                : "Governance review underway";
  const journeyGuidance = needsSubmitterInput
    ? `${clarificationTeams.map((team) => team.teamName).join(", ")} ${plural(clarificationTeams.length, "needs", "need")} one more detail to continue.`
    : state.phase === "INTAKE" && documentRequired
      ? "We’ll reuse what’s known and ask only for missing details."
      : state.phase === "INTAKE"
        ? "We’ll reuse what’s known and ask only for missing details."
        : state.phase === "CONFIRM_INTAKE"
          ? "Check the answers filled from your documents before moving on."
          : state.phase === "TEAM_QUESTIONS"
            ? "Answer once for every governance team that asked."
            : state.phase === "SEAL"
              ? "Everything is captured and ready to confirm."
              : requestClosed
                ? "The final outcome and team decisions are ready to view."
                : `${reviewingTeamCount} ${plural(reviewingTeamCount, "team is", "teams are")} reviewing in parallel.`;
  const journeyActionLabel = needsSubmitterInput
    ? "Answer now"
    : state.phase === "INTAKE" && documentRequired
      ? "Upload documents"
      : state.phase === "INTAKE"
        ? "Continue intake"
        : state.phase === "CONFIRM_INTAKE"
          ? "Review answers"
          : state.phase === "TEAM_QUESTIONS"
            ? "Continue questions"
            : state.phase === "SEAL"
              ? REVIEW_SUBMIT_LABEL
              : requestClosed
                ? "View outcome"
                : "View review status";

  useEffect(() => {
    setSelectedStatusStage(phaseIndex);
    setStatusOpen(phaseIndex === 3);
  }, [phaseIndex]);

  useEffect(() => {
    if (!statusOpen && restoreStatusFocusRef.current) {
      restoreStatusFocusRef.current = false;
      statusDetailsRef.current?.focus();
    }
  }, [statusOpen]);

  useEffect(() => {
    function closeOverlays(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      if (reviewOpen) setReviewOpen(false);
      else if (statusOpen) {
        restoreStatusFocusRef.current = true;
        setStatusOpen(false);
      }
      else setFormOpen(false);
    }
    function closeStatus(event: MouseEvent) {
      if (!statusRef.current?.contains(event.target as Node)) setStatusOpen(false);
    }
    document.addEventListener("keydown", closeOverlays);
    document.addEventListener("mousedown", closeStatus);
    return () => {
      document.removeEventListener("keydown", closeOverlays);
      document.removeEventListener("mousedown", closeStatus);
    };
  }, [statusOpen, reviewOpen]);

  function goToClarification() {
    setStatusOpen(false);
    setReviewOpen(false);
    requestAnimationFrame(() => {
      document.getElementById("submitter-clarification-chat")?.scrollIntoView({ behavior: "smooth", block: "center" });
      const composer = document.querySelector<HTMLTextAreaElement>(".team-composer-area textarea");
      composer?.focus({ preventScroll: true });
    });
  }

  function focusCurrentWork() {
    setStatusOpen(false);
    stickNow();
    requestAnimationFrame(() => {
      const workspace = workspaceRef.current;
      const choices = workspace?.querySelectorAll<HTMLButtonElement>(".guided-conversation .inline-choices button:not(:disabled)");
      const latestChoice = choices?.[choices.length - 1];
      const composer = workspace?.querySelector<HTMLTextAreaElement>(".team-composer-area textarea:not(:disabled)");
      const target = latestChoice ?? composer;
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
      target?.focus({ preventScroll: true });
    });
  }

  function openFormForCurrentWork() {
    setStatusOpen(false);
    if (state.phase === "TEAM_QUESTIONS" && q) setFocusQuestionId(q.questionId);
    setFormOpen(true);
    requestAnimationFrame(() => {
      if (state.phase === "CONFIRM_INTAKE") {
        const firstField = document.querySelector<HTMLElement>("#form-drawer input:not(:disabled), #form-drawer select:not(:disabled), #form-drawer button:not(:disabled)");
        firstField?.focus();
      }
    });
  }

  /* Popover manners: Escape closes and returns focus to the trigger, and a
     click anywhere outside dismisses. `statusRef` wraps BOTH the trigger and
     the panel, so one containment test covers both — clicking the trigger to
     close does not fight this handler. No invisible full-screen catcher, which
     would swallow the first click meant for the conversation. */
  useEffect(() => {
    if (!statusOpen) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setStatusOpen(false);
      statusDetailsRef.current?.focus();
    };
    const onPointer = (event: MouseEvent) => {
      if (statusRef.current?.contains(event.target as Node)) return;
      setStatusOpen(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onPointer);
    };
  }, [statusOpen]);

  function handleJourneyAction() {
    if (needsSubmitterInput) {
      goToClarification();
      return;
    }
    if (state.phase === "INTAKE" && documentRequired) {
      setStatusOpen(false);
      const upload = requiredUploadRef.current?.querySelector<HTMLElement>("[role='button']");
      upload?.scrollIntoView({ behavior: "smooth", block: "center" });
      upload?.focus({ preventScroll: true });
      upload?.click();
      return;
    }
    if (state.phase === "CONFIRM_INTAKE" || state.phase === "TEAM_QUESTIONS") {
      openFormForCurrentWork();
      return;
    }
    if (state.phase === "SEAL" || state.phase === "DISPATCHED") {
      setStatusOpen(false);
      setReviewOpen(true);
      return;
    }
    focusCurrentWork();
  }

  function handleStatusStageKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    let next = index;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % statusStages.length;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (index - 1 + statusStages.length) % statusStages.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = statusStages.length - 1;
    else return;
    event.preventDefault();
    setSelectedStatusStage(next);
    requestAnimationFrame(() => document.getElementById(`team-status-stage-tab-${next}`)?.focus());
  }

  return (
    <div className={`submitter-intake-shell team-question-shell${formOpen ? " form-open" : ""}`}>
      {intakeMode ? (
        <IntakeFormView
          open={formOpen}
          answers={state.answers}
          skipped={state.skipped}
          busyQuestionId={pendingQuestionId}
          onAnswer={onAnswer}
        />
      ) : (
        <TeamFormView
          open={formOpen}
          focusQuestionId={focusQuestionId}
          onFocusHandled={() => setFocusQuestionId(null)}
          sessionId={sessionId}
          state={state}
          currentQuestionId={q?.questionId ?? null}
          busyQuestionId={pendingQuestionId}
          onAnswer={onAnswer}
        />
      )}

      <main className="guided-workspace" ref={workspaceRef}>
        <header className="guided-topbar">
          {/* The title row is its own strip so the journey below can span the
              full width. The journey MUST stay inside .guided-topbar: every
              status-panel rule is scoped `.guided-topbar .status-panel`, so
              lifting it out silently unstyled the whole Details panel. */}
          <div className="guided-topbar-row">
          <div className="title-block">
            <button className="form-toggle" type="button" aria-controls={intakeMode ? "form-drawer" : "team-form-drawer"} aria-expanded={formOpen} aria-label="Toggle form view" title="Toggle form view" onClick={() => setFormOpen((open) => !open)}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18H6zM9 8h6M9 12h6M9 16h4" /></svg>
            </button>
            <div className="title-copy">
              <div className="channel-title"><h1>{pageTitle}</h1></div>
            </div>
          </div>
          {state.phase !== "DISPATCHED" && (
            /* Answers were always saved the moment they were given — the old
               "Save and exit" button implied they were not, and took a primary
               control's worth of space to do it. State it, then offer the exit
               as the quiet link it always was. */
            <div className="workspace-autosave">
              <span className="workspace-saved" aria-live="polite">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3 3 7-7" /></svg>
                All changes saved
              </span>
              <button className="workspace-exit" type="button" onClick={onSaveAndExit}>Exit</button>
            </div>
          )}
          </div>

        <div className="status-wrap" ref={statusRef}>
            <section
              className={`journey-card journey-rail${needsSubmitterInput ? " needs-input" : ""}`}
              style={{
                "--ai-share": `${(aiShare * 100).toFixed(1)}%`,
                "--you-share": `${(youShare * 100).toFixed(1)}%`,
              } as React.CSSProperties}
              aria-label={`Request journey, stage ${phaseIndex + 1} of ${journeyStageLabels.length}`}
            >
              <div className="journey-card-main">
                <div className="journey-summary">
                  {/* USWDS: one string answers "which of four" and "which one",
                      which is what makes it legitimate to drop all four stage
                      labels from the rail itself. */}
                  <span className="journey-eyebrow">Stage {phaseIndex + 1} of {journeyStageLabels.length} · {journeyStageLabels[phaseIndex]}</span>
                  <strong>{journeyTitle}</strong>
                  <p>{journeyGuidance}</p>
                </div>
                {phaseIndex <= 1 && stageTotal > 0 && (
                  /* One sentence in two type sizes, not a row of counters:
                     the numerals are the scannable layer, the words are only
                     grammar holding them together. GitHub's merge-status strip
                     does the same thing — roll the counts into a sentence and
                     let typography do the separating that borders were doing. */
                  <p className="journey-readout">
                    <b>{stageAnswered}</b> of <b>{stageTotal}</b> answered
                    {stageAutofilled > 0 && (
                      <>
                        <span className="rd-sep">·</span>
                        <b className="rd-ai">{stageAutofilled}</b> by AI
                      </>
                    )}
                    {stageLeft > 0 && (
                      <>
                        <span className="rd-sep">·</span>
                        <b>{stageLeft}</b> left
                      </>
                    )}
                  </p>
                )}
                <div className="journey-actions">
                  {/* No "Continue intake" button. In a chat workspace the
                      conversation IS how you continue — the assistant is
                      already asking the next question three lines below, so a
                      button saying the same thing was pure duplication.
                      It survives only where it is the ONLY way to reach
                      something: opening the review modal, or the status page
                      after dispatch, or answering a clarification. */}
                  {(needsSubmitterInput || phaseIndex >= 2) && (
                    <button className="journey-primary-action" type="button" onClick={handleJourneyAction}>
                      <span>{journeyActionLabel}</span>
                      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-5-5 5 5-5 5" /></svg>
                    </button>
                  )}
                  <button ref={statusDetailsRef} className="journey-details-button" type="button" aria-label={statusOpen ? "Hide request journey details" : "View request journey details"} aria-controls="team-status-panel" aria-expanded={statusOpen} onClick={() => setStatusOpen((open) => !open)}>
                    <span>{statusOpen ? "Hide details" : "Details"}</span><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4" /></svg>
                  </button>
                </div>
              </div>
              {/* The rail IS the header's bottom border, so it costs ~5px of
                  layout instead of a row. Four zones split by hairlines; only
                  the zone you are in carries a fill, and that fill is split
                  cyan/blue to show what the machine did versus what you did.
                  A stage you have not reached draws nothing at all — the empty
                  placeholder problem cannot occur. */}
              <ol
                className="journey-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={stageTotal || 100}
                aria-valuenow={stageAnswered}
                aria-valuetext={`${stageAnswered} of ${stageTotal} answered in ${journeyStageLabels[phaseIndex]}${stageAutofilled > 0 ? `, ${stageAutofilled} autofilled` : ""}`}
              >
                {journeyStageLabels.map((label, index) => {
                  const complete = index < phaseIndex;
                  const active = index === phaseIndex;
                  return <li
                    key={label}
                    className={`${complete ? "complete" : ""}${active ? " active" : ""}`}
                    aria-current={active ? "step" : undefined}
                  >
                    <span className="sr-only">
                      {label}{complete ? " — done" : active ? ` — in progress, ${stageAnswered} of ${stageTotal} answered` : " — not started"}
                    </span>
                  </li>;
                })}
              </ol>
            </section>

            {statusOpen && (
            /* Anchored to its own trigger, with a tail pointing back at it, and
               it grows FROM that corner. No dimming backdrop: this is a detail
               panel, not a decision the app should block on, and blurring the
               whole workspace to show three numbers was far too heavy a gesture. */
            <section
              className="status-panel journey-pop"
              id="team-status-panel"
              role="dialog"
              aria-label="Request progress details"
            >
              <div className="status-panel-header">
                <div><span className="eyebrow">Current request</span><h2>Your request journey</h2><small className="status-request-name">{requestName}</small></div>
                <span className={`status-pill${needsSubmitterInput ? " needs-input" : ""}`}>{requestStateLabel}</span>
              </div>
              <div className="status-section-label">Request progress</div>
              <div className="approval-stages">
                <div className="approval-rail" role="tablist" aria-label="Request stages">
                  {statusStages.map((stage, index) => {
                    const complete = index < phaseIndex;
                    const active = index === phaseIndex;
                    const selected = index === selectedStatusStage;
                    const needsInput = index === 3 && needsSubmitterInput;
                    return <button key={stage.label} id={`team-status-stage-tab-${index}`} type="button" role="tab" className={`approval-rail-step${active ? " active" : ""}${complete ? " complete" : ""}${selected ? " selected" : ""}${needsInput ? " needs-input" : ""}`} aria-selected={selected} aria-controls={`team-status-stage-${index}`} tabIndex={selected ? 0 : -1} onClick={() => setSelectedStatusStage(index)} onKeyDown={(event) => handleStatusStageKeyDown(event, index)}>
                      <span className="stage-icon" aria-hidden="true"><StatusStageIcon index={index} /></span><strong>{stage.label}</strong>
                    </button>;
                  })}
                </div>
                {needsSubmitterInput && <section className="status-clarification-alert" role="alert">
                  <IconAlert size={15} />
                  <div><b>Waiting on you</b><span>{clarificationTeams.map((team) => team.teamName).join(", ")} {plural(clarificationTeams.length, "needs", "need")} your answer. You have {SUBMITTER_CLARIFICATION_SLA_DAYS} days to respond, and their review SLA clocks keep running.</span></div>
                  <button type="button" onClick={goToClarification}>Answer now</button>
                </section>}
                <div className="approval-stage-panels">
                  <section className={`approval-stage${selectedStatusStage === phaseIndex ? " active" : ""}${selectedStatusStage < phaseIndex ? " complete" : ""}${selectedStatusStage === 3 && needsSubmitterInput ? " needs-input" : ""}`} id={`team-status-stage-${selectedStatusStage}`} role="tabpanel" aria-labelledby={`team-status-stage-tab-${selectedStatusStage}`}>
                    <div className="stage-panel-meta"><span>{statusStages[selectedStatusStage].detail}</span><time>{selectedStatusStage === 3 && needsSubmitterInput ? "Action needed" : selectedStatusStage < phaseIndex ? "Complete" : selectedStatusStage === phaseIndex ? "In progress" : "Pending"}</time></div>
                    <div className="journey-explanation">
                      <div><span>What happens here</span><p>{statusStages[selectedStatusStage].what}</p></div>
                      <div><span>What happens next</span><p>{statusStages[selectedStatusStage].next}</p></div>
                    </div>
                    {selectedStatusStage === 0 && <div className="stage-content">
                      <div className="status-fact-grid"><div><span>Details captured</span><strong>{intakeAnswers} of {intakeTotal}</strong></div><div><span>Still needed</span><strong>{selectedStatusStage < phaseIndex ? 0 : intakeOpen}</strong></div><div><span>Autofilled</span><strong>{intakeAutofilled} {plural(intakeAutofilled, "answer")}</strong></div></div>
                      {state.routing.complete && <div className="routing-completed">✓ {routingSummary(state)}</div>}
                    </div>}
                    {selectedStatusStage === 1 && (phaseIndex >= 1 ? <div className="stage-content">
                      <div className="status-fact-grid"><div><span>Details captured</span><strong>{answered} of {questions.length}</strong></div><div><span>Still needed</span><strong>{selectedStatusStage < phaseIndex ? 0 : remaining} {plural(selectedStatusStage < phaseIndex ? 0 : remaining, "question")}</strong></div><div><span>Teams activated</span><strong>{state.routing.triggered.length} {plural(state.routing.triggered.length, "team")}</strong></div><div><span>Autofilled</span><strong>{teamAutofilled} {plural(teamAutofilled, "answer")}</strong></div></div>
                      <div className="routing-completed">✓ {routingSummary(state, { includeQuestions: true })}</div>
                    </div> : <div className="stage-content"><p className="stage-message">Live team and question counts will appear here after intake determines which teams need to participate.</p></div>)}
                    {/* Submitted. The one thing that can happen to a request
                        here without the submitter doing anything is a live
                        review being called on it, so this stage — which had
                        no body at all — is where it belongs. */}
                    {/* Only when there IS a meeting. ReviewMeetingNotice returns
                        null without one, which left a bordered, padded, empty
                        box hanging under the stage — the exact empty-placeholder
                        problem the rail was built to avoid. */}
                    {selectedStatusStage === 3 && statusQuery.data?.meeting && <div className="stage-content">
                      <ReviewMeetingNotice submissionId={statusQuery.data?.submissionId} meeting={statusQuery.data?.meeting} />
                    </div>}
                  </section>
                </div>
              </div>
            </section>
            )}

            {reviewOpen && (
              <div className="request-status-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setReviewOpen(false); }}>
                <section className="request-status-modal finalize" id="request-status-modal" role="dialog" aria-modal="true" aria-label={state.phase === "SEAL" ? "Review and confirm request" : "Submitted request status"}>
                  <header className="request-status-modal-header">
                    <div><span>Current request</span><h2>{REVIEW_CONFIRM_LABEL}</h2></div>
                    <button type="button" onClick={() => setReviewOpen(false)} aria-label="Close review and confirm">×</button>
                  </header>
                  <div className="request-status-modal-body">
                    {renderFinalize?.({
                      onClose: () => setReviewOpen(false),
                      submitted: state.phase === "DISPATCHED",
                      status: statusQuery.data,
                      onClarification: goToClarification,
                    })}
                  </div>
                </section>
              </div>
            )}
        </div>
        </header>

        <section className="guided-conversation team-guided-conversation" ref={scrollRef} aria-label={state.phase === "DISPATCHED" ? "Submitted request conversation" : "Team questionnaire conversation"} aria-live="polite">
          <div className="conversation-inner">
            <div className="date-divider"><span>Today</span></div>
            {errorMessage && <ErrorBanner message={errorMessage} />}
            <>
                {!documentRequired && state.phase !== "DISPATCHED" && banner}
                {/* `thinking` below is scoped by `intakeMode ||`, unlike the
                    neighbouring props. They are scoped by
                    `lastTurnIsIntakeQuestion` so a free-text turn renders in
                    whichever chat owned the question it replied to — correct
                    for a MESSAGE, wrong for a busy state. `lastQuestion` is
                    only ever set by a free-text turn; an answer (a chip click,
                    the commonest action in round one) clears it, so on the
                    answer path `thinking` was hard-false and this chat could
                    never show a busy state at all. That is why the answer path
                    had grown its own separate, motionless "Processing your
                    request…" line. While intake is the live phase this chat
                    owns the turn, whatever the last typed message was about. */}
                <IntakeChat
                  identity={identity}
                  state={state}
                  question={intakeMode ? q : null}
                  lastQuestion={lastTurnIsIntakeQuestion ? lastQuestion : null}
                  lastMessage={lastTurnIsIntakeQuestion ? lastMessage : null}
                  lastReply={lastTurnIsIntakeQuestion ? lastReply : null}
                  aiReaction={aiReaction}
                  lastCaptured={lastTurnIsIntakeQuestion ? lastCaptured : undefined}
                  archivedTurns={archivedIntakeTurns}
                  thinking={(intakeMode || lastTurnIsIntakeQuestion) ? thinking : false}
                  progress={turnProgress}
                  documentRequired={documentRequired}
                  extracting={uploading}
                  uploadFeedback={uploadFeedback}
                  documentNotice={documentNotice}
                  historyOnly={!intakeMode && !lastTurnIsIntakeQuestion}
                  busy={busy}
                  onAnswer={handleChatAnswer}
                  onContentChange={onContentChange}
                />
                {documentRequired && (
                  <section className="mandatory-document-upload" ref={requiredUploadRef} aria-label="Required solution documents">
                    <DocumentPanel documents={[]} solutionOverview onFiles={onFiles} />
                  </section>
                )}
                {!intakeMode && (
                  <TeamChat
                    onPickQuestion={(questionId) => { setFocusQuestionId(questionId); setFormOpen(true); }}
                    thinAcknowledged={thinAcknowledged}
                    onAcknowledgeThin={onAcknowledgeThin}
                    assistantAvatar={identity.assistantAvatar}
                    busy={busy}
                    state={state}
                    question={q}
                    busyQuestionId={pendingQuestionId}
                    lastMessage={lastTurnIsTeamQuestion ? lastMessage : null}
                    lastReply={lastTurnIsTeamQuestion ? lastReply : null}
                    aiReaction={aiReaction}
                    lastCaptured={lastTurnIsTeamQuestion ? lastCaptured : undefined}
                    lastQuestion={lastTurnIsTeamQuestion ? lastQuestion : null}
                    archivedTurns={archivedTeamTurns}
                    thinking={thinking}
                    progress={turnProgress}
                    blockGroup={null}
                    blockSize={0}
                    includeIntakeHistory={false}
                    onContentChange={onContentChange}
                    onAnswer={handleChatAnswer}
                    lastDraft={lastTurnIsTeamQuestion ? lastDraft : null}
                    onSendDraft={onSendDraft}
                  />
                )}
                {state.phase === "DISPATCHED" && submittedContent}
              </>
          </div>
        </section>


        {!documentRequired && !reviewOpen && <footer className="team-composer-area">
          <div className="tchat-composer unified-chat-composer">
            {state.phase !== "DISPATCHED" && (
              <QuickActions
                disabled={busy}
                onSend={handleFreeText}
                // Skip exists only once routing has settled. Before that, every
                // question on screen is deciding which governance teams get
                // engaged, and skipping one drops a team from the review
                // silently — so the chip is not offered rather than offered
                // and refused.
                //
                // `Boolean(q)` because "this one" has to BE something. SEAL
                // was in this condition and SEAL is precisely the phase where
                // every question is answered and `currentQuestion` is null, so
                // the chip sat above the composer on the review screen
                // offering to skip nothing at all.
                canSkip={Boolean(q) && (state.phase === "TEAM_QUESTIONS" || state.phase === "SEAL")}
              />
            )}
            <FreeTextDock
              busy={busy || clarificationAnswer.isPending}
              disabled={busy || clarificationAnswer.isPending}
              onSend={handleConversationSend}
              onFiles={state.phase === "DISPATCHED" ? undefined : onFiles}
              placeholder={`Message ${GOVERNANCE_ASSISTANT_LABEL}…`}
            />
          </div>
        </footer>}
      </main>
    </div>
  );
}
