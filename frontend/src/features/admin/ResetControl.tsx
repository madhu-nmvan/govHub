import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { IconAlert, IconInbox, IconTrash } from "@/shared/ui/icons";
import { cn, plural } from "@/shared/lib/format";
import { clearRegistry } from "@/shared/lib/registry";
import { signOut } from "@/features/review/api";
import { signOutUnified } from "@/shared/api/session";
import { adminApi } from "@/features/admin/api";

type Scope = "submissions" | "reviews";

/** `plural` on the LAST word, so "1 team review" becomes "2 team reviews"
 *  rather than being left singular for having a space in it. Phrases that are
 *  already a state rather than a noun ("already started") are passed through. */
function pluralPhrase(n: number, label: string): string {
  if (label === "already started") return label;
  const i = label.lastIndexOf(" ");
  return i === -1 ? plural(n, label) : `${label.slice(0, i)} ${plural(n, label.slice(i + 1))}`;
}

const COPY: Record<Scope, { label: string; title: string; warn: string }> = {
  submissions: {
    label: "Clear requests",
    title: "Delete every request raised in this build?",
    warn:
      "Every request, answer, uploaded file, and review goes. A review cannot remain after its request is deleted.",
  },
  reviews: {
    label: "Reset reviews",
    title: "Rewind every review to the start?",
    warn:
      "Clocks, decisions, clarifications and notifications go, and every team returns to “not started”. The requests themselves survive, so the same ones can be reviewed again without re-answering the interview.",
  },
};

/**
 * The demo reset, now at the door.
 *
 * It used to sit in the rail of two different screens, which meant clearing
 * submissions was only reachable while signed in as the submitter and
 * clearing reviews only as a reviewer — so resetting for a fresh demo took
 * two sign-ins. Both live on the sign-in page now, which is the one screen
 * that belongs to nobody and is where a demo restarts from anyway.
 *
 * Two-step by construction: the count of what will die is fetched and shown
 * BEFORE the destructive button appears. A one-click "clear everything" on a
 * screen someone is presenting from is how a demo loses the request it was
 * about to show.
 */
export function ResetControl({ scope }: { scope: Scope }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const { data } = useQuery({
    queryKey: ["admin", "summary"],
    queryFn: adminApi.summary,
    enabled: open,
  });

  const run = useMutation({
    mutationFn: () =>
      scope === "submissions" ? adminApi.resetSubmissions() : adminApi.resetReviews(),
    onSuccess: () => {
      // The browser-local registry is how "My Requests" exists without a
      // login; wiping the server alone would leave a dashboard of rows
      // pointing at submissions that are gone.
      if (scope === "submissions") clearRegistry();
      qc.clear();
      // Sign out too. Whoever was signed in may no longer have anything to
      // look at, and landing a reviewer on an empty queue they cannot explain
      // is worse than asking them to pick a side again.
      void signOutUnified();
      signOut();
      // Hard reload rather than a cache invalidation. Half this app's state
      // is a graph checkpoint and a localStorage registry; a soft refresh
      // leaves one of them holding rows the other just deleted.
      window.location.href = "/";
    },
  });

  const counts: [number, string][] = data
    ? scope === "submissions"
      ? [
          [data.submissions, "request"],
          [data.answers, "answer"],
          [data.documents, "document"],
          [data.reviews, "team review"],
        ]
      : [
          [data.reviews, "team review"],
          [data.started, "already started"],
          [data.decisions, "decision"],
          [data.clarifications, "open question"],
        ]
    : [];

  if (!open) {
    return (
      <button className={cn("rsx", scope === "submissions" && "sub")} onClick={() => setOpen(true)}>
        {scope === "submissions" ? <IconTrash size={12} /> : <IconInbox size={12} />}
        {COPY[scope].label}
      </button>
    );
  }

  return (
    <div className="rst">
      <div className="rst-head">
        <IconAlert size={12} />
        <b>{COPY[scope].title}</b>
      </div>
      <p>{COPY[scope].warn}</p>
      {data && (
        <ul className="rst-counts">
          {counts.map(([n, label]) => (
            <li key={label}>
              <b>{n}</b> {pluralPhrase(n, label)}
            </li>
          ))}
        </ul>
      )}
      <div className="rst-actions">
        <button className="rst-cancel" onClick={() => setOpen(false)} disabled={run.isPending}>
          Keep it
        </button>
        <button className="rst-go" onClick={() => run.mutate()} disabled={run.isPending || !data}>
          {run.isPending ? "Clearing…" : "Yes, delete it all"}
        </button>
      </div>
      {run.isError && (
        <div className="rst-err">
          Could not clear it —{" "}
          {run.error instanceof Error ? run.error.message : "unknown error"}.
        </div>
      )}
    </div>
  );
}
