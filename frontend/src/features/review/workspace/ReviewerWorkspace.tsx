import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AppShell } from "@/shared/layout/AppShell";
import { ReviewerRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { useMe, useQueue } from "@/features/review/hooks";
import { ReviewerDetail } from "@/features/review/workspace/ReviewerDetail";
import { ReviewerRequestList } from "@/features/review/workspace/ReviewerRequestList";
import { REVIEWER_QUEUE_LABEL } from "@/shared/lib/uiLanguage";
import {
  matchesRequestType,
  matchesEngagement,
  matchesRisk,
  matchesReviewerFilter,
  matchesUrgency,
  orderReviewerQueue,
  REVIEWER_FILTERS,
  sortReviewerQueue,
  type EngagementFilter,
  type RiskFilter,
  type ReviewerFilter,
  type ReviewerSort,
  type UrgencyFilter,
} from "@/features/review/workspace/queueModel";

/**
 * Demo-derived reviewer presentation over the existing reviewer API.
 * Everything in this folder can be removed as a unit; ReviewerRoute retains
 * the original queue and request screens as the fallback implementation.
 */
export function ReviewerWorkspace({ embedded = false }: { embedded?: boolean }) {
  const navigate = useNavigate();
  const { submissionId } = useParams();
  const [searchParams] = useSearchParams();
  const { data: me } = useMe();
  const { data, isLoading, isError, error } = useQueue();
  const [urgency, setUrgency] = useState<UrgencyFilter>("all");
  const [risk, setRisk] = useState<RiskFilter>("all");
  const [assignment, setAssignment] = useState<EngagementFilter>("all");
  const [requestType, setRequestType] = useState("all");
  const [sort, setSort] = useState<ReviewerSort>("due");
  const [search, setSearch] = useState("");

  const requestedFilter = searchParams.get("filter");
  const normalizedFilter = requestedFilter === "decided" || requestedFilter === "archived"
    ? "closed"
    : requestedFilter;
  const filter = REVIEWER_FILTERS.some((entry) => entry.key === normalizedFilter)
    ? normalizedFilter as ReviewerFilter
    : "all";

  const all = useMemo(() => orderReviewerQueue(data?.items ?? []), [data?.items]);
  const requestTypes = useMemo(
    () => [...new Set(all.map((item) => item.requestType ?? "Governance request"))].sort(),
    [all],
  );
  const visible = useMemo(() => {
    const query = search.trim().toLowerCase();
    const filtered = all.filter((item) => {
      if (
        !matchesReviewerFilter(item, filter)
        || !matchesUrgency(item, urgency)
        || !matchesRisk(item, risk)
        || !matchesEngagement(item, assignment)
        || !matchesRequestType(item, requestType)
      ) return false;
      return !query || `${item.ticketId} ${item.label} ${item.requestType ?? ""} ${item.riskTier}`.toLowerCase().includes(query);
    });
    return sortReviewerQueue(filtered, sort, data?.teamName ?? me?.teamName ?? "My team");
  }, [all, assignment, data?.teamName, filter, me?.teamName, requestType, risk, search, sort, urgency]);
  const navCounts = useMemo(() => ({
    all: all.length,
    not_started: all.filter((item) => item.state === "not_started").length,
    in_progress: all.filter((item) => item.state === "in_progress").length,
    waiting: all.filter((item) => item.state === "waiting_on_submitter").length,
    closed: all.filter((item) => item.state === "decided").length,
  }), [all]);

  const selectFilter = (next: string) => {
    const base = "/home";
    if (next === "all") {
      navigate(base);
      return;
    }
    navigate(`${base}?filter=${next}`);
  };

  const shell = (children: React.ReactNode) => (
    <AppShell
      showHeader={false}
      crumb={<><b>Review</b><span>·</span><span>{data?.teamName ?? me?.teamName ?? REVIEWER_QUEUE_LABEL}</span></>}
      sidebar={<ReviewerRoleNavigation active={submissionId ? "queue" : filter} counts={navCounts} />}
    >
      <div className="reviewer-v2">{children}</div>
    </AppShell>
  );

  const frame = (children: React.ReactNode) => embedded
    ? <div className="reviewer-v2 command-review-index">{children}</div>
    : shell(children);

  if (isLoading) {
    return frame(<div className="rw-loading"><LoadingBlock label="Opening your requests…" /></div>);
  }
  if (isError) {
    return frame(<div className="rw-loading"><ErrorBanner message={(error as Error)?.message ?? "Could not load your requests."} /></div>);
  }
  if (!me?.teamId) {
    return frame(
      <div className="rw-loading">
        <div className="rw-empty"><b>This account does not have a reviewer team.</b><span>Sign in with an assigned reviewer account to open this workspace.</span></div>
      </div>,
    );
  }

  return frame(
    submissionId ? (
      <main className="rw-workspace rw-workspace-focused">
        <ReviewerDetail key={submissionId} submissionId={submissionId} item={all.find((entry) => entry.submissionId === submissionId)} />
      </main>
    ) : (
      <main className="rw-workspace rw-workspace-index">
        {embedded && (
          <nav className="command-status-tabs reviewer-status-tabs" aria-label="Filter review requests">
            {REVIEWER_FILTERS.map((entry) => (
              <button
                type="button"
                className={filter === entry.key ? "active" : ""}
                key={entry.key}
                onClick={() => selectFilter(entry.key)}
              >
                {entry.label}<span>{all.filter(entry.match).length}</span>
              </button>
            ))}
          </nav>
        )}
        <ReviewerRequestList
          items={visible}
          total={all.length}
          dueThisWeek={data?.dueThisWeek ?? 0}
          teamName={data?.teamName ?? me.teamName ?? "My team"}
          filter={filter}
          search={search}
          urgency={urgency}
          risk={risk}
          assignment={assignment}
          requestType={requestType}
          requestTypes={requestTypes}
          sort={sort}
          onSearch={setSearch}
          onFilter={(value) => selectFilter(value)}
          onUrgency={setUrgency}
          onRisk={setRisk}
          onAssignment={setAssignment}
          onRequestType={setRequestType}
          onSort={setSort}
          onOpen={(id) => navigate(`/review/${id}`)}
        />
      </main>
    ),
  );
}
