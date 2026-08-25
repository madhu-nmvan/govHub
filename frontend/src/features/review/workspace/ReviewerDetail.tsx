import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useSubmissionScores } from "@/shared/api/queries";
import type { SubmissionScores } from "@/shared/api/types";
import { AnswerCitation } from "@/features/intake/interview/AnswerCitation";
import { ScoreDials } from "@/features/intake/interview/ScoreDials";
import { IconArrowLeft, IconCheck, IconChevron, IconClock, IconFile, IconInbox, IconLock, IconPause, IconUsers, IconX } from "@/shared/ui/icons";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { cn, formatAnswerValue, formatDateTime, formatDuration, formatRelevancePct, relevanceColorVar, relevanceExplain } from "@/shared/lib/format";
import { useLiveElapsed } from "@/shared/lib/useLiveElapsed";
import { saveMinutesFile } from "@/shared/lib/meetingMinutes";
import { display } from "@/shared/lib/questionText";
import { getRegistryEntry } from "@/shared/lib/registry";
import { REVIEW_STATE_LABEL, TEAM_ROLE_LABEL } from "@/shared/lib/uiLanguage";
import { reviewerApi } from "@/features/review/api";
import type { PackageAnswer, QueueItem, ReviewMeeting, ReviewPackage, TeamPanel } from "@/features/review/api";
import { useAccounts, useClarify, useDecide, useRequestMeeting, useReviewPackage, useStartReview } from "@/features/review/hooks";
import { HOLD_REASONS, holdReasonLabel } from "@/features/review/reasonOptions";

type DetailTab = "overview" | "intake" | "team" | "evidence" | "clarifications" | "meeting" | "activity";
type DecisionDialog = "approve" | "reject" | "hold" | null;

const TABS: Array<{ key: DetailTab; label: string }> = [
  { key: "overview", label: "Overview" },
  { key: "intake", label: "Intake" },
  { key: "team", label: "Team questionnaires" },
  { key: "evidence", label: "Evidence" },
  { key: "clarifications", label: "Clarifications" },
  { key: "meeting", label: "Live review" },
  { key: "activity", label: "Activity" },
];

const REQUEST_SLA_DAYS_BY_COMPLEXITY = {
  LOW: 30,
  MEDIUM: 60,
  HIGH: 90,
} as const;

type RequestComplexity = keyof typeof REQUEST_SLA_DAYS_BY_COMPLEXITY;

function requestComplexity(value?: string | null): RequestComplexity {
  const tier = value?.trim().toUpperCase();
  if (tier === "LOW" || tier === "HIGH") return tier;
  return "MEDIUM";
}

function teamStateTone(team: TeamPanel): string {
  if (team.state === "decided") return team.decision === "rejected" ? "rejected" : "approved";
  if (team.state === "waiting_on_submitter" || team.state === "on_hold_tfl") return "waiting";
  if (team.state === "in_progress") return "progress";
  return "not-started";
}

function answerSourceLabel(source: string): "Typed" | "Autofilled" {
  return ["typed", "not_applicable", "not_available", "skipped_by_user"].includes(source) ? "Typed" : "Autofilled";
}

function AnswerCard({ answer }: { answer: PackageAnswer }) {
  return (
    <article className="rw-answer-card">
      <div className="rw-answer-heading">
        <h3>{display(answer.text)}</h3>
        <span className="rw-source">{answerSourceLabel(answer.source)}</span>
      </div>
      <p>{formatAnswerValue(answer.value)}</p>
      {(answer.relevanceScore !== null || answer.provenance) && (
        <div className="rw-answer-meta">
          {answer.relevanceScore !== null && (
            <span
              style={{ color: relevanceColorVar(answer.relevanceScore) }}
              title={relevanceExplain(answer.relevanceScore)}
            >
              Relevance score {formatRelevancePct(answer.relevanceScore)}
            </span>
          )}
          {answer.provenance && <AnswerCitation provenance={answer.provenance} />}
        </div>
      )}
    </article>
  );
}

function OtherTeamsList({ teams }: { teams: TeamPanel[] }) {
  if (teams.length === 0) {
    return <div className="rw-empty"><b>Nothing with the teams right now</b><span>This request is assigned only to your team.</span></div>;
  }

  return (
    <div className="rw-other-team-list">
      {teams.map((team) => (
        <details className="rw-other-team-card" key={team.teamId}>
          <summary>
            <span className="rw-other-team-avatar">{team.teamName.split(/\s+/).slice(0, 2).map((word) => word[0]).join("")}</span>
            <span className="rw-other-team-copy">
              <b>{team.teamName}</b>
              <small>{TEAM_ROLE_LABEL[team.engagement]} · {team.questions.length} {team.questions.length === 1 ? "question" : "questions"}</small>
            </span>
            <span className={cn("rw-team-status", teamStateTone(team))}>{team.state === "decided" ? `Decided (${team.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[team.state]}</span>
            <IconChevron className="rw-other-team-chevron" size={13} />
          </summary>
          <div className="rw-other-team-body">
            {team.decision && (
              <div className={cn("rw-team-verdict", team.decision)}>
                {team.decision === "approved" ? <IconCheck size={13} /> : <IconX size={13} />}
                <span><b>{team.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)"}</b>{team.decisionReasonLabel && <small>{team.decisionReasonLabel}</small>}{team.decisionNote && <em>{team.decisionNote}</em>}</span>
              </div>
            )}
            <div className="rw-answer-list">
              {team.questions.length > 0
                ? team.questions.map((answer) => <AnswerCard key={answer.questionId} answer={answer} />)
                : <div className="rw-empty compact"><b>No additional questions</b><span>This team reviews the shared intake and evidence only.</span></div>}
            </div>
          </div>
        </details>
      ))}
    </div>
  );
}

function ReviewerScores({ scores, loading, available }: { scores?: SubmissionScores; loading: boolean; available: boolean }) {
  if (scores) return <ScoreDials quality={scores.quality} risk={scores.risk} compact tooltipPlacement="bottom-end" />;

  return (
    <section className="rw-score-unavailable" aria-label="Submission scores">
      <div><span>Quality of Submission score</span><strong>{loading ? "Loading…" : "Unavailable"}</strong></div>
      <div><span>Request risk score</span><strong>{loading ? "Loading…" : "Unavailable"}</strong></div>
      {!loading && <p>{available ? "The scoring service could not calculate this request. Refresh and try again." : "The scores could not be linked to this request. Refresh and try again."}</p>}
    </section>
  );
}

function OverviewTab({
  pkg,
  item,
  scores,
  scoresLoading,
  scoreSessionAvailable,
  onStart,
  starting,
}: {
  pkg: ReviewPackage;
  item?: QueueItem;
  scores?: SubmissionScores;
  scoresLoading: boolean;
  scoreSessionAvailable: boolean;
  onStart: () => void;
  starting: boolean;
}) {
  const mine = pkg.myTeam;
  // Prefer the queue's own value; fall back to the intake answer so the lane
  // still shows on a package opened directly, without the queue row loaded.
  // A reviewer triaging a list needs to know WHICH KIND of request this is
  // before anything else on the page means much.
  const requestTypeAnswer = pkg.answers.find((answer) => answer.questionId === "request_type");
  const requestType = item?.requestType
    ?? (typeof requestTypeAnswer?.value === "string" ? requestTypeAnswer.value : null);
  const approvers = pkg.teams.filter((team) => team.clockApplies);
  const decided = approvers.filter((team) => team.state === "decided").length;

  return (
    <div className="rw-tab-content rw-overview">
      {mine?.state === "not_started" && (
        <section className="rw-start-card">
          <span><IconClock size={16} /></span>
          <div><b>Nobody on your team has picked this up.</b><p>Viewing does not change its state. Start review deliberately records that you took ownership.</p></div>
          <button type="button" className="rw-start-review" disabled={starting} onClick={onStart}>{starting ? "Starting…" : "Start review"}</button>
        </section>
      )}

      {mine?.state === "waiting_on_submitter" && (
        <section className="rw-wait-card"><IconLock size={16} /><div><b>Waiting on the submitter</b><p>Your team clock keeps running and the due date does not move — the time is recorded against them, not against you.</p></div></section>
      )}

      <section className="rw-overview-hero">
        <div>
          <span className="rw-eyebrow">Request summary</span>
          <h2>{item?.label ?? "Governance request"}</h2>
          <small>{requestType ? `Request type: ${requestType} · ` : ""}{pkg.answers.length} intake answers · {pkg.documents.length} attached documents · {pkg.teams.length} teams activated</small>
        </div>
        <div className="rw-readiness">
          <span>Review progress</span>
          <strong>{decided} / {approvers.length}</strong>
          <small>decision teams finished</small>
        </div>
      </section>

      <ReviewerScores scores={scores} loading={scoresLoading} available={scoreSessionAvailable} />

      <div className="rw-overview-grid">
        <section className="rw-summary-card">
          <div className="rw-card-heading compact"><div><span className="rw-eyebrow">Your assignment</span><h2>{mine?.teamName ?? "Not assigned"}</h2></div></div>
          {mine ? (
            <div className="rw-summary-list">
              <span><small>Role</small><b>{TEAM_ROLE_LABEL[mine.engagement]}</b></span>
              <span><small>Status</small><b>{mine.state === "decided" ? `Decided (${mine.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[mine.state]}</b></span>
              <span><small>Questions</small><b>{mine.questions.length}</b></span>
              {/* The team's own SLA, not the request's. A reviewer opening this
                  card asks "how long do I have?" — the request-level clock in
                  the header answers a different question. Informed teams hold
                  no clock, so they get told that rather than a number. */}
              <span><small>Team SLA</small><b>{mine.sla.applies ? `${mine.sla.slaDays} business days` : "No team clock"}</b></span>
            </div>
          ) : <p className="rw-muted">Your team is not activated on this request. The package is read-only.</p>}
        </section>

        <section className="rw-summary-card">
          <div className="rw-card-heading compact"><div><span className="rw-eyebrow">Request</span><h2>Request record</h2></div></div>
          <div className="rw-summary-list">
            <span><small>Ticket</small><b>{pkg.ticketId}</b></span>
            <span><small>Submitted by</small><b>{pkg.submittedBy}</b></span>
            <span><small>Submitted</small><b>{formatDateTime(pkg.dispatchedAt)}</b></span>
            <span><small>Request type</small><b>{item?.requestType ?? "Governance request"}</b></span>
          </div>
        </section>
      </div>

      <section className="rw-routing-card">
        <div className="rw-card-heading compact"><div><span className="rw-eyebrow">Parallel review</span><h2>Teams activated</h2><p>Every activated team is visible; only your team is actionable.</p></div></div>
        <div className="rw-route-table">
          <div className="rw-route-head"><span>Team</span><span>Role</span><span>Status</span><span>SLA</span></div>
          {pkg.teams.map((team) => (
            <div className={cn("rw-route-row", team.isMine && "mine")} key={team.teamId}>
              <span><b>{team.teamName}</b>{team.isMine && <small>Your team</small>}</span>
              <span>{TEAM_ROLE_LABEL[team.engagement]}</span>
              <span className={cn("rw-team-status", teamStateTone(team))}>{team.state === "decided" ? `Decided (${team.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[team.state]}</span>
              <span>{team.clockApplies ? (team.sla.remainingDays === null ? "Team due date pending" : team.sla.remainingDays < 0 ? `Overdue by ${Math.abs(team.sla.remainingDays).toFixed(1)} business days` : `Due in ${team.sla.remainingDays.toFixed(1)} business days`) : "No team clock"}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function ActivityTab({ pkg }: { pkg: ReviewPackage }) {
  const events = useMemo(() => {
    const rows: Array<{ id: string; title: string; detail: string; at: string; tone: string }> = [
      { id: "dispatch", title: "Request submitted", detail: `${pkg.teams.length} teams activated`, at: pkg.dispatchedAt, tone: "progress" },
    ];
    pkg.clarifications.forEach((clarification) => {
      rows.push({ id: `clar-${clarification.clarificationId}`, title: "Clarification requested", detail: clarification.question, at: clarification.createdAt, tone: "waiting" });
      if (clarification.answeredAt) rows.push({ id: `answer-${clarification.clarificationId}`, title: "Submitter response received", detail: formatAnswerValue(clarification.answer), at: clarification.answeredAt, tone: "progress" });
    });
    pkg.teams.forEach((team) => {
      if (team.decidedAt) rows.push({ id: `decision-${team.teamId}`, title: `${team.teamName} ${team.decision === "approved" ? "approved" : "rejected"} its review`, detail: team.decisionReasonLabel ?? team.decisionNote ?? "Team decision recorded", at: team.decidedAt, tone: team.decision === "approved" ? "approved" : "rejected" });
    });
    return rows.sort((a, b) => b.at.localeCompare(a.at));
  }, [pkg]);

  return (
    <div className="rw-tab-content">
      <div className="rw-tab-intro"><h2 className="rw-section-title">Recent activity</h2></div>
      <div className="rw-timeline">
        {events.map((event) => (
          <article key={event.id}>
            <span className={cn("rw-timeline-icon", event.tone)}>{event.tone === "approved" ? <IconCheck size={12} /> : event.tone === "rejected" ? <IconX size={12} /> : event.tone === "waiting" ? <IconInbox size={12} /> : <IconClock size={12} />}</span>
            <div><b>{event.title}</b><p>{event.detail}</p></div>
            <time>{formatDateTime(event.at)}</time>
          </article>
        ))}
      </div>
    </div>
  );
}

function ClarificationsTab({ pkg }: { pkg: ReviewPackage }) {
  return (
    <div className="rw-tab-content rw-clarification-tab">
      <div className="rw-tab-intro"><h2 className="rw-section-title">Clarifications</h2></div>
      <div className="rw-clarification-list">
        {pkg.clarifications.length === 0 ? (
          <div className="rw-empty compact">
            <b>No clarifications sent</b>
            <span>Use Send clarification below when one missing fact prevents a decision.</span>
          </div>
        ) : pkg.clarifications.map((clarification) => (
          <article key={clarification.clarificationId}>
            <header>
              <span>{clarification.askedByName}{clarification.askedByTeam ? ` · ${clarification.askedByTeam}` : ""} · to {clarification.target === "tfl" ? "Task Force Lead" : "submitter"}</span>
              <time>{formatDateTime(clarification.createdAt)}</time>
            </header>
            <p>{clarification.question}</p>
            {clarification.status === "answered" ? (
              <div className="rw-clarification-response">
                <span><IconCheck size={11} /> Response received {formatDateTime(clarification.answeredAt)}</span>
                <p>{formatAnswerValue(clarification.answer)}</p>
              </div>
            ) : (
              <div className="rw-clarification-waiting"><IconClock size={11} /> Waiting for a response · team clock still running</div>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}

/**
 * The live review meeting, from a reviewing team's side.
 *
 * A team can ASK for one and say why; it cannot set the date. That is the
 * Task Force Lead's call and it stays theirs — they are the only person who
 * can see what else is competing for the same hour. What the team gets back
 * is the date, who else is attending, and the minutes.
 *
 * Once a meeting exists the ask closes: one request, one meeting, and a
 * second team wanting the same conversation is already in the room.
 */
function MeetingTab({
  meeting,
  canAsk,
  asking,
  askError,
  onAsk,
  onDownload,
  downloading,
}: {
  meeting: ReviewMeeting | null;
  canAsk: boolean;
  asking: boolean;
  askError: string | null;
  onAsk: (reason: string) => void;
  onDownload: () => void;
  downloading: boolean;
}) {
  const [reason, setReason] = useState("");
  const awaitingSchedule = Boolean(meeting) && (meeting!.status === "requested" || !meeting!.scheduledAt);
  const minuted = Boolean(meeting?.outcomeSummary || meeting?.attachmentName);

  return (
    <div className="rw-tab-content rw-meeting-tab">
      <div className="rw-tab-intro">
        <h2 className="rw-section-title">Live review</h2>
      </div>

      {!meeting ? (
        <div className="rw-meeting-ask-form">
          <p>
            When a request cannot be settled in writing, ask the Task Force Lead to convene a live review.
            They set the date and invite every activated team. Your clock keeps running either way — asking
            for a meeting does not stop it.
          </p>
          <label>
            <span>Why does this need a live review?</span>
            <textarea
              rows={4}
              value={reason}
              disabled={!canAsk || asking}
              placeholder="Name the specific disagreement or unknown that a conversation would resolve."
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          {askError && <ErrorBanner message={askError} />}
          <div className="rw-meeting-ask-actions">
            {!canAsk && <small>Only a team with a decision to make on this request can ask for one.</small>}
            <button type="button" disabled={!canAsk || asking || !reason.trim()} onClick={() => onAsk(reason.trim())}>
              <IconUsers size={13} /> {asking ? "Sending…" : "Ask for a live review"}
            </button>
          </div>
        </div>
      ) : (
        <article className={cn("rw-meeting-card", awaitingSchedule && "awaiting", minuted && "minuted")}>
          <header>
            <div>
              <b>{meeting.type || "Governance review meeting"}</b>
              <small>{awaitingSchedule ? "Waiting on the Task Force Lead to set a date" : formatDateTime(meeting.scheduledAt)}</small>
            </div>
            <span>{awaitingSchedule ? "Requested" : minuted ? "Minutes recorded" : "Scheduled"}</span>
          </header>

          {meeting.requestReason && (
            <blockquote>
              <p>{meeting.requestReason}</p>
              <cite>{meeting.requestedBy || "A governance team"} · asked {formatDateTime(meeting.requestedAt)}</cite>
            </blockquote>
          )}

          <dl>
            <div><dt>Attending</dt><dd>{meeting.attendeeTeams.join(", ") || "Every activated team"}</dd></div>
            {meeting.minutesRecordedAt && <div><dt>Minuted</dt><dd>{formatDateTime(meeting.minutesRecordedAt)}</dd></div>}
          </dl>

          {minuted && (
            <section className="rw-meeting-minutes">
              <span>Minutes</span>
              {meeting.outcomeSummary && <p>{meeting.outcomeSummary}</p>}
              {meeting.attachmentName && (
                <button
                  type="button"
                  onClick={onDownload}
                  disabled={!meeting.attachmentAvailable || downloading}
                  title={meeting.attachmentAvailable ? "Download the attached minutes" : "This record names a file that was never stored."}
                >
                  <IconFile size={13} /> {meeting.attachmentName}{downloading ? " · opening…" : ""}
                </button>
              )}
            </section>
          )}
        </article>
      )}
    </div>
  );
}

function CombinedSlaPill({ pkg, mine, complexity }: { pkg: ReviewPackage; mine?: TeamPanel | null; complexity: RequestComplexity }) {
  const [open, setOpen] = useState(false);
  const requestSla = pkg.requestSla;
  const teamSla = mine?.clockApplies ? mine.sla : null;
  const requestSlaDays = REQUEST_SLA_DAYS_BY_COMPLEXITY[complexity];
  // Before the `return null` below — a hook may not sit after a conditional
  // return. Ticks only while the clock is actually accruing (see the hook).
  const liveTeamElapsed = useLiveElapsed(teamSla?.elapsedSeconds, teamSla?.accruing);
  const events = useMemo(() => {
    const teamNames = new Map(pkg.teams.map((team) => [team.teamId, team.teamName]));
    const rows: Array<{ id: string; label: string; at: string }> = [
      { id: "started", label: "All team clocks started", at: pkg.dispatchedAt },
    ];
    pkg.clarifications.forEach((clarification) => {
      const names = clarification.dedupedTeams.map((id) => teamNames.get(id) ?? id).join(", ");
      // "Handed to", not "paused": the clock keeps running through a
      // clarification. What changes is who is holding the request.
      rows.push({
        id: `pause-${clarification.clarificationId}`,
        label: `${names || "Team"} handed the request to the ${clarification.target === "tfl" ? "Task Force Lead" : "submitter"}`,
        at: clarification.createdAt,
      });
      if (clarification.answeredAt) {
        rows.push({
          id: `resume-${clarification.clarificationId}`,
          label: `${names || "Team"} got the request back`,
          at: clarification.answeredAt,
        });
      }
    });
    pkg.teams.forEach((team) => {
      if (team.decidedAt) rows.push({ id: `stop-${team.teamId}`, label: `${team.teamName} clock stopped`, at: team.decidedAt });
    });
    return rows.sort((a, b) => b.at.localeCompare(a.at)).slice(0, 6);
  }, [pkg]);

  if (!requestSla && !teamSla) return null;
  const requestValue = `${requestSlaDays} business days left`;
  // One phrasing for every clock on every screen: "N business days left".
  // The pill used to say "15.0d left" beside a request clock reading "90
  // business days", so the two numbers looked like different units.
  const teamValue = !teamSla
    ? null
    : teamSla.isPaused
      ? "Paused"
      : teamSla.remainingDays === null
        ? "Pending"
        : teamSla.remainingDays < 0
          ? `${Math.abs(teamSla.remainingDays).toFixed(1)} business days overdue`
          : `${teamSla.remainingDays.toFixed(1)} business days left`;
  const status = requestSla?.status ?? teamSla?.status ?? "ok";

  return (
    <div
      className={cn("rw-request-sla", status, open && "open")}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        className="rw-sla-trigger"
        type="button"
        aria-expanded={open}
        aria-label={`Request SLA ${requestValue}${teamValue ? `; team SLA ${teamValue}` : ""}. Show request clock.`}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="rw-sla-value"><small><IconClock size={11} /> Request SLA</small><b>{requestValue}</b></span>
        {teamValue && <span className="rw-sla-value"><small>Team SLA</small><b>{teamValue}</b></span>}
        <IconChevron className="rw-sla-chevron" size={12} />
      </button>
      {open && (
        <div className="rw-request-sla-popover" role="region" aria-label="Request clock details">
          <header><b>Request clock</b><span>{complexity[0]}{complexity.slice(1).toLowerCase()} complexity · {requestSlaDays} business days</span></header>
          {teamSla && <p className="rw-team-clock-summary"><b>Your team:</b> {formatDuration(liveTeamElapsed)} of {teamSla.slaDays} SLA days used{teamSla.dueAt ? ` · due ${formatDateTime(teamSla.dueAt)}` : ""}.</p>}
          <div>
            {events.map((event) => <span key={event.id}><i /><b>{event.label}</b><time>{formatDateTime(event.at)}</time></span>)}
          </div>
        </div>
      )}
    </div>
  );
}

export function ReviewerDetail({ submissionId, item }: { submissionId: string; item?: QueueItem }) {
  const navigate = useNavigate();
  const localSessionId = getRegistryEntry(submissionId)?.sessionId ?? "";
  const { data: pkg, isLoading, isError, error } = useReviewPackage(submissionId);
  const scoreSessionId = pkg?.sessionId ?? localSessionId;
  const scores = useSubmissionScores(scoreSessionId, Boolean(scoreSessionId));
  const { data: accounts } = useAccounts();
  const start = useStartReview(submissionId);
  const decide = useDecide(submissionId);
  const clarify = useClarify(submissionId);
  const requestMeeting = useRequestMeeting(submissionId);
  const [minutesBusy, setMinutesBusy] = useState(false);
  const [tab, setTab] = useState<DetailTab>("overview");
  const [dialog, setDialog] = useState<DecisionDialog>(null);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [clarificationDialog, setClarificationDialog] = useState(false);
  const [clarificationQuestion, setClarificationQuestion] = useState("");
  const [clarificationTarget, setClarificationTarget] = useState<"submitter" | "tfl">("submitter");

  if (isLoading) return <div className="rw-detail-loading"><LoadingBlock label="Loading the request package…" /></div>;
  if (isError || !pkg) return <div className="rw-detail-loading"><ErrorBanner message={(error as Error)?.message ?? "Could not load this request."} /></div>;

  const mine = pkg.myTeam;
  const otherTeams = pkg.teams.filter((team) => !team.isMine);
  // YOUR team first, then everyone else. The tab used to render `otherTeams`,
  // so the one questionnaire a reviewer is actually accountable for was the
  // only one they could not open: the assignment card said "Questions 5" and
  // no surface in the app listed those five.
  const questionnaireTeams = [...pkg.teams.filter((team) => team.isMine), ...otherTeams];
  const complexity = requestComplexity(item?.riskTier ?? mine?.riskTier ?? pkg.teams[0]?.riskTier);
  const busy = start.isPending || decide.isPending || clarify.isPending;
  const actionError = (start.error as Error | null)?.message ?? (decide.error as Error | null)?.message ?? (clarify.error as Error | null)?.message ?? null;

  const downloadMinutes = async () => {
    if (minutesBusy) return;
    setMinutesBusy(true);
    try {
      saveMinutesFile(await reviewerApi.minutesFile(submissionId));
    } finally {
      setMinutesBusy(false);
    }
  };
  const tabCount: Partial<Record<DetailTab, number>> = {
    intake: pkg.answers.length,
    team: questionnaireTeams.reduce((total, team) => total + team.questions.length, 0),
    evidence: pkg.documents.length,
    clarifications: pkg.clarifications.length,
    activity: 1 + pkg.clarifications.length + pkg.teams.filter((team) => team.decidedAt).length,
  };

  const closeDialog = () => {
    setDialog(null);
    setReason("");
    setNote("");
  };
  const submitDecision = () => {
    if (dialog === "approve") {
      decide.mutate({ decision: "approved" }, { onSuccess: closeDialog });
      return;
    }
    if (dialog === "reject" && reason) {
      decide.mutate({ decision: "rejected", reason, note: note.trim() || undefined }, { onSuccess: closeDialog });
      return;
    }
    if (dialog === "hold" && reason) {
      const holdNote = note.trim();
      const message = `Hold reason: ${holdReasonLabel(reason)}.${holdNote ? ` ${holdNote}` : ""}`;
      clarify.mutate({ questionText: message, target: "tfl" }, {
        onSuccess: () => {
          closeDialog();
          setTab("clarifications");
        },
      });
    }
  };
  const openClarification = () => {
    setClarificationDialog(true);
  };
  const sendCompactClarification = () => {
    const value = clarificationQuestion.trim();
    if (!value) return;
    clarify.mutate({ questionText: value, target: clarificationTarget }, {
      onSuccess: () => {
        setClarificationQuestion("");
        setClarificationTarget("submitter");
        setClarificationDialog(false);
        setTab("clarifications");
      },
    });
  };

  return (
    <div className="rw-detail">
      <div className="rw-request-strip">
        <button type="button" className="rw-workspace-back" onClick={() => navigate("/home")} aria-label="Back to all review requests" title="All requests"><IconArrowLeft size={14} /></button>
        <div className="rw-request-identity">
          <span>{pkg.ticketId} · {item?.requestType ?? "Governance request"}</span>
          <strong>{item?.label ?? "Governance request"}</strong>
          <div><span>{mine?.teamName ?? "Team not activated"}</span></div>
        </div>
        <div className="rw-request-tools">
          <CombinedSlaPill pkg={pkg} mine={mine} complexity={complexity} />
        </div>
      </div>

      <nav className="rw-tabs" aria-label="Request sections">
        {TABS.map((entry) => <button type="button" className={tab === entry.key ? "active" : ""} key={entry.key} onClick={() => setTab(entry.key)}>{entry.label}{tabCount[entry.key] !== undefined && <span>{tabCount[entry.key]}</span>}</button>)}
      </nav>

      {actionError && <div className="rw-action-error"><ErrorBanner message={actionError} /></div>}

      <div className="rw-detail-body">
        <div className="rw-tab-scroll">
          {tab === "overview" && <OverviewTab pkg={pkg} item={item} scores={scores.data} scoresLoading={scores.isLoading} scoreSessionAvailable={Boolean(scoreSessionId)} onStart={() => start.mutate()} starting={start.isPending} />}
          {tab === "intake" && (
            <div className="rw-tab-content"><div className="rw-tab-intro"><h2 className="rw-section-title">Submitted intake</h2></div><div className="rw-answer-list">{pkg.answers.map((answer) => <AnswerCard key={answer.questionId} answer={answer} />)}</div></div>
          )}
          {tab === "team" && (
            <div className="rw-tab-content">
              <div className="rw-tab-intro">
                <h2 className="rw-section-title">Team questionnaires</h2>
              </div>
              <OtherTeamsList teams={questionnaireTeams} />
            </div>
          )}
          {tab === "evidence" && (
            <div className="rw-tab-content"><div className="rw-tab-intro"><h2 className="rw-section-title">Supporting evidence</h2></div><div className="rw-evidence-grid">{pkg.documents.length > 0 ? pkg.documents.map((document) => <article key={document.documentId}><span><IconFile size={17} /></span><div><b>{document.filename}</b><small>{document.docType || "Supporting document"}</small></div><em>Attached to request</em></article>) : <div className="rw-empty"><b>No supporting documents</b><span>This request does not include an attachment.</span></div>}</div></div>
          )}
          {tab === "clarifications" && (
            <ClarificationsTab pkg={pkg} />
          )}
          {tab === "meeting" && (
            <MeetingTab
              meeting={pkg.meeting}
              canAsk={Boolean(mine?.clockApplies)}
              asking={requestMeeting.isPending}
              askError={(requestMeeting.error as Error | null)?.message ?? null}
              onAsk={(reason) => requestMeeting.mutate(reason)}
              onDownload={downloadMinutes}
              downloading={minutesBusy}
            />
          )}
          {tab === "activity" && <ActivityTab pkg={pkg} />}
        </div>
      </div>

      <footer className="rw-decision-bar">
        <div className="rw-decision-state">
          {mine?.state === "waiting_on_submitter" ? <><IconLock size={14} /><span><b>Waiting for the submitter's answer</b><small>Your clock keeps running. Decision actions return when the answer arrives.</small></span></> : mine?.state === "on_hold_tfl" ? <><IconLock size={14} /><span><b>Waiting for the Task Force Lead</b><small>Your clock keeps running. The note is in Clarifications.</small></span></> : mine?.state === "decided" ? <><IconCheck size={14} /><span><b>{mine.teamName} {mine.decision === "approved" ? "approved" : "rejected"} this review</b><small>Recorded {formatDateTime(mine.decidedAt)}. The team decision is locked.</small></span></> : !mine?.clockApplies ? <><IconLock size={14} /><span><b>{mine ? "Kept informed" : "Read-only request"}</b><small>No decision is required from this account.</small></span></> : <><IconUsers size={14} /><span><b>Decision for {mine.teamName}</b><small>Other decision teams continue independently.</small></span></>}
        </div>
        {mine?.clockApplies && mine.state !== "waiting_on_submitter" && mine.state !== "on_hold_tfl" && mine.state !== "decided" && (
          <div className="rw-decision-actions">
            <button className="clarify" type="button" disabled={busy} onClick={openClarification}>Start clarification</button>
            <button className="reject" type="button" disabled={busy} onClick={() => setDialog("reject")}><IconX size={12} /> Reject</button>
            <button className="approve" type="button" disabled={busy} onClick={() => setDialog("approve")}><IconCheck size={12} /> Approve</button>
          </div>
        )}
      </footer>

      {dialog && (
        <div className="rw-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) closeDialog(); }}>
          <section className={cn("rw-dialog", dialog)} role="dialog" aria-modal="true" aria-labelledby="rw-dialog-title">
            <button type="button" className="rw-dialog-close" onClick={closeDialog} aria-label="Close decision dialog"><IconX size={13} /></button>
            <span className="rw-dialog-icon">{dialog === "approve" ? <IconCheck size={17} /> : dialog === "hold" ? <IconPause size={17} /> : <IconX size={17} />}</span>
            <span className="rw-eyebrow">{dialog === "hold" ? "Review hold" : "Team decision"}</span>
            <h2 id="rw-dialog-title">{dialog === "approve" ? "Approve this team review?" : dialog === "hold" ? "Put this review on hold?" : "Reject this team review?"}</h2>
            <p>{dialog === "approve" ? `This records approval from ${mine?.teamName}. Other decision teams continue before the final outcome.` : dialog === "hold" ? `Choose the material blocker. This sends the reason to the Task Force Lead and pauses ${mine?.teamName}'s clock.` : "Choose the reason the submitter needs to address. Only the rejecting team reopens after the request is sent back."}</p>
            {(dialog === "reject" || dialog === "hold") && (
              <>
                <div className="rw-reasons">{(dialog === "hold" ? HOLD_REASONS : (accounts?.rejectionReasons ?? [])).map((entry) => <button type="button" key={entry.code} className={reason === entry.code ? "active" : ""} onClick={() => setReason(entry.code)}>{entry.label}</button>)}</div>
                <label className="rw-dialog-note"><span>Additional note <small>Optional</small></span><textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} placeholder={dialog === "hold" ? "Explain what needs to be resolved before the clock resumes…" : "Tell the submitter exactly what needs to change…"} /></label>
              </>
            )}
            <div className="rw-dialog-summary"><span>Review team<b>{mine?.teamName}</b></span><span>{dialog === "hold" ? "Status" : "Decision"}<b>{dialog === "approve" ? "Approve" : dialog === "hold" ? "On hold with the Task Force Lead" : "Reject"}</b></span></div>
            <div className="rw-dialog-actions"><button type="button" onClick={closeDialog}>Cancel</button><button type="button" className={dialog} disabled={busy || ((dialog === "reject" || dialog === "hold") && !reason)} onClick={submitDecision}>{busy ? "Recording…" : dialog === "approve" ? "Confirm approval" : dialog === "hold" ? "Put on hold" : "Record rejection"}</button></div>
          </section>
        </div>
      )}

      {clarificationDialog && (
        <div className="rw-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setClarificationDialog(false); }}>
          <section className="rw-dialog clarify" role="dialog" aria-modal="true" aria-labelledby="rw-clarification-title">
            <button type="button" className="rw-dialog-close" onClick={() => setClarificationDialog(false)} aria-label="Close clarification dialog"><IconX size={13} /></button>
            <span className="rw-dialog-icon"><IconInbox size={17} /></span>
            <span className="rw-eyebrow">Clarification</span>
            <h2 id="rw-clarification-title">Send one specific question</h2>
            <p>Sending pauses {mine?.teamName}'s clock. The question and response stay in the clarification history.</p>
            <label className="rw-dialog-note"><span>Question for the submitter</span><textarea autoFocus rows={4} value={clarificationQuestion} onChange={(event) => setClarificationQuestion(event.target.value)} placeholder="What specific information or evidence do you need?" /></label>
            <div className="rw-dialog-actions"><button type="button" onClick={() => setClarificationDialog(false)}>Cancel</button><button type="button" className="clarify" disabled={busy || !clarificationQuestion.trim()} onClick={sendCompactClarification}>{busy ? "Sending…" : "Send clarification"}</button></div>
          </section>
        </div>
      )}
    </div>
  );
}
