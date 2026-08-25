import { useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { cn } from "@/shared/lib/format";
import { useMe } from "@/features/review/hooks";
import { signOut } from "@/features/review/api";
import { signOutUnified } from "@/shared/api/session";
import { CLOSED_REQUESTS_LABEL } from "@/shared/lib/uiLanguage";
import { demoPersonaName, personaInitials } from "@/shared/lib/demoIdentity";
import { AiSettingsPanel } from "@/features/settings/AiSettingsPanel";
import {
  IconAlert,
  IconCheck,
  IconClock,
  IconDraft,
  IconGrid,
  IconSettings,
  IconSignOut,
} from "@/shared/ui/icons";

// ---------------------------------------------------------------------------
// Shared chrome
// ---------------------------------------------------------------------------

/**
 * Who you are signed in as, at the top of every rail.
 *
 * This was a Submitter/Reviewer switch — two links that hopped between the
 * halves of the product in one click. It went because the halves are not two
 * views of one thing: they hold different data, answer to different people
 * and carry different obligations, and a toggle sitting in the furniture said
 * the opposite. It also meant neither side could ever be demoed as the thing
 * somebody actually sits in front of all day, because the other one was
 * always one click away in the corner.
 *
 * Role is decided once, at sign-in, and the only way across is to sign out.
 * So what belongs here is not a choice but a fact: your name, your side, and
 * the way out. See screens/home/Login.tsx.
 */
export function Identity() {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const reviewer = me?.role === "reviewer";
  const personName = demoPersonaName(me?.personName);
  const [showAiSettings, setShowAiSettings] = useState(false);

  async function out() {
    await signOutUnified();
    signOut();
    navigate("/", { replace: true });
  }

  return (
    <div className="idme">
      <div className={cn("idme-av", reviewer && "rv")}>{personName ? personaInitials(personName) : "··"}</div>
      <div className="idme-t">
        <div className="idme-n">{personName || "Signing in…"}</div>
        {/* The team, for a reviewer, because "Reviewer" alone does not say
            which queue you are about to act on — and acting for the wrong
            team is the one mistake this build cannot undo for you. */}
        <div className="idme-r">
          {reviewer ? (me?.teamName ?? "Reviewer") : "Submitter"}
        </div>
      </div>
      <button
        className="idme-out"
        onClick={() => setShowAiSettings(true)}
        title="AI provider settings"
        aria-label="AI provider settings"
      >
        <IconSettings size={14} />
      </button>
      <button className="idme-out" onClick={out} title="Sign out" aria-label="Sign out">
        <IconSignOut size={14} />
      </button>
      {showAiSettings && <AiSettingsPanel onClose={() => setShowAiSettings(false)} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Dashboard ("My Requests")
// ---------------------------------------------------------------------------

export type DashboardFilter =
  | "all"
  | "draft"
  | "inreview"
  | "needsmyinput"
  | "closed";

const FILTERS: Array<{ key: DashboardFilter; label: string; icon: JSX.Element }> = [
  { key: "all", label: "All requests", icon: <IconGrid /> },
  { key: "draft", label: "Draft", icon: <IconDraft /> },
  { key: "inreview", label: "In review", icon: <IconClock /> },
  { key: "needsmyinput", label: "On hold", icon: <IconAlert /> },
  { key: "closed", label: CLOSED_REQUESTS_LABEL, icon: <IconCheck /> },
];

interface DashboardSidebarProps {
  counts: Record<DashboardFilter, number>;
  active: DashboardFilter;
  onSelect: (f: DashboardFilter) => void;
}

export function DashboardSidebar({ counts, active, onSelect }: DashboardSidebarProps) {
  return (
    <>
      <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column" }}>
        <div className="pb">
          <div className="sec">
            <span className="secttl">My requests</span>
          </div>
          {FILTERS.map((f) => (
            <div
              key={f.key}
              className={cn("nv", active === f.key && "on")}
              onClick={() => onSelect(f.key)}
            >
              <div className="ic">{f.icon}</div>
              <span className="lbl">{f.label}</span>
              <span className={cn("c", f.key === "needsmyinput" && counts[f.key] > 0 && "hot")}>
                {counts[f.key]}
              </span>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Reviewer queue nav
// ---------------------------------------------------------------------------

/**
 * The reviewer's left nav.
 *
 * Deliberately the same shape as `DashboardSidebar`, down to the class names:
 * portal switch on top, one titled section, `.nv` rows carrying an icon, a
 * label and a count. The reviewer screens grew their own vocabulary while the
 * flow was being built — filter pills floating in the content area, a bare
 * text link where the submitter has a nav — and the result read as a
 * different product bolted onto the same header.
 *
 * State filters belong HERE rather than above the list for the same reason
 * they do on the submitter side: they are navigation, they carry counts, and
 * counts are what a reviewer opens this screen to see.
 */
export interface ReviewerNavItem {
  key: string;
  label: string;
  count: number;
  /** Overdue is the one count that should read as urgent when non-zero. */
  hot?: boolean;
}

export function ReviewerSidebar({
  who,
  items,
  active,
  onSelect,
}: {
  who: ReactNode;
  items: ReviewerNavItem[];
  active: string;
  onSelect: (key: string) => void;
}) {
  const icons: Record<string, JSX.Element> = {
    open: <IconGrid />,
    not_started: <IconDraft />,
    in_progress: <IconClock />,
    waiting: <IconAlert />,
    overdue: <IconAlert />,
    closed: <IconCheck />,
  };
  return (
    <>
      <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column" }}>
        <div className="pb">
          <div className="sec">
            <span className="secttl">My portfolio</span>
          </div>
          {items.map((f) => (
            <div
              key={f.key}
              className={cn("nv", active === f.key && "on")}
              onClick={() => onSelect(f.key)}
            >
              <div className="ic">{icons[f.key] ?? <IconGrid />}</div>
              <span className="lbl">{f.label}</span>
              <span className={cn("c", f.hot && f.count > 0 && "hot")}>{f.count}</span>
            </div>
          ))}
          {who}
        </div>
      </div>
    </>
  );
}
