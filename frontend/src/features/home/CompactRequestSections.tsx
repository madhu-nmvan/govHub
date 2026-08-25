import { useEffect, useMemo, useRef, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import * as api from "@/shared/api/client";
import { useRenameSubmission } from "@/shared/api/queries";
import { ApiRequestError } from "@/shared/api/types";
import type { SessionEnvelope, SubmissionStatus } from "@/shared/api/types";
import { IconArrowRight, IconFilter, IconTrash } from "@/shared/ui/icons";
import { cn, formatAnswerValue, formatDate, formatDateTime } from "@/shared/lib/format";
import { removeRegistryEntry } from "@/shared/lib/registry";
import { useDiscardSubmission } from "@/shared/api/queries";
import type { RegistryEntry } from "@/shared/lib/registry";
import { REVIEWER_QUEUE_LABEL, REVIEW_STATE_LABEL } from "@/shared/lib/uiLanguage";
import type { QueueItem } from "@/features/review/api";
import { orderReviewerQueue } from "@/features/review/workspace/queueModel";

export type SubmitterListFilter = "all" | "draft" | "in_review" | "needs_input" | "closed";
export type ReviewerListFilter = "all" | "not_started" | "in_progress" | "waiting" | "closed";
type DueFilter = "all" | "overdue" | "seven_days" | "thirty_days" | "later" | "no_due";

type FilterableSla = {
  status: string;
  dueAt: string | null;
  remainingDays: number | null;
};

const SUBMITTER_FILTERS: Array<{ key: SubmitterListFilter; label: string }> = [
  { key: "all", label: "All" },
  { key: "draft", label: "Draft" },
  { key: "in_review", label: "In progress" },
  { key: "needs_input", label: "Needs my input" },
  { key: "closed", label: "Closed" },
];

const REVIEWER_FILTERS: Array<{ key: ReviewerListFilter; label: string }> = [
  { key: "all", label: "All" },
  { key: "not_started", label: "Not started" },
  { key: "in_progress", label: "In progress" },
  { key: "waiting", label: "Waiting on the submitter" },
  { key: "closed", label: "Decided" },
];

function submitterCategory(status?: SubmissionStatus): SubmitterListFilter {
  if (!status || status.overallStatus === "in_progress") return "draft";
  if (status.overallStatus === "in_review") {
    return status.teams.some((team) => team.status === "clarification_requested") ? "needs_input" : "in_review";
  }
  return "closed";
}

function submitterStatusLabel(status?: SubmissionStatus): string {
  if (!status || status.overallStatus === "in_progress") return "Draft";
  if (status.overallStatus === "in_review") {
    // "On hold" belongs to the Task Force Lead — only they can hold a request.
    // A pending clarification is the submitter's own action, named from their
    // side, matching the banner on the request itself.
    return status.teams.some((team) => team.status === "clarification_requested") ? "Waiting on me" : "In progress";
  }
  return "Closed";
}

function submitterRequestType(session?: SessionEnvelope): string {
  const answer = session?.state.answers.find((item) => item.questionId === "request_type");
  return answer ? formatAnswerValue(answer.value) : "Governance request";
}

function submittedAt(status?: SubmissionStatus): string | null {
  const starts = [
    status?.requestSla?.startedAt,
    ...(status?.teams.map((team) => team.sla?.startedAt) ?? []),
  ].filter((value): value is string => Boolean(value)).sort();
  return starts[0] ?? null;
}

function waitingOn(status?: SubmissionStatus): string {
  if (!status || status.overallStatus === "in_progress") return "You";
  if (status.overallStatus !== "in_review") return "—";
  if (status.teams.some((team) => team.status === "clarification_requested")) return "You";
  const reviewing = status.teams.filter((team) => team.status === "in_review");
  if (reviewing.length === 1) return reviewing[0].teamName;
  if (reviewing.length > 1) return `${reviewing.length} review teams`;
  return "Review teams";
}

function dueLabel(status?: SubmissionStatus): string {
  if (!status || status.overallStatus === "in_progress") return "Not submitted";
  if (status.overallStatus === "decided" || status.overallStatus === "discarded") return "Complete";
  return status.requestSla?.dueAt ? formatDateTime(status.requestSla.dueAt) : "Pending";
}

function matchesDueFilter(sla: FilterableSla | null | undefined, filter: DueFilter): boolean {
  if (filter === "all") return true;
  if (!sla?.dueAt || sla.remainingDays === null || sla.status === "not_applicable") return filter === "no_due";
  if (sla.status === "complete") return false;
  if (sla.status === "overdue" || sla.remainingDays < 0) return filter === "overdue";
  if (sla.remainingDays <= 7) return filter === "seven_days";
  if (sla.remainingDays <= 30) return filter === "thirty_days";
  return filter === "later";
}

export function SubmitterCompactRequestList({
  entries,
  activeFilter,
  onFilter,
  onCountsChange,
}: {
  entries: RegistryEntry[];
  activeFilter?: SubmitterListFilter;
  onFilter?: (filter: SubmitterListFilter) => void;
  onCountsChange?: (counts: Record<SubmitterListFilter, number>) => void;
}) {
  const navigate = useNavigate();
  const [localFilter, setLocalFilter] = useState<SubmitterListFilter>("all");
  const filter = activeFilter ?? localFilter;
  const [requestTypeFilter, setRequestTypeFilter] = useState("all");
  const [dueFilter, setDueFilter] = useState<DueFilter>("all");
  // Deleting a draft is a two-click confirm rather than a modal: the first
  // click arms the row for 2.5s, a second click inside that window actually
  // deletes. A modal for a throwaway draft is heavier than the action
  // deserves; no confirmation at all is how someone loses a morning's work to
  // a mis-click on a row they meant to open.
  const [armed, setArmed] = useState<string | null>(null);
  const disarm = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(disarm.current), []);
  const discard = useDiscardSubmission();

  function handleDelete(e: React.MouseEvent, submissionId: string) {
    e.stopPropagation();
    if (armed === submissionId) {
      clearTimeout(disarm.current);
      setArmed(null);
      // Drop the local pointer as well as discarding server-side. The server
      // keeps its audit row — this is a governance tool and a deletion is
      // itself a fact worth recording — but the submitter asked for it gone
      // from THEIR list, and the registry is what that list is built from.
      discard.mutate(submissionId, { onSuccess: () => removeRegistryEntry(submissionId) });
      return;
    }
    setArmed(submissionId);
    disarm.current = setTimeout(() => setArmed((id) => (id === submissionId ? null : id)), 2500);
  }
  const statuses = useQueries({
    queries: entries.map((entry) => ({
      queryKey: ["submission", entry.submissionId],
      queryFn: () => api.getSubmissionStatus(entry.submissionId),
      retry: 0,
    })),
  });
  const sessions = useQueries({
    queries: entries.map((entry) => ({
      queryKey: ["session", entry.sessionId],
      queryFn: () => api.getSession(entry.sessionId),
      retry: 0,
    })),
  });
  // Self-heal orphaned rows.
  //
  // The registry is browser-local, so it outlives the server's data: a reset,
  // a fresh database, a discarded submission — and this list keeps rendering
  // rows whose submissions are gone. They do not render as errors either;
  // status comes back undefined and `submitterCategory` reads that as "Draft /
  // Not submitted", so a deleted request looks exactly like a real unfinished
  // one and the list never empties.
  //
  // A 404 is proof the row is dead, so drop it. Any OTHER failure (offline,
  // 500, 401) is kept — a transient outage must never silently delete someone's
  // list of requests. `removeRegistryEntry` fires `agh:registry-changed`, which
  // is what re-renders the parent (see useRegistryEntries).
  useEffect(() => {
    const gone = entries
      .filter((_, i) => {
        const err = statuses[i]?.error;
        return err instanceof ApiRequestError && err.status === 404;
      })
      .map((e) => e.submissionId);
    if (gone.length) gone.forEach(removeRegistryEntry);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statuses.map((r) => r.status).join(","), entries.length]);

  const rows = entries.map((entry, index) => ({ entry, status: statuses[index]?.data, session: sessions[index]?.data }));
  const navCounts = rows.reduce<Record<SubmitterListFilter, number>>((counts, row) => {
    const category = submitterCategory(row.status);
    counts.all += 1;
    counts[category] += 1;
    return counts;
  }, { all: 0, draft: 0, in_review: 0, needs_input: 0, closed: 0 });
  const { all: allCount, closed: closedCount, draft: draftCount, in_review: inReviewCount, needs_input: needsInputCount } = navCounts;
  useEffect(() => {
    onCountsChange?.({ all: allCount, closed: closedCount, draft: draftCount, in_review: inReviewCount, needs_input: needsInputCount });
  }, [allCount, closedCount, draftCount, inReviewCount, needsInputCount, onCountsChange]);
  // Which row is being renamed, and the name being typed into it. Inline
  // rather than a modal: the row IS the thing being named, and a dialog that
  // covers it makes you rename from memory.
  const [renaming, setRenaming] = useState<string | null>(null);
  const [draftName, setDraftName] = useState("");
  const rename = useRenameSubmission();

  function beginRename(submissionId: string, current: string) {
    setRenaming(submissionId);
    setDraftName(current);
  }

  function commitRename(submissionId: string) {
    const value = draftName.trim();
    setRenaming(null);
    if (!value) return;
    rename.mutate({ submissionId, title: value });
  }
  const requestTypes = [...new Set(rows.map((row) => submitterRequestType(row.session)))].sort((a, b) => a.localeCompare(b));
  const visible = rows.filter((row) => (
    (filter === "all" || submitterCategory(row.status) === filter)
    && (requestTypeFilter === "all" || submitterRequestType(row.session) === requestTypeFilter)
    && matchesDueFilter(row.status?.requestSla, dueFilter)
  ));

  return (
    <CompactSection
      sectionId="submitter-request-list"
      title="My requests"
      subtitle="Recent governance requests"
      filters={SUBMITTER_FILTERS}
      active={filter}
      onFilter={(next) => {
        setLocalFilter(next);
        onFilter?.(next);
      }}
      action={(
        <TableFilterMenu
          requestTypes={requestTypes}
          requestType={requestTypeFilter}
          due={dueFilter}
          onRequestType={setRequestTypeFilter}
          onDue={setDueFilter}
          onClear={() => { setRequestTypeFilter("all"); setDueFilter("all"); }}
        />
      )}
    >
      {visible.length > 0 && (
        <div className="compact-request-table-head submitter" aria-hidden="true">
          <span>Request</span><span>Type</span><span>Submitted</span><span>Status</span><span>Waiting on</span><span>Due</span><span /><span />
        </div>
      )}
      {visible.length === 0 ? (
        <CompactEmpty text={entries.length === 0
          ? "You have not raised a governance request yet. Start one and the hub will read your solution documents and answer what it can."
          : "No requests in this view."} />
      ) : visible.map(({ entry, status, session }) => {
        const category = submitterCategory(status);
        const open = () => navigate(`/sessions/${entry.sessionId}`, { state: { submissionId: entry.submissionId } });
        const submitted = submittedAt(status);
        const requestType = submitterRequestType(session);
        const owner = waitingOn(status);
        // The server's name wins: it is written from the documents and is what
        // the REVIEWER sees. `entry.label` is this browser's local fallback,
        // used until a document has been read.
        const displayName = (status?.title ?? "").trim() || entry.label;
        return (
          <div
            className="compact-request-row submitter"
            key={entry.submissionId}
            role="link"
            tabIndex={0}
            onClick={open}
            onKeyDown={(event) => {
              // Only when the ROW itself has focus — an inner control handles
              // its own keys, and this must not swallow them.
              if (event.currentTarget !== event.target) return;
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                open();
              }
            }}
          >
            {renaming === entry.submissionId ? (
              <span className="compact-request-copy compact-request-rename" onClick={(event) => event.stopPropagation()}>
                <input
                  autoFocus
                  value={draftName}
                  aria-label={`Rename ${displayName}`}
                  onChange={(event) => setDraftName(event.target.value)}
                  onBlur={() => commitRename(entry.submissionId)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") commitRename(entry.submissionId);
                    if (event.key === "Escape") setRenaming(null);
                  }}
                />
              </span>
            ) : (
              <button className="compact-request-copy compact-request-open" type="button" onClick={(event) => { event.stopPropagation(); open(); }}>
                <b>{displayName}</b><small>{entry.ticketId ?? status?.ticketId ?? `Draft · updated ${formatDateTime(entry.lastOpenedAt)}`}</small>
              </button>
            )}
            <span className="compact-request-cell" title={requestType}>{requestType}</span>
            <span className="compact-request-cell">{submitted ? formatDateTime(submitted) : "Not submitted"}</span>
            <span className={cn("compact-request-state", category)}>{submitterStatusLabel(status)}</span>
            <span className="compact-request-cell" title={owner}>{owner}</span>
            <span className="compact-request-cell compact-request-due">{dueLabel(status)}</span>
            {category === "closed" ? (
              <button className="compact-request-copy-action" type="button">Copy to a new request</button>
            ) : category === "draft" ? (
              // Drafts only. Once a request is submitted, real governance teams
              // have it in their queue — making it vanish from the submitter's
              // list would be a lie about what the rest of the organisation can
              // still see. Those get withdrawn from inside the request instead.
              //
              // Resume is named, not implied. Clicking the row already reopened
              // the draft, but nothing on the row said so, so the only labelled
              // action on an unfinished request was Delete.
              // ONE grid child, not two. The row declares seven columns and a
              // draft is the only category with two actions — as bare
              // siblings they made eight children, so Delete wrapped onto a
              // second grid line and every draft row rendered ~96px tall
              // instead of 25px, with the button stretched across the column.
              <span className="compact-request-actions">
              <button className="compact-request-resume" type="button" onClick={open}>Resume</button>
              <button
                className={cn("compact-request-delete", armed === entry.submissionId && "armed")}
                type="button"
                onClick={(e) => handleDelete(e, entry.submissionId)}
                disabled={discard.isPending}
                aria-label={armed === entry.submissionId ? `Confirm delete ${entry.label}` : `Delete draft ${entry.label}`}
                title={armed === entry.submissionId ? "Click again to delete this draft" : "Delete this draft"}
              >
                <IconTrash size={12} />
                {armed === entry.submissionId ? "Sure?" : "Delete"}
              </button>
              </span>
            ) : (
              // A live request's labelled action is "where is it?", not
              // "resume" — the answering is done, the waiting is not. Clicking
              // the row still opens the workspace; this opens the status page.
              <button
                className="compact-request-resume"
                type="button"
                onClick={(event) => { event.stopPropagation(); navigate(`/requests/${entry.submissionId}`); }}
              >
                View status
              </button>
            )}
            {/* Rename lives on the row because the row is the only place a
                request is ambiguous — a list of four "Draft request"s is
                exactly where you need to say which is which. Allowed after
                submission too: a name is not part of the reviewed package. */}
            <button
              className="compact-request-rename-action"
              type="button"
              title="Rename this request"
              aria-label={`Rename ${displayName}`}
              onClick={(event) => { event.stopPropagation(); beginRename(entry.submissionId, displayName); }}
            >
              ⋮
            </button>
            <button className="compact-request-arrow" type="button" onClick={(event) => { event.stopPropagation(); open(); }} aria-label={`Open ${displayName}`}><IconArrowRight size={12} /></button>
          </div>
        );
      })}
    </CompactSection>
  );
}

function reviewerMatches(item: QueueItem, filter: ReviewerListFilter): boolean {
  if (filter === "all") return true;
  if (filter === "waiting") return item.state === "waiting_on_submitter";
  if (filter === "closed") return item.state === "decided";
  return item.state === filter;
}

function reviewerStateLabel(item: QueueItem): string {
  if (item.state !== "decided") return REVIEW_STATE_LABEL[item.state];
  return item.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)";
}

function reviewerRequestSlaUsage(item: QueueItem): string {
  const sla = item.requestSla;
  if (!sla || sla.totalDays <= 0) return "Not available";
  return `${sla.elapsedDays.toFixed(1)} / ${sla.totalDays.toFixed(0)} days`;
}

function reviewerRequestDue(item: QueueItem): string {
  if (item.requestSla?.status === "complete") return "Complete";
  return item.requestSla?.dueAt ? formatDate(item.requestSla.dueAt) : "Pending";
}

export function ReviewerCompactRequestList({
  items,
  activeFilter,
  onFilter,
}: {
  items: QueueItem[];
  activeFilter?: ReviewerListFilter;
  onFilter?: (filter: ReviewerListFilter) => void;
}) {
  const navigate = useNavigate();
  const [localFilter, setLocalFilter] = useState<ReviewerListFilter>("all");
  const filter = activeFilter ?? localFilter;
  const [requestTypeFilter, setRequestTypeFilter] = useState("all");
  const [dueFilter, setDueFilter] = useState<DueFilter>("all");
  const ordered = useMemo(() => orderReviewerQueue(items), [items]);
  const requestTypes = useMemo(
    () => [...new Set(items.map((item) => item.requestType ?? "Governance request"))].sort((a, b) => a.localeCompare(b)),
    [items],
  );
  const visible = ordered.filter((item) => (
    reviewerMatches(item, filter)
    && (requestTypeFilter === "all" || (item.requestType ?? "Governance request") === requestTypeFilter)
    && matchesDueFilter(item.requestSla, dueFilter)
  ));

  return (
    <CompactSection
      sectionId="review-request-list"
      title={REVIEWER_QUEUE_LABEL}
      subtitle="Requests currently assigned to your portfolio"
      filters={REVIEWER_FILTERS}
      active={filter}
      onFilter={(next) => {
        setLocalFilter(next);
        onFilter?.(next);
      }}
      action={(
        <TableFilterMenu
          requestTypes={requestTypes}
          requestType={requestTypeFilter}
          due={dueFilter}
          onRequestType={setRequestTypeFilter}
          onDue={setDueFilter}
          onClear={() => { setRequestTypeFilter("all"); setDueFilter("all"); }}
        />
      )}
    >
      {visible.length > 0 && (
        <div className="compact-request-table-head reviewer" aria-hidden="true">
          <span>Request</span><span>Request type</span><span>Days used / total SLA</span><span>Request due</span><span>Picked up by</span><span>Status</span><span />
        </div>
      )}
      {visible.length === 0 ? (
        <CompactEmpty text={items.length === 0
          ? "Nothing in your portfolio. New requests appear here when a team is activated."
          : "No requests in this view."} />
      ) : visible.map((item) => {
        const open = () => navigate(`/review/${item.submissionId}`);
        return (
          <div
            className="compact-request-row reviewer"
            key={item.submissionId}
            role="link"
            tabIndex={0}
            onClick={open}
            onKeyDown={(event) => {
              // Only when the ROW itself has focus — an inner control handles
              // its own keys, and this must not swallow them.
              if (event.currentTarget !== event.target) return;
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                open();
              }
            }}
          >
            <button className="compact-request-copy compact-request-open" type="button" onClick={(event) => { event.stopPropagation(); open(); }}>
              <b>{item.label}</b><small>{item.ticketId}</small>
            </button>
            <span className="compact-request-cell" title={item.requestType ?? "Governance request"}>{item.requestType ?? "Governance request"}</span>
            <span className="compact-request-cell compact-request-sla-usage">{reviewerRequestSlaUsage(item)}</span>
            <span className="compact-request-cell compact-request-due">{reviewerRequestDue(item)}</span>
            <span className="compact-request-cell" title={item.claimedByName ?? "Not picked up"}>{item.claimedByName ?? "Not picked up"}</span>
            <span className={cn("compact-request-state", item.state)}>{reviewerStateLabel(item)}</span>
            <button className="compact-request-arrow" type="button" onClick={(event) => { event.stopPropagation(); open(); }} aria-label={`Open ${item.label}`}><IconArrowRight size={12} /></button>
          </div>
        );
      })}
    </CompactSection>
  );
}

function CompactSection<K extends string>({
  sectionId,
  title,
  subtitle,
  filters,
  active,
  onFilter,
  action,
  children,
}: {
  sectionId: string;
  title: string;
  subtitle: string;
  filters: Array<{ key: K; label: string }>;
  active: K;
  onFilter: (filter: K) => void;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="compact-request-section" id={sectionId} tabIndex={-1}>
      <header>
        <div><h2>{title}</h2><p>{subtitle}</p></div>
        {action}
      </header>
      <nav aria-label={`Filter ${title}`}>
        {filters.map((filter) => (
          <button type="button" className={active === filter.key ? "active" : ""} aria-pressed={active === filter.key} key={filter.key} onClick={() => onFilter(filter.key)}>{filter.label}</button>
        ))}
      </nav>
      <div className="compact-request-rows">{children}</div>
    </section>
  );
}

function TableFilterMenu({
  requestTypes,
  requestType,
  due,
  onRequestType,
  onDue,
  onClear,
}: {
  requestTypes: string[];
  requestType: string;
  due: DueFilter;
  onRequestType: (value: string) => void;
  onDue: (value: DueFilter) => void;
  onClear: () => void;
}) {
  const activeCount = Number(requestType !== "all") + Number(due !== "all");
  return (
    <details className={cn("compact-table-filter", activeCount > 0 && "active")}>
      <summary aria-label="Filter table" title="Filter table">
        <IconFilter size={14} />
        {activeCount > 0 && <span aria-label={`${activeCount} active filters`}>{activeCount}</span>}
      </summary>
      <div className="compact-table-filter-menu">
        <div className="compact-table-filter-heading">
          <b>Filter requests</b>
          {activeCount > 0 && <button type="button" onClick={onClear}>Clear</button>}
        </div>
        <label>
          <span>Request type</span>
          <select value={requestType} onChange={(event) => onRequestType(event.target.value)}>
            <option value="all">All request types</option>
            {requestTypes.map((type) => <option value={type} key={type}>{type}</option>)}
          </select>
        </label>
        <label>
          <span>Request due</span>
          <select value={due} onChange={(event) => onDue(event.target.value as DueFilter)}>
            <option value="all">Any due date</option>
            <option value="overdue">Overdue</option>
            <option value="seven_days">0–7 days remaining</option>
            <option value="thirty_days">8–30 days remaining</option>
            <option value="later">More than 30 days</option>
            <option value="no_due">No due date</option>
          </select>
        </label>
      </div>
    </details>
  );
}

function CompactEmpty({ text }: { text: string }) {
  return <div className="compact-request-empty">{text}</div>;
}
