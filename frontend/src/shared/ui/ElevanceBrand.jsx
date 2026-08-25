import React from "react";

function ElevanceChevron() {
  return <path d="M18 45 42 21l24 24" fill="none" stroke="currentColor" strokeWidth="11" strokeLinecap="square" strokeLinejoin="miter" />;
}

export function ElevanceSidebarLogo({ className = "" }) {
  return <span className={`elevance-sidebar-logo ${className}`.trim()} role="img" aria-label="Elevance Health">
    <svg viewBox="0 0 590 190" focusable="false" aria-hidden="true">
      <g className="elevance-sidebar-chevron" transform="translate(0 1)"><ElevanceChevron /></g>
      <text className="elevance-word-elevance" x="2" y="113">Elevance</text>
      <text className="elevance-word-health" x="292" y="177">Health</text>
    </svg>
  </span>;
}
