import { useEffect, useRef, useState } from "react";
import { IconArrowRight, IconClock, IconFilter, IconSearch, IconUsers } from "@/shared/ui/icons";
import { cn, formatDateTime } from "@/shared/lib/format";
import { REVIEWER_QUEUE_LABEL, REVIEW_STATE_LABEL } from "@/shared/lib/uiLanguage";
import type { QueueItem } from "@/features/review/api";
import { NotificationBell } from "@/features/review/NotificationBell";
import {
  REVIEWER_FILTERS,
  slaLabel,
  type ReviewerFilter,
  type ReviewerSort,
  type EngagementFilter,
  type RiskFilter,
  type UrgencyFilter,
} from "@/features/review/workspace/queueModel";

const URGENCY_OPTIONS: Array<{ value: UrgencyFilter; label: string }> = [
  { value: "all", label: "Any due date" },
  { value: "due_soon", label: "Nearly due or overdue" },
  { value: "overdue", label: "Overdue" },
];

const RISK_OPTIONS: Array<{ value: RiskFilter; label: string }> = [
  { value: "all", label: "Any risk" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

const ASSIGNMENT_OPTIONS: Array<{ value: EngagementFilter; label: string }> = [
  { value: "all", label: "Any assignment" },
  { value: "approver", label: "Decision required" },
  { value: "informed", label: "Kept informed" },
];

const SORT_OPTIONS: Array<{ value: ReviewerSort; label: string }> = [
  { value: "priority", label: "Priority" },
  { value: "due", label: "Due soon" },
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "request", label: "Request A–Z" },
  { value: "status", label: "Status A–Z" },
  { value: "team", label: "Team A–Z" },
];

export function ReviewerRequestList({
  items,
  total,
  dueThisWeek,
  teamName,
  filter,
  search,
  urgency,
  risk,
  assignment,
  requestType,
  requestTypes,
  sort,
  onSearch,
  onFilter,
  onUrgency,
  onRisk,
  onAssignment,
  onRequestType,
  onSort,
  onOpen,
}: {
  items: QueueItem[];
  total: number;
  dueThisWeek: number;
  teamName: string;
  filter: ReviewerFilter;
  search: string;
  urgency: UrgencyFilter;
  risk: RiskFilter;
  assignment: EngagementFilter;
  requestType: string;
  requestTypes: string[];
  sort: ReviewerSort;
  onSearch: (value: string) => void;
  onFilter: (value: ReviewerFilter) => void;
  onUrgency: (value: UrgencyFilter) => void;
  onRisk: (value: RiskFilter) => void;
  onAssignment: (value: EngagementFilter) => void;
  onRequestType: (value: string) => void;
  onSort: (value: ReviewerSort) => void;
  onOpen: (id: string) => void;
}) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filterMenuRef = useRef<HTMLDivElement>(null);
  const filterLabel = REVIEWER_FILTERS.find((entry) => entry.key === filter)?.label ?? "All";
  const activeFilterCount = Number(filter !== "all")
    + Number(urgency !== "all")
    + Number(risk !== "all")
    + Number(assignment !== "all")
    + Number(requestType !== "all")
    + Number(sort !== "due");

  useEffect(() => {
    if (!filtersOpen) return;

    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!filterMenuRef.current?.contains(event.target as Node)) setFiltersOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setFiltersOpen(false);
    };

    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [filtersOpen]);

  const clearFilters = () => {
    onFilter("all");
    onUrgency("all");
    onRisk("all");
    onAssignment("all");
    onRequestType("all");
    onSort("due");
  };

  return (
    <div className="rw-index">
      <div className="chead rw-index-head">
        <div className="r1">
          <div>
            <div className="ti">{REVIEWER_QUEUE_LABEL}</div>
          </div>
          <div className="rw-index-head-actions">
            <label className="rw-index-search">
              <IconSearch size={14} />
              <span className="sr-only">Search review requests</span>
              <input
                type="search"
                value={search}
                placeholder="Search requests…"
                onChange={(event) => onSearch(event.target.value)}
              />
            </label>
            <NotificationBell />
          </div>
        </div>
      </div>

      <div className="rw-index-canvas">
        <section className="rw-index-toolbar" aria-label="Review list controls">
          <div className="rw-index-scope">
            <span><IconUsers size={13} /></span>
            <div><small>Team</small><strong>{teamName}</strong></div>
          </div>

          <span className="rw-index-result-count">{items.length} of {total} requests · {dueThisWeek} due this week · {filterLabel}</span>
          <div className="rw-index-filter-wrap" ref={filterMenuRef}>
            <button
              className={cn("rw-index-filter-trigger", activeFilterCount > 0 && "active")}
              type="button"
              aria-label={activeFilterCount > 0 ? `Filter requests, ${activeFilterCount} active` : "Filter requests"}
              aria-haspopup="dialog"
              aria-expanded={filtersOpen}
              aria-controls="review-request-filters"
              onClick={() => setFiltersOpen((open) => !open)}
            >
              <IconFilter size={15} />
              {activeFilterCount > 0 && <span aria-hidden="true">{activeFilterCount}</span>}
            </button>

            {filtersOpen && (
              <div className="rw-index-filter-menu" id="review-request-filters" role="dialog" aria-label="Filter review requests">
                <div className="rw-index-filter-head">
                  <div><strong>Filter requests</strong><span>Choose what to show</span></div>
                  <button type="button" onClick={clearFilters} disabled={activeFilterCount === 0}>Reset</button>
                </div>

                <fieldset className="rw-index-filter-group">
                  <legend>Status</legend>
                  <div>
                    {REVIEWER_FILTERS.map((option) => (
                      <button className={cn("rw-index-filter-option", filter === option.key && "active")} type="button" key={option.key} aria-pressed={filter === option.key} onClick={() => onFilter(option.key)}>
                        {option.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="rw-index-filter-group">
                  <legend>Due date</legend>
                  <div>
                    {URGENCY_OPTIONS.map((option) => (
                      <button className={cn("rw-index-filter-option", urgency === option.value && "active")} type="button" key={option.value} aria-pressed={urgency === option.value} onClick={() => onUrgency(option.value)}>
                        {option.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="rw-index-filter-group">
                  <legend>Risk</legend>
                  <div>
                    {RISK_OPTIONS.map((option) => (
                      <button className={cn("rw-index-filter-option", risk === option.value && "active")} type="button" key={option.value} aria-pressed={risk === option.value} onClick={() => onRisk(option.value)}>
                        {option.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="rw-index-filter-group">
                  <legend>Assignment</legend>
                  <div>
                    {ASSIGNMENT_OPTIONS.map((option) => (
                      <button className={cn("rw-index-filter-option", assignment === option.value && "active")} type="button" key={option.value} aria-pressed={assignment === option.value} onClick={() => onAssignment(option.value)}>
                        {option.label}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="rw-index-filter-group">
                  <legend>Request type</legend>
                  <div>
                    <button className={cn("rw-index-filter-option", requestType === "all" && "active")} type="button" aria-pressed={requestType === "all"} onClick={() => onRequestType("all")}>All request types</button>
                    {requestTypes.map((option) => (
                      <button className={cn("rw-index-filter-option", requestType === option && "active")} type="button" key={option} aria-pressed={requestType === option} onClick={() => onRequestType(option)}>
                        {option}
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="rw-index-filter-group">
                  <legend>Priority</legend>
                  <div>
                    {SORT_OPTIONS.map((option) => (
                      <button className={cn("rw-index-filter-option", sort === option.value && "active")} type="button" key={option.value} aria-pressed={sort === option.value} onClick={() => onSort(option.value)}>
                        {option.label}
                      </button>
                    ))}
                  </div>
                </fieldset>
              </div>
            )}
          </div>
        </section>

        <section className="rw-index-table" aria-label="My portfolio">
          <div className="rw-index-table-head" aria-hidden="true">
            <span>Request</span>
            <span>Request type</span>
            <span>Assignment</span>
            <span>Status</span>
            <span>SLA used</span>
            <span>Team due date</span>
            <span />
          </div>

          {items.length === 0 ? (
            <div className="rw-index-empty">
              <span><IconSearch size={18} /></span>
              <b>{total === 0 ? "Nothing in your team's queue." : "No requests match these filters"}</b>
              <p>{total === 0 ? "New requests appear here when a team is activated." : "Change the search, status, due date, or request type filter."}</p>
            </div>
          ) : items.map((item) => (
            <button className={cn("rw-index-row", item.slaStatus === "overdue" && "overdue")} type="button" key={item.submissionId} onClick={() => onOpen(item.submissionId)}>
              <span className="rw-index-request">
                <b>{item.label}</b>
                <small>{item.ticketId}</small>
                {item.outstandingQuestion && <em>“{item.outstandingQuestion}”</em>}
              </span>
              <span className="rw-index-team"><b>{item.requestType ?? "Governance request"}</b><small>{teamName}</small></span>
              <span><i className="rw-list-pill">{item.state === "not_started" ? "Not picked up" : "Picked up"}</i></span>
              <span><i className={cn("rw-status", item.state)}>{item.state === "decided" ? (item.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)") : REVIEW_STATE_LABEL[item.state]}</i></span>
              <span className={cn("rw-index-clock", item.slaStatus)}><IconClock size={12} /><b>{item.clockApplies ? `${item.sla.elapsedDays.toFixed(1)} of ${item.sla.slaDays} SLA days used` : "No team clock"}</b><small>{slaLabel(item)}</small></span>
              <span className="rw-index-time"><b>{item.dueAt ? formatDateTime(item.dueAt) : "No team due date"}</b><small>{item.dueAt ? slaLabel(item) : "Not applicable"}</small></span>
              <span className="rw-index-open">Open <IconArrowRight size={13} /></span>
            </button>
          ))}
        </section>

      </div>
    </div>
  );
}
