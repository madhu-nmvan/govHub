import { IconChevron, IconClock, IconSearch } from "@/shared/ui/icons";
import { cn, formatRelativeTime } from "@/shared/lib/format";
import type { QueueItem } from "@/features/review/api";
import { slaLabel, type RiskFilter } from "@/features/review/workspace/queueModel";
import { REVIEW_STATE_LABEL } from "@/shared/lib/uiLanguage";

export function ReviewerQueuePane({
  items,
  total,
  selectedId,
  search,
  risk,
  onSearch,
  onRisk,
  onOpen,
  onDashboard,
}: {
  items: QueueItem[];
  total: number;
  selectedId?: string;
  search: string;
  risk: RiskFilter;
  onSearch: (value: string) => void;
  onRisk: (value: RiskFilter) => void;
  onOpen: (id: string) => void;
  onDashboard: () => void;
}) {
  return (
    <aside className={cn("rw-queue", selectedId && "has-selection")} aria-label="My portfolio">
      <div className="rw-queue-heading">
        <button className={cn("rw-dashboard-link", !selectedId && "active")} type="button" onClick={onDashboard}>
          <span><small>Portfolio</small><strong>My portfolio</strong></span>
          <span className="rw-queue-count">{total}</span>
        </button>

        <label className="rw-search">
          <IconSearch size={14} />
          <span className="sr-only">Search requests</span>
          <input
            type="search"
            value={search}
            placeholder="Search requests"
            onChange={(event) => onSearch(event.target.value)}
          />
        </label>

        <label className="rw-risk-filter">
          <span>Risk</span>
          <select value={risk} onChange={(event) => onRisk(event.target.value as RiskFilter)}>
            <option value="all">All risk</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </label>
      </div>

      <div className="rw-queue-list">
        {items.length === 0 ? (
          <div className="rw-queue-empty">
            <span><IconSearch size={16} /></span>
            <b>{total === 0 ? "Nothing in your team's queue." : "No matching reviews"}</b>
            <small>{total === 0 ? "New requests appear here when a team is activated." : "Change the search, risk, or sidebar filter."}</small>
          </div>
        ) : items.map((item) => (
          <button
            type="button"
            key={item.submissionId}
            className={cn("rw-queue-card", selectedId === item.submissionId && "active", item.slaStatus === "overdue" && "overdue")}
            onClick={() => onOpen(item.submissionId)}
          >
            <span className="rw-queue-card-top">
              <span className="rw-ticket">{item.ticketId}</span>
              <span className={cn("rw-status", item.state)}>{item.state === "decided" ? `Decided (${item.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[item.state]}</span>
            </span>
            <strong>{item.label}</strong>
            <span className="rw-card-meta">{item.riskTier} risk · {item.engagement === "informed" ? "Kept informed" : "Decision required"}</span>
            {item.outstandingQuestion && <span className="rw-card-question">“{item.outstandingQuestion}”</span>}
            <span className="rw-card-foot">
              <span className={cn("rw-due", item.slaStatus)}><IconClock size={11} /> {slaLabel(item)}</span>
              <small>Submitted {formatRelativeTime(item.dispatchedAt)}</small>
              <IconChevron size={12} />
            </span>
          </button>
        ))}
      </div>
    </aside>
  );
}
