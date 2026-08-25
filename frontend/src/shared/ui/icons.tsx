/**
 * Small inline-SVG icon set, ported 1:1 from the prototype's inline <svg> markup
 * so the sidebar / topbar / cards read identically. Kept as plain functions
 * (not a full icon library) — this app only needs a couple dozen glyphs.
 */
import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function base(size: number, extra: IconProps) {
  const { className, ...rest } = extra;
  return { width: size, height: size, viewBox: "0 0 24 24", className, ...rest };
}

export function IconGrid({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <rect x="3" y="3" width="18" height="18" rx="2.5" />
    </svg>
  );
}
export function IconHome({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="m3 10 9-7 9 7" />
      <path d="M5 9.5V21h14V9.5M9 21v-7h6v7" />
    </svg>
  );
}
export function IconPortfolio({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="7" width="18" height="13" rx="2.5" />
      <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M10 12v2h4v-2" />
    </svg>
  );
}
export function IconChart({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
    </svg>
  );
}
export function IconDraft({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
      <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
    </svg>
  );
}
export function IconClock({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </svg>
  );
}
export function IconAlert({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <path d="M12 9v4M12 17h.01" />
      <circle cx="12" cy="12" r="9" />
    </svg>
  );
}
export function IconCheck({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
      <path d="M20 6 9 17l-5-5" />
    </svg>
  );
}
export function IconX({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  );
}
export function IconSearch({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="11" cy="11" r="7" />
      <path d="M21 21l-4.3-4.3" />
    </svg>
  );
}
export function IconFilter({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
      <path d="M4 6h16M7 12h10M10 18h4" />
    </svg>
  );
}
export function IconPlus({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round">
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}
export function IconArrowRight({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round">
      <path d="M5 12h14M12 5l7 7-7 7" />
    </svg>
  );
}
export function IconArrowLeft({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <path d="M19 12H5M12 19l-7-7 7-7" />
    </svg>
  );
}
export function IconArrowUp({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round">
      <path d="M12 19V5M5 12l7-7 7 7" />
    </svg>
  );
}
export function IconChevron({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
      <path d="M9 18l6-6-6-6" />
    </svg>
  );
}
export function IconUpload({ size = 19, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <path d="M17 8l-5-5-5 5M12 3v13" />
    </svg>
  );
}
export function IconPaperclip({ size = 16, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="m20.5 11.5-8.2 8.2a6 6 0 0 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7l-9 9a2 2 0 1 1-2.9-2.8l8.4-8.5" />
    </svg>
  );
}
export function IconFile({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
      <path d="M13 2v7h7" />
    </svg>
  );
}
export function IconUsers({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M23 21v-2a4 4 0 0 0-3-3.9" />
    </svg>
  );
}
export function IconInbox({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  );
}
export function IconFlag({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.2">
      <path d="M22 2 11 13" />
      <path d="M22 2l-7 20-4-9-9-4z" />
    </svg>
  );
}
export function IconBell({ size = 15, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
      <path d="M18 8A6 6 0 1 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
      <path d="M13.7 21a2 2 0 0 1-3.4 0" />
    </svg>
  );
}
export function IconSparkle({ size = 11, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="currentColor">
      <path d="M12 2l1.9 6.1L20 10l-6.1 1.9L12 18l-1.9-6.1L4 10l6.1-1.9z" />
    </svg>
  );
}
export function IconPencil({ size = 11, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
    </svg>
  );
}
export function IconChecklist({ size = 14, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="M9 11l3 3L22 4" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
    </svg>
  );
}
export function IconLock({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <rect x="4" y="10.5" width="16" height="11" rx="2.5" />
      <path d="M8 10.5V7a4 4 0 0 1 8 0v3.5" />
    </svg>
  );
}
export function IconCrosshair({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9">
      <circle cx="12" cy="12" r="6" />
      <path d="M12 2v4M12 18v4M2 12h4M18 12h4" />
    </svg>
  );
}
export function IconDots({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="currentColor">
      <circle cx="5" cy="12" r="1.7" />
      <circle cx="12" cy="12" r="1.7" />
      <circle cx="19" cy="12" r="1.7" />
    </svg>
  );
}
export function IconTrash({ size = 13, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2m3 0-.8 12.1a2 2 0 0 1-2 1.9H8.8a2 2 0 0 1-2-1.9L6 7" />
      <path d="M10 11.5v5M14 11.5v5" />
    </svg>
  );
}

/** The standard "collapse this side panel" mark: a framed panel with its rail
 *  drawn as a divided strip, and a chevron pointing the way the panel moves.
 *  Reads as an instruction about a PANEL, which a bare chevron never does —
 *  a lone arrow could equally mean back, previous, or scroll. */
export function IconPanelToggle({ size = 14, ...p }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" {...p}>
      <rect
        x="2.6"
        y="4.2"
        width="18.8"
        height="15.6"
        rx="3.4"
        stroke="currentColor"
        strokeWidth="1.9"
      />
      <path d="M8.6 4.6v14.8" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
      <path
        d="M16.4 9.2 13.4 12l3 2.8"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** A stopped clock. Two bars, not a spinner — the point is that nothing is
 *  moving, and every other clock mark in this app implies it is. */
export function IconPause({ size = 12, ...p }: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="currentColor" {...p}>
      <rect x="7" y="5" width="3.6" height="14" rx="1.6" />
      <rect x="13.4" y="5" width="3.6" height="14" rx="1.6" />
    </svg>
  );
}

export function IconMail({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round">
      <rect x="2.5" y="4.5" width="19" height="15" rx="2.5" />
      <path d="m3 7.5 9 6 9-6" />
    </svg>
  );
}

export function IconChevronDown({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

export function IconSignOut({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M16 17l5-5-5-5M21 12H9" />
      <path d="M12 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h7" />
    </svg>
  );
}

export function IconSettings({ size = 12, ...p }: IconProps) {
  return (
    <svg {...base(size, p)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  );
}
