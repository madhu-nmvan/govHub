import { useEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ElevanceMark } from "@/shared/ui/brand";
import { NotificationBell } from "@/features/review/NotificationBell";
import { IconPanelToggle } from "@/shared/ui/icons";
import { cn } from "@/shared/lib/format";
import { RailContext } from "@/shared/layout/railState";
import { Identity } from "@/shared/layout/Sidebar";

interface AppShellProps {
  crumb: ReactNode;
  sidebar: ReactNode;
  /** Identity is injectable so every role can use the same physical rail
   * without making task/admin call the reviewer `/me` endpoint. */
  identity?: ReactNode;
  /** All roles land on the same command center, but keeping this configurable
   * makes the rail reusable outside the submitter/reviewer router. */
  homePath?: string;
  homeLabel?: string;
  /** Let the left rail collapse to an icon strip. Workspace only —
   *  the list screens carry a short sidebar that has nothing to hide. */
  collapsibleRail?: boolean;
  /** Workspace routes own their channel header and do not render outer chrome. */
  showHeader?: boolean;
  /** Right-hand panel — the routing board in the workspace, a stat rail elsewhere. */
  aside?: ReactNode;
  children: ReactNode;
}

/**
 * Top-level chrome: top bar + 3-pane body (left nav / center content / right
 * panel), using the `.top` / `.body > .panel.L, .panel.C` class names the
 * design system is built around.
 */
export function AppShell({
  crumb,
  sidebar,
  identity,
  homePath = "/home",
  homeLabel = "Command center",
  aside,
  children,
  collapsibleRail,
  showHeader = true,
}: AppShellProps) {
  const navigate = useNavigate();
  const hasSidebar = sidebar !== null && sidebar !== undefined;
  const mobileTriggerRef = useRef<HTMLButtonElement>(null);
  const mobileRailRef = useRef<HTMLElement>(null);
  const [mobileLayout, setMobileLayout] = useState(() => window.matchMedia("(max-width: 767px)").matches);
  const [mobileOpen, setMobileOpen] = useState(false);

  // Wide screens have room for labelled navigation; tablet-width layouts use
  // the compact icon rail. The user's manual toggle lasts for this mounted
  // shell, while crossing the breakpoint restores the responsive default.
  const [collapsed, setCollapsed] = useState(() => window.matchMedia("(max-width: 1199px)").matches);
  const canCollapse = collapsibleRail ?? true;

  const rail = useMemo(
    () => ({
      collapsed: !hasSidebar || (canCollapse && collapsed && !mobileLayout),
      toggle: () => setCollapsed((v) => !v),
    }),
    [canCollapse, collapsed, hasSidebar, mobileLayout],
  );

  useEffect(() => {
    const mobileQuery = window.matchMedia("(max-width: 767px)");
    const syncMobileLayout = () => setMobileLayout(mobileQuery.matches);
    mobileQuery.addEventListener("change", syncMobileLayout);
    return () => mobileQuery.removeEventListener("change", syncMobileLayout);
  }, []);

  useEffect(() => {
    const compactQuery = window.matchMedia("(max-width: 1199px)");
    const syncCompactLayout = () => setCollapsed(compactQuery.matches);
    compactQuery.addEventListener("change", syncCompactLayout);
    return () => compactQuery.removeEventListener("change", syncCompactLayout);
  }, []);

  useEffect(() => {
    if (!mobileOpen) return undefined;
    const focusableSelector = [
      "a[href]",
      "button:not([disabled])",
      "input:not([disabled])",
      "select:not([disabled])",
      "textarea:not([disabled])",
      "[tabindex]:not([tabindex='-1'])",
    ].join(",");

    const focusFirstControl = window.requestAnimationFrame(() => {
      mobileRailRef.current?.querySelector<HTMLElement>(focusableSelector)?.focus();
    });

    const handleDrawerKeyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
        mobileTriggerRef.current?.focus();
        return;
      }
      if (event.key !== "Tab") return;

      const controls = Array.from(
        mobileRailRef.current?.querySelectorAll<HTMLElement>(focusableSelector) ?? [],
      ).filter((control) => !control.hasAttribute("hidden") && control.getClientRects().length > 0);
      if (controls.length === 0) return;

      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleDrawerKeyboard);
    return () => {
      window.cancelAnimationFrame(focusFirstControl);
      window.removeEventListener("keydown", handleDrawerKeyboard);
    };
  }, [mobileOpen]);

  function closeMobileRail({ restoreFocus = false } = {}) {
    setMobileOpen(false);
    if (restoreFocus) window.requestAnimationFrame(() => mobileTriggerRef.current?.focus());
  }

  function toggleFromSidebarSurface(event: MouseEvent<HTMLElement>) {
    const target = event.target;
    if (!(target instanceof Element)) return;

    // Controls keep their own meaning. `.nv` is included because a few of the
    // older filter rows are clickable divs rather than native buttons.
    if (target.closest("button, a, input, textarea, select, label, summary, [role='button'], [role='link'], .nv")) {
      return;
    }
    if (window.getSelection()?.toString()) return;
    rail.toggle();
  }

  return (
    <div className="app uxified-app" data-mobile-nav-open={mobileOpen ? "true" : "false"}>
      {hasSidebar && (
        <button
          ref={mobileTriggerRef}
          type="button"
          className="ux-mobile-nav-trigger"
          onClick={() => setMobileOpen((open) => !open)}
          aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
          aria-expanded={mobileOpen}
          aria-controls="govhub-role-navigation"
        >
          <IconPanelToggle size={18} />
        </button>
      )}
      {hasSidebar && mobileOpen && (
        <button
          type="button"
          className="ux-mobile-nav-backdrop"
          aria-label="Close navigation"
          onClick={() => closeMobileRail({ restoreFocus: true })}
        />
      )}
      <RailContext.Provider value={rail}>
        <aside
          ref={mobileRailRef}
          id="govhub-role-navigation"
          className={cn("panel L ux-sidebar", rail.collapsed && "collapsed", mobileOpen && "mobile-open")}
          {...(mobileLayout && !mobileOpen ? { inert: "" } : {})}
          onClick={toggleFromSidebarSurface}
          data-sidebar-toggle-surface
        >
          <button
            type="button"
            className="ux-sidebar-brand"
            onClick={() => {
              closeMobileRail();
              navigate(homePath);
            }}
            aria-label={`Open ${homeLabel}`}
          >
            <span className="ux-sidebar-lockup">
              <img src="/elevance-health-logo.svg" alt="Elevance Health" />
            </span>
            <span className="ux-sidebar-mark" aria-hidden="true">
              <ElevanceMark size={24} />
            </span>
          </button>
          <div
            className="ux-sidebar-slot"
            onClick={(event) => {
              if ((event.target as Element).closest("button, a")) closeMobileRail();
            }}
          >
            {sidebar}
          </div>
          {identity ?? <Identity />}
        </aside>
        {canCollapse && hasSidebar && (
          <button
            type="button"
            className={cn("railgrip", rail.collapsed ? "railgrip-open" : "railgrip-close")}
            onClick={rail.toggle}
            aria-label={rail.collapsed ? "Expand navigation" : "Collapse navigation"}
            title={rail.collapsed ? "Expand navigation" : "Collapse navigation"}
            aria-expanded={!rail.collapsed}
            aria-controls="govhub-role-navigation"
          >
            <span className={cn("railgrip-knob", rail.collapsed && "open")}>
              <IconPanelToggle size={15} />
            </span>
          </button>
        )}
      </RailContext.Provider>

      <div className="ux-main-shell">
        {showHeader && <header className="top">
          <div className="ux-top-product">
            <span>Elevance Health · GovHub</span>
            <div className="crumb">{crumb}</div>
          </div>
          <div className="sp" />
          <NotificationBell />
        </header>}
        <div className="body">
          <div className="panel C">{children}</div>
          {aside}
        </div>
      </div>
    </div>
  );
}
