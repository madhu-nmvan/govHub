import { IconAlert, IconClock, IconInbox } from "@/shared/ui/icons";
import { ElevanceSupergraphic } from "@/shared/layout/ElevanceSupergraphic";
import { cn } from "@/shared/lib/format";
import type { QueueItem } from "@/features/review/api";

function remainingDays(item: QueueItem): number | null {
  return item.requestSla?.remainingDays ?? item.sla.remainingDays;
}

function isOverdue(item: QueueItem): boolean {
  if (item.state === "decided") return false;
  return item.requestSla?.status === "overdue" || (!item.requestSla && item.slaStatus === "overdue");
}

function isDueThisWeek(item: QueueItem): boolean {
  if (item.state === "decided" || isOverdue(item)) return false;
  const days = remainingDays(item);
  return days !== null && days >= 0 && days <= 7;
}

export function ReviewerDashboard({
  items,
  reviewerName,
  showGreeting = true,
  embedded = false,
}: {
  items: QueueItem[];
  reviewerName: string;
  showGreeting?: boolean;
  embedded?: boolean;
}) {
  const active = items.filter((item) => item.state !== "decided");
  const dueThisWeek = active.filter(isDueThisWeek);
  const overdue = active
    .filter(isOverdue)
    .sort((a, b) => (remainingDays(a) ?? 0) - (remainingDays(b) ?? 0));

  return (
    <div className={cn("rw-dashboard", embedded && "embedded")}>
      {showGreeting && <header className="rw-dashboard-greeting">
        <h1>Good morning, {reviewerName}.</h1>
        <ElevanceSupergraphic />
      </header>}

      <section className="rw-dashboard-tickers" aria-label="Portfolio SLA summary">
        <article className="rw-dashboard-ticker open">
          <span className="rw-dashboard-ticker-icon"><IconInbox size={16} /></span>
          <span><small>Open</small><strong>{active.length}</strong><em>Active portfolio requests</em></span>
        </article>
        <article className="rw-dashboard-ticker due-soon">
          <span className="rw-dashboard-ticker-icon"><IconClock size={16} /></span>
          <span><small>Due this week</small><strong>{dueThisWeek.length}</strong><em>Due in the next 7 days</em></span>
        </article>
        <article className="rw-dashboard-ticker overdue">
          <span className="rw-dashboard-ticker-icon"><IconAlert size={16} /></span>
          <span><small>Overdue</small><strong>{overdue.length}</strong><em>Past the request SLA</em></span>
        </article>
      </section>

    </div>
  );
}
