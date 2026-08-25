import { useNavigate, useParams } from "react-router-dom";
import { useDiscardSubmission, useSubmissionStatus } from "@/shared/api/queries";
import type { SubmissionStatus, TeamStatus } from "@/shared/api/types";
import { IconAlert } from "@/shared/ui/icons";
import { AppShell } from "@/shared/layout/AppShell";
import { SubmitterRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { FreeTextDock } from "@/features/intake/interview/FreeTextDock";
import { cn, formatDate, plural } from "@/shared/lib/format";
import { getRegistryEntry } from "@/shared/lib/registry";
import { ClarificationInbox } from "@/features/review/ClarificationInbox";
import { useAnswerClarification, useClarifications } from "@/features/review/hooks";

/**
 * "Where is my request?", answered on one page.
 *
 * Everything a submitter could previously learn about a live request was
 * behind a disclosure inside the conversation they had already finished — so
 * the question this page exists for ("is anyone actually looking at it, and
 * am I holding anyone up?") was answered by scrolling a chat log. This is a
 * status page: it opens from My requests, it says who has it, and when a team
 * is waiting on the submitter it says so at the top with the way to fix it.
 *
 * Every number on it comes off the wire. The request clock, the per-team
 * clocks and the state labels are the server's, not re-derived here — a
 * status page that computes its own version of "overdue" is a second opinion
 * nobody asked for, and the reviewer's screen would disagree with it.
 */

/** A team that has finished: approved, rejected, or approved with conditions. */
function isDecided(team: TeamStatus): boolean {
  return ["approved", "rejected", "conditions"].includes(team.status);
}

const ROLE_LABEL: Record<string, string> = {
  approver: "Approver",
  informed: "Informed",
};

/** The team's own words for what it is doing, and what that means for you. */
function whatIsHappening(team: TeamStatus): string {
  if (isDecided(team)) {
    if (team.status === "rejected") return "This team has finished and did not approve.";
    if (team.status === "conditions") return "Approved, with conditions attached to the decision.";
    return "This team has finished. Nothing further is needed from you.";
  }
  if (team.status === "clarification_requested") {
    return "They asked you a question. Their clock is paused until you answer.";
  }
  if (team.engagement === "informed") {
    return "Notified for awareness. They make no decision and hold no clock.";
  }
  if (team.clockState === "running") return "Under review now.";
  if (team.clockState === "paused") return "Paused — waiting on something outside this team.";
  return "Not started yet.";
}

function stateTone(team: TeamStatus): string {
  if (isDecided(team)) return team.status === "rejected" ? "rejected" : "approved";
  if (team.status === "clarification_requested") return "waiting";
  if (team.engagement === "informed") return "informed";
  return team.clockState === "running" ? "progress" : "not-started";
}

/** What this team's row shows in the State column. */
function stateLabel(team: TeamStatus): string {
  if (isDecided(team)) {
    if (team.status === "rejected") return "Decided — Rejected";
    return team.status === "conditions" ? "Decided — Conditions" : "Decided — Approved";
  }
  if (team.status === "clarification_requested") return "Waiting on you";
  // An informed team has no decision to make, so "Not started" would read as
  // a team that is late rather than one that was simply copied in.
  if (team.engagement === "informed") return "Notified";
  return team.stateLabel;
}

function daysUsed(team: TeamStatus): string {
  if (team.engagement === "informed" || !team.sla?.applies) return "—";
  return `${team.sla.elapsedDays.toFixed(1)} of ${team.sla.slaDays}`;
}

function teamDue(team: TeamStatus): string {
  if (team.engagement === "informed" || !team.sla?.applies) return "No decision required";
  if (!team.sla.dueAt) return "Starts when they pick it up";
  return formatDate(team.sla.dueAt);
}

function RequestClock({ status }: { status: SubmissionStatus }) {
  const sla = status.requestSla;
  if (!sla) {
    return (
      <section className="rq-clock" aria-label="Request clock">
        <div className="rq-clock-head"><h2>Request due</h2></div>
        <p className="rq-muted">The request clock starts when the first team picks this up.</p>
      </section>
    );
  }

  const overdue = sla.status === "overdue";
  const complete = sla.status === "complete";
  return (
    <section className={cn("rq-clock", overdue && "overdue", complete && "complete")} aria-label="Request clock">
      <div className="rq-clock-head">
        <h2>{complete ? "Request closed" : overdue ? "Request overdue" : "Request due"}</h2>
        <strong>{sla.dueAt ? formatDate(sla.dueAt) : "Pending"}</strong>
      </div>
      <div
        className="rq-clock-bar"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.min(100, Math.round(sla.usedPct))}
        aria-label="Business days used at request level"
      >
        <i style={{ width: `${Math.min(100, sla.usedPct)}%` }} />
      </div>
      <p className="rq-clock-note">
        {sla.startedAt ? `Submitted ${formatDate(sla.startedAt)} · ` : ""}
        {sla.elapsedDays.toFixed(1)} of {sla.totalDays} business days used at request level
        {/* A paused request clock is the single most confusing state on this
            page — the days stop moving and it looks broken. Say why. */}
        {sla.isPaused ? " · paused while a team waits on you" : ""}
      </p>
    </section>
  );
}

export function RequestStatusScreen() {
  const { submissionId = "" } = useParams();
  const navigate = useNavigate();
  const { data: status, isLoading, isError } = useSubmissionStatus(submissionId, { poll: true });
  const discard = useDiscardSubmission();
  const clarifications = useClarifications(submissionId);
  const clarificationAnswer = useAnswerClarification(submissionId);

  const registryLabel = getRegistryEntry(submissionId)?.label;
  const title = status?.title?.trim() || registryLabel || "Governance request";
  const waiting = status?.teams.filter((team) => team.status === "clarification_requested") ?? [];
  const activeClarification = (clarifications.data ?? []).find((clarification) => clarification.status === "requested") ?? null;

  async function withdraw() {
    await discard.mutateAsync(submissionId);
    navigate("/home");
  }

  return (
    // Same chrome as every other submitter route. This screen used to render
    // bare — no rail, no header — so arriving here from the command center
    // felt like leaving the product.
    <AppShell
      showHeader={false}
      crumb={<><b>GovHub</b><span>·</span><span>Request status</span></>}
      sidebar={<SubmitterRoleNavigation active="in_review" />}
    >
    <div className="cv">
    <div className="rq-screen">
      <button className="rq-back" type="button" onClick={() => navigate("/home")}>Back to requests</button>

      {isLoading && <p className="rq-muted">Loading this request…</p>}
      {isError && (
        <p className="rq-muted">
          This request could not be loaded. It may have been withdrawn, or the hub may be unreachable.
        </p>
      )}

      {status && (
        <>
          <header className="rq-head">
            <div>
              <h1>{title}</h1>
              <div className="rq-head-meta">
                <span className={cn("rq-chip", status.overallStatus)}>
                  {status.overallStatus === "in_review"
                    ? "In review"
                    : status.overallStatus === "in_progress"
                      ? "Draft"
                      : status.overallStatus === "discarded"
                        ? "Withdrawn"
                        : "Decided"}
                </span>
                {status.ticketId && <span className="rq-ticket">{status.ticketId}</span>}
              </div>
            </div>
          </header>

          {waiting.length > 0 && (
            <section className="rq-waiting" role="status">
              <IconAlert size={16} />
              <div>
                <b>{waiting.length} {plural(waiting.length, "team is", "teams are")} waiting on you</b>
                <span>
                  {waiting.map((team) => team.teamName).join(", ")} asked you a question.
                  Their clocks stay paused until you answer in Clarifications below.
                </span>
              </div>
            </section>
          )}

          <RequestClock status={status} />

          <section className="rq-teams" aria-label="Governance teams">
            <h2>Governance teams</h2>
            <div className="rq-table" role="table">
              <div className="rq-row rq-head-row" role="row">
                <span role="columnheader">Team</span>
                <span role="columnheader">Role</span>
                <span role="columnheader">State</span>
                <span role="columnheader">Days used</span>
                <span role="columnheader">Team due</span>
                <span role="columnheader">What is happening</span>
              </div>
              {status.teams.map((team) => (
                <div className="rq-row" role="row" key={team.teamId}>
                  <span role="cell"><b>{team.teamName}</b></span>
                  <span role="cell">{ROLE_LABEL[team.engagement] ?? team.engagement}</span>
                  <span role="cell">
                    <span className={cn("rq-state", stateTone(team))}>{stateLabel(team)}</span>
                    {team.clockState === "paused" && <small className="rq-paused">paused</small>}
                  </span>
                  <span role="cell">{daysUsed(team)}</span>
                  <span role="cell">{teamDue(team)}</span>
                  <span role="cell" className="rq-happening">{whatIsHappening(team)}</span>
                </div>
              ))}
            </div>
          </section>

          {(clarifications.data?.length ?? 0) > 0 && (
            <section className="rq-clarifications" aria-label="Questions from review teams">
              <h2>Clarifications</h2>
              <div className="rq-clarification-thread">
                <ClarificationInbox submissionId={submissionId} />
                {activeClarification && (
                  <div className="rq-clarification-composer">
                    <FreeTextDock
                      busy={clarificationAnswer.isPending}
                      disabled={clarificationAnswer.isPending}
                      placeholder="Type your answer…"
                      onSend={(answer) => clarificationAnswer.mutate({ clarificationId: activeClarification.clarificationId, answer })}
                    />
                    {clarificationAnswer.isError && <small>That answer was not sent. Try again.</small>}
                  </div>
                )}
              </div>
            </section>
          )}

          <footer className="rq-foot">
            <button
              type="button"
              className="rq-withdraw"
              onClick={withdraw}
              disabled={discard.isPending || status.overallStatus === "decided" || status.overallStatus === "discarded"}
            >
              {discard.isPending ? "Withdrawing…" : "Withdraw request"}
            </button>
            <small>Withdrawing keeps the record for audit. The reviewing teams are told it was withdrawn.</small>
          </footer>
        </>
      )}
    </div>
    </div>
    </AppShell>
  );
}
