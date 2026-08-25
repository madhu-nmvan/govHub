import { useNavigate } from "react-router-dom";
import { IconAlert, IconArrowRight, IconCheck, IconClock, IconX } from "@/shared/ui/icons";
import { cn, formatDateTime, formatRelativeTime } from "@/shared/lib/format";
import type { QueueItem } from "@/features/review/api";
import { SlaMeter } from "@/features/review/SlaMeter";
import { REVIEW_STATE_LABEL } from "@/shared/lib/uiLanguage";

/**
 * One governance team's whole portfolio.
 *
 * Grouped by WHO HOLDS IT, not by status. That is the SLA proposal's central
 * idea — every day is attributed to exactly one holder — and it turns out to
 * be the only grouping a reviewer can act on:
 *
 *   Needs you        the team holds it, the clock is running
 *   With the submitter   paused, genuinely not your problem right now
 *   Closed           approved or rejected, kept for the record
 *
 * A status-based grouping would put "not started" and "in progress" in
 * different buckets, which is a distinction the reviewer cannot act on — both
 * mean "this is yours and the clock is running" — while burying the one
 * distinction that changes their day, which is whether they are waiting on
 * somebody else.
 *
 * The band at the top is the portfolio in one line. It is proportional, so a
 * team with 40 requests and 2 outstanding reads instantly as "nearly clear",
 * which no list of 40 rows can convey however well it is sorted.
 */

interface Groups {
  needsYou: QueueItem[];
  waiting: QueueItem[];
  decided: QueueItem[];
}

function group(items: QueueItem[]): Groups {
  const needsYou = items.filter(
    (i) => i.clockApplies && (i.state === "not_started" || i.state === "in_progress"),
  );
  return {
    // Overdue first, then soonest due — this list IS the priority order.
    needsYou: needsYou.sort((a, b) => {
      const rank = (s: string) => (s === "overdue" ? 0 : s === "nearly_due" ? 1 : 2);
      const d = rank(a.slaStatus) - rank(b.slaStatus);
      return d !== 0 ? d : (a.dueAt ?? "9999").localeCompare(b.dueAt ?? "9999");
    }),
    waiting: items.filter((i) => i.state === "waiting_on_submitter"),
    // Most recent first: a decision log reads backwards.
    decided: items
      .filter((i) => i.state === "decided")
      .sort((a, b) => (b.decidedAt ?? "").localeCompare(a.decidedAt ?? "")),
  };
}

export function TeamDashboard({ items, all }: { items: QueueItem[]; all: QueueItem[] }) {
  const navigate = useNavigate();
  // Sections respect the nav filter; the BAND always summarises the whole
  // portfolio. A band that narrowed with the filter would be claiming to
  // summarise everything while showing a slice.
  const g = group(items);
  const band = group(all);
  const total = all.length;
  const informed = all.filter((i) => !i.clockApplies && i.state !== "decided").length;
  const overdue = band.needsYou.filter((i) => i.slaStatus === "overdue").length;
  const approved = band.decided.filter((i) => i.decision === "approved").length;
  const rejected = band.decided.filter((i) => i.decision === "rejected").length;

  const open = (id: string) => navigate(`/review/${id}`);

  if (total === 0) {
    return (
      <div className="wq-clear">
        <div className="wq-clear-ic">
          <IconCheck size={18} />
        </div>
        <div>
          <b>Nothing in your team's queue.</b>
          <span>New requests appear here when a team is activated.</span>
        </div>
      </div>
    );
  }

  return (
    <div className="td">
      {/* The portfolio in one line. Proportional, so 2 of 40 outstanding reads
          as "nearly clear" at a glance — which no sorted list can do. */}
      <div className="td-band">
        <div className="td-bar">
          {band.needsYou.length > 0 && (
            <i className="needs" style={{ flex: band.needsYou.length }} title={`${band.needsYou.length} need you`} />
          )}
          {band.waiting.length > 0 && (
            <i className="wait" style={{ flex: band.waiting.length }} title={`${band.waiting.length} with the submitter`} />
          )}
          {approved > 0 && <i className="ok" style={{ flex: approved }} title={`${approved} approved`} />}
          {rejected > 0 && <i className="no" style={{ flex: rejected }} title={`${rejected} rejected`} />}
          {informed > 0 && <i className="inf" style={{ flex: informed }} title={`${informed} informed`} />}
        </div>
        <div className="td-legend">
          {band.needsYou.length > 0 && (
            <span className="td-key needs">
              <i /> {band.needsYou.length} need you
              {overdue > 0 && <b> · {overdue} overdue</b>}
            </span>
          )}
          {band.waiting.length > 0 && (
            <span className="td-key wait">
              <i /> {band.waiting.length} with the submitter
            </span>
          )}
          {approved > 0 && (
            <span className="td-key ok">
              <i /> {approved} Decided (Approved)
            </span>
          )}
          {rejected > 0 && (
            <span className="td-key no">
              <i /> {rejected} Decided (Rejected)
            </span>
          )}
          {informed > 0 && (
            <span className="td-key inf">
              <i /> {informed} informed only
            </span>
          )}
        </div>
      </div>

      {g.needsYou.length > 0 && (
        <section className="td-sec">
          <span className="qmap-lbl">
            Needs you · {g.needsYou.length}
          </span>
          {g.needsYou.map((i) => (
            <button
              key={i.submissionId}
              className={cn("wq-row", i.slaStatus === "overdue" && "overdue")}
              onClick={() => open(i.submissionId)}
            >
              <span className="wq-body">
                <b>{i.label}</b>
                <s>
                  <span className="rv-tick">{i.ticketId}</span> · {i.riskTier} risk · submitted{" "}
                  {formatRelativeTime(i.dispatchedAt)}
                </s>
              </span>
              <span className={cn("wq-state", i.state === "not_started" && "fresh")}>
                {i.state === "decided"
                  ? i.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)"
                  : REVIEW_STATE_LABEL[i.state]}
              </span>
              <span className="wq-sla">
                <SlaMeter sla={i.sla} compact />
              </span>
              <IconArrowRight size={13} />
            </button>
          ))}
        </section>
      )}

      {g.waiting.length > 0 && (
        <section className="td-sec">
          <span className="qmap-lbl">With the submitter · {g.waiting.length}</span>
          {g.waiting.map((i) => (
            <button key={i.submissionId} className="td-wait" onClick={() => open(i.submissionId)}>
              <div className="td-wait-top">
                <b>{i.label}</b>
                <span className="td-paused">
                  <IconClock size={10} /> clock still running
                </span>
              </div>
              {/* The actual question. Without it this row is an instruction to
                  go and look up what you asked. */}
              {i.outstandingQuestion && (
                <p className="td-q">“{i.outstandingQuestion}”</p>
              )}
              <s>
                <span className="rv-tick">{i.ticketId}</span>
                {i.outstandingSince && ` · asked ${formatRelativeTime(i.outstandingSince)}`}
                {i.sla && ` · ${i.sla.remainingDays?.toFixed(1)}d of your ${i.sla.slaDays}d still to run`}
              </s>
            </button>
          ))}
        </section>
      )}

      {g.decided.length > 0 && (
        <section className="td-sec">
          <span className="qmap-lbl">Decided · {g.decided.length}</span>
          {g.decided.map((i) => (
            <button
              key={i.submissionId}
              className={cn("td-done", i.decision)}
              onClick={() => open(i.submissionId)}
            >
              <span className={cn("td-mark", i.decision)}>
                {i.decision === "approved" ? <IconCheck size={11} /> : <IconX size={11} />}
              </span>
              <span className="td-done-body">
                <b>{i.label}</b>
                <s>
                  <span className="rv-tick">{i.ticketId}</span>
                  {i.decidedAt && ` · ${formatDateTime(i.decidedAt)}`}
                  {i.decisionReasonLabel && ` · ${i.decisionReasonLabel}`}
                </s>
                {/* A rejection's note is the thing the submitter has to act
                    on, so it is the one decision detail worth carrying here. */}
                {i.decision === "rejected" && i.decisionNote && (
                  <em className="td-note">{i.decisionNote}</em>
                )}
              </span>
              {i.rejectionCount > 1 && (
                <span className="td-again">
                  <IconAlert size={9} /> {i.rejectionCount}× returned
                </span>
              )}
              <IconArrowRight size={12} />
            </button>
          ))}
        </section>
      )}
    </div>
  );
}
