const PIE_FAMILY = new Set(["pie", "donut", "dashboard"]);
const LINE_FAMILY = new Set(["line", "multi-line"]);
const BAR_FAMILY = new Set(["bar", "deadline", "timeline", "progress", "stacked-bar", "grouped-bar"]);

export function planningChartType(chartType) {
  if (chartType === "ticker") return "ticker";
  if (PIE_FAMILY.has(chartType)) return "pie";
  if (LINE_FAMILY.has(chartType)) return "line";
  if (BAR_FAMILY.has(chartType)) return "bar";
  return null;
}
