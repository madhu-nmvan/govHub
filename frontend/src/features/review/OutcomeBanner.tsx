import { IconCheck } from "@/shared/ui/icons";
import { plural } from "@/shared/lib/format";
import { useOutcome } from "@/features/review/hooks";

/**
 * SUB-19 — the request-level answer.
 *
 * There is no "rejected" banner here, and that is the design, not an omission.
 * The SLA proposal is explicit: a request closes only when every approver team
 * has approved; a rejection leaves it open, waiting on the submitter. A screen
 * that rendered "REJECTED" in the same slot as "APPROVED" would read as final
 * when the actual state is "your move" — which is what FixAndResubmit says
 * directly above this.
 *
 * Informed teams are excluded from the count. They are notified, never asked,
 * and gating a close on them would hold every request open forever.
 */
export function OutcomeBanner({ submissionId }: { submissionId: string }) {
  const { data } = useOutcome(submissionId);
  if (!data || data.approverCount === 0) return null;

  if (data.outcome === "approved") {
    return (
      <div className="rv-outcome ok">
        <IconCheck size={14} />
        <div>
          <b>Closed complete</b>
          <span>
            All {data.approverCount} approver {plural(data.approverCount, "team")} have signed off.
            Nothing further is needed from you.
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="rv-outcome open">
      <div className="rv-outcome-bar">
        <i style={{ width: `${(data.approvedCount / data.approverCount) * 100}%` }} />
      </div>
      <div>
        <b>
          {data.approvedCount} of {data.approverCount} approvals in
        </b>
        <span>
          {data.waitingOnSubmitter > 0
            ? `${data.waitingOnSubmitter} ${plural(data.waitingOnSubmitter, "team is", "teams are")} waiting on you.`
            : "Every open team is reviewing. Nothing is waiting on you."}
        </span>
      </div>
    </div>
  );
}
