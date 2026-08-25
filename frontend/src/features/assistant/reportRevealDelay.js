export const CURATED_REPORT_REVEAL_DELAY_MS = 4000;

export function curatedReportWaitRemaining(result, startedAt, now = Date.now()) {
  const artifact = result?.blocks?.find((block) => block.type === "chart")?.artifact;
  const suppliedReport = result?.deterministic === true && String(artifact?.reportType || "").startsWith("demo_");
  if (!suppliedReport) return 0;
  return Math.max(0, CURATED_REPORT_REVEAL_DELAY_MS - Math.max(0, now - startedAt));
}

export function waitForReportReveal(milliseconds) {
  return milliseconds > 0
    ? new Promise((resolve) => window.setTimeout(resolve, milliseconds))
    : Promise.resolve();
}
