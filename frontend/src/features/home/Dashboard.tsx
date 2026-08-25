import { useEffect, useRef, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import * as api from "@/shared/api/client";
import type { SubmissionStatus } from "@/shared/api/types";
import { ApiRequestError } from "@/shared/api/types";
import { useDiscardSubmission } from "@/shared/api/queries";
import { AppShell } from "@/shared/layout/AppShell";
import { DashboardSidebar } from "@/shared/layout/Sidebar";
import type { DashboardFilter } from "@/shared/layout/Sidebar";
import {
  IconAlert,
  IconArrowRight,
  IconCheck,
  IconDraft,
  IconPlus,
  IconSearch,
  IconTrash,
  IconX,
} from "@/shared/ui/icons";
import { cn, formatDateTime, formatRelativeTime, plural } from "@/shared/lib/format";
import { listRegistryEntries, removeRegistryEntry } from "@/shared/lib/registry";
import type { RegistryEntry } from "@/shared/lib/registry";
import { CLOSED_REQUESTS_LABEL, START_REQUEST_LABEL } from "@/shared/lib/uiLanguage";
import { EmptyState, LoadingBlock } from "@/shared/ui/Feedback";

interface Categorized {
  entry: RegistryEntry;
  filter: DashboardFilter;
  closedOutcome: "approved" | "rejected" | "withdrawn" | null;
  status?: SubmissionStatus;
  loading: boolean;
  errored: boolean;
}

function classify(status: SubmissionStatus | undefined): DashboardFilter {
  if (!status) return "draft";
  if (status.overallStatus === "in_progress") return "draft";
  if (status.overallStatus === "in_review") {
    return status.teams.some((t) => t.status === "clarification_requested") ? "needsmyinput" : "inreview";
  }
  return "closed";
}

function closedOutcome(status: SubmissionStatus | undefined): Categorized["closedOutcome"] {
  if (!status) return null;
  if (status.overallStatus === "discarded") return "withdrawn";
  if (status.overallStatus !== "decided") return null;
  return status.teams.some((team) => team.status === "rejected") ? "rejected" : "approved";
}

export function Dashboard({ embedded = false }: { embedded?: boolean }) {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedFilter = searchParams.get("filter");
  const normalizedFilter = ["approved", "rejected", "withdrawn", "archived"].includes(requestedFilter ?? "")
    ? "closed"
    : requestedFilter;
  const initialFilter: DashboardFilter = ["all", "draft", "inreview", "needsmyinput", "closed"].includes(normalizedFilter ?? "")
    ? normalizedFilter as DashboardFilter
    : "all";
  const [filter, setFilter] = useState<DashboardFilter>(initialFilter);
  const [search, setSearch] = useState("");
  const [feedback, setFeedback] = useState<"helpful" | "not-helpful" | null>(null);
  // State, not a bare read: pruning an orphaned row has to re-render the list
  // it was pruned from.
  const [entries, setEntries] = useState(listRegistryEntries);

  // Delete-draft is a two-click confirm, not a modal: the first click arms it
  // for 2.5s, the second within that window actually discards.
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const disarmTimer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(disarmTimer.current), []);
  const discardMutation = useDiscardSubmission();

  function handleDeleteClick(e: React.MouseEvent, submissionId: string) {
    e.stopPropagation();
    if (confirmingId === submissionId) {
      clearTimeout(disarmTimer.current);
      setConfirmingId(null);
      discardMutation.mutate(submissionId);
      return;
    }
    setConfirmingId(submissionId);
    disarmTimer.current = setTimeout(
      () => setConfirmingId((cur) => (cur === submissionId ? null : cur)),
      2500,
    );
  }

  const statusResults = useQueries({
    queries: entries.map((e) => ({
      queryKey: ["submission", e.submissionId],
      queryFn: () => api.getSubmissionStatus(e.submissionId),
      retry: 0,
    })),
  });

  // Self-heal orphaned rows.
  //
  // The registry is browser-local, so it outlives the server's data: a reset,
  // a fresh database, a discarded submission, and the dashboard is left
  // listing rows whose submissions are gone, each one reporting "could not
  // reach the server for status". That message is also wrong — the server
  // answered perfectly well, and what it said was 404.
  //
  // A 404 is proof the row is dead, so drop it. Any OTHER failure (offline,
  // 500) is kept: a transient outage must never silently delete someone's
  // list of requests.
  useEffect(() => {
    const gone = entries
      .filter((_, i) => {
        const err = statusResults[i]?.error;
        return err instanceof ApiRequestError && err.status === 404;
      })
      .map((e) => e.submissionId);
    if (gone.length) {
      gone.forEach(removeRegistryEntry);
      setEntries(listRegistryEntries());
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusResults.map((r) => r.status).join(",")]);

  const categorized: Categorized[] = entries.map((entry, i) => {
    const result = statusResults[i];
    return {
      entry,
      status: result?.data,
      filter: classify(result?.data),
      closedOutcome: closedOutcome(result?.data),
      loading: result?.isLoading ?? false,
      errored: result?.isError ?? false,
    };
  });

  const counts: Record<DashboardFilter, number> = {
    all: categorized.length,
    draft: categorized.filter((c) => c.filter === "draft").length,
    inreview: categorized.filter((c) => c.filter === "inreview").length,
    needsmyinput: categorized.filter((c) => c.filter === "needsmyinput").length,
    closed: categorized.filter((c) => c.filter === "closed").length,
  };

  const q = search.trim().toLowerCase();
  const visible = categorized.filter((c) => {
    if (filter !== "all" && c.filter !== filter) return false;
    if (!q) return true;
    return (
      c.entry.label.toLowerCase().includes(q) ||
      c.entry.submissionId.toLowerCase().includes(q) ||
      (c.entry.ticketId ?? "").toLowerCase().includes(q)
    );
  });

  const needs = visible.filter((c) => c.filter === "needsmyinput");
  const inReview = visible.filter((c) => c.filter === "inreview");
  const drafts = visible.filter((c) => c.filter === "draft");
  const closed = visible.filter((c) => c.filter === "closed");

  const titles: Record<DashboardFilter, string> = {
    all: "My requests",
    draft: "Draft",
    inreview: "In review",
    needsmyinput: "On hold",
    closed: CLOSED_REQUESTS_LABEL,
  };

  const anyLoading = statusResults.some((r) => r.isLoading);

  function selectFilter(next: DashboardFilter) {
    setFilter(next);
    setSearchParams(next === "all" ? {} : { filter: next }, { replace: true });
  }

  const content = (
    <>
      {embedded && (
        <nav className="command-status-tabs" aria-label="Filter my requests">
          {([
            ["all", "All requests"],
            ["draft", "Draft"],
            ["inreview", "In review"],
            ["needsmyinput", "On hold"],
            ["closed", CLOSED_REQUESTS_LABEL],
          ] as Array<[DashboardFilter, string]>).map(([key, text]) => (
            <button
              type="button"
              className={filter === key ? "active" : ""}
              key={key}
              onClick={() => selectFilter(key)}
            >
              {text}<span>{counts[key]}</span>
            </button>
          ))}
        </nav>
      )}
      <div className="chead">
        <div className="r1">
          <div>
            <div className="ti">{titles[filter]}</div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div className="srch">
              <IconSearch />
              <input
                placeholder="Search requests…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <button className="bk" onClick={() => navigate("/submissions/new")}>
              <IconPlus />
              {START_REQUEST_LABEL}
            </button>
          </div>
        </div>
      </div>
      <div className="cv">
        <div className="stage w fade">
          {entries.length === 0 && (
            <EmptyState>
              You have not raised a governance request yet. Start one and the hub will read your
              solution documents and answer what it can.{" "}
              <a
                onClick={() => navigate("/submissions/new")}
                style={{ color: "var(--vio)", cursor: "pointer" }}
              >
                {START_REQUEST_LABEL}
              </a>
              .
            </EmptyState>
          )}

          {entries.length > 0 && anyLoading && categorized.every((c) => c.loading) && (
            <LoadingBlock label="Loading your requests…" />
          )}

          {(needs.length > 0 || inReview.length > 0) && <div className="dsec">In progress</div>}

          {needs.length > 0 && (
            <>
              <div className="dsub">On hold — waiting on you</div>
              {needs.map((c) => {
                const asking = c.status?.teams.filter((t) => t.status === "clarification_requested").length ?? 0;
                return (
                  <div
                    className="hero"
                    style={{ marginBottom: 8, cursor: "pointer" }}
                    key={c.entry.submissionId}
                    onClick={() => navigate(`/sessions/${c.entry.sessionId}`)}
                  >
                    <div className="ic">
                      <IconAlert size={15} />
                    </div>
                    <div className="bd3">
                      <div className="t1">{c.entry.label}</div>
                      <div className="who2">
                        {asking} review {plural(asking, "team")} waiting for your answer. The
                        request is with you until you reply.
                      </div>
                      <div className="request-row-facts">
                        <span>Governance request</span>
                        <span>In review</span>
                        <span>On hold</span>
                        <span>Request-level due date pending</span>
                      </div>
                    </div>
                    <button className="bk">
                      Answer now
                      <IconArrowRight size={13} />
                    </button>
                  </div>
                );
              })}
            </>
          )}

          {inReview.length > 0 && (
            <>
              <div className="dsub">With review teams</div>
              {inReview.map((c) => {
                // Informed teams are excluded from BOTH halves. They never
                // decide, so counting them in the denominator makes a fully
                // approved request read as 9/13 forever.
                const deciding = (c.status?.teams ?? []).filter((t) => t.status !== "informed");
                const total = deciding.length;
                const decided = deciding.filter(
                  (t) => t.status === "approved" || t.status === "conditions" || t.status === "rejected",
                ).length;
                return (
                  <div
                    className="flight"
                    key={c.entry.submissionId}
                    onClick={() => navigate(`/sessions/${c.entry.sessionId}`)}
                  >
                    <div className="r1">
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div className="t">{c.entry.label}</div>
                        <div className="meta">
                          Governance request · started {formatDateTime(c.entry.createdAt)} · In review
                        </div>
                        <div className="request-row-facts">
                          <span>{total - decided} {plural(total - decided, "review team")} still working</span>
                          <span>Waiting on review teams</span>
                          <span>Request-level due date pending</span>
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div style={{ fontSize: 18, fontWeight: 600 }}>
                          {decided}
                          <span style={{ color: "var(--ink4)", fontWeight: 500 }}>/{total}</span>
                        </div>
                        <div style={{ fontSize: 14, color: "var(--ink2)", marginTop: 1 }}>decided</div>
                      </div>
                    </div>
                    <div className="pips">
                      {deciding.map((t) => (
                        <i
                          key={t.teamId}
                          className={
                            t.status === "approved" || t.status === "conditions" || t.status === "rejected"
                              ? "ok"
                              : "wait"
                          }
                        />
                      ))}
                    </div>
                  </div>
                );
              })}
            </>
          )}

          {drafts.length > 0 && (
            <>
              <div className="dsec">
                Draft<s>· continue where you left off</s>
              </div>
              {drafts.map((c) => (
                <div
                  className="dcard"
                  key={c.entry.submissionId}
                  onClick={() =>
                    navigate(`/sessions/${c.entry.sessionId}`, {
                      state: { submissionId: c.entry.submissionId },
                    })
                  }
                >
                  <div className="dcard-ic">
                    <IconDraft size={15} />
                  </div>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 16, fontWeight: 600 }}>{c.entry.label}</div>
                    <div style={{ fontSize: 14, color: "var(--ink2)", marginTop: 2 }}>
                      Governance request · Draft · saved {formatRelativeTime(c.entry.lastOpenedAt)}
                      {c.errored ? " · status unavailable" : ""}
                    </div>
                    <div className="request-row-facts"><span>Not submitted</span><span>Due date starts after you submit</span></div>
                    {discardMutation.isError &&
                      discardMutation.variables === c.entry.submissionId &&
                      !(
                        discardMutation.error instanceof ApiRequestError &&
                        discardMutation.error.status === 404
                      ) && (
                        <div style={{ fontSize: 14, color: "var(--red)", marginTop: 2 }}>
                          Couldn't delete this —{" "}
                          {discardMutation.error instanceof Error
                            ? discardMutation.error.message
                            : "unknown error"}
                          . Try again.
                        </div>
                      )}
                  </div>
                  <button
                    className={cn("del", confirmingId === c.entry.submissionId && "confirm")}
                    title={confirmingId === c.entry.submissionId ? undefined : "Delete draft"}
                    onClick={(e) => handleDeleteClick(e, c.entry.submissionId)}
                  >
                    <IconTrash size={13} />
                    {confirmingId === c.entry.submissionId && "Delete?"}
                  </button>
                  <button className="bk">
                    Continue
                    <IconArrowRight size={13} />
                  </button>
                </div>
              ))}
            </>
          )}

          {closed.length > 0 && (
            <>
              <div className="dsec">{CLOSED_REQUESTS_LABEL}</div>
              {closed.map((c) => {
                const outcome = c.closedOutcome ?? "approved";
                const ok = outcome === "approved";
                const withdrawn = outcome === "withdrawn";
                const conditions = c.status?.teams.filter((t) => t.status === "conditions").length ?? 0;
                const rejectedTeam = c.status?.teams.find((t) => t.status === "rejected");
                return (
                  <div
                    className="drow"
                    key={c.entry.submissionId}
                    onClick={() => navigate(`/sessions/${c.entry.sessionId}`)}
                  >
                    <div className={cn("drow-ic", ok ? "ok" : withdrawn ? "withdrawn" : "no")}>
                      {ok ? <IconCheck size={12} /> : <IconX size={12} />}
                    </div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="t">{c.entry.label}</div>
                      <div className="sub2">
                        Governance request · last opened {formatDateTime(c.entry.lastOpenedAt)} ·{" "}
                        {withdrawn
                          ? "withdrawn by submitter"
                          : ok
                          ? conditions
                            ? `${conditions} ${plural(conditions, "condition")} attached`
                            : "no conditions"
                          : (rejectedTeam?.decisionRationale ?? "rejected")}
                      </div>
                    </div>
                    <span className={cn("bd", ok ? "d-ok" : withdrawn ? "d-gy" : "d-rd")}>
                      <span className="dot" />
                      {ok ? "Closed complete" : withdrawn ? "Withdrawn" : "Closed incomplete"}
                    </span>
                    <button
                      className="copy-request-action"
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation();
                        navigate("/submissions/new", { state: { copyFrom: c.entry.submissionId } });
                      }}
                    >
                      Copy to a new request
                    </button>
                  </div>
                );
              })}
            </>
          )}

          {entries.length > 0 && visible.length === 0 && <div className="empty2">Nothing matches that.</div>}

          <footer className="dashboard-feedback" aria-label="Page feedback">
            {feedback ? (
              <span>Thanks—your feedback was recorded for this session.</span>
            ) : (
              <>
                <span>Was this page helpful?</span>
                <button type="button" onClick={() => setFeedback("helpful")}>Yes</button>
                <button type="button" onClick={() => setFeedback("not-helpful")}>No</button>
              </>
            )}
          </footer>
        </div>
      </div>
    </>
  );

  if (embedded) return <div className="command-request-index">{content}</div>;

  return (
    <AppShell
      crumb={
        <>
          <b>Submit</b>
          <span>·</span>
          <span>My requests</span>
        </>
      }
      sidebar={<DashboardSidebar counts={counts} active={filter} onSelect={selectFilter} />}
    >
      {content}
    </AppShell>
  );
}
