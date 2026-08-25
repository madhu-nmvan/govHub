import { post } from "@/shared/api/taskAdmin";

const USER_KEY = "govhub.auth.user";

export type WorkspaceId = "submitter" | "reviewer" | "taskforce" | "admin";
export type BackendRole =
  | "request-owner"
  | "expert-reviewer"
  | "decision-owner"
  | "taskforce-lead"
  // Read-only shadow of a Task Force Lead (TFL-04). Same workspace, same
  // screens; the server withholds every write and reports readOnly:true.
  | "domain-lead"
  | "administrator";

export interface UnifiedUser {
  userId: string;
  username: string;
  name: string;
  initials: string;
  role: BackendRole;
  roleLabel: string;
  workspaceId: WorkspaceId;
  [key: string]: unknown;
}

export interface TaskAdminUser extends UnifiedUser {
  role: "taskforce-lead" | "domain-lead" | "administrator";
  workspaceId: "taskforce" | "admin";
}

function isUnifiedUser(value: unknown): value is UnifiedUser {
  if (!value || typeof value !== "object") return false;
  const user = value as Partial<UnifiedUser>;
  return Boolean(
    user.userId &&
    user.username &&
    user.name &&
    user.initials &&
    user.roleLabel &&
    user.workspaceId &&
    ["submitter", "reviewer", "taskforce", "admin"].includes(user.workspaceId),
  );
}

function readStoredUser(): UnifiedUser | null {
  const stored = localStorage.getItem(USER_KEY);
  if (!stored) return null;
  try {
    const parsed: unknown = JSON.parse(stored);
    return isUnifiedUser(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function authUser(): UnifiedUser | null {
  return readStoredUser();
}

export function taskAdminUser(): TaskAdminUser | null {
  const user = readStoredUser();
  return user &&
    (user.role === "taskforce-lead" || user.role === "domain-lead" || user.role === "administrator") &&
    (user.workspaceId === "taskforce" || user.workspaceId === "admin")
    ? user as TaskAdminUser
    : null;
}

/** Authenticate every role through the same backend-issued HttpOnly session. */
export async function signInUnified(username: string, password: string): Promise<UnifiedUser> {
  const payload = await post("/api/auth/login", { username, password }) as { user?: unknown };
  if (!isUnifiedUser(payload.user)) {
    throw new Error("The authentication service returned an invalid user session.");
  }
  localStorage.setItem(USER_KEY, JSON.stringify(payload.user));
  return payload.user;
}

export async function signOutUnified(): Promise<void> {
  localStorage.removeItem(USER_KEY);
  try {
    await post("/api/auth/logout");
  } catch {
    // Local sign-out still completes when the authentication service is down.
  }
}

export function clearUnifiedSession(): void {
  localStorage.removeItem(USER_KEY);
}

// Compatibility names kept inside the integration module so the task/admin
// workspaces remain independently removable.
export const signOutTaskAdmin = signOutUnified;
export const clearTaskAdminSession = clearUnifiedSession;
