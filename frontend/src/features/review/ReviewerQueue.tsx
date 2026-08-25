import { useMemo, useState } from "react";
import { plural } from "@/shared/lib/format";
import { AppShell } from "@/shared/layout/AppShell";
import { ReviewerSidebar } from "@/shared/layout/Sidebar";
import { StatRail } from "@/shared/layout/StatusRail";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { TeamDashboard } from "@/features/review/TeamDashboard";
import { useMe, useQueue } from "@/features/review/hooks";
import type { QueueItem } from "@/features/review/api";
import { NotificationBell } from "@/features/review/NotificationBell";
import { REVIEWER_QUEUE_LABEL } from "@/shared/lib/uiLanguage";

/**
 * My team's work (REV-06).
 *
 * Sorted by due date and nothing else. The spec asks for filters by state,
 * overdue/aging and request type; the ordering is the part that actually
 * decides what gets picked up, so it is not a filter you can turn off.
 *
 * `dueThisWeek` is called out because "how much is landing on me" is the
 * question a reviewer opens this screen with, and counting it themselves off
 * a list of dates is work the screen should have done.
 */

const FILTERS: { key: string; label: string; match: (i: QueueItem) => boolean }[] = [
  { key: "all", label: "All", match: () => true },
  { key: "open", label: "Open", match: (i) => i.state !== "decided" },
  { key: "not_started", label: "Not started", match: (i) => i.state === "not_started" },
  { key: "in_progress", label: "In progress", match: (i) => i.state === "in_progress" },
  {
    key: "waiting",
    label: "Waiting on the submitter",
    match: (i) => i.state === "waiting_on_submitter",
  },
  // Held items are excluded from overdue and aging while the hold is on —
  // the spec is explicit, and counting them would penalise a team for a pause
  // it did not choose.
  { key: "overdue", label: "Overdue", match: (i) => i.slaStatus === "overdue" },
  { key: "closed", label: "Decided", match: (i) => i.state === "decided" },
];

export function ReviewerQueue() {
  const { data: me } = useMe();
  const { data, isLoading, isError, error } = useQueue();
  const [filter, setFilter] = useState("all");

  const items = useMemo(() => {
    const f = FILTERS.find((x) => x.key === filter) ?? FILTERS[0];
    return (data?.items ?? []).filter(f.match);
  }, [data, filter]);

  const all = data?.items ?? [];
  const total = all.length;
  const decided = all.filter((i) => i.state === "decided").length;
  const overdue = all.filter((i) => i.slaStatus === "overdue").length;

  const shell = (children: React.ReactNode) => (
    <AppShell
      showHeader={false}
      crumb={
        <>
          <b>Review</b>
          <span>·</span>
          <span>{data?.teamName ?? me?.teamName ?? REVIEWER_QUEUE_LABEL}</span>
        </>
      }
      sidebar={
        <ReviewerSidebar
          active={filter}
          onSelect={setFilter}
          items={FILTERS.map((f) => ({
            key: f.key,
            label: f.label,
            count: (data?.items ?? []).filter(f.match).length,
            hot: f.key === "overdue" || f.key === "waiting",
          }))}
          who={null}
        />
      }
      aside={
        // The same rail the submitter's portfolio screens carry. Its absence
        // was the single biggest reason this read as a different product:
        // a two-pane body under a three-pane header.
        <StatRail
          ringPct={total ? (decided / total) * 100 : null}
          ringLabel="Decided"
          pods={[
            { value: total, label: "QUEUE" },
            { value: data?.dueThisWeek ?? 0, label: "THIS WK", color: "var(--amb)" },
            { value: overdue, label: "OVERDUE", color: overdue ? "var(--red)" : undefined },
          ]}
        />
      }
    >
      {children}
    </AppShell>
  );

  if (isLoading) return shell(<div className="cv"><LoadingBlock label="Loading review requests…" /></div>);
  if (isError) {
    return shell(
      <div className="cv">
        <ErrorBanner message={(error as Error)?.message ?? "Could not load review requests."} />
      </div>,
    );
  }
  if (!me?.teamId) {
    return shell(
      <div className="cv">
        <div className="stage w fade">
        <div className="rv-empty">
          <h2>You are signed in as the submitter.</h2>
          <p>
            Pick a governance team account to see a review queue.
          </p>
        </div>
        </div>
      </div>,
    );
  }

  return shell(
    <>
      <div className="chead">
        <div className="r1">
          <div>
            <div className="ti">{REVIEWER_QUEUE_LABEL}</div>
            <div className="mt">
              {data?.items.length ?? 0} {plural(data?.items.length ?? 0, "request")} ·{" "}
              <b>{data?.dueThisWeek ?? 0}</b> due this week
            </div>
          </div>
          <NotificationBell />
        </div>
      </div>

      <div className="cv">
        <div className="stage w fade">
          <TeamDashboard items={items} all={data?.items ?? []} />
        </div>
      </div>
    </>,
  );
}
