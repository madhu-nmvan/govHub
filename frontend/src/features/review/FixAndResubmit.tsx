import { useState } from "react";
import { plural } from "@/shared/lib/format";
import { IconCheck } from "@/shared/ui/icons";
import { useRejections, useResubmit } from "@/features/review/hooks";

/**
 * SUB-17 / REV-10, from the submitter's side.
 *
 * Lives in the reviewer folder even though a submitter sees it, because the
 * data is the reviewer flow's: what a rejection means, which reason was
 * chosen, whose approval still stands. One definition, imported by whoever
 * needs to render it.
 *
 * The part that matters to a submitter is `alreadyApproved`. Being rejected
 * by one of thirteen teams reads like starting over unless the screen says
 * plainly that it is not — the twelve approvals hold, and only the team that
 * objected looks again.
 */
export function FixAndResubmit({ submissionId }: { submissionId: string }) {
  const { data } = useRejections(submissionId);
  const resubmit = useResubmit(submissionId);
  const [note, setNote] = useState("");

  if (!data?.canResubmit) return null;

  return (
    <div className="rv-fix">
      <h3>
        {data.rejectedBy.length} {plural(data.rejectedBy.length, "team")} asked for a change
      </h3>

      {data.rejectedBy.map((r) => (
        <div className="rv-fix-item" key={r.teamId}>
          <b>{r.teamName}</b>
          <span>{r.reasonLabel}</span>
          {r.note && <em>“{r.note}”</em>}
          {r.rejectionCount > 1 && (
            <em>This team has now raised this {r.rejectionCount} times.</em>
          )}
        </div>
      ))}

      {data.alreadyApproved.length > 0 && (
        <p className="rv-fix-stands">
          <IconCheck size={10} /> {data.alreadyApproved.length}{" "}
          {plural(data.alreadyApproved.length, "team has", "teams have")} already approved and will
          not be asked again — {data.alreadyApproved.map((a) => a.teamName).join(", ")}.
        </p>
      )}

      <div className="rv-fix-actions">
        <input
          className="ctl-input"
          value={note}
          placeholder="What did you change? (optional)"
          onChange={(e) => setNote(e.target.value)}
        />
        <button
          className="rv-btn green"
          disabled={resubmit.isPending}
          onClick={() => resubmit.mutate(note.trim() || undefined)}
        >
          {resubmit.isPending ? "Returning…" : "Return the corrected request"}
        </button>
      </div>
    </div>
  );
}
