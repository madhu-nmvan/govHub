import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AppShell } from "@/shared/layout/AppShell";
import { CommandCenterHero } from "@/shared/layout/CommandCenterHero";
import { ReviewerRoleNavigation, SubmitterRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { IconPlus } from "@/shared/ui/icons";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { useRegistryEntries } from "@/shared/lib/registry";
import { START_REQUEST_LABEL } from "@/shared/lib/uiLanguage";
import { useMe, useQueue } from "@/features/review/hooks";
import { NotificationBell } from "@/features/review/NotificationBell";
import { ReviewerDashboard } from "@/features/review/workspace/ReviewerDashboard";
import {
  ReviewerCompactRequestList,
  SubmitterCompactRequestList,
  type ReviewerListFilter,
  type SubmitterListFilter,
} from "@/features/home/CompactRequestSections";
import { demoPersonaName } from "@/shared/lib/demoIdentity";

const SUBMITTER_FILTERS = new Set<SubmitterListFilter>(["all", "draft", "in_review", "needs_input", "closed"]);
const REVIEWER_FILTERS = new Set<ReviewerListFilter>(["all", "not_started", "in_progress", "waiting", "closed"]);
const EMPTY_SUBMITTER_COUNTS: Record<SubmitterListFilter, number> = {
  all: 0,
  draft: 0,
  in_review: 0,
  needs_input: 0,
  closed: 0,
};

/** The shared UXified command center for both signed-in roles. */
export function CommandCenter() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const { data: user, isLoading, isError, error, refetch } = useMe();
  const { data: queue } = useQueue();
  const [submitterCounts, setSubmitterCounts] = useState(EMPTY_SUBMITTER_COUNTS);
  const reviewerCounts = useMemo(() => {
    const items = queue?.items ?? [];
    return {
      all: items.length,
      not_started: items.filter((item) => item.state === "not_started").length,
      in_progress: items.filter((item) => item.state === "in_progress").length,
      waiting: items.filter((item) => item.state === "waiting_on_submitter").length,
      closed: items.filter((item) => item.state === "decided").length,
    };
  }, [queue?.items]);
  // Live, not a one-shot read: rows pruned by the list below (a submission
  // the server no longer has) have to disappear without a reload.
  const entries = useRegistryEntries();

  // Lets the new sidebar's "Review queue" / "#filter" links land on the right
  // spot instead of just the top of the page — e.g. jumping straight to the
  // request list section from a link built with a `#review-request-list` hash.
  useEffect(() => {
    if (!user || !location.hash) return undefined;
    const frame = window.requestAnimationFrame(() => {
      const target = document.getElementById(location.hash.slice(1));
      target?.scrollIntoView({ behavior: "auto", block: "start" });
      target?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [location.hash, user]);

  const frame = (
    children: React.ReactNode,
    sidebar: React.ReactNode = <div className="command-center-sidebar-content" />,
  ) => (
    <AppShell
      showHeader={false}
      crumb={
        <>
          <b>GovHub</b>
          <span>·</span>
          <span>Command center</span>
        </>
      }
      sidebar={sidebar}
    >
      {children}
    </AppShell>
  );

  if (isLoading) {
    return frame(<div className="cv"><LoadingBlock label="Opening your dashboard…" /></div>);
  }

  if (isError || !user) {
    // An expired session and an unreachable service are different problems
    // with different fixes, and calling both "reconnecting" sent people to
    // read server logs about a process that was perfectly healthy. The 401
    // path has already cleared the local session, so the guard is about to
    // route to login; this is the safety net for the frame in between.
    const expired = (error as { status?: number } | null)?.status === 401;
    return frame(
      <div className="cv">
        <div className="stage fade">
          <ErrorBanner
            message={expired
              ? "Your session expired. Sign in again to pick up where you left off."
              : "The local GovHub service is reconnecting."}
          />
          {expired ? (
            <button className="bk" type="button" onClick={() => navigate("/", { replace: true })}>Sign in</button>
          ) : (
            <button className="bk" type="button" onClick={() => void refetch()}>Try again</button>
          )}
        </div>
      </div>,
    );
  }

  const reviewer = user.role === "reviewer";
  const personName = demoPersonaName(user.personName);
  if (reviewer) {
    const requested = searchParams.get("filter");
    const reviewerFilter = requested && REVIEWER_FILTERS.has(requested as ReviewerListFilter)
      ? requested as ReviewerListFilter
      : "all";
    const reviewerSidebar = <ReviewerRoleNavigation
      active={location.hash === "#review-request-list" ? "queue" : requested ? reviewerFilter : "home"}
      counts={reviewerCounts}
    />;
    return frame(
      <>
        <div className="ux-command-notification"><NotificationBell /></div>
        <div className="reviewer-v2 command-dashboard-only">
          <div className="command-dashboard-scroll">
            <div className="cv ux-command-canvas">
              <div className="stage w">
                <CommandCenterHero
                  name={personName}
                  description="Review priority work from your live team queue."
                />
                <ReviewerDashboard
                  items={queue?.items ?? []}
                  reviewerName={personName}
                  showGreeting={false}
                  embedded
                />
                <ReviewerCompactRequestList
                  items={queue?.items ?? []}
                  activeFilter={reviewerFilter}
                  onFilter={(next) => navigate(next === "all" ? "/home?filter=all" : `/home?filter=${next}`)}
                />
              </div>
            </div>
          </div>
        </div>
      </>,
      reviewerSidebar,
    );
  }

  const requested = searchParams.get("filter");
  const submitterFilter = requested && SUBMITTER_FILTERS.has(requested as SubmitterListFilter)
    ? requested as SubmitterListFilter
    : "all";
  const submitterSidebar = <SubmitterRoleNavigation
    active={requested ? submitterFilter : "home"}
    counts={submitterCounts}
  />;

  return frame(
    <>
      <div className="ux-command-notification">
        <NotificationBell />
      </div>

      <div className="cv ux-command-canvas">
        <div className="stage w">
          <CommandCenterHero
            name={personName}
            description="Start a request or continue one already in progress."
            action={<button className="bk ux-command-open" type="button" onClick={() => navigate("/submissions/new")}>
              <IconPlus size={13} />{START_REQUEST_LABEL}
            </button>}
          />
          <SubmitterCompactRequestList
            entries={entries}
            activeFilter={submitterFilter}
            onFilter={(next) => navigate(`/home?filter=${next}`)}
            onCountsChange={setSubmitterCounts}
          />
        </div>
      </div>
    </>,
    submitterSidebar,
  );
}
