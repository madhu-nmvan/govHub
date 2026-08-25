import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui/Tooltip";
import { IconSignOut } from "@/shared/ui/icons";
import { ElevanceSupergraphic } from "@/shared/layout/ElevanceSupergraphic";
import { useRail } from "@/shared/layout/railState";

export interface RoleNavItem {
  key: string;
  label: string;
  icon: ReactNode;
  href?: string;
  count?: number;
  hot?: boolean;
}

export interface RoleNavSection {
  key: string;
  title: string;
  items: RoleNavItem[];
}

interface RoleSidebarProps {
  title?: string;
  items?: RoleNavItem[];
  sections?: RoleNavSection[];
  primaryAction?: RoleNavItem;
  active: string;
  onSelect?: (key: string) => void;
  ariaLabel?: string;
}

interface RoleNavRowProps {
  item: RoleNavItem;
  active: boolean;
  primary?: boolean;
  collapsed: boolean;
  onSelect?: (key: string) => void;
}

function RoleNavRow({ item, active, primary = false, collapsed, onSelect }: RoleNavRowProps) {
  const className = cn("nv", active && "on", primary && "ux-nav-primary");
  const contents = (
    <>
      <span className="ic" aria-hidden="true">{item.icon}</span>
      <span className="lbl">{item.label}</span>
      {item.count !== undefined ? (
        <span
          className={cn("c", item.hot && item.count > 0 && "hot")}
          aria-label={`${item.count} ${item.count === 1 ? "item" : "items"}`}
        >
          {item.count}
        </span>
      ) : null}
    </>
  );
  const control = item.href ? (
    <Link
      className={className}
      to={item.href}
      aria-current={active ? "page" : undefined}
      onClick={() => onSelect?.(item.key)}
    >
      {contents}
    </Link>
  ) : (
    <button
      type="button"
      className={className}
      aria-pressed={active}
      onClick={() => onSelect?.(item.key)}
    >
      {contents}
    </button>
  );

  return collapsed ? (
    <Tooltip content={item.label} placement="right" maxWidth={190} className="ux-nav-tooltip-anchor">
      {control}
    </Tooltip>
  ) : control;
}

/**
 * Configurable navigation content for the canonical UXFile rail. Role code
 * supplies labels and actions; structure and styling stay shared.
 */
export function RoleSidebar({
  title = "Workspace",
  items = [],
  sections,
  primaryAction,
  active,
  onSelect,
  ariaLabel = "Role navigation",
}: RoleSidebarProps) {
  const { collapsed } = useRail();
  const groups = sections ?? [{ key: "workspace", title, items }];

  return (
    <nav className="ux-role-navigation" aria-label={ariaLabel}>
      <div className="pb">
        {primaryAction ? (
          <div className="ux-nav-action-wrap">
            <RoleNavRow item={primaryAction} active={active === primaryAction.key} primary collapsed={collapsed} onSelect={onSelect} />
          </div>
        ) : null}
        {groups.map((group) => (
          <section className="ux-nav-section" key={group.key} aria-labelledby={`ux-nav-${group.key}`}>
            <div className="sec"><span className="secttl" id={`ux-nav-${group.key}`}>{group.title}</span></div>
            {group.items.map((item) => (
              <RoleNavRow
                key={item.key}
                item={item}
                active={active === item.key}
                collapsed={collapsed}
                onSelect={onSelect}
              />
            ))}
          </section>
        ))}
      </div>
      <ElevanceSupergraphic className="ux-nav-supergraphic" />
    </nav>
  );
}

interface RoleIdentityProps {
  name: string;
  initials: string;
  roleLabel: string;
  onLogout: () => void | Promise<void>;
}

/** Backend-role identity rendered with the exact submitter/reviewer markup. */
export function RoleIdentity({ name, initials, roleLabel, onLogout }: RoleIdentityProps) {
  return (
    <div className="idme">
      <div className="idme-av">{initials}</div>
      <div className="idme-t">
        <div className="idme-n">{name}</div>
        <div className="idme-r">{roleLabel}</div>
      </div>
      <button className="idme-out" type="button" onClick={() => void onLogout()} title="Sign out" aria-label="Sign out">
        <IconSignOut size={14} />
      </button>
    </div>
  );
}
