import { useEffect, useState } from "react";
import type { AgentState, SubmissionStatus, TeamStatus } from "@/shared/api/types";
import { useSubmissionScores } from "@/shared/api/queries";
import { ScoreDials } from "@/features/intake/interview/ScoreDials";
import { IconAlert, IconArrowLeft, IconArrowRight } from "@/shared/ui/icons";
import { ErrorBanner } from "@/shared/ui/Feedback";
import { formatDateTime, formatSla, plural, relevanceTier } from "@/shared/lib/format";
import { display } from "@/shared/lib/questionText";
import { hubIssuedDefault } from "@/shared/lib/questionVisibility";
import type { RequestSla } from "@/features/review/api";
import { ReviewMeetingNotice } from "@/features/intake/workspace/ReviewMeetingNotice";
import {
  canonicalTeamCopy,
  primaryLineOfBusinessLabel,
  requestTypeLabel,
  SUBMITTER_CLARIFICATION_SLA_DAYS,
  SUBMIT_REQUEST_LABEL,
  submitterTeamStateLabel,
  TEAM_ROLE_LABEL,
} from "@/shared/lib/uiLanguage";

interface FinalReviewPanelProps {
  sessionId: string;
  state: AgentState;
  submitted?: boolean;
  status?: SubmissionStatus;
  submitting: boolean;
  withdrawing?: boolean;
  errorMessage: string | null;
  onBack: () => void;
  onSubmit: () => void;
  onWithdraw?: () => void;
  onClarification?: () => void;
  /** Shared with the in-chat checkpoint — see Workspace. The same answers are
   *  raised in both places, so agreeing once has to settle both. */
  thinAcknowledged?: boolean;
  onAcknowledgeThin?: () => void;
}

function teamSla(
  team: TeamStatus | undefined,
  configuredHours: number,
  engagement?: string,
): string {
  // Informed teams are notified; they make no decision and hold no clock, so
  // there is nothing for them to be late for. Checked BEFORE the live row,
  // because before submission there is no live row to read `applies` from.
  if (engagement === "informed") return "No decision SLA";
  if (!team) return `${formatSla(configuredHours)} · starts on submission`;
  if (team.clockState === "off" || !team.sla?.applies) return "No decision SLA";
  const allowance = `${formatSla(team.slaHours)} SLA`;
  if (team.clockState === "paused") return `${allowance} · paused`;
  if (team.clockState === "stopped") return `${allowance} · stopped`;
  if (team.sla.remainingDays === null) return allowance;
  if (team.sla.remainingDays < 0) return `${allowance} · overdue by ${Math.abs(team.sla.remainingDays).toFixed(1)} days`;
  return `${allowance} · ${team.sla.remainingDays.toFixed(1)} days left`;
}

function requestSla(sla: RequestSla | null | undefined, submitted: boolean): string {
  if (!submitted) return "Starts on submission";
  if (!sla) return "Starting";
  const due = sla.dueAt ? ` · due ${formatDateTime(sla.dueAt)}` : "";
  if (sla.status === "complete") return `Complete${due}`;
  if (sla.status === "not_applicable") return "No request SLA";
  if (sla.isPaused) return `Paused${due}`;
  if (sla.remainingDays === null) return `Pending${due}`;
  if (sla.remainingDays < 0) return `Overdue by ${Math.abs(sla.remainingDays).toFixed(1)} business days${due}`;
  return `${sla.remainingDays.toFixed(1)} business days remaining${due}`;
}

/**
 * The completed-question checkpoint is a screen, not another chat message.
 * It mirrors the client review-and-confirm composition while every score,
 * team, role and routing reason remains sourced from the live session.
 */
export function FinalReviewPanel({
  sessionId,
  state,
  submitted = false,
  status,
  submitting,
  withdrawing = false,
  errorMessage,
  onBack,
  onSubmit,
  onWithdraw,
  onClarification,
  thinAcknowledged = false,
  onAcknowledgeThin,
}: FinalReviewPanelProps) {
  const [confirmingWithdraw, setConfirmingWithdraw] = useState(false);
  const teams = state.routing.triggered;
  const scores = useSubmissionScores(sessionId, true);
  const quality = scores.data?.quality;
  const risk = scores.data?.risk;
  const qualityBlocked = Boolean(quality && !quality.accepted);
  const scoreUnavailable = scores.isError || (!scores.isLoading && (!quality || !risk));
  const requestType = requestTypeLabel(state.answers);
  const requestTypeArticle = /^[aeiou]/i.test(requestType) ? "an" : "a";
  const liveTeamById = new Map((status?.teams ?? []).map((team) => [team.teamId, team]));
  const clarificationTeams = (status?.teams ?? []).filter((team) => team.status === "clarification_requested");
  // A review team is waiting on the submitter, so this screen is about the
  // clarification rather than the submission.
  const clarifying = clarificationTeams.length > 0;
  // The submitter's own window, not the request's. Sourced from the shared
  // constant because the status API does not publish a submitter due date yet
  // — swap to the live field the moment it does.
  const submitterSlaLabel = `${SUBMITTER_CLARIFICATION_SLA_DAYS} days to respond`;
  const requestState = clarificationTeams.length > 0
    ? "Waiting on me"
    : status?.overallStatus === "discarded"
      ? "Withdrawn"
      : status?.overallStatus === "decided"
        ? status.teams.some((team) => team.status === "rejected") ? "Closed incomplete" : "Closed complete"
        : submitted ? "In progress" : "Ready to submit";
  const withdrawn = status?.overallStatus === "discarded";
  const thinAnswers = state.answers.filter(
    (answer) =>
      answer.relevanceScore !== null &&
      answer.relevanceScore !== undefined &&
      relevanceTier(answer.relevanceScore) === "low" &&
      // A hub-issued value (the GOV Number, assigned by the hub rather than
      // the submitter) is never shown as a question in the first place, so
      // asking someone to take a second look at one gives them a job they
      // cannot do — the value is not theirs to change.
      hubIssuedDefault(answer) === null,
  );
  // The Quality of Submission block below is a hard stop: below its
  // threshold, submit stays disabled and there is no "anyway". This is the
  // softer case underneath it — a submission that clears that bar but still
  // carries individual low-scoring answers.
  //
  // `thinAcknowledged` comes from Workspace and is shared with the in-chat
  // checkpoint, so a submitter who already worked through them there is not
  // stopped and asked the identical question a second time here.
  const needsSignOff = !submitted && thinAnswers.length > 0 && !thinAcknowledged;

  useEffect(() => {
    if (!confirmingWithdraw) return;
    const timer = window.setTimeout(() => setConfirmingWithdraw(false), 3500);
    return () => window.clearTimeout(timer);
  }, [confirmingWithdraw]);

  function handleWithdraw() {
    if (!onWithdraw || withdrawn || withdrawing) return;
    if (!confirmingWithdraw) {
      setConfirmingWithdraw(true);
      return;
    }
    setConfirmingWithdraw(false);
    onWithdraw();
  }

  return (
    <div className="cv review-confirm-view">
      <div className="review-confirm-screen">
        <header className="review-confirm-heading">
          <div><span>GovHub / New request</span><h2>Review and confirm</h2></div>
          <small>{submitted ? "Submitted" : "Nothing is submitted yet"}</small>
        </header>

        {errorMessage && <ErrorBanner message={errorMessage} />}

        {/* When a review team is waiting on an answer this screen is no longer
            about submitting — it is about the clarification — so it says so,
            and it reports the clock the submitter is actually against. */}
        <section
          className="review-package-summary"
          aria-label={clarifying ? "What you are clarifying" : "What you are submitting"}
        >
          <span>{clarifying ? "What you are clarifying" : "What you are submitting"}</span>
          {/* The model-written one-liner names the vendor and what is changing;
              it is generated server-side alongside the scores
              (app/services/scoring_service.py). The generic sentence stays as
              the fallback for as long as the scores are still calculating. */}
          <b>{scores.data?.summary?.trim() || `You are submitting ${requestTypeArticle} ${requestType} request.`}</b>
        </section>

        <div className="submitted-status-summary review-status-summary">
          <div><span>Request status</span><b>{requestState}</b></div>
          <div><span>Gov ID</span><b>{status?.ticketId ?? state.ticketId ?? "Pending"}</b></div>
          {clarifying ? (
            <div><span>Your SLA</span><b>{submitterSlaLabel}</b></div>
          ) : (
            <div><span>Request Type Level SLA</span><b>{requestSla(status?.requestSla, submitted)}</b></div>
          )}
        </div>

        {clarificationTeams.length > 0 && (
          <section className="status-clarification-alert review-clarification-alert" role="alert">
            <IconAlert size={15} />
            <div>
              <b>Waiting on me</b>
              <span>{clarificationTeams.map((team) => team.teamName).join(", ")} {plural(clarificationTeams.length, "needs", "need")} your answer. You have {SUBMITTER_CLARIFICATION_SLA_DAYS} days to respond, and the review SLA clocks keep running while you do.</span>
            </div>
            {onClarification && <button type="button" onClick={onClarification}>Answer now</button>}
          </section>
        )}

        <ReviewMeetingNotice submissionId={status?.submissionId ?? null} meeting={status?.meeting ?? null} />

        <div className="review-score-and-lead">
          {quality && risk ? (
            <ScoreDials quality={quality} risk={risk} compact tooltipPlacement="bottom-end" />
          ) : (
            <section className="review-scores-loading" aria-live="polite">
              <span>Submission scores</span>
              <b>{scores.isLoading ? "Calculating quality and risk…" : "Scores unavailable"}</b>
            </section>
          )}
          <section className="review-overview-card review-tfl-card">
            <span>Task Force Lead</span>
            {status?.assignedLead ? (
              <>
                <b>{status.assignedLead.leadName}</b>
                <p>{status.assignedLead.groupName}</p>
                <small>Assigned {formatDateTime(status.assignedLead.assignedAt)}.</small>
              </>
            ) : (
              <>
                <b>Pending assignment</b>
                <p>Primary LOB/BU from this request: {primaryLineOfBusinessLabel(state.answers)}.</p>
                <small>
                  {submitted
                    ? "The assignment will appear once the Task Force Lead engine has processed this request."
                    : "A Task Force Lead is assigned automatically when this request is submitted."}
                </small>
              </>
            )}
          </section>
        </div>

        <section className="review-activated-teams" aria-label="Teams activated">
          <header>
            <b>Teams activated ({teams.length})</b>
            <span>{submitted ? "Live review status and SLA" : "Sent together when you submit"}</span>
          </header>
          <div className="review-team-table" role="table">
            <div className="review-team-table-head" role="row">
              <span>Team</span><span>Role</span><span>Status</span><span>SLA</span>
            </div>
            {teams.map((team) => {
              const reasons = team.sourceTexts.filter(Boolean).map(canonicalTeamCopy);
              const reason = reasons.join(" · ") || "Activated by the answers in this request.";
              const liveTeam = liveTeamById.get(team.teamId);
              return (
                <div className={`review-team-row${liveTeam?.status === "clarification_requested" ? " needs-input" : ""}`} role="row" key={team.teamId} title={reason}>
                  <b>{team.teamName}</b>
                  <span className={`review-team-role ${team.engagement}`}>{TEAM_ROLE_LABEL[team.engagement]}</span>
                  <span>{liveTeam ? submitterTeamStateLabel(liveTeam.status) : submitted ? "Status pending" : "Ready to submit"}</span>
                  <span>{teamSla(liveTeam, team.slaHours, team.engagement)}</span>
                </div>
              );
            })}
          </div>
        </section>

        {qualityBlocked && (
          <section className="quality-blocker" role="alert" aria-label="Quality of Submission below threshold">
            <div>
              <b>Quality of Submission {Math.round(quality!.score)} of 100 is below the accept threshold of {quality!.threshold}.</b>
              <span>Fix the items below before submitting.</span>
            </div>
            <ul>{quality!.failingItems.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>
        )}

        {scoreUnavailable && (
          <section className="quality-blocker" role="alert" aria-label="Submission scores unavailable">
            <div><b>Quality of Submission and Risk could not be checked.</b><span>Submission stays blocked until both scores are available.</span></div>
          </section>
        )}

        {/* Not a second quality-blocker: this clears whenever the submitter
            says go, it never disables Back, and it only ever appears once
            per visit to this screen. It exists because the quality score
            above is an aggregate — a request can clear that bar with one or
            two genuinely thin answers still sitting in it, and today those
            went out with no one having looked at them a second time. */}
        {needsSignOff && (
          <section className="relevance-signoff" role="alert" aria-label="Answers that may need another look">
            <IconAlert size={15} />
            <div>
              <b>{thinAnswers.length} {plural(thinAnswers.length, "answer looks", "answers look")} thin.</b>
              <span>
                Based on what your documents actually say, {thinAnswers.length === 1 ? "this one is" : "these are"} worth
                a second look before this goes to review. You can still submit as-is.
              </span>
              <ul>
                {/* `display()`, not the raw cell: these are workbook rows,
                    and several carry pipe-separated sub-prompts and section
                    codes that run to several lines each. The verbatim text
                    is still what's sealed and what the ledger shows. */}
                {thinAnswers.slice(0, 5).map((answer) => (
                  <li key={answer.questionId} title={answer.text}>{display(answer.text)}</li>
                ))}
                {thinAnswers.length > 5 && <li>and {thinAnswers.length - 5} more</li>}
              </ul>
            </div>
            <div className="relevance-signoff-actions">
              <button type="button" className="relevance-signoff-back" disabled={submitting} onClick={onBack}>
                Let me fix them
              </button>
              <button
                type="button"
                className="relevance-signoff-proceed"
                disabled={submitting}
                onClick={() => {
                  onAcknowledgeThin?.();
                  onSubmit();
                }}
              >
                Submit anyway
              </button>
            </div>
          </section>
        )}

        <footer className="review-confirm-actions">
          <button className="review-back" type="button" onClick={onBack}><IconArrowLeft size={13} />Back</button>
          {submitted ? (
            <button className={`review-withdraw${confirmingWithdraw ? " confirming" : ""}`} type="button" disabled={withdrawn || withdrawing || !onWithdraw} onClick={handleWithdraw}>
              {withdrawn ? "Request withdrawn" : withdrawing ? "Withdrawing…" : confirmingWithdraw ? "Confirm withdrawal" : "Withdraw request"}
            </button>
          ) : (
            <button className="review-submit" type="button" disabled={submitting || teams.length === 0 || scores.isLoading || scoreUnavailable || qualityBlocked || needsSignOff} onClick={onSubmit}>
              {submitting ? "Submitting…" : scores.isLoading ? "Checking scores…" : needsSignOff ? "Review answers above" : SUBMIT_REQUEST_LABEL}
              <IconArrowRight size={13} />
            </button>
          )}
        </footer>
      </div>
    </div>
  );
}
