import React from "react";
import { ShellIcon } from "@/shared/ui/ShellIcons";

const metrics = [
  ["activeWork", "Active work", "grid", "purple", "Active work selected"],
  ["needsAttention", "Needs attention", "clock", "amber", "Attention items selected"],
  ["clarifications", "Clarifications", "chat", "blue", "Clarifications selected"],
  ["decisions", "Decided this month", "check", "green", "Decisions selected"],
];

export function CommandCenterMetrics({ values, onSelect }) {
  return <section className="metric-grid" aria-label="Portfolio overview">
    {metrics.map(([key, label, icon, tone, message]) => <button type="button" key={key} onClick={() => onSelect(message)}>
      <span className={`metric-icon ${tone}`}><ShellIcon name={icon} /></span>
      <span><small>{label}</small><strong>{values[key]}</strong></span>
      <ShellIcon name="chevron" />
    </button>)}
  </section>;
}

export function ReportingPlaceholder() {
  return <section className="command-card reporting-placeholder" id="reporting" tabIndex={-1} aria-label="Reporting"><div><span><ShellIcon name="chart" /></span><h2>Reporting</h2><p>Your default live reports are loading. Ask GovAI to replace or add another.</p></div></section>;
}
