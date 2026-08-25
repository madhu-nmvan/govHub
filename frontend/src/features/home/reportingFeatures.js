// Reporting stays implemented as an independent capability. Flip one value to
// reintroduce its bridge and command-center surface for a persona later.
export const REPORTING_BY_WORKSPACE = Object.freeze({
  submitter: false,
  reviewer: false,
  admin: true,
  taskforce: true,
});

const REPORTING_BY_ROLE = Object.freeze({
  "request-owner": REPORTING_BY_WORKSPACE.submitter,
  "expert-reviewer": REPORTING_BY_WORKSPACE.reviewer,
  "decision-owner": REPORTING_BY_WORKSPACE.reviewer,
  "taskforce-lead": REPORTING_BY_WORKSPACE.taskforce,
  administrator: REPORTING_BY_WORKSPACE.admin,
});

export function reportingEnabledForWorkspace(workspace) {
  return REPORTING_BY_WORKSPACE[workspace] === true;
}

export function reportingEnabledForRole(role) {
  return REPORTING_BY_ROLE[role] === true;
}
