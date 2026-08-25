/* eslint-disable react/only-export-components */
import React, { useState } from "react";
import { ReportChart } from "@/features/taskforce/TaskForceReportingBridge";
import { reportKey, reportTileSize } from "@/features/assistant/pinnedReports";
export { DEFAULT_PINNED_REPORT_COUNT, MAX_PINNED_REPORTS, defaultPinnedReportPrompts, reportIsPinned, reportKey, reportTileSize, togglePinnedReport } from "@/features/assistant/pinnedReports";
import "@/features/assistant/pinned-report-grid.css";

export function reportQuerySource(artifact) {
  return artifact?.sourcePackage?.compiledSql || artifact?.sourceSql || `SELECT payload
FROM govhub_items
WHERE entity_type IN ('REQUEST', 'TEAM_PACKAGE')
ORDER BY pk, sk;`;
}

function PinnedReportCard({ artifact, onToggle }) {
  const [queryVisible, setQueryVisible] = useState(false);
  const title = artifact.title || "Pinned report";
  return <div className={`pinned-report-flip ${queryVisible ? "query-visible" : ""}`}>
    <div className="pinned-report-face pinned-report-front" aria-hidden={queryVisible} {...(queryVisible ? { inert: "" } : {})}>
      <ReportChart artifact={artifact} presentation="tile" pinned onPin={onToggle} />
      <button className="pinned-report-query-trigger" type="button" onClick={() => setQueryVisible(true)} aria-label={`View query source for ${title}`} title="View query source">
        <span aria-hidden="true">&lt;/&gt;</span>
      </button>
    </div>
    <section className="pinned-report-face pinned-report-query" aria-hidden={!queryVisible} {...(!queryVisible ? { inert: "" } : {})} aria-label={`Query source for ${title}`}>
      <pre tabIndex="0"><code>{reportQuerySource(artifact)}</code></pre>
      <button type="button" onClick={() => setQueryVisible(false)}>Back to chart</button>
    </section>
  </div>;
}

export default function PinnedReportGrid({ reports, onToggle, className = "", label = "Pinned live reports" }) {
  if (!reports.length) return null;
  return <section className={`pinned-report-grid ${className}`.trim()} data-report-count={reports.length} aria-label={label}>
    {reports.map((artifact) => <div className="pinned-report-slot" data-report-size={reportTileSize(artifact)} key={reportKey(artifact)}>
      <PinnedReportCard artifact={artifact} onToggle={onToggle} />
    </div>)}
  </section>;
}
