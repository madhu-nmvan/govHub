import {
  IconAlert,
  IconCheck,
  IconClock,
  IconDraft,
  IconGrid,
  IconHome,
  IconInbox,
  IconPlus,
} from "@/shared/ui/icons";
import { START_REQUEST_LABEL } from "@/shared/lib/uiLanguage";
import { RoleSidebar } from "@/shared/layout/RoleSidebar";

type SubmitterKey = "all" | "draft" | "in_review" | "needs_input" | "closed";
type ReviewerKey = "all" | "not_started" | "in_progress" | "waiting" | "closed";

export function SubmitterRoleNavigation({
  active,
  counts = {},
}: {
  active: string;
  counts?: Partial<Record<SubmitterKey, number>>;
}) {
  return (
    <RoleSidebar
      ariaLabel="Submitter navigation"
      active={active}
      primaryAction={{ key: "new", label: START_REQUEST_LABEL, icon: <IconPlus />, href: "/submissions/new" }}
      sections={[
        { key: "overview", title: "Overview", items: [
          { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
        ] },
        { key: "request-status", title: "My requests", items: [
          { key: "all", label: "All requests", icon: <IconGrid />, href: "/home?filter=all", count: counts.all },
          { key: "draft", label: "Drafts", icon: <IconDraft />, href: "/home?filter=draft", count: counts.draft },
          { key: "in_review", label: "In progress", icon: <IconClock />, href: "/home?filter=in_review", count: counts.in_review },
          { key: "needs_input", label: "Needs my input", icon: <IconAlert />, href: "/home?filter=needs_input", count: counts.needs_input, hot: true },
          { key: "closed", label: "Closed", icon: <IconCheck />, href: "/home?filter=closed", count: counts.closed },
        ] },
      ]}
    />
  );
}

export function ReviewerRoleNavigation({
  active,
  counts = {},
}: {
  active: string;
  counts?: Partial<Record<ReviewerKey, number>>;
}) {
  // A queue badge that counts DECIDED requests too is not a queue badge. It
  // said "48" on a queue with three things left in it.
  const openCount = counts.all !== undefined && counts.closed !== undefined
    ? Math.max(0, counts.all - counts.closed)
    : counts.all;

  return (
    <RoleSidebar
      ariaLabel="Reviewer navigation"
      active={active}
      sections={[
        { key: "overview", title: "Overview", items: [
          { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
          { key: "queue", label: "Review queue", icon: <IconInbox />, href: "/home?filter=all#review-request-list", count: openCount },
        ] },
        { key: "review-status", title: "Review status", items: [
          { key: "all", label: "All", icon: <IconGrid />, href: "/home?filter=all", count: counts.all },
          { key: "not_started", label: "Not started", icon: <IconDraft />, href: "/home?filter=not_started", count: counts.not_started },
          { key: "in_progress", label: "In progress", icon: <IconClock />, href: "/home?filter=in_progress", count: counts.in_progress },
          { key: "waiting", label: "Waiting on submitter", icon: <IconAlert />, href: "/home?filter=waiting", count: counts.waiting, hot: true },
          { key: "closed", label: "Decided", icon: <IconCheck />, href: "/home?filter=closed", count: counts.closed },
        ] },
      ]}
    />
  );
}
