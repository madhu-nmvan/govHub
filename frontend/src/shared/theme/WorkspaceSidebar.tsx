import type { ComponentPropsWithoutRef, ElementType, ReactElement, ReactNode } from "react";
import { cloneElement, isValidElement } from "react";
import { ElevanceSidebarLogo } from "@/shared/theme/ElevanceBrand";

function classes(...values: Array<string | false | null | undefined>) {
  return values.filter(Boolean).join(" ");
}

export function WorkspaceSidebar({ className = "", children, ...props }: ComponentPropsWithoutRef<"aside">) {
  return <aside className={classes("workspace-sidebar", "main-sidebar", className)} {...props}>{children}</aside>;
}

export function SidebarBrand({ className = "", markClassName = "", copyClassName = "", title = "Elevance Health", subtitle, onHome }: {
  className?: string; markClassName?: string; copyClassName?: string; title?: string; subtitle?: string; onHome: () => void;
}) {
  return <button className={classes("workspace-sidebar-brand", className)} type="button" onClick={onHome} aria-label={`Return to ${title}`} title={`Return to ${title}`}>
    <span className={classes("workspace-sidebar-logo", markClassName)}><ElevanceSidebarLogo /></span>
    {subtitle && <span className={classes("workspace-sidebar-copy", copyClassName)}><small>{subtitle}</small></span>}
  </button>;
}

export function SidebarNav({ className = "", children }: { className?: string; children: ReactNode }) {
  return <nav className={classes("workspace-sidebar-nav", className)}>{children}</nav>;
}

export function SidebarNavItem<T extends ElementType = "button">({ as, className = "", label, icon, expandedClassName = "", badge, badgeClassName = "", ...props }: {
  as?: T; className?: string; label: string; icon: ReactNode; expandedClassName?: string; badge?: number; badgeClassName?: string;
} & Omit<ComponentPropsWithoutRef<T>, "as" | "className">) {
  const Component = (as ?? "button") as ElementType;
  return <Component className={classes("workspace-sidebar-nav-item", className)} type={Component === "button" ? "button" : undefined} {...props}>
    {icon}<span className={classes("workspace-sidebar-label", expandedClassName)}>{label}</span>
    {badge != null && <strong className={classes("workspace-sidebar-badge", badgeClassName, expandedClassName)}>{badge}</strong>}
  </Component>;
}

export function SidebarUser({ className = "", avatarClassName = "", expandedClassName = "", arrow, user, onLogout }: {
  className?: string; avatarClassName?: string; expandedClassName?: string; arrow?: ReactElement; user: { name: string; initials: string; roleLabel: string }; onLogout: () => void;
}) {
  const arrowWithClass = arrow && isValidElement(arrow)
    ? cloneElement(arrow, { className: classes((arrow.props as { className?: string }).className, "workspace-sidebar-user-arrow", expandedClassName) } as { className: string })
    : arrow;
  return <button className={classes("workspace-sidebar-user", className)} type="button" onClick={onLogout} title="Sign out" aria-label={`Sign out ${user.name}`}>
    <span className={classes("workspace-sidebar-avatar", avatarClassName)} aria-hidden="true">{user.initials}</span>
    <span className={classes("workspace-sidebar-user-copy", expandedClassName)}><strong>{user.name}</strong><small>{user.roleLabel}</small></span>
    {arrowWithClass}
  </button>;
}
