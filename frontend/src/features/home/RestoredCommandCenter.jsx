import React, { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { AppShell } from "@/shared/layout/AppShell";
import { CommandCenterHero } from "@/shared/layout/CommandCenterHero";
import { RoleIdentity, RoleSidebar } from "@/shared/layout/RoleSidebar";
import {
  IconAlert,
  IconChart,
  IconClock,
  IconCrosshair,
  IconGrid,
  IconHome,
  IconPause,
  IconPortfolio,
  IconUsers,
} from "@/shared/ui/icons";
import { api } from "@/shared/api/taskAdmin";
import ShellIcons, { ShellIcon } from "@/shared/ui/ShellIcons";
import GovAI from "@/features/assistant/GovAI";
import { CommandCenterMetrics, ReportingPlaceholder } from "@/features/home/CommandCenterOverview";
import { reportingEnabledForRole } from "@/features/home/reportingFeatures";

const workspaceIcons = { taskforce: "lead", admin: "settings" };

export default function RestoredCommandCenter({ user, navigate, onLogout, showToast, toast }) {
  const location = useLocation();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notificationsOpen, setNotificationsOpen] = useState(false);

  useEffect(() => { api("/api/dashboard").then(setData).catch((value) => setError(value.message)); }, []);
  useEffect(() => {
    const keydown = (event) => {
      if (event.key === "Escape") setNotificationsOpen(false);
    };
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  }, []);
  useEffect(() => {
    if (!data || location.hash !== "#reporting") return undefined;
    const frame = window.requestAnimationFrame(() => {
      const reporting = document.getElementById("reporting");
      reporting?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
      reporting?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [data, location.hash]);

  const workspace = (id) => data?.workspaces.find((item) => item.id === id);
  const openPortal = (id) => {
    const item = workspace(id);
    if (!item?.accessible) { showToast(`${item?.label || "This workspace"} is not assigned to this account.`); return; }
    navigate(item.route);
  };
  if (!data) return <>
    <AppShell
      showHeader={false}
      crumb="Command center"
      homePath="/home"
      sidebar={<RoleSidebar title="Workspace" items={[]} active="" onSelect={() => undefined} />}
      identity={<RoleIdentity name={user.name} initials={user.initials} roleLabel={user.roleLabel} onLogout={onLogout} />}
    >
      <div className="shell-empty shell-empty-page">{error || "Opening command center…"}</div>
    </AppShell>
  </>;
  const assignedWorkspace = data.workspaces[0];
  const workspaceIcon = workspaceIcons[assignedWorkspace.id] || "grid";
  const reportingEnabled = reportingEnabledForRole(user.role);
  const activeNav = location.hash === "#reporting" ? "reporting" : "home";
  const sidebarSections = assignedWorkspace.id === "admin" ? [
    { key: "overview", title: "Overview", items: [
      { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
    ] },
    { key: "administration", title: "Administration", items: [
      { key: "teams", label: "Teams", icon: <IconGrid />, href: "/admin/?section=teams" },
      { key: "people", label: "People", icon: <IconUsers />, href: "/admin/?section=people" },
      { key: "trigger-mapping", label: "Trigger mapping", icon: <IconCrosshair />, href: "/admin/?section=trigger-mapping" },
    ] },
    { key: "insights", title: "Insights", items: [
      { key: "reporting", label: "Reporting", icon: <IconChart />, href: "/home#reporting" },
    ] },
  ] : [
    { key: "overview", title: "Overview", items: [
      { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
      { key: "portfolio", label: "Portfolio", icon: <IconPortfolio />, href: "/taskforce/" },
    ] },
    { key: "portfolio-status", title: "Portfolio status", items: [
      { key: "all", label: "All", icon: <IconGrid />, href: "/taskforce/?filter=all" },
      { key: "attention", label: "Needs attention", icon: <IconAlert />, href: "/taskforce/?filter=attention", count: assignedWorkspace.count, hot: true },
      { key: "held", label: "Held", icon: <IconPause />, href: "/taskforce/?filter=held" },
      { key: "overdue", label: "Overdue", icon: <IconClock />, href: "/taskforce/?filter=overdue" },
    ] },
    { key: "insights", title: "Insights", items: [
      { key: "reporting", label: "Reporting", icon: <IconChart />, href: "/home#reporting" },
    ] },
  ];

  return <>
    <ShellIcons />
    <AppShell
      showHeader={false}
      crumb="Command center"
      homePath="/home"
      sidebar={<RoleSidebar
        ariaLabel={`${assignedWorkspace.label} navigation`}
        sections={sidebarSections}
        active={activeNav}
      />}
      identity={<RoleIdentity name={user.name} initials={user.initials} roleLabel={user.roleLabel} onLogout={onLogout} />}
    >
      <div className="uxified-task-dashboard task-command-center-content">
          <div className="ux-command-notification ux-task-notification"><button className="notification-button" type="button" aria-label="Notifications" aria-expanded={notificationsOpen} onClick={() => setNotificationsOpen((value) => !value)}><ShellIcon name="bell" />{data.notifications.length > 0 && <i></i>}</button>{notificationsOpen && <div className="notification-panel"><div><strong>Notifications</strong><span>{data.notifications.length} new</span></div>{data.notifications.length ? data.notifications.map((item, index) => <button key={`${item.id}-${index}`} type="button" onClick={() => openPortal(item.workspace)}><b>{item.title}</b><small>{item.detail}</small></button>) : <p className="empty-work">No new notifications.</p>}</div>}</div>
          <div className="cv ux-command-canvas"><div className="stage w">
            <CommandCenterHero
              name={user.name}
              description={assignedWorkspace.description}
              action={<a className="bk ux-command-open dashboard-workspace-action" href={assignedWorkspace.route} onClick={(event) => { event.preventDefault(); openPortal(assignedWorkspace.id); }}><ShellIcon name={workspaceIcon} /> Open {assignedWorkspace.label}</a>}
            />
            <CommandCenterMetrics values={data.metrics} onSelect={showToast} />
            {reportingEnabled && <ReportingPlaceholder />}
          </div></div>
      </div>
    </AppShell>
    {reportingEnabled && <GovAI user={user} location="command center" />}
    {(toast || error) && <div className="dashboard-toast" role="status">{toast || error}</div>}
  </>;
}
