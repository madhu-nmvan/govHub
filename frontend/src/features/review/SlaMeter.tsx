import { IconAlert, IconCheck, IconClock } from "@/shared/ui/icons";
import { cn, formatDateTime, formatDuration } from "@/shared/lib/format";
import { useLiveElapsed } from "@/shared/lib/useLiveElapsed";
import type { Sla } from "@/features/review/api";

/**
 * The SLA clock, said plainly.
 *
 * What was there before was "15d SLA · 0.7d used" — two numbers with no
 * relationship drawn between them, no due date, and no indication that the
 * clock can stop. This shows the allowance, what is left of it, when it runs
 * out, and — the part the SLA proposal cares most about — how much of the
 * calendar time was the SUBMITTER'S rather than the team's.
 *
 * Business days throughout. A 15-day allowance that quietly meant calendar
 * days would be a third shorter than the governance teams agreed to, and the
 * whole reason the clock walks day by day is so the number on screen is the
 * number in the policy.
 */
export function SlaMeter({ sla, compact }: { sla: Sla; compact?: boolean }) {
  // Before the early return below — a hook after a conditional return is a
  // different hook order on the two paths, which React rejects outright.
  const liveElapsed = useLiveElapsed(sla.elapsedSeconds, sla.accruing);

  if (!sla.applies) {
    return (
      <div className="sla none">
        <IconCheck size={11} />
        <span>Kept informed — no decision needed and no clock running.</span>
      </div>
    );
  }

  const overdue = sla.status === "overdue";
  const nearly = sla.status === "nearly_due";
  const left = sla.remainingDays ?? 0;

  // Time the submitter held, as a share of the same allowance the used bar is
  // drawn against — so the two segments are comparable rather than two scales
  // sitting next to each other.
  const heldPct = sla.slaDays > 0 ? Math.round((sla.pausedDays / sla.slaDays) * 100) : 0;
  const barLabel = `${sla.elapsedDays.toFixed(1)} of ${sla.slaDays} days used${
    sla.pausedDays > 0 ? `, ${sla.pausedDays.toFixed(1)} days held by the submitter` : ""
  }`;

  // No paused branch: `isPaused` is always false now, so a "Clock paused"
  // label and a pause pill were unreachable code that could only ever have
  // rendered a lie. The due date is always shown instead, because it is
  // always real — it no longer slides.
  return (
    <div className={cn("sla", sla.status, compact && "compact")}>
      <div className="sla-top">
        <span className="sla-lead">
          {overdue ? <IconAlert size={12} /> : <IconClock size={12} />}
          {overdue ? (
            <b>{Math.abs(left).toFixed(1)} days overdue</b>
          ) : (
            <b>
              {left.toFixed(1)} of {sla.slaDays} days left
            </b>
          )}
        </span>
        {sla.dueAt && (
          <span className="sla-due">
            {overdue ? "was due" : "due"} {formatDateTime(sla.dueAt)}
          </span>
        )}
      </div>

      {/* Two holders, two segments.
          The whole SLA rule is that every day belongs to exactly one of you:
          time the TEAM spent, and time the request sat with the SUBMITTER.
          A single bar said only "70% used" and left the second number to a
          sentence underneath, so a review that had been waiting nine days on
          an answer looked identical to one the team had simply sat on.
          The hatched segment is time that passed and did not count — drawn
          past the solid one because that is when it happened, and hatched
          because it is not the team's to spend.

          Observed, never interpolated: a bar that animates toward a finish
          that is not coming is how a stalled review looks healthy. */}
      <div className="sla-track" role="img" aria-label={barLabel}>
        <i className="sla-used" style={{ width: `${sla.usedPct}%` }} />
        {heldPct > 0 && (
          <i
            className="sla-held"
            style={{ width: `${Math.min(heldPct, 100 - sla.usedPct)}%` }}
            title={`${sla.pausedDays.toFixed(1)} days with the submitter — not counted to you`}
          />
        )}
      </div>

      <div className="sla-foot">
        <span title={`${formatDuration(liveElapsed)} of ${sla.slaDays} days used`}>
          {formatDuration(liveElapsed)} used of {sla.slaDays}d
        </span>
        {sla.pausedDays > 0 && (
          <span className="sla-key">
            <s className="k-held" />
            {formatDuration(sla.pausedSeconds)} with the submitter — still counted, the clock never stops
          </span>
        )}
        {nearly && <span className="sla-warn">· due soon</span>}
      </div>
    </div>
  );
}
