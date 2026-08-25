import type { QueueItem } from "@/features/review/api";

export type ReviewerFilter =
  | "all"
  | "open"
  | "not_started"
  | "in_progress"
  | "waiting"
  | "overdue"
  | "closed";

/** Legacy compact queue filters retained for the removable fallback pane. */
export type RiskFilter = "all" | "high" | "medium" | "low";
export type EngagementFilter = "all" | "approver" | "informed";
export type UrgencyFilter = "all" | "due_soon" | "overdue";
export type ReviewerSort = "priority" | "due" | "newest" | "oldest" | "request" | "status" | "team";

export const REVIEWER_FILTERS: Array<{
  key: ReviewerFilter;
  label: string;
  hot?: boolean;
  match: (item: QueueItem) => boolean;
}> = [
  { key: "all", label: "All", match: () => true },
  { key: "open", label: "Open", match: (item) => item.state !== "decided" },
  { key: "not_started", label: "Not started", match: (item) => item.state === "not_started" },
  { key: "in_progress", label: "In progress", match: (item) => item.state === "in_progress" },
  {
    key: "waiting",
    label: "Waiting on the submitter",
    hot: true,
    match: (item) => item.state === "waiting_on_submitter",
  },
  { key: "overdue", label: "Overdue", hot: true, match: (item) => item.slaStatus === "overdue" },
  { key: "closed", label: "Decided", match: (item) => item.state === "decided" },
];

export function matchesReviewerFilter(item: QueueItem, filter: ReviewerFilter): boolean {
  return (REVIEWER_FILTERS.find((entry) => entry.key === filter) ?? REVIEWER_FILTERS[0]).match(item);
}

export function matchesRisk(item: QueueItem, risk: RiskFilter): boolean {
  if (risk === "all") return true;
  const normalized = item.riskTier.toLowerCase();
  if (risk === "medium") return normalized === "med" || normalized === "medium" || normalized === "moderate";
  return normalized === risk;
}

export function matchesEngagement(item: QueueItem, engagement: EngagementFilter): boolean {
  return engagement === "all" || item.engagement === engagement;
}

export function matchesUrgency(item: QueueItem, urgency: UrgencyFilter): boolean {
  if (urgency === "all") return true;
  if (urgency === "overdue") return item.slaStatus === "overdue";
  return item.slaStatus === "overdue" || item.slaStatus === "nearly_due";
}

export function matchesRequestType(item: QueueItem, requestType: string): boolean {
  return requestType === "all" || (item.requestType ?? "Governance request") === requestType;
}

function priorityRank(item: QueueItem): number {
  if (item.state === "decided") return 5;
  if (item.slaStatus === "overdue") return 0;
  if (item.slaStatus === "nearly_due") return 1;
  if (item.state === "not_started") return 2;
  if (item.state === "waiting_on_submitter") return 4;
  return 3;
}

export function orderReviewerQueue(items: QueueItem[]): QueueItem[] {
  return [...items].sort((a, b) => {
    const rank = priorityRank(a) - priorityRank(b);
    if (rank !== 0) return rank;
    const due = (a.dueAt ?? "9999").localeCompare(b.dueAt ?? "9999");
    if (due !== 0) return due;
    return a.label.localeCompare(b.label);
  });
}

/**
 * List-page ordering. `team` is intentionally part of the model even though
 * today's demo account owns one team: the API is team-scoped now, while the
 * index remains ready for a future multi-team reviewer without changing its
 * interaction contract.
 */
export function sortReviewerQueue(items: QueueItem[], sort: ReviewerSort, teamName: string): QueueItem[] {
  if (sort === "priority") return orderReviewerQueue(items);

  return [...items].sort((a, b) => {
    if (sort === "due") {
      return (a.dueAt ?? "9999").localeCompare(b.dueAt ?? "9999") || a.label.localeCompare(b.label);
    }
    if (sort === "newest" || sort === "oldest") {
      const direction = sort === "newest" ? -1 : 1;
      return direction * (Date.parse(a.dispatchedAt) - Date.parse(b.dispatchedAt)) || a.label.localeCompare(b.label);
    }
    if (sort === "status") return a.stateLabel.localeCompare(b.stateLabel) || a.label.localeCompare(b.label);
    if (sort === "team") return teamName.localeCompare(teamName) || a.label.localeCompare(b.label);
    return a.label.localeCompare(b.label);
  });
}

export function slaLabel(item: QueueItem): string {
  if (!item.clockApplies) return "Informed only";
  // Not "Clock paused": the clock keeps running while the submitter holds it.
  // This label says who it is with, which is the part that is actually true.
  if (item.state === "waiting_on_submitter") return "With the submitter";
  if (item.state === "decided") return item.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)";
  if (item.slaStatus === "overdue") {
    return `Overdue by ${Math.max(0, Math.abs(item.sla.remainingDays ?? 0)).toFixed(1)} business days`;
  }
  if (item.sla.remainingDays === null) return "Due date pending";
  if (item.sla.remainingDays < 1) return `Due in ${Math.max(0, item.sla.remainingDays * 24).toFixed(0)} hours`;
  return `Due in ${item.sla.remainingDays.toFixed(1)} business days`;
}
