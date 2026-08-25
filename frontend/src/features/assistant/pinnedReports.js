export const MAX_PINNED_REPORTS = 4;
export const DEFAULT_PINNED_REPORT_COUNT = 2;
export const REPORT_TILE_SIZES = Object.freeze(["ticker", "small", "medium", "large", "wide", "narrow"]);
const ROLES_WITH_DEFAULT_PINS = new Set(["administrator", "taskforce-lead"]);

export function defaultPinnedReportPrompts(role, suggestions, { location = "workspace", autoLoadReport = false } = {}) {
  const available = Array.isArray(suggestions) ? suggestions.filter(Boolean) : [];
  if (location === "command center" && ROLES_WITH_DEFAULT_PINS.has(role)) {
    return available.slice(0, DEFAULT_PINNED_REPORT_COUNT);
  }
  return autoLoadReport ? available.slice(0, 1) : [];
}

export function reportTileSize(artifact) {
  const requested = artifact?.layoutSize || artifact?.layout?.size;
  const chartType = artifact?.chartType;
  if (chartType === "ticker") return "ticker";
  const standardHalfWidthChart = ["line", "multi-line", "grouped-bar", "stacked-bar", "deadline", "timeline"].includes(chartType);
  // Standard generated reports share a two-column dashboard. Preserve a
  // deliberately agent-planned wide canvas, but normalize legacy defaults.
  if (standardHalfWidthChart && requested === "wide" && !artifact?.agentic?.plan) return "medium";
  if (REPORT_TILE_SIZES.includes(requested)) return requested;
  if (chartType === "donut") return "small";
  if (chartType === "pie") return "medium";
  if (standardHalfWidthChart) return "medium";
  if (chartType === "progress") return "narrow";
  if (chartType === "dashboard") return "medium";
  return "medium";
}

export function reportKey(artifact) {
  return artifact?.pinKey
    || [artifact?.reportType, artifact?.chartType, artifact?.source?.metric].filter(Boolean).join(":")
    || artifact?.query
    || artifact?.artifactId;
}

export function reportIsPinned(reports, artifact) {
  const key = reportKey(artifact);
  return Boolean(key) && reports.some((report) => reportKey(report) === key);
}

export function togglePinnedReport(reports, artifact) {
  const key = reportKey(artifact);
  if (!key) return { reports, limitReached: false };
  if (reportIsPinned(reports, artifact)) {
    return { reports: reports.filter((report) => reportKey(report) !== key), limitReached: false };
  }
  if (reports.length >= MAX_PINNED_REPORTS) return { reports, limitReached: true };
  return { reports: [...reports, artifact], limitReached: false };
}
