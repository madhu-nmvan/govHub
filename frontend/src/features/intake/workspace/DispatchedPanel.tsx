import type { ReactNode } from "react";
import type { ChatTurn } from "@/shared/api/types";
import { useSubmissionStatus } from "@/shared/api/queries";
import { IconAlert } from "@/shared/ui/icons";
import { plural } from "@/shared/lib/format";
import { ClarificationInbox } from "@/features/review/ClarificationInbox";
import { FixAndResubmit } from "@/features/review/FixAndResubmit";

interface DispatchedPanelProps {
  submissionId: string;
  assistantAvatar: string;
  assistantName: string;
  archivedTurns: ChatTurn[];
  lastTurn: ChatTurn | null;
  thinking: boolean;
}

function AssistantTurn({ avatar, children }: { avatar: string; children: ReactNode }) {
  return (
    <div className="m ai submitted-message">
      <div className="av">{avatar}</div>
      <div className="bb">{children}</div>
    </div>
  );
}

function UserTurn({ message }: { message: string }) {
  return (
    <article className="message user">
      <div className="user-message-wrap">
        <div className="message-meta user-meta"><time>Now</time></div>
        <div className="user-bubble"><p>{message}</p></div>
      </div>
    </article>
  );
}

/** Submission appends guidance to the existing conversation. The sealed
 * package never changes; follow-up messages can explain it while team status
 * and SLA detail stay in the Status disclosure above. */
export function DispatchedPanel({
  submissionId,
  assistantAvatar,
  assistantName,
  archivedTurns,
  lastTurn,
  thinking,
}: DispatchedPanelProps) {
  const { data: live } = useSubmissionStatus(submissionId, { poll: true });
  const waitingOnSubmitter = live?.teams.filter((team) => team.status === "clarification_requested").length ?? 0;

  return (
    <section className="submitted-conversation" aria-label="Submitted request conversation">
      <AssistantTurn avatar={assistantAvatar}>
        <b>You have reviewed and submitted everything.</b>
        <span>Feel free to ask me any questions, and I’ll message you if any teams need clarification.</span>
        <span>In the meantime, refer to Status to see team SLAs and statuses.</span>
      </AssistantTurn>

      {waitingOnSubmitter > 0 && (
        <section className="submitter-waiting-banner" role="status">
          <IconAlert size={16} />
          <div><b>Waiting on the submitter</b><span>{waitingOnSubmitter} review {plural(waitingOnSubmitter, "team needs", "teams need")} your answer. Their clocks keep running while they wait.</span></div>
        </section>
      )}

      <FixAndResubmit submissionId={submissionId} />

      <div className="submitted-followup-turns">
        {archivedTurns.map((turn, index) => (
          <div className="submitted-followup-turn" key={`${index}-${turn.message}`}>
            <UserTurn message={turn.message} />
            {turn.reply && <AssistantTurn avatar={assistantAvatar}><span>{turn.reply}</span></AssistantTurn>}
          </div>
        ))}
        {lastTurn && (
          <div className="submitted-followup-turn">
            <UserTurn message={lastTurn.message} />
            {thinking ? (
              <AssistantTurn avatar={assistantAvatar}><span>Checking what you asked…</span></AssistantTurn>
            ) : lastTurn.reply ? (
              <AssistantTurn avatar={assistantAvatar}><span>{lastTurn.reply}</span></AssistantTurn>
            ) : null}
          </div>
        )}
      </div>

      <ClarificationInbox submissionId={submissionId} assistantAvatar={assistantAvatar} assistantName={assistantName} />
    </section>
  );
}
