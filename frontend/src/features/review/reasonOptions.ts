/**
 * Request-level material blockers from TFL-08 in the supplied GovHub user
 * stories. The reviewer UI records one through the existing Task Force Lead
 * clarification path, which moves the review to `on_hold_tfl` and pauses its
 * clock without requiring a new backend endpoint.
 */
export const HOLD_REASONS = [
  { code: "funding_not_approved", label: "Funding not approved" },
  { code: "scope_not_locked", label: "Scope not locked down" },
  { code: "significant_scope_change", label: "Significant scope change" },
  { code: "project_descoped", label: "Project descoped" },
  { code: "other", label: "Other material blocker" },
] as const;

export function holdReasonLabel(code: string): string {
  return HOLD_REASONS.find((entry) => entry.code === code)?.label ?? code;
}
